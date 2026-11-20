"""
dataprep_worker.py: dataprep-null, one value at a time, in DataPrep's own Python 3.10 environment (DataPrep 0.4.4 does
not install on newer Pythons). Standalone: it imports nothing of messy_datetimes.

The call is the timing harness's (timings/harness/bench_dataprep.py row): clean_date on a one-row DataFrame with
output_format "YYYY-MM-DD hh:mm:ss", the first space turned into "T"; a value DataPrep raises on has no answer. One
value per call because a column-at-a-time call loses every value of the batch to one bad value.

    $DATAPREP_PYTHON -I dataprep_worker.py < inputs.jsonl > answers.jsonl
    stdin  one {"input": s} per line;  stdout one {"answer": iso or null, "ms": float} per line, in order

MESSY_DATETIMES_STRICT=1 (the ambiguous verb): clean_date marks a value it cannot read as NaN, so an exception is a
harness error and ends the worker (non-zero exit); each answer line also carries the warnings of its call.
"""
import json
import os
import sys
import warnings
from time import perf_counter

FMT = "YYYY-MM-DD hh:mm:ss"


def main():
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")    # the answers; anything the library prints goes to stderr
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    strict = os.environ.get("MESSY_DATETIMES_STRICT") == "1"
    if not strict:
        warnings.filterwarnings("ignore")
    import pandas as pd
    from dataprep.clean import clean_date

    def iso(v):
        if v is None or (isinstance(v, float) and pd.isna(v)) or pd.isna(v):
            return None
        return str(v).strip().replace(" ", "T", 1)

    def row(s):
        if strict:
            res = clean_date(pd.DataFrame({"x": [s]}), "x", output_format=FMT, report=False)
            return iso(res["x_clean"].iloc[0])
        try:
            res = clean_date(pd.DataFrame({"x": [s]}), "x", output_format=FMT, report=False)
            return iso(res["x_clean"].iloc[0])
        except Exception:
            return None

    for line in sys.stdin:
        if not line.strip():
            continue
        s = json.loads(line)["input"]
        if strict:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                t0 = perf_counter()
                a = row(s)
                ms = 1000 * (perf_counter() - t0)
            out.write(json.dumps({"answer": a, "ms": ms, "warnings": [f"{w.category.__name__}: {w.message}" for w in caught]},
                                 ensure_ascii=False) + "\n")
            out.flush()
            continue
        t0 = perf_counter()
        a = row(s)
        ms = 1000 * (perf_counter() - t0)
        out.write(json.dumps({"answer": a, "ms": ms}, ensure_ascii=False) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
