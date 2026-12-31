# Kubernetes schemas

Kubernetes checks custom resources with CEL rules
(`x-kubernetes-validations`), each with `self` typed by the
[structural schema](https://kubernetes.io/docs/tasks/extend-kubernetes/custom-resources/custom-resource-definitions/#specifying-a-structural-schema)
where it sits. A `CelSchema` reads such a schema, an OpenAPI v3
schema as JSON, and gives its CEL `type`, for declaring `self`, and
`value(data)`, data of the schema as Kubernetes shows it to rules.
(Translated from Kubernetes' `k8s.io/apiserver/pkg/cel` and its
`common` package, and `apiextensions-apiserver`'s `schema/cel`,
Apache-2.0, Copyright The Kubernetes Authors, with kube-openapi's
`strfmt`, Apache-2.0, Copyright 2015 go-swagger maintainers; see
NOTICE.)

```temper inert
let schema = CelSchema.fromJson(parseJson(crdSchemaText));
let env: CelEnv = {
  declarations: new CelDeclarations([new CelVariable("self", schema.type)]),
  extensions: kubernetesExtensions(),
};
let rule = CelProgram.compile("self.minReplicas <= self.maxReplicas", env);
let vars = new MapBuilder<String, CelValue>();
vars.set("self", schema.value(parseJson(objectText)));
rule.evaluate(vars);  // CelBool(true) or CelBool(false)
```

Types, as Kubernetes gives them:

- `integer` is `int`, `number` `double`, `boolean` `bool`, and
  `string` `string`, but `bytes` with format `byte`,
  `google.protobuf.Duration` with `duration`, and
  `google.protobuf.Timestamp` with `date` and `date-time`;
  `x-kubernetes-int-or-string` is `dyn`.
- An `array` is a `list` of its `items`, and an `object` with
  `additionalProperties` a `map` from `string` to them.
- Any other `object` is an object type, with a field for each of its
  `properties`, by its [escaped](#names) name, which rules select
  (`self.spec.replicas`, `has(self.spec)`, `self.?spec`); selecting
  any other field is a check error, `undefined field 'x'`. It's named
  by its place, from `Object` at the root: `Object.spec`,
  `Object.spec.ports.@idx` for a list's items, and
  `Object.spec.labels.@elem` for a map's values. (Kubernetes names the
  root afresh each time a CRD changes, so rules can't depend on it.)
- Data kept as it is (`x-kubernetes-preserve-unknown-fields` with no
  `type`), and lists and maps of it, have no CEL type: such a property
  is no field. A schema with no CEL type at all throws.

`CelSchema.resourceFromJson` reads the schema of a custom resource's
root, which always has `kind`, `apiVersion`, `metadata.name`, and
`metadata.generateName`, as an `x-kubernetes-embedded-resource`
object anywhere does. Malformed schemas throw a
`CelDeclarationError`: one that isn't an object, a `type` that isn't
one of OpenAPI's, `properties` and `additionalProperties` together.

`value(data)` reads data as Kubernetes does: integers stay `int`,
numbers are `double`s, formatted strings are read as kube-openapi's
`strfmt` reads them, a `null` field of an object is no field at all
(so `has(self.f)` is false), and a list's or map's `null` item is
`null` where the schema is `nullable`. At run time, an object is a
map from its escaped field names, which also finds a field by its name
in the data (`dyn(self)['x-y']`, as Kubernetes does); fields its
schema doesn't type are kept, unseen, and count in its equality, and
`celToJson` gives the data's names and those fields back. Data that
doesn't fit the schema throws a `CelEvaluationError` with Kubernetes'
message (Kubernetes gives an error value only when a rule reads it).

Lists with `x-kubernetes-list-type` `set` or `map` compare and join
as Kubernetes' do: see [list types](k8s-list-types.temper.md).

`ruleEnv()` is the environment Kubernetes compiles rules on the
schema's root in, whose estimates follow Kubernetes' (see
[costs](k8s-costs.temper.md)), and `validate(data, old)` checks data
against all its rules, as Kubernetes does (see
[validation](k8s-validation.temper.md)).

Not yet: the CRD-wide cost limits.

    export class CelSchema {
      /** The CEL type of the schema's data. */
      public type: CelTypeSpec;
      private root: SchemaNode;
      private var rules: RuleTree? = null;

      private constructor(json: JsonSyntaxTree, isResource: Boolean): Void throws CelDeclarationError {
        let root = try readSchema(json, "", isResource);
        let type = schemaType(root, "Object");
        if (type == null) { throw new CelDeclarationError("the schema has no CEL type"); }
        this.root = root;
        this.type = type;
      }

      /** The schema `json` is, or throws why it isn't one. */
      public static fromJson(json: JsonSyntaxTree): CelSchema throws CelDeclarationError {
        try new CelSchema(json, false)
      }

      /** The schema of a custom resource's root, with `kind`, `apiVersion`, and `metadata`'s names. */
      public static resourceFromJson(json: JsonSyntaxTree): CelSchema throws CelDeclarationError {
        try new CelSchema(json, true)
      }

      /** `data` as Kubernetes shows it to rules, or throws why it doesn't fit the schema. */
      public value(data: JsonSyntaxTree): CelValue throws CelEvaluationError {
        try schemaValue(data, root)
      }

      /**
       * The environment Kubernetes compiles rules on the schema's root in:
       * `self` and `oldSelf`, Kubernetes' extensions, and its estimator's sizes.
       */
      public ruleEnv(): CelEnv { nodeEnv(type, false) }

      /**
       * The violations of the schema's rules by `data`, and with `old`, an update's
       * old data, of its transition rules, as Kubernetes finds them.
       */
      public validate(data: JsonSyntaxTree, old: JsonSyntaxTree? = null): List<CelViolation> {
        let found = rules;
        let tree = if (found == null) { new RuleTree(ruleNode(root, "Object")) } else { found };
        rules = tree;
        checkRules(tree.root, data, old, "", perCallLimit, runtimeCostBudget).violations
      }
    }

A schema's [rules](k8s-validation.temper.md#compiling), compiled the
first time it validates, or none.

    class RuleTree(public root: RuleNode?) {}

Kubernetes' estimator sizes what isn't a declared variable's part by
the root schema's size: see [costs](k8s-costs.temper.md#sizes).

    class SchemaSizes(private rootSize: Float64) extends Extension {
      public get name(): String { "kubernetes.schema" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public get unpathedSize(): Float64? { rootSize }
      public get freeConstants(): Boolean { true }
    }

## Reading schemas

What CEL needs of a schema: its type and format, whether it's
nullable, int-or-string, or kept as it is, its properties, items,
and additional properties, an array's
[list type](k8s-list-types.temper.md) and map keys, and its
[rules](k8s-validation.temper.md). Whether it has a
CEL type at all (`exposed`) is known as it's read.

    class SchemaNode(
      public type: String,
      public format: String,
      public nullable: Boolean,
      public intOrString: Boolean,
      public properties: List<SchemaProperty>?,
      public items: SchemaNode?,
      public additional: SchemaNode?,
      public exposed: Boolean,
      public listType: String = "atomic",
      public mapKeys: List<String> = [],
      public limits: SchemaLimits = noLimits,
      public rules: List<SchemaRule> = [],
    ) {}

What bounds a schema's data, for [cost estimates](k8s-costs.temper.md):
`maxLength`, `maxItems`, `maxProperties`, the `required` properties,
whether it has a `default`, and the longest of its `enum`'s strings,
in bytes (null with no `enum`).

    class SchemaLimits(
      public maxLength: Int64?,
      public maxItems: Int64?,
      public maxProperties: Int64?,
      public required: List<String>,
      public hasDefault: Boolean,
      public enumLength: Int64?,
    ) {}

    let noLimits = new SchemaLimits(null, null, null, [], false, null);

A property, with its name escaped for CEL, or null when it can't be.

    class SchemaProperty(
      public name: String,
      public escaped: String?,
      public schema: SchemaNode,
    ) {
      /** Whether rules see it as a field. */
      public get isField(): Boolean { escaped != null && schema.exposed }
    }

    let openApiTypes = ["array", "boolean", "integer", "number", "object", "string"];

    let readSchema(json: JsonSyntaxTree, at: String, isResource: Boolean): SchemaNode throws CelDeclarationError {
      if (!(json is JsonObject)) { throw schemaProblem("a schema must be a JSON object", at); }
      let o = json as JsonObject orelse panic();
      let type = try stringIn(o, "type", at);
      if (type != "" && !isOneOf(type, openApiTypes)) { throw schemaProblem("unknown type '${type}'", at); }
      let props = o.propertyValueOrNull("properties");
      var properties: List<SchemaProperty>? = null;
      if (props != null) {
        if (!(props is JsonObject)) { throw schemaProblem("'properties' must be an object", at); }
        let list = new ListBuilder<SchemaProperty>();
        let p = props as JsonObject orelse panic();
        for (let entry of p.properties.toList()) {
          let name = entry.key;
          let schema = try readSchema(p.propertyValueOrNull(name) ?? new JsonNull(), within(at, "properties.${name}"), false);
          list.add(new SchemaProperty(name, k8sEscape(name), schema));
        }
        properties = list.toList();
      }
      let itemsJson = o.propertyValueOrNull("items");
      let items = if (itemsJson == null) { null } else { try readSchema(itemsJson, within(at, "items"), false) };
      let more = o.propertyValueOrNull("additionalProperties");
      // `additionalProperties: true` allows anything, as no schema.
      let additional = if (more == null || more is JsonBoolean) { null } else { try readSchema(more, within(at, "additionalProperties"), false) };
      if (properties != null && additional != null) {
        throw schemaProblem("properties and additionalProperties are mutually exclusive", at);
      }
      let embedded = try flagIn(o, "x-kubernetes-embedded-resource", at);
      if (isResource || embedded) { properties = withTypeAndObjectMeta(properties); }
      let intOrString = try flagIn(o, "x-kubernetes-int-or-string", at);
      let exposed = intOrString || when (type) {
        "array" -> items != null && items.exposed;
        "object" -> additional == null || additional.exposed;
        "" -> false;
        else -> true;
      };
      let listType = try stringIn(o, "x-kubernetes-list-type", at);
      if (listType != "" && !isOneOf(listType, ["atomic", "set", "map"])) {
        throw schemaProblem("invalid x-kubernetes-list-type, expected 'map', 'set' or 'atomic' but got ${listType}", at);
      }
      let mapKeys = try stringsIn(o, "x-kubernetes-list-map-keys", at);
      if (listType == "map" && mapKeys.isEmpty) {
        throw schemaProblem("x-kubernetes-list-map-keys must be specified if x-kubernetes-list-type is map", at);
      }
      let limits = new SchemaLimits(
        try integerIn(o, "maxLength", at), try integerIn(o, "maxItems", at), try integerIn(o, "maxProperties", at),
        try stringsIn(o, "required", at), o.propertyValueOrNull("default") != null, enumLength(o),
      );
      new SchemaNode(
        type, try stringIn(o, "format", at), try flagIn(o, "nullable", at), intOrString, properties, items, additional, exposed,
        if (listType == "") { "atomic" } else { listType }, mapKeys, limits, try readRules(o, at),
      )
    }

    let integerIn(o: JsonObject, key: String, at: String): Int64? throws CelDeclarationError {
      let v = o.propertyValueOrNull(key);
      if (v == null) { return null; }
      let i = if (v is JsonNumeric) { jsonInteger(v as JsonNumeric orelse panic()) } else { null };
      if (i == null) { throw schemaProblem("'${key}' must be an integer", at); }
      i
    }

The longest of an `enum`'s strings, in bytes, as Kubernetes bounds a
string by, or null without one.

    let enumLength(o: JsonObject): Int64? {
      let v = o.propertyValueOrNull("enum");
      if (!(v is JsonArray)) { return null; }
      let values = (v as JsonArray orelse panic()).elements;
      if (values.isEmpty) { return null; }
      var most = 0;
      for (let e of values) {
        if (e is JsonString) {
          let n = utf8Size((e as JsonString orelse panic()).content);
          if (n > most) { most = n; }
        }
      }
      most.toInt64()
    }

    let schemaProblem(message: String, at: String): CelDeclarationError {
      new CelDeclarationError(if (at == "") { message } else { "${message}, at ${at}" })
    }

    let within(at: String, name: String): String { if (at == "") { name } else { "${at}.${name}" } }

    let stringIn(o: JsonObject, key: String, at: String): String throws CelDeclarationError {
      let v = o.propertyValueOrNull(key);
      if (v == null) { return ""; }
      if (!(v is JsonString)) { throw schemaProblem("'${key}' must be a string", at); }
      (v as JsonString orelse panic()).content
    }

    let stringsIn(o: JsonObject, key: String, at: String): List<String> throws CelDeclarationError {
      let v = o.propertyValueOrNull(key);
      if (v == null) { return []; }
      let problem = schemaProblem("'${key}' must be a list of strings", at);
      if (!(v is JsonArray)) { throw problem; }
      let out = new ListBuilder<String>();
      for (let e of (v as JsonArray orelse panic()).elements) {
        if (!(e is JsonString)) { throw problem; }
        out.add((e as JsonString orelse panic()).content);
      }
      out.toList()
    }

    let flagIn(o: JsonObject, key: String, at: String): Boolean throws CelDeclarationError {
      let v = o.propertyValueOrNull(key);
      if (v == null) { return false; }
      if (!(v is JsonBoolean)) { throw schemaProblem("'${key}' must be a boolean", at); }
      (v as JsonBoolean orelse panic()).content
    }

A resource's `properties`, with string `kind` and `apiVersion`, and
`metadata` with string `name` and `generateName`: as they are when
they have all those, and otherwise with them set, and `metadata` only
those two, at most 253 and 252 characters long (or the schema's own
`maxLength`, if less), as Kubernetes' `WithTypeAndObjectMeta` has it.

    let withTypeAndObjectMeta(found: List<SchemaProperty>?): List<SchemaProperty> {
      let properties = found ?? [];
      let metadata = propertyNamed(properties, "metadata");
      let metaProperties = metadata?.schema?.properties;
      if (
        hasType(propertyNamed(properties, "kind"), "string") && hasType(propertyNamed(properties, "apiVersion"), "string") &&
          hasType(metadata, "object") && metaProperties != null &&
          hasType(propertyNamed(metaProperties, "name"), "string") && hasType(propertyNamed(metaProperties, "generateName"), "string")
      ) {
        return properties;
      }
      let out = new ListBuilder<SchemaProperty>();
      for (let p of properties) {
        if (!isOneOf(p.name, ["kind", "apiVersion", "metadata"])) { out.add(p); }
      }
      let found = metaProperties ?? [];
      let meta = new SchemaNode(
        "object", "", false, false, [cappedString(found, "name", 253i64), cappedString(found, "generateName", 252i64)], null, null, true,
      );
      out.add(plainString("kind", noLimits));
      out.add(plainString("apiVersion", noLimits));
      out.add(new SchemaProperty("metadata", "metadata", meta));
      out.toList()
    }

    let plainString(name: String, limits: SchemaLimits): SchemaProperty {
      new SchemaProperty(name, name, new SchemaNode("string", "", false, false, null, null, null, true, "atomic", [], limits))
    }

    let cappedString(found: List<SchemaProperty>, name: String, most: Int64): SchemaProperty {
      let own = propertyNamed(found, name)?.schema?.limits?.maxLength;
      let limit = if (own != null && own < most) { own } else { most };
      plainString(name, new SchemaLimits(limit, null, null, [], false, null))
    }

    let hasType(p: SchemaProperty?, type: String): Boolean { p != null && p.schema.type == type }

    let propertyNamed(properties: List<SchemaProperty>, name: String): SchemaProperty? {
      for (let p of properties) {
        if (p.name == name) { return p; }
      }
      null
    }

## Types

A schema's CEL type, named `name` if it's an object, or null when it
has none, with its values' [sizes](k8s-costs.temper.md) as Kubernetes
bounds them.

    let schemaType(s: SchemaNode, name: String): CelTypeSpec? {
      if (!s.exposed) { return null; }
      let t = unsizedType(s, name);
      let size = maxElements(s);
      if (t == null || size == null) { t } else { t.withMaxSize(sizeLimit(size)) }
    }

    let unsizedType(s: SchemaNode, name: String): CelTypeSpec? {
      if (s.intOrString) { return CelTypeSpec.dynType; }
      when (s.type) {
        "array" -> do {
          let items = s.items;
          if (items == null) { return null; }
          CelTypeSpec.listOf(schemaType(items, "${name}.@idx") ?? CelTypeSpec.dynType)
        }
        "object" -> do {
          let additional = s.additional;
          if (additional != null) {
            return CelTypeSpec.mapOf(mapKeyType, schemaType(additional, "${name}.@elem") ?? CelTypeSpec.dynType);
          }
          let fields = new ListBuilder<CelField>();
          for (let p of s.properties ?? []) {
            let escaped = p.escaped;
            if (escaped == null) { continue; }
            let t = schemaType(p.schema, "${name}.${escaped}");
            if (t != null) { fields.add(new CelField(escaped, t)); }
          }
          CelTypeSpec.objectOf(name, fields.toList())
        }
        "string" -> when (s.format) {
          "byte" -> CelTypeSpec.bytesType;
          "duration" -> CelTypeSpec.durationType;
          "date", "date-time" -> CelTypeSpec.timestampType;
          else -> CelTypeSpec.stringType;
        };
        "boolean" -> CelTypeSpec.boolType;
        "number" -> CelTypeSpec.doubleType;
        else -> CelTypeSpec.intType;
      }
    }

## Values

Data as a value of schema `s`, as Kubernetes' `UnstructuredToVal`
gives it, or throws where that gives an error. Only schemas with a CEL
type come here: data of others is kept as it is.

    let schemaValue(json: JsonSyntaxTree, s: SchemaNode): CelValue throws CelEvaluationError {
      if (json is JsonNull) {
        if (s.nullable) { return celNull; }
        throw new CelEvaluationError("invalid data, got null for schema with nullable=false");
      }
      if (s.intOrString) {
        if (json is JsonString) { return new CelString((json as JsonString orelse panic()).content); }
        let i = if (json is JsonNumeric) { jsonInteger(json as JsonNumeric orelse panic()) } else { null };
        if (i == null) { throw new CelEvaluationError("invalid data, expected XIntOrString value to be either a string or integer"); }
        return new CelInt(i);
      }
      when (s.type) {
        "object" -> try objectValue(json, s);
        "array" -> do {
          if (!(json is JsonArray)) { throw new CelEvaluationError("invalid data, expected an array for the provided schema with type=array"); }
          let items = s.items;
          let out = new ListBuilder<CelValue>();
          if (items == null) { return new CelList([]); }
          for (let e of (json as JsonArray orelse panic()).elements) { out.add(try schemaValue(e, items)); }
          new CelList(out.toList(), s.listType, s.mapKeys)
        }
        "string" -> do {
          if (!(json is JsonString)) { throw new CelEvaluationError("invalid data, expected string, got ${goTypeName(json)}"); }
          let text = (json as JsonString orelse panic()).content;
          let v = when (s.format) {
            "duration" -> k8sDuration(text);
            "date" -> if (isFullDate(text)) { parseTimestamp("${text}T00:00:00Z") } else { new CelError("") };
            "date-time" -> k8sDateTime(text);
            "byte" -> paddedBase64(text);
            else -> new CelString(text);
          };
          if (v is CelError) {
            let what = when (s.format) { "date" -> "date formatted string"; "date-time" -> "date-time formatted string"; "byte" -> "byte formatted string"; else -> s.format; };
            throw new CelEvaluationError("Invalid ${what} ${text}");
          }
          v
        }
        "number" -> do {
          if (!(json is JsonNumeric)) { throw new CelEvaluationError("invalid data, expected float, got ${goTypeName(json)}"); }
          try jsonDouble(json as JsonNumeric orelse panic())
        }
        "integer" -> do {
          let i = if (json is JsonNumeric) { jsonInteger(json as JsonNumeric orelse panic()) } else { null };
          if (i == null) { throw new CelEvaluationError("invalid data, expected int, got ${goTypeName(json)}"); }
          new CelInt(i)
        }
        else -> do {
          if (!(json is JsonBoolean)) { throw new CelEvaluationError("invalid data, expected bool, got ${goTypeName(json)}"); }
          celBool((json as JsonBoolean orelse panic()).content)
        }
      }
    }

An object with `additionalProperties` is a map, with its keys as they
are. Any other is an object: a map from its fields' escaped names,
without `null` fields, and the rest of its data kept as it is.

    let objectValue(json: JsonSyntaxTree, s: SchemaNode): CelValue throws CelEvaluationError {
      if (!(json is JsonObject)) { throw new CelEvaluationError("invalid data, expected a map for the provided schema with type=object"); }
      let o = json as JsonObject orelse panic();
      let additional = s.additional;
      let fields = new MapBuilder<String, CelValue>();
      let unknown = new MapBuilder<String, CelValue>();
      for (let entry of o.properties.toList()) {
        let name = entry.key;
        let v = o.propertyValueOrNull(name) ?? new JsonNull();
        if (additional != null) {
          fields.set(name, try schemaValue(v, additional));
          continue;
        }
        let p = propertyNamed(s.properties ?? [], name);
        if (p != null && p.isField) {
          if (!(v is JsonNull)) { fields.set(p.escaped ?? name, try schemaValue(v, p.schema)); }
        } else {
          unknown.set(name, try keptValue(v));
        }
      }
      if (additional != null) { celStringMap(fields) } else { celObjectOf(fields, celStringMap(unknown)) }
    }

Data kept as it is, as Go reads JSON: integers as `int`, other numbers
as `double`.

    let keptValue(json: JsonSyntaxTree): CelValue throws CelEvaluationError {
      when (json) {
        is JsonNumeric -> do {
          let i = jsonInteger(json);
          if (i == null) { try jsonDouble(json) } else { new CelInt(i) }
        }
        is JsonArray -> do {
          let out = new ListBuilder<CelValue>();
          for (let e of json.elements) { out.add(try keptValue(e)); }
          new CelList(out.toList())
        }
        is JsonObject -> do {
          let values = new MapBuilder<String, CelValue>();
          for (let entry of json.properties.toList()) {
            values.set(entry.key, try keptValue(json.propertyValueOrNull(entry.key) ?? new JsonNull()));
          }
          celStringMap(values)
        }
        else -> try celFromJsonTree(json);
      }
    }

A JSON number written as an integer (no `.` or exponent) that fits an
`int`, as Kubernetes reads one, or null.

    let jsonInteger(n: JsonNumeric): Int64? {
      var integral = true;
      n.asJsonNumericToken().forEach { (c: Int): Void =>
        if (c == char'.' || c == char'e' || c == char'E') { integral = false; }
      };
      if (integral) { n.asInt64() orelse null } else { null }
    }

    let jsonDouble(n: JsonNumeric): CelValue throws CelEvaluationError {
      let x = n.asFloat64() orelse NaN;
      if (x == NaN || x == Infinity || x == -Infinity) {
        throw new CelEvaluationError("JSON number out of range: ${n.asJsonNumericToken()}");
      }
      new CelDouble(x)
    }

Go's name for the type of JSON data, for messages.

    let goTypeName(json: JsonSyntaxTree): String {
      when (json) {
        is JsonNull -> "<nil>";
        is JsonBoolean -> "bool";
        is JsonString -> "string";
        is JsonNumeric -> if (jsonInteger(json) == null) { "float64" } else { "int64" };
        is JsonArray -> "[]interface {}";
        else -> "map[string]interface {}";
      }
    }

### Formats

`strfmt`'s `ParseDuration`: Go's `time.ParseDuration`, and failing
that, every number followed by a unit, anywhere in the text, summed:
`3 days`, `1w2d`, `5 Minutes ago`, where a unit is one of `ns`,
`nano…`, `us`, `µs`, `micro…`, `ms`, `milli…`, `s`, `sec…`, `m`,
`min…`, `h`, `hr`, `hour…`, `d`, `day…`, `w`, `wk`, and `week…`, in
any case. (Go would wrap a sum past 292 years; it's an error here.)

    let k8sDuration(text: String): CelValue {
      let exact = parseDuration(text);
      if (!(exact is CelError)) { return exact; }
      let bad = new CelError("unable to parse ${text} as duration");
      let c = codePoints(text);
      let n = c.length;
      var nanos = 0i64;
      var found = false;
      var i = 0;
      while (i < n) {
        if (!isDigit(c[i])) {
          i += 1;
          continue;
        }
        var factor = 0i64;
        while (i < n && isDigit(c[i])) {
          // Past an int64, Go's Atoi fails.
          let d = (c[i] - char'0').toInt64();
          if (factor > (maxInt64 - d) / 10i64 orelse panic()) { return bad; }
          factor = factor * 10i64 + d;
          i += 1;
        }
        var j = i;
        while (j < n && (c[j] == char' ' || c[j] == char'\t' || c[j] == char'\n' || c[j] == 12 || c[j] == char'\r')) { j += 1; }
        let unitStart = j;
        while (j < n && (isAsciiLetter(c[j]) || c[j] == 0xB5)) { j += 1; }
        if (j == unitStart) { continue; }
        let unit = asciiLower(fromCodePoints(c, unitStart, j));
        i = j;
        for (let u of durationUnits) {
          if (!matchesUnit(unit, u.names)) { continue; }
          found = true;
          if (factor > 0i64 && u.nanos > (maxInt64 - nanos) / factor orelse panic()) { return bad; }
          nanos += factor * u.nanos;
        }
      }
      if (!found) { return bad; }
      durationOf(nanos / nanosPerSecond64 orelse panic(), (nanos % nanosPerSecond64 orelse panic()).toInt32() orelse panic())
    }

    let maxInt64 = 9_223_372_036_854_775_807i64;

A unit matches a name exactly, or the last of its names as a prefix.

    let matchesUnit(unit: String, names: List<String>): Boolean {
      for (var k = 0; k < names.length; k += 1) {
        if (unit == names[k] || k == names.length - 1 && startsWithText(unit, names[k])) { return true; }
      }
      false
    }

    class DurationUnit(public names: List<String>, public nanos: Int64) {}

    let durationUnits: List<DurationUnit> = [
      new DurationUnit(["ns", "nano"], 1i64),
      new DurationUnit(["us", "\u{B5}s", "micro"], 1_000i64),
      new DurationUnit(["ms", "milli"], 1_000_000i64),
      new DurationUnit(["s", "sec"], 1_000_000_000i64),
      new DurationUnit(["m", "min"], 60_000_000_000i64),
      new DurationUnit(["h", "hr", "hour"], 3_600_000_000_000i64),
      new DurationUnit(["d", "day"], 86_400_000_000_000i64),
      new DurationUnit(["w", "wk", "week"], 604_800_000_000_000i64),
    ];

`strfmt`'s `ParseDateTime`, which tries Go's layouts for RFC 3339 with
and without fractions, and without an offset, for UTC: `T` and `Z` in
upper case only, a fraction after `.` or `,` of any length (past
nanoseconds cut), and an offset of any two-digit hours and minutes;
`""` is the epoch.

    let k8sDateTime(text: String): CelValue {
      if (text == "") { return new CelTimestamp(0i64, 0); }
      let bad = new CelError("invalid date-time");
      let c = codePoints(text);
      let n = c.length;
      if (n < 19 || c[10] != char'T') { return bad; }
      let date = fromCodePoints(c, 0, 10);
      if (!isFullDate(date)) { return bad; }
      for (let k of [11, 12, 14, 15, 17, 18]) {
        if (!isDigit(c[k])) { return bad; }
      }
      if (c[13] != char':' || c[16] != char':') { return bad; }
      var i = 19;
      var fraction = "";
      if (i < n && (c[i] == char'.' || c[i] == char',')) {
        let start = i + 1;
        i = start;
        while (i < n && isDigit(c[i])) { i += 1; }
        if (i == start) { return bad; }
        fraction = ".${fromCodePoints(c, start, i)}";
      }
      let zone = if (i == n) {
        "Z"
      } else if (i + 1 == n && c[i] == char'Z') {
        "Z"
      } else if (i + 6 == n && (c[i] == char'+' || c[i] == char'-') && isDigit(c[i + 1]) && isDigit(c[i + 2]) && c[i + 3] == char':' && isDigit(c[i + 4]) && isDigit(c[i + 5])) {
        ""
      } else {
        return bad;
      };
      let hour = (c[11] - char'0') * 10 + c[12] - char'0';
      let minute = (c[14] - char'0') * 10 + c[15] - char'0';
      let second = (c[17] - char'0') * 10 + c[18] - char'0';
      if (hour > 23 || minute > 59 || second > 59) { return bad; }
      // Read as UTC, then moved by the offset, which may be past what parseTimestamp takes.
      let utc = parseTimestamp("${fromCodePoints(c, 0, 19)}${fraction}Z");
      if (utc is CelError || zone == "Z") { return utc; }
      let t = utc as CelTimestamp orelse panic();
      let offset = (((c[i + 1] - char'0') * 10 + c[i + 2] - char'0') * 3600 + ((c[i + 4] - char'0') * 10 + c[i + 5] - char'0') * 60).toInt64();
      timestampOf(if (c[i] == char'-') { t.seconds + offset } else { t.seconds - offset }, t.nanos)
    }

Go's base64 with padding (`base64.StdEncoding`), which skips line
breaks.

    let paddedBase64(text: String): CelValue {
      var count = 0;
      text.forEach { (c: Int): Void => if (c != char'\r' && c != char'\n') { count += 1; }; };
      if (count % 4 != 0) { return new CelError("illegal base64 data"); }
      base64Decode(text)
    }

## Names

Kubernetes' `Escape`: a property is a field by its name if that's a
CEL identifier, and otherwise by its name with `__` for `__underscores__`,
`.` `__dot__`, `-` `__dash__`, and `/` `__slash__`, and a reserved
word, one CEL's grammar keeps, in `__`s: `__namespace__`. Names
starting with a digit, and with any other character, are no fields.

    let k8sReservedNames = [
      "true", "false", "null", "in", "as", "break", "const", "continue", "else", "for", "function", "if", "import",
      "let", "loop", "package", "namespace", "return", "var", "void", "while",
    ];

    let k8sEscape(name: String): String? {
      let c = codePoints(name);
      if (c.isEmpty || isDigit(c[0])) { return null; }
      if (isOneOf(name, k8sReservedNames)) { return "__${name}__"; }
      let out = new StringBuilder();
      var i = 0;
      while (i < c.length) {
        let x = c[i];
        if (x == char'_' && i + 1 < c.length && c[i + 1] == char'_') {
          out.append("__underscores__");
          i += 2;
          continue;
        }
        when (x) {
          char'.' -> out.append("__dot__");
          char'-' -> out.append("__dash__");
          char'/' -> out.append("__slash__");
          else -> do {
            if (!(isAsciiLetter(x) || isDigit(x) || x == char'_')) { return null; }
            out.appendCodePoint(x) orelse panic();
          }
        }
        i += 1;
      }
      out.toString()
    }

Kubernetes' `Unescape`, the other way, or null for a name no property
escapes to.

    let k8sUnescape(name: String): String? {
      let c = codePoints(name);
      let n = c.length;
      let out = new StringBuilder();
      var i = 0;
      while (i < n) {
        if (c[i] == char'_' && i + 1 < n && c[i + 1] == char'_') {
          var j = i + 2;
          while (j < n && c[j] != char'_') { j += 1; }
          if (j > i + 2 && j + 1 < n && c[j + 1] == char'_') {
            let word = fromCodePoints(c, i + 2, j);
            let plain = when (word) {
              "underscores" -> "__";
              "dot" -> ".";
              "dash" -> "-";
              "slash" -> "/";
              else -> if (isOneOf(word, k8sReservedNames) && i == 0 && j + 2 == n) { word } else { return null; };
            };
            out.append(plain);
            i = j + 2;
            continue;
          }
        }
        out.appendCodePoint(c[i]) orelse panic();
        i += 1;
      }
      out.toString()
    }

## Tests

Schemas and data are written as JSON with `'` for `"` here.

    let { JsonString, parseJson } = import("std/json");

    let quoted(text: String): String {
      let out = new StringBuilder();
      text.forEach { (c: Int): Void => out.appendCodePoint(if (c == 39) { 34 } else { c }) orelse panic(); };
      out.toString()
    }

    let jsonOf(text: String): JsonSyntaxTree { parseJson(quoted(text)) orelse panic() }

    let schemaOf(text: String): CelSchema { CelSchema.fromJson(jsonOf(text)) orelse panic() }

    let resourceOf(text: String): CelSchema { CelSchema.resourceFromJson(jsonOf(text)) orelse panic() }

An environment for rules on data of `schema`, as Kubernetes compiles
them: `self` of its type, with Kubernetes' libraries.

    let ruleEnv(schema: CelSchema): CelEnv {
      { declarations: new CelDeclarations([new CelVariable("self", schema.type)]), extensions: kubernetesExtensions() }
    }

    let ruleOutcome(schema: CelSchema, data: String, rule: String): String {
      do {
        let vars = new MapBuilder<String, CelValue>();
        vars.set("self", schema.value(jsonOf(data)));
        CelProgram.compile(rule, ruleEnv(schema)).evaluate(vars).toString()
      } catch (e) {
        "error(${e.message})"
      }
    }

Each of `valid`'s rules must be true of `data`, and each of `errors`'
fail with an error saying the second string, as Kubernetes' own tests
want; it gives what doesn't.

    let k8sRules(schemaText: String, data: String, isResource: Boolean, valid: List<String>, errors: List<List<String>>): String {
      let schema = if (isResource) { resourceOf(schemaText) } else { schemaOf(schemaText) };
      let failures = new ListBuilder<String>();
      for (let rule of valid) {
        let got = ruleOutcome(schema, data, rule);
        if (got != "true") { failures.add("${rule} gave ${got}"); }
      }
      for (let e of errors) {
        let got = ruleOutcome(schema, data, e[0]);
        if (!startsWithText(got, "error(") || !(got.indexOf(e[1]) is StringIndex)) {
          failures.add("${e[0]} gave ${got}, not an error with ${e[1]}");
        }
      }
      failures.join("\n", fn (s: String): String { s })
    }

The result type of `rule` on data of `schemaText`, or its errors.

    let ruleType(schemaText: String, rule: String): String {
      checked(rule, ruleEnv(schemaOf(schemaText)))
    }

    let valueText(schemaText: String, data: String): String {
      do { schemaOf(schemaText).value(jsonOf(data)).toString() } catch (e) { "error(${e.message})" }
    }

    let schemaError(text: String): String {
      do {
        CelSchema.fromJson(jsonOf(text)).type.toString()
      } catch (e) {
        when (e) { is CelDeclarationError -> "declaration error: ${e.message}"; else -> "other error"; }
      }
    }

### Types

An object's type is named by its place, from `Object`: its fields'
types by their names, a list's items' by `@idx`, a map's values' by
`@elem`, as Kubernetes names them (but for its root, which it names
afresh each time a CRD changes).

    let pod = "{'type': 'object', 'properties': {'spec': {'type': 'object', 'properties': {'replicas': {'type': 'integer'}, 'tags': {'type': 'array', 'items': {'type': 'string'}}, 'ports': {'type': 'array', 'items': {'type': 'object', 'properties': {'port': {'type': 'integer'}}}}, 'labels': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'v': {'type': 'string'}}}}}}}}";

    test("schema types") {
      assert(schemaOf(pod).type.toString() == "Object");
      assert(ruleType(pod, "self.spec") == "Object.spec");
      assert(ruleType(pod, "self.spec.replicas") == "int");
      assert(ruleType(pod, "self.spec.tags") == "list(string)");
      assert(ruleType(pod, "self.spec.ports") == "list(Object.spec.ports.@idx)");
      assert(ruleType(pod, "self.spec.ports[0].port") == "int");
      assert(ruleType(pod, "self.spec.labels") == "map(string, Object.spec.labels.@elem)");
      assert(ruleType(pod, "self.spec.labels['a'].v") == "string");
      assert(ruleType(pod, "self.?spec.?replicas") == "optional_type(int)");
      assert(ruleType(pod, "has(self.spec.replicas)") == "bool");
      for (let c of [
        ["{'type': 'string'}", "string"], ["{'type': 'string', 'format': 'byte'}", "bytes"],
        ["{'type': 'string', 'format': 'duration'}", "google.protobuf.Duration"],
        ["{'type': 'string', 'format': 'date'}", "google.protobuf.Timestamp"],
        ["{'type': 'string', 'format': 'date-time'}", "google.protobuf.Timestamp"],
        ["{'type': 'string', 'format': 'email'}", "string"],
        ["{'type': 'integer', 'format': 'int32'}", "int"], ["{'type': 'number', 'format': 'float'}", "double"],
        ["{'type': 'boolean'}", "bool"], ["{'x-kubernetes-int-or-string': true}", "dyn"],
        ["{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'integer'}}}", "list(list(int))"],
        ["{'type': 'object', 'additionalProperties': {'type': 'integer'}}", "map(string, int)"],
        ["{'type': 'object', 'x-kubernetes-preserve-unknown-fields': true}", "Object"],
      ]) {
        assert(schemaError(c[0]) == c[1]) { c[0] };
      }
    }

Fields whose schemas give CEL no type (data kept as it is, or a list
or map of it) aren't fields, nor are names that can't be
[escaped](#names).

    test("fields CEL can't see") {
      let s = "{'type': 'object', 'properties': {'a': {'x-kubernetes-preserve-unknown-fields': true}, 'b': {'type': 'array', 'items': {'x-kubernetes-preserve-unknown-fields': true}}, 'k!': {'type': 'string'}, 'ok': {'type': 'string'}}}";
      assert(ruleType(s, "self.ok") == "string");
      assert(ruleType(s, "has(self.a)") == "1:1: undefined field 'a'");
      assert(ruleType(s, "self.b") == "1:5: undefined field 'b'");
      assert(ruleType(s, "self.?zz") == "1:5: undefined field 'zz'");
      assert(ruleType(s, "self.ok.x") == "1:8: type 'string' does not support field selection");
    }

A root resource always has `kind`, `apiVersion`, and
`metadata.name` and `metadata.generateName`, as an embedded resource
does; a `metadata` without both names is replaced by one with only
them.

    test("resource schemas") {
      let bare = resourceOf("{'type': 'object', 'properties': {'spec': {'type': 'object'}}}");
      assert(checked("[self.kind, self.apiVersion, self.metadata.name, self.metadata.generateName]", ruleEnv(bare)) == "list(string)");
      let partial = resourceOf("{'type': 'object', 'properties': {'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'labels': {'type': 'object', 'additionalProperties': {'type': 'string'}}}}}}");
      assert(checked("self.metadata.labels", ruleEnv(partial)) == "1:14: undefined field 'labels'");
      let full = resourceOf("{'type': 'object', 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}, 'namespace': {'type': 'string'}}}}}");
      assert(checked("self.metadata.namespace", ruleEnv(full)) == "string");
      assert(checked("self.metadata", ruleEnv(schemaOf("{'type': 'object'}"))) == "1:5: undefined field 'metadata'");
    }

Schemas that aren't structural, or give CEL nothing to check, throw.

    test("malformed schemas") {
      for (let c of [
        ["[]", "a schema must be a JSON object"],
        ["{'type': 1}", "'type' must be a string"],
        ["{'type': 'thing'}", "unknown type 'thing'"],
        ["{'type': 'object', 'properties': []}", "'properties' must be an object"],
        ["{'type': 'object', 'properties': {'a': 1}}", "a schema must be a JSON object, at properties.a"],
        ["{'type': 'array', 'items': [{'type': 'string'}]}", "a schema must be a JSON object, at items"],
        ["{'type': 'object', 'properties': {'a': {'type': 'string'}}, 'additionalProperties': {'type': 'string'}}", "properties and additionalProperties are mutually exclusive"],
        ["{'type': 'string', 'nullable': 'yes'}", "'nullable' must be a boolean"],
        ["{'type': 'array'}", "the schema has no CEL type"],
        ["{'x-kubernetes-preserve-unknown-fields': true}", "the schema has no CEL type"],
      ]) {
        assert(schemaError(c[0]) == "declaration error: ${c[1]}") { "${c[0]}: ${schemaError(c[0])}" };
      }
    }

Object types are equal by name and fields, `null` goes to them, and
they're no maps.

    test("object types") {
      let point = CelTypeSpec.objectOf("acme.Point", [new CelField("x", CelTypeSpec.intType)]);
      let other = CelTypeSpec.objectOf("acme.Point", [new CelField("x", CelTypeSpec.stringType)]);
      let env = declaring([new CelVariable("p", point), new CelVariable("q", point), new CelVariable("o", other)]);
      assert(checked("p == q", env) == "bool");
      assert(checked("p == o", env) == "1:3: found no matching overload for '_==_' applied to '(acme.Point, acme.Point)'");
      assert(checked("p == null", env) == "bool");
      assert(checked("[p, null]", env) == "list(acme.Point)");
      assert(checked("p.x + 1", env) == "int");
      assert(checked("p.y", env) == "1:2: undefined field 'y'");
      assert(checked("p['x']", env) == "1:2: found no matching overload for '_[_]' applied to '(acme.Point, string)'");
      assert(checked("size(p)", env) == "1:1: found no matching overload for 'size' applied to '(acme.Point)'");
      assert(checked("p.all(k, true)", env) == "1:1: expression of type 'acme.Point' cannot be the range of a comprehension (must be list, map, or dynamic)");
      assert(checked("dyn(p).x", env) == "dyn");
    }

### Values

Data becomes CEL values as Kubernetes reads it: `integer` gives `int`,
`number` `double` (from any JSON number), and formatted strings bytes,
durations, and timestamps; a `null` field of an object is no field at
all, but a list's or a map's `null` item, when the schema allows it,
is `null`.

    test("values") {
      assert(valueText(pod, "{'spec': {'replicas': 3, 'tags': ['a'], 'ports': [{'port': 80}], 'labels': {'x-y': {'v': 'z'}}}}") ==
        "{\"spec\": {\"replicas\": 3, \"tags\": [\"a\"], \"ports\": [{\"port\": 80}], \"labels\": {\"x-y\": {\"v\": \"z\"}}}}");
      let nums = "{'type': 'object', 'properties': {'i': {'type': 'integer'}, 'n': {'type': 'number'}, 'any': {'x-kubernetes-int-or-string': true}}}";
      assert(valueText(nums, "{'i': -0, 'n': 2, 'any': 7}") == "{\"i\": 0, \"n\": 2.0, \"any\": 7}");
      assert(valueText(nums, "{'i': null, 'n': 1e3, 'any': '50%'}") == "{\"n\": 1000.0, \"any\": \"50%\"}");
      let nullable = "{'type': 'array', 'items': {'type': 'string', 'nullable': true}}";
      assert(valueText(nullable, "[null, 'a']") == "[null, \"a\"]");
      assert(valueText("{'type': 'string', 'nullable': true}", "null") == "null");
    }

Data that doesn't fit the schema throws, with Kubernetes' messages
(where Kubernetes gives an error value only when a rule reads it).

    test("invalid data") {
      for (let c of [
        ["{'type': 'object', 'properties': {'field': {'type': 'string'}}}", "[]", "invalid data, expected a map for the provided schema with type=object"],
        ["{'type': 'object', 'additionalProperties': {'type': 'string'}}", "[]", "invalid data, expected a map for the provided schema with type=object"],
        ["{'type': 'array', 'items': {'type': 'string'}}", "{}", "invalid data, expected an array for the provided schema with type=array"],
        ["{'x-kubernetes-int-or-string': true}", "true", "invalid data, expected XIntOrString value to be either a string or integer"],
        ["{'x-kubernetes-int-or-string': true}", "1.5", "invalid data, expected XIntOrString value to be either a string or integer"],
        ["{'type': 'array', 'items': {'type': 'string'}}", "[null]", "invalid data, got null for schema with nullable=false"],
        ["{'type': 'string'}", "1", "invalid data, expected string, got int64"],
        ["{'type': 'integer'}", "1.0", "invalid data, expected int, got float64"],
        ["{'type': 'integer'}", "9223372036854775808", "invalid data, expected int, got float64"],
        ["{'type': 'integer'}", "'1'", "invalid data, expected int, got string"],
        ["{'type': 'number'}", "true", "invalid data, expected float, got bool"],
        ["{'type': 'boolean'}", "{}", "invalid data, expected bool, got map[string]interface {}"],
        ["{'type': 'string', 'format': 'duration'}", "'5x'", "Invalid duration 5x"],
        ["{'type': 'string', 'format': 'date'}", "'1997-7-16'", "Invalid date formatted string 1997-7-16"],
        ["{'type': 'string', 'format': 'date-time'}", "'1997-07-16'", "Invalid date-time formatted string 1997-07-16"],
        ["{'type': 'string', 'format': 'byte'}", "'QUI'", "Invalid byte formatted string QUI"],
      ]) {
        let got = valueText(c[0], c[1]);
        assert(got == "error(${c[2]})") { "${c[0]} ${c[1]}: ${got}" };
      }
    }

Formatted strings read as kube-openapi's `strfmt` reads them, with Go's
`time.Parse`, cases checked against them: durations as Go's
`time.ParseDuration` does, and failing that, by numbers with units
anywhere in the text (`3 days`, `1w`); dates as `2006-01-02`;
timestamps in RFC 3339 with `T` and `Z` in upper case, a fraction
after `.` or `,`, any two-digit offset, or none, for UTC, and `""` the
epoch; and bytes as padded base64.

    let formatted(format: String, text: String): String {
      do {
        CelSchema.fromJson(jsonOf("{'type': 'string', 'format': '${format}'}")).value(new JsonString(text)).toString()
      } catch (e) {
        "error"
      }
    }

    test("formats") {
      for (let c of [
        ["duration", "1h2m3s4ms", "duration(\"3723.004s\")"],
        ["duration", "1.5h", "duration(\"5400s\")"],
        ["duration", "-1h", "duration(\"-3600s\")"],
        ["duration", "+5s", "duration(\"5s\")"],
        ["duration", "0", "duration(\"0s\")"],
        ["duration", ".5s", "duration(\"0.5s\")"],
        ["duration", "1.s", "duration(\"1s\")"],
        ["duration", "300ms", "duration(\"0.3s\")"],
        ["duration", "1us", "duration(\"0.000001s\")"],
        ["duration", "1µs", "duration(\"0.000001s\")"],
        ["duration", "1μs", "duration(\"0.000001s\")"],
        ["duration", "2h45m", "duration(\"9900s\")"],
        ["duration", "", "error"],
        ["duration", "1d", "duration(\"86400s\")"],
        ["duration", "2w", "duration(\"1209600s\")"],
        ["duration", "3 days", "duration(\"259200s\")"],
        ["duration", "5 minutes", "duration(\"300s\")"],
        ["duration", "1 hour", "duration(\"3600s\")"],
        ["duration", "10 secs", "duration(\"10s\")"],
        ["duration", "1hr", "duration(\"3600s\")"],
        ["duration", "2 wk", "duration(\"1209600s\")"],
        ["duration", "1d2h", "duration(\"93600s\")"],
        ["duration", "1 d 2 h", "duration(\"93600s\")"],
        ["duration", "3DAYS", "duration(\"259200s\")"],
        ["duration", "5 Mins", "duration(\"300s\")"],
        ["duration", "1 week 2 days", "duration(\"777600s\")"],
        ["duration", "100 nano", "duration(\"0.0000001s\")"],
        ["duration", "7 micro", "duration(\"0.000007s\")"],
        ["duration", "8 milli", "duration(\"0.008s\")"],
        ["duration", "garbage", "error"],
        ["duration", "5x", "error"],
        ["duration", "5x 1d", "duration(\"86400s\")"],
        ["duration", "1d junk", "duration(\"86400s\")"],
        ["duration", "junk 1d", "duration(\"86400s\")"],
        ["duration", "1.5d", "duration(\"432000s\")"],
        ["duration", "-1d", "duration(\"86400s\")"],
        ["duration", "1d-2h", "duration(\"93600s\")"],
        ["duration", "1h 30m", "duration(\"5400s\")"],
        ["duration", "1e3s", "duration(\"3s\")"],
        ["duration", "1 µs", "duration(\"0.000001s\")"],
        ["duration", "1 ns", "duration(\"0.000000001s\")"],
        ["duration", "s", "error"],
        ["duration", "d", "error"],
        ["duration", "3723.004s", "duration(\"3723.004s\")"],
        ["duration", "1", "error"],
        ["duration", "1m1ms", "duration(\"60.001s\")"],
        ["duration", "4 hours ago", "duration(\"14400s\")"],
        ["duration", "12 Seconds", "duration(\"12s\")"],
        ["duration", "1h\t2m", "duration(\"3720s\")"],
        ["duration", "1 h", "duration(\"3600s\")"],
        ["duration", "2 Weeks", "duration(\"1209600s\")"],
        ["duration", "5 daysx", "duration(\"432000s\")"],
        ["duration", "1 dayz", "duration(\"86400s\")"],
        ["duration", "1 sec", "duration(\"1s\")"],
        ["duration", "1 mins", "duration(\"60s\")"],
        ["duration", "1 hours", "duration(\"3600s\")"],
        ["duration", "1µ", "error"],
        ["duration", "5 µs", "duration(\"0.000005s\")"],
        ["duration", "1μ", "error"],
        ["duration", "2 nanoseconds", "duration(\"0.000000002s\")"],
        ["duration", "3 microseconds", "duration(\"0.000003s\")"],
        ["duration", "4 milliseconds", "duration(\"0.004s\")"],
        ["duration", "5 hrs", "error"],
        ["duration", "1 wks", "error"],
        ["duration", "0d", "duration(\"0s\")"],
        ["duration", "00d", "duration(\"0s\")"],
        ["duration", "1 D", "duration(\"86400s\")"],
        ["duration", "99999999999999999999d", "error"],
        ["duration", "1h-30m", "duration(\"5400s\")"],
        ["duration", "-1.5h", "duration(\"-5400s\")"],
        ["duration", "1.5.5h", "duration(\"18000s\")"],
        ["duration", "1h30", "duration(\"3600s\")"],
        ["duration", "1hh", "error"],
        ["duration", "1\n\nd", "duration(\"86400s\")"],
        ["duration", "1\u{B}d", "error"],
        ["duration", "1\u{C}d", "duration(\"86400s\")"],
        ["duration", "15250w", "duration(\"9223200000s\")"],
        ["date", "1997-07-16", "timestamp(\"1997-07-16T00:00:00Z\")"],
        ["date", "1997-7-16", "error"],
        ["date", "1997-02-29", "error"],
        ["date", "2000-02-29", "timestamp(\"2000-02-29T00:00:00Z\")"],
        ["date", "0000-01-01", "error"],
        ["date", "0001-01-01", "timestamp(\"0001-01-01T00:00:00Z\")"],
        ["date", "9999-12-31", "timestamp(\"9999-12-31T00:00:00Z\")"],
        ["date", "1997-07-16T00:00:00Z", "error"],
        ["date", "", "error"],
        ["date", "19970716", "error"],
        ["date", "1997-13-01", "error"],
        ["date", "1997-07-32", "error"],
        ["date", "2011-08-18", "timestamp(\"2011-08-18T00:00:00Z\")"],
        ["date-time", "2011-08-18T19:03:37.010000000+01:00", "timestamp(\"2011-08-18T18:03:37.01Z\")"],
        ["date-time", "2011-08-18T19:03:37Z", "timestamp(\"2011-08-18T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37.01+01:00", "timestamp(\"2011-08-18T18:03:37.01Z\")"],
        ["date-time", "2011-08-18t19:03:37z", "error"],
        ["date-time", "2011-08-18T19:03:37", "timestamp(\"2011-08-18T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37.123", "timestamp(\"2011-08-18T19:03:37.123Z\")"],
        ["date-time", "2011-08-18T19:03:37.123456789123Z", "timestamp(\"2011-08-18T19:03:37.123456789Z\")"],
        ["date-time", "", "timestamp(\"1970-01-01T00:00:00Z\")"],
        ["date-time", "2011-08-18 19:03:37Z", "error"],
        ["date-time", "2011-08-18T19:03Z", "error"],
        ["date-time", "2011-08-18T24:00:00Z", "error"],
        ["date-time", "2011-08-18T23:59:60Z", "error"],
        ["date-time", "2011-08-18T19:03:37+24:00", "timestamp(\"2011-08-17T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37+23:59", "timestamp(\"2011-08-17T19:04:37Z\")"],
        ["date-time", "2011-08-18T19:03:37-00:00", "timestamp(\"2011-08-18T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37+0100", "error"],
        ["date-time", "2011-08-18T19:03:37.Z", "error"],
        ["date-time", "0000-01-01T00:00:00Z", "error"],
        ["date-time", "0001-01-01T00:00:00Z", "timestamp(\"0001-01-01T00:00:00Z\")"],
        ["date-time", "9999-12-31T23:59:59.999999999Z", "timestamp(\"9999-12-31T23:59:59.999999999Z\")"],
        ["date-time", "9999-12-31T23:59:59-01:00", "error"],
        ["date-time", "2011-02-29T00:00:00Z", "error"],
        ["date-time", "2012-02-29T00:00:00Z", "timestamp(\"2012-02-29T00:00:00Z\")"],
        ["date-time", "2011-08-18T19:03:37,5Z", "timestamp(\"2011-08-18T19:03:37.5Z\")"],
        ["date-time", "2011-08-18T19:03:37.5", "timestamp(\"2011-08-18T19:03:37.5Z\")"],
        ["date-time", "2011-08-18T19:03:37.000Z", "timestamp(\"2011-08-18T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37.0000Z", "timestamp(\"2011-08-18T19:03:37Z\")"],
        ["date-time", "2011-08-18T00:00:00Z", "timestamp(\"2011-08-18T00:00:00Z\")"],
        ["date-time", "2011-08-18T19:03:37Z ", "error"],
        ["date-time", "2011-08-18T19:03:37.5+01:00", "timestamp(\"2011-08-18T18:03:37.5Z\")"],
        ["date-time", "2011-08-18T19:03:37t", "error"],
        ["date-time", "2011-08-18T19:03:37+01:60", "timestamp(\"2011-08-18T17:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37+25:00", "timestamp(\"2011-08-17T18:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37+99:99", "timestamp(\"2011-08-14T14:24:37Z\")"],
        ["date-time", "2011-08-18T19:03:37+1:00", "error"],
        ["date-time", "2011-08-18T19:03:37.5z", "error"],
        ["date-time", "2011-08-18T19:03:37.", "error"],
        ["date-time", "2011-08-18T19:03:37-24:00", "timestamp(\"2011-08-19T19:03:37Z\")"],
        ["date-time", "2011-08-18T19:03:37,123+01:00", "timestamp(\"2011-08-18T18:03:37.123Z\")"],
        ["date-time", "201-08-18T19:03:37Z", "error"],
        ["date-time", "2011-08-18T19:3:37Z", "error"],
        ["date-time", "2011-08-18T19:03:37.12a", "error"],
        ["date-time", "2011-08-18T19:03:37.5,", "error"],
        ["byte", "QUI=", "b\"\\x41\\x42\""],
        ["byte", "QUI", "error"],
        ["byte", "", "b\"\""],
        ["byte", "MTA=", "b\"\\x31\\x30\""],
        ["byte", "aGVsbG8=", "b\"\\x68\\x65\\x6c\\x6c\\x6f\""],
        ["byte", "aGVs\nbG8=", "b\"\\x68\\x65\\x6c\\x6c\\x6f\""],
        ["byte", "aGVsbG8", "error"],
        ["byte", "a===", "error"],
        ["byte", "====", "error"],
        ["byte", "QQ==", "b\"\\x41\""],
        ["byte", "QR==", "b\"\\x41\""],
        ["byte", "Q===", "error"],
        ["byte", "!!!!", "error"],
        ["byte", "aGVsbG8=\r\n", "b\"\\x68\\x65\\x6c\\x6c\\x6f\""],
        ["byte", "aGVsbG8=QUI=", "error"],
        ["byte", "QUI=\n", "b\"\\x41\\x42\""],
      ]) {
        let want = if (c[2] == "error") { "error" } else { run(c[2]) };
        assert(formatted(c[0], c[1]) == want) { "${c[0]} ${c[1]}: ${formatted(c[0], c[1])}" };
      }
      // Where Go would wrap past 2^63 nanoseconds.
      assert(formatted("duration", "15250w 15250w") == "error");
    }

An object's fields its schema doesn't type count in equality, but
can't be selected or iterated; selecting a field by its name in the
data finds it too, as Kubernetes does at run time, and JSON gives the
data's names back.

    test("unknown fields") {
      let s = "{'type': 'object', 'properties': {'items': {'type': 'array', 'items': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true, 'properties': {'known': {'type': 'integer'}}}}, 'x-y': {'type': 'integer'}, 'namespace': {'type': 'string'}}}";
      let schema = schemaOf(s);
      let data = "{'items': [{'known': 1, 'other': [1, {'a': null}]}, {'known': 1, 'other': [1, {'a': null}]}, {'known': 1, 'other': 2}, {'known': 1}], 'x-y': 5, 'namespace': 'ns'}";
      for (let rule of [
        "self.items[0] == self.items[1]", "self.items[1] != self.items[2]", "self.items[2] != self.items[3]",
        "self.items[3] == self.items[3]", "self.x__dash__y == 5", "dyn(self)['x-y'] == 5", "dyn(self).x__dash__y == 5",
        "'x-y' in dyn(self)", "self.__namespace__ == 'ns'", "self.namespace == 'ns'", "dyn(self).namespace == 'ns'",
        "!('other' in dyn(self.items[0]))", "dyn(self.items[0]).size() == 1", "dyn(self).all(k, k != 'x-y')",
      ]) {
        assert(ruleOutcome(schema, data, rule) == "true") { "${rule}: ${ruleOutcome(schema, data, rule)}" };
      }
      let out = new JsonTextProducer();
      (celToJson(schema.value(jsonOf(data)) orelse panic()) orelse panic()).produce(out);
      let text = out.toJsonString() orelse panic();
      assert(text == quoted("{'items':[{'known':1,'other':[1,{'a':null}]},{'known':1,'other':[1,{'a':null}]},{'known':1,'other':2},{'known':1}],'x-y':5,'namespace':'ns'}")) { text };
    }

### Costs

Selecting an object's field gives its type, as selecting a map's
value does, with the schema's [sizes](k8s-costs.temper.md#sizes):
an integer's size is 0, so `==` on it costs nothing, and the list
has at most as many items as fit in a request.

    test("object field costs") {
      let s = schemaOf("{'type': 'object', 'properties': {'n': {'type': 'integer'}, 's': {'type': 'string'}, 'l': {'type': 'array', 'items': {'type': 'integer'}}}}");
      let env = declaring([
        new CelVariable("self", s.type),
        new CelVariable("mn", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.intType)),
        new CelVariable("ms", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.stringType)),
        new CelVariable("ml", CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.listOf(CelTypeSpec.intType))),
      ]);
      for (let pair of [["self.s == 'a'", "ms.s == 'a'"], ["self.n == 1", "2..2"], ["self.l.all(x, x > 0)", "3..7864318"], ["mn.n == 1", "3..3"]]) {
        let a = (CelProgram.compile(pair[0], env) orelse panic()).estimateCost();
        let got = "${a.min.toString()}..${a.max.toString()}";
        let want = if (startsWithText(pair[1], "m")) {
          let b = (CelProgram.compile(pair[1], env) orelse panic()).estimateCost();
          "${b.min.toString()}..${b.max.toString()}"
        } else { pair[1] };
        assert(got == want) { "${pair[0]}: ${got}, not ${want}" };
      }
    }

### Names

Kubernetes' escaping, checked against its `Escape` and `Unescape`.

    test("escaped names") {
      for (let c of [
        ["escape", "", ""],
        ["escape", "9a", ""],
        ["escape", "a.b", "a__dot__b"],
        ["escape", "a-b", "a__dash__b"],
        ["escape", "a/b", "a__slash__b"],
        ["escape", "a__b", "a__underscores__b"],
        ["escape", "a___b", "a__underscores___b"],
        ["escape", "____", "__underscores____underscores__"],
        ["escape", "_", "_"],
        ["escape", "__", "__underscores__"],
        ["escape", "a_b", "a_b"],
        ["escape", "k!", ""],
        ["escape", "k.", "k__dot__"],
        ["escape", "👑", ""],
        ["escape", "namespace", "__namespace__"],
        ["escape", "int", "int"],
        ["escape", "self", "self"],
        ["escape", "__true__", "__underscores__true__underscores__"],
        ["escape", "a__dash__b", "a__underscores__dash__underscores__b"],
        ["escape", "true", "__true__"],
        ["escape", "x-y.z/w__v", "x__dash__y__dot__z__slash__w__underscores__v"],
        ["escape", "dot.dot", "dot__dot__dot"],
        ["escape", "dash-dash", "dash__dash__dash"],
        ["escape", "slash/slash", "slash__slash__slash"],
        ["escape", "underscore_underscore", "underscore_underscore"],
        ["escape", "doubleunderscore__doubleunderscore", "doubleunderscore__underscores__doubleunderscore"],
        ["escape", "_true", "_true"],
        ["escape", "a b", ""],
        ["escape", "-a", "__dash__a"],
        ["escape", ".a", "__dot__a"],
        ["escape", "/a", "__slash__a"],
        ["escape", "ÿ", ""],
        ["escape", "if", "__if__"],
        ["escape", "while", "__while__"],
        ["escape", "a__", "a__underscores__"],
        ["unescape", "__true__", "true"],
        ["unescape", "a__dash__b", "a-b"],
        ["unescape", "a__underscores__b", "a__b"],
        ["unescape", "__illegal__", ""],
        ["unescape", "a__b", "a__b"],
        ["unescape", "x__true__", ""],
        ["unescape", "__dot____dash__", ".-"],
        ["unescape", "a___dash__b", "a_-b"],
        ["unescape", "abc", "abc"],
        ["unescape", "__namespace__", "namespace"],
        ["unescape", "a__dot__b__slash__c", "a.b/c"],
        ["unescape", "doubleunderscore__underscores__doubleunderscore", "doubleunderscore__doubleunderscore"],
        ["unescape", "__", "__"],
        ["unescape", "____", "____"],
        ["unescape", "__a", "__a"],
        ["unescape", "a____b", "a____b"],
      ]) {
        let got = (if (c[0] == "escape") { k8sEscape(c[1]) } else { k8sUnescape(c[1]) }) ?? "";
        assert(got == c[2]) { "${c[0]} ${c[1]}: ${got}" };
      }
    }

### Kubernetes' cases

Kubernetes' own rules (`TestValidationExpressions` in
`apiextensions-apiserver/pkg/apiserver/schema/cel/validation_test.go`),
each on its schema and data; error messages are Celvet's where they
differ only in wording. Rules on `set` and `map` lists' equality and
concatenation are with [list types](k8s-list-types.temper.md).

    test("kubernetes rules: listMaps with unsupported identity characters in property names") {
      let failures = k8sRules("{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k!': {'type': 'string'}, 'k.': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k!', 'k.']}}}}", "{'objs': [[{'k!': 'a', 'k.': '1'}, {'k!': 'b', 'k.': '2'}], [{'k!': 'b', 'k.': '2'}, {'k!': 'a', 'k.': '1'}], [{'k!': 'b', 'k.': '2'}, {'k!': 'c', 'k.': '1'}], [{'k!': 'b', 'k.': '2'}, {'k!': 'a', 'k.': '3'}]]}", false, [
        "self.objs[0] == self.objs[1]",
        "self.objs[0][0].k__dot__ == '1'",
        "self.objs[0] != self.objs[2]",
        "self.objs[0] != self.objs[3]",
      ], [
        ["self.objs[0][0].k! == '1'", "unexpected"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: integers") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'integer'}, 'val3': {'type': 'integer', 'format': 'int32'}, 'val4': {'type': 'integer', 'format': 'int32'}, 'val5': {'type': 'integer', 'format': 'int64'}, 'val6': {'type': 'integer', 'format': 'int64'}}}", "{'val1': 9223372036854775807, 'val2': 9223372036854775807, 'val3': 2147483647, 'val4': 2147483647, 'val5': 9223372036854775807, 'val6': 9223372036854775807}", false, [
        "self.val1 == 9223372036854775807 && 9223372036854775807 == self.val1 && self.val1 == self.val2",
        "self.val3 == 2147483647 && 2147483647 == self.val3 && self.val3 == self.val4",
        "self.val5 == 9223372036854775807 && 9223372036854775807 == self.val5 && self.val5 == self.val6",
        "self.val3 + 1 == 2147483647 + 1",
        "self.val1 == self.val6",
        "type(self.val1) == int",
        "type(self.val3) == int",
        "type(self.val5) == int",
      ], [
        ["self.val1 + 1 == 0", "integer overflow"],
        ["self.val5 + 1 == 0", "integer overflow"],
        ["1 / 0 == 1 / 0", "division by zero"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: numbers") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'number'}, 'val2': {'type': 'number'}, 'val3': {'type': 'number', 'format': 'float'}, 'val4': {'type': 'number', 'format': 'float'}, 'val5': {'type': 'number', 'format': 'double'}, 'val6': {'type': 'number', 'format': 'double'}, 'val7': {'type': 'number', 'format': 'double'}}}", "{'val1': 1.7976931348623157e+308, 'val2': 1.7976931348623157e+308, 'val3': 3.4028234663852886e+38, 'val4': 3.4028234663852886e+38, 'val5': 1.7976931348623157e+308, 'val6': 1.7976931348623157e+308, 'val7': 1}", false, [
        "self.val1 == 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 && 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 == self.val1 && self.val1 == self.val2",
        "self.val3 == 340282346638528859811704183484516925440.000000 && 340282346638528859811704183484516925440.000000 == self.val3 && self.val3 == self.val4",
        "self.val5 == 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 && 179769313486231570814527423731704356798070567525844996598917476803157260780028538760589558632766878171540458953514382464234321326889464182768467546703537516986049910576551282076245490090389328944075868508455133942304583236903222948165808559332123348274797826204144723168738177180919299881250404026184124858368.000000 == self.val5 && self.val5 == self.val6",
        "self.val1 == self.val6",
        "type(self.val1) == double",
        "type(self.val3) == double",
        "type(self.val5) == double",
        "type(self.val7) == double",
        "self.val7 == 1.0",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: numeric comparisons") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'integer'}, 'val3': {'type': 'integer'}, 'val4': {'type': 'number'}, 'val5': {'type': 'number', 'format': 'float'}, 'val6': {'type': 'number', 'format': 'double'}, 'val7': {'type': 'number'}, 'val8': {'type': 'number', 'format': 'float'}, 'val9': {'type': 'number', 'format': 'double'}}}", "{'val1': 5, 'val2': 10, 'val3': 15, 'val4': 10.0, 'val5': 10.0, 'val6': 10.0, 'val7': 10, 'val8': 10, 'val9': 10}", false, [
        "double(self.val1) < self.val4",
        "double(self.val1) <= self.val4",
        "double(self.val2) <= self.val4",
        "double(self.val2) == self.val4",
        "double(self.val2) >= self.val4",
        "double(self.val3) > self.val4",
        "double(self.val3) >= self.val4",
        "self.val1 < int(self.val4)",
        "self.val2 == int(self.val4)",
        "self.val3 > int(self.val4)",
        "double(self.val1) < self.val5",
        "double(self.val2) == self.val5",
        "double(self.val3) > self.val5",
        "self.val1 < int(self.val5)",
        "self.val2 == int(self.val5)",
        "self.val3 > int(self.val5)",
        "double(self.val1) < self.val6",
        "double(self.val2) == self.val6",
        "double(self.val3) > self.val6",
        "self.val1 < int(self.val6)",
        "self.val2 == int(self.val6)",
        "self.val3 > int(self.val6)",
        "double(self.val1) < self.val7",
        "double(self.val2) == self.val7",
        "double(self.val3) > self.val7",
        "self.val1 < int(self.val7)",
        "self.val2 == int(self.val7)",
        "self.val3 > int(self.val7)",
        "double(self.val1) < self.val8",
        "double(self.val2) == self.val8",
        "double(self.val3) > self.val8",
        "self.val1 < int(self.val8)",
        "self.val2 == int(self.val8)",
        "self.val3 > int(self.val8)",
        "double(self.val1) < self.val9",
        "double(self.val2) == self.val9",
        "double(self.val3) > self.val9",
        "self.val1 < int(self.val9)",
        "self.val2 == int(self.val9)",
        "self.val3 > int(self.val9)",
        "double(5) < 10.0",
        "double(10) == 10.0",
        "double(15) > 10.0",
        "5 < int(10.0)",
        "10 == int(10.0)",
        "15 > int(10.0)",
        "double(self.val1) < 10.0",
        "double(self.val2) == 10.0",
        "double(self.val3) > 10.0",
        "self.val1 < self.val4",
        "self.val1 <= self.val4",
        "self.val2 <= self.val4",
        "self.val2 >= self.val4",
        "self.val3 > self.val4",
        "self.val3 >= self.val4",
        "self.val1 < self.val4",
        "self.val3 > self.val4",
        "self.val1 < self.val5",
        "self.val3 > self.val5",
        "self.val1 < self.val5",
        "self.val3 > self.val5",
        "self.val1 < self.val6",
        "self.val3 > self.val6",
        "self.val1 < self.val6",
        "self.val3 > self.val6",
        "self.val1 < self.val7",
        "self.val3 > self.val7",
        "self.val1 < int(self.val7)",
        "self.val3 > int(self.val7)",
        "self.val1 < self.val8",
        "self.val3 > self.val8",
        "self.val1 < self.val8",
        "self.val3 > self.val8",
        "self.val1 < self.val9",
        "self.val3 > self.val9",
        "self.val1 < self.val9",
        "self.val3 > self.val9",
        "5 < 10.0",
        "15 > 10.0",
        "5 < 10.0",
        "15 > 10.0",
        "self.val1 < 10.0",
        "self.val3 > 10.0",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: unicode strings") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", "{'val1': 'Rook takes 👑', 'val2': 'Rook takes 👑'}", false, [
        "self.val1 == 'Rook takes 👑' && 'Rook takes 👑' == self.val1 && self.val1 == self.val2",
        "self.val1.startsWith('Rook')",
        "!self.val1.startsWith('knight')",
        "self.val1.contains('takes')",
        "!self.val1.contains('gives')",
        "self.val1.endsWith('👑')",
        "!self.val1.endsWith('pawn')",
        "self.val1.matches('^[^0-9]*\$')",
        "!self.val1.matches('^[0-9]*\$')",
        "type(self.val1) == string",
        "size(self.val1) == 12",
        "self.val1.charAt(3) == 'k'",
        "self.val1.indexOf('o') == 1",
        "self.val1.indexOf('o', 2) == 2",
        "self.val1.replace(' ', 'x') == 'Rookxtakesx👑'",
        "self.val1.replace(' ', 'x', 1) == 'Rookxtakes 👑'",
        "self.val1.split(' ') == ['Rook', 'takes', '👑']",
        "self.val1.split(' ', 2) == ['Rook', 'takes 👑']",
        "self.val1.substring(5) == 'takes 👑'",
        "self.val1.substring(0, 4) == 'Rook'",
        "self.val1.substring(4, 10).trim() == 'takes'",
        "self.val1.upperAscii() == 'ROOK TAKES 👑'",
        "self.val1.lowerAscii() == 'rook takes 👑'",
        "'%d %s %f %s %s'.format([1, 'abc', 1.0, duration('1m'), timestamp('2000-01-01T00:00:00.000Z')]) == '1 abc 1.000000 60s 2000-01-01T00:00:00Z'",
        // Skipped, Kubernetes' cel-go writes %e as 3.140000×10⁰⁰: "'%e'.format([3.14]) == '3.140000×10⁰⁰'"
        "'%o %o %o'.format([7, 8, 9]) == '7 10 11'",
        "'%b %b %b'.format([7, 8, 9]) == '111 1000 1001'",
      ], [
        ["self.val1.matches(')')", "invalid regular expression"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: escaped strings") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", "{'val1': 'l1\\nl2', 'val2': 'l1\\nl2'}", false, [
        "self.val1 == 'l1\\nl2' && 'l1\\nl2' == self.val1 && self.val1 == self.val2",
        "self.val1 == '''l1\nl2'''",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: bytes") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'byte'}, 'val2': {'type': 'string', 'format': 'byte'}}}", "{'val1': 'QUI=', 'val2': 'QUI='}", false, [
        "self.val1 == self.val2",
        "self.val1 == b'AB'",
        "self.val1 == bytes('AB')",
        "self.val1 == b'\\x41\\x42'",
        "type(self.val1) == bytes",
        "size(self.val1) == 2",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: booleans") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'boolean'}, 'val2': {'type': 'boolean'}, 'val3': {'type': 'boolean'}, 'val4': {'type': 'boolean'}}}", "{'val1': true, 'val2': true, 'val3': false, 'val4': false}", false, [
        "self.val1 == true && true == self.val1 && self.val1 == self.val2",
        "self.val3 == false && false == self.val3 && self.val3 == self.val4",
        "self.val1 != self.val4",
        "type(self.val1) == bool",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: duration format") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'duration'}, 'val2': {'type': 'string', 'format': 'duration'}}}", "{'val1': '1h2m3s4ms', 'val2': '1h2m3s4ms'}", false, [
        "self.val1 == duration('1h2m3s4ms') && duration('1h2m3s4ms') == self.val1 && self.val1 == self.val2",
        "self.val1 == duration('1h2m') + duration('3s4ms')",
        "self.val1.getHours() == 1",
        "self.val1.getMinutes() == 62",
        "self.val1.getSeconds() == 3723",
        "self.val1.getMilliseconds() == 3723004",
        "type(self.val1) == google.protobuf.Duration",
      ], [
        ["duration('1')", "invalid duration: '1'"],
        ["duration('1d')", "invalid duration: '1d'"],
        ["duration('1us') < duration('1nns')", "invalid duration: '1nns'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: date format") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'date'}, 'val2': {'type': 'string', 'format': 'date'}}}", "{'val1': '1997-07-16', 'val2': '1997-07-16'}", false, [
        "self.val1 == timestamp('1997-07-16T00:00:00.000Z') && timestamp('1997-07-16T00:00:00.000Z') == self.val1 && self.val1 == self.val2",
        "self.val1.getDate() == 16",
        "self.val1.getMonth() == 06",
        "self.val1.getFullYear() == 1997",
        "type(self.val1) == google.protobuf.Timestamp",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: date-time format") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string', 'format': 'date-time'}, 'val2': {'type': 'string', 'format': 'date-time'}}}", "{'val1': '2011-08-18T19:03:37.010000000+01:00', 'val2': '2011-08-18T19:03:37.010000000+01:00'}", false, [
        "self.val1 == timestamp('2011-08-18T19:03:37.010+01:00') && timestamp('2011-08-18T19:03:37.010+01:00') == self.val1 && self.val1 == self.val2",
        "self.val1 == timestamp('2011-08-18T00:00:00.000+01:00') + duration('19h3m37s10ms')",
        "self.val1.getDate('01:00') == 18",
        "self.val1.getMonth('01:00') == 7",
        "self.val1.getFullYear('01:00') == 2011",
        "self.val1.getHours('01:00') == 19",
        "self.val1.getMinutes('01:00') == 03",
        "self.val1.getSeconds('01:00') == 37",
        "self.val1.getMilliseconds('01:00') == 10",
        "self.val1.getHours('UTC') == 18",
        "type(self.val1) == google.protobuf.Timestamp",
      ], [
        ["timestamp('1000-00-00T00:00:00Z')", "invalid RFC 3339 timestamp"],
        ["timestamp('1000-01-01T00:00:00ZZ')", "invalid RFC 3339 timestamp"],
        ["timestamp(-62135596801)", "timestamp out of range"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: enums") {
      let failures = k8sRules("{'type': 'object', 'properties': {'enumStr': {'type': 'string', 'enum': ['Pending', 'Available', 'Bound', 'Released', 'Failed']}}}", "{'enumStr': 'Pending'}", false, [
        "self.enumStr == 'Pending'",
        "self.enumStr in ['Pending', 'Available']",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: conversions") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'integer'}, 'val2': {'type': 'number'}, 'val3': {'type': 'number'}, 'val4': {'type': 'number'}, 'val5': {'type': 'boolean'}, 'val6': {'type': 'string'}, 'val7': {'type': 'string', 'format': 'byte'}, 'val8': {'type': 'string'}, 'val9': {'type': 'string', 'format': 'duration'}, 'val10': {'type': 'string'}, 'val11': {'type': 'string', 'format': 'date-time'}, 'val12': {'type': 'string'}, 'val13': {'type': 'string', 'format': 'date'}}}", "{'val1': 10, 'val2': 10.0, 'val3': 10.49, 'val4': 10.5, 'val5': true, 'val6': '10', 'val7': 'MTA=', 'val8': '3723.004s', 'val9': '1h2m3s4ms', 'val10': '2011-08-18T19:03:37.01+01:00', 'val11': '2011-08-18T19:03:37.01+01:00', 'val12': '2011-08-18T00:00:00Z', 'val13': '2011-08-18'}", false, [
        "int(self.val2) == self.val1",
        "int(self.val3) == self.val1",
        "int(self.val4) == self.val1",
        "int(self.val6) == self.val1",
        "double(self.val1) == self.val2",
        "double(self.val6) == self.val2",
        "bytes(self.val6) == self.val7",
        "string(self.val1) == self.val6",
        "string(self.val2) == '10'",
        "string(self.val3) == '10.49'",
        "string(self.val4) == '10.5'",
        "string(self.val5) == 'true'",
        "string(self.val7) == self.val6",
        "duration(self.val8) == self.val9",
        "string(self.val9) == self.val8",
        "timestamp(self.val10) == self.val11",
        // Skipped, timestamps don't keep the offset they were read with, so string() is in UTC: "string(self.val11) == self.val10"
        "timestamp(self.val12) == self.val13",
        "string(self.val13) == self.val12",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: lists") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'val2': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'val1': [1, 2, 3], 'val2': [1, 2, 3]}", false, [
        "self.val1 == [1, 2, 3] && [1, 2, 3] == self.val1 && self.val1 == self.val2",
        "1 in self.val1",
        "self.val2[0] in self.val1",
        "!(0 in self.val1)",
        "self.val1 + self.val2 == [1, 2, 3, 1, 2, 3]",
        "self.val1 + [4, 5] == [1, 2, 3, 4, 5]",
      ], [
        // Skipped, Kubernetes' cel-go rejects mixed-type literals at compile time: ["[1, 'a', false].filter(x, string(x) == 'a')", "compilation failed: ERROR: <input>:1:5: expected type 'int' but found 'string'"]
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: ext lists version 3") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'val2': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'val1': [1, 2, 3], 'val2': [1, 2, 3]}", false, [
        "lists.range(4) == [0,1,2,3]",
        "lists.range(0) == []",
        "[5,1,2,3].reverse() == [3,2,1,5]",
        "[].reverse() == []",
        "[1].reverse() == [1]",
        "['are', 'you', 'as', 'bored', 'as', 'I', 'am'].reverse() == ['am', 'I', 'as', 'bored', 'as', 'you', 'are']",
        "[false, true, true].reverse().reverse() == [false, true, true]",
        "[1,2,3,4].slice(0, 4) == [1,2,3,4]",
        "[1,2,3,4].slice(0, 0) == []",
        "[1,2,3,4].slice(1, 1) == []",
        "[1,2,3,4].slice(4, 4) == []",
        "[1,2,3,4].slice(1, 3) == [2, 3]",
        "dyn([]).flatten() == []",
        "dyn([1,2,3,4]).flatten() == [1,2,3,4]",
        "[].sort() == []",
        "[1].sort() == [1]",
        "[4, 3, 2, 1].sort() == [1, 2, 3, 4]",
        "[\"d\", \"a\", \"b\", \"c\"].sort() == [\"a\", \"b\", \"c\", \"d\"]",
        "[].sortBy(e, e) == []",
        "[\"a\"].sortBy(e, e) == [\"a\"]",
        "[-3, 1, -5, -2, 4].sortBy(e, -(e * e)) == [-5, 4, -3, -2, 1]",
        "[-3, 1, -5, -2, 4].map(e, e * 2).sortBy(e, -(e * e)) == [-10, 8, -6, -4, 2]",
        "lists.range(3).sortBy(e, -e) == [2, 1, 0]",
        "[\"a\", \"c\", \"b\", \"first\"].sortBy(e, e == \"first\" ? \"\" : e) == [\"first\", \"a\", \"b\", \"c\"]",
        "[{'name': 'foo'}, {'name': 'bar'}, {'name': 'baz'}].sortBy(e, e.name) == [{'name': 'bar'}, {'name': 'baz'}, {'name': 'foo'}]",
        "[].distinct() == []",
        "[1].distinct() == [1]",
        "[-2, 5, -2, 1, 1, 5, -2, 1].distinct() == [-2, 5, 1]",
        "['c', 'a', 'a', 'b', 'a', 'b', 'c', 'c'].distinct() == ['c', 'a', 'b']",
        "[[1], [1], [2]].distinct() == [[1], [2]]",
        "[{'name': 'a'}, {'name': 'b'}, {'name': 'a'}].distinct() == [{'name': 'a'}, {'name': 'b'}]",
        "[[1],[2],[3,4]].flatten() == [1,2,3,4]",
      ], [
        ["[1,2,3,4].slice(3, 0) != [1,2]", "cannot slice(3, 0), start index must be less than or equal to end index"],
        ["[1,2,3,4].slice(0, 10) != [1,2]", "cannot slice(0, 10), list is length 4"],
        ["[1,2,3,4].slice(-5, 10) != [1,2]", "cannot slice(-5, 10), negative indexes not supported"],
        ["[1,2,3,4].slice(-5, -3) != [1,2]", "cannot slice(-5, -3), negative indexes not supported"],
        ["[[1],[2],[3,4]].flatten(-1) == [1,2,3,4]", "level must be non-negative"],
        // Skipped, Kubernetes' cel-go rejects mixed-type literals at compile time: ["[\"d\", 3, 2, \"c\"].sort() == [\"a\", \"b\", \"c\", \"d\"]", "expected type 'string' but found 'int'"]
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: string lists") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'val1': ['a', 'b', 'c']}", false, [
        "self.val1.join('-') == 'a-b-c'",
        "['a', 'b', 'c'].join('-') == 'a-b-c'",
        "self.val1.join() == 'abc'",
        "['a', 'b', 'c'].join() == 'abc'",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: maps") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'val2': {'type': 'object', 'additionalProperties': {'type': 'string'}}}}", "{'val1': {'k1': 'a', 'k2': 'b'}, 'val2': {'k2': 'b', 'k1': 'a'}}", false, [
        "self.val1 == self.val2",
        "'k1' in self.val1",
        "!('k3' in self.val1)",
        "self.val1 == {'k1': 'a', 'k2': 'b'}",
      ], [
        // Skipped, Kubernetes' cel-go rejects mixed-type literals at compile time: ["{'k1': 'a', 'k2': 1, 'k2': false}", "expected type 'string' but found 'int'"]
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: objects") {
      let failures = k8sRules("{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'object', 'properties': {'f1': {'type': 'string'}, 'f2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic'}}}", "{'objs': [{'f1': 'a', 'f2': 'b'}, {'f1': 'a', 'f2': 'b'}]}", false, [
        "self.objs[0] == self.objs[1]",
      ], [
        ["self.objs[0] == {'f1': 'a', 'f2': 'b'}", "found no matching overload for '_==_'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: object access") {
      let failures = k8sRules("{'type': 'object', 'properties': {'a': {'type': 'object', 'properties': {'b': {'type': 'integer'}, 'c': {'type': 'integer'}, 'd': {'type': 'integer', 'nullable': true}}}, 'a1': {'type': 'object', 'properties': {'b1': {'type': 'object', 'properties': {'c1': {'type': 'integer'}}}, 'd2': {'type': 'object', 'properties': {'e2': {'type': 'integer'}}}}}}}", "{'a': {'b': 1, 'd': null}, 'a1': {'b1': {'c1': 4}}, 'a3': {}}", false, [
        "has(self.a.b)",
        "!has(self.a.c)",
        "!has(self.a.d)",
        "has(self.a1.b1.c1)",
        "!(has(self.a1.d2) && has(self.a1.d2.e2))",
        "!has(self.a1.d2)",
      ], [
        ["has(self.a.z)", "undefined field 'z'"],
        ["self.a['b'] == 1", "no matching overload for '_[_]'"],
        ["has(self.a1.d2.e2)", "no such key: 'd2'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: map access") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val': {'type': 'object', 'additionalProperties': {'type': 'integer'}}}}", "{'val': {'b': 1, 'd': 2}}", false, [
        "!('a' in self.val)",
        "'b' in self.val",
        "!('c' in self.val)",
        "'d' in self.val",
        "!has(self.val.a)",
        "has(self.val.b)",
        "!has(self.val.c)",
        "has(self.val.d)",
        "self.val.all(k, self.val[k] > 0)",
        "self.val.exists(k, self.val[k] > 1)",
        "self.val.exists_one(k, self.val[k] == 2)",
        "!self.val.exists(k, self.val[k] > 2)",
        "!self.val.exists_one(k, self.val[k] > 0)",
        "size(self.val) == 2",
        "self.val.map(k, self.val[k]).exists(v, v == 1)",
        "size(self.val.filter(k, self.val[k] > 1)) == 1",
        "self.val.all(k, v, v > 0)",
        "self.val.exists(k, v, v == 2)",
        "self.val.existsOne(k, v, v == 2)",
        "self.val.transformMap(k, v, v > 1, v + 1).size() == 1",
        "self.val.transformMap(k, v, v + 1).size() == 2",
        "self.val.transformMapEntry(k, v, v > 1, {k + '2': v + 1}).size() == 1",
        "self.val.transformMapEntry(k, v, {k + '2': v + 1}).size() == 2",
      ], [
        ["self.val['c'] == 1", "no such key"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: listMap access") {
      let failures = k8sRules("{'type': 'object', 'properties': {'listMap': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}, 'v2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k']}}}", "{'listMap': [{'k': 'a1', 'v': 'b1'}, {'k': 'a2', 'v': 'b2'}, {'k': 'a3', 'v': 'b3', 'v2': 'z'}]}", false, [
        "has(self.listMap[0].v)",
        "self.listMap.all(m, m.k.startsWith('a'))",
        "self.listMap.all(m, !has(m.v2) || m.v2 == 'z')",
        "self.listMap.exists(m, m.k.endsWith('1'))",
        "self.listMap.exists_one(m, m.k == 'a3')",
        "!self.listMap.all(m, m.k.endsWith('1'))",
        "!self.listMap.exists(m, m.v == 'x')",
        "!self.listMap.exists_one(m, m.k.startsWith('a'))",
        "size(self.listMap.filter(m, m.k == 'a1')) == 1",
        "self.listMap.exists(m, m.k == 'a1' && m.v == 'b1')",
        "self.listMap.map(m, m.v).exists(v, v == 'b1')",
        "self.listMap.exists(m, has(m.v2) && m.v2 == 'z')",
        "!self.listMap.all(m, has(m.v2) && m.v2 != 'z')",
        "self.listMap.exists_one(m, has(m.v2) && m.v2 == 'z')",
        "self.listMap.filter(m, has(m.v2) && m.v2 == 'z').size() == 1",
        "self.listMap.map(m, has(m.v2) && m.v2 == 'z', m.v2).size() == 1",
        "self.listMap.filter(m, has(m.v2) && m.v2 == 'z').map(m, m.v2).size() == 1",
        "self.listMap.exists(m, m.v2 == 'z')",
        "!self.listMap.all(m, m.v2 != 'z')",
        "!self.listMap.all(i, m, has(m.v2) && m.v2 != 'z')",
        "self.listMap.exists(i, m, has(m.v2) && m.v2 == 'z')",
        "self.listMap.existsOne(i, m, has(m.v2) && m.v2 == 'z')",
        "self.listMap.transformList(i, m, has(m.v2) && m.v2 == 'z', m.v2).size() == 1",
        "self.listMap.transformList(i, m, m.v).size() == 3",
      ], [
        ["self.listMap.all(m, m.v2 == 'z')", "no such key: 'v2'"],
        ["self.listMap.exists_one(m, m.v2 == 'z')", "no such key: 'v2'"],
        ["self.listMap.filter(m, m.v2 == 'z').size() == 1", "no such key: 'v2'"],
        ["self.listMap.map(m, m.v2).size() == 1", "no such key: 'v2'"],
        ["self.listMap.map(m, m.v2 == 'z', m.v2).size() == 1", "no such key: 'v2'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: list access") {
      let failures = k8sRules("{'type': 'object', 'properties': {'array': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'array': [1, 1, 2, 2, 3, 3, 4, 5]}", false, [
        "2 in self.array",
        "self.array.all(e, e > 0)",
        "self.array.exists(e, e > 2)",
        "self.array.exists_one(e, e > 4)",
        "!self.array.all(e, e < 2)",
        "!self.array.exists(e, e < 0)",
        "!self.array.exists_one(e, e == 2)",
        "self.array.all(e, e < 100)",
        "size(self.array.filter(e, e%2 == 0)) == 3",
        "self.array.map(e, e * 20).filter(e, e > 50).exists(e, e == 60)",
        "size(self.array) == 8",
        "self.array.all(i, e, e > 0)",
        "self.array.exists(i, e, e > 2)",
        "self.array.existsOne(i, e, e > 4)",
        "self.array.transformList(i, e, e > 2, e * 2).size() > 0",
        "self.array.transformList(i, e, e * 2).size() > 0",
      ], [
        ["self.array[100] == 0", "index out of bounds: 100"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: listSet access") {
      let failures = k8sRules("{'type': 'object', 'properties': {'set': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'set': [1, 2, 3, 4, 5]}", false, [
        "3 in self.set",
        "self.set.all(e, e > 0)",
        "self.set.exists(e, e > 3)",
        "self.set.exists_one(e, e == 3)",
        "!self.set.all(e, e < 3)",
        "!self.set.exists(e, e < 0)",
        "!self.set.exists_one(e, e > 3)",
        "self.set.all(e, e < 10)",
        "size(self.set.filter(e, e%2 == 0)) == 2",
        "self.set.map(e, e * 20).filter(e, e > 50).exists_one(e, e == 60)",
        "size(self.set) == 5",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: typemeta and objectmeta access specified") {
      let failures = k8sRules("{'type': 'object', 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}}}}}", "{'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'xyz'}}", false, [
        "self.kind == 'Pod'",
        "self.apiVersion == 'v1'",
        "self.metadata.name == 'foo'",
        "self.metadata.generateName == 'pickItForMe'",
      ], [
        ["has(self.metadata.namespace)", "undefined field 'namespace'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: typemeta and objectmeta access not specified") {
      let failures = k8sRules("{'type': 'object', 'properties': {'spec': {'type': 'object', 'properties': {'field1': {'type': 'string'}}}}}", "{'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'xyz'}, 'spec': {'field1': 'a'}}", true, [
        "self.kind == 'Pod'",
        "self.apiVersion == 'v1'",
        "self.metadata.name == 'foo'",
        "self.metadata.generateName == 'pickItForMe'",
        "self.spec.field1 == 'a'",
      ], [
        ["has(self.metadata.namespace)", "undefined field 'namespace'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: embedded object") {
      let failures = k8sRules("{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true}}}", "{'embedded': {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'xyz'}, 'spec': {'field1': 'a'}}}", false, [
        "self.embedded.kind == 'Pod'",
        "self.embedded.apiVersion == 'v1'",
        "self.embedded.metadata.name == 'foo'",
        "self.embedded.metadata.generateName == 'pickItForMe'",
      ], [
        ["has(self.embedded.metadata.namespace)", "undefined field 'namespace'"],
        ["has(self.embedded.spec)", "undefined field 'spec'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: embedded object with properties") {
      let failures = k8sRules("{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true, 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}}}, 'spec': {'type': 'object', 'properties': {'field1': {'type': 'string'}}}}}}}", "{'embedded': {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'xyz'}, 'spec': {'field1': 'a'}}}", false, [
        "self.embedded.kind == 'Pod'",
        "self.embedded.apiVersion == 'v1'",
        "self.embedded.metadata.name == 'foo'",
        "self.embedded.metadata.generateName == 'pickItForMe'",
        "self.embedded.spec.field1 == 'a'",
      ], [
        ["has(self.embedded.metadata.namespace)", "undefined field 'namespace'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: embedded object with usage of reserved keywords") {
      let failures = k8sRules("{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true, 'properties': {'kind': {'type': 'string'}, 'apiVersion': {'type': 'string'}, 'metadata': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'generateName': {'type': 'string'}, 'namespace': {'type': 'string'}}}, 'spec': {'type': 'object', 'properties': {'if': {'type': 'string'}}}}}}}", "{'embedded': {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'reserved_keyword_namespace'}, 'spec': {'if': 'reserved_keyword_if'}}}", false, [
        "has(self.embedded.metadata.namespace)",
        "self.embedded.metadata.namespace == 'reserved_keyword_namespace'",
        "has(self.embedded.spec.if)",
        "self.embedded.spec.if == 'reserved_keyword_if'",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: embedded object with preserve unknown") {
      let failures = k8sRules("{'type': 'object', 'properties': {'embedded': {'type': 'object', 'x-kubernetes-embedded-resource': true, 'x-kubernetes-preserve-unknown-fields': true}}}", "{'embedded': {'apiVersion': 'v1', 'kind': 'Pod', 'metadata': {'name': 'foo', 'generateName': 'pickItForMe', 'namespace': 'xyz'}, 'spec': {'field1': 'a'}}}", false, [
        "self.embedded.kind == 'Pod'",
        "self.embedded.apiVersion == 'v1'",
        "self.embedded.metadata.name == 'foo'",
        "self.embedded.metadata.generateName == 'pickItForMe'",
        "has(self.embedded)",
      ], [
        ["has(self.embedded.spec)", "undefined field 'spec'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: string in intOrString") {
      let failures = k8sRules("{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true}}}", "{'something': '25%'}", false, [
        "self.something == '25%'",
        "self.something != 1",
        "self.something == 1 || self.something == '25%'",
        "self.something == '25%' || self.something == 1",
        "type(self.something) == string && self.something == '25%'",
        "type(self.something) == int ? self.something == 1 : self.something == '25%'",
        "self.something != ['anything']",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: int in intOrString") {
      let failures = k8sRules("{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true}}}", "{'something': 1}", false, [
        "self.something == 1",
        "self.something != 'some string'",
        "self.something == 1 || self.something == '25%'",
        "self.something == '25%' || self.something == 1",
        "type(self.something) == int && self.something == 1",
        "type(self.something) == int ? self.something == 1 : self.something == '25%'",
        "self.something != ['anything']",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: null in intOrString") {
      let failures = k8sRules("{'type': 'object', 'properties': {'something': {'x-kubernetes-int-or-string': true, 'nullable': true}}}", "{'something': null}", false, [
        "!has(self.something)",
      ], [
        ["type(self.something) == int", "no such key"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: percent comparison using intOrString") {
      let failures = k8sRules("{'type': 'object', 'properties': {'min': {'x-kubernetes-int-or-string': true}, 'current': {'type': 'integer'}, 'available': {'type': 'integer'}}}", "{'min': '50%', 'current': 5, 'available': 10}", false, [
        "type(self.min) == string && self.min.matches(r'(\\d+(\\.\\d+)?%)')",
        "type(self.min) == int ? self.current <= self.min : double(self.current) / double(self.available) >= double(self.min.replace('%', '')) / 100.0",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: preserve unknown fields") {
      let failures = k8sRules("{'type': 'object', 'properties': {'withUnknown': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true}, 'withUnknownList': {'type': 'array', 'items': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true}, 'x-kubernetes-list-type': 'atomic'}, 'withUnknownFieldList': {'type': 'array', 'items': {'type': 'object', 'properties': {'fieldOfUnknownType': {'x-kubernetes-preserve-unknown-fields': true}}}, 'x-kubernetes-list-type': 'atomic'}, 'anyvalList': {'type': 'array', 'items': {'x-kubernetes-preserve-unknown-fields': true}, 'x-kubernetes-list-type': 'atomic'}, 'anyvalMap': {'type': 'object', 'additionalProperties': {'x-kubernetes-preserve-unknown-fields': true}}, 'anyvalField1': {'x-kubernetes-preserve-unknown-fields': true}, 'anyvalField2': {'x-kubernetes-preserve-unknown-fields': true}}}", "{'withUnknown': {'field1': 'a', 'field2': 'b'}, 'withUnknownList': [{'field1': 'a', 'field2': 'b'}, {'field1': 'x', 'field2': 'y'}, {'field1': 'x', 'field2': 'y'}, {}, {}], 'withUnknownFieldList': [{'fieldOfUnknownType': 'a'}, {'fieldOfUnknownType': 1}, {'fieldOfUnknownType': 1}], 'anyvalList': ['a', 2], 'anyvalMap': {'k': '1'}, 'anyvalField1': 1, 'anyvalField2': 'a'}", false, [
        "has(self.withUnknown)",
        "self.withUnknownList.size() == 5",
        "self.withUnknownList[0] != self.withUnknownList[1]",
        "self.withUnknownList[1] == self.withUnknownList[2]",
        "self.withUnknownList[3] == self.withUnknownList[4]",
        "self.withUnknownFieldList[0] != self.withUnknownFieldList[1]",
        "self.withUnknownFieldList[1] == self.withUnknownFieldList[2]",
      ], [
        ["has(self.withUnknown.field1)", "undefined field 'field1'"],
        ["has(self.anyvalList)", "undefined field 'anyvalList'"],
        ["has(self.anyvalMap)", "undefined field 'anyvalMap'"],
        ["has(self.anyvalField1)", "undefined field 'anyvalField1'"],
        ["has(self.anyvalField2)", "undefined field 'anyvalField2'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: known and unknown fields") {
      let failures = k8sRules("{'type': 'object', 'properties': {'withUnknown': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true, 'properties': {'known': {'type': 'integer'}}}, 'withUnknownList': {'type': 'array', 'items': {'type': 'object', 'x-kubernetes-preserve-unknown-fields': true, 'properties': {'known': {'type': 'integer'}}}, 'x-kubernetes-list-type': 'atomic'}}}", "{'withUnknown': {'known': 1, 'unknown': 'a'}, 'withUnknownList': [{'known': 1, 'unknown': 'a'}, {'known': 1, 'unknown': 'b'}, {'known': 1, 'unknown': 'b'}, {'known': 1}, {'known': 1}, {'known': 2}]}", false, [
        "self.withUnknown.known == 1",
        "self.withUnknownList[0] != self.withUnknownList[1]",
        "self.withUnknownList[1] == self.withUnknownList[2]",
        "self.withUnknownList[0] != self.withUnknownList[1]",
        "self.withUnknownList[0] != self.withUnknownList[3]",
        "self.withUnknownList[0] != self.withUnknownList[5]",
        "self.withUnknownList[3] == self.withUnknownList[4]",
        "self.withUnknownList[4] != self.withUnknownList[5]",
      ], [
        ["has(self.withUnknown.unknown)", "undefined field 'unknown'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: field nullability") {
      let failures = k8sRules("{'type': 'object', 'properties': {'unsetPlainStr': {'type': 'string'}, 'unsetDefaultedStr': {'type': 'string', 'default': 'default value'}, 'unsetNullableStr': {'type': 'string', 'nullable': true}, 'setPlainStr': {'type': 'string'}, 'setDefaultedStr': {'type': 'string', 'default': 'default value'}, 'setNullableStr': {'type': 'string', 'nullable': true}, 'setToNullNullableStr': {'type': 'string', 'nullable': true}}}", "{'setPlainStr': 'v1', 'setDefaultedStr': 'v2', 'setNullableStr': 'v3', 'setToNullNullableStr': null, 'unsetDefaultedStr': 'default value'}", false, [
        "!has(self.unsetPlainStr)",
        "has(self.unsetDefaultedStr) && self.unsetDefaultedStr == 'default value'",
        "!has(self.unsetNullableStr)",
        "has(self.setPlainStr) && self.setPlainStr == 'v1'",
        "has(self.setDefaultedStr) && self.setDefaultedStr == 'v2'",
        "has(self.setNullableStr) && self.setNullableStr == 'v3'",
        "type(self.setNullableStr) != null_type",
        "!has(self.setToNullNullableStr)",
      ], [
        ["self.unsetPlainStr == null", "found no matching overload for '_==_' applied to '(string, null_type)'"],
        ["self.unsetDefaultedStr != null", "found no matching overload for '_!=_' applied to '(string, null_type)'"],
        ["self.unsetNullableStr == null", "found no matching overload for '_==_' applied to '(string, null_type)'"],
        ["self.setPlainStr != null", "found no matching overload for '_!=_' applied to '(string, null_type)'"],
        ["self.setDefaultedStr != null", "found no matching overload for '_!=_' applied to '(string, null_type)'"],
        ["self.setNullableStr != null", "found no matching overload for '_!=_' applied to '(string, null_type)'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: null values in container types") {
      let failures = k8sRules("{'type': 'object', 'properties': {'m': {'type': 'object', 'additionalProperties': {'type': 'string', 'nullable': true}}, 'l': {'type': 'array', 'items': {'type': 'string', 'nullable': true}, 'x-kubernetes-list-type': 'atomic'}, 's': {'type': 'array', 'items': {'type': 'string', 'nullable': true}, 'x-kubernetes-list-type': 'set'}}}", "{'m': {'a': null, 'b': 'not-nil'}, 'l': [null, 'not-nil'], 's': [null, 'not-nil']}", false, [
        "self.m.size() == 2",
        "'a' in self.m",
        "type(self.m['a']) == null_type",
        "self.l.size() == 2",
        "type(self.l[0]) == null_type",
        "self.s.size() == 2",
        "type(self.s[0]) == null_type",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: escaping") {
      let failures = k8sRules("{'type': 'object', 'properties': {'true': {'type': 'integer'}, 'false': {'type': 'integer'}, 'null': {'type': 'integer'}, 'in': {'type': 'integer'}, 'as': {'type': 'integer'}, 'break': {'type': 'integer'}, 'const': {'type': 'integer'}, 'continue': {'type': 'integer'}, 'else': {'type': 'integer'}, 'for': {'type': 'integer'}, 'function': {'type': 'integer'}, 'if': {'type': 'integer'}, 'import': {'type': 'integer'}, 'let': {'type': 'integer'}, 'loop': {'type': 'integer'}, 'package': {'type': 'integer'}, 'namespace': {'type': 'integer'}, 'return': {'type': 'integer'}, 'var': {'type': 'integer'}, 'void': {'type': 'integer'}, 'while': {'type': 'integer'}, 'int': {'type': 'integer'}, 'uint': {'type': 'integer'}, 'double': {'type': 'integer'}, 'bool': {'type': 'integer'}, 'string': {'type': 'integer'}, 'bytes': {'type': 'integer'}, 'list': {'type': 'integer'}, 'map': {'type': 'integer'}, 'null_type': {'type': 'integer'}, 'type': {'type': 'integer'}, 'self': {'type': 'integer'}, 'getDate': {'type': 'integer'}, 'all': {'type': 'integer'}, '_true': {'type': 'integer'}, 'dot.dot': {'type': 'integer'}, 'dash-dash': {'type': 'integer'}, 'slash/slash': {'type': 'integer'}, 'underscore_underscore': {'type': 'integer'}, 'doubleunderscore__doubleunderscore': {'type': 'integer'}, 'size': {'type': 'string'}}}", "{'true': 1, 'false': 2, 'null': 3, 'in': 4, 'as': 5, 'break': 6, 'const': 7, 'continue': 8, 'else': 9, 'for': 10, 'function': 11, 'if': 12, 'import': 13, 'let': 14, 'loop': 15, 'package': 16, 'namespace': 17, 'return': 18, 'var': 19, 'void': 20, 'while': 21, 'int': 101, 'uint': 102, 'double': 103, 'bool': 104, 'string': 105, 'bytes': 106, 'list': 107, 'map': 108, 'null_type': 109, 'type': 110, 'self': 201, 'getDate': 202, 'all': 203, 'size': '204', '_true': 301, 'dot.dot': 401, 'dash-dash': 402, 'slash/slash': 403, 'underscore_underscore': 404, 'doubleunderscore__doubleunderscore': 405}", false, [
        "self.__true__ == 1",
        "self.__false__ == 2",
        "self.__null__ == 3",
        "self.__in__ == 4",
        "self.__as__ == 5",
        "self.__break__ == 6",
        "self.__const__ == 7",
        "self.__continue__ == 8",
        "self.__else__ == 9",
        "self.__for__ == 10",
        "self.__function__ == 11",
        "self.__if__ == 12",
        "self.__import__ == 13",
        "self.__let__ == 14",
        "self.__loop__ == 15",
        "self.__package__ == 16",
        "self.__namespace__ == 17",
        "self.__return__ == 18",
        "self.__var__ == 19",
        "self.__void__ == 20",
        "self.__while__ == 21",
        "self.__true__ == 1",
        "self.int == 101",
        "self.uint == 102",
        "self.double == 103",
        "self.bool == 104",
        "self.string == 105",
        "self.bytes == 106",
        "self.list == 107",
        "self.map == 108",
        "self.null_type == 109",
        "self.type == 110",
        "self.self == 201",
        "self.getDate == 202",
        "self.all == 203",
        "self.size == '204'",
        "self._true == 301",
        "self.__true__ != 301",
        "self.dot__dot__dot == 401",
        "self.dash__dash__dash == 402",
        "self.slash__slash__slash == 403",
        "self.underscore_underscore == 404",
        "self.doubleunderscore__underscores__doubleunderscore == 405",
      ], [
        ["self.true == 1", "expected a field name after '.'"],
        ["self == 201", "found no matching overload for '_==_'"],
        ["self.__illegal__ == 301", "undefined field '__illegal__'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: map keys are not escaped") {
      let failures = k8sRules("{'type': 'object', 'properties': {'m': {'type': 'object', 'additionalProperties': {'type': 'integer'}}}}", "{'m': {'@': 1, '9': 2, 'int': 3, './-': 4, '👑': 5}}", false, [
        "self.m['@'] == 1",
        "self.m['9'] == 2",
        "self.m['int'] == 3",
        "self.m['./-'] == 4",
        "self.m['👑'] == 5",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: object types are not accessible") {
      let failures = k8sRules("{'type': 'object', 'properties': {'nestedInMap': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'inMapField': {'type': 'integer'}}}}, 'nestedInList': {'type': 'array', 'items': {'type': 'object', 'properties': {'inListField': {'type': 'integer'}}}, 'x-kubernetes-list-type': 'atomic'}}}", "{'nestedInMap': {'k1': {'inMapField': 1}, 'k2': {'inMapField': 2}}, 'nestedInList': [{'inListField': 1}, {'inListField': 2}]}", false, [
        "type(self) == type(self)",
        "type(self.nestedInMap['k1']) == type(self.nestedInMap['k2'])",
        "type(self.nestedInList[0]) == type(self.nestedInList[1])",
      ], [
        ["string(type(self.nestedInList[0])).endsWith('.nestedInList.@idx')", "found no matching overload for 'string' applied to '(type"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: container type composition") {
      let failures = k8sRules("{'type': 'object', 'properties': {'obj': {'type': 'object', 'properties': {'field': {'type': 'string'}}}, 'mapOfMap': {'type': 'object', 'additionalProperties': {'type': 'object', 'additionalProperties': {'type': 'string'}}}, 'mapOfObj': {'type': 'object', 'additionalProperties': {'type': 'object', 'properties': {'field2': {'type': 'string'}}}}, 'mapOfListMap': {'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k']}}, 'mapOfList': {'type': 'object', 'additionalProperties': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}}, 'listMapOfObj': {'type': 'array', 'items': {'type': 'object', 'properties': {'k2': {'type': 'string'}, 'v2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k2']}, 'listOfMap': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'x-kubernetes-list-type': 'atomic'}, 'listOfObj': {'type': 'array', 'items': {'type': 'object', 'properties': {'field3': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic'}, 'listOfListMap': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k3': {'type': 'string'}, 'v3': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k3']}, 'x-kubernetes-list-type': 'atomic'}}}", "{'obj': {'field': 'a'}, 'mapOfMap': {'x': {'y': 'b'}}, 'mapOfObj': {'k': {'field2': 'c'}}, 'mapOfListMap': {'o': [{'k': '1', 'v': 'd'}]}, 'mapOfList': {'l': ['e']}, 'listMapOfObj': [{'k2': '2', 'v2': 'f'}], 'listOfMap': [{'z': 'g'}], 'listOfObj': [{'field3': 'h'}], 'listOfListMap': [[{'k3': '3', 'v3': 'i'}]]}", false, [
        "self.obj.field == 'a'",
        "self.mapOfMap['x']['y'] == 'b'",
        "self.mapOfObj['k'].field2 == 'c'",
        "self.mapOfListMap['o'].exists(e, e.k == '1' && e.v == 'd')",
        "self.mapOfList['l'][0] == 'e'",
        "self.listMapOfObj.exists(e, e.k2 == '2' && e.v2 == 'f')",
        "self.listOfMap[0]['z'] == 'g'",
        "self.listOfObj[0].field3 == 'h'",
        "self.listOfListMap[0].exists(e, e.k3 == '3' && e.v3 == 'i')",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: stdlib list functions") {
      let failures = k8sRules("{'type': 'object', 'properties': {'ints': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedInts': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyInts': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'atomic'}, 'doubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedDoubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyDoubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'intBackedDoubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedIntBackedDDoubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyIntBackedDDoubles': {'type': 'array', 'items': {'type': 'number', 'format': 'double'}, 'x-kubernetes-list-type': 'atomic'}, 'durations': {'type': 'array', 'items': {'type': 'string', 'format': 'duration'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedDurations': {'type': 'array', 'items': {'type': 'string', 'format': 'duration'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyDurations': {'type': 'array', 'items': {'type': 'string', 'format': 'duration'}, 'x-kubernetes-list-type': 'atomic'}, 'strings': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedStrings': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyStrings': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}, 'dates': {'type': 'array', 'items': {'type': 'string', 'format': 'date'}, 'x-kubernetes-list-type': 'atomic'}, 'unsortedDates': {'type': 'array', 'items': {'type': 'string', 'format': 'date'}, 'x-kubernetes-list-type': 'atomic'}, 'emptyDates': {'type': 'array', 'items': {'type': 'string', 'format': 'date'}, 'x-kubernetes-list-type': 'atomic'}, 'objs': {'type': 'array', 'items': {'type': 'object', 'properties': {'f1': {'type': 'string'}, 'f2': {'type': 'string'}}}, 'x-kubernetes-list-type': 'atomic'}}}", "{'ints': [1, 2, 2, 3], 'unsortedInts': [2, 1], 'emptyInts': [], 'doubles': [1.0, 2.0, 2.0, 3.0], 'unsortedDoubles': [2.0, 1.0], 'emptyDoubles': [], 'intBackedDoubles': [1, 2, 2, 3], 'unsortedIntBackedDDoubles': [2, 1], 'emptyIntBackedDDoubles': [], 'durations': ['1s', '1m', '1m', '1h'], 'unsortedDurations': ['1m', '1s'], 'emptyDurations': [], 'strings': ['a', 'b', 'b', 'c'], 'unsortedStrings': ['b', 'a'], 'emptyStrings': [], 'dates': ['2000-01-01', '2000-02-01', '2000-02-01', '2010-01-01'], 'unsortedDates': ['2000-02-01', '2000-01-01'], 'emptyDates': [], 'objs': [{'f1': 'a', 'f2': 'a'}, {'f1': 'a', 'f2': 'b'}, {'f1': 'a', 'f2': 'b'}, {'f1': 'a', 'f2': 'c'}]}", false, [
        "self.ints.sum() == 8",
        "self.ints.min() == 1",
        "self.ints.max() == 3",
        "self.emptyInts.sum() == 0",
        "self.ints.isSorted()",
        "self.emptyInts.isSorted()",
        "self.unsortedInts.isSorted() == false",
        "self.ints.indexOf(2) == 1",
        "self.ints.lastIndexOf(2) == 2",
        "self.ints.indexOf(10) == -1",
        "self.ints.lastIndexOf(10) == -1",
        "self.doubles.sum() == 8.0",
        "self.doubles.min() == 1.0",
        "self.doubles.max() == 3.0",
        "self.emptyDoubles.sum() == 0.0",
        "self.doubles.isSorted()",
        "self.emptyDoubles.isSorted()",
        "self.unsortedDoubles.isSorted() == false",
        "self.doubles.indexOf(2.0) == 1",
        "self.doubles.lastIndexOf(2.0) == 2",
        "self.doubles.indexOf(10.0) == -1",
        "self.doubles.lastIndexOf(10.0) == -1",
        "self.intBackedDoubles.sum() == 8.0",
        "self.intBackedDoubles.min() == 1.0",
        "self.intBackedDoubles.max() == 3.0",
        "self.emptyIntBackedDDoubles.sum() == 0.0",
        "self.intBackedDoubles.isSorted()",
        "self.emptyDoubles.isSorted()",
        "self.unsortedIntBackedDDoubles.isSorted() == false",
        "self.intBackedDoubles.indexOf(2.0) == 1",
        "self.intBackedDoubles.lastIndexOf(2.0) == 2",
        "self.intBackedDoubles.indexOf(10.0) == -1",
        "self.intBackedDoubles.lastIndexOf(10.0) == -1",
        "self.durations.sum() == duration('1h2m1s')",
        "self.durations.min() == duration('1s')",
        "self.durations.max() == duration('1h')",
        // Skipped, an empty list's sum() is the int 0: "self.emptyDurations.sum() == duration('0')"
        "self.durations.isSorted()",
        "self.emptyDurations.isSorted()",
        "self.unsortedDurations.isSorted() == false",
        "self.durations.indexOf(duration('1m')) == 1",
        "self.durations.lastIndexOf(duration('1m')) == 2",
        "self.durations.indexOf(duration('2m')) == -1",
        "self.durations.lastIndexOf(duration('2m')) == -1",
        "self.strings.min() == 'a'",
        "self.strings.max() == 'c'",
        "self.strings.isSorted()",
        "self.emptyStrings.isSorted()",
        "self.unsortedStrings.isSorted() == false",
        "self.strings.indexOf('b') == 1",
        "self.strings.lastIndexOf('b') == 2",
        "self.strings.indexOf('x') == -1",
        "self.strings.lastIndexOf('x') == -1",
        "self.dates.min() == timestamp('2000-01-01T00:00:00.000Z')",
        "self.dates.max() == timestamp('2010-01-01T00:00:00.000Z')",
        "self.dates.isSorted()",
        "self.emptyDates.isSorted()",
        "self.unsortedDates.isSorted() == false",
        "self.dates.indexOf(timestamp('2000-02-01T00:00:00.000Z')) == 1",
        "self.dates.lastIndexOf(timestamp('2000-02-01T00:00:00.000Z')) == 2",
        "self.dates.indexOf(timestamp('2005-02-01T00:00:00.000Z')) == -1",
        "self.dates.lastIndexOf(timestamp('2005-02-01T00:00:00.000Z')) == -1",
        "[[1], [2]].indexOf([1]) == 0",
        "[{'a': 1}, {'b': 2}].lastIndexOf({'b': 2}) == 1",
        "self.objs.indexOf(self.objs[1]) == 1",
        "self.objs.lastIndexOf(self.objs[1]) == 2",
        "([0] + self.emptyInts).min() == 0",
        "dyn([]).sum() == 0",
        "dyn([1, 2]).sum() == 3",
        "dyn([1.0, 2.0]).sum() == 3.0",
        "[].sum() == 0",
      ], [
        ["self.emptyInts.min() == 1", "min called on empty list"],
        ["self.emptyInts.max() == 3", "max called on empty list"],
        ["self.emptyDoubles.min() == 1.0", "min called on empty list"],
        ["self.emptyDoubles.max() == 3.0", "max called on empty list"],
        ["self.emptyStrings.min() == 'a'", "min called on empty list"],
        ["self.emptyStrings.max() == 'c'", "max called on empty list"],
        ["['a', 'b'].sum() == 'c'", "found no matching overload for 'sum' applied to 'list(string).()"],
        ["[[1], [2]].min() == [1]", "found no matching overload for 'min' applied to 'list(list(int)).()"],
        ["[{'a': 1}, {'b': 2}].max() == {'b': 2}", "found no matching overload for 'max' applied to 'list(map(string, int)).()"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: stdlib regex functions") {
      let failures = k8sRules("{'type': 'object', 'properties': {'str': {'type': 'string'}}}", "{'str': 'this is a 123 string 456'}", false, [
        "self.str.find('[0-9]+') == '123'",
        "self.str.find('[0-9]+') != '456'",
        "self.str.find('xyz') == ''",
        "self.str.findAll('[0-9]+') == ['123', '456']",
        "self.str.findAll('[0-9]+', 0) == []",
        "self.str.findAll('[0-9]+', 1) == ['123']",
        "self.str.findAll('[0-9]+', 2) == ['123', '456']",
        "self.str.findAll('[0-9]+', 3) == ['123', '456']",
        "self.str.findAll('[0-9]+', -1) == ['123', '456']",
        "self.str.findAll('xyz') == []",
        "self.str.findAll('xyz', 1) == []",
      ], [
        ["self.str.find(')') == ''", "invalid regular expression"],
        ["self.str.findAll(')') == []", "invalid regular expression"],
        ["self.str.findAll(')', 1) == []", "invalid regular expression"],
        ["self.str.matches('x++')", "invalid regular expression"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: URL parsing") {
      let failures = k8sRules("{'type': 'object', 'properties': {'url': {'type': 'string'}}}", "{'url': 'https://user:pass@kubernetes.io:80/docs/home?k1=a&k2=b&k2=c#anchor'}", false, [
        "url('/path').getScheme() == ''",
        "url('https://example.com/').getScheme() == 'https'",
        "url('https://example.com:80/').getHost() == 'example.com:80'",
        "url('https://example.com/').getHost() == 'example.com'",
        "url('https://[::1]:80/').getHost() == '[::1]:80'",
        "url('https://[::1]/').getHost() == '[::1]'",
        "url('/path').getHost() == ''",
        "url('https://example.com:80/').getHostname() == 'example.com'",
        "url('https://127.0.0.1/').getHostname() == '127.0.0.1'",
        "url('https://[::1]/').getHostname() == '::1'",
        "url('/path').getHostname() == ''",
        "url('https://example.com:80/').getPort() == '80'",
        "url('https://example.com/').getPort() == ''",
        "url('/path').getPort() == ''",
        "url('https://example.com/path').getEscapedPath() == '/path'",
        "url('https://example.com/with space/').getEscapedPath() == '/with%20space/'",
        "url('https://example.com').getEscapedPath() == ''",
        "url('https://example.com/path?k1=a&k2=b&k2=c').getQuery() == { 'k1': ['a'], 'k2': ['b', 'c']}",
        "url('https://example.com/path?key with spaces=value with spaces').getQuery() == { 'key with spaces': ['value with spaces']}",
        "url('https://example.com/path?').getQuery() == {}",
        "url('https://example.com/path').getQuery() == {}",
        "url(self.url).getScheme() == 'https'",
        "url(self.url).getHost() == 'kubernetes.io:80'",
        "url(self.url).getHostname() == 'kubernetes.io'",
        "url(self.url).getPort() == '80'",
        "url(self.url).getEscapedPath() == '/docs/home'",
        "url(self.url).getQuery() == {'k1': ['a'], 'k2': ['b', 'c']}",
        "isURL('https://user:pass@example.com:80/path?query=val#fragment')",
        "isURL('/path') == true",
        "isURL('https://a:b:c/') == false",
        "isURL('../relative-path') == false",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: optionals") {
      let failures = k8sRules("{'type': 'object', 'properties': {'presentObj': {'type': 'object', 'properties': {'presentStr': {'type': 'string'}}}, 'absentObj': {'type': 'object', 'properties': {'absentStr': {'type': 'string'}}}, 'm': {'type': 'object', 'additionalProperties': {'type': 'string'}}, 'l': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'atomic'}}}", "{'presentObj': {'presentStr': 'value'}, 'm': {'k': 'v'}, 'l': ['a']}", false, [
        "self.?presentObj.?presentStr == optional.of('value')",
        "self.presentObj.?presentStr == optional.of('value')",
        "self.presentObj.?presentStr.or(optional.of('nope')) == optional.of('value')",
        "self.presentObj.?presentStr.orValue('') == 'value'",
        "self.presentObj.?presentStr.hasValue() == true",
        "self.presentObj.?presentStr.optMap(v, v == 'value').hasValue()",
        "self.?absentObj.?absentStr == optional.none()",
        "self.?absentObj.?absentStr.or(optional.of('nope')) == optional.of('nope')",
        "self.?absentObj.?absentStr.orValue('nope') == 'nope'",
        "self.?absentObj.?absentStr.hasValue() == false",
        "self.?absentObj.?absentStr.optMap(v, v == 'value').hasValue() == false",
        "self.m[?'k'] == optional.of('v')",
        "self.m[?'k'].or(optional.of('nope')) == optional.of('v')",
        "self.m[?'k'].orValue('') == 'v'",
        "self.m[?'k'].hasValue() == true",
        "self.m[?'k'].optMap(v, v == 'v').hasValue()",
        "self.m[?'x'] == optional.none()",
        "self.m[?'x'].or(optional.of('nope')) == optional.of('nope')",
        "self.m[?'x'].orValue('nope') == 'nope'",
        "self.m[?'x'].hasValue() == false",
        "self.m[?'x'].hasValue() == false",
        "self.l[?0] == optional.of('a')",
        "self.l[?1] == optional.none()",
        "self.l[?0].orValue('') == 'a'",
        "self.l[?0].hasValue() == true",
        "self.l[?0].optMap(v, v == 'a').hasValue()",
        "self.l[?1] == optional.none()",
        "self.l[?1].or(optional.of('nope')) == optional.of('nope')",
        "self.l[?1].orValue('nope') == 'nope'",
        "self.l[?1].hasValue() == false",
        "self.l[?1].hasValue() == false",
        "optional.ofNonZeroValue(1).hasValue()",
        "optional.ofNonZeroValue(uint(1)).hasValue()",
        "optional.ofNonZeroValue(1.1).hasValue()",
        "optional.ofNonZeroValue('a').hasValue()",
        "optional.ofNonZeroValue(true).hasValue()",
        "optional.ofNonZeroValue(['a']).hasValue()",
        "optional.ofNonZeroValue({'k': 'v'}).hasValue()",
        "optional.ofNonZeroValue(timestamp('2011-08-18T00:00:00.000+01:00')).hasValue()",
        "optional.ofNonZeroValue(duration('19h3m37s10ms')).hasValue()",
        "optional.ofNonZeroValue(null) == optional.none()",
        "optional.ofNonZeroValue(0) == optional.none()",
        "optional.ofNonZeroValue(uint(0)) == optional.none()",
        "optional.ofNonZeroValue(0.0) == optional.none()",
        "optional.ofNonZeroValue('') == optional.none()",
        "optional.ofNonZeroValue(false) == optional.none()",
        "optional.ofNonZeroValue([]) == optional.none()",
        "optional.ofNonZeroValue({}) == optional.none()",
        "optional.ofNonZeroValue(timestamp('0001-01-01T00:00:00.000+00:00')) == optional.none()",
        "optional.ofNonZeroValue(duration('0s')) == optional.none()",
        "{?'k': optional.none(), 'k2': 'v2'} == {'k2': 'v2'}",
        "{?'k': optional.of('v'), 'k2': 'v2'} == {'k': 'v', 'k2': 'v2'}",
        "['a', ?optional.none(), 'c'] == ['a', 'c']",
        "['a', ?optional.of('v'), 'c'] == ['a', 'v', 'c']",
      ], [
        ["self.absentObj.?absentStr == optional.none()", "no such key: 'absentObj'"],
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: quantity") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", "{'val1': '20', 'val2': '200M'}", false, [
        "isQuantity(self.val1)",
        "isQuantity(self.val2)",
        "isQuantity(\"20Mi\")",
        "quantity(self.val2) == quantity(\"0.2G\") && quantity(\"0.2G\") == quantity(\"200M\")",
        "quantity(\"2M\") == quantity(\"0.002G\") && quantity(\"2000k\") == quantity(\"2M\") && quantity(\"0.002G\") == quantity(\"2000k\")",
        "quantity(self.val1).isLessThan(quantity(\"100M\"))",
        "quantity(self.val2).isGreaterThan(quantity(\"50M\"))",
        "quantity(self.val2).compareTo(quantity(\"0.2G\")) == 0",
        "quantity(\"50k\").add(quantity(self.val1)) == quantity(\"50.02k\")",
        "quantity(\"50k\").sub(quantity(self.val1)) == quantity(\"49980\")",
        "quantity(self.val1).isInteger()",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: IP and CIDR") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", "{'val1': '20', 'val2': '200M'}", false, [
        "isIP(\"192.168.0.1\")",
        "ip.isCanonical(\"127.0.0.1\")",
        "ip(\"192.168.0.1\").family() > 0",
        "ip(\"0.0.0.0\").isUnspecified()",
        "ip(\"127.0.0.1\").isLoopback()",
        "ip(\"224.0.0.1\").isLinkLocalMulticast()",
        "ip(\"192.168.0.1\").isGlobalUnicast()",
        "type(ip(\"192.168.0.1\")) == net.IP",
        "cidr(\"192.168.0.0/24\").containsIP(ip(\"192.168.0.1\"))",
        "cidr(\"192.168.0.0/24\").containsCIDR(\"192.168.0.0/25\")",
        "cidr(\"2001:db8::/32\").containsCIDR(cidr(\"2001:db8::/33\"))",
        "type(cidr(\"2001:db8::/32\").ip()) == net.IP",
        "cidr('192.168.0.0/24') == cidr('192.168.0.0/24').masked()",
        "cidr('192.168.0.0/16').prefixLength() == 16",
        "cidr('::1/128').ip().family() == 6",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: format") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'string'}, 'val2': {'type': 'string'}}}", "{'val1': '20', 'val2': '200M'}", false, [
        "format.dns1123Label().validate(\"my-label-name\") == optional.none()",
        "format.dns1123Subdomain().validate(\"apiextensions.k8s.io\") == optional.none()",
        "format.qualifiedName().validate(\"apiextensions.k8s.io/v1beta1\") == optional.none()",
        "format.dns1123LabelPrefix().validate(\"my-label-prefix-\") == optional.none()",
        "format.dns1123SubdomainPrefix().validate(\"mysubdomain.prefix.-\") == optional.none()",
        "format.dns1035LabelPrefix().validate(\"my-label-prefix-\") == optional.none()",
        "format.uri().validate(\"http://example.com\") == optional.none()",
        "format.uuid().validate(\"123e4567-e89b-12d3-a456-426614174000\") == optional.none()",
        "format.byte().validate(\"aGVsbG8=\") == optional.none()",
        "format.date().validate(\"2021-01-01\") == optional.none()",
        "format.datetime().validate(\"2021-01-01T00:00:00Z\") == optional.none()",
        "format.named(\"dns1123Label\").value().validate(\"my-name\") == optional.none()",
        "format.dns1123Label().validate(\"contains a space\").value()[0] == \"a lowercase RFC 1123 label must consist of lower case alphanumeric characters or \\'-\\', and must start and end with an alphanumeric character (e.g. \\'my-name\\',  or \\'123-abc\\', regex used for validation is \\'[a-z0-9]([-a-z0-9]*[a-z0-9])?\\')\"",
        "!format.named(\"unknown\").hasValue()",
      ], [
      ]);
      assert(failures == "") { failures };
    }

Kubernetes' compilation cases (`TestCelCompilation` in
`cel/compilation_test.go`): rules that compile, or fail to with the
error given.

    test("kubernetes compilation") {
      let obj = "{'type': 'object', 'properties': {'namespace': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}}, 'if': {'type': 'integer'}, 'self': {'type': 'integer'}}}";
      let val = "{'type': 'object', 'properties': {'val': {'type': 'integer', 'format': 'int64'}}}";
      for (let c of [
        ["{'type': 'object', 'properties': {'minReplicas': {'type': 'integer'}, 'maxReplicas': {'type': 'integer'}}}", "self.minReplicas < self.maxReplicas", "bool"],
        ["{'type': 'string'}", "self.startsWith('s')", "bool"],
        ["{'type': 'string', 'format': 'byte'}", "string(self).endsWith('s')", "bool"],
        ["{'type': 'boolean'}", "self == true", "bool"],
        ["{'type': 'integer'}", "self > 0", "bool"],
        ["{'type': 'number'}", "self > 1.0", "bool"],
        ["{'type': 'object', 'properties': {'nestedObj': ${val}}}", "self.nestedObj.val == 10", "bool"],
        ["{'type': 'object', 'properties': {'nestedObj': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}}}}", "size(self.nestedObj[0]) == 10", "bool"],
        ["{'type': 'array', 'items': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}}}", "size(self[0][0]) == 10", "bool"],
        ["{'type': 'array', 'items': {'type': 'object', 'properties': {'nestedObj': ${val}}}}", "self[0].nestedObj.val == 10", "bool"],
        ["{'type': 'object', 'additionalProperties': {'type': 'boolean', 'nullable': false}}", "size(self) > 0", "bool"],
        ["{'type': 'number'}", "size(self) == 10", "1:1: found no matching overload for 'size' applied to '(double)'"],
        ["{'type': 'integer'}", "size(self) == 10", "1:1: found no matching overload for 'size' applied to '(int)'"],
        [obj, "size(self.__namespace__[0]) == 10", "bool"],
        [obj, "self.__if__ == 10", "bool"],
        [obj, "self.self == 10", "bool"],
        [obj, "size(self.namespace[0]) == 10", "bool"],
        [obj, "self.if == 10", "bool"],
        [obj, "self == 10", "1:6: found no matching overload for '_==_' applied to '(Object, int)'"],
      ]) {
        assert(ruleType(c[0], c[1]) == c[2]) { "${c[1]}: ${ruleType(c[0], c[1])}" };
      }
    }
