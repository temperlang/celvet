# Benchmarks

Celvet against the other CEL implementations in each language, on the
same expressions and variables, after checking that every library gives
the same results. How to run them, and exactly what each task times, is
in [bench/README.md](../bench/README.md). Every number below, but
for [four JavaScript libraries](#javascript-four-libraries) on
2026-12-24, is from
[bench/results/2026-12-22.md](../bench/results/2026-12-22.md), which
has the full tables per language (each workload and task, times with
their ranges, and peak memory), and its `.json` has every sample;
the before-and-after of prebuilt literals, below, compares runs of its
own and the day's earlier results (in git history).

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

- **Go (cel-go):** blocked. The container's firewall doesn't allow the
  Go module proxy (`proxy.golang.org`), and cel-go's sources on GitHub
  aren't on the allowed list. Celvet has no Go backend, so cel-go would
  be a reference point across languages, not a comparison in one.
- **C++ (cel-cpp):** builds only with Bazel, which isn't installed;
  it would also need its dependencies (Abseil, protobuf, RE2, ANTLR)
  fetched by Bazel.
- **Lua:** no CEL implementation known.
- cel-rust is the `cel` crate; it was `cel-interpreter` until 0.10.0,
  which is no longer released.
