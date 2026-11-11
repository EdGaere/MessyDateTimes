"""
check_paper_scores.py: `score` on the released tiers against the paper's own score files, system by system: the
weighted, macro and no-zone scores of each task and, with --boot, their intervals; against the paper's
error_classes.json, the score over both tasks, its interval and the error classes.

    python tools/check_paper_scores.py <tier .jsonl.gz> <answers .jsonl.gz> <paper scores .json> [--subsample] [--boot 2000]

Prints the largest difference of each quantity over all systems and tasks, and exits 1 if one exceeds 1e-9.
"""
import argparse
import json
import sys

from messy_datetimes.tiers import read_jsonl
from messy_datetimes.verbs.score import load_answers, score

ap = argparse.ArgumentParser()
ap.add_argument("tier")
ap.add_argument("answers")
ap.add_argument("paper")
ap.add_argument("--subsample", action="store_true")
ap.add_argument("--boot", type=int, default=0)
a = ap.parse_args()
TASK = {"date": "parsing", "abstain": "abstention"}
paper = json.load(open(a.paper))
if "passes" in paper:                 # error_classes.json: the score over both tasks and the error classes
    systems = load_answers([a.answers], None)
    theirs = {s: v for by in paper["passes"].values() for s, v in by.items() if s in systems}
    res = score(list(read_jsonl(a.tier)), {s: systems[s] for s in theirs}, a.boot, a.subsample)
    worst = {"both": 0.0, "both_ci": 0.0, "classes": 0.0}
    for s, v in theirs.items():
        worst["both"] = max(worst["both"], abs(res["both"][s]["weighted"] - v["both"]))
        worst["classes"] = max([worst["classes"]] + [abs(res["classes"][s][c] - x) for c, x in v["classes"].items()])
        if a.boot:
            worst["both_ci"] = max([worst["both_ci"]] + [abs(x - y) for x, y in zip(res["both"][s]["weighted_ci"], v["both_ci"])])
    print(f"{len(theirs)} systems compared")
    for k, d in worst.items():
        print(f"{k:16s} max |difference| {d:.3g}")
    sys.exit(1 if any(d > 1e-9 for d in worst.values()) else 0)
if "gold_scores" in paper:            # label_quality.json: {task: {system: [accuracy, low, high]}}, the gold tier
    g = paper["gold_scores"]
    names = sorted(set().union(*[set(v) for v in g.values()]))
    paper = {"parsers": names,
             "by_task": {t: {s: {"weighted": v[0]} for s, v in by.items()} for t, by in g.items()},
             "boot": {"tasks": {t: {"weighted_ci": {s: v[1:] for s, v in by.items()}} for t, by in g.items()}}}
systems = load_answers([a.answers], None)
common = [s for s in paper["parsers"] if s in systems]
print(f"{len(paper['parsers'])} systems in the paper's file, {len(systems)} in the answers, {len(common)} compared;"
      f" not in the answers: {sorted(set(paper['parsers']) - set(systems))[:10]}")
res = score(list(read_jsonl(a.tier)), {s: systems[s] for s in common}, a.boot, a.subsample)
worst = {}
for t_paper, t in TASK.items():
    for s in common:
        mine, theirs = res["tasks"][t][s], paper["by_task"][t_paper][s]
        for k in ("weighted", "macro", "weighted_nozone"):
            if k not in theirs:
                continue
            d = abs(mine[k] - theirs[k])
            if d > worst.get(k, (0,))[0]:
                worst[k] = (d, s, t)
        if a.boot:
            pb = paper["boot"]["tasks"][t_paper]
            for k in ("weighted_ci", "macro_ci"):
                if k not in pb or s not in pb[k]:
                    continue
                d = max(abs(x - y) for x, y in zip(mine[k], pb[k][s]))
                if d > worst.get(k, (0,))[0]:
                    worst[k] = (d, s, t)
for k in ("weighted", "macro", "weighted_nozone", "weighted_ci", "macro_ci"):
    if k in worst or (k.endswith("ci") and a.boot) or not k.endswith("ci"):
        print(f"{k:16s} max |difference| {worst.get(k, (0.0, '-', '-'))[0]:.3g}  ({worst.get(k, (0, '-', '-'))[1]}, {worst.get(k, (0, '-', '-'))[2]})")
print(f"{res['rows_scored']} rows scored, {len(res['families'])} families")
sys.exit(1 if any(v[0] > 1e-9 for v in worst.values()) else 0)
