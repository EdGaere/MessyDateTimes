"""
The container's comparator against the authors' evaluation code (serentec.utils.comparator, method iso8601-regex-n-tz)
on every (label, answer) pair the paper scored on silver. Runs only where both are at hand:

    MESSY_DATETIMES_SILVER=<silver .jsonl.gz> MESSY_DATETIMES_ANSWERS=<answers_silver .jsonl.gz> \
        PYTHONPATH=src:<dir holding serentec> pytest tests/test_comparator_equivalence.py
"""
import os

from pytest import importorskip, mark

from messy_datetimes.comparator import compare
from messy_datetimes.tiers import read_jsonl

SILVER, ANSWERS = os.environ.get("MESSY_DATETIMES_SILVER"), os.environ.get("MESSY_DATETIMES_ANSWERS")


@mark.skipif(not (SILVER and ANSWERS), reason="needs the silver tier and the paper's answers")
def test_same_verdict_on_every_scored_pair():
    original = importorskip("serentec.utils.comparator").Comparator("iso8601-regex-n-tz")
    label = {r["id"]: r["label"] for r in read_jsonl(SILVER) if r["excluded"] is None}     # the scored rows
    pairs = {(label[r["id"]], r["answer"]) for r in read_jsonl(ANSWERS) if "meta" not in r and r["id"] in label}
    differ = [(t, a) for t, a in pairs if compare(t, a) != original(t, a)]
    assert len(pairs) > 100_000
    assert not differ, differ[:10]
