"""
build_cases.py: the frozen cases of test_ambiguous_recheck.py, a sample of the `ambiguous` run's results stratified by
configuration: for each of the 27 configurations, up to 3 strings of every class it was given, then strings at random
until it has 10 (seed 20261127). Each case keeps what the run recorded (class, answer, its date, whether each twin was
answered) so that the test can recompute it independently.

    python build_cases.py <ambiguous out dir: results.csv, sample.jsonl> cases.jsonl
    python build_cases.py <ambiguous out dir> cases_all.jsonl --all      every row (MESSY_DATETIMES_RECHECK_CASES)
"""
import csv, json, random, sys
from collections import defaultdict

src, dst = sys.argv[1:3]
ALL = "--all" in sys.argv[3:]
sample = {e["input"]: e for e in map(json.loads, open(f"{src}/sample.jsonl", encoding="utf-8"))}
by = defaultdict(list)
for r in csv.DictReader(open(f"{src}/results.csv", encoding="utf-8")):
    by[r["system"]].append(r)
rng = random.Random(20261127)
out = []
for system in sorted(by):
    rows = sorted(by[system], key=lambda r: r["id"])
    classes = defaultdict(list)
    for r in rows:
        classes[r["class"]].append(r)
    pick = list(rows) if ALL else []
    for k in sorted(classes) if not ALL else []:
        pick += rng.sample(classes[k], min(3, len(classes[k])))
    rest = [r for r in rows if r not in pick]
    pick += [] if ALL else rng.sample(rest, max(0, 10 - len(pick)))
    for r in sorted(pick, key=lambda r: r["id"]):
        e = sample[r["input"]]
        out.append({"system": system, "id": r["id"], "input": r["input"], "records": int(r["records"]),
                    "recorded_readings": e["readings"], "recorded_class": r["class"],
                    "recorded_answer": r["answer"] or None, "recorded_answer_date": r["answer_date"] or None,
                    "twins": {k: t["twin"] for k, t in e["twins"].items() if t},
                    "recorded_twin_answered": {k: bool(r[f"answer_twin_{k}"]) for k, t in e["twins"].items() if t}})
with open(dst, "w", encoding="utf-8") as f:
    for c in out:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")
print(len(out), "cases,", len(by), "configurations")
