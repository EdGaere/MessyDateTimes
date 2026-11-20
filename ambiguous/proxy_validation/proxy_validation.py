# proxy_validation.py (2026-11-20, claude): does a page's language tag indicate the day-month order of its numeric dates?
# Over the pool's values that are NOT order-ambiguous, written as  a<sep>b<sep>YYYY  with one of a, b above 12 (so the
# order is visible), count records written day first (a > 12) and month first (b > 12), per language group, using the
# same per-string tag (most common tag) and the same convention map as page_convention.py. Also reconciles the counts of
# order-ambiguous records: the pool flag (Table 3) against the experiment's day/month-ambiguous records.
#   python proxy_validation.py <artifact/src> <pool build dir> <out dir>
import csv, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import pyarrow.parquet as pq
sys.path.insert(0, sys.argv[1])
from messy_datetimes.rules import is_sentinel, system_input
from messy_datetimes.rebuild.pool import is_trimmed_canonical
from messy_datetimes import ambiguity
DAY_FIRST = {"de", "fr", "es", "it", "pt", "ru", "pl", "nl", "tr", "cs", "sk", "hu", "ro", "bg", "uk", "el", "sv", "da",
             "fi", "nb", "no", "hr", "sr", "sl", "lt", "lv", "et", "id", "vi", "he", "ar", "fa", "en-gb", "en-au", "en-in"}
def convention(lang):                      # verbatim from page_convention.py / score_amb.py
    l = (lang or "").lower().replace("_", "-")
    if l == "en-us": return "month_first"
    if l in DAY_FIRST or l.split("-")[0] in DAY_FIRST - {"en"}: return "day_first"
    return None
def group(lang):                           # the row of the validation table a tag counts under
    l = (lang or "").lower().replace("_", "-")
    conv = convention(l)
    if conv == "month_first": return "en-us", conv
    if conv == "day_first": return (l if l in DAY_FIRST else l.split("-")[0]), conv
    if l.split("-")[0] == "en": return "en (other)", None
    return "other or none", None
# a date written with a 4-digit year last; the first two fields 1-2 digits, the same separator twice
VISIBLE = re.compile(r"(?<![\d./\-])(\d{1,2})([./\-])\s?(\d{1,2})\2\s?(\d{4})(?![\d./\-])")
build, out = Path(sys.argv[2]), Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
fam = {json.loads(l)["sk_id"] for l in open(build / "families_full.jsonl")}
rec = defaultdict(Counter); strings = defaultdict(Counter)
amb = Counter()                            # reconciliation of the order-ambiguous records
for batch in pq.ParquetFile(build / "pool_full.parquet").iter_batches(columns=["value", "sk_id", "n_occ", "dm_ambiguous", "lang"]):
    for r in batch.to_pylist():
        if r["dm_ambiguous"]:
            amb["flag_all"] += r["n_occ"]
            if r["sk_id"] not in fam: amb["flag_no_family"] += r["n_occ"]; continue
            if is_trimmed_canonical(r["value"]): amb["flag_trimmed_canonical"] += r["n_occ"]; continue
            s = system_input(r["value"])
            if is_sentinel(s): amb["flag_sentinel"] += r["n_occ"]; continue
            rd = ambiguity.readings(s)
            reason = "two_digit_year" if "year_first" in rd else "day_month" if len(set(rd.values())) >= 2 else "not_ambiguous_by_rule"
            amb["reason_" + reason] += r["n_occ"]
            conv = convention(r["lang"])
            amb[f"conv_{reason}_{conv}"] += r["n_occ"]
            continue
        m = VISIBLE.search(r["value"])
        if not m or len(VISIBLE.findall(r["value"])) != 1: continue
        a, b = int(m.group(1)), int(m.group(3))
        if not (1 <= a <= 31 and 1 <= b <= 31) or (a > 12) == (b > 12): continue
        g = group(r["lang"])
        k = "day_first" if a > 12 else "month_first"
        rec[g][k] += r["n_occ"]; strings[g][k] += 1
rows = []
for (g, conv), c in sorted(rec.items(), key=lambda kv: -sum(kv[1].values())):
    n = c["day_first"] + c["month_first"]
    agree = None if conv is None else 100 * c[conv] / n
    rows.append({"group": g, "convention": conv or "", "records": round(n), "strings": sum(strings[(g, conv)].values()),
                 "day_first_pct": round(100 * c["day_first"] / n, 2), "month_first_pct": round(100 * c["month_first"] / n, 2),
                 "in_assumed_order_pct": "" if agree is None else round(agree, 2),
                 "pass": "" if agree is None else agree >= 95})
with open(out / "proxy_validation.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
json.dump({k: round(v, 3) for k, v in sorted(amb.items())}, open(out / "reconcile.json", "w"), indent=1)
for r in rows: print(r)
print(json.dumps({k: round(v) for k, v in sorted(amb.items())}, indent=1))
