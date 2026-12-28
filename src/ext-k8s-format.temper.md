# Kubernetes' format library

Kubernetes' `kubernetes.format` (`library.Format()`, from
`k8s.io/apiserver/pkg/cel/library/format.go`): named string formats,
of type `kubernetes.NamedFormat`, that check text and say what's
wrong with it, in Kubernetes' words. (Translated from Kubernetes,
Apache-2.0, Copyright The Kubernetes Authors, with its
`k8s.io/apimachinery` validators and `k8s.io/kube-openapi`'s
`strfmt`, and govalidator's base64 pattern, MIT, Copyright 2014 Alex
Saskevich; see NOTICE.)

- `format.named(name)` is the format `name`, as an optional, or
  `optional.none()` for a name that isn't one; `format.dns1123Label()`
  and the rest are each format by itself.
- `f.validate(s)` is `optional.none()` when `s` fits, or else the list
  of what's wrong: `format.dns1123Label().validate('a b')` is
  `optional.of(["a lowercase RFC 1123 label must consist of ..."])`.

The formats: `dns1123Label`, `dns1123Subdomain`, and `dns1035Label`
(DNS names, at most 63, 253, and 63 bytes), with `Prefix` forms that
take a trailing `-` (a name prefix, as `generateName` has it);
`qualifiedName` (a label key, `example.com/MyName`) and `labelValue`;
`uri`, as [`isURL`](ext-k8s-urls.temper.md) reads it; `uuid`, with or
without hyphens, in either case; `byte`, base64 with padding; `date`,
`2006-01-02` with real days of the month; and `datetime`, a date, `T`,
and a time, as kube-openapi checks it. Formats are equal by name. A
host passes one as a `CelFormat` of its name.

It's an [opaque value](values.temper.md#opaque-values), written
`format.uri()` and so on.

    export class CelFormat(public name: String) extends CelOpaque {
      public get typeName(): String { formatTypeName }
      public equals(other: CelValue): Boolean { other is CelFormat && name == (other as CelFormat orelse panic()).name }
      public toString(): String { "format.${name}()" }
    }

    let formatTypeName = "kubernetes.NamedFormat";
    let tFormat = CelTypeSpec.opaque(formatTypeName);

Each format's name, and the size Kubernetes takes its pattern to have,
for costs.

    let formatNames = [
      "dns1123Label", "dns1123Subdomain", "dns1035Label", "qualifiedName", "dns1123LabelPrefix",
      "dns1123SubdomainPrefix", "dns1035LabelPrefix", "labelValue", "uri", "uuid", "byte", "date", "datetime",
    ];

    let formatPatternSize(name: String): Int {
      when (name) {
        "dns1123Label", "dns1035Label", "dns1123LabelPrefix", "dns1035LabelPrefix" -> 30;
        "dns1123Subdomain", "qualifiedName", "dns1123SubdomainPrefix" -> 60;
        "labelValue" -> 40;
        "uri" -> 1103;
        "uuid" -> 70;
        "byte" -> 84;
        else -> 71;
      }
    }

## The extension

An [extension object](extensions.temper.md), which
`kubernetesFormatExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesFormatExtension(): CelExtension { new K8sFormatExtension() }

    class K8sFormatExtension extends Extension {
      public get name(): String { "kubernetes.format" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sFormatFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sFormatCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sFormatFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sFormatCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
        if (name == "_==_") { k8sEqualsEstimate(args, formatTypeName) } else { k8sFormatEstimate(name, args) }
      }
      public types(): List<CelTypeSpec> { [tFormat] }
    }

## Functions

    let k8sFormatFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (code == fnFormatConstant) {
        let format = name.split(".").getOr(1, "");
        return if (args.isEmpty && isOneOf(format, formatNames)) { new CelFormat(format) } else { noOverload(name, args) };
      }
      if (code == fnFormatNamed && args.length == 1) {
        let a = args[0];
        if (a is CelString) {
          return if (isOneOf(a.value, formatNames)) { new CelOptional(new CelFormat(a.value)) } else { celOptionalNone };
        }
      }
      if (code == fnValidate && args.length == 2) {
        let f = args[0];
        let s = args[1];
        if (f is CelFormat && s is CelString) {
          let problems = formatProblems(f.name, s.value);
          return if (problems.isEmpty) { celOptionalNone } else { new CelOptional(celStringList(problems)) };
        }
      }
      noOverload(name, args)
    }

What's wrong with `s` in format `name`, if anything.

    let formatProblems(name: String, s: String): List<String> {
      when (name) {
        "dns1123Label" -> dns1123LabelProblems(s);
        "dns1123LabelPrefix" -> dns1123LabelProblems(maskTrailingDash(s));
        "dns1123Subdomain" -> dns1123SubdomainProblems(s, charactersLong);
        "dns1123SubdomainPrefix" -> dns1123SubdomainProblems(maskTrailingDash(s), charactersLong);
        "dns1035Label" -> dns1035LabelProblems(s);
        "dns1035LabelPrefix" -> dns1035LabelProblems(maskTrailingDash(s));
        "qualifiedName" -> labelKeyProblems(s);
        "labelValue" -> labelValueProblems(s);
        "uri" -> do {
          let problem = new UrlProblem();
          if (parseUrl(bytesOf(s), true, problem) == null) { ["parse ${quote(s)}: ${problem.why}"] } else { [] }
        }
        "uuid" -> if (isUuid(s)) { [] } else { ["does not match the UUID format"] };
        "byte" -> if (isBase64(s)) { [] } else { ["invalid base64"] };
        "date" -> if (isFullDate(s)) { [] } else { ["invalid date"] };
        else -> if (isDateTime(s)) { [] } else { ["invalid datetime"] };
      }
    }

A name prefix ends in `-`, which a name can't: its last two bytes
become an `a`, as apimachinery's `maskTrailingDash` has it.

    let maskTrailingDash(s: String): String {
      let bytes = bytesOf(s);
      if (bytes.length > 1 && bytes[bytes.length - 1] == char'-') {
        let out = bytes.slice(0, bytes.length - 2).toListBuilder();
        out.add(char'a');
        textOf(out.toList())
      } else {
        s
      }
    }

### Kubernetes' names

apimachinery's validators (`k8s.io/apimachinery/pkg/util/validation`
and `pkg/api/validate/content`), with their patterns written out by
hand. Lengths are in bytes, though the older validators say
characters.

    let dns1123LabelFmt = "[a-z0-9]([-a-z0-9]*[a-z0-9])?";
    let dns1123SubdomainFmt = "[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*";
    let dns1035LabelFmt = "[a-z]([-a-z0-9]*[a-z0-9])?";
    let labelKeyFmt = "([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9]";
    let labelValueFmt = "(([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9])?";

    let charactersLong = "characters";
    let bytesLong = "bytes";

    let maxLenError(n: Int, unit: String): String { "must be no more than ${n.toString()} ${unit}" }

    let regexError(message: String, pattern: String, examples: List<String>): String {
      let out = new StringBuilder();
      out.append(message);
      out.append(" (e.g. ");
      for (var i = 0; i < examples.length; i += 1) {
        if (i > 0) { out.append(" or "); }
        out.append("'${examples[i]}', ");
      }
      out.append("regex used for validation is '${pattern}')");
      out.toString()
    }

    let dns1123LabelProblems(s: String): List<String> {
      let out = new ListBuilder<String>();
      if (utf8Size(s) > 63) { out.add(maxLenError(63, charactersLong)); }
      if (!isDnsLabel(s, false)) {
        out.add(if (isDnsSubdomain(s)) { "must not contain dots" } else {
          regexError(
            "a lowercase RFC 1123 label must consist of lower case alphanumeric characters or '-', and must start and end with an alphanumeric character",
            dns1123LabelFmt, ["my-name", "123-abc"],
          )
        });
      }
      out.toList()
    }

    let dns1123SubdomainProblems(s: String, unit: String): List<String> {
      let out = new ListBuilder<String>();
      if (utf8Size(s) > 253) { out.add(maxLenError(253, unit)); }
      if (!isDnsSubdomain(s)) {
        out.add(regexError(
          "a lowercase RFC 1123 subdomain must consist of lower case alphanumeric characters, '-' or '.', and must start and end with an alphanumeric character",
          dns1123SubdomainFmt, ["example.com"],
        ));
      }
      out.toList()
    }

    let dns1035LabelProblems(s: String): List<String> {
      let out = new ListBuilder<String>();
      if (utf8Size(s) > 63) { out.add(maxLenError(63, charactersLong)); }
      if (!isDnsLabel(s, true)) {
        out.add(regexError(
          "a DNS-1035 label must consist of lower case alphanumeric characters or '-', start with an alphabetic character, and end with an alphanumeric character",
          dns1035LabelFmt, ["my-name", "abc-123"],
        ));
      }
      out.toList()
    }

A label key: a name, maybe after a DNS subdomain and `/`.

    let labelKeyMessage = "must consist of alphanumeric characters, '-', '_' or '.', and must start and end with an alphanumeric character";

    let labelKeyProblems(s: String): List<String> {
      let out = new ListBuilder<String>();
      let parts = s.split("/");
      if (parts.length > 2) {
        out.add(
          "a valid label key ${regexError(labelKeyMessage, labelKeyFmt, ["MyName", "my.name", "123-abc"])} with an optional DNS subdomain prefix and '/' (e.g. 'example.com/MyName')",
        );
        return out.toList();
      }
      let name = parts[parts.length - 1];
      if (parts.length == 2) {
        let prefix = parts[0];
        if (prefix.isEmpty) {
          out.add("prefix part must be non-empty");
        } else {
          for (let problem of dns1123SubdomainProblems(prefix, bytesLong)) { out.add("prefix part ${problem}"); }
        }
      }
      if (name.isEmpty) {
        out.add("name part must be non-empty");
      } else if (utf8Size(name) > 63) {
        out.add("name part ${maxLenError(63, bytesLong)}");
      }
      if (!isLabelName(name)) {
        out.add("name part ${regexError(labelKeyMessage, labelKeyFmt, ["MyName", "my.name", "123-abc"])}");
      }
      out.toList()
    }

    let labelValueProblems(s: String): List<String> {
      let out = new ListBuilder<String>();
      if (utf8Size(s) > 63) { out.add(maxLenError(63, bytesLong)); }
      if (!s.isEmpty && !isLabelName(s)) {
        out.add(regexError(
          "a valid label must be an empty string or consist of alphanumeric characters, '-', '_' or '.', and must start and end with an alphanumeric character",
          labelValueFmt, ["MyValue", "my_value", "12345"],
        ));
      }
      out.toList()
    }

Whether `s` is a DNS label: lower-case letters, digits, and `-`, but
not first or last; with `letterFirst`, as RFC 1035 has it, starting
with a letter.

    let isDnsLabel(s: String, letterFirst: Boolean): Boolean {
      let cps = codePoints(s);
      if (cps.isEmpty) { return false; }
      let first = cps[0];
      if (letterFirst && !(first >= char'a' && first <= char'z')) { return false; }
      for (var i = 0; i < cps.length; i += 1) {
        let c = cps[i];
        let alnum = c >= char'a' && c <= char'z' || c >= char'0' && c <= char'9';
        if (!alnum && (c != char'-' || i == 0 || i == cps.length - 1)) { return false; }
      }
      true
    }

    let isDnsSubdomain(s: String): Boolean {
      for (let part of s.split(".")) {
        if (!isDnsLabel(part, false)) { return false; }
      }
      true
    }

Letters, digits, `-`, `_`, and `.`, starting and ending with a letter
or digit.

    let isLabelName(s: String): Boolean {
      let cps = codePoints(s);
      if (cps.isEmpty) { return false; }
      for (var i = 0; i < cps.length; i += 1) {
        let c = cps[i];
        let alnum = isAsciiLetter(c) || c >= char'0' && c <= char'9';
        if (!alnum && (i == 0 || i == cps.length - 1 || !(c == char'-' || c == char'_' || c == char'.'))) { return false; }
      }
      true
    }

### kube-openapi's formats

`strfmt`'s UUID pattern: 32 hex digits, either case, with or without
a `-` after the 8th, 12th, 16th, and 20th.

    let isUuid(s: String): Boolean {
      let cps = codePoints(s);
      var i = 0;
      var digits = 0;
      while (i < cps.length) {
        let c = cps[i];
        if (c == char'-' && (digits == 8 || digits == 12 || digits == 16 || digits == 20) && cps[i - 1] != char'-') {
          i += 1;
          continue;
        }
        if (!isHexDigit(c) || digits == 32) { return false; }
        digits += 1;
        i += 1;
      }
      digits == 32
    }

govalidator's base64 pattern: groups of four of `A-Za-z0-9+/`, the
last of which may end in `=` or `==`; never empty.

    let isBase64(s: String): Boolean {
      let cps = codePoints(s);
      let n = cps.length;
      if (n == 0 || n % 4 != 0) { return false; }
      for (var i = 0; i < n; i += 1) {
        let c = cps[i];
        let ok = isAsciiLetter(c) || c >= char'0' && c <= char'9' || c == char'+' || c == char'/' ||
          c == char'=' && (i == n - 1 || i == n - 2 && cps[n - 1] == char'=');
        if (!ok) { return false; }
      }
      true
    }

Go's `time.Parse("2006-01-02", s)`: four digits, two, and two, with
the day in its month.

    let isFullDate(s: String): Boolean {
      let c = codePoints(s);
      if (c.length != 10 || c[4] != char'-' || c[7] != char'-') { return false; }
      for (let i of [0, 1, 2, 3, 5, 6, 8, 9]) {
        if (c[i] < char'0' || c[i] > char'9') { return false; }
      }
      let year = digitsAt(c, 0, 4);
      let month = digitsAt(c, 5, 2);
      let day = digitsAt(c, 8, 2);
      month >= 1 && month <= 12 && day >= 1 && day <= daysInMonth(year, month)
    }

    let digitsAt(c: List<Int>, start: Int, n: Int): Int {
      var v = 0;
      for (var i = start; i < start + n; i += 1) { v = v * 10 + c[i] - char'0'; }
      v
    }

    let daysInMonth(year: Int, month: Int): Int {
      if (month == 2) {
        return if (year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)) { 29 } else { 28 };
      }
      if (month == 4 || month == 6 || month == 9 || month == 11) { 30 } else { 31 }
    }

`strfmt`'s `IsDateTime`: in lower case, split at every `t`, the first
part a date and the second a time, `HH:MM:SS`, maybe any character
and digits, then `z` or an offset, `+HH:MM` or `-HH:MM`; hours to 23
and minutes and seconds to 59, compared as text. Parts after a second
`t` aren't read, as in kube-openapi.

    let isDateTime(s: String): Boolean {
      if (utf8Size(s) < 4) { return false; }
      let parts = asciiLower(s).split("t");
      if (parts.length < 2 || !isFullDate(parts[0])) { return false; }
      let c = codePoints(parts[1]);
      let n = c.length;
      if (n < 9) { return false; }
      for (let i of [0, 1, 3, 4, 6, 7]) {
        if (c[i] < char'0' || c[i] > char'9') { return false; }
      }
      if (c[2] != char':' || c[5] != char':') { return false; }
      var tail = n;
      if (c[n - 1] == char'z') {
        tail = n - 1;
      } else {
        if (n < 14 || !(c[n - 6] == char'+' || c[n - 6] == char'-') || c[n - 3] != char':') { return false; }
        for (let i of [n - 5, n - 4, n - 2, n - 1]) {
          if (c[i] < char'0' || c[i] > char'9') { return false; }
        }
        tail = n - 6;
      }
      if (tail != 8) {
        if (tail < 10 || c[8] == char'\n') { return false; }
        for (var i = 9; i < tail; i += 1) {
          if (c[i] < char'0' || c[i] > char'9') { return false; }
        }
      }
      digitsAt(c, 0, 2) <= 23 && digitsAt(c, 3, 2) <= 59 && digitsAt(c, 6, 2) <= 59
    }

The codes of the library's functions, which the
[planner](plan.temper.md) looks up by name; every
`format.dns1123Label()` and the like is fnFormatConstant.

    let fnFormatNamed = 930;
    let fnValidate = 931;
    let fnFormatConstant = 932;

    let addK8sFormatCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("format.named", fnFormatNamed);
      codes.set("validate", fnValidate);
      for (let name of formatNames) { codes.set("format.${name}", fnFormatConstant); }
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids,
and the type's name, `kubernetes.NamedFormat`, as a type value.

    let k8sFormatFunctions(): List<CelFunction> {
      let out = new ListBuilder<CelFunction>();
      out.add(fun("format.named", [ov("format-named", [tString], CelTypeSpec.optionalOf(tFormat))]));
      out.add(fun("validate", [member("format-validate", [tFormat, tString], CelTypeSpec.optionalOf(CelTypeSpec.listOf(tString)))]));
      for (let name of formatNames) { out.add(fun("format.${name}", [ov("format.${name}", [], tFormat)])); }
      out.toList()
    }

## Costs

Kubernetes': `validate` costs a tenth of the text's size plus 1,
rounded up, times a quarter of the format's pattern size, rounded up,
as `matches` costs; its estimate, not knowing the format, is a tenth
of the text's size, rounded up, times 32 (a quarter of 128). The rest
cost 1, and so does comparing two formats, though Kubernetes'
estimate is up to a tenth of 64, the longest name it allows, rounded
up (see [Kubernetes' libraries](ext-k8s.temper.md#calls)).

    let k8sFormatCost(code: Int, args: List<CelValue>): Int {
      if (code != fnValidate || args.length != 2) { return 1; }
      let f = args[0];
      let pattern = if (f is CelFormat) { formatPatternSize(f.name) } else { 0 };
      timesInt(factorCost(valueSize(args[1]) + 1, traversalFactor), factorCost(pattern, regexFactor))
    }

    let k8sFormatEstimate(name: String, args: List<Estimate>): Estimate? {
      if (name == "validate" && args.length == 2) {
        let s = args[1];
        return new Estimate(
          ceilFloat(factorFloat(s.minSize, traversalFactor) * 32.0), ceilFloat(factorFloat(s.maxSize, traversalFactor) * 32.0),
          0.0, unboundedFloat, CelTypeSpec.optionalOf(CelTypeSpec.listOf(tString)),
        );
      }
      if (name == "format.named") { return sizedEstimate(fixedCost(1.0), CelTypeSpec.optionalOf(tFormat)); }
      if (args.isEmpty && startsWithText(name, "format.")) { return sizedEstimate(fixedCost(1.0), tFormat); }
      null
    }

## Tests

Kubernetes' own cases (`TestFormat` in `library/format_test.go`),
every pair of formats among them.

    test("kubernetes formats") {
      let none = "optional.none()";
      for (let c of [
        ["format.dns1123Label().validate('my-label-name')", none],
        ["format.dns1123Subdomain().validate('apiextensions.k8s.io')", none],
        ["format.qualifiedName().validate('apiextensions.k8s.io/v1beta1')", none],
        ["format.dns1123LabelPrefix().validate('my-label-prefix-')", none],
        ["format.dns1123SubdomainPrefix().validate('mysubdomain.prefix.-')", none],
        ["format.dns1035LabelPrefix().validate('my-label-prefix-')", none],
        ["format.uri().validate('http://example.com')", none],
        ["format.uuid().validate('123e4567-e89b-12d3-a456-426614174000')", none],
        ["format.byte().validate('aGVsbG8=')", none],
        ["format.date().validate('2021-01-01')", none],
        ["format.datetime().validate('2021-01-01T00:00:00Z')", none],
        ["format.dns1123Label().validate('contains a space')", "optional.of([\"a lowercase RFC 1123 label must consist of lower case alphanumeric characters or '-', and must start and end with an alphanumeric character (e.g. 'my-name',  or '123-abc', regex used for validation is '[a-z0-9]([-a-z0-9]*[a-z0-9])?')\"])"],
        ["format.dns1123Subdomain().validate('contains a space')", "optional.of([\"a lowercase RFC 1123 subdomain must consist of lower case alphanumeric characters, '-' or '.', and must start and end with an alphanumeric character (e.g. 'example.com', regex used for validation is '[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*')\"])"],
        ["format.dns1035Label().validate('contains a space')", "optional.of([\"a DNS-1035 label must consist of lower case alphanumeric characters or '-', start with an alphabetic character, and end with an alphanumeric character (e.g. 'my-name',  or 'abc-123', regex used for validation is '[a-z]([-a-z0-9]*[a-z0-9])?')\"])"],
        ["format.qualifiedName().validate('contains a space')", "optional.of([\"name part must consist of alphanumeric characters, '-', '_' or '.', and must start and end with an alphanumeric character (e.g. 'MyName',  or 'my.name',  or '123-abc', regex used for validation is '([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9]')\"])"],
        ["format.dns1123LabelPrefix().validate('contains a space-')", "optional.of([\"a lowercase RFC 1123 label must consist of lower case alphanumeric characters or '-', and must start and end with an alphanumeric character (e.g. 'my-name',  or '123-abc', regex used for validation is '[a-z0-9]([-a-z0-9]*[a-z0-9])?')\"])"],
        ["format.dns1123Label().validate('my-label-name')", none],
        ["format.dns1123Subdomain().validate('example.com')", none],
        ["format.dns1035Label().validate('my-label-name')", none],
        ["format.qualifiedName().validate('my.name')", none],
        ["format.byte().validate('aGVsbG8')", "optional.of([\"invalid base64\"])"],
        ["format.date().validate('2020-01-01')", none],
        ["format.date().validate('2020-01-32')", "optional.of([\"invalid date\"])"],
        ["format.datetime().validate('2020-01-01T00:00:00Z')", none],
        ["format.datetime().validate('2020-01-32T00:00:00Z')", "optional.of([\"invalid datetime\"])"],
        ["format.named('unknown').hasValue()", "false"],
        ["format.labelValue().validate('my-cool-label-Value')", none],
        ["format.labelValue().validate('my-cool-label-Value!!\\n\\n!!!')", "optional.of([\"a valid label must be an empty string or consist of alphanumeric characters, '-', '_' or '.', and must start and end with an alphanumeric character (e.g. 'MyValue',  or 'my_value',  or '12345', regex used for validation is '(([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9])?')\"])"],
      ]) {
        assert(k8sRun(c[0]) == c[1]) { c[0] };
      }
      for (let a of formatNames) {
        assert(k8sRun("format.named('${a}').hasValue() && format.named('${a}').value() == format.${a}()") == "true") { a };
        for (let b of formatNames) {
          if (a != b) { assert(k8sRun("format.${a}() == format.${b}()") == "false") { "${a} ${b}" }; }
        }
      }
    }

Edges of each format, as apimachinery and kube-openapi check them.

    test("kubernetes format edges") {
      let problems(format: String, s: String): String { formatProblems(format, s).join(" | ", fn (p: String): String { p }) };
      let sixtyFour = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
      assert(problems("dns1123Label", "a.b") == "must not contain dots");
      assert(problems("dns1123Label", sixtyFour) == "must be no more than 63 characters");
      assert(problems("dns1123Label", "-a") != "");
      assert(problems("dns1123Label", "") != "");
      assert(problems("dns1035Label", "1a") != "" && problems("dns1123Label", "1a") == "");
      assert(problems("dns1123Subdomain", "a..b") != "" && problems("dns1123Subdomain", "a.b-c.d") == "");
      assert(problems("dns1123LabelPrefix", "-") != "" && problems("dns1123LabelPrefix", "ab-") == "");
      assert(problems("qualifiedName", "/a") == "prefix part must be non-empty");
      assert(problems("qualifiedName", "Example.com/a") == "prefix part a lowercase RFC 1123 subdomain must consist of lower case alphanumeric characters, '-' or '.', and must start and end with an alphanumeric character (e.g. 'example.com', regex used for validation is '[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*')");
      assert(problems("qualifiedName", "a/") == "name part must be non-empty | name part must consist of alphanumeric characters, '-', '_' or '.', and must start and end with an alphanumeric character (e.g. 'MyName',  or 'my.name',  or '123-abc', regex used for validation is '([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9]')");
      assert(startsWithText(problems("qualifiedName", "a/b/c"), "a valid label key must consist of"));
      assert(problems("qualifiedName", "k8s.io/My_Name.1") == "");
      assert(problems("labelValue", "") == "" && problems("labelValue", sixtyFour) == "must be no more than 63 bytes");
      assert(problems("uri", "/x") == "" && problems("uri", "x") == "parse \"x\": invalid URI for request");
      assert(problems("uuid", "123E4567E89B12D3A456426614174000") == "" && problems("uuid", "123e4567-e89b-12d3-a456-42661417400") != "");
      assert(problems("uuid", "123e4567--e89b-12d3-a456-426614174000") != "" && problems("uuid", "-123e4567e89b12d3a456426614174000") != "");
      assert(problems("byte", "") != "" && problems("byte", "aGk=") == "" && problems("byte", "aG==") == "" && problems("byte", "a===") != "");
      assert(problems("date", "2020-02-29") == "" && problems("date", "2021-02-29") != "" && problems("date", "2000-02-29") == "");
      assert(problems("date", "1900-02-29") != "" && problems("date", "2020-1-01") != "" && problems("date", "2020-00-10") != "");
      assert(problems("datetime", "2020-01-01t23:59:59.123+05:30") == "" && problems("datetime", "2020-01-01T24:00:00Z") != "");
      assert(problems("datetime", "2020-01-01T00:00:00") != "" && problems("datetime", "2020-01-01T00:00:00x1Z") == "");
      assert(problems("datetime", "2020-01-01T00:00:00ZT garbage") == "" && problems("datetime", "2020-01-01T00:00:00.Z") != "");
      assert(k8sRun("type(format.uri()) == kubernetes.NamedFormat") == "true");
      assert(k8sRun("format.byte()") == "format.byte()");
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([]));
      assert(checked("format.uri().validate('x')", env) == "optional_type(list(string))");
      assert(checked("format.named('uri')", env) == "optional_type(kubernetes.NamedFormat)");
    }

Kubernetes' cost cases (`TestNameFormatCost`).

    test("kubernetes format costs") {
      assert(k8sCosts("format.named('dns1123subdomain')") == "1..1 1");
      assert(k8sCosts("format.named('dns1123Subdomain').value().validate('my-name')") == "34..34 17");
      assert(k8sCosts("format.named('dns1123Label').value().validate('my-name')") == "34..34 10");
      assert(k8sCosts("format.named('dns1123Label').value() == format.named('dns1123Label').value()") == "5..11 5");
    }
