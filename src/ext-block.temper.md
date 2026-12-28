# The block extension

cel-go's `cel.@block` (its bindings extension's version 1), which its
optimizer writes to work out shared subexpressions once:
`cel.@block([e0, e1, ...], result)` is `result`, in which `@index0`,
`@index1`, and so on are the values of `e0`, `e1`, and the rest. As
`@` isn't CEL syntax, and Celvet compiles text, blocks are written
with the macros CEL's conformance suite tests them by (cel-go's
test-only ones):

- `cel.block([e0, e1, ...], result)` is a block; its first argument
  must be a list literal.
- `cel.index(n)` is `@indexn`, slot `n`'s value, for a literal
  non-negative int `n`.
- `cel.iterVar(d, u)` and `cel.accuVar(d, u)` are the names `@it:d:u`
  and `@ac:d:u`, which optimizers give comprehension variables, as in
  `[1].exists(cel.iterVar(0, 0), cel.iterVar(0, 0) > 0)`.

As in cel-go, a slot runs only when first used, and at most once each
time its block runs, so an unused slot's error never shows
(`cel.block([1 / 0], true)` is `true`). A slot sees the slots before
it, and the result all of them; an inner block's slots hide an outer
one's with the same indexes. Unlike cel-go, which runs a slot used
before its own place when it's first used, Celvet makes that an
undeclared reference, checked or not, so a slot can never need
itself; and the checker gives each slot its expression's type, where
cel-go's conformance runner declares them all `dyn`.

A slot costs what it does when it first runs, and each use 1, as a
variable does; the block itself costs nothing, as in cel-go, where it
takes the call's place. An estimate counts each slot at most once and
at least not at all, where cel-go's estimates the call: the list, every
slot, and 1.

Without this extension, or with `macros: false`, these are calls of
unknown functions on `cel`.

## The macros

Whether `cel.name` with `n` arguments is one of the macros.

    let isBlockMacro(name: String, n: Int): Boolean {
      (n == 2 && (name == "block" || name == "iterVar" || name == "accuVar")) || (n == 1 && name == "index")
    }

What's wrong with a macro's arguments, as cel-go's runner words it,
or null.

    let blockProblem(name: String, args: List<CelExpr>): MacroProblem? {
      if (name == "block") {
        let slots = args[0];
        let isList = when (slots) {
          is CelListExpr -> true;
          is CelLiteral -> slots.value is CelList;
          else -> false;
        };
        return if (isList) { null } else { new MacroProblem("cel.block requires the first arg to be a list literal", slots.offset) };
      }
      let message = if (name == "index") {
        "cel.index requires a single non-negative int constant arg"
      } else {
        "cel.${name} requires two non-negative int constant args"
      };
      for (let a of args) {
        if (literalIndex(a) == null) { return new MacroProblem(message, a.offset); }
      }
      null
    }

A literal non-negative int's digits, or null.

    let literalIndex(e: CelExpr): String? {
      when (e) {
        is CelLiteral -> do {
          let v = e.value;
          if (v is CelInt && v.value >= 0i64) { v.value.toString() } else { null }
        }
        else -> null;
      }
    }

The expansion, once `blockProblem` finds nothing wrong.

    let blockMacro(offset: Int, name: String, args: List<CelExpr>): CelExpr {
      let first = literalIndex(args[0]) ?? "";
      when (name) {
        "block" -> new CelBlock(offset, blockSlots(args[0]), args[1]);
        "index" -> new CelIdent(offset, "${slotPrefix}${first}");
        else -> do {
          let prefix = if (name == "iterVar") { "@it" } else { "@ac" };
          new CelIdent(offset, "${prefix}:${first}:${literalIndex(args[1]) ?? ""}")
        }
      }
    }

    let slotPrefix = "@index";

A constant list of slots has been folded into one literal; its items
are slots of their own, each costing what building it does.

    let blockSlots(e: CelExpr): List<CelExpr> {
      when (e) {
        is CelListExpr -> e.elements;
        is CelLiteral -> do {
          let v = e.value;
          if (v is CelList) {
            v.items.map { (item: CelValue): CelExpr => new CelLiteral(e.offset, item, literalCost(item)) }
          } else { [] }
        }
        else -> [];
      }
    }

    let literalCost(v: CelValue): Int {
      when (v) {
        is CelList -> do {
          var sum = listCreateCost;
          for (let item of v.items) { sum += literalCost(item); }
          sum
        }
        is CelMap -> do {
          var sum = mapCreateCost;
          for (let k of v.keys) { sum += literalCost(k); }
          for (let x of v.values) { sum += literalCost(x); }
          sum
        }
        else -> 0;
      }
    }

The slot a name is, as `@index7` is 7, or -1.

    let slotIndex(name: String): Int {
      if (!startsWithText(name, slotPrefix)) { return -1; }
      var value = 0;
      var digits = 0;
      for (let c of codePoints(name)) {
        digits += 1;
        if (digits <= 6) { continue; }
        let d = c - char'0';
        if (d < 0 || d > 9 || digits > 15) { return -1; }
        value = value * 10 + d;
      }
      if (digits > 6) { value } else { -1 }
    }

## The extension

An [extension object](extensions.temper.md), which `blockExtension()`
gives.

    export let blockExtension(): CelExtension { new BlockExtension() }

    class BlockExtension extends Extension {
      public get name(): String { "block" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public get hasMacros(): Boolean { true }

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError {
        if (namespaceOf(target) != "cel" || !isBlockMacro(name, args.length)) { return null; }
        let problem = blockProblem(name, args);
        if (problem != null) { throw parser.failAt(problem.message, problem.offset); }
        try parser.rise(if (name == "block") { below } else { 0 }, target.offset);
        blockMacro(target.offset, name, args)
      }
    }

## Tests

Beside the conformance suite's `block_ext` cases.

    test("cel.block") {
      assert(run("cel.block([1, cel.index(0) + 1], cel.index(1) * 10)") == "20");
      assert(run("cel.block([[1, 2]], size(cel.index(0)))") == "2");
      assert(run("cel.block([{'a': [1]}], cel.index(0).a)") == "[1]");
      assert(run("cel.block([], 1)") == "1");
      // Slots run only when used, once.
      assert(run("cel.block([1 / 0, 2], cel.index(1))") == "2");
      assert(run("cel.block([1 / 0], cel.index(0) == 1 || true)") == "true");
      assert(run("cel.block([1 / 0], cel.index(0))") == "error(division by zero)");
      // A slot sees only those before it.
      assert(run("cel.block([cel.index(1), 2], cel.index(0))") == "error(undeclared reference to '@index1' (in container ''))");
      assert(run("cel.block([1], cel.index(1))") == "error(undeclared reference to '@index1' (in container ''))");
      // An inner block's slots hide an outer one's, but not past their count.
      assert(run("cel.block([1, 2], cel.block([10], cel.index(0) + cel.index(1)))") == "12");
      // In a comprehension, a block runs on every pass, and a slot used
      // there runs in its block's scope.
      assert(run("[1, 2].map(x, cel.block([x * 10], cel.index(0) + cel.index(0)))") == "[20, 40]");
      assert(run("cel.block([[1, 2], size(cel.index(0))], cel.index(0).map(x, x + cel.index(1)))") == "[3, 4]");
      assert(run("[1, 2].map(cel.iterVar(0, 0), cel.iterVar(0, 0) * 2)") == "[2, 4]");
      assert(run("[1, 2].exists(cel.iterVar(0, 0), cel.iterVar(0, 0) == cel.iterVar(0, 1))") == "error(undeclared reference to '@it:0:1' (in container ''))");
    }

    test("cel.block syntax") {
      assert(run("cel.block(xs, 1)") == "syntax error at 10: cel.block requires the first arg to be a list literal");
      assert(run("cel.index(-1)") == "syntax error at 10: cel.index requires a single non-negative int constant arg");
      assert(run("cel.index(1u)") == "syntax error at 10: cel.index requires a single non-negative int constant arg");
      assert(run("cel.iterVar(0, x)") == "syntax error at 15: cel.iterVar requires two non-negative int constant args");
      assert(run("cel.accuVar(0.0, 1)") == "syntax error at 12: cel.accuVar requires two non-negative int constant args");
      assert(runIn("cel.block([1], cel.index(0))", extensionsEnv([])) == "error(undeclared reference to 'cel' (in container ''))");
      assert(runIn("cel.block([1], cel.index(0))", extensionsEnv(["block"])) == "1");
      let plain = CelProgram.compile("cel.index(0)", { macros: false }) orelse panic();
      assert(outcome(plain, noVars) == "error(undeclared reference to 'cel' (in container ''))");
    }

Checked, each slot has its own expression's type.

    test("cel.block types") {
      assert(checked("cel.block([1, 'a'], cel.index(0))") == "int");
      assert(checked("cel.block([[1], cel.index(0)[0]], cel.index(1))") == "int");
      assert(checked("cel.block([[]], cel.index(0))") == "list(dyn)");
      assert(checked("cel.block(['a'], cel.index(0) + 1)") == "1:31: found no matching overload for '_+_' applied to '(string, int)'");
      assert(checked("cel.block([cel.index(0)], 1)") == "1:12: undeclared reference to '@index0' (in container '')");
    }

A slot costs what it does when it first runs, and each use 1, as a
variable does; the block itself nothing. The estimate counts each slot
at most once, and at least not at all.

    test("cel.block costs") {
      assert(actualCost("cel.block([x + 1], cel.index(0) + cel.index(0))") == 5);
      assert(actualCost("cel.block([x + 1, [1, 2]], 3)") == 0);
      assert(actualCost("cel.block([[1, 2]], cel.index(0))") == 11);
      assert(actualCost("[1, 2].map(i, cel.block([x * i], cel.index(0)))") == 53);
      assert(estimated("cel.block([x + 1], cel.index(0) + cel.index(0))") == "3..5");
      assert(estimated("cel.block([s + s], size(cel.index(0)))") == "2..8");
    }
