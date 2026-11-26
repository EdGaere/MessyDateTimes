## MESSY DATETIMES
Edward Gaere and Florian von Wangenheim | November 2026

### Introduction
MESSY DATETIMES is a benchmark for evaluating datetime parsers on real-world web datetimes with validated reference
readings. Unlike datasets that present datetimes in a few standard forms or generate and rewrite them synthetically,
it comprises verbatim values as published on the web: month and weekday names in many languages and scripts, day-first
and month-first orders, 12-hour clocks, time zones, and values that do not hold a complete date.

The benchmark is derived from all 136.8bn records of the 2024-12 release of the Web Data Commons (WDC) corpus: 220m
records of schema.org date properties survive the filters, 2.73m distinct non-canonical datetime values. It is released
in three tiers by depth of validation, with a container that scores a system as the paper does, draws stratified
samples, and rebuilds the benchmark from a newer WDC release. See the paper for details:

> E. Gaere, F. von Wangenheim. *MESSY DATETIMES: A Benchmark for Parsing Real-World Datetimes.* PVLDB 20 (VLDB 2027),
> Experiment, Analysis & Benchmark track (under review).

| Path | What it is |
|---|---|
| [`benchmark/`](benchmark/) | the three tiers, gzipped JSONL, and the files `sample` draws from ([data card](benchmark/README.md)) |
| [`artifact/`](artifact/) | the container, `messy-datetimes <verb>`: inspect, reproduce, rebuild ([README](artifact/README.md)) |

### The tiers

| Tier | Strings | Label |
|---|---|---|
| gold | 1,000 | checked by hand by the authors |
| silver | 10,760 | the scored sample: every score in the paper is computed on these rows; Gemma 4 31B, re-read by Claude Opus 5.5 where suspect, the conventions of section 'Labelling and validation', the hand check |
| bronze | 2,729,795 | every distinct value of the pool as published (2,500,044 distinct strings once trimmed); Gemma 4 31B and the conventions |

Every gold value is a silver value and every silver value a bronze value, and a value carries the same label in every
tier that holds it. The label is the datetime in ISO 8601, or `NONE` when the value holds no complete date (the correct
answer is then to abstain). Examples from the gold tier, verbatim:

| Value | Label | Family |
|---|---|---|
| `Sun Jan 07 12:55:22 UTC 2024` | `2024-01-07T12:55:22+00:00` | name M-D-Y, weekday, 24h, zone |
| `2017-01-02T14:31:24CST` | `2017-01-02T14:31:24-06:00` | numeric Y-M-D, 24h, zone |
| `أغسطس 7, 2019` | `2019-08-07` | name M-D-Y, non-Latin |
| `27 septembre 2024 à 10h19min` | `2024-09-27T10:19:00` | name D-M-Y, 24h |
| `8 июня 2023 г. 07:38` (a narrow no-break space before `г.`) | `2023-06-08T07:38:00` | name D-M-Y, non-Latin, 24h |
| `2020年02月25日 13時01分` | `2020-02-25T13:01:00` | CJK numeric, 24h |
| `2024-10-24T10:00Z-5` | `2024-10-24T10:00:00-05:00` | a Z before an offset: the smallest repair drops the Z |
| `Jun 2022` | `NONE` | partial date |
| `mardi 15 octobre` | `NONE` | partial date, weekday |
| `12:00:00.000Z` | `NONE` | no date |

### Viewing a file
The files are JSONL, compressed; `jq` is recommended for viewing a row.

```bash
# the first five rows of the gold tier
gunzip -c benchmark/messy_datetimes_gold.jsonl.gz | head -n5 | jq . | less

# bronze is in four parts; concatenated they are one gzip file
cat benchmark/messy_datetimes_bronze-0000*-of-00004.jsonl.gz | gunzip -c | head -n5 | jq .
```

### Scoring a system

```bash
pip install "messy-datetimes @ git+https://github.com/EdGaere/MessyDateTimes#subdirectory=artifact"

# one JSON line per silver row: {"id": ..., "answer": ...}
messy-datetimes score --tier silver --answers my_answers.jsonl --boot 2000

# the paper's own scores, from the paper's answers
messy-datetimes score --tier silver --answers paper --system dateparser-null
```

The comparator, the weights and the exclusions are those of the paper (section 'Scoring'); see
[artifact/README.md](artifact/README.md) for every verb, and `messy-datetimes compare 2024-10-30 "2024-10-30 00:00"` for
the comparator alone.

### Citation

```bibtex
@article{gaere2027messydatetimes,
  title   = {{MESSY DATETIMES}: A Benchmark for Parsing Real-World Datetimes},
  author  = {Gaere, Edward and von Wangenheim, Florian},
  journal = {Proceedings of the VLDB Endowment},
  volume  = {20},
  year    = {2027},
  note    = {Under review}
}
```

### Licence
The software under `artifact/` is MIT ([artifact/LICENSE](artifact/LICENSE)); the data's origins and terms are in
[artifact/LICENSE-DATA](artifact/LICENSE-DATA).
