"""
induction_run.py: run the functions a language model wrote (`generate`) over the strings they are scored on: `run
--system induction:<generate's output directory of one model> --tier <the column tier>`.

Each stored function reads, in the sandbox (messy_datetimes.induction), its k values (fitted: the strings it was written
from, the equal-cost comparison with transduction) and, for a column, the column's held-out strings (unseen). A
function that was not accepted reads them too (a value that raises or times out is no answer); an item with no
function (no code in the reply, a prompt over the context) answers nothing. A function's code is the stored file
without its metadata header, checked against the SHA-256 the index recorded.

    messy-datetimes run --system induction:functions/vllm_Qwen_Qwen3-Coder-30B-A3B-Instruct \\
        --tier columns_seed20261101.jsonl.gz --workers 12

Output: the answers file, one line per (item, k, string) {"system", "composition", "column_id" (the item for X), "k",
"id", "set" (fitted or held_out), "answer", "reason" (why there is no answer), "ns" (the call alone)}, which `score
--tier <the column tier>` reads (--on prompt for the fitted strings); X's fitted answers score on silver per k. Beside
it <out>.meta.json: the functions, the interpreter, the machine, the workers, the wall clock; and <out>.functions.jsonl,
one line per function: strings read, answers, the sum of the calls' time and the function's wall clock (interpreter
start and the pipe included).
"""
import hashlib
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HEADER_END = '\n"""\n'


def stored_code(path: Path, sha256: Optional[str]) -> str:
    """the function's code: the file without the metadata header generate wrote above it"""
    text = path.read_text(encoding="utf-8")
    if text.startswith('"""\n'):
        text = text[text.index(HEADER_END) + len(HEADER_END):]
    code = text[:-1] if text.endswith("\n") else text
    if sha256 and hashlib.sha256(code.encode("utf-8")).hexdigest() != sha256:
        raise SystemExit(f"{path}: the code does not match the SHA-256 the index recorded")
    return code


def read_index(fdir: Path) -> List[dict]:
    """generate's records, one per (item, k); a request that failed (still in the index) is refused"""
    recs = {}
    for line in open(fdir / "index.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if "error" in r:
            raise SystemExit(f"{fdir}: ({r['item']}, k = {r['k']}) holds a failed request: run generate again first")
        recs[(r["item"], r["k"])] = r
    return list(recs.values())


def strings_of(tier_rows, x_rows) -> Tuple[Dict, Dict]:
    """({column_id: {"prompt": [(id, input)], "held": [(id, input)]}}, {k: {item: [(id, input)]}} for X)"""
    cols = {}
    for r in tier_rows:
        c = cols.setdefault(r["column_id"], {"prompt": {}, "held": {}})
        (c["prompt"] if r["role"] == "prompt" else c["held"])[r["position"]] = (r["id"], r["input"])
    for c in cols.values():
        c["prompt"] = [c["prompt"][i] for i in sorted(c["prompt"])]
        c["held"] = [c["held"][i] for i in sorted(c["held"])]
    return cols, x_rows


def x_batches(x_rows, k: int) -> List[List[Tuple[str, str]]]:
    from messy_datetimes.runners.llm import batched_calls
    from messy_datetimes.verbs.generate import X_SEED
    return [[(r["id"], r["input"]) for r in call] for call in batched_calls(x_rows, k, X_SEED)]


def main(a) -> int:
    from messy_datetimes import induction
    from messy_datetimes.tiers import read_tier
    fdir = Path(a.system.split(":", 1)[1])
    name = a.system if not fdir.name else f"induction:{fdir.name}"
    recs = read_index(fdir)
    tier_rows = list(read_tier(a.tier, a.data))
    if not tier_rows or "column_id" not in tier_rows[0]:
        raise SystemExit("run --system induction:<dir> reads a column tier (from `columns`)")
    cols, _ = strings_of(tier_rows, None)
    x_ks = sorted({r["k"] for r in recs if r["composition"] == "X"})
    x = {}
    if x_ks:
        silver = list(read_tier("silver", a.data))
        x = {k: {f"X-k{k}-{n:05d}": b for n, b in enumerate(x_batches(silver, k))} for k in x_ks}
    if a.limit:
        recs = recs[:a.limit]
    out = Path(a.out) if a.out else Path(f"answers_induction_{fdir.name}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    fn_path = out.with_name(out.name.replace(".jsonl", "") + ".functions.jsonl")
    lock = threading.Lock()
    t0 = time.time()
    done = [0]

    def one(r):
        k, item = r["k"], r["item"]
        if r["composition"] == "X":
            fitted, held = x[k][item], []
        else:
            fitted, held = cols[item]["prompt"][:k], cols[item]["held"]
        strings = [("fitted", i, s) for i, s in fitted] + [("held_out", i, s) for i, s in held]
        code = stored_code(fdir / r["code_file"], r.get("code_sha256")) if r.get("code_file") else None
        w0 = time.perf_counter()
        res = induction.run_parse(code, [s for _, _, s in strings], python=a.python)
        wall = time.perf_counter() - w0
        lines = []
        for (role, i, _), o in zip(strings, res["outcomes"]):
            o = o or {"reason": "missing"}
            lines.append({"system": name, "composition": r["composition"], "column_id": item, "k": k, "id": i,
                          "set": role, "answer": o.get("answer"), "reason": o.get("reason"), "ns": o.get("ns")})
        ns = [o["ns"] for o in res["outcomes"] if o and o.get("ns") is not None]
        summary = {"item": item, "k": k, "composition": r["composition"], "accepted": r.get("accepted"),
                   "failure": r.get("failure"), "code": bool(code), "strings": len(strings),
                   "answered": sum(l["answer"] is not None for l in lines), "fatal": bool(res["fatal"]),
                   "ns_sum": sum(ns), "ns_median": sorted(ns)[len(ns) // 2] if ns else None, "wall_s": wall}
        return lines, summary

    with open(out, "w", encoding="utf-8") as fa, open(fn_path, "w", encoding="utf-8") as ff, \
            ThreadPoolExecutor(max(1, a.workers)) as ex:
        for fut in as_completed([ex.submit(one, r) for r in recs]):
            lines, summary = fut.result()
            with lock:
                fa.writelines(json.dumps(l, ensure_ascii=False) + "\n" for l in lines)
                ff.write(json.dumps(summary, ensure_ascii=False) + "\n")
                done[0] += 1
                if done[0] % 500 == 0 or done[0] == len(recs):
                    print(f"{done[0]:,}/{len(recs):,} functions ({time.time() - t0:.0f} s)", file=sys.stderr, flush=True)
    from messy_datetimes.verbs.infer import machine
    meta = {"system": name, "functions": str(fdir), "items": len(recs), "tier": str(a.tier),
            "python": a.python or sys.executable, "workers": a.workers, "isolation": induction.isolation(a.python)[0],
            "network_isolated": induction.isolation(a.python)[0] != "none",
            "seconds": round(time.time() - t0, 1), "machine": machine(),
            "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sandbox": {"seconds_per_value": induction.CALL_SECONDS, "memory_mb": induction.MEMORY_MB}}
    Path(str(out) + ".meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(f"answers: {out}; functions: {fn_path}", file=sys.stderr)
    return 0
