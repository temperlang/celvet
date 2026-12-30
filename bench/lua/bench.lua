-- Times Celvet in Lua, for scripts/bench.py. Lua has no other usual CEL
-- implementation, so Celvet runs alone, for its own times. Run from this
-- directory:
--
--     lua bench.lua check WORKLOADS
--     lua bench.lua time PLAN WORKLOADS
--     lua bench.lua mem LIBRARY WORKLOADS COPIES
--
-- See ../README.md for the formats and what each task does. Times are the
-- process's CPU time (os.clock), since plain Lua has no finer wall clock;
-- the bench is single-threaded, so they match closely.

package.path = "../../temper.out/lua/?/init.lua;../../temper.out/lua/?.lua;" .. package.path

local celvet = require("celvet")
local temper = require("temper-core")
local is = temper.instance_of
local CelProgram = celvet.CelProgram

local function show(value)
  if is(value, celvet.CelInt) then
    return temper.int64_tostring(value.value)
  elseif is(value, celvet.CelBool) then
    return tostring(value.value)
  elseif is(value, celvet.CelString) then
    return '"' .. value.value .. '"'
  elseif is(value, celvet.CelList) then
    local items = {}
    for i, item in ipairs(value.items) do
      items[i] = show(item)
    end
    return "[" .. table.concat(items, ", ") .. "]"
  end
  return "<" .. celvet.typeName(value) .. ">"
end

local function variables(literal)
  local values = CelProgram.compile(literal, nil):evaluate({})
  local vars = {}
  for i, key in ipairs(values.keys) do
    vars[key.value] = values.values[i]
  end
  return vars
end

local libraries = {
  celvet = {
    compile = function(source) return CelProgram.compile(source, nil) end,
    variables = variables,
    evaluate = function(program, vars) return program:evaluate(vars) end,
    show = show,
  },
}

local function read_lines(path)
  local lines = {}
  for line in io.lines(path) do
    if line ~= "" then
      lines[#lines + 1] = line
    end
  end
  return lines
end

local function split(line)
  local fields = {}
  for field in (line .. "\t"):gmatch("([^\t]*)\t") do
    fields[#fields + 1] = field
  end
  return fields
end

-- Undoes scripts/bench.py's escape_field: `\\`, `\t`, and `\n`.
local unescapes = { t = "\t", n = "\n" }
local function unescape(field)
  return (field:gsub("\\(.)", function(c) return unescapes[c] or c end))
end

-- Workloads in file order, each {name, expression, vars}.
local function read_workloads(path)
  local workloads, by_name = {}, {}
  for _, line in ipairs(read_lines(path)) do
    local fields = split(line)
    fields[2], fields[3] = unescape(fields[2]), unescape(fields[3])
    workloads[#workloads + 1] = fields
    by_name[fields[1]] = fields
  end
  return workloads, by_name
end

local function measure(op, warmup_ms, sample_ms, samples, budget_ms)
  local count, result, elapsed = 0, nil, 0
  local start = os.clock()
  repeat
    result = op()
    count = count + 1
    elapsed = os.clock() - start
  until elapsed * 1000 >= warmup_ms and count >= 2
  local per_op = elapsed / count
  local inner = math.max(1, math.floor(sample_ms / 1000 / per_op + 0.5))
  samples = math.max(3, math.min(samples, math.floor(budget_ms / 1000 / (per_op * inner))))
  local times = {}
  for i = 1, samples do
    collectgarbage("collect")
    local begin = os.clock()
    for _ = 1, inner do
      op()
    end
    times[i] = string.format("%.9g", (os.clock() - begin) / inner)
  end
  return times, inner, result
end

local mode = arg[1]
if mode == "check" then
  local workloads = read_workloads(arg[2])
  for name, lib in pairs(libraries) do
    for _, workload in ipairs(workloads) do
      local ok, result = pcall(function()
        return lib.show(lib.evaluate(lib.compile(workload[2]), lib.variables(workload[3])))
      end)
      if not ok then
        local message = is(result, celvet.CelvetError) and result.message or tostring(result)
        result = ("error: " .. message):gsub("[\t\n]", " "):sub(1, 200)
      end
      print(name .. "\t" .. workload[1] .. "\t" .. result)
    end
  end
elseif mode == "time" then
  local _, workloads = read_workloads(arg[3])
  local lines = read_lines(arg[2])
  local warmup_ms, sample_ms, samples, budget_ms = lines[1]:match("(%d+) (%d+) (%d+) (%d+)")
  warmup_ms, sample_ms, samples, budget_ms = tonumber(warmup_ms), tonumber(sample_ms), tonumber(samples), tonumber(budget_ms)
  for i = 2, #lines do
    local library, task, name = table.unpack(split(lines[i]))
    local lib, workload = libraries[library], workloads[name]
    local op
    if task == "compile" then
      op = function() return lib.compile(workload[2]) end
    else
      local program, vars = lib.compile(workload[2]), lib.variables(workload[3])
      op = function() return lib.evaluate(program, vars) end
    end
    local times, inner, result = measure(op, warmup_ms, sample_ms, samples, budget_ms)
    local shown = task == "compile" and "compiled" or lib.show(result)
    io.write(table.concat({ library, task, name, inner, shown, table.concat(times, " ") }, "\t"), "\n")
    io.flush()
  end
else
  -- Keeps COPIES programs of every workload, evaluating each once.
  local library, copies = arg[2], tonumber(arg[4])
  local workloads = read_workloads(arg[3])
  if library ~= "none" then
    local lib, kept = libraries[library], {}
    for _, workload in ipairs(workloads) do
      local vars = lib.variables(workload[3])
      for _ = 1, copies do
        local program = lib.compile(workload[2])
        lib.evaluate(program, vars)
        kept[#kept + 1] = program
      end
    end
    print(#kept)
  end
  -- Peak resident memory of this process image, from Linux.
  for line in io.lines("/proc/self/status") do
    local kib = line:match("^VmHWM:%s+(%d+)")
    if kib then
      print("peak " .. kib)
    end
  end
end
