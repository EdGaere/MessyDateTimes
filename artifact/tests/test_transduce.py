"""
Tests of the transduce verb (a language model answers a column's k values in one prompt) and of the vLLM context fit
(runners.llm.Client fit_context), with fake clients and a mock transport: no server, no data.

    pytest tests/test_transduce.py
"""
import gzip
import json
import re

from pytest import importorskip, raises

from messy_datetimes.runners.llm import Client, ContextExceeded


def tier(tmp_path):
    path = tmp_path / "cols.jsonl.gz"
    rows = [{"column_id": "m1-s1-001", "cell": "m1", "seed": 1, "role": "prompt", "position": i, "id": f"a{i}",
             "input": v} for i, v in enumerate(["2023-01-0%d" % d for d in range(1, 4)])]
    rows += [{"column_id": "m1-s1-002", "cell": "m1", "seed": 1, "role": "prompt", "position": 0, "id": "b0",
              "input": "10:00"},
             {"column_id": "m1-s1-002", "cell": "m1", "seed": 1, "role": "held_out", "position": 0, "id": "b1",
              "input": "11:00"}]
    with gzip.open(path, "wt") as g:
        g.write("".join(json.dumps(r) + "\n" for r in rows))
    return path


class Echo:
    """answers each numbered value with itself, NONE for a time; the second value of a 3-value call is left out"""
    calls = []

    def __init__(self, *a, **k):
        pass

    def probe(self, model):
        pass

    def chat(self, model, system, user, request, turns=()):
        Echo.calls.append((user, request))
        lines = re.findall(r"^(\d+)\. (.*)$", user, re.M)
        out = [f"{n}. {'NONE' if ':' in v else v}" for n, v in lines if not (len(lines) == 3 and n == "2")]
        return "\n".join(out), {"ms": 3.0, "tokens_in": 20, "tokens_out": 9, "stop": "stop"}


def test_transduce_answers_aligns_and_resumes(tmp_path, monkeypatch):
    from messy_datetimes.cli import main
    monkeypatch.setattr("messy_datetimes.runners.llm.Client", Echo)
    argv = ["transduce", "--tier", str(tier(tmp_path)), "--system", "vllm:fake", "--plan", "m1:1,m1:3",
            "--revision", "r1", "--host", "local", "--out", str(tmp_path / "td"), "--concurrency", "2"]
    assert main(argv) == 0
    d = tmp_path / "td" / "vllm_fake"
    calls = {(c["item"], c["k"]): c for c in map(json.loads, open(d / "calls.jsonl"))}
    answers = {(a["column_id"], a["k"], a["id"]): a["answer"] for a in map(json.loads, open(d / "answers.jsonl"))}
    assert set(calls) == {("m1-s1-001", 1), ("m1-s1-002", 1), ("m1-s1-001", 3)}
    assert answers[("m1-s1-002", 1, "b0")] == "NONE" and ("m1-s1-002", 1, "b1") not in answers   # held-out unseen
    assert answers[("m1-s1-001", 3, "a0")] == "2023-01-01" and answers[("m1-s1-001", 3, "a2")] == "2023-01-03"
    assert answers[("m1-s1-001", 3, "a1")] == "1111-11-11T11:11:11"           # the lost line: wrong on both tasks
    c3 = calls[("m1-s1-001", 3)]
    assert c3["request"]["max_tokens"] == 40 * 3 + 50 and c3["prompt_id"] == "batched" and c3["revision"] == "r1"
    assert sum(c3["alignment_errors"].values()) >= 1
    n = len(Echo.calls)
    assert main(argv) == 0 and len(Echo.calls) == n                           # resumed: nothing left to run


def mock(count, context, seen):
    httpx = importorskip("httpx")

    def handler(request):
        body = json.loads(request.content)
        seen.append((request.url.path, body))
        if request.url.path == "/tokenize":
            return httpx.Response(200, json={"count": count, "max_model_len": context, "tokens": []})
        return httpx.Response(200, json={"choices": [{"message": {"content": "1. NONE"}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": count, "completion_tokens": 3}})
    return httpx.MockTransport(handler)


def test_the_context_fit_cuts_max_tokens_to_what_the_prompt_leaves():
    seen = []
    c = Client("vllm", "http://127.0.0.1:9/v1", transport=mock(900, 1000, seen), fit_context=True)
    text, info = c.chat("m", "sys", "user", {"max_tokens": 500, "temperature": 0,
                                             "chat_template_kwargs": {"enable_thinking": False}})
    assert text == "1. NONE" and info["max_tokens_sent"] == 100 and info["prompt_tokens"] == 900
    (p1, tok), (p2, chat) = seen
    assert p1 == "/tokenize" and tok["chat_template_kwargs"] == {"enable_thinking": False} and tok["messages"]
    assert p2 == "/v1/chat/completions" and chat["max_tokens"] == 100
    seen.clear()
    c.chat("m", "sys", "user", {"max_tokens": 50})                           # fits: sent as it is
    assert seen[-1][1]["max_tokens"] == 50
    with raises(ContextExceeded):
        Client("vllm", "http://127.0.0.1:9/v1", transport=mock(1000, 1000, []), fit_context=True).chat(
            "m", "s", "u", {"max_tokens": 10})
    seen.clear()                                                              # off by default: no /tokenize
    Client("vllm", "http://127.0.0.1:9/v1", transport=mock(900, 1000, seen)).chat("m", "s", "u", {"max_tokens": 500})
    assert [p for p, _ in seen] == ["/v1/chat/completions"]


def test_generate_records_a_prompt_over_the_context_as_no_function(tmp_path, monkeypatch):
    from messy_datetimes.cli import main

    class Full(Echo):
        def chat(self, model, system, user, request, turns=()):
            raise ContextExceeded("the prompt holds 40000 tokens, the context 32768")

    monkeypatch.setattr("messy_datetimes.runners.llm.Client", Full)
    argv = ["generate", "--tier", str(tier(tmp_path)), "--system", "vllm:fake", "--plan", "m1:3",
            "--out", str(tmp_path / "fn")]
    assert main(argv) == 0
    (r,) = [json.loads(l) for l in open(tmp_path / "fn" / "vllm_fake" / "index.jsonl")]
    assert r["failure"] == "no_function" and not r["accepted"] and "error" not in r and r["context_exceeded"]
