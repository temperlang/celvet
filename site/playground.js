// @ts-check
// Evaluates CEL expressions with Celvet, for the page's playground
// (app.js) and, the same way, in Node for the build
// (playground-node.mjs), which checks what it gives against the tour's
// transcript in every language.

/**
 * What evaluating an expression gave: the value, as CEL text, and its
 * type; or why there's none: a syntax error, with its offset in code
 * points from the source's start, an evaluation error, or bindings that
 * aren't usable.
 *
 * @typedef {{ ok: true, text: string, type: string }
 *   | { ok: false, kind: "syntax", message: string, offset: number }
 *   | { ok: false, kind: "evaluation", message: string }
 *   | { ok: false, kind: "bindings", message: string }} Result
 */

/**
 * Celvet's module, as the page's import map names it.
 *
 * @typedef {Record<string, any>} Celvet
 */

/**
 * Compiles an expression, as `CelProgram.compile` does, giving the
 * program, or the syntax error as a result.
 *
 * @param {Celvet} celvet
 * @param {string} source
 * @returns {{ program: any } | { error: Result }}
 */
export function compile(celvet, source) {
  const { CelProgram, CelSyntaxError } = celvet;
  try {
    return { program: CelProgram.compile(source) };
  } catch (error) {
    if (!(error instanceof CelSyntaxError)) throw error;
    const { message, offset } = /** @type {{ message: string, offset: number }} */ (error);
    return { error: { ok: false, kind: "syntax", message, offset } };
  }
}

// A JSON number with no fraction or exponent, which is a CEL int.
const INT = /^-?(?:0|[1-9][0-9]*)$/;
const INT_MIN = -(2n ** 63n);
const INT_MAX = 2n ** 63n - 1n;

/**
 * Reads bindings, a JSON object of variables by name, as CEL values:
 * numbers written without a fraction or exponent are ints, other numbers
 * doubles, and objects maps with string keys, in order.
 *
 * @param {Celvet} celvet
 * @param {string} text
 * @returns {{ vars: Map<string, any> } | { problem: string }}
 */
export function bindings(celvet, text) {
  const { CelBool, CelDouble, CelInt, CelList, CelString, celMapOf, celNull } = celvet;
  /** @type {unknown} */
  let parsed;
  try {
    // Leaves are converted here, where the number's own text shows
    // whether it's an int (`context.source`, in browsers since 2025;
    // without it, whole numbers are ints).
    parsed = JSON.parse(
      text,
      /** @param {string} _ @param {unknown} value @param {{ source?: string }} [context] */
      (_, value, context) => {
        if (value === null) return celNull;
        if (typeof value === "boolean") return new CelBool(value);
        if (typeof value === "string") return new CelString(value);
        if (typeof value === "number") {
          const source = context?.source;
          if (source === undefined ? !Number.isInteger(value) : !INT.test(source)) return new CelDouble(value);
          const n = BigInt(source ?? value);
          if (n < INT_MIN || n > INT_MAX) {
            throw new RangeError(`${source} doesn't fit in a 64-bit int; give it a fraction (${source}.0) for a double`);
          }
          return new CelInt(n);
        }
        return value;
      },
    );
  } catch (error) {
    return { problem: error instanceof Error ? error.message : String(error) };
  }
  /** @type {(value: any) => any} */
  const cel = (value) => {
    if (Array.isArray(value)) return new CelList(value.map(cel));
    if (Object.getPrototypeOf(value) !== Object.prototype) return value;
    const entries = Object.entries(value);
    return celMapOf(
      entries.map(([key]) => new CelString(key)),
      entries.map(([, item]) => cel(item)),
    );
  };
  if (parsed === null || typeof parsed !== "object" || Object.getPrototypeOf(parsed) !== Object.prototype) {
    return { problem: "Variables are a JSON object, with a value for each name." };
  }
  return { vars: new Map(Object.entries(parsed).map(([name, value]) => [name, cel(value)])) };
}

/**
 * Evaluates a compiled program with variables, giving the value, or the
 * error the expression ended in.
 *
 * @param {Celvet} celvet
 * @param {any} program
 * @param {Map<string, any>} vars
 * @returns {Result}
 */
export function evaluate(celvet, program, vars) {
  const { CelEvaluationError, typeName } = celvet;
  try {
    const value = program.evaluate(vars);
    return { ok: true, text: show(celvet, value), type: typeName(value) };
  } catch (error) {
    if (!(error instanceof CelEvaluationError)) throw error;
    return { ok: false, kind: "evaluation", message: /** @type {{ message: string }} */ (error).message };
  }
}

/**
 * A double as CEL text: whole numbers with `.0`, so they don't read as
 * ints.
 *
 * @param {number} x
 */
function double(x) {
  if (Number.isNaN(x)) return "NaN";
  if (!Number.isFinite(x)) return x > 0 ? "Infinity" : "-Infinity";
  if (Object.is(x, -0)) return "-0.0";
  return Number.isInteger(x) && Math.abs(x) < 1e21 ? x.toFixed(1) : String(x);
}

/**
 * Bytes as a CEL bytes literal: printable ASCII as itself, the rest as
 * `\x` escapes.
 *
 * @param {number[]} bytes
 */
function bytes(bytes) {
  const out = bytes.map((b) => {
    if (b === 0x22 || b === 0x5c) return `\\${String.fromCharCode(b)}`;
    if (b >= 0x20 && b < 0x7f) return String.fromCharCode(b);
    return `\\x${b.toString(16).padStart(2, "0")}`;
  });
  return `b"${out.join("")}"`;
}

/**
 * A CEL value as CEL text, as the tour prints it. Strings get JSON's
 * escapes, which CEL reads the same way.
 *
 * @param {Celvet} celvet
 * @param {any} value
 * @returns {string}
 */
export function show(celvet, value) {
  const { CelBool, CelBytes, CelDouble, CelInt, CelList, CelMap, CelNull, CelString, CelType, CelUint } = celvet;
  if (value instanceof CelNull) return "null";
  if (value instanceof CelBool || value instanceof CelInt) return String(value.value);
  if (value instanceof CelDouble) return double(value.value);
  if (value instanceof CelUint) return `${celvet.uintToString(value.bits)}u`;
  if (value instanceof CelString) return JSON.stringify(value.value);
  if (value instanceof CelBytes) return bytes(value.bytes);
  if (value instanceof CelType) return value.name;
  if (value instanceof CelList) return `[${value.items.map((/** @type {any} */ item) => show(celvet, item)).join(", ")}]`;
  if (value instanceof CelMap) {
    const entries = value.keys.map((/** @type {any} */ key, /** @type {number} */ i) => `${show(celvet, key)}: ${show(celvet, value.values[i])}`);
    return `{${entries.join(", ")}}`;
  }
  return `<${celvet.typeName(value)}>`;
}

/**
 * The line of `source` that an offset, in code points, falls on, and the
 * offset's column in it, for pointing at a syntax error.
 *
 * @param {string} source
 * @param {number} offset
 */
export function lineAt(source, offset) {
  const points = Array.from(source);
  let start = 0;
  let line = 1;
  for (let i = 0; i < Math.min(offset, points.length); i += 1) {
    if (points[i] === "\n") {
      start = i + 1;
      line += 1;
    }
  }
  const end = points.indexOf("\n", start);
  return { line, column: offset - start, text: points.slice(start, end < 0 ? points.length : end).join("") };
}
