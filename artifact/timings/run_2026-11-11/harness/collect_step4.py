"""
collect_step4.py: on mtec-mkt-gpu01, after run_llm.sh. Writes into ~/step4_timing/out:
    timing.json                  the realtime runs of Step 4 in the schema of llm/timing.json (the timing block of
                                 score_llm_full.py, copied: p50/p95/p99, mean, mean without the first request)
    run_rep<k>/pred_<key>.jsonl  the three repeated runs on the silver tier in the format of llm/run_fam
                                 (final_answer of score_llm_full.py, copied; <key>__lenient: the response whole),
                                 keys as the stored runs: <model>__<style>_full
    usage.json                   tokens of each batch where the harness recorded them
    python collect_step4.py <phd root> <family_sample.jsonl> <out dir>
"""
import json, os, re, statistics, sys
from glob import glob
from os import path

ROOT, FAM, OUT = sys.argv[1:4]
E = path.join(ROOT, "phd", "experiments", "experiments", "datetime", "step4")
ANSWER = re.compile(r"answer\s*:\s*", re.I)
START = re.compile(r"(?=\d{4}-\d{1,2}-\d{1,2})")
NONE_TOKEN = re.compile(r"\bNONE\b")
LAST = re.compile(r"\d{4}-\d{1,2}-\d{1,2}(?:[T ]\d{1,2}(?::\d{1,2}){0,2}(?:[.,]\d+)?(?: ?(?:Z|[+-]\d{2}(?::?\d{2})?)(?![\d:]))?)?|\bNONE\b")


def final_answer(text):
    if text is None:
        return None
    parts = ANSWER.split(text)
    if len(parts) > 1:
        return parts[-1].strip().strip("'\"`.")
    starts = [m.start() for m in START.finditer(text) if m.start() == 0 or not text[m.start() - 1].isdigit()]
    nones = [m.start() for m in NONE_TOKEN.finditer(text)]
    if not starts and not nones:
        return text
    if nones and (not starts or nones[-1] > starts[-1]):
        return "NONE"
    return LAST.match(text, starts[-1]).group(0)


os.makedirs(OUT, exist_ok=True)
timing = []
for res in sorted(glob(path.join(E, "realtime", "*", "*", "results.json"))):
    d = path.dirname(res)
    model, style = d.split(os.sep)[-2:]
    meta = json.load(open(res))
    allr = json.load(open(path.join(d, "all_results.json")))
    rt = sorted(x["runtime_ms"] for x in allr if x.get("runtime_ms") is not None and not x.get("cache"))
    warm = [x["runtime_ms"] for x in allr[1:] if x.get("runtime_ms") is not None and not x.get("cache")]
    q = lambda p: rt[min(len(rt) - 1, int(p * len(rt)))] if rt else None
    timing.append({"mode": "realtime", "model": model, "style": style,
                   "benchmark": meta["experiment"]["benchmark"]["name"].split("/")[-1], "rows": len(allr),
                   "answered": sum(x["prediction"] is not None for x in allr), "prefetch": meta.get("prefetch"),
                   "batch": meta.get("batch"), "latency_ms_p50": q(0.50), "latency_ms_p95": q(0.95),
                   "latency_ms_p99": q(0.99), "latency_ms_mean": statistics.mean(rt) if rt else None,
                   "latency_ms_mean_warm": statistics.mean(warm) if warm else None, "run": meta.get("dt")})
json.dump(timing, open(path.join(OUT, "timing.json"), "w"), indent=1)
print(len(timing), "realtime experiments timed")
fam = [json.loads(l) for l in open(FAM)]
usage = {}
for k in (1, 2, 3):
    for res in sorted(glob(path.join(E, f"rep{k}", "*", "*", "results.batch.json"))):
        d = path.dirname(res)
        model, style = d.split(os.sep)[-2:]
        meta = json.load(open(res))
        by = {x["input"]: x["prediction"] for x in json.load(open(path.join(d, "all_results.batch.json")))}
        # a batch in which OpenAI failed some requests: the harness then pairs the answers with the wrong inputs; the
        # file written by realign_nano.py (answers paired by custom_id) and refill_nano.py (failed requests sent again)
        # replaces the harness's pairing
        rp = path.join(OUT, f"repaired_rep{k}__{model}__{style}.json")
        repaired = json.load(open(rp)) if path.exists(rp) else None
        if repaired:
            by = {s: p["prediction"] for s, p in repaired["pairs"].items()}
        miss = sum(r["input"] not in by for r in fam)
        usage[f"rep{k}/{model}/{style}"] = {"batch": meta.get("batch"), "stats": meta.get("stats"), "dt": meta.get("dt"),
                                            "missing_inputs": miss, "none_predictions": sum(v is None for v in by.values()),
                                            "repaired": {x: repaired.get(x) for x in ("batch", "requests", "answers", "errors", "error_codes", "refilled", "refill_tokens")} if repaired else None}
        os.makedirs(path.join(OUT, f"run_rep{k}"), exist_ok=True)
        for name, f in ((f"{model}__{style}_full", final_answer), (f"{model}__{style}_full__lenient", lambda t: t)):
            with open(path.join(OUT, f"run_rep{k}", f"pred_{name}.jsonl"), "w") as o:
                for r in fam:
                    o.write(json.dumps({"parser": name, "row_id": r["row_id"], "prediction": f(by.get(r["input"]))}, ensure_ascii=False) + "\n")
        print(k, model, style, len(by), "answers; missing", miss)
json.dump(usage, open(path.join(OUT, "usage.json"), "w"), indent=1)
