"""
Tests of the rebuild pipeline behind scan and pool (messy_datetimes.rebuild): the scan of one synthetic part, its
aggregation, the rules on the form, the field skeletons, the families and the bronze manifest.

    pytest tests/test_rebuild.py
"""
import gzip
import json

import pytest

from messy_datetimes.rebuild import aggregate, pool, purity, scan

QUADS = """\
<http://ex.org/e1> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://schema.org/Event> <https://ex.org/p1> .
<http://ex.org/e1> <http://schema.org/startDate> "2024-10-30 10:00"@en <https://ex.org/p1> .
<http://ex.org/e1> <http://schema.org/endDate> "2024-10-31" <https://ex.org/p1> .
<http://ex.org/e1> <http://schema.org/name> "Not a date" <https://ex.org/p1> .
<http://ex.org/a2> <http://schema.org/datePublished> "30/10/2024\\n"@de <https://www.ex.org/p2#x> .
<http://ex.org/a2> <http://schema.org/dateModified> "31/10/2024"@de <https://www.ex.org/p2#x> .
"""


def test_form_of_masks_digits_and_trims_padding():
    assert scan.form_of("  30/10/2024\\n") == "99/99/9999"
    assert scan.form_of("2024-10-30\n") == "9999-99-99"           # a real line break, re-escaped, then trimmed
    assert scan.form_of("3 Okt. 2024") == "9 Okt. 9999"


def test_unescape_literal():
    assert scan.unescape_literal('"30/10/2024"@de') == ("30/10/2024", "de")
    assert scan.unescape_literal('"a\\tb\\u00e9"^^<http://x>') == ("a\tbé", "")


@pytest.fixture
def scanned(tmp_path):
    out = tmp_path / "scan"
    for d in ("counts", "occ", "buffer"):
        (out / d).mkdir(parents=True)
    with gzip.open(out / "buffer" / "Event__part_0.gz", "wt", encoding="utf-8") as f:
        f.write(QUADS)
    cfg = {"base": scan.BASE.format(release="2024-12"), "known": None, "cap": 20}
    tag, msg = scan.scan_part(("Event:0", str(out), cfg))
    assert tag == "Event__part_0" and msg.endswith("pages=2")
    return out


def test_scan_part_counts_and_exemplars(scanned):
    c = json.load(open(scanned / "counts" / "Event__part_0.json"))
    assert c["stats"]["lines"] == 6 and c["stats"]["pages"] == 2
    assert c["props"]["endDate"]["Event"] == {"canonical": 1, "canonical_date": 1}
    assert c["props"]["startDate"]["Event"] == {"noncanonical": 1}
    assert c["new_forms"] == {"9999-99-99 99:99": 1, "99/99/9999": 2}
    rows = gzip.open(scanned / "occ" / "Event__part_0.tsv.gz", "rt", encoding="utf-8").read().splitlines()
    assert len(rows) == 3
    first = rows[0].split("\t")
    assert first[0] == "2024-10-30 10:00" and first[1] == "startDate" and first[4] == "ex.org" and first[5] == "en"
    assert first[7] == "2024-10-31" and first[8] == "Event"     # the subject's canonical date and its type
    assert rows[1].split("\t")[0] == "30/10/2024\\n"             # a line break escaped as the extraction's values


def test_scan_part_known_forms_are_counted_only(tmp_path):
    out = tmp_path / "scan"
    for d in ("counts", "occ", "buffer"):
        (out / d).mkdir(parents=True)
    with gzip.open(out / "buffer" / "Event__part_0.gz", "wt", encoding="utf-8") as f:
        f.write(QUADS)
    known = tmp_path / "known.jsonl"
    known.write_text(json.dumps({"sk_id": 7, "skeleton": "99/99/9999"}) + "\n")
    scan.scan_part(("Event:0", str(out), {"base": "", "known": str(known), "cap": 20}))
    c = json.load(open(out / "counts" / "Event__part_0.json"))
    assert c["known_forms"] == {"7|datePublished": 1, "7|dateModified": 1}
    assert c["new_forms"] == {"9999-99-99 99:99": 1}


def test_scan_part_cap(tmp_path):
    out = tmp_path / "scan"
    for d in ("counts", "occ", "buffer"):
        (out / d).mkdir(parents=True)
    with gzip.open(out / "buffer" / "Event__part_0.gz", "wt", encoding="utf-8") as f:
        f.write(QUADS)
    scan.scan_part(("Event:0", str(out), {"base": "", "known": None, "cap": 1}))
    rows = gzip.open(out / "occ" / "Event__part_0.tsv.gz", "rt", encoding="utf-8").read().splitlines()
    assert len(rows) == 2                                          # one exemplar per form; both still counted
    assert json.load(open(out / "counts" / "Event__part_0.json"))["new_forms"]["99/99/9999"] == 2


def test_aggregate(scanned, tmp_path):
    build = tmp_path / "agg"
    build.mkdir()
    s = aggregate.aggregate(str(scanned), str(build), procs=1)
    assert s["parts"] == 1 and s["new_forms"] == 2 and s["new_occ"] == 3 and s["registry_added"] == 2
    forms = [json.loads(l) for l in open(build / "new_forms.jsonl")]
    assert [f["form"] for f in forms] == ["99/99/9999", "9999-99-99 99:99"]          # by records, then form
    assert forms[0]["sk_id"] == aggregate.FIRST_NEW and forms[0]["example"] == "30/10/2024"
    units = [json.loads(l) for l in open(build / "new_units.jsonl")]
    assert units[0] == {"sk_id": aggregate.FIRST_NEW, "skeleton": "99/99/9999", "example": "30/10/2024", "n_occ": 2,
                        "n_strings": 2}
    # the registry is append-only: a second run keeps the ids
    s2 = aggregate.aggregate(str(scanned), str(build), procs=1)
    assert s2["registry_added"] == 0
    props = aggregate.property_counts(str(scanned), str(build / "props_full.json"), procs=1)
    assert props["total"]["noncanonical"] == 3 and props["total"]["canonical"] == 1


def test_aggregate_skips_time_properties(tmp_path):
    out = tmp_path / "scan"
    for d in ("counts", "occ", "buffer"):
        (out / d).mkdir(parents=True)
    quads = ('<http://ex.org/s> <http://schema.org/opens> "9:00 AM" <https://ex.org/p> .\n'
             '<http://ex.org/s> <http://schema.org/startDate> "9:00 AM" <https://ex.org/p> .\n')
    with gzip.open(out / "buffer" / "Place__part_0.gz", "wt", encoding="utf-8") as f:
        f.write(quads)
    scan.scan_part(("Place:0", str(out), {"base": "", "known": None, "cap": 20}))
    build = tmp_path / "agg"
    build.mkdir()
    aggregate.aggregate(str(out), str(build), procs=1)
    forms = [json.loads(l) for l in open(build / "new_forms.jsonl")]
    assert forms[0]["n_occ"] == 1                                  # the opens record leaves the count


@pytest.mark.parametrize("example, field, expected", [
    ("Updated: 30/10/2024", "context", True),
    ("30/10/2024", "context", False),
    ("3 days ago", "relative", True),
    ("2024-10-30 10:00", "near_canonical", True),
    ("0000-00-00", "placeholder", True),
    ("1730246400", "epoch", True),
])
def test_rate(example, field, expected):
    assert purity.rate(example)[field] is expected


@pytest.mark.parametrize("form, cls", [
    ("9999-99-99", "strict"), ("9999-99-99 99:99", "A"), ("9999/99/99", "B"), ("9999-99-99T99:99:99+9999", "A"),
    ("9999-99-99T99:99:99--999", "C"), ("99/99/9999", "D"),
])
def test_iso_class(form, cls):
    assert purity.iso_class(form) == cls


@pytest.mark.parametrize("s, skeleton", [
    ("30 Oct 2024", "99 MMM 9999"),
    ("Wednesday, 30 October 2024 10:00 PM", "EEEE, 99 MMMM 9999 99:99 a"),
    ("30.10.2024 10:00 CET", "99.99.9999 99:99 z"),
    ("October 1st, 2024", "MMMM 9o, 9999"),
])
def test_field_skeleton(s, skeleton):
    pytest.importorskip("babel")
    assert purity.field_skeleton(s) == skeleton


@pytest.mark.parametrize("fs, date, iso, cls", [
    ("99/99/9999", "complete", "D", "numeric year last"),
    ("9999-99-99T99:99:99--999", "complete", "C", "broken ISO"),
    ("99 MMM 9999", "complete", None, "name D-M-Y"),
    ("MMMM 99, 9999", "complete", None, "name M-D-Y"),
    ("MMMM 9999", "partial", None, "partial date"),
    ("9999年99月99日", "complete", None, "CJK numeric"),
])
def test_date_class(fs, date, iso, cls):
    assert purity.date_class(fs, date, iso) == cls


def test_family():
    labels = {"date": "complete", "has_time": True}
    assert purity.family("99 MMM 9999 99:99 a", "30 Oct 2024 10:00 PM", labels, None) == "name D-M-Y | Latin | 12h"
    assert purity.family("99.99.9999 99:99 z", "30.10.2024 10:00 CET", labels, "D") == "numeric year last | 24h | zone"


def test_questionnaire_validation():
    ok = {"canonical": False, "near_canonical": False, "context": False, "url_or_code": False, "multiple": False,
          "relative": False, "non_gregorian": False, "date": "complete", "has_time": True, "language": "en"}
    assert purity.parse_questionnaire("```json\n" + json.dumps(ok) + "\n```") == ok
    with pytest.raises(ValueError):
        purity.parse_questionnaire(json.dumps({**ok, "date": "full"}))
    with pytest.raises(ValueError):
        purity.parse_questionnaire(json.dumps({k: v for k, v in ok.items() if k != "language"}))


def test_field_skeleton_weekday_width_as_in_the_paper():
    """'Mon' is a wide weekday name in locales that inherit CLDR root's names; the paper's skeletons read it as
    abbreviated, which a fresh process reproduces by loading Babel's data in the paper machine's order first"""
    pytest.importorskip("babel")
    import subprocess
    import sys
    code = ("from messy_datetimes.rebuild.purity import field_skeleton; "
            "print(field_skeleton('Mon, 30 Sep 2024')); print(field_skeleton('Tue Sep 21st'))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split("\n")
    assert out[:2] == ["EEE, 99 MMM 9999", "EEE MMM 99o"]


def test_bronze_input_by_records_ties_by_value(tmp_path):
    """the manifest holds the strings of the retained forms outside dm_ambiguous and the sentinels, by records, and
    strings of equal records by value, whatever order the pool file holds them in"""
    pq = pytest.importorskip("pyarrow.parquet")
    import pyarrow as pa
    rows = [("31/10/2024", 1, 5, False), ("30/10/2024", 1, 5, False), ("2024-10-30 10:00", 2, 9, False),
            ("01/02/2024", 1, 7, True), ("1/1/1970", 1, 8, False), ("Oct 30", 3, 6, False), ("29/10/2024", 1, 5, False)]
    pq.write_table(pa.table({"value": [r[0] for r in rows], "sk_id": [r[1] for r in rows],
                             "n_occ": [r[2] for r in rows], "n_src": [1] * len(rows), "lang": ["de"] * len(rows),
                             "dm_ambiguous": [r[3] for r in rows], "source": ["ext"] * len(rows)}),
                   tmp_path / "pool_full.parquet")
    with open(tmp_path / "families_full.jsonl", "w") as f:       # form 3 is not retained
        f.write(json.dumps({"sk_id": 1, "family": "numeric"}) + "\n" + json.dumps({"sk_id": 2, "family": "iso"}) + "\n")
    summary = pool.bronze_input(str(tmp_path), str(tmp_path / "bronze"))
    manifest = [json.loads(line) for line in open(tmp_path / "bronze" / "bronze_manifest.jsonl")]
    assert [r["input"] for r in manifest] == ["2024-10-30 10:00", "29/10/2024", "30/10/2024", "31/10/2024"]
    assert manifest[0]["row_id"] == pool.string_id("2024-10-30 10:00") and manifest[0]["family"] == "iso"
    assert summary == {"distinct_kept": 4, "sentinel_strings": 1, "ambiguous_rows": 1, "rows_not_retained_form": 1,
                       "canonical_once_trimmed": 0}


def test_canonical_once_trimmed_leaves_the_pool(tmp_path):
    """a canonical value with padding is canonical for the system that reads it trimmed: the year-alone form leaves the
    families, and the other such strings leave the pool file and the bronze input with their records"""
    pq = pytest.importorskip("pyarrow.parquet")
    import pyarrow as pa
    assert pool.is_trimmed_canonical(" 2019") and pool.is_trimmed_canonical("\\n2018\\t") and pool.is_trimmed_canonical("2024-07 ")
    assert not pool.is_trimmed_canonical("2019-20 ") and not pool.is_trimmed_canonical("2019 AD")
    assert pool.canonical_form("9999") and not pool.canonical_form("9999-99")
    rows = [(" 2019", 1, 5.0, False), ("2024-07 ", 2, 2.5, False), ("2024-13 ", 2, 4.0, False), ("2024-07-01 ", 3, 9.0, False)]
    pq.write_table(pa.table({"value": [r[0] for r in rows], "sk_id": [r[1] for r in rows],
                             "n_occ": [r[2] for r in rows], "n_src": [1] * len(rows), "lang": [""] * len(rows),
                             "dm_ambiguous": [r[3] for r in rows], "source": ["ext"] * len(rows)}),
                   tmp_path / "pool_full.parquet")
    (tmp_path / "purity").mkdir()
    with open(tmp_path / "purity" / "skeletons.jsonl", "w") as f:
        for sk, form in ((1, "9999"), (2, "9999-99"), (3, "9999-99-99")):
            f.write(json.dumps({"sk_id": sk, "skeleton": form}) + "\n")
    with open(tmp_path / "families_full.jsonl", "w") as f:       # form 1 left the families, form 3 is a control form
        f.write(json.dumps({"sk_id": 2, "family": "partial date | no time"}) + "\n")
    assert pool.trim_canonical(str(tmp_path)) == {"strings": 2, "records": 7.5, "outside_ambiguous": 7.5}
    assert pq.read_table(tmp_path / "pool_full.parquet")["value"].to_pylist() == ["2024-13 ", "2024-07-01 "]
    summary = pool.bronze_input(str(tmp_path), str(tmp_path / "bronze"))
    assert [json.loads(line)["input"] for line in open(tmp_path / "bronze" / "bronze_manifest.jsonl")] == ["2024-13 "]
    assert summary["canonical_once_trimmed"] == 0 and summary["rows_not_retained_form"] == 1
