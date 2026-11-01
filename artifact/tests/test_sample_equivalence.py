"""
The defaults of `messy-datetimes sample` redraw silver: the same strings in the same order, families, forms, records,
tasks, labels and exclusions, and score weights within 1e-12. Needs the released files (bronze, silver, the forms table,
the sampling state) in $MESSY_DATETIMES_DATA; skipped without them. Takes minutes (the inclusion probabilities repeat
the draw of every family 20,000 times).

    MESSY_DATETIMES_DATA=<dir> pytest tests/test_sample_equivalence.py
"""
import os
from pathlib import Path

import pytest

from messy_datetimes.cli import main

DATA = os.environ.get("MESSY_DATETIMES_DATA")
NEEDED = [f"messy_datetimes_bronze-{i:05d}-of-00004.jsonl.gz" for i in range(1, 5)] + [
    "messy_datetimes_silver.jsonl.gz", "messy_datetimes_forms.jsonl.gz", "messy_datetimes_sampling_state.json.gz"]


@pytest.mark.skipif(not DATA or not all((Path(DATA) / f).exists() for f in NEEDED),
                    reason="needs the released files in $MESSY_DATETIMES_DATA")
def test_defaults_redraw_silver(tmp_path):
    assert main(["sample", "--check", "--data", DATA, "--out", str(tmp_path / "silver_redrawn.jsonl.gz")]) == 0
