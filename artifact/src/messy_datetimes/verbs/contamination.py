"""
contamination: the paper's contamination check (section 'Contamination analysis'). WDC is web data a language model
may have been trained on. Each parsing string of a first draw of the family sample (5,193 strings, 5,082 scored) is
rewritten with another date in exactly its own surface form (Sunday, June 25, 2023 - 04:26 becomes Monday, April 21,
2031 - 04:26). A system that read the web values in training would score lower on the rewritten strings. 311 rewritten
strings turned out to be in the bronze tier, so they were published; their rows are left out of both samples, which
leaves 4,771 scored strings (1.0.18; --all keeps them, as 1.0.16 and 1.0.17 did). The verb scores a system's answers on
both samples (the tiers contamination-original and contamination-rewritten) as `score` does, on the parsing task, and
reports each score and the shift.

    messy-datetimes contamination --answers paper                      the paper's 31 systems, as in the paper
    messy-datetimes contamination --answers paper --system dateparser-null
    messy-datetimes contamination --answers paper --all                the 311 published rewrites kept
    messy-datetimes run --system dateparser-null --tier contamination-original --out orig.jsonl
    messy-datetimes run --system dateparser-null --tier contamination-rewritten --out rewr.jsonl
    messy-datetimes contamination --original orig.jsonl --rewritten rewr.jsonl

The two samples pair by id: row contamination-00001 of one is the rewrite of the same row of the other. A rewritten
string is labelled by the first reader's reading of it (the sample's references for the original). The rule-based
parsers serve as a control: the rewrite keeps a string's difficulty for them (the paper: at most 1.4 points).
"""
import json
import sys
from importlib.resources import files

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
    p.add_argument("--all", action="store_true", help="keep the rows whose rewritten string is in the benchmark")
    p.add_argument("--json", help="write the scores here: per system original, rewritten, shift (fractions)")
    add_data_argument(p)


def published_rewrites() -> set:
    """the ids of the rows whose rewritten string is in a tier of the benchmark (tools/make_contamination_overlap.py)"""
    return set(json.loads((files("messy_datetimes") / "data" / "contamination_in_benchmark.json").read_text())["ids"])


def sample(tier: str, data: str, keep_all: bool = False) -> list:
    """the rows of one sample, without the published rewrites unless keep_all; the scored rows' weights sum to 1"""
    rows = [dict(r) for r in read_tier(tier, data)]
    if keep_all:
        return rows
    out = published_rewrites()
    rows = [r for r in rows if r["id"] not in out]
    total = sum(r["score_weight"] for r in rows if not r["excluded"])
    for r in rows:
        if not r["excluded"]:
            r["score_weight"] /= total
    return rows


def scores(tier: str, sources: list, data: str, keep_all: bool = False) -> dict:
    """{system: weighted parsing score} of the answers on one sample, scored as `score` scores a tier"""
    from messy_datetimes.verbs.score import load_answers, score
    systems = load_answers(sources, data)
    res = score(sample(tier, data, keep_all), systems)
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
    orig, rewr = (scores(t, src[t], a.data, a.all) for t in TIERS)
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
