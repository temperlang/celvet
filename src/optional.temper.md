# Optional values

CEL's optional types, as cel-go's optional library
(`cel.OptionalTypes()`, which Kubernetes enables) defines them: a
value that may be absent, for reading data that may not be there
without `has()` before every step.

- `optional.of(x)` holds `x`, `optional.none()` holds nothing, and
  `optional.ofNonZeroValue(x)` holds `x` unless it's a zero value
  (null, `false`, `0`, `0u`, `0.0`, an empty string, bytes, list, or
  map, the zero duration, or the epoch).
- `o.hasValue()` says whether it holds one, `o.value()` gives it (an
  error for none), `o.orValue(d)` gives it or `d`, and `o.or(p)` gives
  `o` if it holds one, or `p`. `or` and `orValue` evaluate their
  argument only when `o` is empty, as cel-go does.
- `o.optMap(x, e)` is `e` with `x` as the value, wrapped in an
  optional, and `o.optFlatMap(x, e)` is `e` itself, an optional; both
  give none for none. They're macros (with `macros: false`, plain
  calls).
- `a.?f` is `optional.of(a.f)` when `a` has the field `f`, and none
  when it hasn't; `a[?k]` likewise, for a key or an index. Selecting
  or indexing an optional is optional too, so once a chain is optional
  it stays so: `a.?b.c` is `a.?b.?c`, and `optional.of(m)['k']` is
  `m[?'k']`.
- In literals, `[?e]` adds `e`'s value only if it has one, and
  `{?k: e}` the entry only if `e` has one; `e` must be an optional.
- Two optionals are equal when both are empty, or both hold equal
  values; an optional never equals anything else. `type(o)` is
  `optional_type`, and the checker's type for one holding a `T` is
  `optional_type(T)`.

They're always on: cel-go enables the syntax with the library, but
Celvet has no syntax it would clash with, and a host's function or
variable named `optional` would be unusual. Calls `optional.of(x)`,
`optional.none()`, and `optional.ofNonZeroValue(x)` are those
functions whatever `optional` is, as cel-go resolves a namespaced
function before a variable.

A host makes optionals with `new CelOptional(value)`, or
`celOptionalNone`; `value` is null in an empty one. Its `toString()`
is CEL text, as every value's is: `optional.of(1)`,
`optional.none()`. Optionals have no JSON form.

    export class CelOptional(
      /** What it holds, or null if it's empty. */
      public value: CelValue?,
    ) extends CelValue {
      public toString(): String { celText(this) }
    }

    export let celOptionalNone = new CelOptional(null);

    let optionalTypeName = "optional_type";

## Functions

`args` are never errors here, as for every standard function.

    let optionalFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (code == fnOptionalNone) {
        return if (args.isEmpty) { celOptionalNone } else { noOverload(name, args) };
      }
      if (args.isEmpty) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnOptionalOf || code == fnOptionalOfNonZeroValue || code == fnOptionalOfNonZeroValueCelGo) {
        if (args.length != 1) { return noOverload(name, args); }
        return if (code == fnOptionalOf || !isZeroValue(a, code == fnOptionalOfNonZeroValueCelGo)) { new CelOptional(a) } else { celOptionalNone };
      }
      if (code == fnOptIndex) {
        return if (args.length == 2) { optionalIndex(a, args[1], name) } else { noOverload(name, args) };
      }
      if (!(a is CelOptional)) { return noOverload(name, args); }
      let o = a as CelOptional orelse panic();
      let held = o.value;
      if (args.length == 1) {
        when (code) {
          fnHasValue -> return celBool(held != null);
          fnValue -> return held ?? new CelError("optional.none() dereference");
          else -> do {}
        }
      }
      if (args.length == 2) {
        let b = args[1];
        when (code) {
          fnOr -> return if (held != null) { o } else if (b is CelOptional) { b } else { noOverload(name, args) };
          fnOrValue -> return held ?? b;
          else -> do {}
        }
      }
      noOverload(name, args)
    }

What `or` and `orValue` give without their argument: an optional
that holds a value decides them.

    let optionalShortCut(code: Int, receiver: CelOptional): CelValue? {
      let held = receiver.value;
      if (held == null) { return null; }
      if (code == fnOr) { receiver } else { held }
    }

cel-go's zero values (its `Zeroer`s). The zero timestamp is the
epoch, as protobuf's default is and cel-go's documentation says, or,
for `celGo`, Go's zero time, year 1, as cel-go's code takes it.

    let isZeroValue(v: CelValue, celGo: Boolean): Boolean {
      when (v) {
        is CelNull -> true;
        is CelBool -> !v.value;
        is CelInt -> v.value == 0i64;
        is CelUint -> v.bits == 0i64;
        is CelDouble -> isZero(v.value);
        is CelString -> v.value == "";
        is CelBytes -> v.bytes.isEmpty;
        is CelList -> v.items.isEmpty;
        is CelMap -> v.length == 0;
        is CelTimestamp -> v.seconds == (if (celGo) { goZeroSeconds } else { 0i64 }) && v.nanos == 0;
        is CelDuration -> v.seconds == 0i64 && v.nanos == 0;
        else -> false;
      }
    }

Go's zero time, `0001-01-01T00:00:00Z`, in seconds since the epoch.

    let goZeroSeconds = -62135596800i64;

## Selection and indexing

`operand.?field`, or `operand.field` on an optional `operand`: the
field's value, held in an optional, or none when the map hasn't it,
or the operand is empty. With `testOnly`, `has(...)`, whether it's
there. Only maps have fields, so selecting from anything else is an
error, as it is without `?`.

    let optionalSelect(operand: CelValue, field: CelString, testOnly: Boolean): CelValue {
      if (operand is CelOptional) {
        let held = (operand as CelOptional orelse panic()).value;
        if (held == null) { return if (testOnly) { celFalse } else { celOptionalNone }; }
        return selectIfPresent(held, field, testOnly);
      }
      selectIfPresent(operand, field, testOnly)
    }

    let selectIfPresent(target: CelValue, field: CelString, testOnly: Boolean): CelValue {
      when (target) {
        is CelMap -> do {
          let v = target.lookup(field);
          if (testOnly) { celBool(v != null) } else if (v == null) { celOptionalNone } else { new CelOptional(v) }
        }
        else -> new CelError("type '${typeName(target)}' does not support field selection");
      }
    }

`container[?key]`, or `container[key]` on an optional `container`: the
item, held in an optional, or none when there's no such key or index,
or the container is empty. An index of the wrong type is still an
error.

    let optionalIndex(container: CelValue, key: CelValue, name: String): CelValue {
      if (container is CelOptional) {
        let held = (container as CelOptional orelse panic()).value;
        if (held == null) { return celOptionalNone; }
        return indexIfPresent(held, key, name);
      }
      indexIfPresent(container, key, name)
    }

    let indexIfPresent(target: CelValue, key: CelValue, name: String): CelValue {
      when (target) {
        is CelList -> do {
          let i = listIndex(key);
          if (i == null) { return new CelError("invalid_argument: no such overload for list index '${typeName(key)}'"); }
          if (i < 0i64 || i >= target.items.length.toInt64()) { return celOptionalNone; }
          new CelOptional(target.items[i.toInt32() orelse panic()])
        }
        is CelMap -> do {
          let v = target.lookup(key);
          if (v == null) { celOptionalNone } else { new CelOptional(v) }
        }
        else -> noOverload(name, [target, key]);
      }
    }

## Tests

Beside the conformance suite's `optionals` cases: the functions, the
syntax, chaining, printing, and checking.

    test("optional functions") {
      assert(run("optional.of(1)") == "optional.of(1)");
      assert(run("optional.none()") == "optional.none()");
      assert(run("optional.of(optional.none())") == "optional.of(optional.none())");
      assert(run("optional.of(1).hasValue() && !optional.none().hasValue()") == "true");
      assert(run("optional.of('a').value()") == "\"a\"");
      assert(run("optional.none().value()") == "error(optional.none() dereference)");
      assert(run("optional.none().orValue(2)") == "2");
      assert(run("optional.of(1).orValue(2)") == "1");
      assert(run("optional.none().or(optional.of(3))") == "optional.of(3)");
      assert(run("optional.of(1).or(optional.of(3))") == "optional.of(1)");
      assert(run("optional.of(1 / 0)") == "error(division by zero)");
      assert(run("1.hasValue()") == "error(found no matching overload for 'hasValue' applied to '(int)')");
    }

`or` and `orValue` look at their argument only when the optional is
empty, so an error there is no error.

    test("or and orValue short-circuit") {
      assert(run("optional.of(1).or(optional.of(1 / 0))") == "optional.of(1)");
      assert(run("optional.of(1).orValue(1 / 0)") == "1");
      assert(run("optional.none().orValue(1 / 0)") == "error(division by zero)");
      assert(isError("1.or(optional.none())"));
      assert(isError("optional.none().or(1)"));
    }

Zero values are null, `false`, `0`, `0u`, `0.0`, `""`, `b""`, empty
lists and maps, the zero duration, and the epoch.

    test("ofNonZeroValue") {
      for (let zero of ["null", "false", "0", "0u", "0.0", "-0.0", "''", "b''", "[]", "{}", "duration('0s')", "timestamp(0)"]) {
        assert(run("optional.ofNonZeroValue(${zero})") == "optional.none()") { zero }
      }
      for (let value of ["true", "1", "1u", "0.5", "'a'", "b'a'", "[0]", "{0: 0}", "duration('1ns')", "timestamp(1)", "int", "optional.none()"]) {
        assert(run("optional.ofNonZeroValue(${value}).hasValue()") == "true") { value }
      }
    }

With [`celGoCompatible`](eval.temper.md#cel-go-compatibility), or
Kubernetes' environment, the zero timestamp is Go's, year 1, and the
epoch is a value; the rest are as above.

    test("cel-go's zero timestamp") {
      let envs: List<CelEnv> = [{ celGoCompatible: true }, extensionsEnv(["kubernetes"]), extensionsEnv(["kubernetes"], new CelDeclarations([]))];
      for (let env of envs) {
        assert(runIn("optional.ofNonZeroValue(timestamp('0001-01-01T00:00:00Z'))", env) == "optional.none()");
        assert(runIn("optional.ofNonZeroValue(timestamp(0)).hasValue()", env) == "true");
        assert(runIn("optional.ofNonZeroValue(timestamp('0001-01-01T00:00:00.000000001Z')).hasValue()", env) == "true");
        assert(runIn("[optional.ofNonZeroValue(0), optional.ofNonZeroValue(duration('0s'))]", env) == "[optional.none(), optional.none()]");
      }
      assert(run("optional.ofNonZeroValue(timestamp('0001-01-01T00:00:00Z')).hasValue()") == "true");
    }

`a.?b` and `a[?k]` are optional: empty when the key or index isn't
there. Once a chain is optional it stays so, so `a.?b.c` is
`a.?b.?c`.

    test("optional selection and index") {
      assert(run("{'a': 1}.?a") == "optional.of(1)");
      assert(run("{'a': 1}.?b") == "optional.none()");
      assert(run("{'a': {'b': 2}}.?a.b") == "optional.of(2)");
      assert(run("{'a': {}}.?a.b.c") == "optional.none()");
      assert(run("[1, 2][?1]") == "optional.of(2)");
      assert(run("[1, 2][?2]") == "optional.none()");
      assert(run("[1, 2][?-1]") == "optional.none()");
      assert(run("{1: 'x'}[?1u]") == "optional.of(\"x\")");
      assert(run("optional.of([1])[0]") == "optional.of(1)");
      assert(run("optional.of([1])[1]") == "optional.none()");
      assert(run("optional.none()[0]") == "optional.none()");
      assert(run("optional.of({'a': 1}).a") == "optional.of(1)");
      assert(isError("[1][?'a']"));
      assert(isError("(1).?a"));
      // An error passes on through `.?`.
      assert(run("{'a': {}}.b.?c") == "error(no such key: 'b')");
      assert(isError("optional.of(1).a"));
      assert(run("has(optional.of({'a': 1}).a) && !has(optional.none().a)") == "true");
      assert(run("{'a': 1}.? a") == "optional.of(1)");
      assert(run("has({'a': 1}.?a)") == "syntax error at 0: invalid argument to has() macro");
    }

`[?x]` adds `x`'s value, if any, and `{?k: v}` the entry, if `v` has a
value; both must be optional.

    test("optional elements and entries") {
      assert(run("[1, ?optional.of(2), ?optional.none(), 3]") == "[1, 2, 3]");
      assert(run("{'a': 1, ?'b': optional.none(), ?'c': optional.of(3)}") == "{\"a\": 1, \"c\": 3}");
      assert(run("[?{'a': 1}.?a, ?{'a': 1}.?b]") == "[1]");
      assert(isError("[?1]"));
      assert(isError("{?'a': 1}"));
      assert(run("[?1 / 0]") == "error(division by zero)");
    }

`optMap` and `optFlatMap` apply to an optional's value, if any.

    test("optMap and optFlatMap") {
      assert(run("optional.of(2).optMap(x, x * 3)") == "optional.of(6)");
      assert(run("optional.none().optMap(x, x * 3)") == "optional.none()");
      assert(run("optional.of(2).optFlatMap(x, x > 1 ? optional.of(x) : optional.none())") == "optional.of(2)");
      assert(run("optional.of(0).optFlatMap(x, optional.ofNonZeroValue(x))") == "optional.none()");
      assert(run("optional.of(2).optMap(x, [x].map(y, y + x))") == "optional.of([4])");
      assert(run("optional.of(2).optMap(1, 1)") == "syntax error at 14: argument must be a simple name");
    }

Equality looks inside: two optionals are equal when both are empty,
or both hold equal values.

    test("equality and types") {
      assert(run("optional.of(1) == optional.of(1.0)") == "true");
      assert(run("optional.none() == optional.none()") == "true");
      assert(run("optional.none() != optional.of(null)") == "true");
      assert(run("optional.of(1) == 1") == "false");
      assert(run("type(optional.of(1)) == optional_type") == "true");
      assert(run("optional_type") == "optional_type");
    }

Hosts make optionals with `CelOptional`: `null` for an empty one.

    test("host values") {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("o", new CelOptional(new CelInt(5i64)));
      vars.set("e", celOptionalNone);
      let program = CelProgram.compile("o.orValue(0) + e.orValue(1)") orelse panic();
      assert(outcome(program, vars) == "6");
      assert(celOptionalNone.toString() == "optional.none()");
      let value = (program.evaluate(vars) orelse panic());
      assert(value is CelInt);
    }

Checked, an optional's type is `optional_type(T)`.

    test("checked optionals") {
      assert(checked("optional.of(1)") == "optional_type(int)");
      assert(checked("optional.none()") == "optional_type(dyn)");
      assert(checked("optional.of('a').value()") == "string");
      assert(checked("optional.of('a').orValue('b')") == "string");
      assert(checked("{'a': 1}.?a") == "optional_type(int)");
      assert(checked("{'a': {'b': 1}}.?a.b") == "optional_type(int)");
      assert(checked("[1][?0]") == "optional_type(int)");
      assert(checked("optional.of([1])[0]") == "optional_type(int)");
      assert(checked("[?optional.of(1), 2]") == "list(int)");
      assert(checked("{?'a': optional.of(1)}") == "map(string, int)");
      assert(checked("optional.of(2).optMap(x, x * 3)") == "optional_type(int)");
      assert(checked("optional.of(1) == optional.none()") == "bool");
      assert(checked("optional_type") == "type(optional_type(dyn))");
      assert(checked("[?1]") == "1:3: expected type 'optional_type(int)' but found 'int'");
      assert(checked("{?'a': 1}") == "1:8: expected type 'optional_type(int)' but found 'int'");
      assert(checked("optional.of(1).orValue('a')") == "1:15: found no matching overload for 'orValue' applied to 'optional_type(int).(string)'");
      assert(checked("(1).?a") == "1:4: type 'int' does not support field selection");
      assert(CelTypeSpec.optionalOf(CelTypeSpec.intType).toString() == "optional_type(int)");
    }

Optional functions cost 1, as calls do, and an optional selection or
index 1, as a plain one does.

    test("optional costs") {
      assert(actualCost("optional.of(1)") == 1);
      assert(actualCost("m.?a") == 2);
      assert(actualCost("xs[?5]") == 2);
      assert(actualCost("optional.of(1).orValue(x + 1)") == 2);
      assert(actualCost("optional.none().orValue(x + 1)") == 4);
      assert(estimated("optional.of(1).orValue(x + 1)") == "2..4");
      assert(estimated("m.?a.orValue(0)") == "3..3");
    }
