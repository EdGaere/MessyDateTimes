#!/bin/bash
# brief C1 (2026-11-20, claude): Claude Haiku 5.5 and GPT-5.4 mini on the order-ambiguous sample, from evertables-1
set -u
cd /home/edward/MessyDateTimes-ambiguous
set -a; . /home/edward/SerenTec/.env; set +a
export PYTHONPATH=artifact/src
PY=/home/edward/venvs/serentec/bin/python
for M in claude-haiku-5.5 gpt-5.4-mini; do
  $PY -m messy_datetimes.cli ambiguous --out ambiguous --model $M --concurrency 8 --boot 2000 > ambiguous/run_c1_$M.log 2>&1
  echo "$M rc=$?" >> ambiguous/run_c1_api.status
done
echo DONE >> ambiguous/run_c1_api.status
