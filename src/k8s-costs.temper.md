# Kubernetes rule costs

Kubernetes bounds what a CRD's rules may cost before it accepts the
CRD, by cel-go's estimate with sizes from the schema: a
[schema](k8s-schemas.temper.md)'s `type` carries them, so a rule
compiled with `self` of that type estimates as Kubernetes' does.

## Sizes

Kubernetes bounds each value by what fits one request, 3 MiB
(`DefaultMaxRequestSizeBytes`), unless the schema bounds it first, as
its `SchemaDeclType` does:

- A string has at most 4 bytes for each character of its `maxLength`,
  or as many as its longest `enum` value, or the request, less its
  quotes; bytes (`byte`) at most `maxLength`, or the request.
  Durations and date-times have at most 32 characters, dates 12.
  `x-kubernetes-int-or-string` counts as a string.
- A list has at most `maxItems` items, or as many of its smallest item
  as fit, with a comma each, and a map at most `maxProperties`
  entries, or as many as fit with the smallest value, its quotes, and
  a key of a character, `:`, and `,`. A map's keys are no size at all,
  as Kubernetes' estimator has them.
- Numbers, booleans, and objects have size 0, as Kubernetes' types
  for them do, so comparing them costs nothing.

Kubernetes' estimator finds sizes by path from the rule's variable,
and has some quirks that change costs, which Celvet keeps
(`CelSchema.ruleEnv()` has them):

- It skips a path's first step, so anything not reached from `self`
  or `oldSelf` (a name that isn't a variable, such as `int`, or an
  item or field of a call's result or a literal, or a loop's variable
  over one) has the root schema's size.
- It finds no field for a map's `m.key`, which is sized by its type
  alone (unbounded for a string).
- `has()` costs nothing beyond its operand.

As rules run, Kubernetes' environment for them builds what's constant
as it compiles them (cel-go's `OptOptimize`), so a constant list or
map literal, `in` on a constant list of scalars, and a conversion of a
literal (`duration('1h')`) cost nothing: see
[free constants](plan.temper.md#free-constants).

The smallest JSON a value takes: `""` for strings and bytes, `"0"`
for durations, a date's or date-time's shortest text with quotes,
`true` (4) for booleans, one digit for numbers and int-or-string, and
`[]` and `{}` for lists and maps, but an object also needs its
required properties that have no default, each with its name, quotes,
`:`, and `,`.

    let maxRequestSize = 3_145_728i64;

    let mapKeyType = CelTypeSpec.stringType.withMaxSize(0);

    let maxElements(s: SchemaNode): Int64? {
      let limits = s.limits;
      let unbounded = maxRequestSize - 2i64;
      if (s.intOrString) { return stringElements(limits.maxLength, null, unbounded); }
      when (s.type) {
        "array" -> do {
          let items = s.items;
          let most = limits.maxItems;
          if (most != null) { atLeastZero(most) } else if (items == null) { null } else {
            unbounded / (minSerializedSize(items) + 1i64) orelse null
          }
        }
        "object" -> do {
          let additional = s.additional;
          let most = limits.maxProperties;
          if (additional == null) { 0i64 } else if (most != null) { atLeastZero(most) } else {
            unbounded / (minSerializedSize(additional) + 6i64) orelse null
          }
        }
        "string" -> when (s.format) {
          "byte" -> do {
            let most = limits.maxLength;
            if (most != null) { atLeastZero(most) } else { unbounded }
          }
          "duration", "date-time" -> 32i64;
          "date" -> 12i64;
          else -> stringElements(limits.maxLength, limits.enumLength, unbounded);
        };
        else -> 0i64;
      }
    }

    let stringElements(maxLength: Int64?, enumLength: Int64?, unbounded: Int64): Int64 {
      if (maxLength != null) { atLeastZero(maxLength) * 4i64 } else { enumLength ?? unbounded }
    }

    let atLeastZero(n: Int64): Int64 { if (n < 0i64) { 0i64 } else { n } }

    let minSerializedSize(s: SchemaNode): Int64 {
      if (s.intOrString) { return 1i64; }
      when (s.type) {
        "object" -> do {
          if (s.additional != null) { return 2i64; }
          var size = 2i64;
          for (let p of s.properties ?? []) {
            if (p.schema.exposed && !p.schema.limits.hasDefault && isOneOf(p.name, s.limits.required)) {
              size += utf8Size(p.name).toInt64() + minSerializedSize(p.schema) + 4i64;
            }
          }
          size
        }
        "string" -> when (s.format) {
          "duration" -> 3i64;
          "date" -> 12i64;
          "date-time" -> 21i64;
          else -> 2i64;
        };
        "boolean" -> 4i64;
        "array" -> 2i64;
        else -> 1i64;
      }
    }

A size as Celvet's estimates hold one, at most `CelCostEstimate.unbounded`.

    let sizeLimit(n: Int64): Int {
      if (n >= CelCostEstimate.unbounded.toInt64()) { CelCostEstimate.unbounded } else { n.toInt32() orelse CelCostEstimate.unbounded }
    }

## Tests

What `rule` costs as it runs on `data`, as Kubernetes runs CRD rules.

    let ruleRunCost(schemaText: String, data: String, rule: String): String {
      let schema = schemaOf(schemaText);
      let vars = new MapBuilder<String, CelValue>();
      vars.set("self", schema.value(jsonOf(data)) orelse panic());
      let program = CelProgram.compile(rule, schema.ruleEnv()) orelse panic();
      let d = program.evaluateDetails(vars, noImplementations, CelCostEstimate.unbounded);
      "${d.value?.toString() ?? d.error?.message ?? ""} ${(d.actualCost ?? -1).toString()}"
    }

    test("kubernetes runtime costs with free constants") {
      let schema = "{'type': 'object', 'properties': {'x': {'type': 'integer'}, 's': {'type': 'string'}}}";
      let data = "{'x': 2, 's': 'ab'}";
      assert(ruleRunCost(schema, data, "[1, 2, 3].size() == 3") == "true 2");
      assert(ruleRunCost(schema, data, "{'a': [1]}.a == [1]") == "true 2");
      assert(ruleRunCost(schema, data, "self.x in [1, 2, 3]") == "true 2");
      assert(ruleRunCost(schema, data, "self.s in ['ab', 'cd']") == "true 2");
      assert(ruleRunCost(schema, data, "b'a' in [b'a', b'b', b'c']") == "true 3");
      assert(ruleRunCost(schema, data, "self.x in [1, self.x]") == "true 16");
      assert(ruleRunCost(schema, data, "duration('1h') < duration('2h')") == "true 1");
      assert(ruleRunCost(schema, data, "int(self.s.size()) == 2") == "true 5");
    }

The cost of `rule` with `self` and `oldSelf` of `schemaText`'s type,
as Kubernetes compiles CRD rules.

    let ruleMaxCost(schemaText: String, rule: String): String {
      do {
        let schema = schemaOf(schemaText);
        CelProgram.compile(rule, schema.ruleEnv()).estimateCost().max.toString()
      } catch (e) {
        "error(${e.message})"
      }
    }

    let costMatches(got: String, want: String): Boolean {
      if (startsWithText(want, "at least ")) {
        let least = want.split(" ")[2].toInt32() orelse panic();
        let n = got.toInt32() orelse -1;
        return n >= least;
      }
      got == want
    }

Kubernetes' `TestCostEstimation` (in `cel/compilation_test.go`): each
case's rule on its schema without limits and with them, and the most
it may cost each way. Kubernetes' costs past Celvet's ceiling, 2^31 -
1, are that ceiling here; "at least" cases must pass Kubernetes'
test limit.

    test("kubernetes cost estimation") {
      let failures = new ListBuilder<String>();
      for (let c of [
        ["number array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'number'}}", "4718591", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 10}", "32"],
        ["string array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'string'}}", "3145727", "{'type': 'array', 'items': {'type': 'string'}, 'maxItems': 20}", "62"],
        ["boolean array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'boolean'}}", "1887437", "{'type': 'array', 'items': {'type': 'boolean'}, 'maxItems': 5}", "17"],
        ["array of number arrays with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}}", "3145727", "{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}, 'maxItems': 100}", "302"],
        ["array of objects with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}}", "555128", "{'type': 'array', 'items': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}, 'maxItems': 50}", "152"],
        ["map of numbers with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'number'}}", "1348169", "{'type': 'object', 'additionalProperties': {'type': 'number'}, 'maxProperties': 10}", "32"],
        ["map of strings with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'string'}}", "1179647", "{'type': 'object', 'additionalProperties': {'type': 'string'}, 'maxProperties': 3}", "11"],
        ["map of booleans with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'boolean'}}", "943718", "{'type': 'object', 'additionalProperties': {'type': 'boolean'}, 'maxProperties': 100}", "302"],
        ["string with contains", "self.contains('test')", "{'type': 'string'}", "314574", "{'type': 'string', 'maxLength': 10}", "5"],
        ["string with startsWith", "self.startsWith('test')", "{'type': 'string'}", "2", "{'type': 'string', 'maxLength': 15}", "2"],
        ["string with endsWith", "self.endsWith('test')", "{'type': 'string'}", "2", "{'type': 'string', 'maxLength': 30}", "2"],
        ["concat string", "size(self + \"hello\") > size(\"hello\")", "{'type': 'string'}", "314578", "{'type': 'string', 'maxLength': 4}", "7"],
        ["index of array with numbers", "self[1] == 0.0", "{'type': 'array', 'items': {'type': 'number'}}", "2", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 5000}", "2"],
        ["index of array with strings", "self[1] == self[1]", "{'type': 'array', 'items': {'type': 'string'}}", "314577", "{'type': 'array', 'items': {'type': 'string'}, 'maxItems': 8}", "314577"],
        ["O(n^2) loop with numbers", "self.all(x, self.all(y, true))", "{'type': 'array', 'items': {'type': 'number'}}", "at least 100000000", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 10}", "352"],
        ["O(n^3) loop with numbers", "self.all(x, self.all(y, self.all(z, true)))", "{'type': 'array', 'items': {'type': 'number'}}", "at least 100000000", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 10}", "3552"],
        ["regex matches simple", "self.matches(\"x\")", "{'type': 'string'}", "314574", "{'type': 'string', 'maxLength': 50}", "22"],
        ["regex matches empty string", "\"\".matches(\"(((((((((())))))))))[0-9]\")", "{'type': 'string'}", "7", "{'type': 'string', 'maxLength': 10}", "7"],
        ["regex matches empty regex", "self.matches(\"\")", "{'type': 'string'}", "1", "{'type': 'string', 'maxLength': 100}", "1"],
        ["map of strings with value length", "self.all(x, x.contains(self[x]))", "{'type': 'object', 'additionalProperties': {'type': 'string'}}", "2752507", "{'type': 'object', 'additionalProperties': {'type': 'string', 'maxLength': 10}, 'maxProperties': 10}", "72"],
        ["set array maxLength to zero", "self[3] == 0.0", "{'type': 'array', 'items': {'type': 'number'}}", "2", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 0}", "2"],
        ["set map maxLength to zero", "self[\"x\"] == 0.0", "{'type': 'object', 'additionalProperties': {'type': 'number'}}", "2", "{'type': 'object', 'additionalProperties': {'type': 'number'}, 'maxProperties': 0}", "2"],
        ["set string maxLength to zero", "self == \"x\"", "{'type': 'string'}", "2", "{'type': 'string', 'maxLength': 0}", "1"],
        ["set bytes maxLength to zero", "self == b\"x\"", "{'type': 'string', 'format': 'byte'}", "2", "{'type': 'string', 'format': 'byte', 'maxLength': 0}", "1"],
        ["set maxLength greater than estimated maxLength", "self.all(x, x == 0.0)", "{'type': 'array', 'items': {'type': 'number'}}", "6291454", "{'type': 'array', 'items': {'type': 'number'}, 'maxItems': 6291456}", "25165826"],
        ["nested types with root rule with all supporting maxLength", "self.all(x, x[\"y\"].required == \"z\")", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}}}", "7340027", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required'], 'maxProperties': 10}, 'maxProperties': 10}, 'maxItems': 10}", "72"],
        ["nested types with root rule with one supporting maxLength", "self.all(x, x[\"y\"].required == \"z\")", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}}}", "7340027", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}, 'maxProperties': 10}}", "7340027"],
        ["int-or-string array with all", "self.all(x, true)", "{'type': 'array', 'items': {'x-kubernetes-int-or-string': true}}", "4718591", "{'type': 'array', 'items': {'x-kubernetes-int-or-string': true}, 'maxItems': 10}", "32"],
        ["index of array with int-or-strings", "self[0] == 5", "{'type': 'array', 'items': {'x-kubernetes-int-or-string': true}}", "3", "{'type': 'array', 'items': {'x-kubernetes-int-or-string': true}, 'maxItems': 10}", "3"],
        ["index of array with booleans", "self[0] == false", "{'type': 'array', 'items': {'type': 'boolean'}}", "2", "{'type': 'array', 'items': {'type': 'boolean'}, 'maxItems': 25}", "2"],
        ["index of array of objects", "self[0] == null", "{'type': 'array', 'items': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}}", "2", "{'type': 'array', 'items': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}, 'maxItems': 422}", "2"],
        ["index of array of array of numnbers", "self[0][0] == -1.0", "{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}}", "3", "{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'number'}}, 'maxItems': 51}", "3"],
        ["array of number maps with all", "self.all(x, x.y == 25.2)", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'number'}}}", "6291452", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'number'}}, 'maxItems': 12}", "74"],
        ["index of array of number maps", "self[0].x > 2.0", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'number'}}}", "4", "{'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'number'}}, 'maxItems': 3000}", "4"],
        ["duration array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'string', 'format': 'duration'}}", "2359295", "{'type': 'array', 'items': {'type': 'string', 'format': 'duration'}, 'maxItems': 5}", "17"],
        ["index of duration array", "self[0].getHours() == 2", "{'type': 'array', 'items': {'type': 'string', 'format': 'duration'}}", "4", "{'type': 'array', 'items': {'type': 'string', 'format': 'duration'}, 'maxItems': 525}", "4"],
        ["date array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'string', 'format': 'date'}}", "725936", "{'type': 'array', 'items': {'type': 'string', 'format': 'date'}, 'maxItems': 15}", "47"],
        ["index of date array", "self[2].getDayOfMonth() == 13", "{'type': 'array', 'items': {'type': 'string', 'format': 'date'}}", "4", "{'type': 'array', 'items': {'type': 'string', 'format': 'date'}, 'maxItems': 42}", "4"],
        ["date-time array with all", "self.all(x, true)", "{'type': 'array', 'items': {'type': 'string', 'format': 'date-time'}}", "428963", "{'type': 'array', 'items': {'type': 'string', 'format': 'date-time'}, 'maxItems': 25}", "77"],
        ["index of date-time array", "self[2].getMinutes() == 45", "{'type': 'array', 'items': {'type': 'string', 'format': 'date-time'}}", "4", "{'type': 'array', 'items': {'type': 'string', 'format': 'date-time'}, 'maxItems': 99}", "4"],
        ["map of int-or-strings with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'x-kubernetes-int-or-string': true}}", "1348169", "{'type': 'object', 'additionalProperties': {'x-kubernetes-int-or-string': true}, 'maxProperties': 15}", "47"],
        ["map of objects with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}}", "428963", "{'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'required': {'type': 'string'}, 'optional': {'type': 'string'}}, 'required': ['required']}, 'maxProperties': 20}", "62"],
        ["map of number maps with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'object', 'additionalProperties': {'type': 'number'}}}", "1179647", "{'type': 'object', 'additionalProperties': {'type': 'object', 'additionalProperties': {'type': 'number'}}, 'maxProperties': 10}", "32"],
        ["map of number arrays with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'number'}}}", "1179647", "{'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'number'}}, 'maxProperties': 25}", "77"],
        ["map of durations with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'duration'}}", "1048577", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'duration'}, 'maxProperties': 5}", "17"],
        ["map of dates with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date'}}", "524288", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date'}, 'maxProperties': 10}", "32"],
        ["map of date-times with all", "self.all(x, true)", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date-time'}}", "349526", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date-time'}, 'maxProperties': 25}", "77"],
        ["extended library regex find", "self.find('[0-9]+') == ''", "{'type': 'string'}", "629147", "{'type': 'string', 'maxLength': 10}", "11"],
        ["extended library join", "self.join(' ') == 'aa bb'", "{'type': 'array', 'items': {'type': 'string'}}", "2147483647", "{'type': 'array', 'items': {'type': 'string', 'maxLength': 10}, 'maxItems': 10}", "43"],
        ["extended library isSorted", "self.isSorted() == true", "{'type': 'array', 'items': {'type': 'string'}}", "2147483647", "{'type': 'array', 'items': {'type': 'string', 'maxLength': 10}, 'maxItems': 10}", "52"],
        ["extended library replace", "self.str.replace(self.before, self.after) == 'does not matter'", "{'type': 'object', 'properties': {'str': {'type': 'string'}, 'before': {'type': 'string', 'maxLength': 2}, 'after': {'type': 'string', 'maxLength': 4}}}", "629154", "{'type': 'object', 'properties': {'str': {'type': 'string', 'maxLength': 4}, 'before': {'type': 'string', 'maxLength': 2}, 'after': {'type': 'string', 'maxLength': 4}}}", "12"],
        ["extended library split", "self.str.split(self.separator) == []", "{'type': 'object', 'properties': {'str': {'type': 'string'}, 'separator': {'type': 'string'}}}", "629160", "{'type': 'object', 'properties': {'str': {'type': 'string', 'maxLength': 10}, 'separator': {'type': 'string', 'maxLength': 10}}}", "22"],
        ["extended library lowerAscii", "self.lowerAscii() == 'lower!'", "{'type': 'string'}", "314575", "{'type': 'string', 'maxLength': 10}", "6"],
        ["check cost of size call", "oldSelf.size() == self.size()", "{'type': 'object', 'additionalProperties': {'type': 'integer'}}", "5", "{'type': 'object', 'additionalProperties': {'type': 'integer'}, 'maxProperties': 10}", "5"],
        ["check cost of timestamp comparison", "self[\"a\"] == self[\"b\"]", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date-time'}}", "8", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'date-time'}, 'maxProperties': 7}", "8"],
        ["check cost of duration comparison", "self[\"c\"] == self[\"d\"]", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'duration'}}", "8", "{'type': 'object', 'additionalProperties': {'type': 'string', 'format': 'duration'}, 'maxProperties': 42}", "8"],
        ["enums with maxLength equals to the longest possible value", "self.contains('A')", "{'type': 'string', 'enum': ['A', 'B', 'C', 'LongValue']}", "2", "{'type': 'string', 'enum': ['A', 'B', 'C', 'LongValue'], 'maxLength': 1000}", "401"],
        ["IntOrString type with quantity rule", "isQuantity(self)", "{'x-kubernetes-int-or-string': true}", "314574", "{'x-kubernetes-int-or-string': true, 'maxLength': 20}", "9"],
      ]) {
        for (let k of [2, 4]) {
          let got = ruleMaxCost(c[k], c[1]);
          if (!costMatches(got, c[k + 1])) { failures.add("${c[0]} (${if (k == 2) { "calc" } else { "set" }}): ${got}, not ${c[k + 1]}"); }
        }
      }
      let text = failures.join("\n", fn (s: String): String { s });
      assert(text == "") { text };
    }

Kubernetes' `TestCelEstimatedCostStability` (in
`cel/celcoststability_test.go`): rules on the schemas of its
validation cases, and the most each may cost.

    let costCase(failures: ListBuilder<String>, schemaText: String, rules: List<List<String>>): Void {
      for (let r of rules) {
        let got = ruleMaxCost(schemaText, r[0]);
        if (got != r[1]) { failures.add("${r[0]}: ${got}, not ${r[1]}"); }
      }
    }

    let failureText(failures: ListBuilder<String>): String { failures.join("\n", fn (s: String): String { s }) }

    test("kubernetes estimated costs: integers") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'integer'}, 'val3': {'type': 'integer', 'format': 'int32'}, 'val4': {'type': 'integer', 'format': 'int32'}, 'val5': {'type': 'integer', 'format': 'int64'}, 'val6': {'type': 'integer', 'format': 'int64'}}}", [
        ["self.val1 == 9223372036854775807 && 9223372036854775807 == self.val1 && self.val1 == self.val2", "8"],
        ["self.val1 == self.val6", "4"],
        ["type(self.val1) == int", "4"],
        ["self.val3 + 1 == 2147483647 + 1", "5"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: numbers") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'number'}, 'val2': {'type': 'number'}, 'val3': {'type': 'number', 'format': 'float'}, 'val4': {'type': 'number', 'format': 'float'}, 'val5': {'type': 'number', 'format': 'double'}, 'val6': {'type': 'number', 'format': 'double'}, 'val7': {'type': 'number', 'format': 'double'}}}", [
        ["self.val1 == 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 && 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 == self.val1 && self.val1 == self.val2", "8"],
        ["self.val1 == self.val6", "4"],
        ["type(self.val1) == double", "4"],
        ["type(self.val7) == double", "4"],
        ["self.val7 == 1.0", "2"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: numeric comparisons") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'number'}, 'val3': {'type': 'number', 'format': 'float'}, 'val4': {'type': 'number', 'format': 'double'}, 'val5': {'type': 'number'}, 'val6': {'type': 'number', 'format': 'float'}, 'val7': {'type': 'number', 'format': 'double'}}}", [
        ["double(self.val1) < self.val4", "6"],
        ["self.val1 < int(self.val4)", "6"],
        ["double(self.val1) < self.val5", "6"],
        ["self.val1 < int(self.val5)", "6"],
        ["double(self.val1) < self.val6", "6"],
        ["self.val1 < int(self.val6)", "6"],
        ["double(5) < 10.0", "2"],
        ["5 < int(10.0)", "2"],
        ["double(self.val1) < 10.0", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: unicode strings") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", [
        ["self.val1 == 'Rook takes 👑' && 'Rook takes 👑' == self.val1 && self.val1 == self.val2", "314585"],
        ["self.val1.startsWith('Rook')", "3"],
        ["!self.val1.startsWith('knight')", "4"],
        ["self.val1.matches('^[^0-9]*\$')", "943721"],
        ["!self.val1.matches('^[0-9]*\$')", "629149"],
        ["type(self.val1) == string", "4"],
        ["size(self.val1) == 12", "4"],
        ["self.val1.charAt(3) == 'k'", "4"],
        ["self.val1.indexOf('o') == 1", "314576"],
        ["self.val1.indexOf('o', 2) == 2", "314576"],
        ["self.val1.replace(' ', 'x') == 'Rookxtakesx👑'", "629150"],
        ["self.val1.replace(' ', 'x', 1) == 'Rookxtakes 👑'", "629150"],
        ["self.val1.split(' ') == ['Rook', 'takes', '👑']", "629159"],
        ["self.val1.split(' ', 2) == ['Rook', 'takes 👑']", "629159"],
        ["self.val1.substring(5) == 'takes 👑'", "314576"],
        ["self.val1.substring(0, 4) == 'Rook'", "314576"],
        ["self.val1.substring(4, 10).trim() == 'takes'", "629149"],
        ["self.val1.upperAscii() == 'ROOK TAKES 👑'", "314577"],
        ["self.val1.lowerAscii() == 'rook takes 👑'", "314577"],
        ["self.val1.lowerAscii() == self.val1.lowerAscii()", "943723"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: split result elements") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string'}}}", [
        ["self.val1.split('/')[1].matches('^[a-z]+\$')", "629151"],
        ["self.val1.split('/', 2)[1].matches('^[a-z]+\$')", "629151"],
        ["self.val1.split('/')[1].trim().matches('^[a-z]+\$')", "629151"],
        ["self.val1.split('/')[1].matches('^[A-Za-z0-9]([-A-Za-z0-9_.]*[A-Za-z0-9])?\$')", "629160"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: split result elements with bounded string") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'maxLength': 10}}}", [
        ["self.val1.split('/')[1].matches('^[a-z]+\$')", "13"],
        ["self.val1.split('/', 2)[1].matches('^[a-z]+\$')", "13"],
        ["self.val1.split('/')[1].trim().matches('^[a-z]+\$')", "13"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: split result elements at root") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'string'}", [
        ["self.split('/')[1].matches('^[a-z]+\$')", "1258294"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: findAll result elements") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string'}}}", [
        ["self.val1.findAll('[a-z]+')[0].matches('^[a-z]+\$')", "629151"],
        ["self.val1.findAll('[a-z]+', 1)[0].matches('^[a-z]+\$')", "629151"],
        ["self.val1.findAll('[a-z]+')[0].trim().matches('^[a-z]+\$')", "629151"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: findAll result elements with bounded string") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'maxLength': 10}}}", [
        ["self.val1.findAll('[a-z]+')[0].matches('^[a-z]+\$')", "15"],
        ["self.val1.findAll('[a-z]+', 1)[0].matches('^[a-z]+\$')", "15"],
        ["self.val1.findAll('[a-z]+')[0].trim().matches('^[a-z]+\$')", "15"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: findAll result elements at root") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'string'}", [
        ["self.findAll('[a-z]+')[0].matches('^[a-z]+\$')", "1258294"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: escaped strings") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", [
        ["self.val1 == 'l1\\nl2' && 'l1\\nl2' == self.val1 && self.val1 == self.val2", "314583"],
        ["self.val1 == '''l1\nl2'''", "3"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: bytes") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'byte'}, 'val2': {'type': 'string', 'format': 'byte'}}}", [
        ["self.val1 == self.val2", "314577"],
        ["self.val1 == b'AB'", "3"],
        ["type(self.val1) == bytes", "4"],
        ["size(self.val1) == 2", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: booleans") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'boolean'}, 'val2': {'type': 'boolean'}, 'val3': {'type': 'boolean'}, 'val4': {'type': 'boolean'}}}", [
        ["self.val1 == true && true == self.val1 && self.val1 == self.val2", "8"],
        ["self.val1 != self.val4", "4"],
        ["type(self.val1) == bool", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: duration format") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'duration'}, 'val2': {'type': 'string', 'format': 'duration'}}}", [
        ["self.val1 == duration('1h2m3s4ms') && duration('1h2m3s4ms') == self.val1 && self.val1 == self.val2", "16"],
        ["self.val1 == duration('1h2m') + duration('3s4ms')", "6"],
        ["self.val1.getHours() == 1", "4"],
        ["type(self.val1) == google.protobuf.Duration", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: date format") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'date'}, 'val2': {'type': 'string', 'format': 'date'}}}", [
        ["self.val1 == timestamp('1997-07-16T00:00:00.000Z') && timestamp('1997-07-16T00:00:00.000Z') == self.val1 && self.val1 == self.val2", "14"],
        ["self.val1.getDate() == 16", "4"],
        ["type(self.val1) == google.protobuf.Timestamp", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: date-time format") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'date-time'}, 'val2': {'type': 'string', 'format': 'date-time'}}}", [
        ["self.val1 == timestamp('2011-08-18T19:03:37.010+01:00') && timestamp('2011-08-18T19:03:37.010+01:00') == self.val1 && self.val1 == self.val2", "16"],
        ["self.val1 == timestamp('2011-08-18T00:00:00.000+01:00') + duration('19h3m37s10ms')", "6"],
        ["self.val1.getDate('01:00') == 18", "4"],
        ["type(self.val1) == google.protobuf.Timestamp", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: enums") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'enumStr': {'type': 'string', 'enum': ['Pending', 'Available', 'Bound', 'Released', 'Failed']}}}", [
        ["self.enumStr == 'Pending'", "3"],
        ["self.enumStr in ['Pending', 'Available']", "14"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: conversions") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'number'}, 'val3': {'type': 'number'}, 'val4': {'type': 'number'}, 'val5': {'type': 'boolean'}, 'val6': {'type': 'string'}, 'val7': {'type': 'string', 'format': 'byte'}, 'val8': {'type': 'string'}, 'val9': {'type': 'string', 'format': 'duration'}, 'val10': {'type': 'string'}, 'val11': {'type': 'string', 'format': 'date-time'}, 'val12': {'type': 'string'}, 'val13': {'type': 'string', 'format': 'date'}}}", [
        ["int(self.val2) == self.val1", "5"],
        ["double(self.val1) == self.val2", "5"],
        ["bytes(self.val6) == self.val7", "629150"],
        ["string(self.val1) == self.val6", "314578"],
        ["string(self.val4) == '10.5'", "4"],
        ["string(self.val7) == self.val6", "629150"],
        ["duration(self.val8) == self.val9", "6"],
        ["timestamp(self.val10) == self.val11", "6"],
        ["string(self.val11) == self.val10", "314578"],
        ["timestamp(self.val12) == self.val13", "6"],
        ["string(self.val13) == self.val12", "314578"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: lists") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'val2': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["self.val1 == [1, 2, 3] && [1, 2, 3] == self.val1 && self.val1 == self.val2", "157317"],
        ["1 in self.val1", "1572865"],
        ["self.val2[0] in self.val1", "1572868"],
        ["!(0 in self.val1)", "1572866"],
        ["self.val1 + self.val2 == [1, 2, 3, 1, 2, 3]", "16"],
        ["self.val1 + [4, 5] == [1, 2, 3, 4, 5]", "24"],
        ["has(self.val1)", "1"],
        ["has(self.val1) && has(self.val2)", "2"],
        ["!has(self.val1)", "2"],
        ["self.val1.all(k, size(self.val1) > 0)", "11010044"],
        ["self.val1.exists_one(k, self.val1 == [2])", "23592949"],
        ["!self.val1.exists_one(k, size(self.val1) > 0)", "9437183"],
        ["size(self.val1) == 2", "4"],
        ["size(self.val1.filter(k, size(self.val1) > 1)) == 1", "26738686"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: listSets") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'set'}, 'val2': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'set'}}}", [
        ["self.val1 == ['c', 'b', 'a']", "13"],
        ["self.val1 == self.val2", "104862"],
        ["'a' in self.val1", "1048577"],
        ["self.val2[0] in self.val1", "1048580"],
        ["!('x' in self.val1)", "1048578"],
        ["self.val1 + self.val2 == ['a', 'b', 'c']", "16"],
        ["self.val1 + ['c', 'd'] == ['a', 'b', 'c', 'd']", "24"],
        ["has(self.val1)", "1"],
        ["has(self.val1) && has(self.val2)", "2"],
        ["!has(self.val1)", "2"],
        ["self.val1.all(k, size(self.val1) > 0)", "7340028"],
        ["self.val1.exists_one(k, self.val1 == ['a'])", "15728629"],
        ["!self.val1.exists_one(k, size(self.val1) > 0)", "6291455"],
        ["size(self.val1) == 2", "4"],
        ["size(self.val1.filter(k, size(self.val1) > 1)) == 1", "17825790"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: listMaps") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k']}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["self.objs[0] == self.objs[1]", "104864"],
        ["self.objs[0] + self.objs[2] == self.objs[2]", "104868"],
        ["self.objs[2] + self.objs[0] == self.objs[0]", "104868"],
        ["self.objs[0] == [self.objs[0][0], self.objs[0][1]]", "22"],
        ["self.objs[0] == [self.objs[0][1], self.objs[0][0]]", "22"],
        ["self.objs[2] + [self.objs[0][0], self.objs[0][1]] == self.objs[0]", "104883"],
        ["size(self.objs[0] + [self.objs[3][0]]) == 3", "20"],
        ["has(self.objs)", "1"],
        ["has(self.objs) && has(self.objs)", "2"],
        ["!has(self.objs)", "2"],
        ["self.objs[0].all(k, size(self.objs[0]) > 0)", "8388604"],
        ["self.objs[0].exists_one(k, size(self.objs[0]) > 0)", "7340030"],
        ["!self.objs[0].exists_one(k, size(self.objs[0]) > 0)", "7340031"],
        ["size(self.objs[0]) == 2", "5"],
        ["size(self.objs[0].filter(k, size(self.objs[0]) > 1)) == 1", "18874366"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: maps") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'val2': {'type': 'object', 'additionalProperties': {'type': 'string'}}}}", [
        ["self.val1 == self.val2", "39326"],
        ["'k1' in self.val1", "3"],
        ["!('k3' in self.val1)", "4"],
        ["self.val1 == {'k1': 'a', 'k2': 'b'}", "33"],
        ["has(self.val1)", "1"],
        ["has(self.val1) && has(self.val2)", "2"],
        ["!has(self.val1)", "2"],
        ["self.val1.all(k, size(self.val1) > 0)", "2752508"],
        ["self.val1.exists_one(k, size(self.val1) > 0)", "2359294"],
        ["!self.val1.exists_one(k, size(self.val1) > 0)", "2359295"],
        ["size(self.val1) == 2", "4"],
        ["size(self.val1.filter(k, size(self.val1) > 1)) == 1", "6684670"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: objects") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'object', 'properties': {'f1': {'type': 'string'}, 'f2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["self.objs[0] == self.objs[1]", "6"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: object access") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'a': {'type': 'object', 'properties': {'b': {'type': 'integer'}, 'c': {'type': 'integer'}, 'd': {'type': 'integer', 'nullable': true}}}, 'a1': {'type': 'object', 'properties': {'b1': {'type': 'object', 'properties': {'c1': {'type': 'integer'}}}, 'd2': {'type': 'object', 'properties': {'e2': {'type': 'integer'}}}}}}}", [
        ["has(self.a.b)", "2"],
        ["has(self.a1.b1.c1)", "3"],
        ["!(has(self.a1.d2) && has(self.a1.d2.e2))", "6"],
        ["!has(self.a1.d2)", "3"],
        ["has(self.a)", "1"],
        ["has(self.a) && has(self.a1)", "2"],
        ["!has(self.a)", "2"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: map access") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val': {'type': 'object', 'additionalProperties': {'type': 'integer'}}}}", [
        ["!('a' in self.val)", "4"],
        ["'b' in self.val", "3"],
        ["!('c' in self.val)", "4"],
        ["'d' in self.val", "3"],
        ["!has(self.val.a)", "3"],
        ["has(self.val.b)", "2"],
        ["!has(self.val.c)", "3"],
        ["has(self.val.d)", "2"],
        ["self.val.all(k, self.val[k] > 0)", "3595115"],
        ["self.val.exists_one(k, self.val[k] == 2)", "2696338"],
        ["!self.val.exists_one(k, self.val[k] > 0)", "3145728"],
        ["size(self.val) == 2", "4"],
        ["size(self.val.filter(k, self.val[k] > 1)) == 1", "8089017"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: listMap access") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'listMap': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}, 'v2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k']}}}", [
        ["has(self.listMap[0].v)", "3"],
        ["self.listMap.all(m, m.k.startsWith('a'))", "6291453"],
        ["self.listMap.all(m, !has(m.v2) || m.v2 == 'z')", "8388603"],
        ["self.listMap.exists(m, m.k.endsWith('1'))", "7340028"],
        ["self.listMap.exists_one(m, m.k == 'a3')", "5242879"],
        ["!self.listMap.all(m, m.k.endsWith('1'))", "6291454"],
        ["!self.listMap.exists(m, m.v == 'x')", "7340029"],
        ["!self.listMap.exists_one(m, m.k.startsWith('a'))", "5242880"],
        ["size(self.listMap.filter(m, m.k == 'a1')) == 1", "16777215"],
        ["self.listMap.exists(m, m.k == 'a1' && m.v == 'b1')", "10485753"],
        ["self.listMap.map(m, m.v).exists(v, v == 'b1')", "19922939"],
        ["self.listMap.exists(m, has(m.v2) && m.v2 == 'z')", "8388603"],
        ["!self.listMap.all(m, has(m.v2) && m.v2 != 'z')", "7340029"],
        ["self.listMap.exists_one(m, has(m.v2) && m.v2 == 'z')", "6291454"],
        ["self.listMap.filter(m, has(m.v2) && m.v2 == 'z').size() == 1", "17825790"],
        ["self.listMap.map(m, has(m.v2) && m.v2 == 'z', m.v2).size() == 1", "18874365"],
        ["self.listMap.filter(m, has(m.v2) && m.v2 == 'z').map(m, m.v2).size() == 1", "32505851"],
        ["self.listMap.exists(m, m.v2 == 'z')", "7340028"],
        ["!self.listMap.all(m, m.v2 != 'z')", "6291454"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: list access") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'array': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["2 in self.array", "1572865"],
        ["self.array.all(e, e > 0)", "7864318"],
        ["self.array.exists(e, e > 2)", "9437181"],
        ["self.array.exists_one(e, e > 4)", "6291456"],
        ["!self.array.all(e, e < 2)", "7864319"],
        ["!self.array.exists(e, e < 0)", "9437182"],
        ["!self.array.exists_one(e, e == 2)", "4718594"],
        ["self.array.all(e, e < 100)", "7864318"],
        ["size(self.array.filter(e, e%2 == 0)) == 3", "25165823"],
        ["self.array.map(e, e * 20).filter(e, e > 50).exists(e, e == 60)", "53477367"],
        ["size(self.array) == 8", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: listSet access") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'set': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["3 in self.set", "1572865"],
        ["self.set.all(e, e > 0)", "7864318"],
        ["self.set.exists(e, e > 3)", "9437181"],
        ["self.set.exists_one(e, e == 3)", "4718593"],
        ["!self.set.all(e, e < 3)", "7864319"],
        ["!self.set.exists(e, e < 0)", "9437182"],
        ["!self.set.exists_one(e, e > 3)", "6291457"],
        ["self.set.all(e, e < 10)", "7864318"],
        ["size(self.set.filter(e, e%2 == 0)) == 2", "25165823"],
        ["self.set.map(e, e * 20).filter(e, e > 50).exists_one(e, e == 60)", "50331642"],
        ["size(self.set) == 5", "4"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: typemeta and objectmeta access specified") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}}}}}", [
        ["self.kind == 'Pod'", "3"],
        ["self.apiVersion == 'v1'", "3"],
        ["self.metadata.name == 'foo'", "4"],
        ["self.metadata.generateName == 'pickItForMe'", "5"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: embedded object") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true}}}", [
        ["self.embedded.kind == 'Pod'", "4"],
        ["self.embedded.apiVersion == 'v1'", "4"],
        ["self.embedded.metadata.name == 'foo'", "5"],
        ["self.embedded.metadata.generateName == 'pickItForMe'", "6"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: embedded object with properties") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true, 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}}}, 'spec': {'type': 'object', 'properties': {'field1': {'type': 'string'}}}}}}}", [
        ["self.embedded.kind == 'Pod'", "4"],
        ["self.embedded.apiVersion == 'v1'", "4"],
        ["self.embedded.metadata.name == 'foo'", "5"],
        ["self.embedded.metadata.generateName == 'pickItForMe'", "6"],
        ["self.embedded.spec.field1 == 'a'", "5"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: embedded object with preserve unknown") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true, 'x-kubernetes-preserve-unknown-fields': true}}}", [
        ["self.embedded.kind == 'Pod'", "4"],
        ["self.embedded.apiVersion == 'v1'", "4"],
        ["self.embedded.metadata.name == 'foo'", "5"],
        ["self.embedded.metadata.generateName == 'pickItForMe'", "6"],
        ["has(self.embedded)", "1"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: string in intOrString") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true}}}", [
        ["type(self.something) == int ? self.something == 1 : self.something == '25%'", "7"],
        ["type(self.something) == string && self.something == '25%'", "7"],
        ["self.something == '25%'", "3"],
        ["self.something != 1", "3"],
        ["self.something == 1 || self.something == '25%'", "6"],
        ["self.something == '25%' || self.something == 1", "6"],
        ["self.something != ['anything']", "13"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: int in intOrString") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true}}}", [
        ["type(self.something) == int ? self.something == 1 : self.something == '25%'", "7"],
        ["type(self.something) == int && self.something == 1", "7"],
        ["self.something == 1", "3"],
        ["self.something != 'some string'", "4"],
        ["self.something == 1 || self.something == '25%'", "6"],
        ["self.something == '25%' || self.something == 1", "6"],
        ["self.something != ['anything']", "13"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: null in intOrString") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true, 'nullable': true}}}", [
        ["!has(self.something)", "2"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: percent comparison using intOrString") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'min': {'x-kubernetes-int-or-string': true}, 'current': {'type': 'integer'}, 'available': {'type': 'integer'}}}", [
        ["type(self.min) == string && self.min.matches(r'(\\d+(\\.\\d+)?%)')", "1258298"],
        ["type(self.min) == int ? self.current <= self.min : double(self.current) / double(self.available) >= double(self.min.replace('%', '')) / 100.0", "629162"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: preserve unknown fields") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'withUnknown': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true}, 'withUnknownList': {'type': 'array', 'items': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true}, 'x-kubernetes-list-type': 'atomic'}, 'withUnknownFieldList': {'type': 'array', 'items': {'type': 'object', 'properties': {'fieldOfUnknownType': {'x-kubernetes-preserve-unknown-fields': true}}}, 'x-kubernetes-list-type': 'atomic'}, 'anyvalList': {'type': 'array', 'items': {'x-kubernetes-preserve-unknown-fields': true}, 'x-kubernetes-list-type': 'atomic'}, 'anyvalMap': {'type': 'object', 'additionalProperties': {'x-kubernetes-preserve-unknown-fields': true}}, 'anyvalField1': {'x-kubernetes-preserve-unknown-fields': true}, 'anyvalField2': {'x-kubernetes-preserve-unknown-fields': true}}}", [
        ["has(self.withUnknown)", "1"],
        ["self.withUnknownList.size() == 5", "4"],
        ["self.withUnknownList[0] != self.withUnknownList[1]", "6"],
        ["self.withUnknownList[1] == self.withUnknownList[2]", "6"],
        ["self.withUnknownList[3] == self.withUnknownList[4]", "6"],
        ["self.withUnknownFieldList[0] != self.withUnknownFieldList[1]", "6"],
        ["self.withUnknownFieldList[1] == self.withUnknownFieldList[2]", "6"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: known and unknown fields") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'withUnknown': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true, 'properties': {'known': {'type': 'integer'}}}, 'withUnknownList': {'type': 'array', 'items': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true, 'properties': {'known': {'type': 'integer'}}}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["self.withUnknown.known == 1", "3"],
        ["self.withUnknownList[1] == self.withUnknownList[2]", "6"],
        ["self.withUnknownList[0] != self.withUnknownList[1]", "6"],
        ["self.withUnknownList[0] != self.withUnknownList[3]", "6"],
        ["self.withUnknownList[0] != self.withUnknownList[5]", "6"],
        ["self.withUnknownList[3] == self.withUnknownList[4]", "6"],
        ["self.withUnknownList[4] != self.withUnknownList[5]", "6"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: field nullability") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'unsetPlainStr': {'type': 'string'}, 'unsetDefaultedStr': {'type': 'string', 'default': 'default value'}, 'unsetNullableStr': {'type': 'string', 'nullable': true}, 'setPlainStr': {'type': 'string'}, 'setDefaultedStr': {'type': 'string', 'default': 'default value'}, 'setNullableStr': {'type': 'string', 'nullable': true}, 'setToNullNullableStr': {'type': 'string', 'nullable': true}}}", [
        ["!has(self.unsetPlainStr)", "2"],
        ["has(self.unsetDefaultedStr) && self.unsetDefaultedStr == 'default value'", "5"],
        ["!has(self.unsetNullableStr)", "2"],
        ["has(self.setPlainStr) && self.setPlainStr == 'v1'", "4"],
        ["has(self.setDefaultedStr) && self.setDefaultedStr == 'v2'", "4"],
        ["has(self.setNullableStr) && self.setNullableStr == 'v3'", "4"],
        ["type(self.setNullableStr) != null_type", "4"],
        ["!has(self.setToNullNullableStr)", "2"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: null values in container types") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'m': {'type': 'object', 'additionalProperties': {'type': 'string', 'nullable': true}}, 'l': {'type': 'array', 'items': {'type': 'string', 'nullable': true}, 'x-kubernetes-list-type': 'atomic'}, 's': {'type': 'array', 'items': {'type': 'string', 'nullable': true}, 'x-kubernetes-list-type': 'set'}}}", [
        ["self.m.size() == 2", "4"],
        ["'a' in self.m", "3"],
        ["type(self.m['a']) == null_type", "5"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: object types are not accessible") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'nestedInMap': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'inMapField': {'type': 'integer'}}}}, 'nestedInList': {'type': 'array', 'items': {'type': 'object', 'properties': {'inListField': {'type': 'integer'}}}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["type(self) == type(self)", "5"],
        ["type(self.nestedInMap['k1']) == type(self.nestedInMap['k2'])", "9"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: listMaps with unsupported identity characters in property names") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k!': {'type': 'string'}, 'k.': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k!', 'k.']}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["self.objs[0] == self.objs[1]", "104864"],
        ["self.objs[0][0].k__dot__ == '1'", "6"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: container type composition") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'obj': {'type': 'object', 'properties': {'field': {'type': 'string'}}}, 'mapOfMap': {'type': 'object', 'additionalProperties': {'type': 'object', 'additionalProperties': {'type': 'string'}, 'maxProperties': 10}, 'maxProperties': 10}, 'mapOfObj': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'field2': {'type': 'string'}}}}, 'mapOfListMap': {'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k'], 'maxItems': 10}, 'maxProperties': 10}, 'mapOfList': {'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic', 'maxItems': 10}, 'maxProperties': 10}, 'listMapOfObj': {'type': 'array', 'items': {'type': 'object', 'properties': {'k2': {'type': 'string'}, 'v2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k2'], 'maxItems': 10}, 'listOfMap': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'string'}, 'maxProperties': 10}, 'x-kubernetes-list-type': 'atomic', 'maxItems': 10}, 'listOfObj': {'type': 'array', 'items': {'type': 'object', 'properties': {'field3': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic'}, 'listOfListMap': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k3': {'type': 'string'}, 'v3': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k'], 'maxItems': 10}, 'x-kubernetes-list-type': 'atomic', 'maxItems': 10}}}", [
        ["self.obj.field == 'a'", "4"],
        ["self.mapOfMap['x']['y'] == 'b'", "5"],
        ["self.mapOfObj['k'].field2 == 'c'", "5"],
        ["self.mapOfListMap['o'].exists(e, e.k == '1' && e.v == 'd')", "104"],
        ["self.mapOfList['l'][0] == 'e'", "5"],
        ["self.listMapOfObj.exists(e, e.k2 == '2' && e.v2 == 'f')", "103"],
        ["self.listOfMap[0]['z'] == 'g'", "5"],
        ["self.listOfObj[0].field3 == 'h'", "5"],
        ["self.listOfListMap[0].exists(e, e.k3 == '3' && e.v3 == 'i')", "104"],
        ["self.mapOfMap.map(k, k).map(k, k).size() == 1", "286"],
        ["self.mapOfListMap.map(k, k).map(k, k).size() == 1", "286"],
        ["self.mapOfList.map(k, k).map(k, k).size() == 1", "286"],
        ["self.listOfMap.map(e, e).map(e, e).size() == 1", "286"],
        ["self.listOfListMap.map(e, e).map(e, e).size() == 1", "286"],
        ["self.mapOfMap.map(k, self.mapOfMap[k].map(m, m)).size() == 1", "1585"],
        ["self.mapOfListMap.map(k, self.mapOfListMap[k].map(m, m)).size() == 1", "1585"],
        ["self.mapOfList.map(k, self.mapOfList[k].map(l, l)).size() == 1", "1585"],
        ["self.listOfMap.map(e, e.map(m, m)).size() == 1", "1555"],
        ["self.listOfListMap.map(e, e.map(e, e)).size() == 1", "1555"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: optionals") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'obj': {'type': 'object', 'properties': {'field': {'type': 'string'}, 'absentField': {'type': 'string'}}}, 'm': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'l': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}}}", [
        ["optional.of('a') != optional.of('b')", "2147483647"],
        ["optional.of('a') != optional.none()", "2147483647"],
        ["optional.of('a').hasValue()", "2"],
        ["optional.of('a').or(optional.of('a')).hasValue()", "4"],
        ["optional.none().or(optional.of('a')).hasValue()", "4"],
        ["optional.of('a').optMap(v, v == 'value').hasValue()", "18"],
        ["self.obj.?field == optional.of('a')", "2147483647"],
        ["self.obj.?absentField == optional.none()", "2147483647"],
        ["self.obj.?field.orValue('v') == 'a'", "5"],
        ["self.m[?'k'] == optional.of('v')", "2147483647"],
        ["self.l[?0] == optional.of('a')", "2147483647"],
        ["optional.ofNonZeroValue(1).hasValue()", "2"],
        ["optional.of([1, 2, 3, 4, 5]).optMap(v, v.size()).hasValue()", "38"],
        ["optional.of('abcdefgabcdefg').optMap(v, v.size()).hasValue()", "18"],
        ["self.l[?0].optMap(v, v == 'a').hasValue()", "22"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: quantity") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", [
        ["isQuantity(self.val1)", "314575"],
        ["isQuantity(self.val2)", "314575"],
        ["isQuantity(\"200M\")", "1"],
        ["isQuantity(\"20Mi\")", "1"],
        ["quantity(\"200M\") == quantity(\"0.2G\") && quantity(\"0.2G\") == quantity(\"200M\")", "6"],
        ["quantity(\"2M\") == quantity(\"0.002G\") && quantity(\"2000k\") == quantity(\"2M\") && quantity(\"0.002G\") == quantity(\"2000k\")", "9"],
        ["quantity(self.val1).isLessThan(quantity(self.val2))", "629151"],
        ["quantity(\"50M\").isLessThan(quantity(\"100M\"))", "3"],
        ["quantity(\"50Mi\").isGreaterThan(quantity(\"50M\"))", "3"],
        ["quantity(\"200M\").compareTo(quantity(\"0.2G\")) == 0", "4"],
        ["quantity(\"50k\").add(quantity(\"20\")) == quantity(\"50.02k\")", "5"],
        ["quantity(\"50k\").sub(20) == quantity(\"49980\")", "4"],
        ["quantity(\"50\").isInteger()", "2"],
        ["quantity(self.val1).isInteger()", "314576"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: url accessors with bounded string") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'val1': {'type': 'string', 'maxLength': 300}}}", [
        ["url(self.val1).getScheme().matches('^[a-z]+\$')", "365"],
        ["url(self.val1).getHostname().matches('^[a-z]+\$')", "365"],
        ["url(self.val1).getEscapedPath().matches('^/[a-z]+\$')", "1206"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }

    test("kubernetes estimated costs: has() test comparisons") {
      let failures = new ListBuilder<String>();
      costCase(failures, "{'type': 'object', 'properties': {'str1': {'type': 'string'}, 'str2': {'type': 'string'}, 'short1': {'type': 'string', 'maxLength': 10}, 'short2': {'type': 'string', 'maxLength': 10}, 'items': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}, 'labels': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'count': {'type': 'integer'}, 'child': {'type': 'object', 'properties': {'str': {'type': 'string'}}}, 'budgets': {'type': 'array', 'items': {'type': 'object', 'properties': {'schedule': {'type': 'string'}, 'duration': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic', 'maxItems': 50}}}", [
        ["has(self.str1) == has(self.str2)", "3"],
        ["has(self.str1) != has(self.str2)", "3"],
        ["has(self.str1) == has(oldSelf.str1)", "3"],
        ["has(self.short1) == has(self.short2)", "3"],
        ["has(self.items) != has(self.labels)", "3"],
        ["has(self.count) == has(self.child)", "3"],
        ["self.budgets.all(b, has(b.schedule) == has(b.duration))", "303"],
      ]);
      let text = failureText(failures);
      assert(text == "") { text };
    }
