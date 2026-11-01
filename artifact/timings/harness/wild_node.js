// wild_node.js: run the Node parsers of Table 2 on the WDC full-harvest samples (stratified 5,000 + proportional draw).
// make() is bench_node.js's as committed in the paper repo (local fields formatted, the 2026-10-04 fix),
// with the same fixed reference "now" for every call.
//
//   cd ~/dtbench && node fullfam/wild_node.js <parser> > fullfam/pred_<parser>.jsonl
'use strict';
const fs = require('fs');

function make(parser) {
  const p = n => String(n).padStart(2, '0');
  const local = d => String(d.getFullYear()).padStart(4, '0') + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) +
    'T' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
  if (parser === 'chrononode-null') {
    const chrono = require('chrono-node');
    return (s, ref) => {
      const d = ref === undefined ? chrono.parseDate(s) : chrono.parseDate(s, ref);
      return d ? local(d) : null;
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

const parser = process.argv[2];
const f = make(parser);
const ref = new Date(parseInt(fs.readFileSync('fullfam/wild.refms', 'utf8').split('\n')[0]));
const rows = fs.readFileSync('fullfam/wild_inputs.jsonl', 'utf8').trim().split('\n').map(JSON.parse);
for (const r of rows) {
  let pred = null;
  try { pred = f(r.input, ref); } catch (e) { pred = null; }
  console.log(JSON.stringify({ parser, row_id: r.row_id, prediction: pred }));
}
