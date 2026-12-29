# /// script
# requires-python = ">=3.11"
# ///
"""Writes src/corpus-<source>.temper.md for each source in tests/corpus/
(from scripts/corpus_json.py): one Temper test per source, running each
of its CRD rules and expressions through src/corpus.temper.md's harness,
on every backend.

    uv run scripts/corpus_tests.py

KNOWN below lists the cases Celvet fails, each with why: a feature
Celvet doesn't have, or an oddity of the source (an example's wrong
result, a placeholder). The harness checks that those still fail, and
the rest pass; each file's header counts them, as does the table in
tests/corpus/README.md.
"""

import json
import textwrap
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "tests" / "corpus"
SRC = ROOT / "src"
CHUNK = 60  # Cases per function, to stay well inside Java's method size limit.
SAFE = set(" !#%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[]^_`abcdefghijklmnopqrstuvwxyz{|}~")

TITLES = {
    "gateway-api": "Gateway API's CRDs and admission policy",
    "kubernetes": "Kubernetes' CRDs, admission policies, and their tests",
    "cel-go": "cel-go's examples, codelab, and policies",
    "cel-spec": "CEL's language definition and strings extension",
}

# Cases known to fail: (class, reason), by source and where the case is
# from, and its expression where one place has several. The classes:
# "missing", a feature Celvet doesn't have (yet), and "source", where the
# source itself is wrong, or meant to fail.
PROTOBUF = ("missing", "protobuf messages and Go types")
TIME_ZONES = ("missing", "IANA time zone names")
AUTHZ = ("missing", "Kubernetes' authorizer library")
APPLY = ("missing", "MutatingAdmissionPolicy's typed Object values")
PLACEHOLDER = ("source", "`error` and `value` stand for any error and value")
POLICY_ERRORS = ("source", "cel-go's test of how policies report errors")
EXAMPLES = "examples/example_cel_"
KNOWN: dict[tuple, tuple[str, str]] = {
    ("cel-go", EXAMPLES + "native_structs_test.go Example_cel_NativeTypes"): PROTOBUF,
    ("cel-go", EXAMPLES + "protocol_buffers_test.go Example_cel_ProtocolBuffers"): PROTOBUF,
    ("cel-go", EXAMPLES + "protocol_buffers_test.go Example_cel_WellKnownTypes"): PROTOBUF,
    ("cel-go", EXAMPLES + "time_test.go Example_cel_Time", 'timestamp("2024-01-15T10:30:45Z").getHours("America/New_York")'): TIME_ZONES,
    ("cel-go", "codelab/solution/codelab.go exercise6"): PROTOBUF,
    ("cel-go", "policy/testdata/pb match[0].condition"): PROTOBUF,
    ("cel-go", "policy/testdata/pb match[0].output"): PROTOBUF,
    ("cel-go", "policy/testdata/pb match[1].condition"): PROTOBUF,
    **{("cel-go", f"policy/testdata/errors {at}"): POLICY_ERRORS
       for at in ["variables[0]", "variables[2]", "variables[3]", "match[0].output", "match[1].output"]},
    **{("cel-go", f"policy/testdata/yaml_parsing_cel_error match[{i}].output"): POLICY_ERRORS for i in range(4)},
    ("cel-spec", "doc/langdef.md:1361"): ("source", "upperAscii() is the strings extension's"),
    **{("cel-spec", f"doc/langdef.md:{n}"): PLACEHOLDER for n in [1379, 1395, 1396, 1412, 1413, 1428, 1429]},
    ("cel-spec", "doc/langdef.md:1560"): ("source", "-2 * 6 is -12"),
    ("cel-spec", "doc/langdef.md:1908"): TIME_ZONES,
    ("cel-spec", "doc/langdef.md:1923"): TIME_ZONES,
    ("cel-spec", "doc/langdef.md:2197"): ("source", "string(123u) is \"123\", as the conformance suite has it"),
    ("kubernetes", "mutating-admission-policy.yaml MutatingAdmissionPolicy mutations[0].applyConfiguration"): APPLY,
    **{("kubernetes", f"mutatingadmissionpolicy.go:{n}"): APPLY for n in [80, 141, 264]},
    **{("kubernetes", f"validatingadmissionpolicy_test.go:{n}"): AUTHZ for n in [2161, 2172, 2187, 2816, 2824, 2827, 2830]},
}


def temper_string(s: str) -> str:
    """A Temper string literal: ASCII kept, all else as `\\u{...}`, which
    also covers `"`, `\\`, and `$` (interpolation)."""
    return '"' + "".join(ch if ch in SAFE else f"\\u{{{ord(ch):X}}}" for ch in s) + '"'


def temper_strings(items: list[str]) -> str:
    return "[" + ", ".join(temper_string(s) for s in items) + "]"


def camel(name: str) -> str:
    first, *rest = name.split("-")
    return first + "".join(w.capitalize() for w in rest)


def props(pairs: list[tuple[str, str]]) -> str:
    return "{ " + ", ".join(f"{k}: {v}" for k, v in pairs) + " }"


def rule_cases(source: str, data: dict, schema_names: list[str], rule_names: dict[str, str]):
    for i, s in enumerate(data.get("schemas", [])):
        for j, r in enumerate(s["rules"]):
            p = [
                ("name", temper_string(f"{s['at']} #{j + 1}")),
                ("expr", rule_names[r["rule"]]),
                ("env", '"crd"'),
                ("schema", schema_names[i]),
            ]
            if s.get("root"):
                p.append(("root", "true"))
            if s.get("cardinality", 0) != 1:
                p.append(("cardinality", str(s.get("cardinality", 0))))
            if r.get("optionalOldSelf"):
                p.append(("optionalOldSelf", "true"))
            if r.get("messageExpression"):
                p.append(("messageExpression", temper_string(r["messageExpression"])))
            if r.get("fieldPath"):
                p.append(("fieldPath", temper_string(r["fieldPath"])))
            yield f"{s['at']} #{j + 1}", r["rule"], p


def expr_cases(data: dict, lists: dict[str, str]):
    for c in data.get("cases", []):
        p = [("name", temper_string(c["at"])), ("expr", temper_string(c["expr"]))]
        if c.get("env", "cel-spec") != "cel-spec":
            p.append(("env", temper_string(c["env"])))
        for key in ("decls", "extensions"):
            if c.get(key):
                text = temper_strings(c[key])
                p.append((key, lists.get(text, text)))
        for key in ("container", "type"):
            if c.get(key):
                p.append((key, temper_string(c[key])))
        bindings = []
        for name, value in (c.get("bindings") or {}).items():
            bindings += [name, value]
        if bindings:
            p.append(("bindings", temper_strings(bindings)))
        if "expected" in c:
            p.append(("expected", temper_string(c["expected"])))
        if c.get("expectError"):
            p.append(("expectError", "true"))
        yield c["at"], c["expr"], p


def write(source: str, data: dict, used: set):
    name = camel(source)
    schemas = data.get("schemas", [])
    schema_names = [f"{name}Schema{i}" for i in range(len(schemas))]
    rule_names: dict[str, str] = {}
    for s in schemas:
        for r in s["rules"]:
            rule_names.setdefault(r["rule"], f"{name}Rule{len(rule_names)}")
    # Declarations used more than once, each once.
    uses = Counter(temper_strings(c["decls"]) for c in data.get("cases", []) if c.get("decls"))
    lists = {text: f"{name}Decls{i}" for i, text in enumerate(t for t, n in uses.items() if n > 1)}
    calls, classes = [], Counter()
    for at, expr, p in list(rule_cases(source, data, schema_names, rule_names)) + list(expr_cases(data, lists)):
        key = next((k for k in [(source, at, expr), (source, at)] if k in KNOWN), None)
        known = KNOWN.get(key)
        if known:
            used.add(key)
            classes[known[0]] += 1
            p.append(("known", temper_string(f"{known[0]}: {known[1]}")))
        calls.append(f"      cases.add({props(p)});")
    n_rules = sum(len(s["rules"]) for s in schemas)
    n_cases = len(data.get("cases", []))
    lines = [
        f"# Real CEL: {TITLES[source]}",
        "",
        f"Generated by `scripts/corpus_tests.py` from `tests/corpus/{source}.json`",
        "(see `tests/corpus/README.md` and NOTICE); don't edit by hand. The",
        "harness is in [corpus.temper.md](corpus.temper.md).",
        "",
        *textwrap.wrap(
            (f"{n_rules} CRD rules on {len(schemas)} schema nodes, and " if schemas else "") + f"{n_cases} expressions: "
            f"{len(calls) - sum(classes.values())} pass, "
            f"{classes['missing']} need what Celvet doesn't have yet, and "
            f"{classes['source']} are the source's own oddities, each marked `known`.",
            72,
        ),
        "",
        f'    test("Real CEL: {source}") {{',
        f"      let report = runCorpus({name}Cases());",
        '      assert(report == "") { report }',
        "    }",
        "",
        f"    let {name}Cases(): List<CorpusCase> {{",
        "      let cases = new ListBuilder<CorpusCase>();",
    ]
    chunks = [calls[i:i + CHUNK] for i in range(0, len(calls), CHUNK)]
    lines += [f"      {name}Cases{k}(cases);" for k in range(len(chunks))]
    lines += ["      cases.toList()", "    }"]
    for k, chunk in enumerate(chunks):
        lines += ["", f"    let {name}Cases{k}(cases: ListBuilder<CorpusCase>): Void {{", *chunk, "    }"]
    if lists:
        lines += ["", "Declarations that several cases share.", ""]
        lines += [f"    let {n}: List<String> = {text};" for text, n in lists.items()]
    if schemas:
        lines += ["", "The schema nodes, as JSON, and the rules, each once.", ""]
        for n, s in zip(schema_names, schemas):
            lines.append(f"    let {n} = {temper_string(json.dumps(s['schema'], separators=(',', ':')))};")
        for rule, n in rule_names.items():
            lines.append(f"    let {n} = {temper_string(rule)};")
    (SRC / f"corpus-{source}.temper.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"corpus-{source}: {len(calls)} cases, {dict(classes)}")
    return f"| {source} | {n_rules} | {n_cases} | {len(calls) - sum(classes.values())} | {classes['missing']} | {classes['source']} |"


def write_table(rows: list[str]):
    """The README's table, after its `<!-- table -->` line, to the blank line."""
    readme = DATA / "README.md"
    text = readme.read_text(encoding="utf-8")
    head, rest = text.split("<!-- table -->\n", 1)
    tail = rest.split("\n\n", 1)[1]
    table = ["| Source | CRD rules | Expressions | Pass | Missing in Celvet | Source oddities |",
             "|---|---:|---:|---:|---:|---:|", *rows]
    readme.write_text(head + "<!-- table -->\n" + "\n".join(table) + "\n\n" + tail, encoding="utf-8")


def main():
    used = set()
    rows = [write(path.stem, json.loads(path.read_text(encoding="utf-8")), used) for path in sorted(DATA.glob("*.json"))]
    write_table(rows)
    stale = set(KNOWN) - used
    assert not stale, f"KNOWN cases not in the corpus: {sorted(stale)}"


if __name__ == "__main__":
    main()
