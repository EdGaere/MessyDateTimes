"""
infer: run a deterministic column inferrer over the column tier: for each column and k, the system reads the column's
first k prompt strings, infers a format or a type, and reads the column's held-out strings.

    messy-datetimes infer --system lubridate --tier columns_seed20261101.jsonl.gz
    messy-datetimes infer --system duckdb --tier columns_seed20261101.jsonl.gz --k 10,100 --cell m1,m10-any

Systems (messy_datetimes.inferrers): hi-dateinfer, lubridate, pandas, pandas-utc, polars, duckdb, and the per-value
parsers dateparser and dateparser-strict (they read no k values). A column enters a k
only with at least k prompt strings (k is never capped). The run is single-threaded (Polars and DuckDB with one
thread); the paper's timings pin it to one core of the latency machine (taskset -c 15).

Output: the answers file, one line per (column, k, held-out string), {"system", "column_id", "k", "id", "answer"},
which `score --tier <the column tier>` reads; beside it <out>.runs.jsonl, one line per (column, k): system, version,
condition, host, date, cell, column, m, scope, seed, k, held-out strings, inference seconds, parsing seconds (the
share of the library's call spent on the held-out strings) and per value, and what was inferred (format or type,
whether the library raised); and <out>.meta.json: the system, its versions, the machine, CPU and cores, the tier and its
SHA-256.
"""
import hashlib
import json
import os
import platform
import sys
import time
import warnings
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

EPILOG = __doc__.split("\n\n", 1)[1]
KS = (1, 10, 100, 1000)


def add_arguments(p):
    from messy_datetimes.inferrers import SYSTEMS
    p.add_argument("--system", required=True, choices=SYSTEMS, help="the inferrer")
    p.add_argument("--tier", required=True, help="the column tier (from `columns`), .jsonl.gz")
    p.add_argument("--k", default="1,10,100,1000", help="the k values, comma separated (default 1,10,100,1000)")
    p.add_argument("--cell", help="only these cells, comma separated (default every cell)")
    p.add_argument("--limit", type=int, help="only the first N columns of each cell")
    p.add_argument("--host", default="local", help="where it runs, for the records (default local)")
    p.add_argument("--out", help="the answers file (default answers_<system>_columns.jsonl)")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def read_columns(tier):
    """{column_id: {"meta": the column's fields, "prompt": [inputs], "held": [(id, input)]}} in the tier's order"""
    from messy_datetimes.tiers import read_jsonl
    cols = {}
    for r in read_jsonl(Path(tier)):
        c = cols.setdefault(r["column_id"], {"meta": {k: r[k] for k in ("cell", "m", "scope", "seed", "column_weight")},
                                             "prompt": [], "held": []})
        (c["prompt"] if r["role"] == "prompt" else c["held"]).append((r["position"], r["id"], r["input"]))
    for c in cols.values():
        c["prompt"] = [s for _, _, s in sorted(c["prompt"])]
        c["held"] = [(i, s) for _, i, s in sorted(c["held"])]
    return cols


def machine():
    cpu = None
    try:
        cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except (OSError, StopIteration):
        pass
    cores = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    return {"host": platform.node(), "cpu": cpu, "cores": cores, "python": platform.python_version(),
            "platform": platform.platform()}


def main(a) -> int:
    os.environ.setdefault("POLARS_MAX_THREADS", "1")       # before polars is imported
    warnings.simplefilter("ignore")                         # a library's warning printed inside a timed call
    from messy_datetimes.inferrers import CONDITIONS, Inferrer
    ks = [int(x) for x in a.k.split(",")]
    cells = set(a.cell.split(",")) if a.cell else None
    cols = read_columns(a.tier)
    by_cell = defaultdict(list)
    for cid, c in cols.items():
        if cells is None or c["meta"]["cell"] in cells:
            by_cell[c["meta"]["cell"]].append(cid)
    todo = [(cid, k) for cell, cids in by_cell.items() for cid in cids[:a.limit] for k in ks
            if len(cols[cid]["prompt"]) >= k]
    out = Path(a.out or f"answers_{a.system}_columns.jsonl")
    runs_path = out.with_name(out.name.replace(".jsonl", "") + ".runs.jsonl")
    sha = hashlib.sha256(Path(a.tier).read_bytes()).hexdigest()
    t_start = time.time()
    with Inferrer.open(a.system) as inf, open(out, "w", encoding="utf-8") as fa, \
            open(runs_path, "w", encoding="utf-8") as fr:
        versions = inf.versions()
        meta = {"system": a.system, "versions": versions, "condition": CONDITIONS[a.system], "tier": str(a.tier),
                "tier_sha256": sha, "k": ks, "cells": sorted(by_cell), "items": len(todo), "machine": machine(),
                "host": a.host, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "threads": {"POLARS_MAX_THREADS": os.environ.get("POLARS_MAX_THREADS"), "duckdb": 1}}
        Path(str(out) + ".meta.json").write_text(json.dumps(meta, indent=1) + "\n")
        log(f"{a.system} {versions}: {len(todo):,} (column, k) on {len(by_cell)} cells, cores {meta['machine']['cores']}")
        for n, (cid, k) in enumerate(todo, 1):
            c = cols[cid]
            ids, held = [i for i, _ in c["held"]], [s for _, s in c["held"]]
            r = inf.run(c["prompt"][:k], held)
            for i, ans in zip(ids, r.answers):
                fa.write(json.dumps({"system": a.system, "column_id": cid, "k": k, "id": i, "answer": ans},
                                    ensure_ascii=False) + "\n")
            fr.write(json.dumps({"system": a.system, "version": versions, "condition": CONDITIONS[a.system],
                                 "host": a.host, "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                 "column_id": cid, **{f: c["meta"][f] for f in ("cell", "m", "scope", "seed")}, "k": k,
                                 "held_out": len(held), "answered": sum(x is not None for x in r.answers),
                                 "infer_s": r.infer_s, "parse_s": r.parse_s, "parse_ms_per_value": 1000 * r.parse_s / len(held),
                                 "detail": r.detail}, ensure_ascii=False) + "\n")
            if n % 500 == 0 or n == len(todo):
                log(f"{n:,}/{len(todo):,} ({time.time() - t_start:.0f} s)")
    log(f"answers: {out}; runs: {runs_path}")
    return 0
