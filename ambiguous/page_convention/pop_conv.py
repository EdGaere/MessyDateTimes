import json, sys
from collections import Counter
from pathlib import Path
import pyarrow.parquet as pq
sys.path.insert(0, sys.argv[1])
from messy_datetimes.rules import is_sentinel, system_input
from messy_datetimes.rebuild.pool import is_trimmed_canonical
from messy_datetimes import ambiguity
DAY_FIRST = {"de", "fr", "es", "it", "pt", "ru", "pl", "nl", "tr", "cs", "sk", "hu", "ro", "bg", "uk", "el", "sv", "da",
             "fi", "nb", "no", "hr", "sr", "sl", "lt", "lv", "et", "id", "vi", "he", "ar", "fa", "en-gb", "en-au", "en-in"}
def convention(lang):
    l = (lang or "").lower().replace("_", "-")
    if l == "en-us": return "month_first"
    if l in DAY_FIRST or l.split("-")[0] in DAY_FIRST - {"en"}: return "day_first"
    return None
build = Path(sys.argv[2])
fam = {json.loads(l)["sk_id"] for l in open(build / "families_full.jsonl")}
c = Counter(); n = Counter()
for r in pq.read_table(build / "pool_full.parquet", columns=["value", "sk_id", "n_occ", "dm_ambiguous", "lang"]).to_pylist():
    if not r["dm_ambiguous"] or r["sk_id"] not in fam or is_trimmed_canonical(r["value"]): continue
    s = system_input(r["value"])
    if is_sentinel(s): continue
    rd = ambiguity.readings(s)
    reason = "two_digit_year" if "year_first" in rd else "day_month" if len(set(rd.values())) >= 2 else "not_ambiguous_by_rule"
    c[(reason, convention(r["lang"]))] += r["n_occ"]; n[reason] += r["n_occ"]
print({k: round(v) for k, v in n.items()})
dm = {k[1]: v for k, v in c.items() if k[0] == "day_month"}
tot = sum(dm.values()); st = dm["day_first"] + dm["month_first"]
print(f"day_month records {tot:,.0f}: settled {100*st/tot:.1f}%, day-first of settled {100*dm['day_first']/st:.2f}%, en-US of settled {100*dm['month_first']/st:.2f}%")
print(f"records on day-first pages {dm['day_first']:,.0f}; en-US {dm['month_first']:,.0f}")
