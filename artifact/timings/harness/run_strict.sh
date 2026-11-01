#!/bin/bash
# run_strict.sh: the 18th configuration, dateparser-strict (STRICT_PARSING), on the WDC sets still missing it (2026-10-24)
cd ~/dtbench; PY=~/.virtualenvs/dtbench-py/bin/python; export TZ=Europe/Zurich
for W in fullskel pert1 amb1; do echo "$(date +%T) $W"; $PY $W/wild_py.py dateparser-strict > $W/pred_dateparser-strict.jsonl 2>>$W/err_strict || echo FAILED; wc -l $W/pred_dateparser-strict.jsonl; done
echo "$(date +%T) STRICT_DONE"
