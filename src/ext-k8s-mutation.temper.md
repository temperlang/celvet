# Kubernetes' mutations

A MutatingAdmissionPolicy's mutations build the object they patch in,
as an apply configuration: `Object{spec: Object.spec{replicas: 3}}`.
Kubernetes compiles them with a type resolver of its own
(`mutation.DynamicTypeResolver`, from
`k8s.io/apiserver/pkg/cel/mutation`; translated from Kubernetes,
Apache-2.0, Copyright The Kubernetes Authors; see NOTICE), which makes
a message type of `Object` and of every name under it
(`Object.spec`, `Object.spec.template`), each with any field, of type
`dyn`. `kubernetesMutationExtension()` brings it in, beside
`kubernetesExtensions()`, as Kubernetes has it only for mutations.

Left out: JSON patches (`JSONPatch{op: ..., path: ...}`, and
`jsonpatch.escapeKey`), selecting a field of one of these objects
(`Object{a: 1}.a`), and Kubernetes' check, as it applies one, that
each object's type name follows the fields it's under (`Object.spec`
under `spec`).

    export let kubernetesMutationExtension(): CelExtension { new K8sMutationExtension() }

    class K8sMutationExtension extends Extension {
      public get name(): String { "kubernetes.mutation" }
      public functions(): List<CelFunction> { [] }
      public addCodes(codes: MapBuilder<String, Int>): Void {}
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { noOverload(name, args) }
      public messageType(name: String): CelTypeSpec? {
        if (name == objectTypeName || startsWithText(name, "${objectTypeName}.")) { CelTypeSpec.opaque(name) } else { null }
      }
      public messageField(name: String, field: String): CelTypeSpec? { CelTypeSpec.dynType }
      public makeMessage(name: String, fields: List<String>, values: List<CelValue>): CelValue {
        let entries = new MapBuilder<String, CelValue>();
        for (var i = 0; i < fields.length; i += 1) { entries.set(fields[i], values[i]); }
        new CelTypedObject(name, celStringMap(entries))
      }
    }

    let objectTypeName = "Object";

## Values

An object is a `CelTypedObject`, with its type's name and its fields,
by name, for the host to apply. It's an
[opaque value](values.temper.md#opaque-values), written as its
literal, and equal to another of the same type with equal fields.

    export class CelTypedObject(public objectType: String, public fields: CelMap) extends CelOpaque {
      public get typeName(): String { objectType }
      public equals(other: CelValue): Boolean {
        other is CelTypedObject && objectType == (other as CelTypedObject orelse panic()).objectType &&
          celEquals(fields, (other as CelTypedObject orelse panic()).fields)
      }
      public get size(): Int { fields.length }
      public toString(): String {
        let parts = new ListBuilder<String>();
        for (var i = 0; i < fields.length; i += 1) {
          parts.add("${(fields.keys[i] as CelString orelse panic()).value}: ${celText(fields.values[i])}");
        }
        "${objectType}{${parts.join(", ", fn (s: String): String { s })}}"
      }
    }

## Tests

    let mutationEnv(): CelEnv {
      let all = kubernetesExtensions().toListBuilder();
      all.add(kubernetesMutationExtension());
      { extensions: all.toList(), declarations: new CelDeclarations([new CelVariable("object", CelTypeSpec.dynType)]) }
    }

    let mutationRun(source: String): String {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("object", celStringMap(new Map<String, CelValue>([new Pair<String, CelValue>("kind", new CelString("Deployment"))])));
      do { outcome(CelProgram.compile(source, mutationEnv()), vars.toMap()) } catch (e) { issuesText(e) }
    }

Kubernetes' own mutations (from its tests), and what they build.

    test("kubernetes mutations") {
      let env = mutationEnv();
      assert(checked("Object{spec: Object.spec{replicas: 1337}}", env) == "Object");
      assert(checked("Object.spec.template{}", env) == "Object.spec.template");
      assert(checked(".Object{}", env) == "Object");
      for (let c of [
        ["Object{spec: Object.spec{replicas: 1337}}", "Object{spec: Object.spec{replicas: 1337}}"],
        ["Object{metadata: Object.metadata{labels: {'mutated': 'true'}}}", "Object{metadata: Object.metadata{labels: {\"mutated\": \"true\"}}}"],
        ["Object{metadata: Object.metadata{annotations: {'kind': object.kind}}}", "Object{metadata: Object.metadata{annotations: {\"kind\": \"Deployment\"}}}"],
        ["Object.spec.template.spec{containers: [Object.spec.template.spec.containers{name: 'a'}]}",
          "Object.spec.template.spec{containers: [Object.spec.template.spec.containers{name: \"a\"}]}"],
        ["Object{}", "Object{}"],
        ["Object{a: 1} == Object{a: 1.0}", "true"],
        ["Object{a: 1} == Object{a: 2}", "false"],
        ["Object{a: 1 / 0}", "error(division by zero)"],
      ]) {
        assert(mutationRun(c[0]) == c[1]) { "${c[0]}: ${mutationRun(c[0])}" };
      }
      let program = CelProgram.compile("Object{spec: Object.spec{replicas: 3}}", env) orelse panic();
      let built = program.evaluate(new Map<String, CelValue>([])) orelse panic();
      assert(built is CelTypedObject);
      let spec = (built as CelTypedObject orelse panic()).fields.lookup(new CelString("spec"));
      assert(spec is CelTypedObject && (spec as CelTypedObject orelse panic()).objectType == "Object.spec");
    }

Only `Object` and the names under it are types, and only with the
extension.

    test("kubernetes mutations' types") {
      let env = mutationEnv();
      assert(checked("Objects{}", env) == "1:8: undeclared reference to 'Objects' (in container '')");
      assert(checked("acme.Object{}", env) == "1:12: undeclared reference to 'acme.Object' (in container '')");
      let k8s: CelEnv = { extensions: kubernetesExtensions(), declarations: new CelDeclarations([]) };
      assert(checked("Object{}", k8s) == "1:7: undeclared reference to 'Object' (in container '')");
      let unchecked: CelEnv = { extensions: kubernetesExtensions() };
      assert(runIn("Object{}", unchecked) == "error(unknown type 'Object')");
      let uncheckedMutation: CelEnv = { extensions: mutationEnv().extensions };
      assert(runIn("Object{a: 1}", uncheckedMutation) == "Object{a: 1}");
    }

A message costs 40, beside its fields, estimated and run, as in cel-go.

    test("kubernetes mutations' costs") {
      let env = mutationEnv();
      for (let c of [
        ["Object{spec: Object.spec{replicas: 1}}", "80..80"],
        ["Object{metadata: Object.metadata{labels: {'a': 'b'}}}", "110..110"],
      ]) {
        let program = CelProgram.compile(c[0], env) orelse panic();
        assert(program.estimateCost().toString() == c[1]) { "${c[0]}: ${program.estimateCost().toString()}" };
      }
      assert(leastLimit("Object{spec: Object.spec{replicas: 1}}", env) == 80);
      assert(leastLimit("Object{metadata: Object.metadata{labels: {'a': 'b'}}}", env) == 110);
    }
