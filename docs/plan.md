# Plan

Celvet implements Google's Common Expression Language (CEL) in pure
Temper: one source, the same behavior in C++, C#, Java, JavaScript,
Lua, Python, and Rust. Phase 1 is built, phase 2 but for IANA time
zones, most of phase 3, and phase 4 but for a few Kubernetes items,
paused; the rest is a plan, and open to change.

## Why

CEL is the expression language of Kubernetes (CRD validation rules,
ValidatingAdmissionPolicy, MutatingAdmissionPolicy, DRA selectors),
Kyverno, Google Cloud IAM conditions, Envoy, and Buf's Protovalidate.
Its pitch, "write the rule once, evaluate it anywhere", is Temper's
too. Today each language has its own implementation, official in Go,
Java, C++, and Python, community ones elsewhere, none in Lua, and
several competing in C#; they disagree in corners (regex dialects,
double formatting, overflow, time zones), and the official ones depend
on protobuf. Celvet aims for cel-go's semantics, checker, and cost
model, conformance-tested, in all seven languages, without protobuf.

## The language

From CEL's [language definition](../vendor/cel-spec/doc/langdef.md),
vendored at a pinned commit:

- **Types:** `int` (64-bit signed), `uint` (64-bit unsigned), `double`,
  `bool`, `string`, `bytes`, `list`, `map` (keys `int`, `uint`, `bool`,
  or `string`), `null_type`, `type`, protobuf messages, and the
  abstract `google.protobuf.Timestamp` and `Duration`; `dyn` for the
  checker.
- **Syntax:** C-like operators, `?:`, `in`, member access and indexing,
  list, map, and message literals, raw, triple-quoted, and bytes
  strings, `u` suffixes, hex literals, backtick-quoted field names, and
  reserved words. Implementations must accept 32 repetitions (terms of
  `||`, list elements, arguments) and 12 levels of nesting.
- **Macros:** `has(e.f)`, `all`, `exists`, `exists_one`, `map` (with an
  optional filter), and `filter`, expanded to comprehensions as they're
  parsed.
- **Errors are values:** overflow, division by zero, a missing key, or
  a bad conversion gives an error, never a wrap or a crash. `&&` and
  `||` are commutative: `false && error` and `error && false` are both
  `false`.
- **Numbers:** `int`, `uint`, and `double` compare and test equal
  across types at run time, also as map keys (`{1: 'a'}[1u]`), while
  arithmetic never mixes them (`1 + 1u` has no overload). Comparing an
  integer with a double converts the integer to a double first, so it
  may round, as the suite's `*_lossy_double` cases require.
- **Time:** timestamps from year 1 to 9999 with nanoseconds, durations
  of about ±10,000 years, and time zones by IANA name or `±HH:MM`.

## Design

- **Values** are a sealed `CelValue`: `CelNull`, `CelBool`, `CelInt`,
  `CelUint`, `CelDouble`, `CelString`, `CelBytes`, `CelList`, `CelMap`,
  `CelType`, `CelTimestamp`, `CelDuration`, `CelOptional`, and
  `CelError`. Errors are values inside the evaluator,
  which is what CEL's absorption rules want; one left at the end is
  thrown (see declared errors). Each value's `toString()` is CEL text
  that evaluates back to it (`36.0`, `1u`, `b"\xff"`,
  `double("NaN")`), so hosts print values without a formatter.
  `celStringList` and `celStringMap` make values from a host's list of
  strings and map with string keys, `celFromJsonTree` and `celToJson`
  convert to and from `std/json`'s trees, and `celFromJson` reads a
  tree or the host's own JSON values lazily, in C#, JavaScript, Lua,
  and Python (see question 2).
- **Entry points** are class statics, with no top-level functions:
  `CelProgram.compile(source, env)` gives a program or throws, and
  `program.evaluate(vars)` gives a value or throws (see question 1);
  `evaluateDetails` gives the value or the error, with what it cost
  under a cost limit, as cel-go's `EvalDetails`.
- **Declared errors:** Celvet's are under one root, `CelvetError`. The
  parser throws a `CelSyntaxError` (message, offset, line, and
  column), which
  `CelProgram.compile` passes on, as it does the checker's
  `CelCheckError`, with every type error and its line and column.
  `evaluate` throws a `CelEvaluationError` (message) when the result
  is an error, as cel-go and cel-java do. It has no offset or kind yet:
  messages are Celvet's own, and an offset would mean each error value
  carrying where it arose.
  Internal helpers that may not have an answer, like reading a number,
  return null.
- **Integers:** Temper's `Int64` wraps, so every operation checks its
  operands first, in pure Temper. `uint` has no Temper type: its bits
  live in an `Int64`, with unsigned comparison, division, and
  formatting written once here (RFC 663's unsigned helpers would replace
  them if it lands). Doubles convert to and from 64-bit integers in two
  32-bit halves, since hosts differ past 2^53.
- **Doubles:** IEEE comparison (NaN unordered, `-0.0 == 0.0`) is written
  out, since Temper's own `==` and `<` order NaN and the zeros for
  sorting. Division by zero gives infinities, where Temper's `/`
  bubbles.
- **Maps** index string keys by themselves, and others by a canonical
  text (`n1` for `1`, `1u`, and `1.0`), giving CEL's cross-type key
  lookup in constant time.
- **Strings** are compared by code point, as Temper's strings are.
  `size` counts code points. `bytes` is an interim `List<Int>` until
  Temper has bytes (RFC 663).
- **Names** resolve as the language definition says: comprehension
  variables first, then `container.name` outward, with a leading `.`
  for the root only, and the longest qualified variable name in a
  selection chain (`a.b.c`).
- **Regex:** no regex engine of Celvet's own. The Temper regex
  parser's RE2 dialect, a library Celvet depends on (a git submodule
  in `deps/`, so Celvet is published only once the parser is), parses
  a pattern into a `std/regex` node that matches anywhere in a text,
  which `std/regex` matches, so a pattern means the same in every
  language. A literal pattern compiles once, with the program; any
  other each time it's used. A pattern that isn't valid RE2 is an
  evaluation error, as CEL says, so `&&` and `||` absorb it. The
  dialect also rejects, as errors, what `std/regex` can't yet say the
  same way everywhere: `^` and `$` under `(?m)`, `\B`, Unicode classes
  (`\pL`, `\p{Greek}`), and `(?i)` on letters past ASCII. Groups don't
  capture. RE2's limits apply: repeat counts up to 1000, and patterns
  up to 1000 code points and classes once repeats are expanded.
- **Time:** a timestamp is seconds since the epoch and nanos, a
  duration seconds and nanos of one sign, as their protobuf messages
  are, with the calendar written here (proleptic Gregorian, Howard
  Hinnant's day algorithms), no host clock or time library. Text is
  RFC 3339 as cel-go's strict reader takes it, and Go's duration
  syntax, with fractions exact to the nanosecond (Go rounds through
  doubles). Time zones are `UTC` and fixed offsets; IANA names are an
  error until question 3 is settled. A duration's
  `getMilliseconds()` is the part under a second, as the language
  definition and the suite say (cel-go gives all of it, as Celvet does
  with `celGoCompatible`), and `int(duration)` is nanoseconds, as in
  cel-go.
- **JSON:** `celFromJsonTree` reads `std/json`'s tree as CEL's JSON values
  (`google.protobuf.Value`: numbers are doubles), and `celToJson`
  writes protobuf's JSON mapping (integers past ±2^53 as strings, NaN
  and the infinities as strings, bytes as base64, timestamps and
  durations as text). Lossy by design; see
  [json.temper.md](../src/json.temper.md).
- **Optional types:** cel-go's optional library, always on: a
  `CelOptional` holds a value or nothing (`optional.of`,
  `optional.none`, `optional.ofNonZeroValue`, `hasValue`, `value`,
  `or` and `orValue`, which short-circuit, and the `optMap` and
  `optFlatMap` macros, expanded as cel-go's version 4 does), `a.?f`
  and `a[?k]`, which chain, `[?e]` and `{?k: e}` in literals, and
  `optional_type(T)` in the checker, an opaque type, so `null` goes to
  it ([optional.temper.md](../src/optional.temper.md)). Left out:
  later versions' `first()`, `last()`, `optional.unwrap()`,
  `unwrapOpt()`, and `hasValue(v)`, `?` on message fields (with
  messages), and cel-go's `optSelect` costs (optional selection costs
  1, as selection does). The zero timestamp, for `ofNonZeroValue`, is
  the epoch, as cel-go documents, or with `celGoCompatible`, Go's zero
  time, year 1, as cel-go's code takes it.
- **cel-go compatibility:** Celvet follows the language definition by
  default, as cel-cpp and cel-java do; `CelEnv`'s `celGoCompatible`,
  on in Kubernetes' environment, is the one switch for cel-go's differences,
  listed in [eval.temper.md](../src/eval.temper.md#cel-go-compatibility):
  so far, duration `getMilliseconds()` and the zero timestamp. Each
  is a function code of its own, chosen as the program is planned
  (t2352, 2026-12-28).
- **Extensions:** cel-go's strings, math, lists, sets, encoders,
  bindings, two-variable comprehensions, regex, block (`cel.@block`),
  and network extensions, each in a file of its own
  ([strings](../src/ext-strings.temper.md),
  [math](../src/ext-math.temper.md), [lists](../src/ext-lists.temper.md),
  [sets](../src/ext-sets.temper.md),
  [encoders](../src/ext-encoders.temper.md),
  [bindings](../src/ext-bindings.temper.md),
  [comprehensions](../src/ext-comprehensions.temper.md),
  [regex](../src/ext-regex.temper.md),
  [block](../src/ext-block.temper.md),
  [network](../src/ext-network.temper.md)) with its declarations
  (cel-go's overload ids), codes, implementations, and costs, as an
  [extension object](../src/extensions.temper.md). None is on by
  default, as in a plain cel-go environment; `CelEnv`'s `extensions`
  brings them in (`[stringsExtension(), listsExtension()]`,
  `allExtensions()`, or by name through `extensionsNamed`), so hosts
  can match cel-go's or Kubernetes' environments. An extension's
  functions and macros are unknown without it, to the checker and to
  unchecked programs, as in cel-go (undeclared reference, unbound
  function); an unknown name is a `CelDeclarationError`. The standard
  library, optional types included, is always on. Semantics are read from
  cel-expr/cel-go's `ext/` (6b38501), but where the vendored suite
  differs, it wins: `indexOf` and `lastIndexOf` past the end are
  errors, and format errors are worded as the suite has them. Where
  cel-go leaves an order to its sort, Celvet fixes it: `sort` and
  `sortBy` are stable, and a NaN key is an error. A call
  in a built-in namespace (`strings.quote`, `math.abs`, as
  `optional.of`) is that function, whatever the namespace's name may
  mean otherwise.
- **Protobuf messages** are out of scope. Message literals parse, and
  evaluate to an error. A later object interface (`CelObjectType` and
  `CelObject`, declared fields for the checker, host lookups) gives
  message-like values without protobuf.

## Conformance

The suite is vendored from cel-expr/cel-conformance (it moved out of
cel-spec) at a pinned commit. Two scripts of our own, standard library
only, convert it: textproto to JSON (`tests/conformance/*.json`), then
JSON to one Temper test per suite. Each case's values are written as
CEL expressions, which Celvet evaluates and compares by type and value.
Skips are recorded per case with a reason, found by the converter or
listed by hand in `tests/conformance/skips.toml`. The goal is no
backend-specific skips: a case failing in one language and not
another is a bug, so the one case only C# fails, from a bug in
Temper's `std/regex` there, is skipped everywhere until it's fixed.

Today, 2,160 of the suite's 2,923 cases run, and all pass on all seven
backends. Each runs both unchecked and type-checked against its
declarations, except 106 marked to run unchecked only and 43 that
only check (their deduced types). The rest are skipped: 757 needing
protobuf messages (`proto2_ext`'s 18 among them), 5 IANA time zones
(question 3), and 1 a C# bug in Temper's `std/regex` (`[^,]`).

## Phases

1. **Parse and evaluate** (done): the full grammar, macros, dynamic
   evaluation with errors as values, numbers, strings, bytes, lists,
   maps, conversions. Conformance harness on every backend.
2. **Standard library complete:** timestamps and durations (UTC and
   fixed offsets in pure Temper, IANA zones through an interface with
   host-backed defaults), `matches` via the shared RE2 parser, JSON
   values in and out.
   *`matches` done* (2026-12-18): the suite's 9 cases pass on all seven
   backends, with Temper's regex-consistency fixes and, on Lua, the
   regex engine's regenerated runtime.
   *Timestamps, durations, and JSON done* (2026-12-23): RFC 3339 and
   Go duration text, arithmetic, comparisons, accessors in UTC and
   fixed offsets, conversions, range errors, the checker's
   declarations with cel-go's overload ids and costs; JSON in and out
   through `std/json`. The suite's 94 time cases run but for 5 with
   IANA names. Left: IANA time zones (question 3).
3. **Checker, planner, and cost:** declarations, overloads, a checked
   and planned tree, cel-go's static cost estimates and runtime limits,
   unknowns and partial evaluation. First release, as beta.
   Design: [checker-design.md](checker-design.md).
   *Checker done* (2026-12-23): declarations, the standard library
   declared with cel-go's overload ids, gradual typing with type
   parameters, every error at once with lines and columns, and
   `resultType`; the suite's 21 checker-only cases that need neither
   protobuf nor optionals pass.
   *Host functions and cost done* (2026-12-23): implementations bound
   by overload id at evaluation, namespaced names, overlap checks;
   line and column on syntax errors; static cost estimates and a
   runtime cost limit with Celvet's own model.
   *Planner and cel-go's costs done* (2026-12-23): names and calls
   resolved once, as the program compiles; cel-go's cost constants
   (from its source at v0.30.0), declared costs for host functions,
   and size bounds on variables' items; the checker's rules checked
   against cel-go (see [checker-design.md](checker-design.md#cel-go-checks)).
   Next: unknowns and partial evaluation.
4. **Extensions and Kubernetes:** cel-go's extensions (strings, math,
   lists, sets, encoders, optionals, bindings, two-variable
   comprehensions, regex, block, network; see
   [below](#the-regex-extension)), then
   Kubernetes' libraries and structural schemas, for checking CRD rules
   offline.
   *Optional types done* (2026-12-23): values, functions, syntax,
   chaining, the checker's `optional_type(T)`, with cel-go's overload
   ids; the suite's `optionals` cases but for 11 needing messages, and
   the 22 optional `type_deduction` cases, pass.
   *Extensions on by default* (decided 2026-12-23): each extension in
   a file of its own, with its declarations, codes, implementations,
   and costs, and `CelEnv`'s `extensions` naming which to enable, all
   by default (until 2026-12-28, when the default became none; see
   [question 7](#open-questions)).
   *Strings and math done* (2026-12-23): cel-go's strings extension
   (`charAt` to `format` and `strings.quote`, at the version the suite
   expects, with format's clauses rounded exactly) and math extension
   (`math.greatest` and `math.least` as macros, rounding, `abs`,
   `sign`, the float tests, and the bit operations), with cel-go's
   overload ids and its latest costs for them; the suite's
   `string_ext` cases but for 3 needing messages, and all 199
   `math_ext` cases, pass.
   *Lists, sets, encoders, and bindings done* (2026-12-23): cel-go's
   lists extension at version 3 (`slice`, `flatten`, `distinct`,
   `reverse`, `lists.range`, `sort`, and the `sortBy` macro), sets
   (`sets.contains`, `sets.equivalent`, `sets.intersects`), base64
   encoders, and `cel.bind`, with cel-go's overload ids and latest
   costs, and the `extensions` option; all the suite's `lists_ext`,
   `encoders_ext`, and `bindings_ext` cases, and `sets_ext`'s but for
   15 needing messages, pass.
   *Two-variable comprehensions done* (2026-12-23): cel-go's
   `TwoVarComprehensions` as `"comprehensions"` (`all`, `exists`,
   `existsOne` with an index or key and a value, `transformList`,
   `transformMap`, `transformMapEntry`), checked and costed; all 46
   `macros2` cases pass.
   *Regex done* (2026-12-24): cel-go's regex extension
   (`regex.extract`, `regex.extractAll`, `regex.replace` with a count
   and `\0` to `\9`), with Go's empty-match rules, cel-go's overload
   ids, and its cost models; captures through the RE2 dialect's
   `parseRe2Captures`; the suite's 56 `regex_ext` cases pass but for
   one C# can't run yet.
   *Block and network done* (2026-12-24): `cel.@block`, written with
   the suite's `cel.block`, `cel.index`, `cel.iterVar`, and
   `cel.accuVar` macros, with slots run once, when first used, and
   typed one by one; cel-go's network extension (`ip`, `cidr`, and
   their methods), IPv4 and IPv6 read as Go's `net/netip` reads them
   and written by RFC 5952, with cel-go's overload ids and costs. All
   69 `network_ext` cases pass, and `block_ext`'s but for 12 needing
   messages.
   *Kubernetes' libraries done but quantity* (2026-12-24): Kubernetes'
   lists, regex, URL, format, and semver libraries, at their latest
   versions, with its overload ids and its estimator's costs, as
   extensions off by default (`"kubernetes.lists"` and the rest, or
   `"kubernetes"` for its whole environment); its IP and CIDR
   libraries are the network extension. Tests from Kubernetes' own,
   beside the code. Left out: `quantity` (arbitrary-precision
   decimals, a chunk of its own), `authz` and `jsonpatch` (authz since
   done), older
   library versions, and its estimator's prices for cel-go's string
   functions but `indexOf` and `lastIndexOf` (since done). Next: quantity, then
   structural schemas.
   *Quantity done* (2026-12-25): Kubernetes' quantity library, with
   `resource.Quantity`'s reading, writing, arithmetic, and comparisons
   in pure Temper: decimal digits and a scale, with Kubernetes' choice
   of `int64` or `inf.Dec` kept where it shows (`isInteger`,
   `asApproximateFloat`, canonical text). Tests from Kubernetes' own,
   with expected values from Kubernetes' code; 28,000 more cases (its
   tests' inputs, sums, and fuzzed text) matched it on every language
   (7,400 of them on C++), in a one-off run against its Go code.
   Next: structural schemas.
   *Structural schemas' types and values done* (2026-12-27):
   `CelSchema` reads a CRD's schema as JSON and gives its CEL type,
   with object types (`CelTypeSpec.objectOf`, fields selected as
   declared, `undefined field 'x'` otherwise, reserved words reaching
   escaped fields as Kubernetes 1.32 does), and reads data as
   Kubernetes does (formats as `strfmt` reads them, `null` fields
   absent, unknown fields kept for equality, names escaped). Tests
   from Kubernetes' `TestValidationExpressions` and
   `TestCelCompilation`, with formats and escaping checked against its
   code. Next: `set` and `map` lists' equality, costs from `maxLength`,
   `maxItems`, and `maxProperties`, then validating a whole object
   against its schema's rules (`oldSelf`, `messageExpression`).
   *List types and costs done* (2026-12-28): `set` and `map` lists
   compare and join as Kubernetes' do; `CelSchema.ruleEnv()` gives
   Kubernetes' environment for a schema's rules, with its sizes,
   cel-go's cost model version 0, free `has()`, its prices for
   cel-go's string functions, and its estimator's path quirks, so
   estimates match all of Kubernetes' estimated-cost tests. All 445
   rules in gateway-api v1.7.1's CRDs compile, each within
   Kubernetes' per-rule limit times its cardinality. `optMap` now
   evaluates its target twice, as cel-go does. Next: the CRD-wide
   limits and their messages, then the validator walk (`oldSelf`,
   `messageExpression`, `reason`, `fieldPath`, runtime budgets), checked
   against gateway-api's CEL tests.
   *Validation done* (2026-12-28): `CelSchema.validate(data, old)`
   checks an object, or an update, against every
   `x-kubernetes-validations` rule in its schema, as Kubernetes'
   validator walks it ([validation](../src/k8s-validation.temper.md)):
   transition rules (`oldSelf`, `optionalOldSelf`, old items of `map`
   lists by key), `message` and `messageExpression`, `reason`,
   `fieldPath`, the per-call cost limit and the object's budget with
   Kubernetes' errors, and each violation as a `CelViolation` with
   Kubernetes' field path and text. Under it,
   `CelProgram.evaluateDetails` gives a value or an error with its
   actual cost, as cel-go's `EvalDetails`, at no cost without a limit;
   and Kubernetes' rule environment builds constants as it compiles,
   as cel-go's `OptOptimize` does, so they cost nothing as they run.
   Tests from Kubernetes' `TestMessageExpression`,
   `TestReasonAndFldPath`, `TestCELValidationLimit`,
   `TestOptionalOldSelf`, `TestValidateFieldPath`, and
   `TestValidationExpressionsAtSchemaLevels` and the transition and
   cost cases of `TestValidationExpressions`, and 25 Gateway listener
   cases and the GatewayClass update case from gateway-api v1.7.1's
   CEL tests, on its CRDs' own schemas.
   *Kubernetes' schemas paused* here, with what's left: rules under
   `allOf`; ratcheting (since Kubernetes 1.30, an update warns rather
   than fails where a rule without `oldSelf` fails on an unchanged
   value); the CRD-wide limits on estimated costs, with their
   messages; the checks Kubernetes makes as a CRD is written (literal
   regexes, durations, and mixed-type literals rejected as rules
   compile, `fieldPath`s that name no field, rules that don't give a
   `bool`); defaults; and `value(data)`'s errors as values, where data
   doesn't fit its schema.
   *Next priorities*: size (the linker work, after Temper's
   `js-pure-classes`, so bundles keep only what's used), speed, and
   the docs and site.
   *Real CEL done* (2026-12-28): a corpus of CEL as people write it
   ([tests/corpus](../tests/corpus/README.md)): the rules of Gateway
   API's CRDs from v0.8.1 to v1.7.1 and Kubernetes' in-tree ones, each
   on its pruned schema node, and the expressions of admission
   policies, Kubernetes' tests, cel-go's examples, codelab, and
   policies, and the language definition's examples, with results
   where the sources give them. All 326 rules compile within
   Kubernetes' per-expression cost limit, and of the 552 expressions
   all but 50 pass: protobuf messages and Go types (out of scope),
   IANA time zones, Kubernetes' authorizer library, and mutating
   policies' typed `Object` values are missing; the rest are the
   sources' slips (two wrong results in the language definition) and
   cel-go's tests of policy errors. No Celvet bugs turned up. Not
   taken: DRA's device selectors (their own environment and
   `includes` function) and expressions Kubernetes' Go tests build at
   run time.
   *Authorizer and mutations done* (2026-12-29): Kubernetes'
   [authorizer library](../src/ext-k8s-authz.temper.md) (with its
   selectors), with its types, overload ids, and costs, in
   `kubernetesExtensions()` as in Kubernetes' environment; the host
   decides each check, by a `CelAuthorizer` of its own. Message
   literals of an extension's types, checked, estimated (40 each, as
   cel-go), and run, and with them MutatingAdmissionPolicy's
   [typed objects](../src/ext-k8s-mutation.temper.md)
   (`Object{spec: Object.spec{...}}`, every field `dyn`, as
   Kubernetes' own resolver has them). All 103 of Kubernetes' corpus
   cases pass. Left out: JSON patches (`JSONPatch{...}`,
   `jsonpatch.escapeKey`), selecting these objects' fields, and the
   check, as one applies, that each object's type name follows its
   field path.
5. **Showcase:** a tour in seven languages, and a site with a
   playground running one expression in all seven languages, with the
   conformance table.
   *Tour done* (2026-12-21): variables of every kind, errors at
   compile and evaluation, macros, RE2 patterns, and an access policy,
   with identical output in all seven ([demos](../demos/README.md)).

## The regex extension

cel-go's regex extension (`regex.extract`, `regex.extractAll`, and
`regex.replace` with `\0` to `\9`; [ext-regex.temper.md](../src/ext-regex.temper.md))
needs captures, which `matches` doesn't: the RE2 dialect's
`parseRe2Captures` makes each group a `std/regex` capture, `g1`, `g2`,
and so on, numbered by its `(` as RE2 numbers groups, named or not.
Matches are found one at a time with `find(text, begin)`, by Go's
rules for empty matches.

Hosts disagree on captures inside repeats, so `std/regex` accepts
only repeats where every host agrees: a repeat holding a capture must
not match the empty string where it has optional passes, and each
capture inside it must be set on every pass (not under `|` or a `?`,
`*`, or `{0,n}`). The suite's cases put no capture inside such a
repeat; a user pattern that breaks the rule, as `(a?)*`, is an
invalid pattern, a documented departure from cel-go.

## Known gaps

- `string(double)` formats as cel-go does (Go's `%g`: `1e+06`,
  `1.5e+300`), from the host's shortest digits. Lua's runtime gives 16
  significant digits where 17 are sometimes needed, so a few doubles
  print differently there; a pure-Temper shortest-digits algorithm
  would remove the dependency. Official implementations disagree here
  (cel-java uses Java's formatting). `format`'s `%s` and `%d` share these
  digits; its `%f` and `%e` are exact in pure Temper.
- Syntax errors: the first only, with an offset, line, and column.
- Error messages are Celvet's own; the suite checks only that an error
  happens.
- Nesting is limited to 100, in brackets and in the parsed tree, so a
  long chain (`1 + 1 + ...`, a run of `-`) is a syntax error, never a
  stack overflow; cel-go's default is 250, which wouldn't fit Python's
  default recursion limit. As in cel-go,
  `&&` and `||` chains parse to balanced trees, so they can be any
  length; unlike cel-go, which drops pairs of `!` or `-` (so `!!1` is
  `1`), each prefix counts, and `!!1` is an error.

- Kubernetes' libraries: an empty list's `sum()` is the int 0, where
  Kubernetes' dispatch would pick by the list's declared type; an
  invalid literal regex, URL, or version is an evaluation error, not
  Kubernetes' compile-time error; URLs are read as Go 1.21's
  `net/url` reads them; `==` compares any two quantities, where
  Kubernetes' errs when the right side is a sum or difference.
- Kubernetes' schemas: `value(data)` throws on data that doesn't fit
  the schema, where Kubernetes gives an error value when a rule reads
  it (so `validate` fails each rule on such data); an object's `size()` (through `dyn`) counts only its typed,
  non-null fields, where Kubernetes counts all its data's; unknown
  fields compare by CEL's equality (`1 == 1.0`), not Go's; timestamps
  forget the offset they were read with, so `string()` gives UTC;
  years outside 1 to 9999 throw; a duration sum past Go's 292 years
  throws, where Go wraps. Kubernetes' environment also rejects
  mixed-type list and map literals (`[1, 'a']`) and invalid literal
  durations and timestamps as it compiles, which Celvet doesn't yet.

## Open questions

1. **API shape:** decided (2026-12-19): class entry points, as
   Rootling has. `CelProgram.compile(source, env)` is a static that
   gives the program or throws a `CelvetError`, and `evaluate(vars)`
   runs it; no top-level functions (`compileCel` and `parseCel` are
   gone), and host-facing globals may improve anyway with RFC 676.
   `CelEnv` is a property bag (`container`, `macros`) that the checker
   will extend with declarations, so its phases stay compile (parse
   and check, in an environment) and evaluate (with variables). The
   parsed tree is a private field and its types aren't exported. The
   constructor is private and takes only public types, the source and
   environment, since C# makes Temper's private constructors public;
   once Temper's C# fix lands, it could take the parsed tree. There's
   no non-throwing `validate`: with the first syntax error only, it
   would just be `compile` in a `catch`. It earns a place with the
   checker, if editors want every error at once. `evaluate` throws a
   `CelEvaluationError` rather than returning a `CelError` (decided
   2026-12-21, matching cel-go and cel-java).
2. **Host helpers:** decided (2026-12-23): pure generated API only.
   Values print as CEL text, and `celStringList` and `celStringMap`
   take a host's own list and map, typed, so every language has them
   alike. Arbitrary native data (a Python dict of anything) goes
   through JSON: `celFromJsonTree` takes `std/json`'s tree, which every
   host can parse its JSON text into, and `celToJson` gives one back.
   *Host values* (2026-12-30): reading took 64 to 96% of the time on
   Kubernetes objects, mostly `std/json`'s parser
   ([measurements](benchmarks.md#host-values-2026-12-30)), so
   `celFromJson` reads Python's and JavaScript's own JSON values,
   connected, and trees in pure Temper (renamed 2026-12-30: the
   host's own values get the plain name, trees the marker). Read
   eagerly, they still took half the time for a typical object's
   rules, so `celFromJson` now reads lazily, a map's or list's entries
   when a rule first looks in: every rule measured is as fast or
   faster, 2.3 to 10 times on a Deployment's, with evaluation as fast
   as before. Since 2026-12-31 C# (`JsonElement`, `JsonNode`) and Lua
   (tables, as Rootling reads them) are connected too, and `size()`
   takes the host's own count. C++, Java, and Rust wait for Temper's
   optional host dependencies (nlohmann/json, Jackson, serde_json);
   there `celFromJson` takes trees, and throws on anything else,
   naming the language.
3. **Time zones:** UTC and fixed offsets work, in pure Temper; IANA
   names are an error. A pure fallback is the rule, so the choice is
   a compact zone database generated from tzdata into Temper (every
   zone's transitions and its closing POSIX rule; a few hundred
   kilobytes of source in full, much less from 1970 or for a chosen
   set of zones), maybe with host-backed zones where a host has them
   (Python's `zoneinfo`, Java's `java.time`, .NET's
   `TimeZoneInfo`, JavaScript's `Intl`), which would also follow host
   updates. The suite needs only five zones (`Australia/Sydney`,
   `US/Central`, `America/St_Johns`, `Asia/Kathmandu`, and 2009's
   rules), but carrying only those would be a test fixture, not
   support.
   *Seam for a datetime library* (2026-12-23): a separate Temper
   datetime library, or a fuller `std/temporal` (today it has only a
   civil `Date`), could take over parsing, formatting, and zone rules
   without changing Celvet's API: `CelTimestamp` and `CelDuration` are
   plain `seconds` and `nanos`, as protobuf's messages are, never a
   library's type, and everything else is internal to
   [time.temper.md](../src/time.temper.md), in three groups. Text:
   `parseTimestamp` and `timestampText` (RFC 3339, as cel-go's strict
   reader takes it) and `parseDuration` and `durationText` (Go's
   syntax, exact to the nanosecond); a library would need that
   strictness and Go's duration syntax, which general ones rarely have,
   so durations' text likely stays here. Calendar: `daysFromCivil` and
   `fieldsOf`, proleptic Gregorian over years 1 to 9999. Zones:
   `zoneOffset(zone)`, the one seam that must change, since an IANA
   zone's offset depends on the moment: it becomes an offset for a
   zone at a timestamp's seconds, which a zone database (generated or
   host-backed) answers; `timePart` is its only caller. No refactor
   now: moving these into a module of their own is a restructuring, a
   change of its own, best made with t2241, when the zone signature
   changes anyway.
4. **Cost model:** decided (2026-12-23): cel-go's constants, with
   the few differences documented in
   [checker-design.md](checker-design.md#cel-go-checks).
5. **Double formatting:** keep cel-go's `%g`, or another
   implementation's?
6. **Oracles:** a Go toolchain for differential tests against cel-go,
   or Python CEL packages, each needing approval.
7. **Tree-shakable extensions** (t2340, decided 2026-12-28): an app
   should carry only the extensions it uses. Before, one that enabled
   none still carried them all: bundled with esbuild (minified), parse,
   check, and evaluate with `extensions: []` was 249.9 kB (72.1 kB
   gzipped), and the whole API 253.0 kB (73.0 kB); in Rust, a release
   binary doing the same and one using Kubernetes' libraries were the
   same size (10.19 MB). Three things kept it all: calls, costs,
   estimates, and declarations reached every extension's code by name
   or code; every module-level value is made as the library starts
   (Rust's `init`, JavaScript's top-level statements), and Temper's
   JavaScript makes every class with a call (`extends type(...)`),
   which a bundler must keep; and Celvet is one module.
   *Done* (t2355, 2026-12-28): every extension is an
   [object](../src/extensions.temper.md), a `CelExtension` from a
   function of its own (`stringsExtension()`, ...), with its
   declarations, codes, calls, costs, estimates, macros, types, and
   literal patterns, and nothing at module level that reaches its
   code; opaque values (`CelIp`, `CelUrl`, ...) compare, print, and
   size themselves, as `CelOpaque`s. `CelEnv`'s `extensions` takes
   the objects, and the default is the standard library alone, as
   cel-go's is. `allExtensions()` gives every one,
   `kubernetesExtensions()` Kubernetes' environment (with cel-go's
   behavior, by an object of its own), and `extensionsNamed(names)`
   turns names into objects, so only apps choosing by name reach them
   all. Names that several declare (`reverse`, `indexOf`, `string`
   for addresses, `compareTo` for versions and quantities) go by
   their first argument's type to the one with an overload for it;
   estimates go to the first extension that prices a call,
   Kubernetes' first, as its estimator comes before cel-go's, and
   Kubernetes' libraries price their functions' calls at run time
   whatever the arguments (a string's `indexOf` too), as its cost
   tracker does. Bundled with esbuild, the minimal app is 254.5 kB
   (73.2 kB gzipped) and the whole API 258.7 kB (74.4 kB): no gain
   yet, as Temper's JavaScript still makes every class as the module
   loads. With the generated code's classes and module-level values
   hand-marked `/* @__PURE__ */` (the fix Temper plans, t829), esbuild
   drops every extension: the minimal app falls to 149.2 kB (42.4 kB
   gzipped), with none of the extensions' text left in it, where the
   same marking before this change still kept them (240.5 kB, 69.9 kB
   gzipped). Next: t829 for JavaScript, and module initialization
   that runs only what's reached (t2356), which should let Rust's
   linker, and likely C++'s, Java's, and C#'s linkers and trimmers,
   drop the rest (not yet measured). A few small helpers in extension
   files stay reached from the core: the network types' size ranges
   for estimates, the block extension's slot names,
   `cel.@mapInsert`'s name, which the planner builds in place, and
   the letter test that Kubernetes' escaped field names use.
