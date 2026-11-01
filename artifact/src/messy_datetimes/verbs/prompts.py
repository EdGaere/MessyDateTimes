"""
prompts: the eight prompts of the paper, verbatim (Section 4.3; registry/prompts.json), with the two ablation prompts
and the batched prompt of the in-prompt batching experiment.

    messy-datetimes prompts                                   one line per prompt
    messy-datetimes prompts --show direct2                    its system prompt and user prompt, verbatim
    messy-datetimes prompts --show cot_fs2 --value "13-10-2025"   the request a model receives for one value
    messy-datetimes prompts --show batched --value 2019, --value "Tue, 29 Aug 2023 22:26:28 +0530"

{input_sequence} stands for the value a system reads (the tier row's input).
"""
import json

from messy_datetimes.registry import load
from messy_datetimes.runners.llm import render, render_batched

EPILOG = __doc__.split("\n\n", 1)[1]


def add_arguments(p):
    p.add_argument("--show", metavar="PROMPT", help="print one prompt verbatim (an id of the list)")
    p.add_argument("--value", action="append", help="render the prompt for this value (repeat it for the batched prompt)")
    p.add_argument("--json", action="store_true", help="print the registry (or the --show entry) as JSON")


def main(a) -> int:
    reg = load("prompts")["prompts"]
    if a.show:
        if a.show not in reg:
            print(f"unknown prompt '{a.show}'; prompts: {', '.join(reg)}")
            return 2
        p = reg[a.show]
        if a.json:
            print(json.dumps(p, ensure_ascii=False, indent=1))
            return 0
        if a.value:
            system, user = render_batched(a.value) if p["group"] == "batched" else render(a.show, a.value[0])
        elif p["group"] == "batched":
            system, user = render_batched(["<value 1>", "<value 2>", "<value 3>"])
        else:
            system, user = p["system"], p["template"]
        print(f"{a.show}: {p['name']}" + (f" (harness template {p['harness_template']})" if p["harness_template"] else ""))
        print(f"\n--- system ({p['system_prompt_name']}) ---\n{system}\n\n--- user ---\n{user}")
        if p["group"] == "batched":
            print(f"\n{p['description']}")
        return 0
    if a.json:
        print(json.dumps(load("prompts"), ensure_ascii=False, indent=1))
        return 0
    groups = {"paper": "the eight prompts", "ablation": "ablation (Claude Haiku 5.5, second-stage subsample)",
              "batched": "in-prompt batching"}
    for group, title in groups.items():
        print(f"{title}:")
        for pid, p in reg.items():
            if p["group"] == group:
                print(f"  {pid:16s} {p['name']:52s} system: {p['system_prompt_name']}")
    return 0
