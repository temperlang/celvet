# JSON values

`celFromJson` gives what [`celFromJsonTree`](json.temper.md#in)
gives, straight from the host language's own JSON values, with no
JSON text or `std/json` tree in between, connected for C#,
JavaScript, Lua, and Python so far:

- C#: System.Text.Json's `JsonElement`s (boxed), as a `JsonDocument`
  gives them, which must stay undisposed while the value is in use,
  and `JsonNode`s, with `null` for JSON's null. A `JsonElement`'s
  repeated names give their last value at the first one's place, as
  trees do; `JsonNode` rejects them itself, so a `JsonObject` parsed
  with them throws where a rule first looks in.
- JavaScript: plain objects, arrays, strings, numbers, booleans, and
  `null`, as `JSON.parse` gives them. Objects' members come in
  JavaScript's order, integer-like names first.
- Lua: tables, strings, numbers, and booleans, as lua-cjson and dkjson
  give them, with neither loaded by Celvet, as Rootling reads them.
  Null is `cjson.null`, dkjson's `json.null`, `temper.null`, or `nil`.
  A table is an array if its metatable says so (dkjson's
  `__jsontype`, cjson's `array_mt`), or it's `cjson.empty_array`, or
  it has an element 1, read from 1 to its length (so no holes: null
  elements need a null value); otherwise an object, so an unmarked
  empty table is `{}`. Objects' members come sorted by name, as tables
  keep no order. A table with any other metatable isn't JSON.
- Python: dicts with string keys, lists and tuples, `str`, `int`,
  `float`, `bool`, and `None`, as `json.loads` gives them.

Everywhere, and in the interpreter, it also takes a `std/json` tree.
C++, Java, and Rust have no JSON values in the box, and Celvet takes
no JSON library as a dependency until Temper libraries can declare
optional ones, so there anything else throws "JSON values aren't
supported yet in Java; use celFromJsonTree" (C++, Rust likewise).

It reads values as rules reach them: a map's or a list's entries when
a rule first looks into it, and what a rule never reaches, never. So
rules that read a few fields of a big object pay for those fields
([measurements](../docs/benchmarks.md#host-values-2026-12-30)), and
`size()` takes the host's own count, reading nothing. Every
number is a `double`, as from JSON. A number past a double's range,
or not finite, or a value of any other kind, is an error where a rule
reaches it, and throws a `CelEvaluationError` at the top. (A Python
dict's or a Lua table's key that isn't a string throws one where a
rule first looks into the map or takes its size, as no error value
can stand for a map's key; so `size()` of a Python dict checks its
keys' types, at C's speed, as reading would.) Values
must not change while the result is in use, nor hold themselves.
Since a map or list keeps what it reads, a value shared across
threads is best from `celFromJsonTree`, which reads everything up
front.

    export let celFromJson(json: AnyValue): CelValue throws CelEvaluationError {
      let value = if (json is JsonSyntaxTree) { treeValue(json as JsonSyntaxTree orelse panic()) } else { hostValue(json) };
      if (value is CelError) { throw new CelEvaluationError((value as CelError orelse panic()).message); }
      value
    }

## Reading

A value, with any map or list in it unread: each holds its JSON, and
reads it, one level, when first used.

    let treeValue(json: JsonSyntaxTree): CelValue {
      when (json) {
        is JsonObject -> new CelMap([], [], noKeys, noKeys, null, json);
        is JsonArray -> new CelList([], "atomic", [], json);
        is JsonString -> new CelString(json.content);
        else -> do { celFromJsonTree(json) } catch (e) { new CelError(e.message) };
      }
    }

A map's entries, one level, in the object's order, the last of
repeated names winning.

    let readJsonObject(json: AnyValue): CelMap {
      if (!(json is JsonObject)) { return readHostObject(json); }
      let object = json as JsonObject orelse panic();
      let keys = new ListBuilder<CelValue>();
      let values = new ListBuilder<CelValue>();
      let strings = new MapBuilder<String, Int>();
      for (let entry of object.properties.toList()) {
        let last = object.propertyValueOrNull(entry.key);
        if (last != null) {
          strings.set(entry.key, keys.length);
          keys.add(new CelString(entry.key));
          values.add(treeValue(last));
        }
      }
      new CelMap(keys.toList(), values.toList(), strings.toMap(), noKeys)
    }

    let readJsonArray(json: AnyValue): List<CelValue> {
      if (!(json is JsonArray)) { return readHostArray(json); }
      (json as JsonArray orelse panic()).elements.map { (e: JsonSyntaxTree): CelValue => treeValue(e) }
    }

A map's or list's size, without reading its entries: a tree's, or
the host's own count, or -1 where there's none that's exact.

    let jsonLength(json: AnyValue): Int {
      if (json is JsonArray) { return (json as JsonArray orelse panic()).elements.length; }
      if (!(json is JsonObject)) { return hostLength(json); }
      var n = 0;
      (json as JsonObject orelse panic()).properties.forEach { (name: String, values: List<JsonSyntaxTree>): Void =>
        if (values.length > 0) { n += 1; }
      };
      n
    }

The host's own values, connected; with none, nothing is one.

    @connected(["csharp", "js", "lua", "py"])
    let hostValue(json: AnyValue): CelValue {
      let language = jsonValuesMissingIn();
      new CelError(
        if (language == "") { "not a JSON value" } else { "JSON values aren't supported yet in ${language}; use celFromJsonTree" }
      )
    }

    @connected(["csharp", "js", "lua", "py"])
    let readHostObject(json: AnyValue): CelMap { new CelMap([], [], noKeys, noKeys) }

    @connected(["csharp", "js", "lua", "py"])
    let readHostArray(json: AnyValue): List<CelValue> { [] }

    @connected(["csharp", "js", "lua", "py"])
    let hostLength(json: AnyValue): Int { -1 }

Where Celvet reads no host values yet, the language's name, for
the error; with none, `""`.

    @connected(["cpp", "java", "rust"])
    let jsonValuesMissingIn(): String { "" }

## Tests

`jsonValuesOf` is JSON text as each of the host's own kinds of JSON
values (C#'s `JsonElement` and `JsonNode`; Lua's tables, null as
`temper.null`, with empty arrays marked as dkjson marks them, and as
lua-cjson parses it, each way it marks arrays, with `cjson.null`), as
its own parsers give them, or as `parseJson`'s tree where there's no
connected `hostValue`. `jsonOrderKept` is whether they keep an
object's order (Lua's tables don't), and `oddJsonValues` values the
host can make whose maps have keys that aren't strings, or (C#'s
`JsonNode`) repeated names.

    @connected(["csharp", "js", "lua", "py"])
    @keep
    let jsonValuesOf(text: String): List<AnyValue> { [parseJson(text) orelse panic()] }

    @connected(["lua"])
    @keep
    let jsonOrderKept(): Boolean { true }

    @connected(["csharp", "lua", "py"])
    @keep
    let oddJsonValues(): List<AnyValue> { [] }

    let fromJsonValue(json: AnyValue): String {
      do { celFromJson(json).toString() } catch (e) { "error(${e.message})" }
    }

    let jsonVars(json: AnyValue): Map<String, CelValue> {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("x", celFromJson(json) orelse panic());
      vars.toMap()
    }

Each value and tree gives what `celFromJsonTree` gives from the same
text: repeated names give their last value, at the name's first
place. Where the host's values keep no order, they're compared with
CEL's `==`.

    test("JSON values") {
      let texts = [
        "null", "true", "false", "\"a\\u00e9\\n\"", "0", "-0.0", "1.5", "-3e2", "9007199254740993",
        "100000000000000000000", "[]", "{}", "[1, [2, [3]], {\"a\": []}]",
        "{\"b\": 1, \"a\": [2.5, null, \"x\"], \"c\": {\"d\": true}}",
        "{\"x\": 1, \"y\": 2, \"x\": 3}",
        "[null, [null], {\"a\": null, \"b\": []}, [[]], {\"c\": {}}, [{}, [], null]]",
      ];
      let same = CelProgram.compile("x == y") orelse panic();
      for (let text of texts) {
        let expected = fromJson(text);
        assert(fromJsonValue(parseJson(text) orelse panic()) == expected) { "tree ${text}" };
        for (let json of jsonValuesOf(text)) {
          let got = fromJsonValue(json);
          if (jsonOrderKept() || startsWithText(expected, "error(")) {
            assert(got == expected) { "value ${text}: ${got}, not ${expected}" };
          } else {
            let vars = new MapBuilder<String, CelValue>();
            vars.set("x", celFromJson(json) orelse panic());
            vars.set("y", celFromJsonTree(parseJson(text) orelse panic()) orelse panic());
            assert(outcome(same, vars) == "true") { "value ${text}: ${got}, not ${expected}" };
          }
        }
      }
    }

Values evaluate as `celFromJsonTree`'s do.

    test("JSON value variables") {
      for (let json of jsonValuesOf("{\"name\": \"Ada\", \"age\": 36, \"roles\": [\"admin\"]}")) {
        let vars = new MapBuilder<String, CelValue>();
        vars.set("user", celFromJson(json) orelse panic());
        let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles && user.name.startsWith('A') && has(user.name) && !has(user.x)") orelse panic();
        assert(outcome(program, vars) == "true");
        let order = if (jsonOrderKept()) { "user.map(k, k) == ['name', 'age', 'roles']" } else { "user.map(k, k) == ['age', 'name', 'roles']" };
        let keys = CelProgram.compile("${order} && size(user) == 3 && user == {'name': 'Ada', 'age': 36.0, 'roles': ['admin']}") orelse panic();
        assert(outcome(keys, vars) == "true");
        let lists = CelProgram.compile("user.roles + ['x'] == ['admin', 'x'] && user.roles[0] == 'admin' && size(user.roles) == 1 && {'a': user}.a.roles == ['admin']") orelse panic();
        assert(outcome(lists, vars) == "true");
      }
    }

A map's or list's size is the same before its entries are read as
after, and as `celFromJsonTree`'s, for values and trees, a tree's
names with no values (which only a program builds) not counted. (The
objects' names are in order, as Lua gives them.)

    test("JSON value sizes") {
      let texts = [
        "[]", "{}", "[1, [2, 3], {}, [], null]", "{\"a\": 1, \"b\": [1, 2], \"c\": {}, \"d\": {\"e\": 1}}",
        "{\"x\": 1, \"y\": [], \"x\": [3, 4, 5]}",
      ];
      let sizes = CelProgram.compile(
        "[size(x)] + (type(x) == list ? x.map(e, type(e) in [list, map] ? size(e) : -1) : x.map(k, type(x[k]) in [list, map] ? size(x[k]) : -1))"
      ) orelse panic();
      for (let text of texts) {
        let tree = new MapBuilder<String, CelValue>();
        tree.set("x", celFromJsonTree(parseJson(text) orelse panic()) orelse panic());
        let expected = outcome(sizes, tree);
        let values = new ListBuilder<AnyValue>();
        values.addAll(jsonValuesOf(text));
        values.add(parseJson(text) orelse panic());
        for (let json of values.toList()) {
          let vars = jsonVars(json);
          let lazy = outcome(sizes, vars);
          let read = outcome(sizes, vars);
          assert(lazy == expected) { "unread ${text}: ${lazy}, not ${expected}" };
          assert(read == expected) { "read ${text}: ${read}, not ${expected}" };
          let total = outcome(CelProgram.compile("size(x)") orelse panic(), jsonVars(json));
          assert(startsWithText(expected, "[${total},") || expected == "[${total}]") { "size ${text}: ${total}, not ${expected}" };
        }
      }
      let hollow = new JsonObject(new Map<String, List<JsonSyntaxTree>>([
        new Pair<String, List<JsonSyntaxTree>>("a", []),
        new Pair<String, List<JsonSyntaxTree>>("b", [new JsonInt64(1i64)]),
      ]));
      assert(outcome(CelProgram.compile("size(x)") orelse panic(), jsonVars(hollow)) == "1");
      assert(outcome(CelProgram.compile("x.map(k, k)") orelse panic(), jsonVars(hollow)) == "[\"b\"]");
    }

What isn't JSON, or is out of a double's range, throws at the top,
and inside, is an error where a rule reaches it, and nowhere else. A
map whose keys aren't all strings throws where a rule first looks
into it or takes its size. Where Celvet reads no host values, a
value that isn't a tree throws, saying so.

    test("JSON value errors") {
      for (let json of jsonValuesOf("1e400")) {
        assert(startsWithText(fromJsonValue(json), "error(JSON number out of range")) { fromJsonValue(json) };
      }
      let missing = jsonValuesMissingIn();
      let notJson = if (missing == "") { "not a JSON value" } else { "JSON values aren't supported yet in ${missing}; use celFromJsonTree" };
      assert(fromJsonValue(celNull) == "error(${notJson})") { fromJsonValue(celNull) };
      let text = "{\"a\": [1, -1e400], \"b\": {\"c\": 1e999}, \"d\": 2}";
      let values = new ListBuilder<AnyValue>();
      values.addAll(jsonValuesOf(text));
      values.add(parseJson(text) orelse panic());
      for (let json of values.toList()) {
        let vars = jsonVars(json);
        let fine = CelProgram.compile("x.d == 2.0 && size(x.a) == 2 && x.a[0] == 1.0 && size(x.b) == 1 && has(x.b.c)") orelse panic();
        assert(outcome(fine, vars) == "true");
        assert(startsWithText(outcome(CelProgram.compile("x.a[1]") orelse panic(), vars), "error(JSON number out of range"));
        assert(startsWithText(outcome(CelProgram.compile("x.b.c + 1.0") orelse panic(), vars), "error(JSON number out of range"));
      }
      for (let json of oddJsonValues()) {
        for (let source of ["size(x)", "x.map(k, k)", "size(x)"]) {
          let got = outcome(CelProgram.compile(source) orelse panic(), jsonVars(json));
          assert(startsWithText(got, "error(JSON object keys must be strings") || startsWithText(got, "error(JsonObject has repeated names")) { "${source}: ${got}" };
        }
      }
    }
