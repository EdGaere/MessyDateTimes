"""
batch: in-prompt batching, k values in one prompt (the README's batching section): run it, and score it with its own failures.

With --system the verb sends the tier to a language model k values per prompt, once per --k, as `run
--values-per-prompt` does (one call in flight, the batched prompt, each call timed), and scores the answers; with
--answers it scores answers files of such runs, or the paper's own raw replies (`paper`, a release file). Per system and
k it reports the accuracy on both tasks as `score` does, the latency per value (the calls' wall clock over the values),
the tokens per value, and what batching itself breaks. Each value is in at most one class, in this order:

    missing      no answer line for the value (the call failed, was cut off by the output limit, or skipped its
                 number), or a line with neither a datetime nor NONE
    duplicated   a wrong datetime identical to the answer given to the value before it in the prompt, and not the
                 answer the same system gave the value alone (k = 1)
    misaligned   a wrong datetime that is the k = 1 answer of another value at most 5 lines away, and not the value's
                 own k = 1 answer

A wrong NONE is in no class (a shifted NONE cannot be told from an abstention); duplicated and misaligned need the
system's k = 1 answers among the files. The values of a prompt are drawn at random (--composition random, the default)
or from one family (family; when k exceeds the largest family, the values are grouped by family and cut into prompts).

    messy-datetimes batch --tier silver --answers paper --boot 2000                      the paper's batching table
    messy-datetimes batch --tier silver --system qwen3-4b --reasoning off --base-url http://127.0.0.1:8000/v1 \\
        --k 1 10 100 1000 --out-dir batched/
    messy-datetimes batch --tier silver --answers batched/answers_qwen3-4b_k1.jsonl --answers batched/answers_qwen3-4b_k10.jsonl

--price-in and --price-out (USD per million tokens) or --gpu-hour (USD per GPU hour, one call in flight) add the cost
per million values.
"""
import argparse
import io
import json
import sys
from collections import Counter
from pathlib import Path

from messy_datetimes.tiers import add_data_argument, fetch, read_jsonl, read_tier
from messy_datetimes.verbs import score as S

EPILOG = __doc__.split("\n\n", 1)[1]
PAPER_BATCHED = "messy_datetimes_answers_batched.jsonl.gz"
CLASSES = ("missing", "duplicated", "misaligned")
WINDOW = 5


def _llm():
    from messy_datetimes.runners import llm
    return llm


def add_arguments(p):
    p.add_argument("--tier", required=True, help="gold, silver, bronze, or a file in the tiers' layout")
    p.add_argument("--answers", action="append", default=[],
                   help="an answers file of a batched run (repeatable), or 'paper' for the paper's raw replies")
    p.add_argument("--system", help="run this language model first (messy-datetimes models), once per --k")
    p.add_argument("--k", type=int, nargs="+", default=[1, 10, 100, 1000], help="values per prompt (default 1 10 100 1000)")
    p.add_argument("--composition", choices=["random", "family"], default="random",
                   help="the values of a prompt: drawn at random (default) or from one family")
    p.add_argument("--out-dir", default=".", help="with --system: the directory of the answers files (default .)")
    p.add_argument("--base-url", help="with --system: an OpenAI-compatible endpoint (vLLM: http://host:8000/v1)")
    p.add_argument("--boot", type=int, default=0, help="bootstrap replicates for the intervals (the paper: 2000)")
    p.add_argument("--price-in", type=float, help="USD per million input tokens")
    p.add_argument("--price-out", type=float, help="USD per million output tokens")
    p.add_argument("--gpu-hour", type=float, help="USD per GPU hour (a local model, one call in flight)")
    p.add_argument("--json", help="write every number to this JSON file")
    add_data_argument(p)
    g = p.add_argument_group("language models (with --system)")
    for flag, kw in (("--model-name", {}), ("--reasoning", {"choices": ["on", "off"]}), ("--max-tokens", {"type": int}),
                     ("--api-key-env", {}), ("--request-timeout", {"type": float, "default": 1800.0}),
                     ("--retries", {"type": int, "default": 3})):
        g.add_argument(flag, help="as run " + flag, **kw)


def key(system: str, composition: str, k: int) -> str:
    return f"{system}__{'fam_' if composition == 'family' else ''}k{k}"


def load(sources, data) -> dict:
    """
    {key: {"system", "composition", "k", "rows": {id: row}}} of batched answers files. A row holds id, answer, call,
    pos (its line in the call), k, ms (the call's wall clock over its values), and on a call's first row the raw
    reply, tokens_in, tokens_out and stop
    """
    out = {}
    for src in sources:
        path = fetch(PAPER_BATCHED, data) if src == "paper" else Path(src)
        if not path.exists():
            raise SystemExit(f"no answers file {src}: an answers file of a batched run, or paper")
        side = Path(str(path) + ".meta.json")
        meta = json.loads(side.read_text()) if side.exists() else {}
        for r in read_jsonl(path):
            if "call" not in r:
                raise SystemExit(f"{src}: no batched answers (rows without 'call'); run --values-per-prompt writes them")
            system = r.get("system") or meta.get("system") or path.name.split(".")[0]
            comp = r.get("composition") or meta.get("batch_composition") or "random"
            k = r.get("values_per_prompt") or meta.get("values_per_prompt") or r["k"]
            e = out.setdefault(key(system, comp, k), {"system": system, "composition": comp, "k": k, "rows": {}})
            e["rows"][r["id"]] = r
    return out


def failures(rows: dict, ok: dict, one: dict, k: int) -> dict:
    """
    :param rows: {id: row} of one system and k
    :param ok: {id: the comparator's verdict}
    :param one: {id: answer} of the same system at k = 1, None when it is not among the files
    :return: {id: class} of the values batching lost
    """
    llm = _llm()
    calls = {}
    for i, r in rows.items():
        calls.setdefault(r["call"], {})[r.get("pos", 0)] = i
    cls = {}
    for i, r in rows.items():
        a = r.get("answer")
        if a == llm.ALIGN or r.get("error"):
            cls[i] = "missing"
        elif i in ok and not ok[i] and a not in (None, "NONE") and one is not None and k > 1 and a != one.get(i):
            line, j = calls[r["call"]], r.get("pos", 0)
            if j - 1 in line and rows[line[j - 1]].get("answer") == a:
                cls[i] = "duplicated"
            elif any(m != j and m in line and one.get(line[m]) == a for m in range(j - WINDOW, j + WINDOW + 1)):
                cls[i] = "misaligned"
    return cls


def batching(tier_rows, files: dict, boot=0, price_in=None, price_out=None, gpu_hour=None) -> dict:
    """:return: {"score": score()'s result, "systems": {key: the numbers of one system and k}}"""
    llm = _llm()
    systems = {n: {"answers": {i: (None if r.get("answer") is None else str(r["answer"])) for i, r in e["rows"].items()},
                   "meta": {}, "errors": {}} for n, e in files.items()}
    dump = io.StringIO()
    result = S.score(tier_rows, systems, boot, allow_missing=True, dump=dump)
    ok, w = {}, {}
    share = S.task_share()
    for line in dump.getvalue().splitlines():
        r = json.loads(line)
        ok.setdefault(r["system"], {})[r["id"]] = r["correct"]
        w[r["id"]] = share[r["task"]] * r["weight"]
    tot = sum(w.values())
    out = {}
    for n, e in files.items():
        rows = e["rows"]
        one = files.get(key(e["system"], "random", 1))
        cls = failures(rows, ok.get(n, {}), {i: r.get("answer") for i, r in one["rows"].items()} if one else None, e["k"])
        heads = [r for r in rows.values() if "raw" in r]         # a call's first row holds the reply and the tokens
        raws = [r for r in heads if r.get("raw") is not None]
        twice = off = 0
        for r in raws:
            lines = [l for l in r["raw"].split("\n") if l.strip()]
            off += len(lines) != r.get("k", e["k"])
            nums = Counter(int(m.group(1)) for m in map(llm.LINE.match, lines) if m)
            twice += sum(c - 1 for x, c in nums.items() if c > 1 and 1 <= x <= r.get("k", e["k"]))
        timed = [r["ms"] for r in rows.values() if r.get("ms") is not None]
        tin, tout = (sum(r.get(t) or 0 for r in heads) for t in ("tokens_in", "tokens_out"))
        v = {"system": e["system"], "composition": e["composition"], "k": e["k"], "values": len(rows),
             "calls": len({r["call"] for r in rows.values()}),
             "calls_failed": sum(1 for r in heads if r.get("error")),
             "calls_cut_off": sum(1 for r in heads if r.get("stop") in ("length", "max_tokens")),
             "calls_line_count_not_k": off, "line_numbers_used_twice": twice,
             "ms_per_value": sum(timed) / len(rows) if timed else None,
             "tokens_in_per_value": tin / len(rows) if tin else None,
             "tokens_out_per_value": tout / len(rows) if tout else None,
             "failures": {c: {"values": sum(1 for i, x in cls.items() if x == c),
                              "weighted": sum(w.get(i, 0.0) for i, x in cls.items() if x == c) / tot} for c in CLASSES},
             "k1_among_the_files": one is not None}
        if price_in is not None and price_out is not None and tin:
            v["cost_per_million"] = (tin * price_in + tout * price_out) / len(rows)
        elif gpu_hour is not None and timed:
            v["cost_per_million"] = v["ms_per_value"] / 3.6e6 * gpu_hour * 1e6
        out[n] = v
    return {"score": result, "systems": out}


def report(out: dict, file=sys.stdout):
    r = out["score"]
    pct = lambda x: "     " if x is None else f"{100 * x:5.1f}"
    width = max(len(n) for n in out["systems"])
    print(f"{r['rows_scored']} rows scored. Accuracy and failures in % of records.", file=file)
    print(f"{'system':{width}s} {'pars.':>5s} {'abst.':>5s} {'both':>5s} {'95% CI':>13s} {'miss.':>6s} {'dupl.':>6s} {'misal.':>6s} "
          f"{'ms/value':>9s} {'$/M':>8s}", file=file)
    for n, v in sorted(out["systems"].items(), key=lambda x: (x[1]["system"], x[1]["composition"], x[1]["k"])):
        t, b = r["tasks"], r.get("both", {}).get(n, {})
        ci = b.get("weighted_ci")
        f = v["failures"]
        print(f"{n:{width}s} {pct(t.get('parsing', {}).get(n, {}).get('weighted'))} {pct(t.get('abstention', {}).get(n, {}).get('weighted'))} "
              f"{pct(b.get('weighted'))} " + (f"[{100 * ci[0]:5.1f},{100 * ci[1]:5.1f}]" if ci else " " * 13)
              + "".join(f" {100 * f[c]['weighted']:6.2f}" for c in CLASSES)
              + (f" {v['ms_per_value']:9.1f}" if v["ms_per_value"] is not None else " " * 10)
              + (f" {v['cost_per_million']:8.2f}" if v.get("cost_per_million") is not None else ""), file=file)
    cut = {n: v["calls_cut_off"] for n, v in out["systems"].items() if v["calls_cut_off"]}
    if cut:
        print("calls cut off by the output limit: " + ", ".join(f"{n} {c}" for n, c in cut.items()), file=file)
    if any(not v["k1_among_the_files"] and v["k"] > 1 for v in out["systems"].values()):
        print("duplicated and misaligned need the system's k = 1 answers (random composition) among the files", file=file)


def run(a) -> list:
    """the runs of --system, one per --k, through the run verb; :return: the answers files"""
    from messy_datetimes.verbs import run as R
    files = []
    for k in a.k:
        out = Path(a.out_dir) / f"answers_{a.system.replace(':', '_').replace('/', '_')}_{'fam_' if a.composition == 'family' else ''}k{k}.jsonl"
        ns = argparse.Namespace(system=a.system, tier=a.tier, data=a.data, prompt=None, base_url=a.base_url, out=str(out),
                                limit=None, now=R.PAPER_NOW, timezone=R.PAPER_TZ, warmup=0, model_name=a.model_name,
                                reasoning=a.reasoning, max_tokens=a.max_tokens, concurrency=1, values_per_prompt=k,
                                batch_composition=a.composition, api_key_env=a.api_key_env,
                                request_timeout=a.request_timeout, retries=a.retries)
        R.main(ns)                                            # failed calls stay in the file and count as missing
        files.append(str(out))
    return files


def main(a) -> int:
    if not a.system and not a.answers:
        raise SystemExit("give --answers (files of batched runs, or paper) or --system (run the model first)")
    sources = list(a.answers) + (run(a) if a.system else [])
    out = batching(list(read_tier(a.tier, a.data)), load(sources, a.data), a.boot, a.price_in, a.price_out, a.gpu_hour)
    report(out)
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0
