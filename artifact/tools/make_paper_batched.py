"""
make_paper_batched.py: the paper's in-prompt batching answers (Section 5.5) as one release file, read by
`messy-datetimes batch --answers paper`.

    python tools/make_paper_batched.py <bench_full> <silver .jsonl.gz> <out dir>
    -> <out dir>/messy_datetimes_answers_batched.jsonl.gz

Sources, as the paper's scorer reads them (bench_full/llm/batched/score_batched2.py):
    llm/batched2/out/<system>_k<k>.jsonl, <system>_fam_k<k>.jsonl   the timed runs of 2026-11-12 (random and
                                                                    within-family prompts)
    llm/batched/out/{gpt-5.4-mini,gpt-5.4-nano,phi}_k<k>.jsonl      the runs of 2026-10-24, scored for accuracy only:
                                                                    written as <system>-stored, without latencies. Their
                                                                    prompts held three strings that have left the tier;
                                                                    those rows are not written (pos keeps the line)
A row: system, composition, k (values per prompt of the run), id, answer (the line aligned to the value, read as the
paper reads it; 1111-11-11T11:11:11 for a value without a line), call, pos (the value's line in the call, from 0), ms
(the call's wall clock over its values), and on a call's first row: raw (the reply), tokens_in, tokens_out, stop.
"""
import gzip
import json
import sys
from glob import glob
from os import path

BENCH, SILVER, OUT = sys.argv[1:4]
sys.path.insert(0, path.join(BENCH, "llm", "batched"))
from align_lib import align  # noqa: E402

NAMES = {"qwen4b": "qwen3-4b", "claude": "claude-haiku-5.5", "gpt-5.4-mini": "gpt-5.4-mini-stored",
         "gpt-5.4-nano": "gpt-5.4-nano-stored", "phi": "phi-4-mini-stored"}
id_of = {r["sample_row_id"]: r["id"] for r in map(json.loads, gzip.open(SILVER, "rt", encoding="utf-8"))}
files = [(f, True) for f in sorted(glob(path.join(BENCH, "llm", "batched2", "out", "*_k*.jsonl")))]
files += [(path.join(BENCH, "llm", "batched", "out", f"{s}_k{k}.jsonl"), False)
          for s in ("gpt-5.4-mini", "gpt-5.4-nano", "phi") for k in (1, 10, 100, 1000)]
n = 0
with gzip.open(path.join(OUT, "messy_datetimes_answers_batched.jsonl.gz"), "wt", encoding="utf-8") as g:
    for f, timed in files:
        system, k = path.basename(f)[:-6].rsplit("_k", 1)
        comp = "family" if system.endswith("_fam") else "random"
        system = NAMES[system[:-4] if comp == "family" else system]
        recs = [json.loads(l) for l in open(f, encoding="utf-8")]
        prompts = path.join(path.dirname(path.dirname(f)), f"prompts_{'fam_' if comp == 'family' else ''}k{k}.jsonl")
        if len(recs) < sum(1 for _ in open(prompts, encoding="utf-8")):
            print(f"{f}: still running -> skipped")
            continue
        for rec in recs:
            answers, _ = align(rec)
            first = True
            for pos, (rid, a) in enumerate(zip(rec["row_ids"], answers)):
                if rid not in id_of:
                    continue
                row = {"system": system, "composition": comp, "values_per_prompt": int(k), "k": rec["k"], "id": id_of[rid],
                       "answer": a, "call": rec["call"], "pos": pos}
                if timed and "ms" in rec:
                    row["ms"] = rec["ms"] / len(rec["row_ids"])
                if first:
                    row.update({"raw": rec.get("response"), "tokens_in": rec.get("tokens_in"),
                                "tokens_out": rec.get("tokens_out"), "stop": rec.get("stop")})
                    if "response" not in rec:
                        row["error"] = rec.get("error") or "the call failed"
                    first = False
                g.write(json.dumps(row, ensure_ascii=False) + "\n")
                n += 1
print(n, "rows written")
