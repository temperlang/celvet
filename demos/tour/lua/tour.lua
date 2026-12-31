-- A tour of Celvet, from Lua: CEL expressions compiled once and evaluated
-- against variables, the same in every language.
--
-- The same program exists for each language Celvet supports, and they
-- all print the same text. See demos/README.md for how to run them.

local celvet = require("celvet")
local temper = require("temper-core")
local CelBool, CelDouble, CelEnv, CelEvaluationError = celvet.CelBool, celvet.CelDouble, celvet.CelEnv, celvet.CelEvaluationError
local CelInt, CelProgram, CelString, CelSyntaxError = celvet.CelInt, celvet.CelProgram, celvet.CelString, celvet.CelSyntaxError
local celStringList, celStringMap = celvet.celStringList, celvet.celStringMap
local CelDeclarations, CelFunction, CelOverload = celvet.CelDeclarations, celvet.CelFunction, celvet.CelOverload
local CelTypeSpec, CelVariable = celvet.CelTypeSpec, celvet.CelVariable
local celFromJson, celToJson = celvet.celFromJson, celvet.celToJson
local json = require("std/json")
local is = temper.instance_of

-- A Temper map, which keeps its order, from keys and values in turn:
-- map("en", x, "fr", y).
local function map(...)
  local builder = temper.mapbuilder_constructor()
  local entries = { ... }
  for i = 1, #entries, 2 do
    builder[entries[i]] = entries[i + 1]
  end
  return builder
end

-- An int: Temper's Int64 is a Lua integer from Lua 5.3, and a table before.
local function int(n)
  return CelInt(temper.int32_toint64(n))
end

-- snippet: run
-- Compiles and evaluates `source`, printing the result or the error.
-- Temper's errors are thrown as values, which pcall gives back.
local function run(source, vars, env)
  print("> " .. source)
  local ok, result = pcall(function()
    return CelProgram.compile(source, env):evaluate(vars)
  end)
  if ok then
    print(tostring(result))
  elseif is(result, CelSyntaxError) then
    print(("syntax error at %d: %s"):format(result.offset, result.message))
  elseif is(result, CelEvaluationError) then
    print("error: " .. result.message)
  else
    error(result, 0)
  end
end
-- end snippet

-- A request to check against the policy, as a CEL map, without the
-- fields it lacks.
local function request_value(request)
  local entries = map("method", CelString(request.method), "path", CelString(request.path))
  if request.user then
    entries.user = celStringMap(map("name", CelString(request.user.name), "roles", celStringList(request.user.roles)))
  end
  if request.owner then
    entries.owner = CelString(request.owner)
  end
  return celStringMap(entries)
end

-- Variables are CEL values by name: Celvet's types, and its maps and lists
-- made from Lua's.
local ada = {
  name = CelString("Ada"),
  age = int(36),
  score = CelDouble(4.5),
  admin = CelBool(true),
  manager = celvet.celNull,
  tags = celStringList({ "math", "engines" }),
  langs = celStringMap(map("en", CelString("native"), "fr", CelString("fluent"))),
}

print("== Variables of every kind")
run("name + ' Lovelace'", ada)
run("age * 2 + 1", ada)
run("score / 2.0", ada)
run("admin && manager == null", ada)
run("tags[1] + ' and ' + tags[0]", ada)
run("langs['fr']", ada)
run("size(tags) + size(langs)", ada)
run("age == 36.0 && 36u == age", ada)
run("[type(age), type(score), type(manager)]", ada)
run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", ada)

print()
print("== Errors")
run("age +", ada)
run("'unclosed", ada)
run("9223372036854775807 + 1", ada)
run("langs['de']", ada)
run("age / 0", ada)
run("langs['de'] == 'gut' || age > 30", ada)
run("age / 0 > 1 && !admin", ada)

print()
print("== has() and macros")
run("has(langs.fr) && !has(langs.de)", ada)
run("tags.all(t, size(t) >= 4)", ada)
run("tags.exists(t, t.startsWith('eng'))", ada)
run("tags.exists_one(t, t.contains('a'))", ada)
run("tags.map(t, size(t))", ada)
run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada)
run("langs.all(code, code.size() == 2)", ada)

print()
print("== Optional values")
run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada)
run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada)
run("langs.?fr.optMap(l, l + '!')", ada)

print()
print("== Strings and RE2 patterns")
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada)
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada)
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada)
run("name.matches('(?i)^ADA$')", ada)
run("name.matches('[')", ada)

print()
print("== Extensions")
-- Extensions come in by the environment, CelEnv's fifth setting: here
-- every one of them.
local extended = CelEnv(nil, nil, nil, nil, celvet.allExtensions())
run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended)
run("tags.join(' & ').upperAscii()", ada, extended)
run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended)
run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended)
run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended)
run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended)

print()
print("== Timestamps and durations")
run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada)
run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada)
run("duration('1h') - duration('90m') < duration('0')", ada)
run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada)

print()
print("== JSON in and out")
-- Plain JSON, as tables, as lua-cjson or dkjson decodes it, as a
-- variable, and a result back as JSON text, with Temper's std/json.
local order = celFromJson({ id = 7, items = { "tea", "cake" }, paid = true })
print(tostring(order))
local summary = CelProgram.compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}")
print("> " .. summary.source)
local out = json.JsonTextProducer()
celToJson(summary:evaluate({ order = order })):produce(out)
print(out:toJsonString())

print()
print("== Names in a container")
run("limit * 2", { ["acme.limit"] = int(10) }, CelEnv("acme"))

print()
print("== A host function, declared and checked")
-- The checker knows `name` and `acme.greet`; the implementation is bound
-- to the overload's id when the program runs. CelEnv takes its settings
-- in order: container, macros, declarations, and costLimit.
local text = CelTypeSpec.stringType
local greeting = CelEnv(nil, nil, CelDeclarations(
  { CelVariable("name", text) },
  { CelFunction("acme.greet", { CelOverload("acme_greet_string", { text }, text) }) }
))
local greet = CelProgram.compile("acme.greet(name)", greeting)
print("> " .. greet.source)
print(("%s, cost %s"):format(tostring(greet.resultType), tostring(greet:estimateCost())))
local function hello(args)
  return CelString("Hello, " .. args[1].value .. "!")
end
print(tostring(greet:evaluate({ name = CelString("Ada") }, map("acme_greet_string", hello))))

print()
print("== An access policy, compiled once")
-- snippet: policy
local policy = CelProgram.compile([[
has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
)]])
-- end snippet
print(policy.source)
-- snippet: policy
local reader = { name = "alice", roles = { "reader" } }
local requests = {
  { method = "GET", path = "/docs/intro", user = reader },
  { method = "DELETE", path = "/docs/intro", user = reader },
  { method = "DELETE", path = "/docs/intro", user = { name = "carol", roles = { "admin" } } },
  { method = "PUT", path = "/docs/alice-notes", user = reader, owner = "alice" },
  { method = "PUT", path = "/docs/plan", user = reader },
  { method = "GET", path = "/docs/intro" },
}
for _, request in ipairs(requests) do
  local label = ("%s %s by %s"):format(request.method, request.path, request.user and request.user.name or "nobody")
  -- Fail closed: a rule that can't decide denies.
  local ok, result = pcall(policy.evaluate, policy, { request = request_value(request) })
  if ok then
    print(label .. ": " .. ((is(result, CelBool) and result.value) and "allow" or "deny"))
  elseif is(result, CelEvaluationError) then
    print(label .. ": deny (" .. result.message .. ")")
  else
    error(result, 0)
  end
end
-- end snippet
