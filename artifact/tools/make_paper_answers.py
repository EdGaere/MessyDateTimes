"""
make_paper_answers.py: the paper's own answers as release files, so `score --answers paper` reproduces its tables
without rerunning a system. Run where the benchmark directory is (the authors' gpu02 copy).

    python tools/make_paper_answers.py <bench_full dir> <silver tier .jsonl.gz> <out dir>

    messy_datetimes_answers_silver.jsonl.gz      every system the paper scored on silver (run/ and llm/run_fam/)
    messy_datetimes_answers_subsample.jsonl.gz   every system of the second-stage subsample (llm/run_sub/)
    src/messy_datetimes/data/subsample.json      the subsample's design (sub_rows, sub_pi2) from llm/wdcfull_map.json
    src/messy_datetimes/data/task_share.json     each task's share of the pool's records (error_classes.json), the weights
                                                 of the score over both tasks; the pool's records from pool_distinct.json

A row is {"system", "id", "answer"}; a system whose answers are the machine's local time (the JavaScript parsers and
Natty, run in Europe/Zurich) has one meta row {"system", "meta": {"local_zone": "Europe/Zurich"}}. A system enters a file
only when it answers every row of its run folder, as the paper's scorer requires.
"""
import gzip
import json
import sys
from collections import defaultdict
from glob import glob
from os import path

BENCH, SILVER, OUT = sys.argv[1:4]
LOCAL = {"chrononode-null", "jsdate-null", "natty-null"}
silver = [json.loads(l) for l in gzip.open(SILVER, "rt", encoding="utf-8")]
id_of = {r["sample_row_id"]: r["id"] for r in silver}
order = [r["row_id"] for r in map(json.loads, open(path.join(BENCH, "family_sample.jsonl"), encoding="utf-8"))]
assert set(order) == set(id_of), "the sample and the silver tier hold different rows"
# rows that left the sample after the systems ran (canonical once trimmed, 1.0.9) keep their line in the out_*.txt
# answer files: family_sample_order.json holds the sample as drawn, and their answers are not written
ORDER = path.join(BENCH, "family_sample_order.json")
drawn = json.load(open(ORDER)) if path.exists(ORDER) else order
gone = set(drawn) - set(order)
assert set(order) <= set(drawn), "the sample holds a row that was not drawn"


def folder(run, rows):
    """{system: {row_id: answer}} of a run folder, as score_families.py reads it"""
    pred = defaultdict(dict)
    for f in sorted(glob(path.join(BENCH, run, "pred_*.jsonl"))):
        for o in map(json.loads, open(f, encoding="utf-8")):
            if o["row_id"] not in gone:
                pred[o["parser"]][o["row_id"]] = o["prediction"]
    for f in sorted(glob(path.join(BENCH, run, "out_*.txt"))):
        name = path.basename(f)[4:-4]
        for rid, l in zip(drawn, open(f, encoding="utf-8")):
            if rid in gone:
                continue
            v = l.rstrip("\n")
            pred[name][rid] = None if v in ("None", "") else v
    complete = {s: p for s, p in pred.items() if len(p) == len(rows)}
    print(f"{run}: {len(pred)} systems, {len(complete)} answer all {len(rows)} rows; left out:",
          sorted(set(pred) - set(complete)))
    return complete


def write(name, systems, keep=None):
    """one row per system and sample row (only the rows of keep, when given)"""
    f = path.join(OUT, name)
    with gzip.open(f, "wt", encoding="utf-8", compresslevel=9) as g:
        for s in sorted(systems):
            if s in LOCAL:
                g.write(json.dumps({"system": s, "meta": {"local_zone": "Europe/Zurich"}}) + "\n")
            for rid in order:
                if rid in systems[s] and (keep is None or rid in keep):
                    a = systems[s][rid]
                    g.write(json.dumps({"system": s, "id": id_of[rid], "answer": None if a is None else str(a)},
                                       ensure_ascii=False) + "\n")
    print("written", f)


full = folder("run", order)
full.update(folder("llm/run_fam", order))
write("messy_datetimes_answers_silver.jsonl.gz", full)
sub = json.load(open(path.join(BENCH, "llm", "wdcfull_map.json")))
# the subsample's run folder pads every system to all sample rows (no answer outside the subsample): only the
# subsample's rows are written
write("messy_datetimes_answers_subsample.jsonl.gz", folder("llm/run_sub", order), set(sub["sub_rows"]))
json.dump({"sub_rows": sub["sub_rows"], "sub_pi2": sub["sub_pi2"], "seed": sub.get("seed"),
           "sub_per_family": sub.get("sub_per_family")}, open(path.join(OUT, "subsample.json"), "w"))
print("written", path.join(OUT, "subsample.json"))
ec = json.load(open(path.join(BENCH, "error_classes.json")))["task_share"]
pool = json.load(open(path.join(BENCH, "pool_distinct.json")))["records"]
with open(path.join(OUT, "task_share.json"), "w") as f:
    f.write(json.dumps({"parsing": ec["date"], "abstention": ec["abstain"],
                        "source": f"the paper's pool (WDC 2024-12, {round(pool):,} records): each task's share of the records "
                                  "of the scored families (error_classes.py)"}, indent=1))
print("written", path.join(OUT, "task_share.json"))
