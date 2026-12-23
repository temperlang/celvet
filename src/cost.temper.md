# Cost

What evaluating a program costs, in cost units, by
[Celvet's own model](../docs/checker-design.md#cost) (decision 4): the
same expression and inputs cost the same in every language. Before a
program runs, `estimateCost()` gives the least and most it may cost;
while it runs, with a `costLimit` in its environment, evaluation stops
with a `CelEvaluationError`, "actual cost limit exceeded", once past
it, so an untrusted expression can't run long.

## The model

- A literal costs nothing: constant lists and maps are built once, as
  the program compiles.
- A name, a field selection (`has()` too), and a call cost 1 each.
  Operators are calls (`_+_`, `_[_]`, `_&&_`, `_?_:_`), as are the
  host's functions; a list or map literal built as it runs costs 1.
- Some calls cost more by the size of what they traverse or make,
  sizes in code points, bytes, items, or entries: `+` on strings,
  bytes, or lists a tenth of the result's size, `contains`,
  `startsWith`, and `endsWith` a tenth of both sizes together, `in` on
  a list a tenth of the list's, and `matches` a quarter of the
  string's size times the pattern's. Each rounds up.
- A comprehension (the macros) costs its parts as they run: the range,
  then the condition and step on every pass, then the result.

Only what runs is counted: `false && x` doesn't cost `x`.

    let costUnbounded = 2147483647;

    let costExceeded = new CelError("actual cost limit exceeded");

What a call costs beyond its 1, from its arguments and result.

    let extraCost(name: String, args: List<CelValue>, result: CelValue): Int {
      if (args.length != 2) { return 0; }
      when (name) {
        "_+_" -> ceilDiv(valueSize(result).toFloat64(), 10.0);
        "contains", "startsWith", "endsWith" -> ceilDiv((valueSize(args[0]) + valueSize(args[1])).toFloat64(), 10.0);
        "@in" -> if (args[1] is CelList) { ceilDiv(valueSize(args[1]).toFloat64(), 10.0) } else { 0 };
        "matches" -> ceilDiv(valueSize(args[0]).toFloat64() * valueSize(args[1]).toFloat64(), 4.0);
        else -> 0;
      }
    }

A value's size: a string's in code points, bytes', lists', and maps'
in elements, and 0 for anything else.

    let valueSize(v: CelValue): Int {
      when (v) {
        is CelString -> v.value.countBetween(String.begin, v.value.end);
        is CelBytes -> v.bytes.length;
        is CelList -> v.items.length;
        is CelMap -> v.length;
        else -> 0;
      }
    }

`x / d` rounded up, at most `costUnbounded`, which stays unbounded.

    let ceilDiv(x: Float64, d: Float64): Int { ceilDivFloat(x, d).toInt32Unsafe() }

    let unboundedFloat = 2147483647.0;

    let saturate(x: Float64): Float64 { if (x >= unboundedFloat) { unboundedFloat } else { x } }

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

Sizes come from the declarations: a variable of a type without size
(`int`, `bool`) has none, and one of a string, bytes, list, or map
type, or `dyn`, has up to its declared `maxSize`, or any size without
one. Items of a list, and values of a map, have any size unless their
declared type has none. Results take sizes from their arguments
(`a + b`) or their types (`size(x)` has none).

A partial estimate: the range of costs, and of sizes, of an expression,
with its static type where the estimate knows it. Every number is
saturated at `unboundedFloat`.

    class Estimate(
      public minCost: Float64,
      public maxCost: Float64,
      public minSize: Float64,
      public maxSize: Float64,
      public type: CelTypeSpec?,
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

The size range of a value of type `t`: none for types without size,
any for the rest, and for an unknown type.

    let sizedBy(t: CelTypeSpec?, minCost: Float64, maxCost: Float64): Estimate {
      let unsized = t != null && !t.isParameter &&
        (isOneOf(t.name, ["bool", "int", "uint", "double", "null_type", "type"]) || isOpaque(t));
      new Estimate(minCost, maxCost, 0.0, if (unsized) { 0.0 } else { unboundedFloat }, t)
    }

    let estimateOf(expr: CelExpr, container: String, declarations: CelDeclarations?): CelCostEstimate {
      let e = new Estimator(container, declarations).estimate(expr, null);
      new CelCostEstimate(e.minCost.toInt32Unsafe(), e.maxCost.toInt32Unsafe())
    }

    class Estimator {
      private container: String;
      private variables: Map<String, CelVariable>;
      private functions: Map<String, List<CelOverload>>;

      public constructor(container: String, declarations: CelDeclarations?) {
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
      }

      public estimate(e: CelExpr, scope: EstimateScope?): Estimate {
        when (e) {
          is CelLiteral -> do {
            let size = valueSize(e.value).toFloat64();
            new Estimate(0.0, 0.0, size, size, null)
          }
          is CelIdent -> ident(e.name, scope);
          is CelSelect -> select(e, scope);
          is CelCall -> call(e, scope);
          is CelListExpr -> do {
            var min = 1.0;
            var max = 1.0;
            for (let item of e.elements) {
              let x = estimate(item, scope);
              min = plusCost(min, x.minCost);
              max = plusCost(max, x.maxCost);
            }
            let n = e.elements.length.toFloat64();
            new Estimate(min, max, n, n, null)
          }
          is CelMapExpr -> do {
            var min = 1.0;
            var max = 1.0;
            for (var i = 0; i < e.keys.length; i += 1) {
              let k = estimate(e.keys[i], scope);
              let v = estimate(e.values[i], scope);
              min = plusCost(min, plusCost(k.minCost, v.minCost));
              max = plusCost(max, plusCost(k.maxCost, v.maxCost));
            }
            // Repeated keys make an error, so a map may be smaller.
            new Estimate(min, max, 0.0, e.keys.length.toFloat64(), null)
          }
          is CelComprehension -> comprehension(e, scope);
          else -> new Estimate(0.0, 0.0, 0.0, 0.0, null);
        }
      }

      private ident(name: String, scope: EstimateScope?): Estimate {
        if (!startsWithText(name, ".")) {
          let local = findLocalEstimate(scope, name);
          if (local != null) {
            return new Estimate(1.0, 1.0, local.minSize, local.maxSize, local.type);
          }
        }
        let v = lookupVariable(name);
        if (v == null) { return sizedBy(null, 1.0, 1.0); }
        let declared = sizedBy(v.type, 1.0, 1.0);
        let bound = v.maxSize;
        let max = if (bound == null || declared.maxSize == 0.0) { declared.maxSize } else { bound.toFloat64() };
        new Estimate(1.0, 1.0, 0.0, max, v.type)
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
field has its value type.

      private select(e: CelSelect, scope: EstimateScope?): Estimate {
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || findLocalEstimate(scope, firstPart(name)) == null)) {
            if (lookupVariable(name) != null) { return ident(name, scope); }
          }
        }
        let operand = estimate(e.operand, scope);
        let min = plusCost(1.0, operand.minCost);
        let max = plusCost(1.0, operand.maxCost);
        if (e.testOnly) { return sizedBy(CelTypeSpec.boolType, min, max); }
        sizedBy(elementType(operand.type, 1), min, max)
      }

      private call(e: CelCall, scope: EstimateScope?): Estimate {
        let parts = new ListBuilder<Estimate>();
        let target = e.target;
        if (target != null) { parts.add(estimate(target, scope)); }
        for (let a of e.args) { parts.add(estimate(a, scope)); }
        let args = parts.toList();
        var min = 1.0;
        var max = 1.0;
        for (let a of args) {
          min = plusCost(min, a.minCost);
          max = plusCost(max, a.maxCost);
        }
        let name = e.function;
        if (target == null && args.length == 2 && (name == "_&&_" || name == "_||_")) {
          // The right side may not run.
          return sizedBy(CelTypeSpec.boolType, plusCost(1.0, args[0].minCost), max);
        }
        if (target == null && args.length == 3 && name == "_?_:_") {
          let a = args[1];
          let b = args[2];
          let c = plusCost(1.0, args[0].minCost);
          let cMax = plusCost(1.0, args[0].maxCost);
          let type = if (a.type != null && b.type != null && sameType(a.type as CelTypeSpec orelse panic(), b.type as CelTypeSpec orelse panic())) { a.type } else { null };
          return new Estimate(
            plusCost(c, minOf(a.minCost, b.minCost)), plusCost(cMax, maxOf(a.maxCost, b.maxCost)),
            minOf(a.minSize, b.minSize), maxOf(a.maxSize, b.maxSize), type,
          );
        }
        if (args.length == 2) {
          let a = args[0];
          let b = args[1];
          when (name) {
            "_+_" -> do {
              let minSize = plusCost(a.minSize, b.minSize);
              let maxSize = plusCost(a.maxSize, b.maxSize);
              let type = if (a.type != null && a.maxSize > 0.0) { a.type } else { b.type };
              return new Estimate(
                plusCost(min, ceilDivFloat(minSize, 10.0)), plusCost(max, ceilDivFloat(maxSize, 10.0)),
                minSize, maxSize, type,
              );
            }
            "contains", "startsWith", "endsWith" -> return sizedBy(
              CelTypeSpec.boolType,
              plusCost(min, ceilDivFloat(plusCost(a.minSize, b.minSize), 10.0)),
              plusCost(max, ceilDivFloat(plusCost(a.maxSize, b.maxSize), 10.0)),
            );
            "@in" -> do {
              let isList = b.type == null || (b.type as CelTypeSpec orelse panic()).name != "map";
              let extraMin = if (isList && b.type != null) { ceilDivFloat(b.minSize, 10.0) } else { 0.0 };
              let extraMax = if (isList) { ceilDivFloat(b.maxSize, 10.0) } else { 0.0 };
              return sizedBy(CelTypeSpec.boolType, plusCost(min, extraMin), plusCost(max, extraMax));
            }
            "matches" -> return sizedBy(
              CelTypeSpec.boolType,
              plusCost(min, ceilDivFloat(timesCost(a.minSize, b.minSize), 4.0)),
              plusCost(max, ceilDivFloat(timesCost(a.maxSize, b.maxSize), 4.0)),
            );
            "_[_]" -> return sizedBy(elementType(a.type, 1), min, max);
            else -> do {}
          }
        }
        if (args.length == 1 && (name == "dyn" || name == "string" || name == "bytes")) {
          let a = args[0];
          let maxSize = if (name == "dyn" || a.maxSize > 0.0) { a.maxSize } else { 24.0 };
          return new Estimate(min, max, if (name == "dyn") { a.minSize } else { 0.0 }, maxSize, if (name == "dyn") { a.type } else { null });
        }
        sizedBy(resultType(name), min, max)
      }

The declared result type of function `name`, if its overloads agree,
or null: a host function's from its declaration, the standard
library's from its own.

      private resultType(name: String): CelTypeSpec? {
        let overloads = functions.get(name) orelse (standardOverloads.get(name) orelse null);
        if (overloads == null || overloads.isEmpty) { return null; }
        let first = overloads[0].result;
        for (let o of overloads) {
          if (!sameType(o.result, first)) { return null; }
        }
        first
      }

The range, then the condition and step for each item, then the
result. The macros' accumulators grow by at most one item a pass, so
an accumulator's size is bounded by the range's. A pass may stop the
loop unless the condition is the literal `true`, so the least cost
counts no passes then.

      private comprehension(e: CelComprehension, scope: EstimateScope?): Estimate {
        let range = estimate(e.iterRange, scope);
        let init = estimate(e.accuInit, scope);
        let accu = new Estimate(0.0, 0.0, init.minSize, maxOf(init.maxSize, range.maxSize), init.type);
        let accuScope = new EstimateScope(e.accuVar, accu, scope);
        let item = sizedBy(elementType(range.type, 0), 0.0, 0.0);
        let loopScope = new EstimateScope(e.iterVar, item, accuScope);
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
        new Estimate(min, max, result.minSize, result.maxSize, result.type)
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

    let ceilDivFloat(x: Float64, d: Float64): Float64 {
      if (x >= unboundedFloat) { unboundedFloat } else { saturate(((x + d - 1.0) / d).floor()) }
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

    let actualCost(source: String): Int {
      var low = 0;
      var high = 1000;
      while (low < high) {
        let mid = (low + high) / 2;
        let env: CelEnv = { declarations: costDeclarations, costLimit: mid };
        let fits = do {
          CelProgram.compile(source, env).evaluate(costVars());
          true
        } catch (e) {
          false
        };
        if (fits) { high = mid; } else { low = mid + 1; }
      }
      low
    }

    let estimated(source: String): String {
      let env: CelEnv = { declarations: costDeclarations };
      (CelProgram.compile(source, env) orelse panic()).estimateCost().toString()
    }

    test("actual costs") {
      assert(actualCost("1 + 2") == 1);
      assert(actualCost("[1, 2, 3]") == 0);
      assert(actualCost("x + 1") == 2);
      assert(actualCost("[x, x]") == 3);
      assert(actualCost("s + s") == 5);
      assert(actualCost("s.contains('abc')") == 4);
      assert(actualCost("m.a") == 2);
      assert(actualCost("false && x > 1") == 1);
      assert(actualCost("x > 1 || false") == 3);
      assert(actualCost("xs.all(i, i > 0)") == 20);
      assert(actualCost("xs.map(i, i * 2)") == 20);
      assert(actualCost("'abcd'.matches('b+')") == 3);
    }

Estimates bound the actual cost, exactly where nothing's in doubt.

    test("estimated costs") {
      assert(estimated("1 + 2") == "1..1");
      assert(estimated("x + 1") == "2..2");
      assert(estimated("s + s") == "3..7");
      assert(estimated("t + t") == "3..unbounded");
      assert(estimated("s.contains('abc')") == "3..5");
      assert(estimated("m.a") == "2..2");
      assert(estimated("false && x > 1") == "1..3");
      assert(estimated("xs.all(i, i > 0)") == "2..20");
      assert(estimated("xs.map(i, i * 2)") == "2..20");
      assert(estimated("x > 1 ? s : 'a'") == "3..4");
    }

Past the limit, evaluation stops with an error that `||` and `&&`
can't absorb; without a limit, nothing is counted.

    let limitedRun(source: String, limit: Int?): String {
      let env: CelEnv = { declarations: costDeclarations, costLimit: limit };
      do { CelProgram.compile(source, env).evaluate(costVars()).toString() } catch (e) {
        when (e) { is CelEvaluationError -> "error: ${e.message}"; else -> "other"; }
      }
    }

    test("cost limits") {
      assert(limitedRun("xs.all(i, i > 0)", 20) == "true");
      assert(limitedRun("xs.all(i, i > 0)", 19) == "error: actual cost limit exceeded");
      assert(limitedRun("xs.all(i, i > 0) || true", 10) == "error: actual cost limit exceeded");
      assert(limitedRun("true || xs.all(i, i > 0)", 10) == "true");
      assert(limitedRun("[1, 2, 3, 4, 5, 6, 7, 8].map(i, [i, i].map(j, j * i))", 50) == "error: actual cost limit exceeded");
      assert(limitedRun("[1, 2, 3, 4, 5, 6, 7, 8].map(i, i * 2).size()", null) == "8");
    }
