// Times CEL implementations in JavaScript, for scripts/bench.py.
//
//     node --expose-gc --preserve-symlinks bench.js check WORKLOADS
//     node --expose-gc --preserve-symlinks bench.js time PLAN WORKLOADS
//     node --preserve-symlinks bench.js mem LIBRARY WORKLOADS COPIES
//
// See ../README.md for the formats and what each task does.

import { readFileSync } from "node:fs";
import { celEnv, celUint, isCelError, isCelList, isCelMap, isCelUint, parse as bufParse, plan as bufPlan } from "@bufbuild/cel";
import { Environment } from "@marcbachmann/cel-js";
import * as celJs from "cel-js";
import {
  CelBool, CelBytes, CelDouble, CelInt, CelList, CelMap, CelNull, CelProgram, CelString, CelUint, typeName,
} from "celvet";

// Celvet evaluates each workload's variables literal, for every library.
function celvetVariables(literal) {
  const values = CelProgram.compile(literal).evaluate(new Map());
  return new Map(values.keys.map((key, i) => [key.value, values.values[i]]));
}

// Values as text, the same in every worker (see ../README.md).
const showDouble = (x) => {
  const text = String(x);
  return /[.eIN]/.test(text) ? text : `${text}.0`;
};
const showBytes = (bytes) => `b"${[...bytes].map((b) => (b & 255).toString(16).padStart(2, "0")).join("")}"`;
const showEntries = (entries, show) => `{${entries.map(([k, v]) => `${show(k)}: ${show(v)}`).join(", ")}}`;

function celvetLibrary() {
  const show = (value) => {
    if (value instanceof CelNull) return "null";
    if (value instanceof CelBool || value instanceof CelInt) return String(value.value);
    // A uint's 64 bits, held in a signed bigint.
    if (value instanceof CelUint) return `${BigInt.asUintN(64, BigInt(value.bits))}u`;
    if (value instanceof CelDouble) return showDouble(value.value);
    if (value instanceof CelString) return JSON.stringify(value.value);
    if (value instanceof CelBytes) return showBytes(value.bytes);
    if (value instanceof CelList) return `[${value.items.map(show).join(", ")}]`;
    if (value instanceof CelMap) return showEntries(value.keys.map((k, i) => [k, value.values[i]]), show);
    return `<${typeName(value)}>`;
  };
  return {
    compile: (source) => CelProgram.compile(source),
    variables: celvetVariables,
    evaluate: (program, vars) => program.evaluate(vars),
    show,
  };
}

// Celvet's values as plain data: objects for maps with string keys,
// ints as numbers for cel-js or as bigints for the others, uints as each
// library has them, bytes as Uint8Array, and null. Other kinds aren't
// needed by the workloads.
function plain(value, int, uint) {
  if (value instanceof CelNull) return null;
  if (value instanceof CelInt) return int(value.value);
  if (value instanceof CelUint) return uint(BigInt.asUintN(64, BigInt(value.bits)));
  if (value instanceof CelBytes) return Uint8Array.from(value.bytes);
  if (value instanceof CelList) return value.items.map((item) => plain(item, int, uint));
  if (value instanceof CelMap) {
    return Object.fromEntries(value.keys.map((key, i) => [key.value, plain(value.values[i], int, uint)]));
  }
  return value.value;
}

function plainVariables(literal, int, uint = int) {
  const vars = {};
  for (const [name, value] of celvetVariables(literal)) vars[name] = plain(value, int, uint);
  return vars;
}

// The other libraries' values: plain data, with their own classes for
// uints, Buf's lists and maps, and types and timestamps shown by name.
// cel-js's ints are numbers, shown as ints when whole.
const showPlain = (value, wholeAsInt = false) => {
  const show = (v) => showPlain(v, wholeAsInt);
  if (value === null || value === undefined) return "null";
  if (typeof value === "boolean") return String(value);
  if (typeof value === "bigint") return String(value);
  if (typeof value === "number") return wholeAsInt && Number.isInteger(value) ? String(value) : showDouble(value);
  if (typeof value === "string") return JSON.stringify(value);
  if (value instanceof Uint8Array) return showBytes(value);
  if (isCelUint(value)) return `${value.value}u`;
  if (["UnsignedInt", "UnsignedInteger"].includes(value?.constructor?.name)) return `${value.valueOf()}u`;
  if (Array.isArray(value)) return `[${value.map(show).join(", ")}]`;
  if (isCelList(value)) return `[${[...value.values()].map(show).join(", ")}]`;
  if (value instanceof Map || isCelMap(value)) return showEntries([...value.entries()], show);
  if (value?.constructor === Object) return showEntries(Object.entries(value), show);
  return `<${value?.constructor?.name}>`;
};

function celJsLibrary() {
  return {
    // Parsing gives a concrete syntax tree, which evaluate walks.
    compile: (source) => {
      const parsed = celJs.parse(source);
      if (!parsed.isSuccess) throw new Error(parsed.errors.join("; "));
      return parsed.cst;
    },
    variables: (literal) => plainVariables(literal, Number),
    evaluate: (cst, vars) => celJs.evaluate(cst, vars),
    show: (value) => showPlain(value, true),
  };
}

// Buf's CEL: parsing, then planning in a default environment, without
// its checker (which 0.6 doesn't export); evaluating gives a value or
// returns an error.
function bufLibrary() {
  const env = celEnv();
  return {
    compile: (source) => bufPlan(env, bufParse(source)),
    variables: (literal) => plainVariables(literal, BigInt, celUint),
    evaluate: (program, vars) => {
      const result = program(vars);
      if (isCelError(result)) throw new Error(result.message);
      return result;
    },
    show: (value) => showPlain(value),
  };
}

// Marc Bachmann's cel-js: parsing gives a function that evaluates. Its
// environment allows mixed list and map literals and undeclared
// variables, as CEL does unchecked.
function marcLibrary() {
  const env = new Environment({ homogeneousAggregateLiterals: false, unlistedVariablesAreDyn: true });
  // Its uint class isn't exported: this is the class of its `0u`.
  const Uint = env.parse("0u")({}).constructor;
  return {
    compile: (source) => env.parse(source),
    variables: (literal) => plainVariables(literal, BigInt, (n) => new Uint(n)),
    evaluate: (program, vars) => program(vars),
    show: (value) => showPlain(value),
  };
}

const libraries = {
  celvet: celvetLibrary,
  "cel-js": celJsLibrary,
  "@bufbuild/cel": bufLibrary,
  "@marcbachmann/cel-js": marcLibrary,
};

const read = (path) => readFileSync(path, "utf8");

// Undoes scripts/bench.py's escape_field.
const unescape = (field) => field.replace(/\\(.)/g, (_, c) => (c === "t" ? "\t" : c === "n" ? "\n" : c));

function readWorkloads(path) {
  const workloads = new Map();
  for (const line of read(path).split("\n").filter((line) => line)) {
    const [name, expression, vars] = line.split("\t");
    workloads.set(name, { expression: unescape(expression), vars: unescape(vars) });
  }
  return workloads;
}

const failure = (prefix, error) => `${prefix}${error?.name}: ${error?.message}`.replace(/[\t\n]/g, " ").slice(0, 200);

function measure(op, warmupMs, sampleMs, samples, budgetMs) {
  let count = 0;
  let result;
  let elapsed;
  const start = performance.now();
  for (;;) {
    result = op();
    count += 1;
    elapsed = performance.now() - start;
    if (elapsed >= warmupMs && count >= 2) break;
  }
  const perOp = elapsed / count;
  const inner = Math.max(1, Math.round(sampleMs / perOp));
  samples = Math.max(3, Math.min(samples, Math.floor(budgetMs / (perOp * inner))));
  const times = [];
  for (let i = 0; i < samples; i += 1) {
    globalThis.gc?.();
    const begin = performance.now();
    for (let j = 0; j < inner; j += 1) op();
    times.push((performance.now() - begin) / 1000 / inner);
  }
  return { times, inner, result };
}

const [mode, ...args] = process.argv.slice(2);
if (mode === "check") {
  const workloads = readWorkloads(args[0]);
  for (const [library, make] of Object.entries(libraries)) {
    const lib = make();
    for (const [name, { expression, vars }] of workloads) {
      let result;
      let program;
      try {
        program = lib.compile(expression);
      } catch (error) {
        result = failure("compile error: ", error);
      }
      if (result === undefined) {
        try {
          result = lib.show(lib.evaluate(program, lib.variables(vars)));
        } catch (error) {
          result = failure("error: ", error);
        }
      }
      process.stdout.write(`${library}\t${name}\t${result}\n`);
    }
  }
} else if (mode === "time") {
  const workloads = readWorkloads(args[1]);
  const lines = read(args[0]).split("\n").filter((line) => line);
  const [warmupMs, sampleMs, samples, budgetMs] = lines[0].split(" ").map(Number);
  const made = new Map();
  for (const line of lines.slice(1)) {
    const [library, task, name] = line.split("\t");
    if (!made.has(library)) made.set(library, libraries[library]());
    const lib = made.get(library);
    const { expression, vars } = workloads.get(name);
    let op;
    if (task === "compile") {
      op = () => lib.compile(expression);
    } else {
      const program = lib.compile(expression);
      const activation = lib.variables(vars);
      op = () => lib.evaluate(program, activation);
    }
    const { times, inner, result } = measure(op, warmupMs, sampleMs, samples, budgetMs);
    const shown = task === "compile" ? "compiled" : lib.show(result);
    process.stdout.write(`${library}\t${task}\t${name}\t${inner}\t${shown}\t${times.map((t) => t.toPrecision(9)).join(" ")}\n`);
  }
} else {
  // Keeps COPIES programs of every workload, evaluating each once.
  const [library, path, copies] = args;
  const made = Object.fromEntries(Object.entries(libraries).map(([name, make]) => [name, make()]));
  if (library !== "none") {
    const lib = made[library];
    const kept = [];
    for (const { expression, vars } of readWorkloads(path).values()) {
      const activation = lib.variables(vars);
      for (let i = 0; i < Number(copies); i += 1) {
        const program = lib.compile(expression);
        lib.evaluate(program, activation);
        kept.push(program);
      }
    }
    console.log(kept.length);
  }
  // Peak resident memory of this process image, from Linux.
  const line = read("/proc/self/status").split("\n").find((l) => l.startsWith("VmHWM:"));
  console.log(`peak ${line.split(/\s+/)[1]}`);
}
