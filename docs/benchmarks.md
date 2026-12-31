# Benchmarks

Celvet against the other CEL implementations in each language, on the
same expressions and variables, after checking that every library gives
the same results. How to run them, and exactly what each task times, is
in [bench/README.md](../bench/README.md). [Real CEL](#real-cel-2026-12-30),
first, is from
[bench/results/2026-12-30-corpus.md](../bench/results/2026-12-30-corpus.md),
and [host values](#host-values-2026-12-30), next, from runs of its
own.
Every number after it, but
for [four JavaScript libraries](#javascript-four-libraries) on
2026-12-24, is from
[bench/results/2026-12-22.md](../bench/results/2026-12-22.md), which
has the full tables per language (each workload and task, times with
their ranges, and peak memory), and its `.json` has every sample;
the before-and-after of prebuilt literals, below, compares runs of its
own and the day's earlier results (in git history).

## Real CEL (2026-12-30)

The workloads below are seven, written for the benchmark. These are
the 878 expressions of Celvet's [corpus](../tests/corpus/README.md),
as people write CEL: 326 CRD rules from Kubernetes and Gateway API
(with their message expressions), 93 of their admission policies'
expressions, 295 from cel-go's examples, codelab, and policies, and
164 examples from CEL's language definition. Each library is compared
on the 790 that need only standard CEL: the rest need an extension
(Kubernetes' libraries, cel-go's strings, lists, and sets), a host
function, optional values, or Kubernetes' typed objects, which each
library has its own set of, or none; 24 are the sources' own oddities
and are left out. 606 of the 790 have inputs: a CRD rule gets an
object made from its schema (every field set, two items in each list),
cel-go's examples their bindings; the policies have none in their
sources and are only compiled. 290 have the source's result.

On the same machine as below, three rounds of each language, each
round a language at a time (JavaScript's in two parts), alternating
the order, holding the machine's heavy-job lock; other agents' light
work went on beside them. Celvet at 4232383 (after the faster
evaluation of c36cec4), built by Temper at 94e172d3e (Celvet's pin),
with each library's defaults, unchecked but cel-java's and cel-go's
second runs, which type-check with every variable `dyn`. There's no
Celvet in Go (Temper has no Go backend yet), so cel-go, Google's
reference implementation, is compared with Celvet in each other
language, and its results with Celvet's in Python.

**Correctness.** Each library's result on each expression with inputs
against Celvet's in the same language (cel-go's against Python's), and
against the source's:

| Language | Library | Compiled (of 790) | Same as Celvet (of 606) | Error where Celvet has a value | Another value | Source's result (of 290) |
|---|---|---:|---:|---:|---:|---:|
| all five | Celvet | 790 | 606 in each language | | | 287 |
| C# | Celly 1.2.1 | 790 | 603 | 0 | 0 | 290 |
| C# | Cel.NET 2.3.1 | 790 | 591 | 5 | 7 | 278 |
| Go | cel-go 0.30.0 (both runs) | 790 | 602 | 0 | 1 | 289 |
| Java | cel-java 0.16.0 (both runs) | 790 | 603 | 0 | 0 | 290 |
| JavaScript | cel-js 0.8.2 | 712 | 414 | 188 | 4 | 144 |
| JavaScript | `@bufbuild/cel` 0.6.2 | 790 | 600 | 1 | 2 | 287 |
| JavaScript | `@marcbachmann/cel-js` 8.0.1 | 790 | 580 | 22 | 1 | 285 |
| Python | cel-python 0.5.0 | 790 | 589 | 11 | 3 | 276 |
| Rust | cel-rust 0.16.1 | 790 | 602 | 0 | 1 | 289 |

- **Celvet's three misses are IANA time zones**
  (`getHours('America/New_York')`), which it doesn't have yet; every
  other library here but cel-js has them. Its results are the same in
  all five languages run (C++ and Lua, with nothing to compare, weren't).
- **Every Kubernetes and Gateway API rule gives the same result in
  every library** but two: `@marcbachmann/cel-js` fails 18 Gateway API
  rules with `has() invalid argument`, as it can't test a field of an
  indexed element (`has(self.matches[0].path)`), and cel-js lacks
  `matches` and the rest below.
- **cel-java and Celly give the source's result on all 290**, and
  match Celvet everywhere but the time zones. **cel-go** matches
  Celvet everywhere but the time zones and `getMilliseconds`, below.
- **The others' departures**, each checked against CEL's language
  definition and conformance suite:
  - `duration('1.234s').getMilliseconds()` is 1234 in cel-go,
    cel-python, cel-rust, and `@marcbachmann/cel-js`, where the language
    definition and the suite (`get_milliseconds`) say 234, the
    milliseconds part (the suite notes that this "will be
    deprecated"; cel-go gives the whole duration in milliseconds);
  - cel-python has no three-argument `map` (`xs.map(x, x > 1, x * 2)`),
    no `timestamp(int)`, no `duration('0')`, and errors comparing
    across numeric types under `dyn` (`dyn(3.0) == 3`); its
    `string(true)` is `"True"`, as is Cel.NET's;
  - Cel.NET reads durations with NodaTime, which rejects
    `duration('-500ms')`, `duration('1.234s')`, and `duration('0')`,
    and keeps them unnormalized, so `duration('1h') ==
    duration('60m')` is false; its `size(string(b))` counts UTF-16
    units, 2 for one emoji;
  - `@bufbuild/cel` reads `timestamp(int)` as milliseconds (as found
    before), and neither it nor `@marcbachmann/cel-js` has `matches`
    as a global function (`matches(s, re)`), which the language
    definition lists beside the method;
  - `@marcbachmann/cel-js` also fails `[].exists(i, i > 0)` with an
    internal error about overlapping overloads, and has no
    `string(duration)`.

**Speed.** Celvet's time over each library's: per round, the geometric
mean over the expressions both ran right of the ratio of medians; the
median round, and in brackets the lowest and highest. Under 1, Celvet
is faster. CRD rules are compiled (316) and evaluated on their objects
(314); the policies (169) only compiled; the examples (305) compiled
and evaluated (270 to 284, as each library got them right).

| Language | Against | CRD rules, compile | CRD rules, eval | policies, compile | examples, compile | examples, eval |
|---|---|---|---|---|---|---|
| C# | Celly | 1.2 (1.1 to 1.2) | 1.7 (1.7 to 1.7) | 0.81 (0.78 to 0.88) | 0.87 (0.85 to 0.92) | 1.8 (1.8 to 1.9) |
| C# | Cel.NET | 0.2 (0.19 to 0.21) | 1.2 (1.2 to 1.2) | 0.13 (0.12 to 0.13) | 0.13 (0.13 to 0.13) | 1.4 (1.3 to 1.5) |
| Java | cel-java, parsed only | 0.16 (0.16 to 0.17) | 0.47 (0.47 to 0.48) | 0.12 (0.12 to 0.13) | 0.14 (0.14 to 0.16) | 0.76 (0.76 to 0.77) |
| Java | cel-java, type-checked | 0.074 (0.073 to 0.079) | 0.65 (0.64 to 0.65) | 0.069 (0.067 to 0.074) | 0.073 (0.072 to 0.081) | 1 (0.99 to 1) |
| JavaScript | cel-js | 3.5 (3.4 to 3.6) | 0.74 (0.73 to 0.75) | 3.6 (3.5 to 3.8) | 3.3 (3.3 to 3.3) | 0.42 (0.41 to 0.42) |
| JavaScript | `@bufbuild/cel` | 0.19 (0.19 to 0.2) | 1.3 (1.3 to 1.3) | 0.19 (0.18 to 0.2) | 0.21 (0.21 to 0.22) | 2.4 (2.4 to 2.5) |
| JavaScript | `@marcbachmann/cel-js` | 19 (17 to 19) | 14 (14 to 14) | 26 (26 to 29) | 20 (19 to 20) | 13 (12 to 13) |
| Python | cel-python | 0.48 (0.48 to 0.49) | 0.038 (0.037 to 0.039) | 0.46 (0.45 to 0.46) | 0.39 (0.39 to 0.4) | 0.049 (0.048 to 0.049) |
| Rust | cel-rust | 0.77 (0.67 to 0.77) | 8 (7 to 8.5) | 0.77 (0.71 to 0.79) | 0.62 (0.62 to 0.63) | 10 (10 to 10) |

And Celvet in each language over cel-go, Go's, the same way (round by
round, as the languages ran in turn); cel-go's checked run in the
second line of each:

| Celvet in | Against | CRD rules, compile | CRD rules, eval | policies, compile | examples, compile | examples, eval |
|---|---|---|---|---|---|---|
| C# | cel-go, parsed only | 0.093 (0.092 to 0.11) | 0.84 (0.78 to 0.85) | 0.047 (0.044 to 0.066) | 0.052 (0.041 to 0.059) | 1 (0.76 to 1) |
| | cel-go, type-checked | 0.069 (0.069 to 0.078) | 1.2 (1.1 to 1.2) | 0.039 (0.037 to 0.055) | 0.042 (0.033 to 0.048) | 1.2 (0.92 to 1.2) |
| Java | cel-go, parsed only | 0.075 (0.054 to 0.079) | 0.47 (0.35 to 0.48) | 0.03 (0.03 to 0.035) | 0.042 (0.033 to 0.043) | 0.49 (0.43 to 0.55) |
| | cel-go, type-checked | 0.056 (0.041 to 0.059) | 0.67 (0.51 to 0.68) | 0.025 (0.025 to 0.029) | 0.034 (0.026 to 0.036) | 0.58 (0.52 to 0.67) |
| JavaScript | cel-go, parsed only | 1.2 (1.2 to 1.3) | 14 (14 to 15) | 0.76 (0.62 to 0.82) | 0.83 (0.59 to 0.93) | 15 (11 to 17) |
| | cel-go, type-checked | 0.92 (0.9 to 0.96) | 20 (20 to 22) | 0.63 (0.52 to 0.68) | 0.67 (0.48 to 0.76) | 19 (13 to 21) |
| Python | cel-go, parsed only | 3.2 (3 to 3.3) | 28 (26 to 29) | 1.7 (1.6 to 1.8) | 1.7 (1.4 to 1.9) | 30 (25 to 34) |
| | cel-go, type-checked | 2.4 (2.2 to 2.5) | 40 (37 to 43) | 1.4 (1.3 to 1.5) | 1.4 (1.1 to 1.6) | 36 (30 to 41) |
| Rust | cel-go, parsed only | 0.63 (0.63 to 0.7) | 12 (12 to 13) | 0.32 (0.32 to 0.4) | 0.28 (0.26 to 0.32) | 8.9 (8.3 to 10) |
| | cel-go, type-checked | 0.47 (0.47 to 0.52) | 17 (16 to 19) | 0.27 (0.26 to 0.33) | 0.23 (0.21 to 0.26) | 11 (10 to 12) |

What it means:

- **Go: Celvet in Java and C# outrun cel-go**, Google's reference
  implementation, at both tasks: they compile 10 to 40 times faster
  (cel-go's parser is the slow part: about 60 µs for a CRD rule), and
  Java evaluates in about half cel-go's time, C# about as fast (0.84
  to 1.2). Celvet in Rust also compiles 1.6 to 4 times faster than
  cel-go, and in JavaScript from 1.6 times faster (policies) to 1.2
  times as long (CRD rules), but both evaluate 9 to 20
  times slower, and Python 25 to 40. cel-go's checked programs
  evaluate about 1.5 times faster than its unchecked ones and take
  1.2 to 1.5 times as long to compile.
- **Python: about 20 to 25 times faster to evaluate than
  cel-python**, and 2 to 2.6 times faster to compile.
- **Java: faster than cel-java, Google's own, at both.** Celvet
  compiles 6 to 8 times faster than cel-java parses, 13 to 15 times
  faster than it type-checks, and evaluates CRD rules in about half
  its time; the examples in three quarters (0.76), or level with
  cel-java's checked programs (1).
- **C#: compiles 5 to 8 times faster than Cel.NET and about as fast as
  Celly; both evaluate faster**: Celly 1.7 to 1.8 times, Cel.NET 1.2
  to 1.4 times. On `matches`, Celvet evaluates faster than Cel.NET
  (up to 800 times on 2026-12-29), which seems to build its pattern
  on every call.
  Celvet evaluates a CRD rule in about 0.4 µs at the median.
- **JavaScript: `@marcbachmann/cel-js` is 13 to 26 times faster at
  everything**. Celvet compiles 5 times
  faster than `@bufbuild/cel` and evaluates in 1.3 to 2.4 times its
  time; cel-js (on the 269 CRD rules it runs) compiles 3.5 times
  faster than Celvet, and Celvet evaluates in three quarters of its
  time. Profiled, a quarter of Celvet's evaluation time is Temper's
  own `instanceof`, which runs a function of its own even for a
  class; with the engine's own for classes (tried by hand on Temper's
  output, not yet in Temper), it evaluates CRD rules 3 times faster,
  and the examples 1.4 times.
- **Rust: compiles 1.3 to 1.6 times faster than cel-rust, and
  evaluates in 8 to 10 times its time**, as on the seven workloads.
  Celvet evaluates a CRD rule in about 6 µs at the median. Profiled,
  about two thirds of that is type tests (`is`) and the casts after
  them, as Temper's Rust allocates for each; without that (tried by
  hand on Temper's output, not yet in Temper) Celvet evaluates 1.7 to
  2 times faster.

Against 2026-12-29's runs (Celvet at 962113e, before c36cec4), the
evaluation ratios to the same libraries are 0.72 to 0.91 of what they
were, by language and group: c36cec4 made a map index its string keys by themselves,
apart from its other keys, so selecting a field looks it up by its
name without making a key each time, and equality and map keys test
the common types first. Compile ratios are within noise of before.

Celvet's own times, and cel-go's, the median over the expressions of
each one's median over the rounds:

| Language | CRD rules, compile | CRD rules, eval | policies, compile | examples, compile | examples, eval |
|---|---|---|---|---|---|
| C# | 5.5 µs | 426 ns | 1.6 µs | 1.6 µs | 171 ns |
| Go, cel-go parsed only | 59 µs | 609 ns | 29 µs | 35 µs | 265 ns |
| Go, cel-go type-checked | 88 µs | 368 ns | 35 µs | 42 µs | 173 ns |
| Java | 3.5 µs | 234 ns | 1 µs | 1.4 µs | 86 ns |
| JavaScript | 76 µs | 8.2 µs | 23 µs | 26 µs | 2.7 µs |
| Python | 180 µs | 15 µs | 63 µs | 59 µs | 5.3 µs |
| Rust | 36 µs | 6.4 µs | 10 µs | 9.9 µs | 1.7 µs |

**Memory**, keeping 10 compiled programs of each of the 573 to 598
expressions every library in the language runs right (cel-js aside),
each evaluated once, above a worker that only loads the libraries:

| Language | Expressions | Celvet | Others |
|---|---:|---:|---|
| C# | 586 | 38 MiB | Celly 27 MiB, Cel.NET 64 MiB |
| Go | 597 | (none) | cel-go 64 MiB parsed, 80 MiB checked |
| Java | 598 | 112 MiB | cel-java 90 MiB parsed, 249 MiB checked |
| JavaScript | 573 | 53 MiB | `@bufbuild/cel` 93 MiB, `@marcbachmann/cel-js` 53 MiB |
| Python | 584 | 23 MiB | cel-python 400 MiB |
| Rust | 597 | 41 MiB | cel-rust 19 MiB |

About 4 to 7 KiB a program for Celvet but in Java (19 KiB), single
runs, and for the garbage-collected runtimes, peaks that depend on
when they collect. Celvet in Java peaked at 65 MiB on 2026-12-29 and
112 to 114 MiB here, in two runs, where the other languages' Celvet
stayed within 2 MiB of before and cel-java grew 10 to 20%: not
explained yet.

**Not compared.** Static cost estimation: Celvet has it, and so do
Celly (`CelEnv.EstimateCost`), Cel.NET, and cel-go
(`Env.EstimateCost`); comparing them needs typed declarations from
each CRD's schema in each library, not done here. cel-java, cel-rust,
cel-python, and the JavaScript libraries have none. C++ and Lua have
no other implementation, and their bench workers show only the
seven workloads' kinds of results, so they aren't run on the corpus
against cel-go either.

**Caveats.** Jobs are short, since there are about 1,400 per library:
one expression's time can be off by a lot (a JIT compiling, a
collection), so only means over many expressions are given; rounds
agreed within a few percent, but cel-go's ratios across languages
pair rounds run minutes apart, and spread up to 30%. The inputs are
made up from schemas, the same for every library, so they say how
fast a rule runs, not how often it passes. Most CRD rules are short
(`self == oldSelf` is the most common), which favors libraries with
little fixed cost per call.

## Host values (2026-12-30)

How long a program takes to hand Celvet its own data, against
evaluating rules on it: do people need CEL to read a Python `dict` or
a JavaScript object in place? On five Kubernetes objects shaped as
`kubectl get -o json` shows them (metadata with managedFields, and
status): a Service (0.5 kB of JSON), a Deployment with two containers
(4.7 kB, typical), a Pod with 30 containers (45 kB, a stress case), a
ConfigMap of 2,000 keys (0.9 MB, near its 1 MiB limit), and a custom
resource with 3,000 list items (0.27 MB), each with two to five
admission-style rules (`object.spec.replicas <= 5`, labels, every
container's image, limits, and security context). Measured
eagerly first (the run at d9a9a46, in git), then lazily, as
[bench/results/2026-12-30-host.md](../bench/results/2026-12-30-host.md)
has it (`scripts/bench_host.py`, three rounds, same machine as below):

| Deployment | Python | JavaScript |
|---|---|---|
| as JSON text, `parseJson`, `celFromJsonTree` | 4.2 ms | 359 µs |
| a walk of the program's own, with `celStringMap` | 447 µs | 99 µs |
| eager `celFromJson`, every value read | 206 µs | 37 µs |
| lazy `celFromJson`, every value read | 469 µs | 55 µs |
| the host's own parser, for scale | 35 µs | 24 µs |
| a rule, read eagerly and evaluated | 218 to 273 µs | 39 to 46 µs |
| a rule, read lazily and evaluated | 23 to 112 µs | 4 to 19 µs |
| a rule, evaluated alone | 12 to 67 µs | 2 to 9 µs |

- Reading through `std/json` took 93 to 100% of the time for the
  typical Deployment. Most of it is `std/json`'s parser, 75 to 200
  times `json.loads`'s time in Python and 7 to 8 times `JSON.parse`'s
  in JavaScript.
- Eager connected reading, of the host's own values, was 21 times
  faster in Python and 11 in JavaScript, but still took about half
  the time for every rule on the Deployment, and 76 to 95% for one
  rule: rules read a few fields, and it built them all.
- Lazy reading, a map's or list's entries when a rule first looks in,
  makes every rule on every object as fast or faster per request
  (a fresh value, read and evaluated): 2.3 to 10 times on the
  Deployment's rules, 50 to 970 times for a cheap rule on a big
  object, and even (1.01 to 1.14) for rules that walk everything,
  where evaluating costs most. Reading everything costs 1.3 to 2.3
  times eager reading's time, for the lazy maps and lists, but no
  rule here pays it more than evaluating does.
- `size()` of a big map or list read its entries, one level (1.5 ms
  in Python for the ConfigMap's 2,000 keys); it now takes the host's
  own count ([below](#c-lua-and-size-2026-12-31)).
- Evaluating is as fast as before. `scripts/bench.py`'s seven
  workloads' eval times, lazy over eager, geometric means of the
  medians (each workload noisy by ±10 to 30%): Python 0.96, Rust
  0.99, Java 0.99 (back-to-back runs; an earlier pair, on a busier
  machine, gave 1.26), and JavaScript 1.00 to 1.03 (both builds in one
  process, interleaved, three runs; `bench.py`'s separate runs gave
  1.09 to 1.16, with arithmetic, which reads no maps or lists, moving
  as much as any workload).

### C#, Lua, and `size()` (2026-12-31)

`celFromJson` reads C#'s `JsonElement`s and Lua's tables too, and
`size()` of a map or list it hasn't read takes the host's own count.
From [bench/results/2026-12-31-host.md](../bench/results/2026-12-31-host.md)
(three rounds, medians; same machine). Per request, as a service
would run a rule on an object it has parsed: `celFromJson` on the
host's value, read as reached, and evaluated, against `parseJson`
of the text, `celFromJsonTree`, and evaluating:

| Rules on | C# | JavaScript | Lua | Python |
|---|---|---|---|---|
| a Deployment, host values | 3 to 12 µs | 3 to 17 µs | 69 to 353 µs | 22 to 109 µs |
| a Deployment, trees | 262 µs | 319 to 326 µs | 6.6 to 6.7 ms | 4.0 ms |
| the ConfigMap's `size()`, host values | 125 µs | 126 µs | 206 µs | 48 µs |
| the ConfigMap's `size()`, trees | 9.2 ms | 7.3 ms | 381 ms | 425 ms |
| the custom resource's 3,000 `ports`, host values | 8.9 ms | 13 ms | 208 ms | 90 ms |
| the same, trees | 44 ms | 31 ms | 492 ms | 344 ms |

- Host values are 19 to 180 times faster per request than trees for
  a Deployment's rules, in every language with them; for rules that
  walk everything, 2.4 to 5 times.
- Lua has no JSON parser of its own, so its tables came from
  `parseJson`'s tree, untimed; lua-cjson, a C library, would parse
  far faster than `parseJson`, whose time is the trees' rows. Since,
  `bench/lua/host.lua` reads lua-cjson's tables (2.1.0.10, arrays
  marked with `array_mt`) and times its `decode` as Lua's parser; not
  rerun here yet.
- `size()` of the ConfigMap's 2,000 keys, read lazily, before and
  after, back to back, three rounds: Python 1.3 to 2.4 ms against 44
  to 54 µs (30 times faster), and JavaScript 301 to 394 µs against
  125 to 167 µs (2.4 times), where `Object.keys` itself takes 119 µs
  on so big an object; `size()` of the custom resource's list of
  3,000, 1.5 to 2.5 ms against 20 to 22 µs in Python and 89 to 116 µs
  against 3.4 to 4.8 µs in JavaScript. A Python dict's keys are
  checked to be strings, as reading would, at C's speed, and C#
  counts a `JsonElement`'s names once each, as it may repeat them.
- Reading lazily costs most in Lua, which sorts each object's names,
  and in C#, whose `JsonElement` reads allocate: the custom
  resource's `ports` rule spends 81% of its time reading in C#, 38%
  in Lua.

## Results (2026-12-22)

On an Intel i7-1165G7 (4 cores, 8 threads) with 7.6 GiB, in a dev
container on WSL2, shared with other agents' work (timing runs held the
machine's heavy-job lock, but light work went on beside them); three
rounds of every language, all in one sitting. Celvet with constant
list and map literals prebuilt at compile (the change after 2750fd4),
built by Temper at Celvet's CI pin (d2ec0e03f).

Seven workloads, typical of where CEL is used: the tour's access policy,
a role check, a Kubernetes-style validation rule, integer arithmetic,
macros over a list of 50 maps, string functions with an RE2 pattern,
and a name in a 200-string list literal. Two tasks: **compile**, from
the source to a program ready to run, which CEL users do once per rule;
and **eval**, running that program on its variables, which they do per
request.

How many times longer Celvet takes than each other library: per
workload, the median round's ratio of medians; the range over the
workloads, and in brackets the lowest and highest round of any. Below
1, Celvet is faster.

| Language | Against | Workloads | compile | eval |
|---|---|---|---|---|
| C# | Celly 1.2.1 | 7 | 0.82 to 2.5 (0.76 to 4.5) | 1.2 to 6.2 (1.2 to 6.3) |
| C# | Cel.NET 2.3.1 | 7 | 0.13 to 0.3 (0.12 to 0.31) | 0.0026 to 3.3 (0.0024 to 3.6) |
| Java | cel-java 0.16.0, parsed only | 7 | 0.059 to 0.26 (0.054 to 0.28) | 0.49 to 2.7 (0.4 to 3.3) |
| Java | cel-java 0.16.0, type-checked | 7 | 0.025 to 0.12 (0.018 to 0.13) | 0.5 to 4.8 (0.4 to 6) |
| JavaScript | cel-js 0.8.2 | 3 | 0.52 to 0.93 (0.5 to 0.98) | 0.26 to 2 (0.25 to 2.1) |
| Python | cel-python 0.5.0 | 7 | 0.33 to 0.6 (0.32 to 0.63) | 0.033 to 0.1 (0.025 to 0.11) |
| Rust | cel-rust 0.16.1 | 7 | 0.53 to 1.2 (0.52 to 1.3) | 0.63 to 25 (0.62 to 26) |

What that means:

- **Compiling is fast almost everywhere.** Celvet compiles 4 to 17
  times faster than cel-java parsing alone, and 8 to 40 times faster
  than cel-java parsing and checking; 3 to 8 times faster than Cel.NET;
  1.7 to 3 times faster than cel-python; 1.1 to 1.9 times faster than
  cel-js; and from 1.9 times faster to 1.2 times slower than cel-rust.
  Against Celly, Celvet compiles a little faster on four workloads
  (0.82 to 0.89), and takes 1.9 to 2.5 times as long on the policy,
  the string rule, and the allowlist. In Java the tour's policy
  compiles in 12 µs, against 193 µs (parsed) and 367 µs (checked).
- **Python: an order of magnitude faster to evaluate.** Celvet
  evaluates 10 to 30 times faster than cel-python on every workload
  (the policy in 70 µs against 1.06 ms), in pure Python like it.
- **Java: level with cel-java, Google's own, at evaluating.** From half
  cel-java's time (the string rule) through about the same (policy,
  role check, Kubernetes rule) to 1.2 times (arithmetic, macros), or
  up to 2.1 times against cel-java's checked programs; the allowlist
  takes 2.7 times as long (2.5 µs against 0.9 µs), 4.8 times checked.
- **JavaScript: cel-js runs only 3 of the 7 workloads** (below). On
  those, Celvet evaluates the allowlist in a quarter of cel-js's time
  and the role check a little faster, and takes twice as long on the
  macros over 50 maps. Two more JavaScript libraries, compared later,
  are [below](#javascript-four-libraries).
- **C#: Celly, a native C# implementation tuned for speed, evaluates
  1.2 to 6 times faster** (the policy in 0.9 µs against 2.5 µs), with
  the most on the macros over 50 maps. Against Cel.NET, a port of
  Project Nessie's cel-java (itself after cel-go), Celvet evaluates the two workloads with RE2
  patterns 80 and 380 times faster (Cel.NET seems to build its regular
  expression on every evaluation), and takes 1.2 to 3.3 times as long
  on the others.
- **Rust: cel-rust evaluates faster on six of seven**, from 1.6 times
  (the policy) to 25 times (integer arithmetic, 0.45 µs against
  11 µs), and Celvet is faster on the string rule (0.63). Celvet's Rust
  translation holds every value in a reference-counted pointer and
  every call goes through them; cel-rust is hand-written Rust over a
  value enum.

The 200-name allowlist was Celvet's outlier: its evaluator built that
list on every evaluation, then searched it. Celvet now builds list and
map literals of constants once, when it compiles (`[1, 2]`, `{'a':
[true]}`, nested ones too, but not a map with a repeated key, which
stays an error each time). Run back to back in Java, three rounds
each, the allowlist evaluates in 2.2 to 2.5 µs against 5.0 to 8.2 µs
before (3.4 times faster at the median; 3.0 to 3.5 times cel-java's
time, from 6.5 to 8.7), and the other workloads within noise. Against
the earlier run of the day, the allowlist evaluates 1.5 to 1.7 times
faster in C++, JavaScript, Lua, Python, and Rust. What's left is the
search itself: cel-java and cel-rust take 0.9 µs and 19 µs.

**The planner (2026-12-23).** Names, calls, and literal patterns are
now resolved once, as a program compiles
([plan.temper.md](../src/plan.temper.md)). Celvet alone, the commit
before (da693e6) against the planner, back to back on the same day's
workloads (Java two rounds, JavaScript and Python three; medians, with
the range of round ratios):

| Language | eval, after / before | compile, after / before |
|---|---|---|
| Java | 0.02 to 0.10 on six workloads, 0.46 to 0.78 the allowlist | 0.15 to 1.5, noisy |
| JavaScript | 0.14 to 0.36 on six (0.02 to 0.52), 0.74 the allowlist | 0.8 to 1.6 (0.1 to 3.2) |
| Python | 0.57 to 0.85 on six (0.26 to 1.16), 0.95 the allowlist | 0.9 to 1.25 |

Most of Java's and JavaScript's gain undoes a slowdown that came with
host functions (da693e6's evaluator looked each call's name up in the
host's map with `get`, and a missing key is an exception in both):
Java now evaluates the policy in 2.0 to 2.9 µs, as on 2026-12-22. The
rest is the planner's: no container walk, dotted-name building, or
name dispatch per evaluation. Compiling does a little more, the plan
itself.

**Building in place (2026-12-24).** The list and map macros (`map`,
`filter`, `transformList`, `transformMap`, …) built their results by
copying the accumulator at every step, so n items took time in n²;
they now build in place, with the same results and costs
([plan.temper.md](../src/plan.temper.md#the-planner)). Celvet alone,
before (0373b9b) and after, back to back
([bench/results/2026-12-24-in-place.md](../bench/results/2026-12-24-in-place.md);
medians, with the range over passes or rounds, on a noisy machine),
the macros over 50 maps evaluate in:

| Language | before | after | after / before |
|---|---|---|---|
| C# | 235 µs | 93 µs | 0.35 (0.33 to 0.42) |
| Python | 4.5 ms | 1.8 ms | 0.40 |
| JavaScript | 740 µs | 312 µs | 0.42 |
| Java | 74 µs | 44 µs | 0.59 (0.47 to 1.12) |
| Lua | 8.0 ms | 5.4 ms | 0.68 (0.40 to 1.06) |
| C++ | 727 µs | 706 µs | 0.89 (0.88 to 1.08) |
| Rust | 1.37 ms | 1.36 ms | 0.92 (0.72 to 1.03) |

The other workloads, which the change doesn't touch, stayed within
noise, or moved by more than it can explain (0.5 to 0.8 in
JavaScript and Python, in both directions between runs elsewhere);
compiling is the same.

Two more changes were tried with it and dropped, as they didn't win
everywhere: evaluating each kind of plan node by a method of its own,
in place of testing which kind it is (1.0 to 1.4 times as long in
Rust, slower than building in place alone in JavaScript, about the
same in Python), and deciding a dotted name's type at compile, with
common cases tested first (no gain in Rust, Python, or JavaScript).
In JavaScript and Python much of the evaluator's time is Temper's
translation rather than Celvet: every `is` test of a Temper class
goes through a custom `instanceof` (JavaScript) or an `ABCMeta` check
(Python); Temper's to-dos have repros.

Celvet's own times in all seven languages, median over all samples
(C++ and Lua have no other CEL implementation here; see below):

| Language | policy, compile | policy, eval | k8s rule, eval | 50 items, eval |
|---|---|---|---|---|
| C++ | 57 µs | 15 µs | 121 µs | 680 µs |
| C# | 21 µs | 2.5 µs | 20 µs | 236 µs |
| Java | 12 µs | 2.3 µs | 14 µs | 101 µs |
| JavaScript | 39 µs | 10 µs | 87 µs | 670 µs |
| Lua | 1.2 ms | 230 µs | 1.1 ms | 6.0 ms |
| Python | 504 µs | 70 µs | 666 µs | 3.6 ms |
| Rust | 113 µs | 28 µs | 251 µs | 1.4 ms |

A policy check in tens of microseconds or less, in every compiled and
JIT-compiled language, is far below the cost of the request it guards.
C++ and Rust trail C# and Java, likely because their translations hold
every value in a reference-counted pointer, which costs more per value
than allocating with a tracing garbage collector. C# now runs on
.NET 10 (Celly needs .NET 8 or later), where Celvet evaluates 1.6 to
1.7 times faster than it did on .NET 6 earlier in the day, on workloads
the folding doesn't touch.

## JavaScript: four libraries

On 2026-12-24, two more JavaScript libraries joined cel-js:
`@bufbuild/cel` 0.6.2 (Buf's cel-es) and `@marcbachmann/cel-js` 8.0.1
(a newer implementation that replaces cel-js). Both run all seven
workloads with the same results. The numbers are from
[bench/results/2026-12-24.md](../bench/results/2026-12-24.md), three
rounds on the same machine (Node.js 24) with the heavy-job lock held,
and Celvet built by Temper at 94e172d3e (the summary's header shows
the `temper` on `PATH`, not the one that built Celvet). An earlier run
that evening, under more load, gave ratios within those ranges.

How many times longer Celvet takes than each library (the same
measure as above):

| Against | Workloads | compile | eval |
|---|---|---|---|
| cel-js 0.8.2 | 3 | 0.56 to 1.3 (0.5 to 1.6) | 0.23 to 1.8 (0.2 to 1.8) |
| `@bufbuild/cel` 0.6.2 | 7 | 0.028 to 0.16 (0.026 to 0.17) | 0.1 to 2.8 (0.069 to 3) |
| `@marcbachmann/cel-js` 8.0.1 | 7 | 4.9 to 13 (4.3 to 16) | 4.2 to 18 (4.2 to 18) |

- **`@marcbachmann/cel-js` is the fastest: 4 to 18 times faster
  to evaluate and 5 to 13 times faster to compile.** It evaluates the
  policy in 1.4 µs against Celvet's 13 µs, and the macros over 50 maps
  in 47 µs against 833 µs. It is written for JavaScript, parsing
  straight into closures over plain values, where Celvet's JavaScript
  is translated from Temper, with its own value classes.
- **`@bufbuild/cel` compiles 6 to 36 times slower than Celvet** (the
  policy in 522 µs against 89 µs; the 200-name allowlist in 7.2 ms
  against 0.2 ms). Evaluating, Celvet is 5 to 10 times faster on the
  policy and string rule, which use `matches` (Buf compiles the RE2
  pattern on every call, with its own RE2 engine), and Buf is 1.2 to
  2.8 times faster on the other five.
- Compile and eval add up for a rule run once: the policy takes
  102 µs in Celvet, 8 µs in `@marcbachmann/cel-js`, and 595 µs in
  `@bufbuild/cel`.

**Size**, each library's whole public API bundled with its
dependencies by esbuild 0.28, minified, then gzipped (level 9; how is
in [bench/README.md](../bench/README.md#javascript-size-and-conformance)):

| Library | Minified | Gzipped | What's in it |
|---|---|---|---|
| Celvet | 259 KB | 74 KB | parser, type checker, planner, cost model, optionals, timestamps, cel-go's ten extensions and Kubernetes' six libraries, Kubernetes' schemas, RE2 patterns checked and translated to JavaScript's regular expressions (the regex parser, 14 KB), JSON; Temper's runtime and std (26 KB) |
| cel-js 0.8.2 | 156 KB | 46 KB | parser and evaluator, no checker; Chevrotain (103 KB) and lodash-es (30 KB) |
| `@bufbuild/cel` 0.6.2 | 284 KB | 70 KB | parser, planner, protobuf messages (`@bufbuild/protobuf`, 106 KB), its own RE2 engine (`@bufbuild/re2`, 50 KB); no checker exported; strings extension separate (`@bufbuild/cel/ext`, +7 KB, +2 KB gzipped) |
| `@marcbachmann/cel-js` 8.0.1 | 85 KB | 25 KB | parser, type checker, evaluator, optionals, some of the strings extension; no dependencies; `matches` uses JavaScript's regular expressions as they are, not RE2 |

Celvet's row is from 2026-12-28. An app that parses, checks, and
evaluates with no extensions carries nearly all of it for now (254 KB,
73 KB gzipped), since Temper's JavaScript makes every class as the
module loads; marked pure, as Temper plans to, the same app
would carry 149 KB, 42 KB gzipped (measured by hand-marking the
generated code; see [plan.md](plan.md#open-questions)).

**Conformance**, from `bench/js/conformance.js`: each library over
the cases of CEL's core suites (no extensions or protobuf messages)
that Celvet runs, unchecked, parsing and evaluating as the benchmark
does. A case passes with the expected value, or any error where the
suite expects one. Celvet runs through the same runner, as its check.

| Suite | Cases | Celvet | `@bufbuild/cel` | `@marcbachmann/cel-js` |
|---|---:|---:|---:|---:|
| basic | 42 | 42 | 42 | 41 |
| comparisons | 452 | 452 | 448 | 413 |
| conversions | 109 | 109 | 109 | 96 |
| fields | 60 | 60 | 53 | 43 |
| fp_math | 30 | 30 | 30 | 30 |
| integer_math | 64 | 64 | 64 | 62 |
| lists | 39 | 39 | 39 | 34 |
| logic | 30 | 30 | 30 | 25 |
| macros | 44 | 44 | 44 | 42 |
| namespace | 14 | 14 | 4 | 2 |
| parse | 193 | 193 | 193 | 167 |
| plumbing | 5 | 5 | 5 | 5 |
| string | 51 | 51 | 51 | 51 |
| timestamps | 89 | 89 | 77 | 58 |
| type_deduction | 26 | 26 | 26 | 24 |
| **all** | 1248 | 1248 | 1215 | 1093 |

Extension suites aren't compared: each library has its own set, and
turning them on differs. What fails is in
[Semantic differences](#semantic-differences).

**Peak memory** keeping 100 compiled programs of each workload, above a
worker that only loads the libraries: Celvet 3 MiB in Python, 10 to 26
MiB in C++, Rust, C#, JavaScript, Lua, and Java; against 11 MiB for
cel-rust, 20 MiB for Celly, 51 MiB for Cel.NET, 88 to 105 MiB for
cel-java, 114 MiB for cel-js, and 213 MiB for cel-python. For the JVM,
.NET, and Node.js, a peak says as much about when their collectors run
as about what the programs keep, so read these as rough sizes.

## Semantic differences

Every library was checked to give each workload's expected result
before any timing (`scripts/bench.py` stops otherwise). cel-java,
cel-python, cel-rust, Celly, and Cel.NET give the same results as
Celvet on all seven; cel-js runs only three (below).

Beyond the workloads, a few probes of CEL's edges (outside the timing,
and not a run of the whole suite against each library) found where
some libraries differ from CEL's language definition (cel-spec at
18643d3) and its conformance suite (cel-conformance at 0f664b3, the
copies in `vendor/`). Celvet runs 1,154 of that suite's 2,923 cases,
all passing in all seven languages, and skips the rest (protobuf
messages, timestamps and durations, extensions, and the type checker's
own cases), each with its reason.

- **Cel.NET 2.3.1**
  - accepts a map literal with a repeated key (`{'a': 1, 'a': 2}`, and
    `{1: 'a', 1u: 'b'}` as two keys), which the suite says is an error
    (`fields`: `map_value_repeat_key` and
    `map_value_repeat_key_heterogeneous`);
  - doesn't find an `int` key by an equal `double`: `{1: 'x'}[1.0]` is
    an error, where the language definition compares numbers across
    types, map keys included;
  - orders strings by UTF-16 code units, where the language definition
    orders them by code points: `'\uffff' < '\U0001F600'` is false;
  - gives an error ordering NaN against a number, where the suite says
    false (`comparisons`: `not_lt_double_nan` and others).
- **Celly 1.2.1** gives that NaN error too; it tests against an older
  copy of the suite. The rest of the probes matched.
- **cel-js 0.8.2**, a third-party JavaScript implementation, implements
  part of CEL:
  - no `startsWith`, `endsWith`, or `matches` (`Unknown method`), so it
    skips the policy, the Kubernetes rule, and the string rule;
  - CEL's ints are JavaScript doubles, so `7 / 2` is `3.5`, and the
    arithmetic workload gives `60170.13483146067`, not `60171`; ints
    past 2^53 lose precision, and overflow isn't an error;
  - no conversion functions (`int()`, `string()`, `type()`), and macros
    only on names, not on literals (`[1, 2].map(...)` is a syntax
    error).

  So cel-js's times cover only the three workloads it runs the same
  way.
- **`@bufbuild/cel` 0.6.2** fails 33 of the 1,248 core cases above:
  - `timestamp(n)` from an int reads `n` as milliseconds, not seconds
    (`timestamp(10)` isn't `timestamp('1970-01-01T00:00:10Z')`), so
    out-of-range ints aren't errors;
  - durations stop at protobuf's ±10,000 years, short of CEL's
    range, so the suite's largest durations are errors;
  - a list or map holding NaN equals itself when compared as one
    variable (`x == x`, with `x` bound to `[NaN]`);
  - a variable named like a container's member (`com.example.y`)
    shadows a comprehension's own `y`, and `.y` finds the container's;
  - no quoted field names (`` m.`content-type` ``), and `{0: 1, 0u:
    2}` isn't the error for a repeated key.
- **`@marcbachmann/cel-js` 8.0.1** fails 155, run with mixed list and
  map literals allowed and variables undeclared:
  - numbers don't compare across types (`1.0 == 1` has no overload,
    `[1.0, 2.0, 3] == [1u, 2, 3u]` is false), nor do bytes order;
  - non-ASCII text in a bytes literal is one byte per character
    (`b'ÿ'` is `ff`, not UTF-8's `c3bf`), and `br'...'` (raw bytes)
    doesn't parse;
  - `false && 32` and `'horses' || true` are errors, not `false` and
    `true`;
  - no containers, variables with dotted names (`a.b`), or quoted
    field names; `int(1e99)` isn't an error; `int(uint)` has no
    overload;
  - timestamps in milliseconds, with no `string()` of a timestamp or
    duration, and durations not range-checked;
  - receiver calls named like reserved words (`a.function()`) fail.
- **cel-rust 0.16.1** matched on every probe, and accepts RE2's Unicode
  classes in `matches` (`\pL`, `\p{L}`), which Celvet doesn't yet (`not
  supported yet`); Celly and Cel.NET reject `\pL` too, from .NET's
  regular expressions.

How each prepares a program differs too: Celvet has no type checker
yet, so its compile is parsing and planning; cel-java is shown both
parsing only, as Celvet does, and type-checking with every variable
declared `dyn`, both on its planner runtime (the older standard runtime
is deprecated). Checked programs evaluate a little faster in cel-java,
from resolving overloads at compile time; Celvet's numbers will shift
once it has a checker. cel-rust has no type checker, so it parses
only; Celly and Cel.NET have checkers but are timed parsing and
planning without them, as Celvet does, from one shared environment. Variables are built once, outside the timing,
in each library's own values; converting host data per request isn't
measured.

## Not compared

- **Go (cel-go)** on the seven workloads: Celvet has no Go backend, so
  cel-go is only a reference point across languages, on [real
  CEL](#real-cel-2026-12-30).
- **C++ (cel-cpp):** builds only with Bazel, which isn't installed;
  it would also need its dependencies (Abseil, protobuf, RE2, ANTLR)
  fetched by Bazel.
- **Lua:** no CEL implementation known.
- cel-rust is the `cel` crate; it was `cel-interpreter` until 0.10.0,
  which is no longer released.
