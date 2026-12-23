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
expand as `macros` or stay plain calls, and the
[`declarations`](declarations.temper.md) to check against, if any. It's
a property bag, written `{ container: "com.example" }`.

    export class CelEnv(
      public container: String = "",
      public macros: Boolean = true,
      public declarations: CelDeclarations? = null,
    ) {}

    let defaultEnv = new CelEnv();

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

      private constructor(source: String, env: CelEnv): Void throws CelvetError {
        let expr = try new Parser(source, env.macros).parseAll();
        let declarations = env.declarations;
        let resultType = if (declarations == null) {
          CelTypeSpec.dynType
        } else {
          try checkExpr(source, expr, env.container, declarations)
        };
        let patterns = new MapBuilder<String, Pattern>();
        literalPatterns(expr, patterns);
        this.source = source;
        this.env = env;
        this.resultType = resultType;
        this.expr = expr;
        this.patterns = patterns.toMap();
      }

      /** Compiles `source` in `env`, or throws why it isn't valid CEL. */
      public static compile(source: String, env: CelEnv = defaultEnv): CelProgram throws CelvetError {
        try new CelProgram(source, env)
      }

      /** The value of the expression with `vars`, or throws why it has none. */
      public evaluate(vars: Mapped<String, CelValue>): CelValue throws CelEvaluationError {
        let value = new Evaluator(vars, env.container, patterns).eval(expr, null);
        if (value is CelError) { throw new CelEvaluationError(value.message); }
        value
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
    ) {
      public eval(e: CelExpr, scope: Scope?): CelValue {
        when (e) {
          is CelLiteral -> e.value;
          is CelIdent -> ident(e.name, scope);
          is CelSelect -> select(e, scope);
          is CelCall -> call(e, scope);
          is CelListExpr -> do {
            let items = new ListBuilder<CelValue>();
            for (let el of e.elements) {
              let v = eval(el, scope);
              if (v is CelError) { return v; }
              items.add(v);
            }
            new CelList(items.toList())
          }
          is CelMapExpr -> do {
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
              return if (v is CelBool) { v } else { celTrue };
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
        callFunction(e.function, values.toList(), patterns)
      }

`&&` and `||` are commutative: the value that decides the result
(`false` for `&&`, `true` for `||`) wins from either side, even over an
error on the other; otherwise an error passes on.

      private logical(left: CelExpr, right: CelExpr, scope: Scope?, decider: Boolean): CelValue {
        let name = if (decider) { "_||_" } else { "_&&_" };
        let l = eval(left, scope);
        if (isBool(l, decider)) { return celBool(decider); }
        let r = eval(right, scope);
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
