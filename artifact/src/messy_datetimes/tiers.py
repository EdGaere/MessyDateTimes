"""
tiers.py: the benchmark's files (the three tiers and the files the verbs read beside them) and where they live.

The files are the repository's benchmark/ directory. A file is looked up in the data directory (--data, else
$MESSY_DATETIMES_DATA), else in the benchmark/ directory of the clone the package runs from, else in the user cache
(~/.cache/messy-datetimes/<version>), where it is downloaded from the repository when missing; every file is checked
against the SHA-256 this package ships (SHA256SUMS), so a package version always reads the files it was built with.

    gold    messy_datetimes_gold.jsonl.gz                     1,000 strings whose label the authors checked by hand
    silver  messy_datetimes_silver.jsonl.gz                   10,760 strings, the scored sample of every score
    bronze  messy_datetimes_bronze-0000{1..4}-of-00004.jsonl.gz  2,729,795 strings, every distinct string of the pool,
                                                              in four parts (GitHub keeps files under 50 MB); the
                                                              parts concatenated are one gzip file of the whole tier

The paper's own answers (`score --answers paper`) are assets of the GitHub release `paper-answers-1.0.14`; the files that
rebuild the 2024-12 pool and bronze tier without the scan (`pool --scan 2024-12`, `label ... 2024-12`) are assets of
the release `wdc-2024-12-rebuild`.

    contamination-original    messy_datetimes_contamination_original.jsonl.gz   5,193 parsing strings of an earlier
                                                                                 family sample (the contamination check)
    contamination-rewritten   messy_datetimes_contamination_rewritten.jsonl.gz  the same strings, each date rewritten in
                                                                                 exactly its own surface form

    column tier    messy_datetimes_columns.jsonl.gz   1,080 columns, 715,549 rows: the paper's column tier, drawn from the
                                                      bronze tier of 2026-11-01 (verb columns), with its .summary.json

A tier argument is gold, silver, bronze, contamination-original, contamination-rewritten, or the path of a file in the
tiers' layout (a sample drawn by `sample`).
"""
import gzip
import hashlib
import itertools
import json
import os
import shutil
import sys
import urllib.request
from importlib import resources
from pathlib import Path
from typing import Dict, Iterator, List

from messy_datetimes import __version__

REPOSITORY = "EdGaere/MessyDateTimes"
REF = os.environ.get("MESSY_DATETIMES_REF", "main")
BENCHMARK_URL = f"https://raw.githubusercontent.com/{REPOSITORY}/{REF}/benchmark/{{name}}"
RELEASE_URL = f"https://github.com/{REPOSITORY}/releases/download/{{tag}}/{{name}}"
REBUILD_2024 = ["wdc_2024-12_known_forms.jsonl.gz", "wdc_2024-12_form_ids.tsv.gz", "wdc_2024-12_form_judgments.jsonl.gz",
                "wdc_2024-12_scan_aggregates.tar.gz", "wdc_2024-12_extraction_purity.tar.gz",
                "wdc_2024-12_extraction_strings.parquet", "wdc_2024-12_sample_readings_by_input.jsonl.gz",
                "wdc_2024-12_bronze_first_readings.jsonl.gz", "wdc_2024-12_bronze_raw_readings.jsonl.gz",
                "wdc_2024-12_bronze_second_readings.jsonl.gz"]
# the paper's answers of 1.0.14: the final scoring tree (2026-11-18), with MySQL, SQLite and Qwen3 14B, chrono-node and
# Natty after the inferred-hour fix; a release of their own, so the assets of paper-answers (1.0.0 to 1.0.2) stay valid
RELEASE_ASSETS = {"messy_datetimes_answers_silver.jsonl.gz": "paper-answers-1.0.19",    # 1.0.19: plus the proprietary models' prompts of 2026-12-01
                  **{name: "paper-answers-1.0.14" for name in ("messy_datetimes_answers_subsample.jsonl.gz",
                                                        "messy_datetimes_answers_batched.jsonl.gz")},
                  "messy_datetimes_answers_columns.jsonl.gz": "paper-answers-1.0.17",    # the column tier's, 1.0.17
                  **{name: "wdc-2024-12-rebuild" for name in REBUILD_2024}}     # {asset: release tag}
BRONZE_PARTS = [f"messy_datetimes_bronze-{i:05d}-of-00004.jsonl.gz" for i in range(1, 5)]
TIERS = {"gold": ["messy_datetimes_gold.jsonl.gz"], "silver": ["messy_datetimes_silver.jsonl.gz"], "bronze": BRONZE_PARTS}
# 1.0.16: the two samples of the contamination check (verb contamination), read like a tier by run and score
TIERS.update({"contamination-original": ["messy_datetimes_contamination_original.jsonl.gz"],
              "contamination-rewritten": ["messy_datetimes_contamination_rewritten.jsonl.gz"]})

# 1.0.16: the paper's column tier as drawn on 2026-11-02, and its descriptives (verb columns writes both; a draw from the
# released bronze, which changed after 2026-11-01, gives 685 of its 1,080 columns)
COLUMN_TIER, COLUMN_TIER_SUMMARY = "messy_datetimes_columns.jsonl.gz", "messy_datetimes_columns.summary.json"


def data_dir(override: str = None) -> Path:
    """the directory of downloaded files: --data, else $MESSY_DATETIMES_DATA, else the user cache"""
    d = override or os.environ.get("MESSY_DATETIMES_DATA") or Path.home() / ".cache" / "messy-datetimes" / __version__
    return Path(d)


def clone_benchmark_dir() -> Path:
    """the benchmark/ directory of the repository clone the package runs from (artifact/src/messy_datetimes/..)"""
    return Path(__file__).resolve().parents[3] / "benchmark"


def checksums() -> Dict[str, str]:
    """{file name: SHA-256} of the files this package version reads"""
    text = resources.files("messy_datetimes").joinpath("SHA256SUMS").read_text()
    return {name.strip(): digest for digest, name in (line.split(None, 1) for line in text.splitlines() if line.strip())}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def checked(path: Path, want: str) -> Path:
    if want and sha256(path) != want:
        raise SystemExit(f"{path}: SHA-256 differs from this version's ({want})")
    return path


def fetch(name: str, data: str = None) -> Path:
    """
    :param name: a benchmark file name (TIERS, messy_datetimes_forms.jsonl.gz, ...) or a release asset
    :param data: the data directory (--data), None for the default
    :return: the local path of the file, downloaded and checked first when missing
    """
    want = checksums().get(name)
    explicit = data or os.environ.get("MESSY_DATETIMES_DATA")
    if explicit and (Path(explicit) / name).exists():
        return checked(Path(explicit) / name, want)
    if not explicit and (clone_benchmark_dir() / name).exists():
        return checked(clone_benchmark_dir() / name, want)
    path = data_dir(data) / name
    if path.exists():
        return checked(path, want)
    path.parent.mkdir(parents=True, exist_ok=True)
    url = (RELEASE_URL.format(tag=RELEASE_ASSETS[name], name=name) if name in RELEASE_ASSETS
           else BENCHMARK_URL.format(name=name))
    print(f"downloading {url}", file=sys.stderr)
    tmp = path.with_suffix(path.suffix + ".part")
    try:
        with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"cannot download {url} ({e}); put the file in {path.parent} (or pass --data)")
    checked(tmp, want)
    tmp.rename(path)
    return path


def tier_paths(tier: str, data: str = None) -> List[Path]:
    """:param tier: a name of TIERS or a path; :return: the files to read, in order"""
    if tier in TIERS:
        return [fetch(n, data) for n in TIERS[tier]]
    if not Path(tier).exists():
        raise SystemExit(f"no tier {tier}: {', '.join(TIERS)}, or a file in the tiers' layout (e.g. from sample)")
    return [Path(tier)]


def tier_path(tier: str, data: str = None) -> Path:
    """the first (for gold, silver and a file: the only) file of a tier, fetched; read_tier reads them all"""
    return tier_paths(tier, data)[0]


def read_jsonl(path: Path) -> Iterator[dict]:
    """the rows of a JSONL file, gzipped (.gz) or not"""
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def read_tier(tier: str, data: str = None) -> Iterator[dict]:
    """the rows of a tier (gold, silver, bronze: all its parts) or of a file in the tiers' layout"""
    return itertools.chain.from_iterable(read_jsonl(p) for p in tier_paths(tier, data))


def add_data_argument(p):
    p.add_argument("--data", help="directory of the benchmark files (default: $MESSY_DATETIMES_DATA, else the "
                                  "clone's benchmark/, else ~/.cache/messy-datetimes/<version>, downloaded when missing)")
