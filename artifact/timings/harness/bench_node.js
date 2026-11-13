// bench_node.js: gate and time the Node parsers of Table 2 on their native call, on gpu01.
//
// chrononode-null : chrono.parseDate(s), local fields formatted (phd/models/models/chrononode/model.py)
//                   (toISOString() until 2026-10-04; the timings in timing.jsonl predate the change)
// jsdate-null     : new Date(s), local fields formatted     (phd/models/models/jsdate/model.py)
//
//   node bench_node.js gate <parser>
//   node bench_node.js time <parser> <workers> <per_rep>     (10 reps, 1,000 warm-up)
//
// All cores: worker_threads, one parser per thread, the repetition's strings split evenly.
//
// edward | 2026-10-03
'use strict';
const fs = require('fs');
const { Worker, isMainThread, parentPort, workerData } = require('worker_threads');
const { performance } = require('perf_hooks');

function make(parser) {
  const p = n => String(n).padStart(2, '0');
  const local = d => String(d.getFullYear()).padStart(4, '0') + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
    'T' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  if (parser === 'chrononode-null') {
    const chrono = require('chrono-node');
    return (s, ref) => {
      // the date alone where the hour is implied, not read (2026-11-13; as runners/node_parsers.js)
      const res = ref === undefined ? chrono.parse(s) : chrono.parse(s, ref);
      if (res.length === 0) return null;
      const d = res[0].start.date();
      return res[0].start.isCertain('hour') ? local(d) : local(d).slice(0, 10);
    };
  }
  if (parser === 'jsdate-null') {
    return (s) => {
      const d = new Date(s);
      return isNaN(d.getTime()) ? null : local(d);
    };
  }
  throw new Error(parser);
}

if (!isMainThread) {
  const f = make(workerData.parser);
  parentPort.on('message', (xs) => {
    const out = new Array(xs.length);
    for (let i = 0; i < xs.length; i++) out[i] = f(xs[i]);
    parentPort.postMessage(out.length);
  });
} else {
  const [mode, parser, workersArg, perRepArg] = process.argv.slice(2);
  if (mode === 'gate') {
    const f = make(parser);
    const rows = fs.readFileSync('gate.jsonl', 'utf8').trim().split('\n').map(JSON.parse);
    let same = 0; const diffs = [];
    const stored = {};
    for (let k = 1; k <= 10; k++) {
      JSON.parse(fs.readFileSync(`vldb-translation-roster-1-10-${k}/translation/${parser}/all_results.json`, 'utf8'))
        .forEach((r, i) => { stored[`${k}|${i + 1}`] = r; });
    }
    for (const r of rows) {
      const s = stored[`${r.run}|${r.obs}`];
      if (s.input !== r.input) throw new Error('input mismatch');
      const ref = new Date(s.dt);   // recorded local time of the observation (process TZ = Europe/Zurich)
      const got = f(r.input, ref);
      const ok = got === s.prediction;
      same += ok;
      if (!ok && diffs.length < 5) diffs.push({ run: r.run, obs: r.obs, input: r.input, table2: s.prediction, bench: got });
    }
    console.log(JSON.stringify({ parser, instances: rows.length, identical: same, diffs }));
  } else {
    const workers = parseInt(workersArg), perRep = parseInt(perRepArg), reps = 10, warmup = 1000;
    const pool = fs.readFileSync('pool.jsonl', 'utf8').trim().split('\n').map(l => JSON.parse(l).input);
    const w = pool.slice(0, warmup), timed = pool.slice(warmup);
    (async () => {
      if (workers === 1) {
        const f = make(parser);
        for (const s of w) f(s);
        for (let rep = 0; rep < reps; rep++) {
          const xs = timed.slice(rep * perRep, (rep + 1) * perRep);
          const t0 = performance.now();
          for (const s of xs) f(s);
          emit(rep, xs.length, (performance.now() - t0) / 1000);
        }
        return;
      }
      const ws = Array.from({ length: workers }, () => new Worker(__filename, { workerData: { parser } }));
      const run = (xs) => {
        const n = Math.ceil(xs.length / workers);
        return Promise.all(ws.map((wk, i) => new Promise(res => { wk.once('message', res); wk.postMessage(xs.slice(i * n, (i + 1) * n)); })));
      };
      await run(w);
      for (let rep = 0; rep < reps; rep++) {
        const xs = timed.slice(rep * perRep, (rep + 1) * perRep);
        const t0 = performance.now();
        await run(xs);
        emit(rep, xs.length, (performance.now() - t0) / 1000);
      }
      ws.forEach(wk => wk.terminate());
    })();
    function emit(rep, n, secs) {
      console.log(JSON.stringify({ parser, runtime: 'node', workers, batch: 'row', rep: rep + 1, strings: n, total_s: secs,
        strings_per_s: n / secs, ms_per_string: 1000 * secs / n }));
    }
  }
}
