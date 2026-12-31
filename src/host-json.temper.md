# JSON values

`celFromJson` gives what [`celFromJsonTree`](json.temper.md#in)
gives, straight from the host language's own JSON values, with no
JSON text or `std/json` tree in between, connected for JavaScript and
Python so far:

- JavaScript: plain objects, arrays, strings, numbers, booleans, and
  `null`, as `JSON.parse` gives them. Objects' members come in
  JavaScript's order, integer-like names first.
- Python: dicts with string keys, lists and tuples, `str`, `int`,
  `float`, `bool`, and `None`, as `json.loads` gives them.

Everywhere, and in the interpreter, it also takes a `std/json` tree.

It reads values as rules reach them: a map's or a list's entries when
a rule first looks into it, and what a rule never reaches, never. So
rules that read a few fields of a big object pay for those fields
([measurements](../docs/benchmarks.md#host-values-2026-12-30)). Every
number is a `double`, as from JSON. A number past a double's range,
or not finite, or a value of any other kind, is an error where a rule
reaches it, and throws a `CelEvaluationError` at the top. (A Python
dict's key that isn't a string throws one where a rule first looks
into the dict, as no error value can stand for a map's key.) Values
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

The host's own values, connected; with none, nothing is one.

    @connected(["js", "py"])
    let hostValue(json: AnyValue): CelValue { new CelError("not a JSON value") }

    @connected(["js", "py"])
    let readHostObject(json: AnyValue): CelMap { new CelMap([], [], noKeys, noKeys) }

    @connected(["js", "py"])
    let readHostArray(json: AnyValue): List<CelValue> { [] }

## Tests

`jsonValueOf` is JSON text as the host's own values, as its own
parser gives them, or as `parseJson`'s tree where there's no connected
`hostValue`.

    @connected(["js", "py"])
    @keep
    let jsonValueOf(text: String): AnyValue { parseJson(text) orelse panic() }

    let fromJsonValue(json: AnyValue): String {
      do { celFromJson(json).toString() } catch (e) { "error(${e.message})" }
    }

The host's values, and trees, give what `celFromJsonTree` gives from
the same text: repeated names give their last value, at the name's
first place.

    test("JSON values") {
      let texts = [
        "null", "true", "false", "\"a\\u00e9\\n\"", "0", "-0.0", "1.5", "-3e2", "9007199254740993",
        "100000000000000000000", "[]", "{}", "[1, [2, [3]], {\"a\": []}]",
        "{\"b\": 1, \"a\": [2.5, null, \"x\"], \"c\": {\"d\": true}}",
        "{\"x\": 1, \"y\": 2, \"x\": 3}",
      ];
      for (let text of texts) {
        let expected = fromJson(text);
        assert(fromJsonValue(jsonValueOf(text)) == expected) { "value ${text}: ${fromJsonValue(jsonValueOf(text))}, not ${expected}" };
        assert(fromJsonValue(parseJson(text) orelse panic()) == expected) { "tree ${text}" };
      }
    }

Values evaluate as `celFromJsonTree`'s do.

    test("JSON value variables") {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("user", celFromJson(jsonValueOf("{\"name\": \"Ada\", \"age\": 36, \"roles\": [\"admin\"]}")) orelse panic());
      let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles && user.name.startsWith('A') && has(user.name) && !has(user.x)") orelse panic();
      assert(outcome(program, vars) == "true");
      let keys = CelProgram.compile("user.map(k, k) == ['name', 'age', 'roles'] && size(user) == 3 && user == {'name': 'Ada', 'age': 36.0, 'roles': ['admin']}") orelse panic();
      assert(outcome(keys, vars) == "true");
      let lists = CelProgram.compile("user.roles + ['x'] == ['admin', 'x'] && user.roles[0] == 'admin' && size(user.roles) == 1 && {'a': user}.a.roles == ['admin']") orelse panic();
      assert(outcome(lists, vars) == "true");
    }

What isn't JSON, or is out of a double's range, throws at the top,
and inside, is an error where a rule reaches it, and nowhere else.

    test("JSON value errors") {
      assert(startsWithText(fromJsonValue(jsonValueOf("1e400")), "error(JSON number out of range")) { fromJsonValue(jsonValueOf("1e400")) };
      assert(fromJsonValue(celNull) == "error(not a JSON value)");
      let text = "{\"a\": [1, -1e400], \"b\": {\"c\": 1e999}, \"d\": 2}";
      for (let json of [jsonValueOf(text), parseJson(text) orelse panic()]) {
        let vars = new MapBuilder<String, CelValue>();
        vars.set("x", celFromJson(json) orelse panic());
        let fine = CelProgram.compile("x.d == 2.0 && size(x.a) == 2 && x.a[0] == 1.0 && size(x.b) == 1 && has(x.b.c)") orelse panic();
        assert(outcome(fine, vars) == "true");
        assert(startsWithText(outcome(CelProgram.compile("x.a[1]") orelse panic(), vars), "error(JSON number out of range"));
        assert(startsWithText(outcome(CelProgram.compile("x.b.c + 1.0") orelse panic(), vars), "error(JSON number out of range"));
      }
    }
