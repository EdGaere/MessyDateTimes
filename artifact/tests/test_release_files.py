"""
Tests of where the verbs find their files (messy_datetimes.tiers): every file a verb fetches has a SHA-256 in the
package, and a release asset downloads from its own release. No network: the download is stubbed.

    pytest tests/test_release_files.py
"""
import gzip
import hashlib
import io
import json

import pytest

from messy_datetimes import tiers
from messy_datetimes.rebuild import label as rebuild_label
from messy_datetimes.verbs import label, pool, scan

FETCHED_BY_THE_VERBS = sorted({*pool.RELEASE_FILES.values(), scan.KNOWN_2024, scan.REGISTRY_2024, label.BY_INPUT_2024,
                               *label.READINGS_2024.values()})


def test_every_release_asset_has_a_checksum():
    sums = tiers.checksums()
    assert [name for name in tiers.RELEASE_ASSETS if name not in sums] == []
    assert [name for names in tiers.TIERS.values() for name in names if name not in sums] == []


def test_the_rebuild_files_are_assets_of_the_rebuild_release():
    assert FETCHED_BY_THE_VERBS == sorted(tiers.REBUILD_2024)
    assert {tiers.RELEASE_ASSETS[name] for name in FETCHED_BY_THE_VERBS} == {"wdc-2024-12-rebuild"}
    assert tiers.RELEASE_ASSETS["messy_datetimes_answers_silver.jsonl.gz"] == "paper-answers-1.0.14"


@pytest.mark.parametrize("name, url", [
    ("wdc_2024-12_extraction_strings.parquet",
     "https://github.com/EdGaere/MessyDateTimes/releases/download/wdc-2024-12-rebuild/wdc_2024-12_extraction_strings.parquet"),
    ("messy_datetimes_answers_subsample.jsonl.gz",
     "https://github.com/EdGaere/MessyDateTimes/releases/download/paper-answers-1.0.14/messy_datetimes_answers_subsample.jsonl.gz"),
    ("messy_datetimes_gold.jsonl.gz",
     f"https://raw.githubusercontent.com/EdGaere/MessyDateTimes/{tiers.REF}/benchmark/messy_datetimes_gold.jsonl.gz"),
])
def test_fetch_downloads_from_the_file_s_home(tmp_path, monkeypatch, name, url):
    body = b"payload"
    asked = []

    def urlopen(u):
        asked.append(u)
        return io.BytesIO(body)

    monkeypatch.setattr(tiers.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(tiers, "checksums", lambda: {name: hashlib.sha256(body).hexdigest()})
    monkeypatch.setattr(tiers, "clone_benchmark_dir", lambda: tmp_path / "no_clone")
    monkeypatch.delenv("MESSY_DATETIMES_DATA", raising=False)
    got = tiers.fetch(name, str(tmp_path / "data"))
    assert asked == [url]
    assert got.read_bytes() == body


def test_fetch_refuses_a_file_with_another_checksum(tmp_path, monkeypatch):
    monkeypatch.setattr(tiers.urllib.request, "urlopen", lambda u: io.BytesIO(b"other"))
    monkeypatch.setattr(tiers, "checksums", lambda: {"wdc_2024-12_form_ids.tsv.gz": "0" * 64})
    monkeypatch.setattr(tiers, "clone_benchmark_dir", lambda: tmp_path / "no_clone")
    monkeypatch.delenv("MESSY_DATETIMES_DATA", raising=False)
    with pytest.raises(SystemExit):
        tiers.fetch("wdc_2024-12_form_ids.tsv.gz", str(tmp_path / "data"))
    assert not (tmp_path / "data" / "wdc_2024-12_form_ids.tsv.gz").exists()


def test_seed_reads_gzipped_recorded_readings(tmp_path):
    rows = [{"row_id": "b1", "answer": "2024-01-01", "certain": True},
            {"row_id": "b2", "answer": "NONE", "certain": True}]
    src = tmp_path / "first.jsonl.gz"
    with gzip.open(src, "wt", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    dest = tmp_path / "first_reading.jsonl"
    assert rebuild_label.seed([src], str(dest)) == 2
    assert [json.loads(l) for l in open(dest)] == rows
