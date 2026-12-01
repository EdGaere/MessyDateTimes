# MESSY DATETIMES: the benchmark tiers

Gzipped JSONL, one row per value, nested: every gold value is a silver value, every silver value a bronze value (except
the 116 canonical ISO controls of the sample, which are out of scope and not in the pool), and a value carries the same
label in every tier that holds it.

| File | Rows | What it is |
|---|---|---|
| `messy_datetimes_gold.jsonl.gz` | 1,000 | strings of the second-stage subsample whose label the authors checked by hand; 990 are scored (the other 10 are clean ISO controls, checked by hand but `excluded`) |
| `messy_datetimes_silver.jsonl.gz` | 10,760 | the scored sample: every score in the paper is computed on these rows; 10,421 are scored (339 `excluded`) |
| `messy_datetimes_bronze-0000{1..4}-of-00004.jsonl.gz` | 2,729,795 | every distinct value of the pool as published, 220m records of the 2024-12 WDC schema.org release, in four parts; trimmed (`input`, the string a system reads) they are 2,500,044 distinct strings (`score --tier bronze --strings`) |
| `messy_datetimes_forms.jsonl.gz` | 144,717 | one row per digit-masked form (`pattern_id`): family, field skeleton, task, records, records by property; the frame `sample` draws from |
| `messy_datetimes_sampling_state.json.gz` | | what `sample` needs beyond bronze to redraw silver exactly (the first release's form uniforms and carried strings, the sentinel strings, the drawn control forms' strings) |
| `messy_datetimes_contamination_original.jsonl.gz` | 5,193 | the contamination check's sample (1.0.16): the parsing strings of an earlier family sample, in the tiers' layout; 5,082 scored. Ids `contamination-<row>`, shared with the rewritten sample |
| `messy_datetimes_contamination_rewritten.jsonl.gz` | 5,193 | the same rows, each date rewritten in exactly its own surface form (`orig_input`: the original string), labelled by the first reader; 311 of the rewritten strings are in bronze, and the verb `contamination` leaves their rows out of both samples |
| `messy_datetimes_answers_contamination_{original,rewritten}.jsonl.gz` | | the paper's answers of its 31 systems on the two samples (`contamination --answers paper`) |
| `messy_datetimes_columns.jsonl.gz` | 715,549 | the paper's column tier (1.0.16): 1,080 columns of m = 1, 2, 3 or 10 formats, one row per (column, string), drawn on the bronze tier of 2026-11-01, so its labels are that tier's; `messy-datetimes columns` writes it |
| `messy_datetimes_columns.summary.json` | | its frame and the descriptives of every cell and column |

Bronze is split in four parts to keep each file under GitHub's 50 MB; the parts follow each other in bronze's order (by
records, descending), and concatenated they are one gzip file of the whole tier:

```bash
cat messy_datetimes_bronze-0000*-of-00004.jsonl.gz > messy_datetimes_bronze.jsonl.gz
```

The concatenation decompresses to the bytes of the single-file bronze tier the authors built (SHA-256 of the
uncompressed JSONL: `78d0604844918c8b026022a50cb6295bafb6e0675a022bf40dbb6e1040857484`; the single files' checksums as
built: `SHA256SUMS.single_file`). Checksums of the files here: `SHA256SUMS`; counts: `release_summary.json`.

Viewing a row (with `jq`):

```bash
gunzip -c messy_datetimes_silver.jsonl.gz | head -n 5 | jq .
```

## Fields (every tier)

| Field | Meaning |
|---|---|
| `id` | `b` + the 8-byte BLAKE2b hash of `value`, hex; the same in every tier |
| `value` | the value as published, padding included, with four characters written as two-character escapes, as the WDC extraction stores them: line feed `\n`, tab `\t`, carriage return `\r`, backslash `\\`. The escapes are deliberate and reversible (replace `\` + character by the character); a value holds no real line break |
| `input` | the string a system reads: `value` without the spaces and the `\n` `\r` `\t` escapes at either end. Escapes inside the string stay escaped, as the paper's systems read them (359 scored silver strings, 0.6% of the parsing weight) |
| `label` | the datetime in ISO 8601 (RFC 3339 profile), or `NONE` when the value holds no complete date; `null` for 21 bronze strings no reader could label |
| `label_certain` | the reader's own certainty flag (Gemma flags a reading it had to guess); `true` for Claude and hand labels |
| `label_source` | who gave the label: `gemma` (Gemma 4 31B), `claude` (Claude Opus 5.5, re-reading a string flagged as suspect), `claude_broken_template` (Claude Opus 5.5 on a bronze string Gemma copied back instead of reading), `hand` (the authors), `rule:<name>` (a convention of section 'Labelling and validation' applied by the scorer's rule, below) |
| `first_reading` | the first reader's label before any second reading, rule or hand check (in bronze: Gemma's, or Claude's where Gemma copied the input back) |
| `family` | the string's family (date order, script, time, zone; section 'Grouping into formats and families'), given by rules to the whole form; the family is the sample's stratum and stays as drawn where the rules misread a form (see "Family names" below) |
| `task` | the family's task: `parsing` (mostly datetimes) or `abstention` (mostly `NONE`), as in the paper; for bronze families the sample does not hold, by the occurrence-weighted share of `NONE` labels. The task belongs to the family, not to the row's label: a parsing row may be labelled `NONE` (a broken string, such as `2024-09-18T14:04:NaN`: the system must decline) and an abstention row may carry a datetime (`2021-0420` in *partial date \| no time*): 160 and 71 scored silver rows, 0.30% and 0.51% of their task's weight (gold: 15 and 5). Score by `task` as given: recomputing it from `label` changes the paper's scores |
| `pattern_id` | the digit-masked form the string belongs to (a *format* in the paper; the paper's *pattern* is the coarser level above it) |
| `language` | the value's language tag as WDC records it; empty when none (72% of the bronze values) |
| `records` | the string's records (N-Quads) in the full scan, estimated: the form's records shared among its strings in proportion to how often each was seen (fractional) |
| `hard_case` | the hard-case pattern the string matches (section 'Labelling and validation'), or `null` |
| `excluded` | `null`, or why the string leaves the benchmark at scoring: `order_ambiguous` (two or more valid readings of an all-numeric date), `placeholder` (the label is outside the comparator's years or an impossible date), `sentinel` (a placeholder value such as 1/1/0001 or the Unix epoch), `clean_iso` (a canonical ISO value, out of scope), `unlabelled` |

Silver and gold add `sample_row_id` and `score_weight`; gold adds `hand_verdict` (`confirmed`, `corrected`) and
`label_before_hand_check`.

## Scoring a system as the paper does

Drop the rows with `excluded` set. A system's score on a task is `sum(score_weight * correct)` over the task's rows
(the weights of a task sum to 1, so the weights of a tier sum to 2: score each task on its own): each family weighs its share of the task's records, and inside a family each sampled
form weighs its records over its inclusion probability (Horvitz-Thompson), shared by its strings. `correct` is the
paper's comparator (`messy-datetimes compare`; artifact/src/messy_datetimes/comparator.py): wall clock on a label without a zone, the instant on a label with one (an answer
that drops the zone is wrong), a date-only label is midnight, `NONE` is correct only without an answer. Where a string names a zone abbreviation with more than one UTC offset (CDT, CST, IST, PST: `artifact/src/messy_datetimes/data/zone_abbrev.json`, from the IANA database) and no numeric offset, the label's time under any of these offsets is correct. Gold weights
reproduce the gold-tier scores of section 'Labelling and validation' (the second-stage design restricted to the gold rows).
`messy-datetimes score --tier silver --answers <file>` does all of this (artifact/README.md). `score` also prints one score over both tasks, each task at its share of the pool's records (parsing 84.1%, abstention 15.9%: `artifact/src/messy_datetimes/data/task_share.json`), and with `--classes` the parsing task's lost records by error class (the paper's section 'Scoring': a wrong answer takes the first class that applies).

The gold tier is a subsample of 1,000 strings, so its weights rest on few strings: on gold abstention, the bare time
`14:14` carries 45% of the weight and the four heaviest strings 79%; on gold parsing, `01/01/2025` carries 14%. A
gold-weighted score is therefore wide (the paper gives its interval, e.g. Claude Haiku 5.5 parses 99.5% [97.1, 100.0]
on gold); compare systems on silver, whose four heaviest strings carry 43% of abstention and 8% of parsing.

## Persian dates in bronze

The filter that drops non-Gregorian dates decides once per digit-masked form, from the form's most frequent string. An
estimated 3.3m of the pool's records (1.5%) are therefore Persian (Solar Hijri) dates that remain, such as
`1402/11/28 17:18:46`, nearly all in the form `9999/99/99 99:99:99`, which Gregorian dates share. Their bronze labels are
inconsistent: some are `NONE`, some keep the year as written, some are converted. Table 5 of the paper does not count them.
Silver holds three strings of that form, all Gregorian; with the Persian records taken out of the weights, no system's
score over both tasks changes by more than 1.3 points.

## Family names

Families are read by rules off each form's CLDR field skeleton (section 'Grouping into formats and families'), with the completeness of the date taken
from the filter's reader. The rules match names against every CLDR locale, which misreads some forms; the names stay
as drawn, because the family is the stratum the sample was drawn from and the weight each string carries. Known cases
(counts in gold):

| Case | Cause | Gold rows | Example |
|---|---|---|---|
| *name Y-M-D* with a numeric month | a zone abbreviation or `NaN` matches a month name of some locale | 16 | `2016-11-17EST2:42PM`, `2014-04-24T14:49EST` |
| *numeric other* with a month name | the month is written in a way CLDR does not hold: no accent or period (`Aout`, `Juil`), a mixed-script homoglyph (`Oktobаr`, Cyrillic а), an inflected or prefixed form (`lokakuun`, `בפברואר`), Vietnamese month words (`Tháng Năm`), a name glued to an escape (`28\nМай 2019`), an HTML entity or mojibake (`j&#xFA;lius`, `J�nner`) | 67 | `Jeudi 25 Juil 2024 19:11:00 +0000` |
| *12h* with a 24-hour clock | a stray AM/PM word on a 24-hour time (8), or a weekday that matches a day-period word of some locale (`Mo`, 2) | 10 | `18:32 PM, 17 September 2024, Tuesday`, `Mo, 03 Feb 2014 16:20:06 +0100` |
| *partial date* holding a full date | the reader judged the form's date incomplete, the label reads a full date | 5 | `2022-Led-27T21:09:01+01:00`, `2018-márc-28T16:30:59+01:00` |

The labels are not affected: every string is scored against its own reference.

## The rules over the readings

The scorer (`score_families.py`) builds every reference in this order: Gemma's reading; a Claude re-reading of the same
string; the RFC 3339 midnight-offset rule; the conventions of section 'Labelling and validation' that a rule on the string can apply
(`convention()`); the strings it labels by name (`broken_time`, below); the hand check. Silver and gold are its output. A bronze value of the silver tier takes its silver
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
| `broken_time` | a complete date followed by a broken or incomplete time: the date alone (listed by name: 21 silver strings, 3 of them gold, since 1.0.14) | `2015-01-07T001:54` -> `2015-01-07`, `2024-05-30T00:` -> `2024-05-30` |

The gold labels were checked by the authors, who saw each label. `second_annotator/` holds a blind sheet for a second
person: 300 gold strings drawn uniformly (seed 20261111) with no label, family or verdict (`sheet.html` to fill in a
browser, `sheet.csv`, `GUIDELINES.md`). `python artifact/tools/second_annotator.py agree --gold
messy_datetimes_gold.jsonl.gz --answers answers.json` gives the agreement with the gold labels under the comparator
(share with a Wilson interval, by kind of label, Cohen's kappa on NONE against a datetime) and the disagreements to
adjudicate; `... sheet` rebuilds the sheet. No annotation has been returned yet.

No second reader checked the remaining bronze labels, and no hand check was made on bronze: on the gold strings,
Gemma's first reading is wrong on 3.7% (0.24% of the records).
