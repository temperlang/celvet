# Numbers

CEL's integers are 64 bits, and arithmetic that leaves their range is an
error, never a wrap. Temper's `Int64` wraps, so each operation here
checks its operands first, in pure Temper, the same in every language.

    let intMax = 0x7FFF_FFFF_FFFF_FFFFi64;
    let intMin = -0x7FFF_FFFF_FFFF_FFFFi64 - 1i64;

    let overflow(): CelError { new CelError("integer overflow") }

## int

    let addInt(a: Int64, b: Int64): CelValue {
      if (b > 0i64 && a > intMax - b || b < 0i64 && a < intMin - b) { return overflow(); }
      new CelInt(a + b)
    }

    let subtractInt(a: Int64, b: Int64): CelValue {
      if (b < 0i64 && a > intMax + b || b > 0i64 && a < intMin + b) { return overflow(); }
      new CelInt(a - b)
    }

    let negateInt(a: Int64): CelValue {
      if (a == intMin) { return overflow(); }
      new CelInt(-a)
    }

The product fits when dividing a bound by one operand leaves room for
the other, checked by sign so no step itself overflows.

    let multiplyInt(a: Int64, b: Int64): CelValue {
      if (a == 0i64 || b == 0i64) { return new CelInt(0i64); }
      let fits = if (a > 0i64) {
        if (b > 0i64) { a <= div(intMax, b) } else { b >= div(intMin, a) }
      } else if (b > 0i64) {
        a >= div(intMin, b)
      } else {
        a >= div(intMax, b)
      };
      if (!fits) { return overflow(); }
      new CelInt(a * b)
    }

Division truncates toward zero, and the remainder takes the dividend's
sign; `intMin / -1` overflows, and `intMin % -1` is 0.

    let div(a: Int64, b: Int64): Int64 { a / b orelse panic() }

    let divideInt(a: Int64, b: Int64): CelValue {
      if (b == 0i64) { return new CelError("division by zero"); }
      if (a == intMin && b == -1i64) { return overflow(); }
      new CelInt(a / b orelse panic())
    }

    let remainderInt(a: Int64, b: Int64): CelValue {
      if (b == 0i64) { return new CelError("modulus by zero"); }
      if (b == -1i64) { return new CelInt(0i64); }
      new CelInt(a % b orelse panic())
    }

## uint

A `uint` is held as the same 64 bits in an `Int64`. Flipping the top bit
turns unsigned order into signed order.

    let compareUint(a: Int64, b: Int64): Int {
      compareInt64(a ^ intMin, b ^ intMin)
    }

    let uintLess(a: Int64, b: Int64): Boolean { compareUint(a, b) < 0 }

Sums and differences wrap in `Int64` the same as unsigned arithmetic
does, so a sum that comes out below an operand has carried out of 64
bits.

    let addUint(a: Int64, b: Int64): CelValue {
      let sum = a + b;
      if (uintLess(sum, a)) { return overflow(); }
      new CelUint(sum)
    }

    let subtractUint(a: Int64, b: Int64): CelValue {
      if (uintLess(a, b)) { return overflow(); }
      new CelUint(a - b)
    }

    let multiplyUint(a: Int64, b: Int64): CelValue {
      if (a != 0i64 && uintLess(divideUintBits(-1i64, a), b)) { return overflow(); }
      new CelUint(a * b)
    }

Unsigned division from signed: a divisor of 2^63 or more goes at most
once; a dividend below 2^63 divides as signed; otherwise halve the
dividend, divide, double, and correct by one.

    let divideUintBits(a: Int64, b: Int64): Int64 {
      if (b < 0i64) { return if (uintLess(a, b)) { 0i64 } else { 1i64 }; }
      if (a >= 0i64) { return a / b orelse panic(); }
      let q = ((a >>> 1) / b orelse panic()) << 1;
      let r = a - q * b;
      if (uintLess(r, b)) { q } else { q + 1i64 }
    }

    let divideUint(a: Int64, b: Int64): CelValue {
      if (b == 0i64) { return new CelError("division by zero"); }
      new CelUint(divideUintBits(a, b))
    }

    let remainderUint(a: Int64, b: Int64): CelValue {
      if (b == 0i64) { return new CelError("modulus by zero"); }
      new CelUint(a - divideUintBits(a, b) * b)
    }

    export let uintToString(bits: Int64): String {
      if (bits >= 0i64) { return bits.toString(); }
      let q = divideUintBits(bits, 10i64);
      "${q.toString()}${(bits - q * 10i64).toString()}"
    }

## Conversions between numbers

An integer to the nearest double, in two exact halves so that only the
final sum rounds. (`toFloat64Unsafe` on big values differs by host.)

    let intToDouble(a: Int64): Float64 {
      (a >> 32).toFloat64Unsafe() * 4294967296.0 + (a & 0xFFFF_FFFFi64).toFloat64Unsafe()
    }

    let uintToDouble(a: Int64): Float64 {
      (a >>> 32).toFloat64Unsafe() * 4294967296.0 + (a & 0xFFFF_FFFFi64).toFloat64Unsafe()
    }

Toward zero; NaN, the infinities, and the zeros stay as they are
(Python's backend uses `math.floor`, which raises for the first and
gives the int 0 for -0.0).

    let truncate(x: Float64): Float64 {
      if (x == NaN || x == Infinity || x == -Infinity || isZero(x)) { return x; }
      if (x < 0.0) { x.ceil() } else { x.floor() }
    }

A double's integer part as an `Int64`, exactly, when it's strictly
between -2^63 and 2^63 (CEL's range for `int(double)`), and null
otherwise, NaN included. Built from two 32-bit halves, since `toInt64`
only covers 53 bits.

    let checkedDoubleToInt(x: Float64): Int64? {
      if (!(x > -9.223372036854775808e18 && x < 9.223372036854775808e18)) { return null; }
      let t = truncate(x);
      let negative = t < 0.0;
      let m = t.abs();
      let high = (m / 4294967296.0).floor();
      let low = m - high * 4294967296.0;
      let v = ((high.toInt64() orelse panic()) << 32) + (low.toInt64() orelse panic());
      if (negative) { -v } else { v }
    }

The same for `uint`: from 0 up to, not including, 2^64.

    let checkedDoubleToUint(x: Float64): Int64? {
      if (!(x > -1.0 && x < 1.8446744073709551616e19)) { return null; }
      let m = truncate(x).abs();
      let high = (m / 4294967296.0).floor();
      let low = m - high * 4294967296.0;
      ((high.toInt64() orelse panic()) << 32) + (low.toInt64() orelse panic())
    }

## Doubles

Double division follows IEEE: dividing by zero gives an infinity, or NaN
for 0/0, where Temper's `/` bubbles.

    let divideDouble(a: Float64, b: Float64): Float64 {
      if (!isZero(b)) { return a / b orelse NaN; }
      if (a == NaN || isZero(a)) { return NaN; }
      if ((a < 0.0) != isNegativeZero(b)) { -Infinity } else { Infinity }
    }

`-0.0` and `0.0` are `==` in CEL but not in Temper, which orders -0.0
first: Temper's `==` tells them apart.

    let isNegativeZero(x: Float64): Boolean { x == -0.0 }

### Formatting

`string(double)` as Go's `strconv.FormatFloat(x, 'g', -1, 64)`, which
cel-go uses: the shortest digits that read back the same, in exponent
form (`1e+06`) when the decimal exponent is below -4 or at least 6.
(Implementations differ here: cel-java uses Java's `Double.toString`.)

The digits come from the host's own shortest formatting, which every
backend has, normalized here, since hosts write the same number
differently (`1e-07`, `1.0e-7`). (A pure-Temper shortest-digits
algorithm would make this independent of the host; Lua's runtime gives
16 digits where 17 are needed, so a few values differ there.)

    let formatDouble(x: Float64): String {
      if (x == NaN) { return "NaN"; }
      if (x == Infinity) { return "+Inf"; }
      if (x == -Infinity) { return "-Inf"; }
      if (isZero(x)) { return if (isNegativeZero(x)) { "-0" } else { "0" }; }
      let d = shortestDigits(x);
      let body = d.digits;
      let sign = if (x < 0.0) { "-" } else { "" };
      let exp = d.point - 1;
      if (exp < -4 || exp >= 6) {
        let first = body.slice(String.begin, body.next(String.begin));
        let rest = body.slice(body.next(String.begin), body.end);
        let mantissa = if (rest == "") { first } else { "${first}.${rest}" };
        let expSign = if (exp < 0) { "-" } else { "+" };
        let expDigits = (if (exp < 0) { -exp } else { exp }).toString();
        let padded = if (expDigits.countBetween(String.begin, expDigits.end) < 2) { "0${expDigits}" } else { expDigits };
        return "${sign}${mantissa}e${expSign}${padded}";
      }
      "${sign}${pointAt(body, d.point)}"
    }

A finite double as Go's `strconv.FormatFloat(x, 'f', -1, 64)` writes
it, which cel-go's `format` uses: the same shortest digits, never in
exponent form (`1000000`, `0.0000001`).

    let positionalDouble(x: Float64): String {
      if (isZero(x)) { return if (isNegativeZero(x)) { "-0" } else { "0" }; }
      let d = shortestDigits(x);
      let sign = if (x < 0.0) { "-" } else { "" };
      "${sign}${pointAt(d.digits, d.point)}"
    }

Digits `body` with the decimal point after the first `point` of them,
padded with zeros: `pointAt("15", 1)` is `1.5`, `pointAt("15", -1)`
`0.015`, `pointAt("15", 3)` `150`.

    let pointAt(body: String, point: Int): String {
      let nd = body.countBetween(String.begin, body.end);
      if (point <= 0) {
        return "0.${zeros(-point)}${body}";
      }
      if (point >= nd) {
        return "${body}${zeros(point - nd)}";
      }
      let cut = body.step(String.begin, point);
      "${body.slice(String.begin, cut)}.${body.slice(cut, body.end)}"
    }

A nonzero finite double's shortest digits, from the host, without
leading or trailing zeros, and where its decimal point goes: `1.5e-3`
is `15` with the point at -2.

    class DecimalDigits(public digits: String, public point: Int) {}

    let shortestDigits(x: Float64): DecimalDigits {
      let text = x.abs().toString();
      let digits = new StringBuilder();
      var pointIndex = -1;
      var count = 0;
      var exponent = 0;
      var i = String.begin;
      while (text.hasIndex(i)) {
        let c = text[i];
        if (c == char'.') {
          pointIndex = count;
        } else if (c == char'e' || c == char'E') {
          // Read by hand: hosts disagree on whether `toInt32` takes a `+`.
          var j = text.next(i);
          var expNegative = false;
          if (text.hasIndex(j) && (text[j] == char'+' || text[j] == char'-')) {
            expNegative = text[j] == char'-';
            j = text.next(j);
          }
          while (text.hasIndex(j)) {
            exponent = exponent * 10 + (text[j] - char'0');
            j = text.next(j);
          }
          if (expNegative) { exponent = -exponent; }
          break;
        } else if (c >= char'0' && c <= char'9') {
          digits.appendCodePoint(c) orelse panic();
          count += 1;
        }
        i = text.next(i);
      }
      if (pointIndex < 0) { pointIndex = count; }
      // Strip leading and trailing zeros, keeping the decimal point's place.
      let all = digits.toString();
      var start = String.begin;
      var dp = pointIndex + exponent;
      while (all.hasIndex(start) && all[start] == char'0') {
        start = all.next(start);
        dp -= 1;
      }
      var body = all.slice(start, all.end);
      while (body != "" && body[body.prev(body.end)] == char'0') {
        body = body.slice(String.begin, body.prev(body.end));
      }
      new DecimalDigits(body, dp)
    }

    let zeros(n: Int): String {
      let out = new StringBuilder();
      for (var i = 0; i < n; i += 1) { out.append("0"); }
      out.toString()
    }

## Reading integers

`parseUnsigned` reads decimal digits, or hex digits after `0x`, as
unsigned 64-bit bits, or null for anything else or a value past 2^64 - 1.

    let parseUnsigned(text: String): Int64? {
      let hex = startsWithText(text, "0x") || startsWithText(text, "0X");
      var i = if (hex) { text.step(String.begin, 2) } else { String.begin };
      if (!text.hasIndex(i)) { return null; }
      var v = 0i64;
      while (text.hasIndex(i)) {
        let c = text[i];
        if (hex) {
          if (!isHexDigit(c) || (v >>> 60) != 0i64) { return null; }
          v = (v << 4) | hexValue(c).toInt64();
        } else {
          if (!isDigit(c) || compareUint(v, 1844674407370955161i64) > 0) { return null; }
          let tens = v * 10i64;
          v = tens + (c - char'0').toInt64();
          if (uintLess(v, tens)) { return null; }
        }
        i = text.next(i);
      }
      v
    }

`parseSigned` reads the same, as a magnitude that may be negated, within
`int`'s range, or null.

    let parseSigned(text: String, negative: Boolean): Int64? {
      let m = parseUnsigned(text);
      if (m == null) { return null; }
      if (negative) {
        if (compareUint(m, intMin) > 0) { return null; }
        -m
      } else {
        if (m < 0i64) { return null; }
        m
      }
    }

## Tests

    test("integer overflow is an error") {
      assert(isError("9223372036854775807 + 1"));
      assert(isError("-9223372036854775808 - 1"));
      assert(isError("-(-9223372036854775808)"));
      assert(isError("-9223372036854775808 / -1"));
      assert(run("-9223372036854775808 % -1") == "0");
      assert(isError("3037000500 * 3037000500"));
      assert(run("3037000499 * 3037000499") == "9223372030926249001");
      assert(run("-3037000499 * 3037000499") == "-9223372030926249001");
      assert(isError("18446744073709551615u + 1u"));
      assert(isError("0u - 1u"));
      assert(isError("4294967296u * 4294967296u"));
      assert(run("4294967295u * 4294967297u") == "18446744073709551615u");
      assert(run("18446744073709551615u / 10u") == "1844674407370955161u");
      assert(run("18446744073709551615u % 10u") == "5u");
      assert(run("18446744073709551615u / 9223372036854775808u") == "1u");
    }

    test("doubles follow IEEE") {
      assert(run("1.0 / 0.0") == "double(\"Infinity\")");
      assert(run("-1.0 / 0.0") == "double(\"-Infinity\")");
      assert(run("1.0 / -0.0") == "double(\"-Infinity\")");
      assert(run("0.0 / 0.0") == "double(\"NaN\")");
      assert(run("double('NaN') == double('NaN')") == "false");
      assert(run("-0.0 == 0.0") == "true");
      assert(run("double('NaN') < 1.0 || double('NaN') >= 1.0") == "false");
    }

    test("string(double) as cel-go formats") {
      assert(run("string(123.456)") == "\"123.456\"");
      assert(run("string(-0.0045)") == "\"-0.0045\"");
      assert(run("string(100000.0)") == "\"100000\"");
      assert(run("string(1000000.0)") == "\"1e+06\"");
      assert(run("string(0.0001)") == "\"0.0001\"");
      assert(run("string(0.00001)") == "\"1e-05\"");
      assert(run("string(1.5e300)") == "\"1.5e+300\"");
      assert(run("string(-0.0)") == "\"-0\"");
    }
