"""
Tests of tools/second_annotator.py: the sheet holds no label, the draw is reproducible, and the agreement counts.

    pytest tests/test_second_annotator.py
"""
import csv
import gzip
import importlib.util
import json
from pathlib import Path

from pytest import approx

spec = importlib.util.spec_from_file_location("second_annotator", Path(__file__).parents[1] / "tools" / "second_annotator.py")
sa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sa)


def gold_rows():
    rows = []
    for i in range(40):
        none = i % 4 == 0
        rows.append({"id": f"b{i:03d}", "value": f"v{i}", "input": f"{i + 1} Jan 2020 SECRET{i}" if not none else f"Jan {i}",
                     "label": "NONE" if none else f"2020-01-{i + 1:02d}", "family": "FAMILYNAME", "task": "TASKNAME",
                     "pattern_id": i, "records": 1.0 + i, "hard_case": "hour_twice" if i == 1 else None,
                     "excluded": "clean_iso" if i == 39 else None, "hand_verdict": "corrected" if i == 2 else "confirmed"})
    return rows


def test_sheet_is_blind_and_reproducible(tmp_path):
    g = tmp_path / "gold.jsonl.gz"
    with gzip.open(g, "wt", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in gold_rows())
    assert sa.main(["sheet", "--gold", str(g), "--out", str(tmp_path / "a"), "--n", "20"]) == 0
    assert sa.main(["sheet", "--gold", str(g), "--out", str(tmp_path / "b"), "--n", "20"]) == 0
    for name in ("sheet.html", "sheet.csv", "GUIDELINES.md"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    page = (tmp_path / "a" / "sheet.html").read_text(encoding="utf-8")
    rows = list(csv.DictReader(open(tmp_path / "a" / "sheet.csv", encoding="utf-8-sig", newline="")))
    assert len(rows) == 20 and len({r["id"] for r in rows}) == 20 and "b039" not in {r["id"] for r in rows}
    assert all(r["answer"] == "" and set(r) == {"n", "id", "input", "answer", "note"} for r in rows)
    for text in (page, (tmp_path / "a" / "sheet.csv").read_text(encoding="utf-8-sig")):
        assert "FAMILYNAME" not in text and "TASKNAME" not in text and "corrected" not in text and "2020-01-" not in text


def test_agreement(tmp_path):
    gold = gold_rows()
    answers = {r["id"]: (r["label"], "") for r in gold[:20]}
    answers["b001"] = ("2020-01-03", "another reading")          # a datetime, wrong
    answers["b004"] = ("2020-01-05", "")                         # the label is NONE
    answers["b005"] = ("none", "")                               # the label is a datetime
    res = sa.agreement(gold, answers)
    assert res["annotated"] == 20 and res["agreement"]["all"]["agree"] == 17
    assert res["agreement"]["label is NONE"]["n"] == 5 and res["agreement"]["label is NONE"]["agree"] == 4
    assert res["agreement"]["a convention applies"] == {"n": 1, "agree": 0, "share": 0.0, "ci": res["agreement"]["a convention applies"]["ci"], "share_records": 0.0}
    assert res["agreement"]["label corrected by the authors"]["agree"] == 1
    assert {d["id"] for d in res["disagreements"]} == {"b001", "b004", "b005"}
    po, g, s = 18 / 20, 5 / 20, 5 / 20
    assert res["kappa_none"] == approx((po - (g * s + (1 - g) * (1 - s))) / (1 - (g * s + (1 - g) * (1 - s))))
    lo, hi = res["agreement"]["all"]["ci"]
    assert lo < 17 / 20 < hi
    p = tmp_path / "answers.json"
    p.write_text(json.dumps({"answers": [{"n": 1, "id": "b000", "answer": " NONE ", "note": ""}, {"n": 2, "id": "b001", "answer": "", "note": "x"}]}))
    assert sa.read_answers(p) == {"b000": ("NONE", "")}
