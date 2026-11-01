#!/bin/bash
# run_wild.sh: all 17 bench configurations (the 15 of Table 2 + the two dateutil best_effort variants)
# on the wdc.full sample (fullfam: family, fullskel: skeleton), on gpu01. Paths as in run_timing.sh.
cd /local/home/gaeree/dtbench
J=/local/home/gaeree/opt/jdk-21.0.12.1+1/bin/java; D=/local/home/gaeree/opt/datetime-parsers
CPL="classes:$D/classes:$(ls $D/lib/*.jar | tr "\n" ":")"; CPH="classes:$D/classes:$(ls $D/lib-heideltime/*.jar | tr "\n" ":")"
PY=/local/home/gaeree/.virtualenvs/dtbench-py/bin/python; DP=/local/home/gaeree/.virtualenvs/dtbench-dataprep/bin/python
export PATH=/local/home/gaeree/.nvm/versions/node/v24.19.0/bin:$PATH NODE_PATH=/local/home/gaeree/dtbench/node/node_modules
export TZ=Europe/Zurich
W=fullfam; st() { echo "$(date +%T) $*" >> $W/status; }
: > $W/status
for p in dateutil-null dateutil-fuzzy dateutil-best_effort dateutil-best_effort_fuzzy dateparser-null fuzzydate-null duckdb-try_cast duckdb-strptime; do
  st "py $p"; $PY $W/wild_py.py $p > $W/pred_$p.jsonl 2>>$W/err
done
st "dataprep"; $DP $W/wild_py.py dataprep-null 2>>$W/err | tr "\r" "\n" | grep "^{" > $W/pred_dataprep-null.jsonl
for p in chrononode-null jsdate-null; do
  st "node $p"; node $W/wild_node.js $p > $W/pred_$p.jsonl 2>>$W/err
done
for p in javatime-iso javatime-formats natty-null sutime-nodct sutime-dct; do
  st "jvm $p"; $J -Xmx24g -cp "$CPL" ParserBench gate $p $W/wild.b64 $W/wild.refms $W/out_$p.txt 2>>$W/err
done
st "jvm heideltime-nodct"; $J -Xmx24g -Dheideltime.config=$D/config.props -cp "$CPH" ParserBench gate heideltime-nodct $W/wild.b64 $W/wild.refms $W/out_heideltime-nodct.txt 2>>$W/err
st DONE
