"""
score_step4.py: scores the three repeated API runs of Step 4 and the stored run, without touching a promoted file.

Runs ../error_classes.py as it stands with two substitutions made in memory (the trick of step2_systems/score_step2.py):
its passes become step4_timing/run_stored (the three stored pred files, copied from llm/run_fam) and
step4_timing/run_rep1..3, each scored by score_families.py with --inclusion inclusion.json --boot 2000 --predictors all;
its output goes to step4_timing/error_classes_step4.json. Then writes repeats.json and repeats.md: per model parsing,
abstention and both for the stored run and the three repetitions, with mean, min and max over the three.

    PYTHONPATH=<dir holding serentec> python score_step4.py [--boot 2000]      (from anywhere; bench_full is its parent)
"""
import json
import shutil
import sys
from os import makedirs, path

HERE = path.dirname(path.abspath(__file__))
BENCH = path.dirname(HERE)
KEYS = [("Claude Haiku 5.5", "anthropic-claude-5.5-haiku__direct1_full"), ("GPT-5.4 mini", "openai-gpt-5.4-mini__direct2_full"),
        ("GPT-5.4 nano", "openai-gpt-5.4-nano__direct2_full")]
RUNS = ["stored", "rep1", "rep2", "rep3"]
makedirs(path.join(HERE, "run_stored"), exist_ok=True)
for _, k in KEYS:
    shutil.copyfile(path.join(BENCH, "llm", "run_fam", f"pred_{k}.jsonl"), path.join(HERE, "run_stored", f"pred_{k}.jsonl"))
src = open(path.join(BENCH, "error_classes.py"), encoding="utf-8").read()
old_passes = src[src.index("PASSES = {"):src.index("CLASSES = [")]
new_passes = "PASSES = {" + ", ".join(
    f'"{r}": ["--run", "step4_timing/run_{r}", "--predictors", "all", "--json", "step4_timing/scores_{r}.json"]' for r in RUNS) + "}\n"
old_out = 'path.join(D, "error_classes.json")'
assert src.count(old_passes) == 1 and src.count(old_out) == 1
src = src.replace(old_passes, new_passes).replace(old_out, 'path.join(D, "step4_timing", "error_classes_step4.json")')
argv = sys.argv[1:]
sys.argv = [path.join(BENCH, "error_classes.py"), BENCH] + argv
exec(compile(src, path.join(BENCH, "error_classes.py"), "exec"), {"__name__": "__main__", "__file__": path.join(BENCH, "error_classes.py")})

P = json.load(open(path.join(HERE, "error_classes_step4.json")))["passes"]
out = {"boot": int(argv[argv.index("--boot") + 1]) if "--boot" in argv else 2000, "unit": "share of occurrences", "models": {}}
md = ["# Step 4: three repeated runs of the API models on the silver tier", "",
      "Percent of occurrences (occurrence-weighted, as Tables wild_parsing, wild_silent and wild_error_classes); "
      "mean, min and max over the three new runs.", "",
      "| Model (prompt) | Score | Stored | Run 1 | Run 2 | Run 3 | Mean | Min | Max |", "|---|---|---|---|---|---|---|---|---|"]
for name, k in KEYS:
    m = {"key": k}
    for label, t in (("parsing", "date"), ("abstention", "abstain"), ("both", "both")):
        v = {r: P[r][k][t] for r in RUNS if r in P and k in P[r]}
        new = [v[r] for r in RUNS[1:] if r in v]
        m[label] = {**v, "mean": sum(new) / len(new) if new else None, "min": min(new, default=None), "max": max(new, default=None),
                    "runs": len(new)}
        if label == "both":
            m[label]["ci"] = {r: P[r][k]["both_ci"] for r in v}
        f = lambda x: "--" if x is None else f"{100 * x:.2f}"
        md.append(f"| {name} ({k.split('__')[1]}) | {label} | " + " | ".join(f(v.get(r)) for r in RUNS) +
                  f" | {f(m[label]['mean'])} | {f(m[label]['min'])} | {f(m[label]['max'])} |")
    out["models"][name] = m
json.dump(out, open(path.join(HERE, "repeats.json"), "w"), indent=1)
open(path.join(HERE, "repeats.md"), "w").write("\n".join(md) + "\n")
print("\n".join(md))
