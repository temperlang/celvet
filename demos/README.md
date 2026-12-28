# Demos

## Tour

`tour/` has the same small program in each supported language. It
compiles CEL expressions with `CelProgram.compile` and evaluates them
against variables of every kind (strings, ints, doubles, bools, null,
lists, and maps), printing each result as CEL text, its `toString()`,
or the error:

- a syntax error from `compile`, with its offset in code points;
- an evaluation error from `evaluate` (overflow, a missing key,
  division by zero, a bad RE2 pattern), while `||` and `&&` absorb
  errors inside the expression;
- `has()`, the macros (`all`, `exists`, `exists_one`, `map`, and
  `filter`), string functions, conversions, and `matches` with RE2
  patterns;
- optional values: `langs.?de.orValue('-')`, optional list
  elements, and `optMap`;
- the extensions, which an environment brings in (here
  `allExtensions()`): `format`, `join`, `upperAscii`,
  `math.greatest`, a bit shift, `sortBy`, `base64.encode`, a CIDR
  range and an IPv6 address, and `regex.extract`;
- timestamps and durations, with arithmetic, a fixed-offset time
  zone, and their text;
- JSON in and out: plain JSON text, read with Temper's `std/json`,
  as a variable, and a result back as JSON text;
- names resolved in a container, given in a `CelEnv`;
- a host function, `acme.greet`, declared and checked, with its
  result type and cost estimate, and its implementation bound by
  overload id when the program runs;
- an access policy, compiled once and checked against several
  requests, failing closed when the rule can't decide.

Each makes its variables with Celvet's value classes, `celStringList`
from its own list of strings, and `celStringMap` from its own map
(JavaScript's ints are bigints), and turns typed requests into CEL maps
the same way. `run.py` runs each
one and compares what it prints with `tour/expected.txt`, so the tours
double as a cross-language test. The site (`site/`) shows each tour's
`policy` and `run` parts, between `snippet:` comments, in every
language, and checks its playground against `expected.txt`, with the
Python tour's variables.

First build the libraries from the repo's top, with
[Temper](https://temperlang.dev/):

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust

Each tour uses the generated libraries in `temper.out/` by relative
path: Celvet and the regex parser it depends on, beside Temper's
runtime and std.
Build and run one from its directory:

| Language | In `tour/…` | Commands |
|---|---|---|
| C++ | `cpp` | `cmake -B build && cmake --build build --target tour && ./build/tour` |
| C# | `csharp` | `dotnet run` |
| Java | `java` | `./gradlew installDist && build/install/tour/bin/tour` |
| JavaScript | `js` | `npm ci && node --preserve-symlinks tour.js` |
| Lua | `lua` | `lua -l paths tour.lua` |
| Python | `py` | `uv run tour.py` |
| Rust | `rust` | `cargo run` |

Or run them all and compare each with `expected.txt`:

    uv run demos/run.py [LANGUAGE ...]

CI does the same for each backend, after its tests.

C++ builds Celvet, and the std it uses, with the CMake project Temper
generates; std's net needs libcurl's headers. Java's Gradle build
compiles the generated sources along with the tour, so the generated
Maven projects needn't be installed first; the tour needs Java 17 or
later, for its records. JavaScript's
`--preserve-symlinks` lets the generated packages, which `npm ci` links
into the tour's `node_modules`, find each other there. Lua's tour runs
on Lua 5.1 and later and on LuaJIT; before Lua 5.3, which has integers,
it takes a whole number as an int (`LUA=luajit` has `run.py` use
another interpreter). Python's and JavaScript's
tours name Temper's runtime, std, and the regex parser as dependencies
too, so they come from `temper.out/`, not from releases elsewhere.
