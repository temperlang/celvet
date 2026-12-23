# /// script
# requires-python = ">=3.11"
# ///
"""Converts the CEL conformance suite (vendor/cel-conformance, at the commit
its SOURCE file names) from textproto to JSON, one file per suite, in
tests/conformance/.

    uv run scripts/conformance_json.py

Standard library only: a small reader for the textproto subset the suite
uses, rather than the protobuf package.

Each case gets its expression and options, its bindings, and what it
expects, with values written as CEL expressions (literals, plus
`double("NaN")` and the like where CEL has no literal), so the harness
reads them with Celvet's own parser and compares values exactly:

    {"name": "section/test", "expr": "1 + 2", "macros": true,
     "container": "", "bindings": {"x": "[1, 2u]"},
     "decls": ["var;x;list(dyn)"], "check": "both", "type": "int",
     "expect": {"value": "3"}}

`decls` are the case's declarations for the type checker (its
`type_env`), each a string of fields split by `;`, with types in CEL's
type syntax: `var;name;type` for a variable, and
`fun;name;overload id;global or member;result type;parameter types...`
for an overload. `check` says how the case runs: `both`, checked and
unchecked; `unchecked` only (`disable_check`); or `checked` only
(`check_only`, or no expected value), checking without evaluating.
`type` is the checker's expected result type (`deduced_type`), or empty.

`expect` is `{"value": ...}` or `{"error": [messages]}` (the harness
checks only that the result is an error, since the messages are each
implementation's own). A case Celvet can't run yet, or won't, has a
`skip` with the reason, found here from the case's contents
(`skip_reason`) or listed by hand in tests/conformance/skips.toml.
"""

import datetime
import json
import math
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "vendor" / "cel-conformance" / "tests" / "simple" / "testdata"
OUT = ROOT / "tests" / "conformance"

# Suites of extensions Celvet doesn't have yet (docs/plan.md, phase 4).
EXTENSIONS = {
    # macros2 is cel-go's two-variable comprehensions extension.
    "bindings_ext", "block_ext", "macros2", "encoders_ext", "lists_ext", "math_ext", "network_ext",
    "optionals", "proto2_ext", "regex_ext", "sets_ext", "string_ext",
}
REASONS = {
    "extension": "extension library: phase 4",
    "proto": "protobuf messages: out of scope",
    "optional": "optional types: phase 4",
    "unknown": "unknowns: phase 3",
}

TIME_TYPES = ("google.protobuf.Timestamp", "google.protobuf.Duration")


# ---------------------------------------------------------------- textproto

class Message:
    """A parsed textproto message: its fields in order, repeated ones
    appearing once per value."""

    def __init__(self) -> None:
        self.fields: list[tuple[str, object]] = []

    def get(self, name: str, default: object = None) -> object:
        for key, value in self.fields:
            if key == name:
                return value
        return default

    def all(self, name: str) -> list[object]:
        return [value for key, value in self.fields if key == name]

    def has(self, name: str) -> bool:
        return any(key == name for key, _ in self.fields)


TOKEN = re.compile(r"""
    (?P<space>\s+|\#[^\n]*)
  | (?P<string>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')
  | (?P<ext>\[[^\]]*\])
  | (?P<word>[-+]?[A-Za-z0-9_.]+(?:(?<=[eE])[-+][0-9]+)?)
  | (?P<punct>[{}<>:\[\],;])
""", re.X)

ESCAPES = {"a": 7, "b": 8, "f": 12, "n": 10, "r": 13, "t": 9, "v": 11,
           "\\": 92, "'": 39, '"': 34, "?": 63}


def unescape(body: str) -> bytes:
    """A textproto string's bytes (C-style escapes)."""
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i]
        if c != "\\":
            out += c.encode()
            i += 1
            continue
        e = body[i + 1]
        if e in ESCAPES:
            out.append(ESCAPES[e])
            i += 2
        elif e in "xX":
            m = re.match(r"[0-9A-Fa-f]{1,2}", body[i + 2:])
            out.append(int(m.group(), 16))
            i += 2 + len(m.group())
        elif e in "01234567":
            m = re.match(r"[0-7]{1,3}", body[i + 1:])
            out.append(int(m.group(), 8))
            i += 1 + len(m.group())
        elif e == "u":
            out += chr(int(body[i + 2:i + 6], 16)).encode()
            i += 6
        elif e == "U":
            out += chr(int(body[i + 2:i + 10], 16)).encode()
            i += 10
        else:
            raise ValueError(f"bad escape \\{e}")
    return bytes(out)


def tokens(text: str) -> list[tuple[str, str]]:
    out = []
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"textproto: can't read at {text[pos:pos + 30]!r}")
        pos = m.end()
        if m.lastgroup != "space":
            out.append((m.lastgroup, m.group()))
    return out


class Reader:
    def __init__(self, text: str) -> None:
        self.toks = tokens(text)
        self.i = 0

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> tuple[str, str]:
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def message(self, close: str | None) -> Message:
        msg = Message()
        while True:
            tok = self.peek()
            if tok is None:
                if close is None:
                    return msg
                raise ValueError("textproto: unclosed message")
            if tok[1] == close:
                self.take()
                return msg
            if tok[1] in (",", ";"):
                self.take()
                continue
            kind, name = self.take()
            if kind == "ext":
                name = name[1:-1].strip()
            if self.peek()[1] == ":":
                self.take()
            for value in self.values():
                msg.fields.append((name, value))

    def values(self) -> list[object]:
        tok = self.peek()
        if tok[1] == "[":
            self.take()
            out = []
            while self.peek()[1] != "]":
                if self.peek()[1] == ",":
                    self.take()
                    continue
                out.extend(self.values())
            self.take()
            return out
        if tok[1] in ("{", "<"):
            self.take()
            return [self.message("}" if tok[1] == "{" else ">")]
        if tok[0] == "string":
            data = b""
            while self.peek() is not None and self.peek()[0] == "string":
                data += unescape(self.take()[1][1:-1])
            return [data]
        return [self.take()[1]]


def read_textproto(path: Path) -> Message:
    return Reader(path.read_text(encoding="utf-8")).message(None)


# ---------------------------------------------------------- CEL literals

class Unsupported(Exception):
    """A value Celvet can't express: the reason's key in REASONS."""


def cel_string(s: str) -> str:
    out = ['"']
    for ch in s:
        cp = ord(ch)
        if ch == '"' or ch == "\\":
            out.append("\\" + ch)
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif cp < 0x20 or cp == 0x7F:
            out.append(f"\\u{cp:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def cel_bytes(data: bytes) -> str:
    out = ['b"']
    for b in data:
        if b in (0x22, 0x5C):
            out.append("\\" + chr(b))
        elif 0x20 <= b < 0x7F:
            out.append(chr(b))
        else:
            out.append(f"\\x{b:02x}")
    out.append('"')
    return "".join(out)


def cel_double(text: str) -> str:
    x = float(text)
    if math.isnan(x):
        return 'double("NaN")'
    if math.isinf(x):
        return 'double("Infinity")' if x > 0 else 'double("-Infinity")'
    r = repr(x)
    return r if re.search(r"[.e]", r) else r + ".0"


def cel_value(v: Message) -> str:
    """A cel.expr.Value as a CEL expression giving that value."""
    (kind, val), = v.fields or [("list_value", Message())]
    if kind == "null_value":
        return "null"
    if kind == "bool_value":
        return val
    if kind == "int64_value":
        return str(int(val))
    if kind == "uint64_value":
        return f"{int(val)}u"
    if kind == "double_value":
        return cel_double(val)
    if kind == "string_value":
        return cel_string(val.decode("utf-8"))
    if kind == "bytes_value":
        return cel_bytes(val)
    if kind == "list_value":
        return "[" + ", ".join(cel_value(x) for x in val.all("values")) + "]"
    if kind == "map_value":
        entries = [f"{cel_value(e.get('key'))}: {cel_value(e.get('value'))}" for e in val.all("entries")]
        return "{" + ", ".join(entries) + "}"
    if kind == "type_value":
        name = val.decode()
        if "." in name and name not in TIME_TYPES:
            raise Unsupported("proto")
        return name
    if kind == "object_value":
        return cel_time(val)
    if kind == "enum_value":
        raise Unsupported("proto")
    raise ValueError(f"unknown value kind {kind}")


def cel_time(v: Message) -> str:
    """A google.protobuf.Timestamp or Duration message as CEL text."""
    (name, msg), = v.fields
    seconds, nanos = int(msg.get("seconds", "0")), int(msg.get("nanos", "0"))
    if name == "type.googleapis.com/google.protobuf.Duration":
        sign = "-" if seconds < 0 or nanos < 0 else ""
        frac = f".{abs(nanos):09d}".rstrip("0") if nanos else ""
        return f'duration("{sign}{abs(seconds)}{frac}s")'
    if name == "type.googleapis.com/google.protobuf.Timestamp":
        t = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=seconds)
        frac = f".{nanos:09d}".rstrip("0") if nanos else ""
        return (f'timestamp("{t.year:04d}-{t.month:02d}-{t.day:02d}'
                f'T{t.hour:02d}:{t.minute:02d}:{t.second:02d}{frac}Z")')
    raise Unsupported("proto")


# ---------------------------------------------------------- CEL types

PRIMITIVES = {"BOOL": "bool", "INT64": "int", "UINT64": "uint", "DOUBLE": "double",
              "STRING": "string", "BYTES": "bytes"}


def cel_type(t: Message) -> str:
    """A cel.expr.Type in CEL's type syntax: `map(string, list(int))`."""
    if not t.fields:
        return "dyn"
    (kind, val), = t.fields
    if kind == "dyn":
        return "dyn"
    if kind == "null":
        return "null_type"
    if kind == "primitive":
        return PRIMITIVES[val]
    if kind == "list_type":
        return f"list({cel_type(val.get('elem_type'))})"
    if kind == "map_type":
        return f"map({cel_type(val.get('key_type'))}, {cel_type(val.get('value_type'))})"
    if kind == "type":
        return f"type({cel_type(val)})" if val.fields else "type"
    if kind == "type_param":
        return val.decode()
    if kind == "abstract_type":
        params = [cel_type(x) for x in val.all("parameter_types")]
        name = val.get("name").decode()
        return f"{name}({', '.join(params)})" if params else name
    if kind == "well_known" and val in ("TIMESTAMP", "DURATION"):
        return f"google.protobuf.{val.capitalize()}"
    if kind == "message_type" and val.decode() in TIME_TYPES:
        return val.decode()
    if kind in ("message_type", "wrapper", "well_known"):
        raise Unsupported("proto")
    raise ValueError(f"unknown type kind {kind}")


def cel_decls(env: Message) -> list[str]:
    """A cel.expr.Decl as the harness's declaration strings."""
    name = env.get("name").decode()
    if env.has("ident"):
        return [f"var;{name};{cel_type(env.get('ident').get('type'))}"]
    out = []
    for o in env.get("function").all("overloads"):
        member = "member" if o.get("is_instance_function") == "true" else "global"
        params = [cel_type(x) for x in o.all("params")]
        out.append(";".join(["fun", name, o.get("overload_id").decode(), member,
                             cel_type(o.get("result_type"))] + params))
    return out


# ---------------------------------------------------------------- skips

PROTO_EXPR = re.compile(
    r"\bTestAllTypes\b|\bNestedTestAllTypes\b|\bGlobalEnum\b|\bNestedEnum\b"
    r"|google\.protobuf\.(?!(?:Timestamp|Duration)\b)"
    r"|\bproto[23]?\.|\.Value\{|\b[A-Z]\w*\s*\{")
OPTIONAL_EXPR = re.compile(r"\boptional\.|\[\?|\.\?")


def skip_reason(suite: str, test: Message) -> str | None:
    """Why Celvet can't run a case yet, from its contents, or None."""
    if suite in EXTENSIONS:
        return "extension"
    if test.has("unknown") or test.has("any_unknowns"):
        return "unknown"
    expr = test.get("expr", b"").decode()
    container = test.get("container", b"").decode()
    if PROTO_EXPR.search(expr) or "proto" in container:
        return "proto"
    if OPTIONAL_EXPR.search(expr):
        return "optional"
    return None


# ---------------------------------------------------------------- cases

def convert_case(suite: str, section: str, test: Message, manual: dict[str, str]) -> dict:
    name = f"{section}/{test.get('name', b'').decode()}"
    case: dict = {
        "name": name,
        "expr": test.get("expr", b"").decode("utf-8"),
        "macros": test.get("disable_macros") != "true",
        "container": test.get("container", b"").decode(),
        "bindings": {},
        "decls": [],
        "check": "unchecked" if test.get("disable_check") == "true" else "both",
        "type": "",
    }
    if test.get("check_only") == "true":
        case["check"] = "checked"
    reason = skip_reason(suite, test)
    try:
        for env in test.all("type_env"):
            case["decls"] += cel_decls(env)
        typed = test.get("typed_result")
        if typed and typed.has("deduced_type"):
            case["type"] = cel_type(typed.get("deduced_type"))
        for binding in test.all("bindings"):
            value = binding.get("value")
            if value.has("value"):
                case["bindings"][binding.get("key").decode()] = cel_value(value.get("value"))
            elif value.has("error"):
                errors = value.get("error")
                case["bindings"][binding.get("key").decode()] = {
                    "error": [e.get("message", b"").decode() for e in errors.all("errors")]}
            else:
                raise Unsupported("unknown")
        if test.has("value"):
            case["expect"] = {"value": cel_value(test.get("value"))}
        elif test.has("typed_result"):
            result = test.get("typed_result").get("result")
            case["expect"] = {"value": cel_value(result)} if result else {"check": True}
        elif test.has("eval_error"):
            case["expect"] = {"error": [e.get("message", b"").decode()
                                        for e in test.get("eval_error").all("errors")]}
        elif test.has("any_eval_errors"):
            case["expect"] = {"error": []}
        elif test.has("unknown") or test.has("any_unknowns"):
            case["expect"] = {"unknown": True}
        else:
            # No matcher means the result is `true`.
            case["expect"] = {"value": "true"}
    except Unsupported as e:
        reason = reason or e.args[0]
    if "expect" in case and "check" in case["expect"]:
        case["check"] = "checked"
    if reason:
        case["skip"] = REASONS[reason]
    elif f"{suite}/{name}" in manual:
        case["skip"] = manual[f"{suite}/{name}"]
    return case


def main() -> None:
    manual: dict[str, str] = {}
    skips_file = OUT / "skips.toml"
    if skips_file.exists():
        for suite, entries in tomllib.loads(skips_file.read_text()).items():
            for name, reason in entries.items():
                manual[f"{suite}/{name}"] = reason
    used = set()
    OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(SOURCE.glob("*.textproto")):
        suite = path.stem
        file = read_textproto(path)
        cases = []
        for section in file.all("section"):
            section_name = section.get("name", b"").decode()
            for test in section.all("test"):
                case = convert_case(suite, section_name, test, manual)
                if f"{suite}/{case['name']}" in manual:
                    used.add(f"{suite}/{case['name']}")
                cases.append(case)
        data = {
            "suite": suite,
            "description": file.get("description", b"").decode(),
            "source": f"vendor/cel-conformance/tests/simple/testdata/{path.name}",
            "cases": cases,
        }
        text = json.dumps(data, indent=1, ensure_ascii=False) + "\n"
        (OUT / f"{suite}.json").write_text(text, encoding="utf-8")
    stale = sorted(set(manual) - used)
    if stale:
        raise SystemExit(f"skips.toml names cases that don't exist: {stale}")


if __name__ == "__main__":
    main()
