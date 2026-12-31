using System.Collections.Generic;
using System.Text.Json;
using System.Text.Json.Nodes;
using TemperLang.Core;

namespace Celvet
{
    /// Celvet's connected functions for C#: celFromJson reads
    /// System.Text.Json's own values, a JsonDocument's JsonElements
    /// (boxed) and JsonNodes, with a JsonNode's null as C#'s null.
    static class CelvetConnected
    {
        static readonly IReadOnlyList<ICelValue> NoItems = Listed.CreateReadOnlyList<ICelValue>();

        /// Celvet's hostValue for C#: a JsonElement or a JsonNode, with an
        /// object or an array left unread, or an error for anything else.
        internal static ICelValue HostValue(object? json)
        {
            switch (json)
            {
                case JsonElement element:
                    return ElementValue(element);
                case null:
                    return CelvetGlobal.CelNull;
                case JsonObject:
                    return new CelMap(NoItems, NoItems, CelvetGlobal.noKeys, CelvetGlobal.noKeys, null, json);
                case JsonArray:
                    return new CelList(NoItems, null, null, json);
                case JsonValue value:
                    return NodeValue(value);
                default:
                    return new CelError("not a JSON value");
            }
        }

        static ICelValue ElementValue(JsonElement element)
        {
            switch (element.ValueKind)
            {
                case JsonValueKind.String:
                    return new CelString(element.GetString()!);
                case JsonValueKind.Number:
                    // TryGetDouble may give an infinity, as for 1e400.
                    return element.TryGetDouble(out var x) ? Double(x) : OutOfRange(element.GetRawText());
                case JsonValueKind.True:
                    return CelvetGlobal.CelBool(true);
                case JsonValueKind.False:
                    return CelvetGlobal.CelBool(false);
                case JsonValueKind.Null:
                    return CelvetGlobal.CelNull;
                case JsonValueKind.Object:
                    return new CelMap(NoItems, NoItems, CelvetGlobal.noKeys, CelvetGlobal.noKeys, null, element);
                case JsonValueKind.Array:
                    return new CelList(NoItems, null, null, element);
                default:
                    return new CelError("not a JSON value: an undefined JsonElement");
            }
        }

        /// A JsonValue's: one parsed holds a JsonElement, and one made
        /// with JsonValue.Create holds a string, a bool, or a number.
        static ICelValue NodeValue(JsonValue value)
        {
            if (value.TryGetValue<JsonElement>(out var element)) return ElementValue(element);
            if (value.TryGetValue<string>(out var s)) return new CelString(s);
            if (value.TryGetValue<bool>(out var b)) return CelvetGlobal.CelBool(b);
            if (value.TryGetValue<double>(out var d)) return Double(d);
            if (value.TryGetValue<float>(out var f)) return Double(f);
            if (value.TryGetValue<decimal>(out var m)) return Double((double)m);
            if (value.TryGetValue<long>(out var l)) return Double(l);
            if (value.TryGetValue<ulong>(out var u)) return Double(u);
            if (value.TryGetValue<int>(out var i)) return Double(i);
            if (value.TryGetValue<uint>(out var ui)) return Double(ui);
            if (value.TryGetValue<short>(out var sh)) return Double(sh);
            if (value.TryGetValue<ushort>(out var us)) return Double(us);
            if (value.TryGetValue<byte>(out var by)) return Double(by);
            if (value.TryGetValue<sbyte>(out var sb)) return Double(sb);
            return new CelError("not a JSON value: a JsonValue of another kind");
        }

        static ICelValue Double(double x)
        {
            return double.IsFinite(x) ? new CelDouble(x) : OutOfRange(x.ToString("R"));
        }

        static ICelValue OutOfRange(string text)
        {
            return new CelError($"JSON number out of range: {text}");
        }

        /// An object's members, one level, in order. JsonElement keeps
        /// repeated names, so each name counts once, at its first place,
        /// with its last value, as std/json's trees have it.
        internal static CelMap ReadHostObject(object json)
        {
            var keys = new List<ICelValue>();
            var values = new List<ICelValue>();
            var index = new Dictionary<string, int>();
            void Add(string name, ICelValue value)
            {
                if (index.TryGetValue(name, out var i))
                {
                    values[i] = value;
                    return;
                }
                index[name] = keys.Count;
                keys.Add(new CelString(name));
                values.Add(value);
            }
            if (json is JsonElement element && element.ValueKind == JsonValueKind.Object)
            {
                foreach (var member in element.EnumerateObject())
                {
                    Add(member.Name, ElementValue(member.Value));
                }
            }
            else if (json is JsonObject node)
            {
                foreach (var (name, value) in Members(node))
                {
                    Add(name, HostValue(value));
                }
            }
            return new CelMap(keys.AsReadOnly(), values.AsReadOnly(), index, CelvetGlobal.noKeys);
        }

        /// A JsonObject's members. JsonNode rejects repeated names, throwing
        /// when an object parsed with them is first used: here, a
        /// CelEvaluationException, as nothing can stand for such a map.
        static JsonObject Members(JsonObject node)
        {
            try
            {
                _ = node.Count;
                return node;
            }
            catch (System.ArgumentException e)
            {
                throw new CelEvaluationException($"JsonObject has repeated names: {e.Message}");
            }
        }

        /// An array's items, one level.
        internal static IReadOnlyList<ICelValue> ReadHostArray(object json)
        {
            var items = new List<ICelValue>();
            if (json is JsonElement element && element.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in element.EnumerateArray())
                {
                    items.Add(ElementValue(item));
                }
            }
            else if (json is JsonArray node)
            {
                foreach (var item in node)
                {
                    items.Add(HostValue(item));
                }
            }
            return items.AsReadOnly();
        }

        /// An object's or an array's size, without reading its values, or
        /// -1: a JsonElement object's names counted once each.
        internal static int HostLength(object json)
        {
            switch (json)
            {
                case JsonElement element when element.ValueKind == JsonValueKind.Array:
                    return element.GetArrayLength();
                case JsonElement element when element.ValueKind == JsonValueKind.Object:
                    var names = new HashSet<string>();
                    foreach (var member in element.EnumerateObject())
                    {
                        names.Add(member.Name);
                    }
                    return names.Count;
                case JsonObject node:
                    return Members(node).Count;
                case JsonArray node:
                    return node.Count;
                default:
                    return -1;
            }
        }

        /// JSON text as System.Text.Json's own values, for tests: a
        /// JsonDocument's root element, and a JsonNode. The document isn't
        /// disposed, so its buffers go to the collector, not back to their
        /// pool.
        internal static IReadOnlyList<object> JsonValuesOf(string text)
        {
            var element = JsonDocument.Parse(text).RootElement;
            var node = JsonNode.Parse(text);
            return Unique(node)
                ? Listed.CreateReadOnlyList<object>(element, node!)
                : Listed.CreateReadOnlyList<object>(element);
        }

        /// Whether a JsonNode has no object with repeated names, which
        /// JsonNode rejects.
        static bool Unique(JsonNode? node)
        {
            try
            {
                switch (node)
                {
                    case JsonObject o:
                        foreach (var (_, value) in o)
                        {
                            if (!Unique(value)) return false;
                        }
                        return true;
                    case JsonArray a:
                        foreach (var value in a)
                        {
                            if (!Unique(value)) return false;
                        }
                        return true;
                    default:
                        return true;
                }
            }
            catch (System.ArgumentException)
            {
                return false;
            }
        }

        /// A JsonObject with repeated names, for tests.
        internal static IReadOnlyList<object> OddJsonValues()
        {
            return Listed.CreateReadOnlyList<object>(JsonNode.Parse("{\"a\": 1, \"a\": 2}")!);
        }
    }
}
