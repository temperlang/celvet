// @ts-check

import { JsonSyntaxTree } from "@temperlang/std/json";
import {
  CelDouble, CelEvaluationError, CelList, CelMap, CelString, celBool, celFromJson, celNull,
} from "./celvet.internal.js";

/** @typedef {import("./celvet.internal.js").CelValue} CelValue */

/** A map's index of keys that aren't strings: JSON has none. */
const noKeys = new Map();

/**
 * Celvet's celFromHostJson for JavaScript: values as `JSON.parse` gives
 * them (plain objects, arrays, strings, numbers, booleans, and null), or
 * a `std/json` tree. Builds each map's index directly, with no copies.
 * @param {unknown} json
 * @returns {CelValue}
 */
export function celFromHostJson(json) {
  switch (typeof json) {
    case "string":
      return new CelString(json);
    case "number":
      if (!Number.isFinite(json)) throw new CelEvaluationError(`JSON number out of range: ${json}`);
      return new CelDouble(json);
    case "boolean":
      return celBool(json);
    case "object": {
      if (json === null) return celNull;
      if (Array.isArray(json)) return new CelList(Object.freeze(json.map(celFromHostJson)));
      const proto = Object.getPrototypeOf(json);
      if (proto === Object.prototype || proto === null) {
        const object = /** @type {Record<string, unknown>} */ (json);
        /** @type {CelValue[]} */
        const keys = [];
        /** @type {CelValue[]} */
        const values = [];
        /** @type {Map<string, number>} */
        const index = new Map();
        for (const name of Object.keys(object)) {
          index.set(name, keys.length);
          keys.push(new CelString(name));
          values.push(celFromHostJson(object[name]));
        }
        return new CelMap(Object.freeze(keys), Object.freeze(values), index, noKeys);
      }
      if (json instanceof JsonSyntaxTree) return celFromJson(json);
    }
  }
  throw new CelEvaluationError("not a JSON value");
}

/**
 * JSON text as JavaScript's own values, for tests.
 * @param {string} text
 * @returns {unknown}
 */
export const hostJsonOf = (text) => JSON.parse(text);
