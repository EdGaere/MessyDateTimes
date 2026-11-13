"""
Tests of induction (messy_datetimes.induction: the prompt, the code in a reply, the sandbox) and of the generate verb
with a fake model: no data, no network.

    pytest tests/test_induction.py
"""
import gzip
import json

from pytest import skip

from messy_datetimes import induction
from messy_datetimes.induction import accepted, answers, extract_code, render, run_parse
from messy_datetimes.registry import load

GOOD = '''
import re
def parse(s: str) -> str:
    m = re.match(r"(\\d{2})/(\\d{2})/(\\d{4})$", s)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else "NONE"
'''


def test_the_prompt_states_the_conventions_verbatim():
    batched = load("prompts")["prompts"]["batched"]
    assert induction.CONV in batched["tail_k"] and induction.SYSTEM == batched["system"]
    system, user = render(["01/02/2024", "x"])
    assert user.startswith("Here are 2 datetimes, numbered 1 to 2, one per line:\n\n1. 01/02/2024\n2. x\n\n")
    assert induction.CONV in user and "def parse(s: str) -> str" in user
    assert render(["a"])[1].startswith("Here is a datetime, numbered:\n\n1. a\n\n")


def test_extract_code():
    reply = "Here:\n```python\nimport re\n```\n```python\ndef parse(s):\n    return 'NONE'\n```\n"
    assert extract_code(reply) == "def parse(s):\n    return 'NONE'"
    assert extract_code("def parse(s):\n    return s\n") == "def parse(s):\n    return s"
    assert extract_code(None) is None


def test_a_good_function_answers_every_value():
    r = run_parse(GOOD, ["01/02/2024", "nope"])
    assert accepted(r) and answers(r) == ["2024-02-01", "NONE"]
    assert all(o["ns"] > 0 for o in r["outcomes"])


def test_an_exception_is_reported_and_the_rest_still_read():
    code = "def parse(s):\n    if s == 'b':\n        raise ValueError('bad')\n    return s\n"
    r = run_parse(code, ["a", "b", "c"])
    assert not accepted(r) and "ValueError: bad" in r["first_exception"]
    assert answers(r) == ["a", None, "c"] and r["outcomes"][1]["reason"] == "exception"


def test_a_python_loop_times_out():
    code = "def parse(s):\n    while s == 'loop':\n        pass\n    return s\n"
    r = run_parse(code, ["a", "loop", "c"], seconds=0.5)
    assert answers(r) == ["a", None, "c"] and r["outcomes"][1]["reason"] == "timeout" and accepted(r)


def test_a_runaway_regex_times_out_from_the_parent():
    code = "import re\ndef parse(s):\n    re.match(r'(a+)+$', s)\n    return 'NONE'\n"
    r = run_parse(code, ["a" * 40 + "b", "ok"], seconds=0.5)
    assert r["outcomes"][0]["reason"] == "timeout" and answers(r)[1] == "NONE"


def test_files_network_and_third_party_packages_are_out_of_reach():
    for body in ("open('/etc/hostname').read()", "__import__('socket')", "__import__('subprocess')",
                 "__import__('numpy')"):
        r = run_parse(f"def parse(s):\n    {body}\n    return s\n", ["x"])
        assert r["outcomes"][0]["reason"] == "exception", body


def test_under_bubblewrap_the_hosts_files_are_out_of_reach(tmp_path):
    if induction.isolation()[0] != "bwrap":
        skip("bubblewrap does not run on this host")
    secret = tmp_path / "secret.txt"
    secret.write_text("x")
    code = "import io\ndef parse(s):\n    return io.open(s).read()\n"
    r = run_parse(code, [str(secret)])
    assert r["isolation"] == "bwrap" and r["outcomes"][0]["reason"] == "exception"
    assert answers(run_parse(code, [str(secret)], isolate=False)) == ["x"]      # outside, io.open reads it


def test_the_sandbox_environment_is_two_variables(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")                 # the parent's environment does not reach a function
    code = ("import os, time\ndef parse(s):\n    env = dict(os.environ)\n    assert env.pop('PWD', '/') == '/'\n"
            "    return ','.join(f'{k}={v}' for k, v in sorted(env.items())) + ' ' + time.tzname[0]\n")
    for isolate in (True, False):                                   # bubblewrap adds PWD=/ (its --chdir /)
        assert answers(run_parse(code, ["x"], isolate=isolate)) == ["LANG=C.UTF-8,TZ=Europe/Zurich CET"], isolate


def test_not_a_string_fatal_and_memory():
    r = run_parse("def parse(s):\n    return None\n", ["x"])
    assert r["outcomes"][0]["reason"] == "not_a_string" and accepted(r)
    r = run_parse("def parse(s) return s", ["x", "y"])
    assert r["fatal"] and not accepted(r) and answers(r) == [None, None]
    r = run_parse("def parse(s):\n    if s == 'x':\n        s = 'a' * (2 << 30)\n    return s\n", ["x", "y"], memory_mb=256)
    assert r["outcomes"][0]["reason"] in ("exception", "crashed") and answers(r)[1] == "y"


class FakeClient:
    """first reply: a function that raises on 'b'; the repair reply: one that does not"""
    calls = []

    def __init__(self, *a, **k):
        pass

    def probe(self, model):
        pass

    def chat(self, model, system, user, request, turns=()):
        FakeClient.calls.append((user, list(turns)))
        if turns:
            assert "Traceback" in turns[-1][1] and "ValueError" in turns[-1][1]
            return "```python\ndef parse(s):\n    return 'NONE'\n```", {"ms": 5.0, "tokens_in": 9, "tokens_out": 3}
        return ("```python\ndef parse(s):\n    if s.startswith('b'):\n        raise ValueError(s)\n    return s\n```",
                {"ms": 7.0, "tokens_in": 10, "tokens_out": 4, "stop": "stop"})


def test_generate_end_to_end(tmp_path, monkeypatch):
    from messy_datetimes.cli import main
    tier = tmp_path / "cols.jsonl.gz"
    rows = [{"column_id": "m1-same-s1-001", "cell": "m1-same", "seed": 1, "role": "prompt", "position": i,
             "input": v} for i, v in enumerate(["a1", "b2", "a3"])]
    rows += [{"column_id": "m1-same-s1-002", "cell": "m1-same", "seed": 1, "role": "prompt", "position": 0,
              "input": "a9"}]
    with gzip.open(tier, "wt") as g:
        g.write("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setattr("messy_datetimes.runners.llm.Client", FakeClient)
    out = tmp_path / "fn"
    argv = ["generate", "--tier", str(tier), "--system", "vllm:fake", "--plan", "m1-same:1,m1-same:3",
            "--revision", "r1", "--host", "local", "--out", str(out), "--concurrency", "2"]
    assert main(argv) == 0
    index = [json.loads(l) for l in open(out / "vllm_fake" / "index.jsonl")]
    by = {(r["item"], r["k"]): r for r in index}
    assert set(by) == {("m1-same-s1-001", 1), ("m1-same-s1-002", 1), ("m1-same-s1-001", 3)}
    r3 = by[("m1-same-s1-001", 3)]
    assert r3["repair"] and not r3["accepted_first"] and r3["accepted"] and r3["prompt_id"] == induction.PROMPT_ID
    assert r3["revision"] == "r1" and r3["host"] == "local" and r3["exception_first"].startswith("ValueError")
    assert r3["failure_first"] == "exception" and r3["failure"] is None and not r3["truncated"] and r3["compiles"]
    assert not by[("m1-same-s1-001", 1)]["repair"]
    code = (out / "vllm_fake" / r3["code_file"]).read_text()
    assert "return 'NONE'" in code and '"prompt_id": "induction_conv_1"' in code
    n = len(FakeClient.calls)
    assert main(argv) == 0 and len(FakeClient.calls) == n              # resumed: nothing left to generate


def test_failure_classes():
    from messy_datetimes.verbs.generate import failure_class
    ok = run_parse("def parse(s):\n    return s\n", ["x"])
    cut = run_parse("def parse(s):\n    return (s", ["x"])
    raises = run_parse("def parse(s):\n    raise KeyError(s)\n", ["x"])
    assert failure_class("length", ok) is None                       # cut, yet complete and runs: accepted
    assert failure_class("length", cut) == "incomplete_function"
    assert failure_class("max_tokens", raises) == "incomplete_function"
    assert failure_class("stop", cut) == "no_function"
    assert failure_class("stop", raises) == "exception"


def test_failed_requests_are_generated_again(tmp_path, monkeypatch):
    from messy_datetimes.cli import main

    class Flaky(FakeClient):
        fail = True

        def chat(self, model, system, user, request, turns=()):
            if Flaky.fail:
                raise RuntimeError("ReadTimeout: timed out")
            return "```python\ndef parse(s):\n    return s\n```", {"ms": 1.0, "tokens_in": 1, "tokens_out": 1, "stop": "stop"}

    tier = tmp_path / "cols.jsonl.gz"
    with gzip.open(tier, "wt") as g:
        g.write(json.dumps({"column_id": "c1", "cell": "m1", "seed": 1, "role": "prompt", "position": 0, "input": "a"}) + "\n")
    monkeypatch.setattr("messy_datetimes.runners.llm.Client", Flaky)
    argv = ["generate", "--tier", str(tier), "--system", "vllm:fake", "--plan", "m1:1", "--out", str(tmp_path / "fn")]
    assert main(argv) == 1
    Flaky.fail = False
    assert main(argv) == 0
    d = tmp_path / "fn" / "vllm_fake"
    index = [json.loads(l) for l in open(d / "index.jsonl")]
    errors = [json.loads(l) for l in open(d / "errors.jsonl")]
    assert len(index) == 1 and index[0]["accepted"] and "error" not in index[0]
    assert len(errors) == 1 and errors[0]["error"].startswith("ReadTimeout")


def test_run_induction_reads_fitted_and_held_out_strings_and_scores(tmp_path, monkeypatch):
    from messy_datetimes.cli import main

    class Iso(FakeClient):
        """writes a parser that reads dd.mm.yyyy only"""
        def chat(self, model, system, user, request, turns=()):
            code = ("import re\ndef parse(s):\n    m = re.fullmatch(r'(\\d\\d)\\.(\\d\\d)\\.(\\d{4})', s)\n"
                    "    return f'{m[3]}-{m[2]}-{m[1]}' if m else 'NONE'\n")
            return f"```python\n{code}```", {"ms": 1.0, "tokens_in": 1, "tokens_out": 1, "stop": "stop"}

    def row(cid, role, pos, s, label):
        return {"id": f"{cid}-{role[0]}{pos}", "input": s, "label": label, "family": "f",
                "task": "abstention" if label == "NONE" else "parsing", "column_id": cid, "cell": "m1", "m": 1,
                "scope": "none", "seed": 1, "role": role, "position": pos, "held_out_count": 2, "column_weight": 0.5,
                "excluded": None}
    rows = [row("c1", "prompt", 0, "13.03.2021", "2021-03-13"), row("c1", "prompt", 1, "14.03.2021", "2021-03-14"),
            row("c1", "held_out", 0, "01.04.2021", "2021-04-01"), row("c1", "held_out", 1, "2021-04-02", "2021-04-02"),
            row("c2", "prompt", 0, "10:00", "NONE"), row("c2", "held_out", 0, "11:00", "NONE"),
            row("c2", "held_out", 1, "12.04.2021", "2021-04-12")]
    tier = tmp_path / "cols.jsonl.gz"
    with gzip.open(tier, "wt") as g:
        g.write("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setattr("messy_datetimes.runners.llm.Client", Iso)
    assert main(["generate", "--tier", str(tier), "--system", "vllm:fake", "--plan", "m1:1,m1:2",
                 "--out", str(tmp_path / "fn")]) == 0
    out = tmp_path / "ans.jsonl"
    assert main(["run", "--system", f"induction:{tmp_path / 'fn' / 'vllm_fake'}", "--tier", str(tier),
                 "--out", str(out), "--workers", "2"]) == 0
    got = {(r["column_id"], r["k"], r["id"]): (r["set"], r["answer"]) for r in map(json.loads, open(out))}
    assert got[("c1", 2, "c1-p1")] == ("fitted", "2021-03-14") and got[("c1", 2, "c1-h0")] == ("held_out", "2021-04-01")
    assert got[("c1", 1, "c1-h1")] == ("held_out", "NONE") and ("c1", 1, "c1-p1") not in got     # k = 1: one value
    assert got[("c2", 1, "c2-h1")] == ("held_out", "2021-04-12") and ("c2", 2, "c2-p0") not in got
    fns = [json.loads(l) for l in open(tmp_path / "ans.functions.jsonl")]
    assert len(fns) == 3 and all(f["code"] and f["ns_sum"] > 0 for f in fns)
    from messy_datetimes.column_scores import load_column_answers, score_columns
    ans = load_column_answers([str(out)])["induction:vllm_fake"]
    held = score_columns(rows, {"s": ans})["cells"]["m1"]
    assert held[1]["parsing"]["s"]["weighted"] == 0.5 * 0.5 + 0.5 * 1.0       # c1 reads 1 of 2, c2 reads its one
    assert held[1]["abstention"]["s"]["weighted"] == 1.0
    fitted = score_columns(rows, {"s": ans}, on="prompt")["cells"]["m1"]
    assert fitted[2]["parsing"]["s"]["weighted"] == 1.0 and fitted[2]["parsing"]["strings"] == 2
    assert fitted[1]["parsing"]["strings"] == 1 and fitted[1]["abstention"]["s"]["weighted"] == 1.0
    assert main(["score", "--tier", str(tier), "--answers", str(out), "--on", "prompt"]) == 0
