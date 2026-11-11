"""make_step4_extra2.py: Step 4 (2026-11-11), two more realtime experiments of the one timing run: the prompts whose
latencies the prose of Section 5 states: Claude Haiku 5.5 step by step with two examples (its slowest timed prompt,
"at up to"), and Qwen3 4B with thinking on under the conventions prompt (the open model closest on both tasks).
  python make_step4_extra2.py <phd root>
"""
import json, sys
from os import makedirs, path
ROOT = sys.argv[1]
STYLES = {"direct1_conv": "translate_datetime_to_iso8601_wdc1_direct_prompt_1_conv", "cot_fs2": "translate_datetime_to_iso8601_wdc1_cot1_fs2"}
EXTRA = [("anthropic", "generic/claude-5.5-haiku", "cot_fs2"), ("vllm", "qwen3_4b_it_greedy", "direct1_conv")]
for backend, config, style in EXTRA:
    name = {"openai_chatgpt": "openai"}.get(backend, backend) + "-" + config.split("/")[-1]
    d = path.join(ROOT, "phd", "experiments", "experiments", "datetime", "step4", "realtime", name, style)
    makedirs(d, exist_ok=True)
    json.dump({"model": {"name": backend, "config": config, "template": STYLES[style]}, "prompt": {"max_tokens": 3000},
               "benchmark": {"name": "datetime/wdc.1_sub", "num_obs": 200, "randomise": False, "comparator": "str"}},
              open(path.join(d, "experiment.hjson"), "w"), indent=4)
    print(f"datetime/step4/realtime/{name}/{style}")
