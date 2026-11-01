"""
gate_jvm.py: run ParserBench in gate mode for one JVM parser and compare with the Table 2 predictions.
Each observation is replayed with its recorded time (Europe/Zurich) as the parser's reference date.

edward | 2026-10-03
"""
import json, subprocess, sys
from base64 import b64encode
from datetime import datetime
from zoneinfo import ZoneInfo

parser, java, cp = sys.argv[1], sys.argv[2], sys.argv[3]
extra = sys.argv[4:]
rows = [json.loads(l) for l in open("gate.jsonl")]
stored = {}
for k in range(1, 11):
    for i, r in enumerate(json.load(open(f"vldb-translation-roster-1-10-{k}/translation/{parser}/all_results.json"))):
        stored[(k, i + 1)] = r
with open(f"gate_{parser}.b64", "w") as b, open(f"gate_{parser}.refms", "w") as t:
    for r in rows:
        s = stored[(r["run"], r["obs"])]
        assert s["input"] == r["input"]
        b.write(b64encode(r["input"].encode()).decode() + "\n")
        t.write(str(int(datetime.fromisoformat(s["dt"]).replace(tzinfo=ZoneInfo("Europe/Zurich")).timestamp() * 1000)) + "\n")
subprocess.run([java, *extra, "-cp", cp, "ParserBench", "gate", parser, f"gate_{parser}.b64", f"gate_{parser}.refms",
                f"gate_{parser}.out"], check=True, stderr=subprocess.DEVNULL)
got = [l.rstrip("\n") for l in open(f"gate_{parser}.out", encoding="utf-8")]
same, diffs = 0, []
for r, g in zip(rows, got):
    s = stored[(r["run"], r["obs"])]
    g = None if g == "None" else g
    ok = g == s["prediction"]
    same += ok
    if not ok and len(diffs) < 5:
        diffs.append({"run": r["run"], "obs": r["obs"], "input": r["input"], "table2": s["prediction"], "bench": g})
print(json.dumps({"parser": parser, "instances": len(rows), "identical": same, "diffs": diffs}, ensure_ascii=False))
