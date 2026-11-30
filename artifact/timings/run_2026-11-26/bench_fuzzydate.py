"""
bench_fuzzydate.py: Step 4 (2026-11-11). bench_py.py cannot time fuzzydate: its Rust core panics on some strings of the
pool (also of pool_fd.jsonl, e.g. a Korean month), the PanicException is a BaseException, and bench_py.py's wrapper
catches Exception only, so the harness stops in the warm-up (as it did in the October run: no fuzzydate line in
parsers_mkt/timing_wdc.jsonl). This script times it in the same protocol (bench_py.py timing: 1,000 warm-up strings of
pool.jsonl, then ten repetitions of 1,000) with the wrapper of the accuracy run (wild_py.py: a panic is no answer).

    cd ~/dtbench/timing_wdc && TZ=Europe/Zurich taskset -c 8 $PY ~/step4_timing/bench_fuzzydate.py >> ~/step4_timing/timing_wdc.jsonl
"""
import json
from time import perf_counter

import fuzzydate as fd


def f(s):
    try:
        return fd.to_datetime(s).isoformat()
    except BaseException as e:      # pyo3 PanicException
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        return None


pool = [json.loads(l)["input"] for l in open("pool.jsonl")]
for s in pool[:1000]:
    f(s)
timed = pool[1000:]
for rep in range(10):
    xs = timed[rep * 1000:(rep + 1) * 1000]
    t0 = perf_counter()
    for s in xs:
        f(s)
    secs = perf_counter() - t0
    print(json.dumps({"parser": "fuzzydate-null", "runtime": "python", "workers": 1, "batch": "row", "rep": rep + 1,
                      "strings": len(xs), "total_s": secs, "strings_per_s": len(xs) / secs,
                      "ms_per_string": 1000 * secs / len(xs), "note": "bench_fuzzydate.py: panics caught as no answer"}), flush=True)
