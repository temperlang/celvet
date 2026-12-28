# Extension objects

Each extension is to be an object an environment brings in, holding
everything of the extension's: its declarations, its functions'
codes, its calls, and their costs and estimates. Nothing else reaches
its code, so an app that never brings an extension in leaves its code
out: JavaScript bundlers' tree shaking, and the dead-code elimination
of Rust's, C++'s, Java's, and C#'s linkers and trimmers, can drop it.
For that, an extension keeps nothing at a module's top level that
refers to its code (its declarations are made by a method, not a
module-level list), since every module-level value is made as the
library starts.

The [sets](ext-sets.temper.md) extension is one so far; the others
are still called by their codes, in [functions](functions.temper.md),
[cost](cost.temper.md), and [the planner](plan.temper.md), on their
way here.

    interface Extension {

Its name, as an environment's `extensions` names it.

      public get name(): String;

The functions it declares, for the [checker](checker.temper.md) and
the planner, each named only by this extension.

      public functions(): List<CelFunction>;

The code of one of its functions, which the planner finds once per
call, so calls aren't chosen by name as they run.

      public code(name: String): Int;

A call of the function with `code`, named `name`, on arguments that
aren't errors; `noOverload(name, args)` when none of its overloads
fits them. `pattern` is a literal pattern compiled with the program,
for those that take one.

      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue;

What a call costs, from its arguments and result, by cel-go's model.

      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { 1 }

An estimate of a call of `name`, for `estimateCost()`, from its
arguments' estimates and those that are literals' values; null for
the standard estimate of a call.

      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { null }
    }

The extension object `name` names, or null for one that isn't an
object yet.

    let extensionObject(name: String): Extension? {
      when (name) {
        "sets" -> new SetsExtension();
        else -> null;
      }
    }

## Tests

A host may add overloads to an extension object's function: the
host's run where they fit, and the extension's otherwise. (The
extension's own tests are in its file.)

    test("host overloads beside an extension object's") {
      let tString = CelTypeSpec.stringType;
      let declarations = new CelDeclarations([], [
        new CelFunction("sets.contains", [new CelOverload("sets_contains_string", [tString, tString], CelTypeSpec.boolType)]),
      ]);
      let impls = new MapBuilder<String, CelImplementation>();
      impls.set("sets_contains_string", fn (args: List<CelValue>): CelValue { celTrue });
      let env: CelEnv = { declarations };
      let noVars = new Map<String, CelValue>([]);
      let run(source: String): String {
        ((CelProgram.compile(source, env) orelse panic()).evaluate(noVars, impls) orelse panic()).toString()
      }
      assert(run("sets.contains('a', 'b')") == "true");
      assert(run("sets.contains([1], [2])") == "false");
    }
