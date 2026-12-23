# Checker, planner, and cost limits

A design for [phase 3](plan.md#phases), before any code: what the type
checker takes, what it gives, how it reports errors, where it follows
cel-go, how costs are estimated and limited, and what's left out. The
semantics come from the vendored
[language definition](../vendor/cel-spec/doc/langdef.md) ("Gradual
Type Checking", "Functions", "Performance"); cel-go is the reference
for anything the language definition leaves open. Open questions are
at the end.

## Shape

Phases stay compile, then evaluate. `CelProgram.compile(source, env)`
parses, then checks when the environment declares anything, then
plans; `evaluate(vars)` runs the plan. An environment with no
declarations compiles unchecked, as today, so nothing that works now
breaks (question 1).

- **Checking** gives every node a static type and every call its
  overload. It never changes a result: as the language definition says,
  it can only reject an expression.
- **Planning** turns the checked tree into the evaluator's: names
  resolved once to variables or constants (no container walk at run
  time), calls bound to their overloads (no dispatch on argument types
  where the checker fixed them), and constant subtrees folded, as list
  and map literals already are. An unchecked program plans too, with
  dynamic dispatch, so there's one evaluator.
- **The checked tree stays private,** as the parsed tree is. A program
  adds one public member: `resultType`, the expression's static type
  (`dyn` when unchecked).

## Declarations

Declarations live in the environment, which stays a property bag:
`{ container, macros, declarations }`. They're data, so they're
classes, not bags:

- **Types** are `CelTypeSpec`, a sealed static type, separate from the
  runtime `CelType` (whose parameters are erased): the primitives,
  `null_type`, `list(T)`, `map(K, V)`, `type(T)`, `dyn`, a type
  parameter (`A`), and an opaque type with a name and parameters
  (`google.protobuf.Timestamp`, a host's `acme.Money`), which programs
  can't construct or select from, only pass to functions. Statics make
  them (`CelTypeSpec.listOf(CelTypeSpec.string)`), and `toString()` is
  CEL's own type syntax, `map(string, list(int))`, as values are CEL
  text.
- **Variables:** a name, qualified in a container or not
  (`acme.limit`), and a type. A variable may also carry size bounds
  (at most n items or code points) for cost estimation, as Kubernetes
  derives from `maxItems` and `maxLength`.
- **Functions:** a name and overloads. An overload has an id, parameter
  types, a result type, its type parameters, and whether it's called
  as a receiver (`x.f(y)`). Overloads of one name must not overlap
  after erasure, as the language definition requires; the checker
  rejects a declaration that does. An overload may carry its
  implementation, a `fun` interface from argument values to a value
  (question 3); one without is declared for checking only.
- **The standard library** is declared the same way, built in, so
  `size`, `_+_`, and the rest check exactly as a host's functions do.

`CelDeclarations` collects them, with `variable(name, type)` and
`function(name, overloads)`, and is immutable once given to an
environment.

## Checking rules

From the language definition, with cel-go's choices where it is
silent:

- **Gradual typing:** `dyn` is assignable to and from every type, and
  `dyn(x)` makes an argument `dyn`. A variable whose type is `dyn`, or
  a map's `dyn` values, check anything and leave the rest to run time.
- **Type parameters** unify across a call's arguments and result
  (`(list(A), A) -> bool` for `in`), and a parameter left unbound
  becomes `dyn`. Overload choice keeps every overload that might match;
  if several do and their results differ, the call's type is their
  join, and the runtime dispatches.
- **Literals:** a list's element type is the join of its elements', a
  map's key and value types likewise, and an empty one has a fresh
  parameter (`[]` is `list(A)` until used). The join of two distinct
  types is `dyn`, so `[1, 'a']` is `list(dyn)`, as cel-go does by
  default.
- **Type values:** `type(1)` is `type(int)`; `type(T)` values compare
  with each other whatever `T`, and two distinct ones join to
  `type(dyn)` ("Type-Checking Type Values").
- **Numbers:** arithmetic never mixes types, as at run time. Ordering
  across `int`, `uint`, and `double` is declared, as cel-go declares it
  (`_<_` on `(int, double)` and the rest), since Celvet already
  compares them at run time. `==` is `(A, A) -> bool`, so `1 == 1u` is
  a check error though it evaluates to `true`; the suite marks such
  cases `disable_check`.
- **Selection:** on `map(string, V)` gives `V`, on `dyn` gives `dyn`,
  and on anything else is an error, until objects come. `has()` follows
  the same rule.
- **Names:** resolved as at run time (comprehension variables, then the
  container outward), against declarations; an undeclared name is an
  error, as in cel-go (question 2).
- **Null:** `null` is assignable to `null_type`, `dyn`, and opaque types
  (the suite's `legacy_nullable_types` case, against an abstract
  parameter), but not to primitives. Wrappers are protobuf-only and out
  of scope.
- **Overload ids** are cel-go's (`add_int64`, `size_string`,
  `string_to_int64`, …), so declarations, errors, and costs name the
  same things across implementations (question 5).

## Errors

Checking reports every error at once: `CelCheckError`, a
`CelvetError`, holds a list of issues, each a message and an offset in
code points, sorted by offset, with the first issue's message as its
own. Messages follow cel-go's wording where it's stable ("undeclared
reference to 'x'", "found no matching overload for '_+_' applied to
'(int, string)'"), with types in CEL syntax. Parsing still stops at the
first syntax error: the checker only runs on a whole tree, and error
recovery in the parser is separate work. Offsets, not lines and
columns, as `CelSyntaxError` has; hosts or the playground turn them into
a pointer (question 6).

## Cost

Two parts, as in cel-go, both in cost units, and deterministic: the
same expression and inputs cost the same in every language.

- **Estimation,** after checking: `program.estimateCost()` gives a
  minimum and maximum, from the language definition's abstract sizes
  and the declared size bounds; a variable with no bound has an
  unbounded size, and the estimate saturates. Kubernetes rejects a rule
  whose maximum is over its budget before it ever runs.
- **Tracking and limits,** at run time: each evaluation counts cost as
  it goes, and stops with a `CelEvaluationError` ("actual cost limit
  exceeded") once over the environment's `costLimit`, so an untrusted
  expression can't run long. Comprehensions check the limit on every
  pass; the existing nesting limit stays.
- **The model:** one unit per call, selection, and index; strings and
  bytes traversed at 0.1 unit per element (cel-go's string traversal
  factor), patterns at 0.25 per code point, list and string
  concatenation by the size made, and comprehensions as their range's
  size times their body's cost. That's cel-go's shape, from its public
  descriptions; matching its exact numbers needs an oracle (question
  4). Kubernetes' limits for scale: 1,000,000 units per expression, and
  10,000,000 per resource or binding.
- **Host functions** give their own cost, a constant by default, with
  an optional estimate and runtime cost alongside the implementation.

## Conformance

The 70 checker-only cases are all in `type_deduction`: 21 need only the
checker, 27 need protobuf messages (`msg.…`, out of scope, so they stay
skipped), and 22 need optionals (phase 4). So phase 3 unskips 21, and
the converter grows to read three things it drops today:

- each case's `type_env`, as declarations (41 in `type_deduction`, more
  elsewhere);
- `deduced_type`, written as CEL type text, which the test compares
  with `resultType` (106 cases, the 26 that run today included);
- `disable_check`, which marks cases to run unchecked only.

Every other case then runs twice, checked and unchecked, with the same
expected value, on every backend; a case that checks in one language
and not another is a bug, as now.

## Left out

- Protobuf messages, wrappers, `Any`, enums, and descriptors, as
  throughout. Host objects with declared fields (the plan's
  `CelObject`) come after phase 3.
- Unknowns and partial evaluation: they share the planned tree, but get
  their own note.
- Optional types, cel-go's validators, AST serialization (`CheckedExpr`
  protos), type providers, abbreviations, and declarations read from
  files: none is needed to check rules, and each can come later
  without changing this API.
- Homogeneous literals as an option (cel-go's
  `HomogeneousAggregateLiterals`), and cancellation other than the cost
  limit (hosts differ on threads and interrupts).
- Several syntax errors at once (parser recovery).

## Open questions

1. **When to check:** whenever the environment declares anything (this
   note), or only when it asks (`check: true`)? And should unchecked
   compiling stay public once checking exists?
2. **Undeclared names when checking:** an error, as in cel-go (this
   note), or `dyn`, so a partly declared environment still compiles?
3. **Host functions in phase 3:** ship implementations with the
   declarations (cel-go's way, this note), bind them at `evaluate`, or
   declare-only in phase 3 and add implementations later?
4. **Cost parity:** exact cel-go numbers, which Kubernetes rules depend
   on, need an oracle: a Go toolchain running cel-go (not reachable
   from here today), or costs Kubernetes publishes in its tests. Or
   Celvet's own documented model first (the plan's question 4)?
5. **Overload ids:** adopt cel-go's names verbatim as public API?
6. **Error positions:** offsets only, or also lines and columns, and a
   cel-go-style message with the source line and a caret?
7. **Opaque values at run time:** a `CelObject` interface for host
   values of declared opaque types in phase 3, or declared types only,
   with values left to timestamps and durations in phase 2?
