"""
columns: the column tier (format once, parse many): columns of m formats, their prompt and held-out strings. The defaults
write the paper's tier, which was drawn on the bronze tier of 2026-11-01 and is released beside it; any other choice of
cells, columns or seed, and --redraw, draw from the released bronze tier.

    messy-datetimes columns                              the paper's tier: m = 1 (240 columns, two seeds), m = 2,
                                                         3, 10 x scope same, any (120 columns each), and m = 1 on
                                                         formats with 1,100 usable inputs (the k = 1,000 cell);
                                                         seed 20261101
    messy-datetimes columns --redraw                     the same cells and seed, drawn from the released bronze: its
                                                         labels and formats changed after 2026-11-01, and 685 of the
                                                         1,080 columns come out as in the paper's tier
    messy-datetimes columns --m 2 --scope any --seed 7   one cell, fresh uniforms
    messy-datetimes columns --m 1 --min-inputs 1100      first formats with at least 1,100 usable inputs only

The pool records no page or host, so a column is drawn: m formats on their records (the first inside a family, the
stratum; the others inside the same family or across all families: --scope; m = 1 has no scope), then up to 1,100 of
their distinct usable strings on theirs. 100 of them are held out (half the column below 200 strings, never fewer than
10, so a first format needs 11 usable strings); the rest are the prompt strings, in a fixed order: k prompt strings
are the first k, and a column enters a k only with at least k prompt strings. Strings with an uncertain bronze label,
without a label, or excluded at scoring are left out, and counted. A column's weight is its family's share of the
cell's records, shared by the family's columns; the m = 1 cell is two draws (the seed and the seed + 1) at half weight.

The output has the tiers' layout, one row per (column, string), with column_id, cell, m, scope, seed, role (held_out,
prompt), position (in the role's order), held_out_count and column_weight; a string drawn into several columns has
several rows. Beside it, <out>.summary.json: the frame (formats with enough usable inputs, their share of the records)
and, per cell and per column, the descriptives (per k: the columns with k prompt strings and the share of the pool's
records they represent; formats present, dominant format's share, exclusions by reason).
"""
import gzip
import json
import shutil
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
KS = (1, 10, 100, 1000)
COLUMNS_PER_CELL = 120          # the paper's tier


def add_arguments(p):
    from messy_datetimes import columns
    from messy_datetimes.tiers import add_data_argument
    p.add_argument("--m", type=int, action="append", choices=columns.MS,
                   help="formats per column (repeatable; default the paper's cells)")
    p.add_argument("--scope", action="append", choices=columns.SCOPES,
                   help="where the other formats come from: the first format's family (same) or any family (any)")
    p.add_argument("--min-inputs", type=int, help="usable inputs a first format needs (default 11, at least 11; the "
                                                  "paper's tier adds an m = 1 cell at 1,100)")
    p.add_argument("--columns", type=int, default=COLUMNS_PER_CELL, help=f"columns per cell (default {COLUMNS_PER_CELL})")
    p.add_argument("--seed", type=int, help="the seed of the draw (default 20261101, the paper's tier)")
    p.add_argument("--redraw", action="store_true",
                   help="draw the paper's cells from the released bronze tier instead of writing the paper's tier")
    p.add_argument("--out", help="the tier, .jsonl.gz (default columns_seed<seed>.jsonl.gz)")
    add_data_argument(p)


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def cells(a):
    from messy_datetimes import columns
    if a.m is None and a.scope is None and a.min_inputs is None:
        return columns.paper_cells()
    if a.min_inputs is not None and a.min_inputs < columns.FIRST_MIN_INPUTS:
        raise SystemExit(f"--min-inputs: at least {columns.FIRST_MIN_INPUTS} (10 held-out strings and one prompt string)")
    out = []
    for m in (a.m or columns.MS):
        for s in ((columns.NO_SCOPE,) if m == 1 else (a.scope or columns.SCOPES)):
            out.append((m, s, a.min_inputs or columns.FIRST_MIN_INPUTS))
    return out


def quartiles(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    q = statistics.quantiles(xs, n=4) if len(xs) > 1 else [xs[0]] * 3
    return {"min": min(xs), "q1": q[0], "median": q[1], "q3": q[2], "max": max(xs)}


def frame_summary(frame, cells_drawn):
    from messy_datetimes import columns
    out = {"formats": len(frame.formats), "records": frame.total_records,
           "usable_inputs": sum(len(f.inputs) for f in frame.formats.values())}
    for n in sorted({columns.FIRST_MIN_INPUTS, 1, columns.FULL_K_MIN_INPUTS} | {c[2] for c in cells_drawn}):
        av = frame.available(n)
        out[f"formats_min{n}"] = {"formats": len(av), "families": len({f.family for f in av}),
                                  "records_share": sum(f.records for f in av) / frame.total_records}
    excl = defaultdict(float)
    for f in frame.formats.values():
        for k, v in f.excluded_records.items():
            excl[k] += v
    out["excluded_records_share"] = {k: v / frame.total_records for k, v in sorted(excl.items())}
    return out


def cell_summary(frame, cols, described, min_inputs, seeds):
    av = frame.available(min_inputs)
    excl_rec, excl_str, rec, strs = defaultdict(float), defaultdict(int), 0.0, 0
    for d in described:
        rec += d["records"]
        strs += d["strings"]
        for k, v in d["excluded_records"].items():
            excl_rec[k] += v
        for k, v in d["excluded_strings"].items():
            excl_str[k] += v
    by_k = {k: {"columns": sum(d["prompt"] >= k for d in described),
                "pool_share": sum(d["pool_share"] for d in described if d["prompt"] >= k),
                "weight_share": sum(d["weight"] for d in described if d["prompt"] >= k)} for k in KS}
    return {"columns": len(cols), "seeds": list(seeds), "families": len({c.family for c in cols}),
            "pool_share": sum(d["pool_share"] for d in described), "by_k": by_k,
            "first_formats_available": len(av),
            "first_formats_records_share": sum(f.records for f in av) / frame.total_records,
            "columns_with_k_prompt": {k: sum(d["prompt"] >= k for d in described) for k in KS},
            "m_drawn": quartiles([d["m_drawn"] for d in described]),
            "families_per_column": quartiles([d["families"] for d in described]),
            "usable_inputs": quartiles([d["usable_inputs"] for d in described]),
            "prompt": quartiles([d["prompt"] for d in described]),
            "held_out": quartiles([d["held_out"] for d in described]),
            "prompt_formats": quartiles([d["prompt_formats"] for d in described]),
            "dominant_share": quartiles([d["dominant_share"] for d in described]),
            "excluded_records_share": {k: v / rec for k, v in sorted(excl_rec.items())},
            "excluded_strings_share": {k: v / strs for k, v in sorted(excl_str.items())}}


def is_paper_tier(a) -> bool:
    """whether the arguments ask for the paper's tier: its cells, its columns per cell and its seed"""
    from messy_datetimes import columns
    return (not a.redraw and a.m is None and a.scope is None and a.min_inputs is None
            and a.columns == COLUMNS_PER_CELL and a.seed in (None, columns.SEED))


def summary_path(out: Path) -> Path:
    return out.with_name(out.name.replace(".jsonl.gz", "") + ".summary.json")


def write_paper_tier(out: Path, data) -> int:
    """the paper's tier and its descriptives, as released (checked against the SHA-256 this package ships)"""
    from messy_datetimes.tiers import COLUMN_TIER, COLUMN_TIER_SUMMARY, fetch
    shutil.copyfile(fetch(COLUMN_TIER, data), out)
    shutil.copyfile(fetch(COLUMN_TIER_SUMMARY, data), summary_path(out))
    log(f"the paper's column tier (drawn on the bronze tier of 2026-11-01): {out}; descriptives: {summary_path(out)}")
    return 0


def main(a) -> int:
    from messy_datetimes import columns
    from messy_datetimes.tiers import read_tier
    seed = columns.SEED if a.seed is None else a.seed
    if is_paper_tier(a):
        return write_paper_tier(Path(a.out or f"columns_seed{seed}.jsonl.gz"), a.data)
    todo = cells(a)
    t = time.time()
    frame = columns.ColumnFrame(read_tier("bronze", a.data))
    log(f"frame: {len(frame.formats):,} formats, {sum(len(f.inputs) for f in frame.formats.values()):,} usable inputs "
        f"({time.time() - t:.0f} s)")
    drawn, summary = [], {"seed": seed, "columns_per_cell": a.columns, "frame": None, "cells": {}, "columns": []}
    for m, scope, min_inputs in todo:
        t = time.time()
        seeds = columns.cell_seeds(m, seed, min_inputs)
        cols = [c for s in seeds for c in columns.draw_cell(frame, m, scope, s, a.columns, min_inputs)]
        for c in cols:                                  # a cell of several draws: each draw at its share
            c.weight /= len(seeds)
            c.pool_share /= len(seeds)
        described = [columns.describe_column(frame, c) for c in cols]
        name = columns.cell_name(m, scope, min_inputs)
        summary["cells"][name] = cell_summary(frame, cols, described, min_inputs, seeds)
        summary["columns"] += described
        drawn += cols
        log(f"{name}: {len(cols)} columns ({time.time() - t:.0f} s)")
    summary["frame"] = frame_summary(frame, todo)
    # the tier rows: one per (column, string), from bronze's row of the input's heaviest value
    need = defaultdict(list)
    for c in drawn:
        for role, items in (("held_out", c.held_out), ("prompt", c.prompt)):
            for pos, (pid, i) in enumerate(items):
                need[frame.formats[pid].input_ids[i]].append((c, role, pos))
    rows = []
    for r in read_tier("bronze", a.data):
        for c, role, pos in need.get(r["id"], ()):
            rows.append(dict(r, column_id=c.column_id, cell=columns.cell_name(c.m, c.scope, c.min_inputs), m=c.m,
                             scope=c.scope, seed=c.seed, role=role, position=pos, held_out_count=len(c.held_out),
                             column_weight=c.weight))
    rows.sort(key=lambda r: (r["column_id"], r["role"] != "held_out", r["position"]))
    out = Path(a.out or f"columns_seed{seed}.jsonl.gz")
    with gzip.GzipFile(out, "wb", compresslevel=9, mtime=0) as g:
        for r in rows:
            g.write((json.dumps(r, ensure_ascii=False) + "\n").encode("utf-8"))
    summary_path(out).write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    log(f"{len(drawn):,} columns, {len(rows):,} rows: {out}; descriptives: {summary_path(out)}")
    return 0
