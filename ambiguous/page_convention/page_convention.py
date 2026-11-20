"""X: on pages whose language tag settles a convention (score_amb.py's rule of 11-13), the share of records each table
row answers in the other reading (silently wrong), in the page's (right), no answer, misread; bootstrap 2,000 over records."""
import csv, json, sys
from collections import Counter, defaultdict
import numpy as np
D = sys.argv[1]
DAY_FIRST = {"de", "fr", "es", "it", "pt", "ru", "pl", "nl", "tr", "cs", "sk", "hu", "ro", "bg", "uk", "el", "sv", "da",
             "fi", "nb", "no", "hr", "sr", "sl", "lt", "lv", "et", "id", "vi", "he", "ar", "fa", "en-gb", "en-au", "en-in"}
def convention(lang):                      # verbatim from review_20261118/bench/amb/score_amb.py
    l = (lang or "").lower().replace("_", "-")
    if l == "en-us":
        return "month_first"
    if l in DAY_FIRST or l.split("-")[0] in DAY_FIRST - {"en"}:
        return "day_first"
    return None
lang = json.load(open(f"{D}/lang_draws.json"))
lang = {i: c for i, c in lang.items() if i in {json.loads(l)["input"] for l in open(f"{D}/sample.jsonl")}}
conv = {i: Counter() for i in lang}
for i, c in lang.items():
    for l, k in c.items():
        conv[i][convention(l)] += k
rows = defaultdict(dict)
for r in csv.DictReader(open(f"{D}/results.csv")):
    if r["system"] == r["table_row"]:
        rows[r["system"]][r["input"]] = r
sys0 = next(iter(rows.values()))
units = [(i, c, k) for i, cc in conv.items() for c, k in cc.items() if sys0[i]["reason"] == "day_month"]
tot = sum(k for *_, k in units)
print(f"day_month draws {tot}; two_digit_year draws left aside {sum(sum(c.values()) for i, c in conv.items() if sys0[i]['reason'] != 'day_month')}")
for c in ("day_first", "month_first", None):
    print(f"  page convention {c}: {sum(k for _, cc, k in units if cc == c)} draws")
settled = [(i, c, k) for i, c, k in units if c]
w = np.array([k for *_, k in settled], float)
reps = np.random.default_rng(20261126).multinomial(int(w.sum()), w / w.sum(), size=2000)
def outcome(r, c):
    k = r["class"]
    if k.startswith("no_answer"): return "none"
    if k == "misread": return "misread"
    return "right" if k == f"silent_{c}" else "wrong"
res = {}
for s, rr in rows.items():
    o = {}
    for sub in ("all", "day_first", "month_first"):
        m = np.array([1.0 if sub == "all" or c == sub else 0.0 for _, c, _ in settled])
        o[sub] = {}
        for kind in ("wrong", "right", "none", "misread"):
            ind = np.array([outcome(rr[i], c) == kind for i, c, _ in settled], float) * m
            pt = 100 * (ind @ w) / (m @ w)
            b = 100 * (reps @ ind) / (reps @ m)
            o[sub][kind] = (round(pt, 1), round(float(np.percentile(b, 2.5)), 1), round(float(np.percentile(b, 97.5)), 1))
    res[s] = o
json.dump(res, open(f"{D}/page_convention.json", "w"), indent=1)
print(f"{'table row':28s} | day-first pages: wrong  right  none | en-US pages: wrong right | settled: wrong [95% CI]")
for s, o in sorted(res.items(), key=lambda kv: -kv[1]["all"]["wrong"][0]):
    d, m, a = o["day_first"], o["month_first"], o["all"]
    print(f"{s:28s} | {d['wrong'][0]:5.1f} {d['right'][0]:5.1f} {d['none'][0]:5.1f} | {m['wrong'][0]:5.1f} {m['right'][0]:5.1f} | {a['wrong'][0]:5.1f} [{a['wrong'][1]}, {a['wrong'][2]}]  right {a['right'][0]:5.1f}")
