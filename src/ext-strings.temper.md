# The strings extension

cel-go's strings extension (`ext.Strings()`, which Kubernetes
enables), at the version CEL's conformance suite expects: functions on
strings, and lists of them, beyond the standard library's. Indexes and
lengths count code points, as `size` does.

- `s.charAt(i)` is the code point at `i`, or `""` at the end;
  `s.indexOf(t)` and `s.lastIndexOf(t)` where `t` first or last
  starts, or -1, from an optional position `i` (where the last may
  start); `s.substring(i)` and `s.substring(i, j)` the code points
  from `i`, up to `j`. A position before the start or past the end is
  an error, `index out of range: 30`, as the suite says (cel-go
  itself gives -1 for `indexOf` and `lastIndexOf` past the end).
- `s.lowerAscii()` and `s.upperAscii()` change only ASCII letters,
  `s.trim()` removes white space (Unicode's, not the zero-width
  spaces) from both ends, and `s.reverse()` reverses the code points.
- `s.replace(t, u)` replaces every `t`, or the first `n` with
  `s.replace(t, u, n)` (all when `n` is negative); `s.split(t)` and
  `s.split(t, n)` split at `t` into at most `n` parts, the last one
  the rest (none when `n` is 0, all when negative). An empty `t`
  matches before each code point and at the end, as in Go.
- `list.join()` and `list.join(sep)` join a list of strings.
- `strings.quote(s)` is `s` as a double-quoted CEL string, escaping
  `\a`, `\b`, `\f`, `\n`, `\r`, `\t`, `\v`, `\\`, and `"`.
- `s.format(args)` substitutes `args` for `s`'s clauses, as cel-go's
  version 4 does: `%s` any value as text (lists and maps too, a map's
  entries sorted by key), `%d` a number, `%f` and `%e` a number in
  fixed-point or scientific notation (precision `%.3f`, 6 by default,
  at most 100), `%b`, `%o`, `%x`, and `%X` an integer in binary, octal,
  or hexadecimal (`%b` a bool too, `%x` and `%X` a string's or bytes'
  bytes), and `%%` a `%`. Doubles print as Go's `strconv` does: the
  shortest digits that read back the same for `%s` and `%d`, rounded
  exactly, half to even, for `%f` and `%e`. A wrong type, a missing
  argument, or an unknown clause is an error, worded as the suite has
  it.

Left out: cel-go's check of literal format strings at compile time
(its `format` validator), and `StringsLocale` (versions before 4).

## The extension

An [extension object](extensions.temper.md), which `stringsExtension()`
gives.

    export let stringsExtension(): CelExtension { new StringsExtension() }

    class StringsExtension extends Extension {
      public get name(): String { "strings" }
      public functions(): List<CelFunction> { stringsFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addStringsCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { stringsFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { stringsCost(code, args, result) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { stringsEstimate(name, args) }
    }

## Functions

`args` are never errors, as for every standard function; a receiver
comes first.

    let stringsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnJoin) {
        if (!(a is CelList)) { return noOverload(name, args); }
        let items = (a as CelList orelse panic()).items;
        if (n == 1) { return join(items, ""); }
        let sep = args[1];
        return if (n == 2 && sep is CelString) { join(items, sep.value) } else { noOverload(name, args) };
      }
      if (!(a is CelString)) { return noOverload(name, args); }
      let s = (a as CelString orelse panic()).value;
      if (n == 1) {
        return when (code) {
          fnLowerAscii -> new CelString(mapAscii(s, char'A', char'Z', 32));
          fnUpperAscii -> new CelString(mapAscii(s, char'a', char'z', -32));
          fnTrim -> new CelString(trimSpace(s));
          fnReverse -> new CelString(reverseString(s));
          fnQuote -> new CelString(quote(s));
          else -> noOverload(name, args);
        };
      }
      let b = args[1];
      if (n == 2) {
        return when (code) {
          fnCharAt -> if (b is CelInt) { charAt(s, b.value) } else { noOverload(name, args) };
          fnIndexOf -> if (b is CelString) { indexOf(s, b.value, 0i64) } else { noOverload(name, args) };
          fnLastIndexOf -> if (b is CelString) { lastIndexOf(s, b.value, null) } else { noOverload(name, args) };
          fnSplit -> if (b is CelString) { split(s, b.value, -1i64) } else { noOverload(name, args) };
          fnSubstring -> if (b is CelInt) { substring(s, b.value, null) } else { noOverload(name, args) };
          fnFormat -> if (b is CelList) { formatString(s, b.items) } else { noOverload(name, args) };
          else -> noOverload(name, args);
        };
      }
      let c = args[2];
      if (n == 3) {
        return when (code) {
          fnIndexOf -> if (b is CelString && c is CelInt) { indexOf(s, b.value, c.value) } else { noOverload(name, args) };
          fnLastIndexOf -> if (b is CelString && c is CelInt) { lastIndexOf(s, b.value, c.value) } else { noOverload(name, args) };
          fnSplit -> if (b is CelString && c is CelInt) { split(s, b.value, c.value) } else { noOverload(name, args) };
          fnSubstring -> if (b is CelInt && c is CelInt) { substring(s, b.value, c.value) } else { noOverload(name, args) };
          fnReplace -> if (b is CelString && c is CelString) { replace(s, b.value, c.value, -1i64) } else { noOverload(name, args) };
          else -> noOverload(name, args);
        };
      }
      if (n == 4 && code == fnReplace) {
        let d = args[3];
        if (b is CelString && c is CelString && d is CelInt) { return replace(s, b.value, c.value, d.value); }
      }
      noOverload(name, args)
    }

The codes of the extension's functions, from fnCharAt to fnQuote,
which the [planner](plan.temper.md) looks up by name.

    let fnCharAt = 100;
    let fnIndexOf = 101;
    let fnLastIndexOf = 102;
    let fnLowerAscii = 103;
    let fnUpperAscii = 104;
    let fnReplace = 105;
    let fnSplit = 106;
    let fnSubstring = 107;
    let fnTrim = 108;
    let fnJoin = 109;
    let fnReverse = 110;
    let fnFormat = 111;
    let fnQuote = 112;

    let addStringsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("charAt", fnCharAt);
      codes.set("indexOf", fnIndexOf);
      codes.set("lastIndexOf", fnLastIndexOf);
      codes.set("lowerAscii", fnLowerAscii);
      codes.set("upperAscii", fnUpperAscii);
      codes.set("replace", fnReplace);
      codes.set("split", fnSplit);
      codes.set("substring", fnSubstring);
      codes.set("trim", fnTrim);
      codes.set("join", fnJoin);
      codes.set("reverse", fnReverse);
      codes.set("format", fnFormat);
      codes.set("strings.quote", fnQuote);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.

    let stringsFunctions(): List<CelFunction> {
      [
        fun("charAt", [member("string_char_at_int", [tString, tInt], tString)]),
        fun("indexOf", [
          member("string_index_of_string", [tString, tString], tInt),
          member("string_index_of_string_int", [tString, tString, tInt], tInt),
        ]),
        fun("lastIndexOf", [
          member("string_last_index_of_string", [tString, tString], tInt),
          member("string_last_index_of_string_int", [tString, tString, tInt], tInt),
        ]),
        fun("lowerAscii", [member("string_lower_ascii", [tString], tString)]),
        fun("upperAscii", [member("string_upper_ascii", [tString], tString)]),
        fun("replace", [
          member("string_replace_string_string", [tString, tString, tString], tString),
          member("string_replace_string_string_int", [tString, tString, tString, tInt], tString),
        ]),
        fun("split", [
          member("string_split_string", [tString, tString], CelTypeSpec.listOf(tString)),
          member("string_split_string_int", [tString, tString, tInt], CelTypeSpec.listOf(tString)),
        ]),
        fun("substring", [
          member("string_substring_int", [tString, tInt], tString),
          member("string_substring_int_int", [tString, tInt, tInt], tString),
        ]),
        fun("trim", [member("string_trim", [tString], tString)]),
        fun("join", [
          member("list_join", [CelTypeSpec.listOf(tString)], tString),
          member("list_join_string", [CelTypeSpec.listOf(tString), tString], tString),
        ]),
        fun("reverse", [member("string_reverse", [tString], tString)]),
        fun("format", [member("string_format", [tString, CelTypeSpec.listOf(tDyn)], tString)]),
        fun("strings.quote", [ov("strings_quote", [tString], tString)]),
      ]
    }

## Positions and searches

    let codePoints(s: String): List<Int> {
      let out = new ListBuilder<Int>();
      s.forEach { (c: Int): Void => out.add(c); };
      out.toList()
    }

    let fromCodePoints(cs: List<Int>, begin: Int, end: Int): String {
      let out = new StringBuilder();
      for (var i = begin; i < end; i += 1) { out.appendCodePoint(cs[i]) orelse panic(); }
      out.toString()
    }

    let outOfRange(i: Int64): CelError { new CelError("index out of range: ${i.toString()}") }

    let charAt(s: String, i: Int64): CelValue {
      let cs = codePoints(s);
      if (i < 0i64 || i > cs.length.toInt64()) { return outOfRange(i); }
      let k = i.toInt32() orelse panic();
      new CelString(fromCodePoints(cs, k, if (k < cs.length) { k + 1 } else { k }))
    }

Where `t` starts in `s` at or after `from`, or -1. An empty `t` is at
`from` itself.

    let indexOf(s: String, t: String, from: Int64): CelValue {
      let cs = codePoints(s);
      if (from < 0i64 || from > cs.length.toInt64()) { return outOfRange(from); }
      let ts = codePoints(t);
      let start = from.toInt32() orelse panic();
      for (var i = start; i + ts.length <= cs.length; i += 1) {
        if (matchesAt(cs, ts, i)) { return new CelInt(i.toInt64()); }
      }
      new CelInt(-1i64)
    }

Where `t` starts last in `s`, at or before `before` when given, or -1.

    let lastIndexOf(s: String, t: String, before: Int64?): CelValue {
      let cs = codePoints(s);
      let ts = codePoints(t);
      var start = cs.length - ts.length;
      if (before != null) {
        if (before < 0i64 || before > cs.length.toInt64()) { return outOfRange(before); }
        let b = before.toInt32() orelse panic();
        if (b < start) { start = b; }
      }
      for (var i = start; i >= 0; i -= 1) {
        if (matchesAt(cs, ts, i)) { return new CelInt(i.toInt64()); }
      }
      new CelInt(-1i64)
    }

    let matchesAt(cs: List<Int>, ts: List<Int>, i: Int): Boolean {
      for (var j = 0; j < ts.length; j += 1) {
        if (cs[i + j] != ts[j]) { return false; }
      }
      true
    }

    let substring(s: String, begin: Int64, end: Int64?): CelValue {
      let cs = codePoints(s);
      let n = cs.length.toInt64();
      let last = end ?? n;
      if (begin > last) {
        return new CelError("invalid substring range. start: ${begin.toString()}, end: ${last.toString()}");
      }
      if (begin < 0i64 || begin > n) { return outOfRange(begin); }
      if (last < 0i64 || last > n) { return outOfRange(last); }
      new CelString(fromCodePoints(cs, begin.toInt32() orelse panic(), last.toInt32() orelse panic()))
    }

## Changing strings

`s` with each code point from `low` to `high` shifted by `by`.

    let mapAscii(s: String, low: Int, high: Int, by: Int): String {
      let out = new StringBuilder();
      s.forEach { (c: Int): Void =>
        out.appendCodePoint(if (c >= low && c <= high) { c + by } else { c }) orelse panic();
      };
      out.toString()
    }

White space as Go's `unicode.IsSpace` has it, which cel-go's `trim`
uses: ASCII's, U+0085, U+00A0, and the rest of Unicode's `White_Space`.

    let isSpace(c: Int): Boolean {
      c == 0x20 || c >= 0x09 && c <= 0x0D || c == 0x85 || c == 0xA0 || c == 0x1680 ||
        c >= 0x2000 && c <= 0x200A || c == 0x2028 || c == 0x2029 || c == 0x202F || c == 0x205F || c == 0x3000
    }

    let trimSpace(s: String): String {
      let cs = codePoints(s);
      var begin = 0;
      var end = cs.length;
      while (begin < end && isSpace(cs[begin])) { begin += 1; }
      while (end > begin && isSpace(cs[end - 1])) { end -= 1; }
      fromCodePoints(cs, begin, end)
    }

    let reverseString(s: String): String {
      let cs = codePoints(s);
      let out = new StringBuilder();
      for (var i = cs.length - 1; i >= 0; i -= 1) { out.appendCodePoint(cs[i]) orelse panic(); }
      out.toString()
    }

`s` with the first `limit` of `t` replaced by `u`, or all of them when
`limit` is negative, as Go's `strings.Replace`.

    let replace(s: String, t: String, u: String, limit: Int64): CelValue {
      let cs = codePoints(s);
      let ts = codePoints(t);
      let out = new StringBuilder();
      var left = limit;
      var i = 0;
      var copied = 0;
      while (left != 0i64 && i <= cs.length) {
        if (ts.isEmpty) {
          out.append(fromCodePoints(cs, copied, i));
          out.append(u);
          copied = i;
          i += 1;
          left -= 1i64;
        } else if (i + ts.length <= cs.length && matchesAt(cs, ts, i)) {
          out.append(fromCodePoints(cs, copied, i));
          out.append(u);
          i += ts.length;
          copied = i;
          left -= 1i64;
        } else {
          i += 1;
        }
      }
      out.append(fromCodePoints(cs, copied, cs.length));
      new CelString(out.toString())
    }

`s` split at each `t` into at most `limit` parts (all when negative,
none when 0), the last one the rest, as Go's `strings.SplitN`. An
empty `t` splits between code points, and an empty `s` into no parts.

    let split(s: String, t: String, limit: Int64): CelValue {
      let parts = new ListBuilder<CelValue>();
      if (limit == 0i64) { return new CelList(parts.toList()); }
      let cs = codePoints(s);
      let ts = codePoints(t);
      var start = 0;
      var i = 0;
      if (ts.isEmpty) {
        while (i < cs.length) {
          if (limit > 0i64 && parts.length.toInt64() == limit - 1i64) { break; }
          parts.add(new CelString(fromCodePoints(cs, i, i + 1)));
          i += 1;
        }
        if (i < cs.length) { parts.add(new CelString(fromCodePoints(cs, i, cs.length))); }
        return new CelList(parts.toList());
      }
      while (i + ts.length <= cs.length) {
        if (limit > 0i64 && parts.length.toInt64() == limit - 1i64) { break; }
        if (matchesAt(cs, ts, i)) {
          parts.add(new CelString(fromCodePoints(cs, start, i)));
          i += ts.length;
          start = i;
        } else {
          i += 1;
        }
      }
      parts.add(new CelString(fromCodePoints(cs, start, cs.length)));
      new CelList(parts.toList())
    }

    let join(items: List<CelValue>, sep: String): CelValue {
      let out = new StringBuilder();
      for (var i = 0; i < items.length; i += 1) {
        let item = items[i];
        if (!(item is CelString)) { return new CelError("join: invalid input: ${item.toString()}"); }
        if (i > 0) { out.append(sep); }
        out.append((item as CelString orelse panic()).value);
      }
      new CelString(out.toString())
    }

    let quote(s: String): String {
      let out = new StringBuilder();
      out.append("\"");
      s.forEach { (c: Int): Void =>
        let escape = when (c) {
          0x07 -> "\\a";
          0x08 -> "\\b";
          0x0C -> "\\f";
          0x0A -> "\\n";
          0x0D -> "\\r";
          0x09 -> "\\t";
          0x0B -> "\\v";
          0x5C -> "\\\\";
          0x22 -> "\\\"";
          else -> "";
        };
        if (escape == "") { out.appendCodePoint(c) orelse panic(); } else { out.append(escape); }
      };
      out.append("\"");
      out.toString()
    }

## Format

`format` with its clauses, as cel-go's version 4 (`formatting_v2.go`)
reads them: `%`, an optional precision (`.` and digits), and a verb.

    let formatString(format: String, args: List<CelValue>): CelValue {
      let cs = codePoints(format);
      let out = new StringBuilder();
      var i = 0;
      var argIndex = 0;
      while (i < cs.length) {
        let c = cs[i];
        if (c != char'%') {
          out.appendCodePoint(c) orelse panic();
          i += 1;
          continue;
        }
        if (i + 1 < cs.length && cs[i + 1] == char'%') {
          out.append("%");
          i += 2;
          continue;
        }
        if (argIndex >= args.length) { return new CelError("index ${argIndex.toString()} out of range"); }
        if (i + 1 >= cs.length) { return new CelError("unexpected end of string"); }
        var j = i + 1;
        var precision = 6;
        if (cs[j] == char'.') {
          j += 1;
          let start = j;
          var value = 0;
          while (j < cs.length && isDigit(cs[j])) {
            if (value <= maxPrecision) { value = value * 10 + (cs[j] - char'0'); }
            j += 1;
          }
          if (j >= cs.length) { return clauseError("error while parsing precision: could not find end of precision specifier"); }
          if (j == start) {
            return clauseError("error while parsing precision: error while converting precision to integer: strconv.Atoi: parsing \"\": invalid syntax");
          }
          if (value > maxPrecision) {
            let digits = fromCodePoints(cs, start, j);
            return clauseError("error while parsing precision: precision ${digits} exceeds maximum allowed precision ${maxPrecision.toString()}");
          }
          precision = value;
        }
        let verb = cs[j];
        let arg = args[argIndex];
        let text = when (verb) {
          char's' -> formatText(arg);
          char'd' -> formatDecimal(arg);
          char'f' -> formatFixed(arg, precision);
          char'e' -> formatScientific(arg, precision);
          char'b' -> formatRadix(arg, 1, false, "only integers and bools can be formatted as binary");
          char'o' -> formatRadix(arg, 3, false, "octal clause can only be used on integers");
          char'x' -> formatHex(arg, false);
          char'X' -> formatHex(arg, true);
          else -> do {
            let clause = fromCodePoints(cs, j, j + 1);
            return clauseError("unrecognized formatting clause \"${clause}\"");
          }
        };
        when (text) {
          is CelString -> out.append(text.value);
          else -> return text;
        }
        i = j + 1;
        argIndex += 1;
      }
      new CelString(out.toString())
    }

    let maxPrecision = 100;

    let clauseError(message: String): CelError { new CelError("could not parse formatting clause: ${message}") }

    let formattingError(message: String, arg: CelValue): CelError {
      new CelError("error during formatting: ${message}, was given ${typeName(arg)}")
    }

`%s`: a value as text, lists and maps of them too.

    let formatText(arg: CelValue): CelValue {
      let out = new StringBuilder();
      let bad = writeFormatted(arg, out);
      if (bad != null) {
        return formattingError(
          "string clause can only be used on strings, bools, bytes, ints, doubles, maps, lists, types, durations, and timestamps",
          bad,
        );
      }
      new CelString(out.toString())
    }

Writes `v` as `%s` does, or gives the first value inside it that has
no text.

    let writeFormatted(v: CelValue, out: StringBuilder): CelValue? {
      when (v) {
        is CelString -> out.append(v.value);
        is CelBool -> out.append(if (v.value) { "true" } else { "false" });
        is CelInt -> out.append(v.value.toString());
        is CelUint -> out.append(uintToString(v.bits));
        is CelDouble -> out.append(doubleWord(v.value) ?? positionalDouble(v.value));
        is CelBytes -> out.append(lenientUtf8(v.bytes));
        is CelNull -> out.append("null");
        is CelType -> out.append(v.name);
        is CelTimestamp -> out.append(timestampText(v));
        is CelDuration -> out.append(durationText(v));
        is CelList -> do {
          out.append("[");
          for (var i = 0; i < v.items.length; i += 1) {
            if (i > 0) { out.append(", "); }
            let bad = writeFormatted(v.items[i], out);
            if (bad != null) { return bad; }
          }
          out.append("]");
        }
        is CelMap -> do {
          let entries = new ListBuilder<FormattedEntry>();
          for (var i = 0; i < v.keys.length; i += 1) {
            let key = new StringBuilder();
            let value = new StringBuilder();
            let badKey = writeFormatted(v.keys[i], key);
            if (badKey != null) { return badKey; }
            let badValue = writeFormatted(v.values[i], value);
            if (badValue != null) { return badValue; }
            entries.add(new FormattedEntry(key.toString(), value.toString()));
          }
          entries.sort { (a: FormattedEntry, b: FormattedEntry): Int => compareStrings(a.key, b.key) };
          out.append("{");
          for (var i = 0; i < entries.length; i += 1) {
            if (i > 0) { out.append(", "); }
            let e = entries[i];
            out.append(e.key);
            out.append(": ");
            out.append(e.value);
          }
          out.append("}");
        }
        else -> return v;
      }
      null
    }

    class FormattedEntry(public key: String, public value: String) {}

How `format` writes NaN and the infinities, or null for any other
double.

    let doubleWord(x: Float64): String? {
      if (x == NaN) { "NaN" } else if (x == Infinity) { "Infinity" } else if (x == -Infinity) { "-Infinity" } else { null }
    }

Bytes as text, each run of bytes that isn't UTF-8 one U+FFFD, as Go's
`strings.ToValidUTF8` gives it.

    let lenientUtf8(bytes: List<Int>): String {
      let out = new StringBuilder();
      var i = 0;
      var invalid = false;
      while (i < bytes.length) {
        let width = utf8Width(bytes, i);
        if (width == 0) {
          if (!invalid) { out.appendCodePoint(0xFFFD) orelse panic(); }
          invalid = true;
          i += 1;
        } else {
          let cp = utf8Decode(bytes.slice(i, i + width)) ?? "";
          out.append(cp);
          invalid = false;
          i += width;
        }
      }
      out.toString()
    }

The length of the UTF-8 sequence at `i`, or 0 if none starts there.

    let utf8Width(bytes: List<Int>, i: Int): Int {
      let b = bytes[i];
      let width = if (b < 0x80) { 1 } else if (b >= 0xC2 && b < 0xE0) { 2 } else if (b >= 0xE0 && b < 0xF0) { 3 } else if (b >= 0xF0 && b < 0xF5) { 4 } else { 0 };
      if (width <= 1 || i + width > bytes.length) { return if (width == 1) { 1 } else { 0 }; }
      if (utf8Decode(bytes.slice(i, i + width)) == null) { 0 } else { width }
    }

`%d`: an integer, or a double as `%s` writes it.

    let formatDecimal(arg: CelValue): CelValue {
      when (arg) {
        is CelInt -> new CelString(arg.value.toString());
        is CelUint -> new CelString(uintToString(arg.bits));
        is CelDouble -> new CelString(doubleWord(arg.value) ?? positionalDouble(arg.value));
        else -> formattingError("decimal clause can only be used on integers", arg);
      }
    }

`%f` and `%e` take any number, as a double.

    let numberAsDouble(arg: CelValue): Float64? {
      when (arg) {
        is CelDouble -> arg.value;
        is CelInt -> intToDouble(arg.value);
        is CelUint -> uintToDouble(arg.bits);
        else -> null;
      }
    }

    let formatFixed(arg: CelValue, precision: Int): CelValue {
      let x = numberAsDouble(arg);
      if (x == null) { return formattingError("fixed-point clause can only be used on doubles", arg); }
      let word = doubleWord(x);
      if (word != null) { return new CelString(word); }
      let exact = exactDecimal(x.abs());
      let rounded = roundDigits(exact.digits, exact.scale, precision);
      // At least one digit before the point.
      let digits = new ListBuilder<Int>();
      for (var i = rounded.length; i <= precision; i += 1) { digits.add(0); }
      digits.addAll(rounded);
      let all = digits.toList();
      let out = new StringBuilder();
      if (x < 0.0 || isNegativeZero(x)) { out.append("-"); }
      let point = all.length - precision;
      appendDigits(out, all, 0, point);
      if (precision > 0) {
        out.append(".");
        appendDigits(out, all, point, all.length);
      }
      new CelString(out.toString())
    }

    let formatScientific(arg: CelValue, precision: Int): CelValue {
      let x = numberAsDouble(arg);
      if (x == null) { return formattingError("scientific clause can only be used on doubles", arg); }
      let word = doubleWord(x);
      if (word != null) { return new CelString(word); }
      let exact = exactDecimal(x.abs());
      var digits = exact.digits;
      var exponent = 0;
      if (!(digits.length == 1 && digits[0] == 0)) {
        exponent = digits.length - 1 - exact.scale;
        digits = roundDigits(digits, digits.length - 1, precision);
        if (digits.length > precision + 1) {
          exponent += 1;
          digits = digits.slice(0, precision + 1);
        }
      } else {
        let zeros = new ListBuilder<Int>();
        for (var i = 0; i <= precision; i += 1) { zeros.add(0); }
        digits = zeros.toList();
      }
      let out = new StringBuilder();
      if (x < 0.0 || isNegativeZero(x)) { out.append("-"); }
      appendDigits(out, digits, 0, 1);
      if (precision > 0) {
        out.append(".");
        appendDigits(out, digits, 1, digits.length);
      }
      out.append(if (exponent < 0) { "e-" } else { "e+" });
      let e = (if (exponent < 0) { -exponent } else { exponent }).toString();
      if (e.countBetween(String.begin, e.end) < 2) { out.append("0"); }
      out.append(e);
      new CelString(out.toString())
    }

    let appendDigits(out: StringBuilder, digits: List<Int>, begin: Int, end: Int): Void {
      for (var i = begin; i < end; i += 1) { out.appendCodePoint(char'0' + digits[i]) orelse panic(); }
    }

`%b` and `%o`: an integer in base 2 to the `bits` (a bool as 1 or 0
for `%b`), and `%x` and `%X` in hexadecimal, or a string's or bytes'
bytes, two digits each. Negative ints have a `-`, as in Go.

    let formatRadix(arg: CelValue, bits: Int, upper: Boolean, message: String): CelValue {
      when (arg) {
        is CelInt -> do {
          let v = arg.value;
          if (v < 0i64) { new CelString("-${unsignedRadix(-v, bits, upper)}") } else { new CelString(unsignedRadix(v, bits, upper)) }
        }
        is CelUint -> new CelString(unsignedRadix(arg.bits, bits, upper));
        is CelBool -> if (bits == 1) {
          new CelString(if (arg.value) { "1" } else { "0" })
        } else {
          formattingError(message, arg)
        };
        else -> formattingError(message, arg);
      }
    }

    let formatHex(arg: CelValue, upper: Boolean): CelValue {
      let message = "only integers, byte buffers, and strings can be formatted as hex";
      when (arg) {
        is CelString -> do {
          let bytes = new ListBuilder<Int>();
          arg.value.forEach { (c: Int): Void => utf8Encode(c, bytes); };
          new CelString(hexBytes(bytes.toList(), upper))
        }
        is CelBytes -> new CelString(hexBytes(arg.bytes, upper));
        is CelBool -> formattingError(message, arg);
        else -> formatRadix(arg, 4, upper, message);
      }
    }

    let hexBytes(bytes: List<Int>, upper: Boolean): String {
      let out = new StringBuilder();
      for (let b of bytes) {
        out.append(digitText(b >> 4, upper));
        out.append(digitText(b & 15, upper));
      }
      out.toString()
    }

`bits` as an unsigned number in base 2 to the `shift`; -2^63 (from
negating the least int) reads as 2^63.

    let unsignedRadix(bits: Int64, shift: Int, upper: Boolean): String {
      if (bits == 0i64) { return "0"; }
      let mask = (1i64 << shift) - 1i64;
      let digits = new ListBuilder<String>();
      var v = bits;
      while (v != 0i64) {
        digits.add(digitText((v & mask).toInt32() orelse panic(), upper));
        v = v >>> shift;
      }
      let out = new StringBuilder();
      for (var i = digits.length - 1; i >= 0; i -= 1) { out.append(digits[i]); }
      out.toString()
    }

    let digitText(d: Int, upper: Boolean): String {
      let lower = hexDigits[d];
      if (upper && d >= 10) { ["A", "B", "C", "D", "E", "F"][d - 10] } else { lower }
    }

### Exact decimals

A double's exact value in decimal, as Go's `%f` and `%e` round from
it: `digits` (most significant first) over 10 to the `scale`. A
double is an integer `m` (under 2^53) times 2 to some `e`, so it's
`m × 2^e` when `e` isn't negative, and `m × 5^-e` over `10^-e` when
it is, computed in base 10^9 limbs.

    class ExactDecimal(public digits: List<Int>, public scale: Int) {}

    let exactDecimal(x: Float64): ExactDecimal {
      if (isZero(x)) { return new ExactDecimal([0], 0); }
      var m = x;
      var e = 0;
      while (m >= 9007199254740992.0) {
        m = m / 2.0;
        e += 1;
      }
      while (truncate(m) != m) {
        m = m * 2.0;
        e -= 1;
      }
      let limbs = new ListBuilder<Int64>();
      var whole = doubleToInt(m) ?? 0i64;
      while (whole > 0i64) {
        limbs.add(whole % limbBase);
        whole = whole / limbBase;
      }
      var left = if (e < 0) { -e } else { e };
      let chunk = if (e < 0) { 13 } else { 30 };
      let chunkFactor = if (e < 0) { 1220703125i64 } else { 1073741824i64 };
      while (left > 0) {
        let n = if (left >= chunk) { chunk } else { left };
        var factor = chunkFactor;
        if (n < chunk) {
          factor = 1i64;
          for (var i = 0; i < n; i += 1) { factor = factor * (if (e < 0) { 5i64 } else { 2i64 }); }
        }
        multiplyLimbs(limbs, factor);
        left -= n;
      }
      let digits = new ListBuilder<Int>();
      for (var i = limbs.length - 1; i >= 0; i -= 1) {
        let text = limbs[i].toString();
        if (i < limbs.length - 1) {
          for (var k = text.countBetween(String.begin, text.end); k < 9; k += 1) { digits.add(0); }
        }
        text.forEach { (c: Int): Void => digits.add(c - char'0'); };
      }
      new ExactDecimal(digits.toList(), if (e < 0) { -e } else { 0 })
    }

    let limbBase = 1_000_000_000i64;

    let multiplyLimbs(limbs: ListBuilder<Int64>, factor: Int64): Void {
      var carry = 0i64;
      for (var i = 0; i < limbs.length; i += 1) {
        let product = limbs[i] * factor + carry;
        limbs[i] = product % limbBase;
        carry = product / limbBase;
      }
      while (carry > 0i64) {
        limbs.add(carry % limbBase);
        carry = carry / limbBase;
      }
    }

`digits` over 10 to the `scale`, times 10 to the `keep`, rounded to an
integer, half to even, as digits (at least one).

    let roundDigits(digits: List<Int>, scale: Int, keep: Int): List<Int> {
      let out = new ListBuilder<Int>();
      if (keep >= scale) {
        out.addAll(digits);
        for (var i = scale; i < keep; i += 1) { out.add(0); }
        return out.toList();
      }
      let cut = digits.length - (scale - keep);
      if (cut < 0) { return [0]; }
      for (var i = 0; i < cut; i += 1) { out.add(digits[i]); }
      let first = digits[cut];
      var rest = false;
      for (var i = cut + 1; i < digits.length; i += 1) {
        if (digits[i] != 0) { rest = true; }
      }
      let odd = cut > 0 && digits[cut - 1] % 2 == 1;
      if (first > 5 || first == 5 && (rest || odd)) {
        var i = out.length - 1;
        while (i >= 0 && out[i] == 9) {
          out[i] = 0;
          i -= 1;
        }
        if (i >= 0) {
          out[i] = out[i] + 1;
        } else {
          let carried = new ListBuilder<Int>();
          carried.add(1);
          carried.addAll(out.toList());
          return carried.toList();
        }
      }
      if (out.isEmpty) { out.add(0); }
      out.toList()
    }

## Costs

cel-go's (version 5 of the extension), as it tracks them by default
(Kubernetes' environment [prices](ext-k8s.temper.md#cel-gos-string-functions)
most of them its own way):
with `f(n)` a tenth of `n`, rounded up, `charAt` costs 2 + `f` of the
string's size; `indexOf` and `lastIndexOf` 1 + `f` of the string's
size times the substring's; `lowerAscii`, `upperAscii`, `reverse`,
`trim`, and `substring` 1 + `f` of the string's size + the result's;
`join` 1 + `f` of the list's size + 1, + the result's size; `replace`
1 + `f` of the string's size times the searched-for's (each at least
1), + the result's; `split` 11 + `f` of the string's size + 1, + the
number of parts; `format` and `strings.quote` 1.

    let stringsCost(code: Int, args: List<CelValue>, result: CelValue): Int {
      let n = args.length;
      if (n == 0) { return 1; }
      let target = sizeOf(args[0]);
      let out = sizeOf(result);
      let cost = when (code) {
        fnCharAt -> 2.0 + tenthUp(target);
        fnIndexOf, fnLastIndexOf -> if (n >= 2) { 1.0 + tenthUp(saturate(target * sizeOf(args[1]))) } else { 1.0 };
        fnLowerAscii, fnUpperAscii, fnReverse, fnTrim, fnSubstring -> 1.0 + tenthUp(target) + out;
        fnJoin -> 1.0 + tenthUp(target + 1.0) + out;
        fnReplace -> if (n >= 2) { 1.0 + tenthUp(saturate(atLeastOne(target) * atLeastOne(sizeOf(args[1])))) + out } else { 1.0 };
        fnSplit -> 11.0 + tenthUp(target + 1.0) + out;
        else -> 1.0;
      };
      saturate(cost).toInt32Unsafe()
    }

A value's size for costs, and none for an error.

    let sizeOf(v: CelValue): Float64 { if (v is CelError) { 0.0 } else { valueSize(v).toFloat64() } }

    let tenthUp(n: Float64): Float64 { ceilFloat(n / 10.0) }

    let atLeastOne(n: Float64): Float64 { if (n < 1.0) { 1.0 } else { n } }

Estimates use the same model over the arguments' size ranges, as
`(least, most)` pairs, and give the result's sizes; null for a
function that isn't the extension's, and for a list's `reverse`.

    let stringsEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.isEmpty) { return null; }
      let t = args[0];
      let list = CelTypeSpec.listOf(tString);
      when (name) {
        "charAt" -> new Estimate(2.0 + tenthUp(t.minSize), 2.0 + tenthUp(t.maxSize), 0.0, 1.0, tString);
        "indexOf", "lastIndexOf" -> if (args.length >= 2) {
          let a = args[1];
          new Estimate(1.0 + tenthUp(timesCost(t.minSize, a.minSize)), plusCost(1.0, tenthUp(timesCost(t.maxSize, a.maxSize))), 1.0, 1.0, tInt)
        } else { null };
        "lowerAscii", "upperAscii" -> transformed(t, t.minSize, t.maxSize);
        "reverse" -> if (isKnown(t.type, ["list"])) { null } else { transformed(t, t.minSize, t.maxSize) };
        "trim", "substring" -> transformed(t, 0.0, t.maxSize);
        "join" -> do {
          let sep = if (args.length >= 2) { args[1].maxSize } else { 0.0 };
          let most = timesCost(t.maxSize, plusCost(t.itemMaxSize, sep));
          new Estimate(1.0 + tenthUp(t.minSize + 1.0), plusCost(plusCost(1.0, tenthUp(plusCost(t.maxSize, 1.0))), most), 0.0, most, tString)
        }
        "replace" -> if (args.length >= 3) {
          let a = args[1];
          let u = args[2];
          let most = timesCost(plusCost(t.maxSize, 1.0), plusCost(u.maxSize, 1.0));
          new Estimate(
            1.0 + tenthUp(atLeastOne(t.minSize) * atLeastOne(a.minSize)),
            plusCost(plusCost(1.0, tenthUp(timesCost(atLeastOne(t.maxSize), atLeastOne(a.maxSize)))), most),
            0.0, most, tString,
          )
        } else { null };
        "split" -> do {
          let parts = plusCost(t.maxSize, 1.0);
          new Estimate(11.0 + tenthUp(t.minSize + 1.0), plusCost(plusCost(11.0, tenthUp(parts)), parts), 0.0, parts, list, t.maxSize)
        }
        "format", "strings.quote" -> new Estimate(1.0, 1.0, 0.0, unboundedFloat, tString);
        else -> null;
      }
    }

A string transform: it costs 1 + `f` of the string's size + the
result's, of `least` to `most`.

    let transformed(t: Estimate, least: Float64, most: Float64): Estimate {
      new Estimate(1.0 + tenthUp(t.minSize) + least, plusCost(plusCost(1.0, tenthUp(t.maxSize)), most), least, most, tString)
    }

## Tests

Beside the conformance suite's `string_ext` cases: positions in code
points, the errors' words, Go's corner cases, and each format clause.

    test("positions and searches") {
      assert(run("'ta©o'.charAt(2)") == "\"©\"");
      assert(run("'ta©o'.charAt(4)") == "\"\"");
      assert(run("'ta©o'.charAt(5)") == "error(index out of range: 5)");
      assert(run("'ta©o'.charAt(-1)") == "error(index out of range: -1)");
      assert(run("'hello mellow'.indexOf('ello', 2)") == "7");
      assert(run("'hello mellow'.indexOf('', 12)") == "12");
      assert(run("'hello mellow'.indexOf('ello', 13)") == "error(index out of range: 13)");
      assert(run("'hello mellow'.lastIndexOf('')") == "12");
      assert(run("'hello mellow'.lastIndexOf('ello', 6)") == "1");
      assert(run("'hello mellow'.lastIndexOf('ello', -1)") == "error(index out of range: -1)");
      assert(run("'ab'.lastIndexOf('abc')") == "-1");
      assert(run("'tacocat'.substring(4, 3)") == "error(invalid substring range. start: 4, end: 3)");
      assert(run("'ta©o'.substring(2)") == "\"©o\"");
    }

`replace` and `split` follow Go's `strings.Replace` and
`strings.SplitN`, also for an empty separator.

    test("replace, split, and join") {
      assert(run("'hello hello'.replace('he', 'we', 1)") == "\"wello hello\"");
      assert(run("'hello hello'.replace('he', 'we', 0)") == "\"hello hello\"");
      assert(run("'hello'.replace('', '_')") == "\"_h_e_l_l_o_\"");
      assert(run("'h©'.replace('', '_', 2)") == "\"_h_©\"");
      assert(run("'hello hello hello'.split(' ', 2)") == "[\"hello\", \"hello hello\"]");
      assert(run("'a©b'.split('')") == "[\"a\", \"©\", \"b\"]");
      assert(run("'abc'.split('', 2)") == "[\"a\", \"bc\"]");
      assert(run("''.split('')") == "[]");
      assert(run("''.split(',')") == "[\"\"]");
      assert(run("'a,b,'.split(',')") == "[\"a\", \"b\", \"\"]");
      assert(run("['a', 'b'].join(', ')") == "\"a, b\"");
      assert(run("dyn(['a', 1]).join()") == "error(join: invalid input: 1)");
    }

    test("casing, trimming, reversing, and quoting") {
      assert(run("'Straße ÄB'.lowerAscii()") == "\"straße Äb\"");
      assert(run("'Straße äb'.upperAscii()") == "\"STRAßE äB\"");
      assert(run("' \\u2003a b\\u3000'.trim()") == "\"a b\"");
      assert(run("'\\u200ba'.trim()") == "\"\u{200B}a\"");
      assert(run("'a😀b'.reverse()") == "\"b😀a\"");
      assert(run("strings.quote('a\\tb\"c')") == "\"\\\"a\\\\tb\\\\\\\"c\\\"\"");
    }

`%s` writes any value but optionals, maps sorted by their keys' text.

    test("format text") {
      assert(run("'%s'.format([[1u, 2.5, b'\\xff', null, int]])") == "\"[1, 2.5, \u{FFFD}, null, int]\"");
      assert(run("'%s'.format([{'b': 1, 'a': [true]}])") == "\"{a: [true], b: 1}\"");
      assert(run("'%s %d'.format([1e21, 1e-7])") == "\"1000000000000000000000 0.0000001\"");
      assert(run("'%s'.format([duration('1.5s')])") == "\"1.5s\"");
      assert(run("'%s'.format([optional.none()])") == "error(error during formatting: string clause can only be used on strings, bools, bytes, ints, doubles, maps, lists, types, durations, and timestamps, was given optional_type)");
      assert(run("'%s'.format([b'a\\xff\\xfeb'])") == "\"a\u{FFFD}b\"");
    }

`%f` and `%e` round the double's exact value, half to even.

    test("format numbers") {
      assert(run("'%.2f'.format([2.675])") == "\"2.67\"");
      assert(run("'%.1f'.format([0.25])") == "\"0.2\"");
      assert(run("'%.1f'.format([0.35])") == "\"0.3\"");
      assert(run("'%.0f'.format([0.5])") == "\"0\"");
      assert(run("'%.0f'.format([9.5])") == "\"10\"");
      assert(run("'%.3f'.format([-0.0001])") == "\"-0.000\"");
      assert(run("'%f'.format([1e22])") == "\"10000000000000000000000.000000\"");
      assert(run("'%.20f'.format([0.1])") == "\"0.10000000000000000555\"");
      assert(run("'%e'.format([0.0])") == "\"0.000000e+00\"");
      assert(run("'%.2e'.format([9.999])") == "\"1.00e+01\"");
      assert(run("'%.0e'.format([12345])") == "\"1e+04\"");
      assert(run("'%e'.format([5e-324])") == "\"4.940656e-324\"");
      assert(run("'%.3e'.format([-1.5e300])") == "\"-1.500e+300\"");
      assert(run("'%b %o %x %X'.format([-5, 8u, 255, 255])") == "\"-101 10 ff FF\"");
      assert(run("'%x'.format([-9223372036854775808])") == "\"-8000000000000000\"");
      assert(run("'%X'.format([18446744073709551615u])") == "\"FFFFFFFFFFFFFFFF\"");
      assert(run("'%x'.format(['é'])") == "\"c3a9\"");
    }

Errors are worded as the conformance suite has them.

    test("format errors") {
      assert(run("'%'.format([])") == "error(index 0 out of range)");
      assert(run("'%'.format([1])") == "error(unexpected end of string)");
      assert(run("'%.3'.format([1])") == "error(could not parse formatting clause: error while parsing precision: could not find end of precision specifier)");
      assert(run("'%.101f'.format([1])") == "error(could not parse formatting clause: error while parsing precision: precision 101 exceeds maximum allowed precision 100)");
      assert(run("'%E'.format([1])") == "error(could not parse formatting clause: unrecognized formatting clause \"E\")");
      assert(run("'%x'.format([true])") == "error(error during formatting: only integers, byte buffers, and strings can be formatted as hex, was given bool)");
      assert(run("'%f'.format(['a'])") == "error(error during formatting: fixed-point clause can only be used on doubles, was given string)");
      assert(run("'%d'.format([duration('1s')])") == "error(error during formatting: decimal clause can only be used on integers, was given google.protobuf.Duration)");
    }

Checked, every function has its declared types.

    test("checked strings") {
      assert(checked("'a'.charAt(0)") == "string");
      assert(checked("'a b'.split(' ')") == "list(string)");
      assert(checked("['a'].join('-')") == "string");
      assert(checked("strings.quote('a')") == "string");
      assert(checked("'%d'.format([1, 'a'])") == "string");
      assert(checked("'a'.indexOf(1)") == "1:4: found no matching overload for 'indexOf' applied to 'string.(int)'");
      assert(checked("[1].join()") == "1:4: found no matching overload for 'join' applied to 'list(int).()'");
    }

    test("strings costs") {
      assert(actualCost("s.charAt(1)") == 4);
      assert(actualCost("s.indexOf(t)") == 6);
      assert(actualCost("s.upperAscii()") == 13);
      assert(actualCost("s.split('e')") == 16);
      assert(actualCost("s.replace('a', 'xy')") == 14);
      assert(actualCost("['a', 'b'].join('-')") == 15);
      assert(estimated("s.upperAscii()") == "2..24");
      assert(estimated("s.indexOf('abc')") == "2..8");
    }
