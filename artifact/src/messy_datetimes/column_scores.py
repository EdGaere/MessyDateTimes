"""
column_scores.py: the scores of the column tier (`score --tier <a column tier>`): answers per (column, k, held-out
string), from `infer` and from the induction functions run on the held-out strings (`run --system induction:<dir>`);
with --on prompt, answers per (column, k, k value) instead: a column's first k prompt strings, as transduction
(`transduce`) answers them and as an induction function reads them (fitted).

Each scored string is scored with the paper's comparator against its label, in its own task (its family's: parsing
or abstention); a string that names a zone abbreviation with more than one UTC offset (CDT, CST, IST, PST) and no
numeric offset is correct under the label's time with any of these offsets, as on the other tiers (`score`, 1.0.4;
in the column tier since 1.0.16). A column's accuracy in a task is the mean over its scored strings of that task; a cell's, at a k, is
the column-weighted mean over the columns that enter the k and hold strings of the task (column_weight, renormalized
over them). Also reported: the share of those strings with no answer, weighted the same way. Intervals: a two-stage
percentile bootstrap, the columns resampled within the cell, then each drawn column's scored strings (a binomial draw
on its count), so a column with fewer strings varies more; the column draws are the same for every system (paired),
seed 20261018.

A (cell, k) is scored for a system when the system has answers there; every column that enters the k must then have
an answer row for each of its scored strings (or --allow-missing counts the missing ones as no answer).
"""
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from messy_datetimes.comparator import compare
from messy_datetimes.verbs.score import zone_alternatives
from messy_datetimes.tiers import fetch, read_jsonl

SEED = 20261018
TASKS = ("parsing", "abstention")
KS = (1, 10, 100, 1000)
PAPER_COLUMN_ANSWERS = "messy_datetimes_answers_columns.jsonl.gz"


def load_column_answers(paths: List[str], rows: List[dict] = (), data: Optional[str] = None,
                        on: str = "held_out") -> Dict[str, Dict]:
    """
    {system: {(column_id, k, id): answer}}

    :param paths: answers files: rows with column_id and k (infer, transduce, induction), or rows of a system that reads
        one value at a time (run: id, system, answer), whose answer to a string stands at every (column, k) the string's
        column enters; 'paper' is the paper's answers (a release file)
    :param rows: the column tier's rows
    :param on: held_out or prompt: the strings a per-value answer is spread to; a paper system that does not answer
        them (Claude Haiku 5.5 one value at a time read the held-out strings only) is left out
    """
    out, per_value = defaultdict(dict), defaultdict(dict)
    for p in paths:
        path = fetch(PAPER_COLUMN_ANSWERS, data) if p == "paper" else Path(p)
        if not path.exists():
            raise SystemExit(f"no answers file {p}: an answers file of infer, transduce or run, or paper")
        side = Path(str(path) + ".meta.json")
        default = (json.loads(side.read_text()).get("system") if side.exists() else None) or path.name.split(".jsonl")[0]
        for r in read_jsonl(path):
            if r.get("error"):
                continue                      # a failed request is no answer row: refused below, or --allow-missing
            s = r.get("system") or default
            if "column_id" in r:
                out[s][(r["column_id"], int(r["k"]), r["id"])] = r.get("answer")
            elif "id" in r:
                per_value[s][r["id"]] = r.get("answer")
    if per_value:
        prompts = defaultdict(int)
        for r in rows:
            prompts[r["column_id"]] += r["role"] == "prompt"
        target = [r for r in rows if r["role"] == on]
        for s, answers in per_value.items():
            if "paper" in paths and any(r["id"] not in answers for r in target):
                continue
            for r in target:
                if r["id"] in answers:
                    for k in KS:
                        if prompts[r["column_id"]] >= k:
                            out[s].setdefault((r["column_id"], k, r["id"]), answers[r["id"]])
    return dict(out)


def rng_for(*key) -> np.random.Generator:
    return np.random.default_rng([SEED, int.from_bytes(hashlib.blake2b(repr(key).encode(), digest_size=8).digest(), "big")])


def score_columns(rows: List[dict], systems: Dict[str, Dict], boot: int = 0, allow_missing: bool = False,
                  on: str = "held_out") -> dict:
    """
    :param on: held_out (a column's held-out strings) or prompt (its first k prompt strings, the k values)
    :return: {"systems", "boot", "on", "cells": {cell: {k: {task: {"columns", "strings", system: {weighted,
        no_answer, [weighted_ci]}}}}}}
    """
    if on not in ("held_out", "prompt"):
        raise ValueError(f"on: held_out or prompt, not {on}")
    cols = {}
    for r in rows:
        c = cols.setdefault(r["column_id"], {"cell": r["cell"], "weight": r["column_weight"], "prompt": [], "held": []})
        (c["prompt"] if r["role"] == "prompt" else c["held"]).append(r)

    def strings(cid, k):
        if on == "held_out":
            return cols[cid]["held"]
        return [p for p in cols[cid]["prompt"] if p["position"] < k]
    present = {s: {(cid, k) for cid, k, _ in ans} for s, ans in systems.items()}
    cells = defaultdict(lambda: defaultdict(dict))
    names = sorted(systems)
    for cell in sorted({c["cell"] for c in cols.values()}):
        for k in sorted({k for s in present.values() for _, k in s}):
            entering = [cid for cid, c in cols.items() if c["cell"] == cell and len(c["prompt"]) >= k]
            scored = [s for s in names if any((cid, k) in present[s] for cid in entering)]
            if not entering or not scored:
                continue
            for task in TASKS:
                tcols = [(cid, [h for h in strings(cid, k) if h["task"] == task]) for cid in entering]
                tcols = [(cid, hs) for cid, hs in tcols if hs]
                if not tcols:
                    continue
                w = np.array([cols[cid]["weight"] for cid, _ in tcols])
                n = np.array([len(hs) for _, hs in tcols])
                entry = {"columns": len(tcols), "strings": int(n.sum())}
                idx = rng_for(cell, k, task).integers(0, len(tcols), (boot, len(tcols))) if boot else None
                for s in scored:
                    ans = systems[s]
                    correct, none = [], []
                    for cid, hs in tcols:
                        x = nn = 0
                        for h in hs:
                            key = (cid, k, h["id"])
                            if key not in ans and not allow_missing:
                                raise SystemExit(f"{s}: no answer for {key}; every column that enters k = {k} needs "
                                                 f"its {on.replace('_', '-')} strings answered (or --allow-missing)")
                            a = ans.get(key)
                            ok = compare(h["label"], a)
                            if not ok and a is not None:   # 1.0.16: the zone-abbreviation rule of the other tiers
                                ok = any(compare(alt, a) for alt in zone_alternatives(h["input"], h["label"]))
                            x += ok
                            nn += a is None
                        correct.append(x)
                        none.append(nn)
                    acc, na = np.array(correct) / n, np.array(none) / n
                    res = {"weighted": float((w * acc).sum() / w.sum()), "no_answer": float((w * na).sum() / w.sum())}
                    if boot:
                        draws = rng_for(cell, k, task, s).binomial(n[idx], acc[idx]) / n[idx]
                        reps = (w[idx] * draws).sum(1) / w[idx].sum(1)
                        res["weighted_ci"] = [float(np.percentile(reps, 2.5)), float(np.percentile(reps, 97.5))]
                    entry[s] = res
                cells[cell][k][task] = entry
    return {"systems": names, "boot": boot, "on": on, "cells": {c: dict(v) for c, v in cells.items()}}


def report(result: dict, out=sys.stdout):
    names = result["systems"]
    width = max([len("system")] + [len(s) for s in names])
    print(f"{'cell':12s} {'k':>5s} {'task':10s} {'cols':>5s} {'system':{width}s} {'acc %':>6s} {'95% CI':>13s} "
          f"{'no ans %':>8s}", file=out)
    for cell, by_k in result["cells"].items():
        for k, by_task in by_k.items():
            for task, e in by_task.items():
                for s in names:
                    if s not in e:
                        continue
                    x, c = e[s], e[s].get("weighted_ci")
                    print(f"{cell:12s} {k:5d} {task:10s} {e['columns']:5d} {s:{width}s} {100 * x['weighted']:6.1f} "
                          + (f"[{100 * c[0]:5.1f},{100 * c[1]:5.1f}]" if c else " " * 13)
                          + f" {100 * x['no_answer']:8.1f}", file=out)


def main(a, rows: List[dict]) -> int:
    systems = load_column_answers(a.answers, rows, a.data, getattr(a, "on", None) or "held_out")
    if a.system:
        unknown = [s for s in a.system if s not in systems]
        if unknown:
            raise SystemExit(f"no answers for {unknown}; the answers hold {sorted(systems)}")
        systems = {s: systems[s] for s in a.system}
    result = score_columns(rows, systems, a.boot, a.allow_missing, getattr(a, "on", None) or "held_out")
    report(result)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0
