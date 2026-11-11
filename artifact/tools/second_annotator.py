"""
second_annotator.py: a blind second annotation of the gold tier, and its agreement with the gold labels.

The gold tier's labels were checked by the authors, who saw each label and confirmed or corrected it. This tool
measures them against a reading made without the label: `sheet` draws gold strings and writes them without any label,
family, task or verdict; a second person fills in the sheet; `agree` scores the answers against the gold labels with the
benchmark's comparator. No model takes part.

    python tools/second_annotator.py sheet --gold messy_datetimes_gold.jsonl.gz --out second_annotator/ [--n 300]
        -> sheet.html   the page to annotate in a browser (answers stay in the browser; "Export" saves answers.json)
           sheet.csv    the same strings as n,id,input,answer,note for those who prefer a table (import every column
                        as text: a spreadsheet's automatic date conversion would change both strings and answers)
           GUIDELINES.md the instructions, those of the paper's readers
    python tools/second_annotator.py agree --gold messy_datetimes_gold.jsonl.gz --answers answers.json [--out agreement/]
        -> agreement.json and disagreements.csv, and the summary on stdout

The draw is uniform without replacement over the gold strings in the benchmark (`excluded` unset), from a fixed seed,
so the sheet can be rebuilt from the released gold tier. An answer is an ISO 8601 datetime or NONE; an empty answer is
not annotated and is left out of the agreement.
"""
import argparse
import csv
import html
import json
import math
import random
import sys
from pathlib import Path

from messy_datetimes.tiers import read_jsonl
from messy_datetimes.verbs.score import correct, zone_alternatives

SEED = 20261111
GUIDELINES = """# Second annotation of MESSY DATETIMES: guidelines

Each string was published on a web page as the value of a date or time property. Write the moment the string denotes.

1. Answer in ISO 8601: `YYYY-MM-DDTHH:MM:SS` for a date and time, `YYYY-MM-DD` for a date without a time.
2. Keep a fraction of a second exactly as shown.
3. If the string shows a time zone, append it as an offset `+HH:MM` or `-HH:MM` (Z, UTC and GMT are `+00:00`; for a
   zone abbreviation, its offset on that date).
4. If the string does not give a complete calendar date (day, month and year), answer `NONE`.
5. Add nothing the string does not state: no time for a date alone, no zone where none is written.
6. Read the string alone. Do not use a parsing library or a language model. A dictionary or a calendar is fine for a
   month name or a script you do not read; if you cannot read a string, leave the answer empty and say so in the note.
7. Use the note for any doubt: a second possible reading, a string that looks broken.

Some strings are mangled by the template that printed them. The benchmark reads them by these conventions:

| Case | Convention | Example |
|---|---|---|
| the hour printed twice | read as written | `2024-11-1T04-04-00-00` is `2024-11-01T04:04:00+00:00` |
| a Z before an offset | drop the Z | `2024-10-24T10:00Z-5` is `2024-10-24T10:00:00-05:00` |
| a year then four digits | year, month, day | `2021-0420` is `2021-04-20` |
| a month name where the minutes belong | the date alone | `2024-11-23CET00:Nov` is `2024-11-23` |
| a zone on a string with no clock time | the date alone | `Thu, 19 Dec 2019GMT` is `2019-12-19` |
| a doubled sign before the offset | one minus | `2000-02-03T00:10:00--500` is `2000-02-03T00:10:00-05:00` |

Spaces at either end of a string are not part of it. `\\n`, `\\t` and `\\r` inside a string are a line feed, a tab and
a carriage return as the page stored them.
"""
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>MESSY DATETIMES: second annotation</title>
<style>
body{font:15px/1.45 system-ui,sans-serif;max-width:60rem;margin:1rem auto;padding:0 1rem;color:#111;background:#fff}
pre.g{white-space:pre-wrap;background:#f4f4f4;padding:.8rem;border-radius:6px;font-size:13px}
.r{display:grid;grid-template-columns:3rem 1fr;gap:.2rem .6rem;padding:.55rem 0;border-top:1px solid #ddd}
.r.done{background:#f3faf3}.n{color:#666;text-align:right}
.s{font:16px ui-monospace,monospace;white-space:pre-wrap;word-break:break-all;background:#fffbe6;padding:.15rem .3rem}
input[type=text]{font:15px ui-monospace,monospace;padding:.25rem;width:19rem;max-width:100%}
input.note{width:24rem;font-family:inherit}button{font:inherit;padding:.25rem .7rem;margin-right:.4rem}
#bar{position:sticky;top:0;background:#fff;padding:.5rem 0;border-bottom:2px solid #333;z-index:1}
.bad{outline:2px solid #c33}
</style></head><body>
<h1>MESSY DATETIMES: second annotation</h1>
<details open><summary>Guidelines</summary><pre class="g">__GUIDE__</pre></details>
<div id="bar"><span id="count"></span> &nbsp;
<button id="exp">Export answers.json</button><button id="next">Next unanswered</button>
<label>Annotator <input type="text" id="who" style="width:10rem"></label></div>
<div id="rows"></div>
<script>
const ROWS = __ROWS__, KEY = "messy-datetimes-second-annotator-__SEED__-" + ROWS.length;
const ISO = /^(NONE|\\d{4}-\\d{2}-\\d{2}(T\\d{2}:\\d{2}:\\d{2}(\\.\\d+)?(Z|[+-]\\d{2}:\\d{2})?)?)$/;
let A = {};
try { A = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(A)); } catch (e) {} count(); };
const box = document.getElementById("rows"), who = document.getElementById("who");
who.value = A._who || ""; who.oninput = () => { A._who = who.value; save(); };
function count() {
  const n = ROWS.filter(r => (A[r.id] || {}).answer).length;
  document.getElementById("count").textContent = n + " of " + ROWS.length + " answered";
}
for (const r of ROWS) {
  const d = document.createElement("div"); d.className = "r"; d.id = "r" + r.n;
  const s = document.createElement("div"); s.className = "s"; s.textContent = r.input;
  const a = document.createElement("input"); a.type = "text"; a.placeholder = "YYYY-MM-DDTHH:MM:SS+HH:MM or NONE";
  const t = document.createElement("input"); t.type = "text"; t.className = "note"; t.placeholder = "note";
  const b = document.createElement("button"); b.textContent = "NONE";
  const cur = A[r.id] || {}; a.value = cur.answer || ""; t.value = cur.note || "";
  const upd = () => {
    A[r.id] = {answer: a.value.trim(), note: t.value};
    a.classList.toggle("bad", a.value.trim() !== "" && !ISO.test(a.value.trim()));
    d.classList.toggle("done", ISO.test(a.value.trim())); save();
  };
  a.oninput = upd; t.oninput = upd; b.onclick = () => { a.value = "NONE"; upd(); };
  const n = document.createElement("div"); n.className = "n"; n.textContent = r.n;
  const w = document.createElement("div"); w.append(s, document.createElement("br"), a, " ", b, t);
  d.append(n, w); box.append(d);
  a.classList.toggle("bad", a.value.trim() !== "" && !ISO.test(a.value.trim()));
  d.classList.toggle("done", ISO.test(a.value.trim()));
}
count();
document.getElementById("next").onclick = () => {
  const r = ROWS.find(r => !(A[r.id] || {}).answer);
  if (r) document.getElementById("r" + r.n).scrollIntoView({block: "center"});
};
document.getElementById("exp").onclick = () => {
  const out = {annotator: A._who || "", seed: __SEED__, exported: new Date().toISOString(),
               answers: ROWS.map(r => ({n: r.n, id: r.id, answer: (A[r.id] || {}).answer || "", note: (A[r.id] || {}).note || ""}))};
  const u = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], {type: "application/json"}));
  const l = document.createElement("a"); l.href = u; l.download = "answers.json"; l.click(); URL.revokeObjectURL(u);
};
</script></body></html>
"""


def draw(gold, n, seed=SEED):
    """
    :param gold: the gold tier's rows
    :param n: strings to draw
    :return: [{n, id, input}] in the order drawn: nothing else of the row leaves this function
    """
    rows = sorted((r for r in gold if r["excluded"] is None), key=lambda r: r["id"])
    if len({r["id"] for r in rows}) != len(rows):
        raise SystemExit("the gold tier holds an id twice")
    if n > len(rows):
        raise SystemExit(f"{n} strings asked, the gold tier holds {len(rows)} in the benchmark")
    picked = random.Random(seed).sample(rows, n)
    return [{"n": k + 1, "id": r["id"], "input": r["input"]} for k, r in enumerate(picked)]


def sheet(a) -> int:
    rows = draw(list(read_jsonl(a.gold)), a.n, a.seed)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "GUIDELINES.md").write_text(GUIDELINES, encoding="utf-8")
    page = (PAGE.replace("__GUIDE__", html.escape(GUIDELINES)).replace("__SEED__", str(a.seed))
            .replace("__ROWS__", json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")))
    (out / "sheet.html").write_text(page, encoding="utf-8")
    with open(out / "sheet.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n", "id", "input", "answer", "note"])
        w.writerows([r["n"], r["id"], r["input"], "", ""] for r in rows)
    print(f"{len(rows)} strings without labels in {out}/sheet.html and sheet.csv (seed {a.seed})")
    return 0


def read_answers(file):
    """{id: (answer, note)} from the page's answers.json or a filled sheet.csv; empty answers left out"""
    p = Path(file)
    if p.suffix == ".json":
        rows = json.loads(p.read_text(encoding="utf-8"))["answers"]
    else:
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    return {r["id"]: (r["answer"].strip(), r.get("note") or "") for r in rows if (r.get("answer") or "").strip()}


def wilson(k, n, z=1.959964):
    if n == 0:
        return [None, None]
    p = k / n
    c, h = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [max(0.0, c - h), min(1.0, c + h)]


def agrees(row, answer):
    """the comparator on the gold label, as `score` applies it (any offset of an ambiguous zone abbreviation)"""
    a = None if answer.upper() == "NONE" else answer
    if correct(row["label"], a):
        return True
    return a is not None and any(correct(t, a) for t in zone_alternatives(row["input"], row["label"]))


def agreement(gold, answers):
    """
    :param gold: the gold tier's rows
    :param answers: read_answers()
    :return: {"annotated", "agreement": {subset: {n, agree, share, ci, share_records}}, "kappa_none", "disagreements"}
    """
    by_id = {r["id"]: r for r in gold}
    unknown = [i for i in answers if i not in by_id]
    if unknown:
        raise SystemExit(f"{len(unknown)} answered ids are not in the gold tier (e.g. {unknown[0]})")
    rows = [(by_id[i], ans, note, agrees(by_id[i], ans)) for i, (ans, note) in answers.items()]

    def part(keep):
        sub = [x for x in rows if keep(x[0])]
        k, w = sum(x[3] for x in sub), sum(x[0]["records"] for x in sub)
        return {"n": len(sub), "agree": k, "share": k / len(sub) if sub else None, "ci": wilson(k, len(sub)),
                "share_records": sum(x[0]["records"] for x in sub if x[3]) / w if w else None}

    res = {"annotated": len(rows),
           "agreement": {"all": part(lambda r: True),
                         "label is a datetime": part(lambda r: r["label"] != "NONE"),
                         "label is NONE": part(lambda r: r["label"] == "NONE"),
                         "no convention applies": part(lambda r: not r["hard_case"]),
                         "a convention applies": part(lambda r: bool(r["hard_case"])),
                         "label corrected by the authors": part(lambda r: r.get("hand_verdict") == "corrected")}}
    # Cohen's kappa on the decision NONE against a datetime
    n = len(rows)
    if n:
        g = sum(r["label"] == "NONE" for r, *_ in rows) / n
        s = sum(a.upper() == "NONE" for _, a, *_ in rows) / n
        po = sum((r["label"] == "NONE") == (a.upper() == "NONE") for r, a, *_ in rows) / n
        pe = g * s + (1 - g) * (1 - s)
        res["kappa_none"] = None if pe == 1 else (po - pe) / (1 - pe)
    res["disagreements"] = [{"id": r["id"], "input": r["input"], "gold": r["label"], "second": a, "note": note,
                             "hard_case": r["hard_case"], "hand_verdict": r.get("hand_verdict"), "records": r["records"]}
                            for r, a, note, ok in rows if not ok]
    return res


def agree(a) -> int:
    res = agreement(list(read_jsonl(a.gold)), read_answers(a.answers))
    pc = lambda x: "    -" if x is None else f"{100 * x:5.1f}"
    print(f"{res['annotated']} strings annotated")
    print(f"{'subset':32s} {'n':>4s} {'agree':>6s} {'%':>5s} {'95% CI':>13s} {'% records':>9s}")
    for k, v in res["agreement"].items():
        print(f"{k:32s} {v['n']:4d} {v['agree']:6d} {pc(v['share'])} [{pc(v['ci'][0])},{pc(v['ci'][1])}] {pc(v['share_records']):>9s}")
    if res.get("kappa_none") is not None:
        print(f"Cohen's kappa, NONE against a datetime: {res['kappa_none']:.3f}")
    print(f"{len(res['disagreements'])} disagreements, to adjudicate by hand")
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "agreement.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        with open(out / "disagreements.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["id", "input", "gold", "second", "note", "hard_case", "hand_verdict", "records"])
            w.writeheader()
            w.writerows(res["disagreements"])
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="verb", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--gold", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--n", type=int, default=300)
    s.add_argument("--seed", type=int, default=SEED)
    g = sub.add_parser("agree")
    g.add_argument("--gold", required=True)
    g.add_argument("--answers", required=True)
    g.add_argument("--out")
    a = ap.parse_args(argv)
    return sheet(a) if a.verb == "sheet" else agree(a)


if __name__ == "__main__":
    sys.exit(main())
