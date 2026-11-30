"""
make_paper_timing.py: data/paper_timing.json, the paper's latencies and the cascade table's costs, from the paper's own
timing files (the ones of timings/), as the paper's generators compute them (step4_latency.py,
make_cascade_composed_tables.py, of the paper's sources).

    cd <the paper's source directory> && python <artifact>/tools/make_paper_timing.py <artifact>/src/messy_datetimes/data/paper_timing.json
"""
import json
import sys
from os import getcwd, path

OUT = path.abspath(sys.argv[1])
sys.path.insert(0, getcwd())
B = path.join(getcwd(), "wild", "wdc_full", "full", "bench_full")
load = lambda *p: json.load(open(path.join(B, *p)))
import step4_latency                                                                # noqa: E402

points = json.load(open(path.join("Tables", "latency_points.json")))
ms = {p["key"]: p["latency_ms"] for p in points if p["latency_ms"] is not None}
for k in list(step4_latency._MS):
    ms.setdefault(k, step4_latency.parser_ms(k))                                    # the merged configurations too
GPU_PER_HOUR = 0.99                                                                 # RunPod, one RTX 6000 Ada
old, usage, check = load("cascade", "scores_cascade.json"), load("step4_timing", "usage.json"), \
    load("cascade_composed", "timing", "timing_check.json")
p_in, p_out = old["price"]["claude_in_per_mtok"], old["price"]["claude_out_per_mtok"]
u = usage["rep1/anthropic-claude-5.5-haiku/direct1"]["batch"]
tokens = {"claude-table": (u["input_tokens"] / u["requests"], u["output_tokens"] / u["requests"]),
          "claude-conv": (old["claude_tokens_per_call"]["input"], old["claude_tokens_per_call"]["output"])}
SECOND = [("claude-table", "anthropic-claude-5.5-haiku", "direct1", "direct1_full"),
          ("claude-conv", "anthropic-claude-5.5-haiku", "direct1_conv", "direct1_conv_full"),
          ("qwen4b-table", "vllm-qwen3_4b_it_greedy_nothink", "direct2", "direct2"),
          ("qwen4b-conv", "vllm-qwen3_4b_it_greedy_nothink", "direct1_conv", "direct1_conv")]
FIRST = {"dateparser-strict": "dateparser-strict", "dateparser-null": "dateparser", "dateutil-fuzzy": "dateutil-fuzzy"}
second, ratio = {}, {}
for k, model, style, answers in SECOND:
    m = step4_latency.llm_ms(model, style) or check[k]["alone_ms"]
    s = f"{model}__{answers}"
    if k in tokens:
        t = tokens[k]
        second[s] = {"ms": m, "paid_by": "token", "tokens_per_call": list(t), "usd_per_million": t[0] * p_in + t[1] * p_out}
    else:
        second[s] = {"ms": m, "paid_by": "hour", "usd_per_million": m * 1e6 / 1000 / 3600 * GPU_PER_HOUR}
    for f, name in FIRST.items():
        ratio[f"{f}|{s}"] = check[k]["first"][name]["ratio"]
json.dump({"source": "timings/ (mean per value, one value at a time; a language model without the run's first request); "
                     "the cascade table's inputs: cascade timing check of 200 strings, list prices of November 2026, "
                     "RTX 6000 Ada at USD 0.99 per hour",
           "ms": dict(sorted(ms.items())), "cascade": {"second": second, "ratio": ratio}}, open(OUT, "w"), indent=1)
print(len(ms), "systems")
