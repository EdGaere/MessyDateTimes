"""
make_column_answers.py: messy_datetimes_answers_columns.jsonl.gz, the paper's answers on the column tier (the column
table's rows of the language models and of dateparser strict), a release file read by `score --tier <column tier>
--answers paper`. The inferrers' rows are not in it: `infer` reruns them.

    python tools/make_column_answers.py <the paper's columns/phase3 directory> <column tier .jsonl.gz> <out>

A row of a written parser is {"system", "column_id", "k", "id", "answer"} (its k values and its column's held-out strings);
a row of a system that reads one value at a time is {"system", "id", "answer"}, one per distinct held-out string.
"""
import gzip
import json
import sys
from os import path

P3, TIER, OUT = sys.argv[1:4]
held = {r["id"] for r in map(json.loads, gzip.open(TIER, "rt", encoding="utf-8")) if r["role"] == "held_out"}
n = {}
with gzip.GzipFile(OUT, "wb", compresslevel=9, mtime=0) as g:
    def write(r):
        n[r["system"]] = n.get(r["system"], 0) + 1
        g.write((json.dumps(r, ensure_ascii=False) + "\n").encode())
    for f in ("claude-haiku-5.5", "qwen3-coder-30b-a3b"):
        for l in open(path.join(P3, "applied_bwrap", f"answers_{f}.jsonl"), encoding="utf-8"):
            r = json.loads(l)
            write({k: r[k] for k in ("system", "column_id", "k", "id", "answer")})
    seen = {}
    for l in open(path.join(P3, "haiku_pv", "answers_claude-haiku-5.5_heldout.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        seen[r["id"]] = r["answer"]
    assert held <= set(seen), "held-out strings without an answer"
    for i in sorted(held):
        write({"system": "claude-haiku-5.5", "id": i, "answer": seen[i]})
    strict = {}
    for l in gzip.open(path.join(P3, "dateparser", "answers_dateparser-strict_columns.jsonl.gz"), "rt", encoding="utf-8"):
        r = json.loads(l)
        assert strict.setdefault(r["id"], r["answer"]) == r["answer"], r
    assert held <= set(strict)
    for i in sorted(held):
        write({"system": "dateparser-strict", "id": i, "answer": strict[i]})
print(n)
