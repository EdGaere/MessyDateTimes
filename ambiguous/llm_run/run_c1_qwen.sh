#!/bin/bash
# run_c1_qwen.sh (2026-11-20, claude): brief C1, Qwen3 4B thinking off on the order-ambiguous sample, card 0
set -u
ulimit -n 65536
cd /local/home/gaeree/amb_20261119/c1
V=/local/home/gaeree/.virtualenvs/datetime-vllm/bin
export CUDA_VISIBLE_DEVICES=0
$V/vllm serve Qwen/Qwen3-4B --revision 1cfa9a7208912126459214e8b04321603b3df60c --dtype float16 --max-model-len 3584 --seed 42 --host 127.0.0.1 --port 8000 > vllm.log 2>&1 &
VP=$!
echo $VP > vllm.pid
date -u +%FT%TZ > gpu_start.txt
for i in $(seq 1 120); do curl -s http://127.0.0.1:8000/v1/models >/dev/null && break; sleep 5; done
PYTHONPATH=artifact/src $V/python -m messy_datetimes.cli ambiguous --out ambiguous --model qwen3-4b --reasoning off \
   --model-name Qwen/Qwen3-4B --base-url http://127.0.0.1:8000/v1 --concurrency 32 --boot 2000 > run_qwen.log 2>&1
echo "rc=$?" >> run_qwen.log
kill $VP; sleep 10; kill -9 $VP 2>/dev/null
date -u +%FT%TZ > gpu_end.txt
echo DONE >> run_qwen.log
