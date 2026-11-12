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
| Claude Haiku 5.5 | 99.5 [97.1, 100.0] | 99.1 [98.4, 99.8] | 97.3 [96.7, 100.0] | 96.2 [84.9, 97.9] |
| GPT-5.4 mini | 99.8 [97.8, 99.9] | 99.6 [98.9, 99.9] | 99.7 [98.2, 99.9] | 95.4 [84.4, 98.0] |
| GPT-5.4 nano | 99.4 [97.2, 99.8] | 99.5 [98.8, 99.7] | 94.5 [86.5, 97.8] | 34.0 [22.4, 37.5] |
| Qwen3 4B | 98.8 [94.9, 99.3] | 98.8 [98.0, 99.4] | 88.6 [82.5, 96.5] | 43.7 [28.4, 47.2] |
| dateparser, strict → Claude | 98.8 [94.5, 99.7] | 99.3 [98.4, 99.6] | 96.1 [94.6, 97.6] | 70.4 [67.3, 84.8] |
| dateparser | 89.3 [83.1, 91.8] | 92.7 [91.2, 93.8] | 69.9 [59.2, 76.8] | 50.4 [48.0, 58.7] |
| *Abstention* | | | | |
| Claude Haiku 5.5 | 99.6 [99.5, 99.7] | 99.5 [99.4, 99.6] | 99.6 [99.5, 99.7] | 33.2 [22.3, 40.0] |
| GPT-5.4 mini | 92.8 [47.4, 98.2] | 95.7 [80.9, 97.6] | 99.1 [99.0, 99.2] | 22.9 [19.1, 28.9] |
| GPT-5.4 nano | 55.0 [9.2, 71.4] | 69.5 [41.4, 77.6] | 20.0 [0.7, 93.2] | 20.0 [16.5, 25.8] |
| Qwen3 4B | 95.4 [80.6, 97.8] | 92.0 [75.1, 95.9] | 96.1 [64.9, 97.3] | 0.4 [0.0, 3.4] |
| dateparser, strict → Claude | 99.9 [99.5, 100.0] | 99.5 [98.3, 99.9] | 99.8 [99.6, 99.9] | 99.0 [92.1, 100.0] |
| dateparser | 0.4 [0.2, 1.0] | 1.2 [0.6, 2.6] | 2.7 [0.3, 79.1] | 83.0 [66.2, 93.6] |
<!-- label-origin:end -->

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
