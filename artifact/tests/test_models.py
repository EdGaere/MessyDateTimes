"""
Tests of the models registry (registry/models.json) and the models verb: the language models of Section 4.3 with the
settings of the authors' harness (configs of phd/models/models/{vllm,anthropic,openai_chatgpt}, 2026-11-01).

    pytest tests/test_models.py
"""
from messy_datetimes.cli import main
from messy_datetimes.registry import load

OPEN = ["phi-4-mini", "qwen3-4b", "gemma-3-4b", "falcon3-3b", "llama-3.2-3b", "smollm2-1.7b", "qwen3-1.7b",
        "gemma-3-1b", "llama-3.2-1b", "olmo-2-1b", "qwen3-0.6b"]
PROPRIETARY = ["claude-haiku-5.5", "gpt-5.4-mini", "gpt-5.4-nano"]


def test_the_models_of_the_paper():
    models = load("models")["models"]
    assert sorted(k for k, m in models.items() if m["kind"] == "open") == sorted(OPEN)
    assert sorted(k for k, m in models.items() if m["kind"] == "proprietary") == sorted(PROPRIETARY)
    prompts = load("prompts")["prompts"]
    for k, m in models.items():
        assert m["paper_prompt"] in prompts, k
        assert set(m["runs"]["silver"]) <= set(prompts), k


def test_settings():
    m = load("models")["models"]
    for k in OPEN:
        assert m[k]["backend"] == "vllm" and len(m[k]["revision"]) == 40
        assert m[k]["request"] == {"max_tokens": 3000, "temperature": 0, "seed": 42}
        assert m[k]["serve"]["vllm"] == "0.16.0" and m[k]["serve"]["max_model_len"] == 3584
    assert {k for k in OPEN if "reasoning" in m[k]} == {"qwen3-0.6b", "qwen3-1.7b", "qwen3-4b"}
    assert m["qwen3-4b"]["reasoning"]["off"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert m["claude-haiku-5.5"]["model"] == "claude-haiku-5-5" and "temperature" not in m["claude-haiku-5.5"]["request"]
    assert m["claude-haiku-5.5"]["reasoning"]["off"] == {"thinking": {"type": "disabled"}}
    assert m["gpt-5.4-mini"]["model"] == "gpt-5.4-mini-2026-03-17"
    assert m["gpt-5.4-nano"]["request"] == {"max_completion_tokens": 3000, "temperature": 1.0}


def test_models_verb(capsys):
    assert main(["models"]) == 0
    out = capsys.readouterr().out
    assert all(k in out for k in OPEN + PROPRIETARY)
    assert main(["models", "--show", "phi-4-mini"]) == 0
    assert "microsoft/Phi-4-mini-instruct" in capsys.readouterr().out
    assert main(["models", "--show", "gemma-4-31b"]) == 0
    assert main(["models", "--show", "nope"]) == 2
