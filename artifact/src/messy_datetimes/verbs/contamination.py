"""
contamination: the paper's contamination check (section 'Contamination analysis'). WDC is web data a language model
may have been trained on. Each parsing string of an earlier family sample (5,193 strings) is rewritten with another
date in exactly its own surface form (Πέμπτη, 12 Σεπτεμβρίου 2024 14:11 becomes Κυριακή, 11 Απριλίου 2032 14:11), a
value no one has published; a system that read the web values in training would score lower on the rewritten strings.
The verb scores a system's answers on both samples (the tiers contamination-original and contamination-rewritten) as
`score` does, on the parsing task, and reports each score and the shift.

    messy-datetimes contamination --answers paper                      the paper's 31 systems, as in the paper
    messy-datetimes contamination --answers paper --system dateparser-null
    messy-datetimes run --system dateparser-null --tier contamination-original --out orig.jsonl
    messy-datetimes run --system dateparser-null --tier contamination-rewritten --out rewr.jsonl
    messy-datetimes contamination --original orig.jsonl --rewritten rewr.jsonl

The two samples pair by id: row contamination-00001 of one is the rewrite of the same row of the other. A rewritten
string is labelled by the first reader's reading of it (the sample's references for the original). The rule-based
parsers serve as a control: the rewrite keeps a string's difficulty for them (the paper: at most 1.1 points).
"""
import json
import sys

from messy_datetimes.tiers import add_data_argument, read_tier

EPILOG = __doc__.split("\n\n", 1)[1]
TIERS = ("contamination-original", "contamination-rewritten")
PAPER = {"contamination-original": "messy_datetimes_answers_contamination_original.jsonl.gz",
         "contamination-rewritten": "messy_datetimes_answers_contamination_rewritten.jsonl.gz"}


def add_arguments(p):
    p.add_argument("--answers", choices=["paper"], help="the paper's own answers on both samples")
    p.add_argument("--original", action="append", help="answers file on contamination-original (repeatable)")
    p.add_argument("--rewritten", action="append", help="answers file on contamination-rewritten (repeatable)")
    p.add_argument("--system", action="append", help="report only these systems (repeatable)")
    p.add_argument("--json", help="write the scores here: per system original, rewritten, shift (fractions)")
    add_data_argument(p)


def scores(tier: str, sources: list, data: str) -> dict:
    """{system: weighted parsing score} of the answers on one sample, scored as `score` scores a tier"""
    from messy_datetimes.verbs.score import load_answers, score
    systems = load_answers(sources, data)
    res = score(list(read_tier(tier, data)), systems)
    return {s: v["weighted"] for s, v in res["tasks"]["parsing"].items()}


def main(a) -> int:
    from messy_datetimes.tiers import fetch
    if a.answers == "paper":
        if a.original or a.rewritten:
            raise SystemExit("--answers paper or --original/--rewritten, not both")
        src = {t: [str(fetch(PAPER[t], a.data))] for t in TIERS}
    elif a.original and a.rewritten:
        src = {TIERS[0]: a.original, TIERS[1]: a.rewritten}
    else:
        raise SystemExit("give --answers paper, or answers on both samples: --original and --rewritten")
    orig, rewr = (scores(t, src[t], a.data) for t in TIERS)
    names = sorted(set(orig) & set(rewr))
    if a.system:
        missing = sorted(set(a.system) - set(names))
        if missing:
            raise SystemExit(f"no answers on both samples for {', '.join(missing)}")
        names = [s for s in names if s in a.system]
    only = sorted(set(orig) ^ set(rewr))
    if only:
        print(f"answers on one sample only, left out: {', '.join(only)}", file=sys.stderr)
    out = {s: {"original": orig[s], "rewritten": rewr[s], "shift": rewr[s] - orig[s]} for s in names}
    print(f"{'system':55s} {'original':>9s} {'rewritten':>10s} {'shift':>7s}   (parsing, %)")
    for s, v in sorted(out.items(), key=lambda kv: -kv[1]["original"]):
        print(f"{s:55s} {100 * v['original']:9.1f} {100 * v['rewritten']:10.1f} {100 * v['shift']:+7.1f}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"systems": out}, f, indent=1)
    return 0
