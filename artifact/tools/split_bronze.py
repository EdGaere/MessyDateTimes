"""
split_bronze.py: the benchmark directory's tier files, from a release directory of make_release.py.

    python3 split_bronze.py <release dir> <benchmark dir> [<the package's SHA256SUMS>]

    <release dir>     messy_datetimes_{gold,silver,bronze}.jsonl.gz and release_summary.json, as make_release.py wrote them
    <benchmark dir>   gets gold, silver and release_summary.json as they are, bronze in four parts, SHA256SUMS (the files
                      of the directory: the tiers, and the forms and sampling state already there) and
                      SHA256SUMS.single_file (gold, silver and the single-file bronze as built)
    <the package's SHA256SUMS>   src/messy_datetimes/SHA256SUMS: the lines of the benchmark directory's files are
                      replaced, the others (the release assets) kept

Bronze is split in its own order, a quarter of its rows per part (the last part takes the remainder), so that each file
stays under GitHub's 50 MB. Each part is a gzip file of its own (level 9, no name, no time: the same bytes on every run),
and the parts concatenated decompress to the bytes of the single file; the SHA-256 of those bytes is printed.

Standard library only.
"""
import gzip
import hashlib
import json
import shutil
import sys
from os import path

PARTS = 4
TIERS = ("messy_datetimes_gold.jsonl.gz", "messy_datetimes_silver.jsonl.gz")
SUPPORT = ("messy_datetimes_forms.jsonl.gz", "messy_datetimes_sampling_state.json.gz")
BRONZE = "messy_datetimes_bronze.jsonl.gz"


def sha256(file: str) -> str:
    h = hashlib.sha256()
    with open(file, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(release: str, bench: str, package_sums: str = None) -> None:
    for name in TIERS + ("release_summary.json",):
        shutil.copyfile(path.join(release, name), path.join(bench, name))
    lines = gzip.open(path.join(release, BRONZE), "rb").readlines()
    plain = hashlib.sha256()
    per_part = -(-len(lines) // PARTS)
    names = [f"messy_datetimes_bronze-{i:05d}-of-{PARTS:05d}.jsonl.gz" for i in range(1, PARTS + 1)]
    for i, name in enumerate(names):
        part = lines[i * per_part:(i + 1) * per_part]
        with open(path.join(bench, name), "wb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", compresslevel=9, mtime=0) as g:
            for line in part:
                g.write(line); plain.update(line)
        print(f"{name}  {len(part):,} rows  {path.getsize(path.join(bench, name)):,} bytes")
    with open(path.join(bench, "SHA256SUMS"), "w") as f:
        for name in TIERS + tuple(names) + SUPPORT:
            f.write(f"{sha256(path.join(bench, name))}  {name}\n")
    with open(path.join(bench, "SHA256SUMS.single_file"), "w") as f:
        for name in TIERS + (BRONZE,):
            f.write(f"{sha256(path.join(release, name))}  {name}\n")
    if package_sums:
        new = dict(reversed(line.split(None, 1)) for line in open(path.join(bench, "SHA256SUMS")).read().splitlines())
        kept = [line.split(None, 1) for line in open(package_sums).read().splitlines() if line.strip()]
        assert set(new) <= {name.strip() for _, name in kept}, "a benchmark file the package does not list"
        with open(package_sums, "w") as f:
            for digest, name in kept:
                f.write(f"{new.get(name.strip(), digest)}  {name.strip()}\n")
    summary = json.load(open(path.join(release, "release_summary.json")))
    print(f"bronze {len(lines):,} rows, uncompressed SHA-256 {plain.hexdigest()}; silver {summary['silver']['rows']:,} rows, "
          f"gold {summary['gold']['rows']:,} rows")


if __name__ == "__main__":
    main(*sys.argv[1:4])
