# Evaluation tests

Hand-written checks beside the [conformance suite](conformance.temper.md),
for what it doesn't cover or covers only through Celvet's own
literals.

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

    test("literals") {
      assert(run("-9223372036854775808") == "-9223372036854775808");
      assert(run("0x7fffffffffffffff") == "9223372036854775807");
      assert(run("18446744073709551615u") == "18446744073709551615u");
      assert(run("0xFFFFFFFFFFFFFFFFu") == "18446744073709551615u");
      assert(run(".5") == "0.5");
      assert(run("1e3") == "1000.0");
      assert(run("'\\x41\\101\\u0041\\U0001F600'") == "\"AAA\u{1F600}\"");
      assert(run("b'\\xff\\377\u{E9}'") == "b\"\\xff\\xff\\xc3\\xa9\"");
      assert(run("r'\\n'") == "\"\\\\n\"");
      assert(run("'''a\nb'''") == "\"a\\nb\"");
    }

    test("syntax errors") {
      assert(run("9223372036854775808") == "syntax error at 0: int literal out of range");
      assert(run("18446744073709551616u") == "syntax error at 0: uint literal out of range");
      assert(run("1 +") == "syntax error at 3: unexpected end of input");
      assert(run("'\\uD800'") == "syntax error at 1: invalid code point");
      assert(run("[1, 2") == "syntax error at 5: expected ']' at end of input");
      assert(run("a.true") == "syntax error at 2: expected a field name after '.'");
      assert(run("if") == "syntax error at 0: reserved identifier 'if'");
      assert(run("has(a)") == "syntax error at 0: invalid argument to has() macro");
      assert(run("[1].all(x.y, true)") == "syntax error at 3: argument must be a simple name");
      assert(run("1 = 2") == "syntax error at 2: unexpected character '='");
    }

An expression is at most 100 levels deep, both in how its brackets
nest and in its tree, so a long chain of operators, prefixes,
selections, or indexes is a syntax error rather than a host stack
overflow, at compile or evaluation. Chains of `&&` and `||` are the
exception: the parser balances them, as cel-go does, so any number of
terms is fine.

    let repeated(text: String, count: Int): String {
      let out = new StringBuilder();
      for (var i = 0; i < count; i += 1) { out.append(text); }
      out.toString()
    }

    let tooDeep(source: String): Boolean {
      let outcome = run(source);
      startsWithText(outcome, "syntax error at ") && outcome.indexOf(": expression nested too deeply") is StringIndex
    }

    test("nesting is bounded") {
      assert(run("1${repeated(" + 1", 99)}") == "100");
      assert(run("1${repeated(" + 1", 100)}") == "syntax error at 398: expression nested too deeply");
      assert(run("${repeated("-", 99)}1") == "-1");
      assert(tooDeep("${repeated("-", 100)}x"));
      assert(run("${repeated("!", 99)}true") == "false");
      assert(tooDeep("${repeated("!", 100)}true"));
      assert(isError("!!1") && isError("--'a'"));
      assert(run("${repeated("(", 99)}1${repeated(")", 99)}") == "1");
      assert(tooDeep("${repeated("(", 100)}1${repeated(")", 100)}"));
      assert(run("${repeated("[", 99)}1${repeated("]", 99)}") == "${repeated("[", 99)}1${repeated("]", 99)}");
      assert(tooDeep("${repeated("[", 100)}1${repeated("]", 100)}"));
      assert(run("${repeated("int(", 99)}1${repeated(")", 99)}") == "1");
      assert(tooDeep("${repeated("int(", 100)}1${repeated(")", 100)}"));
      assert(run("${repeated("[", 50)}1${repeated("]", 50)}${repeated("[0]", 49)}") == "[1]");
      assert(tooDeep("a${repeated("[0]", 100)}"));
      assert(tooDeep("a${repeated(".b", 100)}"));
      assert(tooDeep("a${repeated(".f()", 100)}"));
    }

    test("long chains are bounded") {
      assert(tooDeep("1${repeated(" + 1", 2999)}"));
      assert(tooDeep("1${repeated(" * 1", 2999)}"));
      assert(tooDeep("1${repeated(" < 1", 2999)}"));
      assert(tooDeep("${repeated("-", 3000)}1"));
      assert(tooDeep("${repeated("!", 3000)}true"));
      assert(tooDeep("a${repeated(".b", 3000)}"));
      assert(tooDeep("a${repeated("[0]", 3000)}"));
      assert(tooDeep("${repeated("(", 3000)}1${repeated(")", 3000)}"));
      assert(tooDeep("${repeated("[", 3000)}1${repeated("]", 3000)}"));
      assert(run("false${repeated(" || false", 2998)} || true") == "true");
      assert(run("true${repeated(" && true", 2999)}") == "true");
      assert(run("true${repeated(" && 1 / 0 == 1", 3000)} && false") == "false");
      assert(run("${repeated("1 == 1 && ", 3000)}1 + 1 == 2") == "true");
    }

    test("integer overflow is an error") {
      assert(isError("9223372036854775807 + 1"));
      assert(isError("-9223372036854775808 - 1"));
      assert(isError("-(-9223372036854775808)"));
      assert(isError("-9223372036854775808 / -1"));
      assert(run("-9223372036854775808 % -1") == "0");
      assert(isError("3037000500 * 3037000500"));
      assert(run("3037000499 * 3037000499") == "9223372030926249001");
      assert(run("-3037000499 * 3037000499") == "-9223372030926249001");
      assert(isError("18446744073709551615u + 1u"));
      assert(isError("0u - 1u"));
      assert(isError("4294967296u * 4294967296u"));
      assert(run("4294967295u * 4294967297u") == "18446744073709551615u");
      assert(run("18446744073709551615u / 10u") == "1844674407370955161u");
      assert(run("18446744073709551615u % 10u") == "5u");
      assert(run("18446744073709551615u / 9223372036854775808u") == "1u");
    }

    test("doubles follow IEEE") {
      assert(run("1.0 / 0.0") == "double(\"Infinity\")");
      assert(run("-1.0 / 0.0") == "double(\"-Infinity\")");
      assert(run("1.0 / -0.0") == "double(\"-Infinity\")");
      assert(run("0.0 / 0.0") == "double(\"NaN\")");
      assert(run("double('NaN') == double('NaN')") == "false");
      assert(run("-0.0 == 0.0") == "true");
      assert(run("double('NaN') < 1.0 || double('NaN') >= 1.0") == "false");
    }

    test("string(double) as cel-go formats") {
      assert(run("string(123.456)") == "\"123.456\"");
      assert(run("string(-0.0045)") == "\"-0.0045\"");
      assert(run("string(100000.0)") == "\"100000\"");
      assert(run("string(1000000.0)") == "\"1e+06\"");
      assert(run("string(0.0001)") == "\"0.0001\"");
      assert(run("string(0.00001)") == "\"1e-05\"");
      assert(run("string(1.5e300)") == "\"1.5e+300\"");
      assert(run("string(-0.0)") == "\"-0\"");
    }

    test("numbers compare across types") {
      assert(run("1 == 1u && 1u == 1.0 && 1.0 == 1") == "true");
      assert(run("{1: 'a'}[1u]") == "\"a\"");
      assert(run("{1u: 'a'}[1.0]") == "\"a\"");
      assert(isError("{1: 'a'}[1.5]"));
      assert(run("-1 < 0u") == "true");
      assert(run("18446744073709551615u > 9223372036854775807") == "true");
      assert(isError("1 + 1u"));
    }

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

    test("strings and bytes") {
      assert(run("size('\u{1F600}a')") == "2");
      assert(run("'\u{1F600}' > '\u{FFFF}'") == "true");
      assert(run("'abc'.endsWith('bc') && 'abc'.startsWith('ab') && 'abc'.contains('b')") == "true");
      assert(run("string(b'\\xf0\\x9f\\x98\\x80')") == "\"\u{1F600}\"");
      assert(isError("string(b'\\xc0\\x80')"));
      assert(isError("string(b'\\xed\\xa0\\x80')"));
      assert(isError("string(b'\\xf0\\x9f\\x98')"));
      assert(run("bytes('\u{E9}')") == "b\"\\xc3\\xa9\"");
      assert(run("b'a' < b'b' && b'' < b'\\x00'") == "true");
    }

`matches` searches for an RE2 pattern anywhere in the string, in its
function and method forms. A pattern that isn't valid RE2 is an error
when evaluated, not a syntax error, so `&&` and `||` absorb it.

    test("matches") {
      assert(run("'hubba'.matches('ubb') && matches('hubba', 'ubb')") == "true");
      assert(run("'abc'.matches('^b')") == "false");
      assert(run("'abc'.matches('^a') && 'abc'.matches('c$') && 'abc'.matches('\\\\Aabc\\\\z')") == "true");
      assert(run("'abc'.matches('a' + 'b')") == "true");
      assert(run("'ABC'.matches('(?i)b') && !'ABC'.matches('b')") == "true");
      assert(run("'a\\nb'.matches('a.b')") == "false");
      assert(run("'a\\nb'.matches('(?s)a.b')") == "true");
      assert(run("'\u{1F600}'.matches('^.$')") == "true");
      assert(run("'x1_'.matches('^\\\\w+$') && !'\u{E9}'.matches('\\\\w')") == "true");
      assert(run("'a'.matches('(')") == "error(invalid regular expression: at position 1: missing ')')");
      assert(isError("'a'.matches('(' + '')"));
      assert(isError("'a'.matches('\\\\pL')"));
      assert(isError("'a'.matches('(?m)^a')"));
      assert(isError("'a'.matches('(a)\\\\1')"));
      assert(run("false && 'a'.matches('(')") == "false");
      assert(run("'a'.matches('(') || true") == "true");
      assert(run("1.matches('a')") == "error(found no matching overload for 'matches' applied to '(int, string)')");
      assert(isError("'a'.matches(1)"));
    }

A literal pattern compiles with the program, and a pattern from a
variable when the program runs, each time.

    test("matches with variables") {
      let literal = CelProgram.compile("s.matches('^[a-z]+$')") orelse panic();
      let dynamic = CelProgram.compile("s.matches(p)") orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("s", new CelString("abc"));
      vars.set("p", new CelString("b+"));
      assert(outcome(literal, vars) == "true");
      assert(outcome(dynamic, vars) == "true");
      vars.set("s", new CelString("ABC"));
      vars.set("p", new CelString("["));
      assert(outcome(literal, vars) == "false");
      assert(startsWithText(outcome(dynamic, vars), "error(invalid regular expression"));
    }

    test("conversions") {
      assert(run("int('-9223372036854775808')") == "-9223372036854775808");
      assert(isError("int('0x10')"));
      assert(isError("int('9223372036854775808')"));
      assert(run("int(-1.9)") == "-1");
      assert(run("uint(18446744073709549568.0)") == "18446744073709549568u");
      assert(isError("uint(18446744073709551616.0)"));
      assert(run("int(-9223372036854774784.0)") == "-9223372036854774784");
      assert(run("double(9007199254740993u)") == "9.007199254740992e+15");
      assert(run("double('-1e-3')") == "-0.001");
      assert(isError("double('1e400')"));
      assert(run("type(1u) == uint && type(type(1)) == type") == "true");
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

List and map literals whose elements are all constants fold, as
they're parsed, into one literal, built once, which every evaluation
shares (values are immutable). One that would be an error, such as a
map with a repeated key, stays a literal expression, so it still
gives its error each time it's evaluated; so does one with anything
but constants in it, even a call that can't fail.

    let parsed(source: String): CelExpr {
      new Parser(source, true).parseAll() orelse panic()
    }

    test("constant literals fold") {
      assert(parsed("[1, 'a', [2.5, null], {'k': [true]}]") is CelLiteral);
      assert(parsed("{1: 'a', 'b': {}, true: []}") is CelLiteral);
      assert(parsed("[-1, b'x', 2u]") is CelLiteral);
      assert(parsed("[1, x]") is CelListExpr);
      assert(parsed("[1, -x]") is CelListExpr);
      assert(parsed("[1 + 1]") is CelListExpr);
      assert(parsed("{'a': x}") is CelMapExpr);
      assert(parsed("{1: 'a', 1: 'b'}") is CelMapExpr);
      assert(parsed("{1: 'a', 1u: 'b'}") is CelMapExpr);
      assert(parsed("{[1]: 2}") is CelMapExpr);
      let outer = parsed("[[1, 2], y]");
      assert(when (outer) {
        is CelListExpr -> outer.elements[0] is CelLiteral;
        else -> false;
      });
      assert(run("[1, [2, 3], {'a': [4]}]") == "[1, [2, 3], {\"a\": [4]}]");
      assert(run("{'a': [4]}['a'][0]") == "4");
      assert(run("'b' in ['a', 'b'] && !('c' in ['a', 'b'])") == "true");
      assert(run("[1, 2].map(x, x * 2) + [3]") == "[2, 4, 3]");
      assert(run("{1: 'a', 1: 'b'}") == "error(Failed with repeated key)");
      assert(run("{[1]: 2}") == "error(unsupported key type)");
      assert(run("[1, 1 / 0]") == "error(division by zero)");
      let program = CelProgram.compile("x in [1, 2, 3]") orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("x", new CelInt(2i64));
      assert(outcome(program, vars) == "true");
      vars.set("x", new CelInt(4i64));
      assert(outcome(program, vars) == "false");
    }
