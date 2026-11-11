#!/bin/bash
# run_llm3.sh: Step 4 (2026-11-11), after the realtime runs of run_llm2.sh: the four experiments of make_step4_extra.py,
# one request in flight, the open model on card 1 (the API repeats of run_llm2.sh only poll meanwhile).
#     (nohup bash ~/step4_timing/run_llm3.sh > ~/step4_timing/llm3.status 2>&1 < /dev/null &)
S=$HOME/step4_timing
until grep -q "^REALTIME_DONE" $S/llm.status; do sleep 20; done
. $HOME/wdc1/wdc1_env.sh
set -a; . $HOME/.env; set +a
export CUDA_VISIBLE_DEVICES=1
for m in anthropic-claude-5.5-haiku/direct1_conv openai-gpt-5.4-mini/direct1_conv openai-gpt-5.4-nano/direct1_conv vllm-phi_4_mini_it_greedy/cot_fs2; do
    X=datetime/step4/realtime/$m
    echo "$(date -u +%FT%T) start $X; load $(cut -d" " -f1-3 /proc/loadavg); cards $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr "\n" " ")"
    HF_HUB_OFFLINE=1 $PY run_experiment.py $X --overwrite 2>&1 | gzip > $S/logs/realtime__$(echo $m | tr / _).log.gz
    echo "$(date -u +%FT%T) exit ${PIPESTATUS[0]} $X"
done
echo EXTRA_DONE
