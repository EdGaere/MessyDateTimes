"""
generate: a language model writes the parser (induction) for each column of the column tier and each k, and for each
in-prompt batch of the batching experiment (composition X); the functions are stored, one file each, with their metadata.

    messy-datetimes generate --tier columns_seed20261101.jsonl.gz --system vllm:Qwen/Qwen3-Coder-30B-A3B-Instruct \\
        --base-url http://127.0.0.1:8012/v1 --revision b2cff646 --host TPU --out functions
    messy-datetimes generate --tier columns_seed20261101.jsonl.gz --system claude-haiku-5.5 --host API --out functions \\
        --plan "m1-same:100,m2-same:100"

A step of --plan is <cell>:<k>, with * for every cell not named before at that k and X for the the batching experiment batches (the
silver tier shuffled once with seed 20261018 and cut into calls of k, as `run --batch k`). A column enters a step when
it has at least k prompt strings; its k values are its first k prompt strings. The default plan is the paper's order:
the k = 100 cells first (m = 1, m = 2, m = 10 across families, then the rest), then k = 10, 1,000 and 1, then X.

For each (item, k): the induction prompt (`messy_datetimes.induction`) over the k values; the reply's code runs in the
sandbox on the same k values; on an exception, one repair round with the traceback (never an answer or a label); the
repaired function is kept. Nothing is scored here: `run --system induction:<dir>` runs the functions.

Output, under --out/<system>: functions/<item>_k<k>.py (the code, with its metadata in the header) and index.jsonl, one
record per (item, k): model, revision, host, prompt id, seed, k, composition, item, date, concurrency, request settings,
wall clock and tokens of the request and of the repair, the stop reason, acceptance before and after the repair, the
outcome counts on the k values, and the failure class of a function not accepted: incomplete_function (cut at the
output limit, and the code does not run), no_function (no parse defined) or exception (parse raised on a value). The index is appended as items finish: a run that stops resumes where it stopped,
and an item whose request failed (an error, e.g. a timeout) moves to errors.jsonl and is generated again.
"""
import gzip
import hashlib
import json
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_PLAN = ("m1:100,m1-min1100:100,m2-same:100,m2-any:100,m10-any:100,*:100,"
              "*:10,*:1000,*:1,X:100,X:10,X:1000,X:1")
X_SEED = 20261018
TRUNCATED = ("length", "max_tokens")          # the stop reason of a reply cut at the output limit (OpenAI, Anthropic)


def add_arguments(p):
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--tier", required=True, help="the column tier (from `columns`)")
    p.add_argument("--system", required=True, help="a registry model or <backend>:<model> (vllm, openai, anthropic)")
    p.add_argument("--model-name", help="the model name to send (vLLM: the name the server serves)")
    p.add_argument("--base-url", help="the endpoint (vLLM: http://127.0.0.1:8000/v1)")
    p.add_argument("--api-key-env", help="the variable holding an OpenAI-compatible endpoint's key")
    p.add_argument("--reasoning", choices=["on", "off"],
                   help="a registry model's reasoning switch (Qwen3, Claude Haiku 5.5; default: the model's own)")
    p.add_argument("--revision", default="", help="the model's revision, recorded (e.g. the Hugging Face commit)")
    p.add_argument("--host", default="", help="where the model ran, recorded: TPU, local, API, hosted")
    p.add_argument("--plan", default=PAPER_PLAN, help="the steps, <cell>:<k> comma-separated (default the paper's order)")
    p.add_argument("--max-tokens", type=int, default=8192, help="output tokens per request (default 8192)")
    p.add_argument("--concurrency", type=int, default=8, help="requests in flight (default 8)")
    p.add_argument("--timeout", type=float, default=3600.0,
                   help="seconds a request may take (default 3600: a reply of --max-tokens under load must fit)")
    p.add_argument("--limit", type=int, help="stop after this many new items (a smoke test)")
    p.add_argument("--python", help="the interpreter the functions run in (default this one, as python -I -S)")
    p.add_argument("--out", default="functions", help="the output directory (default functions)")
    add_data_argument(p)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_")


def read_columns(path):
    """{column_id: {"cell", "seed", "prompt": [inputs in order]}} from the column tier"""
    from messy_datetimes.tiers import read_jsonl
    cols = {}
    for r in read_jsonl(Path(path)):
        c = cols.setdefault(r["column_id"], {"cell": r["cell"], "seed": r["seed"], "prompt": {}})
        if r["role"] == "prompt":
            c["prompt"][r["position"]] = r["input"]
    for c in cols.values():
        c["prompt"] = [c["prompt"][i] for i in range(len(c["prompt"]))]
    return cols


def plan_items(plan: str, cols: dict, x_rows=None):
    """the (composition, item, k, seed, values) of each step, in the plan's order, each (item, k) once"""
    cells = sorted({c["cell"] for c in cols.values()})
    named = defaultdict(set)
    steps = []
    for step in plan.split(","):
        cell, k = step.strip().rsplit(":", 1)
        steps.append((cell, int(k)))
        if cell not in ("*", "X"):
            named[int(k)].add(cell)
    seen = set()
    for cell, k in steps:
        if cell == "X":
            if x_rows is None:
                continue
            from messy_datetimes.runners.llm import batched_calls
            for n, call in enumerate(batched_calls(x_rows, k, X_SEED)):
                key = (f"X-k{k}-{n:05d}", k)
                if key not in seen:
                    seen.add(key)
                    yield "X", key[0], k, X_SEED, [r["input"] for r in call]
            continue
        chosen = [c for c in cells if c not in named[k]] if cell == "*" else [cell]
        for cid in sorted(cols):
            c = cols[cid]
            if c["cell"] in chosen and len(c["prompt"]) >= k and (cid, k) not in seen:
                seen.add((cid, k))
                yield c["cell"], cid, k, c["seed"], c["prompt"][:k]


def outcome_counts(result) -> dict:
    return dict(Counter(o.get("reason", "answer") if o else "missing" for o in result["outcomes"]))


def failure_class(stop, result):
    """
    None for an accepted function; else incomplete_function (the reply was cut at the output limit and the code does
    not run on the k values), no_function (the code does not define parse: syntax error, no code), or exception (parse
    raised on a value). A cut reply whose code happens to be complete and runs is accepted.
    """
    from messy_datetimes import induction
    if induction.accepted(result):
        return None
    if stop in TRUNCATED:
        return "incomplete_function"
    return "no_function" if result["fatal"] is not None else "exception"


def last_line(tb):
    return tb.strip().splitlines()[-1][:300] if tb else None


def main(a) -> int:
    from messy_datetimes import induction
    from messy_datetimes.runners.llm import Client, ContextExceeded, resolve, with_token_cap
    from messy_datetimes.tiers import read_tier
    spec = resolve(a.system, a.model_name, a.reasoning)
    request = with_token_cap(spec["request"], a.max_tokens)
    client = Client(spec["backend"], a.base_url, a.api_key_env, timeout=a.timeout, fit_context=True)
    client.probe(spec["model"])
    out = Path(a.out) / slug(a.system if not a.model_name else f"{a.system}_{a.model_name}")
    (out / "functions").mkdir(parents=True, exist_ok=True)
    index = out / "index.jsonl"
    done = set()
    if index.exists():                    # a request that failed is not a result: moved to errors.jsonl, generated again
        kept, failed = [], []
        for line in open(index, encoding="utf-8"):
            (failed if "error" in json.loads(line) else kept).append(line)
        if failed:
            with open(out / "errors.jsonl", "a", encoding="utf-8") as f:
                f.writelines(failed)
            tmp = index.with_suffix(".jsonl.tmp")
            tmp.write_text("".join(kept), encoding="utf-8")
            tmp.replace(index)
            log(f"{len(failed):,} failed requests moved to errors.jsonl, to generate again")
        for line in kept:
            r = json.loads(line)
            done.add((r["item"], r["k"]))
    cols = read_columns(a.tier)
    x_rows = list(read_tier("silver", a.data)) if "X:" in a.plan else None
    items = [it for it in plan_items(a.plan, cols, x_rows) if (it[1], it[2]) not in done]
    if a.limit:
        items = items[:a.limit]
    log(f"{len(done):,} items done, {len(items):,} to generate ({spec['model']}, {a.concurrency} in flight; "
        f"sandbox: {induction.isolation(a.python)[0]})")
    lock, counter, t_start = threading.Lock(), Counter(), time.time()

    def one(item):
        composition, item_id, k, seed, values = item
        system, user = induction.render(values)
        rec = {"item": item_id, "composition": composition, "k": k, "seed": seed, "system": a.system,
               "model": spec["model"], "revision": a.revision, "host": a.host, "prompt_id": induction.PROMPT_ID,
               "date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "concurrency": a.concurrency,
               "request": request}
        try:
            reply, info = client.chat(spec["model"], system, user, request)
        except ContextExceeded as e:              # the prompt alone fills a vLLM server's context: no request
            rec.update(context_exceeded=str(e), accepted_first=False, failure_first="no_function", repair=False,
                       accepted=False, truncated=False, compiles=False, failure="no_function")
            return rec, None
        except RuntimeError as e:
            rec.update(error=str(e)[:300])
            return rec, None
        rec.update(wall_ms=info["ms"], tokens_in=info.get("tokens_in"), tokens_out=info.get("tokens_out"),
                   stop=info.get("stop"), **{f: info[f] for f in ("prompt_tokens", "context", "max_tokens_sent")
                                             if f in info})
        code = induction.extract_code(reply)
        res = induction.run_parse(code, values, python=a.python)
        rec.update(accepted_first=induction.accepted(res), exception_first=last_line(res["fatal"] or res["first_exception"]),
                   truncated_first=info.get("stop") in TRUNCATED, compiles_first=res["fatal"] is None,
                   failure_first=failure_class(info.get("stop"), res), outcomes_first=outcome_counts(res),
                   isolation=res["isolation"], network_isolated=res["network_isolated"], repair=False)
        stop = info.get("stop")
        if not induction.accepted(res):
            tb = res["fatal"] or res["first_exception"]
            try:
                reply2, info2 = client.chat(spec["model"], system, user, request,
                                            turns=[("assistant", reply or ""), ("user", induction.repair_prompt(tb))])
                code2 = induction.extract_code(reply2)
                res2 = induction.run_parse(code2, values, python=a.python)
                rec.update(repair=True, repair_wall_ms=info2["ms"], repair_tokens_in=info2.get("tokens_in"),
                           repair_tokens_out=info2.get("tokens_out"), repair_stop=info2.get("stop"),
                           repair_max_tokens_sent=info2.get("max_tokens_sent"),
                           exception_after_repair=last_line(res2["fatal"] or res2["first_exception"]),
                           truncated_after_repair=info2.get("stop") in TRUNCATED,
                           compiles_after_repair=res2["fatal"] is None,
                           failure_after_repair=failure_class(info2.get("stop"), res2),
                           outcomes_after_repair=outcome_counts(res2))
                if code2:
                    code, res, stop = code2, res2, info2.get("stop")
            except RuntimeError as e:
                rec.update(repair=True, repair_error=str(e)[:300])
        rec.update(accepted=induction.accepted(res), truncated=stop in TRUNCATED, compiles=res["fatal"] is None,
                   failure=failure_class(stop, res))
        return rec, code

    def finish(rec, code):
        name = f"{slug(rec['item'])}_k{rec['k']}.py"
        if code is not None:
            header = '"""\n' + json.dumps({k: v for k, v in rec.items() if k != "request"}, ensure_ascii=False,
                                          indent=1) + '\n"""\n'
            (out / "functions" / name).write_text(header + code + "\n", encoding="utf-8")
            rec["code_file"] = f"functions/{name}"
            rec["code_sha256"] = hashlib.sha256(code.encode("utf-8")).hexdigest()
        with lock:
            with open(index, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            counter["done"] += 1
            counter["accepted"] += bool(rec.get("accepted"))
            counter["repair"] += bool(rec.get("repair"))
            counter["error"] += "error" in rec
            if counter["done"] % 200 == 0 or counter["done"] == len(items):
                log(f"{counter['done']:,}/{len(items):,} ({time.time() - t_start:.0f} s): accepted {counter['accepted']:,}, "
                    f"repaired {counter['repair']:,}, request errors {counter['error']:,}; last {rec['composition']} "
                    f"k={rec['k']}")

    def guarded(item):
        try:
            return one(item)
        except Exception as e:                    # a failure of the harness, not of the model: recorded, run goes on
            return {"item": item[1], "composition": item[0], "k": item[2], "error": f"{type(e).__name__}: {e}"[:300]}, None

    with ThreadPoolExecutor(a.concurrency) as ex:
        for fut in as_completed([ex.submit(guarded, it) for it in items]):
            finish(*fut.result())
    return 0 if not counter["error"] else 1
