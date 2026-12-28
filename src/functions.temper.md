# Standard functions

CEL's standard functions and operators, chosen by name and then by the
types of their arguments (a receiver, as in `s.size()`, comes first).
Arguments here are never errors: the evaluator has already passed
those on. `pattern` is a literal pattern for `matches` or the regex
extension, compiled with the program.

    let callFunction(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue {
      if (code >= fnIsSorted) { return kubernetesFunction(code, name, args, pattern); }
      if (code >= fnIp) { return networkFunction(code, name, args); }
      if (code >= fnRegexExtract) { return regexFunction(code, name, args, pattern); }
      if (code >= fnMapInsert) { return comprehensionsFunction(code, name, args); }
      if (code >= fnBase64Encode) { return encodersFunction(code, name, args); }
      if (code >= fnListSlice) { return listsFunction(code, name, args); }
      if (code >= fnMathMax) { return mathFunction(code, name, args); }
      if (code >= fnCharAt) { return stringsFunction(code, name, args); }
      if (code >= fnOptionalNone) { return optionalFunction(code, name, args); }
      let n = args.length;
      if (n == 1) {
        let a = args[0];
        return when (code) {
          fnNot -> when (a) {
            is CelBool -> celBool(!a.value);
            else -> noOverload(name, args);
          };
          fnNegate -> when (a) {
            is CelInt -> negateInt(a.value);
            is CelDouble -> new CelDouble(-a.value);
            is CelDuration -> negateDuration(a);
            else -> noOverload(name, args);
          };
          fnSize -> size(a);
          fnInt -> toInt(a);
          fnUint -> toUint(a);
          fnDouble -> toDouble(a);
          fnString -> toCelString(a);
          fnBytes -> toBytes(a);
          fnBool -> toBool(a);
          fnDyn -> a;
          fnType -> new CelType(typeName(a));
          fnTimestamp -> toTimestamp(a);
          fnDuration -> toDuration(a);
          else -> if (code >= fnGetFullYear && code <= fnGetMillisecondsCelGo) {
            timePart(code, name, args)
          } else {
            unknownFunction(code, name, args)
          };
        };
      }
      if (n == 2) {
        let a = args[0];
        let b = args[1];
        return when (code) {
          fnAdd -> add(a, b);
          fnSubtract, fnMultiply, fnDivide, fnModulo -> arithmetic(name, a, b);
          fnEq -> celBool(celEquals(a, b));
          fnNe -> celBool(!celEquals(a, b));
          fnLt -> compare(name, a, b, -1, -1);
          fnLe -> compare(name, a, b, -1, 0);
          fnGt -> compare(name, a, b, 1, 1);
          fnGe -> compare(name, a, b, 0, 1);
          fnIndex -> index(a, b);
          fnIn -> contains(b, a);
          fnContains, fnStartsWith, fnEndsWith -> stringTest(name, a, b);
          fnMatches -> matches(a, b, pattern);
          else -> if (code >= fnGetFullYear && code <= fnGetMillisecondsCelGo) {
            timePart(code, name, args)
          } else {
            unknownFunction(code, name, args)
          };
        };
      }
      unknownFunction(code, name, args)
    }

    let unknownFunction(code: Int, name: String, args: List<CelValue>): CelError {
      if (code != fnNone) {
        noOverload(name, args)
      } else {
        new CelError("unbound function '${name}'")
      }
    }

Each standard function's code, which the [planner](plan.temper.md)
looks up once, so calls aren't chosen by name as they run. The
extensions' codes come after the standard library's, each in a range
of its own: the [strings](ext-strings.temper.md) extension's from 100,
the [math](ext-math.temper.md) extension's from 200, the
[lists](ext-lists.temper.md) extension's from 300, the
[encoders](ext-encoders.temper.md) extension's from 500, the
[comprehensions](ext-comprehensions.temper.md) extension's from 600,
the [regex](ext-regex.temper.md) extension's from 700, the
[network](ext-network.temper.md) extension's from 800, and
[Kubernetes'](ext-k8s.temper.md) libraries' from 900. Which of
them a program may call depends on its environment's
[extensions](standard.temper.md#extensions). The
[sets](ext-sets.temper.md) extension, an
[extension object](extensions.temper.md), numbers its own.

    let fnNone = 0;
    let fnNot = 1;
    let fnNegate = 2;
    let fnSize = 3;
    let fnInt = 4;
    let fnUint = 5;
    let fnDouble = 6;
    let fnString = 7;
    let fnBytes = 8;
    let fnBool = 9;
    let fnDyn = 10;
    let fnType = 11;
    let fnAdd = 12;
    let fnSubtract = 13;
    let fnMultiply = 14;
    let fnDivide = 15;
    let fnModulo = 16;
    let fnEq = 17;
    let fnNe = 18;
    let fnLt = 19;
    let fnLe = 20;
    let fnGt = 21;
    let fnGe = 22;
    let fnIndex = 23;
    let fnIn = 24;
    let fnContains = 25;
    let fnStartsWith = 26;
    let fnEndsWith = 27;
    let fnMatches = 28;
    let fnTimestamp = 29;
    let fnDuration = 30;
    // The time accessors, from fnGetFullYear to fnGetMillisecondsCelGo.
    let fnGetFullYear = 31;
    let fnGetMonth = 32;
    let fnGetDayOfYear = 33;
    let fnGetDayOfMonth = 34;
    let fnGetDate = 35;
    let fnGetDayOfWeek = 36;
    let fnGetHours = 37;
    let fnGetMinutes = 38;
    let fnGetSeconds = 39;
    let fnGetMilliseconds = 40;
    let fnGetMillisecondsCelGo = 41;
    // The optional functions, from fnOptionalNone on (see optional.temper.md).
    let fnOptionalNone = 42;
    let fnOptionalOf = 43;
    let fnOptionalOfNonZeroValue = 44;
    let fnHasValue = 45;
    let fnValue = 46;
    let fnOr = 47;
    let fnOrValue = 48;
    let fnOptIndex = 49;
    let fnOptionalOfNonZeroValueCelGo = 50;

    let addStandardCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("!_", fnNot);
      codes.set("-_", fnNegate);
      codes.set("size", fnSize);
      codes.set("int", fnInt);
      codes.set("uint", fnUint);
      codes.set("double", fnDouble);
      codes.set("string", fnString);
      codes.set("bytes", fnBytes);
      codes.set("bool", fnBool);
      codes.set("dyn", fnDyn);
      codes.set("type", fnType);
      codes.set("_+_", fnAdd);
      codes.set("_-_", fnSubtract);
      codes.set("_*_", fnMultiply);
      codes.set("_/_", fnDivide);
      codes.set("_%_", fnModulo);
      codes.set("_==_", fnEq);
      codes.set("_!=_", fnNe);
      codes.set("_<_", fnLt);
      codes.set("_<=_", fnLe);
      codes.set("_>_", fnGt);
      codes.set("_>=_", fnGe);
      codes.set("_[_]", fnIndex);
      codes.set("@in", fnIn);
      codes.set("contains", fnContains);
      codes.set("startsWith", fnStartsWith);
      codes.set("endsWith", fnEndsWith);
      codes.set("matches", fnMatches);
      codes.set("timestamp", fnTimestamp);
      codes.set("duration", fnDuration);
      codes.set("getFullYear", fnGetFullYear);
      codes.set("getMonth", fnGetMonth);
      codes.set("getDayOfYear", fnGetDayOfYear);
      codes.set("getDayOfMonth", fnGetDayOfMonth);
      codes.set("getDate", fnGetDate);
      codes.set("getDayOfWeek", fnGetDayOfWeek);
      codes.set("getHours", fnGetHours);
      codes.set("getMinutes", fnGetMinutes);
      codes.set("getSeconds", fnGetSeconds);
      codes.set("getMilliseconds", fnGetMilliseconds);
      codes.set("optional.none", fnOptionalNone);
      codes.set("optional.of", fnOptionalOf);
      codes.set("optional.ofNonZeroValue", fnOptionalOfNonZeroValue);
      codes.set("hasValue", fnHasValue);
      codes.set("value", fnValue);
      codes.set("or", fnOr);
      codes.set("orValue", fnOrValue);
      codes.set("_[?_]", fnOptIndex);
    }

With [`celGoCompatible`](eval.temper.md#cel-go-compatibility), names
whose meaning cel-go changes get codes of their own, so programs pick
the behavior as they're planned, not on every call.

    let addCelGoCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("getMilliseconds", fnGetMillisecondsCelGo);
      codes.set("optional.ofNonZeroValue", fnOptionalOfNonZeroValueCelGo);
    }

## Regular expressions

`s.matches(re)`, or `matches(s, re)`, is true when the RE2 pattern `re`
matches some part of `s`; anchors (`^`, `$`, `\A`, `\z`) pin it
to the start or end. A pattern that isn't valid RE2 is an error when evaluated,
not when compiled, as CEL says.

Patterns are parsed by the RE2 dialect of the Temper regex parser
(in `deps/temper-regex-parser`), and matched by `std/regex`,
so they mean the same in every language. The dialect rejects, with an
error, what `std/regex` can't yet express the same way everywhere:
`^` and `$` under `(?m)`, `\B`, Unicode classes like `\pL`, and
`(?i)` past ASCII. Groups don't capture, since `matches` needs no
captures.

    let { Regex } = import("std/regex");
    let { parseRe2 } = import("../deps/temper-regex-parser/re2");

A compiled pattern, or, with a null `regex`, why it isn't one, and how
many groups capture (none for `matches`). As `matches`'s groups don't
capture, `new Regex` takes any node the dialect gives.

    class Pattern(public regex: Regex?, public error: String, public groups: Int = 0) {}

    let compilePattern(source: String): Pattern {
      do {
        new Pattern(new Regex(parseRe2(source)), "")
      } catch (e) {
        new Pattern(null, "invalid regular expression: ${e.message}")
      }
    }

`compiled` is the pattern when it's a literal, compiled with the
program; any other is compiled as it's used.

    let matches(a: CelValue, b: CelValue, compiled: Pattern?): CelValue {
      if (!(a is CelString && b is CelString)) { return noOverload("matches", [a, b]); }
      let pattern = compiled ?? compilePattern((b as CelString orelse panic()).value);
      let regex = pattern.regex;
      if (regex == null) { return new CelError(pattern.error); }
      celBool(regex.found((a as CelString orelse panic()).value))
    }

## Arithmetic

Both operands must have the same type: `1 + 1u` has no overload.
`+` also joins strings, bytes, and lists, and with `-` works on
[timestamps and durations](time.temper.md#arithmetic).

    let add(a: CelValue, b: CelValue): CelValue {
      when (a) {
        is CelString -> when (b) {
          is CelString -> new CelString("${a.value}${b.value}");
          else -> noOverload("_+_", [a, b]);
        };
        is CelBytes -> when (b) {
          is CelBytes -> do {
            let out = a.bytes.toListBuilder();
            out.addAll(b.bytes);
            new CelBytes(out.toList())
          }
          else -> noOverload("_+_", [a, b]);
        };
        is CelList -> when (b) {
          is CelList -> do {
            let out = a.items.toListBuilder();
            out.addAll(b.items);
            new CelList(out.toList())
          }
          else -> noOverload("_+_", [a, b]);
        };
        else -> arithmetic("_+_", a, b);
      }
    }

    let arithmetic(name: String, a: CelValue, b: CelValue): CelValue {
      when (a) {
        is CelInt -> when (b) {
          is CelInt -> when (name) {
            "_+_" -> addInt(a.value, b.value);
            "_-_" -> subtractInt(a.value, b.value);
            "_*_" -> multiplyInt(a.value, b.value);
            "_/_" -> divideInt(a.value, b.value);
            else -> remainderInt(a.value, b.value);
          };
          else -> noOverload(name, [a, b]);
        };
        is CelUint -> when (b) {
          is CelUint -> when (name) {
            "_+_" -> addUint(a.bits, b.bits);
            "_-_" -> subtractUint(a.bits, b.bits);
            "_*_" -> multiplyUint(a.bits, b.bits);
            "_/_" -> divideUint(a.bits, b.bits);
            else -> remainderUint(a.bits, b.bits);
          };
          else -> noOverload(name, [a, b]);
        };
        is CelDouble -> when (b) {
          is CelDouble -> when (name) {
            "_+_" -> new CelDouble(a.value + b.value);
            "_-_" -> new CelDouble(a.value - b.value);
            "_*_" -> new CelDouble(a.value * b.value);
            "_/_" -> new CelDouble(divideDouble(a.value, b.value));
            else -> noOverload(name, [a, b]);
          };
          else -> noOverload(name, [a, b]);
        };
        is CelTimestamp, is CelDuration -> timeArithmetic(name, a, b);
        else -> noOverload(name, [a, b]);
      }
    }

## Comparison

`<` and the rest order numbers across types, and strings, bytes,
bools, timestamps, and durations each among themselves. `ifLess` and `ifMore` say whether the
operator holds when `a` comes first or second (`<=` holds for -1 and
0, so it passes -1 and 0); NaN makes every ordering false.

    let compare(name: String, a: CelValue, b: CelValue, ifLess: Int, ifMore: Int): CelValue {
      let c = orderOf(a, b);
      if (c == 3) { return noOverload(name, [a, b]); }
      if (c == 2) { return celFalse; }
      celBool(c == ifLess || c == ifMore)
    }

How `a` and `b` order: -1, 0, or 1, or 2 when either is NaN, or 3
when they don't compare.

    let orderOf(a: CelValue, b: CelValue): Int {
      if (isNumber(a) && isNumber(b)) {
        compareNumbers(a, b)
      } else {
        when (a) {
          is CelString -> when (b) {
            is CelString -> compareStrings(a.value, b.value);
            else -> 3;
          };
          is CelBytes -> when (b) {
            is CelBytes -> compareBytes(a.bytes, b.bytes);
            else -> 3;
          };
          is CelBool -> when (b) {
            is CelBool -> if (a.value == b.value) { 0 } else if (a.value) { 1 } else { -1 };
            else -> 3;
          };
          else -> compareTime(a, b);
        }
      }
    }

## Lists and maps

A list index is an `int`, a `uint`, or an integral `double`; a map
finds keys by [`mapKey`](values.temper.md#map-keys), so a key of any
other type isn't there. Indexing an optional is
[optional](optional.temper.md#selection-and-indexing).

    let index(container: CelValue, key: CelValue): CelValue {
      when (container) {
        is CelList -> do {
          let i = listIndex(key);
          if (i == null) { return new CelError("invalid_argument: no such overload for list index '${typeName(key)}'"); }
          if (i < 0i64 || i >= container.items.length.toInt64()) {
            return new CelError("invalid_argument: index out of bounds: ${i.toString()}");
          }
          container.items[i.toInt32() orelse panic()]
        }
        is CelMap -> container.lookup(key) ?? new CelError("no such key");
        is CelOptional -> optionalIndex(container, key, "_[_]");
        else -> noOverload("_[_]", [container, key]);
      }
    }

A list index's value, or null for a key that can't be one; a `uint`
past the `int` range is out of range anyway.

    let listIndex(key: CelValue): Int64? {
      when (key) {
        is CelInt -> key.value;
        is CelUint -> if (key.bits < 0i64) { intMax } else { key.bits };
        is CelDouble -> doubleToInt(key.value);
        else -> null;
      }
    }

`x in list` is whether any element equals `x`; `k in map` whether the
map has that key.

    let contains(container: CelValue, x: CelValue): CelValue {
      when (container) {
        is CelList -> do {
          for (let item of container.items) {
            if (celEquals(item, x)) { return celTrue; }
          }
          celFalse
        }
        is CelMap -> celBool(container.lookup(x) != null);
        else -> noOverload("@in", [x, container]);
      }
    }

Sizes: a string's in code points, bytes', lists', and maps' in elements.

    let size(a: CelValue): CelValue {
      when (a) {
        is CelString -> new CelInt(a.value.countBetween(String.begin, a.value.end).toInt64());
        is CelBytes -> new CelInt(a.bytes.length.toInt64());
        is CelList -> new CelInt(a.items.length.toInt64());
        is CelMap -> new CelInt(a.length.toInt64());
        else -> noOverload("size", [a]);
      }
    }

## Strings

    let stringTest(name: String, a: CelValue, b: CelValue): CelValue {
      if (!(a is CelString && b is CelString)) { return noOverload(name, [a, b]); }
      let s = (a as CelString).value orelse panic();
      let t = (b as CelString).value orelse panic();
      celBool(when (name) {
        "contains" -> s.indexOf(t) is StringIndex;
        "startsWith" -> startsWithText(s, t);
        else -> endsWithText(s, t);
      })
    }

    let endsWithText(text: String, suffix: String): Boolean {
      let n = text.countBetween(String.begin, text.end);
      let m = suffix.countBetween(String.begin, suffix.end);
      if (m > n) { return false; }
      text.slice(text.step(String.begin, n - m), text.end) == suffix
    }

## Conversions

`int(x)`: from `uint` and `double` when in range (a double truncates
toward zero, and must be strictly inside the range), from decimal
text with an optional sign, and from
[timestamps and durations](time.temper.md#conversions).

    let toInt(a: CelValue): CelValue {
      when (a) {
        is CelInt -> a;
        is CelUint -> if (a.bits < 0i64) { rangeError("int") } else { new CelInt(a.bits) };
        is CelDouble -> do {
          let v = checkedDoubleToInt(a.value);
          if (v == null) { rangeError("int") } else { new CelInt(v) }
        }
        is CelTimestamp -> timestampToInt(a);
        is CelDuration -> durationToInt(a);
        is CelString -> do {
          let text = a.value;
          let negative = startsWithText(text, "-");
          let digits = if (negative || startsWithText(text, "+")) { text.slice(text.next(String.begin), text.end) } else { text };
          if (!allDigits(digits)) { return conversionError("int", text); }
          let v = parseSigned(digits, negative);
          if (v == null) { rangeError("int") } else { new CelInt(v) }
        }
        else -> noOverload("int", [a]);
      }
    }

    let toUint(a: CelValue): CelValue {
      when (a) {
        is CelUint -> a;
        is CelInt -> if (a.value < 0i64) { rangeError("uint") } else { new CelUint(a.value) };
        is CelDouble -> do {
          let v = checkedDoubleToUint(a.value);
          if (v == null) { rangeError("uint") } else { new CelUint(v) }
        }
        is CelString -> do {
          if (!allDigits(a.value)) { return conversionError("uint", a.value); }
          let v = parseUnsigned(a.value);
          if (v == null) { rangeError("uint") } else { new CelUint(v) }
        }
        else -> noOverload("uint", [a]);
      }
    }

    let toDouble(a: CelValue): CelValue {
      when (a) {
        is CelDouble -> a;
        is CelInt -> new CelDouble(intToDouble(a.value));
        is CelUint -> new CelDouble(uintToDouble(a.bits));
        is CelString -> do {
          let v = parseDouble(a.value);
          if (v == null) { conversionError("double", a.value) } else { new CelDouble(v) }
        }
        else -> noOverload("double", [a]);
      }
    }

    let toCelString(a: CelValue): CelValue {
      when (a) {
        is CelString -> a;
        is CelBool -> new CelString(if (a.value) { "true" } else { "false" });
        is CelInt -> new CelString(a.value.toString());
        is CelUint -> new CelString(uintToString(a.bits));
        is CelDouble -> new CelString(formatDouble(a.value));
        is CelTimestamp -> new CelString(timestampText(a));
        is CelDuration -> new CelString(durationText(a));
        is CelIp -> new CelString(ipText(a));
        is CelCidr -> new CelString(cidrText(a));
        is CelBytes -> do {
          let v = utf8Decode(a.bytes);
          if (v == null) { new CelError("invalid UTF-8 in bytes") } else { new CelString(v) }
        }
        else -> noOverload("string", [a]);
      }
    }

    let toBytes(a: CelValue): CelValue {
      when (a) {
        is CelBytes -> a;
        is CelString -> do {
          let out = new ListBuilder<Int>();
          a.value.forEach { (c: Int): Void => utf8Encode(c, out); };
          new CelBytes(out.toList())
        }
        else -> noOverload("bytes", [a]);
      }
    }

`bool(text)` takes the spellings Go's `strconv.ParseBool` does, which
cel-go uses.

    let toBool(a: CelValue): CelValue {
      when (a) {
        is CelBool -> a;
        is CelString -> when (a.value) {
          "1", "t", "T", "true", "TRUE", "True" -> celTrue;
          "0", "f", "F", "false", "FALSE", "False" -> celFalse;
          else -> conversionError("bool", a.value);
        };
        else -> noOverload("bool", [a]);
      }
    }

    let rangeError(type: String): CelError { new CelError("range error converting to ${type}") }

    let conversionError(type: String, text: String): CelError {
      new CelError("Type conversion error: can't convert '${text}' to ${type}")
    }

    let allDigits(text: String): Boolean {
      if (text == "") { return false; }
      var i = String.begin;
      while (text.hasIndex(i)) {
        if (!isDigit(text[i])) { return false; }
        i = text.next(i);
      }
      true
    }

Text to a double: decimal, with an optional sign, fraction, and
exponent, or `inf`, `infinity`, or `nan` in any case, as Go's
`strconv.ParseFloat` reads them. The number is rebuilt in one plain
form (`-12.5e3`) before the host reads it, so every host sees text it
accepts. Anything else, or a value too large for a double, gives null.

    let parseDouble(text: String): Float64? {
      var i = String.begin;
      var sign = "";
      if (text.hasIndex(i) && (text[i] == char'+' || text[i] == char'-')) {
        if (text[i] == char'-') { sign = "-"; }
        i = text.next(i);
      }
      let rest = text.slice(i, text.end);
      let lower = asciiLower(rest);
      if (lower == "inf" || lower == "infinity") { return if (sign == "-") { -Infinity } else { Infinity }; }
      if (lower == "nan") { return NaN; }
      let whole = new StringBuilder();
      let fraction = new StringBuilder();
      let exponent = new StringBuilder();
      while (text.hasIndex(i) && isDigit(text[i])) {
        whole.appendCodePoint(text[i]) orelse panic();
        i = text.next(i);
      }
      if (text.hasIndex(i) && text[i] == char'.') {
        i = text.next(i);
        while (text.hasIndex(i) && isDigit(text[i])) {
          fraction.appendCodePoint(text[i]) orelse panic();
          i = text.next(i);
        }
      }
      let w = whole.toString();
      let f = fraction.toString();
      if (w == "" && f == "") { return null; }
      if (text.hasIndex(i) && (text[i] == char'e' || text[i] == char'E')) {
        i = text.next(i);
        if (text.hasIndex(i) && (text[i] == char'+' || text[i] == char'-')) {
          exponent.appendCodePoint(text[i]) orelse panic();
          i = text.next(i);
        }
        var any = false;
        while (text.hasIndex(i) && isDigit(text[i])) {
          exponent.appendCodePoint(text[i]) orelse panic();
          i = text.next(i);
          any = true;
        }
        if (!any) { return null; }
      }
      if (text.hasIndex(i)) { return null; }
      let e = exponent.toString();
      let plain = "${sign}${if (w == "") { "0" } else { w }}.${if (f == "") { "0" } else { f }}${if (e == "") { "" } else { "e${e}" }}";
      let v = plain.toFloat64() orelse null;
      if (v == null || v == Infinity || v == -Infinity) { return null; }
      v
    }

    let asciiLower(text: String): String {
      let out = new StringBuilder();
      text.forEach { (c: Int): Void =>
        out.appendCodePoint(if (c >= char'A' && c <= char'Z') { c + 32 } else { c }) orelse panic();
      };
      out.toString()
    }

Strict UTF-8: no overlong forms, surrogates, or code points past
U+10FFFF, and no sequence cut short; null for anything else.

    let utf8Decode(bytes: List<Int>): String? {
      let out = new StringBuilder();
      var i = 0;
      let n = bytes.length;
      while (i < n) {
        let b = bytes[i];
        var need = 0;
        var cp = 0;
        var min = 0;
        if (b < 0x80) {
          cp = b;
        } else if (b >= 0xC2 && b < 0xE0) {
          need = 1;
          cp = b & 0x1F;
          min = 0x80;
        } else if (b >= 0xE0 && b < 0xF0) {
          need = 2;
          cp = b & 0x0F;
          min = 0x800;
        } else if (b >= 0xF0 && b < 0xF5) {
          need = 3;
          cp = b & 0x07;
          min = 0x10000;
        } else {
          return null;
        }
        if (i + need >= n) { return null; }
        for (var k = 1; k <= need; k += 1) {
          let c = bytes[i + k];
          if ((c & 0xC0) != 0x80) { return null; }
          cp = (cp << 6) | (c & 0x3F);
        }
        if (cp < min || cp > 0x10FFFF || cp >= 0xD800 && cp <= 0xDFFF) { return null; }
        out.appendCodePoint(cp) orelse panic();
        i += need + 1;
      }
      out.toString()
    }

## Tests

    test("strings and bytes") {
      assert(run("size('\u{1F600}a')") == "2");
      assert(run("'\u{1F600}' > '\u{FFFF}'") == "true");
      assert(run("'abc'.endsWith('bc') && 'abc'.startsWith('ab') && 'abc'.contains('b')") == "true");
      assert(run("string(b'\\xf0\\x9f\\x98\\x80')") == "\"\u{1F600}\"");
      assert(isError("string(b'\\xc0\\x80')"));
      assert(isError("string(b'\\xed\\xa0\\x80')"));
      assert(isError("string(b'\\xf0\\x9f\\x98')"));
      assert(run("bytes('\u{E9}')") == "b\"\\xc3\\xa9\"");
      assert(run("b'a' < b'b' && b'' < b'\\x00'") == "true");
    }

`matches` searches for an RE2 pattern anywhere in the string, in its
function and method forms. A pattern that isn't valid RE2 is an error
when evaluated, not a syntax error, so `&&` and `||` absorb it.

    test("matches") {
      assert(run("'hubba'.matches('ubb') && matches('hubba', 'ubb')") == "true");
      assert(run("'abc'.matches('^b')") == "false");
      assert(run("'abc'.matches('^a') && 'abc'.matches('c$') && 'abc'.matches('\\\\Aabc\\\\z')") == "true");
      assert(run("'abc'.matches('a' + 'b')") == "true");
      assert(run("'ABC'.matches('(?i)b') && !'ABC'.matches('b')") == "true");
      assert(run("'a\\nb'.matches('a.b')") == "false");
      assert(run("'a\\nb'.matches('(?s)a.b')") == "true");
      assert(run("'\u{1F600}'.matches('^.$')") == "true");
      assert(run("'x1_'.matches('^\\\\w+$') && !'\u{E9}'.matches('\\\\w')") == "true");
      assert(run("'a'.matches('(')") == "error(invalid regular expression: at position 1: missing ')')");
      assert(isError("'a'.matches('(' + '')"));
      assert(isError("'a'.matches('\\\\pL')"));
      assert(isError("'a'.matches('(?m)^a')"));
      assert(isError("'a'.matches('(a)\\\\1')"));
      assert(run("false && 'a'.matches('(')") == "false");
      assert(run("'a'.matches('(') || true") == "true");
      assert(run("1.matches('a')") == "error(found no matching overload for 'matches' applied to '(int, string)')");
      assert(isError("'a'.matches(1)"));
    }

A literal pattern compiles with the program, and a pattern from a
variable when the program runs, each time.

    test("matches with variables") {
      let literal = CelProgram.compile("s.matches('^[a-z]+$')") orelse panic();
      let dynamic = CelProgram.compile("s.matches(p)") orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("s", new CelString("abc"));
      vars.set("p", new CelString("b+"));
      assert(outcome(literal, vars) == "true");
      assert(outcome(dynamic, vars) == "true");
      vars.set("s", new CelString("ABC"));
      vars.set("p", new CelString("["));
      assert(outcome(literal, vars) == "false");
      assert(startsWithText(outcome(dynamic, vars), "error(invalid regular expression"));
    }

    test("conversions") {
      assert(run("int('-9223372036854775808')") == "-9223372036854775808");
      assert(isError("int('0x10')"));
      assert(isError("int('9223372036854775808')"));
      assert(run("int(-1.9)") == "-1");
      assert(run("uint(18446744073709549568.0)") == "18446744073709549568u");
      assert(isError("uint(18446744073709551616.0)"));
      assert(run("int(-9223372036854774784.0)") == "-9223372036854774784");
      assert(run("double(9007199254740993u)") == "9.007199254740992e+15");
      assert(run("double('-1e-3')") == "-0.001");
      assert(isError("double('1e400')"));
      assert(run("type(1u) == uint && type(type(1)) == type") == "true");
    }
