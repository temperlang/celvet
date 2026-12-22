# Benchmarks

Celvet against the other CEL implementations in each language, on the
same expressions and variables, after checking that every library gives
the same results. How to run them, and exactly what each task times, is
in [bench/README.md](../bench/README.md). Every number below is from
[bench/results/2026-12-22.md](../bench/results/2026-12-22.md), which
has the full tables per language (each workload and task, times with
their ranges, and peak memory), and its `.json` has every sample.

## Results (2026-12-22)

On an Intel i7-1165G7 (4 cores, 8 threads) with 7.6 GiB, in a dev
container on WSL2, shared with other agents' work (timing runs held the
machine's heavy-job lock, but light work went on beside them); three
rounds of every language. Celvet at commit fdeecfa, built by Temper at
Celvet's CI pin (d2ec0e03f).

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
| Java | cel-java 0.16.0, parsed only | 7 | 0.063 to 0.25 (0.022 to 0.56) | 0.5 to 7.8 (0.39 to 9.7) |
| Java | cel-java 0.16.0, type-checked | 7 | 0.027 to 0.1 (0.015 to 0.49) | 0.52 to 13 (0.3 to 17) |
| JavaScript | cel-js 0.8.2 | 3 | 0.62 to 0.92 (0.58 to 1) | 0.41 to 1.9 (0.4 to 2.4) |
| Python | cel-python 0.5.0 | 7 | 0.3 to 0.63 (0.27 to 0.66) | 0.033 to 0.092 (0.029 to 0.1) |

A second run of these three languages, straight after on a busier
machine (absolute times up to twice as long), gave ratios in the same
ranges: compile 0.051 to 0.14 and 0.019 to 0.11 against cel-java, 0.54
to 0.91 against cel-js, 0.33 to 0.75 against cel-python; eval 0.46 to 8,
0.59 to 13, 0.37 to 2.1, and 0.031 to 0.11.

What that means:

- **Compiling is fast everywhere.** Celvet compiles 4 to 16 times
  faster than cel-java parsing alone, and 10 to 37 times faster than
  cel-java parsing and checking; 1.6 to 3.3 times faster than
  cel-python; and a little faster than cel-js. In Java the tour's
  policy compiles in 16 µs, against 248 µs (parsed) and 394 µs
  (checked).
- **Python: an order of magnitude faster to evaluate.** Celvet
  evaluates 11 to 30 times faster than cel-python on every workload
  (the policy in 79 µs against 1.04 ms), in pure Python like it.
- **Java: close to cel-java, Google's own, at evaluating.** From half
  cel-java's time (the string rule, the policy) to 1.2 to 1.7 times as
  long (role check, arithmetic, macros), and up to 2.6 times (the role
  check) against cel-java's checked programs, with one outlier: the
  200-name list literal, where cel-java takes 1.2 µs and Celvet 8.6 µs.
  Celvet's evaluator builds that list on every evaluation and then
  searches it; building constant literals once, at compile, is an
  obvious next step.
- **JavaScript: cel-js runs only 3 of the 7 workloads** (below). On
  those, Celvet evaluates the list check in 0.4 times cel-js's time and
  the role check in about the same, and takes about twice as long on
  the macros over 50 maps.

The other languages have no CEL implementation to compare with here
(see below), so these are Celvet's own times, median over all samples:

| Language | policy, compile | policy, eval | k8s rule, eval | 50 items, eval |
|---|---|---|---|---|
| C++ | 61 µs | 15 µs | 122 µs | 716 µs |
| C# | 28 µs | 4.2 µs | 35 µs | 366 µs |
| Java | 16 µs | 2.3 µs | 15 µs | 95 µs |
| JavaScript | 38 µs | 10 µs | 83 µs | 655 µs |
| Lua | 1.3 ms | 233 µs | 1.2 ms | 6.2 ms |
| Python | 506 µs | 79 µs | 779 µs | 3.7 ms |
| Rust | 105 µs | 28 µs | 243 µs | 1.4 ms |

A policy check in tens of microseconds or less, in every compiled and
JIT-compiled language, is far below the cost of the request it guards.
C++ and Rust trail C# and Java, likely because their translations hold
every value in a reference-counted pointer, which costs more per value
than allocating with a tracing garbage collector.

**Peak memory** keeping 100 compiled programs of each workload, above a
worker that only loads the libraries: Celvet 5 MiB in Python (7 KiB a
program), 11 to 33 MiB in C++, Rust, JavaScript, Lua, and Java, and 61
MiB in C#; against 97 to 109 MiB for cel-java, 111 MiB for cel-js, and
214 MiB for cel-python (312 KiB a program). For the JVM, .NET, and
Node.js, a peak says as much about when their collectors run as about
what the programs keep, so read these as rough sizes.

## Semantic differences

Every library was checked to give each workload's expected result
before any timing (`scripts/bench.py` stops otherwise). cel-java and
cel-python give the same results as Celvet on all seven. cel-js 0.8.2,
a third-party JavaScript implementation, implements a subset of CEL:

- no `startsWith`, `endsWith`, or `matches` (`Unknown method`), so it
  skips the policy, the Kubernetes rule, and the string rule;
- CEL's ints are JavaScript doubles, so `7 / 2` is `3.5`, and the
  arithmetic workload gives `60170.13483146067`, not `60171`; ints
  past 2^53 lose precision, and overflow isn't an error;
- no conversion functions (`int()`, `string()`, `type()`), and macros
  only on names, not on literals (`[1, 2].map(...)` is a syntax error).

So cel-js's times cover only the three workloads it runs the same way.

How each prepares a program differs too: Celvet has no type checker
yet, so its compile is parsing and planning; cel-java is shown both
parsing only, as Celvet does, and type-checking with every variable
declared `dyn`, both on its planner runtime (the older standard runtime
is deprecated). Checked programs evaluate a little faster in cel-java,
from resolving overloads at compile time; Celvet's numbers will shift
once it has a checker. Variables are built once, outside the timing,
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
- **C#, Lua, and Rust:** no approved CEL implementation. Candidates
  for later: cel-rust (`cel-interpreter` on crates.io), and for
  JavaScript, `@marcbachmann/cel-js`, a more complete implementation
  than cel-js.
