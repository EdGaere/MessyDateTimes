"""
bench_dataprep.py: gate and time dataprep.clean.clean_date (dataprep 0.4.4) on gpu01.

row    : one value per call, exactly as $HOME/opt/dataprep-server/server.py does it
column : one DataFrame per call (the library's intended use), timed only if it passes the gate

    python bench_dataprep.py gate
    python bench_dataprep.py time --workers 1 --per-rep 1000 [--column]
    python bench_dataprep.py time --workers 32 --per-rep 6000 [--column]

edward | 2026-10-03
"""
import json
import warnings
from argparse import ArgumentParser
from multiprocessing import get_context
from time import perf_counter

warnings.filterwarnings("ignore")
import pandas as pd  # noqa: E402
from dataprep.clean import clean_date  # noqa: E402

FMT = "YYYY-MM-DD hh:mm:ss"   # server.py default


def _iso(v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or pd.isna(v):
        return None
    return str(v).strip().replace(" ", "T", 1)


def row(s):
    try:
        res = clean_date(pd.DataFrame({"x": [s]}), "x", output_format=FMT, report=False)
        return _iso(res["x_clean"].iloc[0])
    except Exception:
        return None


def column(xs):
    res = clean_date(pd.DataFrame({"x": xs}), "x", output_format=FMT, report=False)
    return [_iso(v) for v in res["x_clean"]]


def _rows(xs):
    return [row(s) for s in xs]


def _cols(xs):
    try:
        return column(xs)
    except Exception:
        return None


def gate():
    rows = [json.loads(l) for l in open("gate.jsonl")]
    stored = {}
    for k in range(1, 11):
        for i, r in enumerate(json.load(open(f"vldb-translation-roster-1-10-{k}/translation/dataprep-null/all_results.json"))):
            stored[(k, i + 1)] = r
    xs = [r["input"] for r in rows]
    by_row = [row(s) for s in xs]
    try:
        by_col = column(xs)
        col_err = None
    except Exception as e:
        by_col, col_err = None, f"{type(e).__name__}: {e}"[:200]
    same_row = sum(g == stored[(r["run"], r["obs"])]["prediction"] for r, g in zip(rows, by_row))
    same_col = None if by_col is None else sum(g == stored[(r["run"], r["obs"])]["prediction"] for r, g in zip(rows, by_col))
    diffs = [{"input": r["input"], "table2": stored[(r["run"], r["obs"])]["prediction"], "row": a, "column": None if by_col is None else by_col[j]}
             for j, (r, a) in enumerate(zip(rows, by_row)) if a != stored[(r["run"], r["obs"])]["prediction"] or (by_col is not None and by_col[j] != a)][:5]
    return {"parser": "dataprep-null", "instances": len(rows), "identical_row": same_row,
            "identical_column": same_col, "column_error": col_err, "diffs": diffs}


def timing(workers, per_rep, reps, warmup, use_column):
    pool = [json.loads(l)["input"] for l in open("pool.jsonl")]
    w, timed = pool[:warmup], pool[warmup:]
    fn = _cols if use_column else _rows
    out = []
    if workers == 1:
        fn(w[:200])
        for rep in range(reps):
            xs = timed[rep * per_rep:(rep + 1) * per_rep]
            t0 = perf_counter()
            res = fn(xs)
            out.append((rep + 1, len(xs), perf_counter() - t0, res is None))
        return out
    with get_context("fork").Pool(workers) as p:
        cs = max(1, warmup // workers)
        p.map(fn, [w[i:i + cs] for i in range(0, len(w), cs)])
        for rep in range(reps):
            xs = timed[rep * per_rep:(rep + 1) * per_rep]
            cs = (len(xs) + workers - 1) // workers   # one chunk per worker: the batch each process cleans
            t0 = perf_counter()
            res = p.map(fn, [xs[i:i + cs] for i in range(0, len(xs), cs)])
            out.append((rep + 1, len(xs), perf_counter() - t0, any(r is None for r in res)))
    return out


if __name__ == "__main__":
    ap = ArgumentParser()
    ap.add_argument("mode", choices=["gate", "time"])
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--per-rep", type=int, default=1000)
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--column", action="store_true")
    a = ap.parse_args()
    if a.mode == "gate":
        print(json.dumps(gate(), ensure_ascii=False))
    else:
        for rep, n, secs, failed in timing(a.workers, a.per_rep, a.reps, a.warmup, a.column):
            print(json.dumps({"parser": "dataprep-null", "runtime": "python3.10", "workers": a.workers,
                              "batch": "column" if a.column else "row", "rep": rep, "strings": n, "total_s": secs,
                              "strings_per_s": n / secs, "ms_per_string": 1000 * secs / n,
                              "batch_failed": failed}), flush=True)
