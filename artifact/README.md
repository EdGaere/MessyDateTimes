# MESSY DATETIMES: the container

`messy-datetimes <verb>`, the nineteen verbs of the paper's container table: inspect the systems and the comparator,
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
mkdir -p data out
docker run --rm -v "$PWD/data:/data" -v "$PWD/out:/work" ghcr.io/edgaere/messydatetimes score --tier silver --answers paper
docker run --rm -v "$PWD/data:/data" -v "$PWD/out:/work" ghcr.io/edgaere/messydatetimes run --system dateparser --tier gold
```

The files a verb reads are downloaded into `/data`, and the files it writes go to `/work`, the container's working
directory: without the second mount they are gone with the container (`--rm`). Make the two directories first; one that
Docker makes belongs to root. With `--user "$(id -u):$(id -g)"` the files written are yours. The image is linux/amd64.

To build it from a clone instead (every runtime is downloaded from upstream at build time):
`docker build -t messydatetimes artifact`.

API keys are read from `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` (environment, never arguments); the reader and the open
models run on any OpenAI-compatible endpoint (`--base-url`, `--reader-url`; vLLM serves them).

## The container: `messy-datetimes <verb>`

| Verb | Description | Arguments | Example |
|---|---|---|---|
| *Inspect* | | | |
| `parsers` | List the 27 parser configurations and their settings | `--show` | `parsers --show dateparser-strict` |
| `models` | List the 15 language models: one line per row of the paper's main results table (thinking setting, prompt, scores); `--show` gives every setting of one model | `--show` | `models --show phi-4-mini` |
| `prompts` | Print every prompt verbatim: those of the language models, of the parser generation (induction) and of the construction (the filter's questionnaire, the reader's labelling instructions) | `--show` | `prompts --show direct2`, `prompts --show questionnaire` |
| `compare` | Compare one answer with one reference (the regex comparator) | reference, answer | `compare 2024-10-30 "2024-10-30 00:00"` |
| *Reproduce* | | | |
| `run` | Run a system over a tier, timing each value | `--system --tier --prompt --base-url` | `run --system dateparser --tier silver` |
| `score` | Score answers on a tier or on the column tier, as the paper's section 'Scoring' | `--tier --answers --boot` | `score --tier silver --answers a.jsonl` |
| `sample` | Draw a stratified sample; the defaults redraw silver | `--by --per-stratum --seed` | `sample --by language --seed 7` |
| `cascade` | Compose a parser followed by a language model from their answers (section 'Cascades') | `--tier --answers --first --second --boot --bare-time-filter` | `cascade --tier silver --answers paper` |
| `batch` | Run and score in-prompt batching, k values per prompt (below: "Batching values in the prompt") | `--tier --answers --system --k --composition` | `batch --tier silver --answers paper` |
| `columns` | Draw the column tier: columns of m formats, prompt and held-out strings; the defaults write the paper's tier | `--m --scope --seed --columns --redraw` | `columns` |
| `generate` | Have a language model write a parser per column and k (induction) | `--tier --system --plan --host` | `generate --tier columns_seed20261101.jsonl.gz --system claude-haiku-5.5` |
| `transduce` | Have a language model answer a column's k values in one prompt (transduction) | `--tier --system --plan` | `transduce --tier columns_seed20261101.jsonl.gz --system qwen3-4b` |
| `infer` | Run a deterministic inferrer per column and k (format once, parse many) | `--system --tier --k --cell` | `infer --system duckdb --tier columns_seed20261101.jsonl.gz` |
| `coverage` | Recompute the coverage of public tabular files by the web pool from stored counts | `--rule --boot --out` | `coverage --rule A` |
| `contamination` | Score answers on the original and the rewritten contamination samples (section 'Contamination analysis'; below: "The contamination check") | `--answers paper --original --rewritten --system --all --json` | `contamination --answers paper` |
| `ambiguous` | What the parsers answer on the order-ambiguous dates the filter removes, scored apart (section 'Order-ambiguous dates') | `--pool --out --systems --records --seed --model --reasoning --base-url` | `ambiguous --pool pool/ --out ambiguous/` |
| *Rebuild* | | | |
| `scan` | Read the datetime values of a WDC release and keep the non-canonical ones (section 'Record filtering') | `--release --out` | `scan --release 2024-12` |
| `pool` | Apply the other filters of section 'Record filtering' and build the pool | `--scan --out` | `pool --scan scan/` |
| `label` | Label a tier: reader, second reader (the paper's frontier LLM), conventions (section 'Labelling and validation') | `--tier --reader-url --reader-model` | `label --tier bronze --reader-url URL` |

`messy-datetimes <verb> --help` gives every option and more examples.

## The paper's tables, one by one

`mdt` stands for `docker run --rm -v "$PWD/data:/data" -v "$PWD/out:/work" ghcr.io/edgaere/messydatetimes:1.0.19`.

| Paper | Command | What it gives |
|---|---|---|
| Examples and abstention examples (introduction) | `mdt run --system <configuration> --tier <a JSONL file of {"id", "input"}>` | each parser's answer to the strings of the two tables; `mdt compare` judges one |
| Record filtering | `mdt pool --scan 2024-12 --out pool/`, `mdt score --tier bronze --strings` | the pool's records, the merged duplicates and the distinct values. The rows of the discarded records need the scan of the 1.7 TB release (`mdt scan`) and the reader |
| Families | `mdt pool --scan 2024-12 --out pool/` and the bronze tier (`records`, `family`) | records, formats and patterns of every family |
| Label error estimate | bronze, field `hard_case`; gold, `label_before_hand_check` | the conventions' share of the records; the rows found by hand rest on the authors' checks (below, "Label error estimate") |
| Main results | `mdt score --tier silver --answers paper --main-table --boot 2000` | every row: the parsers on silver, each language model with its selected prompt on the strings outside the subsample, the paper's latencies. `mdt run --system <configuration> --tier silver` gives the parsers' answers afresh |
| Cascades | `mdt cascade --tier silver --answers paper --boot 2000` | every row, with the paper's composed latency and cost |
| Column-level systems | `mdt columns`, then `mdt score --tier columns_seed20261101.jsonl.gz --answers paper` (and `--on prompt` for the fit) | the rows of the language models and of dateparser strict, k = 1 to 1,000; `mdt infer --system pandas` (`pandas-utc`, `polars`, `duckdb`) then `score` for the inferrers. Times: `timings/columns/` |
| Contamination; order-ambiguous dates | `mdt contamination --answers paper`; `mdt ambiguous --pool pool/ --out ambiguous/` | the figures of the two sections |

Accuracies are the paper's to the printed digit; a latency is a property of the machine and is not re-measured.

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
replacement, each keeping its strings). `score` also prints one score over both tasks, each task at its share of the pool's records (parsing 84.1%, abstention 15.9%: `src/messy_datetimes/data/task_share.json`), and with `--classes` the parsing task's lost records by error class (the paper's section 'Scoring': a wrong answer takes the first class that applies).

**Reproducing the paper.** The paper's own answers are release files too:
`messy-datetimes score --tier silver --answers paper --boot 2000` scores every system of the paper on silver,
`--subsample --answers paper-subsample` the proprietary models' prompts on the second-stage subsample (marked †
in the language-model table), and `--tier gold --answers paper` the gold-tier scores of section 'Labelling and validation'.

**The bare-time pre-filter of section 'A rule-based parser followed by a language model'.** `messy-datetimes cascade --tier silver --answers paper --first
dateparser-strict --second anthropic-claude-5.5-haiku__direct1_full --bare-time-filter` composes each cascade also with
a pre-filter between the stages: a value the parser leaves unanswered is answered `NONE` without a model call when it
holds a time of day and no other digit (`rules.bare_time`, any script). On silver it catches 15.0% of the records, all
with a `NONE` label, and the parser then routes 9.1% instead of 24.1%; the cascade with Claude Haiku 5.5 keeps its
accuracy. The paper's "59% less latency" composes as section 'Cascades' states: the parser's mean (16.3 ms) plus the routed
share times the model's mean on routed strings (1,011 ms times the routed-string ratio, 1.20, of the timing check):
310 ms without the filter, 127 ms with it (`--first-ms`, `--second-ms` take the two means).

<!-- label-origin:begin (generated by the paper's make_label_tables.py; do not edit) -->
### Label circularity

Accuracy (%, occurrence-weighted, 95% bootstrap intervals) on the gold tier, whose references were checked by hand, and on the silver tier split by the origin of each reference. *Gemma*: Gemma's reading, not re-read (8,683 strings, 95.9% of the occurrences). *Opus, same*: re-read by Claude Opus 5.5, which gave Gemma's reading (1,579, 3.6%). *Opus, changed*: re-read by Claude Opus 5.5, which gave another reading (234, 0.4%). The 8 strings whose reference the hand check set are left out of the split. Each split weighs the families it covers by their occurrences, so the splits do not average to the silver score. Counts are of distinct strings: the 10,537 scored rows hold 10,504 strings, as 33 strings stand for two WDC forms that differ only in white space, each scored with its own occurrences. Claude Opus 5.5 re-read 1,814 strings; the hand check set the reference of 1 of them.

| System | Gold tier | Silver: Gemma | Silver: Opus, same | Silver: Opus, changed |
|---|---|---|---|---|
| *Parsing* | | | | |
| Claude Haiku 5.5 | 99.8 [97.4, 100.0] | 99.7 [99.1, 100.0] | 97.4 [97.2, 100.0] | 47.3 [33.2, 50.4] |
| GPT-5.4 mini | 98.7 [95.3, 99.4] | 99.3 [98.2, 99.6] | 86.2 [77.3, 96.0] | 89.4 [74.3, 93.6] |
| GPT-5.4 nano | 92.3 [83.7, 96.6] | 97.6 [96.1, 98.3] | 83.2 [75.1, 90.8] | 40.5 [28.6, 44.6] |
| Qwen3 4B | 98.8 [95.1, 99.3] | 98.8 [98.1, 99.4] | 88.6 [82.5, 96.5] | 43.7 [28.4, 47.2] |
| dateparser, strict → Claude | 98.8 [94.6, 99.7] | 99.3 [98.5, 99.7] | 96.2 [94.7, 97.7] | 70.3 [67.3, 84.8] |
| dateparser | 89.4 [83.1, 91.9] | 92.6 [90.9, 93.8] | 69.9 [59.2, 76.8] | 50.3 [47.8, 57.9] |
| *Abstention* | | | | |
| Claude Haiku 5.5 | 100.0 [100.0, 100.0] | 99.9 [99.8, 100.0] | 99.7 [99.6, 99.8] | 99.2 [94.4, 100.0] |
| GPT-5.4 mini | 100.0 [100.0, 100.0] | 100.0 [99.9, 100.0] | 95.4 [95.4, 95.8] | 68.4 [62.6, 69.3] |
| GPT-5.4 nano | 99.9 [99.8, 100.0] | 99.9 [99.7, 99.9] | 95.4 [95.3, 95.4] | 48.6 [43.8, 67.6] |
| Qwen3 4B | 95.4 [80.6, 97.8] | 92.0 [75.1, 95.9] | 96.1 [64.7, 97.3] | 0.4 [0.0, 3.4] |
| dateparser, strict → Claude | 99.9 [99.5, 100.0] | 99.5 [98.3, 99.9] | 99.8 [99.6, 99.9] | 99.0 [92.1, 100.0] |
| dateparser | 0.4 [0.2, 1.0] | 1.2 [0.6, 2.6] | 2.7 [0.3, 79.0] | 83.0 [66.2, 93.6] |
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
| Claude Haiku 5.5, API | 99.2 [97.1, 99.8] | *numeric Y-M-D \| 24h* | 90.4 | `2016-05-19T19:10:46Tz` | `2016-05-19T19:10:46+00:00` | `2016-05-19T19:10:46` | 1,930 |
| GPT-5.4 mini, API | 98.6 [96.9, 99.1] | *numeric Y-M-D \| 24h \| zone* | 78.6 | `2018-09-01MSK01:00:00` | `2018-09-01T01:00:00+03:00` | `NONE` | 999 |
| Qwen3 4B, thinking off, vLLM 0.16 | 98.6 [96.4, 99.1] | *numeric Y-M-D \| 24h \| zone* | 87.9 | `2020-06-19+0716:12:33+07:00` | `2020-06-19T16:12:33+07:00` | `2020-06-19T12:33:00+07:00` | 221 |
| Llama 3.2 3B, vLLM 0.16 | 97.7 [96.3, 98.3] | *numeric Y-M-D \| 24h \| zone* | 67.3 | `2023-01-22CET21:15` | `2023-01-22T21:15:00+01:00` | `2023-01-22T21:15:00+00:00` | 113 |
| Qwen3 4B, thinking on, vLLM 0.16 | 97.5 [95.3, 98.5] | *broken ISO \| 24h* | 57.7 | `2024-07-09 T14:48` | `2024-07-09T14:48:00` | `2024-07-09` | 7,754 |
| Qwen3 14B, thinking off, vLLM 0.16 | 97.4 [93.5, 98.5] | *broken ISO \| 24h* | 51.4 | `2019-02-11T16:2800+0000` | `2019-02-11T16:28:00+00:00` | `NONE` | 718 |
| GPT-5.4 nano, API | 96.4 [94.1, 97.5] | *broken ISO \| 24h* | 57.1 | `2020-03-07 T21:00` | `2020-03-07T21:00:00` | `NONE` | 1,020 |
| Phi-4 Mini, vLLM 0.16 | 94.5 [90.7, 98.1] | *numeric year last \| no time* | 78.2 | `11-11-2024` | `2024-11-11` | `NONE` | 190 |
| Gemma 3 4B, vLLM 0.16 | 94.2 [89.2, 95.8] | *numeric Y-M-D \| 12h* | 70.5 | `2030-03-01 12:00 AM` | `2030-03-01T00:00:00` | `2030-03-01T12:00:00` | 1,303 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 93.0 [88.7, 95.2] | *broken ISO \| 24h* | 49.5 | `2024-06-03T22:42:+0900` | `2024-06-03T22:42:00+09:00` | `2024-06-03T22:42` | 3,331 |
| Llama 3.2 1B, vLLM 0.16 | 92.8 [88.6, 93.8] | *numeric Y-M-D \| 24h \| zone* | 19.1 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53Z` | 59 |
| SmolLM2 1.7B, vLLM 0.16 | 91.0 [87.1, 93.2] | *numeric Y-M-D \| 24h \| zone* | 58.7 | `2024-03-18CET01:00` | `2024-03-18T01:00:00+01:00` | `2024-03-18T02:00+01:00` | 103 |
| dateparser 1.4.1, strict | 90.0 [86.0, 91.6] | *broken ISO \| 24h \| zone* | 11.7 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 16 |
| dateparser 1.4.1 | 89.9 [86.0, 91.5] | *broken ISO \| 24h \| zone* | 11.7 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 8.2 |
| Falcon3 3B, vLLM 0.16 | 87.6 [81.6, 92.0] | *numeric Y-M-D \| 24h \| zone* | 40.3 | `2021-07-23CEST10:10` | `2021-07-23T10:10:00+02:00` | `2021-07-23T10:10:00+10:00` | 1,314 |
| dateutil 2.9.0, fuzzy | 85.5 [80.7, 87.6] | *numeric Y-M-D \| 24h \| zone* | 15.2 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53:00` | 0.03 |
| chrono-node 2.10.1 | 84.0 [77.9, 86.0] | *broken ISO \| 24h* | 14.4 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | `2009-12-25T09:32:00` | 0.03 |
| dateutil 2.9.0 | 83.7 [78.0, 85.7] | *numeric Y-M-D \| 24h \| zone* | 11.3 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.03 |
| pandas 3.1.1 | 83.7 [78.1, 85.7] | *numeric Y-M-D \| 24h \| zone* | 5.9 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.22 |
| Gemma 3 1B, vLLM 0.16 | 83.4 [77.9, 85.3] | *broken ISO \| 24h \| zone* | 8.8 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00+00:00` | 68 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 82.5 [76.2, 85.0] | *numeric Y-M-D \| 24h \| zone* | 12.8 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T18:53:00` | 1,241 |
| Qwen3 0.6B, thinking off, vLLM 0.16 | 82.0 [75.7, 84.9] | *numeric Y-M-D \| 24h \| zone* | 15.2 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05T17:53:00+00:00` | 86 |
| pandas 3.1.1, dayfirst | 76.9 [73.0, 79.3] | *numeric Y-M-D \| 24h \| zone* | 3.6 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | *no answer* | 0.22 |
| Qwen3 1.7B, thinking off, vLLM 0.16 | 75.5 [66.3, 81.0] | *numeric Y-M-D \| 12h* | 36.4 | `2024-09-16 4:46 pm` | `2024-09-16T16:46:00` | `2024-09-16T14:46:00` | 709 |
| Natty 0.13 | 74.7 [64.6, 78.4] | *numeric year last \| 24h* | 1.3 | `15/11/2024 17:35:36` | `2024-11-15T17:35:36` | `2026-10-18T15:00:00` | 0.43 |
| PostgreSQL 18.6, MDY | 74.5 [65.3, 77.8] | *numeric year last \| 24h* | 6.5 | `15/11/2024 17:35:36` | `2024-11-15T17:35:36` | *no answer* | 0.10 |
| PostgreSQL 18.6, DMY | 74.1 [67.1, 77.7] | *numeric year last \| 12h* | 22.3 | `2/16/2024 6:39:58 PM` | `2024-02-16T18:39:58` | *no answer* | 0.10 |
| Date.parse, Node 24 | 70.8 [62.2, 74.1] | *broken ISO \| 24h* | 3.8 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.001 |
| SUTime 4.5.7, doc. time | 68.7 [60.3, 72.5] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00` | 2.9 |
| SUTime 4.5.7 | 68.5 [60.0, 72.3] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | `2023-03-07T15:27:00` | 2.8 |
| DataPrep 0.4.4 | 64.3 [56.9, 68.7] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 19 |
| OLMo 2 1B, vLLM 0.16 | 64.2 [55.6, 72.9] | *numeric Y-M-D \| 24h \| zone* | 9.4 | `2024-08-05CEST17:53` | `2024-08-05T17:53:00+02:00` | `2024-08-05 17:53` | 52 |
| fuzzydate 0.7.0 | 50.7 [44.5, 57.9] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 0.03 |
| HeidelTime 2.2.1 | 48.4 [42.2, 55.7] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 2.1 |
| Polars 2.1.0 | 21.2 [13.9, 23.9] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | *no answer* | 0.02 |
| MySQL 8.4.11, CAST | 10.2 [5.6, 11.4] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | *no answer* | 0.08 |
| MySQL 8.4.11, CAST, strict | 10.1 [5.4, 11.2] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | *no answer* | 0.09 |
| DuckDB 1.4.4, TRY_CAST | 8.4 [1.3, 10.5] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 0.26 |
| DuckDB 1.4.4, try_strptime | 3.9 [2.4, 5.4] | *broken ISO \| 24h \| zone* | 0.0 | `2023-03-07T15:27+3:00` | `2023-03-07T15:27:00+03:00` | *no answer* | 2.2 |
| java.time 21, 25 patterns | 3.6 [2.2, 5.2] | *broken ISO \| 24h* | 0.0 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.08 |
| SQLite 3.54.1, datetime() | 0.5 [0.2, 0.8] | *name M-D-Y \| Latin \| no time* | 0.0 | `September 12, 2014` | `2014-09-12` | *no answer* | 0.001 |
| java.time 21, ISO | 0.3 [0.1, 0.4] | *broken ISO \| 24h* | 0.0 | `2009-12-25 09:32:00Asia/Kolkata` | `2009-12-25T09:32:00+05:30` | *no answer* | 0.010 |

### Abstention by system

Abstention: accuracy (%, occurrence-weighted) and latency per value, with each system's worst family among those with at least 1% of the task and its most frequent failure there, as in the paper's parsing table. Of the task's records, 0.5% have a dated reference, which a system that answers nothing loses; the share of `NONE` references answered with a datetime (Section 5.2 of the paper) is counted over the other 99.5%.

| **System** | **Overall %** | **Worst family** | **%** | **Input** | **Expected output** | **Parsed output** | **ms** |
|---|---|---|---|---|---|---|---|
| Qwen3 4B, thinking on, vLLM 0.16 | 100.0 [99.9, 100.0] | *partial date \| no time* | 98.8 | `05 24 20` | `2020-05-24` | `NONE` | 7,754 |
| Claude Haiku 5.5, API | 99.9 [99.8, 100.0] | *partial date \| no time* | 98.6 | `2013-12-\\t13` | `NONE` | `2013-12-13` | 1,930 |
| SUTime 4.5.7 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.8 |
| HeidelTime 2.2.1 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.1 |
| java.time 21, ISO | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.010 |
| java.time 21, 25 patterns | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.08 |
| DuckDB 1.4.4, TRY_CAST | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | `0024-03-24T00:00:00` | 0.26 |
| DuckDB 1.4.4, try_strptime | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 2.2 |
| PostgreSQL 18.6, MDY | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.7 | `24 03 24` | `2024-03-24` | *no answer* | 0.10 |
| PostgreSQL 18.6, DMY | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.7 | `05 24 20` | `2020-05-24` | *no answer* | 0.10 |
| Polars 2.1.0 | 99.5 [98.9, 100.0] | *partial date \| no time* | 72.0 | `24 03 24` | `2024-03-24` | *no answer* | 0.02 |
| MySQL 8.4.11, CAST, strict | 99.5 [98.8, 100.0] | *partial date \| no time* | 71.8 | `24 03 24` | `2024-03-24` | *no answer* | 0.09 |
| GPT-5.4 mini, API | 99.5 [98.9, 100.0] | *partial date \| no time* | 71.9 | `05 24 20` | `2020-05-24` | `NONE` | 999 |
| MySQL 8.4.11, CAST | 99.4 [98.8, 99.9] | *partial date \| no time* | 71.8 | `24 03 24` | `2024-03-24` | *no answer* | 0.08 |
| GPT-5.4 nano, API | 99.4 [98.8, 99.9] | *partial date \| no time* | 69.8 | `A+1871` | `NONE` | `1871-01-01T00:00:00+01:00` | 1,020 |
| Qwen3 14B, thinking off, vLLM 0.16 | 99.4 [98.8, 99.9] | *partial date \| no time* | 71.2 | `24 03 24` | `2024-03-24` | `NONE` | 718 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 99.4 [98.8, 99.9] | *partial date \| no time* | 71.5 | `2013-12-\\t13` | `NONE` | `2013-12-13` | 3,331 |
| dateparser 1.4.1, strict | 99.2 [97.8, 99.9] | *partial date \| no time* | 59.0 | `12/2020` | `NONE` | `2020-12-12T00:00:00` | 16 |
| Qwen3 1.7B, thinking off, vLLM 0.16 | 98.8 [98.4, 99.2] | *partial date \| Latin \| no time* | 62.0 | `October 2023` | `NONE` | `2023-10-20` | 709 |
| Qwen3 0.6B, thinking off, vLLM 0.16 | 96.9 [95.7, 97.4] | *partial date \| Latin \| no time* | 27.1 | `March, 2017` | `NONE` | `2017-03-01` | 86 |
| Date.parse, Node 24 | 96.2 [93.1, 96.8] | *partial date \| Latin \| no time* | 7.9 | `May-2023` | `NONE` | `2023-05-01T00:00:00` | 0.001 |
| Falcon3 3B, vLLM 0.16 | 94.8 [89.0, 98.4] | *partial date \| no time* | 68.2 | `24 03 24` | `2024-03-24` | `NONE` | 1,314 |
| Gemma 3 4B, vLLM 0.16 | 92.7 [85.4, 96.3] | *partial date \| Latin \| no time* | 69.9 | `Feb-2023` | `NONE` | `2023-02-01T00:00:00Z` | 1,303 |
| Qwen3 4B, thinking off, vLLM 0.16 | 90.5 [67.9, 95.6] | *partial date \| Latin \| no time* | 83.9 | `Nov - 20` | `NONE` | `2023-11-20T00:00:00Z` | 221 |
| Phi-4 Mini, vLLM 0.16 | 87.0 [75.2, 97.8] | *partial date \| Latin \| no time* | 67.7 | `March, 2017` | `NONE` | `2017-03-01T00:00:00+00:00` | 190 |
| OLMo 2 1B, vLLM 0.16 | 84.8 [64.3, 96.6] | *partial date \| no time* | 71.8 | `+1873-04` | `NONE` | `1873-04-23T00:00:00` | 52 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 79.2 [69.2, 91.6] | *partial date \| Latin \| no time* | 22.6 | `March, 2017` | `NONE` | `2017-03-00` | 1,241 |
| Llama 3.2 3B, vLLM 0.16 | 74.9 [51.5, 81.1] | *no date \| 12h* | 49.6 | `1:31 PM` | `NONE` | `2023-03-09T13:31` | 113 |
| SQLite 3.54.1, datetime() | 51.1 [46.3, 94.9] | *no date \| 24h* | 9.3 | `23:34` | `NONE` | `2000-01-01T23:34:00` | 0.001 |
| fuzzydate 0.7.0 | 34.4 [20.0, 76.5] | *no date \| 24h* | 4.9 | `23:34` | `NONE` | `2026-10-18T23:34:00+00:00` | 0.03 |
| Gemma 3 1B, vLLM 0.16 | 29.3 [10.2, 44.0] | *partial date \| Latin \| no time* | 7.2 | `March, 2017` | `NONE` | `2017-03-20` | 68 |
| SmolLM2 1.7B, vLLM 0.16 | 18.0 [8.6, 48.4] | *no date \| 24h* | 3.7 | `23:34` | `NONE` | `2021-07-26T23:34:00` | 103 |
| DataPrep 0.4.4 | 8.6 [5.5, 35.3] | *no date \| 24h* | 3.0 | `23:34` | `NONE` | `2000-01-01T23:34:00` | 19 |
| SUTime 4.5.7, doc. time | 7.2 [4.8, 40.0] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-01-01T17:38:00` | 2.9 |
| pandas 3.1.1 | 6.9 [4.2, 36.9] | *no date \| 24h* | 3.4 | `23:34` | `NONE` | `2026-11-11T23:34:00` | 0.22 |
| pandas 3.1.1, dayfirst | 6.8 [4.1, 36.8] | *no date \| 24h* | 3.4 | `23:34` | `NONE` | `2026-11-11T23:34:00` | 0.22 |
| dateutil 2.9.0 | 4.6 [3.0, 10.9] | *no date \| 24h* | 0.4 | `23:34` | `NONE` | `2026-10-18T23:34:00` | 0.03 |
| chrono-node 2.10.1 | 4.1 [1.7, 36.9] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-10-18T17:38:00` | 0.03 |
| Llama 3.2 1B, vLLM 0.16 | 2.2 [0.6, 7.2] | *no date \| 24h* | 0.3 | `23:34` | `NONE` | `2023-10-20T23:34` | 59 |
| dateparser 1.4.1 | 1.1 [0.6, 2.5] | *partial date \| Latin \| no time* | 0.0 | `May-2023` | `NONE` | `2023-05-18T00:00:00` | 8.2 |
| Natty 0.13 | 1.0 [0.5, 4.2] | *no date \| 24h* | 0.3 | `23:34` | `NONE` | `2026-10-18T23:34:00` | 0.43 |
| dateutil 2.9.0, fuzzy | 0.5 [0.3, 0.9] | *no date \| 12h* | 0.0 | `5:38 PM` | `NONE` | `2026-10-18T17:38:00` | 0.03 |

### The date-typed records by outcome of the filters

The date-typed records of WDC 2024-12 by outcome of the filters of the paper's filtering table. The other filters remove empty values, properties that hold no date, placeholders, datetimes with surrounding text, and values that are neither a date nor a time.

| **Outcome** | **Records** | **Share (%)** |
|---|---|---|
| Canonical ISO 8601 | 4,256,135,182 | 84.1 |
| Near-canonical ISO 8601 | 166,815,308 | 3.3 |
| Order-ambiguous numeric dates | 33,798,192 | 0.7 |
| Removed by the other filters | 381,953,809 | 7.6 |
| **In the *pool*** | 220,070,731 | 4.4 |
| Date-typed records | 5,058,773,222 | 100.0 |

### Main results: each system's losses on the parsing task by error class

Both tasks together, and how each system loses occurrences on the parsing task. *Both*: the share of the pool's occurrences answered correctly (%), parsing and abstention families together, with its 95% bootstrap interval; *Pars.* and *Abst.*: the scores on the two tasks; *ms*: latency per value (mean; --: not timed). The remaining columns split the occurrences lost on the parsing task by the error classes of Section 4.3 of the paper, each as a share of the task's occurrences (%; a row sums to 100 minus *Pars.*). A language model's prompt is the one with the highest Both on the second-stage subsample, and its row is scored on the silver strings outside the subsample. Last row: Gemma 4 31B's own reading under the labelling instructions, scored on the 1,000 values of the gold tier only, since the silver references start from it; not timed.

|  |  |  |  |  | **Lost on the parsing task, by error class** |  |  |  |  |  |  |  |  |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **System** | **Both** | **Pars.** | **Abst.** | **ms** | No answer | Datetime for `NONE` | Day, month swapped | Wrong year | Other date | Time invented | Time lost or wrong | Zone lost | Zone wrong |
| Claude Haiku 5.5, API | 99.3 [97.6, 99.8] | 99.2 | 99.9 | 1,930 | 0 | 0.1 | 0 | 0 | 0 | 0 | 0.1 | 0.5 | 0.1 |
| GPT-5.4 mini, API | 98.7 [97.3, 99.2] | 98.6 | 99.5 | 999 | 1.0 | 0 | 0 | 0 | 0 | 0 | 0.2 | 0 | 0 |
| Qwen3 4B, thinking on, vLLM 0.16 | 97.9 [96.0, 98.8] | 97.5 | 100.0 | 7,754 | 0.4 | 0.1 | 0 | 0 | 0.1 | 0 | 0.4 | 1.3 | 0.1 |
| Qwen3 14B, thinking off, vLLM 0.16 | 97.7 [94.5, 98.7] | 97.4 | 99.4 | 718 | 0.9 | 0 | 0 | 0 | 0 | 0 | 0.1 | 1.4 | 0.1 |
| Qwen3 4B, thinking off, vLLM 0.16 | 97.3 [93.2, 98.2] | 98.6 | 90.5 | 221 | 0.3 | 0.1 | 0 | 0.1 | 0.1 | 0.2 | 0.3 | 0 | 0.3 |
| GPT-5.4 nano, API | 96.9 [94.9, 97.8] | 96.4 | 99.4 | 1,020 | 2.9 | 0.1 | 0 | 0 | 0 | 0.1 | 0.1 | 0.3 | 0 |
| Gemma 3 4B, vLLM 0.16 | 94.0 [89.7, 95.4] | 94.2 | 92.7 | 1,303 | 1.6 | 0.1 | 0 | 0 | 0 | 0.2 | 1.1 | 2.2 | 0.5 |
| Llama 3.2 3B, vLLM 0.16 | 94.0 [90.2, 95.1] | 97.7 | 74.9 | 113 | 0.1 | 0.1 | 0 | 0.5 | 0.1 | 0.4 | 0.6 | 0.2 | 0.4 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 94.0 [90.4, 95.9] | 93.0 | 99.4 | 3,331 | 2.5 | 0 | 0 | 0 | 1.2 | 0.2 | 0.8 | 1.9 | 0.4 |
| Phi-4 Mini, vLLM 0.16 | 93.3 [89.4, 97.5] | 94.5 | 87.0 | 190 | 3.7 | 0.1 | 0 | 0 | 0.2 | 0.2 | 0.7 | 0 | 0.5 |
| dateparser 1.4.1, strict | 91.4 [88.0, 92.7] | 90.0 | 99.2 | 16 | 9.6 | 0 | 0.1 | 0 | 0.3 | 0 | 0 | 0 | 0 |
| Falcon3 3B, vLLM 0.16 | 88.7 [83.7, 92.4] | 87.6 | 94.8 | 1,314 | 9.2 | 0.1 | 0 | 0 | 0.6 | 0.1 | 1.3 | 0.6 | 0.6 |
| Qwen3 0.6B, thinking off, vLLM 0.16 | 84.4 [79.0, 86.8] | 82.0 | 96.9 | 86 | 3.5 | 0 | 0.5 | 0.4 | 1.8 | 0.2 | 3.5 | 6.9 | 1.2 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 82.0 [76.5, 84.9] | 82.5 | 79.2 | 1,241 | 4.0 | 0 | 0.1 | 0.1 | 1.8 | 0.3 | 5.9 | 4.1 | 1.3 |
| SmolLM2 1.7B, vLLM 0.16 | 79.4 [76.0, 83.9] | 91.0 | 18.0 | 103 | 0.8 | 0.1 | 0 | 0.3 | 1.5 | 3.0 | 2.1 | 0.2 | 1.0 |
| Qwen3 1.7B, thinking off, vLLM 0.16 | 79.2 [71.4, 83.8] | 75.5 | 98.8 | 709 | 12.4 | 0 | 0 | 0 | 0.1 | 5.1 | 4.4 | 1.9 | 0.5 |
| PostgreSQL 18.6, MDY | 78.5 [70.7, 81.2] | 74.5 | 99.5 | 0.10 | 24.1 | 0.1 | 0 | 0.1 | 0.3 | 0 | 0.2 | 0 | 0.6 |
| Llama 3.2 1B, vLLM 0.16 | 78.4 [74.9, 79.5] | 92.8 | 2.2 | 59 | 0.7 | 0.1 | 0 | 1.2 | 0.7 | 0.9 | 0.7 | 0.5 | 2.5 |
| PostgreSQL 18.6, DMY | 78.1 [72.3, 81.2] | 74.1 | 99.5 | 0.10 | 24.5 | 0.1 | 0 | 0.1 | 0.3 | 0 | 0.2 | 0 | 0.6 |
| dateparser 1.4.1 | 75.8 [72.5, 77.2] | 89.9 | 1.1 | 8.2 | 9.6 | 0 | 0.1 | 0 | 0.3 | 0 | 0 | 0 | 0 |
| Date.parse, Node 24 | 74.8 [67.5, 77.6] | 70.8 | 96.2 | 0.001 | 28.9 | 0.1 | 0 | 0.1 | 0 | 0.1 | 0 | 0 | 0 |
| Gemma 3 1B, vLLM 0.16 | 74.8 [69.4, 77.1] | 83.4 | 29.3 | 68 | 0.3 | 0.1 | 0.7 | 0.3 | 2.1 | 0.2 | 2.9 | 8.0 | 2.1 |
| SUTime 4.5.7 | 73.4 [66.3, 76.6] | 68.5 | 99.5 | 2.8 | 25.5 | 0 | 0 | 0 | 0 | 0.1 | 1.4 | 4.5 | 0 |
| dateutil 2.9.0, fuzzy | 72.0 [68.0, 73.7] | 85.5 | 0.5 | 0.03 | 5.1 | 0.1 | 0 | 0.9 | 3.9 | 0.2 | 1.5 | 2.3 | 0.5 |
| pandas 3.1.1 | 71.5 [66.9, 75.3] | 83.7 | 6.9 | 0.22 | 14.5 | 0.1 | 0 | 0.2 | 0 | 0 | 1.3 | 0 | 0.2 |
| chrono-node 2.10.1 | 71.3 [66.3, 75.4] | 84.0 | 4.1 | 0.03 | 9.7 | 0 | 0 | 0.1 | 3.9 | 0 | 1.5 | 0 | 0.7 |
| dateutil 2.9.0 | 71.1 [66.4, 73.1] | 83.7 | 4.6 | 0.03 | 13.5 | 0.1 | 0 | 0.2 | 0 | 0 | 1.3 | 0.9 | 0.3 |
| OLMo 2 1B, vLLM 0.16 | 67.5 [59.3, 75.2] | 64.2 | 84.8 | 52 | 22.4 | 0.1 | 0 | 0 | 1.2 | 0.3 | 5.0 | 6.1 | 0.6 |
| pandas 3.1.1, dayfirst | 65.7 [62.6, 69.9] | 76.9 | 6.8 | 0.22 | 14.6 | 0.1 | 7.3 | 0.2 | 0 | 0 | 0.9 | 0 | 0.1 |
| Natty 0.13 | 62.9 [54.5, 66.2] | 74.7 | 1.0 | 0.43 | 6.7 | 0.3 | 0 | 0.4 | 15.6 | 0 | 1.6 | 0 | 0.7 |
| SUTime 4.5.7, doc. time | 58.9 [52.0, 63.5] | 68.7 | 7.2 | 2.9 | 23.5 | 0 | 0 | 0 | 1.7 | 0.1 | 1.4 | 4.5 | 0 |
| HeidelTime 2.2.1 | 56.6 [51.3, 62.7] | 48.4 | 99.5 | 2.1 | 46.1 | 0 | 0 | 0.3 | 0 | 0.1 | 4.3 | 0.8 | 0 |
| DataPrep 0.4.4 | 55.5 [49.4, 60.1] | 64.3 | 8.6 | 19 | 30.3 | 0 | 0 | 0 | 0 | 0 | 4.2 | 1.1 | 0 |
| fuzzydate 0.7.0 | 48.1 [42.6, 56.4] | 50.7 | 34.4 | 0.03 | 49.3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Polars 2.1.0 | 33.6 [27.5, 35.9] | 21.2 | 99.5 | 0.02 | 78.8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| MySQL 8.4.11, CAST | 24.4 [20.5, 25.4] | 10.2 | 99.4 | 0.08 | 81.2 | 0 | 0 | 0.1 | 1.6 | 0.2 | 5.0 | 1.7 | 0 |
| MySQL 8.4.11, CAST, strict | 24.3 [20.4, 25.3] | 10.1 | 99.5 | 0.09 | 88.2 | 0 | 0 | 0 | 1.6 | 0.2 | 0 | 0 | 0 |
| DuckDB 1.4.4, TRY_CAST | 22.9 [16.9, 24.7] | 8.4 | 99.5 | 0.26 | 91.4 | 0 | 0 | 0 | 0 | 0 | 0 | 0.2 | 0 |
| DuckDB 1.4.4, try_strptime | 19.1 [17.9, 20.4] | 3.9 | 99.5 | 2.2 | 96.1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| java.time 21, 25 patterns | 18.9 [17.6, 20.2] | 3.6 | 99.5 | 0.08 | 96.4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| java.time 21, ISO | 16.0 [15.8, 16.2] | 0.3 | 99.5 | 0.010 | 99.7 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| SQLite 3.54.1, datetime() | 8.5 [7.6, 15.4] | 0.5 | 51.1 | 0.001 | 99.5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Gemma 4 31B, gold tier only | 99.8 | 99.7 | 99.9 | -- | -- | -- | -- | -- | -- | -- | -- | -- | -- |

### Silent fabrication: bare times and partial dates, twelve systems

Abstention split into bare times and partial dates: accuracy (%, occurrence-weighted), with each class's share of the task's occurrences. *No answer*: the score of a system answering no value, as some values of the partial-date families hold a complete date. Systems and prompts as in the paper's main results table.

| **System** | **Bare times** | **Partial dates** |
|---|---|---|
| *Share of the task* | 94.7 | 5.3 |
| Claude Haiku 5.5, API | 100.0 | 98.9 |
| GPT-5.4 mini, API | 100.0 | 90.1 |
| Qwen3 4B, thinking off, vLLM 0.16 | 91.5 | 72.3 |
| Phi-4 Mini, vLLM 0.16 | 88.0 | 68.8 |
| dateparser 1.4.1, strict | 99.9 | 85.9 |
| PostgreSQL 18.6, MDY | 100.0 | 89.7 |
| dateparser 1.4.1 | 0.8 | 8.0 |
| Date.parse, Node 24 | 99.8 | 30.2 |
| pandas 3.1.1 | 5.0 | 40.5 |
| dateutil 2.9.0 | 3.0 | 32.5 |
| Polars 2.1.0 | 100.0 | 90.3 |
| DuckDB 1.4.4, TRY_CAST | 100.0 | 90.3 |
| *No answer* | 100.0 | 90.3 |

### Accuracy by family and system, every system (dispersion and failure analysis)

Accuracy by family and system (%, occurrence-weighted within the family; the darker the cell, the lower the accuracy): the 12 parsing and 4 abstention families with at least 1% of their task, each with its share of the task's occurrences (%). Systems and prompts and their order as in the paper's main results table.

|  | **Parsing** |  |  |  |  |  |  |  |  |  |  |  | **Abstention** |  |  |  |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **System** | name M-D-Y \| Latin \| no time | numeric year last \| no time | name M-D-Y \| Latin \| weekday \| no time | name D-M-Y \| Latin \| no time | numeric year last \| 12h | broken ISO \| 24h \| zone | numeric Y-M-D \| no time | numeric Y-M-D \| 24h | numeric year last \| 24h | numeric Y-M-D \| 24h \| zone | broken ISO \| 24h | numeric Y-M-D \| 12h | no date \| 24h | no date \| 12h | partial date \| Latin \| no time | partial date \| no time |
| *Share of the task* | 25.5 | 14.6 | 13.1 | 8.0 | 6.3 | 6.2 | 5.5 | 5.2 | 1.8 | 1.5 | 1.4 | 1.0 | 52.4 | 41.5 | 2.5 | 1.8 |
| Claude Haiku 5.5, API | 100 | 100 | 100 | 99 | 100 | 100 | 100 | 90 | 100 | 97 | 93 | 100 | 100 | 100 | 100 | 99 |
| GPT-5.4 mini, API | 100 | 100 | 100 | 99 | 99 | 98 | 100 | 98 | 100 | 79 | 94 | 99 | 100 | 100 | 100 | 72 |
| Qwen3 4B, thinking on, vLLM 0.16 | 100 | 100 | 100 | 99 | 98 | 93 | 100 | 89 | 100 | 88 | 58 | 98 | 100 | 100 | 100 | 99 |
| Qwen3 14B, thinking off, vLLM 0.16 | 100 | 100 | 100 | 99 | 99 | 100 | 100 | 83 | 100 | 88 | 51 | 99 | 100 | 100 | 100 | 71 |
| Qwen3 4B, thinking off, vLLM 0.16 | 100 | 100 | 100 | 99 | 98 | 98 | 100 | 97 | 100 | 88 | 95 | 98 | 91 | 94 | 84 | 93 |
| GPT-5.4 nano, API | 98 | 100 | 100 | 96 | 99 | 96 | 100 | 91 | 94 | 79 | 57 | 97 | 100 | 100 | 100 | 70 |
| Gemma 3 4B, vLLM 0.16 | 99 | 100 | 100 | 95 | 94 | 90 | 96 | 82 | 100 | 72 | 80 | 70 | 100 | 87 | 70 | 81 |
| Llama 3.2 3B, vLLM 0.16 | 100 | 100 | 99 | 99 | 98 | 93 | 100 | 99 | 95 | 67 | 96 | 98 | 97 | 50 | 69 | 70 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 99 | 100 | 100 | 99 | 67 | 74 | 100 | 83 | 99 | 63 | 49 | 98 | 100 | 100 | 100 | 71 |
| Phi-4 Mini, vLLM 0.16 | 100 | 78 | 100 | 99 | 99 | 90 | 99 | 99 | 100 | 79 | 86 | 98 | 100 | 73 | 68 | 91 |
| dateparser 1.4.1, strict | 100 | 100 | 100 | 96 | 98 | 12 | 100 | 81 | 94 | 40 | 12 | 97 | 100 | 100 | 100 | 59 |
| Falcon3 3B, vLLM 0.16 | 97 | 76 | 98 | 80 | 83 | 97 | 84 | 90 | 99 | 40 | 50 | 78 | 100 | 90 | 100 | 68 |
| Qwen3 0.6B, thinking off, vLLM 0.16 | 97 | 99 | 99 | 88 | 70 | 37 | 58 | 78 | 97 | 15 | 23 | 46 | 100 | 100 | 27 | 72 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 94 | 97 | 86 | 87 | 95 | 16 | 96 | 82 | 99 | 13 | 26 | 49 | 100 | 59 | 23 | 66 |
| SmolLM2 1.7B, vLLM 0.16 | 99 | 99 | 78 | 96 | 94 | 82 | 96 | 99 | 99 | 59 | 73 | 80 | 4 | 35 | 38 | 39 |
| Qwen3 1.7B, thinking off, vLLM 0.16 | 83 | 72 | 72 | 81 | 49 | 82 | 74 | 82 | 99 | 70 | 56 | 36 | 100 | 100 | 62 | 90 |
| PostgreSQL 18.6, MDY | 93 | 56 | 96 | 39 | 86 | 85 | 96 | 80 | 6 | 39 | 43 | 96 | 100 | 100 | 100 | 73 |
| Llama 3.2 1B, vLLM 0.16 | 99 | 99 | 95 | 96 | 98 | 82 | 96 | 97 | 94 | 19 | 88 | 67 | 0 | 3 | 20 | 8 |
| PostgreSQL 18.6, DMY | 93 | 69 | 96 | 39 | 22 | 85 | 96 | 80 | 86 | 39 | 43 | 96 | 100 | 100 | 100 | 73 |
| dateparser 1.4.1 | 100 | 100 | 100 | 96 | 98 | 12 | 100 | 81 | 94 | 40 | 12 | 97 | 0 | 2 | 0 | 11 |
| Date.parse, Node 24 | 96 | 56 | 98 | 55 | 86 | 5 | 100 | 79 | 6 | 9 | 4 | 92 | 100 | 100 | 8 | 40 |
| Gemma 3 1B, vLLM 0.16 | 98 | 99 | 100 | 81 | 79 | 9 | 96 | 82 | 98 | 11 | 22 | 67 | 48 | 10 | 7 | 7 |
| SUTime 4.5.7 | 94 | 72 | 97 | 44 | 88 | 0 | 72 | 78 | 31 | 1 | 9 | 96 | 100 | 100 | 100 | 72 |
| dateutil 2.9.0, fuzzy | 94 | 100 | 97 | 47 | 98 | 91 | 100 | 81 | 99 | 15 | 27 | 98 | 0 | 0 | 0 | 16 |
| pandas 3.1.1 | 94 | 100 | 96 | 45 | 98 | 91 | 96 | 81 | 86 | 6 | 24 | 96 | 3 | 7 | 18 | 53 |
| chrono-node 2.10.1 | 94 | 98 | 97 | 44 | 93 | 90 | 99 | 79 | 77 | 18 | 14 | 97 | 4 | 0 | 18 | 55 |
| dateutil 2.9.0 | 94 | 100 | 96 | 45 | 98 | 88 | 96 | 81 | 86 | 11 | 24 | 96 | 0 | 6 | 18 | 31 |
| OLMo 2 1B, vLLM 0.16 | 67 | 47 | 95 | 62 | 49 | 31 | 100 | 82 | 77 | 9 | 21 | 47 | 96 | 73 | 80 | 72 |
| pandas 3.1.1, dayfirst | 94 | 100 | 96 | 45 | 98 | 50 | 72 | 28 | 86 | 4 | 17 | 86 | 3 | 7 | 18 | 49 |
| Natty 0.13 | 94 | 56 | 97 | 45 | 87 | 89 | 76 | 80 | 1 | 42 | 15 | 97 | 0 | 1 | 4 | 18 |
| SUTime 4.5.7, doc. time | 94 | 72 | 97 | 44 | 87 | 0 | 72 | 78 | 31 | 1 | 9 | 96 | 4 | 0 | 92 | 72 |
| HeidelTime 2.2.1 | 93 | 44 | 97 | 44 | 10 | 0 | 0 | 0 | 2 | 0 | 0 | 59 | 100 | 100 | 100 | 72 |
| DataPrep 0.4.4 | 90 | 100 | 58 | 38 | 43 | 0 | 96 | 80 | 79 | 1 | 2 | 28 | 3 | 11 | 25 | 29 |
| fuzzydate 0.7.0 | 94 | 44 | 96 | 44 | 2 | 0 | 0 | 0 | 31 | 0 | 6 | 90 | 5 | 67 | 43 | 71 |
| Polars 2.1.0 | 0 | 68 | 0 | 1 | 0 | 2 | 95 | 79 | 77 | 2 | 7 | 0 | 100 | 100 | 100 | 72 |
| MySQL 8.4.11, CAST | 0 | 0 | 0 | 1 | 0 | 2 | 96 | 80 | 0 | 3 | 15 | 3 | 100 | 100 | 100 | 72 |
| MySQL 8.4.11, CAST, strict | 0 | 0 | 0 | 1 | 0 | 2 | 96 | 80 | 0 | 1 | 14 | 0 | 100 | 100 | 100 | 72 |
| DuckDB 1.4.4, TRY_CAST | 0 | 0 | 0 | 1 | 0 | 0 | 73 | 78 | 0 | 0 | 5 | 0 | 100 | 100 | 100 | 72 |
| DuckDB 1.4.4, try_strptime | 2 | 0 | 0 | 37 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 100 | 100 | 100 | 72 |
| java.time 21, 25 patterns | 2 | 0 | 0 | 35 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100 | 100 | 100 | 72 |
| java.time 21, ISO | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 100 | 100 | 100 | 72 |
| SQLite 3.54.1, datetime() | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 0 | 1 | 6 | 0 | 9 | 100 | 100 | 52 |

### A rule-based parser followed by a language model: every cascade, fuzzy dateutil included

Cascades, a rule-based parser followed by a language model, composed per string on the whole silver tier. *Pars.*, *Abst.*, *Both*: accuracy (%, occurrence-weighted; \pm: half the width of the 95% interval). *Routed*: share of occurrences sent to the model, the parser's correct abstentions plus its false rejections. *Resid.*: *Silent* of the parser (the paper's main results table). *Oracle*: Both when every wrong parser answer is routed. *ms*, *$/M*: composed latency and cost (Sections systems_cascade and 4.4 of the paper); Qwen3 4B with one request in flight. *conv.*: the conventions prompt. The models alone are scored on the whole tier with the prompts named, so their rows differ from the paper's main results table. Bold: the best value of each accuracy column.

| **Configuration** | **Pars.** | **Abst.** | **Both** | **Routed** | **Resid.** | **Oracle** | **ms** | **$/M** |
|---|---|---|---|---|---|---|---|---|
| dateparser, strict | 90.0 | 99.2 | 91.4_{\pm 2.4} |  |  |  | 16 |  |
| dateparser | 89.9 | 1.1 | 75.8_{\pm 2.4} |  |  |  | 8.2 |  |
| dateutil, fuzzy | 85.5 | 0.5 | 72.0_{\pm 2.9} |  |  |  | 0.03 |  |
| Claude Haiku 5.5 | **99.4** | 99.5 | \mathbf{99.4}_{\pm 0.7} |  |  |  | 1011 | 58 |
| Claude Haiku 5.5, conventions prompt | 99.1 | **99.9** | 99.3_{\pm 0.8} |  |  |  | 921 | 71 |
| Qwen3 4B, thinking off | 98.7 | 92.1 | 97.6_{\pm 2.0} |  |  |  | 221 | 61 |
| Qwen3 4B, thinking off, conventions prompt | 89.6 | 99.1 | 91.1_{\pm 3.7} |  |  |  | 208 | 57 |
| dateparser, strict -> Claude | 99.0 | 99.2 | 99.1_{\pm 0.8} | 24.1 | 0.4 | **99.6** | 310 | 14 |
| dateparser, strict -> Claude, conv. | 98.8 | 99.6 | 98.9_{\pm 0.8} | 24.1 | 0.4 | 99.4 | 280 | 17 |
| dateparser, strict -> Qwen3 4B | 98.8 | 91.8 | 97.7_{\pm 2.1} | 24.1 | 0.4 | 99.5 | 65 | 13 |
| dateparser, strict -> Qwen3 4B, conv. | 97.4 | 98.8 | 97.7_{\pm 2.1} | 24.1 | 0.4 | 98.1 | 55 | 11 |
| dateparser -> Claude | 99.0 | 1.4 | 83.5_{\pm 0.8} | 8.5 | 16.0 | 99.5 | 99 | 4.94 |
| dateparser -> Claude, conv. | 98.8 | 1.6 | 83.3_{\pm 0.9} | 8.5 | 16.0 | 99.4 | 110 | 6.09 |
| dateparser -> Qwen3 4B | 98.8 | 0.9 | 83.2_{\pm 1.1} | 8.5 | 16.0 | 98.4 | 28 | 5.54 |
| dateparser -> Qwen3 4B, conv. | 97.4 | 1.0 | 82.1_{\pm 2.1} | 8.5 | 16.0 | 98.0 | 27 | 5.17 |
| dateutil, fuzzy -> Claude | 90.5 | 0.8 | 76.2_{\pm 2.6} | 4.6 | 23.7 | 99.5 | 51 | 2.67 |
| dateutil, fuzzy -> Claude, conv. | 90.5 | 1.0 | 76.3_{\pm 2.6} | 4.6 | 23.7 | 99.4 | 47 | 3.29 |
| dateutil, fuzzy -> Qwen3 4B | 90.2 | 0.7 | 76.0_{\pm 2.6} | 4.6 | 23.7 | 98.1 | 11 | 2.89 |
| dateutil, fuzzy -> Qwen3 4B, conv. | 90.3 | 0.3 | 76.0_{\pm 2.6} | 4.6 | 23.7 | 97.6 | 9.6 | 2.64 |

### Batching values in the prompt: the table the paper held until 18 November 2026 (the section's text is under "Text moved out of the paper")

Batching k values in one prompt, on the silver tier: accuracy (%, occurrence-weighted; \pm: half the width of the 95% interval), latency per value (ms) and cost per million values ($/M). The values of a prompt (the batched prompt, so k=1 differs from the paper's main results table) are drawn at random from the tier, or all from one family.

| k | **Parsing** | **Abstention** | **Both tasks** | **ms** | **$/M** |
|---|---|---|---|---|---|
| *Claude Haiku 5.5, values drawn at random* |  |  |  |  |  |
| 1 | 98.4_{\pm 2.4} | 99.9_{\pm 0.1} | 98.6_{\pm 2.0} | 1195 | 82 |
| 10 | 99.4_{\pm 0.6} | 99.9_{\pm 0.1} | 99.5_{\pm 0.5} | 388 | 49 |
| 100 | 99.2_{\pm 0.9} | 99.8_{\pm 0.1} | 99.3_{\pm 0.8} | 181 | 31 |
| 1,000 | 98.6_{\pm 1.8} | 99.8_{\pm 0.1} | 98.8_{\pm 1.5} | 153 | 27 |
| \multicolumn{6}{@{}l}{*Qwen3 4B, thinking off, values drawn at random*} |  |  |  |  |  |
| 1 | 97.1_{\pm 2.5} | 94.8_{\pm 2.2} | 96.7_{\pm 2.1} | 256 | 70 |
| 10 | 84.1_{\pm 7.6} | 94.6_{\pm 3.8} | 85.7_{\pm 6.4} | 210 | 58 |
| 100 | 83.1_{\pm 4.1} | 82.2_{\pm 9.3} | 83.0_{\pm 3.8} | 250 | 69 |
| 1,000 | 58.1_{\pm 6.1} | 17.2_{\pm 8.4} | 51.6_{\pm 5.5} | 290 | 80 |
| \multicolumn{6}{@{}l}{*Claude Haiku 5.5, one family per prompt*} |  |  |  |  |  |
| 10 | 99.3_{\pm 0.9} | 99.8_{\pm 0.1} | 99.4_{\pm 0.8} | 307 | 40 |
| 100 | 99.1_{\pm 0.7} | 99.9_{\pm 0.1} | 99.2_{\pm 0.6} | 143 | 25 |
| 1,000 | 99.1_{\pm 0.7} | 99.9_{\pm 0.1} | 99.2_{\pm 0.6} | 126 | 24 |
| \multicolumn{6}{@{}l}{*Qwen3 4B, thinking off, one family per prompt*} |  |  |  |  |  |
| 10 | 91.6_{\pm 4.3} | 93.5_{\pm 3.9} | 91.9_{\pm 3.7} | 218 | 60 |
| 100 | 91.2_{\pm 4.5} | 96.2_{\pm 0.6} | 92.0_{\pm 3.8} | 253 | 69 |
| 1,000 | 67.3_{\pm 5.4} | 95.6_{\pm 0.7} | 71.8_{\pm 4.5} | 301 | 83 |

### Batching values in the prompt: the failures only batching has (missing, duplicated, misaligned)

Batching k values in one prompt, on the silver tier. *Pars.*, *Abst.*, *Both*: accuracy (%, occurrence-weighted) with 95% intervals. *Miss.*, *Dupl.*, *Misal.*: the failures only batching has (% of occurrences): a value with no answer line, or with a line holding neither a datetime nor `NONE` (missing); a wrong answer equal to the answer of the line before (duplicated); a wrong answer that is the answer the model gives alone to a value at most five lines away (misaligned).

| **System** | k | **Pars.** | **Abst.** | **Both** | **Miss.** | **Dupl.** | **Misal.** | **ms/value** | **$/M** |
|---|---|---|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | 1 | 98.4 [94.8, 99.6] | 99.9 [99.8, 100.0] | 98.6 [95.6, 99.6] | 0.00 | -- | -- | 1195 | 82 |
|  | 10 | 99.4 [98.5, 99.7] | 99.9 [99.8, 100.0] | 99.5 [98.7, 99.7] | 0.00 | 0 | 0 | 388 | 49 |
|  | 100 | 99.2 [97.9, 99.7] | 99.8 [99.7, 99.9] | 99.3 [98.2, 99.7] | 0.00 | 0 | 0 | 181 | 31 |
|  | 1,000 | 98.6 [96.0, 99.5] | 99.8 [99.8, 99.9] | 98.8 [96.6, 99.6] | 0.00 | 0 | 0 | 153 | 27 |
| Qwen3 4B, thinking off | 1 | 97.1 [93.2, 98.2] | 94.8 [92.1, 96.5] | 96.7 [93.4, 97.7] | 0.00 | -- | -- | 256 | 70 |
|  | 10 | 84.1 [72.2, 87.4] | 94.6 [89.7, 97.4] | 85.7 [75.8, 88.6] | 0.02 | 0 | 0.11 | 210 | 58 |
|  | 100 | 83.1 [77.6, 85.8] | 82.2 [72.3, 90.9] | 83.0 [78.1, 85.6] | 0.01 | 0.00 | 0.22 | 250 | 69 |
|  | 1,000 | 58.1 [49.8, 62.1] | 17.2 [3.2, 20.0] | 51.6 [44.0, 54.9] | 28.9 | 1.55 | 0.02 | 290 | 80 |
| Claude Haiku 5.5, one family per prompt | 10 | 99.3 [98.0, 99.7] | 99.8 [99.8, 99.9] | 99.4 [98.3, 99.8] | 0.00 | 0 | 0 | 307 | 40 |
|  | 100 | 99.1 [98.3, 99.7] | 99.9 [99.8, 100.0] | 99.2 [98.5, 99.7] | 0.00 | 0 | 0 | 143 | 25 |
|  | 1,000 | 99.1 [98.2, 99.7] | 99.9 [99.8, 100.0] | 99.2 [98.5, 99.7] | 0 | 0 | 0 | 126 | 24 |
| Qwen3 4B, thinking off, one family per prompt | 10 | 91.6 [85.9, 94.5] | 93.5 [89.4, 97.2] | 91.9 [87.1, 94.4] | 0.00 | 0.00 | 0.00 | 218 | 60 |
|  | 100 | 91.2 [85.2, 94.2] | 96.2 [95.6, 96.9] | 92.0 [87.0, 94.5] | 0.07 | 0.00 | 1.13 | 253 | 69 |
|  | 1,000 | 67.3 [63.2, 73.9] | 95.6 [94.8, 96.3] | 71.8 [68.3, 77.3] | 8.15 | 0.90 | 0.26 | 301 | 83 |

### Batching values in the prompt: the models scored from the answers of 24 October 2026

Batching k values in one prompt, on the silver tier: the three models scored from their answers of 24 October 2026 (not re-timed). *Pars.*, *Abst.*, *Both*: accuracy (%, occurrence-weighted) with 95% intervals. *Miss.*, *Dupl.*, *Misal.*: the failures only batching has (% of occurrences): a value with no answer line, or with a line holding neither a datetime nor `NONE` (missing); a wrong answer equal to the answer of the line before (duplicated); a wrong answer that is the answer the model gives alone to a value at most five lines away (misaligned).

| **System** | k | **Pars.** | **Abst.** | **Both** | **Miss.** | **Dupl.** | **Misal.** | **ms/value** | **$/M** |
|---|---|---|---|---|---|---|---|---|---|
| GPT-5.4 mini | 1 | 98.6 [96.8, 99.1] | 99.4 [98.8, 99.9] | 98.7 [97.3, 99.2] | 0.01 | -- | -- | -- | -- |
|  | 10 | 98.3 [96.6, 98.9] | 97.9 [95.6, 99.3] | 98.2 [96.7, 98.8] | 0.09 | 0 | 0 | -- | -- |
|  | 100 | 98.3 [95.6, 99.2] | 76.1 [70.4, 92.4] | 94.8 [92.2, 97.6] | 2.80 | 0.00 | 0 | -- | -- |
|  | 1,000 | 81.7 [78.5, 86.0] | 61.0 [29.5, 69.5] | 78.4 [72.1, 82.2] | 17.1 | 0.00 | 0 | -- | -- |
| GPT-5.4 nano | 1 | 86.7 [80.7, 92.0] | 98.5 [97.9, 99.1] | 88.5 [83.6, 93.1] | 0.17 | -- | -- | -- | -- |
|  | 10 | 82.5 [76.5, 86.4] | 98.8 [98.2, 99.4] | 85.1 [80.1, 88.4] | 0.03 | 0 | 0.02 | -- | -- |
|  | 100 | 79.1 [74.5, 81.5] | 97.5 [94.3, 99.4] | 82.1 [78.1, 84.1] | 0.00 | 0 | 0 | -- | -- |
|  | 1,000 | 85.1 [81.6, 88.7] | 95.9 [92.0, 98.3] | 86.8 [83.8, 89.8] | 0.01 | 0 | 0 | -- | -- |
| Phi-4 Mini | 1 | 95.2 [92.5, 97.0] | 0.1 [0.0, 0.3] | 80.1 [77.8, 81.6] | 1.16 | -- | -- | -- | -- |
|  | 10 | 90.4 [87.3, 92.6] | 2.2 [1.0, 4.6] | 76.4 [73.8, 78.3] | 0.16 | 0.05 | 1.11 | -- | -- |
|  | 100 | 29.0 [22.7, 33.4] | 0.3 [0.0, 0.9] | 24.4 [19.1, 28.1] | 0.28 | 7.60 | 6.25 | -- | -- |
|  | 1,000 | 3.4 [1.1, 4.9] | 0.1 [0.0, 0.6] | 2.8 [0.9, 4.1] | 0 | 93.7 | 0.01 | -- | -- |

### Language models: all eight prompts per model

Language models on the family sample, occurrence-weighted accuracy (%) on the parsing and abstention tasks, higher is better. *Direct* is the direct prompt with the output conventions, *Reasoning* the step-by-step prompt with two examples; *Best* and *Worst* are the best and worst parsing scores over all eight prompts, with the prompt. Throughput is strings per second in batch mode (128 requests in flight on one RTX 6000 Ada for the open models; the Message Batches API for Claude, end to end); latency is the mean of one request at a time, direct prompt. ^\daggerOn the second-stage subsample.

|  |  | **Direct** |  | **Reasoning** |  |  |  |  |  |
|---|---|---|---|---|---|---|---|---|---|
| **Model** | **Size** | **Parse** | **Abst.** | **Parse** | **Abst.** | **Best parse** | **Worst parse** | **Str./s** | **mean ms** |
| Claude Haiku 5.5^\dagger | -- | 98.5 | 99.9 | 99.7 | 99.9 | 99.7 (`direct1`) | 98.5 (`direct1{_}conv`) | 6.0 | 921 |
| GPT-5.4 mini^\dagger | -- | 97.5 | 99.5 | 99.1 | 99.5 | 99.6 (`direct2`) | 96.8 (`fs1`) | 6.0 | 1077 |
| GPT-5.4 nano^\dagger | -- | 60.4 | 99.5 | 96.2 | 99.3 | 98.9 (`direct2`) | 43.1 (`cot`) | 10.6 | 1031 |
| Phi-4 Mini | 3.8B | 98.0 | 4.7 | 98.3 | 0.8 | 98.3 (`cot{_}fs2`) | 95.6 (`direct1`) | 86 | -- |
| Qwen3 4B | 4B | 96.8 | 99.9 | 96.6 | 99.9 | 97.7 (`fs1`) | 96.3 (`cot{_}fs1`) | 8 | 6419 |
| Gemma 3 4B | 4B | 96.4 | 16.5 | 96.3 | 17.0 | 96.4 (`direct2`) | 92.7 (`direct1`) | 80 | -- |
| Falcon3 3B | 3B | 40.6 | 91.7 | 90.8 | 83.9 | 92.2 (`direct2`) | 40.6 (`direct1{_}conv`) | 91 | -- |
| Llama 3.2 3B | 3B | 70.8 | 0.6 | 65.5 | 87.1 | 97.7 (`direct2`) | 48.5 (`cot{_}fs1`) | 93 | -- |
| SmolLM2 1.7B | 1.7B | 16.4 | 63.9 | 57.6 | 71.7 | 90.7 (`direct2`) | 16.4 (`direct1{_}conv`) | 130 | -- |
| Qwen3 1.7B | 1.7B | 94.1 | 99.3 | 86.7 | 99.4 | 95.3 (`direct1`) | 86.7 (`cot{_}fs2`) | 12 | -- |
| Gemma 3 1B | 1B | 38.2 | 0.7 | 31.9 | 26.2 | 84.9 (`direct2`) | 17.6 (`cot{_}fs1`) | 293 | -- |
| Llama 3.2 1B | 1B | 73.5 | 28.2 | 29.6 | 6.6 | 92.7 (`direct2`) | 29.6 (`cot{_}fs2`) | 126 | -- |
| OLMo 2 1B | 1B | 67.5 | 84.8 | 14.0 | 0.0 | 79.9 (`direct2`) | 1.1 (`cot{_}fs1`) | 277 | -- |
| Qwen3 0.6B | 0.6B | 82.5 | 82.8 | 68.0 | 88.1 | 83.8 (`fs1`) | 36.6 (`cot`) | 14 | -- |
| Qwen3 4B, no reasoning | 4B | 89.6 | 99.1 | 96.6 | 99.4 | 98.7 (`direct2`) | 54.1 (`cot`) | 71 | -- |
| Qwen3 1.7B, no reasoning | 1.7B | 30.6 | 99.4 | 78.0 | 98.5 | 85.9 (`direct2`) | 30.6 (`direct1{_}conv`) | 207 | -- |
| Qwen3 0.6B, no reasoning | 0.6B | 56.8 | 92.3 | 42.0 | 0.6 | 83.3 (`direct1`) | 24.4 (`fs1`) | 313 | -- |
| Qwen3 14B, no reasoning | 14B | 95.8 | 99.3 | 97.6 | 99.4 | 98.2 (`direct2`) | 95.8 (`direct1{_}conv`) | -- | -- |
| `dateparser` | -- | 89.9 | 1.1 |  |  |  |  |  |  |

### Language models: every prompt of every model, and the prompt selected

A model's prompt is the one with the highest accuracy on both parsing and abstaining (Both) on the second-stage subsample; its row in the paper is scored on the silver strings outside the subsample (`select_prompts.py`). A proprietary model chooses among its two prompts run on the whole sample; its eight prompts on the subsample are in the table above. Accuracy in %, occurrence-weighted.

| Model and setting | Prompt | Both, subsample (selection) | Parsing, subsample | Parsing, outside the subsample | Abstention, outside | Parsing, whole sample | Selected |
|---|---|---|---|---|---|---|---|
| anthropic-claude-5.5-haiku | cot_fs1 | 99.7 | 99.6 | 99.3 | 100.0 | 99.4 |  |
| anthropic-claude-5.5-haiku | cot_fs2 | 99.7 | 99.7 | 99.2 | 99.9 | 99.4 | yes |
| anthropic-claude-5.5-haiku | cot | 99.6 | 99.5 | 98.9 | 99.9 | 99.1 |  |
| anthropic-claude-5.5-haiku | direct1_conv | 98.7 | 98.5 | 99.5 | 99.9 | 99.1 |  |
| anthropic-claude-5.5-haiku | direct1 | 99.6 | 99.7 | 99.3 | 99.5 | 99.4 |  |
| anthropic-claude-5.5-haiku | direct2 | 99.6 | 99.7 | 99.7 | 99.3 | 99.7 |  |
| anthropic-claude-5.5-haiku | fs1 | 99.6 | 99.6 | 99.7 | 100.0 | 99.7 |  |
| anthropic-claude-5.5-haiku | fs2 | 99.0 | 98.9 | 99.6 | 99.9 | 99.4 |  |
| openai-gpt-5.4-mini | cot_fs1 | 99.1 | 99.0 | 98.3 | 99.5 | 98.5 |  |
| openai-gpt-5.4-mini | cot_fs2 | 99.3 | 99.2 | 98.6 | 99.5 | 98.8 | yes |
| openai-gpt-5.4-mini | cot | 98.3 | 98.1 | 98.4 | 99.5 | 98.4 |  |
| openai-gpt-5.4-mini | direct1_conv | 98.3 | 98.0 | 98.1 | 99.5 | 98.1 |  |
| openai-gpt-5.4-mini | direct1 | 97.9 | 99.7 | 99.6 | 87.8 | 99.6 |  |
| openai-gpt-5.4-mini | direct2 | 98.7 | 99.7 | 99.6 | 97.3 | 99.7 |  |
| openai-gpt-5.4-mini | fs1 | 98.3 | 98.1 | 96.9 | 99.5 | 97.4 |  |
| openai-gpt-5.4-mini | fs2 | 98.2 | 97.9 | 98.3 | 99.5 | 98.2 |  |
| openai-gpt-5.4-nano | cot_fs1 | 86.2 | 83.7 | 85.5 | 99.6 | 85.4 |  |
| openai-gpt-5.4-nano | cot_fs2 | 95.5 | 94.8 | 96.4 | 99.4 | 96.3 | yes |
| openai-gpt-5.4-nano | cot | 56.6 | 48.5 | 46.6 | 99.4 | 47.7 |  |
| openai-gpt-5.4-nano | direct1_conv | 72.4 | 67.3 | 64.1 | 99.4 | 65.7 |  |
| openai-gpt-5.4-nano | direct1 | 93.4 | 99.1 | 99.0 | 28.2 | 99.0 |  |
| openai-gpt-5.4-nano | direct2 | 93.5 | 99.1 | 99.2 | 71.3 | 99.1 |  |
| openai-gpt-5.4-nano | fs1 | 55.2 | 46.8 | 40.4 | 99.4 | 42.1 |  |
| openai-gpt-5.4-nano | fs2 | 86.4 | 83.9 | 79.9 | 99.4 | 81.2 |  |
| falcon_3b | cot | 54.8 | 46.5 | 47.2 | 98.9 | 46.2 |  |
| falcon_3b | cot_fs1 | 95.0 | 94.5 | 87.6 | 94.8 | 89.6 | yes |
| falcon_3b | cot_fs2 | 88.7 | 89.6 | 91.1 | 83.7 | 90.8 |  |
| falcon_3b | direct1 | 85.1 | 88.7 | 84.8 | 79.6 | 86.0 |  |
| falcon_3b | direct1_conv | 46.4 | 39.2 | 41.6 | 95.3 | 40.6 |  |
| falcon_3b | direct2 | 88.6 | 92.7 | 92.0 | 69.4 | 92.2 |  |
| falcon_3b | fs1 | 75.2 | 77.5 | 74.6 | 74.9 | 74.6 |  |
| falcon_3b | fs2 | 79.0 | 81.4 | 80.2 | 75.7 | 80.0 |  |
| gemma_3_1b | cot | 27.4 | 30.5 | 29.2 | 48.3 | 29.5 |  |
| gemma_3_1b | cot_fs1 | 21.2 | 22.8 | 14.9 | 17.9 | 17.6 |  |
| gemma_3_1b | cot_fs2 | 34.1 | 37.3 | 29.6 | 30.8 | 31.9 |  |
| gemma_3_1b | direct1 | 72.5 | 83.5 | 83.4 | 29.3 | 83.3 | yes |
| gemma_3_1b | direct1_conv | 32.7 | 38.8 | 38.7 | 1.0 | 38.2 |  |
| gemma_3_1b | direct2 | 71.8 | 84.8 | 85.2 | 5.9 | 84.9 |  |
| gemma_3_1b | fs1 | 37.8 | 44.9 | 47.8 | 1.0 | 46.8 |  |
| gemma_3_1b | fs2 | 43.0 | 49.9 | 49.0 | 22.4 | 49.0 |  |
| gemma_3_4b | cot | 96.1 | 95.7 | 94.2 | 92.7 | 94.7 | yes |
| gemma_3_4b | cot_fs1 | 90.0 | 97.5 | 95.7 | 31.0 | 96.2 |  |
| gemma_3_4b | cot_fs2 | 88.3 | 96.7 | 96.2 | 3.5 | 96.3 |  |
| gemma_3_4b | direct1 | 77.9 | 92.2 | 93.1 | 2.3 | 92.7 |  |
| gemma_3_4b | direct1_conv | 81.8 | 96.1 | 96.6 | 21.8 | 96.4 |  |
| gemma_3_4b | direct2 | 82.7 | 96.3 | 96.5 | 27.6 | 96.4 |  |
| gemma_3_4b | fs1 | 86.5 | 94.7 | 94.7 | 1.5 | 94.6 |  |
| gemma_3_4b | fs2 | 87.1 | 95.6 | 95.1 | 43.7 | 95.2 |  |
| llama_3.2_1B | cot | 48.3 | 55.6 | 55.6 | 34.2 | 56.2 |  |
| llama_3.2_1B | cot_fs1 | 50.3 | 55.8 | 48.4 | 19.7 | 51.0 |  |
| llama_3.2_1B | cot_fs2 | 28.8 | 33.4 | 27.2 | 7.9 | 29.6 |  |
| llama_3.2_1B | direct1 | 74.2 | 86.8 | 88.7 | 7.4 | 88.0 |  |
| llama_3.2_1B | direct1_conv | 65.1 | 72.1 | 73.6 | 28.5 | 73.5 |  |
| llama_3.2_1B | direct2 | 78.6 | 92.5 | 92.8 | 2.2 | 92.7 | yes |
| llama_3.2_1B | fs1 | 31.9 | 36.8 | 39.6 | 24.3 | 39.5 |  |
| llama_3.2_1B | fs2 | 37.5 | 35.1 | 33.7 | 39.7 | 34.6 |  |
| llama_3.2_3B | cot | 63.3 | 57.6 | 61.8 | 89.7 | 61.3 |  |
| llama_3.2_3B | cot_fs1 | 43.4 | 43.3 | 51.3 | 60.8 | 48.5 |  |
| llama_3.2_3B | cot_fs2 | 73.1 | 71.1 | 62.7 | 89.1 | 65.5 |  |
| llama_3.2_3B | direct1 | 83.1 | 89.7 | 90.0 | 51.1 | 89.8 |  |
| llama_3.2_3B | direct1_conv | 56.3 | 66.9 | 72.9 | 0.6 | 70.8 |  |
| llama_3.2_3B | direct2 | 92.7 | 98.0 | 97.7 | 74.9 | 97.7 | yes |
| llama_3.2_3B | fs1 | 60.4 | 71.6 | 72.7 | 0.6 | 72.3 |  |
| llama_3.2_3B | fs2 | 63.0 | 74.6 | 66.9 | 5.7 | 69.2 |  |
| olmo_1b | cot | 54.2 | 64.2 | 64.5 | 1.3 | 64.4 |  |
| olmo_1b | cot_fs1 | 0.7 | 0.9 | 1.2 | 0.0 | 1.1 |  |
| olmo_1b | cot_fs2 | 12.4 | 14.7 | 13.7 | 0.0 | 14.0 |  |
| olmo_1b | direct1 | 70.3 | 74.6 | 77.1 | 25.1 | 76.6 |  |
| olmo_1b | direct1_conv | 77.2 | 75.7 | 64.2 | 84.8 | 67.5 | yes |
| olmo_1b | direct2 | 67.2 | 78.6 | 79.9 | 5.7 | 79.9 |  |
| olmo_1b | fs1 | 15.9 | 18.9 | 19.3 | 0.0 | 19.2 |  |
| olmo_1b | fs2 | 19.3 | 22.9 | 23.6 | 0.3 | 23.2 |  |
| phi_4_mini | cot | 97.8 | 97.8 | 94.5 | 87.0 | 95.6 | yes |
| phi_4_mini | cot_fs1 | 83.6 | 98.3 | 98.4 | 2.2 | 98.3 |  |
| phi_4_mini | cot_fs2 | 82.8 | 98.4 | 98.5 | 0.8 | 98.3 |  |
| phi_4_mini | direct1 | 82.4 | 97.1 | 95.1 | 3.0 | 95.6 |  |
| phi_4_mini | direct1_conv | 83.8 | 98.1 | 98.1 | 3.0 | 98.0 |  |
| phi_4_mini | direct2 | 81.3 | 96.5 | 96.4 | 0.5 | 96.3 |  |
| phi_4_mini | fs1 | 83.8 | 98.1 | 98.0 | 8.2 | 97.9 |  |
| phi_4_mini | fs2 | 82.5 | 97.8 | 97.2 | 2.7 | 97.4 |  |
| qwen3_0.6b | cot | 45.8 | 36.6 | 37.2 | 98.2 | 36.6 |  |
| qwen3_0.6b | cot_fs1 | 41.9 | 31.6 | 40.8 | 89.7 | 36.9 |  |
| qwen3_0.6b | cot_fs2 | 70.0 | 66.6 | 68.7 | 88.1 | 68.0 |  |
| qwen3_0.6b | direct1 | 71.8 | 70.4 | 66.1 | 83.6 | 67.2 |  |
| qwen3_0.6b | direct1_conv | 83.9 | 82.8 | 82.5 | 79.2 | 82.5 | yes |
| qwen3_0.6b | direct2 | 62.9 | 58.5 | 61.6 | 89.7 | 59.8 |  |
| qwen3_0.6b | fs1 | 70.7 | 80.8 | 85.7 | 29.9 | 83.8 |  |
| qwen3_0.6b | fs2 | 65.9 | 78.1 | 75.6 | 33.6 | 77.3 |  |
| qwen3_0.6b, thinking off | cot | 59.2 | 69.9 | 66.0 | 5.5 | 67.4 |  |
| qwen3_0.6b, thinking off | cot_fs1 | 39.4 | 46.7 | 38.1 | 0.5 | 40.3 |  |
| qwen3_0.6b, thinking off | cot_fs2 | 40.9 | 48.5 | 39.4 | 0.6 | 42.0 |  |
| qwen3_0.6b, thinking off | direct1 | 87.1 | 85.5 | 82.0 | 96.9 | 83.3 | yes |
| qwen3_0.6b, thinking off | direct1_conv | 59.0 | 53.3 | 58.1 | 93.7 | 56.8 |  |
| qwen3_0.6b, thinking off | direct2 | 74.3 | 70.1 | 69.6 | 97.0 | 69.8 |  |
| qwen3_0.6b, thinking off | fs1 | 21.5 | 25.0 | 24.2 | 1.3 | 24.4 |  |
| qwen3_0.6b, thinking off | fs2 | 36.1 | 42.1 | 25.8 | 6.4 | 30.7 |  |
| qwen3_1.7b | cot | 86.9 | 84.5 | 94.6 | 99.4 | 91.4 |  |
| qwen3_1.7b | cot_fs1 | 86.9 | 84.5 | 89.5 | 99.4 | 88.2 |  |
| qwen3_1.7b | cot_fs2 | 87.5 | 85.3 | 87.4 | 99.4 | 86.7 |  |
| qwen3_1.7b | direct1 | 82.4 | 94.8 | 95.6 | 34.5 | 95.3 |  |
| qwen3_1.7b | direct1_conv | 96.9 | 96.4 | 93.0 | 99.4 | 94.1 | yes |
| qwen3_1.7b | direct2 | 81.5 | 93.0 | 94.5 | 26.7 | 93.8 |  |
| qwen3_1.7b | fs1 | 89.7 | 87.8 | 93.3 | 99.6 | 91.4 |  |
| qwen3_1.7b | fs2 | 96.0 | 95.4 | 89.6 | 99.6 | 91.6 |  |
| qwen3_1.7b, thinking off | cot | 79.8 | 76.1 | 71.9 | 99.6 | 73.3 |  |
| qwen3_1.7b, thinking off | cot_fs1 | 63.2 | 58.8 | 55.4 | 89.0 | 56.6 |  |
| qwen3_1.7b, thinking off | cot_fs2 | 86.7 | 84.5 | 75.5 | 98.8 | 78.0 | yes |
| qwen3_1.7b, thinking off | direct1 | 70.8 | 84.0 | 85.4 | 4.4 | 85.1 |  |
| qwen3_1.7b, thinking off | direct1_conv | 43.7 | 33.2 | 28.9 | 99.4 | 30.6 |  |
| qwen3_1.7b, thinking off | direct2 | 71.7 | 85.1 | 86.1 | 0.6 | 85.9 |  |
| qwen3_1.7b, thinking off | fs1 | 79.6 | 77.0 | 76.1 | 96.6 | 76.4 |  |
| qwen3_1.7b, thinking off | fs2 | 81.4 | 79.1 | 78.3 | 96.3 | 78.5 |  |
| qwen3_14b, thinking off | cot | 98.2 | 97.9 | 97.6 | 99.5 | 97.8 |  |
| qwen3_14b, thinking off | cot_fs1 | 98.6 | 98.5 | 97.4 | 99.4 | 97.8 | yes |
| qwen3_14b, thinking off | cot_fs2 | 98.2 | 98.0 | 97.4 | 99.4 | 97.6 |  |
| qwen3_14b, thinking off | direct1 | 92.1 | 98.0 | 97.7 | 64.3 | 97.8 |  |
| qwen3_14b, thinking off | direct1_conv | 96.2 | 95.6 | 95.7 | 99.3 | 95.8 |  |
| qwen3_14b, thinking off | direct2 | 92.1 | 98.8 | 97.9 | 43.6 | 98.2 |  |
| qwen3_14b, thinking off | fs1 | 98.0 | 97.8 | 97.3 | 99.4 | 97.5 |  |
| qwen3_14b, thinking off | fs2 | 97.8 | 97.5 | 97.2 | 99.4 | 97.3 |  |
| qwen3_4b | cot | 98.1 | 97.8 | 96.3 | 99.9 | 96.8 |  |
| qwen3_4b | cot_fs1 | 97.5 | 97.1 | 96.0 | 100.0 | 96.3 |  |
| qwen3_4b | cot_fs2 | 97.5 | 97.0 | 96.5 | 99.9 | 96.6 |  |
| qwen3_4b | direct1 | 93.2 | 96.5 | 96.4 | 56.5 | 96.5 |  |
| qwen3_4b | direct1_conv | 96.4 | 95.7 | 97.3 | 99.9 | 96.8 |  |
| qwen3_4b | direct2 | 94.4 | 97.7 | 97.7 | 74.5 | 97.7 |  |
| qwen3_4b | fs1 | 98.3 | 98.0 | 97.5 | 100.0 | 97.7 | yes |
| qwen3_4b | fs2 | 97.9 | 97.6 | 97.5 | 99.7 | 97.5 |  |
| qwen3_4b, thinking off | cot | 59.2 | 51.6 | 55.3 | 99.7 | 54.1 |  |
| qwen3_4b, thinking off | cot_fs1 | 88.4 | 86.3 | 86.2 | 99.5 | 86.1 |  |
| qwen3_4b, thinking off | cot_fs2 | 98.0 | 97.7 | 96.1 | 99.4 | 96.6 |  |
| qwen3_4b, thinking off | direct1 | 94.0 | 98.0 | 98.3 | 88.0 | 98.1 |  |
| qwen3_4b, thinking off | direct1_conv | 93.8 | 92.8 | 88.2 | 99.1 | 89.6 |  |
| qwen3_4b, thinking off | direct2 | 98.2 | 98.8 | 98.6 | 90.5 | 98.7 | yes |
| qwen3_4b, thinking off | fs1 | 97.8 | 97.7 | 96.9 | 99.2 | 97.1 |  |
| qwen3_4b, thinking off | fs2 | 97.2 | 97.7 | 96.8 | 93.3 | 97.0 |  |
| smollm2_1.7b | cot | 56.8 | 67.3 | 48.2 | 1.4 | 54.3 |  |
| smollm2_1.7b | cot_fs1 | 57.9 | 66.6 | 66.8 | 11.6 | 66.9 |  |
| smollm2_1.7b | cot_fs2 | 66.0 | 61.1 | 55.2 | 62.1 | 57.6 |  |
| smollm2_1.7b | direct1 | 67.4 | 79.7 | 83.7 | 8.4 | 82.5 |  |
| smollm2_1.7b | direct1_conv | 25.1 | 16.4 | 16.3 | 60.2 | 16.4 |  |
| smollm2_1.7b | direct2 | 79.1 | 89.7 | 91.0 | 18.0 | 90.7 | yes |
| smollm2_1.7b | fs1 | 29.0 | 33.2 | 26.8 | 8.6 | 29.1 |  |
| smollm2_1.7b | fs2 | 30.9 | 34.2 | 25.1 | 17.5 | 28.2 |  |

### A parser written per column: the two systems read one value at a time, re-scored

Single-format columns, k = 100, parsing: 6,800 held-out strings in 68 columns, of which 25 are strings of the silver tier (`columns/e9_tier_gap.py`). The two systems score lower than in the paper's main results table because a column's held-out strings count equally; the label test is not conclusive on so few silver strings.

| System | As scored (a column's held-out strings count equally) | Held-out strings at their occurrences | Each distinct string once | On strings of the silver tier | On the other strings |
|---|---|---|---|---|---|
| claude-haiku-5.5 | 97.7 | 98.4 | 97.9 | 96.7 | 97.7 |
| dateparser-strict | 87.4 | 97.4 | 88.8 | 93.2 | 87.4 |

### Sampling strategy: the ranking with every format counting once

Spearman rank correlation with the occurrence-weighted ranking: 0.93 (`ranking_robustness.py`).

| System | Both, occurrence-weighted | Rank | Both, every format once | Rank |
|---|---|---|---|---|
| anthropic-claude-5.5-haiku__cot_fs2_full | 99.3 | 1 | 98.8 | 2 |
| openai-gpt-5.4-mini__cot_fs2_full | 98.7 | 2 | 99.0 | 1 |
| vllm-qwen3_4b_it_greedy__fs1 | 97.9 | 3 | 96.4 | 3 |
| vllm-qwen3_14b_it_greedy_nothink__cot_fs1 | 97.7 | 4 | 95.8 | 4 |
| vllm-qwen3_4b_it_greedy_nothink__direct2 | 97.3 | 5 | 90.3 | 5 |
| openai-gpt-5.4-nano__cot_fs2_full | 96.9 | 6 | 88.9 | 6 |
| vllm-llama_3.2_3B_it_greedy__direct2 | 94.0 | 7 | 87.2 | 9 |
| vllm-gemma_3_4b_it_greedy__cot | 94.0 | 8 | 81.4 | 11 |
| vllm-qwen3_1.7b_it_greedy__direct1_conv | 94.0 | 9 | 88.7 | 7 |
| vllm-phi_4_mini_it_greedy__cot | 93.3 | 10 | 87.3 | 8 |
| dateparser-strict | 91.4 | 11 | 86.5 | 10 |
| vllm-falcon_3b_it_greedy__cot_fs1 | 88.7 | 12 | 62.8 | 16 |
| vllm-qwen3_0.6b_it_greedy_nothink__direct1 | 84.4 | 13 | 52.0 | 20 |
| vllm-qwen3_0.6b_it_greedy__direct1_conv | 82.0 | 14 | 66.7 | 15 |
| vllm-smollm2_1.7b_it_greedy__direct2 | 79.4 | 15 | 67.3 | 14 |
| vllm-qwen3_1.7b_it_greedy_nothink__cot_fs2 | 79.2 | 16 | 76.6 | 13 |
| postgres-mdy | 78.5 | 17 | 24.4 | 31 |
| vllm-llama_3.2_1B_it_greedy__direct2 | 78.4 | 18 | 57.5 | 18 |
| postgres-dmy | 78.1 | 19 | 24.5 | 30 |
| dateparser-null | 75.8 | 20 | 80.6 | 12 |
| jsdate-null | 74.8 | 21 | 19.1 | 33 |
| vllm-gemma_3_1b_it_greedy__direct1 | 74.8 | 22 | 60.0 | 17 |
| sutime-nodct | 73.4 | 23 | 28.8 | 27 |
| dateutil-fuzzy | 72.0 | 24 | 40.2 | 21 |
| pandas-null | 71.5 | 25 | 39.9 | 22 |
| chrononode-null | 71.3 | 26 | 34.0 | 25 |
| dateutil-null | 71.1 | 27 | 39.7 | 23 |
| vllm-olmo_1b_it_greedy__direct1_conv | 67.5 | 28 | 52.5 | 19 |
| pandas-dayfirst | 65.7 | 29 | 36.3 | 24 |
| natty-null | 62.9 | 30 | 33.0 | 26 |
| sutime-dct | 58.9 | 31 | 26.4 | 28 |
| heideltime-nodct | 56.6 | 32 | 11.6 | 34 |
| dataprep-null | 55.5 | 33 | 23.6 | 32 |
| fuzzydate-null | 48.1 | 34 | 24.7 | 29 |
| polars-null | 33.6 | 35 | 7.3 | 38 |
| mysql-cast | 24.4 | 36 | 7.3 | 37 |
| mysql-strict | 24.3 | 37 | 7.3 | 39 |
| duckdb-try_cast | 22.9 | 38 | 7.2 | 40 |
| duckdb-strptime | 19.1 | 39 | 8.6 | 35 |
| javatime-formats | 18.9 | 40 | 8.6 | 36 |
| javatime-iso | 16.0 | 41 | 7.1 | 43 |
| sqlite-datetime | 8.5 | 42 | 7.2 | 41 |
| sqlite-auto | 8.5 | 43 | 7.2 | 42 |

## Text moved out of the paper

Sentences cut from the paper for its page limit (cut plan of 13 November 2026), each under the paper section it left.

### The importance of datetime parsing

The over-eager date parser of a spreadsheet, which read the gene symbol `SEPT2` as 2 September, had corrupted the supplementary data of 20% of the genomics papers with Excel gene lists published from 2005 to 2015 (Ziemann, Eren and El-Osta, Genome Biology 17:177, 2016).

### Benchmark construction: the crawl

The 2024-12 release of Web Data Commons was extracted from the Common Crawl's October 2024 crawl, whose pages the Common Crawl fetched between 3 and 16 October 2024 (https://webdatacommons.org/structureddata/2024-12/stats/stats.html; https://commoncrawl.org/blog/october-2024-crawl-archive-now-available). The date-typed values are most often the publication or modification date of a page or post, or the end of an offer's validity.

### Record filtering: near-canonical ISO 8601

The near-canonical values are 22% of the non-canonical records, the space alone 17%. On the control sample of them, dateutil reads 99.9% and dateparser 99.4%, DuckDB's cast 85.8% and the ISO parser of `java.time` none. The boundary is a choice: RFC 3339 itself notes the space as a readable separator. Broken ISO is where dateparser loses 66% of what it loses.

### Record filtering: order-ambiguous numeric dates

`03.04.98` is ambiguous too, 3 April or 4 March 1998, a two-digit year being read as 2000–2069 or 1970–1999, the convention the reference readers were given. The following examples, verbatim from the gold tier, may look ambiguous but are not: `1/1/2021`, since both orders name the same day; `2020. 10. 2.`, since 2020 can be neither a day nor a month and year-month-day is the only valid order; and `Wed - 04/20/22 - 12:52 PM`, since 20 can only be a day and 22 only a year, which leaves 20 April 2022, a Wednesday, as the weekday confirms. No locale writes a numeric date with the year first and the day before the month; six (Kazakh, Kyrgyz, Latvian, Uyghur, Uzbek, Old Prussian) do so with a month name, a different case. Checked over the 4,328 date patterns of the 1,082 CLDR locales in Babel 2.18.

### Record filtering: benchmark pool

Of the 2.7m distinct strings, 1.41m carry a month or weekday name; they hold 102m of the pool's 220m records (46%). 0.72m of them, 16.5m records (7.5% of the pool), carry a name that is not English; names come from more than 60 languages.

### Order-ambiguous values (was Section 5.7)

The order-ambiguous values have no single correct reading and are not scored; this is the reading each system returns. They are drawn as their own sample of 1,000 distinct values, in proportion to their occurrences, each labelled with both readings. A page's convention is established from the language tag the N-Quad attaches to the value. The tag `en-US` is taken as month first, a tag of a language written day first as day first, and any other tag as no convention. The convention serves as a yardstick for the answers only, and no reference depends on the tag. Fourteen of the 27 rule-based configurations read most of these values month first, whatever the language of the page. Claude Haiku 5.5 matches the page's convention on 58.8% of the values, below the best parser and below a rule that always reads day first.

### From strings to families: Figure "From records to families"

The figure showed four levels. Records: `November 30, 2023`, `November 01, 2022`, `fevereiro 27, 2024`, `Feb 20, 2024`. Formats (digits masked): `November 99, 9999`, `fevereiro 99, 9999`, `Feb 99, 9999`. Patterns (month and weekday names become CLDR field symbols): `MMMM 99, 9999`, `MMM 99, 9999`. Family (grouped by date order, script, weekday, clock and zone): *name M-D-Y | Latin | no time*. The pool holds 220,070,731 records, 144,500 formats, 13,936 patterns and 100 families. The TikZ source is `Figures/wild_hierarchy.tex` in the paper's sources.

### Labelling and validation: hard cases

A character that breaks an otherwise valid datetime is replaced by the smallest change that makes it valid: the letter O in `2022-03-2OT09:30` is read as a zero. A doubled sign, as in `2005-05-20T22:03:00–700`, is read as one minus, though a plus cannot be ruled out. Words are read in their language: the Greek ΠΜ is AM, though it looks like PM.

### Scoring: correctness

`23:21:22+05:30` and `17:51:22Z` are the same moment. Accepting any offset of a zone abbreviation with several offsets moves no system's overall score by more than 0.2%.

### Latency, cost and hardware: cascades and batches

The model's mean latency on routed strings is its mean latency times a ratio, measured by running the model alone and behind each parser on the 200 strings of the model timing run: its mean on the strings the parser routes over its mean on all 200; a parser routes 32 to 61 of them. In a batch, the prompt states the conventions and asks for one numbered answer line per value; at 1,000 values per prompt, above the largest family, the tier is grouped by family. A duplicated or misaligned answer is not the answer the system gave the value alone, and a wrong `NONE` is in no class. Latency per value is the time of the calls, one call in flight, over the number of values; cost is at the rates of the cascade.

### Latency, cost and hardware: per million values

A value is one call: a record if every record is sent, a distinct string if each string of the pool is sent once. Latencies and tokens are those of each model's prompt in the paper's main results table. Saturation of the local model: requests in flight raised until the values per second stop rising (the lowest count within 5% of the highest); parsing at saturation equals that of the run one value at a time, to the first decimal. Strict dateparser at saturation was timed on 2026-11-13 with a load average below 0.5 at the start of each run.

### Latency, cost and hardware: hardware

The scan (1.7 TB) and the parsers' accuracy runs were made on two 8-core Intel Xeon E5-2620 v4, the pool and the scoring on two 16-core Xeon Gold 6242; Claude Opus 5.5 read through its API. Qwen3-Coder 30B-A3B wrote its parsers on one of the Cloud TPU hosts. From the timing machine, a request sent without an API key comes back with an error after a median of 153 ms at Anthropic and 152 ms at OpenAI: roughly the network's share of an API call.

### Batching values in the prompt: the answers of 24 October 2026

The paper's table keeps Claude Haiku 5.5 and Qwen3 4B, re-run and re-timed. GPT-5.4 mini, GPT-5.4 nano and Phi-4 Mini were scored from their answers of 24 October 2026 on the current strings and not re-timed (table below). In those answers, GPT-5.4 mini loses abstention accuracy and answer lines from a hundred values on, and Phi-4 Mini repeats the answer of the line before. The curve of the paper's former figure plots the column Both of the two tables against the number of values per prompt (`Figures/wild_batched_curve.tex`).

### Limitations: systems

HeidelTime's standalone distribution requires TreeTagger, whose licence excludes commercial use (https://cis.uni-muenchen.de/ schmid/tools/TreeTagger/); the manual notes that running without a tagger lowers results. The cascades' latency rests on a ratio measured on 200 strings. Batching is run and timed for two models, with random batches and batches of one family; a column of real data may mix its values differently. The local models' values per second at saturation stop rising at 256 requests in flight, the number of sequences the vLLM server runs at once under its default settings; a server set to run more may read more. No rate is measured for the proprietary models, whose rate is set by the account's limit. The generation time of the open-weight generator was measured on a Cloud TPU host and depends on that host. `strptime` format strings in place of a function were not tested.

### Batching values in the prompt (moved out on 18 November 2026; its table is the batching table above)

Per-value latency falls when many values share one prompt (the paper's batching table; method: section 'Packing many values into one prompt'). With up to a thousand numbered values per prompt, Claude Haiku 5.5 keeps its accuracy on random-mix batches, 98.6% of the parsing task at a thousand, and none of its answers falls into the three failures that only batching has (a missing, duplicated or misaligned answer; by system: artefact README). Claude's latency and cost per value fall at every step of the batch size. Qwen3 4B, the local model, parses 84.1% at ten values per prompt, and its latency per value barely falls. At a thousand values, most of its calls end at the context limit. Batching is thus safe only with a model measured at the batch size it will run at, as the loss is model-specific and silent. The composition of the batch matters for the local model and not for Claude. With the values of one family in each prompt, Claude Haiku 5.5 scores as with random batches. Qwen3 4B reaches 92.0% over both tasks at a hundred values, above its score with random batches and below its score at one value per prompt.

<!-- paper-tables:end -->

<!-- generated by cov_report.py from data/coverage_tabular.json; do not edit between the markers -->
<!-- coverage_tabular:begin -->
## Coverage against tabular files

Review item E11; protocol in `docs/coverage_protocol.md`. Run: full. Code: paper `8ff62d4`, artefact `294f144`. Every figure below is in `coverage_tabular.json` with numerator and denominator.

**The candidate rule is unverified**: the hand check of 150 candidate values (`coverage_candidates_sheet.csv`) has not returned.

The frames are public tabular files (CSV and TSV text files; cells typed as dates inside Excel or parquet are out of scope). They are not a sample of database loads, and enterprise data stays unmeasured.

**Headline.** Pattern coverage under rule A, all four frames, equal weight per source: **91.5%** with the unjudged values counted as uncovered, **92.5%** with them counted as covered (95% bootstrap intervals over sources 90.1 to 92.8 and 91.3 to 93.7; 1,489 sources, 20,736 columns, 28,429,874 pool values, 477,939 unjudged).

To recompute the coverage figures: `messy-datetimes coverage`. The files carry the licences of their publishers and are not redistributed, nor are their values or column names; the package holds counts per column (`data/coverage_column_counts.csv.gz`: pool cells, those whose format, pattern and named family occur in the web pool, unjudged cells; sources and columns as numbers) and the figures (`data/coverage_tabular.json`). The filter table, the family mix and the residue below need the files and are stored as computed.

### Files

| Frame | Read | Bytes as in the survey | Bytes differ | Not a text file | Unreadable or timeout | Fetch failed | With a rule A column | Note |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Common Crawl CSV | 97,754 | 97,754 | 0 | 1,246 | 1,000 | 0 | 26,204 |  |
| GitTables | 91,473 | 91,473 | 0 | 91 | 71 | 2,677 | 19,352 |  |
| data.europa.eu | 59,902 | 48,969 | 10,933 | 8,947 | 1,050 | 24,697 | 5,913 | 24,697 of the 94,596 files of the survey (26.1%) could not be fetched: 12,546 connection errors, 6,225 on a host found unreachable, 5,904 HTTP errors, 15 above the size limit, 7 empty responses |
| opendata.swiss | 4,442 | 3,409 | 1,033 | 1,289 | 11 | 37 | 1,272 |  |

Common Crawl is a seeded draw of 100,000 of the survey's 1,014,252 fetched files (Common Crawl serves about 2.5 range requests per second); the other frames are every file the survey fetched. The survey kept no file, so each was fetched again by its recorded identifier. On data.europa.eu the Polish portal's host `api.dane.gov.pl` accepted no connection; its files are among the failed fetches. A source is the website host (Common Crawl), the repository owner (GitTables), the publishing organization (opendata.swiss) or the download host (data.europa.eu).

Secondary row, pilot (5,000 files per frame, before the protocol, under the first and wider word list that also held bare `time`, `start`, `end` and the list's equivalents in eleven languages, 5,000 new formats judged): pattern coverage 64.6% to 97.3% with equal weight per source, 95.6% to 98.3% per cell, on 20,324,649 pool values. The narrowed list trades recall for precision.

**Sensitivity row, second reading (2026-11-15; protocol, deviation of that date).** Code: paper `8ff62d4`, artefact `294f144`. The reader judged again every format of the pool that the web pool does not hold, shown the names of its columns (with their cell counts) and up to five of its strings (`cov_rejudge.py`); a format leaves the pool when this reading gives it another fate, and none enters. The figures above and below are the first reading's and stay the result; this row shows what the second reading changes.

| Rule | Formats read | Left the pool | Cells | Pattern coverage per source, first reading (the result) | Per source, second reading | Per cell, first reading | Per cell, second reading |
|---|---:|---:|---:|---|---|---|---|
| A | 1,139 | 52 | 447 | 91.5 to 92.5 | 92.1 to 93.2 | 97.5 to 99.2 | 97.5 to 99.2 |
| B | 3,223 | 1,732 | 2,509,190 | 77.2 to 80.9 | 87.2 to 91.9 | 81.8 to 83.7 | 83.5 to 85.4 |

Rule A: 416 cells to datetime with surrounding text, url or several dates, 31 cells to neither a date nor a time. The formats that left with the most cells: `9999ca` (117); `uke 99 9999` (87); `uke 9 9999` (16); `-99 / 99 (Auguste)` (14); `9/99/99 (MT)` (13). Under the tabular family mix 103 of 741 pairs of systems change order, 11 of them outside the intervals; no system meets both thresholds (0 draws with one).

Rule B: 2,236,085 cells to neither a date nor a time, 273,105 cells to datetime with surrounding text, url or several dates. The formats that left with the most cells: `9999S999999` (401,859); `999/9999` (358,601); `XII Giugno` (262,728); `99. týden 9999` (249,707); `999999 / 9999` (144,158). Under the tabular family mix 95 of 741 pairs of systems change order, 10 of them outside the intervals; no system meets both thresholds (5 draws with one).

### Rule A: column name

Filter table (the analogue of the paper's filtering table; % of the candidate cells; the web's canonical share is 84.1%). The filter on four schema.org property names has no tabular analogue and removes nothing.

| | Common Crawl CSV | GitTables | data.europa.eu | opendata.swiss | All four frames |
|---|---:|---:|---:|---:|---:|
| Candidate cells | 9,189,185 | 2,555,922 | 156,162,455 | 63,701,934 | 231,609,496 |
| Canonical ISO 8601 | 3,456,344 (37.6) | 1,393,837 (54.5) | 94,883,986 (60.8) | 53,479,430 (84.0) | 153,213,597 (66.2) |
| Placeholder dates and epoch timestamps | 27,523 (0.3) | 640,011 (25.0) | 7,819,297 (5.0) | 5,209 (0.0) | 8,492,040 (3.7) |
| Datetime with surrounding text, URL or several dates | 323,703 (3.5) | 17,477 (0.7) | 1,898,216 (1.2) | 2,225 (0.0) | 2,241,621 (1.0) |
| Neither a date nor a time | 168,250 (1.8) | 20,209 (0.8) | 2,409,163 (1.5) | 1,967,519 (3.1) | 4,565,141 (2.0) |
| Near-canonical ISO 8601 | 2,247,228 (24.5) | 210,072 (8.2) | 12,574,924 (8.1) | 6,194,286 (9.7) | 21,226,510 (9.2) |
| Order-ambiguous numeric dates | 801,009 (8.7) | 84,475 (3.3) | 11,862,801 (7.6) | 214,489 (0.3) | 12,962,774 (5.6) |
| Unjudged (new format, no answer) | 117,765 (1.3) | 238 (0.0) | 359,869 (0.2) | 67 (0.0) | 477,939 (0.2) |
| Tabular pool | 2,047,363 (22.3) | 189,603 (7.4) | 24,354,199 (15.6) | 1,838,709 (2.9) | 28,429,874 (12.3) |

Coverage, % (unjudged counted as uncovered to unjudged counted as covered; 95% bootstrap interval over sources of each bound in brackets).

| Frame | Weighting | Format | Pattern | Family (named) | Sources | Largest source, share of the weighting |
|---|---|---|---|---|---:|---|
| Common Crawl CSV | equal weight per source | 87.0 to 88.1 [84.8–89.1; 85.9–90.2] | 92.3 to 93.4 [90.6–93.9; 91.9–94.9] | 97.7 to 98.8 [96.7–98.6; 98.0–99.5] | 838 | every source 1/838 (0.12%) |
| Common Crawl CSV | equal weight per column | 90.8 to 95.6 [82.2–95.7; 92.2–97.6] | 93.2 to 98.0 [85.1–97.5; 96.2–98.9] | 95.1 to 99.9 [87.5–99.2; 99.8–100.0] | 838 | www.navarra.es, 20.9% of the columns |
| Common Crawl CSV | per cell occurrence | 85.8 to 91.2 [75.6–94.1; 81.5–97.9] | 90.3 to 95.8 [81.7–96.8; 88.3–99.5] | 94.6 to 100.0 [88.5–98.7; 100.0–100.0] | 838 | publicpay.ca.gov, 8.8% of the cells |
| GitTables | equal weight per source | 86.6 to 86.6 [83.6–89.4; 83.6–89.4] | 90.1 to 90.1 [87.5–92.6; 87.5–92.6] | 99.6 to 99.6 [99.0–100.0; 99.0–100.0] | 516 | every source 1/516 (0.19%) |
| GitTables | equal weight per column | 92.1 to 92.1 [84.3–96.3; 84.3–96.4] | 93.5 to 93.6 [86.5–97.4; 86.5–97.4] | 99.9 to 99.9 [99.7–100.0; 99.7–100.0] | 516 | one GitHub owner (name withheld), 12.2% of the columns |
| GitTables | per cell occurrence | 94.7 to 94.8 [85.7–98.0; 85.7–98.2] | 95.2 to 95.3 [86.6–98.3; 86.6–98.5] | 99.8 to 99.9 [99.6–100.0; 99.7–100.0] | 516 | one GitHub owner (name withheld), 38.1% of the cells |
| data.europa.eu | equal weight per source | 89.7 to 94.6 [84.6–94.3; 90.5–97.9] | 90.6 to 95.5 [85.4–95.1; 91.9–98.5] | 95.0 to 99.9 [90.9–98.2; 99.7–100.0] | 122 | every source 1/122 (0.82%) |
| data.europa.eu | equal weight per column | 95.7 to 99.0 [88.7–98.2; 97.4–99.6] | 95.7 to 99.0 [88.8–98.2; 97.5–99.7] | 96.7 to 100.0 [90.9–98.8; 100.0–100.0] | 122 | umweltanwendungen.schleswig-holstein.de, 26.1% of the columns |
| data.europa.eu | per cell occurrence | 97.7 to 99.2 [87.8–99.5; 96.0–99.9] | 98.0 to 99.4 [88.5–99.6; 96.8–99.9] | 98.5 to 100.0 [90.5–99.8; 99.9–100.0] | 122 | umweltanwendungen.schleswig-holstein.de, 63.5% of the cells |
| opendata.swiss | equal weight per source | 99.6 to 99.6 [98.7–100.0; 98.7–100.0] | 100.0 to 100.0 [100.0–100.0; 100.0–100.0] | 100.0 to 100.0 [100.0–100.0; 100.0–100.0] | 13 | every source 1/13 (7.7%) |
| opendata.swiss | equal weight per column | 96.9 to 99.2 [94.2–100.0; 98.5–100.0] | 97.7 to 100.0 [95.7–100.0; 100.0–100.0] | 97.7 to 100.0 [95.7–100.0; 100.0–100.0] | 13 | envidat, 39.4% of the columns |
| opendata.swiss | per cell occurrence | 96.8 to 96.8 [94.8–100.0; 94.8–100.0] | 100.0 to 100.0 [100.0–100.0; 100.0–100.0] | 100.0 to 100.0 [100.0–100.0; 100.0–100.0] | 13 | kanton-basel-stadt, 58.9% of the cells |
| All four frames | equal weight per source | 87.2 to 88.2 [85.4–88.8; 86.6–89.7] | 91.5 to 92.5 [90.1–92.8; 91.3–93.7] | 98.2 to 99.2 [97.5–98.8; 98.7–99.6] | 1,489 | every source 1/1,489 (0.067%) |
| All four frames | equal weight per column | 91.7 to 95.6 [86.6–95.4; 93.0–97.2] | 93.6 to 97.5 [88.9–96.9; 95.8–98.5] | 96.1 to 99.9 [91.8–98.9; 99.9–100.0] | 1,489 | www.navarra.es, 14.6% of the columns |
| All four frames | per cell occurrence | 96.8 to 98.4 [88.7–98.8; 94.6–99.5] | 97.5 to 99.2 [90.4–99.2; 96.6–99.8] | 98.3 to 100.0 [92.8–99.6; 99.9–100.0] | 1,489 | umweltanwendungen.schleswig-holstein.de, 54.3% of the cells |

Unjudged: 0.21% of the candidate cells, in 224,805 formats. Pool: 3,336 formats, 1,141 of them not in the web pool; 266 patterns not in the web pool.

Family mix (equal weight per source, pattern-covered values; 50 of the 100 families occur; rank correlation with the web shares 0.71).

| Family | Tabular, per source % | Tabular, per cell % | Web % |
|---|---:|---:|---:|
| numeric year last \| no time | 36.4 | 15.5 | 12.3 |
| partial date \| no time | 13.4 | 8.7 | 0.3 |
| numeric year last \| 24h | 8.4 | 59.6 | 1.6 |
| name M-D-Y \| Latin \| no time | 7.1 | 0.2 | 21.5 |
| numeric short year \| no time | 6.5 | 0.6 | 0.3 |
| name D-M-Y \| Latin \| no time | 5.9 | 0.5 | 6.8 |
| partial date \| Latin \| no time | 4.7 | 3.4 | 0.4 |
| numeric Y-M-D \| no time | 4.4 | 7.2 | 4.6 |
| numeric year last \| 12h | 2.1 | 0.4 | 5.3 |
| numeric short year \| 24h | 1.4 | 2.4 | 0.0 |
| name M-D-Y \| Latin \| 12h | 1.3 | 0.0 | 0.8 |
| numeric Y-M-D \| 24h | 1.1 | 0.5 | 4.4 |
| name M-D-Y \| Latin \| weekday \| 24h | 0.9 | 0.0 | 0.1 |
| name M-D-Y \| Latin \| weekday \| 24h \| zone | 0.8 | 0.0 | 0.8 |
| name D-M-Y \| Latin \| weekday \| 24h \| zone | 0.7 | 0.0 | 0.8 |

Residue: the 30 patterns not in the web pool that occur in the most sources, ties broken by occurrences (266 such patterns, 237,842 cells).

| Pattern | Sources | Occurrences | Examples |
|---|---:|---:|---|
| `MMMM-99-99` | 34 | 3,111 | `Jul-03-19`; `Jun-26-20`; `Jul-07-15` |
| `9999_99_99` | 8 | 486 | `2013_06_18`; `2013_06_21`; `2013_06_11` |
| `9999/99/99 99:99:99+99` | 6 | 121,644 | `1975/01/01 00:00:00+00`; `2024/12/03 00:00:00+00`; `2021/01/05 00:00:00+00` |
| `9999-99-99_99-99-99` | 6 | 908 | `2021-04-23_21-38-31`; `2021-04-01_21-11-25`; `2021-04-01_18-02-39` |
| `9-MMMM` | 6 | 9 | `5-Jun`; `1-May`; `4-May` |
| `999999;Órganos de gobierno;;;nothing;;<p><span style="text-d` | 6 | 6 | `719808;Órganos de gobierno;;;nothing;;<p><span style="text-d`; `504731;Órganos de gobierno;;;nothing;;<p><span style="text-d`; `752166;Órganos de gobierno;;;nothing;;<p><span style="text-d` |
| `9999/99/99 99:99:99 a z` | 4 | 54 | `2020/01/15 10:19:19 am CET`; `2020/01/15 10:20:20 am CET`; `2020/01/15 10:22:02 am CET` |
| `EEE MMM 9 99:99:99 9999 -9999` | 3 | 124 | `Sat Dec 2 13:31:03 2017 -0800`; `Mon Dec 5 15:43:07 2016 -0800`; `Thu Jan 5 17:32:42 2017 -0800` |
| `EEE MMM 99 99:99:99 9999 -9999` | 3 | 110 | `Fri Apr 14 12:13:56 2017 -0700`; `Mon Dec 12 10:09:19 2016 -0800`; `Fri Sep 16 13:39:46 2016 -0700` |
| `9999/99/99 9:99:99 a z` | 3 | 92 | `2014/07/07 1:59:36 pm CET`; `2014/07/07 2:01:23 pm CET`; `2014/07/07 2:02:06 pm CET` |
| `9999_MMM_99_9999` | 3 | 80 | `2018_Dec_06_1508`; `2018_Dec_06_1324`; `2019_Mar_28_1314` |
| `MMMM 9999;;` | 3 | 61 | `June 1984;;`; `March 2013;;`; `July 2019;;` |
| `9/99/9999, 99:99:99:999 a` | 3 | 3 | `1/19/1970, 07:11:33:699 AM` |
| `9999999;Órganos de gobierno;;;nothing;;<p><span style="text-` | 3 | 3 | `1227832;Órganos de gobierno;;;nothing;;<p><span style="text-`; `1082446;Órganos de gobierno;;;nothing;;<p><span style="text-`; `1207416;Órganos de gobierno;;;nothing;;<p><span style="text-` |
| `9999-Q9` | 2 | 57,099 | `2025-Q2`; `2025-Q3`; `2025-Q4` |
| `99:99:99.9999` | 2 | 3,565 | `09:23:44.0112`; `09:23:44.0122`; `15:57:48.9778` |
| `99:99.9` | 2 | 125 | `09:18.2`; `44:25.0`; `44:25.1` |
| `9999/99/99 9:99:99 a z-9` | 2 | 43 | `2017/04/20 8:05:37 pm GMT-6`; `2017/04/21 2:57:27 pm GMT-6`; `2017/04/24 1:11:15 pm GMT-6` |
| `9999/99/99 99:99:99.999+99` | 2 | 28 | `2018/10/19 11:23:59.121+00`; `2020/10/05 13:37:07.046+00`; `2020/10/02 08:12:15.934+00` |
| `99:99:99, 9 MMMM 9999` | 2 | 27 | `15:13:00, 4 January 2024`; `14:24:23, 8 August 2023`; `08:21:17, 9 August 2023` |
| `9/99/99 (z)` | 2 | 13 | `9/16/22 (MT)`; `1/18/20 (MT)`; `2/14/20 (MT)` |
| `9999-luku` | 2 | 11 | `1960-luku`; `1930-luku`; `1920-luku` |
| `9999/99/99 99:99:99 a z-9` | 2 | 9 | `2017/04/20 11:46:29 pm GMT-6`; `2017/04/22 11:42:56 pm GMT-6`; `2017/07/28 11:03:38 am GMT-4` |
| `99.9999.` | 1 | 14,647 | `10.2018.` |
| `9999_99` | 1 | 9,457 | `2014_08`; `2009_06`; `2014_11` |
| `MMM-MMMM99` | 1 | 3,972 | `Jan-mars24` |
| `9999z` | 1 | 3,213 | `1999z` |
| `9999Q9` | 1 | 2,809 | `1999Q1`; `2001Q2`; `2001Q3` |
| `9999T9` | 1 | 1,741 | `1999T1`; `2001T2`; `2001T3` |
| `99:99:99.999` | 1 | 1,662 | `00:01:26.888`; `00:02:34.986`; `00:03:45.086` |

### Rule B: cell content (robustness; never pooled with rule A)

Filter table (the analogue of the paper's filtering table; % of the candidate cells; the web's canonical share is 84.1%). The filter on four schema.org property names has no tabular analogue and removes nothing.

| | Common Crawl CSV | GitTables | data.europa.eu | opendata.swiss | All four frames |
|---|---:|---:|---:|---:|---:|
| Candidate cells | 9,854,747 | 988,257 | 591,393,091 | 131,709,254 | 733,945,349 |
| Canonical ISO 8601 | 4,714,334 (47.8) | 374,161 (37.9) | 397,864,812 (67.3) | 99,769,964 (75.8) | 502,723,271 (68.5) |
| Placeholder dates and epoch timestamps | 2,316 (0.0) | 565 (0.1) | 398,191 (0.1) | 38,064 (0.0) | 439,136 (0.1) |
| Datetime with surrounding text, URL or several dates | 1,364,049 (13.8) | 251,134 (25.4) | 17,716,699 (3.0) | 4,562,163 (3.5) | 23,894,045 (3.3) |
| Neither a date nor a time | 594,404 (6.0) | 29,612 (3.0) | 10,312,622 (1.7) | 2,169,387 (1.6) | 13,106,025 (1.8) |
| Near-canonical ISO 8601 | 358,581 (3.6) | 168,166 (17.0) | 30,945,909 (5.2) | 17,890,809 (13.6) | 49,363,465 (6.7) |
| Order-ambiguous numeric dates | 463,445 (4.7) | 38,240 (3.9) | 18,018,484 (3.0) | 515,161 (0.4) | 19,035,330 (2.6) |
| Unjudged (new format, no answer) | 248,381 (2.5) | 11,561 (1.2) | 1,732,805 (0.3) | 327,747 (0.2) | 2,320,494 (0.3) |
| Tabular pool | 2,109,237 (21.4) | 114,818 (11.6) | 114,403,569 (19.3) | 6,435,959 (4.9) | 123,063,583 (16.8) |

Coverage, % (unjudged counted as uncovered to unjudged counted as covered; 95% bootstrap interval over sources of each bound in brackets).

| Frame | Weighting | Format | Pattern | Family (named) | Sources | Largest source, share of the weighting |
|---|---|---|---|---|---:|---|
| Common Crawl CSV | equal weight per source | 74.7 to 77.6 [72.4–77.0; 75.2–79.7] | 81.1 to 84.0 [78.9–83.2; 81.9–85.9] | 96.9 to 99.8 [96.0–97.9; 99.6–100.0] | 1,190 | every source 1/1,190 (0.084%) |
| Common Crawl CSV | equal weight per column | 53.7 to 76.9 [35.1–73.4; 59.9–90.6] | 55.1 to 78.3 [36.8–74.7; 61.2–92.0] | 76.8 to 100.0 [62.7–88.6; 99.9–100.0] | 1,190 | ceqanet.opr.ca.gov, 14.4% of the columns |
| Common Crawl CSV | per cell occurrence | 54.7 to 65.2 [44.4–66.4; 54.7–76.9] | 67.4 to 78.0 [55.7–79.4; 67.4–88.1] | 89.4 to 100.0 [80.6–95.5; 99.8–100.0] | 1,190 | sdw-wsrest.ecb.europa.eu, 5.1% of the cells |
| GitTables | equal weight per source | 59.2 to 60.1 [53.9–64.4; 54.7–65.4] | 65.8 to 66.7 [60.3–70.7; 61.5–71.6] | 99.2 to 100.0 [98.0–100.0; 100.0–100.0] | 313 | every source 1/313 (0.32%) |
| GitTables | equal weight per column | 46.7 to 91.1 [20.2–88.0; 77.5–95.7] | 47.5 to 92.0 [20.7–89.3; 79.5–96.2] | 55.5 to 100.0 [26.2–99.3; 100.0–100.0] | 313 | one GitHub owner (name withheld), 43.0% of the columns |
| GitTables | per cell occurrence | 81.3 to 90.4 [58.2–93.0; 77.2–96.3] | 82.4 to 91.6 [59.7–94.0; 79.1–97.2] | 90.9 to 100.0 [73.2–99.8; 100.0–100.0] | 313 | one GitHub owner (name withheld), 34.8% of the cells |
| data.europa.eu | equal weight per source | 70.3 to 79.6 [66.0–74.8; 75.9–83.5] | 75.0 to 84.3 [70.7–79.4; 80.8–88.0] | 90.7 to 100.0 [87.5–93.5; 100.0–100.0] | 293 | every source 1/293 (0.34%) |
| data.europa.eu | equal weight per column | 66.6 to 86.8 [55.7–75.5; 78.9–92.6] | 72.3 to 92.5 [62.2–80.4; 87.4–96.1] | 79.8 to 100.0 [71.8–86.5; 100.0–100.0] | 293 | offenedaten.kdvz.nrw, 10.1% of the columns |
| data.europa.eu | per cell occurrence | 82.0 to 83.5 [55.7–95.6; 58.0–96.8] | 83.8 to 85.3 [59.7–96.1; 62.1–97.5] | 98.5 to 100.0 [96.3–99.4; 100.0–100.0] | 293 | bdap-opendata.rgs.mef.gov.it, 39.5% of the cells |
| opendata.swiss | equal weight per source | 55.9 to 69.2 [40.3–71.6; 55.1–82.9] | 58.3 to 71.6 [42.3–74.2; 56.8–85.6] | 86.7 to 100.0 [75.3–95.8; 100.0–100.0] | 28 | every source 1/28 (3.6%) |
| opendata.swiss | equal weight per column | 41.2 to 70.1 [27.2–55.2; 47.0–90.6] | 42.2 to 71.1 [28.0–56.8; 47.5–91.8] | 71.1 to 100.0 [55.1–85.8; 100.0–100.0] | 28 | bundesamt-fur-gesundheit-bag, 12.5% of the columns |
| opendata.swiss | per cell occurrence | 49.8 to 54.6 [15.4–85.3; 19.4–94.7] | 52.3 to 57.1 [15.9–88.4; 20.3–98.4] | 95.2 to 100.0 [81.9–99.1; 100.0–100.0] | 28 | bundesamt-fur-statistik-bfs, 32.4% of the cells |
| All four frames | equal weight per source | 71.0 to 74.8 [69.1–73.0; 73.0–76.6] | 77.2 to 80.9 [75.3–79.1; 79.2–82.6] | 96.2 to 99.9 [95.3–97.0; 99.7–100.0] | 1,824 | every source 1/1,824 (0.055%) |
| All four frames | equal weight per column | 58.1 to 82.6 [46.3–69.4; 73.4–89.7] | 61.3 to 85.7 [49.2–72.5; 76.4–92.5] | 75.5 to 100.0 [65.3–84.5; 100.0–100.0] | 1,824 | ceqanet.opr.ca.gov, 6.5% of the columns |
| All four frames | per cell occurrence | 79.7 to 81.6 [54.6–93.1; 56.9–94.9] | 81.8 to 83.7 [58.6–94.0; 61.3–95.7] | 98.1 to 100.0 [95.9–99.1; 100.0–100.0] | 1,824 | bdap-opendata.rgs.mef.gov.it, 36.5% of the cells |

Unjudged: 0.32% of the candidate cells, in 1,062,641 formats. Pool: 4,839 formats, 3,225 of them not in the web pool; 2,033 patterns not in the web pool.

Family mix (equal weight per source, pattern-covered values; 55 of the 100 families occur; rank correlation with the web shares 0.77).

| Family | Tabular, per source % | Tabular, per cell % | Web % |
|---|---:|---:|---:|
| numeric year last \| no time | 51.4 | 23.9 | 12.3 |
| partial date \| no time | 14.4 | 58.1 | 0.3 |
| partial date \| Latin \| no time | 11.3 | 4.3 | 0.4 |
| numeric year last \| 24h | 5.7 | 4.5 | 1.6 |
| name M-D-Y \| Latin \| no time | 3.6 | 0.0 | 21.5 |
| numeric Y-M-D \| no time | 3.0 | 0.4 | 4.6 |
| name D-M-Y \| Latin \| no time | 2.4 | 0.2 | 6.8 |
| name M-D-Y \| Latin \| weekday \| 24h \| zone | 1.5 | 0.0 | 0.8 |
| numeric Y-M-D \| 24h | 1.4 | 1.5 | 4.4 |
| numeric year last \| 12h | 1.1 | 0.2 | 5.3 |
| name M-D-Y \| Latin \| 12h | 0.7 | 0.0 | 0.8 |
| numeric Y-M-D \| 12h | 0.6 | 0.1 | 0.9 |
| name D-M-Y \| Latin \| 24h | 0.4 | 0.1 | 0.3 |
| name D-M-Y \| Latin \| weekday \| no time | 0.4 | 0.0 | 0.6 |
| name M-D-Y \| Latin \| weekday \| no time | 0.3 | 0.0 | 11.0 |

Residue: the 30 patterns not in the web pool that occur in the most sources, ties broken by occurrences (2,033 such patterns, 20,497,946 cells).

| Pattern | Sources | Occurrences | Examples |
|---|---:|---:|---|
| `9999.999` | 51 | 15,814 | `2003.200`; `2015.062`; `2013.021` |
| `999/9999` | 44 | 358,601 | `361/2000`; `168/1999`; `563/1991` |
| `MMMM-99-99` | 33 | 2,826 | `Jul-03-19`; `Jun-26-20`; `Jun-26-17` |
| `99999/9999` | 17 | 13,852 | `42438/2017`; `53684/2016`; `82062/2011` |
| `9999/999` | 15 | 56,517 | `2016/309`; `2016/262`; `2016/335` |
| `9999-Q9` | 12 | 2,830,984 | `2026-Q2`; `2026-Q1`; `2010-Q4` |
| `999999/9999` | 11 | 4,876 | `139916/2012`; `210817/2017`; `221875/2014` |
| `9999/99/99 99:99:99+99` | 10 | 142,006 | `2005/11/01 04:00:00+00`; `2011/03/23 04:00:00+00`; `2011/03/24 04:00:00+00` |
| `"99.99.9999` | 9 | 318 | `"23.11.2024`; `"22.03.2025`; `"13.12.2025` |
| `"9999"` | 7 | 723,498 | `"2016"`; `"2015"`; `"2017"` |
| `9999_99` | 7 | 3,876 | `2026_09`; `2026_06`; `2021_09` |
| `9999.999.9` | 7 | 219 | `2011.101.3`; `2011.101.4`; `2016.134.3` |
| `9999 Q9` | 6 | 9,381 | `2018 Q3`; `2018 Q4`; `2018 Q2` |
| `9999999/9999` | 6 | 509 | `0147742/2023`; `0011453/2020`; `1486476/2022` |
| `9999.99.999` | 5 | 180 | `2013.29.188`; `2020.85.100`; `2020.85.101` |
| `9999/99999` | 5 | 98 | `2018/10703`; `2018/13622`; `2020/00060` |
| `99A/9999` | 5 | 14 | `20A/2013`; `29A/2020`; `69A/2019` |
| `9999T9` | 4 | 904,459 | `1999T1`; `1999T2`; `1999T3` |
| `9999-M99` | 4 | 264,396 | `1991-M01`; `1991-M02`; `1991-M03` |
| `"99.99.9999 99:99"` | 4 | 24,195 | `"30.07.2016 11:42"`; `"29.07.2016 22:36"`; `"29.07.2016 22:37"` |
| `"99.99.9999 99:99 z"` | 4 | 17,155 | `"29.07.2016 20:36 UTC"`; `"29.07.2016 20:37 UTC"`; `"29.07.2016 20:40 UTC"` |
| `9999IT99RFOP999` | 4 | 678 | `2014IT16RFOP017`; `2014IT16RFOP013`; `2014IT16RFOP016` |
| `9999,9` | 4 | 639 | `2009,7`; `2010,8`; `2007,5` |
| `9999IT99M9OP999` | 4 | 445 | `2014IT05M2OP001`; `2014IT16M2OP006`; `2014IT16M2OP002` |
| `99999/99` | 4 | 167 | `22793/14`; `12664/14`; `23488/18` |
| `MMMM/99` | 4 | 62 | `JUN/20`; `JUL/20`; `MAIO/20` |
| `9999.9999999999` | 4 | 21 | `1940.9942004971`; `1960.3490023373`; `1963.1806818699` |
| `9999-99-99.99:99:99` | 3 | 9,081 | `2008-06-05.15:35:20`; `2008-04-02.02:45:06`; `2008-02-07.17:29:42` |
| `9999-S9` | 3 | 4,697 | `2023-S1`; `2023-S2`; `2024-S1` |
| `9999IT99SFOP999` | 3 | 837 | `2014IT05SFOP015`; `2014IT05SFOP004`; `2014IT05SFOP005` |

Rule B's pattern coverage, 77.2% to 80.9% with equal weight per source, is lower than rule A's, 91.5% to 92.5%. A rule on cell content also reaches columns of statistical period codes, which columns named as dates rarely hold, and by occurrences these codes lead rule B's residue: month codes such as `2005M01`, quarter codes such as `2026-Q2` and `1999T1`, and Czech quarter and week labels such as `1. čtvrtletí 2026` and `01. týden 2006`; these five patterns hold 12,207,970 of the residue's 20,497,946 cells (59.6%).

### The paper's scores under the tabular family mix (rule A)

No new inference: the per-family accuracies of the silver tier, weighted by the tabular pool's family shares (equal weight per source, 1,395 sources). Values whose pattern is not in the web pool are left out: 7.6% of a source's pool on average (0.8% of the cells). The mix of formats inside a family may differ between the web pool and the tabular pool; the per-family accuracies are those measured on web values.

95% bootstrap intervals in brackets (2,000 draws). A draw redraws, inside each family, the formats of the silver tier the per-family accuracies come from (the scorer's design; a language model keeps the strings outside the second-stage subsample) and, independently, the tabular sources; web and tabular weights use the same draw, so the change is paired. The web-weighted intervals repeat the paper's sampling design with one draw for all systems; they lie within 0.8 points of the paper's printed intervals.

| System | Both, web weights % | Both, tabular weights % | Change | ms per value |
|---|---:|---:|---:|---:|
| Claude Haiku 5.5, API | 99.3 [97.7, 99.8] | 99.1 [97.9, 99.6] | -0.2 [-1.3, +1.2] | 1,010 |
| Qwen3 4B, thinking on, vLLM 0.16 | 97.9 [95.9, 98.8] | 94.7 [92.0, 99.6] | -3.2 [-5.7, +2.3] | 7,750 |
| GPT-5.4 mini, API | 99.3 [97.9, 99.5] | 93.0 [88.0, 96.1] | -6.3 [-11.0, -2.9] | 1,030 |
| Qwen3 4B, thinking off, vLLM 0.16 | 97.3 [93.2, 98.2] | 92.7 [89.4, 97.9] | -4.6 [-7.5, +3.0] | 221 |
| dateparser 1.4.1, strict | 91.4 [88.0, 92.6] | 92.4 [87.8, 97.5] | +1.0 [-3.2, +7.4] | 16.3 |
| GPT-5.4 nano, API | 94.7 [90.7, 96.1] | 91.8 [86.2, 95.1] | -3.0 [-8.1, +1.9] | 1,060 |
| Qwen3 1.7B, thinking on, vLLM 0.16 | 94.0 [90.3, 95.9] | 89.6 [84.3, 97.9] | -4.4 [-9.3, +4.3] | 3,330 |
| Qwen3 14B, thinking off, vLLM 0.16 | 97.7 [94.4, 98.7] | 89.1 [84.4, 95.2] | -8.6 [-12.8, -2.2] | 718 |
| Llama 3.2 3B, vLLM 0.16 | 94.0 [90.2, 95.1] | 87.8 [82.4, 94.0] | -6.3 [-11.0, +0.7] | 113 |
| Gemma 3 4B, vLLM 0.16 | 94.0 [89.7, 95.4] | 87.7 [83.2, 92.3] | -6.3 [-9.9, -0.3] | 1,300 |
| Qwen3 0.6B, thinking on, vLLM 0.16 | 82.0 [76.2, 84.7] | 85.1 [73.6, 88.3] | +3.2 [-5.0, +7.6] | 1,240 |
| Phi-4 Mini, vLLM 0.16 | 93.3 [89.4, 97.4] | 83.8 [73.7, 96.1] | -9.5 [-16.5, +0.4] | 190 |
| chrono-node 2.10.1 | 71.3 [66.3, 76.1] | 80.6 [72.1, 85.5] | +9.3 [+1.8, +15.3] | 0.0293 |
| pandas 3.1.1 | 71.5 [66.8, 75.5] | 80.5 [75.0, 85.6] | +9.0 [+3.3, +15.2] | 0.22 |
| dateparser 1.4.1 | 75.8 [72.4, 77.1] | 80.5 [77.3, 83.0] | +4.7 [+1.6, +8.3] | 8.17 |
| SmolLM2 1.7B, vLLM 0.16 | 79.4 [76.0, 83.9] | 79.5 [72.5, 86.9] | +0.2 [-7.3, +7.5] | 103 |
| Qwen3 0.6B, thinking off, vLLM 0.16 | 84.4 [79.2, 86.9] | 78.6 [72.5, 83.2] | -5.8 [-10.7, -0.1] | 85.9 |
| pandas 3.1.1, dayfirst | 65.7 [62.4, 70.1] | 78.3 [73.0, 83.7] | +12.6 [+6.5, +18.0] | 0.22 |
| dateutil 2.9.0 | 71.1 [66.3, 73.0] | 77.6 [72.6, 81.6] | +6.5 [+2.7, +11.9] | 0.0264 |
| Falcon3 3B, vLLM 0.16 | 88.7 [83.4, 92.5] | 76.9 [66.1, 88.8] | -11.9 [-19.2, -1.9] | 1,310 |
| dateutil 2.9.0, fuzzy | 72.0 [67.9, 73.7] | 76.8 [73.8, 79.8] | +4.8 [+2.1, +9.0] | 0.0325 |
| Qwen3 1.7B, thinking off, vLLM 0.16 | 79.2 [71.6, 84.2] | 73.2 [62.2, 83.1] | -6.1 [-13.5, +2.2] | 709 |
| Llama 3.2 1B, vLLM 0.16 | 78.4 [74.6, 79.5] | 72.9 [68.1, 76.1] | -5.4 [-8.8, -1.7] | 59.5 |
| DataPrep 0.4.4 | 55.5 [49.2, 60.3] | 72.7 [67.3, 76.9] | +17.2 [+11.7, +23.3] | 19 |
| PostgreSQL 18.6, DMY | 78.1 [72.2, 81.1] | 72.4 [59.9, 81.1] | -5.8 [-15.1, +2.6] | 0.104 |
| Gemma 3 1B, vLLM 0.16 | 74.8 [68.9, 77.3] | 71.4 [66.0, 77.4] | -3.4 [-7.7, +4.3] | 68.1 |
| SUTime 4.5.7, doc. time | 58.9 [52.1, 64.4] | 67.9 [58.7, 76.9] | +9.0 [+1.5, +17.1] | 2.87 |
| SUTime 4.5.7 | 73.4 [66.5, 76.3] | 64.9 [55.5, 74.1] | -8.5 [-15.0, +0.2] | 2.82 |
| PostgreSQL 18.6, MDY | 78.5 [71.0, 81.2] | 61.6 [44.7, 71.1] | -16.9 [-27.3, -7.7] | 0.104 |
| OLMo 2 1B, vLLM 0.16 | 67.5 [58.9, 75.0] | 57.6 [41.7, 76.9] | -9.8 [-20.6, +5.1] | 51.8 |
| Polars 2.1.0 | 33.6 [27.8, 36.0] | 54.0 [40.2, 62.8] | +20.4 [+10.9, +28.7] | 0.0179 |
| Date.parse, Node 24 | 74.8 [67.9, 77.6] | 53.7 [37.2, 62.1] | -21.2 [-31.1, -13.1] | 0.000744 |
| Natty 0.13 | 62.9 [55.3, 66.0] | 45.7 [28.2, 55.6] | -17.2 [-28.3, -7.9] | 0.43 |
| fuzzydate 0.7.0 | 48.1 [42.4, 56.7] | 45.6 [29.6, 65.6] | -2.5 [-15.0, +11.6] |  |
| HeidelTime 2.2.1 | 56.6 [51.1, 62.9] | 44.5 [28.9, 64.2] | -12.1 [-23.2, +2.0] | 2.13 |
| DuckDB 1.4.4, TRY_CAST | 22.9 [16.9, 24.7] | 21.8 [14.6, 27.4] | -1.1 [-6.3, +5.9] | 0.257 |
| DuckDB 1.4.4, try_strptime | 19.1 [17.8, 20.4] | 20.1 [14.4, 25.7] | +1.1 [-4.5, +6.4] | 2.18 |
| java.time 21, 25 patterns | 18.9 [17.6, 20.2] | 20.0 [14.3, 25.6] | +1.1 [-4.4, +6.5] | 0.0804 |
| java.time 21, ISO | 16.0 [15.8, 16.2] | 17.8 [12.0, 23.3] | +1.7 [-3.9, +7.1] | 0.00987 |

Order: of the 741 pairs of systems, 103 change order between web and tabular weights; for 11 of them the 95% interval of the difference between the two systems excludes zero under both weightings, on opposite sides. Rank correlation of the two orders 0.88 [0.82, 0.92].
The supported changes with the widest margin: Date.parse, Node 24 leads DataPrep 0.4.4 by 19.3 [12.1, 24.4] points under web weights and trails it by 19.0 [9.4, 35.2] under tabular weights; PostgreSQL 18.6, MDY leads pandas 3.1.1, dayfirst by 12.7 [5.3, 15.4] points under web weights and trails it by 16.8 [7.5, 32.8] under tabular weights; Date.parse, Node 24 leads SUTime 4.5.7, doc. time by 15.9 [7.1, 21.4] points under web weights and trails it by 14.2 [3.0, 37.1] under tabular weights; Llama 3.2 1B, vLLM 0.16 leads pandas 3.1.1 by 6.9 [2.5, 10.6] points under web weights and trails it by 7.6 [1.9, 13.4] under tabular weights; Date.parse, Node 24 leads pandas 3.1.1, dayfirst by 9.1 [1.4, 12.3] points under web weights and trails it by 24.7 [15.4, 40.9] under tabular weights.

The paper's latency frontier under tabular weights: Date.parse, Node 24 (53.7%, 0.000744 ms); Polars 2.1.0 (54.0%, 0.0179 ms); chrono-node 2.10.1 (80.6%, 0.0293 ms); dateparser 1.4.1, strict (92.4%, 16.3 ms); Qwen3 4B, thinking off, vLLM 0.16 (92.7%, 221 ms); Claude Haiku 5.5, API (99.1%, 1,010 ms).
Entered: Polars 2.1.0; chrono-node 2.10.1. Left: PostgreSQL 18.6, MDY; Llama 3.2 3B, vLLM 0.16; Qwen3 14B, thinking off, vLLM 0.16.
Systems within 100 ms per value and at 99% Both or more under tabular weights: none. Best within the latency threshold: dateparser 1.4.1, strict (92.4%). Within 100 ms, no interval reaches 99%: the highest upper bound is 97.5% (dateparser 1.4.1, strict); 0 of the 2,000 draws have a system that meets both thresholds.

### Stop conditions

- pool below 100000: does not hold
- headline below 80: does not hold
- system meets both thresholds: does not hold
- bounds more than two points apart: does not hold
- reported, not a stop: largest source umweltanwendungen.schleswig-holstein.de holds 54.3% of the pool's cells; frontier membership changes.

## Order-ambiguous dates

The values the record filter removes (section 'Record filtering'), such as `03/04/2020` (3 April or 4 March), have no single reference and are not
scored. `ambiguous` measures what each rule-based configuration does with them: no answer, or a silent pick of one
reading, and which one. It is descriptive and apart from both tasks; no score of `score` depends on it.

```
messy-datetimes pool --scan 2024-12 --out pool/                       # the pool, from the released scan aggregates
messy-datetimes ambiguous --pool pool/ --out ambiguous/               # sample, twins, the 27 configurations, report
messy-datetimes ambiguous --pool pool/ --out ambiguous/ --systems pandas-null,polars-null    # a few (resumes)
messy-datetimes ambiguous --out ambiguous/ --report-only              # the report from the answers present
```

**Sample.** The frame is every record of an order-ambiguous string: the pool's strings the pool filter marks
order-ambiguous (`dm_ambiguous` in `build/pool_full.parquet`, in the retained forms, sentinels aside: 402,296 strings,
33,798,192 records, the 33.8m of section 'Record filtering'), and the bronze strings the scorer excludes as `order_ambiguous`
(13,048 strings, 717,857 records: a two-digit year read first, as `31/12/21`, or three numbers the pool filter did not
take for a date, as `2. 7. 2021`). 2,000 records are drawn uniformly at random with replacement (seed 20261124, in
`sample.json`), so every share is occurrence-weighted with no further weighting; each distinct string runs once and
carries its number of draws. Each string keeps its valid readings, Y-M-D, D-M-Y and M-D-Y under the scorer's
two-digit-year convention (`messy_datetimes.ambiguity`, the reading of `rules.ambiguous_order` and
`rules.ambiguous_triple`), a year written with two or four digits: `rules.ambiguous_order` also reads a one-digit
first field as a year, so the scorer excludes `6.6.23` (6 June 2023 either way, or 2006-06-23); here it has one
reading and is dropped (`sample.json`, `dropped`).

**Twin control.** No answer has three causes a rule-based parser does not tell apart: the value is ambiguous, holds no
complete date, or has a format the parser rejects. So each string gets one unambiguous twin per valid reading, digits
changed only: `25/04/2020` (only day first) and `03/25/2020` (only month first) for `03/04/2020`. Every field keeps
its digit count when it can (`twin_exact`: the twin shares the original's digit-masked format); a one-digit field is
widened (`1/2/2019` -> `25/2/2019`), and a two-digit year that could also be a day is moved above 31 (`25-07-32`).
Each twin has exactly one valid reading under the same rule. No answer with every twin rejected is *format rejected*;
no answer with a twin answered is *twin answered*, the only candidate for real ambiguity handling, listed case by case
in `cases_twin_answered.csv`.

**Strict runs.** Each configuration runs in strict mode (`runners.parsers.run_parser(strict=True)`): no answer only
for what the library documents as a failed parse (`python_parsers.parse_errors`; NULL, NaT, NaN, an empty match);
any other exception is a harness error and stops the run, nothing of it counted. The Node and JVM runners and the
DataPrep worker take it as `MESSY_DATETIMES_STRICT=1` / `-Dmessy.strict=true`. `run` and `score` keep the paper's
call (strict off), byte for byte. Each configuration's versions are checked against the registry before its answers
are kept. Python warnings, MySQL warnings and PostgreSQL notices are kept per value (`warnings.csv`).

**Classes**, per configuration and string, each share record-weighted with a 95% percentile interval from 2,000
bootstrap replicates over the sampled records (`summary.csv`): *picked, no warning*, D-M-Y, M-D-Y or Y-M-D (the
answer's date is that reading, given without warning: a reading, not an error, as the string cannot settle the order;
the order-ambiguous table of an earlier version of the paper; the CSV keeps the keys `silent_*`); *misread* (an answer that is no valid
reading, as DuckDB's `04/05/11` -> year 0004); *no answer, format rejected*; *no answer, twin answered*. The date of
an answer is read in the parser's own frame, never converted to UTC first. The dateutil sweeps share the rows of
`dateutil` and `dateutil` fuzzy as in the paper (they answer every string and twin alike), and SQLite's two
configurations share a row (identical answers).

Outputs: `sample.jsonl`, `sample.json`, `answers/<configuration>.jsonl` (+ `.meta.json`), `results.csv` (one row per
configuration and string, with the answers on the string and its twins, the class, the records and `twin_exact`),
`summary.csv`, `summary.json`, `table.tex` (a draft table), `cases_twin_answered.csv`, `misreads.csv`,
`warnings.csv`.

Run of 19 November 2026 (mtec-mkt-gpu01, the paper's runtimes; 1,054 distinct strings, 1,999 of the 2,000 records,
2,798 inputs with the twins; 573 strings, 1,473 records, with exact twins), shares of the 1,999 records (%):

| Configuration | D-M-Y | M-D-Y | Y-M-D | Misread | No answer, format rejected | No answer, twin answered |
|---|---:|---:|---:|---:|---:|---:|
| dateutil 2.9.0, fuzzy | 1.4 | 98.3 | 0.0 | 0.0 | 0.4 | 0.0 |
| dateparser 1.4.1 | 1.8 | 97.8 | 0.0 | 0.3 | 0.2 | 0.0 |
| dateparser 1.4.1, strict | 1.8 | 97.8 | 0.0 | 0.3 | 0.2 | 0.0 |
| dateutil 2.9.0 | 1.3 | 97.1 | 0.0 | 0.0 | 1.6 | 0.0 |
| pandas 3.1.1 | 1.3 | 97.1 | 0.0 | 0.1 | 1.6 | 0.0 |
| PostgreSQL 18.6, DMY | 98.3 | 0.0 | 0.0 | 0.0 | 1.7 | 0.0 |
| pandas 3.1.1, dayfirst | 98.3 | 0.0 | 0.0 | 0.0 | 1.7 | 0.0 |
| PostgreSQL 18.6, MDY | 0.0 | 97.0 | 0.0 | 0.0 | 3.0 | 0.0 |
| chrono-node 2.10.1 | 1.5 | 94.5 | 0.0 | 3.1 | 0.5 | 0.5 |
| SUTime 4.5.7, doc. time | 9.6 | 86.1 | 0.0 | 0.1 | 4.2 | 0.0 |
| DataPrep 0.4.4 | 1.3 | 94.1 | 0.0 | 0.1 | 4.6 | 0.0 |
| Date.parse, Node 24 | 0.0 | 94.1 | 0.0 | 0.1 | 4.7 | 1.2 |
| SUTime 4.5.7 | 8.0 | 85.8 | 0.0 | 0.0 | 6.2 | 0.0 |
| Natty 0.13 | 0.0 | 89.3 | 0.0 | 10.7 | 0.0 | 0.0 |
| Polars 2.1.0 | 70.6 | 0.0 | 0.0 | 0.0 | 29.4 | 0.0 |
| HeidelTime 2.2.1 | 8.0 | 32.0 | 0.0 | 1.9 | 56.2 | 1.9 |
| fuzzydate 0.7.0 | 7.8 | 30.0 | 0.0 | 0.0 | 62.3 | 0.0 |
| MySQL 8.4.11, CAST | 0.0 | 0.0 | 1.9 | 5.7 | 92.4 | 0.0 |
| MySQL 8.4.11, CAST, strict | 0.0 | 0.0 | 1.7 | 5.7 | 92.6 | 0.0 |
| DuckDB 1.4.4, TRY_CAST | 0.0 | 0.0 | 0.0 | 0.8 | 99.2 | 0.0 |
| DuckDB 1.4.4, try_strptime | 0.0 | 0.0 | 0.0 | 0.4 | 99.6 | 0.0 |
| SQLite 3.54.1, datetime() (both configurations) | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 |
| java.time 21, 25 patterns | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 |
| java.time 21, ISO | 0.0 | 0.0 | 0.0 | 0.0 | 100.0 | 0.0 |

**Page language.** A string's language tag (the pool's `lang`: the most common tag among its occurrences) settles a
convention as in the paper's earlier order-ambiguity run: `en-US` month first, a language written day first (de, fr,
es, it, pt, ru, pl, nl, ..., en-GB, en-AU, en-IN) day first, any other tag none. Of the 33,483,073 pool records whose
day and month are ambiguous, 54.6% sit on pages with a settled convention, 87.1% of those on day-first pages (whole
pool, no sampling; the sample: 928 of its 1,054 draws with a settled convention, 88.0%). The nine configurations that read month first by
default (dateutil, its fuzzy mode, dateparser and its strict mode, Date.parse, chrono-node, PostgreSQL MDY, pandas,
DataPrep) answer month first on 98.7-100% of the records on day-first pages: wrong, and without a signal, on 86.9-88.0%
of all records with a settled convention (95% bootstrap intervals within 84.8-89.9%). Scripts and results:
`page_convention/` beside the outputs (`lang_draws.py` reproduces the draw with each record's tag and checks it
against `sample.jsonl`).

**Language models** (`--model`, version 1.0.14). The same strings and twins, one value per request, under the prompt
`direct1_conv_ambiguous`: the conventions prompt of the paper (`direct1_conv`) plus one sentence, "If the string does
not settle which number is the day, which the month and which the year, answer AMBIGUOUS." The reply is read as the
paper reads it (`runners.llm.final_answer`); a reply that gives a date is a date loaded, even if it also calls the value
ambiguous (counted as hedged; none was). Classes (`ambiguity.classify_model_answer`): picked without warning D-M-Y, M-D-Y, Y-M-D,
misread, AMBIGUOUS, NONE. The twins are the control: a twin has one reading, so AMBIGUOUS there is a false alarm.

```
messy-datetimes ambiguous --out ambiguous/ --model claude-haiku-5.5
messy-datetimes ambiguous --out ambiguous/ --model gpt-5.4-mini
messy-datetimes ambiguous --out ambiguous/ --model qwen3-4b --reasoning off --model-name Qwen/Qwen3-4B --base-url http://127.0.0.1:8000/v1
```

Run of 20 November 2026 (Claude and GPT through the vendors' realtime APIs, default reasoning; Qwen3 4B under vLLM
0.16, fp16, greedy, on one RTX 6000 Ada), shares of the 1,999 records (%), every request answered:

| Model | D-M-Y | M-D-Y | Y-M-D | Misread | AMBIGUOUS | NONE | Twins: AMBIGUOUS | Day-first pages: M-D-Y |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Claude Haiku 5.5 | 2.4 | 0.7 | 0.0 | 0.1 | 96.9 | 0.0 | 0.4 | 0.0 |
| GPT-5.4 mini | 10.5 | 20.1 | 0.1 | 0.1 | 69.2 | 0.1 | 2.8 | 1.5 |
| Qwen3 4B, thinking off | 51.6 | 39.0 | 0.0 | 0.0 | 7.7 | 1.7 | 3.7 | 18.9 |

Twins: the share of the twin records answered AMBIGUOUS (each twin weighted by its string's draws over its number of
twins). Day-first pages: as the paper's column, the share read month first among the 519 records on pages whose tag
writes at least 98% of its visible dates day first (`proxy_validation/day_first_pages.py 98 llm_results.csv
llm_summary.json llm`). Outputs: `answers/llm/`, `llm_results.csv`, `llm_summary.csv`, `llm_summary.json`,
`llm_table.tex`.

**Recheck.** `tests/test_ambiguous_recheck.py` recomputes the results without the code under test: it calls each
configuration directly as the registry documents it (own PostgreSQL and MySQL servers, `recheck_node.js`,
`RecheckJvm.java`, `RecheckHeidel.java`), derives the readings afresh, and asserts the answer, its date and the class.
On a stratified sample (`recheck_ambiguous/cases.jsonl`: every class each configuration was given, 285 cases) and on
every row of `results.csv` (`build_cases.py --all`, 28,458 rows), all agree; the versions match the paper's main results table. It found the
one-digit year that the first run read as a year (`2.7.11` -> 2002-07-11; `6.6.23` is now dropped, having one
reading) and DuckDB's BC answers dated without their era. A second run reproduced every one of the 75,546 answers the
two runs share.

```
MESSY_DATETIMES_RECHECK=1 pytest tests/test_ambiguous_recheck.py                     # the stratified sample
python tests/recheck_ambiguous/build_cases.py ambiguous/ cases_all.jsonl --all
MESSY_DATETIMES_RECHECK=1 MESSY_DATETIMES_RECHECK_CASES=cases_all.jsonl pytest tests/test_ambiguous_recheck.py
```

## The column tier: a parser written per column

The column-level systems read k values of a column, produce a format or a parser once, and then read the column's
held-out strings. The pool records no page or host, so a column is drawn from the pool: m = 1, 2, 3 or 10 formats,
within one family or across families, up to 1,000 prompt strings and 100 held-out strings.

```
messy-datetimes columns                                                        # the paper's tier, seed 20261101 (28 MB)
messy-datetimes columns --redraw                                               # its cells drawn from the released bronze
messy-datetimes generate --tier columns_seed20261101.jsonl.gz --system claude-haiku-5.5 --host API --out functions
messy-datetimes run --system induction:functions/claude-haiku-5.5 --tier columns_seed20261101.jsonl.gz --workers 12
messy-datetimes infer --system duckdb --tier columns_seed20261101.jsonl.gz     # also polars, pandas, pandas-utc,
                                                                               # lubridate, hi-dateinfer, dateparser-strict
messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers answers_duckdb_columns.jsonl --boot 2000
messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers <answers> --on prompt   # the fitted k values
messy-datetimes score --tier columns_seed20261101.jsonl.gz --answers paper                   # the paper's answers (1.0.17)
```

The paper's tier was drawn on the bronze tier of 2026-11-01; the released bronze has changed since, and a draw from it
gives 685 of the 1,080 columns. `columns` therefore writes the paper's tier as released (`messy_datetimes_columns.jsonl.gz`,
checked against its SHA-256), and draws from the released bronze with `--redraw` or with other cells, columns or seed.
`pandas` fills a time without a date with the day it runs, so its answers on those strings change from day to day.

`score` on a column tier applies the rule of the other tiers to a string that names a zone abbreviation with more than
one UTC offset (CDT, CST, IST, PST) and no numeric offset: the label's time under any of these offsets is correct
(1.0.16; before, the column tier compared with the label's offset alone, which moved one cell of the paper's column
table by 0.1: dateparser in strict mode, ten formats within a family, 88.5 to 88.6).

A system that reads one value at a time (`run --system <any> --tier columns_seed20261101.jsonl.gz`) is scored on the
column tier too (1.0.17): its answer to a string stands at every k its column enters.

`generate` sends the k values and the conventions, never a label; the reply's function runs in a sandbox (standard
library only, 2 s per call) and is repaired once on an exception. `infer` runs single-threaded. The image pins pandas
3.1.1 as for the per-value parsers; the paper's column runs of 2026-11-02 used pandas 3.1.0.

## The contamination check

WDC is web data a language model may have been trained on. Each parsing string of a first draw of the family sample
(5,193 strings, 5,082 scored) is rewritten with another date in exactly its own surface form, so that
`Sunday, June 25, 2023 - 04:26` becomes `Monday, April 21, 2031 - 04:26`. The rewrite draws a random date (1995 to 2034)
and was not checked against the pool when it was made: 311 rewritten strings are in the bronze tier (one of them in
silver, none in gold), so they were published, and 27.6% of the score weight sits on them. Since 1.0.18 their rows are
left out of both samples, which leaves 4,771 scored strings; `--all` keeps them
(`src/messy_datetimes/data/contamination_in_benchmark.json`, made by `tools/make_contamination_overlap.py`). Whether a
rewritten string was published outside this benchmark is not known. The two samples are the tiers
`contamination-original` and `contamination-rewritten` (benchmark/, the same ids: a row and its rewrite pair by id);
a rewritten string carries the first reader's reading of it as its label and the original string as `orig_input`.
`contamination` scores a system's answers on both, as `score` scores a tier, on the parsing task:

```
messy-datetimes contamination --answers paper                      # the paper's 31 systems
messy-datetimes contamination --answers paper --all                # the 311 published rewrites kept
messy-datetimes run --system dateparser-null --tier contamination-original --out orig.jsonl
messy-datetimes run --system dateparser-null --tier contamination-rewritten --out rewr.jsonl
messy-datetimes contamination --original orig.jsonl --rewritten rewr.jsonl
```

The paper's answers on both samples ship in benchmark/ (`messy_datetimes_answers_contamination_*.jsonl.gz`), the
systems of its contamination check: the rule-based parsers, a control whose accuracy the rewrite should not move (at
most 1.4 points; 1.1 with `--all`), and the language models, among them the four strongest (at most 0.8 points, the
worst drop 0.1; 0.5 with `--all`). chrono-node and Natty
answer with the inferred-hour adapters, as on silver. The scores apply the zone-abbreviation rule of every other tier;
the paper's own scorer, run without it on all the rows (`--all`), differs by at most 0.05 points (dateparser).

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

`timings/` (this directory) holds the per-value timings behind the paper's latency figure and tables (parsers on one core, open models on one GPU, API round trips, the cascades and the column-level systems),
the timing harness and the hardware record (section 'Hardware and cost').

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
