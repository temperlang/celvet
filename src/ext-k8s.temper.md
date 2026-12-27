# Kubernetes' libraries

Kubernetes adds libraries of its own to cel-go's for validation rules
and admission policies, in `k8s.io/apiserver/pkg/cel/library` (read at
commit 99bf58449c7bc01d5de02b645c60b9f9ab7c2a98). Celvet has six, each an extension of
its own, off by default: [lists](ext-k8s-lists.temper.md) (`sum`,
`min`, `isSorted`, ...), [regex](ext-k8s-regex.temper.md) (`find`,
`findAll`), [urls](ext-k8s-urls.temper.md) (`url`),
[format](ext-k8s-format.temper.md) (`format.dns1123Label()` and the
rest), [semver](ext-k8s-semver.temper.md) (`semver`), and
[quantity](ext-k8s-quantity.temper.md) (`quantity`). Its IP and
CIDR libraries are cel-go's [network](ext-network.temper.md#kubernetes)
extension. `extensions: ["kubernetes"]` is Kubernetes' whole
environment (see [extensions](standard.temper.md#extensions)).

Each library is at its latest version, as Kubernetes' newest
environment has it, and has Kubernetes' overload ids, so a host's
declarations line up with Kubernetes', and Kubernetes' costs: its
`CostEstimator` (`library/cost.go`) for these functions, which
Celvet's [cost model](cost.temper.md) runs where cel-go would ask it.
Like Kubernetes, the libraries' functions and their types' names
(`kubernetes.URL`, `kubernetes.NamedFormat`, `kubernetes.Semver`, and
`kubernetes.Quantity`)
are unknown until they're enabled.

Left out: the `authz` and `jsonpatch` libraries, which need
Kubernetes' objects and authorizers; Kubernetes' older
versions of each library, chosen by its compatibility version; and
Kubernetes' estimator's prices for cel-go's own string functions
(`lowerAscii`, `replace`, `split`, `join`, and the rest), which it
charges in place of cel-go's: Celvet keeps cel-go's, but for `indexOf`
and `lastIndexOf` with `kubernetes.lists` on.

## Building the environment

The libraries an environment enables, with their declarations, codes,
and types' names.

    let addKubernetes(
      on: List<String>,
      withStrings: Boolean,
      functions: ListBuilder<CelFunction>,
      codes: MapBuilder<String, Int>,
      types: ListBuilder<CelTypeSpec>,
    ): Void {
      if (isOneOf("kubernetes.lists", on)) {
        functions.addAll(k8sListsFunctions);
        addK8sListsCodes(codes, withStrings);
      }
      if (isOneOf("kubernetes.regex", on)) {
        functions.addAll(k8sRegexFunctions);
        addK8sRegexCodes(codes);
      }
      if (isOneOf("kubernetes.urls", on)) {
        functions.addAll(k8sUrlsFunctions);
        addK8sUrlsCodes(codes);
        types.add(tUrl);
      }
      if (isOneOf("kubernetes.format", on)) {
        functions.addAll(k8sFormatFunctions);
        addK8sFormatCodes(codes);
        types.add(tFormat);
      }
      if (isOneOf("kubernetes.semver", on)) {
        functions.addAll(k8sSemverFunctions);
        addK8sSemverCodes(codes);
        types.add(tSemver);
      }
      if (isOneOf("kubernetes.quantity", on)) {
        functions.addAll(k8sQuantityFunctions);
        addK8sQuantityCodes(codes);
        types.add(tQuantity);
      }
    }

## Calls

Each library's codes are a range of their own, from 900.

    let kubernetesFunction(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue {
      if (code >= fnQuantity) { return k8sQuantityFunction(code, name, args); }
      if (code >= fnSemver) { return k8sSemverFunction(code, name, args); }
      if (code >= fnFormatNamed) { return k8sFormatFunction(code, name, args); }
      if (code >= fnUrl) { return k8sUrlsFunction(code, name, args); }
      if (code >= fnFind) { return k8sRegexFunction(code, name, args, pattern); }
      k8sListsFunction(code, name, args)
    }

    let kubernetesCost(code: Int, args: List<CelValue>): Int {
      if (code >= fnQuantity) { return k8sQuantityCost(code, args); }
      if (code >= fnSemver) { return k8sSemverCost(code, args); }
      if (code >= fnFormatNamed) { return k8sFormatCost(code, args); }
      if (code >= fnUrl) { return k8sUrlsCost(code, args); }
      if (code >= fnFind) { return k8sRegexCost(args); }
      k8sListsCost(args)
    }

An enabled library's estimate of a call of `name`, or null.

    let kubernetesEstimate(builtins: Builtins, name: String, args: List<Estimate>): Estimate? {
      if (name == "_==_") { return k8sEqualsEstimate(args); }
      let lists = if (builtins.has("kubernetes.lists")) { k8sListsEstimate(name, args) } else { null };
      let regex = if (builtins.has("kubernetes.regex")) { k8sRegexEstimate(name, args) } else { null };
      let urls = if (builtins.has("kubernetes.urls")) { k8sUrlsEstimate(name, args) } else { null };
      let format = if (builtins.has("kubernetes.format")) { k8sFormatEstimate(name, args) } else { null };
      let semver = if (builtins.has("kubernetes.semver")) { k8sSemverEstimate(name, args) } else { null };
      let quantity = if (builtins.has("kubernetes.quantity")) { k8sQuantityEstimate(name, args) } else { null };
      lists ?? regex ?? urls ?? format ?? semver ?? quantity
    }

Kubernetes prices `==` on its own types by type: formats up to a
tenth of 64, the longest name it allows, rounded up; versions and
quantities 1; URLs
up to a tenth of the right side's size, rounded up. Null for any other
types, which the standard library prices.

    let k8sEqualsEstimate(args: List<Estimate>): Estimate? {
      if (args.length != 2) { return null; }
      let a = args[0].type;
      let b = args[1].type;
      let cost = if (isKnown(a, [formatTypeName]) && isKnown(b, [formatTypeName])) {
        new CostRange(1.0, factorFloat(64.0, traversalFactor))
      } else if (isKnown(a, [semverTypeName]) && isKnown(b, [semverTypeName]) || isKnown(a, [quantityTypeName]) && isKnown(b, [quantityTypeName])) {
        fixedCost(1.0)
      } else if (isKnown(a, [urlTypeName]) && isKnown(b, [urlTypeName])) {
        new CostRange(1.0, maxOf(1.0, factorFloat(args[1].maxSize, traversalFactor)))
      } else {
        return null;
      };
      sizedEstimate(cost, tBool)
    }

## Tests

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
