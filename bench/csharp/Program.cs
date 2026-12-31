// Times Celvet in C# against Celly and Cel.NET, for scripts/bench.py.
//
//     dotnet bin/Release/net10.0/Bench.dll check WORKLOADS
//     dotnet bin/Release/net10.0/Bench.dll time PLAN WORKLOADS
//     dotnet bin/Release/net10.0/Bench.dll mem LIBRARY WORKLOADS COPIES
//     dotnet bin/Release/net10.0/Bench.dll host DOCS   (Host.cs)
//
// See ../README.md for the formats and what each task does.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using Celvet;
using CelNet = Cel;
using CelNetTypes = Cel.Common.Types;
using CelNetRef = Cel.Common.Types.Ref;
using CellyValues = Celly.Values;

if (args[0] == "host")
{
    HostBench.Run(args[1]);
    return;
}
var workloads = ReadWorkloads(args[0] == "check" ? args[1] : args[2]);
switch (args[0])
{
    case "check":
        foreach (var (name, (expression, vars)) in workloads)
        {
            Console.WriteLine($"celvet\t{name}\t{Attempt(() => CelProgram.Compile(expression, null), program => Show(program.Evaluate(Variables(vars))))}");
            Console.WriteLine($"celly\t{name}\t{Attempt(() => CellyCompile(expression), program => CellyShow(program.Eval(CellyVariables(vars))))}");
            Console.WriteLine($"cel.net\t{name}\t{Attempt(() => CelNetCompile(expression), program => CelNetShow(program.Eval(CelNetVariables(vars)).Val))}");
        }
        break;
    case "time":
        var lines = File.ReadAllLines(args[1]).Where(line => line.Length > 0).ToList();
        var header = lines[0].Split(' ').Select(double.Parse).ToArray();
        foreach (var line in lines.Skip(1))
        {
            var fields = line.Split('\t');
            var (library, task, name) = (fields[0], fields[1], fields[2]);
            var (expression, vars) = workloads[name];
            Func<object> op;
            Func<object, string> show;
            if (library == "celly")
            {
                show = result => CellyShow((CellyValues.CelValue)result);
                if (task == "compile")
                {
                    op = () => CellyCompile(expression);
                }
                else
                {
                    var program = CellyCompile(expression);
                    var activation = CellyVariables(vars);
                    op = () => program.Eval(activation);
                }
            }
            else if (library == "cel.net")
            {
                show = result => CelNetShow(((CelNet.EvalResult)result).Val);
                if (task == "compile")
                {
                    op = () => CelNetCompile(expression);
                }
                else
                {
                    var program = CelNetCompile(expression);
                    var activation = CelNetVariables(vars);
                    op = () => program.Eval(activation);
                }
            }
            else
            {
                show = result => Show((ICelValue)result);
                if (task == "compile")
                {
                    op = () => CelProgram.Compile(expression, null);
                }
                else
                {
                    var program = CelProgram.Compile(expression, null);
                    var activation = Variables(vars);
                    op = () => program.Evaluate(activation);
                }
            }
            var (times, inner, result) = Measure(op, header[0], header[1], (int)header[2], header[3]);
            var shown = task == "compile" ? "compiled" : show(result);
            var text = string.Join(" ", times.Select(t => t.ToString("G9", CultureInfo.InvariantCulture)));
            Console.WriteLine($"{library}\t{task}\t{name}\t{inner}\t{shown}\t{text}");
        }
        break;
    default:
        // Keeps COPIES programs of every workload, evaluating each once.
        if (args[1] == "celly" || args[1] == "cel.net")
        {
            var copies = int.Parse(args[3]);
            var kept = new List<object>();
            foreach (var (expression, vars) in workloads.Values)
            {
                if (args[1] == "celly")
                {
                    var activation = CellyVariables(vars);
                    for (var i = 0; i < copies; i += 1)
                    {
                        var program = CellyCompile(expression);
                        program.Eval(activation);
                        kept.Add(program);
                    }
                }
                else
                {
                    var activation = CelNetVariables(vars);
                    for (var i = 0; i < copies; i += 1)
                    {
                        var program = CelNetCompile(expression);
                        program.Eval(activation);
                        kept.Add(program);
                    }
                }
            }
            Console.WriteLine(kept.Count);
        }
        else if (args[1] != "none")
        {
            var copies = int.Parse(args[3]);
            var kept = new List<CelProgram>();
            foreach (var (expression, vars) in workloads.Values)
            {
                var activation = Variables(vars);
                for (var i = 0; i < copies; i += 1)
                {
                    var program = CelProgram.Compile(expression, null);
                    program.Evaluate(activation);
                    kept.Add(program);
                }
            }
            Console.WriteLine(kept.Count);
        }
        // Peak resident memory of this process image, from Linux.
        var hwm = File.ReadAllLines("/proc/self/status").First(line => line.StartsWith("VmHWM:"));
        Console.WriteLine($"peak {hwm.Split(' ', StringSplitOptions.RemoveEmptyEntries)[1]}");
        break;
}

static Dictionary<string, (string, string)> ReadWorkloads(string path)
{
    var workloads = new Dictionary<string, (string, string)>();
    foreach (var line in File.ReadAllLines(path).Where(line => line.Length > 0))
    {
        var fields = line.Split('\t');
        workloads[fields[0]] = (Unescape(fields[1]), Unescape(fields[2]));
    }
    return workloads;
}

// Undoes scripts/bench.py's escape_field.
static string Unescape(string field)
{
    var out_ = new System.Text.StringBuilder();
    for (var i = 0; i < field.Length; i += 1)
    {
        if (field[i] == '\\' && i + 1 < field.Length)
        {
            i += 1;
            out_.Append(field[i] switch { 't' => '\t', 'n' => '\n', var c => c });
        }
        else
        {
            out_.Append(field[i]);
        }
    }
    return out_.ToString();
}

// A workload's variables, from its literal, evaluated once.
static IReadOnlyDictionary<string, ICelValue> Variables(string literal)
{
    var values = (CelMap)CelProgram.Compile(literal, null).Evaluate(new Dictionary<string, ICelValue>());
    return values.Keys.Zip(values.Values, (key, value) => (((CelString)key).Value, value))
        .ToDictionary(entry => entry.Item1, entry => entry.Item2);
}

// A library's result as text: compiled, then evaluated, either failing.
static string Attempt<T>(Func<T> compile, Func<T, string> evaluate)
{
    T program;
    try
    {
        program = compile();
    }
    catch (Exception error)
    {
        return Failure("compile error: ", error);
    }
    try
    {
        // Shown errors can have several lines.
        return evaluate(program).Replace('\n', ' ').Replace('\t', ' ');
    }
    catch (Exception error)
    {
        return Failure("error: ", error);
    }
}

static string Failure(string prefix, Exception error)
{
    var text = (prefix + error.Message.Split('\n')[0]).Replace('\t', ' ');
    return text.Length > 200 ? text[..200] : text;
}

// Values as text, the same in every worker (see ../README.md).
static string ShowString(string s) =>
    System.Text.Json.JsonSerializer.Serialize(s, new System.Text.Json.JsonSerializerOptions
    {
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    });

static string ShowDouble(double x)
{
    var text = x.ToString("R", CultureInfo.InvariantCulture);
    return text.IndexOfAny(['.', 'E', 'I', 'N']) >= 0 ? text : text + ".0";
}

static string ShowBytes(IEnumerable<byte> bytes) => $"b\"{string.Concat(bytes.Select(b => b.ToString("x2")))}\"";

static string ShowEntries(IEnumerable<(string, string)> entries) =>
    "{" + string.Join(", ", entries.Select(e => $"{e.Item1}: {e.Item2}")) + "}";

// Celly, parsed and planned, without its type checker, as Celvet has none.
static Celly.CelProgram CellyCompile(string source) => Celly.CelEnv.Default.Compile(source);

// A workload's variables as Celly values, from its literal, evaluated once by Celly.
static IReadOnlyDictionary<string, object?> CellyVariables(string literal)
{
    var values = (CellyValues.MapValue)CellyCompile(literal).Eval();
    return values.Keys.ToDictionary(key => ((CellyValues.StringValue)key).Value, key => (object?)values.Get(key));
}

static string CellyShow(CellyValues.CelValue value) => value switch
{
    CellyValues.NullValue => "null",
    CellyValues.BoolValue b => b.Value ? "true" : "false",
    CellyValues.IntValue n => n.Value.ToString(CultureInfo.InvariantCulture),
    CellyValues.UintValue n => n.Value.ToString(CultureInfo.InvariantCulture) + "u",
    CellyValues.DoubleValue d => ShowDouble(d.Value),
    CellyValues.StringValue s => ShowString(s.Value),
    CellyValues.BytesValue b => ShowBytes(CellyBytes(b)),
    CellyValues.ListValue l => $"[{string.Join(", ", l.Elements.Select(CellyShow))}]",
    CellyValues.MapValue m => ShowEntries(m.Keys.Select(k => (CellyShow(k), CellyShow(m.Get(k))))),
    CellyValues.ErrorValue e => $"error: {e.Message}",
    _ => $"<{value.Type}>",
};

// Celly's bytes, which it keeps without a public property.
static byte[] CellyBytes(CellyValues.BytesValue b)
{
    var flags = System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.Public
        | System.Reflection.BindingFlags.NonPublic;
    return b.GetType().GetFields(flags).Select(f => f.GetValue(b)).OfType<byte[]>().First();
}

// Cel.NET, parsed and planned, without its type checker, as Celvet has none.
static CelNet.IProgram CelNetCompile(string source)
{
    var parsed = CelNetEnv.Env.Parse(source);
    if (parsed.HasIssues()) throw new ArgumentException(parsed.Issues.ToString());
    return CelNetEnv.Env.Program(parsed.Ast!);
}

// A workload's variables as Cel.NET values, from its literal, evaluated once by Cel.NET.
static IDictionary<string, object> CelNetVariables(string literal)
{
    var values = (CelNetTypes.MapT)CelNetCompile(literal).Eval(CelNet.Cel.NoVars()).Val;
    var found = new Dictionary<string, object>();
    var keys = values.Iterator();
    while (keys.HasNext().BooleanValue())
    {
        var key = keys.Next();
        found[(string)key.Value()] = values.Get(key);
    }
    return found;
}

static string CelNetShow(CelNetRef.IVal value)
{
    switch (value)
    {
        case CelNetTypes.Err e:
            return $"error: {e}";
        case CelNetTypes.NullT:
            return "null";
        case CelNetTypes.BoolT b:
            return b.BooleanValue() ? "true" : "false";
        case CelNetTypes.IntT n:
            return n.IntValue().ToString(CultureInfo.InvariantCulture);
        case CelNetTypes.UintT u:
            return ((ulong)u.Value()).ToString(CultureInfo.InvariantCulture) + "u";
        case CelNetTypes.DoubleT d:
            return ShowDouble((double)d.Value());
        case CelNetTypes.StringT s:
            return ShowString((string)s.Value());
        case CelNetTypes.BytesT b:
            return ShowBytes(b.Value() is byte[] raw ? raw : ((Google.Protobuf.ByteString)b.Value()).ToByteArray());
        case CelNetTypes.Traits.IMapper m:
            var entries = new List<(string, string)>();
            var keys = m.Iterator();
            while (keys.HasNext().BooleanValue())
            {
                var key = keys.Next();
                entries.Add((CelNetShow(key), CelNetShow(m.Get(key))));
            }
            return ShowEntries(entries);
        case CelNetTypes.Traits.ILister l:
            var items = new List<string>();
            var size = ((CelNetTypes.IntT)l.Size()).IntValue();
            for (long i = 0; i < size; i += 1) items.Add(CelNetShow(l.Get(CelNetTypes.IntT.IntOf(i))));
            return $"[{string.Join(", ", items)}]";
        default:
            return $"<{value.Type()}>";
    }
}

static string Show(ICelValue value) => value switch
{
    CelNull => "null",
    CelBool b => b.Value ? "true" : "false",
    CelInt n => n.Value.ToString(CultureInfo.InvariantCulture),
    // A uint's 64 bits, held in a signed long.
    CelUint u => ((ulong)u.Bits).ToString(CultureInfo.InvariantCulture) + "u",
    CelDouble d => ShowDouble(d.Value),
    CelString s => ShowString(s.Value),
    CelBytes b => ShowBytes(b.Bytes.Select(x => (byte)x)),
    CelList l => $"[{string.Join(", ", l.Items.Select(Show))}]",
    CelMap m => ShowEntries(m.Keys.Zip(m.Values, (k, v) => (Show(k), Show(v)))),
    _ => $"<{CelvetGlobal.TypeName(value)}>",
};

static (List<double>, int, object) Measure(Func<object> op, double warmupMs, double sampleMs, int samples, double budgetMs)
{
    var count = 0;
    object result;
    double elapsed;
    var watch = Stopwatch.StartNew();
    while (true)
    {
        result = op();
        count += 1;
        elapsed = watch.Elapsed.TotalSeconds;
        if (elapsed * 1000 >= warmupMs && count >= 2) break;
    }
    var perOp = elapsed / count;
    var inner = Math.Max(1, (int)Math.Round(sampleMs / 1000 / perOp));
    samples = Math.Max(3, Math.Min(samples, (int)(budgetMs / 1000 / (perOp * inner))));
    var times = new List<double>();
    for (var i = 0; i < samples; i += 1)
    {
        GC.Collect();
        var begin = Stopwatch.GetTimestamp();
        for (var j = 0; j < inner; j += 1) Sink.Value = op();
        times.Add((Stopwatch.GetTimestamp() - begin) / (double)Stopwatch.Frequency / inner);
    }
    return (times, inner, result);
}

// Where each op's result goes, so the JIT can't drop the work.
static class Sink
{
    public static volatile object? Value;
}

// Cel.NET's environment, with no declarations, shared by every program.
static class CelNetEnv
{
    public static readonly CelNet.Env Env = CelNet.Env.NewEnv();
}
