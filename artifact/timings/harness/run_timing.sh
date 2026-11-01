#!/bin/bash
# run_timing.sh: time all 17 Table 2 configurations on gpu01, one at a time (nothing else running)
cd /local/home/gaeree/dtbench
J=/local/home/gaeree/opt/jdk-21.0.12.1+1/bin/java; D=/local/home/gaeree/opt/datetime-parsers
CPL="classes:$D/classes:$(ls $D/lib/*.jar | tr "\n" ":")"; CPH="classes:$D/classes:$(ls $D/lib-heideltime/*.jar | tr "\n" ":")"
PY=/local/home/gaeree/.virtualenvs/dtbench-py/bin/python; DP=/local/home/gaeree/.virtualenvs/dtbench-dataprep/bin/python
export PATH=/local/home/gaeree/.nvm/versions/node/v24.19.0/bin:$PATH NODE_PATH=/local/home/gaeree/dtbench/node/node_modules
N=$(nproc); OUT=timing.jsonl; : > $OUT
{ echo "{\"event\": \"env\", \"host\": \"$(hostname)\", \"cpu\": \"$(lscpu | sed -n "s/Model name: *//p")\", \"logical_cpus\": $N, \"governor\": \"$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)\", \"java\": \"$($J -version 2>&1 | head -1 | tr -d "\"")\", \"node\": \"$(node --version)\", \"python\": \"$($PY -V)\"}"; } >> $OUT
st() { echo "$(date +%T) $*" >> timing.status; }
for W in 1 $N; do
  [ $W = 1 ] && R=1000 || R=6000
  for p in dateutil-null dateutil-fuzzy dateutil-best_effort dateutil-best_effort_fuzzy dateparser-null fuzzydate-null duckdb-try_cast duckdb-strptime; do
    st "py $p w=$W"; $PY bench_py.py time $p --workers $W --per-rep $R >> $OUT 2>>timing.err
  done
  for p in duckdb-try_cast duckdb-strptime; do
    st "py $p column threads=$W"; $PY bench_py.py time $p --workers $W --per-rep $R --column >> $OUT 2>>timing.err
  done
  for p in chrononode-null jsdate-null; do
    st "node $p w=$W"; node bench_node.js time $p $W $R >> $OUT 2>>timing.err
  done
  for p in javatime-iso javatime-formats natty-null sutime-nodct sutime-dct; do
    st "jvm $p w=$W"; $J -Xmx24g -cp "$CPL" ParserBench time $p pool.b64 $W $R >> $OUT 2>>timing.err
  done
  st "jvm heideltime-nodct w=$W"; $J -Xmx24g -Dheideltime.config=$D/config.props -cp "$CPH" ParserBench time heideltime-nodct pool.b64 $W $R >> $OUT 2>>timing.err
  st "dataprep w=$W"; $DP bench_dataprep.py time --workers $W --per-rep $R 2>/dev/null | tr "\r" "\n" | grep "^{" >> $OUT
done
st DONE
