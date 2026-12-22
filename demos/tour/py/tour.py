"""A tour of Celvet, from Python: CEL expressions compiled once and
evaluated against variables, the same in every language.

The same program exists for each language Celvet supports, and they all
print the same text. See demos/README.md for how to run them.
"""

from typing import TypeAlias

from celvet import (
    CelBool,
    CelDouble,
    CelEnv,
    CelEvaluationError,
    CelInt,
    CelList,
    CelMap,
    CelNull,
    CelProgram,
    CelString,
    CelSyntaxError,
    CelType,
    CelUint,
    CelValue,
    cel_map_of,
    cel_null,
    type_name,
    uint_to_string,
)

# JSON-like data, as a host might have it.
Native: TypeAlias = None | bool | int | float | str | list["Native"] | dict[str, "Native"]


def cel(value: Native) -> CelValue:
    """Python data as a CEL value."""
    match value:
        case None:
            return cel_null
        case bool():
            return CelBool(value)
        case int():
            return CelInt(value)
        case float():
            return CelDouble(value)
        case str():
            return CelString(value)
        case list():
            return CelList([cel(item) for item in value])
        case dict():
            return cel_map_of([CelString(key) for key in value], [cel(item) for item in value.values()])


def variables(values: dict[str, Native]) -> dict[str, CelValue]:
    """Python data as CEL variables, by name."""
    return {name: cel(value) for name, value in values.items()}


def show(value: CelValue) -> str:
    """A CEL value as CEL text."""
    match value:
        case CelNull():
            return "null"
        case CelBool():
            return "true" if value.value else "false"
        case CelInt():
            return str(value.value)
        case CelUint():
            return f"{uint_to_string(value.bits)}u"
        case CelDouble():
            return repr(value.value)
        case CelString():
            return f'"{value.value}"'
        case CelType():
            return value.name
        case CelList():
            return f"[{', '.join(show(item) for item in value.items)}]"
        case CelMap():
            entries = (f"{show(k)}: {show(v)}" for k, v in zip(value.keys, value.values))
            return f"{{{', '.join(entries)}}}"
        case _:
            return f"<{type_name(value)}>"


# snippet: run
def run(source: str, vars: dict[str, CelValue], env: CelEnv | None = None) -> None:
    """Compiles and evaluates `source`, printing the result or the error."""
    print(f"> {source}")
    try:
        program = CelProgram.compile(source, env)
        print(show(program.evaluate(vars)))
    except CelSyntaxError as error:
        print(f"syntax error at {error.offset}: {error.message}")
    except CelEvaluationError as error:
        print(f"error: {error.message}")
# end snippet


ada = variables(
    {
        "name": "Ada",
        "age": 36,
        "score": 4.5,
        "admin": True,
        "manager": None,
        "tags": ["math", "engines"],
        "langs": {"en": "native", "fr": "fluent"},
    }
)

print("== Variables of every kind")
run("name + ' Lovelace'", ada)
run("age * 2 + 1", ada)
run("score / 2.0", ada)
run("admin && manager == null", ada)
run("tags[1] + ' and ' + tags[0]", ada)
run("langs['fr']", ada)
run("size(tags) + size(langs)", ada)
run("age == 36.0 && 36u == age", ada)
run("[type(age), type(score), type(manager)]", ada)
run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", ada)

print()
print("== Errors")
run("age +", ada)
run("'unclosed", ada)
run("9223372036854775807 + 1", ada)
run("langs['de']", ada)
run("age / 0", ada)
run("langs['de'] == 'gut' || age > 30", ada)
run("age / 0 > 1 && !admin", ada)

print()
print("== has() and macros")
run("has(langs.fr) && !has(langs.de)", ada)
run("tags.all(t, size(t) >= 4)", ada)
run("tags.exists(t, t.startsWith('eng'))", ada)
run("tags.exists_one(t, t.contains('a'))", ada)
run("tags.map(t, size(t))", ada)
run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada)
run("langs.all(code, code.size() == 2)", ada)

print()
print("== Strings and RE2 patterns")
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada)
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada)
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada)
run("name.matches('(?i)^ADA$')", ada)
run("name.matches('[')", ada)

print()
print("== Names in a container")
run("limit * 2", variables({"acme.limit": 10}), CelEnv(container="acme"))

print()
print("== An access policy, compiled once")
# snippet: policy
policy = CelProgram.compile(
    """\
has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
)"""
)
# end snippet
print(policy.source)
# snippet: policy
reader = {"name": "alice", "roles": ["reader"]}
requests: list[dict[str, Native]] = [
    {"method": "GET", "path": "/docs/intro", "user": reader},
    {"method": "DELETE", "path": "/docs/intro", "user": reader},
    {"method": "DELETE", "path": "/docs/intro", "user": {"name": "carol", "roles": ["admin"]}},
    {"method": "PUT", "path": "/docs/alice-notes", "user": reader, "owner": "alice"},
    {"method": "PUT", "path": "/docs/plan", "user": reader},
    {"method": "GET", "path": "/docs/intro"},
]
for request in requests:
    user = request.get("user")
    who = user["name"] if isinstance(user, dict) else "nobody"
    label = f"{request['method']} {request['path']} by {who}"
    # Fail closed: a rule that can't decide denies.
    try:
        allowed = policy.evaluate(variables({"request": request}))
        print(f"{label}: {'allow' if isinstance(allowed, CelBool) and allowed.value else 'deny'}")
    except CelEvaluationError as error:
        print(f"{label}: deny ({error.message})")
# end snippet
