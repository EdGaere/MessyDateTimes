"""
bench_step5.py: latency of the four configurations of run_step5_engines.py, in the protocol of the paper's timing run
(step4_timing/bench_step2.py): the harness's own pool (pool.jsonl), 1,000 warm-up strings, then ten repetitions of
1,000 strings, one value at a time, one worker pinned to one core. The parse functions are make(config, timing=True):
for MySQL one CAST per value over a connection on the same host (mysql-strict: and the statement that reads the
warnings back), without the second session that the accuracy run uses to tell whether an offset was read.

    TZ=UTC MYSQL_PORT=... taskset -c 8 python bench_step5.py <config> --pool-file pool.jsonl   (lines as timing_wdc.jsonl)
"""
import json
from argparse import ArgumentParser
from time import perf_counter

from run_step5_engines import CONFIGS, make

ap = ArgumentParser()
ap.add_argument("parser", choices=CONFIGS)
ap.add_argument("--per-rep", type=int, default=1000)
ap.add_argument("--reps", type=int, default=10)
ap.add_argument("--warmup", type=int, default=1000)
ap.add_argument("--pool-file", default="pool.jsonl")
a = ap.parse_args()
pool = [json.loads(l)["input"] for l in open(a.pool_file)]
f, ver = make(a.parser, timing=True)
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
