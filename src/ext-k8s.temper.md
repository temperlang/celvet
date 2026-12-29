# Kubernetes' libraries

Kubernetes adds libraries of its own to cel-go's for validation rules
and admission policies, in `k8s.io/apiserver/pkg/cel/library` (read at
commit 99bf58449c7bc01d5de02b645c60b9f9ab7c2a98). Celvet has seven, each an
[extension object](extensions.temper.md) of its own
(`kubernetesListsExtension()` and the rest): [lists](ext-k8s-lists.temper.md) (`sum`,
`min`, `isSorted`, ...), [regex](ext-k8s-regex.temper.md) (`find`,
`findAll`), [urls](ext-k8s-urls.temper.md) (`url`),
[format](ext-k8s-format.temper.md) (`format.dns1123Label()` and the
rest), [semver](ext-k8s-semver.temper.md) (`semver`),
[quantity](ext-k8s-quantity.temper.md) (`quantity`), and
[authz](ext-k8s-authz.temper.md) (`authorizer.path()` and the rest,
with its selectors). Its IP and
CIDR libraries are cel-go's [network](ext-network.temper.md#kubernetes)
extension. `kubernetesExtensions()` is Kubernetes' whole environment,
and `extensionsNamed(["kubernetes"])` the same.

Each library is at its latest version, as Kubernetes' newest
environment has it, and has Kubernetes' overload ids, so a host's
declarations line up with Kubernetes', and Kubernetes' costs: its
`CostEstimator` (`library/cost.go`) for these functions, which
Celvet's [cost model](cost.temper.md) runs where cel-go would ask it.
Like Kubernetes, the libraries' functions and their types' names
(`kubernetes.URL`, `kubernetes.NamedFormat`, `kubernetes.Semver`,
`kubernetes.Quantity`, and `kubernetes.authorization.Authorizer` and
the rest) are unknown without them. Its mutations' `Object` types
are [an extension](ext-k8s-mutation.temper.md) of their own, since
Kubernetes has them only for mutations.

Left out: the `jsonpatch` library, for JSON patches; Kubernetes' older
versions of each library, chosen by its compatibility version; and
and Kubernetes' prices for cel-go's own string functions on their
own, without its whole environment: `kubernetes` brings in those
([below](#cel-gos-string-functions)), and `kubernetes.lists` those of
`indexOf` and `lastIndexOf`.

## Kubernetes' environment

`kubernetesExtensions()` is Kubernetes' environment for validation
rules and admission policies: cel-go's strings, lists, sets,
two-variable comprehensions, and network extensions, Kubernetes' seven
libraries, and `kubernetes`, which brings in no functions, only
Kubernetes' settings: cel-go's behavior where it differs from the
language definition (as
[`celGoCompatible`](eval.temper.md#cel-go-compatibility)); `has()`
costing nothing beyond its operand, estimated and run (cel-go's
`PresenceTestHasCost(false)`); estimates by cel-go's cost model
version 0 (`CostModelVersion(0)`), which leaves optionals of other
than scalars unsized; and Kubernetes' prices for cel-go's string
functions ([below](#cel-gos-string-functions)). Kubernetes' strings
extension is cel-go's version 2, so this has more: `reverse`, and
`format`'s later checks. Left out: its JSON patch library, and its
mutations' types, which `kubernetesMutationExtension()` adds.

    export let kubernetesExtensions(): List<CelExtension> {
      let all = [stringsExtension(), listsExtension(), setsExtension(), comprehensionsExtension(), networkExtension()].toListBuilder();
      all.addAll(kubernetesLibraries());
      all.add(new KubernetesBehavior());
      all.toList()
    }

Kubernetes' seven libraries.

    let kubernetesLibraries(): List<CelExtension> {
      [
        kubernetesListsExtension(), kubernetesRegexExtension(), kubernetesUrlsExtension(),
        kubernetesFormatExtension(), kubernetesSemverExtension(), kubernetesQuantityExtension(),
        kubernetesAuthzExtension(),
      ]
    }

    class KubernetesBehavior extends Extension {
      public get name(): String { "kubernetes" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sStringCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sStringCost(code, args, result) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { k8sStringEstimate(name, args, literals) }
      public get estimatesFirst(): Boolean { true }
      public pricedFunctions(): List<String> { k8sPricedStrings }
      public get celGoCompatible(): Boolean { true }
      public get freePresenceTests(): Boolean { true }
      public get legacyCostModel(): Boolean { true }
    }

## Costs

Kubernetes prices `==` on its own types by type (each library for its
own): formats up to a
tenth of 64, the longest name it allows, rounded up; versions and
quantities 1; URLs
up to a tenth of the right side's size, rounded up. Null for other
types, which the standard library prices.

    let k8sEqualsEstimate(args: List<Estimate>, type: String): Estimate? {
      if (args.length != 2 || !isKnown(args[0].type, [type]) || !isKnown(args[1].type, [type])) { return null; }
      let cost = if (type == formatTypeName) {
        new CostRange(1.0, factorFloat(64.0, traversalFactor))
      } else if (type == urlTypeName) {
        new CostRange(1.0, maxOf(1.0, factorFloat(args[1].maxSize, traversalFactor)))
      } else {
        fixedCost(1.0)
      };
      sizedEstimate(cost, tBool)
    }

### cel-go's string functions

Kubernetes' strings extension is cel-go's version 2, which has no
prices of its own, so Kubernetes' estimator prices its functions
(`library/cost.go`), here with `f(n)` a tenth of `n`, rounded up:
`lowerAscii`, `upperAscii`, `substring`, and `trim` cost `f` of the
string's size, and the result is up to that size; `replace` and `split`
cost `f` of twice the string's size; `join` `f` of the result's size
(twice that as it runs). `replace` sizes its result by the longest
and shortest replacements it may make, and `split` has up to the
string's size of parts (or the limit, a literal), each up to the
string's size. `charAt` costs 1, and its result's size is unknown.

    let k8sPricedStrings: List<String> = ["charAt", "lowerAscii", "upperAscii", "substring", "trim", "replace", "split", "join"];

    let addK8sStringCodes(codes: MapBuilder<String, Int>): Void {
      for (var i = 0; i < k8sPricedStrings.length; i += 1) { codes.set(k8sPricedStrings[i], i + 1); }
    }

    let k8sStringCost(code: Int, args: List<CelValue>, result: CelValue): Int {
      if (args.isEmpty) { return 1; }
      let name = if (code >= 1 && code <= k8sPricedStrings.length) { k8sPricedStrings[code - 1] } else { "" };
      when (name) {
        "lowerAscii", "upperAscii", "substring", "trim" -> factorCost(valueSize(args[0]), traversalFactor);
        "replace", "split" -> factorCost(valueSize(args[0]), 2.0 * traversalFactor);
        "join" -> if (result is CelError) { 1 } else { factorCost(valueSize(result), 2.0 * traversalFactor) };
        else -> 1;
      }
    }

    let k8sStringEstimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
      if (args.isEmpty || !isOneOf(name, k8sPricedStrings)) { return null; }
      let t = args[0];
      if (name == "join") { return k8sJoinEstimate(args); }
      when (name) {
        "charAt" -> new Estimate(1.0, 1.0, 0.0, unboundedFloat, tString);
        "replace" -> if (args.length >= 3) { k8sReplaceEstimate(t, args[1], args[2]) } else { null };
        "split" -> do {
          let limit = if (literals.length >= 3) { literals[2] } else { null };
          let parts = if (limit is CelInt) { if (limit.value < 0i64) { unboundedFloat } else { minOf(limit.value.toFloat64() orelse unboundedFloat, unboundedFloat) } } else { t.maxSize };
          let cost = new CostRange(factorFloat(t.minSize, 2.0 * traversalFactor), factorFloat(t.maxSize, 2.0 * traversalFactor));
          new Estimate(cost.min, cost.max, 0.0, parts, CelTypeSpec.listOf(tString), t.maxSize)
        }
        else -> new Estimate(factorFloat(t.minSize, traversalFactor), factorFloat(t.maxSize, traversalFactor), t.minSize, t.maxSize, tString);
      }
    }

    let k8sReplaceEstimate(t: Estimate, from: Estimate, to: Estimate): Estimate {
      // The most: the shortest searched-for text, replaced by the longest.
      var mostCount = 0.0;
      var mostKept = 0.0;
      if (from.minSize == 0.0) {
        mostCount = plusCost(t.maxSize, 1.0);
        mostKept = t.maxSize;
      } else if (to.maxSize <= from.minSize) {
        mostKept = t.maxSize;
      } else {
        mostCount = ceilFloat(t.maxSize / from.minSize);
      }
      // The least: the longest searched-for text, replaced by the shortest.
      var leastCount = 0.0;
      var leastKept = 0.0;
      if (from.maxSize == 0.0) {
        leastCount = t.minSize + 1.0;
        leastKept = t.minSize;
      } else if (from.maxSize <= to.minSize) {
        leastKept = t.minSize;
      } else {
        leastCount = ceilFloat(t.minSize / from.maxSize);
      }
      new Estimate(
        factorFloat(t.minSize, 2.0 * traversalFactor), factorFloat(t.maxSize, 2.0 * traversalFactor),
        plusCost(timesCost(leastCount, to.minSize), leastKept), plusCost(timesCost(mostCount, to.maxSize), mostKept), tString,
      )
    }

`join`'s result is up to the list's size times its items', plus a
separator between each two.

    let k8sJoinEstimate(args: List<Estimate>): Estimate? {
      let t = args[0];
      if (!isKnown(t.type, ["list"])) { return null; }
      var least = 0.0;
      let typed = elementType(t.type, 0)?.maxSize;
      let items = if (typed == null) { t.itemMaxSize } else { minOf(t.itemMaxSize, typed.toFloat64()) };
      var most = timesCost(t.maxSize, items);
      if (args.length >= 2) {
        let sep = args[1];
        if (t.minSize > 0.0) { least = timesCost(sep.minSize, t.minSize - 1.0); }
        if (t.maxSize > 0.0) { most = plusCost(most, timesCost(sep.maxSize, t.maxSize - 1.0)); }
      }
      new Estimate(factorFloat(least, traversalFactor), factorFloat(most, traversalFactor), least, most, tString)
    }

## Tests

Kubernetes' environment's own prices, as they run: its string
functions', and a free `has()`.

    test("kubernetes runtime prices") {
      let k8s = extensionsEnv(["kubernetes"]);
      assert(leastLimit("'ABC'.lowerAscii()", k8s) == 1);
      assert(leastLimit("'ABC'.lowerAscii()", { extensions: [stringsExtension()] }) == 5);
      assert(leastLimit("'abc'.charAt(1)", k8s) == 1);
      assert(leastLimit("'a,b'.split(',')", k8s) == 1);
      assert(leastLimit("['a', 'b'].join(',')", k8s) == 11);
      assert(leastLimit("has({'a': 1}.a)", k8s) == 30);
      assert(leastLimit("has({'a': 1}.a)", {}) == 31);
    }

Kubernetes' libraries are off by default, and on one at a time, or
all at once with the rest of Kubernetes' environment.

    test("kubernetes environment") {
      assert(run("[1, 2].sum()") == "error(unbound function 'sum')");
      assert(run("url('/')") == "error(unbound function 'url')");
      assert(run("kubernetes.URL") == "error(undeclared reference to 'kubernetes' (in container ''))");
      assert(runIn("[1, 2].sum()", extensionsEnv(["kubernetes.lists"])) == "3");
      assert(runIn("url('/').getScheme()", extensionsEnv(["kubernetes.lists"])) == "error(unbound function 'url')");
      assert(runIn("semver('1.0.0').major()", extensionsEnv(["kubernetes.semver"])) == "1");
      assert(runIn("quantity('1k').add(1).asInteger()", extensionsEnv(["kubernetes.quantity"])) == "1001");
      assert(runIn("quantity('1k')", extensionsEnv(["kubernetes.semver"])) == "error(unbound function 'quantity')");
      assert(run("kubernetes.Quantity") == "error(undeclared reference to 'kubernetes' (in container ''))");
      assert(k8sRun("'a'.charAt(0) + ['b'].max() + string(sets.contains([1], [1]))") == "\"abtrue\"");
      assert(k8sRun("[1].all(i, v, v > i) && cidr('10.0.0.0/8').containsIP(ip('10.1.2.3'))") == "true");
      assert(k8sRun("[3, 1].sort()") == "[1, 3]");
      assert(k8sRun("math.abs(-1)") == "error(undeclared reference to 'math' (in container ''))");
      assert(k8sRun("base64.encode(b'a')") == "error(undeclared reference to 'base64' (in container ''))");
      assert(k8sRun("regex.extract('a', 'a')") == "error(undeclared reference to 'regex' (in container ''))");
      assert(k8sRun("'a b'.find('[a-z]') + url('/x').getEscapedPath() + string(isSemver('1.0.0'))") == "\"a/xtrue\"");
      assert(k8sRun("format.uri().validate('/').hasValue()") == "false");
      let both = extensionsEnv(["kubernetes", "math"]);
      assert(runIn("math.abs(-1) + [1].sum()", both) == "2");
    }
