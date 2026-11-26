"""
make_contamination_files.py: the paper's contamination check (section 'Contamination analysis') as release files, so
`contamination --answers paper` reproduces it without rerunning a system. Run where the paper's bench directory is.

    python tools/make_contamination_files.py <pert dir> <original rows> <rewritten rows> <out dir> <scores_pert.json>

<pert dir> is the paper's purity/bench/pert (family_sample_orig.jsonl, family_sample_pert.jsonl, run_orig/, run_pert/);
<original rows> and <rewritten rows> are score_families.py --dump-rows of the two samples, with the arguments of the
paper's pert/compare_pert.py (the original against the sample's references; the rewritten against
reference_pert.jsonl, the first reader's reading of each rewritten string). <scores_pert.json> names the systems the
paper reports (31); a run folder may hold others, which are left out. chrono-node and Natty must be their answers after
the inferred-hour adapters (gpu01 dtbench/review_e5/fam1 and pert1), as on silver.

    messy_datetimes_contamination_original.jsonl.gz    the 5,193 rows of the sample, in the tiers' layout
    messy_datetimes_contamination_rewritten.jsonl.gz   the same rows, each date rewritten in exactly its own surface form
                                                       (orig_input: the original string); the same ids, so a row and
                                                       its rewrite pair by id
    messy_datetimes_answers_contamination_original.jsonl.gz    the paper's answers on each, as make_paper_answers.py
    messy_datetimes_answers_contamination_rewritten.jsonl.gz   writes them ({"system", "id", "answer"}; a meta row
                                                               for the systems that answer in local time)
"""
import gzip
import json
import sys
from collections import defaultdict
from glob import glob
from os import path

PERT, ORIG_ROWS, PERT_ROWS, OUT, REPORTED = sys.argv[1:6]
LOCAL = {"chrononode-null", "jsdate-null", "natty-null"}
TASK = {"date": "parsing", "abstain": "abstention", None: None}


def jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def rid(n):
    return f"contamination-{n:05d}"


def tier(sample, dump, rewritten):
    by = {r["row_id"]: r for r in dump}
    out = []
    for k, s in enumerate(sample, 1):
        d = by[s["row_id"]]
        assert d["input"] == s["input"], (s["row_id"], d["input"], s["input"])
        row = {"id": rid(s["row_id"]), "value": s["raw"], "input": s["input"], "label": d["reference"],
               "label_certain": d["certain"], "label_source": d["by"], "family": s["family"], "task": TASK[d["task"]],
               "pattern_id": s["sk_id"], "language": s.get("lang", ""), "records": s["n_occ"],
               "excluded": d["excluded"], "sample_row_id": k, "score_weight": d["weight"]}
        if rewritten:
            row["orig_input"] = s["orig_input"]
        out.append(row)
    return out


def answers(run, sample):
    """{system: {row_id: answer}}, as compare_pert.py and score_families.py read a run folder"""
    order = [r["row_id"] for r in sample]
    pred = defaultdict(dict)
    for f in sorted(glob(path.join(run, "pred_*.jsonl"))):
        for o in jsonl(f):
            pred[o["parser"]][o["row_id"]] = o["prediction"]
    for f in sorted(glob(path.join(run, "out_*.txt"))):
        name = path.basename(f)[4:-4]
        for r, l in zip(order, open(f, encoding="utf-8")):
            v = l.rstrip("\n")
            pred[name][r] = None if v in ("None", "") else v
    complete = {s: p for s, p in pred.items() if set(order) <= set(p)}
    print(f"{run}: {len(pred)} systems, {len(complete)} answer all {len(order)} rows; left out:",
          sorted(set(pred) - set(complete)))
    return complete


def write(name, rows):
    with gzip.open(path.join(OUT, name), "wt", encoding="utf-8", compresslevel=9) as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", name, len(rows), "rows")


orig = jsonl(path.join(PERT, "family_sample_orig.jsonl"))
pert = jsonl(path.join(PERT, "family_sample_pert.jsonl"))
assert [r["row_id"] for r in orig] == [r["row_id"] for r in pert], "the two samples hold different rows"
write("messy_datetimes_contamination_original.jsonl.gz", tier(orig, jsonl(ORIG_ROWS), False))
write("messy_datetimes_contamination_rewritten.jsonl.gz", tier(pert, jsonl(PERT_ROWS), True))
A = answers(path.join(PERT, "run_orig"), orig)
B = answers(path.join(PERT, "run_pert"), pert)
reported = set(json.load(open(REPORTED))["systems"])
assert reported <= set(A) & set(B), sorted(reported - (set(A) & set(B)))
both = sorted(reported)
print("systems the paper reports:", len(both), "; left out:", sorted((set(A) | set(B)) - reported))
for name, ans, sample in (("original", A, orig), ("rewritten", B, pert)):
    rows = []
    for s in both:
        if s in LOCAL:
            rows.append({"system": s, "meta": {"local_zone": "Europe/Zurich"}})
        rows += [{"system": s, "id": rid(r["row_id"]), "answer": ans[s][r["row_id"]]} for r in sample]
    write(f"messy_datetimes_answers_contamination_{name}.jsonl.gz", rows)
