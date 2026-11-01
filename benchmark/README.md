# MESSY DATETIMES: the benchmark tiers

Gzipped JSONL, one row per value, nested: every gold value is a silver value, every silver value a bronze value (except
the 116 canonical ISO controls of the sample, which are out of scope and not in the pool), and a value carries the same
label in every tier that holds it.

| File | Rows | What it is |
|---|---|---|
| `messy_datetimes_gold.jsonl.gz` | 1,000 | strings of the second-stage subsample whose label the authors checked by hand |
| `messy_datetimes_silver.jsonl.gz` | 10,763 | the scored sample: every score in the paper is computed on these rows |
| `messy_datetimes_bronze-0000{1..4}-of-00004.jsonl.gz` | 2,729,832 | every distinct string of the pool, 220m records of the 2024-12 WDC schema.org release, in four parts |
| `messy_datetimes_forms.jsonl.gz` | 144,718 | one row per digit-masked form (`pattern_id`): family, field skeleton, task, records, records by property; the frame `sample` draws from |
| `messy_datetimes_sampling_state.json.gz` | | what `sample` needs beyond bronze to redraw silver exactly (the first release's form uniforms and carried strings, the sentinel strings, the drawn control forms' strings) |

Bronze is split in four parts to keep each file under GitHub's 50 MB; the parts follow each other in bronze's order (by
records, descending), and concatenated they are one gzip file of the whole tier:

```bash
cat messy_datetimes_bronze-0000*-of-00004.jsonl.gz > messy_datetimes_bronze.jsonl.gz
```

The concatenation decompresses to the bytes of the single-file bronze tier the authors built (SHA-256 of the
uncompressed JSONL: `f2ef0d1194648f9b644727bb94ec878f132b56b6cdbc278146ff906b1e338f5b`; the single files' checksums as
built: `SHA256SUMS.single_file`). Checksums of the files here: `SHA256SUMS`; counts: `release_summary.json`.

Viewing a row (with `jq`):

```bash
gunzip -c messy_datetimes_silver.jsonl.gz | head -n 5 | jq .
```

## Fields (every tier)

| Field | Meaning |
|---|---|
| `id` | `b` + the 8-byte BLAKE2b hash of `value`, hex; the same in every tier |
| `value` | the value as published, verbatim (padding and literal `\n` `\t` escapes included) |
| `input` | the string a system reads: `value` without the spaces and literal `\n` `\r` `\t` escapes at either end |
| `label` | the datetime in ISO 8601 (RFC 3339 profile), or `NONE` when the value holds no complete date; `null` for 21 bronze strings no reader could label |
| `label_certain` | the reader's own certainty flag (Gemma flags a reading it had to guess); `true` for Claude and hand labels |
| `label_source` | who gave the label: `gemma` (Gemma 4 31B), `claude` (Claude Opus 5.5, re-reading a string flagged as suspect), `claude_broken_template` (Claude Opus 5.5 on a bronze string Gemma copied back instead of reading), `hand` (the authors), `rule:<name>` (a convention of Section 3.2 applied by the scorer's rule, below) |
| `first_reading` | the first reader's label before any second reading, rule or hand check (in bronze: Gemma's, or Claude's where Gemma copied the input back) |
| `family` | the string's family (date order, script, time, zone; Section 3.1) |
| `task` | the family's task: `parsing` (mostly datetimes) or `abstention` (mostly `NONE`), as in the paper; for bronze families the sample does not hold, by the occurrence-weighted share of `NONE` labels |
| `pattern_id` | the digit-masked form the string belongs to |
| `language` | the page's language tag as the WDC extraction records it; empty when none |
| `records` | the string's records (N-Quads) in the full scan, estimated: the form's records shared among its strings in proportion to how often each was seen (fractional) |
| `hard_case` | the hard-case pattern the string matches (Section 3.2, Table 4), or `null` |
| `excluded` | `null`, or why the string leaves the benchmark at scoring: `order_ambiguous` (two or more valid readings of an all-numeric date), `placeholder` (the label is outside the comparator's years or an impossible date), `sentinel` (a placeholder value such as 1/1/0001 or the Unix epoch), `clean_iso` (a canonical ISO value, out of scope), `unlabelled` |

Silver and gold add `sample_row_id` and `score_weight`; gold adds `hand_verdict` (`confirmed`, `corrected`) and
`label_before_hand_check`.

## Scoring a system as the paper does

Drop the rows with `excluded` set. A system's score on a task is `sum(score_weight * correct)` over the task's rows
(the weights of a task sum to 1): each family weighs its share of the task's records, and inside a family each sampled
form weighs its records over its inclusion probability (Horvitz-Thompson), shared by its strings. `correct` is the
paper's comparator (`messy-datetimes compare`; artifact/src/messy_datetimes/comparator.py): wall clock on a label without a zone, the instant on a label with one (an answer
that drops the zone is wrong), a date-only label is midnight, `NONE` is correct only without an answer. Gold weights
reproduce the gold-tier scores of Section 3.2 (the second-stage design restricted to the gold rows).
`messy-datetimes score --tier silver --answers <file>` does all of this (artifact/README.md).

## The rules over the readings

The scorer (`score_families.py`) builds every reference in this order: Gemma's reading; a Claude re-reading of the same
string; the RFC 3339 midnight-offset rule; the conventions of Section 3.2 that a rule on the string can apply
(`convention()`); the hand check. Silver and gold are its output. A bronze value of the silver tier takes its silver
label; every other bronze value goes through the same steps, so the tiers follow one set of conventions:

| Rule | Convention | Example |
|---|---|---|
| `hour_twice` | the hour printed twice, read as written | `2024-11-1T04-04-00-00` -> `2024-11-01T04:04:00+00:00` |
| `z_offset` | a Z before an offset: the smallest repair drops the Z | `2024-10-24T10:00Z-5` -> `...T10:00:00-05:00` |
| `hyphen` | year then four digits: year, month, day | `2021-0420` -> `2021-04-20` |
| `month_for_minutes` | a month name where the minutes belong: the date alone | `2024-11-23CET00:Nov` -> `2024-11-23` |
| `midnight_offset` | an offset given to a string with no clock time: the date alone (RFC 3339) | `Thu, 19 Dec 2019GMT` -> `2019-12-19` |
| `doubled_sign` | a doubled sign before the offset read as one minus | `2000-02-03T00:10:00--500` -> `...-05:00` |
| `greek_ampm` | ΠΜ (π.μ.) before noon, ΜΜ (μ.μ.) after | `14 Οκτωβρίου 2019 10:58 ΠΜ` -> `T10:58` (Gemma: `T22:58`) |
| `czech_month` | čen is June, čec July | `čec 04, 2024` -> `2024-07-04` (Gemma: December) |

No second reader checked the remaining bronze labels, and no hand check was made on bronze: on the gold strings,
Gemma's first reading is wrong on 3.7% (0.24% of the records).
