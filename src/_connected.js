// @ts-check

import {
  CelDouble, CelError, CelList, CelMap, CelString, celBool, celNull,
} from "./celvet.internal.js";

/** @typedef {import("./celvet.internal.js").CelValue} CelValue */

/** A map's index of keys that aren't strings: JSON has none. */
const noKeys = new Map();
/** @type {readonly any[]} */
const none = Object.freeze([]);

/**
 * Celvet's hostValue for JavaScript: a value as `JSON.parse` gives it
 * (plain objects, arrays, strings, numbers, booleans, and null), with an
 * object or an array left unread, or an error for anything else.
 * @param {unknown} json
 * @returns {CelValue}
 */
export function hostValue(json) {
  switch (typeof json) {
    case "string":
      return new CelString(json);
    case "number":
      return Number.isFinite(json) ? new CelDouble(json) : new CelError(`JSON number out of range: ${json}`);
    case "boolean":
      return celBool(json);
    case "object": {
      if (json === null) return celNull;
      if (Array.isArray(json)) return new CelList(none, "atomic", none, json);
      const proto = Object.getPrototypeOf(json);
      if (proto === Object.prototype || proto === null) return new CelMap(none, none, noKeys, noKeys, null, json);
    }
  }
  return new CelError("not a JSON value");
}

/**
 * A plain object's members, one level, building the map's index directly.
 * @param {unknown} json
 * @returns {CelMap}
 */
export function readHostObject(json) {
  /** @type {CelValue[]} */
  const keys = [];
  /** @type {CelValue[]} */
  const values = [];
  /** @type {Map<string, number>} */
  const index = new Map();
  if (typeof json === "object" && json !== null) {
    const object = /** @type {Record<string, unknown>} */ (json);
    for (const name of Object.keys(object)) {
      index.set(name, keys.length);
      keys.push(new CelString(name));
      values.push(hostValue(object[name]));
    }
  }
  return new CelMap(Object.freeze(keys), Object.freeze(values), index, noKeys);
}

/**
 * An array's items, one level.
 * @param {unknown} json
 * @returns {readonly CelValue[]}
 */
export function readHostArray(json) {
  return Array.isArray(json) ? Object.freeze(json.map((item) => hostValue(item))) : none;
}

/**
 * An object's or an array's length, without reading its entries, or -1.
 * @param {unknown} json
 * @returns {number}
 */
export function hostLength(json) {
  if (Array.isArray(json)) return json.length;
  if (typeof json === "object" && json !== null) return Object.keys(json).length;
  return -1;
}

/**
 * JSON text as JavaScript's own values, for tests.
 * @param {string} text
 * @returns {readonly unknown[]}
 */
export const jsonValuesOf = (text) => Object.freeze([JSON.parse(text)]);
