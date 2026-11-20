# proxy_reweight.py (2026-11-20, claude): (1) the order-ambiguous records per language group and how many of them differ in
# day and month; (2) the share of them a month-first reading gets wrong, if the group's ambiguous dates follow the order
# observed on its visible dates (proxy_validation.csv), instead of the order the tag map assumes.
import csv, re, sys
from collections import Counter
import pyarrow.parquet as pq
sys.path.insert(0, sys.argv[1])
src = open(sys.argv[3]).read()
exec(src.split("# a date written")[0].split("from messy_datetimes import ambiguity")[1])  # DAY_FIRST, convention, group
from messy_datetimes.rules import system_input
from messy_datetimes import ambiguity
obs = {r["group"]: float(r["day_first_pct"]) / 100 for r in csv.DictReader(open(sys.argv[4]))}
amb = Counter(); dm = Counter(); odd = []
for batch in pq.ParquetFile(sys.argv[2] + "/pool_full.parquet").iter_batches(columns=["value", "n_occ", "dm_ambiguous", "lang"]):
    for r in batch.to_pylist():
        if not r["dm_ambiguous"]: continue
        rd = ambiguity.readings(system_input(r["value"]))
        g = group(r["lang"])[0]
        amb[g] += r["n_occ"]
        if rd.get("day_first") and rd.get("month_first") and rd["day_first"] != rd["month_first"]: dm[g] += r["n_occ"]
        elif len(odd) < 20: odd.append((r["value"], round(r["n_occ"]), rd))
tot, totdm = sum(amb.values()), sum(dm.values())
print(f"order-ambiguous records {tot:,.0f}; day and month differ {totdm:,.0f}; other {tot-totdm:,.0f}: {odd}")
settled = [g for g in dm if g not in ("en (other)", "other or none")]
for name, gs in (("settled groups", settled), ("all groups", list(dm))):
    n = sum(dm[g] for g in gs)
    tag = sum(dm[g] for g in gs if g != "en-us" and g in settled) / n
    seen = [g for g in gs if g in obs]; ns = sum(dm[g] for g in seen)
    emp = sum(dm[g] * obs[g] for g in seen) / ns
    print(f"{name}: {n:,.0f} records; tag map day-first {100*tag:.2f}%; observed order day-first {100*emp:.2f}% "
          f"(over {ns:,.0f} records; groups without visible dates: {[(g, round(dm[g])) for g in gs if g not in obs]})")
for g in sorted(dm, key=lambda g: -dm[g]): print(f"  {g}\t{dm[g]:,.0f}\tobserved day-first {obs.get(g)}")
