# Declarations

What the [type checker](checker.temper.md) knows about names: the
types of variables, and the overloads of functions. A host declares
them in its environment, `{ declarations: new CelDeclarations(...) }`,
and the [standard library](standard.temper.md) is declared the same
way.

## Types

A `CelTypeSpec` is a static type, as the checker sees it: one of the
primitives (`int`, `uint`, `double`, `bool`, `string`, `bytes`),
`null_type`, `list(T)`, `map(K, V)`, `type(T)` (the type of the type
value of `T`), `optional_type(T)`, `dyn`, a type parameter (`A`), an
opaque type, with
a name and parameters (`acme.Money`, `tuple(int, string)`), which
programs can't build or select from, only pass to functions, or an
object type, with a name and fields that programs select, as
Kubernetes makes from [schemas](k8s-schemas.temper.md). It's
separate from the runtime [`CelType`](values.temper.md#types), whose
parameters are erased. Its `toString()` is CEL's own type syntax, as
in `map(string, list(int))`.

The statics make them; a type is the same type as another when its
name, whether it's a parameter, its parameters, and an object's fields
(in any order) are the same. A type may also bound its values' sizes
for [cost estimates](cost.temper.md#estimates), as Kubernetes'
schema types do (`withMaxSize`), which isn't part of the type.

    export class CelTypeSpec {
      /** `int`, `list`, `type`, `dyn`, an opaque type's name, or a parameter's. */
      public name: String;
      public parameters: List<CelTypeSpec>;
      /** Whether it's a type parameter, as `A` in `list(A)`. */
      public isParameter: Boolean;
      /** An object type's fields, or null for any other type. */
      public fields: List<CelField>?;
      /** The most code points, bytes, items, or entries its values have, if bounded, for cost estimates. */
      public maxSize: Int?;

      private constructor(name: String, parameters: List<CelTypeSpec>, isParameter: Boolean, fields: List<CelField>? = null, maxSize: Int? = null) {
        this.name = name;
        this.parameters = parameters;
        this.isParameter = isParameter;
        this.fields = fields;
        this.maxSize = maxSize;
      }

      /** This type, with its values' sizes at most `maxSize`, or any size with null. */
      public withMaxSize(maxSize: Int?): CelTypeSpec { new CelTypeSpec(name, parameters, isParameter, fields, maxSize) }

      public static boolType: CelTypeSpec = doPure { new CelTypeSpec("bool", [], false) }
      public static intType: CelTypeSpec = doPure { new CelTypeSpec("int", [], false) }
      public static uintType: CelTypeSpec = doPure { new CelTypeSpec("uint", [], false) }
      public static doubleType: CelTypeSpec = doPure { new CelTypeSpec("double", [], false) }
      public static stringType: CelTypeSpec = doPure { new CelTypeSpec("string", [], false) }
      public static bytesType: CelTypeSpec = doPure { new CelTypeSpec("bytes", [], false) }
      public static nullType: CelTypeSpec = doPure { new CelTypeSpec("null_type", [], false) }
      public static dynType: CelTypeSpec = doPure { new CelTypeSpec("dyn", [], false) }
      /** `type`, the type of any type value. */
      public static typeType: CelTypeSpec = doPure { new CelTypeSpec("type", [], false) }
      /** `google.protobuf.Timestamp`, an opaque type. */
      public static timestampType: CelTypeSpec = doPure { new CelTypeSpec("google.protobuf.Timestamp", [], false) }
      /** `google.protobuf.Duration`, an opaque type. */
      public static durationType: CelTypeSpec = doPure { new CelTypeSpec("google.protobuf.Duration", [], false) }

      public static listOf(element: CelTypeSpec): CelTypeSpec { new CelTypeSpec("list", [element], false) }
      public static mapOf(key: CelTypeSpec, value: CelTypeSpec): CelTypeSpec { new CelTypeSpec("map", [key, value], false) }
      /** `type(T)`, the type of `T`'s type value. */
      public static typeOf(type: CelTypeSpec): CelTypeSpec { new CelTypeSpec("type", [type], false) }
      /** `optional_type(T)`, an [optional](optional.temper.md) holding a `T`. */
      public static optionalOf(type: CelTypeSpec): CelTypeSpec { new CelTypeSpec("optional_type", [type], false) }
      /** A type parameter, such as `A`. */
      public static param(name: String): CelTypeSpec { new CelTypeSpec(name, [], true) }
      public static opaque(name: String, parameters: List<CelTypeSpec> = []): CelTypeSpec {
        new CelTypeSpec(name, parameters, false)
      }
      /** An object type: `name`, with the `fields` programs may select (`x.f`, `has(x.f)`). */
      public static objectOf(name: String, fields: List<CelField>): CelTypeSpec {
        new CelTypeSpec(name, [], false, fields)
      }

      public toString(): String {
        if (parameters.isEmpty) { return name; }
        "${name}(${parameters.join(", ", fn (p: CelTypeSpec): String { p.toString() })})"
      }
    }

    test("type syntax") {
      let t = CelTypeSpec.mapOf(CelTypeSpec.stringType, CelTypeSpec.listOf(CelTypeSpec.intType));
      assert(t.toString() == "map(string, list(int))");
      assert(CelTypeSpec.typeOf(CelTypeSpec.intType).toString() == "type(int)");
      assert(CelTypeSpec.typeType.toString() == "type");
      assert(CelTypeSpec.nullType.toString() == "null_type");
      assert(CelTypeSpec.param("A").toString() == "A");
      assert(CelTypeSpec.optionalOf(CelTypeSpec.stringType).toString() == "optional_type(string)");
      assert(CelTypeSpec.opaque("acme.Money").toString() == "acme.Money");
      assert(CelTypeSpec.opaque("tuple", [CelTypeSpec.intType, CelTypeSpec.dynType]).toString() == "tuple(int, dyn)");
      assert(CelTypeSpec.objectOf("acme.Point", [new CelField("x", CelTypeSpec.intType)]).toString() == "acme.Point");
    }

A field of an object type, by the name programs select it by.

    export class CelField(
      public name: String,
      public type: CelTypeSpec,
    ) {}

`t`'s field `name`, if it's an object with one. A
[reserved word](k8s-schemas.temper.md#names) finds the field its
escaped name names, as Kubernetes has it since 1.32: `x.namespace`
for `__namespace__`.

    let objectField(t: CelTypeSpec, name: String): CelField? {
      let fields = t.fields;
      if (fields == null) { return null; }
      for (let f of fields) {
        if (f.name == name) { return f; }
      }
      if (isOneOf(name, k8sReservedNames)) { objectField(t, "__${name}__") } else { null }
    }

    let sameType(a: CelTypeSpec, b: CelTypeSpec): Boolean {
      if (a.name != b.name || a.isParameter != b.isParameter || a.parameters.length != b.parameters.length) {
        return false;
      }
      for (var i = 0; i < a.parameters.length; i += 1) {
        if (!sameType(a.parameters[i], b.parameters[i])) { return false; }
      }
      let fa = a.fields;
      let fb = b.fields;
      if (fa == null || fb == null) { return fa == null && fb == null; }
      if (fa.length != fb.length) { return false; }
      for (let f of fa) {
        let g = objectField(b, f.name);
        if (g == null || g.name != f.name || !sameType(f.type, g.type)) { return false; }
      }
      true
    }

    let isDynType(t: CelTypeSpec): Boolean { t.name == "dyn" && !t.isParameter }

    let isOptionalType(t: CelTypeSpec): Boolean { t.name == "optional_type" && !t.isParameter && t.parameters.length == 1 }

    let primitiveNames = ["bool", "bytes", "double", "int", "string", "uint"];

An opaque type: anything but a parameter, `dyn`, a primitive,
`null_type`, a list, a map, or a type. (Objects count, so `null` goes
to them too.)

    let isOpaque(t: CelTypeSpec): Boolean {
      !t.isParameter && !isDynType(t) && !isOneOf(t.name, primitiveNames) &&
        t.name != "null_type" && t.name != "list" && t.name != "map" && t.name != "type"
    }

## Variables and functions

A variable has a name, which may be qualified (`acme.limit`), and a
type, and may have a `maxSize`, the most code points, bytes, items, or
entries its values have, for [cost estimates](cost.temper.md#estimates)
(its type's `maxSize` otherwise), and an `itemMaxSize`, the most each
of its items has (a list's elements, a map's keys and values).

    export class CelVariable(
      public name: String,
      public type: CelTypeSpec,
      public maxSize: Int? = null,
      public itemMaxSize: Int? = null,
    ) {}

An overload of a function: its id, its parameter types (a receiver's
first, for a `member` called as `x.f(y)`), and its result type. Type
parameters in its types are its own, fresh at each call, so
`(list(A), A) -> bool` relates its arguments without naming any type.
Ids name an overload across implementations, so the standard library's
are cel-go's (`add_int64`, `size_string`). A call to it costs `cost`
[units](cost.temper.md), beyond its arguments.

    export class CelOverload(
      public id: String,
      public parameters: List<CelTypeSpec>,
      public result: CelTypeSpec,
      public member: Boolean = false,
      public cost: Int = 1,
    ) {}

    export class CelFunction(
      public name: String,
      public overloads: List<CelOverload>,
    ) {}

The declarations an environment checks against. Declaring a function
the standard library has (`size`, `_+_`) adds overloads to it.

    export class CelDeclarations(
      public variables: List<CelVariable> = [],
      public functions: List<CelFunction> = [],
    ) {}
