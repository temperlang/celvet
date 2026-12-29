"""Gathers CEL as people write it, from Kubernetes, Gateway API, cel-go,
and cel-spec, into tests/corpus/*.json, one file per source, for
scripts/corpus_tests.py to make Temper tests of.

    uv run --group corpus scripts/corpus_json.py <downloads>

`<downloads>` holds the sources' files, fetched read-only at the commits
in SOURCES below (nothing here downloads; see tests/corpus/README.md for
the list and how they were fetched):

    gateway-api/<tag>-<channel>.yaml   release install files
    kubernetes/<path with / as _>      files from the repo
    cel-go/<path>                      files from the repo
    cel-spec/<path>                    files from the repo (plus Celvet's
                                       own vendor/cel-spec/doc/langdef.md)

Two kinds of entry:

- `schemas`: a CRD schema node with `x-kubernetes-validations`, and its
  rules. The node keeps only what types its data or bounds its costs
  (type, format, list and map kinds, sizes, an enum's longest value,
  `required`, and whether there's a default), and
  only the properties its rules name or that are required; properties
  a rule doesn't name can't change its type, and required ones keep
  Kubernetes' size estimates. Rules below the node are left to their
  own entries. Entries equal across releases are kept once, with where
  they were first seen and how often, and the most times the node's
  data can appear (its `cardinality`, from the `maxItems` and
  `maxProperties` above it; 0 where none bounds it).
- `cases`: an expression in a named environment (see
  src/corpus.temper.md), with its declarations, and, where the source
  gives them, its inputs (`bindings`, CEL literals) and the value it
  should give (`expected`, a CEL literal) or `expectError`.

PyYAML, in the repo's `corpus` group, reads the YAML, always with
`yaml.safe_load`.
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "corpus"

SOURCES = {
    "gateway-api": {
        "repo": "https://github.com/kubernetes-sigs/gateway-api",
        "license": "Apache-2.0, Copyright The Kubernetes Authors",
        "releases": ["v0.8.1", "v1.0.0", "v1.1.1", "v1.2.1", "v1.3.0", "v1.4.1", "v1.5.1", "v1.6.3", "v1.7.1"],
        "files": "standard-install.yaml and experimental-install.yaml of each release",
    },
    "kubernetes": {
        "repo": "https://github.com/kubernetes/kubernetes",
        "license": "Apache-2.0, Copyright The Kubernetes Authors",
        "commit": "99bf58449c7bc01d5de02b645c60b9f9ab7c2a98",
        "files": [
            "cluster/addons/volumesnapshots/crd/groupsnapshot.storage.k8s.io_volumegroupsnapshotclasses.yaml",
            "cluster/addons/volumesnapshots/crd/groupsnapshot.storage.k8s.io_volumegroupsnapshotcontents.yaml",
            "cluster/addons/volumesnapshots/crd/groupsnapshot.storage.k8s.io_volumegroupsnapshots.yaml",
            "cluster/addons/volumesnapshots/crd/snapshot.storage.k8s.io_volumesnapshotcontents.yaml",
            "cluster/addons/volumesnapshots/crd/snapshot.storage.k8s.io_volumesnapshots.yaml",
            "staging/src/k8s.io/apiextensions-apiserver/pkg/test/example/apiexports_crd.yaml",
            "staging/src/k8s.io/apiserver/pkg/admission/testing/celtest/testdata/mutating-admission-policy.yaml",
            "staging/src/k8s.io/apiserver/pkg/admission/testing/celtest/testdata/validating-admission-policy.yaml",
            "staging/src/k8s.io/apiserver/pkg/admission/testing/celtest/testdata/validating-webhook-configuration.yaml",
            "test/e2e/auth/e2edata/per_node_validatingadmissionpolicy.yaml",
            "test/e2e/apimachinery/validatingadmissionpolicy.go",
            "test/e2e/apimachinery/mutatingadmissionpolicy.go",
            "test/integration/apiserver/cel/validatingadmissionpolicy_test.go",
        ],
    },
    "cel-go": {
        "repo": "https://github.com/cel-expr/cel-go",
        "license": "Apache-2.0, Copyright Google LLC (The CEL Authors)",
        "commit": "c65a65b6c8d525ef814748df4f94a1d8079c2382",
        "tag": "v0.33.5",
        "files": "examples/*_test.go, codelab/solution/codelab.go, policy/testdata/*/{config,policy}.yaml",
    },
    "cel-spec": {
        "repo": "https://github.com/cel-expr/cel-spec",
        "license": "Apache-2.0, Copyright Google LLC (The CEL Authors)",
        "commit": "18643d305660e8db1c6f13d6d176c33b5241edda",
        "files": ["doc/langdef.md", "doc/extensions/strings.md"],
    },
}

# ---------------------------------------------------------------------------
# CRD schemas

KEEP = {
    "type", "format", "nullable", "required", "enum", "default", "maxLength", "maxItems", "maxProperties",
    "x-kubernetes-list-type", "x-kubernetes-list-map-keys", "x-kubernetes-map-type", "x-kubernetes-int-or-string",
    "x-kubernetes-preserve-unknown-fields", "x-kubernetes-embedded-resource",
}
RULE_KEYS = ("rule", "messageExpression", "fieldPath", "optionalOldSelf")


def pruned(s: dict, text: str) -> dict:
    """`s` with only KEEP's keys, and only the properties `text` names or
    `s` requires, each pruned the same way; no rules."""
    out = {k: v for k, v in s.items() if k in KEEP}
    if "default" in out and isinstance(out["default"], (dict, list)):
        out["default"] = {} if isinstance(out["default"], dict) else []
    if isinstance(out.get("enum"), list) and out["enum"]:  # only its longest string bounds sizes
        out["enum"] = [max((e for e in out["enum"] if isinstance(e, str)), key=lambda e: len(e.encode()), default=out["enum"][0])]
    props = s.get("properties")
    if isinstance(props, dict):
        required = set(s.get("required") or [])
        out["properties"] = {
            name: pruned(p, text) for name, p in props.items() if name in required or name in text
        }
    for key in ("items", "additionalProperties"):
        v = s.get(key)
        if isinstance(v, dict):
            out[key] = pruned(v, text)
        elif v is not None:
            out[key] = v
    return out


def rules_of(s: dict) -> list[dict]:
    return [{k: r[k] for k in RULE_KEYS if k in r and r[k] not in ("", False)} for r in s.get("x-kubernetes-validations") or []]


class Schemas:
    def __init__(self):
        self.entries: dict[str, dict] = {}
        self.skipped = 0  # rules under allOf, anyOf, oneOf, or not

    def walk(self, s, at: str, root: bool, cardinality: int | None = 1):
        """`cardinality` is how many times the node's data can appear, from
        the `maxItems` and `maxProperties` above it, or None when one
        isn't bounded."""
        if not isinstance(s, dict):
            return
        rules = rules_of(s)
        if rules:
            text = " ".join(r.get("rule", "") + " " + r.get("messageExpression", "") + " " + r.get("fieldPath", "") for r in rules)
            node = pruned(s, text)
            key = json.dumps([node, rules, root], sort_keys=True)
            e = self.entries.get(key)
            if e is None:
                self.entries[key] = {
                    "at": at, "count": 1, "root": root, "cardinality": cardinality or 0, "schema": node, "rules": rules,
                }
            else:
                e["count"] += 1
                e["cardinality"] = max(e["cardinality"], cardinality or 0)
        for name, p in (s.get("properties") or {}).items():
            self.walk(p, f"{at}.{name}", False, cardinality)
        for key, bound in (("items", "maxItems"), ("additionalProperties", "maxProperties")):
            if isinstance(s.get(key), dict):
                n = s.get(bound)
                self.walk(s[key], f"{at}[*]", False, cardinality * n if cardinality and isinstance(n, int) else None)
        for key in ("allOf", "anyOf", "oneOf", "not"):
            if key in s:
                self.skipped += json.dumps(s[key]).count('"rule"')

    def crd(self, doc: dict, where: str):
        kind = doc["spec"]["names"]["kind"]
        for v in doc["spec"].get("versions") or []:
            schema = (v.get("schema") or {}).get("openAPIV3Schema")
            if schema:
                self.walk(schema, f"{where} {kind} {v['name']}", True)

    def list(self) -> list[dict]:
        return list(self.entries.values())


# ---------------------------------------------------------------------------
# Admission policies and webhooks, in YAML


def admission_cases(doc: dict, at: str) -> list[dict]:
    """The expressions of a ValidatingAdmissionPolicy, MutatingAdmissionPolicy,
    or webhook configuration, each with the type it must have."""
    kind = doc.get("kind", "")
    spec = doc.get("spec") or {}
    out = []

    def add(expr, type_, where, env="admission"):
        if isinstance(expr, str) and expr.strip():
            out.append({"at": f"{at} {where}", "env": env, "expr": expr, "type": type_})

    if kind in ("ValidatingAdmissionPolicy", "MutatingAdmissionPolicy"):
        for i, c in enumerate(spec.get("matchConditions") or []):
            add(c.get("expression"), "bool", f"matchConditions[{i}]")
        for i, v in enumerate(spec.get("variables") or []):
            add(v.get("expression"), "", f"variables[{i}]")
        for i, v in enumerate(spec.get("validations") or []):
            add(v.get("expression"), "bool", f"validations[{i}]")
            add(v.get("messageExpression"), "string", f"validations[{i}].messageExpression")
        for i, a in enumerate(spec.get("auditAnnotations") or []):
            add(a.get("valueExpression"), "", f"auditAnnotations[{i}]")
        for i, m in enumerate(spec.get("mutations") or []):
            for key in ("applyConfiguration", "jsonPatch"):
                add((m.get(key) or {}).get("expression"), "", f"mutations[{i}].{key}", "mutation")
    elif kind in ("ValidatingWebhookConfiguration", "MutatingWebhookConfiguration"):
        for w in doc.get("webhooks") or []:
            for i, c in enumerate(w.get("matchConditions") or []):
                add(c.get("expression"), "bool", f"{w.get('name')} matchConditions[{i}]", "webhook")
    return out


def yaml_docs(path: Path):
    for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
        if isinstance(doc, dict):
            yield doc


# ---------------------------------------------------------------------------
# Go sources: string literals

GO_STRING = r'"(?:[^"\\\n]|\\.)*"|`[^`]*`'


def go_string(lit: str) -> str:
    if lit.startswith("`"):
        return lit[1:-1]
    return json.loads(lit)  # Go's escapes in these files are JSON's


def go_fields(path: Path, label: str) -> list[dict]:
    """`Expression:`, `MessageExpression:`, and `ValueExpression:` fields
    whose values are whole literals (not built with `+` or Sprintf); a
    mutation's, in an `ApplyConfiguration` or `JSONPatch`, in its own
    environment."""
    text = path.read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r"\b(Expression|MessageExpression|ValueExpression):\s*(" + GO_STRING + r")\s*(,|\n|\})", text):
        line = text.count("\n", 0, m.start()) + 1
        types = {"Expression": "", "MessageExpression": "string", "ValueExpression": ""}
        within = re.search(r"(\w+)\{\s*$", text[:m.start()])
        env = "mutation" if within and within.group(1) in ("ApplyConfiguration", "JSONPatch") else "admission"
        out.append({"at": f"{label}:{line}", "env": env, "expr": go_string(m.group(2)), "type": types[m.group(1)]})
    return out


# ---------------------------------------------------------------------------
# cel-go's examples: `exprs` lists with their `// Output:` lines

GO_TYPES = {
    "cel.DynType": "dyn", "cel.StringType": "string", "cel.IntType": "int", "cel.UintType": "uint",
    "cel.BoolType": "bool", "cel.DoubleType": "double", "cel.TimestampType": "google.protobuf.Timestamp",
}


def go_type(t: str) -> str:
    t = t.strip()
    if t in GO_TYPES:
        return GO_TYPES[t]
    m = re.fullmatch(r'cel\.ObjectType\("([\w.]+)"\)', t)
    if m:
        return m.group(1)
    m = re.fullmatch(r"cel\.ListType\((.*)\)", t)
    if m:
        return f"list({go_type(m.group(1))})"
    m = re.fullmatch(r"cel\.MapType\(([^,]*),(.*)\)", t)
    if m:
        return f"map({go_type(m.group(1))}, {go_type(m.group(2))})"
    raise ValueError(t)


# Inputs of the examples that have them, as CEL literals.
EXAMPLE_BINDINGS = {
    "Example_cel_CommonErrors": {"m": "{'a': 1}", "l": "[10, 20]"},
    "Example_cel_Collections": {"order": "{'id': 'ord-123', 'customer': 'alice@example.com', 'tags': ['express', 'gift-wrapped'], 'items': [{'name': 'Laptop', 'category': 'electronics', 'price': 999, 'quantity': 1}, {'name': 'Cable', 'category': 'accessories', 'price': 29, 'quantity': 3}], 'status': 'pending'}"},
    "Example_cel_LogicAndConditions": {"user": "{'is_active': true, 'is_admin': false, 'age': 25, 'risk_score': 0.2}"},
    "Example_cel_StringsAndNumbers": {"user": "{'name': 'Alice', 'roles': ['admin', 'editor', 'viewer'], 'age': 30, 'score': 95.5}"},
    "Example_cel_TransformingData": {"order": "{'id': 'ord-123', 'customer': 'alice@example.com', 'customer_age': 30, 'tags': ['express', 'gift-wrapped'], 'items': [{'name': 'Laptop', 'category': 'electronics', 'price': 999, 'quantity': 1}, {'name': 'Cable', 'category': 'accessories', 'price': 29, 'quantity': 3}], 'status': 'pending'}"},
    "Example_cel_Macros": {"msg": "{'field': 'present', 'zero': 0}", "numbers": "[1, 2, 3, 4, 5]"},
    "Example_cel_Null": {"val": "null"},
}

# Outputs printed in Go's way that the plain reading below gets wrong.
EXAMPLE_OUTPUTS = {
    'b"hello"': "b'hello'",
    'bytes("hello")': "b'hello'",
    "null": "null",  # Go prints CEL's null as 0, the NullValue enum
    "type([1, 2, 3])": "list",
    'type({"a": 1})': "map",
    'dyn("anything")': "'anything'",
    'string(42)': "'42'",
    'string(true)': "'true'",
    'timestamp(1705314645)': "timestamp('2024-01-15T10:30:45Z')",
}


def go_output(text: str) -> str:
    """A value as `fmt.Printf("%v")` prints it, as a CEL literal, reading
    numbers, bools, lists, Go's times and durations, and strings."""
    text = text.strip()
    if text in ("true", "false"):
        return text
    if re.fullmatch(r"-?\d+", text) or re.fullmatch(r"-?\d+\.\d+(e[-+]?\d+)?", text):
        return text
    m = re.fullmatch(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d:\d\d) \+0000 UTC", text)
    if m:
        return f"timestamp('{m.group(1)}T{m.group(2)}Z')"
    if re.fullmatch(r"-?(\d+h)?(\d+m)?(\d+(\.\d+)?(s|ms|us|ns))?", text) and text not in ("", "-"):
        return f"duration('{text}')"
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1]
        parts, depth, cur = [], 0, ""
        for ch in inner:
            if ch == "," and depth == 0:
                parts.append(cur)
                cur = ""
                continue
            depth += ch == "["
            depth -= ch == "]"
            cur += ch
        if cur.strip():
            parts.append(cur)
        return "[" + ", ".join(go_output(p) for p in parts) + "]"
    return cel_string(text)


def cel_string(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


EXTENSIONS = {"ext.Strings()": "strings", "ext.Lists()": "lists", "ext.Sets()": "sets", "ext.Math()": "math", "ext.Encoders()": "encoders"}


def example_cases(path: Path, label: str) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    out = []
    for fm in re.finditer(r"^func (Example\w+)\(\) \{\n(.*?)^\}", text, re.S | re.M):
        name, body = fm.group(1), fm.group(2)
        lm = re.search(r"exprs := \[\]string\{(.*?)\n\t\}", body, re.S)
        if not lm:
            continue
        exprs = [go_string(s) for s in re.findall(GO_STRING, lm.group(1))]
        decls = [f"var;{v};{go_type(t)}" for v, t in re.findall(r'cel\.Variable\("(\w+)",\s*(cel\.[\w.]+(?:\([^()]*(?:\([^()]*\))?[^()]*\))?)\)', body)]
        exts = sorted({EXTENSIONS[e] for e in re.findall(r"ext\.\w+\(\)", body) if e in EXTENSIONS})
        outputs = {}
        om = re.search(r"// Output:\n(.*)", body, re.S)
        for ol in (om.group(1) if om else "").split("\n"):
            ol = ol.strip().removeprefix("// ")
            if " -> " in ol:
                e, v = ol.split(" -> ", 1)
                outputs[e] = v
        bindings = EXAMPLE_BINDINGS.get(name, {})
        uses_natives = "NativeTypes" in body or "Types(" in body or "Container(" in body
        for e in exprs:
            case = {"at": f"{label} {name}", "env": "cel-go", "expr": e, "decls": decls, "extensions": exts}
            v = outputs.get(e)
            if v is not None and not uses_natives and (bindings or not decls):
                if v.startswith("runtime error"):
                    case["expectError"] = True
                else:
                    case["expected"] = EXAMPLE_OUTPUTS.get(e, go_output(v))
                case["bindings"] = bindings
            out.append(case)
    return out


# cel-go's codelab (solution), transcribed: each exercise's expression,
# declarations, inputs, and expected value. Protobuf messages are out of
# Celvet's reach, so `request` is `dyn` and its exercises check only.
def codelab_cases(path: Path, label: str) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    found = [go_string(s) for s in re.findall(r"(?:compile\(env,|env\.Parse\()\s*(" + GO_STRING + ")", text)]
    shapes = [
        {"decls": [], "type": "string", "expected": "'Hello, World!'"},
        {"decls": ["var;request;dyn"], "type": "bool"},
        {"decls": ["var;request;dyn"], "type": "bool"},
        {"decls": ["var;request;dyn", "fun;contains;map_contains_key_value;member;bool;map(string, dyn);string;dyn"], "type": "bool"},
        {"decls": ["var;now;google.protobuf.Timestamp"], "type": "map(string, dyn)"},
        {"decls": ["var;jwt;map(string, dyn)", "var;now;google.protobuf.Timestamp"], "container": "google.rpc.context.AttributeContext"},
        {"decls": ["var;jwt;dyn"], "type": "bool", "bindings": {"jwt": "{'sub': 'serviceAccount:delegate@acme.co', 'aud': 'my-project', 'iss': 'auth.acme.com:12350', 'extra_claims': {'group1': ['admin@acme.co', 'analyst@acme.co'], 'labels': ['metadata', 'prod', 'pii'], 'groupN': ['forever@acme.co']}}"}, "expected": "true"},
        {"decls": ["var;x;int", "var;y;uint"], "type": "bool", "bindings": {"x": "4", "y": "2u"}, "expected": "true"},
    ]
    assert len(found) == len(shapes), (len(found), found)
    return [{"at": f"{label} exercise{i + 1}", "env": "cel-go", "expr": e, **s} for i, (e, s) in enumerate(zip(found, shapes))]


# ---------------------------------------------------------------------------
# cel-go's policies: each expression, in its config's environment

POLICY_TYPES = {"string": "string", "int": "int", "uint": "uint", "bool": "bool", "double": "double", "dyn": "dyn",
                "bytes": "bytes", "google.protobuf.Timestamp": "google.protobuf.Timestamp",
                "google.protobuf.Duration": "google.protobuf.Duration", "null_type": "null_type"}


def policy_type(t: dict) -> str:
    """A config's type: `type_name` and `params`, there or under `type`."""
    if isinstance(t.get("type"), dict):
        t = t["type"]
    name = t.get("type_name", "dyn")
    params = [policy_type(p) for p in t.get("params") or []]
    if name in ("list", "map"):
        return f"{name}({', '.join(params)})"
    return POLICY_TYPES.get(name, name)


def policy_cases(dirpath: Path, label: str) -> list[dict]:
    config = yaml.safe_load((dirpath / "config.yaml").read_text(encoding="utf-8")) if (dirpath / "config.yaml").exists() else {}
    config = config or {}
    decls = [f"var;{v['name']};{policy_type(v)}" for v in config.get("variables") or []]
    decls.append("var;variables;dyn")
    for f in config.get("functions") or []:
        for o in f.get("overloads") or []:
            target = o.get("target")
            params = ([policy_type(target)] if target else []) + [policy_type(a) for a in o.get("args") or []]
            decls.append(";".join(["fun", f["name"], o["id"], "member" if target else "global", policy_type(o.get("return") or {})] + params))
    exts = sorted(e["name"] for e in config.get("extensions") or [])
    policy = yaml.safe_load((dirpath / "policy.yaml").read_text(encoding="utf-8"))
    out = []

    def add(expr, where, type_=""):
        if isinstance(expr, str) and expr.strip():
            case = {"at": f"{label} {where}", "env": "cel-go", "expr": expr, "decls": decls, "extensions": exts, "type": type_}
            if config.get("container"):
                case["container"] = config["container"]
            out.append(case)

    def rule(r, where):
        for i, v in enumerate(r.get("variables") or []):
            add(v.get("expression"), f"{where}variables[{i}]")
        for i, m in enumerate(r.get("match") or []):
            add(m.get("condition"), f"{where}match[{i}].condition", "bool")
            add(m.get("output"), f"{where}match[{i}].output")
            if "rule" in m:
                rule(m["rule"], f"{where}match[{i}].rule.")

    if "rule" in policy:
        rule(policy["rule"], "")
    else:  # a ValidatingAdmissionPolicy, in cel-go's k8s policy dialect
        spec = policy.get("spec") or {}
        for i, v in enumerate(spec.get("variables") or []):
            add(v.get("expression"), f"variables[{i}]")
        for i, v in enumerate(spec.get("validations") or []):
            add(v.get("expression"), f"validations[{i}]", "bool")
            add(v.get("messageExpression"), f"validations[{i}].messageExpression", "string")
    return out


# ---------------------------------------------------------------------------
# cel-spec: `expression // result` lines in its examples


# Results the spec gives in words, as CEL literals.
SPEC_RESULTS = {
    'duration("1h30m")': "duration('1h30m')",
    'duration("0")': "duration('0s')",
    'duration("-1.5h")': "duration('-90m')",
    'dyn(123)': "123",
    'dyn("hello")': "'hello'",
    'timestamp(0)': "timestamp('1970-01-01T00:00:00Z')",
    'timestamp(1693078740)': "timestamp('2023-08-26T19:39:00Z')",
}


def spec_lines(path: Path, label: str, env: str, exts: list[str], strings: bool) -> list[dict]:
    out = []
    inside = fence = False  # in a code block; in one of CEL
    pending = ""
    lines = path.read_text(encoding="utf-8").split("\n")
    for n, line in enumerate(lines, 1):
        if line.startswith("```"):
            inside = not inside
            fence = inside and line.strip() in ("```", "```cel")
            continue
        if not fence or line.lstrip().startswith("//"):
            continue
        m = re.fullmatch(r"(.*?\S)\s+//\s*(.*\S)\s*", line)
        if not m:
            pending = line.strip()
            continue
        expr, result = m.group(1), m.group(2)
        if line[:1].isspace() and pending:  # the end of an expression the line before began
            expr = f"{pending} {expr.strip()}"
        pending = ""
        result = SPEC_RESULTS.get(expr, re.sub(r" \([^()]*\)$", "", result))  # `1 (Monday)`
        case = {"at": f"{label}:{n}", "env": env, "expr": expr, "decls": [], "extensions": exts}
        if result == "error":
            case["expectError"] = True
        else:
            case["expected"] = cel_string(result) if strings else result
        out.append(case)
    return out


# ---------------------------------------------------------------------------


def compact(entry: dict) -> dict:
    """The entry without fields that have their defaults."""
    return {k: v for k, v in entry.items() if v not in ("", [], {}, False) or k == "expected"}


def write(name: str, data: dict):
    """As JSON, one schema or case a line."""
    OUT.mkdir(parents=True, exist_ok=True)
    dump = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    parts = []
    for key, value in data.items():
        if isinstance(value, list):
            rows = ",\n".join("  " + dump(compact(e)) for e in value)
            parts.append(f' "{key}": [\n{rows}\n ]')
        else:
            parts.append(f' "{key}": {json.dumps(value, ensure_ascii=False)}')
    (OUT / f"{name}.json").write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")
    n_rules = sum(len(s["rules"]) for s in data.get("schemas", []))
    print(f"{name}: {len(data.get('schemas', []))} schemas, {n_rules} rules, {len(data.get('cases', []))} cases")


def main(dl: Path):
    # Gateway API
    schemas, cases = Schemas(), []
    seen = set()
    for tag in SOURCES["gateway-api"]["releases"]:
        for channel in ("standard", "experimental"):
            for doc in yaml_docs(dl / "gateway-api" / f"{tag}-{channel}.yaml"):
                if doc.get("kind") == "CustomResourceDefinition":
                    schemas.crd(doc, f"{tag} {channel}")
                else:
                    for c in admission_cases(doc, f"{tag} {channel} {doc.get('kind')} {doc.get('metadata', {}).get('name')}"):
                        if c["expr"] not in seen:
                            seen.add(c["expr"])
                            cases.append(c)
    write("gateway-api", {"source": SOURCES["gateway-api"], "skippedRules": schemas.skipped, "schemas": schemas.list(), "cases": cases})

    # Kubernetes
    schemas, cases = Schemas(), []
    for f in SOURCES["kubernetes"]["files"]:
        path = dl / "kubernetes" / f.replace("/", "_")
        label = f.rsplit("/", 1)[-1]
        if f.endswith(".go"):
            cases += go_fields(path, label)
            continue
        for doc in yaml_docs(path):
            if doc.get("kind") == "CustomResourceDefinition":
                schemas.crd(doc, label)
            else:
                cases += admission_cases(doc, f"{label} {doc.get('kind')}")
    write("kubernetes", {"source": SOURCES["kubernetes"], "skippedRules": schemas.skipped, "schemas": schemas.list(), "cases": cases})

    # cel-go
    cases = []
    for path in sorted((dl / "cel-go" / "examples").glob("*_test.go")):
        cases += example_cases(path, f"examples/{path.name}")
    cases += codelab_cases(dl / "cel-go" / "codelab" / "solution" / "codelab.go", "codelab/solution/codelab.go")
    for d in sorted((dl / "cel-go" / "policy" / "testdata").iterdir()):
        if (d / "policy.yaml").exists():
            cases += policy_cases(d, f"policy/testdata/{d.name}")
    write("cel-go", {"source": SOURCES["cel-go"], "cases": cases})

    # cel-spec
    cases = spec_lines(ROOT / "vendor" / "cel-spec" / "doc" / "langdef.md", "doc/langdef.md", "cel-spec", [], False)
    cases += spec_lines(dl / "cel-spec" / "doc" / "extensions" / "strings.md", "doc/extensions/strings.md", "cel-spec", ["strings"], True)
    write("cel-spec", {"source": SOURCES["cel-spec"], "cases": cases})


if __name__ == "__main__":
    main(Path(sys.argv[1]))
