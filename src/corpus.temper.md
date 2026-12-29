# Real CEL

CEL as people write it, beyond the conformance suite: the rules in
Kubernetes' and Gateway API's CRDs, Kubernetes' admission policies,
cel-go's examples, codelab, and policies, and the examples in CEL's
language definition. `scripts/corpus_json.py` gathers them into
`tests/corpus/*.json` (see its README), and `scripts/corpus_tests.py`
makes the `corpus-*.temper.md` tests of them, which run here.

Each case's expression must compile, type-checked, in its source's
environment, and have the type its place asks for; where the source
gives inputs and a result, it must evaluate to that result (by CEL's
`==`, so `1` and `1.0` match, as a printed result can't tell them
apart), or an error. The environments:

- `crd`: a CRD rule, on its schema node, as Kubernetes compiles it
  (`self` and `oldSelf`, Kubernetes' extensions and sizes; see
  [validation](k8s-validation.temper.md#compiling)): a `bool`, a
  message expression a `string`, and a `fieldPath` naming a field.
  Its estimated cost, times its `cardinality` (how many times the
  node can appear, by the `maxItems` and `maxProperties` above it),
  must be within Kubernetes' limit for one expression,
  `StaticEstimatedCostLimit`, 10,000,000, as must its message
  expression's. Where something above the node has no bound
  (`cardinality` 0), Kubernetes estimates one from the request's
  size; here the rule's own cost is checked alone.
- `admission`: a ValidatingAdmissionPolicy's or
  MutatingAdmissionPolicy's expression, with Kubernetes' extensions
  and its variables (`object`, `oldObject`, `request`, `params`,
  `namespaceObject`, and `variables`), each `dyn`, as Kubernetes has
  them when it doesn't know the types, and its
  [authorizer](ext-k8s-authz.temper.md)'s, `authorizer` and
  `authorizer.requestResource`.
- `mutation`: a MutatingAdmissionPolicy's mutation: the same, with
  its [typed objects](ext-k8s-mutation.temper.md) (`Object{...}`).
- `webhook`: a webhook's match condition: the same as `admission`,
  with `object`, `oldObject`, `request`, and the authorizer's.
- `cel-go`: cel-go's environment, with the case's declarations and
  extensions, and `celGoCompatible`.
- `cel-spec`: the language definition's, with the case's extensions.

A case that's `known` to fail must fail, with that reason given,
so the list of what Celvet can't yet do (or what its source gets
wrong) stays current: when one starts to pass, its test says so.

    class CorpusCase(
      public name: String,
      public expr: String,
      public env: String = "cel-spec",
      // `crd` only: the schema node as JSON, and whether it's a resource's root.
      public schema: String = "",
      public root: Boolean = false,
      public cardinality: Int = 1,
      public optionalOldSelf: Boolean = false,
      public messageExpression: String = "",
      public fieldPath: String = "",
      // As conformance cases have them.
      public decls: List<String> = [],
      public extensions: List<String> = [],
      public container: String = "",
      public type: String = "",
      // Names and CEL literals in turn.
      public bindings: List<String> = [],
      public expected: String? = null,
      public expectError: Boolean = false,
      public known: String = "",
    ) {}

Runs every case, and gives a report of those that fail, or of known
failures that pass, or the empty string.

    let runCorpus(cases: List<CorpusCase>): String {
      let failures = new ListBuilder<String>();
      for (let c of cases) {
        let problem = corpusCase(c);
        if (c.known == "") {
          if (problem != "") { failures.add("${c.name}: ${problem}"); }
        } else if (problem == "") {
          failures.add("${c.name}: passes, but is known to fail (${c.known})");
        }
      }
      if (failures.isEmpty) { return ""; }
      let shown = failures.toList().slice(0, 25.min(failures.length));
      "${failures.length.toString()} of ${cases.length.toString()} cases failed:\n${shown.join("\n", fn (s: String): String { s })}"
    }

    let corpusCase(c: CorpusCase): String {
      if (c.env == "crd") { return crdCase(c); }
      let env = do { corpusEnv(c) } catch (e) { return describe(e); };
      let program = do { CelProgram.compile(c.expr, env) } catch (e) { return describe(e); };
      let resultType = program.resultType.toString();
      if (c.type != "" && resultType != c.type && resultType != "dyn") {
        return "has type ${resultType}, not ${c.type}";
      }
      if (c.expected == null && !c.expectError) { return ""; }
      let vars = new MapBuilder<String, CelValue>();
      for (var i = 0; i + 1 < c.bindings.length; i += 2) {
        let value = literal(c.bindings[i + 1]);
        if (value is CelError) { return "bad binding ${c.bindings[i]}: ${c.bindings[i + 1]}"; }
        vars.set(c.bindings[i], value);
      }
      let result = do { program.evaluate(vars) } catch (e) {
        return if (c.expectError) { "" } else { "gave error(${e.message})" };
      };
      if (c.expectError) { return "gave ${result.toString()}, not an error"; }
      let expected = literal(c.expected ?? "");
      if (expected is CelError) { return "bad expected value ${c.expected ?? ""}"; }
      if (celEquals(result, expected)) { "" } else { "gave ${result.toString()}, not ${expected.toString()}" }
    }

    let corpusEnv(c: CorpusCase): CelEnv throws CelDeclarationError {
      let names = when (c.env) {
        "admission", "mutation" -> ["object", "oldObject", "request", "params", "namespaceObject", "variables"];
        "webhook" -> ["object", "oldObject", "request"];
        else -> [];
      };
      let decls = c.decls.toListBuilder();
      for (let name of names) { decls.add("var;${name};dyn"); }
      if (!names.isEmpty) {
        decls.add("var;authorizer;kubernetes.authorization.Authorizer");
        decls.add("var;authorizer.requestResource;kubernetes.authorization.ResourceCheck");
      }
      let extensions = if (names.isEmpty) {
        try extensionsNamed(c.extensions)
      } else if (c.env == "mutation") {
        let all = kubernetesExtensions().toListBuilder();
        all.add(kubernetesMutationExtension());
        all.toList()
      } else {
        kubernetesExtensions()
      };
      {
        container: c.container,
        declarations: declarationsOf(decls.toList()),
        extensions,
        celGoCompatible: c.env == "cel-go",
      }
    }

A CRD rule compiles on its node's type, as Kubernetes compiles it.

    let crdCase(c: CorpusCase): String {
      let json = do { parseJson(c.schema) } catch (e) { return "bad schema"; };
      let node = do { readSchema(json, "", c.root) } catch (e) { return describe(e); };
      let type = schemaType(node, "Object");
      if (type == null) { return "the schema has no CEL type"; }
      let env = nodeEnv(type, c.optionalOldSelf);
      let program = do { CelProgram.compile(c.expr, env) } catch (e) { return describe(e); };
      if (program.resultType.name != "bool") { return "has type ${program.resultType.toString()}, not bool"; }
      let cost = program.estimateCost().max.toFloat64() * c.cardinality.max(1).toFloat64();
      if (cost > staticCostLimit) { return "estimated cost ${cost.toString()} exceeds ${staticCostLimit.toString()}"; }
      if (c.messageExpression != "") {
        let message = do { CelProgram.compile(c.messageExpression, env) } catch (e) {
          return "messageExpression: ${describe(e)}";
        };
        if (message.resultType.name != "string") {
          return "messageExpression has type ${message.resultType.toString()}, not string";
        }
        if (message.estimateCost().max.toFloat64() > staticCostLimit) { return "messageExpression's estimated cost exceeds the limit"; }
      }
      if (c.fieldPath != "" && normalizedFieldPath(c.fieldPath, node) == null) {
        return "fieldPath ${c.fieldPath} names no field";
      }
      ""
    }

    let staticCostLimit = 10_000_000.0;

    let { parseJson } = import("std/json");
