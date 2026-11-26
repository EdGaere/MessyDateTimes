"""
models: the language models of the paper and their settings (section "Language models"; registry/models.json).

    messy-datetimes models                          one line per row of the paper's main results table: the thinking setting, the
                                                    prompt the paper reports and the row's scores
    messy-datetimes models --show phi-4-mini        every setting of one model: revision, serving, request, runs, latency
    messy-datetimes models --show gemma-4-31b       a reader of the labels (Gemma 4 31B, Claude Opus 5.5)
    messy-datetimes models --show qwen3-coder-30b-a3b   a generator of parsers (induction): output limit, stop reason
    messy-datetimes models --json                   the registry as JSON

Run one with `messy-datetimes run --system <id>`; any other model runs as vllm:<served model>, openai:<model> or
anthropic:<model>.
"""
import json

from messy_datetimes.registry import load

EPILOG = __doc__.split("\n\n", 1)[1]


def add_arguments(p):
    p.add_argument("--show", metavar="MODEL", help="print every setting of one model (an id of the list)")
    p.add_argument("--json", action="store_true", help="print the registry (or the --show entry) as JSON")


def _flat(d, prefix=""):
    """(dotted key, value) pairs of a nested dict, for the --show listing"""
    for k, v in d.items():
        if isinstance(v, dict) and v:
            yield from _flat(v, f"{prefix}{k}.")
        else:
            yield f"{prefix}{k}", v


def main(a) -> int:
    reg = load("models")
    every = {**reg["models"], **reg["readers"], **reg.get("generators", {})}
    if a.show:
        if a.show not in every:
            print(f"unknown model '{a.show}'; models: {', '.join(every)}")
            return 2
        entry = every[a.show]
        if a.json:
            print(json.dumps(entry, ensure_ascii=False, indent=1))
            return 0
        print(f"{a.show}: {entry['name']}")
        for k, v in _flat(entry):
            if k != "name":
                print(f"  {k:32s} {', '.join(map(str, v)) if isinstance(v, list) else v}")
        if a.show in reg["models"]:
            print(f"\n  run: messy-datetimes run --system {a.show} --tier silver"
                  + (" --base-url http://127.0.0.1:8000/v1" if entry["backend"] == "vllm" else ""))
        return 0
    if a.json:
        print(json.dumps(reg, ensure_ascii=False, indent=1))
        return 0
    print(f"{'id':18s} {'name':18s} {'backend':9s} {'model':36s} {'thinking':8s} {'prompt':13s} {'both':>5s} "
          f"{'parsing':>7s} {'abstain':>7s}")
    for mid, m in reg["models"].items():
        for r in m["paper_rows"]:
            print(f"{mid:18s} {m['name']:18s} {m['backend']:9s} {m['model']:36s} {r['reasoning']:8s} {r['prompt']:13s} "
                  f"{r['both']:5.1f} {r['parsing']:7.1f} {r['abstention']:7.1f}")
    print("\nreaders of the labels (not scored): " + ", ".join(f"{k} ({v['name']})" for k, v in reg["readers"].items()))
    if reg.get("generators"):
        print("generators of parsers (induction, the column tier): "
              + ", ".join(f"{k} ({v['name']})" for k, v in reg["generators"].items()))
    print("one line per row of the paper's main results table. prompt: the one with the highest accuracy on "
          "both parsing and abstaining (Both) on the second-stage subsample; both, parsing, abstain: weighted accuracy (%) "
          "on the silver strings outside the subsample. `run --system <id>` uses the row's prompt and thinking setting "
          "(--reasoning off for the other row); `prompts --show <prompt>` prints a prompt verbatim")
    return 0
