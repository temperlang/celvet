// A tour of Celvet, from JavaScript: CEL expressions compiled once and
// evaluated against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

import {
  CelBool,
  CelDouble,
  CelEnv,
  CelEvaluationError,
  CelInt,
  CelList,
  CelMap,
  CelNull,
  CelProgram,
  CelString,
  CelSyntaxError,
  CelType,
  CelUint,
  celMapOf,
  celNull,
  typeName,
  uintToString,
} from "celvet";

// JavaScript data as a CEL value. CEL ints are 64-bit, so they come
// from bigints, and other numbers are doubles.
function cel(value) {
  switch (typeof value) {
    case "boolean":
      return new CelBool(value);
    case "bigint":
      return new CelInt(value);
    case "number":
      return new CelDouble(value);
    case "string":
      return new CelString(value);
  }
  if (value === null) {
    return celNull;
  }
  if (Array.isArray(value)) {
    return new CelList(value.map(cel));
  }
  const entries = Object.entries(value);
  return celMapOf(
    entries.map(([key]) => new CelString(key)),
    entries.map(([, item]) => cel(item)),
  );
}

// JavaScript data as CEL variables, by name.
function variables(values) {
  return new Map(Object.entries(values).map(([name, value]) => [name, cel(value)]));
}

// A CEL value as CEL text.
function show(value) {
  if (value instanceof CelNull) return "null";
  if (value instanceof CelBool || value instanceof CelInt || value instanceof CelDouble) {
    return String(value.value);
  }
  if (value instanceof CelUint) return `${uintToString(value.bits)}u`;
  if (value instanceof CelString) return `"${value.value}"`;
  if (value instanceof CelType) return value.name;
  if (value instanceof CelList) return `[${value.items.map(show).join(", ")}]`;
  if (value instanceof CelMap) {
    const entries = value.keys.map((key, i) => `${show(key)}: ${show(value.values[i])}`);
    return `{${entries.join(", ")}}`;
  }
  return `<${typeName(value)}>`;
}

// snippet: run
// Compiles and evaluates `source`, printing the result or the error.
function run(source, vars, env) {
  console.log(`> ${source}`);
  try {
    const program = CelProgram.compile(source, env);
    console.log(show(program.evaluate(vars)));
  } catch (error) {
    if (error instanceof CelSyntaxError) {
      console.log(`syntax error at ${error.offset}: ${error.message}`);
    } else if (error instanceof CelEvaluationError) {
      console.log(`error: ${error.message}`);
    } else {
      throw error;
    }
  }
}
// end snippet

const ada = variables({
  name: "Ada",
  age: 36n,
  score: 4.5,
  admin: true,
  manager: null,
  tags: ["math", "engines"],
  langs: { en: "native", fr: "fluent" },
});

console.log("== Variables of every kind");
run("name + ' Lovelace'", ada);
run("age * 2 + 1", ada);
run("score / 2.0", ada);
run("admin && manager == null", ada);
run("tags[1] + ' and ' + tags[0]", ada);
run("langs['fr']", ada);
run("size(tags) + size(langs)", ada);
run("age == 36.0 && 36u == age", ada);
run("[type(age), type(score), type(manager)]", ada);
run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", ada);

console.log();
console.log("== Errors");
run("age +", ada);
run("'unclosed", ada);
run("9223372036854775807 + 1", ada);
run("langs['de']", ada);
run("age / 0", ada);
run("langs['de'] == 'gut' || age > 30", ada);
run("age / 0 > 1 && !admin", ada);

console.log();
console.log("== has() and macros");
run("has(langs.fr) && !has(langs.de)", ada);
run("tags.all(t, size(t) >= 4)", ada);
run("tags.exists(t, t.startsWith('eng'))", ada);
run("tags.exists_one(t, t.contains('a'))", ada);
run("tags.map(t, size(t))", ada);
run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada);
run("langs.all(code, code.size() == 2)", ada);

console.log();
console.log("== Strings and RE2 patterns");
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
run("name.matches('(?i)^ADA$')", ada);
run("name.matches('[')", ada);

console.log();
console.log("== Names in a container");
run("limit * 2", variables({ "acme.limit": 10n }), CelEnv.new({ container: "acme" }));

console.log();
console.log("== An access policy, compiled once");
// snippet: policy
const policy = CelProgram.compile(`has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
)`);
// end snippet
console.log(policy.source);
// snippet: policy
const reader = { name: "alice", roles: ["reader"] };
const requests = [
  { method: "GET", path: "/docs/intro", user: reader },
  { method: "DELETE", path: "/docs/intro", user: reader },
  { method: "DELETE", path: "/docs/intro", user: { name: "carol", roles: ["admin"] } },
  { method: "PUT", path: "/docs/alice-notes", user: reader, owner: "alice" },
  { method: "PUT", path: "/docs/plan", user: reader },
  { method: "GET", path: "/docs/intro" },
];
for (const request of requests) {
  const label = `${request.method} ${request.path} by ${request.user?.name ?? "nobody"}`;
  // Fail closed: a rule that can't decide denies.
  try {
    const allowed = policy.evaluate(variables({ request }));
    console.log(`${label}: ${allowed instanceof CelBool && allowed.value ? "allow" : "deny"}`);
  } catch (error) {
    if (!(error instanceof CelEvaluationError)) throw error;
    console.log(`${label}: deny (${error.message})`);
  }
}
// end snippet
