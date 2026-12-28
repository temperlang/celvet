# Kubernetes' regex library

Kubernetes' `kubernetes.regex` (`library.Regex()`, from
`k8s.io/apiserver/pkg/cel/library/regex.go`): text that RE2 patterns
find, read as [`matches`](functions.temper.md#regular-expressions)
reads them. (Translated from Kubernetes, Apache-2.0, Copyright The
Kubernetes Authors; see NOTICE.)

- `s.find(re)` is the first match of `re` in `s`, or `''` for none.
- `s.findAll(re)` is every match, and `s.findAll(re, n)` the first
  `n` (all for a negative `n`, none for 0).

Matches are found as the [regex extension](ext-regex.temper.md) finds
them, by Go's rules for empty ones. A literal pattern compiles once,
with the program; one that isn't valid RE2 is an evaluation error, as
for `matches`, where Kubernetes makes a literal one a compile error.

## The extension

An [extension object](extensions.temper.md), which
`kubernetesRegexExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesRegexExtension(): CelExtension { new K8sRegexExtension() }

    class K8sRegexExtension extends Extension {
      public get name(): String { "kubernetes.regex" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sRegexFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sRegexCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sRegexFunction(code, name, args, pattern) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sRegexCost(args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { k8sRegexEstimate(name, args) }
      public patternArgument(code: Int, member: Boolean, count: Int): Int { if (member && count >= 2) { 1 } else { -1 } }
    }

## Functions

    let k8sRegexFunction(code: Int, name: String, args: List<CelValue>, compiled: Pattern?): CelValue {
      let n = args.length;
      if (n < 2 || n > 3 || !(args[0] is CelString) || !(args[1] is CelString)) { return noOverload(name, args); }
      var limit = -1i64;
      if (n == 3) {
        let c = args[2];
        if (code != fnFindAll || !(c is CelInt)) { return noOverload(name, args); }
        limit = (c as CelInt orelse panic()).value;
      }
      let text = (args[0] as CelString orelse panic()).value;
      let pattern = compiled ?? compilePattern((args[1] as CelString orelse panic()).value);
      let regex = pattern.regex;
      if (regex == null) { return new CelError(pattern.error); }
      if (code == fnFind) {
        let match = regex.find(text);
        return new CelString(if (match == null) { "" } else { match.full.value });
      }
      new CelList(allMatches(regex, text, limit).map { (m: Match): CelValue => new CelString(m.full.value) })
    }

The codes of the library's functions, which the
[planner](plan.temper.md) looks up by name, and whose pattern, the
first argument after the receiver, it compiles once when it's a
literal.

    let fnFind = 910;
    let fnFindAll = 911;

    let addK8sRegexCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("find", fnFind);
      codes.set("findAll", fnFindAll);
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids.

    let k8sRegexFunctions(): List<CelFunction> {
      [
        fun("find", [member("string_find_string", [tString, tString], tString)]),
        fun("findAll", [
          member("string_find_all_string", [tString, tString], CelTypeSpec.listOf(tString)),
          member("string_find_all_string_int", [tString, tString, tInt], CelTypeSpec.listOf(tString)),
        ]),
      ]
    }

## Costs

Kubernetes', as `matches` costs: a tenth of the string's size plus 1,
times a quarter of the pattern's, each rounded up. The result is up to
the string's size, and so are `findAll`'s items.

    let k8sRegexCost(args: List<CelValue>): Int {
      if (args.length < 2) { return 1; }
      timesInt(factorCost(valueSize(args[0]) + 1, traversalFactor), factorCost(valueSize(args[1]), regexFactor))
    }

    let k8sRegexEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length < 2 || !isOneOf(name, ["find", "findAll"])) { return null; }
      let a = args[0];
      let b = args[1];
      let min = timesCost(factorFloat(plusCost(a.minSize, 1.0), traversalFactor), factorFloat(b.minSize, regexFactor));
      let max = timesCost(factorFloat(plusCost(a.maxSize, 1.0), traversalFactor), factorFloat(b.maxSize, regexFactor));
      if (name == "find") {
        new Estimate(min, max, 0.0, a.maxSize, tString)
      } else {
        new Estimate(min, max, 0.0, a.maxSize, CelTypeSpec.listOf(tString), a.maxSize)
      }
    }

## Tests

Kubernetes' own cases, from `TestValidationExpressions`' "stdlib regex
functions", with its `self.str` as a literal, and empty matches as
Go's `regexp` finds them.

    test("kubernetes regex functions") {
      let str = "'this is a 123 string 456'";
      for (let check of [
        "${str}.find('[0-9]+') == '123'", "${str}.find('[0-9]+') != '456'", "${str}.find('xyz') == ''",
        "${str}.findAll('[0-9]+') == ['123', '456']", "${str}.findAll('[0-9]+', 0) == []",
        "${str}.findAll('[0-9]+', 1) == ['123']", "${str}.findAll('[0-9]+', 2) == ['123', '456']",
        "${str}.findAll('[0-9]+', 3) == ['123', '456']", "${str}.findAll('[0-9]+', -1) == ['123', '456']",
        "${str}.findAll('xyz') == []", "${str}.findAll('xyz', 1) == []",
      ]) {
        assert(k8sRun(check) == "true") { check };
      }
      assert(k8sRun("'abc 123'.find('[0-9]*')") == "\"\"");
      assert(k8sRun("'123 abc 456'.findAll('[0-9]*')") == "[\"123\", \"\", \"\", \"\", \"\", \"456\"]");
      assert(k8sRun("'abc'.find(x)") == "error(undeclared reference to 'x' (in container ''))");
      assert(startsWithText(k8sRun("'abc'.find(')')"), "error(invalid regular expression"));
      assert(startsWithText(k8sRun("'abc'.findAll(')', 1)"), "error(invalid regular expression"));
      let pattern = "')'";
      assert(startsWithText(k8sRun("'abc'.find(${pattern} + '')"), "error(invalid regular expression"));
      assert(run("'abc'.find('a')") == "error(unbound function 'find')");
    }

    test("kubernetes regex costs") {
      assert(k8sCosts("'abc 123'.find('[0-9]+')") == "2..2 2");
      assert(k8sCosts("'this is a 123 string 456'.findAll('[0-9]+', 1)") == "6..6 6");
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([]));
      assert(checked("'a'.findAll('a', 1)", env) == "list(string)");
      assert(checked("'a'.find('a')", env) == "string");
    }
