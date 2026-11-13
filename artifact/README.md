# MESSY DATETIMES: the container

`messy-datetimes <verb>`, the twelve verbs of the paper's container table: inspect the systems and the comparator,
reproduce the paper's scores on the released tiers (gold and silver are fixed files, in ../benchmark), draw stratified
samples, or rebuild bronze and silver from a WDC release. The tiers, their fields and the rules over the readings are
described in [../benchmark/README.md](../benchmark/README.md).

From a clone, the verbs read the tiers in ../benchmark; installed elsewhere, they download them from this repository on
first use (into `~/.cache/messy-datetimes/<version>`, or `--data DIR`) and check every file against the SHA-256 the
package ships.

## Install

```bash
pip install "messy-datetimes[models,rebuild] @ git+https://github.com/EdGaere/MessyDateTimes#subdirectory=artifact"
messy-datetimes --help
```

The Docker image carries every parser runtime of the paper (Python, Node, Java, the DataPrep environment):

```bash
docker run --rm -v ~/.cache/messy-datetimes:/data ghcr.io/edgaere/messydatetimes score --tier silver --answers paper
```

To build it from a clone instead (every runtime is downloaded from upstream at build time):
`docker build -t messydatetimes artifact`.

API keys are read from `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` (environment, never arguments); the reader and the open
models run on any OpenAI-compatible endpoint (`--base-url`, `--reader-url`; vLLM serves them).

## The container: `messy-datetimes <verb>`

| Verb | Description | Arguments | Example |
|---|---|---|---|
| *Inspect* | | | |
| `parsers` | List the 23 parser configurations and their settings | `--show` | `parsers --show dateparser-strict` |
| `models` | List the language models and their settings | `--show` | `models --show phi-4-mini` |
| `prompts` | Print the eight prompts verbatim | `--show` | `prompts --show direct2` |
| `compare` | Compare one answer with one reference (the regex comparator) | reference, answer | `compare 2024-10-30 "2024-10-30 00:00"` |
| *Reproduce* | | | |
| `run` | Run a system over a tier, timing each value | `--system --tier --prompt --base-url` | `run --system dateparser --tier silver` |
| `score` | Score answers as in Section 4.4 | `--tier --answers --boot` | `score --tier silver --answers a.jsonl` |
| `sample` | Draw a stratified sample; the defaults redraw silver | `--by --per-stratum --seed` | `sample --by language --seed 7` |
| `cascade` | Compose a parser followed by a language model from their answers (Section 5.4) | `--tier --answers --first --second --boot` | `cascade --tier silver --answers paper` |
| `batch` | Run and score in-prompt batching, k values per prompt (Section 5.5) | `--tier --answers --system --k --composition` | `batch --tier silver --answers paper` |
| `columns` | Draw the column tier: columns of m formats, prompt and held-out strings | `--m --scope --seed --columns` | `columns` |
| `generate` | Have a language model write a parser per column and k (induction) | `--tier --system --plan --host` | `generate --tier columns_seed20261101.jsonl.gz --system claude-haiku-5.5` |
| `transduce` | Have a language model answer a column's k values in one prompt (transduction) | `--tier --system --plan` | `transduce --tier columns_seed20261101.jsonl.gz --system qwen3-4b` |
| `infer` | Run a deterministic inferrer per column and k (format once, parse many) | `--system --tier --k --cell` | `infer --system duckdb --tier columns_seed20261101.jsonl.gz` |
| *Rebuild* | | | |
| `scan` | Read the datetime values of a WDC release and keep the non-canonical ones (first filter of Table 3) | `--release --out` | `scan --release 2024-12` |
| `pool` | Apply the other six filters of Table 3 and build the pool | `--scan --out` | `pool --scan scan/` |
| `label` | Label a tier: reader, second reader, conventions (Section 3.2) | `--tier --reader-url --reader-model` | `label --tier bronze --reader-url URL` |

`messy-datetimes <verb> --help` gives every option and more examples.

## Scoring a system as the paper does

Run the system over a tier, or write its answers yourself, one JSON line per tier row:

```json
{"id": "bd7ea79e2ef0a7ef3", "answer": "2022-12-13T05:50:00"}
```

then `messy-datetimes score --tier silver --answers answers.jsonl --boot 2000`. A task's score is
`sum(score_weight * correct)` over its rows with `excluded` unset (the weights of a task sum to 1): each family weighs
its share of the task's records, and inside a family each sampled form weighs its records over its inclusion
probability (Horvitz-Thompson), shared by its strings. `correct` is the paper's comparator (`messy-datetimes compare`):
every ISO 8601 sequence in the answer is a candidate; wall clock on a label without a zone, the instant on a label with
one (an answer that drops the zone is wrong), a date-only label is midnight, `NONE` is correct only without an answer. Where a string names a zone abbreviation with more than one UTC offset (CDT, CST, IST, PST: `src/messy_datetimes/data/zone_abbrev.json`, from the IANA database) and no numeric offset, the label's time under any of these offsets is correct.
The intervals come from a bootstrap that repeats the sample's design inside each family (forms resampled with
replacement, each keeping its strings). `score` also prints one score over both tasks, each task at its share of the pool's records (parsing 84.0%, abstention 16.0%: `src/messy_datetimes/data/task_share.json`), and with `--classes` the parsing task's lost records by error class (the paper's Section 4.4: a wrong answer takes the first class that applies).

**Reproducing the paper.** The paper's own answers are release files too:
`messy-datetimes score --tier silver --answers paper --boot 2000` scores every system of the paper on silver,
`--subsample --answers paper-subsample` the proprietary models' prompts on the second-stage subsample (marked †
in the language-model table), and `--tier gold --answers paper` the gold-tier scores of Section 3.2.

<!-- label-origin:begin (generated by the paper's make_label_tables.py; do not edit) -->
### Label circularity

Accuracy (%, occurrence-weighted, 95% bootstrap intervals) on the gold tier, whose references were checked by hand, and on the silver tier split by the origin of each reference. *Gemma*: Gemma's reading, not re-read (8,683 strings, 95.9% of the occurrences). *Opus, same*: re-read by Claude Opus 5.5, which gave Gemma's reading (1,579, 3.6%). *Opus, changed*: re-read by Claude Opus 5.5, which gave another reading (234, 0.4%). The 8 strings whose reference the hand check set are left out of the split. Each split weighs the families it covers by their occurrences, so the splits do not average to the silver score. Counts are of distinct strings: the 10,537 scored rows hold 10,504 strings, as 33 strings stand for two WDC forms that differ only in white space, each scored with its own occurrences. Claude Opus 5.5 re-read 1,814 strings; the hand check set the reference of 1 of them.

| System | Gold tier | Silver: Gemma | Silver: Opus, same | Silver: Opus, changed |
|---|---|---|---|---|
| *Parsing* | | | | |
| Claude Haiku 5.5 | 99.5 [97.5, 100.0] | 99.2 [98.5, 99.8] | 97.3 [96.7, 100.0] | 96.2 [84.9, 97.9] |
| GPT-5.4 mini | 99.9 [98.3, 100.0] | 99.6 [99.0, 99.9] | 99.7 [98.2, 99.9] | 95.4 [84.4, 98.0] |
| GPT-5.4 nano | 99.4 [97.5, 99.8] | 99.5 [98.9, 99.8] | 94.5 [86.5, 97.8] | 34.0 [22.3, 37.5] |
| Qwen3 4B | 98.8 [95.1, 99.3] | 98.9 [98.1, 99.4] | 88.6 [82.5, 96.5] | 43.7 [28.4, 47.2] |
| dateparser, strict → Claude | 98.8 [94.6, 99.7] | 99.3 [98.6, 99.7] | 96.1 [94.6, 97.6] | 70.3 [67.3, 84.8] |
| dateparser | 89.3 [83.1, 91.8] | 92.6 [90.9, 93.8] | 69.9 [59.2, 76.8] | 50.3 [47.8, 57.9] |
| *Abstention* | | | | |
| Claude Haiku 5.5 | 99.6 [99.5, 99.7] | 99.5 [99.4, 99.6] | 99.6 [99.5, 99.7] | 33.2 [22.3, 40.0] |
| GPT-5.4 mini | 92.8 [47.4, 98.2] | 95.7 [80.9, 97.6] | 99.1 [99.0, 99.2] | 22.9 [19.1, 28.9] |
| GPT-5.4 nano | 55.0 [9.2, 71.4] | 69.5 [41.4, 77.6] | 20.0 [0.7, 93.2] | 20.0 [16.5, 25.8] |
| Qwen3 4B | 95.4 [80.6, 97.8] | 92.0 [75.1, 95.9] | 96.1 [64.9, 97.3] | 0.4 [0.0, 3.4] |
| dateparser, strict → Claude | 99.9 [99.5, 100.0] | 99.5 [98.3, 99.9] | 99.8 [99.6, 99.9] | 99.0 [92.1, 100.0] |
| dateparser | 0.4 [0.2, 1.0] | 1.2 [0.6, 2.6] | 2.7 [0.3, 79.1] | 83.0 [66.2, 93.6] |
<!-- label-origin:end -->

<!-- paper-tables:begin -->
## Tables moved out of the paper

These tables left the paper for its page limit. Each is converted from the LaTeX file the paper's generators
write (`make_artifact_tables.py` in the paper's sources), so its numbers are those of the paper's scores.

### The second reading on the silver tier

The second reading on the silver tier, in distinct scored strings and as a share of them. The changed references hold 0.4% of the tier's occurrences.

|  | **Strings** | **%** |
|---|---|---|
| Distinct scored strings | 10,504 | 100 |
| Flagged (uncertain or contested), read by Claude | 1,316 | 12.5 |
| &nbsp;&nbsp;Claude's reading equals Gemma's | 1,100 | 10.5 |
| Read by Claude in an earlier round | 498 | 4.7 |
| &nbsp;&nbsp;Claude's reading equals Gemma's | 479 | 4.6 |
| Reference changed by the second reading | 234 | 2.2 |
| &nbsp;&nbsp;to a different day | 72 | 0.7 |

### Label error estimate

Label error estimate: share of the pool's records (%) whose score is in doubt, by tier. Gemma and Claude disagree on the filter's keep-or-drop decision for 1.1% of the records: 1.0% are left out of the benchmark, and of the 0.13% kept against Claude, 0.06% are out of scope by hand. Two rows are errors found by hand; the others rest on a convention, its label in parentheses. *Label wrong* differs by tier because the readers do: of the 1,000 gold values, the silver reference, re-read by Claude Opus 5.5 where suspect, was wrong for 4, and Gemma's own reading, which the bronze tier keeps unchecked, for 37.

|  | **Example** | **Silver** | **Bronze** |
|---|---|---|---|
| Hour printed twice (as written) | `2019-10-16T01-01-00-00` | 1.02 | 1.02 |
| Z before an offset (the written offset) | `2024-10-24T10:00Z-5` | 0.16 | 0.16 |
| Hyphen missing (the valid date) | `2021-0420` | 0.07 | 0.07 |
| Kept against Claude, out of scope by hand | `KQ20000101` | 0.06 | 0.06 |
| Label wrong, by hand on the gold tier |  | 0.02 | 0.24 |
| Zone with no time (the date alone) | `Sun, 29 Mar 2020GMT` | 0.02 | 0.02 |
| 6 other cases | `9:18 ΠΜ` | 0.02 | 0.02 |
| Doubled sign (one minus) | `…22:03:00--700` | 0.01 | 0.01 |
| **Total label error estimate** |  | 1.39 | 1.61 |

### Descriptives of the sampled strings and of the pool

Descriptives of the sampled strings and of the pool (%).

|  | % |
|---|---|
| **Sampled strings, by the year of the reference** |  |
| &nbsp;&nbsp;2006 to 2026 | 98 |
| &nbsp;&nbsp;2020 to 2024 | 66 |
| &nbsp;&nbsp;after 2024 (price validities, event dates) | 3.7 |
| &nbsp;&nbsp;before 2000 | 0.4 |
| **Sampled strings** |  |
| &nbsp;&nbsp;dated, with a clock time | 61 |
| &nbsp;&nbsp;dated, with a zone | 28 |
| &nbsp;&nbsp;no complete date (label `NONE`) | 17.8 |
| **Pool** |  |
| &nbsp;&nbsp;records in Latin script | 66 |
| &nbsp;&nbsp;records of digits only | 31 |
| &nbsp;&nbsp;records in Cyrillic, CJK, Greek, Arabic and Indic scripts | 2.5 |
| &nbsp;&nbsp;formats in these scripts | 27 |
| &nbsp;&nbsp;formats in Bengali alone | 12 |

### Parsing by system, with each system's worst family

Parsing: accuracy (%, occurrence-weighted) and latency per value (mean; --: not timed), with each system's worst family among those with at least 1% of the task and its most frequent failure there (hard labels: Section wild_hard_labels; ties broken alphabetically); language models with the prompt that parses best.

|  |  |  |  | **Failed example** |  |  |  |
|---|---|---|---|---|---|---|---|
| **System** | **Overall %** | **Worst family** | **%** | **Input** | **Expected output** | **Parsed output** | **ms** |
| GPT-5.4 mini, API | 99.7 [98.7, 99.8] | *numeric Y-M-D \| 24h \| zone* | 92.7 | `2022-09-19+0711:00:14+07:00` | `2022-09-19T11:00:14+07:00` | `2022-09-19T00:14:00+07:00` | 1,027 |
| Claude Haiku 5.5, API | 99.4 [98.1, 99.8] | *broken ISO \| 24h* | 93.5 | `2022-4-15T00-00-00-00` | `2022-04-15T00:00:00-00:00` | `2022-04-15T00:00:00.00` | 1,011 |
| GPT-5.4 nano, API | 99.1 [97.9, 99.4] | *broken ISO \| 24h* | 86.6 | `2021-08-01 20:36:47Africa/Malabo` | `2021-08-01T20:36:47+01:00` | `2021-08-01T20:36:47-08:00` | 1,058 |
| Qwen3 4B, thinking off, vLLM 0.16 | 98.7 [96.8, 99.2] | *numeric Y-M-D \| 24h \| zone* | 88.1 | `2020-06-19+0716:12:33+07:00` | `2020-06-19T16:12:33+07:00` | `2020-06-19T12:33:00+07:00` | 221 |
| Phi-4 Mini, vLLM 0.16 | 98.3 [97.1, 98.8] | *numeric Y-M-D \| 24h \| zone* | 82.0 | `2022-11-23CET16:58` | `2022-11-23T16:58:00+01:00` | `2022-11-23T16:58:00+02:00` | 206 |
| Llama 3.2 3B, vLLM 0.16 | 97.7 [96.5, 98.3] | *numeric Y-M-D \| 24h \| zone* | 67.4 | `2021-07-12CEST19:29` | `2021-07-12T19:29:00+02:00` | `2021-07-12T19:29` | 113 |
| Gemma 3 4B, vLLM 0.16 | 96.4 [92.4, 97.7] | *broken ISO \| 24h* | 50.3 | `2024-06-03T22:42:+0900` | `2024-06-03T22:42:00+09:00` | `2024-06-03T22:42:09+09:00` | 222 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 95.3 [91.4, 96.8] | *broken ISO \| 24h* | 45.4 | `2012-05-09 05:27:00Asia/Kolkata` | `2012-05-09T05:27:00+05:30` | `2012-05-09T05:27:00` | 3,484 |
| Llama 3.2 1B, vLLM 0.16 | 92.5 [88.2, 93.7] | *numeric Y-M-D \| 24h \| zone* | 19.1 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53Z` | 59 |
| Falcon3 3B, vLLM 0.16 | 92.0 [86.8, 94.0] | *numeric Y-M-D \| 24h \| zone* | 44.9 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53:00Z` | 145 |
| SmolLM2 1.7B, vLLM 0.16 | 90.6 [86.2, 92.9] | *numeric Y-M-D \| 24h \| zone* | 62.4 | `2021-07-12CEST19:29` | `2021-07-12T19:29:00+02:00` | `2021-07-12T15:29+02:00` | 103 |
| dateparser 1.4.1, strict | 90.0 [86.0, 91.5] | *broken ISO \| 24h \| zone* | 11.7 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 16 |
| dateparser 1.4.1 | 89.9 [86.0, 91.5] | *broken ISO \| 24h \| zone* | 11.7 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 8.2 |
| dateutil 2.9.0, fuzzy | 85.4 [80.5, 87.5] | *numeric Y-M-D \| 24h \| zone* | 15.2 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53:00` | 0.03 |
| Gemma 3 1B, vLLM 0.16 | 84.8 [79.5, 86.9] | *broken ISO \| 24h \| zone* | 10.7 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00` | 72 |
| pandas 3.1.1 | 83.6 [78.1, 85.7] | *numeric Y-M-D \| 24h \| zone* | 6.0 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.22 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 83.6 [78.5, 87.0] | *numeric Y-M-D \| 12h* | 23.9 | `2024-09-09 9:08 pm` | `2024-09-09T21:08:00` | `2024-09-09T18:08:00` | 1,771 |
| dateutil 2.9.0 | 83.5 [77.9, 85.6] | *numeric Y-M-D \| 24h \| zone* | 11.3 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.03 |
| OLMo 2 1B, vLLM 0.16 | 79.8 [74.2, 84.0] | *numeric Y-M-D \| 24h \| zone* | 14.1 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53` | 63 |
| pandas 3.1.1, dayfirst | 76.7 [72.7, 79.2] | *numeric Y-M-D \| 24h \| zone* | 3.6 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.22 |
| PostgreSQL 18.6, MDY | 74.3 [65.2, 77.6] | *numeric year last \| 24h* | 6.5 | `15/11/2024 17:35:36` | `2024-11-15T17:35:36` | *no answer* | 0.10 |
| PostgreSQL 18.6, DMY | 74.0 [66.9, 77.6] | *numeric year last \| 12h* | 22.3 | `2/16/2024 6:39:58 PM` | `2024-02-16T18:39:58` | *no answer* | 0.10 |
| Date.parse, Node 24 | 70.6 [61.9, 74.0] | *broken ISO \| 24h* | 3.7 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.001 |
| SUTime 4.5.7, doc. time | 68.6 [60.1, 72.4] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00` | 2.9 |
| SUTime 4.5.7 | 68.3 [59.8, 72.2] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00` | 2.8 |
| DataPrep 0.4.4 | 64.2 [56.7, 68.6] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 19 |
| fuzzydate 0.7.0 | 50.5 [44.3, 57.8] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | -- |
| HeidelTime 2.2.1 | 48.3 [42.1, 55.6] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 2.1 |
| chrono-node 2.10.1 | 22.7 [18.2, 24.1] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | `2014-09-12T12:00:00` | 0.03 |
| Polars 2.1.0 | 21.2 [13.9, 23.9] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | *no answer* | 0.02 |
| Natty 0.13 | 20.9 [16.3, 22.3] | *name D-M-Y \| Latin \| no time* | 0.0 | `16 September 2022` | `2022-09-16` | `2022-09-16T09:00:00` | 0.43 |
| DuckDB 1.4.4, TRY_CAST | 8.4 [1.3, 10.5] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 0.26 |
| DuckDB 1.4.4, try_strptime | 3.9 [2.4, 5.4] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 2.2 |
| java.time 21, 25 patterns | 3.6 [2.2, 5.2] | *broken ISO \| 24h* | 0.0 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.08 |
| java.time 21, ISO | 0.3 [0.1, 0.4] | *broken ISO \| 24h* | 0.0 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.010 |

### Abstention by system

Abstention: accuracy (%, occurrence-weighted) and latency per value, with each system's worst family among those with at least 1% of the task and its most frequent failure there, as in the paper's parsing table. Of the task's records, 0.5% have a dated reference, which a system that answers nothing loses; the share of `NONE` references answered with a datetime (Section 1.2 of the paper) is counted over the other 99.5%.

| **System** | **Overall %** | **Worst family** | **%** | **Input** | **Expected output** | **Parsed output** | **ms** |
|---|---|---|---|---|---|---|---|
| SUTime 4.5.7 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.8 |
| HeidelTime 2.2.1 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.1 |
| java.time 21, ISO | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.010 |
| java.time 21, 25 patterns | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.08 |
| DuckDB 1.4.4, TRY_CAST | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | `0024-03-24T00:00:00` | 0.26 |
| DuckDB 1.4.4, try_strptime | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.2 |
| PostgreSQL 18.6, MDY | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.7 | `24 03 24` | `2024-03-24` | *no answer* | 0.10 |
| PostgreSQL 18.6, DMY | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.7 | `05 24 20` | `2020-05-24` | *no answer* | 0.10 |
| Polars 2.1.0 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.02 |
| Claude Haiku 5.5, API | 99.5 [99.4, 99.6] | *partial date \| no time* | 96.5 | `A+1867` | `NONE` | `1867-01-01T00:00:00+01:00` | 1,011 |
| dateparser 1.4.1, strict | 99.2 [97.8, 99.9] | *partial date \| no time* | 59.0 | `12/2020` | `NONE` | `2020-12-12T00:00:00` | 16 |
| Date.parse, Node 24 | 96.2 [93.2, 96.8] | *partial date \| Latin \| no time* | 8.0 | `May-2023` | `NONE` | `2023-05-01T00:00:00` | 0.001 |
| GPT-5.4 mini, API | 96.0 [81.0, 97.9] | *partial date \| no time* | 59.9 | `33` | `NONE` | `0033-01-01T00:00:00Z` | 1,027 |
| Qwen3 4B, thinking off, vLLM 0.16 | 92.1 [75.2, 95.8] | *partial date \| Latin \| no time* | 84.4 | `12 novembro` | `NONE` | `2023-11-12T00:00:00Z` | 221 |
| Llama 3.2 3B, vLLM 0.16 | 71.4 [54.1, 77.8] | *no date \| 12h* | 40.2 | `5:38 PM` | `NONE` | `2023-03-16T17:38:00` | 113 |
| GPT-5.4 nano, API | 68.5 [41.0, 78.2] | *no date \| 12h* | 38.8 | `5:38 PM` | `NONE` | `2026-10-30T17:38:00` | 1,058 |
| Falcon3 3B, vLLM 0.16 | 68.1 [28.1, 80.7] | *partial date \| Latin \| no time* | 10.6 | `May-2023` | `NONE` | `2023-05-01T00:00:00Z` | 145 |
| fuzzydate 0.7.0 | 34.4 [20.0, 76.5] | *no date \| 24h* | 4.9 | `23:34` | `NONE` | `2026-10-18T23:34:00+00:00` | -- |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 28.2 [14.2, 41.1] | *no date \| 12h* | 25.0 | `5:38 PM` | `NONE` | `2023-10-05T17:38` | 3,484 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 25.5 [10.9, 40.7] | *partial date \| Latin \| no time* | 9.3 | `May-2023` | `NONE` | `2023-05-01` | 1,771 |
| Gemma 3 4B, vLLM 0.16 | 21.8 [5.6, 35.9] | *no date \| 12h* | 8.5 | `5:38 PM` | `NONE` | `2023-10-27T17:38:00` | 222 |
| SmolLM2 1.7B, vLLM 0.16 | 19.7 [9.7, 38.3] | *no date \| 24h* | 2.5 | `23:34` | `NONE` | `2021-07-26T23:34:00` | 103 |
| DataPrep 0.4.4 | 8.6 [5.5, 35.3] | *no date \| 24h* | 3.0 | `23:34` | `NONE` | `2000-01-01T23:34:00` | 19 |
| SUTime 4.5.7, doc. time | 7.2 [4.8, 40.0] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-01-01T17:38:00` | 2.9 |
| pandas 3.1.1 | 6.9 [4.2, 36.9] | *no date \| 24h* | 3.4 | `23:34` | `NONE` | `2026-11-11T23:34:00` | 0.22 |
| pandas 3.1.1, dayfirst | 6.8 [4.1, 36.8] | *no date \| 24h* | 3.4 | `23:34` | `NONE` | `2026-11-11T23:34:00` | 0.22 |
| OLMo 2 1B, vLLM 0.16 | 5.9 [3.6, 11.0] | *no date \| 24h* | 0.2 | `23:34` | `NONE` | `2023-01-23T23:34` | 63 |
| Gemma 3 1B, vLLM 0.16 | 5.0 [1.6, 19.5] | *partial date \| Latin \| no time* | 0.0 | `May-2023` | `NONE` | `2023-05-20` | 72 |
| dateutil 2.9.0 | 4.6 [3.0, 10.9] | *no date \| 24h* | 0.4 | `23:34` | `NONE` | `2026-10-18T23:34:00` | 0.03 |
| chrono-node 2.10.1 | 4.1 [1.7, 36.9] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-10-18T17:38:00` | 0.03 |
| Phi-4 Mini, vLLM 0.16 | 3.4 [1.0, 20.0] | *no date \| 24h* | 2.3 | `23:34` | `NONE` | `2023-04-23T23:34:00+00:00` | 206 |
| Llama 3.2 1B, vLLM 0.16 | 3.3 [0.7, 14.8] | *no date \| 24h* | 1.4 | `23:34` | `NONE` | `2023-10-20T23:34` | 59 |
| dateparser 1.4.1 | 1.1 [0.6, 2.5] | *partial date \| Latin \| no time* | 0.0 | `May-2023` | `NONE` | `2023-05-18T00:00:00` | 8.2 |
| Natty 0.13 | 1.0 [0.5, 4.2] | *no date \| 24h* | 0.3 | `23:34` | `NONE` | `2026-10-18T23:34:00` | 0.43 |
| dateutil 2.9.0, fuzzy | 0.5 [0.3, 0.9] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-10-18T17:38:00` | 0.03 |

### The date-typed records by outcome of the filters

The date-typed records of WDC 2024-12 by outcome of the filters of the paper's filtering table. The other filters remove empty values, properties holding a time or a count, placeholders, datetimes with surrounding text, and values that are neither a date nor a time.

| **Outcome** | **Records** | **Share (%)** |
|---|---|---|
| Canonical ISO 8601 | 4,256,135,182 | 84.1 |
| Near-canonical ISO 8601 | 166,815,308 | 3.3 |
| Order-ambiguous numeric dates | 33,798,192 | 0.7 |
| Removed by the other filters | 381,953,809 | 7.6 |
| **In the *pool*** | 220,070,731 | 4.4 |
| Date-typed records | 5,058,773,222 | 100.0 |

<!-- paper-tables:end -->

## The column tier: a parser written per column

The column-level systems read k values of a column, produce a format or a parser once, and then read the column's
held-out strings. The pool records no page or host, so a column is drawn from the pool: m = 1, 2, 3 or 10 formats,
within one family or across families, up to 1,000 prompt strings and 100 held-out strings.

```
messy-datetimes columns                                                        # the paper's tier, seed 20261101
messy-datetimes generate --tier columns_seed20261101.jsonl.gz --system claude-haiku-5.5 --host API --out functions
messy-datetimes run --system induction:functions/claude-haiku-5.5 --tier columns_seed20261101.jsonl.gz --workers 12
messy-datetimes infer --system duckdb --tier columns_seed20261101.jsonl.gz     # also polars, pandas, pandas-utc,
                                                                               # lubridate, hi-dateinfer, dateparser-strict
messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers answers_duckdb_columns.jsonl --boot 2000
messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers <answers> --on prompt   # the fitted k values
```

`generate` sends the k values and the conventions, never a label; the reply's function runs in a sandbox (standard
library only, 2 s per call) and is repaired once on an exception. `infer` runs single-threaded. The image pins pandas
3.1.1 as for the per-value parsers; the paper's column runs of 2026-11-02 used pandas 3.1.0.

## Rebuilding the benchmark

From a newer WDC release, the three verbs run in turn (the reader on any OpenAI-compatible endpoint; the forms the
paper's reader already judged are not asked again):

```bash
messy-datetimes scan --release 2025-12 --out scan_2025/
messy-datetimes pool --scan scan_2025/ --out pool_2025/ --judgments 2024-12 --reader-url URL
messy-datetimes label --tier pool_2025/ --out label_2025/ --reader-url URL
```

The 2024-12 pool and bronze tier rebuild without the 1.7 TB scan, from the files of the release
[`wdc-2024-12-rebuild`](https://github.com/EdGaere/MessyDateTimes/releases/tag/wdc-2024-12-rebuild) (downloaded and
checked on first use): the scan's aggregates, the extraction's forms and strings, the reader's judgments of the forms,
and the recorded readings of the bronze labelling.

```bash
messy-datetimes pool --scan 2024-12 --out pool/        # the paper's families, clean ISO forms and bronze input
messy-datetimes label --tier pool/ --out label/ --first-readings 2024-12 --raw-readings 2024-12 \
    --second-readings 2024-12 --keep-labels-from silver --labels-by-input 2024-12   # the released bronze tier
```

`label` then writes the released bronze tier, every row and field; only strings of equal records come in another
order (a rebuild orders them by value, so two rebuilds agree; the release keeps the order of the paper's build). The
files hold only the 144,718 forms that reach the pool and their strings. The forms the filters discard
(surrounding text, several dates, placeholders, canonical ISO 8601, ...) are left out with their strings, which carry
text such as bylines; `pool/build/pool_full.parquet` therefore holds the 9,711,642 strings of the retained forms, not
the paper's 10,877,603.

## Latency

`timings/` (this directory) holds the per-value timings behind Figure 2 (parsers on one core, open models on one GPU, API round trips),
the timing harness and the hardware record (Section 4.4).

## Layout

| Path | What it is |
|---|---|
| `src/messy_datetimes/cli.py` | the command line; one module per verb in `verbs/` |
| `src/messy_datetimes/comparator.py` | the paper's comparator |
| `src/messy_datetimes/rules.py` | the rules over the readings and the exclusions |
| `src/messy_datetimes/registry/` | the parsers, models and prompts of the paper, as data |
| `src/messy_datetimes/runners/` | the back ends of `run`: Python, Node and JVM parsers, DataPrep, language models |
| `src/messy_datetimes/rebuild/` | the pipeline of `scan`, `pool` and `label` |
| `tests/` | unit tests (`pytest`); the `*_equivalence` tests check against the authors' data where it is at hand |
| `tools/` | the authors' scripts that built the support files and the paper's answers, and the checks against the paper |
| `timings/` | latency data, timing harness, hardware record |

## Licence

MIT for the software (LICENSE); the data's terms are in LICENSE-DATA.
