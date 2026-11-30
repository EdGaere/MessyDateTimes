"""
make_contamination_overlap.py: the rewritten strings of the contamination check that the benchmark holds after all, as
the package file data/contamination_in_benchmark.json. The rewrite (a random date of 1995 to 2034 in the string's own
surface form) was not checked against the pool when the samples were made: of the 5,193 rewritten strings, 311 are in
the bronze tier, so they were published, and 27.6% of the score weight sits on them. The verb leaves these rows out of
both samples (1.0.18).

    python tools/make_contamination_overlap.py [benchmark dir]

Two strings are the same when they are equal after runs of white space are collapsed. Looked up in: gold, silver, the
four parts of bronze and the original strings of the sample.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
from messy_datetimes.tiers import read_jsonl  # noqa: E402

BENCH = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parents[1] / "benchmark"
OUT = HERE.parent / "src" / "messy_datetimes" / "data" / "contamination_in_benchmark.json"


def squeeze(s):
    return " ".join(s.split())


def strings(*names):
    return {squeeze(r["input"]) for n in names for r in read_jsonl(BENCH / n)}


bronze = sorted(p.name for p in BENCH.glob("messy_datetimes_bronze-*.jsonl.gz"))
assert len(bronze) == 4, bronze
sources = {"gold": ["messy_datetimes_gold.jsonl.gz"], "silver": ["messy_datetimes_silver.jsonl.gz"], "bronze": bronze,
           "original sample": ["messy_datetimes_contamination_original.jsonl.gz"]}
rewritten = list(read_jsonl(BENCH / "messy_datetimes_contamination_rewritten.jsonl.gz"))
found, ids = {}, set()
for name, files in sources.items():
    known = strings(*files)
    hit = {r["id"] for r in rewritten if squeeze(r["input"]) in known}
    found[name] = len(hit)
    ids |= hit
scored = [r for r in rewritten if not r["excluded"]]
out = {"what": "ids of the contamination rows whose rewritten string is in the benchmark (tools/make_contamination_overlap.py)",
       "rewritten_strings": len(rewritten), "scored": len(scored), "found_in": found, "left_out": len(ids),
       "scored_left": sum(r["id"] not in ids for r in scored),
       "weight_left_out": round(sum(r["score_weight"] for r in scored if r["id"] in ids), 4), "ids": sorted(ids)}
OUT.write_text(json.dumps(out, indent=1) + "\n")
print({k: v for k, v in out.items() if k != "ids"})
