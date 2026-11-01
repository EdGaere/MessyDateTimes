"""
filter_rebuild_files.py: the 2024-12 rebuild files of the release wdc-2024-12-rebuild, without the forms the filters
discard.

Keeps, in every file that holds strings, only the forms that reach the pool (the released forms table: the 144,501
forms of the families and the 217 clean ISO control forms) and only the strings of the released bronze tier. Numbers-only
files (known_full.json, props_full.json, agg_summary.json) are kept whole. Never modifies SRC.

    python tools/filter_rebuild_files.py SRC DST BENCH REPLAY
        SRC     the candidates (tools/make_rebuild_candidates.py, tools/make_readings_by_input.py)
        DST     a new directory for the filtered files
        BENCH   a directory with the released benchmark files (forms table, bronze parts)
        REPLAY  the label replay work directory (first_reading.jsonl, raw_reading.jsonl, second_reading.jsonl)
"""
import gzip
import io
import json
import re
import sys
import tarfile
from collections import Counter
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

SRC, DST, BENCH, REPLAY = map(Path, sys.argv[1:5])
DST.mkdir()

PATTERNS = {
    "byline": re.compile(r"\b(?:[Bb]y|BY|von|par|por|di|door|av|af)\s*:?\s+[A-Z][a-z]+\s+[A-Z][a-z]+"),
    "author_word": re.compile(r"(?i)posted by|\bauthor\b|\bautor\b|\bauteur\b|written by|geschrieben von"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}"),
    "url": re.compile(r"https?://|www\."),
}
SPACE = r"[\s\x{00A0}\x{2000}-\x{200B}\x{202F}\x{3000}\x{FEFF}]"
PAD = rf"^({SPACE}|\\[nrt])+|({SPACE}|\\[nrt])+$"            # the same as rebuild/pool.py


def strings_of(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings_of(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from strings_of(v)


def count(texts) -> dict:
    c = Counter()
    for t in texts:
        for name, p in PATTERNS.items():
            if p.search(t):
                c[name] += 1
    return {k: c.get(k, 0) for k in PATTERNS}


def gz_write(path: Path, lines):
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as g:
        for line in lines:
            g.write(line.encode("utf-8"))


def nl_lines(text: str) -> list:
    """lines split on \\n only (str.splitlines also splits on U+2028, U+0085, ..., which occur inside values)"""
    return text.split("\n")[:-1] if text.endswith("\n") else text.split("\n")


def keepends(lines: list) -> list:
    return [l + "\n" for l in lines]


def gz_lines(path: Path):
    return keepends(nl_lines(gzip.open(path, "rt", encoding="utf-8", newline="").read()))


report = {}

# the forms that reach the pool, and the strings of bronze
forms = {json.loads(l)["pattern_id"] for l in gzip.open(BENCH / "messy_datetimes_forms.jsonl.gz", "rt", encoding="utf-8")}
bronze_ids, bronze_inputs, bronze_values = set(), set(), set()
for i in range(1, 5):
    for l in gzip.open(BENCH / f"messy_datetimes_bronze-{i:05d}-of-00004.jsonl.gz", "rt", encoding="utf-8"):
        r = json.loads(l)
        bronze_ids.add(r["id"]); bronze_inputs.add(r["input"]); bronze_values.add(r["value"])
print(f"{len(forms)} forms reach the pool; bronze {len(bronze_ids)} strings", flush=True)
assert len(forms) == 144718 and len(bronze_ids) == 2729832


def keep_jsonl_by_sk(lines, key="sk_id"):
    kept = [l for l in lines if json.loads(l)[key] in forms]
    return kept


def record(name, before_lines, after_lines, parse=json.loads):
    report[name] = {"rows_before": len(before_lines), "rows_after": len(after_lines),
                    "patterns_before": count(t for l in before_lines for t in strings_of(parse(l))),
                    "patterns_after": count(t for l in after_lines for t in strings_of(parse(l)))}
    print(name, json.dumps(report[name]), flush=True)


tsv = lambda l: l[:-1].split("\t") if l.endswith("\n") else l.split("\t")

# 1. known forms, form judgments, the registry
for name, parse, key in (("wdc_2024-12_known_forms.jsonl.gz", json.loads, None),
                         ("wdc_2024-12_form_judgments.jsonl.gz", json.loads, None),
                         ("wdc_2024-12_form_ids.tsv.gz", tsv, None)):
    lines = gz_lines(SRC / name)
    if parse is tsv:
        kept = [l for l in lines if int(tsv(l)[1]) in forms]
    else:
        kept = keep_jsonl_by_sk(lines)
    record(name, lines, kept, parse)
    gz_write(DST / name, kept)

# 2. the extraction purity files
name = "wdc_2024-12_extraction_purity.tar.gz"
members = {}
with tarfile.open(SRC / name) as t:
    for m in t.getmembers():
        if m.isfile():
            members[m.name] = keepends(nl_lines(t.extractfile(m).read().decode("utf-8")))
out = {}
for m, lines in members.items():
    out[m] = keep_jsonl_by_sk(lines)
    record(f"{name}:{m}", lines, out[m])
extraction_skeletons = [json.loads(l) for l in out["skeletons.jsonl"]]
with tarfile.open(DST / name, "w:gz") as t:
    for m in members:                                    # the original member order
        data = "".join(out[m]).encode("utf-8")
        ti = tarfile.TarInfo(m); ti.size = len(data); ti.mtime = 0; ti.mode = 0o644
        t.addfile(ti, io.BytesIO(data))

# 3. the scan aggregates
name = "wdc_2024-12_scan_aggregates.tar.gz"
with tarfile.open(SRC / name) as t:
    order = [m.name for m in t.getmembers() if m.isfile()]
    raw = {m: t.extractfile(m).read() for m in order}
new = {}
for m in order:
    b = raw[m]
    if m.endswith(("known_full.json", "props_full.json", "agg_summary.json")):
        new[m] = b                                       # numbers only
        continue
    if m.endswith("new_strings.tsv.gz"):
        lines = keepends(nl_lines(gzip.decompress(b).decode("utf-8")))
        kept = lines[:1] + [l for l in lines[1:] if int(tsv(l)[1]) in forms]
        record(f"{name}:{m}", lines[1:], kept[1:], tsv)
        new[m] = gzip.compress("".join(kept).encode("utf-8"), mtime=0)
    elif m.endswith("new_form_ids.tsv"):
        lines = keepends(nl_lines(b.decode("utf-8")))
        kept = [l for l in lines if int(tsv(l)[1]) in forms]
        record(f"{name}:{m}", lines, kept, tsv)
        new[m] = "".join(kept).encode("utf-8")
    elif m.endswith((".jsonl",)):
        lines = keepends(nl_lines(b.decode("utf-8")))
        kept = keep_jsonl_by_sk(lines)
        record(f"{name}:{m}", lines, kept)
        new[m] = "".join(kept).encode("utf-8")
    else:
        raise SystemExit(f"unexpected member {m}")
with tarfile.open(DST / name, "w:gz") as t:
    for m in order:
        ti = tarfile.TarInfo(m); ti.size = len(new[m]); ti.mtime = 0; ti.mode = 0o644
        t.addfile(ti, io.BytesIO(new[m]))

# 4. the extraction strings: the strings of the retained known forms, joined to their form as pool.py joins them
name = "wdc_2024-12_extraction_strings.parquet"
src = pq.ParquetFile(SRC / name)
codec = src.metadata.row_group(0).column(0).compression
con = duckdb.connect()
con.execute("CREATE TABLE sk (form VARCHAR, sk_id BIGINT)")
con.executemany("INSERT INTO sk VALUES (?, ?)", [(r["skeleton"], r["sk_id"]) for r in extraction_skeletons])
before = con.execute(f"SELECT count(*) FROM read_parquet('{SRC / name}')").fetchone()[0]
con.execute(f"""
    CREATE TABLE kept AS
    SELECT s.value, s.n_occ, s.lang, s.dm_ambiguous FROM (
        SELECT *, row_number() OVER () AS rn FROM read_parquet('{SRC / name}')) s
    JOIN sk ON sk.form = regexp_replace(regexp_replace(s.value, $pad, '', 'g'), '[0-9]', '9', 'g')
    ORDER BY s.rn""", {"pad": PAD})
con.execute(f"COPY kept TO '{DST / name}' (FORMAT parquet, COMPRESSION {codec.lower()})")
after_vals = [r[0] for r in con.execute("SELECT value FROM kept").fetchall()]
before_vals = [r[0] for r in con.execute(f"SELECT value FROM read_parquet('{SRC / name}')").fetchall()]
report[name] = {"rows_before": before, "rows_after": len(after_vals), "patterns_before": count(before_vals),
                "patterns_after": count(after_vals)}
print(name, json.dumps(report[name]), flush=True)
del before_vals, after_vals

# 5. the sample rounds' readings by input: the inputs of bronze
name = "wdc_2024-12_sample_readings_by_input.jsonl.gz"
lines = gz_lines(SRC / name)
kept = [l for l in lines if json.loads(l)["input"] in bronze_inputs]
record(name, lines, kept)
gz_write(DST / name, kept)

# 6. the recorded readings of the bronze labelling (the stage files label seeds from)
for stage, name in (("first_reading.jsonl", "wdc_2024-12_bronze_first_readings.jsonl.gz"),
                    ("raw_reading.jsonl", "wdc_2024-12_bronze_raw_readings.jsonl.gz"),
                    ("second_reading.jsonl", "wdc_2024-12_bronze_second_readings.jsonl.gz")):
    lines = keepends(nl_lines(open(REPLAY / stage, encoding="utf-8", newline="").read()))
    kept = [l for l in lines if json.loads(l)["row_id"] in bronze_ids]
    if stage == "raw_reading.jsonl":
        assert all(json.loads(l)["input"] in bronze_values for l in kept)
    record(name, lines, kept)
    gz_write(DST / name, kept)

json.dump(report, open(DST.parent / f"{DST.name}_report.json", "w"), indent=1)
print("done", flush=True)
