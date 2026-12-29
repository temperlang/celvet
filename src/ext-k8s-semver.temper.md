# Kubernetes' semver library

Kubernetes' `kubernetes.Semver` (`library.SemverLib()`, version 1,
from `k8s.io/apiserver/pkg/cel/library/semverlib.go`): semantic
versions, of type `kubernetes.Semver`, read as `blang/semver` (v4)
reads them. (Translated from Kubernetes, Apache-2.0, Copyright The
Kubernetes Authors, and from `blang/semver`, MIT, Copyright 2014
Benedikt Lang; see NOTICE.)

- `semver(s)` is the version `s`, `major.minor.patch` with maybe a
  `-` and dot-separated pre-release identifiers and a `+` and build
  identifiers (`1.2.3-beta.1+build.5`), each number without leading
  zeros and up to 2^64 - 1; `isSemver(s)` is whether `s` is one.
- `semver(s, true)` and `isSemver(s, true)` first normalize `s`: drop
  a leading `v`, the leading zeros of each number, and fill in a
  missing minor or patch with 0, so `semver('v01.1', true)` is
  `semver('1.1.0')`.
- `major()`, `minor()`, and `patch()` are its numbers, as `int`s
  (wrapping past 2^63 - 1, as Kubernetes converts them).
- `v.compareTo(w)` is -1, 0, or 1 by semver's precedence, and
  `isLessThan` and `isGreaterThan` say the same; `==` is precedence
  too, so build identifiers don't count: `semver('1.0.0+a') ==
  semver('1.0.0+b')`.

A host passes one as a `CelSemver` of its text, read when it's used.

It's an [opaque value](values.temper.md#opaque-values), written
`semver("...")`.

    export class CelSemver(public text: String) extends CelOpaque {
      public get typeName(): String { semverTypeName }
      public equals(other: CelValue): Boolean { other is CelSemver && semverEquals(this, other as CelSemver orelse panic()) }
      public toString(): String { "semver(${celText(new CelString(text))})" }
    }

    let semverTypeName = "kubernetes.Semver";
    let tSemver = CelTypeSpec.opaque(semverTypeName);

## The extension

An [extension object](extensions.temper.md), which
`kubernetesSemverExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesSemverExtension(): CelExtension { new K8sSemverExtension() }

    class K8sSemverExtension extends Extension {
      public get name(): String { "kubernetes.semver" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sSemverFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sSemverCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sSemverFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sSemverCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
        if (name == "_==_") { k8sEqualsEstimate(args, semverTypeName) } else { k8sSemverEstimate(name, args) }
      }
      public types(): List<CelTypeSpec> { [tSemver] }
    }

## Functions

    let k8sSemverFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnSemver || code == fnIsSemver) {
        if (!(a is CelString) || n > 2) { return noOverload(name, args); }
        var normalize = false;
        if (n == 2) {
          let b = args[1];
          if (!(b is CelBool)) { return noOverload(name, args); }
          normalize = (b as CelBool orelse panic()).value;
        }
        let text = (a as CelString orelse panic()).value;
        let read = if (normalize) { normalizedSemver(text) } else { parseSemver(text) };
        if (code == fnIsSemver) { return celBool(read is SemverParts); }
        return if (read is SemverParts) { new CelSemver(semverText(read)) } else { new CelError((read as SemverProblem orelse panic()).message) };
      }
      if (!(a is CelSemver)) { return noOverload(name, args); }
      let v = parseSemver((a as CelSemver orelse panic()).text);
      if (!(v is SemverParts)) { return new CelError((v as SemverProblem orelse panic()).message); }
      let parts = v as SemverParts orelse panic();
      if (n == 1) {
        return when (code) {
          fnMajor -> new CelInt(uintBitsOf(parts.major));
          fnMinor -> new CelInt(uintBitsOf(parts.minor));
          fnPatch -> new CelInt(uintBitsOf(parts.patch));
          else -> noOverload(name, args);
        };
      }
      let b = args[1];
      if (n != 2 || !(b is CelSemver)) { return noOverload(name, args); }
      let w = parseSemver((b as CelSemver orelse panic()).text);
      if (!(w is SemverParts)) { return new CelError((w as SemverProblem orelse panic()).message); }
      let order = compareSemver(parts, w as SemverParts orelse panic());
      when (code) {
        fnCompareTo -> new CelInt(order.toInt64());
        fnIsLessThan -> celBool(order < 0);
        fnIsGreaterThan -> celBool(order > 0);
        else -> noOverload(name, args);
      }
    }

Whether two versions are equal, by precedence.

    let semverEquals(a: CelSemver, b: CelSemver): Boolean {
      let v = parseSemver(a.text);
      let w = parseSemver(b.text);
      if (v is SemverParts && w is SemverParts) {
        compareSemver(v as SemverParts orelse panic(), w as SemverParts orelse panic()) == 0
      } else {
        a.text == b.text
      }
    }

## Reading versions

A version's numbers, as decimal digits, and its identifiers; or why it
isn't one, in `blang/semver`'s words.

    sealed interface SemverRead {}

    class SemverParts(
      public major: String,
      public minor: String,
      public patch: String,
      public pre: List<String>,
      public build: List<String>,
    ) extends SemverRead {}

    class SemverProblem(public message: String) extends SemverRead {}

`blang/semver`'s `Parse`: split at the first two dots; build
identifiers after the patch's first `+`, then pre-release ones after
its first `-`.

    let parseSemver(s: String): SemverRead {
      if (s.isEmpty) { return new SemverProblem("Version string empty"); }
      let parts = splitN(s, ".", 3);
      if (parts.length != 3) { return new SemverProblem("No Major.Minor.Patch elements found"); }
      let major = semverNumber(parts[0], "major", "Major");
      if (major is SemverProblem) { return major; }
      let minor = semverNumber(parts[1], "minor", "Minor");
      if (minor is SemverProblem) { return minor; }
      var patch = parts[2];
      var build: List<String> = [];
      var pre: List<String> = [];
      let plus = cutAt(patch, "+");
      if (plus != null) {
        build = plus[1].split(".");
        patch = plus[0];
      }
      let dash = cutAt(patch, "-");
      if (dash != null) {
        pre = dash[1].split(".");
        patch = dash[0];
      }
      let patchRead = semverNumber(patch, "patch", "Patch");
      if (patchRead is SemverProblem) { return patchRead; }
      for (let p of pre) {
        if (p.isEmpty) { return new SemverProblem("Prerelease is empty"); }
        if (onlyDigits(p)) {
          if (p.countBetween(String.begin, p.end) > 1 && startsWithText(p, "0")) {
            return new SemverProblem("Numeric PreRelease version must not contain leading zeroes ${goQuote(p)}");
          }
          if (!fitsUint64(p)) { return rangeProblem(p); }
        } else if (!onlyIdentifierChars(p)) {
          return new SemverProblem("Invalid character(s) found in prerelease ${goQuote(p)}");
        }
      }
      for (let b of build) {
        if (b.isEmpty) { return new SemverProblem("Build meta data is empty"); }
        if (!onlyIdentifierChars(b)) { return new SemverProblem("Invalid character(s) found in build meta data ${goQuote(b)}"); }
      }
      new SemverParts(
        (major as SemverParts orelse panic()).major, (minor as SemverParts orelse panic()).major,
        (patchRead as SemverParts orelse panic()).major, pre, build,
      )
    }

A version number, read alone as a `SemverParts` with only its major
set.

    let semverNumber(text: String, which: String, capital: String): SemverRead {
      if (!onlyDigits(text)) {
        return new SemverProblem("Invalid character(s) found in ${which} number ${goQuote(text)}");
      }
      if (text.countBetween(String.begin, text.end) > 1 && startsWithText(text, "0")) {
        return new SemverProblem("${capital} number must not contain leading zeroes ${goQuote(text)}");
      }
      if (text.isEmpty) { return new SemverProblem("strconv.ParseUint: parsing \"\": invalid syntax"); }
      if (!fitsUint64(text)) { return rangeProblem(text); }
      new SemverParts(text, "", "", [], [])
    }

    let rangeProblem(text: String): SemverProblem {
      new SemverProblem("strconv.ParseUint: parsing ${goQuote(text)}: value out of range")
    }

Kubernetes' `normalizeAndParse`, after `blang/semver`'s
`ParseTolerant`, but without trimming spaces.

    let normalizedSemver(s: String): SemverRead {
      let text = if (startsWithText(s, "v")) { s.slice(s.next(String.begin), s.end) } else { s };
      let parts = splitN(text, ".", 3).map { (p: String): String =>
        if (p.countBetween(String.begin, p.end) > 1) {
          let trimmed = trimLeadingZeros(p);
          if (trimmed.isEmpty || !isDigitText(trimmed)) { "0${trimmed}" } else { trimmed }
        } else { p }
      }.toListBuilder();
      if (parts.length < 3) {
        let last = parts[parts.length - 1];
        if (cutAt(last, "+") != null || cutAt(last, "-") != null) {
          return new SemverProblem("short version cannot contain PreRelease/Build meta data");
        }
        while (parts.length < 3) { parts.add("0"); }
      }
      parseSemver(parts.join(".", fn (p: String): String { p }))
    }

    let semverText(v: SemverParts): String {
      let out = new StringBuilder();
      out.append("${v.major}.${v.minor}.${v.patch}");
      if (!v.pre.isEmpty) { out.append("-${v.pre.join(".", fn (p: String): String { p })}"); }
      if (!v.build.isEmpty) { out.append("+${v.build.join(".", fn (b: String): String { b })}"); }
      out.toString()
    }

Semver's precedence: the numbers, then a version without pre-release
identifiers first, then the identifiers in turn, numbers before
words, numbers by value, words by their bytes, and fewer first.

    let compareSemver(a: SemverParts, b: SemverParts): Int {
      for (let pair of [[a.major, b.major], [a.minor, b.minor], [a.patch, b.patch]]) {
        let c = compareDigits(pair[0], pair[1]);
        if (c != 0) { return c; }
      }
      if (a.pre.isEmpty || b.pre.isEmpty) {
        return if (a.pre.isEmpty && b.pre.isEmpty) { 0 } else if (a.pre.isEmpty) { 1 } else { -1 };
      }
      var i = 0;
      while (i < a.pre.length && i < b.pre.length) {
        let x = a.pre[i];
        let y = b.pre[i];
        let xNum = onlyDigits(x);
        let yNum = onlyDigits(y);
        let c = if (xNum && yNum) { compareDigits(x, y) } else if (xNum) { -1 } else if (yNum) { 1 } else { compareStrings(x, y) };
        if (c != 0) { return c; }
        i += 1;
      }
      if (a.pre.length == b.pre.length) { 0 } else if (i == a.pre.length) { -1 } else { 1 }
    }

Decimal digits without leading zeros, compared as numbers.

    let compareDigits(a: String, b: String): Int {
      let m = a.countBetween(String.begin, a.end);
      let n = b.countBetween(String.begin, b.end);
      if (m != n) { return if (m < n) { -1 } else { 1 }; }
      compareStrings(a, b)
    }

    let maxUint64Text = "18446744073709551615";

    let fitsUint64(digits: String): Boolean { compareDigits(digits, maxUint64Text) <= 0 }

The bits of a `uint64`, as an `Int64`, as Go's `int64(x)` has them.

    let uintBitsOf(digits: String): Int64 {
      var v = 0i64;
      digits.forEach { (c: Int): Void => v = v * 10i64 + (c - char'0').toInt64(); };
      v
    }

### Text

    let onlyDigits(s: String): Boolean {
      var ok = true;
      s.forEach { (c: Int): Void => if (c < char'0' || c > char'9') { ok = false; }; };
      ok
    }

    let isDigitText(s: String): Boolean {
      var first = -1;
      s.forEach { (c: Int): Void => if (first < 0) { first = c; }; };
      first >= char'0' && first <= char'9'
    }

Letters, digits, and `-`.

    let onlyIdentifierChars(s: String): Boolean {
      var ok = true;
      s.forEach { (c: Int): Void => if (!(isAsciiLetter(c) || c >= char'0' && c <= char'9' || c == char'-')) { ok = false; }; };
      ok
    }

    let trimLeadingZeros(s: String): String {
      let cps = codePoints(s);
      var i = 0;
      while (i < cps.length && cps[i] == char'0') { i += 1; }
      let out = new StringBuilder();
      for (var j = i; j < cps.length; j += 1) { out.appendCodePoint(cps[j]) orelse panic(); }
      out.toString()
    }

Go's `strings.SplitN(s, sep, n)`: at most `n` parts, the last the
rest.

    let splitN(s: String, sep: String, n: Int): List<String> {
      let parts = s.split(sep);
      if (parts.length <= n) { return parts; }
      let out = parts.slice(0, n - 1).toListBuilder();
      out.add(parts.slice(n - 1, parts.length).join(sep, fn (p: String): String { p }));
      out.toList()
    }

`s` before and after the first `sep`, or null.

    let cutAt(s: String, sep: String): List<String>? {
      let parts = splitN(s, sep, 2);
      if (parts.length == 2) { parts } else { null }
    }

The codes of the library's functions, which the
[planner](plan.temper.md) looks up by name.

    let fnSemver = 950;
    let fnIsSemver = 951;
    let fnIsGreaterThan = 952;
    let fnIsLessThan = 953;
    let fnCompareTo = 954;
    let fnMajor = 955;
    let fnMinor = 956;
    let fnPatch = 957;

    let addK8sSemverCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("semver", fnSemver);
      codes.set("isSemver", fnIsSemver);
      codes.set("isGreaterThan", fnIsGreaterThan);
      codes.set("isLessThan", fnIsLessThan);
      codes.set("compareTo", fnCompareTo);
      codes.set("major", fnMajor);
      codes.set("minor", fnMinor);
      codes.set("patch", fnPatch);
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids,
and the type's name, `kubernetes.Semver`, as a type value.

    let k8sSemverFunctions(): List<CelFunction> {
      [
        fun("semver", [ov("string_to_semver", [tString], tSemver), ov("string_bool_to_semver", [tString, tBool], tSemver)]),
        fun("isSemver", [ov("is_semver_string", [tString], tBool), ov("is_semver_string_bool", [tString, tBool], tBool)]),
        fun("isGreaterThan", [member("semver_is_greater_than", [tSemver, tSemver], tBool)]),
        fun("isLessThan", [member("semver_is_less_than", [tSemver, tSemver], tBool)]),
        fun("compareTo", [member("semver_compare_to", [tSemver, tSemver], tInt)]),
        fun("major", [member("semver_major", [tSemver], tInt)]),
        fun("minor", [member("semver_minor", [tSemver], tInt)]),
        fun("patch", [member("semver_patch", [tSemver], tInt)]),
      ]
    }

## Costs

Kubernetes': reading text costs a tenth of its size, rounded up, and
the rest 1.

    let k8sSemverCost(code: Int, args: List<CelValue>): Int {
      if ((code == fnSemver || code == fnIsSemver) && !args.isEmpty) { factorCost(valueSize(args[0]), traversalFactor) } else { 1 }
    }

    let k8sSemverEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.isEmpty) { return null; }
      let a = args[0];
      let text = new CostRange(factorFloat(a.minSize, traversalFactor), factorFloat(a.maxSize, traversalFactor));
      let one = fixedCost(1.0);
      when (name) {
        "semver" -> sizedEstimate(text, tSemver);
        "isSemver" -> sizedEstimate(text, tBool);
        "major", "minor", "patch" -> if (isKnownOther(a.type, [semverTypeName])) { null } else { sizedEstimate(one, tInt) };
        "compareTo" -> if (isKnownOther(a.type, [semverTypeName])) { null } else { sizedEstimate(one, tInt) };
        "isGreaterThan", "isLessThan" -> if (isKnownOther(a.type, [semverTypeName])) { null } else { sizedEstimate(one, tBool) };
        else -> null;
      }
    }

## Tests

Kubernetes' own cases (`TestSemver` in `library/semver_test.go`).

    test("kubernetes semver") {
      for (let c of [
        ["semver('1.2.3') == semver('1.2.3')", "true"],
        ["semver('v1.0')", "error(No Major.Minor.Patch elements found)"],
        ["isSemver('1.2.3-beta.1+build.1')", "true"],
        ["isSemver('')", "false"], ["isSemver('v1.0.0')", "false"], ["isSemver(' 1.0.0')", "false"],
        ["isSemver('1. 0.0')", "false"], ["isSemver('1.0.0 ')", "false"], ["isSemver('01.01.01')", "false"],
        ["isSemver('1')", "false"], ["isSemver('1.1')", "false"],
        ["isSemver('', true)", "false"], ["isSemver(' 1.0.0', true)", "false"], ["isSemver('1. 0.0', true)", "false"],
        ["isSemver('1.0.0 ', true)", "false"], ["isSemver('v1.0.0', true)", "true"], ["isSemver('01.01.01', true)", "true"],
        ["isSemver('1', true)", "true"], ["isSemver('1.1', true)", "true"],
        ["semver('v01.01', true) == semver('1.1.0')", "true"],
        ["semver('1.2.3') == semver('1.0.0')", "false"],
        ["semver('1.0.0').isLessThan(semver('1.2.3'))", "true"], ["semver('1.0.0').isLessThan(semver('1.0.0'))", "false"],
        ["semver('1.2.3').isGreaterThan(semver('1.0.0'))", "true"], ["semver('1.0.0').isGreaterThan(semver('1.0.0'))", "false"],
        ["semver('1.2.3').compareTo(semver('1.2.3'))", "0"], ["semver('1.0.0').compareTo(semver('1.2.3'))", "-1"],
        ["semver('1.2.3').compareTo(semver('1.0.0'))", "1"],
        ["semver('1.2.3').major()", "1"], ["semver('1.2.3').minor()", "2"], ["semver('1.2.3').patch()", "3"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([]));
      assert(checked("isSemver([1, 2, 3])", env) == "1:1: found no matching overload for 'isSemver' applied to '(list(int))'");
      assert(checked("semver('1.0.0').major()", env) == "int");
    }

Kubernetes' examples (`library/semverlib.go`), and semver's
precedence and `blang/semver`'s errors.

    test("kubernetes semver details") {
      for (let c of [
        ["semver('1.0.0')", "semver(\"1.0.0\")"],
        ["semver('0.1.0-alpha.1')", "semver(\"0.1.0-alpha.1\")"],
        ["semver('200K')", "error(No Major.Minor.Patch elements found)"],
        ["semver('Three')", "error(No Major.Minor.Patch elements found)"],
        ["semver('v1.0.0', true)", "semver(\"1.0.0\")"],
        ["semver('1.0', true)", "semver(\"1.0.0\")"],
        ["semver('01.01.01', true)", "semver(\"1.1.1\")"],
        ["semver('1.0-rc', true)", "error(short version cannot contain PreRelease/Build meta data)"],
        ["semver('1.0.00-x', true)", "semver(\"1.0.0-x\")"],
        ["semver('a.1.1')", "error(Invalid character(s) found in major number \"a\")"],
        ["semver('01.1.1')", "error(Major number must not contain leading zeroes \"01\")"],
        ["semver('1.01.1')", "error(Minor number must not contain leading zeroes \"01\")"],
        ["semver('1.1.01')", "error(Patch number must not contain leading zeroes \"01\")"],
        ["semver('1..1')", "error(strconv.ParseUint: parsing \"\": invalid syntax)"],
        ["semver('1.0.0-01')", "error(Numeric PreRelease version must not contain leading zeroes \"01\")"],
        ["semver('1.0.0-')", "error(Prerelease is empty)"],
        ["semver('1.0.0-a_b')", "error(Invalid character(s) found in prerelease \"a_b\")"],
        ["semver('1.0.0-a\\x01\\u00a0')", "error(Invalid character(s) found in prerelease \"a\\x01\\u00a0\")"],
        ["semver('1.0.0+')", "error(Build meta data is empty)"],
        ["semver('1.0.0+a.b_c')", "error(Invalid character(s) found in build meta data \"b_c\")"],
        ["semver('18446744073709551616.0.0')", "error(strconv.ParseUint: parsing \"18446744073709551616\": value out of range)"],
        ["semver('18446744073709551615.0.0').major()", "-1"],
        ["semver('1.0.0+a') == semver('1.0.0+b')", "true"],
        ["semver('1.0.0-a+b')", "semver(\"1.0.0-a+b\")"],
        ["semver('1.0.0-alpha').isLessThan(semver('1.0.0'))", "true"],
        ["semver('1.0.0-alpha').isLessThan(semver('1.0.0-alpha.1'))", "true"],
        ["semver('1.0.0-alpha.1').isLessThan(semver('1.0.0-alpha.beta'))", "true"],
        ["semver('1.0.0-beta.2').isLessThan(semver('1.0.0-beta.11'))", "true"],
        ["semver('1.0.0-rc.1').isLessThan(semver('1.0.0'))", "true"],
        ["semver('10.0.0').compareTo(semver('9.0.0'))", "1"],
        ["type(semver('1.0.0')) == kubernetes.Semver", "true"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
    }

Kubernetes' cost cases (`TestSemverCost`).

    test("kubernetes semver costs") {
      assert(k8sCosts("semver('1.0.0')") == "1..1 1");
      assert(k8sCosts("semver('1234.56789012345.67890123456789')") == "4..4 4");
      assert(k8sCosts("isSemver('1.0.0')") == "1..1 1");
      assert(k8sCosts("isSemver('1234.56789012345.67890123456789')") == "4..4 4");
      for (let part of ["major", "minor", "patch"]) {
        assert(k8sCosts("semver('1.2.3').${part}()") == "2..2 2");
      }
      assert(k8sCosts("semver('1.0.0').isLessThan(semver('1.1.0'))") == "3..3 3");
      assert(k8sCosts("semver('1.1.0').isGreaterThan(semver('1.0.0'))") == "3..3 3");
      assert(k8sCosts("semver('1.0.0').compareTo(semver('1.2.3'))") == "3..3 3");
    }
