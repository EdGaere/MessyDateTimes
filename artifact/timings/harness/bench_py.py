"""
bench_py.py: gate and time the Python parsers of Table 2 on their native call, on gpu01.

Each parse function is the call the plugin in phd/models/models/<parser>/model.py makes, with the
same options, returning the ISO 8601 string or None (the plugin's exception / no-prediction case).

    gate  : replay a.3_1..a.3_10 (first 100 each) with each observation's recorded time as the
            parser's "now", and compare with the Table 2 predictions
    time  : 10 repetitions on disjoint slices of the throughput pool; 1 worker (latency) and
            N worker processes (throughput); DuckDB also as one vectorised query over the column

    python bench_py.py gate <parser>
    python bench_py.py time <parser> --workers 1 --per-rep 1000
    python bench_py.py time <parser> --workers 32 --per-rep 6000

edward | 2026-10-03
"""
import json
import sys
from argparse import ArgumentParser
from datetime import datetime, timezone
from itertools import product
from multiprocessing import get_context
from time import perf_counter

PARSERS = ["dateutil-null", "dateutil-fuzzy", "dateutil-best_effort", "dateutil-best_effort_fuzzy",
           "dateparser-null", "dateparser-strict", "fuzzydate-null", "duckdb-try_cast", "duckdb-strptime"]

# phd/models/models/duckdb/model.py
STRPTIME_FORMATS = [
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d",
    "%d %B %Y %H:%M:%S", "%d %B %Y %H:%M", "%d %B %Y", "%d %b %Y %H:%M:%S",
    "%d %b %Y %H:%M", "%d %b %Y", "%B %d %Y %H:%M:%S", "%B %d %Y %H:%M",
    "%B %d %Y", "%b %d %Y %H:%M:%S", "%b %d %Y %H:%M", "%b %d %Y",
    "%d-%B-%Y %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%B-%d-%Y %H:%M:%S",
    "%b-%d-%Y %H:%M:%S", "%d/%B/%Y %H:%M:%S", "%d/%b/%Y %H:%M:%S",
    "%B/%d/%Y %H:%M:%S", "%b/%d/%Y %H:%M:%S", "%Y %B %d %H:%M:%S",
]

_fn = None


def make(parser):
    """return parse(s, ref=None) -> ISO string or None; ref is the local naive 'now' for the gate"""
    if parser.startswith("dateutil"):
        from dateutil.parser import parse
        fuzzy = "fuzzy" in parser
        best_effort = "best_effort" in parser

        def f(s, ref=None):
            kw = {"fuzzy": fuzzy}
            if ref is not None:   # dateutil's default is today at midnight
                kw["default"] = ref.replace(hour=0, minute=0, second=0, microsecond=0)
            try:
                if best_effort:
                    for df, yf in product([False, True], repeat=2):
                        try:
                            return parse(s, dayfirst=df, yearfirst=yf, **kw).isoformat()
                        except Exception:
                            continue
                    return None
                return parse(s, **kw).isoformat()
            except Exception:
                return None
        return f

    if parser in ("dateparser-null", "dateparser-strict"):   # strict: STRICT_PARSING, refuses a date missing day, month or year (2026-10-24)
        from dateparser import parse

        def f(s, ref=None):
            try:
                st = {"STRICT_PARSING": True} if parser == "dateparser-strict" else {}
                d = parse(s, settings=st or None) if ref is None else parse(s, settings={"RELATIVE_BASE": ref, **st})
                return None if d is None else d.isoformat()
            except Exception:
                return None
        return f

    if parser == "fuzzydate-null":
        import fuzzydate as fd

        def f(s, ref=None):
            try:   # fuzzydate's now is UTC
                d = fd.to_datetime(s) if ref is None else fd.to_datetime(s, now=ref.astimezone(timezone.utc))
                return d.isoformat()
            except Exception:
                return None
        return f

    if parser.startswith("duckdb"):
        import duckdb
        con = duckdb.connect()
        con.execute("SET threads TO 1")   # one row per call; parallelism comes from the workers
        if parser == "duckdb-try_cast":
            sql, extra = "SELECT TRY_CAST(? AS TIMESTAMP)", []
        else:
            sql, extra = "SELECT try_strptime(?, ?)", [STRPTIME_FORMATS]

        def f(s, ref=None):
            try:
                row = con.execute(sql, [s] + extra).fetchone()
                v = row[0] if row else None
                return None if v is None else v.isoformat()
            except Exception:
                return None
        return f
    raise ValueError(parser)


def duckdb_column(parser, strings, threads):
    """the batch form: one vectorised query over the whole column"""
    import duckdb
    con = duckdb.connect()
    con.execute(f"SET threads TO {threads}")
    expr = "TRY_CAST(x AS TIMESTAMP)" if parser == "duckdb-try_cast" else "try_strptime(x, $fmts)"
    t0 = perf_counter()
    con.execute("CREATE OR REPLACE TEMP TABLE t AS SELECT unnest($xs) AS x, generate_subscripts($xs, 1) AS i",
                {"xs": strings})
    q = f"SELECT {expr} FROM t ORDER BY i"
    rows = con.execute(q, {"fmts": STRPTIME_FORMATS} if "strptime" in parser else {}).fetchall()
    secs = perf_counter() - t0
    return secs, [None if r[0] is None else r[0].isoformat() for r in rows]


def _init(parser):
    global _fn
    _fn = make(parser)


def _chunk(strings):
    return [_fn(s) for s in strings]


def gate(parser, gate_file, roster_dir):
    f = make(parser)
    rows = [json.loads(l) for l in open(gate_file)]
    stored = {}
    for k in range(1, 11):
        for i, r in enumerate(json.load(open(f"{roster_dir}/vldb-translation-roster-1-10-{k}/translation/{parser}/all_results.json"))):
            stored[(k, i + 1)] = r
    same, diffs = 0, []
    col = None
    if parser.startswith("duckdb"):
        _, col = duckdb_column(parser, [r["input"] for r in rows], 1)
    for j, r in enumerate(rows):
        s = stored[(r["run"], r["obs"])]
        assert s["input"] == r["input"]
        ref = datetime.fromisoformat(s["dt"])
        got = f(r["input"], ref)
        ok = got == s["prediction"]
        if col is not None:   # the batch form must agree with the per-row form too
            ok = ok and col[j] == got
        same += ok
        if not ok and len(diffs) < 5:
            diffs.append({"run": r["run"], "obs": r["obs"], "input": r["input"], "table2": s["prediction"],
                          "bench": got, **({"column": col[j]} if col is not None else {})})
    return {"parser": parser, "instances": len(rows), "identical": same, "diffs": diffs}


def timing(parser, pool, workers, per_rep, reps, warmup, column=False):
    out = []
    w = pool[:warmup]
    timed = pool[warmup:]
    if column:
        duckdb_column(parser, w, workers)
        for rep in range(reps):
            xs = timed[rep * per_rep:(rep + 1) * per_rep]
            secs, _ = duckdb_column(parser, xs, workers)
            out.append({"rep": rep + 1, "strings": len(xs), "total_s": secs})
        return out
    if workers == 1:
        f = make(parser)
        for s in w:
            f(s)
        for rep in range(reps):
            xs = timed[rep * per_rep:(rep + 1) * per_rep]
            t0 = perf_counter()
            for s in xs:
                f(s)
            out.append({"rep": rep + 1, "strings": len(xs), "total_s": perf_counter() - t0})
        return out
    with get_context("fork").Pool(workers, initializer=_init, initargs=(parser,)) as p:
        cs = max(1, warmup // (workers * 4))
        p.map(_chunk, [w[i:i + cs] for i in range(0, len(w), cs)])
        for rep in range(reps):
            xs = timed[rep * per_rep:(rep + 1) * per_rep]
            cs = max(1, len(xs) // (workers * 4))
            chunks = [xs[i:i + cs] for i in range(0, len(xs), cs)]
            t0 = perf_counter()
            p.map(_chunk, chunks)
            out.append({"rep": rep + 1, "strings": len(xs), "total_s": perf_counter() - t0})
    return out


if __name__ == "__main__":
    ap = ArgumentParser()
    ap.add_argument("mode", choices=["gate", "time"])
    ap.add_argument("parser", choices=PARSERS)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--per-rep", type=int, default=1000)
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--column", action="store_true", help="DuckDB: one vectorised query per repetition")
    ap.add_argument("--gate-file", default="gate.jsonl")
    ap.add_argument("--pool-file", default="pool.jsonl")
    ap.add_argument("--roster-dir", default=".")
    a = ap.parse_args()
    if a.mode == "gate":
        print(json.dumps(gate(a.parser, a.gate_file, a.roster_dir), ensure_ascii=False))
    else:
        pool = [json.loads(l)["input"] for l in open(a.pool_file)]
        reps = timing(a.parser, pool, a.workers, a.per_rep, a.reps, a.warmup, a.column)
        for r in reps:
            print(json.dumps({"parser": a.parser, "runtime": "python", "workers": a.workers,
                              "batch": "column" if a.column else "row", **r,
                              "strings_per_s": r["strings"] / r["total_s"],
                              "ms_per_string": 1000 * r["total_s"] / r["strings"]}), flush=True)
