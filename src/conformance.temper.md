# Conformance harness

CEL's conformance suite, converted to JSON (`tests/conformance/`) and
from there to Temper tests (`conformance-*.temper.md`) by the scripts
in `scripts/`, runs here: each case's expression, with its bindings,
must give its expected value, or an error where it expects one. Only
that an error happens is checked, not its message, which each
implementation words its own way.

Values in the cases are written as CEL expressions (`[1, 2u]`,
`double("NaN")`), which Celvet itself evaluates, so the cases test
literals as a side effect; the hand-written tests check literals
directly too.

    class ConformanceCase(
      public name: String,
      public expr: String,
      public macros: Boolean,
      public container: String,
      // Names and values in turn: `["x", "1u", "y", "[]"]`.
      public bindings: List<String>,
      public expectError: Boolean,
      public expected: String,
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
      let program = do {
        CelProgram.compile(c.expr, { container: c.container, macros: c.macros })
      } catch (e) {
        return if (c.expectError) { "" } else { "${describe(e)} in ${c.expr}" };
      };
      let result = do {
        program.evaluate(vars)
      } catch (e) {
        return if (c.expectError) { "" } else { "${c.expr} gave error(${e.message})" };
      };
      if (c.expectError) {
        return "${c.expr} gave ${show(result)}, not an error";
      }
      let expected = literal(c.expected);
      if (expected is CelError) { return "bad expected value ${c.expected}"; }
      if (sameValue(result, expected)) { "" } else { "${c.expr} gave ${show(result)}, not ${show(expected)}" }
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

A value as text, for reports: CEL syntax, mostly, with `d` after a
double.

    let show(v: CelValue): String {
      when (v) {
        is CelNull -> "null";
        is CelBool -> if (v.value) { "true" } else { "false" };
        is CelInt -> v.value.toString();
        is CelUint -> "${uintToString(v.bits)}u";
        is CelDouble -> "${formatDouble(v.value)}d";
        is CelString -> "\"${v.value}\"";
        is CelBytes -> "b[${v.bytes.join(" ", fn (b: Int): String { b.toString() })}]";
        is CelList -> "[${v.items.join(", ", fn (x: CelValue): String { show(x) })}]";
        is CelMap -> do {
          let parts = new ListBuilder<String>();
          for (var i = 0; i < v.keys.length; i += 1) {
            parts.add("${show(v.keys[i])}: ${show(v.values[i])}");
          }
          "{${parts.join(", ", fn (s: String): String { s })}}"
        }
        is CelType -> "type(${v.name})";
        is CelError -> "error(${v.message})";
        else -> "?";
      }
    }
