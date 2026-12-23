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
