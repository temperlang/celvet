# Planning

A program's tree, planned once as it compiles, so that evaluating it
decides as little as it can: names are resolved to comprehension
variables, by how far out they are, or to the program variables they
may be, in the order the container gives them; calls to the logical
operators, the conditional, and the macros' `@not_strictly_false`
are nodes of their own; every other call has its function's code,
its host overloads, and a literal `matches` pattern compiled. The
[evaluator](eval.temper.md#the-evaluator) runs the plan.

    sealed interface Plan {}

A constant, and what building it costs (a folded list or map literal).

    class PConst(public value: CelValue, public cost: Int) extends Plan {}

A comprehension variable, `depth` scopes out from the innermost.

    class PLocal(public depth: Int) extends Plan {}

A program variable: the first of `names` that's set, or else, for
`bare` a type's name like `int`, that type.

    class PGlobal(public names: List<String>, public bare: String) extends Plan {}

`operand.field`, or with `testOnly`, `has(operand.field)`, or with
`optional`, `operand.?field`. When the whole is a dotted name
(`a.b.c`), `names` are the variables it may be, tried first.

    class PSelect(
      public operand: Plan,
      public field: CelString,
      public testOnly: Boolean,
      public names: List<String>,
      public optional: Boolean,
    ) extends Plan {}

`left && right`, or with `decider` true, `left || right`.

    class PLogical(public left: Plan, public right: Plan, public decider: Boolean) extends Plan {}

    class PConditional(public condition: Plan, public ifTrue: Plan, public ifFalse: Plan) extends Plan {}

    class PNotStrictlyFalse(public arg: Plan) extends Plan {}

A call of function `name`, with its standard `code` (`fnNone` for a
host's own), the host's overloads of it, if any, and its arguments, a
receiver's first.

    class PCall(
      public code: Int,
      public name: String,
      public member: Boolean,
      public args: List<Plan>,
      public host: List<CelOverload>?,
      public pattern: Pattern?,
    ) extends Plan {}

List and map literals, with which items are
[optional](optional.temper.md), if any.

    class PList(public items: List<Plan>, public optionals: List<Boolean>) extends Plan {}

    class PMap(public keys: List<Plan>, public values: List<Plan>, public optionals: List<Boolean>) extends Plan {}

A comprehension, with one variable or `two`.

    class PComprehension(
      public range: Plan,
      public init: Plan,
      public condition: Plan,
      public step: Plan,
      public result: Plan,
      public two: Boolean,
    ) extends Plan {}

An expression that's always this error, such as a message literal.

    class PFail(public error: CelError) extends Plan {}

## The planner

Comprehension variables in scope, innermost first, as the planner
walks the tree.

    class PlanScope(public name: String, public parent: PlanScope?) {}

    let localDepth(scope: PlanScope?, name: String): Int {
      if (scope == null) { return -1; }
      if (scope.name == name) { return 0; }
      let outer = localDepth(scope.parent, name);
      if (outer < 0) { -1 } else { outer + 1 }
    }

    let planOf(e: CelExpr, container: String, host: Mapped<String, List<CelOverload>>, builtins: Builtins): Plan {
      new Planner(container, host, builtins.codes).plan(e, null)
    }

    class Planner(
      private container: String,
      private host: Mapped<String, List<CelOverload>>,
      private codes: Map<String, Int>,
    ) {
      private patterns: MapBuilder<String, Pattern> = new MapBuilder<String, Pattern>();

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
            new PComprehension(
              plan(e.iterRange, scope), plan(e.accuInit, scope),
              plan(e.loopCondition, loop), plan(e.loopStep, loop), plan(e.result, accu), iterVar2 != null,
            )
          }
          is CelStructExpr -> new PFail(new CelError("unknown type '${e.typeName}': Celvet has no message types yet"));
          else -> new PFail(new CelError("unknown expression"));
        }
      }

      private plans(es: List<CelExpr>, scope: PlanScope?): List<Plan> {
        es.map { (x: CelExpr): Plan => plan(x, scope) }
      }

As CEL resolves names: a comprehension variable, unless the name has
a leading dot; then, in a container `a.b`, `x` as `a.b.x`, `a.x`, and
`x`. A type's name, such as `int`, is its type when no variable has
it.

      private ident(name: String, scope: PlanScope?): Plan {
        if (!startsWithText(name, ".")) {
          let depth = localDepth(scope, name);
          if (depth >= 0) { return new PLocal(depth); }
        }
        new PGlobal(candidates(name), withoutDot(name))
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
unless its first part is a comprehension variable.

      private select(e: CelSelect, scope: PlanScope?): Plan {
        var names: List<String> = [];
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || localDepth(scope, firstPart(name)) < 0)) {
            names = candidates(name);
          }
        }
        new PSelect(plan(e.operand, scope), new CelString(e.field), e.testOnly, names, e.optional)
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
        let code = codes.getOr(e.function, fnNone);
        var pattern: Pattern? = null;
        if (code == fnMatches && !args.isEmpty) {
          let last = args[args.length - 1];
          if (last is CelLiteral) {
            let value = last.value;
            if (value is CelString) { pattern = compiled(value.value); }
          }
        }
        new PCall(code, e.function, target != null, planned.toList(), host.getOr(e.function, null), pattern)
      }

Each literal pattern compiles once per program, however often it
appears.

      private compiled(source: String): Pattern {
        let found = patterns.getOr(source, null);
        if (found != null) { return found; }
        let pattern = compilePattern(source);
        patterns.set(source, pattern);
        pattern
      }
    }
