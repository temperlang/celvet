// Times Celvet in C#, for scripts/bench.py. C# has no other CEL
// implementation approved here, so Celvet runs alone, for its own times.
//
//     dotnet bin/Release/net6.0/Bench.dll check WORKLOADS
//     dotnet bin/Release/net6.0/Bench.dll time PLAN WORKLOADS
//     dotnet bin/Release/net6.0/Bench.dll mem LIBRARY WORKLOADS COPIES
//
// See ../README.md for the formats and what each task does.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using Celvet;

var workloads = ReadWorkloads(args[0] == "check" ? args[1] : args[2]);
switch (args[0])
{
    case "check":
        foreach (var (name, (expression, vars)) in workloads)
        {
            string result;
            try
            {
                result = Show(CelProgram.Compile(expression, null).Evaluate(Variables(vars)));
            }
            catch (CelvetException error)
            {
                result = $"error: {error.Message}";
            }
            Console.WriteLine($"celvet\t{name}\t{result}");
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
            var (times, inner, result) = Measure(op, header[0], header[1], (int)header[2], header[3]);
            var shown = task == "compile" ? "compiled" : Show((ICelValue)result);
            var text = string.Join(" ", times.Select(t => t.ToString("G9", CultureInfo.InvariantCulture)));
            Console.WriteLine($"{library}\t{task}\t{name}\t{inner}\t{shown}\t{text}");
        }
        break;
    default:
        // Keeps COPIES programs of every workload, evaluating each once.
        if (args[1] != "none")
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
        workloads[fields[0]] = (fields[1], fields[2]);
    }
    return workloads;
}

// A workload's variables, from its literal, evaluated once.
static IReadOnlyDictionary<string, ICelValue> Variables(string literal)
{
    var values = (CelMap)CelProgram.Compile(literal, null).Evaluate(new Dictionary<string, ICelValue>());
    return values.Keys.Zip(values.Values, (key, value) => (((CelString)key).Value, value))
        .ToDictionary(entry => entry.Item1, entry => entry.Item2);
}

static string Show(ICelValue value) => value switch
{
    CelBool b => b.Value ? "true" : "false",
    CelInt n => n.Value.ToString(CultureInfo.InvariantCulture),
    CelString s => $"\"{s.Value}\"",
    CelList l => $"[{string.Join(", ", l.Items.Select(Show))}]",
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
