# /// script
# requires-python = ">=3.11"
# ///
"""Benchmarks Celvet against each language's other CEL implementations
on real CEL: the expressions of Celvet's corpus (tests/corpus/*.json).

Usage, from anywhere in the repo, after building the libraries:

    temper build -b csharp -b java -b js -b py -b rust
    uv run scripts/bench_corpus.py [LANGUAGE ...] [--rounds N] [--quick]
    uv run scripts/bench_corpus.py --summary bench/results/DATE-corpus.json

Writes the corpus's expressions as workloads, finds those that need no
extension, checks every library's result on each against Celvet's and
the source's, then times compiling each, and evaluating each that has
inputs, with every library that got it right, once per round, and
writes `bench/results/<date>-corpus.json` and a summary,
`bench/results/<date>-corpus.md`. See bench/README.md.
"""

import argparse
import datetime
import json
import math
import re
import statistics
import sys
from pathlib import Path

import bench
from bench import BUILD, LANGUAGES, NAMES, RESULTS, ROOT, escape_field
from corpus_tests import KNOWN

CORPUS = ROOT / "tests" / "corpus"
WORKLOADS_FILE = BUILD / "corpus.tsv"
SOURCES = ["kubernetes", "gateway-api", "cel-go", "cel-spec"]

# C++ and Lua have no other CEL implementation here. Go has no Celvet:
# cel-go's results are compared with Celvet's in its `reference` language,
# and its times with Celvet's in each language.
COMPARED = [language for language in LANGUAGES if len(LANGUAGES[language]["libraries"]) > 1]


def others(language):
    """The language's libraries other than Celvet."""
    return [lib for lib in LANGUAGES[language]["libraries"] if lib != "celvet"]


def has_celvet(language):
    return "celvet" in LANGUAGES[language]["libraries"]

OPTIONAL_SYNTAX = re.compile(r"\.\?[A-Za-z_]|\[\?|\{\?|\boptional\.(?:of|none|ofNonZeroValue)\b")

# Variables Kubernetes gives admission policies, declared for checking.
ADMISSION_NAMES = ["object", "oldObject", "request", "params", "namespaceObject", "variables", "authorizer"]

# Inputs for CRD rules: `self`, made from the rule's schema node (see
# `example`), and `oldSelf` the same, as on an update that leaves the
# node as it was.

RESERVED = {"true", "false", "null", "in", "as", "break", "const", "continue", "else", "for", "function", "if",
            "import", "let", "loop", "package", "namespace", "return", "var", "void", "while"}


def escape_name(name):
    """Kubernetes' name for a property in CEL (see src/k8s-schemas.temper.md),
    or None for one CEL can't name."""
    if not name or name[0].isdigit():
        return None
    if name in RESERVED:
        return f"__{name}__"
    out = name.replace("__", "\0").replace(".", "__dot__").replace("-", "__dash__").replace("/", "__slash__")
    out = out.replace("\0", "__underscores__")
    return out if re.fullmatch(r"[A-Za-z0-9_]+", out) else None


def cel_string(text):
    return json.dumps(text, ensure_ascii=False)


def example(schema, name="", index=0, depth=0):
    """A value as a CEL literal for a schema node: every property given,
    two items in lists and maps (one where at most one is allowed),
    the first enum value, or a plausible string by format or name.
    `index` varies the values of list items, so keys of list maps and
    sets differ."""
    if schema.get("x-kubernetes-int-or-string"):
        return str(8080 + index)
    kind = schema.get("type")
    if "enum" in schema and schema["enum"]:
        value = schema["enum"][index % len(schema["enum"])]
        return cel_string(value) if isinstance(value, str) else json.dumps(value)
    if kind == "object" or "properties" in schema or "additionalProperties" in schema:
        entries = []
        if depth < 12:
            for key, sub in (schema.get("properties") or {}).items():
                escaped = escape_name(key)
                if escaped is not None:
                    entries.append((escaped, example(sub, key, index, depth + 1)))
            extra = schema.get("additionalProperties")
            if isinstance(extra, dict):
                count = min(2, schema.get("maxProperties", 2))
                for i in range(count):
                    entries.append((f"key-{chr(ord('a') + i + index)}", example(extra, "", i, depth + 1)))
        return "{" + ", ".join(f"{cel_string(k)}: {v}" for k, v in entries) + "}"
    if kind == "array":
        count = min(2, schema.get("maxItems", 2)) if depth < 12 else 0
        items = schema.get("items") or {"type": "string"}
        return "[" + ", ".join(example(items, name, i, depth + 1) for i in range(count)) + "]"
    if kind == "integer":
        low, high = schema.get("minimum", 1), schema.get("maximum", 1 << 31)
        return str(min(max(low, (80 if "port" in name.lower() else 3) + index), high))
    if kind == "number":
        return repr(1.5 + index)
    if kind == "boolean":
        return "true" if index % 2 == 0 else "false"
    if kind == "string":
        return cel_string(example_string(schema, name, index))
    # x-kubernetes-preserve-unknown-fields with no type: an empty object.
    return "{}"


def example_string(schema, name, index):
    lower = name.lower()
    if "default" in schema and isinstance(schema["default"], str) and index == 0:
        return schema["default"]
    match schema.get("format"):
        case "date-time":
            return "2024-01-15T10:30:45Z"
        case "duration":
            return "30s"
        case "byte":
            return "YWJj"
    if "hostname" in lower:
        return f"app{index}.example.com"
    if lower == "path" or lower.endswith("path"):
        return f"/api/v{index + 1}"
    if lower == "group":
        return "gateway.networking.k8s.io"
    if lower == "kind":
        return "Gateway"
    if "ip" == lower or "address" in lower:
        return f"10.0.0.{index + 1}"
    text = f"{lower or 'value'}-{index}" if lower else f"value-{index}"
    return text[: schema.get("maxLength", len(text))] or "v"


# The workloads.


def variables(pairs):
    """A CEL map literal of variable names to literals."""
    return "{" + ", ".join(f"{cel_string(name)}: {value}" for name, value in pairs) + "}"


def declared_names(decls):
    return [decl.split(";")[1] for decl in decls if decl.startswith("var;")]


def corpus_workloads():
    """Every corpus expression as a workload: `name`, `source`, `kind`
    (`crd rule`, `crd message`, `policy`, or `example`), `at`,
    `expression`, `vars` (a CEL map literal), `names` (variables to
    declare when checking), `eval` (whether it has inputs to evaluate
    with), `expected` and `expect_error` where the source says, and
    `left_out`, why it isn't run, if it isn't."""
    workloads = []
    for source in SOURCES:
        data = json.loads((CORPUS / f"{source}.json").read_text(encoding="utf-8"))
        number = 0

        def add(**fields):
            nonlocal number
            number += 1
            workloads.append({"name": f"{source}/{number}", "source": source, **fields})

        for node in data.get("schemas", []):
            self_value = example(node["schema"])
            for rule in node["rules"]:
                for kind, key in (("crd rule", "rule"), ("crd message", "messageExpression")):
                    expression = rule.get(key)
                    if not expression:
                        continue
                    pairs = [("self", self_value)]
                    if "oldSelf" in expression:
                        pairs.append(("oldSelf", self_value))
                    add(kind=kind, at=node["at"], expression=expression, vars=variables(pairs),
                        names=["self", "oldSelf"], eval=True, expected=None, expect_error=False)
        for case in data["cases"]:
            known = KNOWN.get((source, case["at"], case["expr"])) or KNOWN.get((source, case["at"]))
            bindings = case.get("bindings") or {}
            names = declared_names(case.get("decls", []))
            if case["env"] in ("admission", "mutation", "webhook"):
                names += ADMISSION_NAMES
            has_result = "expected" in case or case.get("expectError", False)
            left_out = None
            if known and known[0] == "source":
                left_out = f"the source's oddity: {known[1]}"
            elif case.get("container"):
                left_out = "needs a container"
            add(kind="policy" if case["env"] in ("admission", "mutation", "webhook") else "example",
                at=case["at"], expression=case["expr"], vars=variables(bindings.items()), names=names,
                # With a result to check, or with inputs: examples without
                # either (cel-go's policies, Kubernetes' admission policies) are
                # only compiled.
                eval=has_result or bool(bindings), expected=case.get("expected"),
                expect_error=case.get("expectError", False), left_out=left_out,
                known=known[1] if known and known[0] == "missing" else None)
    for workload in workloads:
        workload.setdefault("left_out", None)
        workload.setdefault("known", None)
    return workloads


def write_workloads(workloads, path):
    """One line each: name, expression, variables, and names to declare,
    tab-separated, each escaped (see bench.escape_field)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["\t".join([w["name"], escape_field(w["expression"]), escape_field(w["vars"]), ",".join(w["names"])])
             for w in workloads]
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


# Results: each worker shows a value as text (see bench/README.md), which
# is read back here to compare.


def parse_shown(text):
    """A shown value as Python data: ("int", n), ("uint", n), ("double", x),
    ("string", s), ("bytes", hex), ("bool", b), ("null",), ("list", items),
    ("map", sorted pairs), ("other", text), or ("error", message)."""
    if text.startswith("error:") or text.startswith("compile error:"):
        return ("error", text)
    value, end = _parse(text, 0)
    if end != len(text):
        raise ValueError(f"trailing text in {text!r}")
    return value


_NUMBER = re.compile(r"-?(?:\d+\.?\d*(?:[eE][-+]?\d+)?|[Ii]nf(?:inity)?|NaN|nan)u?")


def _parse(text, i):
    if text.startswith("null", i):
        return ("null",), i + 4
    if text.startswith("true", i):
        return ("bool", True), i + 4
    if text.startswith("false", i):
        return ("bool", False), i + 5
    if text.startswith('b"', i):
        end = text.index('"', i + 2)
        return ("bytes", text[i + 2:end].lower()), end + 1
    if text[i] == '"':
        decoder = json.JSONDecoder()
        value, end = decoder.raw_decode(text, i)
        return ("string", value), end
    if text[i] == "<":
        end = text.index(">", i)
        return ("other", text[i:end + 1]), end + 1
    if text[i] in "[{":
        close = "]" if text[i] == "[" else "}"
        items, i = [], i + 1
        while text[i] != close:
            item, i = _parse(text, i)
            if close == "}":
                if text[i] != ":":
                    raise ValueError(f"no ':' in {text!r}")
                value, i = _parse(text, i + 2 if text[i + 1] == " " else i + 1)
                item = (item, value)
            items.append(item)
            if text.startswith(", ", i):
                i += 2
        if close == "]":
            return ("list", items), i + 1
        return ("map", sorted(items, key=repr)), i + 1
    match = _NUMBER.match(text, i)
    if not match:
        raise ValueError(f"can't read {text[i:]!r}")
    token = match.group()
    if token.endswith("u"):
        return ("uint", int(token[:-1])), match.end()
    if re.fullmatch(r"-?\d+", token):
        return ("int", int(token)), match.end()
    return ("double", float(token)), match.end()


def same(a, b):
    """Equal, and of the same types (NaN equal to NaN, as a result)."""
    if a[0] != b[0]:
        return False
    if a[0] == "list":
        return len(a[1]) == len(b[1]) and all(map(same, a[1], b[1]))
    if a[0] == "double":
        return a[1] == b[1] or (math.isnan(a[1]) and math.isnan(b[1]))
    if a[0] == "map":
        return len(a[1]) == len(b[1]) and all(same(k1, k2) and same(v1, v2)
                                              for (k1, v1), (k2, v2) in zip(a[1], b[1]))
    if a[0] == "error":
        return True
    return a == b


def has_other(value):
    """Whether a value is or holds one of a type shown only by its name."""
    if value[0] == "other":
        return True
    if value[0] == "list":
        return any(map(has_other, value[1]))
    if value[0] == "map":
        return any(has_other(k) or has_other(v) for k, v in value[1])
    return False


def cel_equal(a, b):
    """CEL's `==`, numbers equal across types, as the corpus's tests compare
    results with the source's (src/corpus.temper.md)."""
    numeric = ("int", "uint", "double")
    if a[0] == "list" and b[0] == "list":
        return len(a[1]) == len(b[1]) and all(map(cel_equal, a[1], b[1]))
    if a[0] in numeric and b[0] in numeric:
        return a[1] == b[1]
    if a[0] == "map" and b[0] == "map":
        if len(a[1]) != len(b[1]):
            return False
        return all(any(cel_equal(k1, k2) and cel_equal(v1, v2) for k2, v2 in b[1]) for k1, v1 in a[1])
    return same(a, b)


def classify(workloads, lock):
    """Which workloads need nothing but standard CEL: those Celvet, in
    Python, compiles type-checked in its default environment, with every
    variable `dyn`. The others need an extension (or Kubernetes' typed
    objects), which the other libraries have their own sets of, if any."""
    out, err, ok = bench.run_worker("py", ["core", str(WORKLOADS_FILE)], lock)
    if not ok:
        raise RuntimeError(f"classifying failed:\n{err[-2000:]}")
    return dict(line.split("\t", 1) for line in out.splitlines())


def expected_values(workloads, lock):
    """The source's expected results, as Celvet (in Python) shows them."""
    path = BUILD / "corpus-expected.tsv"
    rows = [{"name": w["name"], "expression": w["expected"], "vars": "{}", "names": []}
            for w in workloads if w["expected"] is not None]
    write_workloads(rows, path)
    out, err, ok = bench.run_worker("py", ["check", str(path), "celvet"], lock)
    if not ok:
        raise RuntimeError(f"showing expected values failed:\n{err[-2000:]}")
    return {name: result for library, name, result in (line.split("\t", 2) for line in out.splitlines())}


def check_language(language, path, lock):
    """Each library's result for each workload, as shown, with Celvet's
    from the `reference` language where this one has no Celvet."""
    found = {}
    runs = [(language, ["check", str(path)])]
    if not has_celvet(language):
        runs.append((LANGUAGES[language]["reference"], ["check", str(path), "celvet"]))
    for worker, args in runs:
        out, err, ok = bench.run_worker(worker, args, lock)
        if not ok:
            raise RuntimeError(f"{worker} check failed:\n{err[-3000:]}")
        for line in out.splitlines():
            library, name, result = line.split("\t", 2)
            found.setdefault(library, {})[name] = result
    return found


def verdicts(workload, found, expected):
    """Each library's verdict on a workload: `ok` (Celvet's result, or with
    no inputs, compiled as Celvet did), `wrong` (another result), `refused`
    (an error where Celvet gave a value, or failed to compile), or
    `unknown` (neither can be compared); and for each, whether it's the
    source's result (True, False, or None where it gives none)."""
    results = {}
    celvet = found["celvet"].get(workload["name"])
    for library, by_name in found.items():
        got = by_name.get(workload["name"])
        if got is None:
            continue
        results[library] = verdict(workload, got, celvet, expected)
    return results


def verdict(workload, got, celvet, expected):
    compiled = not got.startswith("compile error:")
    if not workload["eval"]:
        return {"verdict": "ok" if compiled else "refused", "spec": None, "compiled": compiled, "shown": got}
    try:
        value = parse_shown(got)
        mine = parse_shown(celvet)
    except ValueError:
        return {"verdict": "unknown", "spec": None, "compiled": compiled, "shown": got}
    spec = None
    if workload["expect_error"]:
        spec = value[0] == "error"
    elif expected is not None:
        try:
            spec = value[0] != "error" and cel_equal(value, parse_shown(expected))
        except ValueError:
            spec = None
    if value[0] == "error" and mine[0] != "error":
        kind = "refused"
    elif mine[0] == "error" and value[0] != "error":
        kind = "celvet erred"
    elif has_other(value) or has_other(mine):
        kind = "unknown"
    elif same(value, mine):
        kind = "ok"
    else:
        kind = "wrong"
    return {"verdict": kind, "spec": spec, "compiled": compiled, "shown": got}


def recheck(language, run, checks, lock):
    """Where a result is of a type shown only by name (a timestamp, a
    duration, a type), and the source gives the result, each library
    evaluates `(expression) == (expected)` instead, to compare."""
    redo = [w for w in run if w["eval"] and w["expected"] is not None
            and any(c.get(w["name"], {}).get("verdict") == "unknown" for c in checks.values())]
    if not redo:
        return
    path = BUILD / "corpus-recheck.tsv"
    write_workloads([{**w, "expression": f"({w['expression']}) == ({w['expected']})"} for w in redo], path)
    found = check_language(language, path, lock)
    for w in redo:
        celvet = found["celvet"].get(w["name"])
        for library, by_name in found.items():
            got = by_name.get(w["name"])
            if got is None:
                continue
            kind = "ok" if got == celvet else "refused" if got.startswith(("error", "compile error")) else "wrong"
            checks[library][w["name"]].update(verdict=kind, spec=got == "true", rechecked=got)


# Timing: short jobs, since there are hundreds of workloads, and each
# job's warm-up warms the code all of them share.

TASKS = ["compile", "eval"]


def plan_jobs(language, workloads, checks):
    """Jobs, as (library, task, workload): compile wherever both Celvet and
    the library compile; eval wherever the workload has inputs and the
    library gives Celvet's result, unless that's an error."""
    libraries = LANGUAGES[language]["libraries"]
    jobs = []
    for w in workloads:
        name = w["name"]
        celvet = checks["celvet"].get(name)
        if celvet is None or celvet["verdict"] != "ok":
            continue
        for task in TASKS:
            if task == "eval" and (not w["eval"] or celvet["shown"].startswith("error")):
                continue
            for library in libraries:
                check = checks.get(library, {}).get(name)
                if check is None:
                    continue
                if task == "compile" and check["compiled"]:
                    jobs.append((library, task, name))
                elif task == "eval" and check["verdict"] == "ok":
                    jobs.append((library, task, name))
    return jobs


def part_of(name, run):
    """A workload's place in the run, to split a round into parts."""
    return next(i for i, w in enumerate(run) if w["name"] == name)


def time_language(language, jobs, settings, lock):
    warmup = settings["warmup_jit_ms"] if "warmup_ms" in LANGUAGES[language] else settings["warmup_ms"]
    plan = BUILD / f"plan-corpus-{language}.tsv"
    lines = [f"{warmup} {settings['sample_ms']} {settings['samples']} {settings['budget_ms']}"]
    lines += [f"{library}\t{task}\t{name}" for library, task, name in jobs]
    plan.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out, err, ok = bench.run_worker(language, ["time", str(plan), str(WORKLOADS_FILE)], lock)
    if not ok:
        raise RuntimeError(f"{language} worker failed:\n{err[-2000:]}")
    rows = []
    for line in out.splitlines():
        library, task, name, inner, check, times = line.split("\t")
        rows.append({"library": library, "task": task, "workload": name, "inner": int(inner),
                     "seconds": [float(f"{float(t):.4g}") for t in times.split()]})
    if len(rows) != len(jobs):
        raise RuntimeError(f"{language} worker gave {len(rows)} of {len(jobs)} jobs:\n{err[-2000:]}")
    return rows


# Memory: one worker per library keeps a compiled program of every
# expression that all of the language's libraries run right (but cel-js,
# which runs too few), each evaluated once, COPIES times over, as a
# server keeps the rules it enforces.

COPIES = 10


def memory_names(language, run, checks):
    libraries = [lib for lib in LANGUAGES[language]["libraries"] if lib != "cel-js"]
    return [w["name"] for w in run if w["eval"] and not checks["celvet"][w["name"]]["shown"].startswith("error")
            and all(checks.get(lib, {}).get(w["name"], {}).get("verdict") == "ok" for lib in libraries)]


def peak_memory(language, library, names, run, lock):
    path = BUILD / "corpus-memory.tsv"
    write_workloads([w for w in run if w["name"] in set(names)], path)
    out, err, ok = bench.run_worker(language, ["mem", library, str(path), str(COPIES)], lock)
    peak = re.search(r"^peak (\d+)$", out, re.M)
    if not ok or not peak:
        raise RuntimeError(f"{language} {library} failed: {err[-2000:]}")
    return int(peak.group(1))


# Summaries.


def geomean(values):
    return math.exp(statistics.fmean(math.log(v) for v in values))


def add_round(entry, rows):
    """Adds each job's median, to four digits, to its list of one per
    round. The results keep only these: every sample of every job would
    take megabytes. A part of a round adds to the same round, as each job
    is in one part."""
    medians = entry.setdefault("medians", {})
    for r in rows:
        median = float(f"{statistics.median(r['seconds']):.4g}")
        medians.setdefault(r["task"], {}).setdefault(r["library"], {}).setdefault(r["workload"], []).append(median)


def round_count(entry):
    return max((len(v) for by_lib in entry.get("medians", {}).values() for by_name in by_lib.values()
                for v in by_name.values()), default=0)


def ratio_rounds(entry, library, task, names, other=None):
    """Per round, the geometric mean over `names` of Celvet's median over
    the library's; the library's from the `other` language's entry if
    given (cel-go's, against Celvet in each language)."""
    other = other or entry
    mine = entry.get("medians", {}).get(task, {}).get("celvet", {})
    theirs = other.get("medians", {}).get(task, {}).get(library, {})
    return [geomean([mine[n][i] / theirs[n][i] for n in names])
            for i in range(min(round_count(entry), round_count(other)))
            if names and all(len(mine[n]) > i and len(theirs[n]) > i for n in names)]


def timed_names(entry, library, task, names, other=None):
    other = other or entry
    mine = entry.get("medians", {}).get(task, {}).get("celvet", {})
    theirs = other.get("medians", {}).get(task, {}).get(library, {})
    return [n for n in names if n in mine and n in theirs]


def ratio_text(rounds):
    if not rounds:
        return ""
    middle = statistics.median(rounds)
    return f"{bench.fmt_ratio(middle)} ({bench.fmt_ratio(min(rounds))} to {bench.fmt_ratio(max(rounds))})"


GROUPS = {
    "CRD rules": lambda w: w["kind"] in ("crd rule", "crd message"),
    "policies": lambda w: w["kind"] == "policy" or (w["source"] == "cel-go" and "policy/" in w["at"]),
    "examples": lambda w: w["kind"] == "example" and "policy/" not in w["at"],
}

# The summary's columns: the policies come without inputs.
COLUMNS = [("CRD rules", "compile"), ("CRD rules", "eval"), ("policies", "compile"), ("examples", "compile"),
           ("examples", "eval")]


def summary(results):
    workloads = results["workloads"]
    by_name = {w["name"]: w for w in workloads}
    core = [w for w in workloads if w["core"] and not w["left_out"]]
    out = [f"# Benchmarks on real CEL, {results['date']}", ""]
    m = results["machine"]
    out.append(f"{m['cpu']}, {m['cores']} threads, {m['memory_gib']} GiB, in a {m['where']} "
               f"(Linux {m['kernel']}). {rounds_text(results)}. "
               f"Celvet {results.get('celvet')}, Temper {results.get('temper')}.")
    out.append("")
    for language in COMPARED:
        entry = results["languages"].get(language)
        if entry and entry.get("runtime"):
            versions = ", ".join(f"{lib} {entry['packages'].get(lib, '?')}" for lib in others(language))
            out.append(f"- {NAMES[language]}: {entry['runtime']}; {versions}.")
    out.append("")
    counts = {}
    for w in workloads:
        key = "left out" if w["left_out"] else "standard" if w["core"] else "extension"
        counts.setdefault(w["source"], {}).setdefault(key, 0)
        counts[w["source"]][key] += 1
    out.append("| Source | Expressions | Standard CEL | With inputs | Need an extension | Left out |")
    out.append("|---|---:|---:|---:|---:|---:|")
    for source in SOURCES:
        c = counts.get(source, {})
        with_inputs = sum(1 for w in core if w["source"] == source and w["eval"])
        out.append(f"| {source} | {sum(c.values())} | {c.get('standard', 0)} | {with_inputs} | "
                   f"{c.get('extension', 0)} | {c.get('left out', 0)} |")
    out.append("")
    out.append("## Correctness")
    out.append("")
    out.append("Over the standard-CEL expressions: **compiled**, of all; **same**, of those with inputs, "
               "the same result as Celvet (for Celvet, as Celvet in Python); **refused**, an error where "
               "Celvet gave a value; **other**, another value; **Celvet erred**, a value where Celvet gave "
               "an error; and **source**, of those whose source gives a result, how many match it.")
    out.append("")
    out.append("| Language | Library | Compiled | Same | Refused | Other | Celvet erred | Source |")
    out.append("|---|---|---:|---:|---:|---:|---:|---:|")
    evaluated = [w for w in core if w["eval"]]
    with_source = [w for w in evaluated if w["expected"] is not None or w["expect_error"]]
    reference = results["languages"].get("py", {}).get("checks", {}).get("celvet", {})
    for language in COMPARED:
        if language not in results["languages"]:
            continue
        checks = results["languages"][language]["checks"]
        for library in LANGUAGES[language]["libraries"]:
            mine = checks.get(library, {})
            compiled = sum(1 for w in core if mine.get(w["name"], {}).get("compiled"))
            tally = {k: sum(1 for w in evaluated if mine.get(w["name"], {}).get("verdict") == k)
                     for k in ("ok", "refused", "wrong", "unknown", "celvet erred")}
            if library == "celvet" and reference:
                tally["ok"] = sum(1 for w in evaluated if w["name"] in mine and w["name"] in reference
                                  and same_shown(mine[w["name"]]["shown"], reference[w["name"]]["shown"]))
            spec = sum(1 for w in with_source if mine.get(w["name"], {}).get("spec"))
            out.append(f"| {NAMES[language]} | {library} | {compiled} of {len(core)} | {tally['ok']} of "
                       f"{len(evaluated)} | {tally['refused']} | {tally['wrong'] + tally['unknown']} | "
                       f"{tally['celvet erred']} | {spec} of {len(with_source)} |")
    out.append("")
    out.append("## Speed")
    out.append("")
    out.append("Celvet's time over each library's, per round the geometric mean over the expressions both "
               "ran right (number in brackets); the median round, and the lowest and highest. Below 1, "
               "Celvet is faster.")
    out.append("")
    header = ["Language", "Against"] + [f"{g}, {t}" for g, t in COLUMNS]
    out.append("| " + " | ".join(header) + " |")
    out.append("|" + "---|" * len(header))
    def speed_row(label, library, entry, other=None):
        cells = [label, library]
        for group, task in COLUMNS:
            names = [w["name"] for w in core if GROUPS[group](w)]
            timed = timed_names(entry, library, task, names, other)
            text = ratio_text(ratio_rounds(entry, library, task, timed, other))
            cells.append(f"{text} [{len(timed)}]" if text else "")
        return "| " + " | ".join(cells) + " |"

    timed_languages = [lang for lang in COMPARED if round_count(results["languages"].get(lang, {}))]
    for language in timed_languages:
        if has_celvet(language):
            for library in others(language):
                out.append(speed_row(NAMES[language], library, results["languages"][language]))
    out.append("")
    for reference in [lang for lang in timed_languages if not has_celvet(lang)]:
        out.append(f"Celvet in each language over {NAMES[reference]}'s libraries, the same way, over the "
                   "expressions both ran right:")
        out.append("")
        out.append("| " + " | ".join(["Celvet in", "Against"] + [f"{g}, {t}" for g, t in COLUMNS]) + " |")
        out.append("|" + "---|" * (len(COLUMNS) + 2))
        for library in others(reference):
            for language in timed_languages:
                if has_celvet(language):
                    out.append(speed_row(NAMES[language], library, results["languages"][language],
                                         results["languages"][reference]))
        out.append("")
    out.append("Celvet's own times (and those of libraries without Celvet beside them), the median over "
               "expressions of each one's median over the rounds:")
    out.append("")
    out.append("| Language | " + " | ".join(f"{g}, {t}" for g, t in COLUMNS) + " |")
    out.append("|---|" + "---|" * len(COLUMNS))
    for language in COMPARED:
        entry = results["languages"].get(language, {})
        if not round_count(entry):
            continue
        labeled = ([(NAMES[language], "celvet")] if has_celvet(language) else
                   [(f"{NAMES[language]}, {lib}", lib) for lib in others(language)])
        for label, library in labeled:
            cells = [label]
            for group, task in COLUMNS:
                mine = entry["medians"].get(task, {}).get(library, {})
                per = [statistics.median(v) for name, v in mine.items() if GROUPS[group](by_name[name])]
                cells.append(bench.fmt_time(statistics.median(per)) if per else "")
            out.append("| " + " | ".join(cells) + " |")
    out.append("")
    if any(results["languages"].get(lang, {}).get("memory") for lang in COMPARED):
        out.append("## Memory")
        out.append("")
        out.append(f"Peak resident memory keeping {COPIES} compiled programs of each expression all of a "
                   "language's libraries run right (but cel-js), each evaluated once, above a worker that "
                   "only loads the libraries:")
        out.append("")
        out.append("| Language | Expressions | " + " | ".join(["Library", "Peak above baseline", "Per program"]) + " |")
        out.append("|---|---:|---|---:|---:|")
        for language in COMPARED:
            memory = results["languages"].get(language, {}).get("memory")
            if not memory:
                continue
            for library, kib in memory["libraries"].items():
                above = max(0, kib - memory["baseline_kib"])
                count = COPIES * max(1, memory["workloads"])
                out.append(f"| {NAMES[language]} | {memory['workloads']} | {library} | {above / 1024:.1f} MiB | "
                           f"{above / count:.1f} KiB |")
        out.append("")
    out.append("## Disagreements")
    out.append("")
    out.append("Each standard-CEL expression with inputs where a library's result isn't Celvet's, "
               "with the source's result where it gives one.")
    out.append("")
    for language in COMPARED:
        if language not in results["languages"]:
            continue
        checks = results["languages"][language]["checks"]
        lines = []
        for w in evaluated:
            celvet = checks["celvet"].get(w["name"], {}).get("shown")
            for library in LANGUAGES[language]["libraries"]:
                c = checks.get(library, {}).get(w["name"])
                if c and (c["verdict"] != "ok" or c["spec"] is False):
                    source = (" (source: error)" if w["expect_error"] else
                              f" (source: `{w['expected']}`)" if w["expected"] is not None else "")
                    shown = c.get("shown", "") + (f", `== expected` gives {c['rechecked']}" if "rechecked" in c else "")
                    lines.append(f"- {library} on {w['name']} `{short(w['expression'])}`: "
                                 f"`{short(shown)}`, Celvet `{short(celvet)}`{source}")
        if lines:
            out += [f"### {NAMES[language]}", ""] + lines + [""]
    return "\n".join(out)


def rounds_text(results):
    counts = sorted({round_count(e) for e in results["languages"].values()})
    if not counts or counts == [0]:
        return "No rounds"
    return f"{counts[-1]} rounds" if len(counts) == 1 else f"{counts[0]} to {counts[-1]} rounds"


def dump(results):
    """`bench.dump`, with each innermost object, like a check, on one line."""
    return re.sub(r"\{\n\s*([^{}\[\]]*?)\n\s*\}", lambda m: "{" + re.sub(r"\n\s*", " ", m.group(1)) + "}",
                  bench.dump(results))


def compact(checks):
    """Drops the shown result where it's Celvet's and the source's anyway,
    keeping Celvet's own, to keep the results file small."""
    for library, by_name in checks.items():
        for check in by_name.values():
            if library != "celvet" and check["verdict"] == "ok" and check["spec"] is not False:
                check.pop("shown", None)


def same_shown(a, b):
    """Two shown results the same, any two errors alike."""
    try:
        return same(parse_shown(a), parse_shown(b))
    except ValueError:
        return a == b


def short(text, limit=160):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE", help=", ".join(COMPARED))
    parser.add_argument("--rounds", type=int, default=3, help="whole runs of each language (default 3)")
    parser.add_argument("--quick", action="store_true", help="one short round, to check it all works")
    parser.add_argument("--check-only", action="store_true", help="check results, but don't time")
    parser.add_argument("--no-build", action="store_true", help="skip building the bench projects")
    parser.add_argument("--no-memory", action="store_true", help="skip peak memory")
    parser.add_argument("--part", type=lambda text: tuple(int(n) for n in text.split("/")), metavar="K/N",
                        help="time only the K-th of N parts of the workloads, run one by one with "
                             "--add-rounds, to split a long round")
    parser.add_argument("--add-rounds", action="store_true",
                        help="add this run's rounds to the day's file, keeping its checks")
    parser.add_argument("--lock", help="a file to hold an exclusive flock on while building and timing")
    parser.add_argument("--summary", metavar="RESULTS", help="print the summary of a results file and stop")
    args = parser.parse_args()
    if args.summary:
        print(summary(json.loads(Path(args.summary).read_text(encoding="utf-8"))))
        return
    languages = args.languages or list(COMPARED)
    unknown = set(languages) - set(COMPARED)
    if unknown:
        parser.error(f"unknown: {', '.join(sorted(unknown))}")
    settings = {"warmup_ms": 10, "warmup_jit_ms": 30, "sample_ms": 3, "samples": 5, "budget_ms": 30,
                "rounds": args.rounds}
    if args.quick:
        settings.update(warmup_ms=2, warmup_jit_ms=2, sample_ms=1, samples=3, budget_ms=5, rounds=1)
    started = datetime.datetime.now(datetime.timezone.utc)
    date = started.date().isoformat()
    out_path = RESULTS / f"{date}-corpus.json"
    results = (json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists()
               else {"date": date, "languages": {}})

    workloads = corpus_workloads()
    write_workloads(workloads, WORKLOADS_FILE)
    if not args.no_build and "py" not in languages:
        bench.build("py", args.lock)
    print("classifying", file=sys.stderr, flush=True)
    reasons = classify(workloads, args.lock)
    for w in workloads:
        reason = reasons.get(w["name"], "?")
        # Celvet has CEL's optional values without asking; cel-go and the
        # others have them, if at all, as an extension.
        if not reason and OPTIONAL_SYNTAX.search(w["expression"]):
            reason = "optional values"
        w["core"] = reason == ""
        w["needs"] = reason
    expected = expected_values(workloads, args.lock)
    run = [w for w in workloads if w["core"] and not w["left_out"]]
    path = BUILD / "corpus-run.tsv"
    write_workloads(run, path)
    failed = []
    for language in list(languages):
        try:
            if not args.no_build:
                print(f"building {language}", file=sys.stderr, flush=True)
                bench.build(language, args.lock)
            if args.add_rounds and language in results["languages"]:
                continue
            print(f"checking {language}", file=sys.stderr, flush=True)
            found = check_language(language, path, args.lock)
            checks = {}
            for w in run:
                for library, v in verdicts(w, found, expected.get(w["name"])).items():
                    checks.setdefault(library, {})[w["name"]] = v
            recheck(language, run, checks, args.lock)
            results["languages"][language] = {"checks": checks, "medians": {}}
        except (RuntimeError, OSError) as error:
            print(f"{language}: build or check failed\n{error}", file=sys.stderr)
            failed.append(language)
            languages.remove(language)
    if not args.check_only:
        for round in range(settings["rounds"]):
            for language in list(languages):
                entry = results["languages"][language]
                print(f"round {round + 1}: {language}", file=sys.stderr, flush=True)
                jobs = plan_jobs(language, run, entry["checks"])
                if args.part:
                    jobs = [job for job in jobs if part_of(job[2], run) % args.part[1] == args.part[0] - 1]
                try:
                    rows = time_language(language, jobs, settings, args.lock)
                except (RuntimeError, OSError) as error:
                    print(f"{language}: timing failed\n{error}", file=sys.stderr)
                    failed.append(language)
                    languages.remove(language)
                    continue
                add_round(entry, rows)
    for language in languages if not args.check_only and not args.no_memory else []:
        entry = results["languages"][language]
        names = memory_names(language, run, entry["checks"])
        print(f"memory: {language}", file=sys.stderr, flush=True)
        try:
            entry["memory"] = {
                "workloads": len(names),
                "baseline_kib": peak_memory(language, "none", names, run, args.lock),
                "libraries": {lib: peak_memory(language, lib, names, run, args.lock)
                              for lib in LANGUAGES[language]["libraries"] if lib != "cel-js"},
            }
        except (RuntimeError, OSError) as error:
            print(f"{language}: memory failed\n{error}", file=sys.stderr)
    found_runtimes = bench.runtimes(languages)
    found_packages = bench.packages(languages)
    for language in languages:
        results["languages"][language].update(runtime=found_runtimes[language], packages=found_packages)
    results.update(
        date=date,
        started=results.get("started") if args.add_rounds else started.isoformat(timespec="seconds"),
        finished=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        machine=bench.machine(),
        settings=settings,
        temper=found_runtimes["temper"],
        celvet=found_runtimes["celvet"],
        workloads=[{key: w[key] for key in ("name", "source", "kind", "at", "expression", "eval", "expected",
                                            "expect_error", "left_out", "known", "core", "needs")}
                   for w in workloads],
    )
    for entry in results["languages"].values():
        compact(entry["checks"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(dump(results), encoding="utf-8")
    text = summary(results)
    out_path.with_suffix(".md").write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nWrote {out_path.relative_to(ROOT)}", file=sys.stderr)
    if failed:
        print(f"Failed: {' '.join(failed)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
