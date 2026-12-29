# Cost

What evaluating a program costs, in cost units, by cel-go's model
(v0.30.0: `common/cost.go`, `interpreter/runtimecost.go`, and
`checker/cost.go`): the same expression and inputs cost the same in
every language, and as in cel-go, but for the differences below.
Before a program runs, `estimateCost()` gives the least and most it
may cost; while it runs, with a `costLimit` in its environment,
evaluation stops with a `CelEvaluationError`, "actual cost limit
exceeded", once past it, so an untrusted expression can't run long.

## The model

- A scalar literal costs nothing. A list literal costs 10 and a map
  literal 30, as it's built, even when Celvet builds a constant one
  once, as the program compiles: cel-go builds it every time.
- A name, a field selection (`has()` too, but in
  [Kubernetes' environment](ext-k8s.temper.md#kubernetes-environment)),
  and an index (`x[i]`) cost 1 each. `&&`, `||`, and `_?_:_` cost nothing themselves, only
  their arguments that run.
- Any other call costs 1, a host function's its overload's declared
  `cost`, except those that traverse strings, bytes, or lists, by
  their sizes (code points, bytes, items, or entries; 1 for anything
  else). With a tenth as `f`, and each product rounded up: `+` on
  strings or bytes `f` of both sizes together; `==`, `!=`, and string
  or bytes ordering `f` of the smaller size; `startsWith` and
  `endsWith` `f` of the prefix or suffix; `contains` `f` of the
  string times `f` of the substring; `bytes(s)` and `string(b)` `f`
  of the size; `in` on a list the list's size; and `matches` `f` of
  the string's size plus 1 times a quarter of the pattern's. `+` on
  lists costs 1.
- The extensions' functions ([strings](ext-strings.temper.md#costs),
  [math](ext-math.temper.md#costs), [lists](ext-lists.temper.md#costs),
  [sets](ext-sets.temper.md#costs),
  [encoders](ext-encoders.temper.md#costs),
  [regex](ext-regex.temper.md#costs), and
  [network](ext-network.temper.md#costs)) cost as in cel-go's latest
  versions of them, by sizes too, and [Kubernetes'](ext-k8s.temper.md)
  libraries' as Kubernetes' estimator prices them. A [block](ext-block.temper.md)
  costs its slots as they first run, and each use of one 1.
- A comprehension (the macros) costs its parts as they run: the range
  and the accumulator's start, then the condition and step on every
  pass, then the result.

Only what runs is counted: `false && x` doesn't cost `x`, nor
`optional.of(1).orValue(x)`. A call whose argument is an error costs
1. [Optional](optional.temper.md) functions cost 1, as calls do, and
an optional selection or index (`a.?f`, `a[?k]`) 1, as a plain one
does.

Where Celvet differs from cel-go: cel-go costs a call by the overload
the checker fixed, so without one (an unchecked program, or `dyn`
arguments) every call costs 1; Celvet costs the overload that runs,
by its arguments' values, checked or not.

    let costUnbounded = 2147483647;

    let costExceeded = new CelError("actual cost limit exceeded");

    let listCreateCost = 10;
    let mapCreateCost = 30;
    let messageCreateCost = 40;
    let traversalFactor = 0.1;
    let regexFactor = 0.25;

What a call of standard function `code` costs, from its arguments
and its result (an [extension object](extensions.temper.md) prices
its own).

    let callCost(code: Int, args: List<CelValue>, result: CelValue): Int {
      if (args.length == 1) {
        let a = args[0];
        return when (code) {
          fnBytes -> if (a is CelString) { factorCost(valueSize(a), traversalFactor) } else { 1 };
          fnString -> if (a is CelBytes) { factorCost(valueSize(a), traversalFactor) } else { 1 };
          else -> 1;
        };
      }
      if (args.length != 2) { return 1; }
      let a = args[0];
      let b = args[1];
      when (code) {
        fnAdd -> if (isText(a, b)) { factorCost(valueSize(a) + valueSize(b), traversalFactor) } else { 1 };
        fnEq, fnNe -> factorCost(smaller(valueSize(a), valueSize(b)), traversalFactor);
        fnLt, fnLe, fnGt, fnGe -> if (isText(a, b)) {
          factorCost(smaller(valueSize(a), valueSize(b)), traversalFactor)
        } else { 1 };
        fnStartsWith, fnEndsWith -> if (a is CelString && b is CelString) { factorCost(valueSize(b), traversalFactor) } else { 1 };
        fnContains -> if (a is CelString && b is CelString) {
          timesInt(factorCost(valueSize(a), traversalFactor), factorCost(valueSize(b), traversalFactor))
        } else { 1 };
        fnIn -> if (b is CelList) { valueSize(b) } else { 1 };
        fnMatches -> if (a is CelString && b is CelString) {
          timesInt(factorCost(valueSize(a) + 1, traversalFactor), factorCost(valueSize(b), regexFactor))
        } else { 1 };
        else -> 1;
      }
    }

Whether `a` and `b` are both strings or both bytes.

    let isText(a: CelValue, b: CelValue): Boolean {
      (a is CelString && b is CelString) || (a is CelBytes && b is CelBytes)
    }

    let smaller(a: Int, b: Int): Int { if (a < b) { a } else { b } }

A value's size: a string's in code points, bytes', lists', and maps'
in elements, an opaque value's its own (an IP address's in bytes, a
CIDR range's its prefix in bytes, rounded up), and 1 for anything
else.

    let valueSize(v: CelValue): Int {
      when (v) {
        is CelString -> v.value.countBetween(String.begin, v.value.end);
        is CelBytes -> v.bytes.length;
        is CelList -> v.items.length;
        is CelMap -> v.length;
        is CelOpaque -> v.size;
        else -> 1;
      }
    }

`n * f` rounded up, multiplied in floating point as cel-go does.

    let factorCost(n: Int, f: Float64): Int { ceilFloat(n.toFloat64() * f).toInt32Unsafe() }

    let timesInt(a: Int, b: Int): Int { saturate(a.toFloat64() * b.toFloat64()).toInt32Unsafe() }

    let unboundedFloat = 2147483647.0;

    let saturate(x: Float64): Float64 { if (x >= unboundedFloat) { unboundedFloat } else { x } }

`x` rounded up, at most `unboundedFloat`.

    let ceilFloat(x: Float64): Float64 { if (x >= unboundedFloat) { unboundedFloat } else { saturate(x.ceil()) } }

## Estimates

The least and most a program may cost, as `estimateCost()` gives
them. `max` is `CelCostEstimate.unbounded` when nothing bounds it:
when a variable's size isn't declared, `s + s` might cost anything.
The least assumes no errors, which stop evaluation early.

    export class CelCostEstimate(
      public min: Int,
      public max: Int,
    ) {
      /** The greatest cost, for a `max` that nothing bounds. */
      public static unbounded: Int = 2147483647;

      public toString(): String {
        let most = if (max == costUnbounded) { "unbounded" } else { max.toString() };
        "${min.toString()}..${most}"
      }
    }

Sizes come from the declarations: a scalar (`int`, `bool`) has size
1, and a string, bytes, list, map, or `dyn` up to its variable's
declared `maxSize`, or any size without one; its items (a list's
elements, a map's keys and values) up to its `itemMaxSize`, unless
their type is a scalar. A type with a `maxSize` bounds its values,
scalars too, wherever they're named: a variable, an object's field, a
list's item, or a map's key or value, as Kubernetes' schema types
bound them. Results take sizes from their arguments
(`a + b`) or their types (`size(x)` is an `int`). As in cel-go, a
call's cost is the range over the overloads it may call. Unlike
cel-go, the least cost assumes that a loop whose condition isn't the
literal `true` may stop at once, so it's a true lower bound; and
`null`, type values, and opaque values have size 1, as they do at run
time, where cel-go leaves them unbounded.

A partial estimate: the range of costs, and of sizes, of an
expression, with its static type where the estimate knows it, and the
most its items' sizes can be. Every number is saturated at
`unboundedFloat`.

    class Estimate(
      public minCost: Float64,
      public maxCost: Float64,
      public minSize: Float64,
      public maxSize: Float64,
      public type: CelTypeSpec?,
      public itemMaxSize: Float64 = unboundedFloat,
      /** Whether it's a declared variable's, or its fields', items, or entries'. */
      public pathed: Boolean = false,
    ) {}

    class EstimateScope(
      public name: String,
      public estimate: Estimate,
      public parent: EstimateScope?,
    ) {}

    let findLocalEstimate(scope: EstimateScope?, name: String): Estimate? {
      if (scope == null) { return null; }
      if (scope.name == name) { return scope.estimate; }
      findLocalEstimate(scope.parent, name)
    }

    let plusCost(a: Float64, b: Float64): Float64 { saturate(a + b) }

    let timesCost(a: Float64, b: Float64): Float64 {
      if (a == 0.0 || b == 0.0) { 0.0 } else { saturate(a * b) }
    }

    let maxOf(a: Float64, b: Float64): Float64 { if (a > b) { a } else { b } }
    let minOf(a: Float64, b: Float64): Float64 { if (a < b) { a } else { b } }

`size * f`, rounded up, as `factorCost` has it.

    let factorFloat(size: Float64, f: Float64): Float64 { if (size >= unboundedFloat) { unboundedFloat } else { ceilFloat(size * f) } }

Whether values of type `t` have size 1: scalars, `null`, type values,
and opaque values, but for the [network](ext-network.temper.md) ones
and objects.

    let isScalar(t: CelTypeSpec?): Boolean {
      t != null && !t.isParameter && t.fields == null &&
        (isOneOf(t.name, ["bool", "int", "uint", "double", "null_type", "type"]) || isOpaque(t)) &&
        networkSize(t) == null
    }

The size range of a value of type `t`: up to its `maxSize` when it has
one, else 1 for scalars, 4 to 16 for an IP address, 0 to 16 for a CIDR
range, any for the rest, and for an unknown type.

    let sizedBy(t: CelTypeSpec?, minCost: Float64, maxCost: Float64): Estimate {
      let network = networkSize(t);
      let bound = t?.maxSize;
      if (bound != null) {
        new Estimate(minCost, maxCost, 0.0, bound.toFloat64(), t)
      } else if (isScalar(t)) {
        new Estimate(minCost, maxCost, 1.0, 1.0, t)
      } else if (network != null) {
        new Estimate(minCost, maxCost, network.min, network.max, t)
      } else {
        new Estimate(minCost, maxCost, 0.0, unboundedFloat, t)
      }
    }

An item of what `e` estimates: a list's element, or a map's key
(`which` 0) or value (1), at most `e`'s `itemMaxSize`.

    let itemOf(e: Estimate, which: Int, minCost: Float64, maxCost: Float64): Estimate {
      let item = sizedBy(elementType(e.type, which), minCost, maxCost);
      new Estimate(minCost, maxCost, minOf(item.minSize, e.itemMaxSize), minOf(item.maxSize, e.itemMaxSize), item.type)
    }

A literal's type, as far as costs need it.

    let literalType(v: CelValue): CelTypeSpec? {
      when (v) {
        is CelNull -> CelTypeSpec.nullType;
        is CelBool -> CelTypeSpec.boolType;
        is CelInt -> CelTypeSpec.intType;
        is CelUint -> CelTypeSpec.uintType;
        is CelDouble -> CelTypeSpec.doubleType;
        is CelString -> CelTypeSpec.stringType;
        is CelBytes -> CelTypeSpec.bytesType;
        is CelTimestamp -> CelTypeSpec.timestampType;
        is CelDuration -> CelTypeSpec.durationType;
        is CelList -> CelTypeSpec.listOf(commonType(v.items.map { (item: CelValue): CelTypeSpec? => literalType(item) }));
        is CelMap -> CelTypeSpec.mapOf(CelTypeSpec.dynType, CelTypeSpec.dynType);
        else -> null;
      }
    }

The type all of `types` have, or `dyn`, as for a list's items, which
the checker would find.

    let commonType(types: List<CelTypeSpec?>): CelTypeSpec {
      if (types.isEmpty) { return CelTypeSpec.dynType; }
      let first = types[0];
      if (first == null) { return CelTypeSpec.dynType; }
      for (let t of types) {
        if (t == null || !sameType(t, first)) { return CelTypeSpec.dynType; }
      }
      first
    }

    let largestItem(values: List<CelValue>): Float64 {
      var most = 0.0;
      for (let v of values) { most = maxOf(most, valueSize(v).toFloat64()); }
      most
    }

    let estimateOf(expr: CelExpr, container: String, declarations: CelDeclarations?, builtins: Builtins): CelCostEstimate {
      let e = new Estimator(container, declarations, builtins).estimate(expr, null);
      new CelCostEstimate(e.minCost.toInt32Unsafe(), e.maxCost.toInt32Unsafe())
    }

A range of costs a call may add, beyond its arguments'.

    class CostRange(public min: Float64, public max: Float64) {}

    let fixedCost(n: Float64): CostRange { new CostRange(n, n) }

    let either(a: CostRange, b: CostRange): CostRange { new CostRange(minOf(a.min, b.min), maxOf(a.max, b.max)) }

Whether `t` is known to be one of `names`, or not one of them (both
false when unknown).

    let isKnown(t: CelTypeSpec?, names: List<String>): Boolean {
      t != null && !t.isParameter && isOneOf(t.name, names)
    }

    let isKnownOther(t: CelTypeSpec?, names: List<String>): Boolean {
      t != null && !t.isParameter && !isDynType(t) && !isOneOf(t.name, names)
    }

    let textNames = ["string", "bytes"];

    class Estimator {
      private container: String;
      private variables: Map<String, CelVariable>;
      private functions: Map<String, List<CelOverload>>;
      private builtins: Builtins;

      public constructor(container: String, declarations: CelDeclarations?, builtins: Builtins) {
        let variables = new MapBuilder<String, CelVariable>();
        let functions = new MapBuilder<String, ListBuilder<CelOverload>>();
        if (declarations != null) {
          for (let v of declarations.variables) { variables.set(v.name, v); }
          for (let f of declarations.functions) { addOverloads(functions, f); }
        }
        let frozen = new MapBuilder<String, List<CelOverload>>();
        for (let entry of functions.toList()) { frozen.set(entry.key, entry.value.toList()); }
        this.container = container;
        this.variables = variables.toMap();
        this.functions = frozen.toMap();
        this.builtins = builtins;
      }

      public estimate(e: CelExpr, scope: EstimateScope?): Estimate {
        when (e) {
          is CelLiteral -> do {
            let v = e.value;
            let size = valueSize(v).toFloat64();
            let cost = e.cost.toFloat64();
            let items = when (v) {
              is CelList -> largestItem(v.items);
              is CelMap -> maxOf(largestItem(v.keys), largestItem(v.values));
              else -> unboundedFloat;
            };
            new Estimate(cost, cost, size, size, literalType(v), items)
          }
          is CelIdent -> ident(e.name, scope);
          is CelSelect -> if (e.optional && builtins.legacyCostModel) { unsizedOptional(select(e, scope)) } else { select(e, scope) };
          is CelCall -> legacySized(call(e, scope));
          is CelListExpr -> do {
            var min = listCreateCost.toFloat64();
            var max = min;
            var items = 0.0;
            let types = new ListBuilder<CelTypeSpec?>();
            for (let item of e.elements) {
              let x = estimate(item, scope);
              min = plusCost(min, x.minCost);
              max = plusCost(max, x.maxCost);
              items = maxOf(items, x.maxSize);
              types.add(x.type);
            }
            let n = e.elements.length.toFloat64();
            new Estimate(min, max, n, n, CelTypeSpec.listOf(commonType(types.toList())), items)
          }
          is CelMapExpr -> do {
            var min = mapCreateCost.toFloat64();
            var max = min;
            var items = 0.0;
            for (var i = 0; i < e.keys.length; i += 1) {
              let k = estimate(e.keys[i], scope);
              let v = estimate(e.values[i], scope);
              min = plusCost(min, plusCost(k.minCost, v.minCost));
              max = plusCost(max, plusCost(k.maxCost, v.maxCost));
              items = maxOf(items, maxOf(k.maxSize, v.maxSize));
            }
            // Repeated keys make an error, so a map may be smaller.
            new Estimate(min, max, 0.0, e.keys.length.toFloat64(), CelTypeSpec.mapOf(CelTypeSpec.dynType, CelTypeSpec.dynType), items)
          }
          is CelComprehension -> comprehension(e, scope);
          is CelBlock -> block(e, scope);
          is CelStructExpr -> do {
            var min = messageCreateCost.toFloat64();
            var max = min;
            for (let v of e.values) {
              let x = estimate(v, scope);
              min = plusCost(min, x.minCost);
              max = plusCost(max, x.maxCost);
            }
            new Estimate(min, max, 0.0, unboundedFloat, builtins.messageOwner(e.typeName, container)?.type)
          }
          else -> new Estimate(0.0, 0.0, 0.0, 0.0, null);
        }
      }

      private ident(name: String, scope: EstimateScope?): Estimate {
        if (!startsWithText(name, ".")) {
          let local = findLocalEstimate(scope, name);
          if (local != null) {
            return new Estimate(1.0, 1.0, local.minSize, local.maxSize, local.type, local.itemMaxSize, local.pathed);
          }
        }
        let v = lookupVariable(name);
        if (v == null) { return unpathed(sizedBy(null, 1.0, 1.0)); }
        let declared = sizedBy(v.type, 1.0, 1.0);
        let bound = v.maxSize ?? v.type.maxSize;
        if (bound == null && (isScalar(v.type) || networkSize(v.type) != null)) { return withPath(declared); }
        let items = v.itemMaxSize;
        new Estimate(
          1.0, 1.0, 0.0, if (bound == null) { unboundedFloat } else { bound.toFloat64() }, v.type,
          if (items == null) { unboundedFloat } else { items.toFloat64() }, true,
        )
      }

`e`, but with cel-go's cost model version 0 (Kubernetes'), which
sizes an optional only when its value is a scalar, unsized otherwise.

      private legacySized(e: Estimate): Estimate {
        let t = e.type;
        if (
          !builtins.legacyCostModel || t == null || t.isParameter || t.name != optionalTypeName ||
          (t.parameters.length == 1 && isScalar(t.parameters[0]))
        ) {
          return e;
        }
        unsizedOptional(e)
      }

An optional selection's (`a.?f`) estimate, `e` but for its size,
there.

      private unsizedOptional(e: Estimate): Estimate {
        new Estimate(e.minCost, e.maxCost, 0.0, unboundedFloat, e.type, e.itemMaxSize, e.pathed)
      }

`e`, as a declared variable's part.

      private withPath(e: Estimate): Estimate {
        new Estimate(e.minCost, e.maxCost, e.minSize, e.maxSize, e.type, e.itemMaxSize, true)
      }

`e`, which isn't a declared variable's part: with
`unpathedSize` (Kubernetes' environment for a schema's rules), it has
up to that size, as Kubernetes' estimator, which sizes such parts by
the rule's root schema, gives it.

      private unpathed(e: Estimate): Estimate {
        let root = builtins.unpathedSize;
        if (root == null) { e } else { new Estimate(e.minCost, e.maxCost, 0.0, root, e.type) }
      }

An item of what `e` estimates (see `itemOf`), a declared variable's
part if `e` is.

      private item(e: Estimate, which: Int, minCost: Float64, maxCost: Float64): Estimate {
        let found = itemOf(e, which, minCost, maxCost);
        if (e.pathed) { withPath(found) } else { unpathed(found) }
      }

      private lookupVariable(name: String): CelVariable? {
        if (startsWithText(name, ".")) { return variables.get(withoutDot(name)) orelse null; }
        var prefix = container;
        while (prefix != "") {
          let found = variables.get("${prefix}.${name}") orelse null;
          if (found != null) { return found; }
          prefix = parentName(prefix);
        }
        variables.get(name) orelse null
      }

A qualified variable (`a.b.c`) costs 1, as one name. Otherwise a map's
field is one of its values, and an object's has its field's type.

      private select(e: CelSelect, scope: EstimateScope?): Estimate {
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || findLocalEstimate(scope, firstPart(name)) == null)) {
            if (lookupVariable(name) != null || builtins.isType(name)) { return ident(name, scope); }
          }
        }
        let operand = estimate(e.operand, scope);
        let own = if (e.testOnly && builtins.freePresenceTests) { 0.0 } else { 1.0 };
        let min = plusCost(own, operand.minCost);
        let max = plusCost(own, operand.maxCost);
        if (e.testOnly) { return sizedBy(CelTypeSpec.boolType, min, max); }
        let t = operand.type;
        if (t != null && t.fields != null) {
          let field = sizedBy(objectField(t, e.field)?.type, min, max);
          return if (operand.pathed) { withPath(field) } else { unpathed(field) };
        }
        // A map's field isn't sized by its values' type, as Kubernetes'
        // estimator, which sizes them by path, finds no such field.
        let value = sizedBy(elementType(t, 1)?.withMaxSize(null), min, max);
        let found = new Estimate(min, max, minOf(value.minSize, operand.itemMaxSize), minOf(value.maxSize, operand.itemMaxSize), value.type);
        if (operand.pathed) { withPath(found) } else { unpathed(found) }
      }

      private call(e: CelCall, scope: EstimateScope?): Estimate {
        let parts = new ListBuilder<Estimate>();
        let target = e.target;
        if (target != null) { parts.add(estimate(target, scope)); }
        for (let a of e.args) { parts.add(estimate(a, scope)); }
        let args = parts.toList();
        var min = 0.0;
        var max = 0.0;
        for (let a of args) {
          min = plusCost(min, a.minCost);
          max = plusCost(max, a.maxCost);
        }
        let name = e.function;
        if (target == null && args.length == 2 && (name == "_&&_" || name == "_||_")) {
          // The right side may not run.
          return sizedBy(CelTypeSpec.boolType, args[0].minCost, max);
        }
        if (target == null && args.length == 3 && name == "_?_:_") {
          let a = args[1];
          let b = args[2];
          let type = if (a.type != null && b.type != null && sameType(a.type as CelTypeSpec orelse panic(), b.type as CelTypeSpec orelse panic())) { a.type } else { null };
          return new Estimate(
            plusCost(args[0].minCost, minOf(a.minCost, b.minCost)), plusCost(args[0].maxCost, maxOf(a.maxCost, b.maxCost)),
            minOf(a.minSize, b.minSize), maxOf(a.maxSize, b.maxSize), type, maxOf(a.itemMaxSize, b.itemMaxSize),
          );
        }
        let literals = new ListBuilder<CelValue?>();
        if (target != null) { literals.add(literalOf(target)); }
        for (let a of e.args) { literals.add(literalOf(a)); }
        let extension = extensionEstimate(name, args, literals.toList());
        let result = extension ?? callResult(name, args);
        let found = either(hostCost(name, target != null, args.length), if (extension != null) {
          new CostRange(extension.minCost, extension.maxCost)
        } else {
          standardCost(name, args)
        });
        let own = if (found.min > found.max) { fixedCost(1.0) } else { found };
        // An optional's `or` and `orValue` may not run their argument.
        let least = if (target != null && args.length == 2 && (name == "or" || name == "orValue")) { args[0].minCost } else { min };
        new Estimate(plusCost(least, own.min), plusCost(max, own.max), result.minSize, result.maxSize, result.type, result.itemMaxSize, result.pathed)
      }

The first estimate of a call of `name` among the environment's
extensions, Kubernetes' first, or null for the standard library's.

      private extensionEstimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
        if (!builtins.overloads.has(name)) { return null; }
        for (let e of builtins.estimators) {
          let found = e.estimate(name, args, literals);
          if (found != null) { return found; }
        }
        null
      }

What a standard function costs beyond its arguments, by the overloads
the arguments' types allow; nothing more for a function the standard
library doesn't have, so that only the host's costs count.

      private standardCost(name: String, args: List<Estimate>): CostRange {
        if (!builtins.overloads.has(name)) { return new CostRange(unboundedFloat, 0.0); }
        let one = fixedCost(1.0);
        if (args.length == 1) {
          let a = args[0];
          let converts = (name == "bytes" && !isKnownOther(a.type, ["string"])) ||
            (name == "string" && !isKnownOther(a.type, ["bytes"]));
          if (!converts) { return one; }
          let text = new CostRange(factorFloat(a.minSize, traversalFactor), factorFloat(a.maxSize, traversalFactor));
          return if (isKnown(a.type, textNames)) { text } else { either(one, text) };
        }
        if (args.length != 2) { return one; }
        let a = args[0];
        let b = args[1];
        let smallest = new CostRange(
          if (minOf(a.maxSize, b.maxSize) > 0.0) { 1.0 } else { 0.0 },
          factorFloat(minOf(a.maxSize, b.maxSize), traversalFactor),
        );
        when (name) {
          "_+_" -> do {
            let text = new CostRange(
              factorFloat(plusCost(a.minSize, b.minSize), traversalFactor),
              factorFloat(plusCost(a.maxSize, b.maxSize), traversalFactor),
            );
            if (isKnown(a.type, textNames) || isKnown(b.type, textNames)) { return text; }
            if (isKnownOther(a.type, textNames) || isKnownOther(b.type, textNames)) { return one; }
            either(one, text)
          }
          "_==_", "_!=_" -> smallest;
          "_<_", "_<=_", "_>_", "_>=_" -> do {
            if (isKnown(a.type, textNames) || isKnown(b.type, textNames)) { return smallest; }
            if (isKnownOther(a.type, textNames) || isKnownOther(b.type, textNames)) { return one; }
            either(one, smallest)
          }
          "startsWith", "endsWith" -> new CostRange(factorFloat(b.minSize, traversalFactor), factorFloat(b.maxSize, traversalFactor));
          "contains" -> new CostRange(
            timesCost(factorFloat(a.minSize, traversalFactor), factorFloat(b.minSize, traversalFactor)),
            timesCost(factorFloat(a.maxSize, traversalFactor), factorFloat(b.maxSize, traversalFactor)),
          );
          "@in" -> do {
            let list = new CostRange(b.minSize, b.maxSize);
            if (isKnown(b.type, ["list"])) { return list; }
            if (isKnown(b.type, ["map"])) { return one; }
            either(one, list)
          }
          "matches" -> new CostRange(
            timesCost(factorFloat(plusCost(a.minSize, 1.0), traversalFactor), factorFloat(b.minSize, regexFactor)),
            timesCost(factorFloat(plusCost(a.maxSize, 1.0), traversalFactor), factorFloat(b.maxSize, regexFactor)),
          );
          else -> one;
        }
      }

The range of the declared costs of the host's overloads of `name`
that a call like this may use, or an empty range.

      private hostCost(name: String, member: Boolean, arity: Int): CostRange {
        var range = new CostRange(unboundedFloat, 0.0);
        for (let o of functions.get(name) orelse []) {
          if (o.member == member && o.parameters.length == arity) {
            range = either(range, fixedCost(o.cost.toFloat64()));
          }
        }
        range
      }

A call's result: its sizes, from its arguments or its type.

      private callResult(name: String, args: List<Estimate>): Estimate {
        if (args.length == 2) {
          let a = args[0];
          let b = args[1];
          when (name) {
            "_+_" -> do {
              let type = a.type ?? b.type;
              // A sum has no schema's size.
              if (isScalar(type)) { return sizedBy(type?.withMaxSize(null), 0.0, 0.0); }
              return new Estimate(0.0, 0.0, plusCost(a.minSize, b.minSize), plusCost(a.maxSize, b.maxSize), type?.withMaxSize(null), maxOf(a.itemMaxSize, b.itemMaxSize));
            }
            "_[_]" -> return item(a, 1, 0.0, 0.0);
            // Arithmetic on two numbers of a type gives that type.
            "_-_", "_*_", "_/_", "_%_" -> do {
              let type = a.type;
              if (type != null && b.type != null && isKnown(type, ["int", "uint", "double"]) && sameType(type, b.type as CelTypeSpec orelse panic())) {
                return sizedBy(type.withMaxSize(null), 0.0, 0.0);
              }
            }
            else -> do {}
          }
        }
        if (args.length == 1) {
          let a = args[0];
          when (name) {
            "dyn" -> return a;
            "value" -> do {
              let t = a.type;
              if (t != null && !t.isParameter && t.name == optionalTypeName && t.parameters.length == 1) { return sizedBy(t.parameters[0], 0.0, 0.0); }
            }
            "string" -> return if (isKnown(a.type, ["string"])) {
              a
            } else if (isKnown(a.type, ["bytes"])) {
              new Estimate(0.0, 0.0, a.minSize / 4.0, a.maxSize, CelTypeSpec.stringType)
            } else {
              // cel-go doesn't size other conversions' text.
              new Estimate(0.0, 0.0, 0.0, unboundedFloat, CelTypeSpec.stringType)
            };
            "bytes" -> return if (isKnown(a.type, ["bytes"])) {
              a
            } else {
              new Estimate(0.0, 0.0, if (isKnown(a.type, ["string"])) { a.minSize } else { 0.0 }, timesCost(a.maxSize, 4.0), CelTypeSpec.bytesType)
            };
            else -> do {}
          }
        }
        sizedBy(resultType(name), 0.0, 0.0)
      }

The declared result type of function `name`, if its overloads agree,
or null: a host function's from its declaration, the standard
library's from its own.

      private resultType(name: String): CelTypeSpec? {
        let overloads = functions.get(name) orelse (builtins.overloads.get(name) orelse null);
        if (overloads == null || overloads.isEmpty) { return null; }
        let first = overloads[0].result;
        for (let o of overloads) {
          if (!sameType(o.result, first)) { return null; }
        }
        first
      }

The range and the accumulator's start, then the condition and step
for each item, then the result. The macros' accumulators grow by at
most one item a pass, so an accumulator's size is bounded by the
range's (except `transformMapEntry`'s, which may grow by more, and is
estimated as if it didn't; its actual cost is still counted). A pass may stop the loop unless the condition is the literal
`true`, so the least cost counts no passes then.

      private comprehension(e: CelComprehension, scope: EstimateScope?): Estimate {
        let range = estimate(e.iterRange, scope);
        let init = estimate(e.accuInit, scope);
        let accu = new Estimate(0.0, 0.0, init.minSize, maxOf(init.maxSize, range.maxSize), init.type);
        let accuScope = new EstimateScope(e.accuVar, accu, scope);
        let first = item(range, 0, 0.0, 0.0);
        let iterVar2 = e.iterVar2;
        let loopScope = if (iterVar2 == null) {
          new EstimateScope(e.iterVar, first, accuScope)
        } else {
          // A list's index and item, or a map's key and value.
          let t = range.type;
          let listRange = t != null && !t.isParameter && t.name == "list";
          let key = if (listRange) { sizedBy(CelTypeSpec.intType, 0.0, 0.0) } else { first };
          new EstimateScope(iterVar2, item(range, 1, 0.0, 0.0), new EstimateScope(e.iterVar, key, accuScope))
        };
        let condition = estimate(e.loopCondition, loopScope);
        let step = estimate(e.loopStep, loopScope);
        let result = estimate(e.result, accuScope);
        let cond = e.loopCondition;
        let always = when (cond) {
          is CelLiteral -> isBool(cond.value, true);
          else -> false;
        };
        let passesMin = if (always) { range.minSize } else { 0.0 };
        let min = plusCost(plusCost(range.minCost, init.minCost), plusCost(timesCost(passesMin, plusCost(condition.minCost, step.minCost)), result.minCost));
        let max = plusCost(plusCost(range.maxCost, init.maxCost), plusCost(timesCost(range.maxSize, plusCost(condition.maxCost, step.maxCost)), result.maxCost));
        new Estimate(min, max, result.minSize, result.maxSize, result.type, result.itemMaxSize)
      }

A [block](ext-block.temper.md)'s result, and each slot at most once;
a use of a slot costs 1, as a name does.

      private block(e: CelBlock, scope: EstimateScope?): Estimate {
        var slots: EstimateScope? = scope;
        var most = 0.0;
        for (var i = 0; i < e.slots.length; i += 1) {
          let slot = estimate(e.slots[i], slots);
          most = plusCost(most, slot.maxCost);
          slots = new EstimateScope("${slotPrefix}${i.toString()}", slot, slots);
        }
        let result = estimate(e.result, slots);
        new Estimate(result.minCost, plusCost(most, result.maxCost), result.minSize, result.maxSize, result.type, result.itemMaxSize)
      }
    }

A literal's value, or null.

    let literalOf(e: CelExpr): CelValue? {
      when (e) {
        is CelLiteral -> e.value;
        else -> null;
      }
    }

The type of a list's items, or of a map's keys (`which` 0) or values
(1), or null when unknown.

    let elementType(t: CelTypeSpec?, which: Int): CelTypeSpec? {
      if (t == null || t.isParameter) { return null; }
      if (t.name == "list" && t.parameters.length == 1) { return t.parameters[0]; }
      if (t.name == "map" && t.parameters.length == 2) { return t.parameters[which]; }
      null
    }

## Tests

    let costDeclarations = new CelDeclarations([
      new CelVariable("x", CelTypeSpec.intType),
      new CelVariable("s", CelTypeSpec.stringType, 20),
      new CelVariable("t", CelTypeSpec.stringType),
      new CelVariable("xs", CelTypeSpec.listOf(CelTypeSpec.intType), 3),
      new CelVariable("m", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.intType)),
    ]);

    let costVars(): Map<String, CelValue> {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("x", new CelInt(5i64));
      vars.set("s", new CelString("abcdefghij"));
      vars.set("t", new CelString("abc"));
      vars.set("xs", new CelList([new CelInt(1i64), new CelInt(2i64), new CelInt(3i64)]));
      vars.set("m", celMapOf([new CelString("a")], [new CelInt(1i64)]));
      vars.toMap()
    }

What `source` costs with `costVars()`: the least limit it runs within.

    let actualCost(source: String): Int { leastLimit(source, { declarations: costDeclarations, extensions: celGoExtensions() }) }

The least limit `source` runs within in `env`, with `costVars()`.

    let leastLimit(source: String, env: CelEnv): Int {
      var low = 0;
      var high = 1000;
      while (low < high) {
        let mid = (low + high) / 2;
        let limited: CelEnv = { declarations: env.declarations, extensions: env.extensions, costLimit: mid };
        let fits = do {
          CelProgram.compile(source, limited).evaluate(costVars());
          true
        } catch (e) {
          false
        };
        if (fits) { high = mid; } else { low = mid + 1; }
      }
      low
    }

    let estimated(source: String): String {
      let env: CelEnv = { declarations: costDeclarations, extensions: celGoExtensions() };
      (CelProgram.compile(source, env) orelse panic()).estimateCost().toString()
    }

The expectations are cel-go's (v0.30.0): many are its own cases from
`interpreter/runtimecost_test.go`, the rest worked out from its
model.

    test("actual costs") {
      assert(actualCost("'Hello World!'") == 0);
      assert(actualCost("1 + 2") == 1);
      assert(actualCost("[1, 2, 3]") == 10);
      assert(actualCost("{'a': 1, 'b': 2, 'c': 3}") == 30);
      assert(actualCost("[[1], [2]]") == 30);
      assert(actualCost("x + 1") == 2);
      assert(actualCost("[x, x]") == 12);
      assert(actualCost("s + s") == 4);
      assert(actualCost("s.contains('abc')") == 2);
      assert(actualCost("'abcdefg'.contains(t + s)") == 6);
      assert(actualCost("t.startsWith(s)") == 3);
      assert(actualCost("m.a") == 2);
      assert(actualCost("has(m.a)") == 2);
      assert(actualCost("false && x > 1") == 0);
      assert(actualCost("x > 1 || false") == 2);
      assert(actualCost("true ? 1 : 2") == 0);
      assert(actualCost("false ? false : 1 > 3") == 1);
      assert(actualCost("2 in [1, 2, 3]") == 13);
      assert(actualCost("'12345678901234567890' == '123456789012345678901234567890'") == 2);
      assert(actualCost("'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa' == 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'") == 3);
      assert(actualCost("'' == ''") == 0);
      assert(actualCost("xs == [1, 2, 3]") == 12);
      assert(actualCost("size('123')") == 1);
      assert(actualCost("string(1)") == 1);
      assert(actualCost("bytes(s)") == 2);
      assert(actualCost("[1, 2, 3].all(i, true)") == 20);
      assert(actualCost("xs.all(i, i > 0)") == 17);
      assert(actualCost("xs.map(i, i * 2)") == 54);
      assert(actualCost("xs.map(i, [i])") == 81);
      assert(actualCost("xs.filter(i, i > 1)") == 45);
      assert(actualCost("xs.transformMapEntry(i, v, {v: i})") == 134);
      assert(actualCost("'123'.matches('[0-9]')") == 2);
      assert(actualCost("'abcd'.matches('b+')") == 1);
    }

Estimates bound the actual cost, exactly where nothing's in doubt.

    test("estimated costs") {
      assert(estimated("1 + 2") == "1..1");
      assert(estimated("[1, 2, 3]") == "10..10");
      assert(estimated("x + 1") == "2..2");
      assert(estimated("x == 1") == "2..2");
      assert(estimated("s + s") == "2..6");
      assert(estimated("t + t") == "2..unbounded");
      assert(estimated("s.contains('abc')") == "1..3");
      assert(estimated("t.startsWith('ab')") == "2..2");
      assert(estimated("m.a") == "2..2");
      assert(estimated("false && x > 1") == "0..2");
      assert(estimated("2 in [1, 2, 3]") == "13..13");
      assert(estimated("xs == [1, 2, 3]") == "12..12");
      assert(estimated("'abc' == t") == "2..2");
      assert(estimated("xs.all(i, i > 0)") == "2..17");
      assert(estimated("xs.map(i, i * 2)") == "12..54");
      assert(estimated("x > 1 ? s : 'a'") == "2..3");
    }

A variable may bound its items' sizes too (`itemMaxSize`): each
element of a list, and each key and value of a map.

    test("item sizes bound estimates") {
      let env: CelEnv = { declarations: new CelDeclarations([
        new CelVariable("names", CelTypeSpec.listOf(CelTypeSpec.stringType), 4, 8),
        new CelVariable("labels", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.stringType), 2, 10),
      ]) };
      let estimate(source: String): String { (CelProgram.compile(source, env) orelse panic()).estimateCost().toString() }
      assert(estimate("names.exists(n, n.contains('a'))") == "2..26");
      assert(estimate("names[0] + names[1]") == "4..6");
      assert(estimate("labels.all(k, labels[k].contains(k))") == "2..18");
    }

Past the limit, evaluation stops with an error that `||` and `&&`
can't absorb; without a limit, nothing is counted.

    let limitedRun(source: String, limit: Int?): String {
      let env: CelEnv = { declarations: costDeclarations, costLimit: limit, extensions: celGoExtensions() };
      do { CelProgram.compile(source, env).evaluate(costVars()).toString() } catch (e) {
        when (e) { is CelEvaluationError -> "error: ${e.message}"; else -> "other"; }
      }
    }

`evaluateDetails` gives what ran cost, with a limit, its own or the
environment's, the same as the least limit it runs within; with an
error, what ran before it; past the limit, the step that went past
too; and without a limit, nothing.

    let details(source: String, envLimit: Int?, limit: Int?): String {
      let env: CelEnv = { declarations: costDeclarations, costLimit: envLimit, extensions: celGoExtensions() };
      let d = (CelProgram.compile(source, env) orelse panic()).evaluateDetails(costVars(), noImplementations, limit);
      "${d.value?.toString() ?? "-"}, ${d.error?.message ?? "-"}, ${d.actualCost?.toString() ?? "-"}"
    }

    test("evaluation details") {
      for (let source of ["1 + 2", "[1, 2, 3]", "s.contains('abc')", "xs.map(i, [i])", "xs.transformMapEntry(i, v, {v: i})", "m.a"]) {
        assert(details(source, null, CelCostEstimate.unbounded) == details(source, actualCost(source), null));
      }
      assert(details("xs.all(i, i > 0)", null, null) == "true, -, -");
      assert(details("xs.all(i, i > 0)", null, 17) == "true, -, 17");
      assert(details("xs.all(i, i > 0)", 17, null) == "true, -, 17");
      assert(details("xs.all(i, i > 0)", null, 16) == "-, actual cost limit exceeded, 17");
      assert(details("xs.all(i, i > 0)", 100, 16) == "-, actual cost limit exceeded, 17");
      assert(details("xs.map(i, 1 / (i - 2))", null, 100) == "-, division by zero, 44");
      assert(details("1 / 0", null, null) == "-, division by zero, -");
      assert(details("x + 1", null, 0) == "-, actual cost limit exceeded, 1");
    }

    test("cost limits") {
      assert(limitedRun("xs.all(i, i > 0)", 17) == "true");
      assert(limitedRun("xs.all(i, i > 0)", 16) == "error: actual cost limit exceeded");
      assert(limitedRun("xs.all(i, i > 0) || true", 10) == "error: actual cost limit exceeded");
      assert(limitedRun("true || xs.all(i, i > 0)", 10) == "true");
      assert(limitedRun("[1, 2, 3, 4, 5, 6, 7, 8].map(i, [i, i].map(j, j * i))", 50) == "error: actual cost limit exceeded");
      assert(limitedRun("[1, 2, 3, 4, 5, 6, 7, 8].map(i, i * 2).size()", null) == "8");
      assert(limitedRun("xs.map(i, 1 / (i - 2))", 44) == "error: division by zero");
      assert(limitedRun("xs.map(i, 1 / (i - 2))", 43) == "error: actual cost limit exceeded");
      assert(limitedRun("xs.filter(i, 1 / (i - 1) > 0)", 27) == "error: division by zero");
      assert(limitedRun("xs.filter(i, 1 / (i - 1) > 0)", 26) == "error: actual cost limit exceeded");
      assert(limitedRun("xs.transformMapEntry(i, v, {1: i})", 100) == "error: insert failed: key 1 already exists");
      assert(limitedRun("xs.transformMapEntry(i, v, {1: i})", 99) == "error: actual cost limit exceeded");
    }
