"""
prompts: the eight prompts of the paper, verbatim (section 'Language models'; registry/prompts.json), with the two ablation prompts
and the batched prompt of the in-prompt batching experiment; and the two prompts of the benchmark's construction, the
filter's questionnaire (section 'LLM inspection', verb pool) and the reader's labelling instructions (section 'Labelling and validation', verb label).

    messy-datetimes prompts                                   one line per prompt, then every prompt verbatim
    messy-datetimes prompts --show direct2                    its system prompt and user prompt, verbatim
    messy-datetimes prompts --show cot_fs2 --value "13-10-2025"   the request a model receives for one value
    messy-datetimes prompts --show batched --value 2019, --value "Tue, 29 Aug 2023 22:26:28 +0530"
    messy-datetimes prompts --show questionnaire              the filter's questionnaire, verbatim
    messy-datetimes prompts --show reading --value "5 mai 2023"   the request the reader receives for one string

{input_sequence} stands for the value a system reads (the tier row's input).
"""
import json

from messy_datetimes.registry import load
from messy_datetimes.runners.llm import render, render_batched

# the two prompts of the construction, verbatim from the code that sends them (never a copy): id -> name, verb
CONSTRUCTION = {"questionnaire": ("The filter's questionnaire, answered once per format (section 'LLM inspection')", "pool"),
                "reading": ("The reader's labelling instructions, first and second reader (section 'Labelling and validation')", "label"),
                "induction": ("The induction prompt: a parser for one column's k values", "generate"),
                "induction_repair": ("The repair turn of the induction prompt, after an exception", "generate")}


def construction(pid: str, value: str = None) -> tuple:
    """
    :param pid: questionnaire | reading
    :param value: a string to render the request for; None for the placeholder
    :return: (system prompt, user message) as the verb pool or label sends them
    """
    import json as _json
    if pid == "questionnaire":   # imported here: the rebuild modules load the lexicon
        from messy_datetimes.rebuild.purity import QUESTIONNAIRE, questionnaire_request
        return QUESTIONNAIRE, (questionnaire_request(value)["messages"][1]["content"] if value is not None
                               else "String (JSON-escaped): " + _json.dumps("{string}"))
    if pid in ("induction", "induction_repair"):
        from messy_datetimes import induction
        system, user = induction.render([value if value is not None else "{value 1}"] if value is not None else ["{value 1}", "{value 2}"])
        return (system, user) if pid == "induction" else (system, induction.repair_prompt("{traceback}"))
    from messy_datetimes.rebuild.label import READING_PROMPT, user_message
    return READING_PROMPT, user_message({"input": value if value is not None else "{string}"})

EPILOG = __doc__.split("\n\n", 1)[1]


def add_arguments(p):
    p.add_argument("--show", metavar="PROMPT", help="print one prompt verbatim (an id of the list)")
    p.add_argument("--value", action="append", help="render the prompt for this value (repeat it for the batched prompt)")
    p.add_argument("--json", action="store_true", help="print the registry (or the --show entry) as JSON")


def main(a) -> int:
    reg = load("prompts")["prompts"]
    if a.show in CONSTRUCTION:
        name, verb = CONSTRUCTION[a.show]
        system, user = construction(a.show, a.value[0] if a.value else None)
        if a.json:
            print(json.dumps({"id": a.show, "name": name, "verb": verb, "system": system, "user": user}, ensure_ascii=False, indent=1))
            return 0
        print(f"{a.show}: {name}; sent by the verb {verb}")
        print(f"\n--- system ---\n{system}\n\n--- user ---\n{user}")
        return 0
    if a.show:
        if a.show not in reg:
            print(f"unknown prompt '{a.show}'; prompts: {', '.join(list(reg) + list(CONSTRUCTION))}")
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
              "batched": "in-prompt batching", "ambiguous": "order-ambiguous dates (verb ambiguous --model)"}
    for group, title in groups.items():
        print(f"{title}:")
        for pid, p in reg.items():
            if p["group"] == group:
                print(f"  {pid:16s} {p['name']:52s} system: {p['system_prompt_name']}")
    print("construction of the benchmark:")
    for pid, (name, verb) in CONSTRUCTION.items():
        print(f"  {pid:16s} {name} (verb {verb})")
    for pid, pr in reg.items():
        if pr["group"] == "batched":
            system, user = render_batched(["<value 1>", "<value 2>", "<value 3>"])
        else:
            system, user = pr["system"], pr["template"]
        print(f"\n=== {pid}: {pr['name']}\n--- system ---\n{system}\n\n--- user ---\n{user}")
    for pid, (name, verb) in CONSTRUCTION.items():
        system, user = construction(pid)
        print(f"\n=== {pid}: {name}; sent by the verb {verb}\n--- system ---\n{system}\n\n--- user ---\n{user}")
    return 0
