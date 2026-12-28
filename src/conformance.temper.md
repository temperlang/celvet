# Conformance harness

CEL's conformance suite, converted to JSON (`tests/conformance/`) and
from there to Temper tests (`conformance-*.temper.md`) by the scripts
in `scripts/`, runs here: each case's expression, with its bindings,
must give its expected value, or an error where it expects one. Only
that an error happens is checked, not its message, which each
implementation words its own way.

Each case runs twice, unchecked and checked against its declarations,
unless it's marked to run one way only: `check` is `both`,
`unchecked`, or `checked`, which checks without evaluating. Checked,
the program's `resultType` must be the case's `type`, when it has one.

Values in the cases are written as CEL expressions (`[1, 2u]`,
`double("NaN")`), which Celvet itself evaluates, so the cases test
literals as a side effect; the hand-written tests check literals
directly too.

The generated cases are object literals, leaving out the defaults:
`cases.add({ name: "basic/x", expr: "1 + x", bindings: ["x", "2"], expected: "3" })`.
A case with no expected value or error expects `true`.

    class ConformanceCase(
      public name: String,
      public expr: String,
      public macros: Boolean = true,
      public container: String = "",
      // Names and values in turn: `["x", "1u", "y", "[]"]`.
      public bindings: List<String> = [],
      public expectError: Boolean = false,
      public expected: String = "true",
      // Declarations as `var;name;type` or
      // `fun;name;overload id;global or member;result;parameters...`.
      public decls: List<String> = [],
      public check: String = "both",
      public type: String = "",
    ) {}

Runs every case, and gives a report of those that fail, or the empty
string when all pass.

    let runConformance(cases: List<ConformanceCase>): String {
      let failures = new ListBuilder<String>();
      for (let c of cases) {
        let problem = runCase(c);
        if (problem != "") {
          failures.add("${c.name}: ${problem}");
        }
      }
      if (failures.isEmpty) { return ""; }
      let shown = failures.toList().slice(0, 25.min(failures.length));
      "${failures.length.toString()} of ${cases.length.toString()} cases failed:\n${shown.join("\n", fn (s: String): String { s })}"
    }

    let runCase(c: ConformanceCase): String {
      let vars = new MapBuilder<String, CelValue>();
      for (var i = 0; i + 1 < c.bindings.length; i += 2) {
        let value = literal(c.bindings[i + 1]);
        if (value is CelError) { return "bad binding ${c.bindings[i]}: ${c.bindings[i + 1]}"; }
        vars.set(c.bindings[i], value);
      }
      if (c.check != "checked") {
        let problem = runOnce(c, vars, null);
        if (problem != "") { return "unchecked: ${problem}"; }
      }
      if (c.check != "unchecked") {
        let problem = runOnce(c, vars, declarationsOf(c.decls));
        if (problem != "") { return "checked: ${problem}"; }
      }
      ""
    }

    let runOnce(c: ConformanceCase, vars: Mapped<String, CelValue>, declarations: CelDeclarations?): String {
      let program = do {
        CelProgram.compile(c.expr, { container: c.container, macros: c.macros, declarations, extensions: celGoExtensions() })
      } catch (e) {
        return if (c.expectError) { "" } else { "${describe(e)} in ${c.expr}" };
      };
      if (declarations != null && c.type != "" && program.resultType.toString() != c.type) {
        return "${c.expr} has type ${program.resultType.toString()}, not ${c.type}";
      }
      if (c.check == "checked") { return ""; }
      let result = do {
        program.evaluate(vars)
      } catch (e) {
        return if (c.expectError) { "" } else { "${c.expr} gave error(${e.message})" };
      };
      if (c.expectError) {
        return "${c.expr} gave ${result.toString()}, not an error";
      }
      let expected = literal(c.expected);
      if (expected is CelError) { return "bad expected value ${c.expected}"; }
      if (sameValue(result, expected)) { "" } else { "${c.expr} gave ${result.toString()}, not ${expected.toString()}" }
    }

    let literal(text: String): CelValue {
      do {
        CelProgram.compile(text).evaluate(new Map<String, CelValue>([]))
      } catch (e) {
        new CelError(describe(e))
      }
    }

An error as text, for reports.

    let describe(e: CelvetError): String {
      when (e) {
        is CelSyntaxError -> "syntax error: ${e.toString()}";
        is CelEvaluationError -> e.message;
        is CelCheckError -> "check error: ${e.message}";
        is CelDeclarationError -> "declaration error: ${e.message}";
      }
    }

The declarations a case's strings give, overloads gathered by function
name.

    let declarationsOf(decls: List<String>): CelDeclarations {
      let variables = new ListBuilder<CelVariable>();
      let names = new ListBuilder<String>();
      let overloads = new MapBuilder<String, ListBuilder<CelOverload>>();
      for (let decl of decls) {
        let f = decl.split(";");
        if (f[0] == "var") {
          variables.add(new CelVariable(f[1], typeSpec(f[2])));
        } else {
          if (!overloads.has(f[1])) {
            names.add(f[1]);
            overloads.set(f[1], new ListBuilder<CelOverload>());
          }
          let params = f.slice(5, f.length).map { (p: String): CelTypeSpec => typeSpec(p) };
          (overloads.get(f[1]) orelse panic()).add(new CelOverload(f[2], params, typeSpec(f[4]), f[3] == "member"));
        }
      }
      let functions = names.toList().map { (name: String): CelFunction =>
        new CelFunction(name, (overloads.get(name) orelse panic()).toList())
      };
      new CelDeclarations(variables.toList(), functions)
    }

A type from CEL's type syntax, read with Celvet's own parser, since
`map(string, list(T))` parses as calls: one capital letter is a type
parameter, and any other unknown name an opaque type.

    let typeSpec(text: String): CelTypeSpec {
      let e = new Parser(text, false).parseAll() orelse panic();
      typeOfExpr(e)
    }

    let typeOfExpr(e: CelExpr): CelTypeSpec {
      when (e) {
        is CelCall -> do {
          let params = e.args.map { (a: CelExpr): CelTypeSpec => typeOfExpr(a) };
          let target = e.target;
          let name = if (target == null) { e.function } else { "${qualifiedName(target) ?? ""}.${e.function}" };
          when (name) {
            "list" -> CelTypeSpec.listOf(params[0]);
            "map" -> CelTypeSpec.mapOf(params[0], params[1]);
            "type" -> CelTypeSpec.typeOf(params[0]);
            else -> CelTypeSpec.opaque(name, params);
          }
        }
        else -> do {
          let name = qualifiedName(e) ?? "";
          when (name) {
            "bool" -> CelTypeSpec.boolType;
            "int" -> CelTypeSpec.intType;
            "uint" -> CelTypeSpec.uintType;
            "double" -> CelTypeSpec.doubleType;
            "string" -> CelTypeSpec.stringType;
            "bytes" -> CelTypeSpec.bytesType;
            "null_type" -> CelTypeSpec.nullType;
            "dyn" -> CelTypeSpec.dynType;
            "type" -> CelTypeSpec.typeType;
            else -> if (name.countBetween(String.begin, name.end) == 1 && name >= "A" && name <= "Z") {
              CelTypeSpec.param(name)
            } else {
              CelTypeSpec.opaque(name)
            };
          }
        }
      }
    }

Values are the same when they have the same type and value: unlike
`==`, `1` and `1u` differ, but NaN is the same as NaN.

    let sameValue(a: CelValue, b: CelValue): Boolean {
      if (typeName(a) != typeName(b)) { return false; }
      when (a) {
        is CelDouble -> do {
          let x = a.value;
          let y = (b as CelDouble).value orelse panic();
          x == NaN && y == NaN || compareDoubles(x, y) == 0
        }
        is CelList -> do {
          let other = (b as CelList) orelse panic();
          if (a.items.length != other.items.length) { return false; }
          for (var i = 0; i < a.items.length; i += 1) {
            if (!sameValue(a.items[i], other.items[i])) { return false; }
          }
          true
        }
        is CelMap -> do {
          let other = (b as CelMap) orelse panic();
          if (a.length != other.length) { return false; }
          for (var i = 0; i < a.keys.length; i += 1) {
            let found = other.lookup(a.keys[i]);
            if (found == null || !sameValue(a.values[i], found)) { return false; }
          }
          true
        }
        is CelError -> false;
        else -> celEquals(a, b);
      }
    }
