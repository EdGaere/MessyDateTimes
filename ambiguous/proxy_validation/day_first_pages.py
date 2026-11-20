# day_first_pages.py (2026-11-20, claude): the narrower claim. Tags whose visible dates are at least CUT % day first
# (proxy_validation.csv); their share of the order-ambiguous records (proxy_reweight.out); and, on the sampled records
# on those pages, the share each configuration reads month first, with the expected wrong share (each record weighted by
# its tag's observed day-first share). 95% percentile intervals, 2,000 bootstrap replicates over the records.
import csv, json, re, sys
from collections import Counter, defaultdict
import numpy as np
CUT = float(sys.argv[1]) if len(sys.argv) > 1 else 98.0
# brief C1 (2026-11-20): the language models' rows: python day_first_pages.py 98 llm_results.csv llm_summary.json llm
RESULTS, SUMMARY = (sys.argv[2], sys.argv[3]) if len(sys.argv) > 3 else ("results.csv", "summary.json")
TAG = f"_{sys.argv[4]}" if len(sys.argv) > 4 else ""
D = "proxy_validation"
exec(open(f"{D}/proxy_validation.py").read().split("# a date written")[0].split("from messy_datetimes import ambiguity")[1])  # DAY_FIRST, convention, group
vis = {r["group"]: float(r["day_first_pct"]) for r in csv.DictReader(open(f"{D}/proxy_validation.csv")) if r["convention"] == "day_first"}
H = {g for g, p in vis.items() if p >= CUT}
amb = {m.group(1): int(m.group(2).replace(",", "")) for m in re.finditer(r"^  (.+?)\t([\d,]+)\tobserved", open(f"{D}/proxy_reweight.out").read(), re.M)}
tot = sum(amb.values()); hr = sum(amb.get(g, 0) for g in H)
print(f"cut-off {CUT}%: {len(H)} tags {sorted(H, key=lambda g: -amb.get(g, 0))}")
print(f"  their order-ambiguous records {hr:,} of {tot:,} = {100*hr/tot:.2f}%; the 11 largest hold {sum(sorted((amb.get(g,0) for g in H), reverse=True)[:11]):,}")
want = {json.loads(l)["input"] for l in open("sample.jsonl")}
lang = {i: c for i, c in json.load(open("page_convention/lang_draws.json")).items() if i in want}
units = [(i, g, k) for i, c in lang.items() for l, k in c.items() for g in [group(l)[0]] if g in H]
n = sum(k for *_, k in units)
print(f"  sampled records on these pages: {n} of {sum(sum(c.values()) for c in lang.values())}")
rows = defaultdict(dict); label = {}
for r in csv.DictReader(open(RESULTS)):
    if r["system"] == r["table_row"]: rows[r["system"]][r["input"]] = r["class"]
lab = {k: v["label"] for k, v in json.load(open(SUMMARY))["rows"].items()}
w = np.array([k for *_, k in units], float)
reps = np.random.default_rng(20261120).multinomial(int(w.sum()), w / w.sum(), size=2000)
out = []
for s, cls in rows.items():
    mf = np.array([cls[i] == "silent_month_first" for i, g, k in units], float)
    wrong = mf * np.array([vis[g] / 100 for i, g, k in units])
    pt = lambda x: 100 * (x * w).sum() / w.sum()
    bs = lambda x: np.percentile(100 * (reps * x).sum(1) / reps.sum(1), [2.5, 97.5])
    out.append((pt(mf), lab.get(s, s), pt(mf), *bs(mf), pt(wrong), *bs(wrong)))
for _, l, a, alo, ahi, b, blo, bhi in sorted(out, reverse=True):
    print(f"  {l:40s} month first {a:5.1f} [{alo:5.1f}, {ahi:5.1f}]   expected wrong {b:5.1f} [{blo:5.1f}, {bhi:5.1f}]")
# the intervals again, resampling strings (the records of one string move together: they share one answer)
print("  string-level bootstrap (163 strings, records as weights):")
by = defaultdict(float); gw = defaultdict(float)
for i, g, k in units: by[i] += k; gw[i] += k * vis[g] / 100
ids = sorted(by); W = np.array([by[i] for i in ids]); G = np.array([gw[i] for i in ids])
R = np.random.default_rng(20261121).integers(0, len(ids), size=(2000, len(ids)))
for s, cls in sorted(rows.items(), key=lambda kv: -sum(by[i] for i in ids if kv[1][i] == "silent_month_first")):
    mf = np.array([cls[i] == "silent_month_first" for i in ids], float)
    if not mf.any(): continue
    a = 100 * (W * mf).sum() / W.sum(); b = 100 * (G * mf).sum() / W.sum()
    ar = np.percentile(100 * (W[R] * mf[R]).sum(1) / W[R].sum(1), [2.5, 97.5]); br = np.percentile(100 * (G[R] * mf[R]).sum(1) / W[R].sum(1), [2.5, 97.5])
    print(f"  {lab.get(s, s):40s} month first {a:5.1f} [{ar[0]:5.1f}, {ar[1]:5.1f}]   expected wrong {b:5.1f} [{br[0]:5.1f}, {br[1]:5.1f}]")
# for make_ambiguous_tables.py: per table row, the month-first share on these pages (point estimate, string-level interval)
res = {"cut_off_pct": CUT, "tags": sorted(H), "records_on_these_pages": hr, "records_all": tot, "sampled_records": n,
       "sampled_strings": len(ids), "month_first_pct": {}}
for s, cls in rows.items():
    mf = np.array([cls[i] == "silent_month_first" for i in ids], float)
    ar = np.percentile(100 * (W[R] * mf[R]).sum(1) / W[R].sum(1), [2.5, 97.5])
    res["month_first_pct"][lab.get(s, s)] = [round(100 * (W * mf).sum() / W.sum(), 2), round(ar[0], 2), round(ar[1], 2)]
json.dump(res, open(f"{D}/day_first_pages_{CUT:g}{TAG}.json", "w"), indent=1)
