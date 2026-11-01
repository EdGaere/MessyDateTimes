#!/bin/bash
# run_timing_wdc.sh: per-value latency of the 17 configurations on the WDC strings (family + skeleton samples, shuffled),
# one worker, one value at a time, on mtec-mkt-gpu01 (the machine of the language models and cascades), pinned to one core -- as run_timing.sh, on the benchmark's own strings
cd /local/home/gaeree/dtbench/timing_wdc
J=/local/home/gaeree/opt/jdk-21.0.12.1+1/bin/java; D=/local/home/gaeree/opt/datetime-parsers
CPL="classes:$D/classes:$(ls $D/lib/*.jar | tr "\n" ":")"; CPH="classes:$D/classes:$(ls $D/lib-heideltime/*.jar | tr "\n" ":")"
PY=/local/home/gaeree/.virtualenvs/dtbench-py/bin/python; DP=/local/home/gaeree/.virtualenvs/dtbench-dataprep/bin/python
export PATH=/local/home/gaeree/.nvm/versions/node/v24.19.0/bin:$PATH NODE_PATH=/local/home/gaeree/dtbench/node/node_modules
export TZ=Europe/Zurich
OUT=timing.jsonl; : > $OUT; W=1; R=1000
{ echo "{\"event\": \"env\", \"host\": \"$(hostname)\", \"cpu\": \"$(lscpu | sed -n "s/Model name: *//p")\", \"logical_cpus\": $(nproc), \"strings\": \"WDC family + skeleton samples\"}"; } >> $OUT
st() { echo "$(date +%T) $*" >> timing.status; }
for p in dateutil-null dateutil-fuzzy dateutil-best_effort dateutil-best_effort_fuzzy dateparser-null fuzzydate-null duckdb-try_cast duckdb-strptime; do
  st "py $p"; $PY bench_py.py time $p --workers $W --per-rep $R >> $OUT 2>>timing.err
done
for p in chrononode-null jsdate-null; do st "node $p"; node bench_node.js time $p $W $R >> $OUT 2>>timing.err; done
for p in javatime-iso javatime-formats natty-null sutime-nodct sutime-dct; do
  st "jvm $p"; $J -Xmx24g -cp "$CPL" ParserBench time $p pool.b64 $W $R >> $OUT 2>>timing.err
done
st "jvm heideltime-nodct"; $J -Xmx24g -Dheideltime.config=$D/config.props -cp "$CPH" ParserBench time heideltime-nodct pool.b64 $W $R >> $OUT 2>>timing.err
st "dataprep"; $DP bench_dataprep.py time --workers $W --per-rep $R 2>/dev/null | tr "\r" "\n" | grep "^{" >> $OUT
st "py fuzzydate-null (pool without non-ASCII spaces: its Rust core panics on them)"; $PY bench_py.py time fuzzydate-null --workers $W --per-rep $R --pool-file pool_fd.jsonl >> $OUT 2>>timing.err
st DONE
