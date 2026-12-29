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
of the [extension objects](extensions.temper.md) an environment
brings in, in its `extensions`: none by default, as in a plain cel-go
environment. Each extension keeps its declarations, codes,
implementations, and costs in a file of its own:
[strings](ext-strings.temper.md), [math](ext-math.temper.md),
[lists](ext-lists.temper.md), [sets](ext-sets.temper.md),
[encoders](ext-encoders.temper.md),
[bindings](ext-bindings.temper.md), two-variable
[comprehensions](ext-comprehensions.temper.md),
[regex](ext-regex.temper.md), [block](ext-block.temper.md),
[network](ext-network.temper.md), and
[Kubernetes'](ext-k8s.temper.md) libraries. An extension's functions,
macros, and type names are unknown without it, to the checker and
when unchecked programs run, as in cel-go.

`Builtins` are what an environment's extensions make of it: the
extensions, each once, the functions' declarations, their overloads by
name, the overloads' ids, the functions' codes, for the
[planner](plan.temper.md), the extension each function is from, if
not the standard library, and the types whose names are type values,
beyond the standard library's.

    class Builtins(
      public extensions: List<Extension>,
      /** Those with macros. */
      public macros: List<Extension>,
      /** Those that estimate, in order: Kubernetes' first. */
      public estimators: List<Extension>,
      public functions: List<CelFunction>,
      public overloads: Map<String, List<CelOverload>>,
      public ids: Map<String, Boolean>,
      public codes: Map<String, Int>,
      public types: List<CelTypeSpec>,
      public owners: Map<String, Extension>,
      /** Whether `has()` costs nothing beyond its operand, as in Kubernetes. */
      public freePresenceTests: Boolean,
      /** The size of what isn't a declared variable's part, if not its type's. */
      public unpathedSize: Float64?,
      /** Whether estimates follow cel-go's cost model version 0, as Kubernetes'. */
      public legacyCostModel: Boolean,
      /** Whether constants cost nothing as they run, as in Kubernetes' CRD rules. */
      public freeConstants: Boolean,
    ) {

Whether `name` is a function's, the standard library's or an
extension's.

      public isFunction(name: String): Boolean { codes.has(name) }

Whether a name no variable has is a type's.

      public isType(name: String): Boolean {
        if (isTypeName(name)) { return true; }
        for (let t of types) {
          if (t.name == name) { return true; }
        }
        false
      }

The extension making the messages of `name`'s type, a message
literal's, resolved in `container` as variables' names are, or null.

      public messageOwner(name: String, container: String): MessageOwner? {
        if (startsWithText(name, ".")) { return ownerOf(withoutDot(name)); }
        var prefix = container;
        while (prefix != "") {
          let found = ownerOf("${prefix}.${name}");
          if (found != null) { return found; }
          prefix = parentName(prefix);
        }
        ownerOf(name)
      }

      private ownerOf(name: String): MessageOwner? {
        for (let e of extensions) {
          let t = e.messageType(name);
          if (t != null) { return new MessageOwner(name, t, e); }
        }
        null
      }
    }

A message type's full name, type, and extension.

    class MessageOwner(public name: String, public type: CelTypeSpec, public extension: Extension) {}

    let builtinsFor(chosen: List<CelExtension>, celGoCompatible: Boolean): Builtins {
      let extensions = new ListBuilder<Extension>();
      var celGo = celGoCompatible;
      for (let c of chosen) {
        let e = extensionOf(c);
        var again = false;
        for (let earlier of extensions.toList()) {
          if (earlier.name == e.name) { again = true; }
        }
        if (!again) {
          extensions.add(e);
          if (e.celGoCompatible) { celGo = true; }
        }
      }
      let functions = new ListBuilder<CelFunction>();
      functions.addAll(standardFunctions);
      let codes = new MapBuilder<String, Int>();
      addStandardCodes(codes);
      if (celGo) { addCelGoCodes(codes); }
      let types = new ListBuilder<CelTypeSpec>();
      // Each name's sources, the standard library's (null) first.
      let sources = new MapBuilder<String, ListBuilder<Extension?>>();
      let sourceCodes = new MapBuilder<String, ListBuilder<Int>>();
      let sourceOverloads = new MapBuilder<String, ListBuilder<List<CelOverload>>>();
      for (let f of standardFunctions) {
        sources.set(f.name, sourceList(null));
        sourceCodes.set(f.name, [codes.getOr(f.name, fnNone)].toListBuilder());
        sourceOverloads.set(f.name, [f.overloads].toListBuilder());
      }
      for (let e of extensions.toList()) {
        let own = new MapBuilder<String, Int>();
        e.addCodes(own);
        for (let f of e.functions()) {
          functions.add(f);
          let code = own.getOr(f.name, fnNone);
          let known = sources.getOr(f.name, null);
          if (known == null) {
            sources.set(f.name, sourceList(e));
            sourceCodes.set(f.name, [code].toListBuilder());
            sourceOverloads.set(f.name, [f.overloads].toListBuilder());
          } else {
            known.add(e);
            (sourceCodes.get(f.name) orelse panic()).add(code);
            (sourceOverloads.get(f.name) orelse panic()).add(f.overloads);
          }
        }
        types.addAll(e.types());
      }
      for (let e of extensions.toList()) {
        let own = new MapBuilder<String, Int>();
        e.addCodes(own);
        for (let name of e.pricedFunctions()) {
          let known = sources.getOr(name, null);
          if (known != null) {
            known.add(e);
            (sourceCodes.get(name) orelse panic()).add(own.getOr(name, fnNone));
            (sourceOverloads.get(name) orelse panic()).add([]);
          }
        }
      }
      let owners = new MapBuilder<String, Extension>();
      for (let entry of sources.toList()) {
        let name = entry.key;
        let from = entry.value.toList();
        let fromCodes = (sourceCodes.get(name) orelse panic()).toList();
        if (from.length == 1) {
          let only = from[0];
          if (only != null) {
            owners.set(name, only);
            codes.set(name, fromCodes[0]);
          }
        } else {
          let overloads = (sourceOverloads.get(name) orelse panic()).toList();
          owners.set(name, sharedFunction(from, fromCodes, overloads));
          codes.set(name, fnNone);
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
      let all = extensions.toList();
      let macros = all.filter { (e: Extension): Boolean => e.hasMacros };
      let estimators = all.filter { (e: Extension): Boolean => e.estimatesFirst }.toListBuilder();
      estimators.addAll(all.filter { (e: Extension): Boolean => !e.estimatesFirst });
      let freePresence = !all.filter { (e: Extension): Boolean => e.freePresenceTests }.isEmpty;
      let legacyCostModel = !all.filter { (e: Extension): Boolean => e.legacyCostModel }.isEmpty;
      let freeConstants = !all.filter { (e: Extension): Boolean => e.freeConstants }.isEmpty;
      var unpathedSize: Float64? = null;
      for (let e of all) {
        if (unpathedSize == null) { unpathedSize = e.unpathedSize; }
      }
      new Builtins(
        all, macros, estimators.toList(), functions.toList(), overloads.toMap(), ids.toMap(), codes.toMap(), types.toList(), owners.toMap(),
        freePresence, unpathedSize, legacyCostModel, freeConstants,
      )
    }

    let sourceList(e: Extension?): ListBuilder<Extension?> {
      let out = new ListBuilder<Extension?>();
      out.add(e);
      out
    }

The standard library's alone, the default, made once.

    let standardBuiltins: Builtins = doPure { builtinsFor([], false) };

    let builtinsOf(env: CelEnv): Builtins {
      if (env.extensions.isEmpty && !env.celGoCompatible) { standardBuiltins } else { builtinsFor(env.extensions, env.celGoCompatible) }
    }

An environment with only the extensions `names` names.

    let extensionsEnv(names: List<String>, declarations: CelDeclarations? = null): CelEnv {
      { extensions: extensionsNamed(names) orelse panic(), declarations }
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
      let only(e: CelExtension): CelEnv { { extensions: [e] } }
      let strings = only(stringsExtension());
      assert(runIn("'ab'.reverse()", strings) == "\"ba\"");
      assert(runIn("[1, 2].reverse()", strings) == "error(found no matching overload for 'reverse' applied to '(list)')");
      assert(runIn("[1, 2].reverse()", only(listsExtension())) == "[2, 1]");
      assert(runIn("'ab'.reverse()", only(listsExtension())) == "error(found no matching overload for 'reverse' applied to '(string)')");
      let none: CelEnv = {};
      assert(runIn("'a'.charAt(0)", none) == "error(unbound function 'charAt')");
      assert(runIn("sets.contains([1], [1])", none) == "error(undeclared reference to 'sets' (in container ''))");
      assert(runIn("base64.encode(b'a')", none) == "error(undeclared reference to 'base64' (in container ''))");
      assert(runIn("math.greatest(1, 2)", none) == "error(undeclared reference to 'math' (in container ''))");
      assert(runIn("cel.bind(x, 1, x)", none) == "error(undeclared reference to 'cel' (in container ''))");
      assert(runIn("[1].sortBy(x, x)", none) == "error(undeclared reference to 'x' (in container ''))");
      assert(runIn("size([1]) + optional.of(1).value()", none) == "2");
      let checking: CelEnv = { declarations: new CelDeclarations([], []) };
      assert(runIn("'a'.charAt(0)", checking) == "1:4: undeclared reference to 'charAt' (in container '')");
      assert(runIn("lists.range(2)", checking) == "1:1: undeclared reference to 'lists' (in container ''); 1:6: undeclared reference to 'range' (in container '')");
      assert(runIn("lists.range(2)", { extensions: [listsExtension()], declarations: new CelDeclarations([], []) }) == "[0, 1]");
      assert(runIn("regex.extract('a', 'a')", none) == "error(undeclared reference to 'regex' (in container ''))");
      assert(runIn("regex.extract('a', 'a')", only(regexExtension())) == "optional.of(\"a\")");
      assert(runIn("ip('::1')", none) == "error(unbound function 'ip')");
      assert(runIn("net.IP", none) == "error(undeclared reference to 'net' (in container ''))");
      assert(runIn("type(ip('::1')) == net.IP", only(networkExtension())) == "true");
      assert(runIn("cel.block([1], cel.index(0))", only(bindingsExtension())) == "error(undeclared reference to 'cel' (in container ''))");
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
