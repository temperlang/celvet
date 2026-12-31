# Celvet

[CEL](https://cel.dev/), the Common Expression Language, the same in
every language. CEL is the small, safe expression language behind
Kubernetes validation rules and admission policies, Google Cloud IAM
conditions, Envoy, and Buf's Protovalidate: no loops, no side effects,
and errors as values. Celvet evaluates it in pure Temper, so a rule
means exactly the same in C++, C#, Java, JavaScript, Lua, Python, and
Rust, with no protobuf dependency, checked against CEL's own
conformance suite on every one.

**Status: early; see [the plan](docs/plan.md).** The full grammar
parses, macros included, and expressions evaluate with CEL's
semantics: 64-bit integers whose overflow is an error, `uint`, IEEE
doubles, numbers equal across types, commutative `&&` and `||` that
absorb errors, strings, bytes, lists, maps, `in`, field selection,
`has`, the comprehension macros, the type conversions, `matches`
with RE2 patterns, timestamps and durations to the nanosecond,
in UTC or fixed offsets (IANA time-zone names not yet), and cel-go's
optional values (`m.?key.orValue('none')`, `[?x]`), and cel-go's
strings, math, lists, sets, encoders, bindings, two-variable
comprehensions, regex, block, and network extensions
(`'%.2f'.format([x])`, `math.greatest(a, b)`, `xs.sortBy(x, -x)`,
`sets.contains(a, b)`, `base64.encode(b)`, `cel.bind(x, e, x + x)`,
`m.transformMap(k, v, v + 1)`, `regex.extract(s, 'id:(\\d+)')`,
`cidr('10.0.0.0/8').containsIP(addr)`), and
Kubernetes' lists, regex, URL, format, semver, quantity, and
authorizer libraries
(`xs.sum()`, `s.findAll('[0-9]+')`, `url(s).getHost()`,
`format.dns1123Label().validate(name)`,
`semver(v).isLessThan(semver('1.30.0'))`,
`quantity(mem).isLessThan(quantity('2Gi'))`,
`authorizer.group('apps').resource('deployments').check('create').allowed()`)
and its mutations' typed objects (`Object{spec: Object.spec{replicas: 3}}`), with its costs, each
brought in by an environment that asks for it, and
Kubernetes' structural schemas, to check CRD rules without a
cluster. Values go to
and from JSON. All 2,160 conformance cases in reach pass on all
seven languages (see [Tests](#tests)). The type checker, host
functions, and cost limits are in, with partial evaluation to come.
It stays beta until Temper's translations reach 1.0, and the API
will change.

## Example

In Temper:

```temper
let program = CelProgram.compile("user.age >= 18 && 'admin' in user.roles") orelse panic();

let vars = new MapBuilder<String, CelValue>();
vars.set("user", celMapOf(
  [new CelString("age"), new CelString("roles")],
  [new CelInt(42i64), new CelList([new CelString("admin")])],
));
program.evaluate(vars);   // CelBool(true)

let noVars = new Map<String, CelValue>([]);

// Overflow never wraps: evaluate throws
// CelEvaluationError("integer overflow").
(CelProgram.compile("9223372036854775807 + 1") orelse panic())
  .evaluate(noVars);

// Inside an expression, errors are values, which || and && absorb.
(CelProgram.compile("1 / 0 == 1 || true") orelse panic())
  .evaluate(noVars);  // CelBool(true)

// RE2 patterns, searched for anywhere in the string.
(CelProgram.compile("'release-1.2'.matches('^release-[0-9]+\\\\.[0-9]+$')") orelse panic())
  .evaluate(noVars);  // CelBool(true)

// Names resolve in a container, given in an environment.
CelProgram.compile("x + 1", { container: "com.example" }) orelse panic();

// Syntax errors throw: "1 +" gives CelSyntaxError("unexpected end of input", 3).

// Extensions come in by the environment: one, several, or allExtensions().
(CelProgram.compile("'%s is %d'.format(['Ada', 36])", { extensions: [stringsExtension()] }) orelse panic())
  .evaluate(noVars);  // "Ada is 36"

// Timestamps and durations, to the nanosecond.
(CelProgram.compile("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')") orelse panic())
  .evaluate(noVars);  // timestamp("2009-02-14T01:01:30Z")

// Optional values, for data that may not be there.
(CelProgram.compile("{'en': 'native'}.?fr.orValue('none')") orelse panic())
  .evaluate(noVars);  // "none"

// Plain JSON in, as variables, and results out (std/json's trees).
let data = new MapBuilder<String, CelValue>();
data.set("user", celFromJsonTree(parseJson("{\"age\": 36, \"roles\": [\"admin\"]}")) orelse panic());
(CelProgram.compile("user.age >= 18 && 'admin' in user.roles") orelse panic())
  .evaluate(data);  // CelBool(true)
celToJson(new CelList([new CelInt(1i64), new CelBytes([255])]));  // [1,"/w=="]

// Kubernetes CRD rules, checked without a cluster.
let rule = "{\"rule\": \"self.replicas <= 10\", \"message\": \"at most 10\"}";
let crd = CelSchema.fromJson(parseJson(
  "{\"type\": \"object\", \"properties\": {\"replicas\": {\"type\": \"integer\"}}, \"x-kubernetes-validations\": [${rule}]}"
) orelse panic()) orelse panic();
crd.validate(parseJson("{\"replicas\": 11}") orelse panic());
// One CelViolation, as Kubernetes writes it: <nil>: Invalid value: at most 10

// With declarations, programs are type-checked as they compile.
let env: CelEnv = {
  declarations: new CelDeclarations([
    new CelVariable("user", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.dynType)),
    new CelVariable("limit", CelTypeSpec.intType),
  ]),
};
(CelProgram.compile("limit * 2", env) orelse panic()).resultType;  // int
// "limit + 'a'" throws a CelCheckError, with every issue, each at its
// offset, line, and column: found no matching overload for '_+_'
// applied to '(int, string)'.
```

`CelProgram.compile(source, env)` gives the program, or throws a
`CelvetError`: a `CelSyntaxError`, the first syntax error with its
offset in code points, or a `CelCheckError`, every type error, when
the environment has declarations; its `format()` shows each under its
source line, as cel-go does. The environment, a `CelEnv`, is optional:
its `container` is the namespace names resolve in, `macros: false`
leaves `has`, `all`, and the other macros as plain calls, and
`declarations` (a `CelDeclarations` of `CelVariable`s and
`CelFunction`s with `CelOverload`s, typed by `CelTypeSpec`s) turns on
the type checker: names must be declared, and a program's
`resultType` is its static type (`dyn` when unchecked). By default an
environment has the standard library alone, as cel-go's does; its
`extensions` bring others in, each a `CelExtension` from a function
of its own: `stringsExtension()`, `mathExtension()`,
`listsExtension()`, `setsExtension()`, `encodersExtension()`,
`bindingsExtension()`, `comprehensionsExtension()`,
`regexExtension()`, `blockExtension()`, and `networkExtension()`,
cel-go's, and `kubernetesListsExtension()`, `kubernetesRegexExtension()`,
`kubernetesUrlsExtension()`, `kubernetesFormatExtension()`,
`kubernetesSemverExtension()`, `kubernetesQuantityExtension()`, and
`kubernetesAuthzExtension()`, Kubernetes', and
`kubernetesMutationExtension()`, its mutations' `Object` types.
`allExtensions()` is every one, and
`kubernetesExtensions()` Kubernetes' whole environment, the cel-go
extensions it has and its libraries, with `celGoCompatible`. The
authorizer asks the host: `kubernetesAuthorizer(a)` is `authorizer`'s
value, for a host's `CelAuthorizer` `a`, which decides each
`CelAuthzRequest`.
`extensionsNamed(["strings", "kubernetes"])` gives them by name, for
apps that choose by name. (Until 2026-12-28, cel-go's ten extensions were
on by default, and `extensions` took names; now `allExtensions()`
brings those in, with Kubernetes' libraries, and
`extensionsNamed(names)` takes the names.) So an app carries only the extensions it
names (once bundlers and linkers can drop the rest, which for
JavaScript waits on Temper; [details](docs/plan.md#open-questions)).
Celvet follows the CEL language definition; `celGoCompatible: true`
does as cel-go does where they differ (a duration's
`getMilliseconds()` and the zero timestamp, so far;
[details](src/eval.temper.md#cel-go-compatibility)). An extension's
functions, macros, and types are unknown without it, checked or not
([details](src/extensions.temper.md)). `evaluate`
gives a `CelValue`, or throws a `CelEvaluationError`, also a
`CelvetError`, with the message of the error the expression ended in,
as cel-go and cel-java do. Within the expression, errors stay values,
as CEL says, so `&&` and `||` absorb them.

Every value's `toString()` is CEL text for it, which evaluates back
to the same value (errors aside): `"Ada"`, `36`, `36.0`, `1u`,
`b"\x00"`, `[1, "a"]`, `{"en": "native"}`, `double("NaN")`,
`optional.of(1)`. Hosts
show values that way too (`str` in Python, `tostring` in Lua,
`ToString` in C#), so none needs a formatter of its own. Hosts make
variables from their own data with the value classes
(`new CelString("Ada")`), `celStringList` from a list of strings,
`celStringMap` from a map with string keys, in the map's order, and
`celFromJsonTree` from `std/json`'s tree of any JSON (every number a
`double`, as JSON's are, so `user.age >= 18` works and `user.age + 1`
needs `int(user.age)`). `celFromJson` takes a tree too, and the host's own
JSON values (C#'s `JsonElement` and `JsonNode`, JavaScript's
`JSON.parse`, Lua's tables as lua-cjson or dkjson give them, and
Python's `json.loads`; not yet C++, Java, or Rust, whose JSON
libraries aren't built in), and reads only what rules reach, so a rule on a typical Kubernetes object runs 2 to
10 times faster than reading it all first, and a cheap one on a big
object up to hundreds of times ([details](src/host-json.temper.md)).
`celToJson` gives a value back as JSON, by protobuf's mapping:
integers past ±2^53 as strings, NaN and the infinities as `"NaN"` and
the rest, bytes as base64, and timestamps and durations as their
text; types, errors, and maps with keys other than strings throw
([details](src/json.temper.md)).

A host adds functions by declaring them (a `CelFunction` named, say,
`acme.greet`, with `CelOverload`s, each with an id) and passing their
implementations to `evaluate(vars, functions)`, keyed by overload id;
each is a function from the arguments, a receiver's first, to a
`CelValue` (a `CelError` is an error value). Calls find namespaced
names through the container, as variables are found. With a
`costLimit` in the environment, evaluation stops with a
`CelEvaluationError` once it costs more; `evaluateDetails(vars,
functions, costLimit)` gives the value or the error, with what it
cost, as cel-go's `EvalDetails` does; and `estimateCost()` gives a
checked program's least and most cost, from variables' declared
`maxSize`s and `itemMaxSize`s and overloads' declared `cost`s, in
cel-go's units ([the model](src/cost.temper.md)). Syntax and check errors
both carry an offset, line, and column, and `format()` them as cel-go
does.

Every language calls it the same way: `CelProgram.compile` in C++,
Java, JavaScript, Lua, and Python, `CelProgram.Compile` in C#, and
`CelProgram::compile` in Rust, with `None` for the default environment.
Property bags (`CelEnv`, `CelDeclarations`, `CelVariable`) take
names as keyword or named arguments in Python and C#, as object
literals through `CelEnv.new({...})` in JavaScript, and as builders in
Java (`new CelEnv.Builder().container("acme").build()`) and Rust
(`celvet::builders::CelEnvBuilder {}.options().container(...).build()`,
required settings in the struct). C++ and Lua take settings in order,
`nullptr` or `nil` for those left out (`container`, `macros`,
`declarations`, `costLimit`, `extensions`, `celGoCompatible`); that's Temper's translation, not
Celvet's, and the tours show each.

For Kubernetes' CRD rules, `CelSchema.fromJson(schema)` reads a
structural schema (`resourceFromJson` for a resource's root, with
`kind`, `apiVersion`, and `metadata`'s names): its `type` declares
`self`, with an object type for each object, whose fields rules
select by their escaped names (`self.spec.replicas`, `self.x__dash__y`),
and `value(data)` reads data as Kubernetes shows it to rules
([details](src/k8s-schemas.temper.md)), with `set` and `map` lists
compared as Kubernetes compares them. `ruleEnv()` is the environment
Kubernetes compiles the schema's rules in, whose estimates match
Kubernetes', with its sizes from `maxLength`, `maxItems`, and
`maxProperties` ([costs](src/k8s-costs.temper.md)), and
`validate(data, old)` checks an object, or an update, against every
`x-kubernetes-validations` rule in the schema, as Kubernetes does
(`oldSelf`, `messageExpression`, `reason`, `fieldPath`, cost limits),
giving each violation with Kubernetes' field path and message
([validation](src/k8s-validation.temper.md)).

A [tour](demos/README.md) uses Celvet from each language, from
variables of every kind to an access policy, with identical output.

## Speed

Celvet compiles a rule in microseconds and evaluates the tour's access
policy in 2 to 30 µs in C#, Java, JavaScript, C++, and Rust (70 µs in
Python, 230 µs in Lua). Against each language's other CEL libraries,
on seven typical workloads giving the same results
([details](docs/benchmarks.md)):

- **Python:** 10 to 30 times faster to evaluate than cel-python, and
  1.7 to 3 times faster to compile.
- **Java:** compiles 4 to 17 times faster than Google's cel-java, and
  evaluates from twice as fast to 1.2 times as long, except a 200-name
  list, 2.7 times as long.
- **JavaScript:** compiles 6 to 36 times faster than Buf's
  `@bufbuild/cel`, and evaluates from 10 times faster (rules with
  `matches`) to 2.8 times as long; `@marcbachmann/cel-js`, written for
  JavaScript, compiles 5 to 13 and evaluates 4 to 18 times faster than
  Celvet, and is a third of Celvet's size (25 KB gzipped against 74 KB
  for Celvet's whole API, with every extension).
  On 1,248 of CEL's core conformance cases, run unchecked, Celvet
  passes all, Buf 1,215, and `@marcbachmann/cel-js` 1,093.
- **C#:** compiles 3 to 8 times faster than Cel.NET; Celly, built for
  speed in C#, evaluates 1.2 to 6 times faster than Celvet.
- **Rust:** compiles about as fast as cel-rust (1.9 times faster to
  1.2 times as long); cel-rust evaluates up to 25 times faster.

On 790 real expressions (Kubernetes' and Gateway API's CRD rules and
policies, cel-go's and CEL's own examples; [real
CEL](docs/benchmarks.md#real-cel-2026-12-30)), every CRD rule gives the
same result in every library but two JavaScript ones. Celvet evaluates
about 20 to 25 times faster than cel-python, and CRD rules in about half
cel-java's time; Celly, Cel.NET, and `@bufbuild/cel` evaluate 1.2 to
2.4 times faster, and cel-rust and `@marcbachmann/cel-js` 8 to 14
times. Celvet compiles faster than all but cel-js,
`@marcbachmann/cel-js`, and Celly (about level). Against Go's cel-go,
Google's reference implementation, Celvet in Java and C# compiles 10
to 40 times faster, and evaluates in half cel-go's time in Java and
about as fast in C#.

Except JavaScript's, the seven workloads' numbers predate Celvet's
planner; all compare each library's unchecked programs (and cel-java's
checked ones too);
docs/benchmarks.md has the planner's later gains, and since, the list
and map macros build their results in place: 1.1 to 2.9 times faster
over 50 maps. Timings are from one shared, noisy machine; ratios are
ranges over workloads and rounds.

## Tests

The tests are CEL's own conformance suite (cel-expr/cel-conformance),
vendored in [vendor/cel-conformance](vendor/cel-conformance) at a
pinned commit (see [NOTICE](NOTICE)). `scripts/conformance_json.py`
reads its textproto files, with a small reader of its own, into JSON in
[tests/conformance](tests/conformance), and `scripts/conformance_tests.py`
turns that into one Temper test per suite, run on every backend. Cases
Celvet can't run yet are skipped with their reasons, counted in
[tests/conformance/README.md](tests/conformance/README.md): protobuf
messages (out of scope), five that need IANA time-zone names, and one
a C# bug in Temper's regular expressions. Every other case runs both unchecked and
type-checked against its declarations, comparing the checker's result
type with the suite's where it gives one. Hand-written tests cover the
rest: edges of integer and double arithmetic, syntax errors, and
conversions, each in the source file whose code it checks.

Beyond the suite, CEL as people write it: the 326 rules of Gateway
API's CRDs (every release from v0.8.1) and Kubernetes' own, and 552
expressions from admission policies, cel-go's examples, codelab, and
policies, and CEL's language definition
([tests/corpus](tests/corpus/README.md)). Each must compile,
type-checked, in its own environment (a CRD rule on its schema node,
within Kubernetes' cost limit), and evaluate to its result where the
source gives one. All pass but those needing what Celvet doesn't have
(protobuf messages and IANA time zones) and the sources' own slips,
each listed with its reason.

## Development

Written with Claude Code and Opus 5.5.

Clone with the regex parser, a submodule (`git submodule update
--init` adds it to a clone made without):

    git clone --recurse-submodules https://github.com/temperlang/celvet

Run tests with [Temper](https://temperlang.dev/), on the interpreter
while working:

    temper test -b interp --library celvet

Or on every backend:

    temper test -b cpp -b csharp -b java -b js -b lua -b py -b rust --library celvet

`--library celvet` leaves out the regex parser's own tests.

Lua's tests also read values as
[lua-cjson](https://github.com/openresty/lua-cjson) parses them, so
they need it, for testing only: Temper libraries can't declare
test-only dependencies yet, so the tests look for it themselves, and
fail without it, saying so, unless `LUA_CJSON_OPTIONAL=1` is set. CI
installs 2.1.0.10-1 from LuaRocks for Lua 5.4 and 5.1, whose build
LuaJIT loads too. Locally, either:

    luarocks --lua-version 5.4 install --local lua-cjson 2.1.0.10-1
    eval "$(luarocks --lua-version 5.4 path)"

(likewise 5.1), or build it from its source (tag 2.1.0.10) against
each Lua's headers, and point `LUA_CPATH` at it:

    cc -O2 -fPIC -shared -I<lua's include dir> lua_cjson.c strbuf.c fpconv.c -o <dir>/cjson.so
    LUA_CPATH='<dir>/?.so;;' temper test -b lua --library celvet

Run the tours, after `temper build` for their languages, and compare
their output (see [demos](demos/README.md)):

    uv run demos/run.py [LANGUAGE ...]

Benchmark Celvet against cel-go (on real CEL), cel-java, cel-js,
`@bufbuild/cel`, `@marcbachmann/cel-js`, cel-python, cel-rust, Celly,
and Cel.NET, after the same builds (see [bench](bench/README.md); results in
[docs/benchmarks.md](docs/benchmarks.md)), on seven workloads or on
the corpus's real CEL:

    uv run scripts/bench.py [LANGUAGE ...]
    uv run scripts/bench_corpus.py [LANGUAGE ...]

After changing the conversion scripts or `tests/conformance/skips.toml`,
regenerate the JSON and the tests:

    uv run scripts/conformance_json.py && uv run scripts/conformance_tests.py

Source files in `src/` are literate Markdown: `values.temper.md` has
the values, equality, and ordering, `numbers.temper.md` checked
integer arithmetic, `uint`, and number formatting, `ast.temper.md` the
expression tree, `parser.temper.md` the lexer, parser, and macros,
`eval.temper.md` the `CelProgram` entry point and evaluation,
`plan.temper.md` the plan it evaluates, with names and calls resolved
once, `time.temper.md` timestamps, durations, and time zones,
`optional.temper.md` optional values,
`ext-strings.temper.md`, `ext-math.temper.md`, `ext-lists.temper.md`,
`ext-sets.temper.md`, `ext-encoders.temper.md`,
`ext-bindings.temper.md`, `ext-comprehensions.temper.md`,
`ext-regex.temper.md`, `ext-block.temper.md`,
`ext-network.temper.md`, and `ext-k8s.temper.md` with its
`ext-k8s-*.temper.md` (`ext-k8s-mutation.temper.md` the message
literals of mutations) the extensions (each an object with its
declarations, codes, and costs, as `extensions.temper.md` has them,
which an environment's `extensions` bring in),
`k8s-schemas.temper.md` Kubernetes' structural schemas, with
`k8s-list-types.temper.md` their `set` and `map` lists,
`k8s-costs.temper.md` their sizes and costs, and
`k8s-validation.temper.md` checking data against their rules,
`json.temper.md` JSON in and out,
`declarations.temper.md` types and declarations,
`checker.temper.md` the type checker, `standard.temper.md` the
standard library's declarations, and
`functions.temper.md` the standard functions. Each has tests of its
own code, if any, using helpers from `eval.temper.md`.
`conformance.temper.md` runs the generated `conformance-*.temper.md`
tests.

`matches` parses its patterns with the RE2 dialect of the
[Temper regex parser](https://github.com/temperlang/temper-regex-parser),
a git submodule in `deps/temper-regex-parser`, pinned to a commit of
its `dialects` branch. It's a library of its own in the same build, so
`temper build` generates it beside Celvet, and every generated Celvet
package depends on its `temper-regex-parser` package. Celvet won't be
published until the parser is, at a release with the RE2 dialect. To
move the pin, fix or change the parser upstream first, then check out
the new commit and commit `deps/temper-regex-parser`:

    git -C deps/temper-regex-parser fetch
    git -C deps/temper-regex-parser checkout <commit>

CEL's [language definition](vendor/cel-spec/doc/langdef.md) is vendored
beside the suite, at a pinned commit, as the reference the code cites.

The [site](https://temperlang.github.io/celvet/), with a playground
running the JavaScript library, is built from the tours, checking the
playground against the tours' output (see `site/build.py`):

    npm ci --prefix site
    temper build -b js
    uv run site/build.py
    python3 -m http.server --bind 127.0.0.1 -d site/build

CI ([test.yml](.github/workflows/test.yml)) runs the tests and the
tours on every backend, with Temper's compiler built from a pinned
commit, and builds the site, publishing it to GitHub Pages from main.

## License

Apache-2.0 OR MIT, at your option; see [COPYRIGHT](COPYRIGHT).
