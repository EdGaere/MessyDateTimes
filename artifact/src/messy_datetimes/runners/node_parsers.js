// node_parsers.js: the Node parser configurations, one value at a time, each timed (the run verb's Node back end).
//
// chrononode-null : chrono.parse(s, now)[0].start, its local fields formatted; the date alone where the hour is
//                   implied, not read (isCertain('hour') false) (chrono-node 2.10.1)
// jsdate-null     : new Date(s), its local fields formatted (Node 24)
//
// Both return an instant; its components are read back in the machine's local time (TZ), so the answers are naive
// local datetimes and the scorer re-attaches the run's zone when the reference has one (meta local_zone). The calls
// are those of the paper's runs (wild_node.js, the timing harness's bench_node.js).
//
//   TZ=Europe/Zurich node node_parsers.js <config> <now in ms since the epoch> < inputs.jsonl > answers.jsonl
//   stdin one {"input": s} per line; stdout one {"answer": iso or null, "ms": float} per line, in order
//
// MESSY_DATETIMES_STRICT=1 (the ambiguous verb): neither library throws on a value it cannot read (chrono returns no
// result, Date an invalid date), so an exception is a harness error: it is not caught, and the process exits non-zero.
'use strict';
const readline = require('readline');

function make(config) {
  const p = n => String(n).padStart(2, '0');
  const local = d => String(d.getFullYear()).padStart(4, '0') + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
    'T' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  if (config === 'chrononode-null') {
    const chrono = require('chrono-node');
    // chrono.parseDate(s, ref) is chrono.parse(s, ref)[0].start.date(). The start component answers
    // isCertain('hour'): false where chrono filled the hour in (noon) and did not read it. There the adapter returns
    // the date alone (2026-11-13).
    return (s, ref) => {
      const res = ref === undefined ? chrono.parse(s) : chrono.parse(s, ref);
      if (res.length === 0) return null;
      const d = res[0].start.date();
      return res[0].start.isCertain('hour') ? local(d) : local(d).slice(0, 10);
    };
  }
  if (config === 'jsdate-null') {
    return (s) => {
      const d = new Date(s);
      return isNaN(d.getTime()) ? null : local(d);
    };
  }
  throw new Error('not a Node parser configuration: ' + config);
}

const [config, nowArg] = process.argv.slice(2);
const STRICT = process.env.MESSY_DATETIMES_STRICT === '1';
const f = make(config);
const ref = nowArg ? new Date(parseInt(nowArg, 10)) : undefined;
const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on('line', (line) => {
  if (!line.trim()) return;
  const s = JSON.parse(line).input;
  const t0 = process.hrtime.bigint();
  let answer = null;
  if (STRICT) { answer = f(s, ref); } else { try { answer = f(s, ref); } catch (e) { answer = null; } }
  const ms = Number(process.hrtime.bigint() - t0) / 1e6;
  process.stdout.write(JSON.stringify({ answer, ms }) + '\n');
});
