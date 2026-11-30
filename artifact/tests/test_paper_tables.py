"""
Tests of 1.0.17: the design outside the subsample, the per-value answers on the column tier, the paper's rows and
timings, the output cap of a batched prompt, the reader's name as the label source.

    pytest tests/test_paper_tables.py
"""
import gzip
import json

from pytest import approx, raises

from messy_datetimes.column_scores import load_column_answers
from messy_datetimes.rebuild.label import source_names
from messy_datetimes.runners.llm import batched_cap
from messy_datetimes.verbs import score as S


def row(i, family, task, label, weight, pattern):
    return {"id": f"b{i}", "value": label, "input": label, "label": label, "family": family, "task": task, "pattern_id": pattern,
            "excluded": None, "score_weight": weight, "sample_row_id": i}


TIER = [row(1, "A", "parsing", "2024-10-30", 0.3, 1), row(2, "A", "parsing", "2024-10-31", 0.3, 1),   # one form, two strings
        row(3, "B", "parsing", "2024-11-01", 0.4, 2), row(4, "C", "abstention", "NONE", 1.0, 3)]


def test_outside_the_subsample_a_form_keeps_its_weight(monkeypatch):
    monkeypatch.setattr(S, "subsample_design", lambda: {"sub_rows": [1], "sub_pi2": {"1": 0.5, "2": 0.5, "3": 0.5}})
    answers = {"b1": "x", "b2": "2024-10-31", "b3": "x", "b4": None}
    r = S.score(TIER, {"s": {"answers": answers, "meta": {}}}, outside=True, boot=10)
    assert r["rows_scored"] == 3 and r["outside_subsample"]
    assert r["tasks"]["parsing"]["s"]["weighted"] == approx(0.6)        # form 1's whole weight on its string outside
    assert r["tasks"]["abstention"]["s"]["weighted"] == approx(1.0)


def test_the_main_table_has_the_paper_s_rows():
    rows = S.main_rows()
    assert len(rows) == 27 + 18 + 1 and sum(r["outside"] for r in rows) == 18
    assert "anthropic-claude-5.5-haiku__direct1_full" in {r["system"] for r in rows}
    assert "vllm-qwen3_14b_it_greedy_nothink__cot_fs1" in {r["system"] for r in rows}
    ms = S.paper_timing()["ms"]
    assert all(r["system"] in ms or r["system"] == S.NO_ANSWER for r in rows if r["system"] != "sqlite-auto")


def test_per_value_answers_stand_at_every_k_the_column_enters(tmp_path):
    rows = [{"column_id": "c", "role": "prompt", "id": f"p{i}", "position": i} for i in range(10)]
    rows += [{"column_id": "c", "role": "held_out", "id": "h", "position": 0}]
    f = tmp_path / "a.jsonl"
    f.write_text(json.dumps({"id": "h", "system": "s", "answer": "2024-01-01", "ms": 1.0}) + "\n")
    assert load_column_answers([str(f)], rows) == {"s": {("c", 1, "h"): "2024-01-01", ("c", 10, "h"): "2024-01-01"}}
    f.write_text(json.dumps({"id": "h", "system": "s", "answer": None, "error": "timeout"}) + "\n")
    assert load_column_answers([str(f)], rows) == {}
    with raises(SystemExit):
        load_column_answers([str(tmp_path / "none.jsonl")], rows)


def test_the_output_cap_of_a_batched_prompt():
    assert batched_cap(None, 10) == 450 and batched_cap("qwen3-4b", 1000) == 32000
    assert [batched_cap("claude-haiku-5.5", k) for k in (1, 10, 50, 100, 1000)] == [3000, 4000, 8000, 8000, 64000]
    assert batched_cap("claude-haiku-5.5", 10, "off") == 450


def test_the_label_source_names_the_reader():
    for m in ("gemma-4-31B-it", "google/gemma-4-31b-it"):
        assert source_names(m)["ok"] == "gemma"
    assert source_names("Qwen/Qwen3-0.6B")["rescued"] == "Qwen3-0.6B"
    assert source_names("Qwen/Qwen3-0.6B")["claude"] == "claude_broken_template"
