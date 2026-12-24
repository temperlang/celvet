// Runs other JavaScript CEL libraries over Celvet's copy of CEL's
// conformance suite, to compare pass counts (not part of the timing):
//
//     node --preserve-symlinks conformance.js [SUITE ...]
//
// Default: the core suites, without extensions or protobuf messages.
// Only cases Celvet runs count (skipped ones are left out for everyone),
// and only unchecked: each library parses and evaluates, the way
// bench.js times them. A case passes when the library gives the
// expected value (compared as data, read by Celvet from the suite's
// text) or, where the suite expects an error, gives any error. Each
// binding, a CEL literal in the JSON, is evaluated by the library
// itself, so it gets its own values. Prints a table, then each
// library's failures to stderr with `-v`.

import { readFileSync } from "node:fs";
import { celEnv, isCelError, isCelList, isCelMap, isCelType, isCelUint, parse as bufParse, plan as bufPlan } from "@bufbuild/cel";
import { Environment } from "@marcbachmann/cel-js";
import {
  CelBool, CelBytes, CelDouble, CelDuration, CelEnv, CelError, CelInt, CelList, CelMap, CelNull, CelProgram, CelString,
  CelTimestamp, CelType, CelUint,
} from "celvet";

const CORE = [
  "basic", "comparisons", "conversions", "fields", "fp_math", "integer_math", "lists", "logic", "macros",
  "namespace", "parse", "plumbing", "string", "timestamps", "type_deduction",
];

// Values as comparable text: kind, then value; maps with sorted keys.
const hex = (bytes) => Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
const double = (d) => `double:${Object.is(d, -0) ? "-0" : String(d)}`;
const time = (kind, seconds, nanos) => `${kind}:${BigInt(seconds)}.${String(nanos).padStart(9, "0")}`;
const map = (entries) => `{${entries.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([k, v]) => `${k}: ${v}`).join(", ")}}`;

function celvetText(v) {
  if (v instanceof CelNull) return "null";
  if (v instanceof CelBool) return `bool:${v.value}`;
  if (v instanceof CelInt) return `int:${v.value}`;
  if (v instanceof CelUint) return `uint:${BigInt.asUintN(64, BigInt(v.bits))}`;
  if (v instanceof CelDouble) return double(v.value);
  if (v instanceof CelString) return JSON.stringify(v.value);
  if (v instanceof CelBytes) return `bytes:${hex(v.bytes)}`;
  if (v instanceof CelList) return `[${v.items.map(celvetText).join(", ")}]`;
  if (v instanceof CelMap) return map(v.keys.map((k, i) => [celvetText(k), celvetText(v.values[i])]));
  if (v instanceof CelType) return `type:${v.name}`;
  if (v instanceof CelTimestamp) return time("timestamp", v.seconds, v.nanos);
  if (v instanceof CelDuration) return time("duration", v.seconds, v.nanos);
  return `<${v?.constructor?.name}>`;
}

// Shared by both: plain JavaScript values.
function plainText(v, more) {
  if (v === null) return "null";
  if (typeof v === "boolean") return `bool:${v}`;
  if (typeof v === "bigint") return `int:${v}`;
  if (typeof v === "number") return double(v);
  if (typeof v === "string") return JSON.stringify(v);
  if (v instanceof Uint8Array) return `bytes:${hex(v)}`;
  return more(v);
}

function bufText(v) {
  return plainText(v, (v) => {
    if (isCelUint(v)) return `uint:${v.value}`;
    if (isCelList(v)) return `[${Array.from(v, bufText).join(", ")}]`;
    if (isCelMap(v)) return map(Array.from(v.entries(), ([k, x]) => [bufText(k), bufText(x)]));
    if (isCelType(v)) return `type:${v.name}`;
    const name = v?.$typeName ?? v?.desc?.typeName;
    if (name === "google.protobuf.Timestamp") return time("timestamp", v.seconds ?? v.message.seconds, v.nanos ?? v.message.nanos);
    if (name === "google.protobuf.Duration") return time("duration", v.seconds ?? v.message.seconds, v.nanos ?? v.message.nanos);
    return `<${v?.constructor?.name}>`;
  });
}

function marcText(v) {
  return plainText(v, (v) => {
    const kind = v?.constructor?.name;
    if (kind === "UnsignedInt") return `uint:${v.value}`;
    if (Array.isArray(v)) return `[${v.map(marcText).join(", ")}]`;
    if (v instanceof Map) return map(Array.from(v.entries(), ([k, x]) => [marcText(k), marcText(x)]));
    if (kind === "Type") return `type:${v.name}`;
    if (v instanceof Date) {
      const ms = BigInt(v.getTime());
      const seconds = ms >= 0n ? ms / 1000n : -((-ms + 999n) / 1000n);
      return time("timestamp", seconds, Number(ms - seconds * 1000n) * 1e6);
    }
    if (kind === "Duration") return time("duration", v.seconds, v.nanos);
    if (kind === "Object") return map(Object.entries(v).map(([k, x]) => [JSON.stringify(k), marcText(x)]));
    return `<${kind}>`;
  });
}

// Marc Bachmann's cel-js as in bench.js: mixed list and map literals
// allowed, and variables undeclared, as the suite's unchecked cases are.
const marcEnv = new Environment({ homogeneousAggregateLiterals: false, unlistedVariablesAreDyn: true });

// Each library: evaluate(source, container, bindings) gives a value or
// throws.
const libraries = {
  // Celvet itself, as a check of this runner: it passes every case.
  celvet: {
    evaluate(source, container, bindings) {
      const vars = new Map();
      for (const [name, literal] of Object.entries(bindings)) vars.set(name, CelProgram.compile(literal).evaluate(new Map()));
      const result = CelProgram.compile(source, CelEnv.new({ container })).evaluate(vars);
      if (result instanceof CelError) throw new Error(result.message);
      return result;
    },
    text: celvetText,
  },
  "@bufbuild/cel": {
    evaluate(source, container, bindings) {
      const env = celEnv({ namespace: container || undefined });
      const vars = {};
      for (const [name, literal] of Object.entries(bindings)) vars[name] = this.run(celEnv(), literal, {});
      return this.run(env, source, vars);
    },
    run(env, source, vars) {
      const result = bufPlan(env, bufParse(source))(vars);
      if (isCelError(result)) throw result;
      return result;
    },
    text: bufText,
  },
  "@marcbachmann/cel-js": {
    evaluate(source, container, bindings) {
      if (container) throw new Error("no containers");
      const vars = {};
      for (const [name, literal] of Object.entries(bindings)) vars[name] = marcEnv.parse(literal)({});
      return marcEnv.parse(source)(vars);
    },
    text: marcText,
  },
};

const args = process.argv.slice(2);
const verbose = args.includes("-v");
const suites = args.filter((a) => a !== "-v");
const dir = new URL("../../tests/conformance/", import.meta.url);
const rows = [];
const totals = Object.fromEntries(Object.keys(libraries).map((name) => [name, 0]));
let all = 0;
for (const suite of suites.length ? suites : CORE) {
  const { cases } = JSON.parse(readFileSync(new URL(`${suite}.json`, dir), "utf8"));
  const run = cases.filter((c) => !c.skip && c.check !== "check_only" && ("value" in c.expect || "error" in c.expect));
  const passed = Object.fromEntries(Object.keys(libraries).map((name) => [name, 0]));
  for (const c of run) {
    const want = "value" in c.expect ? celvetText(CelProgram.compile(c.expect.value).evaluate(new Map())) : null;
    for (const [name, lib] of Object.entries(libraries)) {
      let got;
      try {
        got = lib.text(lib.evaluate(c.expr, c.container, c.bindings));
      } catch (error) {
        got = `error: ${error?.message}`.replace(/\s+/g, " ").slice(0, 120);
      }
      const ok = want === null ? got.startsWith("error: ") : got === want;
      if (ok) passed[name] += 1;
      else if (verbose) process.stderr.write(`${name}\t${suite}/${c.name}\t${c.expr}\twant ${want ?? "error"}\tgot ${got}\n`);
    }
  }
  rows.push([suite, run.length, ...Object.values(passed)]);
  all += run.length;
  for (const name of Object.keys(libraries)) totals[name] += passed[name];
}
console.log(`| Suite | Cases | ${Object.keys(libraries).join(" | ")} |`);
console.log(`|---|---:|${"---:|".repeat(Object.keys(libraries).length)}`);
for (const row of rows) console.log(`| ${row.join(" | ")} |`);
console.log(`| **all** | ${all} | ${Object.values(totals).join(" | ")} |`);
