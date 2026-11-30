# Latency: the measurements, the harness and the hardware

The latency of every system in the paper (the latency figure, the main results table, the cascade table; section
'Latency, cost and hardware') comes from the timing run in `run_2026-11-11/` (since 1.0.10) and, for the systems and
prompts added or changed after it, from three later runs on the same machine under the same protocol: `run_2026-11-13/`,
`run_2026-11-18/` and `run_2026-11-26/`. `src/messy_datetimes/data/paper_timing.json` holds the resulting mean per
system, which `score --main-table` and `cascade --answers paper` print (`tools/make_paper_timing.py`). Latency is the time one value takes, end to end, from
submitting a string to receiving the answer, with one value in flight at a time (batch size 1); the paper reports the
mean, for a language model without the first request of a run (`latency_ms_mean_warm`).

## Files

| File | What it holds |
|---|---|
| `run_2026-11-11/parsers_latency.jsonl` | **the paper's parser latencies**: 23 configurations (the 18 below and PostgreSQL 18.6 under both DateStyles, pandas 3.1.1 default and dayfirst, Polars 2.1.0), one worker pinned to one core of mtec-mkt-gpu01, 1,000 warm-up strings, then 10 repetitions of 1,000 WDC strings each, one value at a time; one line per repetition, `ms_per_string` is its mean, and the paper reports the mean of the ten. `event` lines record the host, its load before the run and the versions; the five new configurations ran with the session time zone UTC, the others with `TZ=Europe/Zurich` |
| `run_2026-11-11/models_timing.json` | **the paper's model latencies**: 20 realtime runs, 200 strings each, one at a time: every prompt shown in the paper's tables, timed itself. Open models on one RTX 6000 Ada (card 1) under vLLM 0.16, one model loaded at a time; the proprietary models as the API round trip |
| `run_2026-11-11/network_probe.json` | 20 requests without an API key to each vendor, on a new and on a kept connection |
| `run_2026-11-11/load_before.txt`, `timing.status`, `models.status` | the host's load and the two cards before the run; start and exit of each timed system |
| `run_2026-11-11/repeats.md`, `repeats.json` | three repeated runs of each proprietary model on the silver tier, with the prompt of its row in the paper's tables, scored like the stored run (parsing, abstention, both; mean, minimum and maximum). Not in the paper. State of 1.0.11: Claude Haiku 5.5 and GPT-5.4 mini are complete; GPT-5.4 nano has one run of three (the two other batches were still in progress at OpenAI). In that run OpenAI failed 190 of the 10,730 batch requests (HTTP 500): the answers were paired again by request id (`harness/realign_nano.py`) and the failed requests sent again (`harness/refill_nano.py`) |
| `run_2026-11-11/harness/` | the scripts of that run (the parser harness itself is `harness/`, unchanged) |
| `run_2026-11-13/timing_e5.jsonl` | chrono-node and Natty again, with the adapters that return the date alone where the hour is inferred: these repetitions replace those of 2026-11-11 |
| `run_2026-11-13/timing_review.json` | the language models' prompts selected on the second-stage subsample that the run of 2026-11-11 did not time, and Qwen3 14B (200 strings each, one request in flight) |
| `run_2026-11-18/` | MySQL and SQLite (`timing_step5.jsonl`, `bench_step5.py`), and PostgreSQL MDY again as the check of the host (`timing_pg_check.jsonl`) |
| `run_2026-11-26/` | fuzzydate (`timing_fuzzydate_20261126.jsonl`, `bench_fuzzydate.py`: a Rust panic is caught as no answer, as in the accuracy run), and dateparser strict again as the check of the host |
| `cascade/timing_check.json` | the cascades timed end to end on 200 strings: the ratio of a model's latency on the routed strings to its mean, which the composed latencies use |
| `columns/` | the column-level systems: the generation of the parsers (`generation_cost.json`), the written parsers and dateparser per value (`parsers_and_dateparser.json`), the inferrers (`inferrers.json`), dateparser strict under the silver protocol on both tiers (`dateparser_strict_protocol.jsonl`) |
| `parsers_latency_mkt.jsonl` | an earlier run (October 2026), not used in the paper since 1.0.10: 17 configurations, one worker pinned to one core of mtec-mkt-gpu01, 1,000 warm-up strings, then 10 repetitions of 1,000 WDC strings each, one value at a time; one line per repetition (`ms_per_string`); the first line records the machine |
| `parsers_latency_mkt_dateparser_strict.jsonl` | the 18th configuration, `dateparser-strict`, timed the same way on 2026-10-24 |
| `parsers_latency_gpu01.jsonl` | the same protocol on mtec-mis-gpu01 (2026-10-19), not used in the paper |
| `parsers_throughput_gpu01.jsonl` | the October 3 throughput runs on mtec-mis-gpu01 (synthetic pool; 1 and 32 workers; DuckDB also one vectorised query per column), not used in the paper |
| `models_timing.json` | the language models, earlier runs: `mode: realtime` entries are latency runs not used in the paper since 1.0.10 (200 strings each, one at a time, `latency_ms_p50` is the median; open models on one RTX 6000 Ada under vLLM 0.16, the proprietary models as the API round trip); `mode: batch` entries are the accuracy runs (128 requests in flight, throughput only) |
| `harness/` | the scripts that produced them (below) and the timing pool |

In the run of 2026-11-11 `fuzzydate-null` has no latency: its Rust core panics on some strings of the pool and the
timing run aborts. It was timed on 2026-11-26 with the panic caught as no answer.

## Harness

| Script | Role |
|---|---|
| `harness/run_timing_wdc_mkt.sh` | the paper's latency run: every parser configuration, one worker, `TZ=Europe/Zurich`, on mtec-mkt-gpu01 under a one-core CPU affinity (`logical_cpus: 1` in the record) |
| `harness/bench_py.py` | the Python parsers (`time` mode: warm-up, then repetitions; `gate` mode: replays the paper's synthetic benchmark and checks the predictions are identical) |
| `harness/bench_node.js` | chrono-node and `Date` (Node 24) |
| `harness/ParserBench.java` | the JVM parsers (java.time, Natty, SUTime, HeidelTime) through the authors' server classes (`src/messy_datetimes/runners/*Server.java`) |
| `harness/bench_dataprep.py` | DataPrep 0.4.4, in its own Python 3.10 environment |
| `harness/run_timing.sh`, `harness/gate_jvm.py` | the October 3 throughput runs and the JVM gate |
| `harness/pool.jsonl` | the 16,514 strings timed: the family and skeleton samples, shuffled; the JVM harness reads it base64-encoded, one line per string (`pool.b64`) |
| `harness/run_wild.sh`, `harness/wild_py.py`, `harness/wild_node.js`, `harness/run_strict.sh` | the accuracy runs of the 18 configurations on the family sample (silver), the source of the paper's parser answers: a fixed reference time 2026-10-18T07:00:00Z for every value, `TZ=Europe/Zurich` |

`messy-datetimes run` is the same per-value call with the same settings: it times each value inside the parser's
runtime and writes the answers that `score` reads (`ms` per row); `--warmup` runs a warm-up first. The timings above
are the paper's record and are not re-measured by it.

    # pool.b64 from pool.jsonl, for ParserBench
    python3 -c "import base64,json,sys; [print(base64.b64encode(json.loads(l)['input'].encode()).decode()) for l in open('pool.jsonl')]" > pool.b64

## Hardware

| Role | Machine | Hardware | Software |
|---|---|---|---|
| Latency: parsers, open models, API round trips | mtec-mkt-gpu01 (Zurich, Switzerland) | AMD EPYC 7313P, 16 cores, 251 GB; 2x NVIDIA RTX 6000 Ada (48 GB), driver 550.163.01, CUDA 12.4 | Ubuntu 22.04.5, kernel 5.15.0; parsers on one core; open models on one card (card 1 in the run of 2026-11-11), vLLM 0.16, greedy decoding |
| Parsers' accuracy runs (the answers scored) | mtec-mis-gpu01 | 2x Intel Xeon E5-2620 v4 (8 cores each), 62 GB | Ubuntu 22.04.5, kernel 6.8.0 |
| Scoring | mtec-mis-gpu02 | 2x Intel Xeon Gold 6242 (16 cores each), 187 GB | Ubuntu |

Runtimes of the parser runs: CPython 3.12 (dateparser 1.4.1, python-dateutil 2.9.0.post0, fuzzy-date 0.7.0, duckdb
1.4.4), CPython 3.10.12 for DataPrep 0.4.4, Node 24.19.0 (chrono-node 2.10.1), Java 21 (Temurin 21.0.12.1+1; Natty 0.13,
Stanford CoreNLP 4.5.7 for SUTime, HeidelTime 2.2.1 standalone with CoreNLP 3.9.2). `messy-datetimes parsers --show
<configuration>` lists each call and its options.

From mtec-mkt-gpu01, a request sent without an API key comes back with an error after a median of 153 ms at Anthropic
and 152 ms at OpenAI (20 tries on a kept connection, 2026-11-11; 191 and 193 ms on a new connection): roughly the network's share of an API call.
