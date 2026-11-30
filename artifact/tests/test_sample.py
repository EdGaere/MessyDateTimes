"""
Tests of the draws and weights of `messy-datetimes sample` (messy_datetimes.sampling) on a tiny synthetic frame: no
data needed. tests/test_sample_equivalence.py redraws silver from the released files.

    pytest tests/test_sample.py
"""
import gzip
import json

import numpy as np
from pytest import approx

from messy_datetimes import sampling
from messy_datetimes.rules import CLEAN_ISO_FAMILY
from messy_datetimes.sampling import Frame, draw_paper, draw_strata, es_top, hash_u, ht_weights, units_by_stratum, zone_of


def bronze_row(value, sk, records, family, label="2024-01-01", language="en", task="parsing", excluded=None):
    return {"id": "b" + value, "value": value, "input": value, "label": label, "family": family, "task": task,
            "pattern_id": sk, "language": language, "records": records, "excluded": excluded}


BRONZE = [bronze_row("a1", 1, 4.0, "A"), bronze_row("a2", 1, 6.0, "A", language="de"),
          bronze_row("b1", 2, 10.0, "A"), bronze_row("b2", 2, 10.0, "A", label="2024-01-01T00:00:00+01:00"),
          bronze_row("b3", 2, 9.0, "A", excluded="order_ambiguous"),
          bronze_row("c1", 3, 5.0, "A"), bronze_row("d1", 4, 3.0, "B", label="NONE", task="abstention"),
          bronze_row("d2", 4, 5.0, "B", label="NONE", task="abstention")]


def synthetic_frame(with_control=True):
    """two families, five forms; form 2 drawn by wdc.1 (its strings carry over), form 3 with a replayed uniform"""
    forms = [{"pattern_id": 1, "family": "A", "records": 10.0, "sentinel_records": 0.0, "task": "parsing", "by_property": {"datePublished": 3, "startDate": 1}},
             {"pattern_id": 2, "family": "A", "records": 30.0, "sentinel_records": 1.0, "task": "parsing", "by_property": {"datePublished": 1}},
             {"pattern_id": 3, "family": "A", "records": 5.0, "sentinel_records": 0.0, "task": "parsing", "by_property": {}},
             {"pattern_id": 4, "family": "B", "records": 8.0, "sentinel_records": 0.0, "task": "abstention", "by_property": {"startDate": 2}},
             {"pattern_id": 5, "family": CLEAN_ISO_FAMILY, "records": 100.0, "sentinel_records": 0.0, "task": None, "by_property": {}}]
    state = {"form_u_replayed": {"3": 0.999}, "wdc1_strings": {"2": ["b2", "b1"]}, "split_values": {},
             "sentinel_rows": [bronze_row("b0", 2, 1.0, "A", label=None, excluded="sentinel")],
             "control_rows": [["2024-01-01", 5, 60.0, ""], ["2024-01-02", 5, 40.0, ""]] if with_control else []}
    return Frame(forms, state, BRONZE)


def test_forms_that_left_after_the_draw_keep_their_place():
    """the paper's draw is replayed on the frame as drawn: a form that left the pool since yields rows without a
    string (their row ids stay unused), the other forms meet the draw with the records they had then, and only the
    family that changed is simulated again"""
    frame = synthetic_frame()
    before = draw_paper(frame, per_stratum=sampling.FORMS)
    frame.state["after_draw"] = {"forms_gone": {"6": {"family": "A", "records": 7.0, "rows": 2}},
                                 "records_at_draw": {"1": 12.0}, "forms_drawn": {"A": 3}}
    ids, w = sampling.strata_at_draw(frame)["A"]
    assert ids == [1, 2, 3, 6] and w.tolist() == [12.0, 30.0, 5.0, 7.0]
    assert sampling.strata_at_draw(frame)["B"][1].tolist() == [8.0]
    after = draw_paper(frame, per_stratum=sampling.FORMS)
    assert [d for d in after if d[2] is not None] == before
    assert [d[:2] for d in after if d[2] is None] == [("A", 6), ("A", 6)]
    assert draw_paper(frame, per_stratum=2, per_form=1) == draw_paper(synthetic_frame(), per_stratum=2, per_form=1)
    pi = sampling.paper_inclusion(frame, sims=200)
    assert set(pi) == {1, 2, 3, 4, 5} and all(p == 1.0 for p in pi.values())


def test_hash_u_is_fixed_and_uniform():
    assert hash_u("form", 1) == hash_u("form", 1)
    assert hash_u("form", 1) != hash_u("form", 2)
    u = np.array([hash_u("string", str(i)) for i in range(5000)])
    assert 0 < u.min() and u.max() < 1 and abs(u.mean() - 0.5) < 0.02


def test_es_top_takes_the_largest_keys():
    u, w = np.array([0.5, 0.9, 0.1]), np.array([1.0, 1.0, 100.0])
    assert list(es_top(u, w, 2)) == [2, 1]             # 0.1^(1/100) ~ 0.977 > 0.9 > 0.5


def test_inclusion_probabilities():
    # one unit drawn: the probability of the largest key is w / sum(w)
    two, three = sampling.inclusion_probabilities([np.array([1.0, 3.0]), np.array([1.0, 1.0, 2.0])], k=1, sims=20000)
    assert two == approx([0.25, 0.75], abs=0.015)
    assert three == approx([0.25, 0.25, 0.5], abs=0.015)
    # the same generator through the strata: the same result on a second run
    again = sampling.inclusion_probabilities([np.array([1.0, 3.0]), np.array([1.0, 1.0, 2.0])], k=1, sims=20000)
    assert again[1].tolist() == three.tolist()
    # a stratum with at most k units: all drawn
    assert sampling.inclusion_probabilities([np.array([3.0, 4.0])], k=40)[0].tolist() == [1.0, 1.0]


def test_paper_draw_keeps_wdc1_strings_and_the_family_order():
    frame = synthetic_frame()
    drawn = draw_paper(frame, per_stratum=2, per_form=1)
    families = [f for f, _, _ in drawn]
    assert families == sorted(families)                # families in sorted order (A, B, CLEAN ...)
    by_form = {}
    for f, sk, s in drawn:
        by_form.setdefault(sk, []).append(s[0])
    assert list(by_form)[:2] == [3, 2]                  # form 3's replayed uniform 0.999 gives it the top key
    assert by_form[2] == ["b2", "b1"]                   # carried over in wdc.1's order, beyond per_form
    assert all(len(v) == 1 for sk, v in by_form.items() if sk != 2)
    assert CLEAN_ISO_FAMILY in families                 # the control stratum, from the control rows


def test_weights_sum_to_one_per_task_and_skip_excluded():
    frame = synthetic_frame()
    drawn = draw_paper(frame, per_stratum=3, per_form=3)
    pis = sampling.inclusion_probabilities([[frame.forms[sk]["records"] for sk in ids] for ids in frame.sampled_forms().values()], k=3)
    pi = {sk: p for ids, ps in zip(frame.sampled_forms().values(), pis) for sk, p in zip(ids, ps)}
    unit_occ = {sk: f["records"] - f["sentinel_records"] for sk, f in frame.forms.items()}
    cell_occ = {fam: sum(frame.forms[sk]["records"] - frame.forms[sk]["sentinel_records"] for sk in ids)
                for fam, ids in frame.sampled_forms().items()}
    cell_task = {fam: frame.forms[ids[0]]["task"] for fam, ids in frame.sampled_forms().items()}
    meta = [{"unit": sk, "cell": f, "excluded": s[4], "label": s[3]} for f, sk, s in drawn]
    w = ht_weights(meta, unit_occ, pi, cell_occ, cell_task)
    for task in ("parsing", "abstention"):
        assert sum(x for x, m in zip(w, meta) if x is not None and cell_task[m["cell"]] == task) == approx(1.0)
    for x, m in zip(w, meta):
        if m["excluded"] is not None:
            assert x is None                            # order_ambiguous, sentinel, the control strings
    # inside family A every unit's scored strings share the unit's records over pi equally
    a = [(x, m["unit"]) for x, m in zip(w, meta) if x is not None and m["cell"] == "A"]
    for sk in {u for _, u in a}:
        xs = [x for x, u in a if u == sk]
        assert max(xs) == approx(min(xs))


def test_fresh_draws_depend_on_the_seed_only():
    frame = synthetic_frame(with_control=False)
    strata = units_by_stratum(frame, "language")
    assert set(strata) == {"en", "de"}
    one = draw_strata(strata, seed=7, per_stratum=1, per_form=1)
    assert one == draw_strata(strata, seed=7, per_stratum=1, per_form=1)
    seeds = {tuple(s[0] for _, _, s, _ in draw_strata(strata, seed=k, per_stratum=1, per_form=1)) for k in range(20)}
    assert len(seeds) > 1


def test_property_strata_split_records_by_share():
    frame = synthetic_frame(with_control=False)
    strata = units_by_stratum(frame, "property")
    assert set(strata) == {"datePublished", "startDate", "(unknown)"}
    a1 = [x for s, x in strata["datePublished"][("datePublished", 1)] if s[0] == "a1"]
    assert a1 == [approx(4.0 * 3 / 4)]


def test_zone_of():
    assert zone_of("2024-01-01T10:00:00Z") == "+00:00"
    assert zone_of("2024-01-01T10:00:00-05:00") == "-05:00"
    assert zone_of("2024-01-01T10:00:00") == "naive"
    assert zone_of("2024-01-01") == "naive"
    assert zone_of("NONE") == "NONE"
    assert zone_of(None) == "unlabelled"


def test_verb_on_synthetic_files(tmp_path, monkeypatch):
    """the verb end to end on a synthetic release: a fresh draw by language writes weights that sum to 1 per task"""
    from messy_datetimes import tiers
    from messy_datetimes.cli import main
    frame = synthetic_frame(with_control=False)
    with gzip.open(tmp_path / "messy_datetimes_forms.jsonl.gz", "wt") as f:
        for r in frame.forms.values():
            f.write(json.dumps(r) + "\n")
    with gzip.open(tmp_path / "messy_datetimes_sampling_state.json.gz", "wt") as f:
        json.dump(frame.state, f)
    for k, part in enumerate(tiers.BRONZE_PARTS):       # the release's four parts, all present: the verb reads them
        with gzip.open(tmp_path / part, "wt") as f:     # from --data and never reaches the network
            for r in (BRONZE if k == 0 else []):
                f.write(json.dumps(r) + "\n")
    monkeypatch.setattr(tiers, "checksums", lambda: {})
    out = tmp_path / "s.jsonl.gz"
    assert main(["sample", "--by", "language", "--seed", "3", "--per-stratum", "2", "--data", str(tmp_path), "--out", str(out)]) == 0
    rows = [json.loads(l) for l in gzip.open(out, "rt")]
    assert [r["sample_row_id"] for r in rows] == list(range(1, len(rows) + 1))
    assert {r["stratum"] for r in rows} <= {"en", "de"}
    for task in {r["task"] for r in rows if r["score_weight"] is not None}:
        assert sum(r["score_weight"] for r in rows if r["task"] == task and r["score_weight"] is not None) == approx(1.0)


def test_floor_unseen():
    pi = {"a": 0.0, "b": 0.3, "c": 0.0}
    assert sampling.floor_unseen(pi, ["a", "b", "a"]) == 1
    assert pi == {"a": 1 / 20001, "b": 0.3, "c": 0.0}


def test_released_inclusion_is_shipped():
    """2026-11-29: silver's inclusion probabilities (2 million draws per family) are package data, one per drawn form"""
    import json
    from importlib import resources
    pi = json.loads(resources.files("messy_datetimes").joinpath("data/sampling_pi.json").read_text())
    assert len(pi) == 4006 and all(0 < p <= 1 for p in pi.values())
