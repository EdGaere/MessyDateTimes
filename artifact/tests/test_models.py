"""
Tests of the models registry (registry/models.json) and the models verb: the language models of Section 4.3 with the
settings of the authors' harness (configs of phd/models/models/{vllm,anthropic,openai_chatgpt}, 2026-11-01).

    pytest tests/test_models.py
"""
from messy_datetimes.cli import main
from messy_datetimes.registry import load

OPEN = ["phi-4-mini", "qwen3-4b", "qwen3-14b", "gemma-3-4b", "falcon3-3b", "llama-3.2-3b", "smollm2-1.7b", "qwen3-1.7b",
        "gemma-3-1b", "llama-3.2-1b", "olmo-2-1b", "qwen3-0.6b"]
PROPRIETARY = ["claude-haiku-5.5", "gpt-5.4-mini", "gpt-5.4-nano"]


def test_the_models_of_the_paper():
    models = load("models")["models"]
    assert sorted(k for k, m in models.items() if m["kind"] == "open") == sorted(OPEN)
    assert sorted(k for k, m in models.items() if m["kind"] == "proprietary") == sorted(PROPRIETARY)
    prompts = load("prompts")["prompts"]
    for k, m in models.items():
        assert m["paper_rows"] and all(r["prompt"] in prompts for r in m["paper_rows"]), k
        assert set(m["runs"]["silver"]) <= set(prompts), k


# 1.0.15: the rows of the paper's Table 6 (make_summary_tables.py, wild_error_classes.tex): thinking setting, prompt,
# Both, parsing, abstention; the prompt is the one with the highest Both on the second-stage subsample
TABLE_6 = {("claude-haiku-5.5", "on"): ("direct1", 99.3, 99.3, 99.5), ("gpt-5.4-mini", "on"): ("direct2", 99.3, 99.6, 97.3),
           ("gpt-5.4-nano", "on"): ("direct2", 94.7, 99.2, 71.3), ("phi-4-mini", "on"): ("cot", 93.3, 94.5, 87.0),
           ("qwen3-4b", "on"): ("fs1", 97.9, 97.5, 100.0), ("qwen3-4b", "off"): ("direct2", 97.3, 98.6, 90.5),
           ("qwen3-14b", "off"): ("cot_fs1", 97.7, 97.4, 99.4), ("gemma-3-4b", "on"): ("cot", 94.0, 94.2, 92.7),
           ("falcon3-3b", "on"): ("cot_fs1", 88.7, 87.6, 94.8), ("llama-3.2-3b", "on"): ("direct2", 94.0, 97.7, 74.9),
           ("smollm2-1.7b", "on"): ("direct2", 79.4, 91.0, 18.0), ("qwen3-1.7b", "on"): ("direct1_conv", 94.0, 93.0, 99.4),
           ("qwen3-1.7b", "off"): ("cot_fs2", 79.2, 75.5, 98.8), ("gemma-3-1b", "on"): ("direct1", 74.8, 83.4, 29.3),
           ("llama-3.2-1b", "on"): ("direct2", 78.4, 92.8, 2.2), ("olmo-2-1b", "on"): ("direct1_conv", 67.5, 64.2, 84.8),
           ("qwen3-0.6b", "on"): ("direct1_conv", 82.0, 82.5, 79.2), ("qwen3-0.6b", "off"): ("direct1", 84.4, 82.0, 96.9)}


def test_paper_rows_are_table_6():
    models = load("models")["models"]
    got = {(k, r["reasoning"]): (r["prompt"], r["both"], r["parsing"], r["abstention"])
           for k, m in models.items() for r in m["paper_rows"]}
    assert got == TABLE_6
    for k, m in models.items():
        for r in m["paper_rows"]:
            assert r["prompts_compared"] == (2 if m["kind"] == "proprietary" else 8), k


def test_default_prompt_and_thinking():
    from messy_datetimes.runners.llm import paper_prompt
    models = load("models")["models"]
    assert paper_prompt(models["qwen3-4b"]) == "fs1" and paper_prompt(models["qwen3-4b"], "off") == "direct2"
    assert paper_prompt(models["qwen3-14b"]) == "cot_fs1" and paper_prompt(models["qwen3-14b"], "off") == "cot_fs1"
    assert paper_prompt(models["claude-haiku-5.5"], "off") == "direct1"
    assert paper_prompt(models["phi-4-mini"]) == "cot"


def test_settings():
    m = load("models")["models"]
    for k in OPEN:
        assert m[k]["backend"] == "vllm" and len(m[k]["revision"]) == 40
        assert m[k]["request"] == {"max_tokens": 3000, "temperature": 0, "seed": 42}
        assert m[k]["serve"]["vllm"] == "0.16.0" and m[k]["serve"]["max_model_len"] == 3584
    assert {k for k in OPEN if "reasoning" in m[k]} == {"qwen3-0.6b", "qwen3-1.7b", "qwen3-4b", "qwen3-14b"}
    assert m["qwen3-14b"]["model"] == "Qwen/Qwen3-14B" and m["qwen3-14b"]["revision"].startswith("40c06982")
    assert m["qwen3-4b"]["reasoning"]["off"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert m["claude-haiku-5.5"]["model"] == "claude-haiku-5-5" and "temperature" not in m["claude-haiku-5.5"]["request"]
    assert m["claude-haiku-5.5"]["reasoning"]["off"] == {"thinking": {"type": "disabled"}}
    assert m["gpt-5.4-mini"]["model"] == "gpt-5.4-mini-2026-03-17"
    assert m["gpt-5.4-nano"]["request"] == {"max_completion_tokens": 3000, "temperature": 1.0}


def test_models_verb(capsys):
    assert main(["models"]) == 0
    out = capsys.readouterr().out
    assert all(k in out for k in OPEN + PROPRIETARY)
    assert sum(1 for line in out.splitlines() if line.split()[:1] and line.split()[0] in OPEN + PROPRIETARY) == 18
    assert main(["models", "--show", "phi-4-mini"]) == 0
    assert "microsoft/Phi-4-mini-instruct" in capsys.readouterr().out
    assert main(["models", "--show", "gemma-4-31b"]) == 0
    assert main(["models", "--show", "nope"]) == 2
