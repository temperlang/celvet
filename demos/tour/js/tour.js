// A tour of Celvet, from JavaScript: CEL expressions compiled once and
// evaluated against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

import {
  CelBool,
  CelDeclarations,
  CelDouble,
  CelEnv,
  CelEvaluationError,
  CelFunction,
  CelInt,
  CelOverload,
  CelProgram,
  CelString,
  CelSyntaxError,
  CelTypeSpec,
  CelVariable,
  allExtensions,
  celFromJson,
  celNull,
  celStringList,
  celStringMap,
  celToJson,
} from "celvet";
import { JsonTextProducer } from "@temperlang/std/json";

// snippet: run
// Compiles and evaluates `source`, printing the result or the error.
function run(source, vars, env) {
  console.log(`> ${source}`);
  try {
    const program = CelProgram.compile(source, env);
    console.log(String(program.evaluate(vars)));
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

// A user of the policy, and a request to check against it.
class User {
  constructor(name, roles) {
    this.name = name;
    this.roles = roles;
  }
}

class Request {
  constructor(method, path, user = null, owner = null) {
    this.method = method;
    this.path = path;
    this.user = user;
    this.owner = owner;
  }

  // The request as a CEL map, without the fields it lacks.
  toCel() {
    const entries = new Map([
      ["method", new CelString(this.method)],
      ["path", new CelString(this.path)],
    ]);
    if (this.user) {
      const user = new Map([
        ["name", new CelString(this.user.name)],
        ["roles", celStringList(this.user.roles)],
      ]);
      entries.set("user", celStringMap(user));
    }
    if (this.owner) {
      entries.set("owner", new CelString(this.owner));
    }
    return celStringMap(entries);
  }
}

// Variables are CEL values by name, in a Map: Celvet's types, and its
// maps and lists made from JavaScript's. CEL ints are 64-bit, so they
// come from bigints.
const ada = new Map([
  ["name", new CelString("Ada")],
  ["age", new CelInt(36n)],
  ["score", new CelDouble(4.5)],
  ["admin", new CelBool(true)],
  ["manager", celNull],
  ["tags", celStringList(["math", "engines"])],
  ["langs", celStringMap(new Map([["en", new CelString("native")], ["fr", new CelString("fluent")]]))],
]);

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
console.log("== Optional values");
run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada);
run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada);
run("langs.?fr.optMap(l, l + '!')", ada);

console.log();
console.log("== Strings and RE2 patterns");
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
run("name.matches('(?i)^ADA$')", ada);
run("name.matches('[')", ada);

console.log();
console.log("== Extensions");
// Extensions come in by the environment: here every one of them.
const extended = CelEnv.new({ extensions: allExtensions() });
run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended);
run("tags.join(' & ').upperAscii()", ada, extended);
run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended);
run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended);
run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended);
run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended);

console.log();
console.log("== Timestamps and durations");
run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada);
run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada);
run("duration('1h') - duration('90m') < duration('0')", ada);
run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada);

console.log();
console.log("== JSON in and out");
// Plain JSON, as JSON.parse reads it, as a variable, and a result back
// as JSON text, with Temper's std/json.
const order = celFromJson(JSON.parse('{"id": 7, "items": ["tea", "cake"], "paid": true}'));
console.log(String(order));
const summary = CelProgram.compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}");
console.log(`> ${summary.source}`);
const out = new JsonTextProducer();
celToJson(summary.evaluate(new Map([["order", order]]))).produce(out);
console.log(out.toJsonString());

console.log();
console.log("== Names in a container");
run("limit * 2", new Map([["acme.limit", new CelInt(10n)]]), CelEnv.new({ container: "acme" }));

console.log();
console.log("== A host function, declared and checked");
// The checker knows `name` and `acme.greet`; the implementation is bound
// to the overload's id when the program runs.
const text = CelTypeSpec.stringType;
const greeting = CelEnv.new({
  declarations: new CelDeclarations(
    [new CelVariable("name", text)],
    [new CelFunction("acme.greet", [new CelOverload("acme_greet_string", [text], text)])],
  ),
});
const greet = CelProgram.compile("acme.greet(name)", greeting);
console.log(`> ${greet.source}`);
console.log(`${greet.resultType}, cost ${greet.estimateCost()}`);
const hello = (args) => new CelString(`Hello, ${args[0].value}!`);
console.log(String(greet.evaluate(new Map([["name", new CelString("Ada")]]), new Map([["acme_greet_string", hello]]))));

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
const reader = new User("alice", ["reader"]);
const requests = [
  new Request("GET", "/docs/intro", reader),
  new Request("DELETE", "/docs/intro", reader),
  new Request("DELETE", "/docs/intro", new User("carol", ["admin"])),
  new Request("PUT", "/docs/alice-notes", reader, "alice"),
  new Request("PUT", "/docs/plan", reader),
  new Request("GET", "/docs/intro"),
];
for (const request of requests) {
  const label = `${request.method} ${request.path} by ${request.user?.name ?? "nobody"}`;
  // Fail closed: a rule that can't decide denies.
  try {
    const allowed = policy.evaluate(new Map([["request", request.toCel()]]));
    console.log(`${label}: ${allowed instanceof CelBool && allowed.value ? "allow" : "deny"}`);
  } catch (error) {
    if (!(error instanceof CelEvaluationError)) throw error;
    console.log(`${label}: deny (${error.message})`);
  }
}
// end snippet
