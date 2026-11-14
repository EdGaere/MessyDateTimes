"""
coverage: recompute the coverage of public tabular files by the web pool from the stored counts (README, "Coverage
against tabular files").

    messy-datetimes coverage                    every measure, compared with the stored figures
    messy-datetimes coverage --rule A           the column-name rule only (the headline's rule)
    messy-datetimes coverage --boot 200         fewer bootstrap draws; the intervals are then not compared

The files of the four frames (Common Crawl CSV, GitTables, data.europa.eu, opendata.swiss) carry the licences of their
publishers and are not redistributed, nor are their values or column names. Stored are counts: one row per column that
holds pool or unjudged values, with the pool's cells, those whose format, pattern and named family occur in the web
pool, and the unjudged cells; sources and columns are numbers. From them the verb recomputes format, pattern and
family coverage per frame and for the four frames together, per cell, with equal weight per column and with equal
weight per source, the unjudged values counted as covered and as uncovered, with the 95% bootstrap interval over
sources (2,000 draws, seed 20261113), and checks each figure against data/coverage_tabular.json. The filters, the
family mix and the residue need the files; they are in data/coverage_tabular.json as computed.
"""
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
FRAMES = ["cc_csv", "gittables", "portal_eu", "opendata_swiss"]
SEED, BOOT = 20261113, 2000
DATA = Path(__file__).resolve().parents[1] / "data"


def add_arguments(p):
    p.add_argument("--rule", choices=["A", "B"], action="append", help="candidate rule (default both)")
    p.add_argument("--boot", type=int, default=BOOT, help="bootstrap draws over sources (default 2,000)")
    p.add_argument("--counts", default=str(DATA / "coverage_column_counts.csv.gz"), help="the stored counts")
    p.add_argument("--stored", default=str(DATA / "coverage_tabular.json"), help="the stored figures")
    p.add_argument("--out", help="write the recomputed measures here (JSON)")


def measures(cols: dict, frames: list, rng, boot: int) -> dict:
    """cols: (frame, source) -> list of [pool, format, pattern, family, unjudged] per column"""
    import numpy as np
    sources = sorted(s for s in cols if s[0] in frames)
    if not sources:
        return {"sources": 0}
    cell = np.array([np.sum(cols[s], axis=0) for s in sources])
    colstat = np.zeros((len(sources), 2, 4))
    for i, s in enumerate(sources):
        for v in cols[s]:
            den = v[0] + v[4]
            if den > 0:
                colstat[i, 0] += (1, *((v[1:4] + v[4]) / den))
                colstat[i, 1] += (1, *(v[1:4] / den))
    den = cell[:, 0] + cell[:, 4]
    has = den > 0
    srcstat = np.zeros((len(sources), 2, 4))
    srcstat[has, 0, 0] = srcstat[has, 1, 0] = 1
    srcstat[has, 0, 1:] = (cell[has, 1:4] + cell[has, 4:5]) / den[has, None]
    srcstat[has, 1, 1:] = cell[has, 1:4] / den[has, None]

    def point(ix):
        c = cell[ix].sum(axis=0)
        res = {}
        for u, name in ((0, "unjudged_covered"), (1, "unjudged_uncovered")):
            cs, ss = colstat[ix, u].sum(axis=0), srcstat[ix, u].sum(axis=0)
            res[name] = {"cell": (c[1:4] + (c[4] if u == 0 else 0), c[0] + c[4]), "column": (cs[1:], cs[0]),
                         "source": (ss[1:], ss[0])}
        return res

    full = point(np.arange(len(sources)))
    draws = [point(rng.integers(0, len(sources), len(sources))) for _ in range(boot)]
    out = {"sources": len(sources), "sources_with_pool": int(has.sum()), "measures": {}}
    for u in ("unjudged_covered", "unjudged_uncovered"):
        out["measures"][u] = {}
        for w in ("cell", "column", "source"):
            num, d = full[u][w]
            out["measures"][u][w] = {}
            for k, m in enumerate(("format", "pattern", "family")):
                vals = np.array([dr[u][w][0][k] / dr[u][w][1] for dr in draws if dr[u][w][1] > 0])
                out["measures"][u][w][m] = {
                    "numerator": float(num[k]), "denominator": float(d),
                    "coverage_pct": float(100 * num[k] / d) if d else None,
                    "ci95": [float(np.percentile(100 * vals, 2.5)), float(np.percentile(100 * vals, 97.5))]
                    if len(vals) else None}
    return out


def main(a) -> int:
    import numpy as np
    cols = {r: defaultdict(list) for r in "AB"}
    with gzip.open(a.counts, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            cols[row["rule"]][(row["frame"], int(row["source"]))].append(
                np.array([float(row[k]) for k in ("pool", "format_covered", "pattern_covered", "family_named", "unjudged")]))
    stored = json.load(open(a.stored, encoding="utf-8"))["coverage"]["rules"]
    rng = np.random.default_rng(SEED)                   # one stream, rule A then rule B, as in the stored run
    wanted = a.rule or ["A", "B"]
    result, worst, compared = {}, 0.0, 0
    for rule in "AB":
        result[rule] = {}
        for frame in FRAMES + ["pooled"]:
            m = measures(cols[rule], FRAMES if frame == "pooled" else [frame], rng, a.boot)
            result[rule][frame] = m
            if rule not in wanted or not m.get("measures"):
                continue
            ref = stored[rule]["coverage"][frame]["measures"]
            for u, by_w in m["measures"].items():
                for w, by_m in by_w.items():
                    for k, x in by_m.items():
                        y = ref[u][w][k]
                        pairs = [(x["coverage_pct"], y["coverage_pct"])]
                        if a.boot == BOOT and x["ci95"]:
                            pairs += list(zip(x["ci95"], y["ci95"]))
                        for p, q in pairs:
                            worst, compared = max(worst, abs(p - q)), compared + 1
            name = "all four frames" if frame == "pooled" else frame
            for w in ("source", "column", "cell"):
                lo, hi = m["measures"]["unjudged_uncovered"][w], m["measures"]["unjudged_covered"][w]
                print(f"rule {rule}  {name:16s} per {w:6s}  " + "  ".join(
                    f"{k} {lo[k]['coverage_pct']:5.1f} to {hi[k]['coverage_pct']:5.1f}" for k in ("format", "pattern", "family"))
                      + f"   ({m['sources_with_pool']:,} sources)")
    if a.out:
        json.dump({r: result[r] for r in wanted}, open(a.out, "w", encoding="utf-8"), indent=1)
    print(f"{compared} figures compared with {Path(a.stored).name}; largest difference {worst:.2g} points", file=sys.stderr)
    return 0 if worst < 1e-6 else 1
