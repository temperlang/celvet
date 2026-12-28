# Benchmarks

Celvet against the other CEL implementations in each language, on the
same expressions and variables, giving the same results. Results, and
what they mean, are in [docs/benchmarks.md](../docs/benchmarks.md).

| Language | Celvet against | Project |
|---|---|---|
| C++ | (none here: cel-cpp builds only with Bazel; Celvet alone) | `cpp/`, CMake |
| C# | Celly and Cel.NET, parsed only | `csharp/`, `packages.lock.json` |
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
  plan without their type checkers.
- **eval:** evaluating that program with the variables, made once.

A library that can't run a workload the same way is skipped there,
with its reason in `scripts/bench.py`, and the summary shows what it
gives instead.

## How

Each `<language>/` worker reads the workloads file (one line each:
name, expression, and the variables literal, tab-separated) and takes
one of three commands:

- `check WORKLOADS`: every library's result on every workload, as CEL
  text, one `library<TAB>workload<TAB>result` line each (or `error:`
  and the message).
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
