-- Times reading Lua's own values into Celvet, for scripts/bench_host.py.
-- Run from this directory:
--
--     lua host.lua DOCS
--
-- The phases of ../py/host.py that Lua has: `parse` (std/json's
-- parseJson of the document's text), `from_json_tree`, `loads`
-- (lua-cjson's decode, arrays marked with array_mt), `from_json`,
-- `read_all`, and each rule's `eval:RULE` and `fresh:RULE`, on the
-- tables lua-cjson gives, so it needs lua-cjson. Times are CPU time
-- (os.clock), as in bench.lua.

package.path = "../../temper.out/lua/?/init.lua;../../temper.out/lua/?.lua;" .. package.path

local celvet = require("celvet")
local temper = require("temper-core")
local json = require("std/json")
local is = temper.instance_of
local CelList, CelMap, CelProgram = celvet.CelList, celvet.CelMap, celvet.CelProgram
local celFromJson, celFromJsonTree = celvet.celFromJson, celvet.celFromJsonTree

local cjson = require("cjson").new()
cjson.decode_array_with_array_mt(true)

-- Reads every map and list in a value.
local function readAll(v)
  if is(v, CelMap) then
    for _, item in ipairs(v.values) do readAll(item) end
  elseif is(v, CelList) then
    for _, item in ipairs(v.items) do readAll(item) end
  end
  return v
end

-- Median µs per op: seven samples in 0.6 s, after 0.1 s of warmup.
local function measure(op)
  local count, start, elapsed = 0, os.clock(), 0
  repeat
    op()
    count = count + 1
    elapsed = os.clock() - start
  until elapsed >= 0.1 and count >= 2
  local inner = math.max(1, math.floor(0.6 / 7 / (elapsed / count) + 0.5))
  local times = {}
  for i = 1, 7 do
    collectgarbage("collect")
    local begin = os.clock()
    for _ = 1, inner do op() end
    times[i] = (os.clock() - begin) / inner
  end
  table.sort(times)
  return times[4] * 1e6
end

local f = assert(io.open(arg[1], "r"))
local docs = json.parseJson(f:read("*a"))
f:close()
for _, d in ipairs(docs.elements) do
  local name = d:propertyValueOrNull("name").content
  local docTree = d:propertyValueOrNull("doc")
  local out = json.JsonTextProducer()
  docTree:produce(out)
  local text = out:toJsonString()
  local tree = json.parseJson(text)
  local doc = cjson.decode(text)
  local function emit(phase, us)
    print(string.format('{"doc": "%s", "phase": "%s", "us": %.6g}', name, phase, us))
  end
  emit("parse", measure(function() return json.parseJson(text) end))
  emit("from_json_tree", measure(function() return celFromJsonTree(tree) end))
  emit("loads", measure(function() return cjson.decode(text) end))
  emit("from_json", measure(function() return celFromJson(doc) end))
  emit("read_all", measure(function() return readAll(celFromJson(doc)) end))
  local value = readAll(celFromJson(doc))
  for _, r in ipairs(d:propertyValueOrNull("rules").elements) do
    local rule = r:propertyValueOrNull("name").content
    local program = CelProgram.compile(r:propertyValueOrNull("expr").content, nil)
    for _, v in ipairs({ celFromJsonTree(tree), value, celFromJson(doc) }) do
      local result = tostring(program:evaluate({ object = v }))
      if result ~= "true" then error(name .. " " .. rule .. ": " .. result) end
    end
    emit("eval:" .. rule, measure(function() return program:evaluate({ object = value }) end))
    emit("fresh:" .. rule, measure(function() return program:evaluate({ object = celFromJson(doc) }) end))
  end
  io.stdout:flush()
end
