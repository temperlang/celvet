// Times reading JavaScript's own values into Celvet, for scripts/bench_host.py.
//
//     node --expose-gc --preserve-symlinks host.js DOCS
//
// The same phases as ../py/host.py, with JSON.stringify, parseJson,
// celFromJson, JSON.parse, a walk with celStringMap, and celFromHostJson.

import { readFileSync } from "node:fs";
import { parseJson } from "@temperlang/std/json";
import {
  CelDouble, CelList, CelProgram, CelString, celBool, celFromHostJson, celFromJson, celNull, celStringMap,
} from "celvet";

// A value as celFromJson gives it, by the generated API alone.
function stringMap(x) {
  if (typeof x === "string") return new CelString(x);
  if (typeof x === "boolean") return celBool(x);
  if (typeof x === "number") return new CelDouble(x);
  if (x === null) return celNull;
  if (Array.isArray(x)) return new CelList(x.map(stringMap));
  const m = new Map();
  for (const k of Object.keys(x)) m.set(k, stringMap(x[k]));
  return celStringMap(m);
}

// Median µs per op, after 0.3 s of warmup.
function measure(op, budget = 0.6, samples = 7) {
  let count = 0;
  let start = performance.now();
  let elapsed;
  for (;;) {
    op();
    count += 1;
    elapsed = (performance.now() - start) / 1000;
    if (elapsed >= 0.3 && count >= 2) break;
  }
  const inner = Math.max(1, Math.round(budget / samples / (elapsed / count)));
  const times = [];
  for (let s = 0; s < samples; s++) {
    globalThis.gc?.();
    start = performance.now();
    for (let i = 0; i < inner; i++) op();
    times.push((performance.now() - start) / 1000 / inner);
  }
  times.sort((a, b) => a - b);
  return times[samples >> 1] * 1e6;
}

const docs = JSON.parse(readFileSync(process.argv[2], "utf8"));
for (const d of docs) {
  const doc = d.doc;
  const text = JSON.stringify(doc);
  const tree = parseJson(text);
  const out = (phase, us) => console.log(JSON.stringify({ doc: d.name, phase, us }));
  out("dumps", measure(() => JSON.stringify(doc)));
  out("parse", measure(() => parseJson(text)));
  out("from_json", measure(() => celFromJson(tree)));
  out("loads", measure(() => JSON.parse(text)));
  out("string_map", measure(() => stringMap(doc)));
  out("host", measure(() => celFromHostJson(doc)));
  const value = celFromHostJson(doc);
  for (const r of d.rules) {
    const program = CelProgram.compile(r.expr);
    for (const v of [celFromJson(tree), stringMap(doc), value]) {
      const result = String(program.evaluate(new Map([["object", v]])));
      if (result !== "true") throw new Error(`${d.name} ${r.name}: ${result}`);
    }
    out(`eval:${r.name}`, measure(() => program.evaluate(new Map([["object", value]]))));
  }
}
