# Kubernetes' quantity library

Kubernetes' `kubernetes.quantity` (`library.Quantity()`, from
`k8s.io/apiserver/pkg/cel/library/quantity.go`): resource quantities
(`500m`, `1.5Gi`, `2e3`), of type `kubernetes.Quantity`, read,
written, compared, and added as `resource.Quantity` in
`k8s.io/apimachinery/pkg/api/resource` does it. (Translated from
Kubernetes, Apache-2.0, Copyright The Kubernetes Authors; see NOTICE.)

- `quantity(s)` is the quantity `s`: a number, maybe signed and with a
  point, then a decimal suffix (`n`, `u`, `m`, `k`, `M`, `G`, `T`, `P`,
  `E`), a binary one (`Ki`, `Mi`, `Gi`, `Ti`, `Pi`, `Ei`), or an
  exponent (`e3`, `E-2`); `isQuantity(s)` is whether `s` is one.
- `q.add(r)` and `q.sub(r)` are the sum and difference, of quantities
  or a quantity and an `int`; `sign(q)` is -1, 0, or 1 (a function,
  not a method, as Kubernetes declares it, though its notes say
  `q.sign()`).
- `q.compareTo(r)` is -1, 0, or 1, and `isLessThan` and
  `isGreaterThan` say the same; `==` is the same comparison, so
  `quantity('200M') == quantity('0.2G')`.
- `q.isInteger()` is whether `q.asInteger()` is the `int` it is.
  Kubernetes answers by how it holds the value, not the value alone:
  only a value it holds as an `int64` at a scale of 0 or more, so not
  `1.0` or `1000m`, nor a sum that once went past the `int64` range.
- `q.asApproximateFloat()` is a `double` near it, as Kubernetes
  computes it: the digits as a `double`, times Go's `math.Pow10` of
  the scale.

Kubernetes reads `s` as a decimal of at most 29 significant digits
(70 for binary suffixes), rounding up past those and below a
nanounit (`1.0000000001` is `1000000001n`), and caps binary values at
2^63 - 1. Sums are exact while the scales of the two sides are
within 29 digits of each other; past that, the finer side is rounded
up first. `quantity('1.5Gi')` is written `1536Mi`, its canonical
form, but a quantity Kubernetes reads in canonical form keeps the
text it was written in (`+12Mi`, `012`), as Kubernetes keeps it.

A quantity is Kubernetes' representation of it: its `text`, as
Kubernetes writes it (`String()`), its `format` (`DecimalSI`,
`BinarySI`, or `DecimalExponent`), and its value, `unscaled` (decimal
digits, maybe with a `-`) times 10 to the `scale`, held `big` (as an
`inf.Dec`) or not (as an `int64`), an
[opaque value](values.temper.md#opaque-values), written
`quantity("...")`. Hosts make one from text with `celQuantity`.

    export class CelQuantity(
      public text: String,
      public format: String,
      public unscaled: String,
      public scale: Int,
      public big: Boolean,
    ) extends CelOpaque {
      public get typeName(): String { quantityTypeName }
      public equals(other: CelValue): Boolean { other is CelQuantity && quantityEquals(this, other as CelQuantity orelse panic()) }
      public toString(): String { "quantity(${celText(new CelString(text))})" }
    }

    let quantityTypeName = "kubernetes.Quantity";
    let tQuantity = CelTypeSpec.opaque(quantityTypeName);

The quantity `text` is, or an error saying why it isn't one.

    export let celQuantity(text: String): CelValue {
      let read = parseQuantity(text);
      if (read is QuantityProblem) { new CelError((read as QuantityProblem orelse panic()).message) } else { quantityValue(read as QuantityState orelse panic()) }
    }

## The extension

An [extension object](extensions.temper.md), which
`kubernetesQuantityExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesQuantityExtension(): CelExtension { new K8sQuantityExtension() }

    class K8sQuantityExtension extends Extension {
      public get name(): String { "kubernetes.quantity" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sQuantityFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sQuantityCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sQuantityFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sQuantityCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
        if (name == "_==_") { k8sEqualsEstimate(args, quantityTypeName) } else { k8sQuantityEstimate(name, args) }
      }
      public types(): List<CelTypeSpec> { [tQuantity] }
    }

## Functions

`compareTo`, `isLessThan`, and `isGreaterThan` are semver's too: with
both libraries on, they share these codes and go by the receiver.

    let k8sQuantityFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnQuantity || code == fnIsQuantity) {
        if (n != 1 || !(a is CelString)) { return noOverload(name, args); }
        let read = parseQuantity((a as CelString orelse panic()).value);
        if (code == fnIsQuantity) { return celBool(read is QuantityState); }
        return if (read is QuantityProblem) { new CelError((read as QuantityProblem orelse panic()).message) } else { quantityValue(read as QuantityState orelse panic()) };
      }
      if (a is CelSemver && code >= fnQuantityCompareTo) {
        let semverCode = when (code) {
          fnQuantityCompareTo -> fnCompareTo;
          fnQuantityIsLessThan -> fnIsLessThan;
          else -> fnIsGreaterThan;
        };
        return k8sSemverFunction(semverCode, name, args);
      }
      if (!(a is CelQuantity)) { return noOverload(name, args); }
      let q = quantityState(a as CelQuantity orelse panic());
      if (n == 1) {
        return when (code) {
          fnQuantitySign -> new CelInt(q.value.sign().toInt64());
          fnIsInteger -> celBool(quantityInt64(q) != null);
          fnAsInteger -> do {
            let v = quantityInt64(q);
            if (v == null) { new CelError("cannot convert value to integer") } else { new CelInt(v) }
          }
          fnAsApproximateFloat -> new CelDouble(quantityFloat(q));
          else -> noOverload(name, args);
        };
      }
      let b = args[1];
      if (n != 2) { return noOverload(name, args); }
      if (code == fnQuantityAdd || code == fnQuantitySub) {
        let y = if (b is CelQuantity) {
          quantityState(b as CelQuantity orelse panic())
        } else if (b is CelInt) {
          new QuantityState(qdecOfInt((b as CelInt orelse panic()).value), false, decimalExponentFormat, "")
        } else {
          return noOverload(name, args);
        };
        return quantityValue(if (code == fnQuantityAdd) { quantityAdd(q, y) } else { quantitySub(q, y) });
      }
      if (!(b is CelQuantity)) { return noOverload(name, args); }
      let order = qdecCompare(q.value, quantityState(b as CelQuantity orelse panic()).value);
      when (code) {
        fnQuantityCompareTo -> new CelInt(order.toInt64());
        fnQuantityIsLessThan -> celBool(order < 0);
        fnQuantityIsGreaterThan -> celBool(order > 0);
        else -> noOverload(name, args);
      }
    }

Whether two quantities are equal: their values, however they're
held. (Kubernetes' `==` errs when its right side is a sum or
difference, which it holds by pointer, and its `Equal` doesn't take;
Celvet compares them.)

    let quantityEquals(a: CelQuantity, b: CelQuantity): Boolean {
      qdecCompare(qdecOf(a), qdecOf(b)) == 0
    }

## Representation

A quantity as Kubernetes holds it: its value, whether as an `inf.Dec`
(`big`) rather than an `int64`, its format, and its text, empty until
written.

    class QuantityState(
      public value: QDec,
      public big: Boolean,
      public format: String,
      public text: String,
    ) extends QuantityRead {}

    sealed interface QuantityRead {}

    class QuantityProblem(public message: String) extends QuantityRead {}

    let decimalSIFormat = "DecimalSI";
    let binarySIFormat = "BinarySI";
    let decimalExponentFormat = "DecimalExponent";

    let quantityValue(q: QuantityState): CelQuantity {
      let text = if (q.text.isEmpty) { canonicalQuantity(q) } else { q.text };
      let v = q.value;
      new CelQuantity(text, q.format, qdecUnscaledText(v), v.scale.toInt32Unsafe(), q.big)
    }

    let quantityState(q: CelQuantity): QuantityState {
      new QuantityState(qdecOf(q), q.big, q.format, q.text)
    }

    let qdecOf(q: CelQuantity): QDec {
      let text = q.unscaled;
      let negative = startsWithText(text, "-");
      let digits = if (negative) { text.slice(text.next(String.begin), text.end) } else { text };
      qdec(negative, magOf(codePoints(digits)), q.scale.toInt64())
    }

### Decimals

A decimal: a sign, digits (most significant first, without leading
zeros, none for zero), and a power of ten, as Kubernetes' `Scale`
counts it: the value is the digits times 10^`scale`.

    class QDec(public negative: Boolean, public mag: List<Int>, public scale: Int64) {
      public sign(): Int { if (mag.isEmpty) { 0 } else if (negative) { -1 } else { 1 } }
      public isZero(): Boolean { mag.isEmpty }
    }

    let qdec(negative: Boolean, mag: List<Int>, scale: Int64): QDec { new QDec(negative && !mag.isEmpty, mag, scale) }

    let qdecNeg(x: QDec): QDec { qdec(!x.negative, x.mag, x.scale) }

    let qdecOfInt(v: Int64): QDec {
      let text = v.toString();
      let negative = v < 0i64;
      let digits = if (negative) { text.slice(text.next(String.begin), text.end) } else { text };
      qdec(negative, magOf(codePoints(digits)), 0i64)
    }

    let qdecUnscaledText(x: QDec): String { "${if (x.negative) { "-" } else { "" }}${magText(x.mag)}" }

By value, aligning the scales without writing out the zeros.

    let qdecCompare(x: QDec, y: QDec): Int {
      let sx = x.sign();
      let sy = y.sign();
      if (sx != sy) { return if (sx > sy) { 1 } else { -1 }; }
      if (sx == 0) { return 0; }
      let c = alignedCompare(x, y);
      if (x.negative) { -c } else { c }
    }

    let alignedCompare(x: QDec, y: QDec): Int {
      let top = x.mag.length.toInt64() + x.scale;
      let otherTop = y.mag.length.toInt64() + y.scale;
      if (top != otherTop) { return if (top > otherTop) { 1 } else { -1 }; }
      let n = if (x.mag.length > y.mag.length) { x.mag.length } else { y.mag.length };
      for (var i = 0; i < n; i += 1) {
        let a = if (i < x.mag.length) { x.mag[i] } else { 0 };
        let b = if (i < y.mag.length) { y.mag[i] } else { 0 };
        if (a != b) { return if (a > b) { 1 } else { -1 }; }
      }
      0
    }

The exact sum, at the finer scale. Callers keep the scales close.

    let qdecAdd(x: QDec, y: QDec): QDec {
      let scale = if (x.scale < y.scale) { x.scale } else { y.scale };
      let a = magShift(x.mag, (x.scale - scale).toInt32Unsafe());
      let b = magShift(y.mag, (y.scale - scale).toInt32Unsafe());
      if (x.negative == y.negative) { return qdec(x.negative, magAdd(a, b), scale); }
      let c = magCompare(a, b);
      if (c == 0) { qdec(false, [], scale) } else if (c > 0) { qdec(x.negative, magSub(a, b), scale) } else { qdec(y.negative, magSub(b, a), scale) }
    }

`x` at `scale` or coarser, rounded away from zero if it was finer,
and whether that was exact: Kubernetes' `AsScale`.

    class QRounded(public value: QDec, public exact: Boolean) {}

    let qdecRoundUp(x: QDec, scale: Int64): QRounded {
      if (x.scale >= scale) { return new QRounded(x, true); }
      if (x.isZero()) { return new QRounded(qdec(false, [], scale), true); }
      let drop = scale - x.scale;
      if (drop >= x.mag.length.toInt64()) { return new QRounded(qdec(x.negative, [1], scale), false); }
      let keep = x.mag.length - drop.toInt32Unsafe();
      var exact = true;
      for (var i = keep; i < x.mag.length; i += 1) {
        if (x.mag[i] != 0) { exact = false; }
      }
      let kept = magOf(x.mag.slice(0, keep));
      new QRounded(qdec(x.negative, if (exact) { kept } else { magAdd(kept, [1]) }, scale), exact)
    }

Whether the digits, with their sign, fit an `int64`.

    let qdecFitsInt64(x: QDec): Boolean {
      let c = magCompare(x.mag, maxInt64Mag);
      c <= 0 || x.negative && magCompare(x.mag, minInt64Mag) == 0
    }

    let maxInt64Mag = magOf(codePoints("9223372036854775807"));
    let minInt64Mag = magOf(codePoints("9223372036854775808"));

### Digits

Magnitudes: decimal digits, most significant first, no leading zeros.
`magOf` makes one from digits or their code points.

    let magOf(digits: List<Int>): List<Int> {
      let out = new ListBuilder<Int>();
      for (let c of digits) {
        let d = if (c >= char'0') { c - char'0' } else { c };
        if (!(out.isEmpty && d == 0)) { out.add(d); }
      }
      out.toList()
    }

    let magText(m: List<Int>): String {
      if (m.isEmpty) { return "0"; }
      let out = new StringBuilder();
      for (let d of m) { out.appendCodePoint(char'0' + d) orelse panic(); }
      out.toString()
    }

    let magCompare(a: List<Int>, b: List<Int>): Int {
      if (a.length != b.length) { return if (a.length > b.length) { 1 } else { -1 }; }
      for (var i = 0; i < a.length; i += 1) {
        if (a[i] != b[i]) { return if (a[i] > b[i]) { 1 } else { -1 }; }
      }
      0
    }

    let magAdd(a: List<Int>, b: List<Int>): List<Int> {
      let out = new ListBuilder<Int>();
      var i = a.length - 1;
      var j = b.length - 1;
      var carry = 0;
      while (i >= 0 || j >= 0 || carry > 0) {
        let s = (if (i >= 0) { a[i] } else { 0 }) + (if (j >= 0) { b[j] } else { 0 }) + carry;
        out.add(s % 10);
        carry = s / 10;
        i -= 1;
        j -= 1;
      }
      out.reverse();
      out.toList()
    }

`a - b`, for `a` at least `b`.

    let magSub(a: List<Int>, b: List<Int>): List<Int> {
      let out = new ListBuilder<Int>();
      var j = b.length - 1;
      var borrow = 0;
      for (var i = a.length - 1; i >= 0; i -= 1) {
        var d = a[i] - borrow - (if (j >= 0) { b[j] } else { 0 });
        borrow = if (d < 0) { 1 } else { 0 };
        if (d < 0) { d += 10; }
        out.add(d);
        j -= 1;
      }
      out.reverse();
      magOf(out.toList())
    }

`a` times 10^`k`.

    let magShift(a: List<Int>, k: Int): List<Int> {
      if (a.isEmpty || k == 0) { return a; }
      let out = a.toListBuilder();
      for (var i = 0; i < k; i += 1) { out.add(0); }
      out.toList()
    }

`a` times `m`, up to 1024.

    let magTimes(a: List<Int>, m: Int): List<Int> {
      let out = new ListBuilder<Int>();
      var carry = 0;
      for (var i = a.length - 1; i >= 0; i -= 1) {
        let p = a[i] * m + carry;
        out.add(p % 10);
        carry = p / 10;
      }
      while (carry > 0) {
        out.add(carry % 10);
        carry = carry / 10;
      }
      out.reverse();
      magOf(out.toList())
    }

`a` over `m`, up to 1024, or null if `m` doesn't divide it.

    let magOver(a: List<Int>, m: Int): List<Int>? {
      let out = new ListBuilder<Int>();
      var rest = 0;
      for (let d of a) {
        let n = rest * 10 + d;
        out.add(n / m);
        rest = n % m;
      }
      if (rest == 0) { magOf(out.toList()) } else { null }
    }

    let magTrailingZeros(a: List<Int>): Int {
      var n = 0;
      while (n < a.length && a[a.length - 1 - n] == 0) { n += 1; }
      n
    }

`a` times 2^`n`.

    let magTimesPowerOfTwo(a: List<Int>, n: Int64): List<Int> {
      var m = a;
      var left = n;
      while (left >= 10i64) {
        m = magTimes(m, 1024);
        left -= 10i64;
      }
      while (left > 0i64) {
        m = magTimes(m, 2);
        left -= 1i64;
      }
      m
    }

## Reading

`ParseQuantity`: the number's parts, then its suffix's base, exponent,
and format, then, if they fit, an `int64` at a scale of a nanounit or
coarser; otherwise a decimal, rounded up to a nanounit.

    let formatWrong = "quantities must match the regular expression '^([+-]?[0-9.]+)([eEinumkKMGTP]*[-+]?[0-9]*)$'";
    let numericWrong = "unable to parse numeric part of quantity";
    let suffixWrong = "unable to parse quantity's suffix";

    let minInt32 = -2147483648i64;
    let maxInt32 = 2147483647i64;
    let nanoScale = -9i64;

    let parseQuantity(str: String): QuantityRead {
      if (str.isEmpty) { return new QuantityProblem(formatWrong); }
      if (str == "0") { return new QuantityState(qdec(false, [], 0i64), false, decimalSIFormat, str); }
      let parts = splitQuantity(codePoints(str));
      if (parts == null) { return new QuantityProblem(formatWrong); }
      let suffix = interpretSuffix(parts.suffix);
      if (suffix == null) { return new QuantityProblem(suffixWrong); }
      let numLength = parts.num.length;
      let denomLength = parts.denom.length;
      let wrapped = wrapInt32(suffix.exponent);
      let isZero = parts.num.length == 1 && parts.num[0] == char'0' && magOf(parts.denom).isEmpty;
      let exponent = if (isZero) { wrapped } else { clampScale(suffix.exponent, minInt32, 2i64 * maxInt32) };
      let binary = suffix.format == binarySIFormat;
      var scale = 0i64;
      var precision = -1;
      var mantissa = 0i64;
      var force = false;
      if (!binary) {
        scale = clampScale(exponent - denomLength.toInt64(), minInt32, maxInt32);
        precision = 19 - numLength - denomLength;
        force = precision <= 0;
      } else if (exponent >= 0i64 && denomLength == 0) {
        mantissa = exponent;
        precision = 15 - numLength - (exponent * 3i64 / 10i64).toInt32Unsafe() - 1;
      }
      let shifted = parts.num.toListBuilder();
      shifted.addAll(parts.denom);
      // The int64 path, which keeps the text if it's already canonical.
      if (precision >= 0 && scale >= nanoScale) {
        if (wrapped == minInt32 && denomLength == 0) { return new QuantityProblem(suffixWrong); }
        let digits = magOf(shifted.toList());
        let product = magTimesPowerOfTwo(digits, mantissa);
        let value = qdec(!parts.positive, product, scale);
        let fits = if (binary) { magCompare(product, maxInt64Mag) <= 0 } else { qdecFitsInt64(value) };
        if (fits) {
          let keep = if (binary) {
            magOver(digits, 8) == null
          } else {
            !force && scale % 3i64 == 0i64 && !endsWithZeros(shifted.toList(), 3) && shifted[0] != char'0'
          };
          return new QuantityState(value, false, suffix.format, if (keep) { str } else { "" });
        }
      }
      // The decimal path.
      if (denomLength == 0 && (numLength == 0 || parts.defaulted)) { return new QuantityProblem(numericWrong); }
      var amount = decimalOfDigits(parts.positive, shifted.toList(), denomLength, if (binary) { 70 } else { 29 });
      if (!binary) {
        if (wrapped == minInt32 && !isZero && (denomLength == 0 || precision < 0 || !qdecFitsInt64(amount))) {
          return new QuantityProblem(suffixWrong);
        }
        let effective = clampScale(amount.scale + exponent, minInt32, maxInt32);
        amount = if (effective != minInt32) {
          qdec(amount.negative, amount.mag, effective)
        } else {
          let before = qdecRoundUp(amount, nanoScale - exponent).value;
          qdec(before.negative, before.mag, nanoScale)
        };
      } else {
        amount = qdec(amount.negative, magTimesPowerOfTwo(amount.mag, exponent), amount.scale);
      }
      let negative = amount.negative;
      var magnitude = qdec(false, amount.mag, amount.scale);
      if (!magnitude.isZero()) { magnitude = qdecRoundUp(magnitude, nanoScale).value; }
      var format = suffix.format;
      if (binary && qdecCompare(magnitude, qdec(false, maxInt64Mag, 0i64)) > 0) { magnitude = qdec(false, maxInt64Mag, 0i64); }
      if (binary && !magnitude.isZero() && qdecCompare(magnitude, qdec(false, [1], 0i64)) < 0) { format = decimalSIFormat; }
      new QuantityState(qdec(negative, magnitude.mag, magnitude.scale), true, format, "")
    }

The number's sign, digits before and after the point, and suffix, as
`parseQuantityString` splits them, or null if `str` isn't one. A
number without digits is `0`, and `defaulted`, unless it had zeros.

    class QuantityParts(
      public positive: Boolean,
      public num: List<Int>,
      public denom: List<Int>,
      public suffix: String,
      public defaulted: Boolean,
    ) {}

    let splitQuantity(cps: List<Int>): QuantityParts? {
      let end = cps.length;
      var pos = 0;
      var positive = true;
      if (pos < end && (cps[pos] == char'-' || cps[pos] == char'+')) {
        positive = cps[pos] == char'+';
        pos += 1;
      }
      var sawZeros = false;
      while (pos < end && cps[pos] == char'0') {
        sawZeros = true;
        pos += 1;
      }
      if (pos >= end) { return new QuantityParts(positive, [char'0'], [], "", !sawZeros); }
      let numStart = pos;
      while (pos < end && isDigit(cps[pos])) { pos += 1; }
      var num = cps.slice(numStart, pos);
      if (pos >= end) { return new QuantityParts(positive, num, [], "", false); }
      var defaulted = false;
      if (num.isEmpty) {
        defaulted = !sawZeros;
        num = [char'0'];
      }
      var denom: List<Int> = [];
      if (cps[pos] == char'.') {
        pos += 1;
        let denomStart = pos;
        while (pos < end && isDigit(cps[pos])) { pos += 1; }
        denom = cps.slice(denomStart, pos);
        if (pos >= end) { return new QuantityParts(positive, num, denom, "", defaulted); }
      }
      let suffixStart = pos;
      while (pos < end && isSuffixLetter(cps[pos])) { pos += 1; }
      if (pos < end && (cps[pos] == char'-' || cps[pos] == char'+')) { pos += 1; }
      while (pos < end && isDigit(cps[pos])) { pos += 1; }
      if (pos < end) { return null; }
      new QuantityParts(positive, num, denom, codePointText(cps.slice(suffixStart, end)), defaulted)
    }

    let isSuffixLetter(c: Int): Boolean {
      var found = false;
      "eEinumkKMGTP".forEach { (s: Int): Void => if (s == c) { found = true; }; };
      found
    }

    let codePointText(cps: List<Int>): String {
      let out = new StringBuilder();
      for (let c of cps) { out.appendCodePoint(c) orelse panic(); }
      out.toString()
    }

    let endsWithZeros(cps: List<Int>, n: Int): Boolean {
      if (cps.length < n) { return false; }
      for (var i = cps.length - n; i < cps.length; i += 1) {
        if (cps[i] != char'0') { return false; }
      }
      true
    }

A suffix's base (10 or 2), exponent, and format, or null.

    class QuantitySuffix(public base: Int, public exponent: Int64, public format: String) {}

    let interpretSuffix(suffix: String): QuantitySuffix? {
      let decimal = ["n", "u", "m", "", "k", "M", "G", "T", "P", "E"];
      for (var i = 0; i < decimal.length; i += 1) {
        if (decimal[i] == suffix) { return new QuantitySuffix(10, (i * 3 - 9).toInt64(), decimalSIFormat); }
      }
      let binary = ["Ki", "Mi", "Gi", "Ti", "Pi", "Ei"];
      for (var i = 0; i < binary.length; i += 1) {
        if (binary[i] == suffix) { return new QuantitySuffix(2, ((i + 1) * 10).toInt64(), binarySIFormat); }
      }
      if (!startsWithText(suffix, "e") && !startsWithText(suffix, "E")) { return null; }
      let rest = suffix.slice(suffix.next(String.begin), suffix.end);
      let negative = startsWithText(rest, "-");
      let digits = if (negative || startsWithText(rest, "+")) { rest.slice(rest.next(String.begin), rest.end) } else { rest };
      if (digits.isEmpty || !onlyDigits(digits)) { return null; }
      let exponent = parseSigned(digits, negative);
      if (exponent == null) { null } else { new QuantitySuffix(10, exponent, decimalExponentFormat) }
    }

Go's `int32(x)`, and Kubernetes' clamping of a scale.

    let wrapInt32(x: Int64): Int64 { ((x + 2147483648i64) & 0xFFFF_FFFFi64) - 2147483648i64 }

    let clampScale(x: Int64, low: Int64, high: Int64): Int64 {
      if (x < low) { low } else if (x > high) { high } else { x }
    }

`decFromDigits`: at most `maxDigits` significant digits, the rest
rounding the last up.

    let decimalOfDigits(positive: Boolean, digits: List<Int>, denomLength: Int, maxDigits: Int): QDec {
      let significant = magOf(digits);
      var scale = -denomLength.toInt64();
      if (significant.length <= maxDigits) { return qdec(!positive, significant, scale); }
      let dropped = significant.length - maxDigits;
      scale += dropped.toInt64();
      let rounded = qdecRoundUp(qdec(!positive, significant, 0i64), dropped.toInt64()).value;
      qdec(rounded.negative, rounded.mag, scale)
    }

## Writing

`String()`: the text a quantity was read from, if Kubernetes kept it,
or else its canonical form, `CanonicalizeBytes`: the digits without
trailing zeros, then a suffix of the quantity's format, with the
exponent a multiple of 3 for decimals, or of 10 for binary; binary
quantities only for integers of 1024 or more, and decimal exponents
for past `Ei`.

    let canonicalQuantity(q: QuantityState): String {
      let v = q.value;
      if (v.isZero()) { return "0"; }
      var format = q.format;
      var rounded = v;
      if (format == binarySIFormat) {
        let small = qdecCompare(v, qdecOfInt(-1024i64)) > 0 && qdecCompare(v, qdecOfInt(1024i64)) < 0;
        if (small) {
          format = decimalSIFormat;
        } else if (v.scale >= 70i64) {
          format = decimalExponentFormat;
        } else {
          let r = qdecRoundUp(v, 0i64);
          rounded = r.value;
          if (!r.exact) { format = decimalSIFormat; }
        }
      }
      if (format != binarySIFormat) {
        let c = canonicalDigits(v);
        return "${c.digits}${decimalSuffix(c.exponent, format)}";
      }
      var mag = magShift(rounded.mag, rounded.scale.toInt32Unsafe());
      var times = 0;
      // Kubernetes' int64 path can't negate the most negative int64 to
      // divide it, so leaves it whole.
      let whole = !q.big && rounded.scale == 0i64 && isMostNegative(rounded);
      while (!whole) {
        let next = magOver(mag, 1024);
        if (next == null) { break; }
        mag = next;
        times += 1;
      }
      let sign = if (rounded.negative) { "-" } else { "" };
      if (times == 0) { return "${sign}${magText(mag)}"; }
      if (times <= 6) { return "${sign}${magText(mag)}${["Ki", "Mi", "Gi", "Ti", "Pi", "Ei"][times - 1]}"; }
      let c = canonicalDigits(rounded);
      "${c.digits}${decimalSuffix(c.exponent, decimalExponentFormat)}"
    }

    class CanonicalDigits(public digits: String, public exponent: Int64) {}

`AsCanonicalBytes`: the digits and an exponent, floored to a multiple
of 3 where that fits an `int32`.

    let canonicalDigits(v: QDec): CanonicalDigits {
      let zeros = magTrailingZeros(v.mag);
      let mag = v.mag.slice(0, v.mag.length - zeros);
      let e = v.scale + zeros.toInt64();
      let r = e % 3i64;
      let floored = e - (if (r < 0i64) { r + 3i64 } else { r });
      let exponent = if (floored >= minInt32 && floored <= maxInt32) { floored } else if (e > 0i64) { maxInt32 - 1i64 } else { e };
      let digits = magShift(mag, (e - exponent).toInt32Unsafe());
      new CanonicalDigits("${if (v.negative) { "-" } else { "" }}${magText(digits)}", exponent)
    }

    let decimalSuffix(exponent: Int64, format: String): String {
      if (format == decimalSIFormat && exponent >= -9i64 && exponent <= 18i64 && exponent % 3i64 == 0i64) {
        return ["n", "u", "m", "", "k", "M", "G", "T", "P", "E"][((exponent + 9i64) / 3i64).toInt32Unsafe()];
      }
      if (exponent == 0i64) { "" } else { "e${exponent.toString()}" }
    }

## Arithmetic

`Add` and `Sub`: as `int64`s at the finer scale while both sides are
and the result fits, else as decimals. A zero receiver takes the
other side's format.

    let quantityAdd(q: QuantityState, y: QuantityState): QuantityState {
      let format = if (q.value.isZero()) { y.format } else { q.format };
      if (!q.big && !y.big) {
        let sum = int64Add(q.value, y.value);
        if (sum != null) { return new QuantityState(sum, false, format, ""); }
      }
      new QuantityState(boundedAdd(q.value, y.value), true, format, "")
    }

    let quantitySub(q: QuantityState, y: QuantityState): QuantityState {
      let format = if (q.value.isZero()) { y.format } else { q.format };
      if (!q.big && !y.big) {
        if (isMostNegative(y.value)) {
          let negated = qdecNeg(y.value);
          return new QuantityState(if (q.value.isZero()) { negated } else { boundedAdd(q.value, negated) }, true, format, "");
        }
        let difference = int64Add(q.value, qdecNeg(y.value));
        if (difference != null) { return new QuantityState(difference, false, format, ""); }
      }
      new QuantityState(boundedAdd(q.value, qdecNeg(y.value)), true, format, "")
    }

    let isMostNegative(x: QDec): Boolean { x.negative && magCompare(x.mag, minInt64Mag) == 0 }

`int64Amount.Add`: a zero side leaves the other as it is; otherwise
the coarser side, scaled to the finer, and the sum must fit.

    let int64Add(a: QDec, b: QDec): QDec? {
      if (b.isZero()) { return a; }
      if (a.isZero()) { return b; }
      let gap = if (a.scale > b.scale) { a.scale - b.scale } else { b.scale - a.scale };
      if (gap > 18i64) { return null; }
      let coarse = if (a.scale > b.scale) { a } else { b };
      let scaled = qdec(coarse.negative, magShift(coarse.mag, gap.toInt32Unsafe()), coarse.scale - gap);
      if (!qdecFitsInt64(scaled)) { return null; }
      let sum = qdecAdd(a, b);
      if (qdecFitsInt64(sum)) { sum } else { null }
    }

`addDecBoundedScale`: a zero side leaves the other as it is; scales
more than 29 apart round the finer side up to 29 below the coarser.

    let boundedAdd(x: QDec, y: QDec): QDec {
      if (y.isZero()) { return x; }
      if (x.isZero()) { return y; }
      if (x.scale - y.scale > 29i64) { return qdecAdd(x, qdecRoundUp(y, x.scale - 29i64).value); }
      if (y.scale - x.scale > 29i64) { return qdecAdd(qdecRoundUp(x, y.scale - 29i64).value, y); }
      qdecAdd(x, y)
    }

`AsInt64`: only an `int64` at a scale of 0 or more, scaled to 0.

    let quantityInt64(q: QuantityState): Int64? {
      let v = q.value;
      if (q.big || v.scale < 0i64) { return null; }
      if (v.isZero()) { return 0i64; }
      if (v.scale > 18i64) { return null; }
      let scaled = qdec(v.negative, magShift(v.mag, v.scale.toInt32Unsafe()), 0i64);
      if (!qdecFitsInt64(scaled)) { return null; }
      parseSigned(magText(scaled.mag), scaled.negative) orelse panic()
    }

`AsApproximateFloat64`: the digits as the nearest `double`, times Go's
`math.Pow10` of the scale, whose tables this copies.

    let quantityFloat(q: QuantityState): Float64 {
      let v = q.value;
      let base = if (v.mag.length > 400) {
        if (v.negative) { -Infinity } else { Infinity }
      } else {
        // With a point, as Temper's Lua reads integer text as an integer.
        "${if (v.negative) { "-" } else { "" }}${magText(v.mag)}.0".toFloat64() orelse panic()
      };
      if (base == 0.0 || v.scale == 0i64) { return base; }
      base * goPow10(v.scale)
    }

    let goPow10(n: Int64): Float64 {
      if (n >= 0i64 && n <= 308i64) {
        let i = n.toInt32Unsafe();
        return pow10Big[i / 32] * pow10Small[i % 32];
      }
      if (n < 0i64 && n >= -323i64) {
        let i = -n.toInt32Unsafe();
        return pow10BigNegative[i / 32] / pow10Small[i % 32];
      }
      if (n > 0i64) { Infinity } else { 0.0 }
    }

    let pow10Small = [
      1e0, 1e1, 1e2, 1e3, 1e4, 1e5, 1e6, 1e7, 1e8, 1e9, 1e10, 1e11, 1e12, 1e13, 1e14, 1e15,
      1e16, 1e17, 1e18, 1e19, 1e20, 1e21, 1e22, 1e23, 1e24, 1e25, 1e26, 1e27, 1e28, 1e29, 1e30, 1e31,
    ];
    let pow10Big = [1e0, 1e32, 1e64, 1e96, 1e128, 1e160, 1e192, 1e224, 1e256, 1e288];
    let pow10BigNegative = [1e0, 1e-32, 1e-64, 1e-96, 1e-128, 1e-160, 1e-192, 1e-224, 1e-256, 1e-288, 1e-320];

The codes of the library's functions, which the
[planner](plan.temper.md) looks up by name.

    let fnQuantity = 960;
    let fnIsQuantity = 961;
    let fnQuantitySign = 962;
    let fnIsInteger = 963;
    let fnAsInteger = 964;
    let fnAsApproximateFloat = 965;
    let fnQuantityAdd = 966;
    let fnQuantitySub = 967;
    let fnQuantityCompareTo = 968;
    let fnQuantityIsLessThan = 969;
    let fnQuantityIsGreaterThan = 970;

    let addK8sQuantityCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("quantity", fnQuantity);
      codes.set("isQuantity", fnIsQuantity);
      codes.set("sign", fnQuantitySign);
      codes.set("isInteger", fnIsInteger);
      codes.set("asInteger", fnAsInteger);
      codes.set("asApproximateFloat", fnAsApproximateFloat);
      codes.set("add", fnQuantityAdd);
      codes.set("sub", fnQuantitySub);
      codes.set("compareTo", fnQuantityCompareTo);
      codes.set("isLessThan", fnQuantityIsLessThan);
      codes.set("isGreaterThan", fnQuantityIsGreaterThan);
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids,
and the type's name, `kubernetes.Quantity`, as a type value.

    let k8sQuantityFunctions(): List<CelFunction> {
      [
        fun("quantity", [ov("string_to_quantity", [tString], tQuantity)]),
        fun("isQuantity", [ov("is_quantity_string", [tString], tBool)]),
        fun("sign", [ov("quantity_sign", [tQuantity], tInt)]),
        fun("isGreaterThan", [member("quantity_is_greater_than", [tQuantity, tQuantity], tBool)]),
        fun("isLessThan", [member("quantity_is_less_than", [tQuantity, tQuantity], tBool)]),
        fun("compareTo", [member("quantity_compare_to", [tQuantity, tQuantity], tInt)]),
        fun("asApproximateFloat", [member("quantity_get_float", [tQuantity], tDouble)]),
        fun("asInteger", [member("quantity_get_int", [tQuantity], tInt)]),
        fun("isInteger", [member("quantity_is_integer", [tQuantity], tBool)]),
        fun("add", [
          member("quantity_add", [tQuantity, tQuantity], tQuantity),
          member("quantity_add_int", [tQuantity, tInt], tQuantity),
        ]),
        fun("sub", [
          member("quantity_sub", [tQuantity, tQuantity], tQuantity),
          member("quantity_sub_int", [tQuantity, tInt], tQuantity),
        ]),
      ]
    }

## Costs

Kubernetes': reading text costs a tenth of its size, rounded up, and
the rest 1.

    let k8sQuantityCost(code: Int, args: List<CelValue>): Int {
      if ((code == fnQuantity || code == fnIsQuantity) && !args.isEmpty) { factorCost(valueSize(args[0]), traversalFactor) } else { 1 }
    }

    let k8sQuantityEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.isEmpty) { return null; }
      let a = args[0];
      let text = new CostRange(factorFloat(a.minSize, traversalFactor), factorFloat(a.maxSize, traversalFactor));
      let one = fixedCost(1.0);
      if (name == "quantity") { return sizedEstimate(text, tQuantity); }
      if (name == "isQuantity") { return sizedEstimate(text, tBool); }
      if (isKnownOther(a.type, [quantityTypeName])) { return null; }
      when (name) {
        "sign", "asInteger", "compareTo" -> sizedEstimate(one, tInt);
        "isInteger", "isGreaterThan", "isLessThan" -> sizedEstimate(one, tBool);
        "asApproximateFloat" -> sizedEstimate(one, tDouble);
        "add", "sub" -> sizedEstimate(one, tQuantity);
        else -> null;
      }
    }

## Tests

Kubernetes' own cases (`TestQuantity` in `library/quantity_test.go`).

    test("kubernetes quantity") {
      for (let c of [
        ["quantity(\"12Mi\")", "quantity(\"12Mi\")"],
        ["quantity(\"10Mo\")", "error(${formatWrong})"],
        ["quantity(\"10Mm\")", "error(unable to parse quantity's suffix)"],
        ["isQuantity(\"20\")", "true"], ["isQuantity(\"20M\")", "true"], ["isQuantity(\"20Mi\")", "true"],
        ["isQuantity(\"20Mo\")", "false"], ["isQuantity(\"10Mm\")", "false"],
        ["quantity(\"200M\") == quantity(\"200M\")", "true"],
        ["quantity(\"200M\") == quantity(\"0.2G\") && quantity(\"0.2G\") == quantity(\"200M\")", "true"],
        ["quantity(\"2M\") == quantity(\"0.002G\") && quantity(\"2000k\") == quantity(\"2M\") && quantity(\"0.002G\") == quantity(\"2000k\")", "true"],
        ["quantity(\"200M\") == quantity(\"0.3G\")", "false"],
        ["quantity(\"50M\").isLessThan(quantity(\"50Mi\"))", "true"],
        ["quantity(\"50M\").isLessThan(quantity(\"100M\"))", "true"],
        ["quantity(\"100M\").isLessThan(quantity(\"50M\"))", "false"],
        ["quantity(\"50Mi\").isGreaterThan(quantity(\"50M\"))", "true"],
        ["quantity(\"150Mi\").isGreaterThan(quantity(\"100Mi\"))", "true"],
        ["quantity(\"50M\").isGreaterThan(quantity(\"100M\"))", "false"],
        ["quantity(\"200M\").compareTo(quantity(\"0.2G\"))", "0"],
        ["quantity(\"50M\").compareTo(quantity(\"50Mi\"))", "-1"],
        ["quantity(\"50Mi\").compareTo(quantity(\"50M\"))", "1"],
        ["quantity(\"50k\").add(quantity(\"20\")) == quantity(\"50.02k\")", "true"],
        ["quantity(\"50k\").add(20).isLessThan(quantity(\"50020\"))", "false"],
        ["quantity(\"50k\").sub(quantity(\"20\")) == quantity(\"49.98k\")", "true"],
        ["quantity(\"50k\").sub(20) == quantity(\"49980\")", "true"],
        ["quantity(\"50k\").add(20).sub(quantity(\"100k\")).asInteger()", "-49980"],
        ["quantity(\"50k\").add(20).sub(quantity(\"100k\")).sub(-50000).asInteger()", "20"],
        ["quantity(\"50k\").asInteger()", "50000"],
        ["quantity(\"9999999999999999999999999999999999999G\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"9999999999999999999999999999999999999G\").isInteger()", "false"],
        ["quantity(\"50\").isInteger()", "true"],
        ["quantity(\"9223372036854775807\").isInteger()", "true"],
        ["quantity(\"9223372036854775807\").asInteger()", "9223372036854775807"],
        ["quantity(\"-9223372036854775808\").isInteger()", "true"],
        ["quantity(\"-9223372036854775808\").asInteger()", "-9223372036854775808"],
        ["quantity(\"9223372036854775808\").isInteger()", "false"],
        ["quantity(\"9223372036854775808\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"-9223372036854775809\").isInteger()", "false"],
        ["isQuantity(\"9223372036854775808\")", "true"],
        ["quantity(\"1000000000000000000\").isInteger()", "true"],
        ["quantity(\"1000000000000000000\").asInteger()", "1000000000000000000"],
        ["quantity(\"50.703k\").asApproximateFloat()", "50703.0"],
        ["[quantity(\"9999999999999999999999999999999999999\")].all(x, x.add(quantity(\"1\")).compareTo(x.add(quantity(\"2\"))) == -1)", "true"],
        ["[quantity(\"1Gi\")].all(x, x.isLessThan(quantity(\"1.5Gi\")) && x.isInteger())", "true"],
        ["[quantity(\"1Gi\")].all(x, x.isLessThan(quantity(\"1.5Gi\")) && x.asInteger() == 1073741824)", "true"],
        ["[quantity(\"1Gi\")].all(x, x.isGreaterThan(quantity(\"0.5Gi\")) && x.isInteger())", "true"],
        ["[quantity(\"1Gi\")].all(x, x.isGreaterThan(quantity(\"0.5Gi\")) && x.asInteger() == 1073741824)", "true"],
        ["[quantity(\"1Gi\")].all(x, x.compareTo(quantity(\"1.5Gi\")) == -1 && x.isInteger())", "true"],
        ["[quantity(\"1Gi\")].all(x, x.compareTo(quantity(\"1.5Gi\")) == -1 && x.asInteger() == 1073741824)", "true"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([]));
      assert(checked("isQuantity([1, 2, 3])", env) == "1:1: found no matching overload for 'isQuantity' applied to '(list(int))'");
      assert(checked("quantity('1').add(1).sub(quantity('1'))", env) == "kubernetes.Quantity");
      assert(checked("sign(quantity('1')) + quantity('1').asInteger()", env) == "int");
      assert(checked("quantity('1').sign()", env) == "1:14: found no matching overload for 'sign' applied to 'kubernetes.Quantity.()'");
    }

Kubernetes' examples (`library/quantity.go`, but those that pass
strings to `add` and `sub`; and `quantity('Mi')`, which its notes call
an error but its code reads as 0), the type, sums of negative
numbers, and semver's comparisons beside quantities'.

    test("kubernetes quantity details") {
      for (let c of [
        ["isQuantity('1.5G') && isQuantity('200k') && isQuantity('10000k') && isQuantity('1.3Gi')", "true"],
        ["isQuantity('200K') || isQuantity('Three') || isQuantity('1,3G')", "false"],
        ["quantity('Mi')", "quantity(\"0\")"],
        ["quantity('50000000G').isInteger() && quantity('50k').isInteger()", "true"],
        ["quantity('50k').asInteger() == 50000", "true"],
        ["quantity('50k').sub(20000).asApproximateFloat() == 30000.0", "true"],
        ["quantity('50k').add(20) == quantity('50020')", "true"],
        ["quantity('50k').sub(20000) == quantity('30k')", "true"],
        ["quantity('50k').add(20).sub(quantity('100k')).sub(-50000) == quantity('20')", "true"],
        ["sign(quantity('-1.5').add(quantity('-500m')))", "-1"],
        ["sign(quantity('-1.5').add(quantity('1.5')))", "0"],
        ["type(quantity('1')) == kubernetes.Quantity", "true"],
        ["quantity('1') == 1", "false"],
        ["quantity('1').add('1')", "error(found no matching overload for 'add' applied to '(kubernetes.Quantity, string)')"],
        ["semver('1.0.0').compareTo(semver('1.2.0')) + quantity('2').compareTo(quantity('1'))", "0"],
        ["semver('1.0.0').isLessThan(semver('1.2.0')) && quantity('2').isGreaterThan(quantity('1'))", "true"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
      let host = celQuantity("1.5Gi");
      assert(host.toString() == "quantity(\"1536Mi\")");
      assert(celQuantity("1K").toString() == "<error: unable to parse quantity's suffix>");
      if (host is CelQuantity) {
        assert(host.format == "BinarySI" && host.unscaled == "16106127360" && host.scale == -1 && host.big);
      }
      let sum = runIn("quantity('1.5').add(quantity('0.5'))", extensionsEnv(["kubernetes.quantity"]));
      assert(sum == "quantity(\"2\")");
    }

Reading and writing, from the inputs of Kubernetes' own tests
(`TestQuantityParse`, `TestQuantityString`, and the rest in
`resource/quantity_test.go`), with what Kubernetes' code makes of them.

    test("kubernetes quantity reading") {
      for (let c of [
        ["quantity(\"0\")", "quantity(\"0\")"],
        ["quantity(\"0n\")", "quantity(\"0\")"],
        ["quantity(\"0Ki\")", "quantity(\"0\")"],
        ["quantity(\".\")", "quantity(\"0\")"],
        ["quantity(\".Ki\")", "quantity(\"0\")"],
        ["quantity(\"1\")", "quantity(\"1\")"],
        ["quantity(\"1Ki\")", "quantity(\"1Ki\")"],
        ["quantity(\"8Ki\")", "quantity(\"8Ki\")"],
        ["quantity(\"7Mi\")", "quantity(\"7Mi\")"],
        ["quantity(\"3Ei\")", "quantity(\"3Ei\")"],
        ["quantity(\"100Ti\")", "quantity(\"100Ti\")"],
        ["quantity(\"5n\")", "quantity(\"5n\")"],
        ["quantity(\"4u\")", "quantity(\"4u\")"],
        ["quantity(\"3m\")", "quantity(\"3m\")"],
        ["quantity(\"50k\")", "quantity(\"50k\")"],
        ["quantity(\"300T\")", "quantity(\"300T\")"],
        ["quantity(\"1E\")", "quantity(\"1E\")"],
        ["quantity(\"1E-3\")", "quantity(\"1E-3\")"],
        ["quantity(\"1e3\")", "quantity(\"1e3\")"],
        ["quantity(\"1e14\")", "quantity(\"100e12\")"],
        ["quantity(\"100.035k\")", "quantity(\"100.035k\")"],
        ["quantity(\"0.001\")", "quantity(\"1m\")"],
        ["quantity(\"0.0005k\")", "quantity(\"500m\")"],
        ["quantity(\"0.00050k\")", "quantity(\"500m\")"],
        ["quantity(\"0.50000\")", "quantity(\"500m\")"],
        ["quantity(\"0.5e-1\")", "quantity(\"50e-3\")"],
        ["quantity(\"10.035M\")", "quantity(\"10.035M\")"],
        ["quantity(\"1.3E+6\")", "quantity(\"1300e3\")"],
        ["quantity(\"1.40e9\")", "quantity(\"1400e6\")"],
        ["quantity(\"7.123456M\")", "quantity(\"7.123456M\")"],
        ["quantity(\"6.987654321G\")", "quantity(\"6.987654321G\")"],
        ["quantity(\"1.01E\")", "quantity(\"1010P\")"],
        ["quantity(\"3.001n\")", "quantity(\"4n\")"],
        ["quantity(\"1.1E-9\")", "quantity(\"2e-9\")"],
        ["quantity(\"0.0000000001\")", "quantity(\"1n\")"],
        ["quantity(\"0.0000000005\")", "quantity(\"1n\")"],
        ["quantity(\"0.5e-9\")", "quantity(\"1e-9\")"],
        ["quantity(\"0.9n\")", "quantity(\"1n\")"],
        ["quantity(\"0.00000012345\")", "quantity(\"124n\")"],
        ["quantity(\"9Ei\")", "quantity(\"9223372036854775807\")"],
        ["quantity(\"9223372036854775807Ki\")", "quantity(\"9223372036854775807\")"],
        ["quantity(\"12E\")", "quantity(\"12E\")"],
        ["quantity(\"100.035Ki\")", "quantity(\"102435840m\")"],
        ["quantity(\"0.5Mi\")", "quantity(\"512Ki\")"],
        ["quantity(\"0.025Ti\")", "quantity(\"27487790694400m\")"],
        ["quantity(\"0.000000000001Ki\")", "quantity(\"2n\")"],
        ["quantity(\".001\")", "quantity(\"1m\")"],
        ["quantity(\".1G\")", "quantity(\"100M\")"],
        ["quantity(\"1.\")", "quantity(\"1.\")"],
        ["quantity(\"1.G\")", "quantity(\"1.G\")"],
        ["quantity(\"1e309\")", "quantity(\"1e309\")"],
        ["quantity(\"0e309\")", "quantity(\"0\")"],
        ["quantity(\"1e-324\")", "quantity(\"1e-9\")"],
        ["quantity(\"1e-2147483649\")", "quantity(\"1e-9\")"],
        ["quantity(\"+12Mi\")", "quantity(\"+12Mi\")"],
        ["quantity(\"012\")", "quantity(\"012\")"],
        ["quantity(\"-0\")", "quantity(\"0\")"],
        ["quantity(\"1.5G\")", "quantity(\"1500M\")"],
        ["quantity(\"1.5Gi\")", "quantity(\"1536Mi\")"],
        ["quantity(\"1000m\")", "quantity(\"1\")"],
        ["quantity(\"1Mi\")", "quantity(\"1Mi\")"],
        ["quantity(\"8Mi\")", "quantity(\"8Mi\")"],
        ["quantity(\"1024Ki\")", "quantity(\"1Mi\")"],
        ["quantity(\"1e21\")", "quantity(\"1e21\")"],
        ["quantity(\"1000E\")", "quantity(\"1e21\")"],
        ["quantity(\"5000E\")", "quantity(\"5e21\")"],
        ["quantity(\"9223372036854775808\")", "quantity(\"9223372036854775808\")"],
        ["quantity(\"-9223372036854775808\")", "quantity(\"-9223372036854775808\")"],
        ["quantity(\"-9223372036854775809\")", "quantity(\"-9223372036854775809\")"],
        ["quantity(\"1.0000000001\")", "quantity(\"1000000001n\")"],
        ["quantity(\"123456789012345678901234567890123\")", "quantity(\"123456789012345678901234567900k\")"],
        ["quantity(\"1.23456789012345678901234567890123e40\")", "quantity(\"12345678901234567890123456790e12\")"],
        ["quantity(\"Mi\")", "quantity(\"0\")"],
        ["quantity(\"k\")", "quantity(\"0\")"],
        ["quantity(\"1.1.M\")", "error(${formatWrong})"],
        ["quantity(\"1+1.0M\")", "error(${formatWrong})"],
        ["quantity(\"0.1mi\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"aoeu\")", "error(${formatWrong})"],
        ["quantity(\".5i\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1i\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"-3.01e-\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"--1\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1e\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1ee3\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1KiKi\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1K\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1ki\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1Ki1\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"Ki1\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\".e-10\")", "error(unable to parse numeric part of quantity)"],
        ["quantity(\"-.Pi\")", "error(unable to parse numeric part of quantity)"],
        ["quantity(\"Ei\")", "error(unable to parse numeric part of quantity)"],
        ["quantity(\"e2147483649\")", "error(unable to parse numeric part of quantity)"],
        ["quantity(\"1e9223372036854775808\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1e-9223372036854775809\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1e2147483648\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"1e-2147483648\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"999999999999999999.9e2147483648\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"0.0000000000000000001e2147483648\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"10Mo\")", "error(${formatWrong})"],
        ["quantity(\"10Mm\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"200K\")", "error(unable to parse quantity's suffix)"],
        ["quantity(\"Three\")", "error(${formatWrong})"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
    }

Integers, floats, and signs, as Kubernetes holds the values: `1.0`
isn't an integer, nor is anything past the `int64` range, and floats
are Go's arithmetic.

    test("kubernetes quantity numbers") {
      for (let c of [
        ["quantity(\"1.0\").isInteger()", "false"],
        ["quantity(\"1.0\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1.0\").asApproximateFloat() == 1.0", "true"],
        ["sign(quantity(\"1.0\"))", "1"],
        ["quantity(\"1000m\").isInteger()", "false"],
        ["quantity(\"1000m\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1000m\").asApproximateFloat() == 1.0", "true"],
        ["sign(quantity(\"1000m\"))", "1"],
        ["quantity(\"0.0\").isInteger()", "false"],
        ["quantity(\"0.0\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"0.0\").asApproximateFloat() == 0.0", "true"],
        ["sign(quantity(\"0.0\"))", "0"],
        ["quantity(\"1Gi\").isInteger()", "true"],
        ["quantity(\"1Gi\").asInteger()", "1073741824"],
        ["quantity(\"1Gi\").asApproximateFloat() == 1.073741824e+09", "true"],
        ["sign(quantity(\"1Gi\"))", "1"],
        ["quantity(\"9223372036854775807\").isInteger()", "true"],
        ["quantity(\"9223372036854775807\").asInteger()", "9223372036854775807"],
        ["quantity(\"9223372036854775807\").asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["sign(quantity(\"9223372036854775807\"))", "1"],
        ["quantity(\"1e18\").isInteger()", "true"],
        ["quantity(\"1e18\").asInteger()", "1000000000000000000"],
        ["quantity(\"1e18\").asApproximateFloat() == 1e+18", "true"],
        ["sign(quantity(\"1e18\"))", "1"],
        ["quantity(\"1e19\").isInteger()", "false"],
        ["quantity(\"1e19\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1e19\").asApproximateFloat() == 1e+19", "true"],
        ["sign(quantity(\"1e19\"))", "1"],
        ["quantity(\"50.703k\").isInteger()", "true"],
        ["quantity(\"50.703k\").asInteger()", "50703"],
        ["quantity(\"50.703k\").asApproximateFloat() == 50703.0", "true"],
        ["sign(quantity(\"50.703k\"))", "1"],
        ["quantity(\"0.1\").isInteger()", "false"],
        ["quantity(\"0.1\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"0.1\").asApproximateFloat() == 0.1", "true"],
        ["sign(quantity(\"0.1\"))", "1"],
        ["quantity(\"1e-10\").isInteger()", "false"],
        ["quantity(\"1e-10\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1e-10\").asApproximateFloat() == 1e-09", "true"],
        ["sign(quantity(\"1e-10\"))", "1"],
        ["quantity(\"1e300\").isInteger()", "false"],
        ["quantity(\"1e300\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1e300\").asApproximateFloat() == 1e+300", "true"],
        ["sign(quantity(\"1e300\"))", "1"],
        ["quantity(\"1e400\").isInteger()", "false"],
        ["quantity(\"1e400\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1e400\").asApproximateFloat() == double(\"Infinity\")", "true"],
        ["sign(quantity(\"1e400\"))", "1"],
        ["quantity(\"-1.5\").isInteger()", "false"],
        ["quantity(\"-1.5\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"-1.5\").asApproximateFloat() == -1.5", "true"],
        ["sign(quantity(\"-1.5\"))", "-1"],
        ["quantity(\"1.0000000001\").isInteger()", "false"],
        ["quantity(\"1.0000000001\").asInteger()", "error(cannot convert value to integer)"],
        ["quantity(\"1.0000000001\").asApproximateFloat() == 1.000000001", "true"],
        ["sign(quantity(\"1.0000000001\"))", "1"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
    }

Sums and differences: exact while both sides are `int64`s and the
result fits, then decimals, with scales more than 29 apart rounded;
the most negative `int64`; formats passing to a zero receiver.

    test("kubernetes quantity arithmetic") {
      for (let c of [
        ["quantity(\"50k\").add(quantity(\"20\"))", "quantity(\"50020\")"],
        ["quantity(\"50k\").add(quantity(\"20\")).isInteger()", "true"],
        ["quantity(\"50k\").add(quantity(\"20\")).asApproximateFloat() == 50020.0", "true"],
        ["quantity(\"1.5\").add(quantity(\"0.5\"))", "quantity(\"2\")"],
        ["quantity(\"1.5\").add(quantity(\"0.5\")).isInteger()", "false"],
        ["quantity(\"1.5\").add(quantity(\"0.5\")).asApproximateFloat() == 2.0", "true"],
        ["quantity(\"0\").add(5)", "quantity(\"5\")"],
        ["quantity(\"0\").add(5).isInteger()", "true"],
        ["quantity(\"0\").add(5).asApproximateFloat() == 5.0", "true"],
        ["quantity(\"0Ki\").add(quantity(\"1e80\"))", "quantity(\"100e78\")"],
        ["quantity(\"0Ki\").add(quantity(\"1e80\")).isInteger()", "false"],
        ["quantity(\"0Ki\").add(quantity(\"1e80\")).asApproximateFloat() == 1e+80", "true"],
        ["quantity(\"1Ki\").add(quantity(\"1e80\"))", "quantity(\"88817841970012523233890533448153803419700125232338905334472656250Pi\")"],
        ["quantity(\"1Ki\").add(quantity(\"1e80\")).isInteger()", "false"],
        ["quantity(\"1Ki\").add(quantity(\"1e80\")).asApproximateFloat() == 9.999999999999999e+79", "true"],
        ["quantity(\"1e80\").add(quantity(\"1n\"))", "quantity(\"100000000000000000000000000001e51\")"],
        ["quantity(\"1e80\").add(quantity(\"1n\")).isInteger()", "false"],
        ["quantity(\"1e80\").add(quantity(\"1n\")).asApproximateFloat() == 9.999999999999999e+79", "true"],
        ["quantity(\"9223372036854775807\").add(1)", "quantity(\"9223372036854775808\")"],
        ["quantity(\"9223372036854775807\").add(1).isInteger()", "false"],
        ["quantity(\"9223372036854775807\").add(1).asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["quantity(\"9223372036854775807\").add(1).sub(1)", "quantity(\"9223372036854775807\")"],
        ["quantity(\"9223372036854775807\").add(1).sub(1).isInteger()", "false"],
        ["quantity(\"9223372036854775807\").add(1).sub(1).asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["quantity(\"-4Ei\").add(quantity(\"-4Ei\"))", "quantity(\"-8Ei\")"],
        ["quantity(\"-4Ei\").add(quantity(\"-4Ei\")).isInteger()", "false"],
        ["quantity(\"-4Ei\").add(quantity(\"-4Ei\")).asApproximateFloat() == -9.223372036854776e+18", "true"],
        ["quantity(\"-8Ei\").add(quantity(\"0\"))", "quantity(\"-9223372036854775807\")"],
        ["quantity(\"-8Ei\").add(quantity(\"0\")).isInteger()", "false"],
        ["quantity(\"-8Ei\").add(quantity(\"0\")).asApproximateFloat() == -9.223372036854776e+18", "true"],
        ["quantity(\"0\").sub(-9223372036854775808)", "quantity(\"9223372036854775808\")"],
        ["quantity(\"0\").sub(-9223372036854775808).isInteger()", "false"],
        ["quantity(\"0\").sub(-9223372036854775808).asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["quantity(\"1\").sub(-9223372036854775808)", "quantity(\"9223372036854775809\")"],
        ["quantity(\"1\").sub(-9223372036854775808).isInteger()", "false"],
        ["quantity(\"1\").sub(-9223372036854775808).asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["quantity(\"-9223372036854775808\").sub(-9223372036854775808)", "quantity(\"0\")"],
        ["quantity(\"-9223372036854775808\").sub(-9223372036854775808).isInteger()", "false"],
        ["quantity(\"-9223372036854775808\").sub(-9223372036854775808).asApproximateFloat() == 0.0", "true"],
        ["quantity(\"1Gi\").sub(quantity(\"512Mi\"))", "quantity(\"512Mi\")"],
        ["quantity(\"1Gi\").sub(quantity(\"512Mi\")).isInteger()", "true"],
        ["quantity(\"1Gi\").sub(quantity(\"512Mi\")).asApproximateFloat() == 5.36870912e+08", "true"],
        ["quantity(\"1Gi\").add(quantity(\"500m\"))", "quantity(\"1073741824500m\")"],
        ["quantity(\"1Gi\").add(quantity(\"500m\")).isInteger()", "false"],
        ["quantity(\"1Gi\").add(quantity(\"500m\")).asApproximateFloat() == 1.0737418245e+09", "true"],
        ["quantity(\"100m\").sub(quantity(\"100m\"))", "quantity(\"0\")"],
        ["quantity(\"100m\").sub(quantity(\"100m\")).isInteger()", "false"],
        ["quantity(\"100m\").sub(quantity(\"100m\")).asApproximateFloat() == 0.0", "true"],
        ["quantity(\"1.5Gi\").add(quantity(\"1.5Gi\"))", "quantity(\"3Gi\")"],
        ["quantity(\"1.5Gi\").add(quantity(\"1.5Gi\")).isInteger()", "false"],
        ["quantity(\"1.5Gi\").add(quantity(\"1.5Gi\")).asApproximateFloat() == 3.221225472e+09", "true"],
        ["quantity(\"1\").add(quantity(\"1e-30\"))", "quantity(\"1000000001n\")"],
        ["quantity(\"1\").add(quantity(\"1e-30\")).isInteger()", "false"],
        ["quantity(\"1\").add(quantity(\"1e-30\")).asApproximateFloat() == 1.000000001", "true"],
        ["quantity(\"1e30\").sub(quantity(\"1e-30\"))", "quantity(\"999999999999999999999999999990\")"],
        ["quantity(\"1e30\").sub(quantity(\"1e-30\")).isInteger()", "false"],
        ["quantity(\"1e30\").sub(quantity(\"1e-30\")).asApproximateFloat() == 9.999999999999999e+29", "true"],
        ["quantity(\"4Ei\").add(quantity(\"4Ei\"))", "quantity(\"8Ei\")"],
        ["quantity(\"4Ei\").add(quantity(\"4Ei\")).isInteger()", "false"],
        ["quantity(\"4Ei\").add(quantity(\"4Ei\")).asApproximateFloat() == 9.223372036854776e+18", "true"],
        ["quantity(\"8Ei\").add(quantity(\"8Ei\"))", "quantity(\"18446744073709551614\")"],
        ["quantity(\"8Ei\").add(quantity(\"8Ei\")).isInteger()", "false"],
        ["quantity(\"8Ei\").add(quantity(\"8Ei\")).asApproximateFloat() == 1.8446744073709552e+19", "true"],
        ["quantity(\"1e18\").add(quantity(\"1\"))", "quantity(\"1000000000000000001\")"],
        ["quantity(\"1e18\").add(quantity(\"1\")).isInteger()", "true"],
        ["quantity(\"1e18\").add(quantity(\"1\")).asApproximateFloat() == 1e+18", "true"],
        ["quantity(\"12E\").sub(1)", "quantity(\"11999999999999999999\")"],
        ["quantity(\"12E\").sub(1).isInteger()", "false"],
        ["quantity(\"12E\").sub(1).asApproximateFloat() == 1.2e+19", "true"],
        ["quantity(\"0.5Mi\").add(quantity(\"0.5Mi\"))", "quantity(\"1Mi\")"],
        ["quantity(\"0.5Mi\").add(quantity(\"0.5Mi\")).isInteger()", "false"],
        ["quantity(\"0.5Mi\").add(quantity(\"0.5Mi\")).asApproximateFloat() == 1.048576e+06", "true"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
    }

Comparisons are exact, whatever the scales.

    test("kubernetes quantity comparisons") {
      for (let c of [
        ["quantity(\"200M\").compareTo(quantity(\"0.2G\"))", "0"],
        ["quantity(\"50M\").compareTo(quantity(\"50Mi\"))", "-1"],
        ["quantity(\"1e2147483647\").compareTo(quantity(\"1e2147483646\"))", "1"],
        ["quantity(\"-1\").compareTo(quantity(\"-1e-9\"))", "-1"],
        ["quantity(\"1E\").compareTo(quantity(\"1e18\"))", "0"],
        ["quantity(\"0.000000001\").compareTo(quantity(\"1n\"))", "0"],
        ["quantity(\"-0\").compareTo(quantity(\"0\"))", "0"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
    }

Kubernetes' cost cases (`TestQuantityCost`).

    test("kubernetes quantity costs") {
      assert(k8sCosts("quantity(\"12Mi\")") == "1..1 1");
      assert(k8sCosts("isQuantity(\"20\")") == "1..1 1");
      assert(k8sCosts("isQuantity(\"20M\")") == "1..1 1");
      assert(k8sCosts("quantity(\"200M\") == quantity(\"200M\")") == "3..3 3");
      assert(k8sCosts("quantity(\"200M\") == quantity(\"0.2G\") && quantity(\"0.2G\") == quantity(\"200M\")") == "3..6 6");
      assert(k8sCosts("quantity(\"2M\") == quantity(\"0.002G\") && quantity(\"2000k\") == quantity(\"2M\") && quantity(\"0.002G\") == quantity(\"2000k\")") == "3..9 9");
      assert(k8sCosts("quantity(\"50M\").isLessThan(quantity(\"50Mi\"))") == "3..3 3");
      assert(k8sCosts("quantity(\"50Mi\").isGreaterThan(quantity(\"50M\"))") == "3..3 3");
      assert(k8sCosts("quantity(\"200M\").compareTo(quantity(\"0.2G\")) > 0") == "4..4 4");
      assert(k8sCosts("quantity(\"50k\").add(quantity(\"20\")) == quantity(\"50.02k\")") == "5..5 5");
      assert(k8sCosts("quantity(\"50k\").sub(quantity(\"20\")) == quantity(\"49.98k\")") == "5..5 5");
      assert(k8sCosts("quantity(\"50k\").sub(20) == quantity(\"49980\")") == "4..4 4");
      assert(k8sCosts("quantity(\"50k\").add(20).sub(quantity(\"100k\")).asInteger() > 0") == "6..6 6");
      assert(k8sCosts("quantity(\"50k\").add(20).sub(quantity(\"100k\")).sub(-50000).asInteger() > 0") == "7..7 7");
      assert(k8sCosts("quantity(\"50k\").asInteger() > 0") == "3..3 3");
      assert(k8sCosts("quantity(\"50\").isInteger()") == "2..2 2");
      assert(k8sCosts("quantity(\"50.703k\").asApproximateFloat() > 0.0") == "3..3 3");
    }
