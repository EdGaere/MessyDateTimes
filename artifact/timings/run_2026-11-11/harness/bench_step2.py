"""
bench_step2.py: latency of the five Step 2 configurations, in the protocol of bench_py.py (timing, one worker): the
harness's own pool (pool.jsonl), 1,000 warm-up strings, then ten repetitions of 1,000 strings, one value at a time.
The parse functions are those of step2_systems/run_step2_systems.py (make), imported unchanged. PostgreSQL: one
statement per value over a connection on the same host, so the latency includes the client round trip.

    TZ=UTC PGHOST=... python bench_step2.py <config> --pool-file pool.jsonl     (lines in the format of timing_wdc.jsonl)
"""
import json
import sys
import warnings
from argparse import ArgumentParser
from time import perf_counter

from run_step2_systems import CONFIGS, make

warnings.simplefilter("ignore")      # pandas warns per value about dayfirst; the accuracy run printed them to stderr
ap = ArgumentParser()
ap.add_argument("parser", choices=CONFIGS)
ap.add_argument("--per-rep", type=int, default=1000)
ap.add_argument("--reps", type=int, default=10)
ap.add_argument("--warmup", type=int, default=1000)
ap.add_argument("--pool-file", default="pool.jsonl")
a = ap.parse_args()
pool = [json.loads(l)["input"] for l in open(a.pool_file)]
f, ver = make(a.parser)
print(json.dumps({"event": "version", "parser": a.parser, **ver}), flush=True)
for s in pool[:a.warmup]:
    f(s)
timed = pool[a.warmup:]
for rep in range(a.reps):
    xs = timed[rep * a.per_rep:(rep + 1) * a.per_rep]
    t0 = perf_counter()
    for s in xs:
        f(s)
    secs = perf_counter() - t0
    print(json.dumps({"parser": a.parser, "runtime": "python", "workers": 1, "batch": "row", "rep": rep + 1,
                      "strings": len(xs), "total_s": secs, "strings_per_s": len(xs) / secs,
                      "ms_per_string": 1000 * secs / len(xs)}), flush=True)
