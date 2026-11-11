"""make_step4_extra.py: Step 4 (2026-11-11), four more realtime experiments of the one timing run: the prompts whose
tokens price the rows of Table wild_per_million (Claude Haiku 5.5, GPT-5.4 mini and nano with the conventions prompt,
Phi-4 Mini step by step with two examples), so that the table's latency and cost describe the same prompt.
  python make_step4_extra.py <phd root>
"""
import json, sys
from os import makedirs, path
ROOT = sys.argv[1]
STYLES = {"direct1_conv": "translate_datetime_to_iso8601_wdc1_direct_prompt_1_conv", "cot_fs2": "translate_datetime_to_iso8601_wdc1_cot1_fs2"}
EXTRA = [("anthropic", "generic/claude-5.5-haiku", "direct1_conv"), ("openai_chatgpt", "generic/gpt-5.4-mini", "direct1_conv"),
         ("openai_chatgpt", "generic/gpt-5.4-nano", "direct1_conv"), ("vllm", "phi_4_mini_it_greedy", "cot_fs2")]
for backend, config, style in EXTRA:
    name = {"openai_chatgpt": "openai"}.get(backend, backend) + "-" + config.split("/")[-1]
    d = path.join(ROOT, "phd", "experiments", "experiments", "datetime", "step4", "realtime", name, style)
    makedirs(d, exist_ok=True)
    json.dump({"model": {"name": backend, "config": config, "template": STYLES[style]}, "prompt": {"max_tokens": 3000},
               "benchmark": {"name": "datetime/wdc.1_sub", "num_obs": 200, "randomise": False, "comparator": "str"}},
              open(path.join(d, "experiment.hjson"), "w"), indent=4)
    print(f"datetime/step4/realtime/{name}/{style}")
