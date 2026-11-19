"""
Tests of score --strings (messy_datetimes.strings): the effects of the paper's paragraph Strings, the merges of the
declined transformations, and the weights and accuracy on a small synthetic tier.

    pytest tests/test_strings.py
"""
import argparse
import json

from pytest import approx

from messy_datetimes import strings
from messy_datetimes.verbs import score as verb


def row(i, value, inp, label, task, weight, records=1.0):
    return {"id": f"b{i}", "value": value, "input": inp, "label": label, "family": task[:1], "task": task,
            "pattern_id": i, "excluded": None, "score_weight": weight, "sample_row_id": i, "records": records}


# value as published (escapes as two characters) -> input as read
TIER = [row(1, "12 May 2024 ", "12 May 2024", "2024-05-12", "parsing", 0.5, 3.0),
        row(2, "12 May 2024\\n", "12 May 2024", "2024-05-12", "parsing", 0.2, 1.0),
        row(3, "12\\nMai 2024", "12\\nMai 2024", "2024-05-12", "parsing", 0.2, 1.0),
        row(4, "１２ May 2024", "１２ May 2024", "2024-05-12", "parsing", 0.1, 1.0),
        row(5, "5:38\u202fPM", "5:38\u202fPM", "NONE", "abstention", 0.7, 2.0),
        row(6, "5:38 pm", "5:38 pm", "NONE", "abstention", 0.3, 1.0)]


def test_effect_predicates():
    e = {k.strip(): f for k, (_, f) in strings.EFFECTS.items()}
    assert e["trimmed: spaces only"]("12 May 2024 ", "12 May 2024")
    assert e["trimmed: an escape (\\n \\r \\t) at an end"]("12 May 2024\\n", "12 May 2024")
    assert e["inner \\n"]("", "12\\nMai 2024")
    assert not e["inner \\n"]("", "C:\\\\new")            # an escaped backslash then n is not a line feed
    assert e["inner backslash kept as \\\\"]("", "C:\\\\new")
    assert e["NFKC changes the string"]("", "５:38\u202fPM") and not e["NFC changes the string"]("", "5:38\u202fPM")
    assert e["space, non-ASCII"]("", "5:38\u202fPM")
    assert e["case folding changes the string"]("", "5:38 PM") and not e["case folding changes the string"]("", "5:38 pm")


def test_counts_and_merges():
    c = strings.counts(dict(r) for r in TIER)
    assert c["values"] == 6 and c["records"] == approx(9.0)
    assert c["effects"]["trimmed at either end"]["rows"] == 2
    assert c["effects"]["trimmed at either end"]["records_share"] == approx(4 / 9)
    m = c["merges"]
    assert m["trimming"]["distinct"] == 5 and m["trimming"]["merged_away"] == 1 and m["trimming"]["rows_merged"] == 2
    assert m["NFKC"]["distinct"] == 4 and m["NFKC"]["merged_away"] == 1          # １２ May 2024 = 12 May 2024
    assert m["NFKC and case folding"]["distinct"] == 3                         # and 5:38 PM (NNBSP) = 5:38 pm
    # copies: rows 1 and 2 trim to the same string with the same label; no copies disagree
    assert c["copies"] == {"strings_with_copies": 1, "labels_differ": 0, "labels_differ_share": 0.0,
                           "labels_differ_records_share": 0.0}
    t = [dict(r) for r in TIER]
    t[1]["label"] = "NONE"                                                      # the second copy read otherwise
    d = strings.counts(t)["copies"]
    assert d["labels_differ"] == 1 and d["labels_differ_share"] == 1.0 and d["labels_differ_records_share"] == approx(4 / 9)


def test_score_strings_weights_and_accuracy(tmp_path, monkeypatch):
    monkeypatch.setattr(verb, "read_tier", lambda tier, data: [dict(r) for r in TIER])
    ans = tmp_path / "a.jsonl"
    ans.write_text("".join(json.dumps({"system": "p", "id": r["id"], "answer": a}) + "\n" for r, a in
                           zip(TIER, ["2024-05-12", "2024-05-12", None, None, None, "2024-01-01T17:38:00"])))
    p = argparse.ArgumentParser(); verb.add_arguments(p)
    out = tmp_path / "s.json"
    assert verb.main(p.parse_args(["--tier", "x", "--strings", "--answers", str(ans), "--json", str(out)])) == 0
    r = json.loads(out.read_text())
    sc = r["scored"]["effects"]
    assert sc["NFKC changes the string"]["weight"] == {"parsing": approx(0.1), "abstention": approx(0.7)}
    a = r["scored"]["accuracy"]["Unicode space other than U+0020"]["p"]["abstention"]
    assert a["acc_touched"] == approx(1.0) and a["acc_other"] == approx(0.0) and a["lost_share_touched"] == approx(0.0)
    a = r["scored"]["accuracy"]["inner \\n, \\r or \\t kept as two characters"]["p"]["parsing"]
    assert a["acc_touched"] == approx(0.0) and a["acc_other"] == approx(0.7 / 0.8)
    assert a["lost_share_touched"] == approx(0.2 / 0.3)
