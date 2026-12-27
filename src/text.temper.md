# CEL text

A value's `toString()` is CEL source for it, so hosts can show results
without a formatter of their own, and paste them back into an
expression: compiled and evaluated, the text gives the same value, and
the same text again. Errors are the exception, as CEL has no literal
for them.

- `null`, `true`, `false`, ints in decimal, and uints with a `u`.
- Doubles as `string(double)` writes them (`4.5`, `1e+06`), with `.0`
  added to an integral one so it stays a double (`36.0`, `-0.0`), and
  NaN and the infinities as `double("NaN")`, `double("Infinity")`, and
  `double("-Infinity")`, which have no literals.
- Strings in double quotes, escaping `\`, `"`, newlines, returns, tabs,
  and, as `\x` escapes, other control characters (C0, DEL, and C1);
  other text, non-ASCII included, as it is.
- Bytes as `b"…"`: printable ASCII as it is, `\`, `"`, newlines,
  returns, and tabs escaped, and every other octet as `\x`.
- Lists as `[a, b]`, and maps as `{k: v}`, in their order.
- Timestamps and durations as conversions from their text,
  `timestamp("2009-02-13T23:31:30Z")` and `duration("1.5s")`, and IP
  addresses and CIDR ranges the same way, `ip("10.0.0.1")` and
  `cidr("10.0.0.0/8")`.
- Types by name (`int`, `null_type`), and errors as
  `<error: message>`.

`celText` writes it, for each class's `toString()`.

    let celText(v: CelValue): String {
      let out = new StringBuilder();
      writeText(v, out);
      out.toString()
    }

    let writeText(v: CelValue, out: StringBuilder): Void {
      when (v) {
        is CelNull -> out.append("null");
        is CelBool -> out.append(if (v.value) { "true" } else { "false" });
        is CelInt -> out.append(v.value.toString());
        is CelUint -> do {
          out.append(uintToString(v.bits));
          out.append("u");
        }
        is CelDouble -> out.append(doubleText(v.value));
        is CelString -> writeString(v.value, out);
        is CelBytes -> writeBytes(v.bytes, out);
        is CelList -> do {
          out.append("[");
          for (var i = 0; i < v.items.length; i += 1) {
            if (i > 0) { out.append(", "); }
            writeText(v.items[i], out);
          }
          out.append("]");
        }
        is CelMap -> do {
          out.append("{");
          for (var i = 0; i < v.keys.length; i += 1) {
            if (i > 0) { out.append(", "); }
            writeText(v.keys[i], out);
            out.append(": ");
            writeText(v.values[i], out);
          }
          out.append("}");
        }
        is CelType -> out.append(v.name);
        is CelTimestamp -> do {
          out.append("timestamp(\"");
          out.append(timestampText(v));
          out.append("\")");
        }
        is CelDuration -> do {
          out.append("duration(\"");
          out.append(durationText(v));
          out.append("\")");
        }
        is CelIp -> do {
          out.append("ip(\"");
          out.append(ipText(v));
          out.append("\")");
        }
        is CelCidr -> do {
          out.append("cidr(\"");
          out.append(cidrText(v));
          out.append("\")");
        }
        is CelUrl -> do {
          out.append("url(");
          writeString(urlText(v), out);
          out.append(")");
        }
        is CelFormat -> out.append("format.${v.name}()");
        is CelSemver -> do {
          out.append("semver(");
          writeString(v.text, out);
          out.append(")");
        }
        is CelQuantity -> do {
          out.append("quantity(");
          writeString(v.text, out);
          out.append(")");
        }
        is CelOptional -> do {
          let held = v.value;
          if (held == null) {
            out.append("optional.none()");
          } else {
            out.append("optional.of(");
            writeText(held, out);
            out.append(")");
          }
        }
        is CelError -> do {
          out.append("<error: ");
          out.append(v.message);
          out.append(">");
        }
      }
    }

    let doubleText(x: Float64): String {
      if (x == NaN) { return "double(\"NaN\")"; }
      if (x == Infinity) { return "double(\"Infinity\")"; }
      if (x == -Infinity) { return "double(\"-Infinity\")"; }
      let text = formatDouble(x);
      if (text.indexOf(".") is StringIndex || text.indexOf("e") is StringIndex) { text } else { "${text}.0" }
    }

    let writeString(text: String, out: StringBuilder): Void {
      out.append("\"");
      text.forEach { (c: Int): Void =>
        let escape = commonEscape(c);
        if (escape != null) {
          out.append(escape);
        } else if (c < 0x20 || c >= 0x7F && c < 0xA0) {
          writeHex(c, out);
        } else {
          out.appendCodePoint(c) orelse panic();
        }
      };
      out.append("\"");
    }

    let writeBytes(bytes: List<Int>, out: StringBuilder): Void {
      out.append("b\"");
      for (let b of bytes) {
        let escape = commonEscape(b);
        if (escape != null) {
          out.append(escape);
        } else if (b < 0x20 || b >= 0x7F) {
          writeHex(b, out);
        } else {
          out.appendCodePoint(b) orelse panic();
        }
      }
      out.append("\"");
    }

The escapes strings and bytes share, or null for a character that
needs none of them.

    let commonEscape(c: Int): String? {
      when (c) {
        char'\\' -> "\\\\";
        char'"' -> "\\\"";
        char'\n' -> "\\n";
        char'\r' -> "\\r";
        char'\t' -> "\\t";
        else -> null;
      }
    }

    let hexDigits = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "a", "b", "c", "d", "e", "f"];

    let writeHex(n: Int, out: StringBuilder): Void {
      out.append("\\x");
      out.append(hexDigits[n / 16]);
      out.append(hexDigits[n % 16]);
    }

## Tests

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
