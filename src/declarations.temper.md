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
value of `T`), `optional_type(T)`, `dyn`, a type parameter (`A`), or an
opaque type, with
a name and parameters (`acme.Money`, `tuple(int, string)`), which
programs can't build or select from, only pass to functions. It's
separate from the runtime [`CelType`](values.temper.md#types), whose
parameters are erased. Its `toString()` is CEL's own type syntax, as
in `map(string, list(int))`.

The statics make them; a type is the same type as another when its
name, whether it's a parameter, and its parameters are the same.

    export class CelTypeSpec {
      /** `int`, `list`, `type`, `dyn`, an opaque type's name, or a parameter's. */
      public name: String;
      public parameters: List<CelTypeSpec>;
      /** Whether it's a type parameter, as `A` in `list(A)`. */
      public isParameter: Boolean;

      private constructor(name: String, parameters: List<CelTypeSpec>, isParameter: Boolean) {
        this.name = name;
        this.parameters = parameters;
        this.isParameter = isParameter;
      }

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
    }

    let sameType(a: CelTypeSpec, b: CelTypeSpec): Boolean {
      if (a.name != b.name || a.isParameter != b.isParameter || a.parameters.length != b.parameters.length) {
        return false;
      }
      for (var i = 0; i < a.parameters.length; i += 1) {
        if (!sameType(a.parameters[i], b.parameters[i])) { return false; }
      }
      true
    }

    let isDynType(t: CelTypeSpec): Boolean { t.name == "dyn" && !t.isParameter }

    let isOptionalType(t: CelTypeSpec): Boolean { t.name == "optional_type" && !t.isParameter && t.parameters.length == 1 }

    let primitiveNames = ["bool", "bytes", "double", "int", "string", "uint"];

An opaque type: anything but a parameter, `dyn`, a primitive,
`null_type`, a list, a map, or a type.

    let isOpaque(t: CelTypeSpec): Boolean {
      !t.isParameter && !isDynType(t) && !isOneOf(t.name, primitiveNames) &&
        t.name != "null_type" && t.name != "list" && t.name != "map" && t.name != "type"
    }

## Variables and functions

A variable has a name, which may be qualified (`acme.limit`), and a
type, and may have a `maxSize`, the most code points, bytes, items, or
entries its values have, for [cost estimates](cost.temper.md#estimates)
(as Kubernetes derives from a schema's `maxLength` and `maxItems`),
and an `itemMaxSize`, the most each of its items has (a list's
elements, a map's keys and values).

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
