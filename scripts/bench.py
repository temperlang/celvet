# /// script
# requires-python = ">=3.11"
# ///
"""Benchmarks Celvet against each language's other CEL implementations.

Usage, from anywhere in the repo, after building the libraries:

    temper build -b cpp -b csharp -b java -b js -b lua -b py -b rust
    uv run scripts/bench.py [LANGUAGE ...] [--rounds N] [--quick]
    uv run scripts/bench.py --summary bench/results/DATE.json

Builds each `bench/<language>/` project, writes the workloads, checks
that every library gives each workload's expected result, then times
compiling and evaluating every workload with every library, once per
round, and writes `bench/results/<date>.json` and a summary,
`bench/results/<date>.md`. A run of some languages replaces just those
in the day's file. See bench/README.md.
"""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
BUILD = BENCH / "build"
WORKLOADS_FILE = BUILD / "workloads.tsv"
RESULTS = BENCH / "results"

# The .NET SDK: Celly needs .NET 8 or later, so the C# project targets
# .NET 10; DOTNET names its `dotnet` when the one on PATH is older.
DOTNET = os.environ.get("DOTNET", "dotnet")

# Go 1.27 or later, for cel-go; GO names its `go` when the one on PATH is older.
GO = os.environ.get("GO", "go")

# Each language: its directory, build commands, worker command, and the
# libraries it compares, Celvet first. Workers take `check WORKLOADS`,
# `time PLAN WORKLOADS`, or `mem LIBRARY WORKLOADS COPIES`. Go has no
# Celvet: scripts/bench_corpus.py compares cel-go with Celvet in every
# other language, and its results with Celvet's in its `reference`.
LANGUAGES = {
    "cpp": {
        "dir": "bench/cpp",
        "build": [
            ["cmake", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"],
            ["cmake", "--build", "build", "--target", "bench", "-j", "2"],
        ],
        "run": ["./build/bench"],
        "libraries": ["celvet"],
    },
    "csharp": {
        "dir": "bench/csharp",
        # No build servers, which would stay running after.
        "build": [
            [DOTNET, "build", "-c", "Release", "-v", "q", "--nologo", "-nodeReuse:false",
             "-p:UseSharedCompilation=false"],
        ],
        "run": [DOTNET, "bin/Release/net10.0/Bench.dll"],
        "after": [[DOTNET, "build-server", "shutdown"]],
        "libraries": ["celvet", "celly", "cel.net"],
        "warmup_ms": 1000,
    },
    "go": {
        "dir": "bench/go",
        "build": [[GO, "build", "-o", "build/bench", "."]],
        "run": ["build/bench"],
        "libraries": ["cel-go", "cel-go-checked"],
        "reference": "py",
    },
    "java": {
        "dir": "bench/java",
        "build": [["./gradlew", "-q", "--no-daemon", "installDist"]],
        "run": ["build/install/celvet-bench/bin/celvet-bench"],
        "libraries": ["celvet", "cel-java", "cel-java-checked"],
        "warmup_ms": 1000,
    },
    "js": {
        "dir": "bench/js",
        # ci, not install: it re-copies the generated library after a rebuild.
        "build": [["npm", "ci", "--silent", "--no-audit", "--no-fund"]],
        # The generated packages find each other in node_modules, where
        # `npm ci` links them.
        "run": ["node", "--expose-gc", "--preserve-symlinks", "bench.js"],
        "libraries": ["celvet", "cel-js", "@bufbuild/cel", "@marcbachmann/cel-js"],
        "warmup_ms": 1000,
    },
    "lua": {
        "dir": "bench/lua",
        "build": [],
        "run": [os.environ.get("LUA", "lua"), "bench.lua"],
        "libraries": ["celvet"],
    },
    "py": {
        "dir": ".",
        "build": [["uv", "sync", "-q", "--group", "bench"]],
        "run": [".venv/bin/python", "bench/py/bench.py"],
        "libraries": ["celvet", "cel-python"],
    },
    "rust": {
        "dir": "bench/rust",
        "build": [["cargo", "build", "-q", "--release"]],
        "run": ["target/release/bench"],
        "libraries": ["celvet", "cel-rust"],
    },
}

NAMES = {"cpp": "C++", "csharp": "C#", "go": "Go", "java": "Java", "js": "JavaScript", "lua": "Lua", "py": "Python", "rust": "Rust"}


# The workloads: typical policy and validation rules, each with its
# variables as one CEL map literal (variable name to value), which each
# worker evaluates once, outside the timing, into its library's values.
# Results are bools, ints, and strings, shown the same in every language.
# `skip` names the libraries that can't run a workload the same way, and
# why; bench.py still checks what they give, for the notes.

def literal(value):
    """Python data as a CEL literal."""
    match value:
        case bool():
            return "true" if value else "false"
        case int():
            return str(value)
        case str():
            return "'" + value + "'"
        case list():
            return "[" + ", ".join(literal(item) for item in value) + "]"
        case dict():
            return "{" + ", ".join(f"{literal(k)}: {literal(v)}" for k, v in value.items()) + "}"
    raise TypeError(value)


REQUEST = {"method": "PUT", "path": "/docs/alice-notes", "user": {"name": "alice", "roles": ["reader", "writer"]},
           "owner": "alice"}

ITEMS = [{"sku": f"s-{i}", "price": (i * 7) % 23 + 1, "qty": (i * 5) % 13} for i in range(50)]

SPEC = {
    "replicas": 3,
    "minReplicas": 1,
    "maxReplicas": 10,
    "containers": [
        {"name": f"c{i}", "image": f"registry.example.com/app-{i}:1.4", "memory": 256 + 64 * i, "ports": [8080 + i, 9090]}
        for i in range(8)
    ],
}

ALLOWED = [f"user-{i:03}" for i in range(150)] + ["alice"] + [f"user-{i:03}" for i in range(150, 199)]

NO_STRINGS = "no startsWith, endsWith, or matches"

WORKLOADS = [
    {
        "name": "policy",
        "about": "the tour's access policy: has, in, startsWith, and an RE2 pattern",
        "expression": (
            "has(request.user) && ("
            " 'admin' in request.user.roles"
            " || request.method == 'GET' && request.path.startsWith('/docs/')"
            " || request.method == 'PUT'"
            " && request.path.matches('^/docs/[a-z0-9-]+$')"
            " && request.user.name == request.owner)"
        ),
        "vars": {"request": REQUEST},
        "expect": "true",
        "skip": {"cel-js": NO_STRINGS},
    },
    {
        "name": "rbac",
        "about": "role check with exists, in, and field selection",
        "expression": (
            "request.user.roles.exists(r, r in ['admin', 'editor', 'writer'])"
            " && (request.method == 'GET' || request.owner == request.user.name)"
            " && !('banned' in request.user.roles)"
        ),
        "vars": {"request": REQUEST},
        "expect": "true",
    },
    {
        "name": "k8s",
        "about": "a Kubernetes-style validation rule over 8 containers, nested all",
        "expression": (
            "spec.minReplicas <= spec.replicas && spec.replicas <= spec.maxReplicas"
            " && spec.containers.all(c, c.image.startsWith('registry.example.com/')"
            " && c.memory <= 2048 && c.ports.all(p, p > 1024 && p < 65536))"
            " && spec.containers.exists_one(c, c.name == 'c3')"
        ),
        "vars": {"spec": SPEC},
        "expect": "true",
        "skip": {"cel-js": NO_STRINGS},
    },
    {
        "name": "arith",
        "about": "64-bit integer arithmetic, with integer division",
        "expression": "(a * 31 + b) % 1000 + (a - b) * c - a / c",
        "vars": {"a": 1234, "b": 567, "c": 89},
        "expect": str((1234 * 31 + 567) % 1000 + (1234 - 567) * 89 - 1234 // 89),
        "skip": {"cel-js": "numbers are doubles, so 1234 / 89 isn't 13"},
    },
    {
        "name": "items",
        "about": "filter, map, all, and exists_one over 50 maps",
        "expression": (
            "size(items.filter(i, i.qty > 5 && i.price < 20))"
            " + size(items.map(i, i.price * i.qty).filter(t, t > 100))"
            " + (items.all(i, i.price > 0) ? 1000 : 0)"
            " + (items.exists_one(i, i.sku == 's-42') ? 10000 : 0)"
        ),
        "vars": {"items": ITEMS},
        "expect": str(
            sum(1 for i in ITEMS if i["qty"] > 5 and i["price"] < 20)
            + sum(1 for i in ITEMS if i["price"] * i["qty"] > 100)
            + (1000 if all(i["price"] > 0 for i in ITEMS) else 0)
            + (10000 if sum(1 for i in ITEMS if i["sku"] == "s-42") == 1 else 0)
        ),
    },
    {
        "name": "strings",
        "about": "string concatenation, functions, and an RE2 pattern",
        "expression": (
            "email.endsWith('@example.com') && email.matches('^[a-z.]+@example[.]com$')"
            " && size(email) == 24 && last.contains('lace') ? first + ' ' + last : 'unknown'"
        ),
        "vars": {"first": "Ada", "last": "Lovelace", "email": "ada.lovelace@example.com"},
        "expect": '"Ada Lovelace"',
        "skip": {"cel-js": NO_STRINGS},
    },
    {
        "name": "allowlist",
        "about": "a name in a 200-string list literal: long source, linear search",
        "expression": f"request.user.name in {literal(ALLOWED)} && request.method in ['GET', 'PUT']",
        "vars": {"request": REQUEST},
        "expect": "true",
    },
]

TASKS = ["compile", "eval"]


def skipped(workload, library):
    return library in workload.get("skip", {})


def escape_field(text):
    """A workloads file's field: backslashes, tabs, and newlines escaped as
    `\\`, `\\t`, and `\\n`, which every worker undoes."""
    return text.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def make_workloads():
    """Writes the workloads file, one per line: name, expression, variables."""
    BUILD.mkdir(parents=True, exist_ok=True)
    lines = [f"{w['name']}\t{escape_field(w['expression'])}\t{escape_field(literal(w['vars']))}"
             for w in WORKLOADS]
    WORKLOADS_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def plan_jobs(language):
    """Every job, as (library, task, workload), libraries back to back."""
    jobs = []
    for workload in WORKLOADS:
        for task in TASKS:
            for library in LANGUAGES[language]["libraries"]:
                if not skipped(workload, library):
                    jobs.append((library, task, workload["name"]))
    return jobs


@contextlib.contextmanager
def locked(lock):
    """Holds an exclusive flock on `lock`, if given, keeping other heavy jobs out."""
    if lock is None:
        yield
        return
    with open(lock, "a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)


def environment():
    env = dict(os.environ)
    env.setdefault("CARGO_BUILD_JOBS", "2")
    env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
    env["DOTNET_NOLOGO"] = "1"
    return env


def build(language, lock):
    config = LANGUAGES[language]
    for args in config["build"]:
        with locked(lock):
            result = subprocess.run(args, cwd=ROOT / config["dir"], capture_output=True, text=True, env=environment())
        if result.returncode != 0:
            raise RuntimeError(f"{' '.join(args)} failed:\n{result.stderr}{result.stdout}")
    after(language)


def after(language):
    for args in LANGUAGES[language].get("after", []):
        subprocess.run(args, cwd=ROOT / LANGUAGES[language]["dir"], capture_output=True, env=environment())


def run_worker(language, args, lock):
    """Runs a worker, giving its output, its errors, and whether it succeeded."""
    config = LANGUAGES[language]
    with locked(lock):
        result = subprocess.run(
            config["run"] + args, cwd=ROOT / config["dir"], capture_output=True, text=True, env=environment()
        )
    after(language)
    return result.stdout, result.stderr, result.returncode == 0


def check_language(language, lock):
    """What each library gives for each workload, checked against the
    expected results: wrong answers on workloads not skipped are errors."""
    out, err, ok = run_worker(language, ["check", str(WORKLOADS_FILE)], lock)
    if not ok:
        raise RuntimeError(f"{language} check failed:\n{err[-2000:]}")
    found = {}
    for line in out.splitlines():
        library, name, result = line.split("\t", 2)
        found.setdefault(library, {})[name] = result
    wrong = []
    for workload in WORKLOADS:
        for library in LANGUAGES[language]["libraries"]:
            got = found.get(library, {}).get(workload["name"])
            if not skipped(workload, library) and got != workload["expect"]:
                wrong.append(f"{library} {workload['name']}: {got}, expected {workload['expect']}")
    if wrong:
        raise RuntimeError(f"{language} gives wrong results:\n" + "\n".join(wrong))
    return found


def time_language(language, settings, lock):
    """One round: every job in one worker process, back to back."""
    warmup = LANGUAGES[language].get("warmup_ms", settings["warmup_ms"])
    plan = BUILD / f"plan-{language}.tsv"
    jobs = plan_jobs(language)
    lines = [f"{warmup} {settings['sample_ms']} {settings['samples']} {settings['budget_ms']}"]
    lines += [f"{library}\t{task}\t{name}" for library, task, name in jobs]
    plan.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out, err, ok = run_worker(language, ["time", str(plan), str(WORKLOADS_FILE)], lock)
    if not ok:
        raise RuntimeError(f"{language} worker failed:\n{err[-2000:]}")
    rows = []
    for line in out.splitlines():
        library, task, name, inner, check, times = line.split("\t")
        rows.append({
            "library": library,
            "task": task,
            "workload": name,
            "inner": int(inner),
            "check": check,
            # Four digits: more is noise.
            "seconds": [float(f"{float(t):.4g}") for t in times.split()],
        })
    if len(rows) != len(jobs):
        raise RuntimeError(f"{language} worker gave {len(rows)} of {len(jobs)} jobs:\n{err[-2000:]}")
    return rows


def peak_memory(language, library, lock):
    """Peak resident memory, in KiB, of one worker keeping COPIES programs
    of every workload (see bench/README.md). The worker reads it from
    /proc/self/status: from `wait4`, Linux would give at least this
    runner's own peak, which a child keeps across `exec`."""
    config = LANGUAGES[language]
    # Only the workloads the library runs.
    path = BUILD / f"workloads-{library}.tsv"
    names = {w["name"] for w in WORKLOADS if not skipped(w, library)}
    lines = WORKLOADS_FILE.read_text(encoding="utf-8").splitlines()
    path.write_text("".join(line + "\n" for line in lines if line.split("\t")[0] in names), encoding="utf-8")
    out, err, ok = run_worker(language, ["mem", library, str(path), str(COPIES)], lock)
    peak = re.search(r"^peak (\d+)$", out, re.M)
    if not ok or not peak:
        raise RuntimeError(f"{language} {library} failed: {err[-2000:]}")
    return int(peak.group(1))


# Programs each `mem` worker keeps, of every workload.
COPIES = 100


def dump(results):
    """JSON with each result row, and each list of numbers, on one line."""
    text = json.dumps(results, indent=1, ensure_ascii=False)
    text = re.sub(r"\[\s*([-+\d.e]+(?:,\s*[-+\d.e]+)*)\s*\]",
                  lambda m: "[" + ", ".join(re.split(r",\s*", m.group(1))) + "]", text)
    text = re.sub(r"\{\n\s*(\"library\"[^{}]*?)\n\s*\}",
                  lambda m: "{" + re.sub(r"\n\s*", " ", m.group(1)) + "}", text)
    return text + "\n"


def command_output(args, cwd=ROOT):
    try:
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, env=environment())
        return (result.stdout + result.stderr).strip().splitlines()[0]
    except (OSError, IndexError):
        return None


def machine():
    cpu = None
    with contextlib.suppress(OSError):
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    kernel = platform.release()
    where = "container" if Path("/.dockerenv").exists() else "WSL" if "microsoft" in kernel.lower() else "native"
    memory = None
    with contextlib.suppress(OSError):
        memory = round(int(Path("/proc/meminfo").read_text().split()[1]) / 1024 / 1024, 1)
    return {"cpu": cpu, "cores": os.cpu_count(), "memory_gib": memory, "kernel": kernel, "where": where}


def runtimes(languages):
    commands = {
        "cpp": ["c++", "--version"],
        "csharp": [DOTNET, "--version"],
        "go": [GO, "version"],
        "java": ["java", "-version"],
        "js": ["node", "--version"],
        "lua": [LANGUAGES["lua"]["run"][0], "-v"],
        "py": [".venv/bin/python", "--version"],
        "rust": ["rustc", "--version"],
    }
    found = {language: command_output(commands[language]) for language in languages}
    found["temper"] = command_output([os.environ.get("TEMPER", "temper"), "version"])
    found["celvet"] = command_output(["git", "describe", "--always", "--dirty"])
    return found


def packages(languages):
    """Each other library's version, from its project's lockfile."""
    found = {}
    if "java" in languages:
        for line in (BENCH / "java" / "gradle.lockfile").read_text().splitlines():
            if line.startswith("dev.cel:cel:"):
                found["cel-java"] = found["cel-java-checked"] = line[len("dev.cel:cel:"):].split("=")[0]
    if "go" in languages:
        for line in (BENCH / "go" / "go.mod").read_text().splitlines():
            if line.startswith("require github.com/google/cel-go "):
                found["cel-go"] = found["cel-go-checked"] = line.split()[-1].lstrip("v")
    if "js" in languages:
        lock = json.loads((BENCH / "js" / "package-lock.json").read_text())["packages"]
        for name in ("cel-js", "@bufbuild/cel", "@marcbachmann/cel-js"):
            found[name] = lock[f"node_modules/{name}"]["version"]
    if "csharp" in languages:
        lock = json.loads((BENCH / "csharp" / "packages.lock.json").read_text())["dependencies"]
        for framework in lock.values():
            for name, library in (("Celly", "celly"), ("Cel.NET", "cel.net")):
                if name in framework:
                    found[library] = framework[name]["resolved"]
    if "rust" in languages:
        for package in tomllib.loads((BENCH / "rust" / "Cargo.lock").read_text())["package"]:
            if package["name"] == "cel":
                found["cel-rust"] = package["version"]
    if "py" in languages:
        for package in tomllib.loads((ROOT / "uv.lock").read_text())["package"]:
            if package["name"] == "cel-python":
                found["cel-python"] = package["version"]
    return found


# Summaries.


def fmt_time(seconds):
    for unit, scale in (("s", 1), ("ms", 1e-3), ("µs", 1e-6)):
        if seconds >= scale:
            return f"{seconds / scale:.3g} {unit}"
    return f"{seconds / 1e-9:.3g} ns"


def fmt_ratio(ratio):
    return f"{ratio:.2g}" if ratio < 10 else f"{ratio:.0f}"


def gathered(results, language):
    """Samples by (library, task, workload), one list per round."""
    samples = {}
    for round_rows in results["languages"][language]["rounds"]:
        for row in round_rows:
            samples.setdefault((row["library"], row["task"], row["workload"]), []).append(row["seconds"])
    return samples


def round_ratios(celvet_runs, other_runs):
    """Each round's ratio of medians, Celvet's over the other's."""
    return [statistics.median(a) / statistics.median(b) for a, b in zip(celvet_runs, other_runs)]


def ratio_cell(samples, library, task, names):
    """The median round's ratio for each workload: one, or the range over
    several; in brackets the lowest and highest round of any."""
    ratios, lows, highs = [], [], []
    for name in names:
        a, b = ("celvet", task, name), (library, task, name)
        if a not in samples or b not in samples:
            continue
        rounds = round_ratios(samples[a], samples[b])
        ratios.append(statistics.median(rounds))
        lows.append(min(rounds))
        highs.append(max(rounds))
    if not ratios:
        return ""
    if len(ratios) == 1:
        return f"{fmt_ratio(ratios[0])} ({fmt_ratio(lows[0])} to {fmt_ratio(highs[0])})"
    return (f"{fmt_ratio(min(ratios))} to {fmt_ratio(max(ratios))} "
            f"({fmt_ratio(min(lows))} to {fmt_ratio(max(highs))})")


def headline(results):
    out = ["How many times longer Celvet takes than each other library, over the workloads each runs "
           "(per workload, the median round's ratio of medians; the range over workloads, and in brackets "
           "the lowest and highest round of any). Below 1, Celvet is faster.", ""]
    names = [w["name"] for w in WORKLOADS]
    out.append("| Language | Against | Workloads | compile | eval |")
    out.append("|---|---|---|---|---|")
    for language in LANGUAGES:
        if language not in results["languages"]:
            continue
        samples = gathered(results, language)
        for lib in LANGUAGES[language]["libraries"][1:]:
            ran = [n for n in names if ("celvet", "eval", n) in samples and (lib, "eval", n) in samples]
            cells = [NAMES[language], lib, str(len(ran))] + [ratio_cell(samples, lib, t, ran) for t in TASKS]
            out.append("| " + " | ".join(cells) + " |")
    out.append("")
    return out


def summary(results):
    out = [f"# Benchmarks, {results['date']}", ""]
    m = results["machine"]
    out.append(f"{m['cpu']}, {m['cores']} threads, {m['memory_gib']} GiB, in a {m['where']} "
               f"(Linux {m['kernel']}). {results['settings']['rounds']} rounds. "
               f"Celvet {results.get('celvet')}, Temper {results.get('temper')}.")
    out.append("")
    out += headline(results)
    for language in LANGUAGES:
        if language not in results["languages"]:
            continue
        entry = results["languages"][language]
        libraries = LANGUAGES[language]["libraries"]
        others = libraries[1:]
        samples = gathered(results, language)

        def median(key):
            return statistics.median(t for run in samples[key] for t in run)

        def spread(key):
            every = [t for run in samples[key] for t in run]
            return min(every), max(every)

        out.append(f"## {NAMES[language]}")
        out.append("")
        versions = ", ".join(f"{lib} {entry['packages'].get(lib, '?')}" for lib in others)
        out.append(f"{entry['runtime']}" + (f"; {versions}" if versions else "") + ".")
        out.append("")
        header = ["Workload", "Task", "Celvet"] + [f"vs {lib}" for lib in others]
        out.append("| " + " | ".join(header) + " |")
        out.append("|" + "---|" * len(header))
        for workload in WORKLOADS:
            name = workload["name"]
            for task in TASKS:
                key = ("celvet", task, name)
                if key not in samples:
                    continue
                low, high = spread(key)
                cells = [name, task, f"{fmt_time(median(key))} ({fmt_time(low)} to {fmt_time(high)})"]
                for lib in others:
                    other = (lib, task, name)
                    if other in samples:
                        cells.append(f"{ratio_cell(samples, lib, task, [name])}, {fmt_time(median(other))}")
                    else:
                        cells.append("skipped")
                out.append("| " + " | ".join(cells) + " |")
        out.append("")
        notes = []
        for workload in WORKLOADS:
            for lib, why in workload.get("skip", {}).items():
                if lib in others:
                    got = entry.get("checks", {}).get(lib, {}).get(workload["name"])
                    notes.append(f"- {lib} skips {workload['name']}: {why}; it gives `{got}`, "
                                 f"not `{workload['expect']}`.")
        if notes:
            out += notes + [""]
        if entry.get("memory"):
            base = entry["memory"]["baseline_kib"]
            out.append(f"Peak memory keeping {COPIES:,} compiled programs of each workload it runs, "
                       f"above a worker that only loads the libraries ({base // 1024} MiB):")
            out.append("")
            out.append("| Library | Peak above baseline | Per program |")
            out.append("|---|---|---|")
            for lib in libraries:
                count = COPIES * sum(1 for w in WORKLOADS if not skipped(w, lib))
                kib = entry["memory"]["libraries"].get(lib)
                if kib is None:
                    continue
                above = max(0, kib - base)
                out.append(f"| {lib} | {above / 1024:.0f} MiB | {above / count:.1f} KiB |")
            out.append("")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE",
                        help=", ".join(lang for lang in LANGUAGES if "celvet" in LANGUAGES[lang]["libraries"]))
    parser.add_argument("--rounds", type=int, default=3, help="whole runs of each language (default 3)")
    parser.add_argument("--samples", type=int, default=7, help="most timed samples per job (default 7)")
    parser.add_argument("--quick", action="store_true", help="one short round, to check it all works")
    parser.add_argument("--no-build", action="store_true", help="skip building the bench projects")
    parser.add_argument("--no-memory", action="store_true", help="skip peak memory")
    parser.add_argument("--memory-only", action="store_true",
                        help="measure peak memory again, keeping the results file's timings")
    parser.add_argument("--lock", help="a file to hold an exclusive flock on while building and timing")
    parser.add_argument("--out", help="results file (default bench/results/<date>.json)")
    parser.add_argument("--summary", metavar="RESULTS", help="print the summary of a results file and stop")
    args = parser.parse_args()
    if args.summary:
        print(summary(json.loads(Path(args.summary).read_text(encoding="utf-8"))))
        return
    # Only languages with Celvet, to compare with.
    with_celvet = [language for language in LANGUAGES if "celvet" in LANGUAGES[language]["libraries"]]
    languages = args.languages or with_celvet
    unknown = set(languages) - set(with_celvet)
    if unknown:
        parser.error(f"unknown, or without Celvet (see scripts/bench_corpus.py): {', '.join(sorted(unknown))}")
    settings = {"warmup_ms": 300, "sample_ms": 100, "samples": args.samples, "budget_ms": 3000,
                "rounds": args.rounds}
    if args.quick:
        settings.update(warmup_ms=50, sample_ms=20, samples=3, budget_ms=300, rounds=1)
    started = datetime.datetime.now(datetime.timezone.utc)
    date = started.date().isoformat()
    out_path = Path(args.out) if args.out else RESULTS / f"{date}.json"
    if out_path.exists():
        results = json.loads(out_path.read_text(encoding="utf-8"))
    else:
        results = {"date": date, "languages": {}}
    if args.memory_only:
        missing = [language for language in languages if language not in results["languages"]]
        if missing:
            parser.error(f"no timings to keep for {', '.join(missing)} in {out_path}")
        settings = results["settings"]
    make_workloads()
    failed = []

    def drop(language, what, error):
        print(f"{language}: {what} failed\n{error}", file=sys.stderr)
        failed.append(language)
        languages.remove(language)

    checks = {}
    for language in list(languages):
        try:
            if not args.no_build:
                print(f"building {language}", file=sys.stderr, flush=True)
                build(language, args.lock)
            print(f"checking {language}", file=sys.stderr, flush=True)
            checks[language] = check_language(language, args.lock)
        except (RuntimeError, OSError) as error:
            drop(language, "build or check", error)
    rounds = {language: [] for language in languages}
    if args.memory_only:
        rounds = {language: results["languages"][language]["rounds"] for language in languages}
    for round in range(0 if args.memory_only else settings["rounds"]):
        for language in list(languages):
            print(f"round {round + 1}: {language}", file=sys.stderr, flush=True)
            try:
                rounds[language].append(time_language(language, settings, args.lock))
            except (RuntimeError, OSError) as error:
                drop(language, "timing", error)
    found_runtimes = runtimes(languages)
    found_packages = packages(languages)
    for language in languages:
        memory = None
        if not args.no_memory:
            print(f"memory: {language}", file=sys.stderr, flush=True)
            try:
                memory = {
                    "baseline_kib": peak_memory(language, "none", args.lock),
                    "libraries": {lib: peak_memory(language, lib, args.lock)
                                  for lib in LANGUAGES[language]["libraries"]},
                }
            except (RuntimeError, OSError) as error:
                print(f"{language}: memory failed\n{error}", file=sys.stderr)
        results["languages"][language] = {
            "runtime": found_runtimes[language],
            "packages": found_packages,
            "checks": checks[language],
            "rounds": rounds[language],
            "memory": memory,
        }
    results.update(
        date=date,
        started=started.isoformat(timespec="seconds"),
        finished=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        machine=machine(),
        settings=settings,
        temper=found_runtimes["temper"],
        celvet=found_runtimes["celvet"],
        workloads=[{key: w[key] for key in ("name", "about", "expression", "expect")} for w in WORKLOADS],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dump(results), encoding="utf-8")
    text = summary(results)
    out_path.with_suffix(".md").write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nWrote {out_path.relative_to(ROOT) if out_path.is_relative_to(ROOT) else out_path}", file=sys.stderr)
    if failed:
        print(f"Failed: {' '.join(failed)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
