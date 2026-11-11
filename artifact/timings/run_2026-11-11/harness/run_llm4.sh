#!/bin/bash
# run_llm4.sh: Step 4 (2026-11-11), the rest of run_llm2.sh. Only Phi-4 Mini was still in the Hugging Face cache of
# mtec-mkt-gpu01 (the other open models were removed after the October runs), so vLLM could not start offline. This
# script fetches the ten repositories first (snapshots recorded in hf_snapshots.txt), then times the ten open models on
# card 1, one request in flight, then starts the three repeated batch runs of the API models.
#     (nohup bash ~/step4_timing/run_llm4.sh >> ~/step4_timing/llm.status 2>&1 < /dev/null &)
S=$HOME/step4_timing
. $HOME/wdc1/wdc1_env.sh
set -a; . $HOME/.env; set +a
export CUDA_VISIBLE_DEVICES=1
echo "$(date -u +%FT%T) fetching models"
$HOME/.virtualenvs/vllm/bin/python - > $S/hf_snapshots.txt 2> $S/hf_download.err <<'PYEOF'
from huggingface_hub import snapshot_download
for m in ["Qwen/Qwen3-4B", "google/gemma-3-4b-it", "tiiuae/Falcon3-3B-Instruct", "meta-llama/Llama-3.2-3B-Instruct",
          "HuggingFaceTB/SmolLM2-1.7B-Instruct", "Qwen/Qwen3-1.7B", "google/gemma-3-1b-it", "meta-llama/Llama-3.2-1B-Instruct",
          "allenai/OLMo-2-0425-1B-Instruct", "Qwen/Qwen3-0.6B", "microsoft/Phi-4-mini-instruct"]:
    print(m, snapshot_download(m), flush=True)
PYEOF
echo "$(date -u +%FT%T) fetch exit $? ($(wc -l < $S/hf_snapshots.txt) of 11 snapshots)"
[ "$(wc -l < $S/hf_snapshots.txt)" = 11 ] || { echo FETCH_FAILED; exit 1; }
sleep 60   # let the load settle
RT="vllm-qwen3_4b_it_greedy_nothink/direct2 vllm-gemma_3_4b_it_greedy/direct2 vllm-falcon_3b_it_greedy/direct2 vllm-llama_3.2_3B_it_greedy/direct2
vllm-smollm2_1.7b_it_greedy/direct2 vllm-qwen3_1.7b_it_greedy/direct1 vllm-gemma_3_1b_it_greedy/direct2 vllm-llama_3.2_1B_it_greedy/direct2
vllm-olmo_1b_it_greedy/direct2 vllm-qwen3_0.6b_it_greedy/fs1"
for m in $RT; do
    X=datetime/step4/realtime/$m
    echo "$(date -u +%FT%T) start $X; load $(cut -d" " -f1-3 /proc/loadavg); cards $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr "\n" " ")"
    HF_HUB_OFFLINE=1 timeout 3600 $PY run_experiment.py $X --overwrite 2>&1 | gzip > $S/logs/realtime__$(echo $m | tr / _).log.gz
    echo "$(date -u +%FT%T) exit ${PIPESTATUS[0]} $X"
done
echo REALTIME_DONE
for k in 1 2 3; do
  for m in anthropic-claude-5.5-haiku/direct1 openai-gpt-5.4-mini/direct2 openai-gpt-5.4-nano/direct2; do
    X=datetime/step4/rep$k/$m
    ( echo "$(date -u +%FT%T) start $X"; $PY run_experiment_batch.py $X --overwrite > $S/logs/rep${k}__$(echo $m | tr / _).log 2>&1; echo "$(date -u +%FT%T) exit $? $X" ) &
    sleep 5
  done
done
wait
echo STEP4_LLM_DONE
