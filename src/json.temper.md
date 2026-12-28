# JSON in and out

Hosts pass plain JSON data as variables, and take results back as
JSON, with `std/json`'s trees, as CEL maps values to and from JSON
(`google.protobuf.Value`, by protobuf's JSON mapping, as cel-go does).

    let {
      JsonArray, JsonBoolean, JsonFloat64, JsonInt64, JsonNull, JsonNumeric, JsonObject, JsonString,
      JsonSyntaxTree,
    } = import("std/json");

## In

`celFromJson` gives JSON's value as CEL sees it: `null`, a bool, a
string, a list, a map with string keys (in the object's order, the
last of repeated keys winning, as most JSON readers do), and every
number a `double`, as JSON's numbers are. So `user.age >= 18` works
on `{"age": 42}`, since numbers compare across types, but
`user.age + 1` has no overload (`int(user.age) + 1` does). A number
too large for a double throws a `CelEvaluationError`.

    export let celFromJson(json: JsonSyntaxTree): CelValue throws CelEvaluationError {
      when (json) {
        is JsonNull -> celNull;
        is JsonBoolean -> celBool(json.content);
        is JsonString -> new CelString(json.content);
        is JsonNumeric -> do {
          let token = json.asJsonNumericToken();
          // A JSON integer past 2^53 rounds, as JSON readers do.
          let x = when (json) {
            is JsonInt64 -> intToDouble(json.content);
            else -> json.asFloat64() orelse NaN;
          };
          if (x == NaN || x == Infinity || x == -Infinity) {
            throw new CelEvaluationError("JSON number out of range: ${token}");
          }
          new CelDouble(x)
        }
        is JsonArray -> do {
          let items = new ListBuilder<CelValue>();
          for (let element of json.elements) { items.add(try celFromJson(element)); }
          new CelList(items.toList())
        }
        is JsonObject -> do {
          let values = new MapBuilder<String, CelValue>();
          for (let entry of json.properties.toList()) {
            let last = json.propertyValueOrNull(entry.key);
            if (last != null) { values.set(entry.key, try celFromJson(last)); }
          }
          celStringMap(values)
        }
      }
    }

## Out

`celToJson` gives a value as JSON, by protobuf's mapping:

- `null`, bools, strings, lists, and maps with string keys as they
  are, and a Kubernetes [object](k8s-schemas.temper.md#values) as its
  data was; a map with any other key throws.
- `int` and `uint` as numbers within ±(2^53 - 1), where every JSON
  reader keeps them exact, and as decimal strings past that
  (`"9007199254740993"`), as cel-go writes them.
- `double` as a number, but NaN and the infinities as the strings
  `"NaN"`, `"Infinity"`, and `"-Infinity"`, which JSON has no
  numbers for.
- `bytes` as base64 strings, with padding.
- Timestamps and durations as their `string()` text
  (`"2009-02-13T23:31:30Z"`, `"1.5s"`).

Types, optionals, IP addresses and CIDR ranges (as in cel-go), and
errors have no JSON, and throw a `CelEvaluationError`, as `evaluate`
does for an error.

Lossy, by design: a JSON reader can't tell `1`, `1u`, and `1.0`
apart, nor bytes, timestamps, durations, and big integers from
strings, so `celFromJson(celToJson(v))` is `v` only for null, bools,
strings, doubles, and lists and maps of those.

    export let celToJson(value: CelValue): JsonSyntaxTree throws CelEvaluationError {
      when (value) {
        is CelNull -> new JsonNull();
        is CelBool -> new JsonBoolean(value.value);
        is CelInt -> if (value.value <= maxSafeJson && value.value >= -maxSafeJson) {
          new JsonInt64(value.value)
        } else {
          new JsonString(value.value.toString())
        };
        is CelUint -> if (value.bits >= 0i64 && value.bits <= maxSafeJson) {
          new JsonInt64(value.bits)
        } else {
          new JsonString(uintToString(value.bits))
        };
        is CelDouble -> do {
          let x = value.value;
          if (x == NaN) {
            new JsonString("NaN")
          } else if (x == Infinity) {
            new JsonString("Infinity")
          } else if (x == -Infinity) {
            new JsonString("-Infinity")
          } else {
            new JsonFloat64(x)
          }
        }
        is CelString -> new JsonString(value.value);
        is CelBytes -> new JsonString(base64(value.bytes));
        is CelTimestamp -> new JsonString(timestampText(value));
        is CelDuration -> new JsonString(durationText(value));
        is CelList -> do {
          let elements = new ListBuilder<JsonSyntaxTree>();
          for (let item of value.items) { elements.add(try celToJson(item)); }
          new JsonArray(elements.toList())
        }
        is CelMap -> do {
          let properties = new MapBuilder<String, List<JsonSyntaxTree>>();
          let unknown = value.unknownFields;
          for (var i = 0; i < value.keys.length; i += 1) {
            let key = value.keys[i];
            if (!(key is CelString)) {
              throw new CelEvaluationError("JSON object keys must be strings, not ${typeName(key)}");
            }
            let name = (key as CelString orelse panic()).value;
            // A Kubernetes object's fields by the data's names.
            properties.set(if (unknown == null) { name } else { k8sUnescape(name) ?? name }, [try celToJson(value.values[i])]);
          }
          if (unknown != null) {
            for (var i = 0; i < unknown.keys.length; i += 1) {
              properties.set((unknown.keys[i] as CelString orelse panic()).value, [try celToJson(unknown.values[i])]);
            }
          }
          new JsonObject(properties.toMap())
        }
        is CelType -> throw new CelEvaluationError("type values have no JSON form");
        is CelOptional -> throw new CelEvaluationError("optional values have no JSON form");
        is CelIp -> throw new CelEvaluationError("net.IP values have no JSON form");
        is CelCidr -> throw new CelEvaluationError("net.CIDR values have no JSON form");
        is CelUrl -> throw new CelEvaluationError("kubernetes.URL values have no JSON form");
        is CelFormat -> throw new CelEvaluationError("kubernetes.NamedFormat values have no JSON form");
        is CelSemver -> throw new CelEvaluationError("kubernetes.Semver values have no JSON form");
        is CelQuantity -> throw new CelEvaluationError("kubernetes.Quantity values have no JSON form");
        is CelError -> throw new CelEvaluationError(value.message);
      }
    }

    let maxSafeJson = 9_007_199_254_740_991i64;

Base64 (RFC 4648's standard alphabet, padded), as protobuf's JSON
writes bytes.

    let base64Digits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

    let base64(bytes: List<Int>): String {
      let digits = codePoints(base64Digits);
      let out = new StringBuilder();
      for (var i = 0; i < bytes.length; i += 3) {
        let left = bytes.length - i;
        let n = (bytes[i] << 16) | ((if (left > 1) { bytes[i + 1] } else { 0 }) << 8) | (if (left > 2) { bytes[i + 2] } else { 0 });
        out.appendCodePoint(digits[(n >> 18) & 63]) orelse panic();
        out.appendCodePoint(digits[(n >> 12) & 63]) orelse panic();
        if (left > 1) { out.appendCodePoint(digits[(n >> 6) & 63]) orelse panic(); } else { out.append("="); }
        if (left > 2) { out.appendCodePoint(digits[n & 63]) orelse panic(); } else { out.append("="); }
      }
      out.toString()
    }

## Tests

    let { JsonTextProducer, parseJson } = import("std/json");

`json` is a value's JSON text, or `error(message)`; `fromJson` the
CEL text of JSON text's value.

    let json(source: String): String {
      do {
        let value = CelProgram.compile(source).evaluate(noVars);
        let out = new JsonTextProducer();
        celToJson(value).produce(out);
        out.toJsonString()
      } catch (e) {
        "error(${e.message})"
      }
    }

    let fromJson(text: String): String {
      do { celFromJson(parseJson(text)).toString() } catch (e) { "error(${e.message})" }
    }

    test("JSON in") {
      assert(fromJson("null") == "null");
      assert(fromJson("[true, false, \"a\\u00e9\"]") == "[true, false, \"a\u{E9}\"]");
      assert(fromJson("{\"b\": 1, \"a\": [2.5, -3e2]}") == "{\"b\": 1.0, \"a\": [2.5, -300.0]}");
      assert(fromJson("{\"x\": 1, \"y\": 2, \"x\": 3}") == "{\"x\": 3.0, \"y\": 2.0}");
      assert(fromJson("9007199254740993") == "9.007199254740992e+15");
      assert(fromJson("{}") == "{}");
      assert(startsWithText(fromJson("1e400"), "error(JSON number out of range"));
    }

Plain JSON data as a variable, as a host passes it.

    test("JSON variables") {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("user", celFromJson(parseJson("{\"name\": \"Ada\", \"age\": 36, \"roles\": [\"admin\"]}")) orelse panic());
      let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles && user.name.startsWith('A')") orelse panic();
      assert(outcome(program, vars) == "true");
      let sum = CelProgram.compile("int(user.age) + 1") orelse panic();
      assert(outcome(sum, vars) == "37");
      let mixed = CelProgram.compile("user.age + 1") orelse panic();
      assert(startsWithText(outcome(mixed, vars), "error(found no matching overload"));
    }

    test("JSON out") {
      assert(json("null") == "null");
      assert(json("[true, 'a\\n', 0.5, -2]") == "[true,\"a\\n\",0.5,-2]");
      assert(json("{'b': {'c': []}, 'a': 1u}") == "{\"b\":{\"c\":[]},\"a\":1}");
      assert(json("[9007199254740991, -9007199254740991, 9007199254740992, -9223372036854775808]") == "[9007199254740991,-9007199254740991,\"9007199254740992\",\"-9223372036854775808\"]");
      assert(json("[9007199254740991u, 18446744073709551615u]") == "[9007199254740991,\"18446744073709551615\"]");
      assert(json("[double('NaN'), double('Infinity'), double('-Infinity')]") == "[\"NaN\",\"Infinity\",\"-Infinity\"]");
      assert(json("[b'', b'f', b'fo', b'foo', b'\\xff\\xfe']") == "[\"\",\"Zg==\",\"Zm8=\",\"Zm9v\",\"//4=\"]");
      assert(json("[timestamp('2009-02-13T23:31:30.5Z'), duration('-1m1ms')]") == "[\"2009-02-13T23:31:30.5Z\",\"-60.001s\"]");
      assert(json("{1: 'a'}") == "error(JSON object keys must be strings, not int)");
      assert(startsWithText(json("[int]"), "error("));
      assert(startsWithText(json("1 / 0"), "error(division by zero"));
      let whole = celToJson(new CelDouble(36.0)) orelse panic();
      assert(whole is JsonFloat64 && (whole as JsonFloat64 orelse panic()).content == 36.0);
    }

The README's examples of timestamps and JSON.

    test("readme JSON and time example") {
      assert(run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')") == "timestamp(\"2009-02-14T01:01:30Z\")");
      let data = new MapBuilder<String, CelValue>();
      data.set("user", celFromJson(parseJson("{\"age\": 36, \"roles\": [\"admin\"]}")) orelse panic());
      let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles") orelse panic();
      assert(outcome(program, data) == "true");
      let out = new JsonTextProducer();
      (celToJson(new CelList([new CelInt(1i64), new CelBytes([255])])) orelse panic()).produce(out);
      assert((out.toJsonString() orelse panic()) == "[1,\"/w==\"]");
    }

What JSON can't tell apart comes back as strings and doubles.

    test("JSON round trips") {
      let value = CelProgram.compile("{'a': [1.5, null, 'x'], 'b': true}").evaluate(noVars) orelse panic();
      assert((celFromJson(celToJson(value) orelse panic()) orelse panic()).toString() == value.toString());
      assert((celFromJson(celToJson(new CelInt(2i64)) orelse panic()) orelse panic()).toString() == "2.0");
    }
