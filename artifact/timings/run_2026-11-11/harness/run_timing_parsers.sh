#!/bin/bash
# run_timing_parsers.sh: Step 4 (2026-11-11), the rule-based part of the one timing run on mtec-mkt-gpu01. The 18
# configurations of run_timing_wdc_mkt.sh (dateparser-strict now in the loop) and the five of Step 2, each one worker,
# one value at a time, 1,000 strings x 10 repetitions, the whole script pinned to one core:
#     cd ~/step4_timing && nohup taskset -c 8 bash run_timing_parsers.sh > parsers.log 2>&1 &
S=$HOME/step4_timing; cd /local/home/gaeree/dtbench/timing_wdc
J=/local/home/gaeree/opt/jdk-21.0.12.1+1/bin/java; D=/local/home/gaeree/opt/datetime-parsers
CPL="classes:$D/classes:$(ls $D/lib/*.jar | tr "\n" ":")"; CPH="classes:$D/classes:$(ls $D/lib-heideltime/*.jar | tr "\n" ":")"
PY=/local/home/gaeree/.virtualenvs/dtbench-py/bin/python; DP=/local/home/gaeree/.virtualenvs/dtbench-dataprep/bin/python
export PATH=/local/home/gaeree/.nvm/versions/node/v24.19.0/bin:$PATH NODE_PATH=/local/home/gaeree/dtbench/node/node_modules
export TZ=Europe/Zurich
OUT=$S/timing_wdc.jsonl; ERR=$S/timing.err; : > $OUT; : > $ERR; W=1; R=1000
{ echo "{\"event\": \"env\", \"host\": \"$(hostname)\", \"cpu\": \"$(lscpu | sed -n "s/Model name: *//p")\", \"logical_cpus\": $(nproc), \"strings\": \"WDC family + skeleton samples\", \"date\": \"$(date -Is)\", \"loadavg\": \"$(cut -d' ' -f1-3 /proc/loadavg)\"}"; } >> $OUT
st() { echo "$(date +%T) $*" >> $S/timing.status; }
for p in dateutil-null dateutil-fuzzy dateutil-best_effort dateutil-best_effort_fuzzy dateparser-null dateparser-strict duckdb-try_cast duckdb-strptime; do
  st "py $p"; $PY bench_py.py time $p --workers $W --per-rep $R >> $OUT 2>>$ERR
done
for p in chrononode-null jsdate-null; do st "node $p"; node bench_node.js time $p $W $R >> $OUT 2>>$ERR; done
for p in javatime-iso javatime-formats natty-null sutime-nodct sutime-dct; do
  st "jvm $p"; $J -Xmx24g -cp "$CPL" ParserBench time $p pool.b64 $W $R >> $OUT 2>>$ERR
done
st "jvm heideltime-nodct"; $J -Xmx24g -Dheideltime.config=$D/config.props -cp "$CPH" ParserBench time heideltime-nodct pool.b64 $W $R >> $OUT 2>>$ERR
st "dataprep"; $DP bench_dataprep.py time --workers $W --per-rep $R 2>/dev/null | tr "\r" "\n" | grep "^{" >> $OUT
st "py fuzzydate-null (pool without non-ASCII spaces: its Rust core panics on them)"; $PY bench_py.py time fuzzydate-null --workers $W --per-rep $R --pool-file pool_fd.jsonl >> $OUT 2>>$ERR
# ---- Step 2 configurations: session time zone UTC; PostgreSQL 18 from conda-forge, cluster in the home directory ----
E=$S/mm/root/envs/s4; export TZ=UTC
PGD=$S/pgdata; [ -d $PGD ] || $E/bin/initdb -D $PGD -U postgres -A trust > $S/initdb.log 2>&1
$E/bin/pg_ctl -D $PGD -o "-c listen_addresses=127.0.0.1 -c port=54329 -c unix_socket_directories=$S" -l $S/pg.log -w start >> $S/initdb.log 2>&1
export PGHOST=127.0.0.1 PGPORT=54329 PGUSER=postgres PGDATABASE=postgres
for p in postgres-mdy postgres-dmy pandas-null pandas-dayfirst polars-null; do
  st "step2 $p"; (cd $S && $E/bin/python bench_step2.py $p --pool-file /local/home/gaeree/dtbench/timing_wdc/pool.jsonl) >> $OUT 2>>$ERR
done
$E/bin/pg_ctl -D $PGD -w stop >> $S/initdb.log 2>&1
st DONE
