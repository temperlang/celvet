"""A tour of Celvet, from Python: CEL expressions compiled once and
evaluated against variables, the same in every language.

The same program exists for each language Celvet supports, and they all
print the same text. See demos/README.md for how to run them.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from celvet import (
    CelBool,
    CelDeclarations,
    CelDouble,
    CelEnv,
    CelEvaluationError,
    CelFunction,
    CelInt,
    CelOverload,
    CelProgram,
    CelString,
    CelSyntaxError,
    CelTypeSpec,
    CelValue,
    CelVariable,
    all_extensions,
    cel_from_json,
    cel_null,
    cel_string_list,
    cel_string_map,
    cel_to_json,
)
from temper_std.json import JsonTextProducer


# snippet: run
def run(source: str, vars: dict[str, CelValue], env: CelEnv | None = None) -> None:
    """Compiles and evaluates `source`, printing the result or the error."""
    print(f"> {source}")
    try:
        program = CelProgram.compile(source, env)
        print(program.evaluate(vars))
    except CelSyntaxError as error:
        print(f"syntax error at {error.offset}: {error.message}")
    except CelEvaluationError as error:
        print(f"error: {error.message}")
# end snippet


@dataclass
class User:
    name: str
    roles: list[str]


@dataclass
class Request:
    """A request to check against the policy."""

    method: str
    path: str
    user: User | None = None
    owner: str | None = None

    def to_cel(self) -> CelValue:
        """The request as a CEL map, without the fields it lacks."""
        entries: dict[str, CelValue] = {"method": CelString(self.method), "path": CelString(self.path)}
        if self.user:
            entries["user"] = cel_string_map({"name": CelString(self.user.name), "roles": cel_string_list(self.user.roles)})
        if self.owner:
            entries["owner"] = CelString(self.owner)
        return cel_string_map(entries)


# Variables are CEL values by name: Celvet's types, and its maps and lists
# made from Python's.
ada: dict[str, CelValue] = {
    "name": CelString("Ada"),
    "age": CelInt(36),
    "score": CelDouble(4.5),
    "admin": CelBool(True),
    "manager": cel_null,
    "tags": cel_string_list(["math", "engines"]),
    "langs": cel_string_map({"en": CelString("native"), "fr": CelString("fluent")}),
}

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
print("== Optional values")
run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada)
run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada)
run("langs.?fr.optMap(l, l + '!')", ada)

print()
print("== Strings and RE2 patterns")
run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada)
run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada)
run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada)
run("name.matches('(?i)^ADA$')", ada)
run("name.matches('[')", ada)

print()
print("== Extensions")
# Extensions come in by the environment: here every one of them.
extended = CelEnv(extensions=all_extensions())
run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended)
run("tags.join(' & ').upperAscii()", ada, extended)
run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended)
run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended)
run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended)
run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended)

print()
print("== Timestamps and durations")
run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada)
run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada)
run("duration('1h') - duration('90m') < duration('0')", ada)
run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada)

print()
print("== JSON in and out")
# Plain JSON, as json.loads reads it, as a variable, and a result back
# as JSON text, with Temper's std/json.
order = cel_from_json(json.loads('{"id": 7, "items": ["tea", "cake"], "paid": true}'))
print(order)
summary = CelProgram.compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}")
print(f"> {summary.source}")
out = JsonTextProducer()
cel_to_json(summary.evaluate({"order": order})).produce(out)
print(out.to_json_string())

print()
print("== Names in a container")
run("limit * 2", {"acme.limit": CelInt(10)}, CelEnv(container="acme"))

print()
print("== A host function, declared and checked")
# The checker knows `name` and `acme.greet`; the implementation is bound
# to the overload's id when the program runs.
text = CelTypeSpec.string_type
greeting = CelEnv(
    declarations=CelDeclarations(
        [CelVariable("name", text)],
        [CelFunction("acme.greet", [CelOverload("acme_greet_string", [text], text)])],
    )
)
greet = CelProgram.compile("acme.greet(name)", greeting)
print(f"> {greet.source}")
print(f"{greet.result_type}, cost {greet.estimate_cost()}")


def hello(args: Sequence[CelValue]) -> CelValue:
    name = args[0]
    assert isinstance(name, CelString)
    return CelString(f"Hello, {name.value}!")


print(greet.evaluate({"name": CelString("Ada")}, {"acme_greet_string": hello}))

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
reader = User("alice", ["reader"])
requests = [
    Request("GET", "/docs/intro", reader),
    Request("DELETE", "/docs/intro", reader),
    Request("DELETE", "/docs/intro", User("carol", ["admin"])),
    Request("PUT", "/docs/alice-notes", reader, owner="alice"),
    Request("PUT", "/docs/plan", reader),
    Request("GET", "/docs/intro"),
]
for request in requests:
    label = f"{request.method} {request.path} by {request.user.name if request.user else 'nobody'}"
    # Fail closed: a rule that can't decide denies.
    try:
        allowed = policy.evaluate({"request": request.to_cel()})
        print(f"{label}: {'allow' if isinstance(allowed, CelBool) and allowed.value else 'deny'}")
    except CelEvaluationError as error:
        print(f"{label}: deny ({error.message})")
# end snippet
