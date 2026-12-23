# Host functions

A host adds functions of its own by declaring them, as
[`CelFunction`s](declarations.temper.md#variables-and-functions) in
its environment's declarations, and giving their implementations when
a program is evaluated, each bound to its overload's id
([decision 3](../docs/checker-design.md#decisions)). Declarations stay
plain data, and one compiled program can run with different
implementations.

An implementation takes the call's arguments, a receiver's first, and
gives its value, or a `CelError`, which is a value like any other
error: `&&` and `||` may absorb it. Arguments are never errors, which
pass on before the call, as for the standard library's functions.

    export @fun interface CelImplementation(args: List<CelValue>): CelValue;

    let noImplementations = new Map<String, CelImplementation>([]);

## Declaring

Overloads of one function must not overlap after type erasure, as the
language definition requires, so that a value's type picks at most
one: list and map types lose their parameters, and `dyn` and type
parameters match anything. Ids name overloads across all functions, so
two may not share one, the standard library's and the extensions'
included. Compiling in an environment whose declarations break either
rule throws a `CelDeclarationError`.

    export class CelDeclarationError(
      public message: String,
    ) extends CelvetError {
      public toString(): String { message }
    }

The host's overloads, checked against each other and the standard
library's, by name.

    let hostFunctions(declarations: CelDeclarations): Map<String, List<CelOverload>> throws CelDeclarationError {
      let ids = new MapBuilder<String, Boolean>();
      let byName = new MapBuilder<String, ListBuilder<CelOverload>>();
      for (let f of declarations.functions) {
        if (!byName.has(f.name)) { byName.set(f.name, new ListBuilder<CelOverload>()); }
        let declared = byName.get(f.name) orelse panic();
        let standard = standardOverloads.get(f.name) orelse [];
        for (let o of f.overloads) {
          if (ids.has(o.id) || standardIds.has(o.id)) {
            throw new CelDeclarationError("overload id '${o.id}' is declared twice");
          }
          ids.set(o.id, true);
          for (let other of standard) { try checkOverlap(f.name, other, o); }
          for (let other of declared.toList()) { try checkOverlap(f.name, other, o); }
          declared.add(o);
        }
      }
      let out = new MapBuilder<String, List<CelOverload>>();
      for (let entry of byName.toList()) { out.set(entry.key, entry.value.toList()); }
      out.toMap()
    }

    let checkOverlap(name: String, a: CelOverload, b: CelOverload): Void throws CelDeclarationError {
      if (a.member != b.member || a.parameters.length != b.parameters.length) { return; }
      for (var i = 0; i < a.parameters.length; i += 1) {
        let p = a.parameters[i];
        let q = b.parameters[i];
        if (!isWild(p) && !isWild(q) && p.name != q.name) { return; }
      }
      throw new CelDeclarationError("overloads '${a.id}' and '${b.id}' of '${name}' overlap after type erasure");
    }

Whether a parameter type takes any value: `dyn`, or a type parameter.

    let isWild(t: CelTypeSpec): Boolean { t.isParameter || isDynType(t) }

    let standardOverloads: Map<String, List<CelOverload>> = doPure {
      let functions = new MapBuilder<String, ListBuilder<CelOverload>>();
      for (let f of builtinFunctions) { addOverloads(functions, f); }
      let out = new MapBuilder<String, List<CelOverload>>();
      for (let entry of functions.toList()) { out.set(entry.key, entry.value.toList()); }
      out.toMap()
    };

    let standardIds: Map<String, Boolean> = doPure {
      let out = new MapBuilder<String, Boolean>();
      for (let f of builtinFunctions) {
        for (let o of f.overloads) { out.set(o.id, true); }
      }
      out.toMap()
    };

## Names

A function's name may be qualified, as `acme.twice`, and calls find it
as names of variables are found: `acme.twice(x)` parses as a call of
`twice` on `acme`, but when `acme` isn't a comprehension variable and
`acme.twice` resolves to a declared function, it's a call of that
function; and `twice(x)` in container `acme.app` tries `acme.app.twice`,
then `acme.twice`, then `twice`. Before checking, every call is
renamed to the function it resolves to, so the checker and the
evaluator see the full names.

    let resolveCalls(e: CelExpr, container: String, functions: Mapped<String, List<CelOverload>>): CelExpr {
      new Resolver(container, functions).resolve(e, [])
    }

    class Resolver(
      private container: String,
      private functions: Mapped<String, List<CelOverload>>,
    ) {
      public resolve(e: CelExpr, locals: List<String>): CelExpr {
        when (e) {
          is CelCall -> do {
            let args = all(e.args, locals);
            let target = e.target;
            if (target == null) {
              let name = resolveFunction(e.function, container, functions) ?? e.function;
              return new CelCall(e.offset, null, name, args);
            }
            let q = qualifiedName(target);
            if (q != null && (startsWithText(q, ".") || !isOneOf(firstPart(q), locals))) {
              let name = resolveFunction("${q}.${e.function}", container, functions);
              if (name != null) { return new CelCall(e.offset, null, name, args); }
            }
            new CelCall(e.offset, resolve(target, locals), e.function, args)
          }
          is CelSelect -> new CelSelect(e.offset, resolve(e.operand, locals), e.field, e.testOnly, e.optional);
          is CelListExpr -> new CelListExpr(e.offset, all(e.elements, locals), e.optionals);
          is CelMapExpr -> new CelMapExpr(e.offset, all(e.keys, locals), all(e.values, locals), e.optionals);
          is CelStructExpr -> new CelStructExpr(e.offset, e.typeName, e.fields, all(e.values, locals));
          is CelComprehension -> do {
            let withAccu = plus(locals, e.accuVar);
            let withBoth = plus(withAccu, e.iterVar);
            new CelComprehension(
              e.offset, e.iterVar, resolve(e.iterRange, locals), e.accuVar, resolve(e.accuInit, locals),
              resolve(e.loopCondition, withBoth), resolve(e.loopStep, withBoth), resolve(e.result, withAccu),
            )
          }
          else -> e;
        }
      }

      private plus(names: List<String>, name: String): List<String> {
        let out = new ListBuilder<String>();
        out.addAll(names);
        out.add(name);
        out.toList()
      }

      private all(es: List<CelExpr>, locals: List<String>): List<CelExpr> {
        es.map { (x: CelExpr): CelExpr => resolve(x, locals) }
      }
    }

The declared function `name` means in `container`, or null.

    let resolveFunction(name: String, container: String, functions: Mapped<String, List<CelOverload>>): String? {
      if (startsWithText(name, ".")) {
        let bare = withoutDot(name);
        return if (isFunctionName(bare, functions)) { bare } else { null };
      }
      var prefix = container;
      while (prefix != "") {
        let qualified = "${prefix}.${name}";
        if (isFunctionName(qualified, functions)) { return qualified; }
        prefix = parentName(prefix);
      }
      if (isFunctionName(name, functions)) { name } else { null }
    }

    let isFunctionName(name: String, functions: Mapped<String, List<CelOverload>>): Boolean {
      functions.has(name) || standardOverloads.has(name)
    }

## Calling

The overload of `overloads` that `args`' values fit, or null if none
fits. A value fits a type when its runtime type is the type erased (a
list for any `list(T)`), or the type is `dyn` or a parameter. No value
has an opaque type yet, until host objects come, so opaque types are
for checking only.

    let hostOverload(overloads: List<CelOverload>, member: Boolean, args: List<CelValue>): CelOverload? {
      for (let o of overloads) {
        if (o.member != member || o.parameters.length != args.length) { continue; }
        var fits = true;
        for (var i = 0; i < args.length; i += 1) {
          if (!valueFits(args[i], o.parameters[i])) {
            fits = false;
            break;
          }
        }
        if (fits) { return o; }
      }
      null
    }

Overload `o` called with `args`, by its implementation in `impls`. The
result must fit the overload's result type.

    let callOverload(o: CelOverload, args: List<CelValue>, impls: Mapped<String, CelImplementation>): CelValue {
      let impl = impls.get(o.id) orelse null;
      if (impl == null) { return new CelError("no implementation bound for overload '${o.id}'"); }
      let result = impl(args);
      if (result is CelError || valueFits(result, o.result)) { return result; }
      new CelError("overload '${o.id}' gave ${typeName(result)}, not ${o.result.toString()}")
    }

    let valueFits(v: CelValue, t: CelTypeSpec): Boolean {
      isWild(t) || typeName(v) == t.name
    }

## Tests

    let tInt = CelTypeSpec.intType;
    let tStr = CelTypeSpec.stringType;
    let tList = CelTypeSpec.listOf(CelTypeSpec.dynType);

    let hostDeclarations = new CelDeclarations(
      [new CelVariable("name", tStr), new CelVariable("d", CelTypeSpec.dynType)],
      [
        new CelFunction("shout", [new CelOverload("shout_string", [tStr], tStr)]),
        new CelFunction("repeat", [new CelOverload("string_repeat_int", [tStr, tInt], tStr, true)]),
        new CelFunction("acme.twice", [new CelOverload("acme_twice_int", [tInt], tInt)]),
        new CelFunction("describe", [
          new CelOverload("describe_int", [tInt], tStr),
          new CelOverload("describe_string", [tStr], tStr),
          new CelOverload("describe_list", [tList], tStr),
        ]),
        new CelFunction("fails", [new CelOverload("fails", [], CelTypeSpec.boolType)]),
      ],
    );

    let hostImplementations(): Map<String, CelImplementation> {
      let impls = new MapBuilder<String, CelImplementation>();
      impls.set("shout_string", fn (args: List<CelValue>): CelValue {
        new CelString("${(args[0] as CelString orelse panic()).value}!")
      });
      impls.set("string_repeat_int", fn (args: List<CelValue>): CelValue {
        let s = (args[0] as CelString orelse panic()).value;
        let n = (args[1] as CelInt orelse panic()).value.toInt32Unsafe();
        let out = new StringBuilder();
        for (var i = 0; i < n; i += 1) { out.append(s); }
        new CelString(out.toString())
      });
      impls.set("acme_twice_int", fn (args: List<CelValue>): CelValue {
        new CelInt((args[0] as CelInt orelse panic()).value * 2i64)
      });
      impls.set("describe_int", fn (args: List<CelValue>): CelValue { new CelString("an int") });
      impls.set("describe_string", fn (args: List<CelValue>): CelValue { new CelString("a string") });
      impls.set("describe_list", fn (args: List<CelValue>): CelValue { new CelString("a list") });
      impls.set("fails", fn (args: List<CelValue>): CelValue { new CelError("it failed") });
      impls.toMap()
    }

The value of `source`, or its error, in an environment with the host
declarations and `container`, run with `impls`.

    let hostRun(
      source: String,
      impls: Mapped<String, CelImplementation> = hostImplementations(),
      container: String = "",
    ): String {
      let env: CelEnv = { container: container, declarations: hostDeclarations };
      let vars = new MapBuilder<String, CelValue>();
      vars.set("name", new CelString("ada"));
      vars.set("d", new CelInt(3i64));
      do {
        (CelProgram.compile(source, env).evaluate(vars, impls)).toString()
      } catch (e) {
        when (e) {
          is CelEvaluationError -> "error: ${e.message}";
          is CelDeclarationError -> "declaration error: ${e.message}";
          is CelvetError -> "compile error: ${e.message}";
          else -> "other";
        }
      }
    }

Global and receiver styles, by the declared overload's `member`.

    test("host functions run") {
      assert(hostRun("shout(name)") == "\"ada!\"");
      assert(hostRun("name.repeat(2)") == "\"adaada\"");
      assert(hostRun("shout(name.repeat(2)) + '?'") == "\"adaada!?\"");
      assert(hostRun("[1, 2].map(x, shout(string(x)))") == "[\"1!\", \"2!\"]");
    }

A namespaced function, `acme.twice`, is called as `acme.twice(x)`, or
as `twice(x)` in container `acme`, or a container inside it, resolved
as variables are: the container's names first, then outward.

    test("namespaced host functions") {
      assert(hostRun("acme.twice(4)") == "8");
      assert(hostRun("twice(4)", hostImplementations(), "acme") == "8");
      assert(hostRun("twice(4)", hostImplementations(), "acme.app") == "8");
      assert(hostRun(".acme.twice(4)", hostImplementations(), "acme") == "8");
      assert(hostRun("twice(4)") == "compile error: undeclared reference to 'twice' (in container '')");
      assert(hostRun("[2].map(acme, acme.twice(1))") == "compile error: undeclared reference to 'twice' (in container '')");
    }

An argument whose static type is `dyn` picks its overload when the
program runs, by its value's type: overloads never overlap after
erasure, so at most one fits.

    test("host overloads dispatch on values") {
      assert(hostRun("describe(1)") == "\"an int\"");
      assert(hostRun("describe(d)") == "\"an int\"");
      assert(hostRun("describe(dyn('x'))") == "\"a string\"");
      assert(hostRun("describe(dyn([1]))") == "\"a list\"");
      assert(hostRun("describe(dyn(1u))") == "error: found no matching overload for 'describe' applied to '(uint)'");
    }

An implementation's error is a value, as the standard library's are.

    test("host errors are values") {
      assert(hostRun("fails()") == "error: it failed");
      assert(hostRun("fails() || true") == "true");
    }

An overload may declare what a call to it costs, beyond its
arguments (1 if not), for [cost](cost.temper.md) limits and estimates.

    test("host functions cost what they declare") {
      let env: CelEnv = { declarations: new CelDeclarations([new CelVariable("name", tStr)], [
        new CelFunction("shout", [new CelOverload("shout_string", [tStr], tStr, false, 5)]),
        new CelFunction("describe", [
          new CelOverload("describe_int", [tInt], tStr, false, 2),
          new CelOverload("describe_string", [tStr], tStr, false, 7),
        ]),
      ]) };
      let shout = CelProgram.compile("shout(name)", env) orelse panic();
      assert(shout.estimateCost().toString() == "6..6");
      assert((CelProgram.compile("describe(dyn(name))", env) orelse panic()).estimateCost().toString() == "4..9");
      let vars = new MapBuilder<String, CelValue>();
      vars.set("name", new CelString("ada"));
      let impls = new MapBuilder<String, CelImplementation>();
      impls.set("shout_string", fn (args: List<CelValue>): CelValue { new CelString("ada!") });
      let limited: CelEnv = { declarations: env.declarations, costLimit: 5 };
      let result = do { CelProgram.compile("shout(name)", limited).evaluate(vars, impls.toMap()).toString() } catch (e) {
        when (e) { is CelEvaluationError -> e.message; else -> "other"; }
      };
      assert(result == "actual cost limit exceeded") { result }
      let enough: CelEnv = { declarations: env.declarations, costLimit: 6 };
      assert((CelProgram.compile("shout(name)", enough).evaluate(vars, impls.toMap()) orelse panic()).toString() == "\"ada!\"");
    }

Every overload a program may call needs its implementation, and every
implementation a declared overload; an implementation must give a value
of its declared result type.

    test("host bindings are checked") {
      let none = new Map<String, CelImplementation>([]);
      assert(hostRun("shout(name)", none) == "error: no implementation bound for overload 'shout_string'");
      assert(hostRun("1 + 2", none) == "3");
      let extra = new MapBuilder<String, CelImplementation>();
      extra.set("shout_strings", fn (args: List<CelValue>): CelValue { args[0] });
      assert(hostRun("1 + 2", extra.toMap()) == "error: no overload 'shout_strings' is declared");
      let wrong = new MapBuilder<String, CelImplementation>();
      wrong.set("shout_string", fn (args: List<CelValue>): CelValue { new CelInt(1i64) });
      assert(hostRun("shout(name)", wrong.toMap()) == "error: overload 'shout_string' gave int, not string");
      let unchecked = CelProgram.compile("1") orelse panic();
      let result = do { unchecked.evaluate(new Map<String, CelValue>([]), hostImplementations()).toString() } catch (e) {
        when (e) { is CelEvaluationError -> e.message; else -> "other"; }
      };
      assert(result == "no overload 'shout_string' is declared") { result }
    }

Overloads of one function must not overlap after type erasure, where
list and map types lose their parameters and `dyn` and type parameters
match anything, so that a value always picks one; nor may two share an
id.

    let declare(functions: List<CelFunction>): String {
      let env: CelEnv = { declarations: new CelDeclarations([], functions) };
      do { CelProgram.compile("1", env).resultType.toString() } catch (e) {
        when (e) { is CelDeclarationError -> e.message; else -> "other"; }
      }
    }

    test("overlapping overloads are rejected") {
      assert(declare([new CelFunction("f", [
        new CelOverload("f_list_int", [CelTypeSpec.listOf(tInt)], tInt),
        new CelOverload("f_list_string", [CelTypeSpec.listOf(tStr)], tInt),
      ])]) == "overloads 'f_list_int' and 'f_list_string' of 'f' overlap after type erasure");
      assert(declare([new CelFunction("f", [
        new CelOverload("f_int", [tInt], tInt),
        new CelOverload("f_a", [CelTypeSpec.param("A")], tInt),
      ])]) == "overloads 'f_int' and 'f_a' of 'f' overlap after type erasure");
      assert(declare([new CelFunction("size", [new CelOverload("size_text", [tStr], tInt)])]) ==
        "overloads 'size_string' and 'size_text' of 'size' overlap after type erasure");
      assert(declare([
        new CelFunction("f", [new CelOverload("f_int", [tInt], tInt)]),
        new CelFunction("g", [new CelOverload("f_int", [tStr], tInt)]),
      ]) == "overload id 'f_int' is declared twice");
      assert(declare([new CelFunction("f", [
        new CelOverload("f_int", [tInt], tInt),
        new CelOverload("int_f", [tInt], tInt, true),
        new CelOverload("f_int_int", [tInt, tInt], tInt),
        new CelOverload("f_string", [tStr], tInt),
      ])]) == "int");
    }
