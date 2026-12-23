# CEL text tests

Every value's `toString()` is CEL source for it, which compiles and
evaluates back to the same value, and the same text.

    let text(source: String): String {
      let program = CelProgram.compile(source) orelse panic();
      (program.evaluate(noVars) orelse panic()).toString()
    }

`roundTrips` checks that `v`'s text is `expected`, and that compiling
and evaluating it gives a value with the same text again.

    let roundTrips(v: CelValue, expected: String): Boolean {
      let shown = v.toString();
      shown == expected && text(shown) == expected
    }

    test("scalars as CEL text") {
      assert(roundTrips(celNull, "null"));
      assert(roundTrips(celTrue, "true") && roundTrips(celFalse, "false"));
      assert(roundTrips(new CelInt(0i64), "0"));
      assert(roundTrips(new CelInt(-5i64), "-5"));
      assert(roundTrips(new CelInt(0x7FFF_FFFF_FFFF_FFFFi64), "9223372036854775807"));
      assert(roundTrips(new CelInt(-0x7FFF_FFFF_FFFF_FFFFi64 - 1i64), "-9223372036854775808"));
      assert(roundTrips(new CelUint(0i64), "0u"));
      assert(roundTrips(new CelUint(-1i64), "18446744073709551615u"));
      assert(roundTrips(new CelType("int"), "int"));
      assert(roundTrips(new CelType("null_type"), "null_type"));
    }

A double always reads as one: an integral one gets `.0`, and the rest
are as `string(double)` gives them (Go's shortest form, `1e+06` from a
million). NaN and the infinities have no literals, so they're
conversions from strings, and `-0.0` keeps its sign.

    test("doubles as CEL text") {
      assert(roundTrips(new CelDouble(4.5), "4.5"));
      assert(roundTrips(new CelDouble(36.0), "36.0"));
      assert(roundTrips(new CelDouble(0.0), "0.0"));
      assert(roundTrips(new CelDouble(-0.0), "-0.0"));
      assert(roundTrips(new CelDouble(-2.25), "-2.25"));
      assert(roundTrips(new CelDouble(123456.0), "123456.0"));
      assert(roundTrips(new CelDouble(1000000.0), "1e+06"));
      assert(roundTrips(new CelDouble(1.5e-7), "1.5e-07"));
      assert(roundTrips(new CelDouble(1.0e100), "1e+100"));
      assert(roundTrips(new CelDouble(NaN), "double(\"NaN\")"));
      assert(roundTrips(new CelDouble(Infinity), "double(\"Infinity\")"));
      assert(roundTrips(new CelDouble(-Infinity), "double(\"-Infinity\")"));
      assert(text("-0.0 * 1.0") == "-0.0");
      assert(text("0.0 / 0.0") == "double(\"NaN\")");
    }

Strings are in double quotes, with `\\`, `\"`, `\n`, `\r`, and `\t`
escaped, and other control characters as `\x` escapes; everything
else, single quotes and non-ASCII included, is as it is.

    test("strings as CEL text") {
      assert(roundTrips(new CelString(""), "\"\""));
      assert(roundTrips(new CelString("Ada"), "\"Ada\""));
      assert(roundTrips(new CelString("say \"hi\" \\ 'bye'"), "\"say \\\"hi\\\" \\\\ 'bye'\""));
      assert(roundTrips(new CelString("a\nb\rc\td"), "\"a\\nb\\rc\\td\""));
      assert(roundTrips(new CelString("\u{0}\u{1F}\u{7F}\u{85}"), "\"\\x00\\x1f\\x7f\\x85\""));
      assert(roundTrips(new CelString("caf\u{E9} \u{1F600}"), "\"caf\u{E9} \u{1F600}\""));
      assert(text("r'\\d+'") == "\"\\\\d+\"");
    }

Bytes are `b"…"`, printable ASCII as it is and every other octet a
`\x` escape.

    test("bytes as CEL text") {
      assert(roundTrips(new CelBytes([]), "b\"\""));
      assert(roundTrips(new CelBytes([65, 0, 255, 34, 92, 10, 13, 9, 127]), "b\"A\\x00\\xff\\\"\\\\\\n\\r\\t\\x7f\""));
      assert(text("b'caf\u{E9}'") == "b\"caf\\xc3\\xa9\"");
    }

Lists and maps keep their order, a map's entries as given, nested
or not. Keys are any of the key types.

    test("lists and maps as CEL text") {
      assert(roundTrips(new CelList([]), "[]"));
      assert(roundTrips(celMapOf([], []), "{}"));
      assert(roundTrips(new CelList([new CelInt(1i64), new CelString("a"), new CelList([new CelUint(2i64)])]), "[1, \"a\", [2u]]"));
      let inner = celMapOf([new CelString("z"), new CelString("y")], [celTrue, celNull]);
      let outer = celMapOf([new CelString("b"), new CelString("a")], [new CelInt(1i64), inner]);
      assert(roundTrips(outer, "{\"b\": 1, \"a\": {\"z\": true, \"y\": null}}"));
      let mixed = celMapOf([new CelInt(-1i64), new CelUint(2i64), celFalse], [new CelString("x"), new CelDouble(0.5), new CelList([new CelType("type")])]);
      assert(roundTrips(mixed, "{-1: \"x\", 2u: 0.5, false: [type]}"));
      assert(text("{'k': [1.0, b'\\x01']}") == "{\"k\": [1.0, b\"\\x01\"]}");
    }

An error isn't a value CEL can write, so its text says what it is.

    test("errors as text") {
      assert(new CelError("division by zero").toString() == "<error: division by zero>");
    }

Hosts make values from their own lists and maps of strings, keeping
the order.

    test("values from host data") {
      let tags = celStringList(["math", "engines"]);
      assert(tags.toString() == "[\"math\", \"engines\"]");
      let langs = celStringMap(new Map<String, CelValue>([
        new Pair<String, CelValue>("fr", new CelString("fluent")),
        new Pair<String, CelValue>("en", new CelString("native")),
      ]));
      assert(langs.toString() == "{\"fr\": \"fluent\", \"en\": \"native\"}");
      assert(langs.length == 2 && langs.lookup(new CelString("en")) is CelString);
      let vars = new MapBuilder<String, CelValue>();
      vars.set("tags", tags);
      vars.set("langs", langs);
      let both = CelProgram.compile("[tags[1], langs['en'], 'fr' in langs]") orelse panic();
      assert((both.evaluate(vars) orelse panic()).toString() == "[\"engines\", \"native\", true]");
      assert(celStringMap(new Map<String, CelValue>([])).toString() == "{}");
    }
