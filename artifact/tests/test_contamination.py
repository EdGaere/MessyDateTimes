"""
test_contamination.py (1.0.16): the contamination samples and the verb that scores them (section 'Contamination
analysis'), and the zone-abbreviation rule of the column tier.
"""
import json

from pytest import approx, mark, raises

from messy_datetimes.cli import main
from messy_datetimes.column_scores import score_columns
from messy_datetimes.tiers import clone_benchmark_dir, read_tier

HAVE = (clone_benchmark_dir() / "messy_datetimes_contamination_original.jsonl.gz").exists()
needs_files = mark.skipif(not HAVE, reason="the contamination samples live in the clone's benchmark/")


@needs_files
def test_the_samples_pair_by_id():
    orig = list(read_tier("contamination-original"))
    rewr = list(read_tier("contamination-rewritten"))
    assert len(orig) == len(rewr) == 5193
    assert [r["id"] for r in orig] == [r["id"] for r in rewr]
    for a, b in zip(orig, rewr):
        assert b["orig_input"] == a["input"] and a["family"] == b["family"] and a["task"] == b["task"]
        assert a["score_weight"] == b["score_weight"] and a["excluded"] == b["excluded"]
    assert {r["task"] for r in orig if not r["excluded"]} == {"parsing"}
    assert sum(r["score_weight"] for r in orig if not r["excluded"]) == approx(1)


@needs_files
def test_the_paper_answers_give_the_paper_numbers(tmp_path):
    out = tmp_path / "c.json"
    assert main(["contamination", "--answers", "paper", "--json", str(out)]) == 0
    s = json.load(open(out))["systems"]
    assert len(s) == 31
    pct = lambda x: round(100 * x, 1)
    rule = {k: v for k, v in s.items() if "__" not in k}
    assert pct(max(abs(v["shift"]) for v in rule.values())) == 1.4                     # the paper: at most 1.4 points
    haiku = s["anthropic-claude-5.5-haiku__direct1_conv"]
    assert (pct(haiku["original"]), pct(haiku["rewritten"])) == (99.5, 99.7)
    top = ["anthropic-claude-5.5-haiku__direct1_conv", "openai-gpt-5.4-mini__direct2",
           "vllm-qwen3_4b_it_greedy_nothink__direct2", "vllm-qwen3_14b_it_greedy_nothink__cot_fs1"]
    assert pct(max(abs(s[k]["shift"]) for k in top)) == 0.8                             # the four strongest models
    assert min(s[k]["shift"] for k in top) > -0.0015                                   # the worst drop: 0.1 points
    other = {k: v for k, v in s.items() if k.startswith("vllm-") and k not in top}
    assert len(other) == 10 and sum(abs(v["shift"]) > 0.05 for v in other.values()) == 5
    assert round(100 * max(abs(v["shift"]) for v in other.values())) == 17
    assert (pct(s["chrononode-null"]["original"]), pct(s["natty-null"]["original"])) == (71.0, 56.9)  # inferred-hour adapters


@needs_files
def test_the_published_rewrites_are_left_out(tmp_path):
    """1.0.18: 311 rewritten strings are in the benchmark (bronze); their rows leave both samples, --all keeps them"""
    from messy_datetimes.verbs.contamination import published_rewrites, sample
    out = published_rewrites()
    assert len(out) == 311
    for tier in ("contamination-original", "contamination-rewritten"):
        rows = sample(tier, None)
        assert not out & {r["id"] for r in rows} and len(rows) == 5193 - 311
        scored = [r for r in rows if not r["excluded"]]
        assert len(scored) == 4771 and sum(r["score_weight"] for r in scored) == approx(1)
    squeeze = lambda t: " ".join(t.split())
    rewritten = {r["id"]: squeeze(r["input"]) for r in read_tier("contamination-rewritten")}
    benchmark = {squeeze(r["input"]) for t in ("gold", "silver", "bronze") for r in read_tier(t)}
    assert {i for i, t in rewritten.items() if t in benchmark} <= out
    assert not {t for i, t in rewritten.items() if i not in out} & benchmark
    j = tmp_path / "all.json"
    assert main(["contamination", "--answers", "paper", "--all", "--json", str(j)]) == 0
    s = json.load(open(j))["systems"]
    rule = {k: v for k, v in s.items() if "__" not in k}
    assert round(100 * max(abs(v["shift"]) for v in rule.values()), 1) == 1.1               # 1.0.17's figure


@needs_files
def test_answers_on_one_sample_only_are_refused():
    with raises(SystemExit, match="--original and --rewritten"):
        main(["contamination", "--original", "a.jsonl"])


def test_column_tier_accepts_any_offset_of_an_ambiguous_abbreviation():
    rows = [{"id": "p", "column_id": "c1", "cell": "m1", "column_weight": 1.0, "role": "prompt", "position": 0,
             "input": "Jan 5, 2024 10:00 AM CST", "label": "2024-01-05T10:00:00-06:00", "task": "parsing"},
            {"id": "h", "column_id": "c1", "cell": "m1", "column_weight": 1.0, "role": "held_out", "position": 0,
             "input": "Jan 6, 2024 10:00 AM CST", "label": "2024-01-06T10:00:00-06:00", "task": "parsing"}]
    china = {("c1", 1, "h"): "2024-01-06T10:00:00+08:00"}        # CST is also China Standard Time
    wrong = {("c1", 1, "h"): "2024-01-06T10:00:00+01:00"}        # CET is not an offset of CST
    assert score_columns(rows, {"s": china})["cells"]["m1"][1]["parsing"]["s"]["weighted"] == 1.0
    assert score_columns(rows, {"s": wrong})["cells"]["m1"][1]["parsing"]["s"]["weighted"] == 0.0
