-- A tour of Celvet, from Lua: CEL expressions compiled once and evaluated
-- against variables, the same in every language.
--
-- The same program exists for each language Celvet supports, and they
-- all print the same text. See demos/README.md for how to run them.

local celvet = require("celvet")
local temper = require("temper-core")
local CelBool, CelDouble, CelEnv, CelEvaluationError = celvet.CelBool, celvet.CelDouble, celvet.CelEnv, celvet.CelEvaluationError
local CelInt, CelList, CelMap, CelNull = celvet.CelInt, celvet.CelList, celvet.CelMap, celvet.CelNull
local CelProgram, CelString, CelSyntaxError, CelType = celvet.CelProgram, celvet.CelString, celvet.CelSyntaxError, celvet.CelType
local CelUint = celvet.CelUint
local is = temper.instance_of

-- Lua tables can't hold nil, so data uses Temper's null.
local null = temper.null

-- Whether a number is an integer: Lua 5.3 and later tell, while in Lua 5.1
-- and LuaJIT every number is a double, so a whole one counts.
local function is_integer(n)
  if math.type then
    return math.type(n) == "integer"
  end
  return n % 1 == 0
end

-- Lua data as a CEL value: integers are ints (as Temper's Int64, a Lua
-- integer or, before 5.3, a table), other numbers doubles, and a table a
-- list when it has items 1 to n, or else a map.
local function cel(value)
  if value == null then
    return celvet.celNull
  elseif type(value) == "boolean" then
    return CelBool(value)
  elseif type(value) == "number" and is_integer(value) then
    return CelInt(temper.float64_toint64(value))
  elseif type(value) == "number" then
    return CelDouble(value)
  elseif type(value) == "string" then
    return CelString(value)
  elseif #value > 0 then
    local items = {}
    for i, item in ipairs(value) do
      items[i] = cel(item)
    end
    return CelList(items)
  end
  local keys, values = {}, {}
  for key, item in pairs(value) do
    keys[#keys + 1] = CelString(key)
    values[#values + 1] = cel(item)
  end
  return celvet.celMapOf(keys, values)
end

-- Lua data as CEL variables, by name.
local function variables(values)
  local vars = {}
  for name, value in pairs(values) do
    vars[name] = cel(value)
  end
  return vars
end

-- A CEL value as CEL text.
local function show(value)
  if is(value, CelNull) then
    return "null"
  elseif is(value, CelInt) then
    return temper.int64_tostring(value.value)
  elseif is(value, CelBool) or is(value, CelDouble) then
    return tostring(value.value)
  elseif is(value, CelUint) then
    return celvet.uintToString(value.bits) .. "u"
  elseif is(value, CelString) then
    return '"' .. value.value .. '"'
  elseif is(value, CelType) then
    return value.name
  elseif is(value, CelList) then
    local items = {}
    for i, item in ipairs(value.items) do
      items[i] = show(item)
    end
    return "[" .. table.concat(items, ", ") .. "]"
  elseif is(value, CelMap) then
    local entries = {}
    for i, key in ipairs(value.keys) do
      entries[i] = show(key) .. ": " .. show(value.values[i])
    end
    return "{" .. table.concat(entries, ", ") .. "}"
  end
  return "<" .. celvet.typeName(value) .. ">"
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
    print(show(result))
  elseif is(result, CelSyntaxError) then
    print(("syntax error at %d: %s"):format(result.offset, result.message))
  elseif is(result, CelEvaluationError) then
    print("error: " .. result.message)
  else
    error(result, 0)
  end
end
-- end snippet

local ada = variables({
  name = "Ada",
  age = 36,
  score = 4.5,
  admin = true,
  manager = null,
  tags = { "math", "engines" },
  langs = { en = "native", fr = "fluent" },
})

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
print("== Strings and RE2 patterns")
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada)
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada)
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada)
run("name.matches('(?i)^ADA$')", ada)
run("name.matches('[')", ada)

print()
print("== Names in a container")
run("limit * 2", variables({ ["acme.limit"] = 10 }), CelEnv("acme"))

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
  local ok, result = pcall(policy.evaluate, policy, variables({ request = request }))
  if ok then
    print(label .. ": " .. ((is(result, CelBool) and result.value) and "allow" or "deny"))
  elseif is(result, CelEvaluationError) then
    print(label .. ": deny (" .. result.message .. ")")
  else
    error(result, 0)
  end
end
-- end snippet
