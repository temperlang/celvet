# Planning

A program's tree, planned once as it compiles, so that evaluating it
decides as little as it can: names are resolved to comprehension
variables, by how far out they are, or to the program variables they
may be, in the order the container gives them; calls to the logical
operators, the conditional, and the macros' `@not_strictly_false`
are nodes of their own; every other call has its function's code,
its host overloads, and a literal pattern compiled, for `matches` or
the regex extension. The
[evaluator](eval.temper.md#the-evaluator) runs the plan.

    sealed interface Plan {}

A constant, and what building it costs (a folded list or map literal).

    class PConst(public value: CelValue, public cost: Int) extends Plan {}

A comprehension variable, `depth` scopes out from the innermost.

    class PLocal(public depth: Int) extends Plan {}

A program variable: the first of `names` that's set, or else, when
`bare` is a type's name like `int`, that type.

    class PGlobal(public names: List<String>, public bare: String, public isType: Boolean) extends Plan {}

A [block](ext-block.temper.md)'s slot, `index` of the block `depth`
scopes out, and a block, whose slots run when first used.

    class PSlot(public depth: Int, public index: Int) extends Plan {}

    class PBlock(public slots: List<Plan>, public result: Plan) extends Plan {}

`operand.field`, or with `testOnly`, `has(operand.field)`, or with
`optional`, `operand.?field`. When the whole is a dotted name
(`a.b.c`), `names` are the variables it may be, tried first, and
`isType` whether it's a type's name.

    class PSelect(
      public operand: Plan,
      public field: CelString,
      public testOnly: Boolean,
      public names: List<String>,
      public optional: Boolean,
      public isType: Boolean,
    ) extends Plan {}

`left && right`, or with `decider` true, `left || right`.

    class PLogical(public left: Plan, public right: Plan, public decider: Boolean) extends Plan {}

    class PConditional(public condition: Plan, public ifTrue: Plan, public ifFalse: Plan) extends Plan {}

    class PNotStrictlyFalse(public arg: Plan) extends Plan {}

A call of function `name`, with its code, the standard library's
(`fnNone` for a host's own), or that of the `extension` it's from, the
host's overloads of it, if any, and its arguments, a receiver's first.

    class PCall(
      public code: Int,
      public name: String,
      public member: Boolean,
      public args: List<Plan>,
      public host: List<CelOverload>?,
      public pattern: Pattern?,
      public extension: Extension?,
    ) extends Plan {}

List and map literals, with which items are
[optional](optional.temper.md), if any.

    class PList(public items: List<Plan>, public optionals: List<Boolean>) extends Plan {}

    class PMap(public keys: List<Plan>, public values: List<Plan>, public optionals: List<Boolean>) extends Plan {}

A comprehension, with one variable or `two`, that `builds` its result
in place when it's a list or map macro's.

    class PComprehension(
      public range: Plan,
      public init: Plan,
      public condition: Plan,
      public step: Plan,
      public result: Plan,
      public two: Boolean,
      public builds: Boolean,
    ) extends Plan {}

A list or map macro's step: the accumulator, `depth` scopes out, with
`args` added, a list's items (`_+_`) or a map's entries
(`cel.@mapInsert`, with a key and value, or a map).

    class PAdd(public depth: Int, public name: String, public args: List<Plan>) extends Plan {}

An expression that's always this error, such as a message literal.

    class PFail(public error: CelError) extends Plan {}

## The planner

Comprehension variables in scope, innermost first, as the planner
walks the tree, and blocks, each with the number of its `slots` in
scope (those before a slot, or all of them for the result).

    class PlanScope(public name: String, public parent: PlanScope?, public slots: Int = -1) {}

    let localDepth(scope: PlanScope?, name: String): Int {
      if (scope == null) { return -1; }
      if (scope.name == name) { return 0; }
      let outer = localDepth(scope.parent, name);
      if (outer < 0) { -1 } else { outer + 1 }
    }

    let slotDepth(scope: PlanScope?, index: Int): Int {
      if (scope == null) { return -1; }
      if (scope.slots > index) { return 0; }
      let outer = slotDepth(scope.parent, index);
      if (outer < 0) { -1 } else { outer + 1 }
    }

    let planOf(e: CelExpr, container: String, host: Mapped<String, List<CelOverload>>, builtins: Builtins): Plan {
      new Planner(container, host, builtins).plan(e, null)
    }

    class Planner(
      private container: String,
      private host: Mapped<String, List<CelOverload>>,
      private builtins: Builtins,
    ) {
      private patterns: MapBuilder<String, Pattern> = new MapBuilder<String, Pattern>();
      // The regex extension's, whose groups capture.
      private capturePatterns: MapBuilder<String, Pattern> = new MapBuilder<String, Pattern>();

      public plan(e: CelExpr, scope: PlanScope?): Plan {
        when (e) {
          is CelLiteral -> new PConst(e.value, e.cost);
          is CelIdent -> ident(e.name, scope);
          is CelSelect -> select(e, scope);
          is CelCall -> call(e, scope);
          is CelListExpr -> new PList(plans(e.elements, scope), e.optionals);
          is CelMapExpr -> new PMap(plans(e.keys, scope), plans(e.values, scope), e.optionals);
          is CelComprehension -> do {
            let accu = new PlanScope(e.accuVar, scope);
            let first = new PlanScope(e.iterVar, accu);
            let iterVar2 = e.iterVar2;
            let loop = if (iterVar2 == null) { first } else { new PlanScope(iterVar2, first) };
            let init = plan(e.accuInit, scope);
            let step = building(e, init, loop);
            new PComprehension(
              plan(e.iterRange, scope), init, plan(e.loopCondition, loop),
              step ?? plan(e.loopStep, loop), plan(e.result, accu), iterVar2 != null, step != null,
            )
          }
          is CelBlock -> do {
            let slots = new ListBuilder<Plan>();
            for (var i = 0; i < e.slots.length; i += 1) {
              slots.add(plan(e.slots[i], new PlanScope("", scope, i)));
            }
            new PBlock(slots.toList(), plan(e.result, new PlanScope("", scope, e.slots.length)))
          }
          is CelStructExpr -> new PFail(new CelError("unknown type '${e.typeName}': Celvet has no message types yet"));
          else -> new PFail(new CelError("unknown expression"));
        }
      }

      private plans(es: List<CelExpr>, scope: PlanScope?): List<Plan> {
        es.map { (x: CelExpr): Plan => plan(x, scope) }
      }

As CEL resolves names: a comprehension variable or a block's slot,
unless the name has a leading dot; then, in a container `a.b`, `x` as
`a.b.x`, `a.x`, and `x`. A type's name, such as `int`, is its type
when no variable has it.

      private ident(name: String, scope: PlanScope?): Plan {
        if (!startsWithText(name, ".")) {
          let depth = localDepth(scope, name);
          if (depth >= 0) { return new PLocal(depth); }
          let index = slotIndex(name);
          let slot = if (index < 0) { -1 } else { slotDepth(scope, index) };
          if (slot >= 0) { return new PSlot(slot, index); }
        }
        let bare = withoutDot(name);
        new PGlobal(candidates(name), bare, builtins.isType(bare))
      }

      private isLocal(scope: PlanScope?, name: String): Boolean {
        let index = slotIndex(name);
        localDepth(scope, name) >= 0 || (index >= 0 && slotDepth(scope, index) >= 0)
      }

      private candidates(name: String): List<String> {
        if (startsWithText(name, ".")) { return [withoutDot(name)]; }
        if (container == "") { return [name]; }
        let out = new ListBuilder<String>();
        var prefix = container;
        while (prefix != "") {
          out.add("${prefix}.${name}");
          prefix = parentName(prefix);
        }
        out.add(name);
        out.toList()
      }

`a.b.c` may be one dotted variable name: the longest such name wins,
unless its first part is a comprehension variable or a slot.

      private select(e: CelSelect, scope: PlanScope?): Plan {
        var names: List<String> = [];
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || !isLocal(scope, firstPart(name)))) {
            names = candidates(name);
          }
        }
        let isType = !names.isEmpty && builtins.isType(names[names.length - 1]);
        new PSelect(plan(e.operand, scope), new CelString(e.field), e.testOnly, names, e.optional, isType)
      }

The macros build lists by `accu + [x]` and maps by
`cel.@mapInsert(accu, k, v)`, each step copying the accumulator, so
n items would take time in n². Instead, a comprehension that starts
from an empty list or map, steps by adding to it (unless a condition
says not to: `c ? add : accu`), and gives it as its result builds it
in place; the [evaluator](eval.temper.md#comprehensions) does that
with the same results and costs. The accumulator's name is one no
expression can write, so nothing else reads it.

      private building(e: CelComprehension, init: Plan, scope: PlanScope): Plan? {
        let accu = e.accuVar;
        let step = e.loopStep;
        if (!(init is PConst && isName(e.result, accu) && isTrue(e.loopCondition) && step is CelCall)) { return null; }
        let empty = (init as PConst orelse panic()).value;
        let call = step as CelCall orelse panic();
        let args = call.args;
        if (call.function == "_?_:_" && args.length == 3 && isName(args[2], accu)) {
          let add = adding(args[1], accu, empty, scope);
          if (add == null) { return null; }
          return new PConditional(plan(args[0], scope), add, plan(args[2], scope));
        }
        adding(step, accu, empty, scope)
      }

      private adding(e: CelExpr, accu: String, empty: CelValue, scope: PlanScope): Plan? {
        if (!(e is CelCall)) { return null; }
        let call = e as CelCall orelse panic();
        let args = call.args;
        let name = call.function;
        let fits = when (empty) {
          is CelList -> empty.items.isEmpty && name == "_+_" && args.length == 2;
          is CelMap -> empty.length == 0 && name == "cel.@mapInsert" && (args.length == 2 || args.length == 3);
          else -> false;
        };
        if (!fits || call.target != null || !isName(args[0], accu) || host.has(name)) { return null; }
        new PAdd(localDepth(scope, accu), name, plans(args.slice(1, args.length), scope))
      }

      private call(e: CelCall, scope: PlanScope?): Plan {
        let target = e.target;
        let args = e.args;
        if (target == null) {
          when (e.function) {
            "_&&_" -> return new PLogical(plan(args[0], scope), plan(args[1], scope), false);
            "_||_" -> return new PLogical(plan(args[0], scope), plan(args[1], scope), true);
            "_?_:_" -> return new PConditional(plan(args[0], scope), plan(args[1], scope), plan(args[2], scope));
            "@not_strictly_false" -> return new PNotStrictlyFalse(plan(args[0], scope));
            else -> do {}
          }
        }
        let planned = new ListBuilder<Plan>();
        if (target != null) { planned.add(plan(target, scope)); }
        for (let a of args) { planned.add(plan(a, scope)); }
        let extension = builtins.owners.getOr(e.function, null);
        let code = if (extension != null) { extension.code(e.function) } else { builtins.codes.getOr(e.function, fnNone) };
        var pattern: Pattern? = null;
        if (code == fnMatches && !args.isEmpty) {
          let last = args[args.length - 1];
          if (last is CelLiteral) {
            let value = last.value;
            if (value is CelString) { pattern = compiled(value.value, false); }
          }
        }
        if ((code == fnFind || code == fnFindAll) && target != null && !args.isEmpty) {
          let first = args[0];
          if (first is CelLiteral) {
            let value = first.value;
            if (value is CelString) { pattern = compiled(value.value, false); }
          }
        }
        if (code >= fnRegexExtract && code < fnIp && target == null && args.length >= 2) {
          let second = args[1];
          if (second is CelLiteral) {
            let value = second.value;
            if (value is CelString) { pattern = compiled(value.value, true); }
          }
        }
        new PCall(code, e.function, target != null, planned.toList(), host.getOr(e.function, null), pattern, extension)
      }

Each literal pattern compiles once per program, however often it
appears.

      private compiled(source: String, captures: Boolean): Pattern {
        let cache = if (captures) { capturePatterns } else { patterns };
        let found = cache.getOr(source, null);
        if (found != null) { return found; }
        let pattern = if (captures) { compileCaptures(source) } else { compilePattern(source) };
        cache.set(source, pattern);
        pattern
      }
    }

    let isName(e: CelExpr, name: String): Boolean {
      when (e) {
        is CelIdent -> e.name == name;
        else -> false;
      }
    }

    let isTrue(e: CelExpr): Boolean {
      when (e) {
        is CelLiteral -> isBool(e.value, true);
        else -> false;
      }
    }
