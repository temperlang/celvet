# /// script
# requires-python = ">=3.11"
# ///
"""Builds Celvet's site into `site/build/`.

    npm ci --prefix site
    temper build -b js
    uv run site/build.py
    python3 -m http.server --bind 127.0.0.1 -d site/build

The page is static: everything on it is built into `index.html` here, and
its small script only switches the language tabs and runs the playground.
Type-checks those scripts with TypeScript first (`--no-check` skips that,
for a quick look).

Nothing Celvet gives on the page is typed by hand. The build runs it, or
takes it from what CI checks every language prints, so the page can't
say what Celvet doesn't do:

- The opening shows the `snippet: policy` part of each language's tour
  in `demos/tour/`, and the decisions it prints, from
  `demos/tour/expected.txt`, which CI checks every language's tour
  prints. "Try it" shows each tour's `snippet: run` part.
- The playground runs Celvet's JavaScript build in the page
  (`playground.js`). The build runs the same code in Node
  (`playground-node.mjs`) against the built `lib/`, for each of the
  Python tour's `run(...)` calls without an environment, or with
  `extended`, every extension, as the playground has them, and each request
  it checks against the policy, with the tour's variables written as
  JSON, and fails unless what it gives, written as the tour writes it,
  is exactly that line of `expected.txt`. Its examples must be among
  those, and what it shows before any edit is from that run.
- The conformance counts come from the converted suite in
  `tests/conformance/`, where every case not skipped runs on every
  backend, and how to build each language's tour from
  `demos/README.md`'s table.

A snippet is the lines between a comment `snippet: NAME` and a comment
`end snippet`, each alone on its line, dedented. The build fails if one
is missing, or if the page has a slot left unfilled.
"""

import ast
import difflib
import gzip
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = SITE / "build"
TOUR = ROOT / "demos" / "tour"
JS = ROOT / "temper.out" / "js"
REPO = "https://github.com/temperlang/celvet"

# Each language's tour, in the site's (alphabetical) order: name, id, its
# folder in demos/tour/, the tour, its line comment, and the file naming
# the generated library as a dependency.
LANGUAGES = [
    ("C++", "cpp", "cpp", "tour.cpp", "//", "CMakeLists.txt"),
    ("C#", "cs", "csharp", "Program.cs", "//", "Tour.csproj"),
    ("Java", "java", "java", "src/main/java/Tour.java", "//", "build.gradle.kts"),
    ("JavaScript", "js", "js", "tour.js", "//", "package.json"),
    ("Lua", "lua", "lua", "tour.lua", "--", "paths.lua"),
    ("Python", "py", "py", "tour.py", "#", "pyproject.toml"),
    ("Rust", "rs", "rust", "src/main.rs", "//", "Cargo.toml"),
]
DEFAULT_LANGUAGE = "py"

# The playground's examples, each a tour expression the build checks:
# its label, and its source, with the tour's variables; or, for the
# policy, the label of a request the tour checks.
CHIPS = [
    ("policy", "PUT /docs/alice-notes by alice"),
    ("policy", "PUT /docs/plan by alice"),
    ("strings", "name + ' Lovelace'"),
    ("numbers", "age == 36.0 && 36u == age"),
    ("types", "[type(age), type(score), type(manager)]"),
    ("maps", "{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}"),
    ("overflow", "9223372036854775807 + 1"),
    ("absorbed", "langs['de'] == 'gut' || age > 30"),
    ("has", "has(langs.fr) && !has(langs.de)"),
    ("macros", "[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)"),
    ("RE2", "name.matches('(?i)^ADA$')"),
    ("extensions", "tags.join(' & ').upperAscii()"),
    ("syntax", "age +"),
]
PLAY_FIRST = CHIPS[0][1]

# Why a conformance case is skipped, as tests/conformance's JSON gives
# it, and what the page says of it, in the page's order.
SKIPS = {
    "protobuf messages: out of scope": "need protobuf messages, which Celvet leaves out on purpose",
    "IANA time zones: not yet": "use IANA time-zone names, such as <code>US/Central</code>, which need a zone database",
    "C# std/regex sets ranging from '-': not yet": "meet a known bug in Temper&#8217;s regular expressions on C#",
}

# The library's entry points, by the import map's names, from which the
# build copies every module they import.
IMPORTS = {
    "celvet": "celvet/index.js",
    "@temperlang/core": "temper-core/index.js",
    "@temperlang/std/json": "std/json.js",
    "@temperlang/std/regex": "std/regex.js",
    "temper-regex-parser/re2": "temper-regex-parser/re2.js",
    "temper-regex-parser/shared": "temper-regex-parser/shared.js",
}
ENTRIES = ["celvet"]


def esc(text):
    return html.escape(text, quote=True)


def rel(path):
    return path.relative_to(ROOT).as_posix()


def snippets(path, comment):
    """Every snippet in a file, by name: each of its blocks, dedented,
    joined by a blank line, in order."""
    found = {}
    name = None
    block = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text.startswith(f"{comment} snippet: "):
            if name is not None:
                raise SystemExit(f"{rel(path)}: snippet {text!r} starts inside snippet {name!r}.")
            name, block = text.removeprefix(f"{comment} snippet: "), []
        elif text == f"{comment} end snippet":
            if name is None:
                raise SystemExit(f"{rel(path)}: `{comment} end snippet` outside a snippet.")
            found.setdefault(name, []).append(textwrap.dedent("\n".join(block)).strip("\n"))
            name = None
        elif name is not None:
            block.append(line)
    if name is not None:
        raise SystemExit(f"{rel(path)}: snippet {name!r} has no `{comment} end snippet`.")
    # One blank line at most, where Python's style puts two.
    return {name: re.sub(r"\n{3,}", "\n\n", "\n\n".join(blocks)) + "\n" for name, blocks in found.items()}


def snippet(path, name, comment):
    found = snippets(path, comment)
    if name not in found:
        raise SystemExit(f"{rel(path)} needs a `{comment} snippet: {name}` block.")
    return found[name]


# A small highlighter, after the one on Argmas's site, run here so the
# page needs no script for it.
KEYWORDS = set(
    (
        "and as auto bool break case catch class const continue def do double else elif end except export "
        "false final fn for foreach from function if impl import in include instanceof int let local match mut "
        "new None nil not null of or orelse panic private public return self static string struct switch then "
        "this throw true True False try type typename use using var void while Some Ok Err"
    ).split()
)


def highlight(source, comment):
    """Source as HTML, with comments, strings, numbers, keywords, and
    type-like names in spans."""
    comment_pattern = {"#": r"#[^\n]*", "--": r"--[^\n]*"}.get(comment, r"//[^\n]*|/\*[\s\S]*?\*/")
    token = re.compile(
        rf"({comment_pattern})|"
        r'(R"\([\s\S]*?\)"|@"(?:[^"]|"")*"|"""[\s\S]*?"""|\[\[[\s\S]*?\]\]|"(?:[^"\\\n]|\\.|\\\n)*"|'
        r"'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`)|"
        r"\b(\d+(?:\.\d+)?)\b|([A-Za-z_]\w*)"
    )
    out = []
    last = 0
    for m in token.finditer(source):
        out.append(esc(source[last : m.start()]))
        text, is_comment, is_string, is_number, word = m[0], m[1], m[2], m[3], m[4]
        if is_comment:
            cls = "comment"
        elif is_string:
            cls = "string"
        elif is_number:
            cls = "number"
        elif word in KEYWORDS:
            cls = "keyword"
        elif re.match(r"[A-Z][a-z]", word):
            cls = "type"
        else:
            cls = None
        out.append(f'<span class="tok-{cls}">{esc(text)}</span>' if cls else esc(text))
        last = m.end()
    out.append(esc(source[last:]))
    return "".join(out)


def code_block(source, comment, label):
    return f'<pre class="source" tabindex="0" aria-label="{esc(label)}"><code>{highlight(source, comment)}</code></pre>'


def tabs(group, labels):
    out = ['<div class="tabs" role="tablist" aria-label="Language">']
    for name, id in labels:
        on = id == DEFAULT_LANGUAGE
        out.append(
            f'<button type="button" role="tab" id="tab-{group}-{id}" data-lang="{id}" aria-controls="panel-{group}-{id}" '
            f'aria-selected="{str(on).lower()}" tabindex="{0 if on else -1}">{esc(name)}</button>'
        )
    out.append("</div>")
    return "".join(out)


def panel(group, id, body):
    hidden = "" if id == DEFAULT_LANGUAGE else " hidden"
    return f'<div class="lang-panel" role="tabpanel" id="panel-{group}-{id}" aria-labelledby="tab-{group}-{id}"{hidden}>{body}</div>'


def lang_code(name):
    """Tabs with each language's snippet `name`, from its tour."""
    out = [tabs(name, [(n, id) for n, id, *_ in LANGUAGES])]
    for lang, id, folder, tour, comment, _ in LANGUAGES:
        source = snippet(TOUR / folder / tour, name, comment)
        link = f'<a href="{REPO}/blob/main/demos/tour/{folder}/{tour}"><code>demos/tour/{folder}/{tour}</code></a>'
        out.append(panel(name, id, code_block(source, comment, f"{lang}, from the tour") + f'<p class="run">From {link}</p>'))
    return "".join(out)


# The tour's cases, and the playground's runs checked against them.


class Tour:
    """What the Python tour evaluates, read from its source: each
    `run(source, vars)` call with the variables as plain data, the policy's
    source, and the requests it checks. Celvet's constructors read as the
    data they're made from, and an instance of one of the tour's
    dataclasses as a map of the fields it has (not None), as its `to_cel`
    makes it."""

    def __init__(self, path):
        self.path = path
        self.names = {}
        self.records = {}
        self.runs = []
        self.with_env = 0
        self.policy = None
        self.requests = None
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.ClassDef):
                fields = [s.target.id for s in node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
                self.records[node.name] = fields
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if not isinstance(target, ast.Name):
                    continue
                if target.id == "policy":
                    self.policy = self.data(node.value.args[0])
                elif target.id == "requests":
                    self.requests = self.data(node.value)
                else:
                    try:
                        self.names[target.id] = self.data(node.value)
                    except ValueError:
                        pass
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
                call = node.value
                if isinstance(call.func, ast.Name) and call.func.id == "run":
                    # `extended`, every extension, is the playground's environment.
                    extended = len(call.args) == 3 and isinstance(call.args[2], ast.Name) and call.args[2].id == "extended"
                    if len(call.args) > 2 and not extended:
                        self.with_env += 1
                    else:
                        self.runs.append((self.data(call.args[0]), self.data(call.args[1])))
        if self.policy is None or self.requests is None:
            raise SystemExit(f"{rel(path)} has no `policy = CelProgram.compile(...)` or `requests = [...]`.")

    def data(self, node):
        """A literal, with names of earlier literals, Celvet's constructors
        as what they're made from, and records as maps."""
        match node:
            case ast.Constant():
                return node.value
            case ast.Name(id="cel_null"):
                return None
            case ast.Name() if node.id in self.names:
                return self.names[node.id]
            case ast.List():
                return [self.data(item) for item in node.elts]
            case ast.Dict():
                return {self.data(k): self.data(v) for k, v in zip(node.keys, node.values, strict=True)}
            case ast.Call(func=ast.Name(id=name), args=[arg], keywords=[]) if name in CONSTRUCTORS:
                return self.data(arg)
            case ast.Call(func=ast.Name(id=name)) if name in self.records:
                fields = self.records[name]
                given = dict(zip(fields, node.args)) | {k.arg: k.value for k in node.keywords}
                values = {field: self.data(given[field]) for field in fields if field in given}
                return {field: value for field, value in values.items() if value is not None}
        raise ValueError(ast.dump(node))


# The Python tour's constructors of CEL values, each from one argument.
CONSTRUCTORS = {"CelBool", "CelDouble", "CelInt", "CelString", "cel_string_list", "cel_string_map"}


def transcript():
    """expected.txt's lines after each `> ` line, by source, and the
    policy's decisions, by request."""
    lines = (TOUR / "expected.txt").read_text(encoding="utf-8").splitlines()
    results = {}
    for i, line in enumerate(lines):
        if line.startswith("> "):
            results.setdefault(line[2:], lines[i + 1])
    decisions = {}
    for line in lines:
        m = re.fullmatch(r"([A-Z]+ /\S* by \w+): (.*)", line)
        if m:
            decisions[m[1]] = m[2]
    return results, decisions


def request_label(request):
    """A request as the tour labels it."""
    user = request.get("user")
    return f"{request['method']} {request['path']} by {user['name'] if user else 'nobody'}"


def as_tour(result):
    """What the playground gave, as the tour prints it."""
    if result["ok"]:
        return result["text"]
    if result["kind"] == "syntax":
        return f"syntax error at {result['offset']}: {result['message']}"
    return f"error: {result['message']}"


def as_decision(result):
    """What the playground gave for the policy, as the tour's decision:
    fail closed, so anything but true denies."""
    if result["ok"]:
        return "allow" if result["text"] == "true" else "deny"
    return f"deny ({result['message']})"


def bindings_text(vars):
    return json.dumps(vars, indent=2, ensure_ascii=False) + "\n"


def runs_from(tour):
    """The playground's runs: each tour expression, then the policy with
    each request; each with its check against the transcript."""
    results, decisions = transcript()
    runs = []
    for source, vars in tour.runs:
        if source not in results:
            raise SystemExit(f"expected.txt has no `> {source}`.")
        runs.append({"source": source, "bindings": bindings_text(vars), "expected": results[source], "show": as_tour})
    for request in tour.requests:
        label = request_label(request)
        if label not in decisions:
            raise SystemExit(f"expected.txt has no decision for {label!r}.")
        runs.append(
            {
                "source": tour.policy,
                "bindings": bindings_text({"request": request}),
                "expected": decisions[label],
                "show": as_decision,
                "label": label,
            }
        )
    return runs


def run_playground(runs):
    """Runs the built page's playground code in Node, as the page does."""
    try:
        run = subprocess.run(
            ["node", str(SITE / "playground-node.mjs"), str(OUT)],
            input=json.dumps([{"source": r["source"], "bindings": r["bindings"]} for r in runs]),
            capture_output=True,
            encoding="utf-8",
        )
    except FileNotFoundError:
        raise SystemExit("The build needs Node (24 or later), to run the playground's code.")
    if run.returncode:
        raise SystemExit(f"The playground's code doesn't run as the page runs it:\n{run.stderr}")
    return json.loads(run.stdout)


def check_playground(runs, found):
    """Fails unless each run, as the tour writes it, is what every
    language's tour prints."""
    for run, result in zip(runs, found, strict=True):
        actual = run["show"](result)
        if actual != run["expected"]:
            what = run.get("label") or run["source"]
            diff = difflib.unified_diff([run["expected"] + "\n"], [actual + "\n"], "expected.txt", "the playground")
            raise SystemExit(f"The playground gives otherwise for {what}:\n{''.join(diff)}")


def result_html(source, result):
    """The playground's result, as app.js shows it."""
    if result["ok"]:
        body = f'<span class="value">{esc(result["text"])}</span>'
    elif result["kind"] == "syntax":
        at = line_at(source, result["offset"])
        body = (
            f'<span class="stderr">syntax error at {result["offset"]}: {esc(result["message"])}\n</span>'
            f"  {esc(at['text'])}\n"
            f'<span class="caret">  {" " * at["column"]}^</span>'
        )
    else:
        body = f'<span class="stderr">error: {esc(result["message"])}</span>'
    return f'<pre class="term result" tabindex="0" aria-label="The result">{body}</pre>'


def line_at(source, offset):
    """As playground.js's lineAt: the line an offset in code points falls
    on, and its column there."""
    start = source.rfind("\n", 0, offset) + 1
    end = source.find("\n", offset)
    return {"text": source[start : end if end >= 0 else len(source)], "column": offset - start}


def result_type(result):
    return result["type"] if result["ok"] else ""


def play_parts(runs, found):
    """The playground before any edit: the examples, each with its
    variables, and the first one's source, variables, and result."""
    by_chip = {}
    for run, result in zip(runs, found):
        by_chip[run.get("label") or run["source"]] = (run, result)
    variables = {}
    chips = []
    ids = {}
    for kind, key in CHIPS:
        if key not in by_chip:
            raise SystemExit(f"The example {key!r} isn't one of the tour's runs the build checks.")
        run, _ = by_chip[key]
        vars_id = next((i for i, text in variables.items() if text == run["bindings"]), f"v{len(variables)}")
        variables[vars_id] = run["bindings"]
        ids[key] = vars_id
        text = key if "label" not in run else run["label"]
        chips.append(
            f'<li><button type="button" class="chip" data-source="{esc(run["source"])}" data-vars="{vars_id}">'
            f'<span class="chip-kind">{esc(kind)}</span> {esc(text)}</button></li>'
        )
    run, result = by_chip[PLAY_FIRST]
    return {
        "PLAY_SOURCE": esc(run["source"]),
        "PLAY_VARS": esc(run["bindings"]),
        "PLAY_VARS_ID": ids[PLAY_FIRST],
        "PLAY_CHIPS": "\n".join(chips),
        # As JSON in a script element, where only `</` needs escaping.
        "PLAY_ALL_VARS": json.dumps(variables).replace("</", "<\\/"),
        "PLAY_TYPE": esc(result_type(result)),
        "PLAY_OUTPUT": result_html(run["source"], result),
    }


def hero_run(runs, found):
    """The policy's decisions, as the tour prints them."""
    lines = [
        f'<span class="label-req">{esc(run["label"])}:</span> '
        f'<span class="{"allow" if run["expected"] == "allow" else "deny"}">{esc(run["expected"])}</span>\n'
        for run in runs
        if "label" in run
    ]
    return f'<pre class="term" tabindex="0" aria-label="What every language prints">{"".join(lines)}</pre>'


def conformance_parts():
    """The suite's counts: its cases, those that run, which must pass on
    every backend for CI to pass, and those skipped, by reason."""
    total = 0
    skipped = dict.fromkeys(SKIPS, 0)
    for path in sorted((ROOT / "tests" / "conformance").glob("*.json")):
        for case in json.loads(path.read_text(encoding="utf-8"))["cases"]:
            total += 1
            reason = case.get("skip")
            if reason:
                if reason not in skipped:
                    raise SystemExit(f"{rel(path)}: no words in SKIPS for skips {reason!r}.")
                skipped[reason] += 1
    run = total - sum(skipped.values())
    items = "".join(f"<li><strong>{n:,}</strong> {SKIPS[reason]}</li>" for reason, n in skipped.items() if n)
    return {"CONF_RUN": f"{run:,}", "CONF_TOTAL": f"{total:,}", "CONF_SKIPPED": items}


def md_table(text, heading):
    """The rows of the first Markdown table after a line starting with
    `heading`, as lists of cells, without the divider."""
    lines = text.splitlines()
    at = next((i for i, line in enumerate(lines) if line.startswith(heading)), None)
    if at is None:
        raise SystemExit(f"No table after {heading!r}.")
    start = next(i for i in range(at, len(lines)) if lines[i].startswith("|"))
    end = next((i for i in range(start, len(lines)) if not lines[i].startswith("|")), len(lines))
    rows = []
    for line in lines[start:end]:
        cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if not all(set(c) <= set("-: ") for c in cells):
            rows.append(cells)
    return rows


def start_html():
    """Getting started in each language: build the library, then depend on
    it the way its tour does."""
    readme = (ROOT / "demos" / "README.md").read_text(encoding="utf-8")
    rows = {row[0]: row for row in md_table(readme, "| Language |")[1:]}
    backends = {"cpp": "cpp", "cs": "csharp", "java": "java", "js": "js", "lua": "lua", "py": "py", "rs": "rust"}
    out = [tabs("start", [(n, id) for n, id, *_ in LANGUAGES])]
    for lang, id, folder, _, _, manifest in LANGUAGES:
        if lang not in rows:
            raise SystemExit(f"demos/README.md's table has no {lang}.")
        if not (TOUR / folder / manifest).exists():
            raise SystemExit(f"demos/tour/{folder}/{manifest} doesn't exist.")
        commands = rows[lang][2].strip("`")
        tour = f"{REPO}/tree/main/demos/tour/{folder}"
        body = (
            '<ol class="steps">'
            f"<li>Build the {esc(lang)} library, from a clone of Celvet with its submodule: "
            f'<pre class="output cmdline" tabindex="0"><code>temper build -b {backends[id]}</code></pre>'
            f"It lands in <code>temper.out/{backends[id]}/</code>, beside the regex parser it uses.</li>"
            f'<li>Depend on it by path, as <a href="{tour}/{manifest}"><code>demos/tour/{folder}/{manifest}</code></a> does.</li>'
            f'<li>Or run the tour, in <a href="{tour}"><code>demos/tour/{folder}</code></a>: '
            f'<pre class="output cmdline" tabindex="0"><code>{esc(commands)}</code></pre></li>'
            "</ol>"
        )
        out.append(panel("start", id, body))
    return "".join(out)


# Files.

# A module's static imports and exports from another module, and its
# imports for effect only, each a statement at the start of a line.
MODULE_REFS = re.compile(r'^(?:import|export)\b[^;"]*?\bfrom\s*"([^"]+)";|^import\s*"([^"]+)";', re.M)


def copy_library():
    """Copies the modules the page loads, from the import map's entries
    and everything they import, into `lib/`, without their source map
    comments, as the maps aren't copied. Fails on an import the map
    doesn't name."""
    todo = [JS / IMPORTS[name] for name in ENTRIES]
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        text = path.read_text(encoding="utf-8")
        for m in MODULE_REFS.finditer(text):
            spec = m[1] or m[2]
            if spec.startswith("."):
                todo.append((path.parent / spec).resolve())
            elif spec in IMPORTS:
                todo.append(JS / IMPORTS[spec])
            else:
                raise SystemExit(f"{rel(path)} imports {spec}, which the page's import map doesn't name.")
        dest = OUT / "lib" / path.relative_to(JS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(re.sub(r"\n//# sourceMappingURL=\S+\s*$", "\n", text), encoding="utf-8")
    return sorted(OUT / "lib" / path.relative_to(JS) for path in seen)


def check_import_map(page):
    """The page's import map must name the same files as IMPORTS."""
    m = re.search(r'<script type="importmap">([\s\S]*?)</script>', page)
    imports = json.loads(m[1])["imports"] if m else {}
    if imports != {name: f"./lib/{path}" for name, path in IMPORTS.items()}:
        raise SystemExit(f"index.html's import map isn't IMPORTS: {imports}")


def link_modules(name):
    """Gives each `./x.js` that a built module imports its file's hash, as
    the page's references get theirs."""
    path = OUT / name
    text = path.read_text(encoding="utf-8")

    def hashed(m):
        digest = hashlib.sha256((OUT / m[2]).read_bytes()).hexdigest()[:10]
        return f'{m[1]}"./{m[2]}?v={digest}";'

    path.write_text(re.sub(r'^(import .* from )"\./([\w-]+\.js)";$', hashed, text, flags=re.M), encoding="utf-8")


def sizes(files):
    data = b"".join(f.read_bytes() for f in files)
    return len(data), len(gzip.compress(data, 9))


def check_js():
    """Type-checks the page's scripts, as Argmas's site does."""
    tsc = SITE / "node_modules" / ".bin" / "tsc"
    if not tsc.exists():
        raise SystemExit("Install the site's tools first (npm ci --prefix site), or pass --no-check.")
    if subprocess.run(["npm", "run", "-s", "check"], cwd=SITE).returncode:
        raise SystemExit("The page's scripts don't type-check.")


def main():
    if not (JS / "celvet" / "celvet.internal.js").exists():
        raise SystemExit("Build the library first: temper build -b js")
    if "--no-check" not in sys.argv[1:]:
        check_js()

    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    # GitHub Pages serves files as they are, without Jekyll.
    (OUT / ".nojekyll").touch()
    for name in ["style.css", "app.js", "playground.js"]:
        shutil.copyfile(SITE / name, OUT / name)
    link_modules("app.js")

    page = (SITE / "index.html").read_text(encoding="utf-8")
    check_import_map(page)
    lib = copy_library()
    # The Node run reads the import map from the built page, so it goes
    # in first, as it is; the full page replaces it below.
    (OUT / "index.html").write_text(page, encoding="utf-8")

    tour = Tour(TOUR / "py" / "tour.py")
    runs = runs_from(tour)
    found = run_playground(runs)
    check_playground(runs, found)

    parts = {
        "HERO_CODE": lang_code("policy"),
        "HERO_RUN": hero_run(runs, found),
        **play_parts(runs, found),
        "RUN_CODE": lang_code("run"),
        **conformance_parts(),
        "START": start_html(),
    }
    for key, value in parts.items():
        if f"<!--{key}-->" not in page:
            raise SystemExit(f"index.html has no <!--{key}-->.")
        page = page.replace(f"<!--{key}-->", value)
    left = re.findall(r"<!--[A-Z_]+-->", page)
    if left:
        raise SystemExit(f"Unfilled in index.html: {', '.join(left)}")
    # Each reference gets its file's hash, so browsers fetch changed files
    # instead of reusing cached ones.
    for ref in ["style.css", "app.js"]:
        digest = hashlib.sha256((OUT / ref).read_bytes()).hexdigest()[:10]
        page = page.replace(f'"{ref}"', f'"{ref}?v={digest}"')
    (OUT / "index.html").write_text(page, encoding="utf-8")

    policy = sum(1 for run in runs if "label" in run)
    print(
        f"The playground matches the tour's transcript for {len(runs) - policy} expressions and {policy} policy "
        f"decisions ({tour.with_env} run in a container, which the playground doesn't set, left out)."
    )
    raw, gz = sizes([OUT / "index.html", OUT / "style.css", OUT / "app.js", OUT / "playground.js"])
    print(f"The page, with its style and scripts: {raw} bytes, {gz} gzipped")
    raw, gz = sizes(lib)
    print(f"Celvet, the regex parser, std/json and std/regex, and Temper's JS runtime, loaded for the playground: {raw} bytes, {gz} gzipped")
    print(f"Built {rel(OUT)}")


if __name__ == "__main__":
    main()
