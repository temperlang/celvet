# The math extension

cel-go's math extension (`ext.Math()`, which Kubernetes enables), at
the version CEL's conformance suite expects: functions under `math.`
on numbers.

- `math.greatest(...)` and `math.least(...)` take one or more numbers,
  or one list of them, of any numeric types, and give the greatest or
  least, of its own type: `math.greatest(1, 2u, 0.5)` is `2u`. They're
  macros, as in cel-go: with one argument, a number or a list,
  `math.@max(x)`; with two, `math.@max(a, b)`; with more,
  `math.@max([a, b, ...])`. An argument that's a literal must be a
  number (a syntax error otherwise), and an empty list is an error.
  With `macros: false`, they're unknown functions.
- `math.ceil`, `math.floor`, `math.round` (half away from zero), and
  `math.trunc` round a double; `math.isNaN`, `math.isInf`, and
  `math.isFinite` test one.
- `math.abs` and `math.sign` take any number (`math.abs` of the least
  int overflows).
- `math.bitAnd`, `math.bitOr`, `math.bitXor`, and `math.bitNot` on ints
  or uints, and `math.bitShiftLeft` and `math.bitShiftRight` by an
  int: a shift of 64 or more gives 0, a negative one is an error, and
  a right shift of an int is logical (zeros come in), as in cel-go.

Left out: `math.sqrt` (the extension's version 2), which the suite
doesn't test.

## Functions

`args` are never errors, as for every standard function.

    let mathFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnMathMax || code == fnMathMin) {
        let sign = if (code == fnMathMax) { 1 } else { -1 };
        if (n == 1) {
          if (isNumber(a)) { return a; }
          if (a is CelList) { return extreme(name, (a as CelList orelse panic()).items, sign); }
          return noOverload(name, args);
        }
        return if (n == 2 && isNumber(a) && isNumber(args[1])) { extreme(name, args, sign) } else { noOverload(name, args) };
      }
      if (n == 1) {
        return when (code) {
          fnMathCeil, fnMathFloor, fnMathRound, fnMathTrunc -> if (a is CelDouble) { new CelDouble(rounded(code, a.value)) } else { noOverload(name, args) };
          fnMathIsNaN -> if (a is CelDouble) { celBool(a.value == NaN) } else { noOverload(name, args) };
          fnMathIsInf -> if (a is CelDouble) { celBool(a.value == Infinity || a.value == -Infinity) } else { noOverload(name, args) };
          fnMathIsFinite -> if (a is CelDouble) { celBool(isFinite(a.value)) } else { noOverload(name, args) };
          fnMathAbs -> when (a) {
            is CelInt -> if (a.value < 0i64) { negateInt(a.value) } else { a };
            is CelUint -> a;
            is CelDouble -> new CelDouble(a.value.abs());
            else -> noOverload(name, args);
          };
          fnMathSign -> when (a) {
            is CelInt -> new CelInt(if (a.value > 0i64) { 1i64 } else if (a.value < 0i64) { -1i64 } else { 0i64 });
            is CelUint -> new CelUint(if (a.bits == 0i64) { 0i64 } else { 1i64 });
            is CelDouble -> new CelDouble(if (a.value == NaN) { a.value } else if (a.value > 0.0) { 1.0 } else if (a.value < 0.0) { -1.0 } else { 0.0 });
            else -> noOverload(name, args);
          };
          fnMathBitNot -> when (a) {
            is CelInt -> new CelInt(~a.value);
            is CelUint -> new CelUint(~a.bits);
            else -> noOverload(name, args);
          };
          else -> noOverload(name, args);
        };
      }
      let b = args[1];
      if (n != 2) { return noOverload(name, args); }
      when (code) {
        fnMathBitAnd, fnMathBitOr, fnMathBitXor -> when (a) {
          is CelInt -> if (b is CelInt) { new CelInt(bitwise(code, a.value, b.value)) } else { noOverload(name, args) };
          is CelUint -> if (b is CelUint) { new CelUint(bitwise(code, a.bits, b.bits)) } else { noOverload(name, args) };
          else -> noOverload(name, args);
        };
        fnMathBitShiftLeft, fnMathBitShiftRight -> do {
          if (!(b is CelInt)) { return noOverload(name, args); }
          let by = (b as CelInt orelse panic()).value;
          let bits = when (a) {
            is CelInt -> a.value;
            is CelUint -> a.bits;
            else -> return noOverload(name, args);
          };
          if (by < 0i64) { return new CelError("${name}() negative offset: ${by.toString()}"); }
          let shifted = if (by >= 64i64) {
            0i64
          } else if (code == fnMathBitShiftLeft) {
            bits << (by.toInt32() orelse panic())
          } else {
            bits >>> (by.toInt32() orelse panic())
          };
          if (a is CelInt) { new CelInt(shifted) } else { new CelUint(shifted) }
        }
        else -> noOverload(name, args);
      }
    }

The greatest of `items` for `sign` 1, or the least for -1; the first
of equals. They must be numbers, and none NaN.

    let extreme(name: String, items: List<CelValue>, sign: Int): CelValue {
      if (items.isEmpty) { return new CelError("${name}(list) argument must not be empty"); }
      var best = items[0];
      for (let item of items) {
        if (!isNumber(item)) { return noOverload(name, [item]); }
        let c = compareNumbers(item, best);
        if (c == 2) { return new CelError("NaN values cannot be ordered: ${name}"); }
        if (c == sign) { best = item; }
      }
      best
    }

    let isFinite(x: Float64): Boolean { x != NaN && x != Infinity && x != -Infinity }

`x` rounded as `code` says, as Go's `math` package does: NaN, the
infinities, and the zeros stay as they are.

    let rounded(code: Int, x: Float64): Float64 {
      if (!isFinite(x) || isZero(x)) { return x; }
      let whole = truncate(x);
      when (code) {
        fnMathCeil -> if (whole < x) { whole + 1.0 } else { whole };
        fnMathFloor -> if (whole > x) { whole - 1.0 } else { whole };
        fnMathRound -> if ((x - whole).abs() >= 0.5) { whole + (if (x < 0.0) { -1.0 } else { 1.0 }) } else { whole };
        else -> whole;
      }
    }

    let bitwise(code: Int, a: Int64, b: Int64): Int64 {
      when (code) {
        fnMathBitAnd -> a & b;
        fnMathBitOr -> a | b;
        else -> a ^ b;
      }
    }

The codes of the extension's functions, from fnMathMax to
fnMathBitShiftRight, which the [planner](plan.temper.md) looks up by
name.

    let fnMathMax = 200;
    let fnMathMin = 201;
    let fnMathCeil = 202;
    let fnMathFloor = 203;
    let fnMathRound = 204;
    let fnMathTrunc = 205;
    let fnMathIsNaN = 206;
    let fnMathIsInf = 207;
    let fnMathIsFinite = 208;
    let fnMathAbs = 209;
    let fnMathSign = 210;
    let fnMathBitAnd = 211;
    let fnMathBitOr = 212;
    let fnMathBitXor = 213;
    let fnMathBitNot = 214;
    let fnMathBitShiftLeft = 215;
    let fnMathBitShiftRight = 216;

    let addMathCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("math.@max", fnMathMax);
      codes.set("math.@min", fnMathMin);
      codes.set("math.ceil", fnMathCeil);
      codes.set("math.floor", fnMathFloor);
      codes.set("math.round", fnMathRound);
      codes.set("math.trunc", fnMathTrunc);
      codes.set("math.isNaN", fnMathIsNaN);
      codes.set("math.isInf", fnMathIsInf);
      codes.set("math.isFinite", fnMathIsFinite);
      codes.set("math.abs", fnMathAbs);
      codes.set("math.sign", fnMathSign);
      codes.set("math.bitAnd", fnMathBitAnd);
      codes.set("math.bitOr", fnMathBitOr);
      codes.set("math.bitXor", fnMathBitXor);
      codes.set("math.bitNot", fnMathBitNot);
      codes.set("math.bitShiftLeft", fnMathBitShiftLeft);
      codes.set("math.bitShiftRight", fnMathBitShiftRight);
    }

## The extension

An [extension object](extensions.temper.md), which `mathExtension()`
gives.

    export let mathExtension(): CelExtension { new MathExtension() }

    class MathExtension extends Extension {
      public get name(): String { "math" }
      public functions(): List<CelFunction> { mathFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addMathCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { mathFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { mathCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { mathEstimate(name, args) }
      public get hasMacros(): Boolean { true }

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError {
        if (namespaceOf(target) != "math" || name != "greatest" && name != "least") { return null; }
        let problem = mathMacroProblem(target.offset, name, args);
        if (problem != null) { throw parser.failAt(problem.message, problem.offset); }
        try parser.rise(below + 1, target.offset);
        mathMacro(target.offset, name, args)
      }
    }

## The macros

`math.greatest(...)` and `math.least(...)` as cel-go expands them.
Their arguments are checked first, as cel-go checks them: a literal
must be a number, and a single argument a number or a list literal of
them, unless it's a name or a call, whose type isn't known yet.
`mathMacroProblem` gives the syntax error's message and offset, or
null when there's none.

    class MacroProblem(public message: String, public offset: Int) {}

    let mathMacroProblem(offset: Int, name: String, args: List<CelExpr>): MacroProblem? {
      let label = "math.${name}()";
      if (args.isEmpty) { return new MacroProblem("${label} requires at least one argument", offset); }
      if (args.length == 1) {
        let arg = args[0];
        if (!isNumericList(arg) && !mayBeNumeric(arg)) { return new MacroProblem("${label} invalid single argument value", arg.offset); }
        return null;
      }
      for (let arg of args) {
        if (!mayBeNumeric(arg)) { return new MacroProblem("${label} simple literal arguments must be numeric", arg.offset); }
      }
      null
    }

    let mathMacro(offset: Int, name: String, args: List<CelExpr>): CelExpr {
      let function = if (name == "greatest") { "math.@max" } else { "math.@min" };
      if (args.length <= 2) { return new CelCall(offset, null, function, args); }
      new CelCall(offset, null, function, [listExpr(offset, args)])
    }

Whether `e` may be a number: a numeric literal, or anything but a
literal or a list, map, or message literal.

    let mayBeNumeric(e: CelExpr): Boolean {
      when (e) {
        is CelLiteral -> isNumber(e.value);
        is CelListExpr -> false;
        is CelMapExpr -> false;
        is CelStructExpr -> false;
        else -> true;
      }
    }

Whether `e` is a nonempty list literal of things that may be numbers
(a constant list is folded into one literal).

    let isNumericList(e: CelExpr): Boolean {
      when (e) {
        is CelListExpr -> do {
          if (e.elements.isEmpty) { return false; }
          for (let x of e.elements) {
            if (!mayBeNumeric(x)) { return false; }
          }
          true
        }
        is CelLiteral -> do {
          let v = e.value;
          if (!(v is CelList)) { return false; }
          let items = (v as CelList orelse panic()).items;
          if (items.isEmpty) { return false; }
          for (let x of items) {
            if (!isNumber(x)) { return false; }
          }
          true
        }
        else -> false;
      }
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.
`math.@max` and `math.@min` of two numbers of different types give
`dyn`, since either may win.

    let mathFunctions(): List<CelFunction> {
      [
        fun("math.@max", extremes("max")),
        fun("math.@min", extremes("min")),
        fun("math.ceil", [ov("math_ceil_double", [tDouble], tDouble)]),
        fun("math.floor", [ov("math_floor_double", [tDouble], tDouble)]),
        fun("math.round", [ov("math_round_double", [tDouble], tDouble)]),
        fun("math.trunc", [ov("math_trunc_double", [tDouble], tDouble)]),
        fun("math.isInf", [ov("math_isInf_double", [tDouble], tBool)]),
        fun("math.isNaN", [ov("math_isNaN_double", [tDouble], tBool)]),
        fun("math.isFinite", [ov("math_isFinite_double", [tDouble], tBool)]),
        fun("math.abs", [
          ov("math_abs_double", [tDouble], tDouble),
          ov("math_abs_int", [tInt], tInt),
          ov("math_abs_uint", [tUint], tUint),
        ]),
        fun("math.sign", [
          ov("math_sign_double", [tDouble], tDouble),
          ov("math_sign_int", [tInt], tInt),
          ov("math_sign_uint", [tUint], tUint),
        ]),
        fun("math.bitAnd", bitPairs("bitAnd")),
        fun("math.bitOr", bitPairs("bitOr")),
        fun("math.bitXor", bitPairs("bitXor")),
        fun("math.bitNot", [
          ov("math_bitNot_int_int", [tInt], tInt),
          ov("math_bitNot_uint_uint", [tUint], tUint),
        ]),
        fun("math.bitShiftLeft", [
          ov("math_bitShiftLeft_int_int", [tInt, tInt], tInt),
          ov("math_bitShiftLeft_uint_int", [tUint, tInt], tUint),
        ]),
        fun("math.bitShiftRight", [
          ov("math_bitShiftRight_int_int", [tInt, tInt], tInt),
          ov("math_bitShiftRight_uint_int", [tUint, tInt], tUint),
        ]),
      ]
    }

`math_@max_double` and the rest: one number, two of the same or
different types, or a list.

    let extremes(which: String): List<CelOverload> {
      let out = new ListBuilder<CelOverload>();
      let numbers = [tDouble, tInt, tUint];
      for (let t of numbers) { out.add(ov("math_@${which}_${t.name}", [t], t)); }
      for (let t of numbers) { out.add(ov("math_@${which}_${t.name}_${t.name}", [t, t], t)); }
      for (let a of [tInt, tDouble, tUint]) {
        for (let b of [tUint, tDouble, tInt]) {
          if (a.name != b.name) { out.add(ov("math_@${which}_${a.name}_${b.name}", [a, b], tDyn)); }
        }
      }
      for (let t of numbers) { out.add(ov("math_@${which}_list_${t.name}", [CelTypeSpec.listOf(t)], t)); }
      out.toList()
    }

    let bitPairs(which: String): List<CelOverload> {
      [ov("math_${which}_int_int", [tInt, tInt], tInt), ov("math_${which}_uint_uint", [tUint, tUint], tUint)]
    }

## Costs

cel-go's: each call costs 1 but `math.@max` and `math.@min` of a list,
which cost 1 + the list's size.

    let mathCost(code: Int, args: List<CelValue>): Int {
      if ((code == fnMathMax || code == fnMathMin) && args.length == 1 && args[0] is CelList) {
        return 1 + valueSize(args[0]);
      }
      1
    }

    let mathEstimate(name: String, args: List<Estimate>): Estimate? {
      if (name != "math.@max" && name != "math.@min") { return null; }
      if (args.length != 1 || isKnownOther(args[0].type, ["list"])) { return null; }
      let a = args[0];
      if (isKnown(a.type, ["list"])) {
        return new Estimate(plusCost(1.0, a.minSize), plusCost(1.0, a.maxSize), 1.0, 1.0, null);
      }
      new Estimate(1.0, plusCost(1.0, a.maxSize), 1.0, 1.0, null)
    }

## Tests

Beside the conformance suite's `math_ext` cases: the macros' checks,
rounding, and edges of the bit operations.

    test("greatest and least") {
      assert(run("math.greatest(1, 2u, 0.5)") == "2u");
      assert(run("math.least(1, 2u, 0.5)") == "0.5");
      assert(run("math.greatest(1, 1.0)") == "1");
      assert(run("math.least([3, 1, 2])") == "1");
      assert(run("math.greatest(dyn([]))") == "error(math.@max(list) argument must not be empty)");
      assert(run("math.greatest(dyn(['a']))") == "error(found no matching overload for 'math.@max' applied to '(string)')");
      assert(run("math.least(1.0, double('NaN'))") == "error(NaN values cannot be ordered: math.@min)");
      assert(run("math.greatest()") == "syntax error at 0: math.greatest() requires at least one argument");
      assert(run("math.greatest('a')") == "syntax error at 14: math.greatest() invalid single argument value");
      assert(run("math.least([])") == "syntax error at 11: math.least() invalid single argument value");
      assert(run("math.least(1, 'a')") == "syntax error at 14: math.least() simple literal arguments must be numeric");
      assert(run("math.greatest(1, [2])") == "syntax error at 17: math.greatest() simple literal arguments must be numeric");
    }

With macros off, `math.greatest` is no function, as in cel-go, so
`math` is read as a variable; the other functions still work.

    test("math without macros") {
      let env: CelEnv = { macros: false, extensions: [mathExtension()] };
      assert(outcome(CelProgram.compile("math.abs(-1)", env) orelse panic(), noVars) == "1");
      assert(outcome(CelProgram.compile("math.greatest(1, 2)", env) orelse panic(), noVars) == "error(undeclared reference to 'math' (in container ''))");
    }

    test("rounding") {
      assert(run("math.round(2.5)") == "3.0");
      assert(run("math.round(-2.5)") == "-3.0");
      assert(run("math.round(0.49999999999999994)") == "0.0");
      assert(run("math.floor(-0.5)") == "-1.0");
      assert(run("math.ceil(4503599627370497.0)") == "4.503599627370497e+15");
      assert(run("math.trunc(double('-Infinity'))") == "double(\"-Infinity\")");
      assert(run("math.sign(double('NaN'))") == "double(\"NaN\")");
      assert(run("math.isFinite(1.0 / 0.0)") == "false");
    }

    test("bits") {
      assert(run("math.bitShiftLeft(1, 63)") == "-9223372036854775808");
      assert(run("math.bitShiftLeft(1, 64)") == "0");
      assert(run("math.bitShiftRight(-1, 63)") == "1");
      assert(run("math.bitShiftRight(-1, 0)") == "-1");
      assert(run("math.bitShiftLeft(1, -2)") == "error(math.bitShiftLeft() negative offset: -2)");
      assert(run("math.bitXor(5u, 3u)") == "6u");
      assert(run("math.bitAnd(1, 1u)") == "error(found no matching overload for 'math.bitAnd' applied to '(int, uint)')");
      assert(run("math.abs(-9223372036854775808)") == "error(integer overflow)");
    }

    test("checked math") {
      assert(checked("math.greatest(1, 2)") == "int");
      assert(checked("math.greatest(1, 2u)") == "dyn");
      assert(checked("math.least([1.5, 2.5])") == "double");
      assert(checked("math.least(1, 2, 3)") == "int");
      assert(checked("math.abs(1u)") == "uint");
      assert(checked("math.ceil(1)") == "1:1: found no matching overload for 'math.ceil' applied to '(int)'");
    }

    test("math costs") {
      assert(actualCost("math.abs(x)") == 2);
      assert(actualCost("math.greatest(xs)") == 5);
      assert(actualCost("math.greatest(1, 2, 3)") == 14);
      assert(estimated("math.greatest(xs)") == "2..5");
    }
