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
[cost](cost.temper.md)), if any. It's a property bag, written
`{ container: "com.example" }`.

    export class CelEnv(
      public container: String = "",
      public macros: Boolean = true,
      public declarations: CelDeclarations? = null,
      public costLimit: Int? = null,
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

The parsed tree is a private field, so the tree's types stay out of the
public API, and a program compiles its literal `matches` patterns once,
when it's made, so that running it doesn't. The constructor is private,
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
      private patterns: Map<String, Pattern>;
      /** The host's overloads, by function name. */
      private host: Map<String, List<CelOverload>>;
      /** The ids of the host's overloads, each with whether a call may use it. */
      private hostIds: Map<String, Boolean>;

      private constructor(source: String, env: CelEnv): Void throws CelvetError {
        let parsed = try new Parser(source, env.macros).parseAll();
        let declarations = env.declarations;
        let used = new MapBuilder<String, Boolean>();
        var expr = parsed;
        var host = noHostFunctions;
        let resultType = if (declarations == null) {
          CelTypeSpec.dynType
        } else {
          host = try hostFunctions(declarations);
          expr = resolveCalls(parsed, env.container, host);
          try checkExpr(source, expr, env.container, declarations, used)
        };
        let hostIds = new MapBuilder<String, Boolean>();
        for (let entry of host.toList()) {
          for (let o of entry.value) { hostIds.set(o.id, used.has(o.id)); }
        }
        let patterns = new MapBuilder<String, Pattern>();
        literalPatterns(expr, patterns);
        this.source = source;
        this.env = env;
        this.resultType = resultType;
        this.expr = expr;
        this.patterns = patterns.toMap();
        this.host = host;
        this.hostIds = hostIds.toMap();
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
        let ids = functions.keys();
        for (var i = 0; i < ids.length; i += 1) {
          let id = ids[i];
          if (!hostIds.has(id)) { throw new CelEvaluationError("no overload '${id}' is declared"); }
        }
        for (let entry of hostIds.toList()) {
          if (entry.value && !functions.has(entry.key)) {
            throw new CelEvaluationError("no implementation bound for overload '${entry.key}'");
          }
        }
        let evaluator = new Evaluator(vars, env.container, patterns, host, functions, env.costLimit);
        let value = evaluator.eval(expr, null);
        if (evaluator.exceeded) { throw new CelEvaluationError(costExceeded.message); }
        if (value is CelError) { throw new CelEvaluationError(value.message); }
        value
      }

      /** The least and most evaluating may cost, in [cost units](cost.temper.md). */
      public estimateCost(): CelCostEstimate {
        estimateOf(expr, env.container, env.declarations)
      }
    }

Each literal pattern of a `matches` call in `e`, compiled, keyed by
its text.

    let literalPatterns(e: CelExpr, out: MapBuilder<String, Pattern>): Void {
      when (e) {
        is CelCall -> do {
          let target = e.target;
          if (target != null) { literalPatterns(target, out); }
          for (let arg of e.args) { literalPatterns(arg, out); }
          let n = e.args.length + (if (target == null) { 0 } else { 1 });
          if (e.function == "matches" && n == 2) {
            let pattern = e.args[e.args.length - 1];
            if (pattern is CelLiteral) {
              let value = pattern.value;
              if (value is CelString && !out.has(value.value)) {
                out.set(value.value, compilePattern(value.value));
              }
            }
          }
        }
        is CelSelect -> literalPatterns(e.operand, out);
        is CelListExpr -> for (let item of e.elements) { literalPatterns(item, out); };
        is CelMapExpr -> do {
          for (let key of e.keys) { literalPatterns(key, out); }
          for (let value of e.values) { literalPatterns(value, out); }
        }
        is CelStructExpr -> for (let value of e.values) { literalPatterns(value, out); };
        is CelComprehension -> for (let part of [e.iterRange, e.accuInit, e.loopCondition, e.loopStep, e.result]) {
          literalPatterns(part, out);
        };
        else -> do {}
      }
    }

## Scopes

Comprehension variables, innermost first, in front of the program's
variables.

    class Scope(
      public name: String,
      public value: CelValue,
      public parent: Scope?,
    ) {}

    let findLocal(scope: Scope?, name: String): CelValue? {
      if (scope == null) { return null; }
      if (scope.name == name) { return scope.value; }
      findLocal(scope.parent, name)
    }

## The evaluator

    class Evaluator(
      private vars: Mapped<String, CelValue>,
      private container: String,
      private patterns: Mapped<String, Pattern>,
      private host: Mapped<String, List<CelOverload>>,
      private functions: Mapped<String, CelImplementation>,
      private costLimit: Int?,
    ) {
      private var cost: Int = 0;
      /** Whether evaluation went past the cost limit, and stopped. */
      public var exceeded: Boolean = false;

Adds `n` to the cost, if there's a limit, and whether that goes past
it. Once past, everything is, so the error stops evaluation without
being absorbed.

      private charge(n: Int): Boolean {
        let limit = costLimit;
        if (limit == null) { return false; }
        if (exceeded || n > limit - cost) {
          exceeded = true;
          return true;
        }
        cost += n;
        false
      }

      public eval(e: CelExpr, scope: Scope?): CelValue {
        when (e) {
          is CelLiteral -> e.value;
          is CelIdent -> if (charge(1)) { costExceeded } else { ident(e.name, scope) };
          is CelSelect -> if (charge(1)) { costExceeded } else { select(e, scope) };
          is CelCall -> if (charge(1)) { costExceeded } else { call(e, scope) };
          is CelListExpr -> do {
            if (charge(1)) { return costExceeded; }
            let items = new ListBuilder<CelValue>();
            for (let el of e.elements) {
              let v = eval(el, scope);
              if (v is CelError) { return v; }
              items.add(v);
            }
            new CelList(items.toList())
          }
          is CelMapExpr -> do {
            if (charge(1)) { return costExceeded; }
            let keys = new ListBuilder<CelValue>();
            let values = new ListBuilder<CelValue>();
            for (var i = 0; i < e.keys.length; i += 1) {
              let k = eval(e.keys[i], scope);
              if (k is CelError) { return k; }
              let v = eval(e.values[i], scope);
              if (v is CelError) { return v; }
              keys.add(k);
              values.add(v);
            }
            celMapOf(keys.toList(), values.toList())
          }
          is CelComprehension -> comprehension(e, scope);
          is CelStructExpr -> new CelError("unknown type '${e.typeName}': Celvet has no message types yet");
          else -> new CelError("unknown expression");
        }
      }

### Names

A simple name is a comprehension variable if one is in scope. Otherwise,
as CEL resolves names in a container `a.b`, `x` is tried as `a.b.x`,
then `a.x`, then `x`; a leading dot skips both steps. A type's name,
such as `int`, is its type when no variable has it.

      private ident(name: String, scope: Scope?): CelValue {
        if (!startsWithText(name, ".")) {
          let local = findLocal(scope, name);
          if (local != null) { return local; }
        }
        let global = lookupGlobal(name);
        if (global != null) { return global; }
        let bare = withoutDot(name);
        if (isTypeName(bare)) { return new CelType(bare); }
        new CelError("undeclared reference to '${bare}' (in container '${container}')")
      }

      private lookupGlobal(name: String): CelValue? {
        if (startsWithText(name, ".")) {
          return variable(withoutDot(name));
        }
        var prefix = container;
        while (prefix != "") {
          let found = variable("${prefix}.${name}");
          if (found != null) { return found; }
          prefix = parentName(prefix);
        }
        variable(name)
      }

      private variable(name: String): CelValue? {
        if (vars.has(name)) { vars.get(name) orelse null } else { null }
      }

### Field selection

`a.b.c` may be one qualified variable name: the longest such name
wins, unless its first part is a comprehension variable. Otherwise the
operand is evaluated and its field selected, which only maps have:
`m.f` is `m['f']`, and `has(m.f)` whether that key is there.

      private select(e: CelSelect, scope: Scope?): CelValue {
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || findLocal(scope, firstPart(name)) == null)) {
            let found = lookupGlobal(name);
            if (found != null) { return found; }
          }
        }
        let operand = eval(e.operand, scope);
        when (operand) {
          is CelError -> operand;
          is CelMap -> do {
            let v = operand.lookup(new CelString(e.field));
            if (e.testOnly) {
              celBool(v != null)
            } else {
              v ?? new CelError("no such key: '${e.field}'")
            }
          }
          else -> new CelError("type '${typeName(operand)}' does not support field selection");
        }
      }

### Calls

The logical operators and the conditional decide for themselves which
arguments to use; every other function gets all its arguments
evaluated, and the first error among them is the result.

      private call(e: CelCall, scope: Scope?): CelValue {
        let args = e.args;
        if (e.target == null) {
          when (e.function) {
            "_&&_" -> return logical(args[0], args[1], scope, false);
            "_||_" -> return logical(args[0], args[1], scope, true);
            "_?_:_" -> do {
              let c = eval(args[0], scope);
              return when (c) {
                is CelBool -> eval(if (c.value) { args[1] } else { args[2] }, scope);
                is CelError -> c;
                else -> noOverload("_?_:_", [c]);
              };
            }
            "@not_strictly_false" -> do {
              let v = eval(args[0], scope);
              return if (v is CelBool) { v } else if (exceeded) { costExceeded } else { celTrue };
            }
            else -> do {}
          }
        }
        let values = new ListBuilder<CelValue>();
        let target = e.target;
        if (target != null) {
          let t = eval(target, scope);
          if (t is CelError) { return t; }
          values.add(t);
        }
        for (let a of args) {
          let v = eval(a, scope);
          if (v is CelError) { return v; }
          values.add(v);
        }
        let argValues = values.toList();
        let result = callAny(e.function, target != null, argValues);
        if (costLimit != null && charge(extraCost(e.function, argValues, result))) { return costExceeded; }
        result
      }

      private callAny(name: String, member: Boolean, args: List<CelValue>): CelValue {
        let overloads = host.get(name) orelse null;
        if (overloads != null) {
          let result = callHost(name, overloads, member, args, functions);
          if (result != null) { return result; }
          if (!standardOverloads.has(name)) { return noOverload(name, args); }
        }
        callFunction(name, args, patterns)
      }

`&&` and `||` are commutative: the value that decides the result
(`false` for `&&`, `true` for `||`) wins from either side, even over an
error on the other; otherwise an error passes on.

      private logical(left: CelExpr, right: CelExpr, scope: Scope?, decider: Boolean): CelValue {
        let name = if (decider) { "_||_" } else { "_&&_" };
        let l = eval(left, scope);
        if (exceeded) { return costExceeded; }
        if (isBool(l, decider)) { return celBool(decider); }
        let r = eval(right, scope);
        if (exceeded) { return costExceeded; }
        if (isBool(r, decider)) { return celBool(decider); }
        if (l is CelError) { return l; }
        if (r is CelError) { return r; }
        if (l is CelBool && r is CelBool) { return celBool(!decider); }
        noOverload(name, [l, r])
      }

### Comprehensions

      private comprehension(e: CelComprehension, scope: Scope?): CelValue {
        let range = eval(e.iterRange, scope);
        if (range is CelError) { return range; }
        let items: List<CelValue> = when (range) {
          is CelList -> range.items;
          is CelMap -> range.keys;
          else -> return noOverload("comprehension", [range]);
        };
        var accu = eval(e.accuInit, scope);
        for (let item of items) {
          if (exceeded) { return costExceeded; }
          let s = new Scope(e.iterVar, item, new Scope(e.accuVar, accu, scope));
          let more = eval(e.loopCondition, s);
          if (isBool(more, false)) { break; }
          accu = eval(e.loopStep, s);
        }
        eval(e.result, new Scope(e.accuVar, accu, scope))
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

    let run(source: String): String {
      do {
        outcome(CelProgram.compile(source), noVars)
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
