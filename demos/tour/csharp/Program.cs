// A tour of Celvet, from C#: CEL expressions compiled once and evaluated
// against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Celvet;

var ada = new Dictionary<string, ICelValue>
{
    ["name"] = new CelString("Ada"),
    ["age"] = new CelInt(36),
    ["score"] = new CelDouble(4.5),
    ["admin"] = new CelBool(true),
    ["manager"] = CelvetGlobal.CelNull,
    ["tags"] = Cel.Strings(new[] { "math", "engines" }),
    ["langs"] = Cel.Map(new() { ["en"] = new CelString("native"), ["fr"] = new CelString("fluent") }),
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
Console.WriteLine("== Strings and RE2 patterns");
Cel.Run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
Cel.Run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
Cel.Run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
Cel.Run("name.matches('(?i)^ADA$')", ada);
Cel.Run("name.matches('[')", ada);

Console.WriteLine();
Console.WriteLine("== Names in a container");
Cel.Run("limit * 2", new Dictionary<string, ICelValue> { ["acme.limit"] = new CelInt(10) }, new CelEnv(container: "acme"));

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
    /// A map with string keys, in order.
    public static ICelValue Map(Dictionary<string, ICelValue> entries) =>
        CelvetGlobal.CelMapOf(entries.Keys.Select(key => (ICelValue)new CelString(key)).ToList(), entries.Values.ToList());

    public static ICelValue Strings(IEnumerable<string> items) =>
        new CelList(items.Select(item => (ICelValue)new CelString(item)).ToList());

    /// A CEL value as CEL text.
    public static string Show(ICelValue value) => value switch
    {
        CelNull => "null",
        CelBool b => b.Value ? "true" : "false",
        CelInt n => n.Value.ToString(CultureInfo.InvariantCulture),
        CelUint n => CelvetGlobal.UintToString(n.Bits) + "u",
        CelDouble x => x.Value.ToString(CultureInfo.InvariantCulture),
        CelString s => $"\"{s.Value}\"",
        CelType t => t.Name,
        CelList l => $"[{string.Join(", ", l.Items.Select(Show))}]",
        CelMap m => $"{{{string.Join(", ", m.Keys.Zip(m.Values, (k, v) => $"{Show(k)}: {Show(v)}"))}}}",
        _ => $"<{CelvetGlobal.TypeName(value)}>",
    };

    // snippet: run
    /// Compiles and evaluates `source`, printing the result or the error.
    public static void Run(string source, IReadOnlyDictionary<string, ICelValue> vars, CelEnv? env = null)
    {
        Console.WriteLine($"> {source}");
        try
        {
            var program = CelProgram.Compile(source, env);
            Console.WriteLine(Show(program.Evaluate(vars)));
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
            entries["user"] = Cel.Map(new() { ["name"] = new CelString(User.Name), ["roles"] = Cel.Strings(User.Roles) });
        }
        if (Owner is not null)
        {
            entries["owner"] = new CelString(Owner);
        }
        return Cel.Map(entries);
    }
}
