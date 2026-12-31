# Benchmarks

Celvet against the other CEL implementations in each language, on the
same expressions and variables, giving the same results. Results, and
what they mean, are in [docs/benchmarks.md](../docs/benchmarks.md).

| Language | Celvet against | Project |
|---|---|---|
| C++ | (none here: cel-cpp builds only with Bazel; Celvet alone) | `cpp/`, CMake |
| C# | Celly and Cel.NET, parsed only | `csharp/`, `packages.lock.json` |
| Go | (no Celvet in Go: cel-go, parsed only and type-checked, against Celvet in each language, on real CEL only) | `go/`, `go.mod` and `go.sum` |
| Java | cel-java, parsed only and type-checked | `java/`, Gradle, `gradle.lockfile` |
| JavaScript | cel-js, `@bufbuild/cel`, and `@marcbachmann/cel-js` | `js/`, `package-lock.json` |
| Lua | (none usual; Celvet alone) | `lua/` |
| Python | cel-python (`celpy`) | `py/`, the repo's top-level `pyproject.toml` and `uv.lock` |
| Rust | cel-rust (the `cel` crate) | `rust/`, `Cargo.lock` |

## Running

Build the libraries, then run all languages or some:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run scripts/bench.py [LANGUAGE ...]

The C# project targets .NET 10, since Celly needs .NET 8 or later; set
`DOTNET` to a .NET 10 SDK's `dotnet` if the one on `PATH` is older.
cel-go 0.30 needs Go 1.27 or later; set `GO` the same way.

It builds each project, writes the workloads to `build/workloads.tsv`,
checks that every library gives each workload's expected result (and
stops if one doesn't), runs three rounds (`--rounds`), measures peak
memory, and writes `results/<date>.json` and a summary table,
`results/<date>.md`. A run of some languages replaces just those in the
day's file. Other options:

- `--quick`: one short round, to check everything works.
- `--lock FILE`: hold an exclusive `flock` on `FILE` while building and
  timing, so other heavy jobs sharing that lock wait.
- `--memory-only`: measure peak memory again, keeping the day's timings.
- `--summary results/<date>.json`: print a summary again.

Three rounds take a few minutes per language, Java's the longest. Close what you
can; timing is noisy on a busy machine.

## What it measures

Seven workloads, defined in `scripts/bench.py`: the tour's access policy
(`has`, `in`, `startsWith`, an RE2 pattern), a role check (`exists`), a
Kubernetes-style validation rule over eight containers (nested `all`),
64-bit integer arithmetic, macros over a list of 50 maps (`filter`,
`map`, `all`, `exists_one`), string functions with an RE2 pattern, and a
name in a 200-string list literal (long source). Each has its variables
as one CEL map literal, which each worker evaluates once, outside the
timing, into its library's own values (cel-js gets plain JavaScript
data, converted from Celvet's, with ints as numbers; `@bufbuild/cel`
and `@marcbachmann/cel-js` the same with ints as bigints). Results are
bools, ints, and strings.

Two tasks, since CEL is usually compiled once and evaluated many times:

- **compile:** from the source to a program ready to evaluate. Celvet
  compiles without declarations, so unchecked: parsing and planning; cel-java
  also parses only (`cel-java`), or parses and type-checks with every
  variable declared `dyn` (`cel-java-checked`), both on its planner
  runtime; cel-python parses and builds its program; cel-js parses;
  `@bufbuild/cel` parses and plans, in a default environment (its
  0.6 doesn't export its checker); `@marcbachmann/cel-js` parses into
  a function, in an environment that allows mixed list and map
  literals and undeclared variables, as CEL does unchecked;
  cel-rust parses (it has no type checker); Celly and Cel.NET parse and
  plan without their type checkers; cel-go parses (`cel-go`), or parses
  and type-checks with every variable `dyn` (`cel-go-checked`), then
  plans its program (real CEL only).
- **eval:** evaluating that program with the variables, made once.

A library that can't run a workload the same way is skipped there,
with its reason in `scripts/bench.py`, and the summary shows what it
gives instead.

## How

Each `<language>/` worker reads the workloads file (one line each:
name, expression, and the variables literal, tab-separated, with `\`,
tabs, and newlines escaped as `\\`, `\t`, and `\n`; the corpus's
workloads add a fourth field, names to declare when type-checking) and
takes one of three commands:

- `check WORKLOADS`: every library's result on every workload, one
  `library<TAB>workload<TAB>result` line each, or `compile error:` or
  `error:` and the message. Results are shown the same way in every
  worker: `null`, `true`, `42`, `42u`, doubles always with a `.` or an
  exponent (`1.0`, `1e+21`, `NaN`), strings as JSON, bytes as
  `b"<hex>"`, `[a, b]`, `{k: v}`, and anything else (timestamps,
  durations, types) only by its type's name, in `<...>`.
- `time PLAN WORKLOADS`: the plan has a header line `warmup_ms
  sample_ms samples budget_ms`, then one `library<TAB>task<TAB>workload`
  line per job. It prints one line per job: `library`, `task`,
  `workload`, ops per sample, the result (`compiled` for compile), and
  each sample's seconds per op. For each job it warms up for
  `warmup_ms` (at least two ops; a second for the JIT compilers of the
  JVM, .NET, and Node.js), picks enough ops for a sample of about
  `sample_ms`, and times up to `samples` samples within `budget_ms`
  (at least three). It collects garbage before each sample where the
  runtime allows.
- `mem LIBRARY WORKLOADS COPIES`: compiles each workload `COPIES` times
  (100), keeping every program, and evaluates each once, then prints
  its peak resident memory (`VmHWM` in `/proc/self/status`; from
  `wait4`, Linux would give at least the runner's own, which a child
  keeps across `exec`), against `none`, which only loads the
  libraries.

Jobs for the same workload and task run back to back, library by
library, and every round runs every language again, so slow moments
spread over all libraries. The summary gives medians over all samples
of all rounds, with the fastest and slowest sample. Ratios are per
round, Celvet's median over the other library's: the summary gives the
median round's, with the lowest and highest.

## Real CEL

`scripts/bench_corpus.py` runs the same workers on the expressions of
Celvet's corpus ([tests/corpus](../tests/corpus/README.md)): the
Kubernetes and Gateway API CRD rules (and their message expressions),
Kubernetes' and Gateway API's admission policies, cel-go's examples,
codelab, and policies, and the examples in CEL's language definition.
C++ and Lua, with nothing to compare, are left out. Go, with no Celvet
of its own, is compared with Celvet in each of the other languages.

    uv run scripts/bench_corpus.py [LANGUAGE ...] [--rounds N] [--quick]

It takes the same options as `scripts/bench.py`, and `--check-only`
and `--add-rounds` (add this run's rounds to the day's file, keeping its
checks, to split a long run: `--rounds 1` for each language, then
`--rounds 1 --add-rounds --no-build --no-memory` for more, and `--part
K/N` to split a round into parts run one by one), and writes
`results/<date>-corpus.json` and `.md`. The JSON keeps each job's
median per round, not every sample, and each library's result only
where it isn't Celvet's and the source's anyway. How:

- **Inputs.** A CRD rule gets `self` made from its schema node, every
  property given (by Kubernetes' escaped names, like `__namespace__`),
  two items in each list and map, the first enum value, and strings by
  format or name (`2024-01-15T10:30:45Z`, `app0.example.com`), and
  `oldSelf` the same, as on an update that keeps the node. cel-go's
  examples get their bindings, and the language definition's examples
  need none. Admission policies and cel-go's policies have no inputs in
  their sources, so they're only compiled.
- **Standard CEL only.** The Python worker's `core WORKLOADS` says which
  expressions Celvet compiles type-checked in its default environment,
  with every variable `dyn`. The rest need an extension (Kubernetes',
  cel-go's strings, lists, and sets), a host function, or Kubernetes'
  typed objects; and expressions with optional values (`.?`, `[?`),
  which Celvet has without asking but cel-go and most others only as an
  extension, count with them. Those, and the source's own oddities that
  Celvet's corpus tests list, aren't compared.
- **Correctness.** Each library's result is compared with Celvet's in
  the same language (cel-go's with Celvet's in Python; any two errors
  alike; 1 and 1.0 differ), and with
  the source's result where it gives one (by CEL's `==`, as the corpus
  tests compare). Where a result is shown only by its type's name, each
  library evaluates `(expression) == (expected)` instead. Celvet's
  results are also compared across languages.
- **Timing.** Compile is timed wherever Celvet and the library both
  compile; eval wherever the library gives Celvet's result, and that
  isn't an error. Jobs are short (10 ms of warm-up, 30 ms for the JIT
  compilers, then up to five samples of about 3 ms), since there are
  about 1,400 per library; the summary gives each round's geometric
  mean, over the expressions both ran, of Celvet's median over the
  library's, and the same of Celvet in each language over cel-go's
  (round by round, as the languages ran in turn).
- **Memory.** `mem` keeps 10 compiled programs of each expression every
  library in the language runs right (but cel-js, which runs too few).

## Host values

`scripts/bench_host.py` times how C#, JavaScript, Lua, and Python
programs hand Celvet their own values (written out as JSON text for
`parseJson`, a walk with `celStringMap`, or `celFromJson`, which reads
as rules reach values) against evaluating admission-style rules on
them, on Kubernetes objects from small to near the API server's
limit, with workers `csharp/Host.cs`, `js/host.js`, `lua/host.lua`, and
`py/host.py` (C# and Lua time fewer ways; Lua's tables are
lua-cjson's, so it needs lua-cjson, installed as for the tests in the
[README](../README.md#development)):

    uv run scripts/bench_host.py [csharp] [js] [lua] [py] [--rounds N] [--lock FILE]

It writes `results/<date>-host.json` and `results/<date>-host.md`, with
reading's share of the time; `--summary FILE` prints one again.

## JavaScript: size and conformance

Two more measures for JavaScript, outside `scripts/bench.py`. Size:
each library's whole public API (`export * from "<package>"`, and for
Celvet `celvet`, from `temper.out/js` after `temper build -b js`)
bundled with its dependencies by esbuild, then gzipped at level 9:

    esbuild entry.js --bundle --minify --format=esm --platform=neutral \
      --main-fields=module,main --preserve-symlinks --outfile=out.js

with `NODE_PATH=bench/js/node_modules`, and the site's esbuild
(`site/node_modules/.bin/esbuild`, after `npm ci --prefix site`);
`--metafile=meta.json` says how much of each module is kept.
Conformance: `js/conformance.js`
runs `@bufbuild/cel`, `@marcbachmann/cel-js`, and, as a check of the
runner, Celvet over the core suites' cases that Celvet runs, unchecked:

    node --preserve-symlinks js/conformance.js [-v] [SUITE ...]

`-v` lists each failure. Results are in
[docs/benchmarks.md](../docs/benchmarks.md#javascript-four-libraries).
