# The bindings extension

cel-go's bindings extension (`ext.Bindings()`): the `cel.bind` macro.
`cel.bind(x, init, e)` is `e` with the name `x` bound to `init`'s
value, which shadows any variable `x` (or `com.example.x` in a
container) within `e`. `init` is evaluated first, and its error is a value like
any other, so `cel.bind(x, 1 / 0, true)` is `true`. It expands, as in cel-go, to a comprehension
over nothing, whose accumulator is `x`. `x` must be a simple name. With
`macros: false`, or without this extension, `cel.bind` is a call of an
unknown function on `cel`.

Version 1's `cel.@block`, which cel-go's optimizer writes, is an
extension of its own here, [block](ext-block.temper.md).

## The macro

Whether `cel.bind`'s variable is a simple name, or the syntax error's
message; the extension object expands it.

    let bindProblem(name: CelExpr): String? {
      let simple = when (name) {
        is CelIdent -> !startsWithText(name.name, ".");
        else -> false;
      };
      if (simple) { null } else { "cel.bind() variable names must be simple identifiers" }
    }

## The extension

An [extension object](extensions.temper.md), which `bindingsExtension()`
gives.

    export let bindingsExtension(): CelExtension { new BindingsExtension() }

    class BindingsExtension extends Extension {
      public get name(): String { "bindings" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public get hasMacros(): Boolean { true }

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError {
        if (namespaceOf(target) != "cel" || name != "bind" || args.length != 3) { return null; }
        let problem = bindProblem(args[0]);
        if (problem != null) { throw parser.failAt(problem, args[0].offset); }
        try parser.rise(below + 1, target.offset);
        parser.bind(target.offset, (args[0] as CelIdent orelse panic()).name, args[1], args[2])
      }
    }

## Tests

Beside the conformance suite's `bindings_ext` cases.

    test("cel.bind") {
      assert(run("cel.bind(x, 'ab', x + x)") == "\"abab\"");
      assert(run("cel.bind(x, 1, cel.bind(y, x + 1, [x, y]))") == "[1, 2]");
      assert(run("cel.bind(x, 1 / 0, true)") == "true");
      assert(run("cel.bind(x.y, 1, x)") == "syntax error at 10: cel.bind() variable names must be simple identifiers");
      assert(checked("cel.bind(x, [1], x[0])") == "int");
      assert(actualCost("cel.bind(y, xs, size(y))") == 13);
    }
