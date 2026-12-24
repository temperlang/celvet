# Checker, planner, and cost limits

A design for [phase 3](plan.md#phases), before any code: what the type
checker takes, what it gives, how it reports errors, where it follows
cel-go, how costs are estimated and limited, and what's left out. The
semantics come from the vendored
[language definition](../vendor/cel-spec/doc/langdef.md) ("Gradual
Type Checking", "Functions", "Performance"); cel-go is the reference
for anything the language definition leaves open. Tom's decisions on
its open questions (2026-12-23) are at the end.

## Shape

Phases stay compile, then evaluate. `CelProgram.compile(source, env)`
parses, then checks when the environment has declarations (even an
empty set), then plans; `evaluate(vars)` runs the plan. An environment
without declarations compiles unchecked, as today, and unchecked
compiling stays public (decision 1).

- **Checking** gives every node a static type and every call its
  overload. It never changes a result: as the language definition says,
  it can only reject an expression.
- **Planning** turns the checked tree into the evaluator's: names
  resolved once to variables or constants (no container walk at run
  time), calls bound to their overloads (no dispatch on argument types
  where the checker fixed them), and constant subtrees folded, as list
  and map literals already are. An unchecked program plans too, with
  dynamic dispatch, so there's one evaluator. *Built*
  ([plan.temper.md](../src/plan.temper.md)): names resolve to
  comprehension variables by depth, or to the variable names they may
  be, precomputed for the container; the logical operators, the
  conditional, and `@not_strictly_false` are nodes of their own; calls
  carry their function's code, their host overloads, and a compiled
  literal pattern. Standard calls still dispatch on their values'
  types inside the function, as unchecked ones must: binding the
  checker's overload ahead would need a path per overload for little
  more.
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
  rejects a declaration that does. Implementations aren't part of the
  declaration: they're bound by overload id when the program is
  evaluated (decision 3), so declarations stay plain data.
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
  if several do and their results differ, the call's type is `dyn`,
  as in cel-go, and the runtime dispatches.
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
  error, as in cel-go (decision 2).
- **Null:** `null` is assignable to `null_type`, `dyn`, and opaque types
  (the suite's `legacy_nullable_types` case, against an abstract
  parameter), but not to primitives. Wrappers are protobuf-only and out
  of scope.
- **Overload ids** are cel-go's (`add_int64`, `size_string`,
  `string_to_int64`, …), so declarations, errors, and costs name the
  same things across implementations (decision 5).

## Errors

Checking reports every error at once: `CelCheckError`, a
`CelvetError`, holds a list of issues, each a message, an offset in
code points, and a line and column (from 1, columns in code points),
sorted by offset, with the first issue's message as its own. Messages follow cel-go's wording where it's stable ("undeclared
reference to 'x'", "found no matching overload for '_+_' applied to
'(int, string)'"), with types in CEL syntax. Parsing still stops at the
first syntax error: the checker only runs on a whole tree, and error
recovery in the parser is separate work. Only formatting (`format()`)
adds cel-go's snippet: the source line, with a caret under the column
(decision 6).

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
- **The model** is cel-go's, with its constants
  ([cost.temper.md](../src/cost.temper.md) has it in full, and
  [below](#cel-go-checks) what changed and where Celvet still
  differs). Kubernetes' limits for scale: 1,000,000 units per
  expression, and 10,000,000 per resource or binding.
- **Estimates** track, per node, a range of costs and of sizes, with
  the static type where known: a variable's size comes from its
  declared `maxSize`, and its items' from its `itemMaxSize`, or 1 for
  scalars; a comprehension's accumulator is bounded by its range's
  size, which holds for every macro. Costs saturate at 2,147,483,647,
  which means unbounded. The least cost assumes no errors, and that a
  loop whose condition isn't the literal `true` may stop at once.
- **Run time:** counting costs nothing without a `costLimit` (one null
  test per node); with one, sizes are measured only for the calls
  above. Past the limit, a flag makes `&&`, `||`, and the macros'
  `@not_strictly_false` stop absorbing, so the error reaches
  `evaluate`.
- **Host functions** cost their overload's declared `cost` per call
  (default 1), at run time and in estimates; a variable's declared
  `itemMaxSize` bounds its items' sizes, as Kubernetes' `maxLength` on
  a list's items does.

## Host functions

Built: `evaluate(vars, functions)` takes implementations, a
`CelImplementation` (a function from the arguments, receiver first,
to a value or a `CelError`) by overload id. Before checking, calls are
renamed to the function they resolve to, so `acme.f(x)` (when `acme`
isn't a comprehension variable) and `f(x)` in container `acme` both
call `acme.f`. Overloads that overlap after erasure, or reuse an id
(the standard library's included), throw a `CelDeclarationError` at
compile time. At run time a host overload is chosen by the values'
types, so `dyn` arguments dispatch; opaque types match no value until
host objects come. `evaluate` throws when an implementation's id isn't
declared, or when an overload the checker found a call may use has
none, and an implementation's value of the wrong type is an error
value. Unchecked programs have no host functions.

## Conformance

The 70 checker-only cases are all in `type_deduction`: 21 need only the
checker, 27 need protobuf messages (`msg.…`, out of scope, so they stay
skipped), and 22 need optionals (phase 4, since unskipped). So phase 3
unskips 21, and the converter grows to read three things it drops
today:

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
- Optional types (since added, in phase 4), cel-go's validators, AST
  serialization (`CheckedExpr` protos), type providers, abbreviations, and declarations read from
  files: none is needed to check rules, and each can come later
  without changing this API.
- Homogeneous literals as an option (cel-go's
  `HomogeneousAggregateLiterals`), and cancellation other than the cost
  limit (hosts differ on threads and interrupts).
- Several syntax errors at once (parser recovery).

## Decisions

Tom's answers to the open questions (2026-12-23). There are no users
yet, so compatibility isn't a constraint.

1. **When to check:** whenever the environment has declarations
   (`declarations`, even an empty set). Unchecked compiling, with no
   declarations, stays public.
2. **Undeclared names when checking:** an error, as in cel-go.
3. **Host functions:** declarations, with implementations bound by
   overload id at evaluation.
4. **Cost:** Celvet's own documented model now, aligned with cel-go's
   numbers later. *Aligned* (2026-12-23), below.
5. **Overload ids:** cel-go's, verbatim.
6. **Error positions:** offsets plus line and column; a snippet with a
   caret only in formatting.
7. **Opaque values:** declared types only in phase 3; no runtime
   `CelObject` interface yet.

## cel-go checks

Checked against cel-go's source (2026-12-23), read-only, at
google/cel-go a492a70 (v0.30.0). That's the last commit there with
source: later ones (main, at 6d32ef5) only forward to the canonical
cel.dev/cel-go, at github.com/cel-expr/cel-go, which wasn't read. Files
cited: `checker/types.go`, `checker/checker.go`, `checker/cost.go`,
`common/cost.go`, `interpreter/runtimecost.go`, `interpreter/planner.go`,
`parser/macro.go`, and the cases in `interpreter/runtimecost_test.go`.

**The three checker rules** chosen without the source stand, confirmed
by the vendored conformance suite rather than by v0.30.0, which does
otherwise on each. Porting v0.30.0's rules into Celvet fails 12 of the
suite's `type_deduction` cases (in `dyn_type_parameter_unification`
and `type_decay`), which v0.30.0 predates:

- **Joins per parameter:** v0.30.0's `mostGeneral` keeps one whole
  type, the first unless it's more specific somewhere, so it depends
  on order (`map(dyn, int)` then `map(string, dyn)` gives the second,
  the other way the first), and it takes all type values as alike.
  The suite wants `map(dyn, dyn)` either way
  (`ternary_asymmetric_dyn_maps`), and `type(dyn)` for distinct type
  values (`type_list_decay`).
- **`dyn` widens `list(A)`:** in v0.30.0 `dyn` is assignable to
  anything and binds nothing, so `['a'] + dyn([1])` is `list(string)`;
  the suite wants `list(dyn)` (`list_concat_dyn_rhs`).
- **`dyn` never widens a bound parameter:** in v0.30.0, `[dyn(1), x]`,
  with `x`'s type a parameter bound to `int`, rebinds it to `dyn`; the
  suite wants it left alone
  (`dyn_list_join_preserves_bound_type_param`).

**Other checker differences,** small, kept: cel-go checks `&&` and
`||` arguments one by one ("expected type 'bool' but found 'int'")
where Celvet reports no matching overload; and comparing type values
binds their parameters where it can, where cel-go ignores them. A call
several overloads fit with different results is `dyn` in both (this
note said "join" before).

**Cost constants,** before and after (sizes in code points, bytes,
items, or entries; `f` is a tenth; each factor rounded up):

| | Before (Celvet's own) | After (cel-go's) |
|---|---|---|
| Scalar literal | 0 | 0 |
| List literal, map literal | 1 each, 0 when constant | 10 and 30, constant or not |
| Name, selection, `has()`, index | 1 | 1 |
| `&&`, `\|\|`, `_?_:_` | 1 | 0 |
| Other calls | 1 | 1 |
| `+` on strings or bytes | 1 + result size / 10 | `f` × both sizes |
| `+` on lists | 1 + result size / 10 | 1 |
| `==`, `!=`; string or bytes `<`, `<=`, `>`, `>=` | 1 | `f` × the smaller size |
| `startsWith`, `endsWith` | 1 + both sizes / 10 | `f` × the prefix's size |
| `contains` | 1 + both sizes / 10 | `f` × string, times `f` × substring |
| `in` on a list | 1 + size / 10 | the list's size |
| `matches` | 1 + string × pattern / 4 | `f` × (string + 1), times pattern / 4 |
| `bytes(s)`, `string(b)` | 1 | `f` × size |
| A scalar's size | 0 | 1 |
| Host function | 1 | its declared `cost`, default 1 |

Estimates follow `checker/cost.go` the same way: `&&` and `||` cost
their left side at least and both at most, `_?_:_` its condition and
the dearer branch, and a call the range over the overloads it may
call. Where Celvet still differs:

- cel-go costs a call by the overload the checker fixed, and without
  one (an unchecked program, `dyn` arguments) as 1; Celvet costs the
  overload that runs, by its values, checked or not.
- An estimate's least cost lets a loop stop at once unless its
  condition is the literal `true`, so it's a true lower bound; cel-go
  multiplies the least passes by the least per pass.
- Selecting a field of a `dyn` value costs 1 in estimates, as it does
  at run time; cel-go's estimate counts 0.
- `null`, type values, and opaque values have size 1 in estimates, as
  at run time; cel-go leaves them unknown, so `==` on them is
  unbounded there.
- A call whose argument is an error costs 1.
- The standard functions cost as in v0.30.0, so `==` with an empty
  side, as `x == []`, costs 0; cel-go's latest cost models charge
  every call at least 1.
- cel-go's option to make `has()` free (`PresenceTestHasCost`) and
  its per-overload cost callbacks aren't here; host functions declare
  a fixed cost instead.
- The extensions cost as cel-go's latest versions of them do
  (cel-expr/cel-go 6b38501, `ext/strings.go` version 5, `ext/math.go`
  version 3, and `ext/lists.go`, `ext/sets.go`, `ext/encoders.go`,
  `ext/regex.go`, and `ext/network.go` by their cost models from
  version 1 on, in its default sizing
  strategy, with tenths rounded up exactly), at run time and in
  estimates; see
  [ext-strings.temper.md](../src/ext-strings.temper.md#costs) and
  [ext-lists.temper.md](../src/ext-lists.temper.md#costs). Estimates
  of `flatten` past one level are unbounded unless the list is a
  literal, where cel-go follows each level's type.
