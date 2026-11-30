"""
Tests of the column tier's draw (messy_datetimes.columns) on a synthetic bronze tier: no data needed.

    pytest tests/test_columns.py
"""
import gzip
import json

import numpy as np
from pytest import approx

from messy_datetimes import columns
from messy_datetimes.columns import ColumnFrame, allocate, draw_cell, es_draw, exclusion_reason, generator, held_out_size


def row(value, pid, family, records=1.0, label="2024-01-01", certain=True, excluded=None, input=None):
    return {"id": "b" + value, "value": value, "input": input if input is not None else value.strip(), "label": label,
            "label_certain": certain, "label_source": "gemma", "family": family, "task": "parsing", "pattern_id": pid,
            "records": records, "excluded": excluded, "language": "", "hard_case": None}


def synthetic_bronze():
    """three families; family A has 4 formats, B 3, C 1; format 1 is large (3,000 inputs)"""
    rows = []
    sizes = {1: ("A", 3000), 2: ("A", 40), 3: ("A", 12), 4: ("A", 1), 5: ("B", 300), 6: ("B", 30), 7: ("B", 2), 8: ("C", 50)}
    for pid, (fam, n) in sizes.items():
        for i in range(n):
            rows.append(row(f"f{pid}-{i}", pid, fam, records=1.0 + (i % 7)))
    rows += [row("f1-uncertain", 1, "A", certain=False), row("f1-amb", 1, "A", excluded="order_ambiguous"),
             row("f1-nolabel", 1, "A", label=None, certain=None),
             row(" f2-0", 2, "A", records=5.0, input="f2-0")]          # padding: the same input as f2-0
    return rows


def test_exclusion_reason():
    assert exclusion_reason(row("x", 1, "A")) is None
    assert exclusion_reason(row("x", 1, "A", certain=False)) == "uncertain"
    assert exclusion_reason(row("x", 1, "A", label=None, certain=None)) == "unlabelled"
    assert exclusion_reason(row("x", 1, "A", certain=False, excluded="placeholder")) == "placeholder"


def test_frame_counts_usable_and_excluded():
    f = ColumnFrame(synthetic_bronze())
    assert len(f.formats[1].inputs) == 3000
    assert f.formats[1].excluded_strings == {"uncertain": 1, "order_ambiguous": 1, "unlabelled": 1}
    assert f.formats[1].strings == 3003
    # a padded value is the same input: one input, records summed, the heavier value's id kept
    i = f.formats[2].inputs.index("f2-0")
    assert len(f.formats[2].inputs) == 40 and f.formats[2].input_records[i] == 6.0
    assert f.formats[2].input_ids[i] == "b f2-0"
    assert [x.pattern_id for x in f.available(2)] == [1, 2, 3, 5, 6, 7, 8]
    assert [x.pattern_id for x in f.available(1100)] == [1]


def test_es_draw_without_replacement_and_in_proportion():
    w = np.array([1.0, 3.0])
    firsts = [es_draw(generator("t", i), w, 1)[0] for i in range(4000)]
    assert np.mean(firsts) == approx(0.75, abs=0.03)
    assert sorted(es_draw(generator("t"), np.ones(5), 10)) == [0, 1, 2, 3, 4]


def test_allocate_one_per_family_then_records():
    a = allocate(10, {"A": 70.0, "B": 20.0, "C": 10.0}, {"A": 100, "B": 100, "C": 100})
    assert sum(a.values()) == 10 and min(a.values()) >= 1 and a["A"] > a["B"] >= a["C"]
    capped = allocate(10, {"A": 70.0, "B": 20.0, "C": 10.0}, {"A": 2, "B": 100, "C": 1})
    assert capped["A"] == 2 and capped["C"] == 1 and sum(capped.values()) == 10


def test_a_cell_is_reproducible_and_columns_are_well_formed():
    f = ColumnFrame(synthetic_bronze())
    for m, scope in [(1, "same"), (2, "same"), (3, "any"), (10, "any"), (10, "same")]:
        a, b = draw_cell(f, m, scope, seed=7, n=6), draw_cell(f, m, scope, seed=7, n=6)
        assert [(c.formats, c.held_out, c.prompt) for c in a] == [(c.formats, c.held_out, c.prompt) for c in b]
        assert sum(c.weight for c in a) == approx(1.0)
        for c in a:
            assert len(set(c.formats)) == len(c.formats) <= m
            if scope == "same":
                assert {f.formats[p].family for p in c.formats} == {c.family}
            drawn = c.held_out + c.prompt
            assert len(set(drawn)) == len(drawn) <= columns.STRINGS          # distinct, disjoint
            assert len(c.held_out) == held_out_size(len(drawn)) >= 10 and len(c.prompt) >= 1
            assert len(c.prompt) <= 1000
            assert all(p in c.formats for p, _ in drawn)
    assert draw_cell(f, 2, "any", seed=7, n=6)[0].prompt != draw_cell(f, 2, "any", seed=8, n=6)[0].prompt


def test_held_out_size():
    assert [held_out_size(n) for n in (11, 19, 20, 40, 199, 200, 1100)] == [10, 10, 10, 20, 99, 100, 100]


def test_first_formats_need_eleven_inputs():
    f = ColumnFrame(synthetic_bronze())
    firsts = {c.formats[0] for s in range(20) for c in draw_cell(f, 1, "none", seed=s, n=6)}
    assert firsts <= {1, 2, 3, 5, 6, 8} and 7 not in firsts and 4 not in firsts


def test_the_large_format_fills_a_full_column():
    f = ColumnFrame(synthetic_bronze())
    (c,) = draw_cell(f, 1, "same", seed=1, n=3, min_inputs=1100)
    assert c.formats == [1] and len(c.held_out) == 100 and len(c.prompt) == 1000


def test_every_family_gets_a_column():
    f = ColumnFrame(synthetic_bronze())
    cols = draw_cell(f, 2, "same", seed=3, n=5)
    assert {c.family for c in cols} == {"A", "B", "C"} and len(cols) == 5
    # C has one format: m = 2 inside the family gives one format
    assert all(len(c.formats) == 1 for c in cols if c.family == "C")


def test_the_verb_writes_the_tier_and_its_summary(tmp_path, monkeypatch):
    from messy_datetimes.cli import main
    rows = synthetic_bronze()
    monkeypatch.setattr("messy_datetimes.tiers.read_tier", lambda tier, data=None: iter(rows))
    out = tmp_path / "cols.jsonl.gz"
    assert main(["columns", "--m", "2", "--scope", "any", "--columns", "4", "--seed", "5", "--out", str(out)]) == 0
    with gzip.open(out, "rt") as g:
        tier = [json.loads(l) for l in g]
    summary = json.loads((tmp_path / "cols.summary.json").read_text())
    assert set(summary["cells"]) == {"m2-any"} and summary["cells"]["m2-any"]["columns"] == 4
    assert {r["role"] for r in tier} == {"held_out", "prompt"}
    assert all(r["label_certain"] and r["excluded"] is None and r["label"] for r in tier)
    by_col = {}
    for r in tier:
        by_col.setdefault(r["column_id"], []).append(r)
    assert len(by_col) == 4
    for rs in by_col.values():
        prompt = [r for r in rs if r["role"] == "prompt"]
        assert [r["position"] for r in prompt] == list(range(len(prompt)))


def test_the_m1_cell_is_two_seeds(tmp_path, monkeypatch):
    from messy_datetimes.cli import main
    rows = synthetic_bronze()
    monkeypatch.setattr("messy_datetimes.tiers.read_tier", lambda tier, data=None: iter(rows))
    out = tmp_path / "m1.jsonl.gz"
    assert main(["columns", "--m", "1", "--scope", "any", "--columns", "3", "--seed", "5", "--out", str(out)]) == 0
    summary = json.loads((tmp_path / "m1.summary.json").read_text())
    cell = summary["cells"]["m1"]
    assert list(summary["cells"]) == ["m1"] and cell["columns"] == 6 and cell["seeds"] == [5, 6]
    cols = [c for c in summary["columns"] if c["cell"] == "m1"]
    assert sorted({c["seed"] for c in cols}) == [5, 6] and {c["scope"] for c in cols} == {"none"}
    assert sum(c["weight"] for c in cols) == approx(1.0) and sum(c["pool_share"] for c in cols) == approx(1.0)
    assert cell["by_k"]["1"]["columns"] == 6 and cell["by_k"]["1"]["pool_share"] == approx(1.0)
    with gzip.open(out, "rt") as g:
        tier = [json.loads(l) for l in g]
    assert all(r["held_out_count"] >= 10 for r in tier)
    assert all(sum(x["role"] == "held_out" for x in tier if x["column_id"] == r["column_id"]) == r["held_out_count"]
               for r in tier)


def test_the_defaults_write_the_released_tier_and_redraw_draws(tmp_path, monkeypatch):
    from messy_datetimes import tiers
    from messy_datetimes.cli import main
    files = {tiers.COLUMN_TIER: b"the tier", tiers.COLUMN_TIER_SUMMARY: b"{}"}
    for name, body in files.items():
        (tmp_path / name).write_bytes(body)
        assert name in tiers.checksums()
    monkeypatch.setattr("messy_datetimes.tiers.fetch", lambda name, data=None: tmp_path / name)
    rows = synthetic_bronze()
    monkeypatch.setattr("messy_datetimes.tiers.read_tier", lambda tier, data=None: iter(rows))
    out = tmp_path / "c.jsonl.gz"
    for extra in ([], ["--seed", "20261101"], ["--columns", "120"]):
        assert main(["columns", *extra, "--out", str(out)]) == 0
        assert out.read_bytes() == b"the tier" and (tmp_path / "c.summary.json").read_bytes() == b"{}"
    for extra in (["--m", "1"], ["--seed", "5", "--m", "1"], ["--columns", "3", "--m", "1"], ["--redraw", "--m", "1"]):
        assert main(["columns", *extra, "--out", str(out)]) == 0
        assert out.read_bytes()[:2] == b"\x1f\x8b" and json.loads((tmp_path / "c.summary.json").read_text())["cells"]


def test_is_paper_tier():
    from argparse import Namespace
    from messy_datetimes.verbs.columns import is_paper_tier
    d = dict(m=None, scope=None, min_inputs=None, columns=120, seed=None, redraw=False)
    assert is_paper_tier(Namespace(**d))
    for change in ({"redraw": True}, {"seed": 7}, {"columns": 60}, {"m": [2]}, {"scope": ["any"]}, {"min_inputs": 1100}):
        assert not is_paper_tier(Namespace(**{**d, **change}))
