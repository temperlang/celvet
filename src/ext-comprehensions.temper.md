# The two-variable comprehensions extension

cel-go's two-variable comprehensions (`ext.TwoVarComprehensions()`,
the suite's `macros2`): macros like `all` and `exists` whose
predicate sees two variables, an index and its item over a list, or a
key and its value over a map.

- `e.all(i, v, p)`, `e.exists(i, v, p)`, and `e.existsOne(i, v, p)`
  (or `exists_one`), as their one-variable forms: `all` and `exists`
  stop early, as `&&` and `||` do, and `existsOne` doesn't.
- `e.transformList(i, v, t)` is the list of each `t`, and
  `e.transformList(i, v, p, t)` of each `t` where `p` holds.
- `e.transformMap(i, v, t)` is a map from each key (or index) to its
  `t`, and `e.transformMap(i, v, p, t)` the same where `p` holds.
- `e.transformMapEntry(i, v, m)` is the map of every entry of every
  map `m` (`{v: i}` reverses a map); a key that two give, by CEL's
  `==` (so `1` and `1u` are one key), is an error, `insert failed: key
  1u already exists` (the key as CEL text).

The two variables must be simple names, and not the same one. With
`macros: false`, or without this extension, these are calls of
unknown functions (or of `all` and the rest with three arguments).

They expand as in cel-go, to a comprehension with a second variable,
and the transforms to the internal `cel.@mapInsert(m, k, v)` (`m` with
`k` set to `v`) and `cel.@mapInsert(m, n)` (`m` with `n`'s entries).
The [planner](plan.temper.md#the-planner) has these maps, like the
list macros' lists, built in place, not copied at each insert. Left
out: cel-go's check that a
variable isn't named `__result__`, its old accumulator's name, since
Celvet's accumulator is `@result`, a name no expression can write.

## The extension

An [extension object](extensions.temper.md), which `comprehensionsExtension()`
gives.

    export let comprehensionsExtension(): CelExtension { new ComprehensionsExtension() }

    class ComprehensionsExtension extends Extension {
      public get name(): String { "comprehensions" }
      public functions(): List<CelFunction> { comprehensionsFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addComprehensionsCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { comprehensionsFunction(code, name, args) }
      public get hasMacros(): Boolean { true }

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError {
        let n = args.length;
        if (!isTwoVarMacro(name, n)) { return null; }
        try parser.rise(below + 3, offset);
        let x = try parser.macroVariable(args[0], offset);
        let y = try parser.macroVariable(args[1], offset);
        if (x == y) { throw parser.failAt("duplicate variable name: ${x}", offset); }
        twoVarMacro(offset, target, name, x, y, args.slice(2, n))
      }
    }

## The macros

The expansion of `target.name(x, y, args...)` with `args` after the
two variables, or null when `name` with that many arguments isn't one
of these macros. The extension object checks the variables and the
height.

    let isTwoVarMacro(name: String, n: Int): Boolean {
      (n == 3 && (name == "all" || name == "exists" || name == "existsOne" || name == "exists_one")) ||
        ((n == 3 || n == 4) && (name == "transformList" || name == "transformMap" || name == "transformMapEntry"))
    }

    let twoVarMacro(offset: Int, target: CelExpr, name: String, x: String, y: String, args: List<CelExpr>): CelExpr {
      let result = new CelIdent(offset, twoVarAccu);
      let always = new CelLiteral(offset, celTrue);
      let n = args.length;
      when (name) {
        "all" -> twoVarComprehension(
          offset, target, x, y, new CelLiteral(offset, celTrue),
          twoVarCall(offset, "@not_strictly_false", [result]),
          twoVarCall(offset, "_&&_", [result, args[0]]),
          result,
        );
        "exists" -> twoVarComprehension(
          offset, target, x, y, new CelLiteral(offset, celFalse),
          twoVarCall(offset, "@not_strictly_false", [twoVarCall(offset, "!_", [result])]),
          twoVarCall(offset, "_||_", [result, args[0]]),
          result,
        );
        "existsOne", "exists_one" -> do {
          let one = new CelLiteral(offset, new CelInt(1i64));
          twoVarComprehension(
            offset, target, x, y, new CelLiteral(offset, new CelInt(0i64)), always,
            twoVarCall(offset, "_?_:_", [args[0], twoVarCall(offset, "_+_", [result, one]), result]),
            twoVarCall(offset, "_==_", [result, one]),
          )
        }
        else -> do {
          let transform = args[n - 1];
          let init = if (name == "transformList") { listExpr(offset, []) } else { mapExpr(offset, [], []) };
          let add = when (name) {
            "transformList" -> twoVarCall(offset, "_+_", [result, listExpr(offset, [transform])]);
            "transformMap" -> twoVarCall(offset, mapInsert, [result, new CelIdent(offset, x), transform]);
            else -> twoVarCall(offset, mapInsert, [result, transform]);
          };
          let step = if (n == 2) { twoVarCall(offset, "_?_:_", [args[0], add, result]) } else { add };
          twoVarComprehension(offset, target, x, y, init, always, step, result)
        }
      }
    }

The accumulator, as the one-variable macros name it: a name no
expression can write.

    let twoVarAccu = "@result";

    let twoVarCall(offset: Int, function: String, args: List<CelExpr>): CelExpr {
      new CelCall(offset, null, function, args)
    }

    let twoVarComprehension(
      offset: Int, target: CelExpr, x: String, y: String,
      init: CelExpr, condition: CelExpr, step: CelExpr, result: CelExpr,
    ): CelExpr {
      new CelComprehension(offset, x, target, twoVarAccu, init, condition, step, result, y)
    }

    let mapInsert = "cel.@mapInsert";

## Functions

`cel.@mapInsert`, whose arguments are never errors.

    let comprehensionsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (code != fnMapInsert || n < 2 || !(args[0] is CelMap)) { return noOverload(name, args); }
      let m = args[0] as CelMap orelse panic();
      let b = args[1];
      if (n == 3) { return inserted(m, [b], [args[2]]); }
      if (n == 2 && b is CelMap) { return inserted(m, b.keys, b.values); }
      noOverload(name, args)
    }

    let inserted(m: CelMap, keys: List<CelValue>, values: List<CelValue>): CelValue {
      for (let k of keys) {
        if (m.lookup(k) != null) { return new CelError("insert failed: key ${celText(k)} already exists"); }
      }
      let allKeys = new ListBuilder<CelValue>();
      allKeys.addAll(m.keys);
      allKeys.addAll(keys);
      let allValues = new ListBuilder<CelValue>();
      allValues.addAll(m.values);
      allValues.addAll(values);
      celMapOf(allKeys.toList(), allValues.toList())
    }

The code of the extension's function, which the
[planner](plan.temper.md) looks up by name.

    let fnMapInsert = 600;

    let addComprehensionsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set(mapInsert, fnMapInsert);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.

    let comprehensionsFunctions(): List<CelFunction> {
      [
        fun(mapInsert, [
          ov("@mapInsert_map_key_value", [mapOfAB, tA, tB], mapOfAB),
          ov("@mapInsert_map_map", [mapOfAB, mapOfAB], mapOfAB),
        ]),
      ]
    }

## Tests

Beside the conformance suite's `macros2` cases, which have no
`transformMapEntry`: cel-go's examples, repeated keys, names, types,
costs, and the extension turned off.

    test("two-variable comprehensions") {
      assert(run("[1, 2, 3].all(i, j, i < j)") == "true");
      assert(run("{'hello': 'world', 'taco': 'taco'}.all(k, v, k != v)") == "false");
      assert(run("{'h': ['hello', 'hi'], 'j': ['joke', 'jog']}.all(k, vals, vals.all(v, v.startsWith(k)))") == "true");
      assert(run("{'greeting': 'hello', 'farewell': 'goodbye'}.exists(k, v, k.startsWith('good') || v.endsWith('bye'))") == "true");
      assert(run("[1, 2, 1, 3, 1, 4].existsOne(i, v, i == 1 || v == 1)") == "false");
      assert(run("[1, 1, 2, 2, 3, 3].exists_one(i, v, i == 2 && v == 2)") == "true");
      assert(run("{'i': 0, 'j': 1, 'k': 2}.existsOne(i, v, i == 'l' || v == 1)") == "true");
      assert(run("[1, 2, 3].transformList(i, v, (i * v) + v)") == "[1, 4, 9]");
      assert(run("[1, 2, 3].transformList(i, v, i % 2 == 0, (i * v) + v)") == "[1, 9]");
      assert(run("{'greeting': 'hello', 'farewell': 'goodbye'}.transformList(k, _, k)") == "[\"greeting\", \"farewell\"]");
      assert(run("{'greeting': 'hello', 'farewell': 'goodbye'}.transformList(_, v, v)") == "[\"hello\", \"goodbye\"]");
      assert(run("[1, 2, 3].transformMap(i, v, (i * v) + v)") == "{0: 1, 1: 4, 2: 9}");
      assert(run("[1, 2, 3].transformMap(i, v, i % 2 == 0, (i * v) + v)") == "{0: 1, 2: 9}");
      assert(run("{'greeting': 'hello'}.transformMap(k, v, v + '!')") == "{\"greeting\": \"hello!\"}");
    }

    test("transformMapEntry") {
      assert(run("{'greeting': 'hello'}.transformMapEntry(k, v, {v: k})") == "{\"hello\": \"greeting\"}");
      assert(run("[1, 2, 3].transformMapEntry(i, v, {v: i})") == "{1: 0, 2: 1, 3: 2}");
      assert(run("[1, 2, 3].transformMapEntry(i, v, v > 1, {v: i, -v: i})") == "{2: 1, -2: 1, 3: 2, -3: 2}");
      assert(run("[1, 2].transformMapEntry(i, v, {})") == "{}");
      assert(run("{'greeting': 'aloha', 'farewell': 'aloha'}.transformMapEntry(k, v, {v: k})") == "error(insert failed: key \"aloha\" already exists)");
      assert(run("[1, 1u].transformMapEntry(i, v, {v: i})") == "error(insert failed: key 1u already exists)");
      assert(run("[1].transformMapEntry(i, v, v)") == "error(found no matching overload for 'cel.@mapInsert' applied to '(map, int)')");
      assert(run("[1.5].transformMapEntry(i, v, {v: i})") == "error(unsupported key type)");
    }

    test("two-variable names") {
      assert(run("[1].all(x, x, true)") == "syntax error at 3: duplicate variable name: x");
      assert(run("[1].all(x.y, v, true)") == "syntax error at 3: argument must be a simple name");
      assert(run("[1].transformList(i, 2, i)") == "syntax error at 3: argument must be a simple name");
      assert(run("[[1]].all(i, v, v.all(i, i == 1))") == "true");
      assert(run("[5].all(i, v, [i, v] == [0, 5])") == "true");
      assert(run("[1, 2].map(x, [3].transformList(i, v, x + v))") == "[[4], [5]]");
    }

    test("checked two-variable comprehensions") {
      assert(checked("[1, 2].all(i, v, i < v)") == "bool");
      assert(checked("['a'].transformList(i, v, v + string(i))") == "list(string)");
      assert(checked("{'a': 1}.transformList(k, v, k)") == "list(string)");
      assert(checked("[1.5].transformMap(i, v, v * 2.0)") == "map(int, double)");
      assert(checked("{'a': 1}.transformMap(k, v, v > 0, [v])") == "map(string, list(int))");
      assert(checked("{'a': 1}.transformMapEntry(k, v, {v: k})") == "map(int, string)");
      assert(checked("dyn([1]).transformList(i, v, i)") == "list(dyn)");
      assert(checked("[1].existsOne(i, v, v)") == checked("[1].exists_one(v, v)"));
    }

    test("two-variable costs") {
      assert(actualCost("xs.all(i, v, v > 0)") == actualCost("xs.all(v, v > 0)"));
      assert(actualCost("xs.exists(i, v, v < 0)") == actualCost("xs.exists(v, v < 0)"));
      assert(actualCost("xs.transformList(i, v, v)") == actualCost("xs.map(v, v)"));
      assert(estimated("xs.all(i, v, v > 0)") == estimated("xs.all(v, v > 0)"));
      assert(estimated("xs.transformList(i, v, v)") == estimated("xs.map(v, v)"));
      // m 1, {} 30, one insert of v + 1 5 (call, @result, k, v, +), the result 1.
      assert(actualCost("m.transformMap(k, v, v + 1)") == 37);
    }

    test("two-variable comprehensions turned off") {
      let none = extensionsEnv([]);
      assert(runIn("[1].all(i, v, true)", none) == "error(undeclared reference to 'i' (in container ''))");
      assert(runIn("[1].transformList(i, v, v)", none) == "error(undeclared reference to 'i' (in container ''))");
      assert(runIn("[1].all(v, true)", none) == "true");
      assert(runIn("[1].transformList(i, v, v)", extensionsEnv(["comprehensions"])) == "[1]");
    }
