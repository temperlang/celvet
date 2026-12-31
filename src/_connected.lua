local _connected = {}

do
  -- Celvet's connected code for Lua, inlined in its module, so it reads
  -- `temper` and the module's own locals (`CelMap`, `parseJson`, …).

  local getmetatable, next, pairs, rawget, setmetatable, sort, type =
    getmetatable, next, pairs, rawget, setmetatable, table.sort, type
  local loaded = package.loaded

  -- What lua-cjson or dkjson has as `field`, if it's loaded, so Celvet
  -- loads neither: cjson's `null` is a light userdata.
  ---@param library string
  ---@param field string
  local function libraryValue(library, field)
    local t = loaded[library]
    return type(t) == "table" and rawget(t, field) or nil
  end

  local function cjsonValue(field)
    return libraryValue("cjson", field) or libraryValue("cjson.safe", field)
  end

  -- A table's kind, as lua-cjson and dkjson make them: "array" if its
  -- metatable marks it so (dkjson's `__jsontype`, cjson's `array_mt`),
  -- "object" if it marks it so, else "array" if it has an element 1, and
  -- "object" if not; "null" for dkjson's null and Temper's, and nil for
  -- a table with a metatable of something else, a Temper object's too.
  ---@param t table
  ---@return string?
  local function tableKind(t)
    local mt = getmetatable(t)
    if mt == nil then
      return t[1] ~= nil and "array" or "object"
    end
    if type(mt) == "table" then
      local mark = rawget(mt, "__jsontype")
      if mark == "array" or mark == "object" then
        return mark
      end
      if mt == cjsonValue("array_mt") or mt == cjsonValue("empty_array_mt") then
        return "array"
      end
    end
    if t == temper.null or t == libraryValue("dkjson", "null") then
      return "null"
    end
    return nil
  end

  local noItems = {}

  ---Celvet's hostValue for Lua: a value as lua-cjson or dkjson gives it
  ---(tables, strings, numbers, booleans, and their nulls), with a table
  ---left unread, or an error for anything else.
  ---@param json any
  ---@return celvet.CelValue
  function _connected.hostValue(json)
    local t = type(json)
    if t == "string" then
      return CelString(json)
    elseif t == "number" then
      -- Finite: x - x is 0, and NaN for NaN and the infinities.
      if json - json == 0 then
        return CelDouble(json + 0.0)
      end
      return CelError("JSON number out of range: " .. tostring(json))
    elseif t == "boolean" then
      return celBool(json)
    elseif t == "table" then
      local kind = tableKind(json)
      if kind == "object" then
        return CelMap(noItems, noItems, noKeys, noKeys, temper.null, json)
      elseif kind == "array" then
        return CelList(noItems, "atomic", noItems, json)
      elseif kind == "null" then
        return celNull
      end
    elseif json == nil or (t == "userdata" and json == cjsonValue("null")) then
      return celNull
    elseif t == "userdata" and json == cjsonValue("empty_array") then
      return CelList(noItems)
    end
    return CelError("not a JSON value")
  end

  -- An object's names, sorted, since tables keep no order; any key that
  -- isn't a string throws.
  ---@param t table
  ---@return string[]
  local function sortedNames(t)
    local names, n = {}, 0
    for name in pairs(t) do
      if type(name) ~= "string" then
        error(CelEvaluationError("JSON object keys must be strings, not " .. type(name)))
      end
      n = n + 1
      names[n] = name
    end
    sort(names)
    return names
  end

  ---A table's members, one level, sorted by name.
  ---@param json any
  ---@return celvet.CelMap
  function _connected.readHostObject(json)
    local keys, values = {}, {}
    local index = temper.mapbuilder_constructor()
    if type(json) == "table" then
      local value = _connected.hostValue
      for i, name in ipairs(sortedNames(json)) do
        temper.mapbuilder_set(index, name, i - 1)
        keys[i] = CelString(name)
        values[i] = value(json[name])
      end
    end
    return CelMap(keys, values, temper.mapped_tomap(index), noKeys)
  end

  ---A table's items, one level, 1 to its length.
  ---@param json any
  ---@return celvet.CelValue[]
  function _connected.readHostArray(json)
    local items = {}
    if type(json) == "table" then
      local value = _connected.hostValue
      for i = 1, #json do
        items[i] = value(json[i])
      end
    end
    return items
  end

  ---A table's size, without reading its members, or -1. An object's
  ---keys must all be strings, as when it's read.
  ---@param json any
  ---@return integer
  function _connected.hostLength(json)
    if type(json) ~= "table" then
      return -1
    end
    local kind = tableKind(json)
    if kind == "array" then
      return #json
    elseif kind ~= "object" then
      return -1
    end
    local n = 0
    for name in pairs(json) do
      if type(name) ~= "string" then
        error(CelEvaluationError("JSON object keys must be strings, not " .. type(name)))
      end
      n = n + 1
    end
    return n
  end

  local cjsonNoted = false

  -- lua-cjson, for tests. Temper libraries can't declare test-only
  -- dependencies yet, so it's looked for here: missing, it fails the
  -- tests, saying how to install it, unless `LUA_CJSON_OPTIONAL` is set,
  -- when the tests read no cjson values, saying so once on stderr.
  local function testCjson()
    local ok, cjson = pcall(require, "cjson")
    if ok then
      return cjson
    elseif os.getenv("LUA_CJSON_OPTIONAL") == nil then
      error("lua-cjson isn't installed, which the Lua tests need: see README.md's Development, or set LUA_CJSON_OPTIONAL=1 to test without it", 0)
    elseif not cjsonNoted then
      cjsonNoted = true
      io.stderr:write("note: lua-cjson isn't installed, so the Lua tests read no cjson values\n")
    end
    return nil
  end

  -- A copy of a cjson value (from `decode_array_with_array_mt(true)`)
  -- with plain arrays, and empty ones as `emptyArray()` gives them.
  local function remarked(value, cjson, emptyArray)
    if type(value) ~= "table" then
      return value
    end
    local out = {}
    for key, child in pairs(value) do
      out[key] = remarked(child, cjson, emptyArray)
    end
    if getmetatable(value) == cjson.array_mt and next(value) == nil then
      return emptyArray()
    end
    return out
  end

  -- Whether a cjson value (as above) has an empty array in it.
  local function hasEmptyArray(value, cjson)
    if type(value) ~= "table" then
      return false
    elseif getmetatable(value) == cjson.array_mt and next(value) == nil then
      return true
    end
    for _, child in pairs(value) do
      if hasEmptyArray(child, cjson) then
        return true
      end
    end
    return false
  end

  -- JSON text as lua-cjson gives it, each way it can: arrays marked with
  -- `array_mt` (`decode_array_with_array_mt(true)`); plain, with empty
  -- arrays as `cjson.empty_array`, and as tables marked with
  -- `empty_array_mt`; and cjson's default, all plain, only where there's
  -- no empty array, which it reads as `{}`. Nulls are `cjson.null`.
  ---@param text string
  ---@param values any[]
  local function addCjsonValues(text, values)
    local cjson = testCjson()
    if cjson == nil then
      return
    end
    local marking = cjson.new()
    marking.decode_array_with_array_mt(true)
    local marked = marking.decode(text)
    local n = #values
    values[n + 1] = marked
    values[n + 2] = remarked(marked, cjson, function() return cjson.empty_array end)
    values[n + 3] = remarked(marked, cjson, function() return setmetatable({}, cjson.empty_array_mt) end)
    if not hasEmptyArray(marked, cjson) then
      values[n + 4] = cjson.decode(text)
    end
  end

  ---JSON text as Lua's own values, for tests: tables built from
  ---`parseJson`'s tree, as lua-cjson and dkjson give them, empty arrays
  ---marked as dkjson marks them, other arrays and objects plain, and
  ---null `temper.null`; then as lua-cjson parses it, each way it can.
  ---@param text string
  ---@return any[]
  function _connected.jsonValuesOf(text)
    local arrayMark = { __jsontype = "array" }
    local function convert(node)
      if temper.instance_of(node, JsonObject) then
        local out = {}
        for _, entry in ipairs(temper.mapped_tolist(node.properties)) do
          local last = node:propertyValueOrNull(entry.key)
          if not temper.is_null(last) then
            out[entry.key] = convert(last)
          end
        end
        return out
      elseif temper.instance_of(node, JsonArray) then
        local out = {}
        for i, element in ipairs(node.elements) do
          out[i] = convert(element)
        end
        if next(out) == nil then
          setmetatable(out, arrayMark)
        end
        return out
      elseif temper.instance_of(node, JsonString) or temper.instance_of(node, JsonBoolean) then
        return node.content
      elseif temper.instance_of(node, JsonNull) then
        return temper.null
      end
      -- A number: an int, a double, or number text; Lua 5.1's Int64s
      -- are Temper's own, where cjson gives doubles.
      local n = node.content
      if type(n) == "string" then
        return tonumber(n)
      elseif type(n) == "number" then
        return n
      end
      return temper.int64_tofloat64unsafe(n)
    end
    local values = { convert(parseJson(text)) }
    addCjsonValues(text, values)
    return values
  end

  ---Lua's tables keep no order, so objects' members come sorted.
  ---@return boolean
  function _connected.jsonOrderKept()
    return false
  end

  ---Objects whose keys aren't all strings, for tests.
  ---@return any[]
  function _connected.oddJsonValues()
    return { { [true] = 1 }, { a = 1, [2.5] = 2 } }
  end
end
