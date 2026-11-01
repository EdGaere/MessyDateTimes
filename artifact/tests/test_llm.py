"""
Tests of the language-model back end (messy_datetimes.runners.llm): the paper's reading of a reply, the harness's
clean-up, the batched alignment, and the runner against mocked endpoints (no network, no keys).

The reading itself was replayed over every recorded answer of the paper (2026-11-01, gpu02): final_answer() on the
harness's predictions gives the scored answer of all 144 language-model predictors of llm/run_fam and llm/run_sub,
1,549,872 of 1,549,872 rows.

    pytest tests/test_llm.py
"""
import json
from argparse import Namespace

import pytest

from messy_datetimes.runners import llm

httpx = pytest.importorskip("httpx")


# ---------------------------------------------------------------------------
# final_answer: the paper's reading (score_llm.py)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
      (None, None)
    , ("2024-10-13", "2024-10-13")
    , ("Answer: 2019-06-04T14:07:31+02:00", "2019-06-04T14:07:31+02:00")
    , ("year 2019, so Answer: 2019-06-04 and then Answer: '2019-06-05'.", "2019-06-05")     # the last 'Answer:', unquoted
    , ("answer : NONE", "NONE")                                                               # case and spaces
    , ("The date is 2021-11-24T05:50:00 or rather 2021-11-25T05:50:00", "2021-11-25T05:50:00")  # the last datetime
    , ("...05:50:00.2021-11-24T05:50:00", "2021-11-24T05:50:00")       # glued by the newline removal: the last start
    , ("2024-01-01 has no time; NONE", "NONE")                         # NONE after the last datetime
    , ("NONE, but 2024-01-01T10:00", "2024-01-01T10:00")               # a datetime after the last NONE
    , ("no date here", "no date here")                                 # neither: the reply whole
    , ("02025-01-01", "02025-01-01")                                   # a start inside a digit run is no start
])
def test_final_answer(text, expected):
    assert llm.final_answer(text) == expected


# ---------------------------------------------------------------------------
# harness_prediction: the harness's clean-up of a reply
# ---------------------------------------------------------------------------

def test_vllm_reply_goes_through_translate_and_load_model():
    raw = "<think>\nthe year is 2024\n</think>\n\n\"2024-10-13T05:50:00\"."
    assert llm.harness_prediction(raw, "vllm") == 'the year is 2024"2024-10-13T05:50:00'


def test_translate_drops_one_trailing_dot_and_one_quote_each_side():
    assert llm.translate_str("'2024-10-13'.") == "2024-10-13"
    assert llm.translate_str('"2024-10-13".') == "2024-10-13"
    assert llm.translate_str("2024-10-13..") == "2024-10-13."


def test_api_reply_goes_through_load_model_only():
    # the vendors' batch APIs skip Responses.translate: the trailing dot stays, newlines and fences go
    assert llm.harness_prediction("```\n2024-10-13.\n```", "anthropic") == "2024-10-13."
    assert llm.harness_prediction("2024-10-13.", "openai") == "2024-10-13."
    assert llm.harness_prediction(None, "anthropic") is None


# ---------------------------------------------------------------------------
# prompts and the batched alignment
# ---------------------------------------------------------------------------

def test_render_inserts_the_input():
    system, user = llm.render("direct2", "13-10-2025")
    assert system == ("Never provide a preamble like 'sure', 'of course', 'here is the answer'. Answer the question "
                      "directly. Do not provide an explanation.")
    assert user == 'Convert the following datetime to ISO-8601 format: "13-10-2025"'


def test_batched_calls_shuffle_once_and_cut():
    rows = [{"id": str(i), "input": str(i)} for i in range(25)]
    calls = llm.batched_calls(rows, 10)
    assert [len(c) for c in calls] == [10, 10, 5]
    assert sorted(r["id"] for c in calls for r in c) == sorted(r["id"] for r in rows)
    assert calls == llm.batched_calls(rows, 10)                       # the same order every time


def test_align_numbered_lines():
    answers, err = llm.align("1. 2019-06-04\n3. NONE\n2) '2021-03-15T10:00:00'\n9. 2020-01-01", 3)
    assert answers == ["2019-06-04", "2021-03-15T10:00:00", "NONE"]
    assert err == {"extra_lines": 1, "out_of_order": 1}


def test_align_missing_and_unparseable_lines_are_wrong():
    answers, err = llm.align("1. no idea\n", 2)
    assert answers == [llm.ALIGN, llm.ALIGN]
    assert err == {"missing": 1, "unparseable": 1}
    assert llm.align(None, 3) == ([llm.ALIGN] * 3, {"call_failed": 3})


# ---------------------------------------------------------------------------
# the runner against mocked endpoints
# ---------------------------------------------------------------------------

ROWS = [{"id": "b1", "input": "13-10-2025"}, {"id": "b2", "input": "11:57 AM"}]
REPLIES = {"13-10-2025": "2025-10-13.", "11:57 AM": "NONE"}


def args(**kw):
    base = dict(system="phi-4-mini", prompt=None, base_url="http://vllm.test/v1", model_name=None, reasoning=None,
                max_tokens=None, concurrency=1, values_per_prompt=0, api_key_env=None, request_timeout=5.0, retries=1)
    return Namespace(**{**base, **kw})


def value_of(user: str) -> str:
    return next(v for v in REPLIES if f'"{v}"' in user)


def openai_transport(seen):
    def handler(request):
        body = json.loads(request.content)
        seen.append((str(request.url), dict(request.headers), body))
        text = REPLIES[value_of(body["messages"][1]["content"])]
        return httpx.Response(200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 50, "completion_tokens": 9}})
    return httpx.MockTransport(handler)


def test_vllm_request_is_the_papers(tmp_path):
    seen = []
    meta = llm.run(args(), ROWS, tmp_path / "a.jsonl", transport=openai_transport(seen))
    url, headers, body = seen[0]
    assert url == "http://vllm.test/v1/chat/completions"
    assert "authorization" not in headers                              # no key unless --api-key-env names one
    assert body["model"] == "microsoft/Phi-4-mini-instruct"
    assert {k: body[k] for k in ("max_tokens", "temperature", "seed")} == {"max_tokens": 3000, "temperature": 0, "seed": 42}
    assert body["messages"][0]["role"] == "system" and body["messages"][1]["role"] == "user"
    assert meta["prompt"] == "cot_fs1"                                 # the model's paper prompt by default
    out = [json.loads(l) for l in open(tmp_path / "a.jsonl")]
    assert [r["id"] for r in out] == ["b1", "b2"]                      # tier order
    assert out[0]["prediction"] == "2025-10-13" and out[0]["answer"] == "2025-10-13"   # translate dropped the dot
    assert out[1]["answer"] == "NONE" and out[0]["ms"] >= 0
    assert meta["answered"] == 2 and meta["errors"] == 0


def test_qwen3_reasoning_off(tmp_path):
    seen = []
    llm.run(args(system="qwen3-4b", reasoning="off", prompt="direct2"), ROWS[:1], tmp_path / "a.jsonl",
            transport=openai_transport(seen))
    assert seen[0][2]["chat_template_kwargs"] == {"enable_thinking": False}
    with pytest.raises(SystemExit):
        llm.resolve("phi-4-mini", reasoning="off")


def test_anthropic_request_and_text_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append((str(request.url), dict(request.headers), body))
        v = value_of(body["messages"][0]["content"])
        return httpx.Response(200, json={"content": [{"type": "thinking", "thinking": "2000-01-01"},
                                                     {"type": "text", "text": REPLIES[v]}],
                                         "stop_reason": "end_turn", "usage": {"input_tokens": 80, "output_tokens": 30}})
    llm.run(args(system="claude-haiku-5.5", base_url=None), ROWS, tmp_path / "a.jsonl",
            transport=httpx.MockTransport(handler))
    url, headers, body = seen[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "test-key" and headers["anthropic-version"] == llm.ANTHROPIC_VERSION
    assert body["max_tokens"] == 3000 and "temperature" not in body and "thinking" not in body
    assert body["system"].startswith("Never provide a preamble")
    out = [json.loads(l) for l in open(tmp_path / "a.jsonl")]
    assert out[0]["raw"] == "2025-10-13." and out[0]["answer"] == "2025-10-13"   # the thinking block is not the answer


def test_openai_request_needs_its_key(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        llm.run(args(system="gpt-5.4-mini", base_url=None), ROWS, tmp_path / "a.jsonl", transport=openai_transport([]))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    seen = []
    llm.run(args(system="gpt-5.4-mini", base_url=None), ROWS, tmp_path / "a.jsonl", transport=openai_transport(seen))
    url, headers, body = seen[0]
    assert url == "https://api.openai.com/v1/chat/completions" and headers["authorization"] == "Bearer sk-test"
    assert body["model"] == "gpt-5.4-mini-2026-03-17"
    assert body["max_completion_tokens"] == 3000 and body["temperature"] == 1.0 and "max_tokens" not in body


def test_retry_then_error_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        body = json.loads(request.content)
        if value_of(body["messages"][1]["content"]) == "11:57 AM":
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json={"choices": [{"message": {"content": "2025-10-13"}}]})
    out = tmp_path / "a.jsonl"
    meta = llm.run(args(retries=2), ROWS, out, transport=httpx.MockTransport(flaky))
    rows = {json.loads(l)["id"]: json.loads(l) for l in open(out)}
    assert rows["b2"]["answer"] is None and "HTTP 503" in rows["b2"]["error"]
    assert calls["n"] == 1 + 3 and meta["errors"] == 1
    # a second run of the same file keeps b1 and asks for b2 only
    seen = []
    meta = llm.run(args(), ROWS, out, transport=openai_transport(seen))
    assert len(seen) == 1 and meta["resumed"] == 1
    rows = {json.loads(l)["id"]: json.loads(l) for l in open(out)}
    assert rows["b2"]["answer"] == "NONE" and "error" not in rows["b2"]


def test_rejected_request_is_not_retried(tmp_path):
    calls = {"n": 0}

    def reject(request):
        calls["n"] += 1
        return httpx.Response(400, text="maximum context length")
    llm.run(args(retries=3), ROWS[:1], tmp_path / "a.jsonl", transport=httpx.MockTransport(reject))
    assert calls["n"] == 1


def test_batched_run(tmp_path):
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        user = body["messages"][1]["content"]
        lines = [l for l in user.split("\n") if l[:1].isdigit() and ". " in l]
        values = [l.split(". ", 1)[1] for l in lines]
        text = "\n".join(f"{i}. {REPLIES[v]}" for i, v in enumerate(values, start=1))
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
    meta = llm.run(args(values_per_prompt=2), ROWS, tmp_path / "a.jsonl", transport=httpx.MockTransport(handler))
    assert len(seen) == 1 and seen[0]["max_tokens"] == 40 * 2 + 50
    assert seen[0]["messages"][1]["content"].startswith("Here are 2 datetimes, numbered 1 to 2, one per line:")
    out = {json.loads(l)["id"]: json.loads(l) for l in open(tmp_path / "a.jsonl")}
    assert out["b1"]["answer"] == "2025-10-13" and out["b2"]["answer"] == "NONE"
    assert out["b1"]["call"] == out["b2"]["call"] == 0 and meta["prompt"] == "batched"


def test_generic_systems():
    assert llm.is_model_system("vllm:my/model") and llm.is_model_system("phi-4-mini")
    assert not llm.is_model_system("dateparser-null")
    spec = llm.resolve("anthropic:claude-x")
    assert spec["backend"] == "anthropic" and spec["model"] == "claude-x" and spec["request"] == {"max_tokens": 3000}
    with pytest.raises(SystemExit):
        llm.resolve("nonsense")
