"""make_step4_experiments.py: experiment folders of Step 4 (2026-11-11).
  datetime/step4/realtime/<backend>-<config>/<style>   200 rows of wdc.1_sub, one request at a time (the stored protocol),
                                                       the prompt of the model's row in Table wild_parsing
  datetime/step4/rep<k>/<backend>-<config>/<style>     the silver tier (datetime/wdc.silver: the distinct inputs of
                                                       family_sample.jsonl), batch API, k = 1..3
  python make_step4_experiments.py <phd root> <family_sample.jsonl>
"""
import gzip, json, sys
from os import makedirs, path
ROOT, FAM = sys.argv[1:3]
STYLES = {"direct1": "translate_datetime_to_iso8601_v2_direct_prompt_1", "direct2": "translate_datetime_to_iso8601_v2_direct_prompt_2",
          "direct1_conv": "translate_datetime_to_iso8601_wdc1_direct_prompt_1_conv", "fs1": "translate_datetime_to_iso8601_wdc1_fs1",
          "fs2": "translate_datetime_to_iso8601_wdc1_fs2", "cot": "translate_datetime_to_iso8601_wdc1_cot1",
          "cot_fs1": "translate_datetime_to_iso8601_wdc1_cot1_fs1", "cot_fs2": "translate_datetime_to_iso8601_wdc1_cot1_fs2"}
TABLE = [("anthropic", "generic/claude-5.5-haiku", "direct1"), ("openai_chatgpt", "generic/gpt-5.4-mini", "direct2"),
         ("openai_chatgpt", "generic/gpt-5.4-nano", "direct2"), ("vllm", "phi_4_mini_it_greedy", "cot_fs1"),
         ("vllm", "qwen3_4b_it_greedy_nothink", "direct2"), ("vllm", "gemma_3_4b_it_greedy", "direct2"),
         ("vllm", "falcon_3b_it_greedy", "direct2"), ("vllm", "llama_3.2_3B_it_greedy", "direct2"),
         ("vllm", "smollm2_1.7b_it_greedy", "direct2"), ("vllm", "qwen3_1.7b_it_greedy", "direct1"),
         ("vllm", "gemma_3_1b_it_greedy", "direct2"), ("vllm", "llama_3.2_1B_it_greedy", "direct2"),
         ("vllm", "olmo_1b_it_greedy", "direct2"), ("vllm", "qwen3_0.6b_it_greedy", "fs1")]
B = path.join(ROOT, "phd", "benchmarks", "datetime")
known = {}
for b in ("wdc.1", "wdc.full_new"):
    for x in json.load(gzip.open(path.join(B, b, "benchmark.json.gz")))["data"]:
        known[x["input"]] = x["target"]
inputs = list(dict.fromkeys(json.loads(l)["input"] for l in open(FAM)))
assert all(i in known for i in inputs), sum(i not in known for i in inputs)
makedirs(path.join(B, "wdc.silver"), exist_ok=True)
with gzip.open(path.join(B, "wdc.silver", "benchmark.json.gz"), "wt") as f:
    json.dump({"meta": {"name": "datetime/wdc.silver", "source": "family_sample.jsonl, distinct inputs, in order", "n": len(inputs)},
               "data": [{"idx": i, "input": s, "target": known[s]} for i, s in enumerate(inputs)]}, f, ensure_ascii=False)
def write(sub, backend, config, style, bench, n):
    name = {"openai_chatgpt": "openai"}.get(backend, backend) + "-" + config.split("/")[-1]
    d = path.join(ROOT, "phd", "experiments", "experiments", "datetime", "step4", sub, name, style)
    makedirs(d, exist_ok=True)
    json.dump({"model": {"name": backend, "config": config, "template": STYLES[style]}, "prompt": {"max_tokens": 3000},
               "benchmark": {"name": bench, "num_obs": n, "randomise": False, "comparator": "str"}},
              open(path.join(d, "experiment.hjson"), "w"), indent=4)
    return f"datetime/step4/{sub}/{name}/{style}"
out = [write("realtime", b, c, s, "datetime/wdc.1_sub", 200) for b, c, s in TABLE]
for k in (1, 2, 3):
    out += [write(f"rep{k}", b, c, s, "datetime/wdc.silver", len(inputs)) for b, c, s in TABLE[:3]]
print(len(inputs), "inputs;", "\n".join(out))
