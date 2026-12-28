# The standard library's declarations

CEL's standard functions and operators, and cel-go's
[optional](optional.temper.md) ones, declared for the
[checker](checker.temper.md) as a host declares its own, with cel-go's
overload ids.
Ordering is declared across `int`, `uint`, and `double`, as cel-go
declares it, since they compare at run time; `==` is `(A, A) -> bool`,
so `1 == 1u` doesn't check, though it evaluates to `true`.

    let tA = CelTypeSpec.param("A");
    let tB = CelTypeSpec.param("B");
    let tBool = CelTypeSpec.boolType;
    let tInt = CelTypeSpec.intType;
    let tUint = CelTypeSpec.uintType;
    let tDouble = CelTypeSpec.doubleType;
    let tString = CelTypeSpec.stringType;
    let tBytes = CelTypeSpec.bytesType;
    let tDyn = CelTypeSpec.dynType;
    let tTimestamp = CelTypeSpec.timestampType;
    let tDuration = CelTypeSpec.durationType;
    let listOfA = CelTypeSpec.listOf(tA);
    let mapOfAB = CelTypeSpec.mapOf(tA, tB);
    let optionalOfA = CelTypeSpec.optionalOf(tA);
    let optionalOfB = CelTypeSpec.optionalOf(tB);

    let ov(id: String, parameters: List<CelTypeSpec>, result: CelTypeSpec): CelOverload {
      new CelOverload(id, parameters, result)
    }

    let member(id: String, parameters: List<CelTypeSpec>, result: CelTypeSpec): CelOverload {
      new CelOverload(id, parameters, result, true)
    }

Arithmetic on each of `types`, named `prefix_int64` and so on.

    let numeric(prefix: String, types: List<CelTypeSpec>): List<CelOverload> {
      types.map { (t: CelTypeSpec): CelOverload => ov("${prefix}_${idName(t)}", [t, t], t) }
    }

cel-go's names for types in overload ids.

    let idName(t: CelTypeSpec): String {
      when (t.name) {
        "int" -> "int64";
        "uint" -> "uint64";
        "google.protobuf.Timestamp" -> "timestamp";
        "google.protobuf.Duration" -> "duration";
        else -> t.name;
      }
    }

An ordering, `prefix_int64` and the rest within a type, and across the
number types, `prefix_int64_double` and the rest.

    let ordering(prefix: String): List<CelOverload> {
      let out = new ListBuilder<CelOverload>();
      for (let t of [tBool, tInt, tUint, tDouble, tString, tBytes, tTimestamp, tDuration]) {
        out.add(ov("${prefix}_${idName(t)}", [t, t], tBool));
      }
      let numbers = [tInt, tUint, tDouble];
      for (let a of numbers) {
        for (let b of numbers) {
          if (a.name != b.name) {
            out.add(ov("${prefix}_${idName(a)}_${idName(b)}", [a, b], tBool));
          }
        }
      }
      out.toList()
    }

Subtraction of numbers, and of timestamps and durations.

    let subtraction(): List<CelOverload> {
      let out = numeric("subtract", [tInt, tUint, tDouble]).toListBuilder();
      out.add(ov("subtract_timestamp_timestamp", [tTimestamp, tTimestamp], tDuration));
      out.add(ov("subtract_timestamp_duration", [tTimestamp, tDuration], tTimestamp));
      out.add(ov("subtract_duration_duration", [tDuration, tDuration], tDuration));
      out.toList()
    }

Conversions to `to`, from each of `from`, as `from_to_to`.

    let conversions(to: CelTypeSpec, from: List<CelTypeSpec>): List<CelOverload> {
      from.map { (t: CelTypeSpec): CelOverload => ov("${idName(t)}_to_${idName(to)}", [t], to) }
    }

    let fun(name: String, overloads: List<CelOverload>): CelFunction { new CelFunction(name, overloads) }

    let standardFunctions: List<CelFunction> = [
      fun("!_", [ov("logical_not", [tBool], tBool)]),
      fun("-_", [ov("negate_int64", [tInt], tInt), ov("negate_double", [tDouble], tDouble), ov("negate_duration", [tDuration], tDuration)]),
      fun("_&&_", [ov("logical_and", [tBool, tBool], tBool)]),
      fun("_||_", [ov("logical_or", [tBool, tBool], tBool)]),
      fun("_?_:_", [ov("conditional", [tBool, tA, tA], tA)]),
      fun("@not_strictly_false", [ov("not_strictly_false", [tBool], tBool)]),
      fun("_==_", [ov("equals", [tA, tA], tBool)]),
      fun("_!=_", [ov("not_equals", [tA, tA], tBool)]),
      fun("_<_", ordering("less")),
      fun("_<=_", ordering("less_equals")),
      fun("_>_", ordering("greater")),
      fun("_>=_", ordering("greater_equals")),
      fun("_+_", [
        ov("add_int64", [tInt, tInt], tInt),
        ov("add_uint64", [tUint, tUint], tUint),
        ov("add_double", [tDouble, tDouble], tDouble),
        ov("add_string", [tString, tString], tString),
        ov("add_bytes", [tBytes, tBytes], tBytes),
        ov("add_list", [listOfA, listOfA], listOfA),
        ov("add_timestamp_duration", [tTimestamp, tDuration], tTimestamp),
        ov("add_duration_timestamp", [tDuration, tTimestamp], tTimestamp),
        ov("add_duration_duration", [tDuration, tDuration], tDuration),
      ]),
      fun("_-_", subtraction()),
      fun("_*_", numeric("multiply", [tInt, tUint, tDouble])),
      fun("_/_", numeric("divide", [tInt, tUint, tDouble])),
      fun("_%_", numeric("modulo", [tInt, tUint])),
      fun("_[_]", [
        ov("index_list", [listOfA, tInt], tA),
        ov("index_map", [mapOfAB, tA], tB),
        ov("optional_list_index_int", [CelTypeSpec.optionalOf(listOfA), tInt], optionalOfA),
        ov("optional_map_index_value", [CelTypeSpec.optionalOf(mapOfAB), tA], optionalOfB),
      ]),
      fun("@in", [ov("in_list", [tA, listOfA], tBool), ov("in_map", [tA, mapOfAB], tBool)]),
      fun("size", [
        ov("size_string", [tString], tInt),
        ov("size_bytes", [tBytes], tInt),
        ov("size_list", [listOfA], tInt),
        ov("size_map", [mapOfAB], tInt),
        member("string_size", [tString], tInt),
        member("bytes_size", [tBytes], tInt),
        member("list_size", [listOfA], tInt),
        member("map_size", [mapOfAB], tInt),
      ]),
      fun("int", conversions(tInt, [tInt, tUint, tDouble, tString, tTimestamp, tDuration])),
      fun("uint", conversions(tUint, [tUint, tInt, tDouble, tString])),
      fun("double", conversions(tDouble, [tDouble, tInt, tUint, tString])),
      fun("string", conversions(tString, [tString, tBool, tInt, tUint, tDouble, tBytes, tTimestamp, tDuration])),
      fun("bytes", conversions(tBytes, [tBytes, tString])),
      fun("bool", conversions(tBool, [tBool, tString])),
      fun("dyn", [ov("to_dyn", [tA], tDyn)]),
      fun("type", [ov("type", [tA], CelTypeSpec.typeOf(tA))]),
      fun("contains", [member("contains_string", [tString, tString], tBool)]),
      fun("startsWith", [member("starts_with_string", [tString, tString], tBool)]),
      fun("endsWith", [member("ends_with_string", [tString, tString], tBool)]),
      fun("matches", [ov("matches", [tString, tString], tBool), member("matches_string", [tString, tString], tBool)]),
      fun("timestamp", [
        ov("timestamp_to_timestamp", [tTimestamp], tTimestamp),
        ov("int64_to_timestamp", [tInt], tTimestamp),
        ov("string_to_timestamp", [tString], tTimestamp),
      ]),
      fun("duration", [
        ov("duration_to_duration", [tDuration], tDuration),
        ov("string_to_duration", [tString], tDuration),
      ]),
      fun("optional.of", [ov("optional_of", [tA], optionalOfA)]),
      fun("optional.ofNonZeroValue", [ov("optional_ofNonZeroValue", [tA], optionalOfA)]),
      fun("optional.none", [ov("optional_none", [], optionalOfA)]),
      fun("hasValue", [member("optional_hasValue", [optionalOfA], tBool)]),
      fun("value", [member("optional_value", [optionalOfA], tA)]),
      fun("or", [member("optional_or_optional", [optionalOfA, optionalOfA], optionalOfA)]),
      fun("orValue", [member("optional_orValue_value", [optionalOfA, tA], tA)]),
      fun("_[?_]", [
        ov("list_optindex_optional_int", [listOfA, tInt], optionalOfA),
        ov("optional_list_optindex_optional_int", [CelTypeSpec.optionalOf(listOfA), tInt], optionalOfA),
        ov("map_optindex_optional_value", [mapOfAB, tA], optionalOfB),
        ov("optional_map_optindex_optional_value", [CelTypeSpec.optionalOf(mapOfAB), tA], optionalOfB),
      ]),
      fun("getFullYear", timestampParts("timestamp_to_year")),
      fun("getMonth", timestampParts("timestamp_to_month")),
      fun("getDayOfYear", timestampParts("timestamp_to_day_of_year")),
      fun("getDayOfMonth", timestampParts("timestamp_to_day_of_month")),
      fun("getDate", timestampParts("timestamp_to_day_of_month_1_based")),
      fun("getDayOfWeek", timestampParts("timestamp_to_day_of_week")),
      fun("getHours", timeParts("timestamp_to_hours", "duration_to_hours")),
      fun("getMinutes", timeParts("timestamp_to_minutes", "duration_to_minutes")),
      fun("getSeconds", timeParts("timestamp_to_seconds", "duration_to_seconds")),
      fun("getMilliseconds", timeParts("timestamp_to_milliseconds", "duration_to_milliseconds")),
    ];

## Extensions

Every function built in: the standard library's, always, then those
of the extensions an environment enables, by name, in its
`extensions` (cel-go's, all of them, when it's null, the default; none
for `[]`, as in a plain cel-go environment). Each extension keeps its
declarations, codes, implementations, and costs in a file of its own:
[strings](ext-strings.temper.md), [math](ext-math.temper.md),
[lists](ext-lists.temper.md), [sets](ext-sets.temper.md),
[encoders](ext-encoders.temper.md),
[bindings](ext-bindings.temper.md), two-variable
[comprehensions](ext-comprehensions.temper.md),
[regex](ext-regex.temper.md), [block](ext-block.temper.md), and
[network](ext-network.temper.md); the sets extension, so far, as an
[object](extensions.temper.md). A disabled extension's functions,
macros, and type names are unknown, to the checker and when unchecked
programs run, as in cel-go. An unknown name throws a
`CelDeclarationError`.

    let extensionNames = ["strings", "math", "lists", "sets", "encoders", "bindings", "comprehensions", "regex", "block", "network"];

[Kubernetes' own libraries](ext-k8s.temper.md) are off unless named,
as Kubernetes adds them to cel-go's: `kubernetes.lists`, `kubernetes.regex`,
`kubernetes.urls`, `kubernetes.format`, `kubernetes.semver`, and
`kubernetes.quantity`, named
as Kubernetes names them (but in lower case: its semver library is
`kubernetes.Semver`). Its IP and CIDR libraries are cel-go's
`network`, which mirrors them (see
[network](ext-network.temper.md#kubernetes)). `"kubernetes"` names
Kubernetes' environment for validation rules and admission policies,
all at once: cel-go's strings, lists, sets, two-variable
comprehensions, and network extensions, and Kubernetes' own libraries
([lists](ext-k8s-lists.temper.md), [regex](ext-k8s-regex.temper.md),
[urls](ext-k8s-urls.temper.md), [format](ext-k8s-format.temper.md),
[semver](ext-k8s-semver.temper.md), and
[quantity](ext-k8s-quantity.temper.md)), each at its latest version,
and cel-go's behavior where it differs from the language definition
(as [`celGoCompatible`](eval.temper.md#cel-go-compatibility)).
Kubernetes' strings extension is cel-go's version 2, so this has more:
`reverse`, and `format`'s later checks. Left out: its authorizer and
JSON patch libraries, which need Kubernetes' own objects.

    let kubernetesNames = [
      "kubernetes.lists", "kubernetes.regex", "kubernetes.urls", "kubernetes.format", "kubernetes.semver", "kubernetes.quantity",
    ];

    let knownExtensions: List<String> = doPure {
      let all = extensionNames.toListBuilder();
      all.addAll(kubernetesNames);
      all.toList()
    };

    let kubernetesEnvironment: List<String> = doPure {
      let all = ["strings", "lists", "sets", "comprehensions", "network"].toListBuilder();
      all.addAll(kubernetesNames);
      all.toList()
    };

`Builtins` are what an environment's extensions make of it: the
functions' declarations, their overloads by name, the overloads' ids,
the functions' codes, for the [planner](plan.temper.md), and the types
whose names are type values, beyond the standard library's.

    class Builtins(
      public extensions: List<String>,
      public functions: List<CelFunction>,
      public overloads: Map<String, List<CelOverload>>,
      public ids: Map<String, Boolean>,
      public codes: Map<String, Int>,
      public types: List<CelTypeSpec>,
      public owners: Map<String, Extension>,
    ) {
      public has(extension: String): Boolean { isOneOf(extension, extensions) }

Whether `name` is a function's, the standard library's or an enabled
extension's.

      public isFunction(name: String): Boolean { codes.has(name) || owners.has(name) }

Whether a name no variable has is a type's.

      public isType(name: String): Boolean {
        if (isTypeName(name)) { return true; }
        for (let t of types) {
          if (t.name == name) { return true; }
        }
        false
      }
    }

    let builtinsFor(extensions: List<String>, celGo: Boolean): Builtins throws CelDeclarationError {
      for (let e of extensions) {
        if (e != "kubernetes" && !isOneOf(e, knownExtensions)) { throw new CelDeclarationError("unknown extension '${e}'"); }
      }
      let kubernetes = isOneOf("kubernetes", extensions);
      let on = knownExtensions.filter { (e: String): Boolean =>
        isOneOf(e, extensions) || kubernetes && isOneOf(e, kubernetesEnvironment)
      };
      let functions = new ListBuilder<CelFunction>();
      functions.addAll(standardFunctions);
      let codes = new MapBuilder<String, Int>();
      addStandardCodes(codes);
      if (celGo || kubernetes) { addCelGoCodes(codes); }
      let strings = isOneOf("strings", on);
      if (strings) {
        functions.addAll(stringsFunctions);
        addStringsCodes(codes);
      }
      if (isOneOf("math", on)) {
        functions.addAll(mathFunctions);
        addMathCodes(codes);
      }
      if (isOneOf("lists", on)) {
        functions.addAll(listsFunctions);
        addListsCodes(codes, strings);
      }
      if (isOneOf("encoders", on)) {
        functions.addAll(encodersFunctions);
        addEncodersCodes(codes);
      }
      if (isOneOf("comprehensions", on)) {
        functions.addAll(comprehensionsFunctions);
        addComprehensionsCodes(codes);
      }
      if (isOneOf("regex", on)) {
        functions.addAll(regexFunctions);
        addRegexCodes(codes);
      }
      let network = isOneOf("network", on);
      if (network) {
        functions.addAll(networkFunctions);
        addNetworkCodes(codes);
      }
      let types = new ListBuilder<CelTypeSpec>();
      if (network) { types.addAll(networkTypes); }
      addKubernetes(on, strings, functions, codes, types);
      let owners = new MapBuilder<String, Extension>();
      for (let name of on) {
        let extension = extensionObject(name);
        if (extension != null) {
          for (let f of extension.functions()) {
            functions.add(f);
            owners.set(f.name, extension);
          }
        }
      }
      let byName = new MapBuilder<String, ListBuilder<CelOverload>>();
      let ids = new MapBuilder<String, Boolean>();
      for (let f of functions.toList()) {
        addOverloads(byName, f);
        for (let o of f.overloads) { ids.set(o.id, true); }
      }
      let overloads = new MapBuilder<String, List<CelOverload>>();
      for (let entry of byName.toList()) { overloads.set(entry.key, entry.value.toList()); }
      new Builtins(on, functions.toList(), overloads.toMap(), ids.toMap(), codes.toMap(), types.toList(), owners.toMap())
    }

    let allBuiltins: Builtins = doPure { builtinsFor(extensionNames, false) orelse panic() };

    let builtinsOf(env: CelEnv): Builtins throws CelDeclarationError {
      let chosen = env.extensions;
      if (chosen == null && !env.celGoCompatible) { allBuiltins } else { try builtinsFor(chosen ?? extensionNames, env.celGoCompatible) }
    }

An environment with only `extensions`.

    let extensionsEnv(extensions: List<String>, declarations: CelDeclarations? = null): CelEnv {
      { extensions, declarations }
    }

    let runIn(source: String, env: CelEnv): String {
      do { outcome(CelProgram.compile(source, env), noVars) } catch (e) {
        when (e) {
          is CelSyntaxError -> "syntax error at ${e.offset.toString()}: ${e.message}";
          is CelCheckError -> issuesText(e);
          is CelDeclarationError -> "declaration error: ${e.message}";
          else -> "compile error";
        }
      }
    }

With only the strings extension, `reverse` takes only strings; with
none, every extension's functions and macros are unknown, checked or
not.

    test("choosing extensions") {
      let strings = extensionsEnv(["strings"]);
      assert(runIn("'ab'.reverse()", strings) == "\"ba\"");
      assert(runIn("[1, 2].reverse()", strings) == "error(found no matching overload for 'reverse' applied to '(list)')");
      assert(runIn("[1, 2].reverse()", extensionsEnv(["lists"])) == "[2, 1]");
      assert(runIn("'ab'.reverse()", extensionsEnv(["lists"])) == "error(found no matching overload for 'reverse' applied to '(string)')");
      let none = extensionsEnv([]);
      assert(runIn("'a'.charAt(0)", none) == "error(unbound function 'charAt')");
      assert(runIn("sets.contains([1], [1])", none) == "error(undeclared reference to 'sets' (in container ''))");
      assert(runIn("base64.encode(b'a')", none) == "error(undeclared reference to 'base64' (in container ''))");
      assert(runIn("math.greatest(1, 2)", none) == "error(undeclared reference to 'math' (in container ''))");
      assert(runIn("cel.bind(x, 1, x)", none) == "error(undeclared reference to 'cel' (in container ''))");
      assert(runIn("[1].sortBy(x, x)", none) == "error(undeclared reference to 'x' (in container ''))");
      assert(runIn("size([1]) + optional.of(1).value()", none) == "2");
      let checking = extensionsEnv([], new CelDeclarations([], []));
      assert(runIn("'a'.charAt(0)", checking) == "1:4: undeclared reference to 'charAt' (in container '')");
      assert(runIn("lists.range(2)", checking) == "1:1: undeclared reference to 'lists' (in container ''); 1:6: undeclared reference to 'range' (in container '')");
      assert(runIn("lists.range(2)", extensionsEnv(["lists"], new CelDeclarations([], []))) == "[0, 1]");
      assert(runIn("regex.extract('a', 'a')", none) == "error(undeclared reference to 'regex' (in container ''))");
      assert(runIn("regex.extract('a', 'a')", extensionsEnv(["regex"])) == "optional.of(\"a\")");
      assert(runIn("1", extensionsEnv(["net"])) == "declaration error: unknown extension 'net'");
      assert(runIn("ip('::1')", none) == "error(unbound function 'ip')");
      assert(runIn("net.IP", none) == "error(undeclared reference to 'net' (in container ''))");
      assert(runIn("type(ip('::1')) == net.IP", extensionsEnv(["network"])) == "true");
      assert(runIn("cel.block([1], cel.index(0))", extensionsEnv(["bindings"])) == "error(undeclared reference to 'cel' (in container ''))");
    }

A timestamp accessor's two overloads, in UTC and with a time zone
(`id_with_tz`, but for cel-go's `timestamp_to_seconds_tz`), and with
a duration's too.

    let timestampParts(id: String): List<CelOverload> {
      let zoned = if (id == "timestamp_to_seconds") { "timestamp_to_seconds_tz" } else { "${id}_with_tz" };
      [member(id, [tTimestamp], tInt), member(zoned, [tTimestamp, tString], tInt)]
    }

    let timeParts(id: String, durationId: String): List<CelOverload> {
      let out = timestampParts(id).toListBuilder();
      out.add(member(durationId, [tDuration], tInt));
      out.toList()
    }

Type names are variables whose values are types: `int` is the
`type(int)` value. `list` and `map` are any list's and map's.

    let standardVariables: List<CelVariable> = [
      new CelVariable("bool", CelTypeSpec.typeOf(tBool)),
      new CelVariable("bytes", CelTypeSpec.typeOf(tBytes)),
      new CelVariable("double", CelTypeSpec.typeOf(tDouble)),
      new CelVariable("int", CelTypeSpec.typeOf(tInt)),
      new CelVariable("list", CelTypeSpec.typeOf(CelTypeSpec.listOf(tDyn))),
      new CelVariable("map", CelTypeSpec.typeOf(CelTypeSpec.mapOf(tDyn, tDyn))),
      new CelVariable("null_type", CelTypeSpec.typeOf(CelTypeSpec.nullType)),
      new CelVariable("string", CelTypeSpec.typeOf(tString)),
      new CelVariable("type", CelTypeSpec.typeOf(CelTypeSpec.typeType)),
      new CelVariable("uint", CelTypeSpec.typeOf(tUint)),
      new CelVariable("google.protobuf.Timestamp", CelTypeSpec.typeOf(tTimestamp)),
      new CelVariable("google.protobuf.Duration", CelTypeSpec.typeOf(tDuration)),
      new CelVariable("optional_type", CelTypeSpec.typeOf(CelTypeSpec.optionalOf(tDyn))),
    ];
