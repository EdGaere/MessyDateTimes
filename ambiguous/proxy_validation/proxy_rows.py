# proxy_rows.py (2026-11-20, claude): the strings behind proxy_validation.csv: per group, the top strings of each order,
# the share of the group's records held by its 10 largest strings, and the string-level (unweighted) day-first share.
import re, sys
from collections import defaultdict
import pyarrow.parquet as pq
sys.path.insert(0, sys.argv[1])
exec(open(sys.argv[3]).read().split("# a date written")[0].split("from messy_datetimes import ambiguity")[1])  # DAY_FIRST, convention, group
VISIBLE = re.compile(r"(?<![\d./\-])(\d{1,2})([./\-])\s?(\d{1,2})\2\s?(\d{4})(?![\d./\-])")
by = defaultdict(list)
for batch in pq.ParquetFile(sys.argv[2] + "/pool_full.parquet").iter_batches(columns=["value", "n_occ", "dm_ambiguous", "lang", "n_src"]):
    for r in batch.to_pylist():
        if r["dm_ambiguous"]: continue
        m = VISIBLE.search(r["value"])
        if not m or len(VISIBLE.findall(r["value"])) != 1: continue
        a, b = int(m.group(1)), int(m.group(3))
        if not (1 <= a <= 31 and 1 <= b <= 31) or (a > 12) == (b > 12): continue
        by[group(r["lang"])[0]].append((r["n_occ"], "D" if a > 12 else "M", r["value"], r["lang"], r["n_src"]))
for g in sys.argv[4].split(","):
    rows = sorted(by[g], reverse=True); tot = sum(x[0] for x in rows)
    top10 = sum(x[0] for x in rows[:10]) / tot
    sd = sum(1 for x in rows if x[1] == "D") / len(rows)
    srcD = sum(x[4] for x in rows if x[1] == "D"); srcM = sum(x[4] for x in rows if x[1] == "M")
    print(f"== {g}: {len(rows)} strings, top-10 hold {100*top10:.1f}% of records; day-first strings {100*sd:.1f}%; sources D {srcD} M {srcM}")
    for k in "MD":
        print("  ", k, [(round(x[0]), x[2], x[3], x[4]) for x in rows if x[1] == k][:5])
