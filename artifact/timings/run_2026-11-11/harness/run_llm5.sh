#!/bin/bash
# run_llm5.sh: Step 4 (2026-11-11), after run_llm3.sh: the two experiments of make_step4_extra2.py, one request in
# flight, the open model on card 1.
#     (nohup bash ~/step4_timing/run_llm5.sh > ~/step4_timing/llm5.status 2>&1 < /dev/null &)
S=$HOME/step4_timing
until grep -q "^EXTRA_DONE" $S/llm3.status; do sleep 20; done
. $HOME/wdc1/wdc1_env.sh
set -a; . $HOME/.env; set +a
export CUDA_VISIBLE_DEVICES=1
for m in anthropic-claude-5.5-haiku/cot_fs2 vllm-qwen3_4b_it_greedy/direct1_conv; do
    X=datetime/step4/realtime/$m
    echo "$(date -u +%FT%T) start $X; load $(cut -d" " -f1-3 /proc/loadavg); cards $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr "\n" " ")"
    HF_HUB_OFFLINE=1 timeout 5400 $PY run_experiment.py $X --overwrite 2>&1 | gzip > $S/logs/realtime__$(echo $m | tr / _).log.gz
    echo "$(date -u +%FT%T) exit ${PIPESTATUS[0]} $X"
done
echo EXTRA2_DONE
