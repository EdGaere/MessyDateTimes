"""
make_readings_by_input.py: the sample rounds' second readings and hand checks by input string, as the paper's scorer
builds claude_by_input and hand_by_input (its default files), for label --labels-by-input
(wdc_2024-12_sample_readings_by_input.jsonl.gz before tools/filter_rebuild_files.py).

    python tools/make_readings_by_input.py <bench_full dir> <out .jsonl.gz>
"""
import gzip, json, sys
from os import path
D, OUT = sys.argv[1], sys.argv[2]
rows = {}
for cf, af in zip("reference_claude.jsonl,reference_claude_skel.jsonl,reference_claude2.jsonl".split(","),
                  "adjudicate.jsonl,adjudicate_skel.jsonl,adjudicate2.jsonl".split(",")):
    if path.exists(path.join(D, cf)):
        inputs = {r["row_id"]: r["input"] for r in map(json.loads, open(path.join(D, af)))}
        for r in map(json.loads, open(path.join(D, cf))):
            if "answer" in r:
                rows[inputs[r["row_id"]]] = {"input": inputs[r["row_id"]], "label": r["answer"], "source": "claude"}
n_claude = len(rows)
for r in map(json.loads, open(path.join(D, "reference_hand.jsonl"))):
    rows[r["input"]] = {"input": r["input"], "label": r["answer"], "source": "hand"}
with gzip.open(OUT, "wt", encoding="utf-8", compresslevel=9) as f:
    for r in rows.values():
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(n_claude, "second readings,", len(rows) - n_claude, "hand checks (new inputs);", len(rows), "rows")
