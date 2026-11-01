# Latency: the measurements, the harness and the hardware

The latency of every system in the paper (Figure 1, the latency column of Tables 7 and 8; Section 4.4) comes from the
files here. Latency is the time one value takes, end to end, from submitting a string to receiving the answer, with
one value in flight at a time (batch size 1); we report the median.

## Files

| File | What it holds |
|---|---|
| `parsers_latency_mkt.jsonl` | **the paper's parser latencies**: 17 configurations, one worker pinned to one core of mtec-mkt-gpu01, 1,000 warm-up strings, then 10 repetitions of 1,000 WDC strings each, one value at a time; one line per repetition (`ms_per_string`); the first line records the machine |
| `parsers_latency_mkt_dateparser_strict.jsonl` | the 18th configuration, `dateparser-strict`, timed the same way on 2026-10-24 |
| `parsers_latency_gpu01.jsonl` | the same protocol on mtec-mis-gpu01 (2026-10-19), not used in the paper |
| `parsers_throughput_gpu01.jsonl` | the October 3 throughput runs on mtec-mis-gpu01 (synthetic pool; 1 and 32 workers; DuckDB also one vectorised query per column), not used in the paper |
| `models_timing.json` | the language models: `mode: realtime` entries are the latency runs (200 strings each, one at a time, `latency_ms_p50` is the median; open models on one RTX 6000 Ada under vLLM 0.16, the proprietary models as the API round trip); `mode: batch` entries are the accuracy runs (128 requests in flight, throughput only) |
| `harness/` | the scripts that produced them (below) and the timing pool |

`fuzzydate-null` has no latency (`--` in the tables): its Rust core panics on some strings of the pool and the timing
run aborts, also on a pool without the non-ASCII spaces that trigger it.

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
| Latency: parsers, open models, API round trips | mtec-mkt-gpu01 (Zurich, Switzerland) | AMD EPYC 7313P, 16 cores, 251 GB; 2x NVIDIA RTX 6000 Ada (48 GB), driver 550.163.01, CUDA 12.4 | Ubuntu 22.04.5, kernel 5.15.0; parsers on one core; open models on card 0, vLLM 0.16, greedy decoding |
| Parsers' accuracy runs (the answers scored) | mtec-mis-gpu01 | 2x Intel Xeon E5-2620 v4 (8 cores each), 62 GB | Ubuntu 22.04.5, kernel 6.8.0 |
| Scoring | mtec-mis-gpu02 | 2x Intel Xeon Gold 6242 (16 cores each), 187 GB | Ubuntu |

Runtimes of the parser runs: CPython 3.12 (dateparser 1.4.1, python-dateutil 2.9.0.post0, fuzzy-date 0.7.0, duckdb
1.4.4), CPython 3.10.12 for DataPrep 0.4.4, Node 24.19.0 (chrono-node 2.10.1), Java 21 (Temurin 21.0.12.1+1; Natty 0.13,
Stanford CoreNLP 4.5.7 for SUTime, HeidelTime 2.2.1 standalone with CoreNLP 3.9.2). `messy-datetimes parsers --show
<configuration>` lists each call and its options.

From mtec-mkt-gpu01, a request sent without an API key comes back with an error after a median of 146 ms at Anthropic
and 154 ms at OpenAI (20 tries, 2026-11-01): roughly the network's share of an API call.
