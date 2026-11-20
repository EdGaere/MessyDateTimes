"""Reproduce the ambiguous verb's multinomial draw (same rows, order, seed) with each pool row's lang tag;
assert the per-input draws equal sample.jsonl's; write {input: {lang: draws}}."""
import json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, pyarrow.parquet as pq
sys.path.insert(0, sys.argv[1])            # the artefact src the sample was drawn with
from messy_datetimes.rules import is_sentinel, system_input
from messy_datetimes.rebuild.pool import is_trimmed_canonical
from messy_datetimes.tiers import read_tier
build = Path(sys.argv[2]); out = Path(sys.argv[3]); data = sys.argv[4]
meta = json.load(open(out / "sample.json"))
fam = {json.loads(l)["sk_id"] for l in open(build / "families_full.jsonl")} if (build / "families_full.jsonl").exists() else None
rows = []
for r in pq.read_table(build / "pool_full.parquet", columns=["value", "sk_id", "n_occ", "dm_ambiguous", "lang"]).to_pylist():
    if not r["dm_ambiguous"] or (fam is not None and r["sk_id"] not in fam) or is_trimmed_canonical(r["value"]):
        continue
    s = system_input(r["value"])
    if is_sentinel(s):
        continue
    rows.append(("pool_dm_ambiguous", r["value"], s, float(r["n_occ"]), r["lang"] or ""))
for r in read_tier(meta["tier"], data):
    if r.get("excluded") == "order_ambiguous":
        rows.append(("scorer_order_ambiguous", r["value"], r["input"], float(r["records"] or 0), r.get("lang") or ""))
rows.sort(key=lambda r: (r[0], r[1]))
w = np.array([r[3] for r in rows]); draws = np.random.default_rng(meta["sample"]["seed"]).multinomial(meta["sample"]["records"], w / w.sum())
by = defaultdict(Counter)
for r, k in zip(rows, draws):
    if k:
        by[r[2]][r[4]] += int(k)
want = {json.loads(l)["input"]: json.loads(l)["draws"] for l in open(out / "sample.jsonl")}
got = {i: sum(c.values()) for i, c in by.items() if i in want}
assert got == want, ("draw mismatch", sum(got.values()), sum(want.values()))
json.dump({i: dict(by[i]) for i in want}, open(out / "lang_draws.json", "w"), ensure_ascii=False)
print("reproduced", len(want), "strings", sum(want.values()), "draws; frame rows", len(rows), "w", w.sum())
