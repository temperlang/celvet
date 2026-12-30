# Evaluation

A compiled expression is a `CelProgram`, evaluated against variables as
many times as needed. `CelProgram.compile` parses the source in an
environment, and throws a `CelvetError` when it isn't valid: a
`CelSyntaxError`, the first one, with its offset, or, when the
environment has declarations, a `CelCheckError` with every type error
the [checker](checker.temper.md) finds. Without declarations, the
program isn't checked, and errors of type show when it runs.

An environment, `CelEnv`, says how to compile: the `container` that
names resolve in (a dotted namespace, such as `com.example`), and
whether `has`, `all`, `exists`, `exists_one`, `map`, and `filter`
expand as `macros` or stay plain calls, the
[`declarations`](declarations.temper.md) to check against, if any, and
the `costLimit` past which evaluation stops (see
[cost](cost.temper.md)), if any, the
[`extensions`](extensions.temper.md) it brings in (none by default,
so the standard library alone, as cel-go's default is), and whether
to be [`celGoCompatible`](#cel-go-compatibility). It's a property bag,
written `{ container: "com.example" }`.

    export class CelEnv(
      public container: String = "",
      public macros: Boolean = true,
      public declarations: CelDeclarations? = null,
      public costLimit: Int? = null,
      public extensions: List<CelExtension> = [],
      public celGoCompatible: Boolean = false,
    ) {}

    let defaultEnv = new CelEnv();

    let noHostFunctions = new Map<String, List<CelOverload>>([]);

Evaluation walks the tree. Inside it, errors are values, `CelError`s,
as CEL wants: an overflow, a missing key, or a function with no
overload for its arguments gives one, which `&&` and `||` may absorb
and everything else passes on. `evaluate` gives the result, or, when
it's an error, throws a `CelEvaluationError` with its message, as
cel-go and cel-java do, so hosts never mistake an error for a value.

    export class CelEvaluationError(
      public message: String,
    ) extends CelvetError {
      public toString(): String { message }
    }

The parsed tree and its [plan](plan.temper.md) are private fields, so
their types stay out of the public API. The plan is made once, with
the program, and with it its literal patterns (of `matches` and the
extensions that take them), so that
running it doesn't. The constructor is private,
and takes only public types (the source and environment), since C#
makes Temper's private constructors public; once Temper's C# backend
keeps them private, it could take the parsed tree.

    export class CelProgram {
      /** The source text, as compiled. */
      public source: String;
      /** The environment it was compiled in. */
      public env: CelEnv;
      /** The expression's static type: `dyn` when it wasn't checked. */
      public resultType: CelTypeSpec;
      private expr: CelExpr;
      private plan: Plan;
      /** The host's overloads, by function name. */
      private host: Map<String, List<CelOverload>>;
      /** The ids of the host's overloads, each with whether a call may use it. */
      private hostIds: Map<String, Boolean>;
      /** The ids of the overloads a call may use, which need implementations. */
      private usedIds: List<String>;
      /** The functions the environment's extensions give. */
      private builtins: Builtins;

      private constructor(source: String, env: CelEnv): Void throws CelvetError {
        let builtins = builtinsOf(env);
        let parsed = try new Parser(source, env.macros, builtins).parseAll();
        let declarations = env.declarations;
        let used = new MapBuilder<String, Boolean>();
        var expr = parsed;
        var host = noHostFunctions;
        let resultType = if (declarations == null) {
          CelTypeSpec.dynType
        } else {
          host = try hostFunctions(declarations, builtins);
          expr = resolveCalls(parsed, env.container, host, builtins);
          try checkExpr(source, expr, env.container, declarations, used, builtins)
        };
        let hostIds = new MapBuilder<String, Boolean>();
        let usedIds = new ListBuilder<String>();
        for (let entry of host.toList()) {
          for (let o of entry.value) {
            hostIds.set(o.id, used.has(o.id));
            if (used.has(o.id)) { usedIds.add(o.id); }
          }
        }
        this.source = source;
        this.env = env;
        this.resultType = resultType;
        this.expr = expr;
        this.plan = planOf(expr, env.container, host, builtins);
        this.host = host;
        this.hostIds = hostIds.toMap();
        this.usedIds = usedIds.toList();
        this.builtins = builtins;
      }

      /** Compiles `source` in `env`, or throws why it isn't valid CEL. */
      public static compile(source: String, env: CelEnv = defaultEnv): CelProgram throws CelvetError {
        try new CelProgram(source, env)
      }

      /**
       * The value of the expression with `vars`, and the host's `functions`
       * by overload id, or throws why it has none.
       */
      public evaluate(
        vars: Mapped<String, CelValue>,
        functions: Mapped<String, CelImplementation> = noImplementations,
      ): CelValue throws CelEvaluationError {
        let problem = bindingProblem(functions);
        if (problem != null) { throw new CelEvaluationError(problem); }
        let evaluator = new Evaluator(vars, env.container, functions, env.costLimit);
        let value = evaluator.eval(plan, null);
        if (evaluator.exceeded) { throw new CelEvaluationError(costExceeded.message); }
        if (value is CelError) { throw new CelEvaluationError(value.message); }
        value
      }

      /**
       * As `evaluate`, but gives its error rather than throwing it, and with a
       * cost limit, `costLimit` or else the environment's, what it cost.
       */
      public evaluateDetails(
        vars: Mapped<String, CelValue>,
        functions: Mapped<String, CelImplementation> = noImplementations,
        costLimit: Int? = null,
      ): CelEvalDetails {
        let problem = bindingProblem(functions);
        if (problem != null) { return new CelEvalDetails(null, new CelEvaluationError(problem), null); }
        let limit = costLimit ?? env.costLimit;
        let evaluator = new Evaluator(vars, env.container, functions, limit);
        let value = evaluator.eval(plan, null);
        let cost = if (limit == null) { null } else { evaluator.cost };
        if (evaluator.exceeded) { return new CelEvalDetails(null, new CelEvaluationError(costExceeded.message), cost); }
        if (value is CelError) { return new CelEvalDetails(null, new CelEvaluationError(value.message), cost); }
        new CelEvalDetails(value, null, cost)
      }

      /** Why `functions` don't fit the host's declared overloads, or null when they do. */
      private bindingProblem(functions: Mapped<String, CelImplementation>): String? {
        if (functions.length != 0) {
          let ids = functions.keys();
          for (var i = 0; i < ids.length; i += 1) {
            let id = ids[i];
            if (!hostIds.has(id)) { return "no overload '${id}' is declared"; }
          }
        }
        for (let id of usedIds) {
          if (!functions.has(id)) { return "no implementation bound for overload '${id}'"; }
        }
        null
      }

      /** The least and most evaluating may cost, in [cost units](cost.temper.md). */
      public estimateCost(): CelCostEstimate {
        estimateOf(expr, env.container, env.declarations, builtins)
      }
    }

What `evaluateDetails` gives, as cel-go's `Eval` gives a value or an
error with its `EvalDetails`: the value, or the error, and with a cost
limit, the actual cost in [cost units](cost.temper.md), as
`EvalDetails.ActualCost`. That counts what ran, up to and including
the step that went past the limit, if one did; an error doesn't
undo what ran before it. Without a limit, nothing is counted, so
evaluation costs no more, and `actualCost` is null; to count with no
limit, give `CelCostEstimate.unbounded`.

    export class CelEvalDetails(
      /** The result, or null when there's an `error`. */
      public value: CelValue?,
      /** Why there's no result, or null when there's a `value`. */
      public error: CelEvaluationError?,
      /** What evaluating cost, or null when it ran without a cost limit. */
      public actualCost: Int?,
    ) {}

## cel-go compatibility

Celvet follows the CEL language definition and its conformance suite,
as cel-cpp and cel-java do. Where cel-go, which Kubernetes runs,
differs, `celGoCompatible: true` does as cel-go does, and
Kubernetes' environment (`kubernetesExtensions()`) turns it on. It changes:

- `duration.getMilliseconds()`: the whole duration in milliseconds
  (`1234` for `duration('1.234s')`), not only the part under a second
  (`234`).
- The zero timestamp, for `optional.ofNonZeroValue`: Go's zero time,
  `0001-01-01T00:00:00Z`, not the epoch.

Programs choose these as they're planned, so evaluation costs the
same either way.

## Scopes

Comprehension variables' values, innermost first, in front of the
program's variables, and blocks' slots. The plan knows how far out
each is. A macro's accumulator that
[builds](plan.temper.md#the-planner) its list or map in place holds it
in `built`; until then, its value is the empty list or map it starts
from, or an error. A block's scope holds its `block`.

    class Scope(
      public value: CelValue,
      public parent: Scope?,
      public built: Built? = null,
      public block: BlockSlots? = null,
    ) {}

A block's slots, and which have run, with their values.

    class BlockSlots(public slots: List<Plan>) {
      public done: ListBuilder<Boolean> = new ListBuilder<Boolean>();
      public values: ListBuilder<CelValue> = new ListBuilder<CelValue>();
    }

    class Built {
      public keys: ListBuilder<CelValue> = new ListBuilder<CelValue>();
      /** The values of a map, or the items of a list. */
      public values: ListBuilder<CelValue> = new ListBuilder<CelValue>();
      public index: KeyIndex = new KeyIndex();

Adds `keys` with `values`, or gives the error making a new map with
them would.

      public insert(keys: List<CelValue>, values: List<CelValue>): CelError? {
        for (let k of keys) {
          if (index.has(k)) { return new CelError("insert failed: key ${celText(k)} already exists"); }
        }
        for (var i = 0; i < keys.length; i += 1) {
          let k = keys[i];
          if (!isKeyType(k)) { return new CelError("unsupported key type"); }
          index.set(k, this.keys.length);
          this.keys.add(k);
          this.values.add(values[i]);
        }
        null
      }

What's built, a map or list like `empty`.

      public result(empty: CelValue): CelValue {
        when (empty) {
          is CelMap -> index.map(keys.toList(), values.toList());
          else -> new CelList(values.toList());
        }
      }
    }

## The evaluator

It runs a [plan](plan.temper.md), counting [cost](cost.temper.md) when
there's a limit.

    class Evaluator(
      private vars: Mapped<String, CelValue>,
      private container: String,
      private functions: Mapped<String, CelImplementation>,
      private costLimit: Int?,
    ) {
      /** What ran has cost, with a limit. */
      public var cost: Int = 0;
      /** Whether evaluation went past the cost limit, and stopped. */
      public var exceeded: Boolean = false;

Adds `n` to the cost, if there's a limit, and whether that goes past
it. Once past, everything is, so the error stops evaluation without
being absorbed. The step that goes past counts, as in cel-go, whose
cost then shows it went past (saturated, so it can't wrap).

      private charge(n: Int): Boolean {
        let limit = costLimit;
        if (limit == null) { return false; }
        if (exceeded) { return true; }
        if (n > limit - cost) {
          exceeded = true;
          cost = if (n > costUnbounded - cost) { costUnbounded } else { cost + n };
          return true;
        }
        cost += n;
        false
      }

      public eval(p: Plan, scope: Scope?): CelValue {
        when (p) {
          is PConst -> if (p.cost != 0 && charge(p.cost)) { costExceeded } else { p.value };
          is PGlobal -> if (charge(1)) { costExceeded } else { global(p.names) ?? missing(p) };
          is PLocal -> if (charge(1)) { costExceeded } else { local(scope, p.depth) };
          is PCall -> call(p, scope);
          is PSelect -> if (charge(p.cost)) { costExceeded } else { select(p, scope) };
          is PLogical -> logical(p, scope);
          is PConditional -> do {
            let c = eval(p.condition, scope);
            when (c) {
              is CelBool -> eval(if (c.value) { p.ifTrue } else { p.ifFalse }, scope);
              is CelError -> c;
              else -> noOverload("_?_:_", [c]);
            }
          }
          is PNotStrictlyFalse -> do {
            if (charge(1)) { return costExceeded; }
            let v = eval(p.arg, scope);
            if (v is CelBool) { v } else if (exceeded) { costExceeded } else { celTrue }
          }
          is PComprehension -> comprehension(p, scope);
          is PSlot -> if (charge(1)) { costExceeded } else { slot(p, scope) };
          is PBlock -> do {
            let block = new BlockSlots(p.slots);
            for (var i = 0; i < p.slots.length; i += 1) {
              block.done.add(false);
              block.values.add(celNull);
            }
            eval(p.result, new Scope(celNull, scope, null, block))
          }
          is PAdd -> add(p, scope);
          is PList -> do {
            if (charge(listCreateCost)) { return costExceeded; }
            let items = new ListBuilder<CelValue>();
            for (var i = 0; i < p.items.length; i += 1) {
              let v = eval(p.items[i], scope);
              if (v is CelError) { return v; }
              if (isOptionalItem(p.optionals, i)) {
                if (!(v is CelOptional)) { return notOptional(v); }
                let held = (v as CelOptional orelse panic()).value;
                if (held != null) { items.add(held); }
              } else {
                items.add(v);
              }
            }
            new CelList(items.toList())
          }
          is PMap -> do {
            if (charge(mapCreateCost)) { return costExceeded; }
            let keys = new ListBuilder<CelValue>();
            let values = new ListBuilder<CelValue>();
            for (var i = 0; i < p.keys.length; i += 1) {
              let k = eval(p.keys[i], scope);
              if (k is CelError) { return k; }
              var v = eval(p.values[i], scope);
              if (v is CelError) { return v; }
              if (isOptionalItem(p.optionals, i)) {
                if (!(v is CelOptional)) { return notOptional(v); }
                let held = (v as CelOptional orelse panic()).value;
                if (held == null) { continue; }
                v = held;
              }
              keys.add(k);
              values.add(v);
            }
            celMapOf(keys.toList(), values.toList())
          }
          is PMessage -> do {
            if (charge(messageCreateCost)) { return costExceeded; }
            let values = new ListBuilder<CelValue>();
            for (let item of p.values) {
              let v = eval(item, scope);
              if (v is CelError) { return v; }
              values.add(v);
            }
            p.owner.makeMessage(p.name, p.fields, values.toList())
          }
          is PFail -> p.error;
          else -> new CelError("unknown expression");
        }
      }

### Names

      private local(scope: Scope?, depth: Int): CelValue {
        let at = scopeAt(scope, depth);
        if (at == null) { new CelError("no such comprehension variable") } else { at.value }
      }

      private scopeAt(scope: Scope?, depth: Int): Scope? {
        if (scope == null || depth == 0) { scope } else { scopeAt(scope.parent, depth - 1) }
      }

A name no variable has: a type, for a type's name, or an error.

      private missing(p: PGlobal): CelValue {
        if (p.isType) {
          new CelType(p.bare)
        } else {
          new CelError("undeclared reference to '${p.bare}' (in container '${container}')")
        }
      }

A [block](ext-block.temper.md)'s slot runs the first time it's used,
in its block's scope.

      private slot(p: PSlot, scope: Scope?): CelValue {
        let at = scopeAt(scope, p.depth);
        if (at == null) { return new CelError("no such slot"); }
        let block = at.block;
        if (block == null) { return new CelError("no such slot"); }
        let i = p.index;
        if (!block.done[i]) {
          let v = eval(block.slots[i], at);
          block.values.set(i, v);
          block.done.set(i, true);
        }
        block.values[i]
      }

      private global(names: List<String>): CelValue? {
        for (let name of names) {
          let found = vars.getOr(name, null);
          if (found != null) { return found; }
        }
        null
      }

### Field selection

A dotted name that's a variable is that variable, and one that's a
type's name (`google.protobuf.Timestamp`) its type, when no variable
has it. Otherwise the operand is evaluated and its field selected,
which only maps have: `m.f` is `m['f']`, and `has(m.f)` whether that
key is there.

      private select(p: PSelect, scope: Scope?): CelValue {
        if (!p.names.isEmpty) {
          let found = global(p.names);
          if (found != null) { return found; }
          if (p.isType) { return new CelType(p.names[p.names.length - 1]); }
        }
        let operand = eval(p.operand, scope);
        if (operand is CelError) { return operand; }
        if (p.optional || operand is CelOptional) { return optionalSelect(operand, p.field, p.testOnly); }
        when (operand) {
          is CelMap -> do {
            let v = operand.field(p.field.value);
            if (p.testOnly) {
              celBool(v != null)
            } else {
              v ?? new CelError("no such key: '${p.field.value}'")
            }
          }
          else -> new CelError("type '${typeName(operand)}' does not support field selection");
        }
      }

### Calls

Every argument is evaluated, and the first error among them is the
result. A host overload the values fit is called; otherwise the
standard function, unless the host declared the name and the
standard library doesn't have it.

An optional receiver that holds a value decides `or` and `orValue`
without their argument.

      private call(p: PCall, scope: Scope?): CelValue {
        let values = new ListBuilder<CelValue>();
        for (let a of p.args) {
          let v = eval(a, scope);
          if (v is CelError) { return if (charge(1)) { costExceeded } else { v }; }
          if (values.isEmpty && (p.code == fnOr || p.code == fnOrValue) && v is CelOptional) {
            let decided = optionalShortCut(p.code, v as CelOptional orelse panic());
            if (decided != null) { return if (charge(1)) { costExceeded } else { decided }; }
          }
          values.add(v);
        }
        let args = values.toList();
        let overloads = p.host;
        if (overloads != null) {
          let o = hostOverload(overloads, p.member, args);
          if (o != null) {
            let result = callOverload(o, args, functions);
            return if (charge(o.cost)) { costExceeded } else { result };
          }
          if (p.code == fnNone && p.extension == null) { return if (charge(1)) { costExceeded } else { noOverload(p.name, args) }; }
        }
        let extension = p.extension;
        if (extension != null) {
          let result = extension.call(p.code, p.name, args, p.pattern);
          if (costLimit != null && !p.free && charge(extension.cost(p.code, args, result))) { return costExceeded; }
          return result;
        }
        let result = callFunction(p.code, p.name, args, p.pattern);
        if (costLimit != null && !p.free && charge(callCost(p.code, args, result))) { return costExceeded; }
        result
      }

`&&` and `||` are commutative: the value that decides the result
(`false` for `&&`, `true` for `||`) wins from either side, even over an
error on the other; otherwise an error passes on.

      private logical(p: PLogical, scope: Scope?): CelValue {
        let decider = p.decider;
        let l = eval(p.left, scope);
        if (exceeded) { return costExceeded; }
        if (isBool(l, decider)) { return celBool(decider); }
        let r = eval(p.right, scope);
        if (exceeded) { return costExceeded; }
        if (isBool(r, decider)) { return celBool(decider); }
        if (l is CelError) { return l; }
        if (r is CelError) { return r; }
        if (l is CelBool && r is CelBool) { return celBool(!decider); }
        noOverload(if (decider) { "_||_" } else { "_&&_" }, [l, r])
      }

### Comprehensions

      private comprehension(p: PComprehension, scope: Scope?): CelValue {
        let range = eval(p.range, scope);
        if (range is CelError) { return range; }
        let items: List<CelValue> = when (range) {
          is CelList -> range.items;
          is CelMap -> range.keys;
          else -> return noOverload("comprehension", [range]);
        };
        var accu = eval(p.init, scope);
        let built = if (p.builds) { new Built() } else { null };
        for (var i = 0; i < items.length; i += 1) {
          if (exceeded) { return costExceeded; }
          let item = items[i];
          let s = if (!p.two) {
            new Scope(item, new Scope(accu, scope, built))
          } else {
            // An index and its item, or a key and its value.
            let second = when (range) {
              is CelMap -> range.values[i];
              else -> item;
            };
            let first = if (range is CelMap) { item } else { new CelInt(i.toInt64()) };
            new Scope(second, new Scope(first, new Scope(accu, scope, built)))
          };
          let more = eval(p.condition, s);
          if (isBool(more, false)) { break; }
          accu = eval(p.step, s);
        }
        let result = eval(p.result, new Scope(accu, scope));
        if (built == null || result is CelError) { result } else { built.result(result) }
      }

A list or map macro's step adds to what's built, as the call
`accu + [x]` or `cel.@mapInsert(accu, k, v)` would to a new list or
map, and charges the same: reading the accumulator, which passes an
error on, the arguments, and the call.

      private add(p: PAdd, scope: Scope?): CelValue {
        if (charge(1)) { return costExceeded; }
        let at = scopeAt(scope, p.depth);
        if (at == null) { return new CelError("no such comprehension variable"); }
        let accu = at.value;
        let built = at.built;
        if (accu is CelError || built == null) { return if (charge(1)) { costExceeded } else { accu }; }
        let args = new ListBuilder<CelValue>();
        for (let a of p.args) {
          let v = eval(a, scope);
          if (v is CelError) { return if (charge(1)) { costExceeded } else { v }; }
          args.add(v);
        }
        let b = args[0];
        let result = if (args.length == 2) {
          built.insert([b], [args[1]]) ?? accu
        } else {
          when (b) {
            is CelList -> if (accu is CelList) { built.values.addAll(b.items); accu } else { noOverload(p.name, [accu, b]) };
            is CelMap -> if (accu is CelMap) { built.insert(b.keys, b.values) ?? accu } else { noOverload(p.name, [accu, b]) };
            else -> noOverload(p.name, [accu, b]);
          }
        };
        if (charge(1)) { costExceeded } else { result }
      }
    }

    let isBool(v: CelValue, b: Boolean): Boolean {
      when (v) {
        is CelBool -> v.value == b;
        else -> false;
      }
    }

    let withoutDot(name: String): String {
      if (startsWithText(name, ".")) { name.slice(name.next(String.begin), name.end) } else { name }
    }

    let firstPart(name: String): String {
      let dot = name.indexOf(".");
      when (dot) {
        is StringIndex -> name.slice(String.begin, dot);
        else -> name;
      }
    }

The namespace around a dotted name: `a.b` for `a.b.c`, and empty for
a name without dots.

    let parentName(name: String): String {
      var last = String.begin;
      var found = false;
      var i = String.begin;
      while (name.hasIndex(i)) {
        if (name[i] == char'.') {
          last = i;
          found = true;
        }
        i = name.next(i);
      }
      if (found) { name.slice(String.begin, last) } else { "" }
    }

    let notOptional(v: CelValue): CelError {
      new CelError("cannot initialize an optional item with a non-optional value of type '${typeName(v)}'")
    }

    let noOverload(name: String, args: List<CelValue>): CelError {
      let types = args.join(", ", fn (v: CelValue): String { typeName(v) });
      new CelError("found no matching overload for '${name}' applied to '(${types})'")
    }

## Tests

Hand-written checks beside the [conformance suite](conformance.temper.md),
for what it doesn't cover or covers only through Celvet's own
literals. Each source file's own tests use these helpers too.

    let noVars = new Map<String, CelValue>([]);

The value of `program` with `vars`, as CEL text, or `error(message)` when
evaluation throws.

    let outcome(program: CelProgram, vars: Mapped<String, CelValue>): String {
      do { program.evaluate(vars).toString() } catch (e) { "error(${e.message})" }
    }

A program's text as it runs with cel-go's extensions, as most tests
here have it.

    let celGoEnv(): CelEnv { { extensions: celGoExtensions() } }

    let run(source: String): String {
      do {
        outcome(CelProgram.compile(source, celGoEnv()), noVars)
      } catch (e) {
        when (e) {
          is CelSyntaxError -> "syntax error at ${e.offset.toString()}: ${e.message}";
          else -> "compile error";
        }
      }
    }

    let isError(source: String): Boolean { startsWithText(run(source), "error(") }

    test("logic absorbs errors") {
      assert(run("1/0 == 0 || true") == "true");
      assert(run("false && 1/0 == 0") == "false");
      assert(isError("1/0 == 0 && true"));
      assert(run("[1, 0].exists(x, 1 / x == 1)") == "true");
      assert(run("[0, 1].all(x, 1 / x == 2)") == "false");
      assert(isError("[0, 1].exists_one(x, 1 / x == 1)"));
    }

    test("macros") {
      assert(run("[1, 2, 3].map(x, x * 2)") == "[2, 4, 6]");
      assert(run("[1, 2, 3].map(x, x > 1, x * 2)") == "[4, 6]");
      assert(run("[1, 2, 3].filter(x, x != 2)") == "[1, 3]");
      assert(run("{'a': 1, 'b': 2}.map(k, k)") == "[\"a\", \"b\"]");
      assert(run("[[1], [2, 3]].all(l, l.exists(x, x > 0))") == "true");
      assert(run("has({'a': 1}.a) && !has({'a': 1}.b)") == "true");
      assert(isError("has(1.a)"));
    }

The list and map macros build their results in place, but give what
building a new list or map at each step would: once the accumulator is
an error, a step keeps it (`map`), or replaces it with its condition's
error (`filter`).

    test("macros build results") {
      assert(run("[1, 2].map(x, [x])") == "[[1], [2]]");
      assert(run("[1, 2].map(x, [1, 2].filter(y, y >= x))") == "[[1, 2], [2]]");
      assert(run("[].map(x, x)") == "[]");
      assert(run("[1, 0, 2].map(x, 1 / x)") == "error(division by zero)");
      assert(run("[0, 'a'].map(x, 1 / x)") == "error(division by zero)");
      assert(run("[0, 'a'].filter(x, 1 / x > 0)") == "error(found no matching overload for '_/_' applied to '(int, string)')");
      assert(run("[0, 1].filter(x, 1 / x > 0 || x == 0)") == "[0, 1]");
      assert(run("[0, 2].map(x, x > 0, 1 / x)") == "[0]");
      assert(run("[1, 2].transformMap(i, v, v / i)") == "error(division by zero)");
      assert(run("[1, 2].transformMapEntry(i, v, {v: i}).transformMap(k, v, k + v)") == "{1: 1, 2: 3}");
    }

    test("variables and containers") {
      let program = CelProgram.compile("x + y.z", { container: "a.b" }) orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("a.x", new CelInt(1i64));
      vars.set("x", new CelInt(100i64));
      vars.set("y.z", new CelInt(2i64));
      assert(outcome(program, vars) == "3");
      let missing = CelProgram.compile("nope") orelse panic();
      assert(outcome(missing, vars) == "error(undeclared reference to 'nope' (in container ''))");
    }

`CelProgram.compile` throws a `CelSyntaxError`, a `CelvetError`, with
the message and offset of the first syntax error. A program keeps its
source text and environment.

    test("compile throws syntax errors") {
      let offset = do { CelProgram.compile("[1, 2"); -1 } catch (e) {
        when (e) { is CelSyntaxError -> e.offset; else -> -2 }
      };
      assert(offset == 5);
      let text = do { CelProgram.compile("1 +"); "" } catch (e) {
        when (e) { is CelSyntaxError -> e.toString(); else -> "" }
      };
      assert(text == "unexpected end of input at 3");
      let program = CelProgram.compile("x", { container: "a" }) orelse panic();
      assert(program.source == "x");
      assert(program.env.container == "a" && program.env.macros);
    }

`evaluate` gives a value, or throws a `CelEvaluationError`, also a
`CelvetError`, with the message of the error the expression ended in.
Inside the expression, errors stay values, so `&&`, `||`, and `has`
still absorb or test them as CEL says, and only one left at the end
throws.

    test("evaluate throws evaluation errors") {
      let division = CelProgram.compile("1 / 0") orelse panic();
      let message = do { division.evaluate(noVars); "" } catch (e) { e.message };
      assert(message == "division by zero");
      let root = do { division.evaluate(noVars); false } catch (e) {
        let error: CelvetError = e;
        error is CelEvaluationError
      };
      assert(root);
      let absorbed = CelProgram.compile("1 / 0 == 1 || true") orelse panic();
      assert(outcome(absorbed, noVars) == "true");
      let tested = CelProgram.compile("has({'a': 1}.b) || 1 / 0 == 1") orelse panic();
      assert(outcome(tested, noVars) == "error(division by zero)");
      let missing = CelProgram.compile("x") orelse panic();
      assert(outcome(missing, noVars) == "error(undeclared reference to 'x' (in container ''))");
    }

An environment can turn macros off, leaving `has` and the
comprehension macros as plain calls, which then have no overload.

    test("environment without macros") {
      assert(run("[1, 2].exists(x, x > 1)") == "true");
      let plain = CelProgram.compile("[1, 2].exists(x, x > 1)", { macros: false }) orelse panic();
      assert(startsWithText(outcome(plain, noVars), "error("));
    }

The README's example.

    test("readme example") {
      let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles") orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("user", celMapOf(
        [new CelString("age"), new CelString("roles")],
        [new CelInt(42i64), new CelList([new CelString("admin")])],
      ));
      assert(outcome(program, vars) == "true");
      let overflow = CelProgram.compile("9223372036854775807 + 1") orelse panic();
      let thrown = do { overflow.evaluate(noVars); "" } catch (e) { e.message };
      assert(thrown == "integer overflow");
      let absorbed = CelProgram.compile("1 / 0 == 1 || true") orelse panic();
      assert(outcome(absorbed, noVars) == "true");
      let release = CelProgram.compile("'release-1.2'.matches('^release-[0-9]+\\\\.[0-9]+$')") orelse panic();
      assert(outcome(release, noVars) == "true");
    }
