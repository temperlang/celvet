// Times reading System.Text.Json's values into Celvet, for
// scripts/bench_host.py:
//
//     dotnet bin/Release/net10.0/Bench.dll host DOCS
//
// The phases of ../py/host.py that C# has: `parse` (std/json's
// ParseJson of the document's text), `from_json_tree`, `loads`
// (JsonDocument.Parse, for scale), `from_json`, `read_all`, and each
// rule's `eval:RULE` and `fresh:RULE`, on the root JsonElement.

using System;
using System.Collections.Generic;
using System.Text.Json;
using Celvet;
using TemperLang.Std.Json;

static class HostBench
{
    public static void Run(string path)
    {
        using var docs = JsonDocument.Parse(System.IO.File.ReadAllText(path));
        foreach (var d in docs.RootElement.EnumerateArray())
        {
            var name = d.GetProperty("name").GetString()!;
            var doc = d.GetProperty("doc");
            var text = doc.GetRawText();
            var tree = JsonGlobal.ParseJson(text);
            void Out(string phase, double us) =>
                Console.WriteLine(JsonSerializer.Serialize(new Dictionary<string, object> { ["doc"] = name, ["phase"] = phase, ["us"] = us }));
            Out("parse", Time(() => JsonGlobal.ParseJson(text)));
            Out("from_json_tree", Time(() => CelvetGlobal.CelFromJsonTree(tree)));
            Out("loads", Time(() => { using var parsed = JsonDocument.Parse(text); return parsed.RootElement.ValueKind; }));
            Out("from_json", Time(() => CelvetGlobal.CelFromJson(doc)));
            Out("read_all", Time(() => ReadAll(CelvetGlobal.CelFromJson(doc))));
            var value = ReadAll(CelvetGlobal.CelFromJson(doc));
            foreach (var r in d.GetProperty("rules").EnumerateArray())
            {
                var rule = r.GetProperty("name").GetString()!;
                var program = CelProgram.Compile(r.GetProperty("expr").GetString()!, null);
                foreach (var v in new[] { CelvetGlobal.CelFromJsonTree(tree), value, CelvetGlobal.CelFromJson(doc) })
                {
                    var result = program.Evaluate(new Dictionary<string, ICelValue> { ["object"] = v }).ToString();
                    if (result != "true") throw new Exception($"{name} {rule}: {result}");
                }
                Out("eval:" + rule, Time(() => program.Evaluate(new Dictionary<string, ICelValue> { ["object"] = value })));
                Out("fresh:" + rule, Time(() => program.Evaluate(new Dictionary<string, ICelValue> { ["object"] = CelvetGlobal.CelFromJson(doc) })));
            }
        }
    }

    // Reads every map and list in a value.
    static ICelValue ReadAll(ICelValue v)
    {
        if (v is CelMap m) foreach (var item in m.Values) ReadAll(item);
        else if (v is CelList l) foreach (var item in l.Items) ReadAll(item);
        return v;
    }

    // Median µs per op, as ../py/host.py measures: seven samples in 0.6 s,
    // after 0.3 s of warmup.
    static double Time(Func<object> op)
    {
        var (times, _, _) = Measure(op, 300, 600.0 / 7, 7, 600);
        times.Sort();
        return times[times.Count / 2] * 1e6;
    }

    static (List<double>, int, object) Measure(Func<object> op, double warmupMs, double sampleMs, int samples, double budgetMs)
    {
        var count = 0;
        object result;
        double elapsed;
        var watch = System.Diagnostics.Stopwatch.StartNew();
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
            var begin = System.Diagnostics.Stopwatch.GetTimestamp();
            for (var j = 0; j < inner; j += 1) HostSink.Value = op();
            times.Add((System.Diagnostics.Stopwatch.GetTimestamp() - begin) / (double)System.Diagnostics.Stopwatch.Frequency / inner);
        }
        return (times, inner, result);
    }
}

static class HostSink
{
    public static volatile object? Value;
}
