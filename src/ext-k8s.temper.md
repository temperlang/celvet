# Kubernetes' libraries

Kubernetes adds libraries of its own to cel-go's for validation rules
and admission policies, in `k8s.io/apiserver/pkg/cel/library` (read at
commit 99bf58449c7bc01d5de02b645c60b9f9ab7c2a98). Celvet has six, each an
[extension object](extensions.temper.md) of its own
(`kubernetesListsExtension()` and the rest): [lists](ext-k8s-lists.temper.md) (`sum`,
`min`, `isSorted`, ...), [regex](ext-k8s-regex.temper.md) (`find`,
`findAll`), [urls](ext-k8s-urls.temper.md) (`url`),
[format](ext-k8s-format.temper.md) (`format.dns1123Label()` and the
rest), [semver](ext-k8s-semver.temper.md) (`semver`), and
[quantity](ext-k8s-quantity.temper.md) (`quantity`). Its IP and
CIDR libraries are cel-go's [network](ext-network.temper.md#kubernetes)
extension. `kubernetesExtensions()` is Kubernetes' whole environment,
and `extensionsNamed(["kubernetes"])` the same.

Each library is at its latest version, as Kubernetes' newest
environment has it, and has Kubernetes' overload ids, so a host's
declarations line up with Kubernetes', and Kubernetes' costs: its
`CostEstimator` (`library/cost.go`) for these functions, which
Celvet's [cost model](cost.temper.md) runs where cel-go would ask it.
Like Kubernetes, the libraries' functions and their types' names
(`kubernetes.URL`, `kubernetes.NamedFormat`, `kubernetes.Semver`, and
`kubernetes.Quantity`)
are unknown without them.

Left out: the `authz` and `jsonpatch` libraries, which need
Kubernetes' objects and authorizers; Kubernetes' older
versions of each library, chosen by its compatibility version; and
Kubernetes' estimator's prices for cel-go's own string functions
(`lowerAscii`, `replace`, `split`, `join`, and the rest), which it
charges in place of cel-go's: Celvet keeps cel-go's, but for `indexOf`
and `lastIndexOf` with `kubernetes.lists` on.

## Kubernetes' environment

`kubernetesExtensions()` is Kubernetes' environment for validation
rules and admission policies: cel-go's strings, lists, sets,
two-variable comprehensions, and network extensions, Kubernetes' six
libraries, and `kubernetes`, which brings in nothing but cel-go's
behavior where it differs from the language definition (as
[`celGoCompatible`](eval.temper.md#cel-go-compatibility)).
Kubernetes' strings extension is cel-go's version 2, so this has more:
`reverse`, and `format`'s later checks. Left out: its authorizer and
JSON patch libraries, which need Kubernetes' own objects.

    export let kubernetesExtensions(): List<CelExtension> {
      let all = [stringsExtension(), listsExtension(), setsExtension(), comprehensionsExtension(), networkExtension()].toListBuilder();
      all.addAll(kubernetesLibraries());
      all.add(new KubernetesBehavior());
      all.toList()
    }

Kubernetes' six libraries.

    let kubernetesLibraries(): List<CelExtension> {
      [
        kubernetesListsExtension(), kubernetesRegexExtension(), kubernetesUrlsExtension(),
        kubernetesFormatExtension(), kubernetesSemverExtension(), kubernetesQuantityExtension(),
      ]
    }

    class KubernetesBehavior extends Extension {
      public get name(): String { "kubernetes" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public get celGoCompatible(): Boolean { true }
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
