// recheck_node.js (2026-11-19, claude): the two Node configurations called directly, as the registry documents them, for
// test_ambiguous_recheck.py; independent of runners/node_parsers.js. Reads lines "config<TAB>base64(value)" on stdin,
// writes one line per input: the answer's local fields "YYYY-MM-DDTHH:MM:SS", or "" for no answer. Run with
// TZ=Europe/Zurich (the run's zone): both answer an instant whose fields are read in local time.
const chrono = require("chrono-node");
const REF = new Date(process.env.RECHECK_NOW || "2026-10-18T09:00:00+02:00");
const pad = (n, w = 2) => String(n).padStart(w, "0");
const local = (d) => `${pad(d.getFullYear(), 4)}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
const lines = require("fs").readFileSync(0, "utf8").split("\n").filter((l) => l.length);
const out = [];
for (const line of lines) {
  const [config, b64] = line.split("\t");
  const s = Buffer.from(b64, "base64").toString("utf8");
  let answer = "";
  if (config === "jsdate-null") {
    const d = new Date(s);                       // the call: new Date(s); Invalid Date is no answer
    if (!isNaN(d.getTime())) answer = local(d);
  } else if (config === "chrononode-null") {
    const r = chrono.parse(s, REF);              // the call: chrono.parse(s, now)[0].start
    if (r.length) answer = local(r[0].start.date());
  } else {
    throw new Error("unknown config " + config);
  }
  out.push(answer);
}
process.stdout.write(out.join("\n") + "\n");
