"""
Tests of the label pipeline (messy_datetimes.rebuild.label, reader): the reply validation, the format repair, the
stages against a stub OpenAI-compatible endpoint and a stub second reader, and the tier rows with the rules.

    pytest tests/test_label.py
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from messy_datetimes.rebuild import label
from messy_datetimes.rebuild.reader import Reader


@pytest.mark.parametrize("reply, answer", [
    ('{"answer": "2024-10-30T10:00:00", "certain": true}', "2024-10-30T10:00:00"),
    ('```json\n{"answer": "NONE", "certain": true}\n```', "NONE"),
    ('{"answer": "2020-09-19+00:00", "certain": false}', "2020-09-19"),     # no offset on a calendar date
])
def test_parse_reading(reply, answer):
    assert label.parse_reading(reply)["answer"] == answer


@pytest.mark.parametrize("reply", [
    '{"answer": "2024-10-30 10:00", "certain": true}',                       # not the ISO profile
    '{"answer": "2024-10-30T10:00:00Z", "certain": true}',                   # Z, not +00:00
    '{"answer": "2024-10-30", "certain": "yes"}',
    '{"answer": "2024-10-30", "certain": true, "note": "x"}',
    'The date is 2024-10-30.',
])
def test_parse_reading_rejects(reply):
    with pytest.raises(ValueError):
        label.parse_reading(reply)


@pytest.mark.parametrize("raw, kind, answer", [
    ('{"answer": "+1787-09-18", "certain": true}', "rescued", "1787-09-18"),
    ('{"answer": "2024-10-30T10:00Z", "certain": true}', "rescued", "2024-10-30T10:00:00+00:00"),
    ('{"answer": "2024-10-30T10:00:00+0530", "certain": false} because', "rescued", "2024-10-30T10:00:00+05:30"),
    ('```json\n{"answer": "49970-12-27", "certain": true}\n```', "unlabelled", None),
    ('{"answer": "2023-12-15T00:59:290+00:00", "certain": true}', "unlabelled", None),
    (None, "unlabelled", None),
])
def test_rescue(raw, kind, answer):
    k, x = label.rescue({"row_id": "b1", "input": "x", "lang": "", "raw": raw})
    assert k == kind
    assert x.get("answer") == answer if kind == "rescued" else "class" in x


def test_unlabelled_classes():
    assert label.unlabelled_class("49970-12-27") == "five-digit year"
    assert label.unlabelled_class("2023-12-15T00:59:290+00:00") == "three-digit seconds"
    assert label.unlabelled_class("2023-12-15T00:59:29.SSS") == "fraction placeholder (.SSS, .%L)"


class _Stub(BaseHTTPRequestHandler):
    """an OpenAI-compatible chat endpoint: answers from the table REPLIES, by the string in the user message"""
    REPLIES, SEEN = {}, []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        user = body["messages"][1]["content"]
        _Stub.SEEN.append(body)
        s = json.loads(user.split("String (JSON-escaped): ", 1)[1].split("\n")[0])
        replies = _Stub.REPLIES[s]
        text = replies.pop(0) if len(replies) > 1 else replies[0]
        out = json.dumps({"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


@pytest.fixture
def endpoint():
    server = HTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


class _SecondReader:
    def read(self, system, user):
        assert system == label.READING_PROMPT
        return {"answer": "2023-11-22T09:00:00+02:00", "certain": False, "stop_reason": "end_turn"}


def test_stages_against_stub_endpoints(endpoint, tmp_path):
    _Stub.REPLIES = {
        "30/10/2024": ['{"answer": "2024-10-30", "certain": true}'],
        "2024-10-24T10:00Z-5": ['oops', '{"answer": "2024-10-24T10:00:00-05:00", "certain": true}'],  # pass 2
        "+1787-09-18": ['{"answer": "+1787-09-18", "certain": true}'],                               # repaired
        "22023-11-22T09:00+02:00": ['{"answer": "22023-11-22T09:00:00+02:00", "certain": true}'],    # 2nd reader
        "Sun, 29 Mar 2020GMT": ['{"answer": "2020-03-29T00:00:00+00:00", "certain": true}'],         # rule
    }
    _Stub.SEEN = []
    rows = [{"row_id": f"b{i}", "value": s, "input": s, "lang": "en" if i == 0 else "", "sk_id": i, "n_occ": 1.0 + i,
             "family": "f"} for i, s in enumerate(_Stub.REPLIES)]
    reader = Reader(endpoint, "gemma-4-31B-it")
    work = label.Work(str(tmp_path))
    log = lambda *a: None
    first = label.first_reading(rows, work, reader, workers=2, passes=3, log=log)
    assert set(first) == {"b0", "b1", "b4"}
    assert _Stub.SEEN[0]["model"] == "gemma-4-31B-it" and _Stub.SEEN[0]["temperature"] == 0
    assert any("Page language: en" in b["messages"][1]["content"] for b in _Stub.SEEN)
    raw = label.raw_reading(rows, work, reader, workers=2, log=log)
    assert set(raw) == {"b2", "b3"}
    unl = label.unlabelled_after_rescue(rows, first, raw)
    assert set(unl) == {"b3"} and unl["b3"]["class"] == "five-digit year"
    second = label.second_reading(unl, work, _SecondReader(), workers=2, log=log)
    reading = label.statuses(rows, first, raw, second)
    assert [reading[f"b{i}"]["status"] for i in range(5)] == ["ok", "ok", "rescued", "claude", "ok"]
    out = {r["id"]: r for r in label.tier_rows(rows, reading)}
    assert out["b0"]["label_source"] == "gemma" and out["b0"]["excluded"] is None
    assert out["b2"]["label"] == "1787-09-18"
    assert out["b3"]["label_source"] == "claude_broken_template" and out["b3"]["first_reading"] == "2023-11-22T09:00:00+02:00"
    assert out["b4"]["label"] == "2020-03-29" and out["b4"]["label_source"] == "rule:midnight_offset"
    assert out["b1"]["hard_case"] == "z_offset"
    # a second run reads nothing again
    _Stub.SEEN = []
    label.first_reading(rows, work, reader, workers=2, passes=3, log=log)
    label.raw_reading(rows, work, reader, workers=2, log=log)
    assert _Stub.SEEN == []


def test_tier_rows_conventions_and_kept_labels():
    rows = [{"row_id": "b1", "value": "2024-11-1T04-04-00-00", "input": "2024-11-1T04-04-00-00", "lang": "", "sk_id": 1,
             "n_occ": 2.0, "family": "broken ISO | 24h"},
            {"row_id": "b2", "value": " 03/04/20 ", "input": " 03/04/20 ", "lang": "", "sk_id": 2, "n_occ": 1.0,
             "family": "numeric short year | no time"},
            {"row_id": "b3", "value": "7 May 2021", "input": "7 May 2021", "lang": "", "sk_id": 3, "n_occ": 1.0,
             "family": "name D-M-Y | Latin | no time"}]
    reading = {"b1": {"answer": "2024-11-01T04:04:00", "certain": True, "status": "ok"},
               "b2": {"answer": "2020-04-03", "certain": True, "status": "ok"},
               "b3": {"answer": "2021-05-08", "certain": True, "status": "ok"}}
    kept = {"7 May 2021": {"value": "7 May 2021", "input": "7 May 2021", "label": "2021-05-07", "label_certain": True,
                           "label_source": "hand"}}
    out = {r["id"]: r for r in label.tier_rows(rows, reading, kept, {"name D-M-Y | Latin | no time": "parsing"})}
    assert out["b1"]["label"] == "2024-11-01T04:04:00+00:00" and out["b1"]["label_source"] == "rule:hour_twice"
    assert out["b2"]["input"] == "03/04/20" and out["b2"]["excluded"] == "order_ambiguous"
    assert out["b3"]["label"] == "2021-05-07" and out["b3"]["label_source"] == "hand"
    assert out["b3"]["first_reading"] == "2021-05-08" and out["b3"]["task"] == "parsing"


def test_reader_url_forms():
    assert Reader("http://127.0.0.1:8000/v1", "m").url == "http://127.0.0.1:8000/v1/chat/completions"
    assert Reader("http://h:8000/v1/chat/completions/", "m").url == "http://h:8000/v1/chat/completions"
    assert "Authorization" not in Reader("http://h:8000/v1", "m").headers   # no key leaves for a non-OpenAI host


def test_second_reader_on_guessed_readings(tmp_path):
    rows = [{"row_id": "b1", "value": "10/11/12 CST", "input": "10/11/12 CST", "lang": "", "sk_id": 1, "n_occ": 1.0,
             "family": "f"}]
    work = label.Work(str(tmp_path))
    with open(work.first, "w") as f:
        f.write(json.dumps({"row_id": "b1", "answer": "2012-10-11T00:00:00-06:00", "certain": False}) + "\n")
    first = work.first_readings()
    todo = label.uncertain_readings(rows, first)
    assert todo["b1"]["why"] == "uncertain"
    second = label.second_reading(todo, work, _SecondReader(), workers=1, log=lambda *a: None)
    reading = label.statuses(rows, first, {}, second)
    assert reading["b1"]["status"] == "second"
    out = next(label.tier_rows(rows, reading))
    assert out["label"] == "2023-11-22T09:00:00+02:00" and out["label_source"] == "claude" and out["label_certain"]
    assert out["first_reading"] == "2012-10-11T00:00:00-06:00"
