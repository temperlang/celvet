# Extension objects

An environment's extensions are objects, each a `CelExtension`, which
an app brings in by a function of its own: `stringsExtension()` and
the rest, each in its extension's file. Each holds everything of its
extension's: its declarations, its functions' codes, calls, costs, and
estimates, its macros, and its types. Nothing else reaches its code,
so an app that never brings an extension in leaves its code out:
JavaScript bundlers' tree shaking, and the dead-code elimination of
Rust's, C++'s, Java's, and C#'s linkers and trimmers, can drop it.
For that, an extension keeps nothing at a module's top level that
refers to its code (its declarations are made by a method, not a
module-level list), since every module-level value is made as the
library starts.

The default environment has none, so it's the standard library alone,
as cel-go's is. `allExtensions()` gives every one, and
`kubernetesExtensions()` Kubernetes' environment; names become
objects only through `extensionsNamed`, so that only apps choosing
extensions by name reach them all.

    export sealed interface CelExtension {

Its name, as `extensionsNamed` takes it: `"strings"`,
`"kubernetes.lists"`, and so on.

      public get name(): String;
    }

Every `CelExtension` is an `Extension`, whose members are internal.

    interface Extension extends CelExtension {

The functions it declares, for the [checker](checker.temper.md) and
the planner.

      public functions(): List<CelFunction>;

Each of its functions' codes, by name, which the planner finds once
per call, so calls aren't chosen by name as they run.

      public addCodes(codes: MapBuilder<String, Int>): Void;

A call of the function with `code`, named `name`, on arguments that
aren't errors; `noOverload(name, args)` when none of its overloads
fits them. `pattern` is a literal pattern compiled with the program,
for those that take one.

      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue;

What a call costs, from its arguments and result, by cel-go's model.

      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { 1 }

An estimate of a call of `name`, for `estimateCost()`, from its
arguments' estimates and those that are literals' values; null for
calls it doesn't price, which go to the next extension, and then to
the standard library's estimates. An extension may price the standard
library's functions on its own types, as Kubernetes' do `==`.

      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { null }

Whether Kubernetes' libraries' estimates, which come before cel-go's
as Kubernetes' estimator does, price this one's calls.

      public get estimatesFirst(): Boolean { false }

The types whose names are type values, beyond the standard library's.

      public types(): List<CelTypeSpec> { [] }

Whether it has macros, and the expansion of `target.name(args)`, with
`below` the greatest height of the target and arguments, or null for
none of its macros. `parser` checks variables, raises heights, and
fails.

      public get hasMacros(): Boolean { false }

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError { null }

The argument (a receiver first) that, when it's a literal, is a
pattern compiled with the program, of a call of the function with
`code` and `count` arguments, or -1 for none; and the compiled
pattern.

      public patternArgument(code: Int, member: Boolean, count: Int): Int { -1 }

      public compile(source: String): Pattern { compilePattern(source) }

Whether bringing it in makes the environment
[`celGoCompatible`](eval.temper.md#cel-go-compatibility), as
Kubernetes' environment does.

      public get celGoCompatible(): Boolean { false }

Whether bringing it in makes `has()` cost nothing beyond its operand,
as Kubernetes' environment does (cel-go's `PresenceTestHasCost(false)`).

      public get freePresenceTests(): Boolean { false }

Names of other extensions' functions whose calls it prices, estimated
and run, before their own extensions do, with codes from `addCodes`,
as Kubernetes' environment does cel-go's string functions.

      public pricedFunctions(): List<String> { [] }

Whether bringing it in makes estimates follow cel-go's cost model
version 0, as Kubernetes' environment does
(`CostModelVersion(0)`): optionals of other than scalars are unsized.

      public get legacyCostModel(): Boolean { false }

Whether bringing it in makes [constants](plan.temper.md#free-constants)
cost nothing as they run, as Kubernetes' environment for CRD rules
does (cel-go's `OptOptimize`).

      public get freeConstants(): Boolean { false }

The size, for `estimateCost()`, of what isn't a declared variable's
part (a name that isn't a variable, or an item of a call's result), or
null to size it by its type; Kubernetes' estimator gives these its
rule's root schema's size.

      public get unpathedSize(): Float64? { null }

The type of a message literal, `name{field: value, ...}`, of a type
it makes (`name` as resolved in the container), or null; the type of
its field `field`, or null for none; and the value, from its fields'
names and values, none an error.

      public messageType(name: String): CelTypeSpec? { null }

      public messageField(name: String, field: String): CelTypeSpec? { null }

      public makeMessage(name: String, fields: List<String>, values: List<CelValue>): CelValue { new CelError("unknown type '${name}'") }
    }

## Shared names

Where several declare a function (the standard library first, then
extensions in the environment's order), a call goes by the type of its
first argument (a method's receiver) to the first with an overload for
that type, and any other to the first of them: `reverse` of a string
to the strings extension, of a list to the lists extension. Their
overloads take different types, so the order rarely matters. An
estimate goes as estimates do, to the first that prices it.

`sources` holds each one's extension, or null for the standard
library, and `codes` its code; `chosen` maps a type's name to its
index there. Kubernetes' libraries price their functions' calls
whatever the arguments, as Kubernetes' cost tracker does (its
`indexOf` a string's too), so `kubernetes` is the first of them, if
any, for the costs of calls that go to others.

    class SharedFunction(
      private sources: List<Extension?>,
      private codes: List<Int>,
      private chosen: Map<String, Int>,
      private kubernetes: Int,
    ) extends Extension {
      public get name(): String { "" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}

      private which(args: List<CelValue>): Int {
        if (args.isEmpty) { 0 } else { chosen.getOr(typeName(args[0]), 0) }
      }

      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue {
        let i = which(args);
        let source = sources[i];
        if (source == null) { callFunction(codes[i], name, args, pattern) } else { source.call(codes[i], name, args, pattern) }
      }

      public cost(code: Int, args: List<CelValue>, result: CelValue): Int {
        let picked = which(args);
        let callee = sources[picked];
        let i = if (kubernetes >= 0 && (callee == null || !callee.estimatesFirst)) { kubernetes } else { picked };
        let source = sources[i];
        if (source == null) { callCost(codes[i], args, result) } else { source.cost(codes[i], args, result) }
      }
    }

The shared function of `name`, from its `sources`' overloads, each
source's in `overloads`, in order.

    let sharedFunction(sources: List<Extension?>, codes: List<Int>, overloads: List<List<CelOverload>>): SharedFunction {
      let chosen = new MapBuilder<String, Int>();
      for (var i = 0; i < sources.length; i += 1) {
        for (let o of overloads[i]) {
          if (!o.parameters.isEmpty) {
            let t = o.parameters[0];
            if (!t.isParameter && !chosen.has(t.name)) { chosen.set(t.name, i); }
          }
        }
      }
      var kubernetes = -1;
      for (var i = sources.length - 1; i >= 0; i -= 1) {
        let source = sources[i];
        if (source != null && source.estimatesFirst) { kubernetes = i; }
      }
      new SharedFunction(sources, codes, chosen.toMap(), kubernetes)
    }

## Every extension, and by name

cel-go's extensions, in the order `allExtensions()` gives them.

    let celGoExtensions(): List<CelExtension> {
      [
        stringsExtension(), mathExtension(), listsExtension(), setsExtension(), encodersExtension(),
        bindingsExtension(), comprehensionsExtension(), regexExtension(), blockExtension(), networkExtension(),
      ]
    }

Every extension: cel-go's, then Kubernetes' libraries, and its
mutations' typed objects. Kubernetes' cel-go behavior stays off, as
`kubernetesExtensions()` has it on.

    export let allExtensions(): List<CelExtension> {
      let all = celGoExtensions().toListBuilder();
      all.addAll(kubernetesLibraries());
      all.add(kubernetesMutationExtension());
      all.toList()
    }

The extensions named, each by its name, and `"kubernetes"` for
Kubernetes' environment; an unknown name throws a
`CelDeclarationError`.

    export let extensionsNamed(names: List<String>): List<CelExtension> throws CelDeclarationError {
      let out = new ListBuilder<CelExtension>();
      for (let name of names) {
        if (name == "kubernetes") {
          out.addAll(kubernetesExtensions());
        } else {
          var found = false;
          for (let e of allExtensions()) {
            if (e.name == name) {
              out.add(e);
              found = true;
              break;
            }
          }
          if (!found) { throw new CelDeclarationError("unknown extension '${name}'"); }
        }
      }
      out.toList()
    }

The extension of `e`, as every one is.

    let extensionOf(e: CelExtension): Extension { e as Extension orelse panic() }

## Tests

A host may add overloads to an extension object's function: the
host's run where they fit, and the extension's otherwise. (The
extension's own tests are in its file.)

    test("host overloads beside an extension object's") {
      let tString = CelTypeSpec.stringType;
      let declarations = new CelDeclarations([], [
        new CelFunction("sets.contains", [new CelOverload("sets_contains_string", [tString, tString], CelTypeSpec.boolType)]),
      ]);
      let impls = new MapBuilder<String, CelImplementation>();
      impls.set("sets_contains_string", fn (args: List<CelValue>): CelValue { celTrue });
      let env: CelEnv = { declarations, extensions: [setsExtension()] };
      let noVars = new Map<String, CelValue>([]);
      let run(source: String): String {
        ((CelProgram.compile(source, env) orelse panic()).evaluate(noVars, impls) orelse panic()).toString()
      }
      assert(run("sets.contains('a', 'b')") == "true");
      assert(run("sets.contains([1], [2])") == "false");
    }

The default environment is the standard library alone, as cel-go's
is: every extension's functions, macros, and types are unknown.

    test("the standard library alone by default") {
      let plain: CelEnv = {};
      assert(runIn("size('ab') + [1].map(x, x)[0]", plain) == "3");
      assert(runIn("'a'.charAt(0)", plain) == "error(unbound function 'charAt')");
      assert(runIn("math.greatest(1, 2)", plain) == "error(undeclared reference to 'math' (in container ''))");
      assert(runIn("[1].sortBy(x, x)", plain) == "error(undeclared reference to 'x' (in container ''))");
      assert(runIn("ip('::1')", plain) == "error(unbound function 'ip')");
      assert(runIn("duration('1.5s').getMilliseconds()", plain) == "500");
      let checking: CelEnv = { declarations: new CelDeclarations([]) };
      assert(runIn("'a'.charAt(0)", checking) == "1:4: undeclared reference to 'charAt' (in container '')");
    }

Extensions come as objects, one function each, so an app reaches only
those it brings in; `allExtensions()` brings in every one, and
`kubernetesExtensions()` Kubernetes' environment.

    test("extension objects") {
      let strings: CelEnv = { extensions: [stringsExtension()] };
      assert(runIn("'ab'.reverse()", strings) == "\"ba\"");
      assert(runIn("[1].reverse()", strings) == "error(found no matching overload for 'reverse' applied to '(list)')");
      let all: CelEnv = { extensions: allExtensions() };
      assert(runIn("'ab'.reverse() + string([1, 2].reverse()[0]) + string([3].sum())", all) == "\"ba23\"");
      assert(runIn("math.greatest(1, 2) + [1].sortBy(x, -x)[0]", all) == "3");
      assert(runIn("duration('1.5s').getMilliseconds()", all) == "500");
      let names = allExtensions().map { (e: CelExtension): String => e.name };
      assert(names.join(", ") { (n: String): String => n } == "strings, math, lists, sets, encoders, bindings, comprehensions, regex, block, network, kubernetes.lists, kubernetes.regex, kubernetes.urls, kubernetes.format, kubernetes.semver, kubernetes.quantity, kubernetes.authz, kubernetes.mutation");
      let k8s: CelEnv = { extensions: kubernetesExtensions() };
      assert(runIn("duration('1.5s').getMilliseconds()", k8s) == "1500");
      assert(runIn("'a'.charAt(0) + string(sets.contains([1], [1]))", k8s) == "\"atrue\"");
      assert(runIn("math.abs(-1)", k8s) == "error(undeclared reference to 'math' (in container ''))");
      let twice: CelEnv = { extensions: [stringsExtension(), stringsExtension()] };
      assert(runIn("'ab'.reverse()", twice) == "\"ba\"");
    }

Names become objects only through `extensionsNamed`, so only apps that
choose extensions by name reach every extension.

    test("extensions by name") {
      let named(names: List<String>): String {
        do {
          extensionsNamed(names).join(", ") { (e: CelExtension): String => e.name }
        } catch (e) {
          when (e) {
            is CelDeclarationError -> "declaration error: ${e.message}";
            else -> "other error";
          }
        }
      }
      assert(named(["strings", "math"]) == "strings, math");
      assert(named([]) == "");
      assert(named(["kubernetes"]) == "strings, lists, sets, comprehensions, network, kubernetes.lists, kubernetes.regex, kubernetes.urls, kubernetes.format, kubernetes.semver, kubernetes.quantity, kubernetes.authz, kubernetes");
      assert(named(["net"]) == "declaration error: unknown extension 'net'");
      assert(runIn("duration('1.5s').getMilliseconds()", extensionsEnv(["kubernetes"])) == "1500");
      assert(runIn("duration('1.5s').getMilliseconds()", extensionsEnv(["kubernetes.lists"])) == "500");
    }

Where several declare a function, a call goes by its first argument's
type (a method's receiver) to the one with an overload for it.

    test("shared names") {
      let env: CelEnv = { extensions: [kubernetesListsExtension(), stringsExtension(), listsExtension(), kubernetesSemverExtension(), kubernetesQuantityExtension(), networkExtension()] };
      assert(runIn("['ab'.reverse(), string([1, 2].reverse()[0])]", env) == "[\"ba\", \"2\"]");
      assert(runIn("'abb'.lastIndexOf('b') + [1, 2, 2].lastIndexOf(2) + 'ab'.indexOf('b') + [3].indexOf(3)", env) == "5");
      assert(runIn("semver('1.0.0').compareTo(semver('2.0.0')) + quantity('2').compareTo(quantity('1'))", env) == "0");
      assert(runIn("string(ip('::1')) + string(1) + string(cidr('10.0.0.0/8'))", env) == "\"::1110.0.0.0/8\"");
      assert(runIn("dyn(1).reverse()", env) == "error(found no matching overload for 'reverse' applied to '(int)')");
      let checking: CelEnv = { extensions: env.extensions, declarations: new CelDeclarations([]) };
      assert(runIn("'ab'.reverse() + string([1].reverse()[0]) + string(ip('::1'))", checking) == "\"ba1::1\"");
    }

Opaque values (addresses, ranges, and Kubernetes' URLs, formats,
versions, and quantities) compare, print, and refuse JSON by their
own methods, so the core reaches none of them.

    test("opaque values") {
      let ip = new CelIp([127, 0, 0, 1]);
      assert(celEquals(ip, new CelIp([127, 0, 0, 1])));
      assert(!celEquals(ip, new CelSemver("1.0.0")));
      assert(ip.toString() == "ip(\"127.0.0.1\")");
      assert(new CelList([new CelSemver("1.0.0"), new CelFormat("uri")]).toString() == "[semver(\"1.0.0\"), format.uri()]");
      assert(typeName(new CelUrl("/")) == "kubernetes.URL");
      let json = do { celToJson(new CelCidr(ip, 8)); "json" } catch (e) {
        when (e) {
          is CelEvaluationError -> e.message;
          else -> "other error";
        }
      };
      assert(json == "net.CIDR values have no JSON form");
    }
