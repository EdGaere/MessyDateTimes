"""
wild_py.py: run the Python parsers of Table 2 on the WDC full-harvest samples (stratified 5,000 + proportional draw), on their native
call, through bench_py.make (Python parsers) or bench_dataprep.row (DataPrep), the same functions the
gate holds identical to Table 2. Every call gets the same fixed reference "now" (wild.refms).

    cd ~/dtbench && $PY fullfam/wild_py.py <parser> > fullfam/pred_<parser>.jsonl
    cd ~/dtbench && $DP fullfam/wild_py.py dataprep-null > fullfam/pred_dataprep-null.jsonl
"""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, ".")
parser = sys.argv[1]
rows = [json.loads(l) for l in open("fullfam/wild_inputs.jsonl")]
ms = int(open("fullfam/wild.refms").readline())
ref = datetime.fromtimestamp(ms / 1000, ZoneInfo("Europe/Zurich")).replace(tzinfo=None)

if parser == "dataprep-null":
    from bench_dataprep import row
    f = lambda s, ref: row(s)
else:
    from bench_py import make
    f = make(parser)

for r in rows:
    # NOTE: fuzzydate's Rust core panics on some non-ASCII input (U+202F); the PanicException is a BaseException, which
    # the bench's `except Exception` does not catch, and it kills the process. Recorded as a crash (no answer).
    try:
        p, crash = f(r["input"], ref), None
    except Exception:
        raise
    except BaseException as e:
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        p, crash = None, f"{type(e).__name__}: {str(e)[:120]}"
    print(json.dumps({"parser": parser, "row_id": r["row_id"], "prediction": p, **({"crash": crash} if crash else {})},
                     ensure_ascii=False), flush=True)
