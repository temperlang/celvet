# Kubernetes validation

`schema.validate(data)` checks data against its
[schema](k8s-schemas.temper.md)'s rules, the `x-kubernetes-validations`
anywhere in it, as Kubernetes does a custom resource's, without a
cluster; `validate(data, old)` checks an update, with transition rules
(those reading `oldSelf`). It gives each rule that fails, as a
`CelViolation`, in Kubernetes' order. (Translated from
`apiextensions-apiserver`'s `schema/cel` validation and compilation,
and `apimachinery`'s field errors, Apache-2.0, Copyright The
Kubernetes Authors; see NOTICE.)

```temper inert
let schema = CelSchema.resourceFromJson(parseJson(crdSchemaText));
for (let v of schema.validate(parseJson(objectText))) {
  console.log(v.toString());  // spec: Invalid value: "object": minReplicas must not exceed maxReplicas
}
```

As in Kubernetes:

- Rules run where their schema has data that isn't `null`: a rule
  on a list's items runs on each item, and one on a map's values on
  each value, by key. Each node's rules run in order, then its items
  or values, then its properties, by name.
- `self` is the node's data, and `oldSelf` its old data: the old
  object's same property or map value, or, in a list of
  `x-kubernetes-list-type: map`, the old item with the same keys. A
  rule reading `oldSelf` runs only when there's old data, unless it
  has `optionalOldSelf: true`, when `oldSelf` is an optional.
- A rule that's false gives its `message` (trimmed), or with a
  `messageExpression` that gives a non-empty string of one line up to
  5120 bytes, that string, and failing those, `failed rule: <rule>`.
- Its `reason` (`FieldValueInvalid`, the default,
  `FieldValueForbidden`, `FieldValueRequired`, or
  `FieldValueDuplicate`) is the violation's `type`, and its
  `fieldPath` (`.spec.replicas`, `['a.b']`) is added to its `field`.
- A rule that can't compile, or gives an error, is a violation
  too, `FieldValueInvalid`, with Kubernetes' wording.
- Each rule and message expression runs within Kubernetes' per-call
  cost limit, 1,000,000, and all of them within its budget for one
  object, 10,000,000; past either, validation stops, with Kubernetes'
  error.

Not yet: rules under `allOf`; ratcheting, Kubernetes' updates (since
1.30) that only warn of a rule without `oldSelf` failing where the
value didn't change; the CRD-wide limits on estimated costs; and the
warnings Kubernetes gives a CRD's rules as it's written. Data that
doesn't fit the schema (which Kubernetes rejects before its rules
run) fails each rule on it with the reason.

    export class CelViolation(
      /** Kubernetes' error type: `FieldValueInvalid`, `FieldValueForbidden`, `FieldValueRequired`, or `FieldValueDuplicate`. */
      public type: String,
      /** Where, as Kubernetes writes a field path (`spec.ports[0].name`), or empty for the root. */
      public field: String,
      /** Why: the rule's message, or what went wrong running it. */
      public detail: String,
      /** The data as Kubernetes shows it in the error, or null where it doesn't. */
      private shown: String?,
    ) {
      /** The error as Kubernetes writes it. */
      public toString(): String {
        let at = if (field == "") { "<nil>" } else { field };
        let kind = when (type) {
          "FieldValueForbidden" -> "Forbidden";
          "FieldValueRequired" -> "Required value";
          "FieldValueDuplicate" -> "Duplicate value";
          else -> "Invalid value";
        };
        let value = shown;
        let body = if (value == null || type == "FieldValueForbidden" || type == "FieldValueRequired") { kind } else { "${kind}: ${value}" };
        if (detail == "") { "${at}: ${body}" } else { "${at}: ${body}: ${detail}" }
      }
    }

Kubernetes' limits for rules: per call, for one object's rules
together, and for a message.

    let perCallLimit = 1_000_000;
    let runtimeCostBudget = 10_000_000;
    let maxMessageBytes = 5120;

## Rules

A rule as a schema writes it, with `reason` defaulting to
`FieldValueInvalid`.

    class SchemaRule(
      public rule: String,
      public message: String,
      public messageExpression: String,
      public reason: String,
      public fieldPath: String,
      public optionalOldSelf: Boolean,
    ) {}

    let ruleReasons = ["FieldValueInvalid", "FieldValueForbidden", "FieldValueRequired", "FieldValueDuplicate"];

    let readRules(o: JsonObject, at: String): List<SchemaRule> throws CelDeclarationError {
      let v = o.propertyValueOrNull("x-kubernetes-validations");
      if (v == null) { return []; }
      let problem = schemaProblem("'x-kubernetes-validations' must be a list of rules", at);
      if (!(v is JsonArray)) { throw problem; }
      let out = new ListBuilder<SchemaRule>();
      for (let r of (v as JsonArray orelse panic()).elements) {
        if (!(r is JsonObject)) { throw problem; }
        let ro = r as JsonObject orelse panic();
        let reason = try stringIn(ro, "reason", at);
        if (reason != "" && !isOneOf(reason, ruleReasons)) { throw schemaProblem("unsupported rule reason '${reason}'", at); }
        out.add(new SchemaRule(
          try stringIn(ro, "rule", at), try stringIn(ro, "message", at), try stringIn(ro, "messageExpression", at),
          if (reason == "") { "FieldValueInvalid" } else { reason }, try stringIn(ro, "fieldPath", at),
          try flagIn(ro, "optionalOldSelf", at),
        ));
      }
      out.toList()
    }

What Kubernetes names a failing rule by: its message, or its source.

    let ruleName(r: SchemaRule): String {
      let message = trimSpace(r.message);
      if (message == "") { trimSpace(r.rule) } else { message }
    }

## Compiling

Each schema's rules compile once, the first time it validates: with
`self` of the node's type, and `oldSelf` of it too, or an optional of
it with `optionalOldSelf`, in Kubernetes' environment for CRD rules
(as `ruleEnv()` gives it). A tree of nodes follows the schema, only
where rules are, with each node's properties by name.

    class CompiledRule(
      public rule: SchemaRule,
      /** The program, or null when the rule is empty or didn't compile. */
      public program: CelProgram?,
      /** Why it didn't compile, or null. */
      public error: String?,
      public readsOldSelf: Boolean,
      /** The message expression, or null when there's none or it didn't compile. */
      public message: CelProgram?,
      /** The normalized `fieldPath`, or empty. */
      public fieldPath: String,
    ) {}

    class RuleNode(
      public schema: SchemaNode,
      public rules: List<CompiledRule>,
      /** Whether any of its rules reads `oldSelf`, so `oldSelf` is set. */
      public readsOldSelf: Boolean,
      public items: RuleNode?,
      public additional: RuleNode?,
      public properties: List<RuleProperty>,
    ) {}

    class RuleProperty(public name: String, public node: RuleNode) {}

The rules of `s` and below it, typed as named `name`, or null when
there are none.

    let ruleNode(s: SchemaNode, name: String): RuleNode? {
      let type = schemaType(s, name);
      if (type == null) { return null; }
      let items = s.items;
      let itemsNode = if (items == null) { null } else { ruleNode(items, "${name}.@idx") };
      let additional = s.additional;
      let additionalNode = if (additional == null) { null } else { ruleNode(additional, "${name}.@elem") };
      let properties = new ListBuilder<RuleProperty>();
      for (let p of s.properties ?? []) {
        let node = ruleNode(p.schema, "${name}.${p.escaped ?? p.name}");
        if (node != null) { properties.add(new RuleProperty(p.name, node)); }
      }
      if (s.rules.isEmpty && itemsNode == null && additionalNode == null && properties.isEmpty) { return null; }
      let compiled = new ListBuilder<CompiledRule>();
      var readsOld = false;
      if (!s.rules.isEmpty) {
        let plain = nodeEnv(type, false);
        let optional = nodeEnv(type, true);
        for (let r of s.rules) {
          let c = compileRule(r, if (r.optionalOldSelf) { optional } else { plain }, s);
          if (c.readsOldSelf) { readsOld = true; }
          compiled.add(c);
        }
      }
      let sorted = properties.toList().sorted { (a: RuleProperty, b: RuleProperty): Int => compareStrings(a.name, b.name) };
      new RuleNode(s, compiled.toList(), readsOld, itemsNode, additionalNode, sorted)
    }

The environment for rules on data of `type`: Kubernetes' environment,
with its sizes and constants as [`ruleEnv()`](k8s-schemas.temper.md)
has them.

    let nodeEnv(type: CelTypeSpec, optionalOldSelf: Boolean): CelEnv {
      let all = kubernetesExtensions().toListBuilder();
      let size = type.maxSize;
      all.add(new SchemaSizes(if (size == null) { unboundedFloat } else { size.toFloat64() }));
      let old = if (optionalOldSelf) { CelTypeSpec.optionalOf(type) } else { type };
      {
        declarations: new CelDeclarations([new CelVariable("self", type), new CelVariable("oldSelf", old)]),
        extensions: all.toList(),
      }
    }

A rule compiles to a `bool`, its message expression to a `string`;
Kubernetes rejects a CRD whose rules don't, and a message expression
that doesn't falls back to the message here. So does a `fieldPath`
that isn't [valid](#field-paths).

    let compileRule(r: SchemaRule, env: CelEnv, s: SchemaNode): CompiledRule {
      let path = normalizedFieldPath(r.fieldPath, s) ?? "";
      if (trimSpace(r.rule) == "") { return new CompiledRule(r, null, null, false, null, path); }
      let program = do { CelProgram.compile(r.rule, env) } catch (e) {
        return new CompiledRule(r, null, "compilation failed: ${compileProblem(e)}", false, null, path);
      };
      if (program.resultType.name != "bool") {
        return new CompiledRule(r, null, "cel expression must evaluate to a bool", false, null, path);
      }
      var message: CelProgram? = null;
      if (r.messageExpression != "") {
        let m = do { CelProgram.compile(r.messageExpression, env) } catch (e) { null };
        if (m != null && m.resultType.name == "string") { message = m; }
      }
      new CompiledRule(r, program, null, readsVariable(r.rule, "oldSelf", env), message, path)
    }

    let compileProblem(e: CelvetError): String {
      when (e) {
        is CelCheckError -> e.format();
        is CelSyntaxError -> e.format();
        else -> e.message;
      }
    }

Whether `source` reads variable `name`: names it, other than where a
comprehension's variable of that name hides it.

    let readsVariable(source: String, name: String, env: CelEnv): Boolean {
      let parsed = do { new Parser(source, env.macros, builtinsOf(env)).parseAll() } catch (e) { return false; };
      mentions(parsed, name, null)
    }

    let mentions(e: CelExpr, name: String, bound: PlanScope?): Boolean {
      when (e) {
        is CelIdent -> firstPart(withoutDot(e.name)) == name && (startsWithText(e.name, ".") || localDepth(bound, name) < 0);
        is CelSelect -> mentions(e.operand, name, bound);
        is CelCall -> do {
          let target = e.target;
          (target != null && mentions(target, name, bound)) || mentionsAny(e.args, name, bound)
        }
        is CelListExpr -> mentionsAny(e.elements, name, bound);
        is CelMapExpr -> mentionsAny(e.keys, name, bound) || mentionsAny(e.values, name, bound);
        is CelStructExpr -> mentionsAny(e.values, name, bound);
        is CelComprehension -> do {
          let accu = new PlanScope(e.accuVar, bound);
          let first = new PlanScope(e.iterVar, accu);
          let iterVar2 = e.iterVar2;
          let loop = if (iterVar2 == null) { first } else { new PlanScope(iterVar2, first) };
          mentions(e.iterRange, name, bound) || mentions(e.accuInit, name, bound) || mentions(e.loopCondition, name, loop) ||
            mentions(e.loopStep, name, loop) || mentions(e.result, name, accu)
        }
        is CelBlock -> mentionsAny(e.slots, name, bound) || mentions(e.result, name, bound);
        else -> false;
      }
    }

    let mentionsAny(es: List<CelExpr>, name: String, bound: PlanScope?): Boolean {
      for (let e of es) {
        if (mentions(e, name, bound)) { return true; }
      }
      false
    }

## Field paths

A rule's `fieldPath`, a JSON path from its node through properties
(`.a`, `['a.b']`, with `\'` and the like in quotes) and map keys
(`.m.k`, `['k']`), normalized as Kubernetes writes paths: `a.b`,
`m[k]`. Null when it isn't one, or names no field of `s`.

    let normalizedFieldPath(path: String, start: SchemaNode): String? {
      if (path == "") { return null; }
      let tokens = pathTokens(path);
      let out = new StringBuilder();
      var s = start;
      var i = 0;
      while (i < tokens.length) {
        let t = tokens[i];
        var name = "";
        if (t == "[") {
          if (i + 2 >= tokens.length || tokens[i + 2] != "]") { return null; }
          let quoted = codePoints(tokens[i + 1]);
          if (quoted.length < 2 || quoted[0] != char'\'' || quoted[quoted.length - 1] != char'\'') { return null; }
          let unescaped = unescapeQuoted(fromCodePoints(quoted, 1, quoted.length - 1));
          if (unescaped == null) { return null; }
          name = unescaped;
          i += 3;
        } else if (t == ".") {
          if (i + 1 >= tokens.length) { return null; }
          name = tokens[i + 1];
          i += 2;
        } else {
          return null;
        }
        let properties = s.properties;
        let additional = s.additional;
        if (properties != null) {
          let p = propertyNamed(properties, name);
          if (p == null) { return null; }
          if (out.toString() != "") { out.append("."); }
          out.append(name);
          s = p.schema;
        } else if (additional != null) {
          out.append("[${name}]");
          s = additional;
        } else {
          return null;
        }
      }
      out.toString()
    }

`.`, `[`, and `]` alone, a quoted name (to an unescaped `'`), and the
text between.

    let pathTokens(path: String): List<String> {
      let c = codePoints(path);
      let out = new ListBuilder<String>();
      var i = 0;
      while (i < c.length) {
        let start = i;
        if (c[i] == char'\'') {
          i += 1;
          while (i < c.length && !(c[i] == char'\'' && c[i - 1] != char'\\')) { i += 1; }
          i = if (i < c.length) { i + 1 } else { c.length };
        } else if (c[i] == char'.' || c[i] == char'[' || c[i] == char']') {
          i += 1;
        } else {
          while (i < c.length && c[i] != char'.' && c[i] != char'[' && c[i] != char']') { i += 1; }
        }
        out.add(fromCodePoints(c, start, i));
      }
      out.toList()
    }

    let unescapeQuoted(text: String): String? {
      let c = codePoints(text);
      let out = new StringBuilder();
      var i = 0;
      while (i < c.length) {
        if (c[i] != char'\\' || i + 1 >= c.length) {
          out.appendCodePoint(c[i]) orelse panic();
          i += 1;
          continue;
        }
        let plain = when (c[i + 1]) {
          char'a' -> 7;
          char'b' -> 8;
          char'f' -> 12;
          char'n' -> 10;
          char'r' -> 13;
          char't' -> 9;
          char'v' -> 11;
          char'\'' -> char'\'';
          char'\\' -> char'\\';
          else -> return null;
        };
        out.appendCodePoint(plain) orelse panic();
        i += 2;
      }
      out.toString()
    }

## Validating

What validating gives: the violations, and what's left of the budget,
negative once it ran out or a call went past its limit.

    class RuleCheck(public violations: List<CelViolation>, public remaining: Int) {}

    class Walk(public perCallLimit: Int, public var remaining: Int) {
      public violations: ListBuilder<CelViolation> = new ListBuilder<CelViolation>();
    }

    let checkRules(tree: RuleNode?, data: JsonSyntaxTree, old: JsonSyntaxTree?, root: String, callLimit: Int, budget: Int): RuleCheck {
      let walk = new Walk(callLimit, budget);
      if (tree != null) { walkNode(tree, data, old, root, walk); }
      new RuleCheck(walk.violations.toList(), walk.remaining)
    }

A node's rules, then its items or values, then its properties, while
the budget lasts.

    let walkNode(n: RuleNode, data: JsonSyntaxTree, old: JsonSyntaxTree?, path: String, walk: Walk): Void {
      if (data is JsonNull || walk.remaining < 0) { return; }
      let oldData = if (old is JsonNull) { null } else { old };
      checkNode(n, data, oldData, path, walk);
      if (walk.remaining < 0) { return; }
      when (data) {
        is JsonArray -> do {
          let items = n.items;
          if (items == null) { return; }
          let olds = if (n.schema.listType == "map" && oldData is JsonArray) { (oldData as JsonArray orelse panic()).elements } else { [] };
          for (var i = 0; i < data.elements.length; i += 1) {
            let item = data.elements[i];
            walkNode(items, item, mapListMatch(n.schema.mapKeys, olds, item), "${path}[${i.toString()}]", walk);
            if (walk.remaining < 0) { return; }
          }
        }
        is JsonObject -> do {
          let oldObject = if (oldData is JsonObject) { oldData as JsonObject orelse panic() } else { null };
          let additional = n.additional;
          if (additional != null) {
            let keys = new ListBuilder<String>();
            for (let entry of data.properties.toList()) { keys.add(entry.key); }
            for (let k of keys.toList().sorted { (a: String, b: String): Int => compareStrings(a, b) }) {
              walkNode(additional, data.propertyValueOrNull(k) ?? new JsonNull(), oldObject?.propertyValueOrNull(k), keyPath(path, k), walk);
              if (walk.remaining < 0) { return; }
            }
          }
          for (let p of n.properties) {
            let v = data.propertyValueOrNull(p.name);
            if (v == null) { continue; }
            walkNode(p.node, v, oldObject?.propertyValueOrNull(p.name), childPath(path, p.name), walk);
            if (walk.remaining < 0) { return; }
          }
        }
        else -> do {}
      }
    }

    let childPath(path: String, name: String): String { if (path == "") { name } else { "${path}.${name}" } }

    let keyPath(path: String, key: String): String { "${path}[${key}]" }

In a list of type `map`, the first old item with `item`'s keys, all
scalars, or null.

    let mapListMatch(keys: List<String>, olds: List<JsonSyntaxTree>, item: JsonSyntaxTree): JsonSyntaxTree? {
      if (olds.isEmpty) { return null; }
      let key = mapListKey(keys, item);
      if (key == null) { return null; }
      for (let o of olds) {
        if (mapListKey(keys, o) == key) { return o; }
      }
      null
    }

    let mapListKey(keys: List<String>, item: JsonSyntaxTree): String? {
      if (!(item is JsonObject)) { return null; }
      let o = item as JsonObject orelse panic();
      let out = new StringBuilder();
      for (let k of keys) {
        let v = o.propertyValueOrNull(k);
        let part = when (v) {
          is JsonBoolean -> if (v.content) { "btrue" } else { "bfalse" };
          is JsonString -> "s${v.content}";
          is JsonNumeric -> do {
            let i = jsonInteger(v);
            if (i == null) { "f${(v.asFloat64() orelse NaN).toString()}" } else { "i${i.toString()}" }
          }
          else -> return null;
        };
        out.append("\u{0}");
        out.append(part);
      }
      out.toString()
    }

### A node's rules

As Kubernetes' `validateExpressions`: each rule's cost comes off the
budget before its result counts.

    let checkNode(n: RuleNode, data: JsonSyntaxTree, old: JsonSyntaxTree?, path: String, walk: Walk): Void {
      if (n.rules.isEmpty) { return; }
      let s = n.schema;
      let typeText = goQuote(s.type);
      if (walk.remaining <= 0) {
        walk.violations.add(invalid(path, typeText, "validation failed due to running out of cost budget, no further validation rules will be run"));
        walk.remaining = -1;
        return;
      }
      let self = do { schemaValue(data, s) } catch (e) { new CelError(e.message) };
      let oldSelf = if (old == null) { null } else { do { schemaValue(old, s) } catch (e) { new CelError(e.message) } };
      // As Kubernetes' activations: `oldSelf` only where a rule reads it.
      let vars = new MapBuilder<String, CelValue>();
      vars.set("self", self);
      if (n.readsOldSelf && oldSelf != null) { vars.set("oldSelf", oldSelf); }
      let plain = vars.toMap();
      let optional = if (n.readsOldSelf) {
        let withOptional = new MapBuilder<String, CelValue>();
        withOptional.set("self", self);
        withOptional.set("oldSelf", new CelOptional(oldSelf));
        withOptional.toMap()
      } else {
        plain
      };
      for (let c of n.rules) {
        let error = c.error;
        if (error != null) {
          walk.violations.add(invalid(path, typeText, "rule compile error: ${error}"));
          continue;
        }
        let program = c.program;
        if (program == null) { continue; }
        let r = c.rule;
        if (c.readsOldSelf && old == null && !r.optionalOldSelf) { continue; }
        let details = if (self is CelError) {
          new CelEvalDetails(null, new CelEvaluationError(self.message), 0)
        } else if (oldSelf is CelError && c.readsOldSelf) {
          new CelEvalDetails(null, new CelEvaluationError(oldSelf.message), 0)
        } else {
          program.evaluateDetails(if (r.optionalOldSelf) { optional } else { plain }, noImplementations, walk.perCallLimit)
        };
        let cost = details.actualCost ?? 0;
        if (cost > walk.remaining) {
          walk.violations.add(invalid(path, typeText, "validation failed due to running out of cost budget, no further validation rules will be run"));
          walk.remaining = -1;
          return;
        }
        walk.remaining -= cost;
        let failure = details.error;
        if (failure != null) {
          let m = failure.message;
          if (m == costExceeded.message) {
            walk.violations.add(invalid(path, typeText, "'operation cancelled: actual cost limit exceeded': no further validation rules will be run due to call cost exceeds limit for rule: ${ruleName(r)}"));
            walk.remaining = -1;
            return;
          }
          let detail = if (startsWithText(m, "found no matching overload")) {
            "'${m}': call arguments did not match a supported operator, function or macro signature for rule: ${ruleName(r)}"
          } else {
            "${m} evaluating rule: ${ruleName(r)}"
          };
          walk.violations.add(invalid(path, typeText, detail));
          continue;
        }
        if (isBool(details.value ?? celFalse, true)) { continue; }
        let at = if (c.fieldPath == "") { path } else { childPath(path, c.fieldPath) };
        var detail: String? = null;
        let message = c.message;
        if (message != null) {
          let m = message.evaluateDetails(plain, noImplementations, walk.perCallLimit);
          let mCost = m.actualCost ?? 0;
          if (mCost > walk.remaining) {
            walk.violations.add(invalid(at, typeText, "messageExpression evaluation failed due to running out of cost budget, no further validation rules will be run"));
            walk.remaining = -1;
            return;
          }
          if (m.error?.message == costExceeded.message) {
            walk.violations.add(invalid(at, typeText, "no further validation rules will be run due to call cost exceeds limit for messageExpression: ${goQuote(r.messageExpression)}"));
            walk.remaining = -1;
            return;
          }
          walk.remaining -= mCost;
          let v = m.value;
          if (v is CelString) {
            let text = trimSpace(v.value);
            if (text != "" && utf8Size(text) <= maxMessageBytes && !(text.indexOf("\n") is StringIndex)) { detail = text; }
          }
        }
        let shown = if (s.type == "object" || s.type == "array") { null } else { shownValue(data) };
        var why = if (trimSpace(r.message) == "") { "failed rule: ${trimSpace(r.rule)}" } else { trimSpace(r.message) };
        let custom = detail;
        if (custom != null) { why = custom; }
        walk.violations.add(when (r.reason) {
          "FieldValueForbidden" -> new CelViolation(r.reason, at, why, null);
          "FieldValueRequired" -> new CelViolation(r.reason, at, why, null);
          "FieldValueDuplicate" -> new CelViolation(r.reason, at, "", shown);
          else -> new CelViolation("FieldValueInvalid", at, why, shown);
        });
      }
    }

    let invalid(path: String, shown: String, detail: String): CelViolation {
      new CelViolation("FieldValueInvalid", path, detail, shown)
    }

Data as Kubernetes' errors show it: strings quoted as Go's `%q`
quotes them, numbers and booleans as they are.

    let shownValue(json: JsonSyntaxTree): String {
      when (json) {
        is JsonString -> goQuote(json.content);
        is JsonBoolean -> if (json.content) { "true" } else { "false" };
        is JsonNumeric -> do {
          let i = jsonInteger(json);
          if (i == null) { formatDouble(json.asFloat64() orelse NaN) } else { i.toString() }
        }
        else -> "null";
      }
    }

Go's `strconv.Quote`, as `%q` writes it here and in
[semver](ext-k8s-semver.temper.md)'s errors: `\"`, `\\`, and escapes
for control characters and Unicode's white space and format characters
past ASCII (those Go's `unicode.IsPrint` rejects that rules are likely
to meet).

    let goQuote(text: String): String {
      let out = new StringBuilder();
      out.append("\"");
      text.forEach { (c: Int): Void =>
        let common = commonEscape(c);
        if (common != null) {
          out.append(common);
        } else if (c == 7 || c == 8 || c == 11 || c == 12) {
          out.append(["\\a", "\\b", "", "", "\\v", "\\f"][c - 7]);
        } else if (c < 0x20 || c == 0x7F) {
          writeHex(c, out);
        } else if (c >= 0x80 && c <= 0xA0 || c == 0xAD || c == 0x1680 || c >= 0x2000 && c <= 0x200F || c >= 0x2028 && c <= 0x202F ||
            c >= 0x205F && c <= 0x2064 || c == 0x3000 || c == 0xFEFF) {
          out.append("\\u");
          for (let unit of [4096, 256, 16, 1]) { out.append(hexDigits[(c / unit) % 16]); }
        } else {
          out.appendCodePoint(c) orelse panic();
        }
      };
      out.append("\"");
      out.toString()
    }

## Tests

Schemas and data are JSON with `'` for `"`, as in
[schemas](k8s-schemas.temper.md#tests); `celJson` writes CEL source
there, so its quotes, either kind, come back as `"`.

    let celJson(source: String): String {
      let out = new StringBuilder();
      out.append("'");
      source.forEach { (c: Int): Void =>
        if (c == char'\'' || c == char'"') {
          out.append("\\'");
        } else if (c == char'\\') {
          out.append("\\\\");
        } else {
          out.appendCodePoint(c) orelse panic();
        }
      };
      out.append("'");
      out.toString()
    }

    let ruleJson(source: String, more: String = ""): String { "{'rule': ${celJson(source)}${more}}" }

    let objectWithRules(properties: String, rules: List<String>): String {
      "{'type': 'object', 'properties': {${properties}}, 'x-kubernetes-validations': [${rules.join(", ", fn (r: String): String { r })}]}"
    }

    let rulesOf(schemaText: String): RuleNode? {
      ruleNode(readSchema(jsonOf(schemaText), "", false) orelse panic(), "Object")
    }

What validating `data` (and `old`) against `schemaText` gives, from a
root named `root`, as Kubernetes' tests have it, with a call limit and
a budget.

    let validated(schemaText: String, data: String, old: String? = null, callLimit: Int = perCallLimit, budget: Int = runtimeCostBudget): RuleCheck {
      checkRules(rulesOf(schemaText), jsonOf(data), if (old == null) { null } else { jsonOf(old) }, "root", callLimit, budget)
    }

    let violationTexts(check: RuleCheck): String {
      check.violations.join(" | ", fn (v: CelViolation): String { v.toString() })
    }

Whether each of `wanted` is in one of the violations, every
violation has one, and all are `FieldValueInvalid`, as most of
Kubernetes' tests check; what doesn't, or empty.

    let matching(check: RuleCheck, wanted: List<String>): String {
      let problems = new ListBuilder<String>();
      let used = new ListBuilder<Boolean>();
      for (let w of wanted) { used.add(false); }
      for (let v of check.violations) {
        let text = v.toString();
        if (v.type != "FieldValueInvalid") { problems.add("not invalid: ${text}"); }
        var found = false;
        for (var i = 0; i < wanted.length; i += 1) {
          if (!found && !used[i] && text.indexOf(wanted[i]) is StringIndex) {
            used.set(i, true);
            found = true;
          }
        }
        if (!found) { problems.add("unexpected: ${text}"); }
      }
      for (var i = 0; i < wanted.length; i += 1) {
        if (!used[i]) { problems.add("missing: ${wanted[i]}"); }
      }
      problems.join("\n", fn (p: String): String { p })
    }

The README's example, as it's written there.

    test("readme validate example") {
      let rule = "{\"rule\": \"self.replicas <= 10\", \"message\": \"at most 10\"}";
      let crd = CelSchema.fromJson(parseJson(
        "{\"type\": \"object\", \"properties\": {\"replicas\": {\"type\": \"integer\"}}, \"x-kubernetes-validations\": [${rule}]}"
      ) orelse panic()) orelse panic();
      let violations = crd.validate(parseJson("{\"replicas\": 11}") orelse panic());
      assert(violations.length == 1);
      assert(violations[0].toString() == "<nil>: Invalid value: at most 10") { violations[0].toString() }
      assert(crd.validate(parseJson("{\"replicas\": 10}") orelse panic()).isEmpty);
    }

### Kubernetes' cases

From `TestMessageExpression`: a rule `false` on `{str: 'a string'}`,
with a message expression and maybe a message, gives one violation
with the expected text, leaving the expected budget.

    let messageCase(message: String, expression: String, budget: Int, callLimit: Int = perCallLimit): String {
      let more = if (message == "") { "" } else { ", 'message': '${message}'" };
      let rule = ruleJson("false", "${more}, 'messageExpression': ${celJson(expression)}");
      let check = validated(objectWithRules("'str': {'type': 'string'}", [rule]), "{'str': 'a string'}", null, callLimit, budget);
      "${violationTexts(check)} | ${check.remaining.toString()}"
    }

    test("kubernetes message expressions") {
      let all = runtimeCostBudget.toString();
      let fallback = "message not messageExpression";
      assert(messageCase("", "'static string'", 300) == "root: Invalid value: static string | 300");
      assert(messageCase("invisible", "'this is messageExpression'", runtimeCostBudget) == "root: Invalid value: this is messageExpression | ${all}");
      assert(messageCase("", "true", runtimeCostBudget) == "root: Invalid value: failed rule: false | ${all}");
      let three = "'string 1' + 'string 2' + 'string 3'";
      assert(messageCase("", three, 1) == "root: Invalid value: \"object\": messageExpression evaluation failed due to running out of cost budget, no further validation rules will be run | -1");
      assert(messageCase("", "'str1 ' + self.str", 50) == "root: Invalid value: str1 a string | 46");
      let outOfBounds = "'str1 ' + ['a', 'b', 'c', 'd'][4]";
      assert(messageCase(fallback, outOfBounds, 50) == "root: Invalid value: ${fallback} | 48");
      assert(messageCase("", outOfBounds, 50) == "root: Invalid value: failed rule: false | 48");
      assert(messageCase("", three, runtimeCostBudget, 1) == "root: Invalid value: \"object\": no further validation rules will be run due to call cost exceeds limit for messageExpression: \"\\\"string 1\\\" + \\\"string 2\\\" + \\\"string 3\\\"\" | -1");
      assert(messageCase(fallback, "'str with \\na newline'", runtimeCostBudget) == "root: Invalid value: ${fallback} | ${all}");
      let long = new StringBuilder();
      for (var i = 0; i < 5121; i += 1) { long.append("a"); }
      assert(messageCase(fallback, "'${long.toString()}'", runtimeCostBudget) == "root: Invalid value: ${fallback} | ${all}");
      assert(messageCase(fallback, "string('')", runtimeCostBudget) == "root: Invalid value: ${fallback} | ${all}");
      assert(messageCase(fallback, "string('     ')", runtimeCostBudget) == "root: Invalid value: ${fallback} | ${all}");
    }

From `TestReasonAndFldPath`: a rule's `reason` and `fieldPath`.

    let typesAndFields(check: RuleCheck): String {
      check.violations.join(", ", fn (v: CelViolation): String { "${v.type} ${v.field}" })
    }

    test("kubernetes reasons and field paths") {
      let inner(more: String): String {
        let f = objectWithRules("'m': {'type': 'integer'}", [ruleJson("self.m == 2", more)]);
        objectWithRules("'f': ${f}", [ruleJson("1 == 1")])
      }
      let data = "{'f': {'m': 1}}";
      assert(typesAndFields(validated(inner(", 'reason': 'FieldValueForbidden'"), data)) == "FieldValueForbidden root.f");
      assert(typesAndFields(validated(inner(""), data)) == "FieldValueInvalid root.f");
      assert(typesAndFields(validated(inner(", 'reason': 'FieldValueForbidden', 'fieldPath': '.m'"), data)) == "FieldValueForbidden root.f.m");
      let three = objectWithRules("'field1': {'type': 'string'}, 'field2': {'type': 'string'}, 'field3': {'type': 'string'}", [
        ruleJson("self.field2 != 'value2'", ", 'reason': 'FieldValueDuplicate', 'fieldPath': '.field2'"),
        ruleJson("self.field3 != 'value3'", ", 'reason': 'FieldValueRequired', 'fieldPath': '.field3'"),
        ruleJson("self.field1 != 'value1'", ", 'reason': 'FieldValueForbidden', 'fieldPath': '.field1'"),
      ]);
      let check = validated(three, "{'field1': 'value1', 'field2': 'value2', 'field3': 'value3'}");
      assert(typesAndFields(check) == "FieldValueDuplicate root.field2, FieldValueRequired root.field3, FieldValueForbidden root.field1");
      assert(violationTexts(check) ==
        "root.field2: Duplicate value | root.field3: Required value: failed rule: self.field3 != \"value3\" | root.field1: Forbidden: failed rule: self.field1 != \"value1\"");
    }

From `TestCELValidationLimit`: no budget, and no per-call limit.

    test("kubernetes validation limits") {
      let schema = objectWithRules("'val1': {'type': 'integer'}", [ruleJson("self.val1 > 0")]);
      let data = "{'val1': 9223372036854775807}";
      assert(violationTexts(validated(schema, data, null, perCallLimit, 0)) ==
        "root: Invalid value: \"object\": validation failed due to running out of cost budget, no further validation rules will be run");
      let capped = validated(schema, data, null, 0);
      assert(violationTexts(capped) ==
        "root: Invalid value: \"object\": 'operation cancelled: actual cost limit exceeded': no further validation rules will be run due to call cost exceeds limit for rule: self.val1 > 0");
      assert(capped.remaining == -1);
      assert(validated(schema, data).violations.isEmpty);
    }

From `TestValidationExpressions`: transition rules, which don't run
(and cost nothing) without old data, and costs as Kubernetes counts
them, with constants built as the rule compiles.

    test("kubernetes transition rules and costs") {
      let v = objectWithRules("'v': {'type': 'string'}", [ruleJson("oldSelf.v != self.v"), ruleJson("oldSelf.v == 'old' && self.v == 'new'")]);
      assert(validated(v, "{'v': 'new'}", "{'v': 'old'}").violations.isEmpty);
      assert(violationTexts(validated(v, "{'v': 'new'}", "{'v': 'new'}")) ==
        "root: Invalid value: failed rule: oldSelf.v != self.v | root: Invalid value: failed rule: oldSelf.v == \"old\" && self.v == \"new\"");
      let skipped = [
        ["{'type': 'string', 'x-kubernetes-validations': [${ruleJson("oldSelf == self")}]}", "'exists'"],
        ["{'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-validations': [${ruleJson("oldSelf == self")}]}", "[]"],
        [objectWithRules("'f': {'type': 'string'}", [ruleJson("oldSelf.f == self.f")]), "{'f': 'exists'}"],
      ];
      for (let c of skipped) {
        let check = validated(c[0], c[1]);
        assert(check.violations.isEmpty && check.remaining == runtimeCostBudget);
        assert(validated(c[0], c[1], "null").remaining == runtimeCostBudget);
      }
      let authorizer = validated(objectWithRules("", [ruleJson("authorizer.path('/healthz').check('get').allowed()")]), "[]", "[]");
      assert(matching(authorizer, ["undeclared reference to 'authorizer'"]) == "");
      let vals = "'val1': {'type': 'string'}, 'val2': {'type': 'string'}";
      let data = "{'val1': '20', 'val2': '200M'}";
      let cost(rule: String): Int { runtimeCostBudget - validated(objectWithRules(vals, [ruleJson(rule)]), data).remaining }
      assert(cost("[1,2,3,4].isSorted()") == 4);
      assert(cost("url('https:://kubernetes.io/').getHostname() != 'test'") == 4);
      assert(cost("size('abc 123 def 123'.split(' ')) > 0") == 5);
      assert(cost("size(['aa', 'bb', 'cc', 'd', 'e', 'f', 'g', 'h', 'i', 'j'].join(' ')) > 0") == 7);
    }

From `TestOptionalOldSelf`: rules with `optionalOldSelf` run without
old data too, with `oldSelf` an optional.

    test("kubernetes optional oldSelf") {
      let optional(rule: String): String { ruleJson(rule, ", 'optionalOldSelf': true") }
      let foo(rule: String): String { objectWithRules("'foo': {'type': 'string'}", [optional(rule)]) }
      let failed = ["failed rule"];
      assert(matching(validated(foo("self.foo == 'not bar' || !oldSelf.hasValue()"), "{'foo': 'bar'}"), []) == "");
      assert(matching(validated(foo("self.foo == 'valid' || !oldSelf.hasValue()"), "{'foo': 'invalid'}", "{'foo': 'bar'}"), failed) == "");
      let again = "self.foo == 'valid' || (oldSelf.hasValue() && oldSelf.value().foo != 'valid')";
      assert(matching(validated(foo(again), "{'foo': 'invalid again'}", "{'foo': 'invalid'}"), []) == "");
      assert(matching(validated(foo("self.foo == 'valid' || oldSelf.foo.orValue('') != 'valid'"), "{'foo': 'invalid again'}", "{'foo': 'invalid'}"), []) == "");
      assert(matching(validated(foo(again), "{'foo': 'invalid'}", "{'foo': 'valid'}"), failed) == "");
      let minimum = "{'type': 'integer', 'x-kubernetes-validations': [${optional("self >= 10 || (oldSelf.hasValue() && oldSelf.value() <= self)")}]}";
      assert(matching(validated(minimum, "10"), []) == "");
      assert(matching(validated(minimum, "9"), failed) == "");
      assert(matching(validated(minimum, "10", "5"), []) == "");
      assert(matching(validated(minimum, "9", "5"), []) == "");
      assert(matching(validated(minimum, "5", "5"), []) == "");
      assert(matching(validated(minimum, "4", "5"), failed) == "");
      assert(violationTexts(validated(minimum, "4", "5")) ==
        "root: Invalid value: 4: failed rule: self >= 10 || (oldSelf.hasValue() && oldSelf.value() <= self)");
    }

From `TestValidationExpressionsAtSchemaLevels`: rules on items, map
values, and properties with escaped and unescapable names, under
parents with rules and without. (Its `allOf` cases wait for `allOf`.)

    test("kubernetes rules at schema levels") {
      let mismatch = ["found no matching overload for '_==_' applied to '(int, string)'"];
      let badInt = "{'type': 'integer', 'x-kubernetes-validations': [${ruleJson("self == 'abc'")}]}";
      let wrap(properties: String, parentRule: Boolean): String {
        if (parentRule) { objectWithRules(properties, [ruleJson("1 == 1")]) } else { "{'type': 'object', 'properties': {${properties}}}" }
      }
      for (let parentRule of [false, true]) {
        assert(matching(validated(wrap("'f': {'type': 'array', 'items': ${badInt}}", parentRule), "{'f': [1]}"), mismatch) == "");
        assert(matching(validated(wrap("'f': {'type': 'object', 'additionalProperties': ${badInt}}", parentRule), "{'f': {'k': 1}}"), mismatch) == "");
        for (let name of ["f", "f/2", "a@b"]) {
          let f = objectWithRules("'m': {'type': 'integer'}", [ruleJson("self.m == 'abc'")]);
          assert(matching(validated(wrap("'${name}': ${f}", parentRule), "{'${name}': {'m': 1}}"), mismatch) == "");
        }
      }
      for (let name of ["f/2", "a@b"]) {
        let f = objectWithRules("'m': {'type': 'integer'}", [ruleJson("self.m == 2")]);
        let check = validated(wrap("'${name}': ${f}", false), "{'${name}': {'m': 1}}");
        assert(matching(check, ["Invalid value: failed rule: self.m == 2"]) == "");
        assert(check.violations[0].field == "root.${name}");
      }
      let selector(rule: String): String {
        let e = "{'type': 'object', 'properties': {'key': {'type': 'string'}, 'operator': {'type': 'string'}, 'values': {'type': 'array', 'items': {'type': 'string'}}}}";
        objectWithRules("'matchExpressions': {'type': 'array', 'items': ${e}}", [ruleJson(rule)])
      }
      let expressions(key: String, operator: String, values: String): String {
        "{'matchExpressions': [{'key': '${key}', 'operator': '${operator}', 'values': ${values}}]}"
      }
      let failed = ["failed rule"];
      assert(matching(validated(selector("self.matchExpressions.all(rule, (rule.operator != 'In' && rule.operator != 'NotIn') || ((has(rule.values) && size(rule.values) > 0)))"), expressions("tier", "In", "[]")), failed) == "");
      assert(matching(validated(selector("self.matchExpressions.all(rule, (rule.operator != 'Exists' && rule.operator != 'DoesNotExist') || ((!has(rule.values) || size(rule.values) == 0)))"), expressions("tier", "Exists", "['somevalue']")), failed) == "");
      assert(matching(validated(selector("self.matchExpressions.all(rule, rule.operator == 'In' || rule.operator == 'NotIn' || rule.operator == 'DoesNotExist')"), expressions("tier", "badop", "[]")), failed) == "");
      assert(matching(validated(selector("self.matchExpressions.all(rule, size(rule.key) <= 63 && rule.key.matches('^(([A-Za-z0-9][-A-Za-z0-9_.]*)?[A-Za-z0-9])?$'))"), expressions("badkey!", "Exists", "[]")), failed) == "");
    }

From `TestValidateFieldPath`: field paths, normalized, or null where
they name no field.

    test("kubernetes field paths") {
      let schema = readSchema(parseJson("{\"type\": \"object\", \"properties\": {\"foo\": {\"type\": \"object\", \"additionalProperties\": {\"type\": \"object\", \"properties\": {\"subAdd\": {\"type\": \"number\"}}}}, \"white space\": {\"type\": \"number\"}, \"'foo'bar\": {\"type\": \"number\"}, \"a\": {\"type\": \"object\", \"properties\": {\"foo's\": {\"type\": \"string\"}, \"test\\u0007\": {\"type\": \"string\"}, \"bbb\": {\"type\": \"object\", \"additionalProperties\": {\"type\": \"string\"}}, \"bbb.c\": {\"type\": \"object\", \"properties\": {\"a-b\": {\"type\": \"string\"}}}}}, \"list\": {\"type\": \"array\", \"items\": {\"type\": \"object\", \"properties\": {\"a\": {\"type\": \"string\"}}}}}}") orelse panic(), "", false) orelse panic();
      let path(p: String): String { normalizedFieldPath(p, schema) ?? "null" }
      assert(path(".a") == "a");
      assert(path("['\\'foo\\'bar']") == "'foo'bar");
      assert(path(".\\'foo\\'bar") == "null");
      assert(path(". a") == "null");
      assert(path(".white space") == "white space");
      assert(path("['white space']") == "white space");
      assert(path(".a.bb[b") == "null");
      assert(path(".a['bbb.c']") == "a.bbb.c");
      assert(path(".a['bbb.c'") == "null");
      assert(path(".") == "null");
      assert(path(".foo.subAdd") == "foo[subAdd]");
      assert(path(".foo['subAdd']") == "foo[subAdd]");
      assert(path(".a.foo's") == "a.foo's");
      assert(path(".a['foo\\'s']") == "a.foo's");
      assert(path(".a['test\\a']") == "a.test\u{7}");
      assert(path(".a.foo") == "null");
      assert(path(".a.bbb[0]") == "null");
      assert(path(".a.bbb.34") == "a.bbb[34]");
      assert(path(".a.bbb['34']") == "a.bbb[34]");
      assert(path(".list") == "list");
      assert(path(".list[0]") == "null");
      assert(path(".list. a") == "null");
    }

### Celvet's own

Through `CelSchema`: from the root, with no name; map lists match
old items by key; data that doesn't fit fails its rules; `null`
isn't checked.

    test("validating through a schema") {
      let ports = objectWithRules("'name': {'type': 'string'}, 'port': {'type': 'integer'}", [ruleJson("self.port >= oldSelf.port", ", 'message': 'ports only grow'")]);
      let schema = schemaOf(objectWithRules(
        "'replicas': {'type': 'integer', 'x-kubernetes-validations': [${ruleJson("self >= 0", ", 'message': ' must not be negative '")}]}, 'ports': {'type': 'array', 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['name'], 'items': ${ports}}, 'labels': {'type': 'object', 'additionalProperties': {'type': 'string', 'x-kubernetes-validations': [${ruleJson("self != ''")}]}}, 'note': {'type': 'string', 'nullable': true, 'x-kubernetes-validations': [${ruleJson("self.size() > 2")}]}",
        [ruleJson("!has(self.replicas) || self.replicas <= 10", ", 'message': 'at most 10 replicas'")],
      ));
      let texts(data: String, old: String?): String {
        schema.validate(jsonOf(data), if (old == null) { null } else { jsonOf(old) }).join(" | ", fn (v: CelViolation): String { v.toString() })
      }
      assert(texts("{'replicas': 3}", null) == "");
      assert(texts("{'replicas': 11}", null) == "<nil>: Invalid value: at most 10 replicas");
      assert(texts("{'replicas': -1}", null) == "replicas: Invalid value: -1: must not be negative");
      let two = "{'ports': [{'name': 'a', 'port': 80}, {'name': 'b', 'port': 90}]}";
      assert(texts(two, null) == "");
      assert(texts(two, "{'ports': [{'name': 'b', 'port': 91}, {'name': 'c', 'port': 1}]}") == "ports[1]: Invalid value: ports only grow");
      assert(texts("{'labels': {'z': '', 'a': ''}}", null) == "labels[a]: Invalid value: \"\": failed rule: self != \"\" | labels[z]: Invalid value: \"\": failed rule: self != \"\"");
      assert(texts("{'note': null}", null) == "");
      assert(texts("{'note': 'a\\tb'}", null) == "");
      assert(texts("{'note': '\\t'}", null) == "note: Invalid value: \"\\t\": failed rule: self.size() > 2");
      assert(texts("{'replicas': 'three'}", null) == "<nil>: Invalid value: \"object\": invalid data, expected int, got string evaluating rule: at most 10 replicas | replicas: Invalid value: \"integer\": invalid data, expected int, got string evaluating rule: must not be negative");
    }

A rule that reads `oldSelf` only through a comprehension's own
variable of that name isn't a transition rule; Go's quoting; and
data as errors show it.

    test("transition rules and quoting") {
      let env = nodeEnv(CelTypeSpec.intType, false);
      assert(readsVariable("oldSelf > 1", "oldSelf", env));
      assert(readsVariable("[1].all(x, x < oldSelf)", "oldSelf", env));
      assert(!readsVariable("[1].all(oldSelf, oldSelf > 0)", "oldSelf", env));
      assert(readsVariable("[1].all(oldSelf, .oldSelf > 0)", "oldSelf", env));
      assert(!readsVariable("self > 1", "oldSelf", env));
      assert(goQuote("a\"b\\c\n\u{7}\u{1}\u{A0}'é") == "\"a\\\"b\\\\c\\n\\a\\x01\\u00a0'é\"");
      assert(shownValue(jsonOf("1.5")) == "1.5");
      assert(shownValue(jsonOf("1e6")) == "1e+06");
      assert(shownValue(jsonOf("true")) == "true");
    }

### gateway-api's cases

From gateway-api v1.7.1's CEL tests (`pkg/test/cel`), which create
objects in a test cluster: its Gateway's `listeners` from
`TestValidateGateway`, and its GatewayClass's immutable
`controllerName` from `TestValidateGatewayClassUpdate`, with the
schemas of its experimental CRDs (but for descriptions), all as plain
JSON. The data has the schemas' defaults, as Kubernetes sets them
before validating. Each wanted message must be in a violation, and
there must be none when none is wanted.

    let gatewayCase(schemaText: String, data: String, old: String?, wanted: List<String>): String {
      let schema = CelSchema.fromJson(parseJson(schemaText) orelse panic()) orelse panic();
      let found = schema.validate(parseJson(data) orelse panic(), if (old == null) { null } else { parseJson(old) orelse panic() });
      let texts = found.map { (v: CelViolation): String => v.toString() };
      let all = texts.join(" | ", fn (t: String): String { t });
      if (wanted.isEmpty && !found.isEmpty) { return "${data}: ${all}"; }
      for (let w of wanted) {
        if (texts.filter { (t: String): Boolean => t.indexOf(w) is StringIndex }.isEmpty) { return "${data}: no '${w}' in ${all}"; }
      }
      ""
    }

    let gatewayListeners = "{\"items\":{\"properties\":{\"allowedRoutes\":{\"default\":{\"namespaces\":{\"from\":\"Same\"}},\"properties\":{\"kinds\":{\"items\":{\"properties\":{\"group\":{\"default\":\"gateway.networking.k8s.io\",\"maxLength\":253,\"pattern\":\"^\$|^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"kind\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-zA-Z]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$\",\"type\":\"string\"}},\"required\":[\"kind\"],\"type\":\"object\"},\"maxItems\":8,\"type\":\"array\",\"x-kubernetes-list-type\":\"atomic\"},\"namespaces\":{\"default\":{\"from\":\"Same\"},\"properties\":{\"from\":{\"default\":\"Same\",\"enum\":[\"All\",\"Selector\",\"Same\"],\"type\":\"string\"},\"selector\":{\"properties\":{\"matchExpressions\":{\"items\":{\"properties\":{\"key\":{\"type\":\"string\"},\"operator\":{\"type\":\"string\"},\"values\":{\"items\":{\"type\":\"string\"},\"type\":\"array\",\"x-kubernetes-list-type\":\"atomic\"}},\"required\":[\"key\",\"operator\"],\"type\":\"object\"},\"type\":\"array\",\"x-kubernetes-list-type\":\"atomic\"},\"matchLabels\":{\"additionalProperties\":{\"type\":\"string\"},\"type\":\"object\"}},\"type\":\"object\",\"x-kubernetes-map-type\":\"atomic\"}},\"type\":\"object\"}},\"type\":\"object\"},\"filters\":{\"properties\":{\"requests\":{\"items\":{\"properties\":{\"extensionRef\":{\"properties\":{\"group\":{\"maxLength\":253,\"pattern\":\"^\$|^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"kind\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-zA-Z]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$\",\"type\":\"string\"},\"name\":{\"maxLength\":253,\"minLength\":1,\"type\":\"string\"}},\"required\":[\"group\",\"kind\",\"name\"],\"type\":\"object\"},\"externalAuth\":{\"properties\":{\"backendRef\":{\"properties\":{\"group\":{\"default\":\"\",\"maxLength\":253,\"pattern\":\"^\$|^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"kind\":{\"default\":\"Service\",\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-zA-Z]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$\",\"type\":\"string\"},\"name\":{\"maxLength\":253,\"minLength\":1,\"type\":\"string\"},\"namespace\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-z0-9]([-a-z0-9]*[a-z0-9])?\$\",\"type\":\"string\"},\"port\":{\"format\":\"int32\",\"maximum\":65535,\"minimum\":1,\"type\":\"integer\"}},\"required\":[\"name\"],\"type\":\"object\",\"x-kubernetes-validations\":[{\"message\":\"Must have port for Service reference\",\"rule\":\"(size(self.group) == 0 && self.kind == 'Service') ? has(self.port) : true\"},{\"message\":\"Must not have port for Backend reference\",\"rule\":\"(self.group == 'gateway.networking.x-k8s.io' && self.kind == 'XBackend') ? !has(self.port) : true\"}]},\"forwardBody\":{\"properties\":{\"maxSize\":{\"format\":\"int32\",\"minimum\":0,\"type\":\"integer\"}},\"type\":\"object\"},\"grpc\":{\"properties\":{\"allowedHeaders\":{\"items\":{\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\",\"x-kubernetes-list-type\":\"set\"}},\"type\":\"object\"},\"http\":{\"properties\":{\"allowedHeaders\":{\"items\":{\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\",\"x-kubernetes-list-type\":\"set\"},\"allowedResponseHeaders\":{\"items\":{\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\",\"x-kubernetes-list-type\":\"set\"},\"path\":{\"maxLength\":1024,\"pattern\":\"^(?:[-A-Za-z0-9/._~!\$&'()*+,;=:@]|[%][0-9a-fA-F]{2})+\$\",\"type\":\"string\"}},\"type\":\"object\"},\"protocol\":{\"enum\":[\"HTTP\",\"GRPC\"],\"type\":\"string\"}},\"required\":[\"backendRef\",\"protocol\"],\"type\":\"object\",\"x-kubernetes-validations\":[{\"message\":\"grpc must be specified when protocol is set to 'GRPC'\",\"rule\":\"self.protocol == 'GRPC' ? has(self.grpc) : true\"},{\"message\":\"protocol must be 'GRPC' when grpc is set\",\"rule\":\"has(self.grpc) ? self.protocol == 'GRPC' : true\"},{\"message\":\"http must be specified when protocol is set to 'HTTP'\",\"rule\":\"self.protocol == 'HTTP' ? has(self.http) : true\"},{\"message\":\"protocol must be 'HTTP' when http is set\",\"rule\":\"has(self.http) ? self.protocol == 'HTTP' : true\"}]},\"type\":{\"enum\":[\"ExternalAuth\",\"ExtensionRef\"],\"type\":\"string\"}},\"required\":[\"type\"],\"type\":\"object\",\"x-kubernetes-validations\":[{\"message\":\"filter.externalAuth must be nil if the filter.type is not ExternalAuth\",\"rule\":\"!(has(self.externalAuth) && self.type != 'ExternalAuth')\"},{\"message\":\"filter.externalAuth must be specified for ExternalAuth filter.type\",\"rule\":\"!(!has(self.externalAuth) && self.type == 'ExternalAuth')\"},{\"message\":\"filter.extensionRef must be nil if the filter.type is not ExtensionRef\",\"rule\":\"!(has(self.extensionRef) && self.type != 'ExtensionRef')\"},{\"message\":\"filter.extensionRef must be specified for ExtensionRef filter.type\",\"rule\":\"!(!has(self.extensionRef) && self.type == 'ExtensionRef')\"}]},\"maxItems\":16,\"type\":\"array\",\"x-kubernetes-list-type\":\"atomic\"}},\"type\":\"object\"},\"hostname\":{\"maxLength\":253,\"minLength\":1,\"pattern\":\"^(\\\\*\\\\.)?[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"name\":{\"maxLength\":253,\"minLength\":1,\"pattern\":\"^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"port\":{\"format\":\"int32\",\"maximum\":65535,\"minimum\":1,\"type\":\"integer\"},\"protocol\":{\"maxLength\":255,\"minLength\":1,\"pattern\":\"^[a-zA-Z0-9]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$|[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\\\\/[A-Za-z0-9]+\$\",\"type\":\"string\"},\"tls\":{\"properties\":{\"certificateRefs\":{\"items\":{\"properties\":{\"group\":{\"default\":\"\",\"maxLength\":253,\"pattern\":\"^\$|^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"kind\":{\"default\":\"Secret\",\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-zA-Z]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$\",\"type\":\"string\"},\"name\":{\"maxLength\":253,\"minLength\":1,\"type\":\"string\"},\"namespace\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-z0-9]([-a-z0-9]*[a-z0-9])?\$\",\"type\":\"string\"}},\"required\":[\"name\"],\"type\":\"object\"},\"maxItems\":64,\"type\":\"array\",\"x-kubernetes-list-type\":\"atomic\"},\"mode\":{\"default\":\"Terminate\",\"enum\":[\"Terminate\",\"Passthrough\"],\"type\":\"string\"},\"options\":{\"additionalProperties\":{\"maxLength\":4096,\"minLength\":0,\"type\":\"string\"},\"maxProperties\":16,\"type\":\"object\"}},\"type\":\"object\",\"x-kubernetes-validations\":[{\"message\":\"certificateRefs or options must be specified when mode is Terminate\",\"rule\":\"self.mode == 'Terminate' ? size(self.certificateRefs) > 0 || size(self.options) > 0 : true\"}]}},\"required\":[\"name\",\"port\",\"protocol\"],\"type\":\"object\",\"x-kubernetes-validations\":[{\"message\":\"filters may only be set when protocol is HTTP or HTTPS\",\"rule\":\"!has(self.filters) || self.protocol in ['HTTP', 'HTTPS']\"}]},\"maxItems\":64,\"minItems\":1,\"type\":\"array\",\"x-kubernetes-list-map-keys\":[\"name\"],\"x-kubernetes-list-type\":\"map\",\"x-kubernetes-validations\":[{\"message\":\"tls must not be specified for protocols ['HTTP', 'TCP', 'UDP']\",\"rule\":\"self.all(l, l.protocol in ['HTTP', 'TCP', 'UDP'] ? !has(l.tls) : true)\"},{\"message\":\"tls mode must be Terminate for protocol HTTPS\",\"rule\":\"self.all(l, (l.protocol == 'HTTPS' && has(l.tls)) ? (l.tls.mode == '' || l.tls.mode == 'Terminate') : true)\"},{\"message\":\"tls mode must be set for protocol TLS\",\"rule\":\"self.all(l, (l.protocol == 'TLS' ? has(l.tls) && has(l.tls.mode) && l.tls.mode != '' : true))\"},{\"message\":\"hostname must not be specified for protocols ['TCP', 'UDP']\",\"rule\":\"self.all(l, l.protocol in ['TCP', 'UDP']  ? (!has(l.hostname) || l.hostname == '') : true)\"},{\"message\":\"Listener name must be unique within the Gateway\",\"rule\":\"self.all(l1, self.exists_one(l2, l1.name == l2.name))\"},{\"message\":\"Combination of port, protocol and hostname must be unique for each listener\",\"rule\":\"self.all(l1, self.exists_one(l2, l1.port == l2.port && l1.protocol == l2.protocol && (has(l1.hostname) && has(l2.hostname) ? l1.hostname == l2.hostname : !has(l1.hostname) && !has(l2.hostname))))\"}]}";

    let gatewayClassSpec = "{\"properties\":{\"controllerName\":{\"maxLength\":253,\"minLength\":1,\"pattern\":\"^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\\\\/[A-Za-z0-9\\\\/\\\\-._~%!\$&'()*+,;=:]+\$\",\"type\":\"string\",\"x-kubernetes-validations\":[{\"message\":\"field is immutable\",\"rule\":\"self == oldSelf\"}]},\"parametersRef\":{\"properties\":{\"group\":{\"maxLength\":253,\"pattern\":\"^\$|^[a-z0-9]([-a-z0-9]*[a-z0-9])?(\\\\.[a-z0-9]([-a-z0-9]*[a-z0-9])?)*\$\",\"type\":\"string\"},\"kind\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-zA-Z]([-a-zA-Z0-9]*[a-zA-Z0-9])?\$\",\"type\":\"string\"},\"name\":{\"maxLength\":253,\"minLength\":1,\"type\":\"string\"},\"namespace\":{\"maxLength\":63,\"minLength\":1,\"pattern\":\"^[a-z0-9]([-a-z0-9]*[a-z0-9])?\$\",\"type\":\"string\"}},\"required\":[\"group\",\"kind\",\"name\"],\"type\":\"object\"}},\"required\":[\"controllerName\"],\"type\":\"object\"}";

    test("gateway-api listeners") {
      let failures = new ListBuilder<String>();
      // tls config present with http protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"http\",\"protocol\":\"HTTP\",\"port\":8080,\"tls\":{\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["tls must not be specified for protocols ['HTTP', 'TCP', 'UDP']"]));
      // https protocol with Passthrough tls mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8080,\"tls\":{\"mode\":\"Passthrough\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["tls mode must be Terminate for protocol HTTPS"]));
      // tls mode not set with https protocol and tls config present
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8080,\"tls\":{\"certificateRefs\":[{\"name\":\"foo\",\"group\":\"\",\"kind\":\"Secret\"}],\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // tls config present with tcp protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tcp\",\"protocol\":\"TCP\",\"port\":8080,\"tls\":{\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["tls must not be specified for protocols ['HTTP', 'TCP', 'UDP']"]));
      // tls config not set with https protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8443,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // tls config not set with tls protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tls\",\"protocol\":\"TLS\",\"port\":8443,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["tls mode must be set for protocol TLS"]));
      // tls config not set with http protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"http\",\"protocol\":\"HTTP\",\"port\":8080,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // tls config not set with tcp protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tcp\",\"protocol\":\"TCP\",\"port\":8080,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // tls config not set with udp protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"udp\",\"protocol\":\"UDP\",\"port\":8080,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // hostname present with tcp protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tcp\",\"protocol\":\"TCP\",\"port\":8080,\"hostname\":\"foo\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["hostname must not be specified for protocols ['TCP', 'UDP']"]));
      // hostname present with udp protocol
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"udp\",\"protocol\":\"UDP\",\"port\":8080,\"hostname\":\"foo\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["hostname must not be specified for protocols ['TCP', 'UDP']"]));
      // certificateRefs not set with HTTPS protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["certificateRefs or options must be specified when mode is Terminate"]));
      // certificateRefs not set with TLS protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tls\",\"protocol\":\"TLS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["certificateRefs or options must be specified when mode is Terminate"]));
      // certificateRefs set with HTTPS protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\",\"certificateRefs\":[{\"name\":\"foo\",\"group\":\"\",\"kind\":\"Secret\"}]},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // certificateRefs set with TLS protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tls\",\"protocol\":\"TLS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\",\"certificateRefs\":[{\"name\":\"foo\",\"group\":\"\",\"kind\":\"Secret\"}]},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // options set with HTTPS protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"https\",\"protocol\":\"HTTPS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\",\"options\":{\"networking.example.com/tls-version\":\"1.2\"}},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // options set with tls protocol and TLS terminate mode
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"tls\",\"protocol\":\"TLS\",\"port\":8443,\"tls\":{\"mode\":\"Terminate\",\"options\":{\"networking.example.com/tls-version\":\"1.2\"}},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // names are not unique within the Gateway
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"http\",\"protocol\":\"HTTP\",\"port\":80,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"http\",\"protocol\":\"HTTP\",\"port\":8000,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"http\",\"protocol\":\"HTTP\",\"port\":8080,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["Listener name must be unique within the Gateway"]));
      // names are unique within the Gateway
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"http-1\",\"protocol\":\"HTTP\",\"port\":80,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"http-2\",\"protocol\":\"HTTP\",\"port\":8000,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"http-3\",\"protocol\":\"HTTP\",\"port\":8080,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // combination of port, protocol, and hostname are not unique for each listener
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["Combination of port, protocol and hostname must be unique for each listener"]));
      // combination of port and protocol are not unique for each listener when hostnames not set
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":80,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTP\",\"port\":80,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, ["Combination of port, protocol and hostname must be unique for each listener"]));
      // port is unique when protocol and hostname are the same
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTP\",\"port\":8000,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // hostname is unique when protocol and port are the same
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"bar.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // one omitted hostname is unique when protocol and port are the same
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":80,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTP\",\"port\":80,\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      // protocol is unique when port and hostname are the same
      failures.add(gatewayCase(gatewayListeners, "[{\"name\":\"foo\",\"protocol\":\"HTTP\",\"port\":8000,\"hostname\":\"foo.com\",\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}},{\"name\":\"bar\",\"protocol\":\"HTTPS\",\"port\":8000,\"hostname\":\"foo.com\",\"tls\":{\"certificateRefs\":[{\"name\":\"foo\",\"group\":\"\",\"kind\":\"Secret\"}],\"mode\":\"Terminate\"},\"allowedRoutes\":{\"namespaces\":{\"from\":\"Same\"}}}]", null, []));
      let failed = failures.toList().filter { (f: String): Boolean => f != "" };
      assert(failed.isEmpty) { failed.join("\n", fn (f: String): String { f }) };
    }

    test("gateway-api gateway class update") {
      // cannot upgrade controllerName
      assert(gatewayCase(gatewayClassSpec, "{\"controllerName\":\"example.net/gateway-controller-2\"}", "{\"controllerName\":\"example.net/gateway-controller-1\"}", ["field is immutable"]) == "");
      // created without an old object
      assert(gatewayCase(gatewayClassSpec, "{\"controllerName\":\"example.net/gateway-controller-2\"}", null, []) == "");
      assert(gatewayCase(gatewayClassSpec, "{\"controllerName\":\"example.net/gateway-controller-2\"}", "{\"controllerName\":\"example.net/gateway-controller-2\"}", []) == "");
    }
