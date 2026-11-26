"""
The paper's paragraph "Strings" (section "Grouping into formats and families"), measured on a tier: `score --strings`.

The paragraph: each distinct string is kept as published, with no Unicode normalization (NFC, NFKC, NFKD), case folding
or transliteration; N-Quads escapes are decoded, a line break or tab inside a value stays as the characters \\n or \\t,
and spaces and such escapes at either end are trimmed; every system reads this trimmed string (a row's `input`), with
no further cleaning.

For each clause, the rows the clause touches (EFFECTS) and:

    every tier      rows and records touched (a row's `records`: the string's records in the pool)
    scored tiers    their share of each task's weight (the scorer's design weights, each task summing to 1) and over
    (silver, gold)  both tasks at each task's share of the pool's records; with answers, each system's weighted accuracy
                    on the touched rows and on the task's other rows, and the touched rows' share of its lost weight
                    (score()'s own verdicts: no system is run)

and, per transformation the paragraph declines (MERGES), how many distinct strings it would merge: the tier's rows are
its distinct values as published; trimming merges values into the strings the systems read, and each normalization
merges those further. On bronze these are the pool's counts (section "Grouping into formats and families": the distinct strings).

A comparison of touched rows with other rows compares different strings: a gap is an association, not the effect of
normalizing. What does bound an effect: a transformation can change a system's score only on the rows it changes, so
the touched weight bounds the change of any score.

Transliteration has no single definition: the effects count the strings with a non-ASCII character (what any
transliteration touches), split by kind; its merge count removes combining marks after NFKD (Latin diacritics only,
other scripts unchanged), a lower bound. The N-Quads source is not in the benchmark: the effect counts the strings
holding a double quote, which N-Quads always writes escaped.
"""
import hashlib
import re
import statistics
import sys
import unicodedata
from array import array
from typing import Dict, List

ESCAPE = re.compile(r"\\(.)", re.S)       # value and input write LF, TAB, CR and backslash as two-character escapes
HTML_ENTITY = re.compile(r"&(?:#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]{1,31});")
NON_ASCII_KINDS = ("letter, non-Latin script", "letter, Latin with a diacritic or ligature", "digit, non-ASCII",
                   "combining mark", "space, non-ASCII", "punctuation or symbol, non-ASCII")


def escapes(s: str) -> list:
    """the character after each backslash escape, read left to right (\\\\n is a backslash and an n, not a line feed)"""
    return ESCAPE.findall(s)


def trimmed_escape(value: str, inp: str) -> bool:
    """the value lost an escape (\\n \\r \\t) at an end, not only spaces"""
    return value != inp and value.strip(" ") != inp


def non_ascii_kinds(s: str) -> set:
    kinds = set()
    for c in s:
        if ord(c) < 128:
            continue
        cat, name = unicodedata.category(c), unicodedata.name(c, "")
        if cat.startswith("L"):
            kinds.add("letter, Latin with a diacritic or ligature" if name.startswith("LATIN") else "letter, non-Latin script")
        elif cat == "Nd":
            kinds.add("digit, non-ASCII")
        elif cat.startswith("M"):
            kinds.add("combining mark")
        elif cat.startswith("Z"):
            kinds.add("space, non-ASCII")
        else:
            kinds.add("punctuation or symbol, non-ASCII")
    return kinds


def ascii_fold(s: str) -> str:
    """NFKD with the combining marks removed: the transliteration of Latin diacritics only (a lower bound)"""
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.category(c).startswith("M"))


def _kind(k):
    return lambda v, s: k in non_ascii_kinds(s)


# effect -> (the paragraph's clause, predicate on (value, input)); a name indented by two spaces splits the one above
EFFECTS = {
    "trimmed at either end": ("spaces and such escapes at either end are trimmed", lambda v, s: v != s),
    "  trimmed: spaces only": ("", lambda v, s: v != s and not trimmed_escape(v, s)),
    "  trimmed: an escape (\\n \\r \\t) at an end": ("", trimmed_escape),
    "inner \\n, \\r or \\t kept as two characters": ("a line break or tab inside a value stays as \\n or \\t",
                                                     lambda v, s: any(e in "nrt" for e in escapes(s))),
    "  inner \\n": ("", lambda v, s: "n" in escapes(s)),
    "  inner \\t": ("", lambda v, s: "t" in escapes(s)),
    "  inner \\r": ("", lambda v, s: "r" in escapes(s)),
    "inner backslash kept as \\\\": ("the escape of a backslash", lambda v, s: "\\" in escapes(s)),
    "double quote (written \\\" in N-Quads)": ("N-Quads escapes are decoded", lambda v, s: '"' in s),
    "NFC changes the string": ("no Unicode normalization (NFC)", lambda v, s: unicodedata.normalize("NFC", s) != s),
    "NFKC changes the string": ("no Unicode normalization (NFKC)", lambda v, s: unicodedata.normalize("NFKC", s) != s),
    "NFKD changes the string": ("no Unicode normalization (NFKD)", lambda v, s: unicodedata.normalize("NFKD", s) != s),
    "case folding changes the string": ("no case folding", lambda v, s: s.casefold() != s),
    "non-ASCII character (transliteration)": ("no transliteration", lambda v, s: any(ord(c) > 127 for c in s)),
    **{f"  {k}": ("", _kind(k)) for k in NON_ASCII_KINDS},
    "Unicode space other than U+0020": ("no further cleaning",
                                        lambda v, s: any(unicodedata.category(c) == "Zs" and c != " " for c in s)),
    "format or control character (Cf, Cc)": ("no further cleaning",
                                             lambda v, s: any(unicodedata.category(c) in ("Cf", "Cc") for c in s)),
    "two or more consecutive spaces": ("no further cleaning", lambda v, s: "  " in s),
    "HTML entity": ("no further cleaning", lambda v, s: bool(HTML_ENTITY.search(s))),
    "replacement character U+FFFD (mojibake)": ("no further cleaning", lambda v, s: "�" in s),
}

# a declined transformation -> its key of an input (trimming: the input itself, the key of a value)
MERGES = {
    "trimming": lambda s: s,
    "NFC": lambda s: unicodedata.normalize("NFC", s),
    "NFKC": lambda s: unicodedata.normalize("NFKC", s),
    "NFKD": lambda s: unicodedata.normalize("NFKD", s),
    "case folding": lambda s: s.casefold(),
    "NFKC and case folding": lambda s: unicodedata.normalize("NFKC", s).casefold(),
    "transliteration (Latin diacritics)": ascii_fold,
}


def _h64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode("utf-8", "surrogatepass"), digest_size=8).digest(), "little",
                          signed=True)


def counts(rows) -> Dict:
    """
    :param rows: a tier's rows (any tier; read once, so a generator of bronze's 2.7m rows is fine)
    :return: {"values", "records", "effects": {effect: {rows, rows_share, records, records_share}},
        "merges": {transformation: {distinct, merged_away, merged_away_share, rows_merged, records_merged_share}}}:
        trimming's distinct is the count of distinct inputs (the strings the systems read); every other
        transformation's merged_away counts what it merges beyond trimming
    """
    import numpy as np
    n, rec = 0, array("d")
    hit = {e: 0 for e in EFFECTS}
    hit_rec = {e: 0.0 for e in EFFECTS}
    keys = {m: array("q") for m in MERGES}
    labels = array("q")                          # the label of each value (hashed), for the copies that disagree
    for r in rows:
        v, s, w = r["value"], r["input"], float(r.get("records") or 0.0)
        n += 1
        rec.append(w)
        for e, (_, f) in EFFECTS.items():
            if f(v, s):
                hit[e] += 1
                hit_rec[e] += w
        for m, f in MERGES.items():
            keys[m].append(_h64(f(s)))
        labels.append(_h64(str(r.get("label"))))
        if n % 500000 == 0:
            print(f"strings: {n:,} rows read", file=sys.stderr)
    rec = np.frombuffer(rec, dtype=float) if n else np.zeros(0)
    total = float(rec.sum())
    out = {"values": n, "records": total,
           "effects": {e.strip(): {"rows": hit[e], "rows_share": hit[e] / n if n else None, "records": hit_rec[e],
                                   "records_share": hit_rec[e] / total if total else None} for e in EFFECTS},
           "merges": {}}
    _, inp = np.unique(np.frombuffer(keys["trimming"], dtype=np.int64), return_inverse=True)
    n_inputs = int(inp.max() + 1) if n else 0
    for m in MERGES:
        u, inv, c = np.unique(np.frombuffer(keys[m], dtype=np.int64), return_inverse=True, return_counts=True)
        if m == "trimming":
            merged = c[inv] > 1                       # values sharing their input with another value
            base = n
        else:
            pair = np.unique(np.stack([inv.ravel(), inp.ravel()], axis=1), axis=0)
            merged = (np.bincount(pair[:, 0], minlength=len(u)) > 1)[inv]      # inputs sharing their key
            base = n_inputs
        out["merges"][m] = {"distinct": int(len(u)), "merged_away": int(base - len(u)),
                            "merged_away_share": (base - len(u)) / base if base else None,
                            "rows_merged": int(merged.sum()),
                            "records_merged_share": float(rec[merged.ravel()].sum() / total) if total else None}
    # the copies: values that trim to the same string were each labelled apart (bronze: Gemma read every value); a
    # string whose copies carry different labels is a disagreement of the labeller with itself
    if n:
        multi = np.bincount(inp.ravel(), minlength=n_inputs) > 1                         # per input
        pair = np.unique(np.stack([inp.ravel(), np.frombuffer(labels, dtype=np.int64)], axis=1), axis=0)
        differ = np.bincount(pair[:, 0], minlength=n_inputs) > 1                          # per input
        rec_in = np.bincount(inp.ravel(), weights=rec, minlength=n_inputs)
        out["copies"] = {"strings_with_copies": int(multi.sum()), "labels_differ": int(differ.sum()),
                         "labels_differ_share": float(differ.sum() / multi.sum()) if multi.sum() else None,
                         "labels_differ_records_share": float(rec_in[differ].sum() / total) if total else None}
    return out


def scored(rows: List[dict], systems: Dict, allow_missing: bool = False, n_examples: int = 3) -> Dict:
    """
    the touched rows' weight on a scored tier (silver, gold) and, with systems, the accuracy on them
    :param rows: the tier's rows
    :param systems: load_answers() (may be empty)
    """
    import numpy as np
    from messy_datetimes.verbs.score import TASKS, design, score, task_share
    rows = sorted(rows, key=lambda r: r.get("sample_row_id") or 0)
    for k, r in enumerate(rows):
        r["_k"] = k
    rs, weight, _ = design(rows, False)
    share = task_share()
    hit = {e: [r for r in rs if f(r["value"], r["input"])] for e, (_, f) in EFFECTS.items()}
    out = {"scored_rows": len(rs), "scored_by_task": {t: sum(r["task"] == t for r in rs) for t in TASKS},
           "task_share": share, "effects": {}}
    for e, xs in hit.items():
        w = {t: sum(weight[r["_k"]] for r in xs if r["task"] == t) for t in TASKS}
        out["effects"][e.strip()] = {
            "clause": EFFECTS[e][0], "rows": len(xs), "rows_by_task": {t: sum(r["task"] == t for r in xs) for t in TASKS},
            "weight": w, "weight_both": sum(share[t] * w[t] for t in TASKS),
            "examples": [{"value": r["value"], "input": r["input"], "label": r["label"], "task": r["task"],
                          "weight": weight[r["_k"]]} for r in sorted(xs, key=lambda r: -weight[r["_k"]])[:n_examples]]}
    if not systems:
        return out
    verdict = {}

    class Collect:                              # score(dump=...) writes one JSON line per (system, row)
        def write(self, line):
            import json
            o = json.loads(line)
            verdict[(o["system"], o["id"], o["input"])] = o["correct"]

    score(rows, systems, allow_missing=allow_missing, dump=Collect())
    names = sorted(systems)
    w = np.array([weight[r["_k"]] for r in rs])
    ok = np.array([[verdict[(s, r["id"], r["input"])] for r in rs] for s in names], dtype=float)   # system x row
    in_task = {t: np.array([r["task"] == t for r in rs]) for t in TASKS}
    lost = {t: ((1 - ok) * (w * in_task[t])).sum(axis=1) for t in TASKS}
    out["accuracy"] = {}
    for e, xs in hit.items():
        ks = {r["_k"] for r in xs}
        touched = np.array([r["_k"] in ks for r in rs])
        per = {s: {} for s in names}
        for t in TASKS:
            m_in, m_out = touched & in_task[t], ~touched & in_task[t]
            w_in, w_out = (w * m_in).sum(), (w * m_out).sum()
            a_in = (ok * (w * m_in)).sum(axis=1) / w_in if w_in else None
            a_out = (ok * (w * m_out)).sum(axis=1) / w_out if w_out else None
            l_in = ((1 - ok) * (w * m_in)).sum(axis=1)
            for j, s in enumerate(names):
                per[s][t] = {"acc_touched": None if a_in is None else float(a_in[j]),
                             "acc_other": None if a_out is None else float(a_out[j]),
                             "lost_share_touched": float(l_in[j] / lost[t][j]) if lost[t][j] else None}
        out["accuracy"][e.strip()] = per
    return out


def pct(x):
    return "" if x is None else f"{100 * x:.2f}"


def report(res: Dict, show: List[str] = (), out=sys.stdout):
    top = {e.strip() for e in EFFECTS if not e.startswith(" ")}
    ind = lambda e: e if e in top else "  " + e
    c = res["counts"]
    print(f"{c['values']:,} rows (distinct values as published), {c['records']:,.0f} records", file=out)
    print(f"\n{'effect':52s} {'rows':>9s} {'% rows':>7s} {'% records':>9s}", file=out)
    for e, d in c["effects"].items():
        print(f"{ind(e):52s} {d['rows']:9,d} {pct(d['rows_share']):>7s} {pct(d['records_share']):>9s}", file=out)
    print(f"\n{'declined transformation':36s} {'distinct after':>14s} {'merged away':>11s} {'%':>6s} "
          f"{'rows merged':>11s} {'% records':>9s}   (trimming: of the values; the others: of the trimmed strings)", file=out)
    for m, d in c["merges"].items():
        print(f"{m:36s} {d['distinct']:14,d} {d['merged_away']:11,d} {pct(d['merged_away_share']):>6s} "
              f"{d['rows_merged']:11,d} {pct(d['records_merged_share']):>9s}", file=out)
    if "copies" in c:
        d = c["copies"]
        print(f"\nstrings with more than one value (copies): {d['strings_with_copies']:,}; their copies' labels differ for "
              f"{d['labels_differ']:,} ({pct(d['labels_differ_share'])}%), {pct(d['labels_differ_records_share'])}% of the "
              "records", file=out)
    if "scored" not in res:
        return
    t = res["scored"]
    print(f"\nscored rows {t['scored_rows']:,} ({', '.join(f'{k} {v:,}' for k, v in t['scored_by_task'].items())}); "
          f"both tasks at {', '.join(f'{k} {100 * v:.1f}%' for k, v in t['task_share'].items())}", file=out)
    print(f"\n{'effect: share of the weight touched':52s} {'rows':>6s} {'parsing %':>9s} {'abst. %':>8s} {'both %':>7s}",
          file=out)
    for e, d in t["effects"].items():
        print(f"{ind(e):52s} {d['rows']:6d} {pct(d['weight']['parsing']):>9s} {pct(d['weight']['abstention']):>8s} "
              f"{pct(d['weight_both']):>7s}", file=out)
    print("\nheaviest touched rows (value => input as a system reads it -> label):", file=out)
    for e, d in t["effects"].items():
        if d["examples"]:
            print(f"  {e}: " + "; ".join((f"{x['value']!r} => " if x["value"] != x["input"] else "")
                                         + f"{x['input']!r} -> {x['label']}" for x in d["examples"]), file=out)
    if "accuracy" not in t:
        return
    print("\naccuracy on the touched rows and on the task's other rows, and the touched rows' share of the lost weight"
          " (median over systems; a language-model run's name holds '__')", file=out)
    for e, per in t["accuracy"].items():
        for task in t["scored_by_task"]:
            for group, keep in (("parsers", lambda s: "__" not in s), ("model runs", lambda s: "__" in s)):
                vals = [v[task] for s, v in per.items() if keep(s) and v[task]["acc_touched"] is not None]
                if not vals:
                    continue
                med = lambda f: statistics.median([v[f] for v in vals if v[f] is not None] or [None]) \
                    if any(v[f] is not None for v in vals) else None
                print(f"  {ind(e):52s} {task:10s} {len(vals):3d} {group:10s} touched {pct(med('acc_touched')):>6s}  "
                      f"other {pct(med('acc_other')):>6s}  lost share {pct(med('lost_share_touched')):>6s}", file=out)
            for s in show:
                v = per.get(s, {}).get(task)
                if v and v["acc_touched"] is not None:
                    print(f"  {'':52s} {task:10s} {s[:48]:48s} touched {pct(v['acc_touched']):>6s}  other "
                          f"{pct(v['acc_other']):>6s}  lost share {pct(v['lost_share_touched']):>6s}", file=out)
