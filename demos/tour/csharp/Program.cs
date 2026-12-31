// A tour of Celvet, from C#: CEL expressions compiled once and evaluated
// against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

using System;
using System.Collections.Generic;
using System.Text.Json;
using Celvet;
using TemperLang.Std.Json;

var ada = new Dictionary<string, ICelValue>
{
    ["name"] = new CelString("Ada"),
    ["age"] = new CelInt(36),
    ["score"] = new CelDouble(4.5),
    ["admin"] = new CelBool(true),
    ["manager"] = CelvetGlobal.CelNull,
    ["tags"] = CelvetGlobal.CelStringList(new[] { "math", "engines" }),
    ["langs"] = CelvetGlobal.CelStringMap(new Dictionary<string, ICelValue> { ["en"] = new CelString("native"), ["fr"] = new CelString("fluent") }),
};

Console.WriteLine("== Variables of every kind");
Cel.Run("name + ' Lovelace'", ada);
Cel.Run("age * 2 + 1", ada);
Cel.Run("score / 2.0", ada);
Cel.Run("admin && manager == null", ada);
Cel.Run("tags[1] + ' and ' + tags[0]", ada);
Cel.Run("langs['fr']", ada);
Cel.Run("size(tags) + size(langs)", ada);
Cel.Run("age == 36.0 && 36u == age", ada);
Cel.Run("[type(age), type(score), type(manager)]", ada);
Cel.Run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", ada);

Console.WriteLine();
Console.WriteLine("== Errors");
Cel.Run("age +", ada);
Cel.Run("'unclosed", ada);
Cel.Run("9223372036854775807 + 1", ada);
Cel.Run("langs['de']", ada);
Cel.Run("age / 0", ada);
Cel.Run("langs['de'] == 'gut' || age > 30", ada);
Cel.Run("age / 0 > 1 && !admin", ada);

Console.WriteLine();
Console.WriteLine("== has() and macros");
Cel.Run("has(langs.fr) && !has(langs.de)", ada);
Cel.Run("tags.all(t, size(t) >= 4)", ada);
Cel.Run("tags.exists(t, t.startsWith('eng'))", ada);
Cel.Run("tags.exists_one(t, t.contains('a'))", ada);
Cel.Run("tags.map(t, size(t))", ada);
Cel.Run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada);
Cel.Run("langs.all(code, code.size() == 2)", ada);

Console.WriteLine();
Console.WriteLine("== Optional values");
Cel.Run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada);
Cel.Run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada);
Cel.Run("langs.?fr.optMap(l, l + '!')", ada);

Console.WriteLine();
Console.WriteLine("== Strings and RE2 patterns");
Cel.Run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
Cel.Run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
Cel.Run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
Cel.Run("name.matches('(?i)^ADA$')", ada);
Cel.Run("name.matches('[')", ada);

Console.WriteLine();
Console.WriteLine("== Extensions");
// Extensions come in by the environment: here every one of them.
var extended = new CelEnv(extensions: CelvetGlobal.AllExtensions());
Cel.Run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended);
Cel.Run("tags.join(' & ').upperAscii()", ada, extended);
Cel.Run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended);
Cel.Run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended);
Cel.Run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended);
Cel.Run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended);

Console.WriteLine();
Console.WriteLine("== Timestamps and durations");
Cel.Run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada);
Cel.Run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada);
Cel.Run("duration('1h') - duration('90m') < duration('0')", ada);
Cel.Run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada);

Console.WriteLine();
Console.WriteLine("== JSON in and out");
// Plain JSON, as System.Text.Json reads it, as a variable, and a result
// back as JSON text, with Temper's std/json.
using var document = JsonDocument.Parse("{\"id\": 7, \"items\": [\"tea\", \"cake\"], \"paid\": true}");
var order = CelvetGlobal.CelFromJson(document.RootElement);
Console.WriteLine(order);
var summary = CelProgram.Compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}");
Console.WriteLine($"> {summary.Source}");
var output = new JsonTextProducer();
CelvetGlobal.CelToJson(summary.Evaluate(new Dictionary<string, ICelValue> { ["order"] = order })).Produce(output);
Console.WriteLine(output.ToJsonString());

Console.WriteLine();
Console.WriteLine("== Names in a container");
Cel.Run("limit * 2", new Dictionary<string, ICelValue> { ["acme.limit"] = new CelInt(10) }, new CelEnv(container: "acme"));

Console.WriteLine();
Console.WriteLine("== A host function, declared and checked");
// The checker knows `name` and `acme.greet`; the implementation is bound
// to the overload's id when the program runs.
var text = CelTypeSpec.StringType;
var greeting = new CelEnv(declarations: new CelDeclarations(
    new[] { new CelVariable("name", text) },
    new[] { new CelFunction("acme.greet", new[] { new CelOverload("acme_greet_string", new[] { text }, text) }) }));
var greet = CelProgram.Compile("acme.greet(name)", greeting);
Console.WriteLine($"> {greet.Source}");
Console.WriteLine($"{greet.ResultType}, cost {greet.EstimateCost()}");
var functions = new Dictionary<string, Func<IReadOnlyList<ICelValue>, ICelValue>>
{
    ["acme_greet_string"] = args => new CelString($"Hello, {((CelString) args[0]).Value}!"),
};
Console.WriteLine(greet.Evaluate(new Dictionary<string, ICelValue> { ["name"] = new CelString("Ada") }, functions));

Console.WriteLine();
Console.WriteLine("== An access policy, compiled once");
// snippet: policy
var policy = CelProgram.Compile(
    @"has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
)");
// end snippet
Console.WriteLine(policy.Source);
// snippet: policy
var reader = new User("alice", new[] { "reader" });
var requests = new[]
{
    new Request("GET", "/docs/intro", reader),
    new Request("DELETE", "/docs/intro", reader),
    new Request("DELETE", "/docs/intro", new User("carol", new[] { "admin" })),
    new Request("PUT", "/docs/alice-notes", reader, Owner: "alice"),
    new Request("PUT", "/docs/plan", reader),
    new Request("GET", "/docs/intro"),
};
foreach (var request in requests)
{
    var label = $"{request.Method} {request.Path} by {request.User?.Name ?? "nobody"}";
    // Fail closed: a rule that can't decide denies.
    try
    {
        var allowed = policy.Evaluate(new Dictionary<string, ICelValue> { ["request"] = request.ToCel() });
        Console.WriteLine($"{label}: {(allowed is CelBool { Value: true } ? "allow" : "deny")}");
    }
    catch (CelEvaluationException error)
    {
        Console.WriteLine($"{label}: deny ({error.Message})");
    }
}
// end snippet

static class Cel
{
    // snippet: run
    /// Compiles and evaluates `source`, printing the result or the error.
    public static void Run(string source, IReadOnlyDictionary<string, ICelValue> vars, CelEnv? env = null)
    {
        Console.WriteLine($"> {source}");
        try
        {
            var program = CelProgram.Compile(source, env);
            Console.WriteLine(program.Evaluate(vars));
        }
        catch (CelSyntaxException error)
        {
            Console.WriteLine($"syntax error at {error.Offset}: {error.Message}");
        }
        catch (CelEvaluationException error)
        {
            Console.WriteLine($"error: {error.Message}");
        }
    }
    // end snippet
}

record User(string Name, IReadOnlyList<string> Roles);

/// A request to check against the policy.
record Request(string Method, string Path, User? User = null, string? Owner = null)
{
    /// The request as a CEL map, without the fields it lacks.
    public ICelValue ToCel()
    {
        var entries = new Dictionary<string, ICelValue>
        {
            ["method"] = new CelString(Method),
            ["path"] = new CelString(Path),
        };
        if (User is not null)
        {
            entries["user"] = CelvetGlobal.CelStringMap(new Dictionary<string, ICelValue> { ["name"] = new CelString(User.Name), ["roles"] = CelvetGlobal.CelStringList(User.Roles) });
        }
        if (Owner is not null)
        {
            entries["owner"] = new CelString(Owner);
        }
        return CelvetGlobal.CelStringMap(entries);
    }
}
