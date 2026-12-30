# Host JSON values

**Experimental.** `celFromHostJson` gives what
[`celFromJson`](json.temper.md#in) gives, straight from the host
language's own JSON values, with no JSON text or `std/json` tree in
between, for JavaScript and Python only so far:

- JavaScript: plain objects, arrays, strings, numbers, booleans, and
  `null`, as `JSON.parse` gives them. Objects' members come in
  JavaScript's order, integer-like names first.
- Python: dicts with string keys, lists and tuples, `str`, `int`,
  `float`, `bool`, and `None`, as `json.loads` gives them.

Every number is a `double`, as from JSON. A number past a double's
range, or not finite, throws a `CelEvaluationError`, as does a value
of any other kind. Values must not change while they're read, nor
hold themselves.

Everywhere, and in the interpreter, it also takes a `std/json` tree,
as `celFromJson` does. On a typical Kubernetes object, a Deployment,
it's 11 times faster in JavaScript and 21 in Python than writing the
object out as text for `parseJson` and `celFromJson`, and 3 and 2
times faster than a walk of the host's own with `celStringMap`
([measurements](../docs/benchmarks.md#host-values-2026-12-30)).

    @connected(["js", "py"])
    export let celFromHostJson(json: AnyValue): CelValue throws CelEvaluationError {
      if (json is JsonSyntaxTree) { return try celFromJson(json as JsonSyntaxTree orelse panic()); }
      throw new CelEvaluationError("not a JSON value");
    }

## Tests

`hostJsonOf` is JSON text as the host's own values, as its own parser
gives them, or as `parseJson`'s tree where there's no connected
`celFromHostJson`.

    @connected(["js", "py"])
    @keep
    let hostJsonOf(text: String): AnyValue { parseJson(text) orelse panic() }

    let fromHost(json: AnyValue): String {
      do { celFromHostJson(json).toString() } catch (e) { "error(${e.message})" }
    }

The host's values, and trees, give what `celFromJson` gives from the
same text: repeated names give their last value, at the name's first
place.

    test("host JSON values") {
      let texts = [
        "null", "true", "false", "\"a\\u00e9\\n\"", "0", "-0.0", "1.5", "-3e2", "9007199254740993",
        "100000000000000000000", "[]", "{}", "[1, [2, [3]], {\"a\": []}]",
        "{\"b\": 1, \"a\": [2.5, null, \"x\"], \"c\": {\"d\": true}}",
        "{\"x\": 1, \"y\": 2, \"x\": 3}",
      ];
      for (let text of texts) {
        let expected = fromJson(text);
        assert(fromHost(hostJsonOf(text)) == expected) { "host ${text}: ${fromHost(hostJsonOf(text))}, not ${expected}" };
        assert(fromHost(parseJson(text) orelse panic()) == expected) { "tree ${text}" };
      }
    }

Values evaluate as `celFromJson`'s do.

    test("host JSON variables") {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("user", celFromHostJson(hostJsonOf("{\"name\": \"Ada\", \"age\": 36, \"roles\": [\"admin\"]}")) orelse panic());
      let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles && user.name.startsWith('A') && has(user.name) && !has(user.x)") orelse panic();
      assert(outcome(program, vars) == "true");
      let keys = CelProgram.compile("user.map(k, k) == ['name', 'age', 'roles'] && size(user) == 3 && user == {'name': 'Ada', 'age': 36.0, 'roles': ['admin']}") orelse panic();
      assert(outcome(keys, vars) == "true");
    }

Out of a double's range, and what isn't JSON, throw.

    test("host JSON errors") {
      assert(startsWithText(fromHost(hostJsonOf("1e400")), "error(JSON number out of range")) { fromHost(hostJsonOf("1e400")) };
      assert(startsWithText(fromHost(hostJsonOf("[-1e400]")), "error(JSON number out of range"));
      assert(fromHost(celNull) == "error(not a JSON value)");
      assert(startsWithText(fromHost(hostJsonOf("{\"a\": [1, {\"b\": 1e999}]}")), "error(JSON number out of range"));
    }
