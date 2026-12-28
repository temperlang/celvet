# Kubernetes' lists library

Kubernetes' `kubernetes.lists` (`library.Lists()`, version 1, from
`k8s.io/apiserver/pkg/cel/library/lists.go`): functions on lists of
items that order or compare. (Translated from Kubernetes, Apache-2.0,
Copyright The Kubernetes Authors; see NOTICE.)

- `l.isSorted()` is whether no item is greater than the next.
- `l.sum()` adds the items, which are `int`, `uint`, `double`, or
  `duration`: `[1, 3].sum()` is `4`, and an empty list's sum is `0`.
- `l.min()` and `l.max()` are the least and greatest items, and an
  error for an empty list.
- `l.indexOf(x)` and `l.lastIndexOf(x)` are the first and last
  positions of an item equal to `x`, by CEL's `==`, or -1; with the
  strings extension, they still find text in strings.
- `l.includes(x)` is whether an item of `l` equals `x`, and for any
  `l` that isn't a list, whether `l` equals `x`.

Items that order are `int`, `uint`, `double`, `bool`, `string`,
`bytes`, `duration`, and `timestamp`, as the declarations say. As in
Kubernetes, which overload runs is the first item's type's, so `[1.0,
2.0].sum()` is `3.0` even when the list is `dyn`; numbers of other
types compare by value, as Kubernetes compares them; and two items
that don't compare (`dyn([1, 'a']).min()`) don't count, which leaves
the first.

Unlike Kubernetes, an empty list's sum is always the `int` `0`, since
an empty list has no item to say its type: Kubernetes gives a checked
`list(duration)`'s as `duration('0s')`, and `list(uint)`'s and
`list(double)`'s as `0u` and `0.0`, which equal `0` anyway.

## The extension

An [extension object](extensions.temper.md), which
`kubernetesListsExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesListsExtension(): CelExtension { new K8sListsExtension() }

    class K8sListsExtension extends Extension {
      public get name(): String { "kubernetes.lists" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sListsFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sListsCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sListsFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sListsCost(args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { k8sListsEstimate(name, args) }
    }

## Functions

`withStrings` is whether `indexOf` and `lastIndexOf` are also the
strings extension's.

    let k8sListsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnIncludes) {
        if (n != 2) { return noOverload(name, args); }
        let b = args[1];
        return when (a) {
          is CelList -> celBool(hasItem(a.items, b));
          else -> celBool(celEquals(a, b));
        };
      }
      if (!(a is CelList)) { return noOverload(name, args); }
      let items = (a as CelList orelse panic()).items;
      if (n == 2) {
        let b = args[1];
        return when (code) {
          fnListIndexOf -> new CelInt(firstIndex(items, b).toInt64());
          fnListLastIndexOf -> new CelInt(lastIndex(items, b).toInt64());
          else -> noOverload(name, args);
        };
      }
      if (n != 1) { return noOverload(name, args); }
      if (items.isEmpty) {
        return when (code) {
          fnIsSorted -> celTrue;
          fnSum -> new CelInt(0i64);
          fnMin -> new CelError("min called on empty list");
          fnMax -> new CelError("max called on empty list");
          else -> noOverload(name, args);
        };
      }
      let first = items[0];
      if (code == fnSum) { return sum(name, args, items); }
      if (!isOneOf(typeName(first), sortableTypes)) { return noOverload(name, args); }
      var kept = first;
      for (var i = 1; i < items.length; i += 1) {
        let next = items[i];
        if (!isOneOf(typeName(next), sortableTypes)) { return noOverload(name, [next]); }
        if (code == fnIsSorted) {
          if (orderOf(items[i - 1], next) == 1) { return celFalse; }
        } else if (code == fnMin) {
          if (orderOf(kept, next) == 1) { kept = next; }
        } else if (code == fnMax) {
          if (orderOf(kept, next) == -1) { kept = next; }
        } else {
          return noOverload(name, args);
        }
      }
      if (code == fnIsSorted) { celTrue } else { kept }
    }

The sum, from the zero of the first item's type.

    let sum(name: String, args: List<CelValue>, items: List<CelValue>): CelValue {
      var total: CelValue = when (items[0]) {
        is CelInt -> new CelInt(0i64);
        is CelUint -> new CelUint(0i64);
        is CelDouble -> new CelDouble(0.0);
        is CelDuration -> new CelDuration(0i64, 0);
        else -> return noOverload(name, args);
      };
      for (let item of items) {
        total = add(total, item);
        if (total is CelError) { return total; }
      }
      total
    }

    let firstIndex(items: List<CelValue>, x: CelValue): Int {
      for (var i = 0; i < items.length; i += 1) {
        if (celEquals(items[i], x)) { return i; }
      }
      -1
    }

    let lastIndex(items: List<CelValue>, x: CelValue): Int {
      for (var i = items.length - 1; i >= 0; i -= 1) {
        if (celEquals(items[i], x)) { return i; }
      }
      -1
    }

The codes of the library's functions, from fnIsSorted to
fnListLastIndexOf, which the [planner](plan.temper.md) looks up by
name. With the strings extension too, a string's `indexOf` and
`lastIndexOf` are the strings extension's, as
[shared names](extensions.temper.md#shared-names) go.

    let fnIsSorted = 900;
    let fnSum = 901;
    let fnMin = 902;
    let fnMax = 903;
    let fnIncludes = 904;
    let fnListIndexOf = 905;
    let fnListLastIndexOf = 906;

    let addK8sListsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("isSorted", fnIsSorted);
      codes.set("sum", fnSum);
      codes.set("min", fnMin);
      codes.set("max", fnMax);
      codes.set("includes", fnIncludes);
      codes.set("indexOf", fnListIndexOf);
      codes.set("lastIndexOf", fnListLastIndexOf);
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids:
an overload of `isSorted`, `min`, and `max` for each type that orders,
and of `sum` for each that adds.

    let k8sListsFunctions(): List<CelFunction> {
      [
        fun("isSorted", sortableSpecs().map { (t: CelTypeSpec): CelOverload =>
          member("list_${t.name}_is_sorted_bool", [CelTypeSpec.listOf(t)], tBool)
        }),
        fun("sum", [tInt, tUint, tDouble, tDuration].map { (t: CelTypeSpec): CelOverload =>
          member("list_${specName(t)}_sum_${specName(t)}", [CelTypeSpec.listOf(t)], t)
        }),
        fun("max", sortableSpecs().map { (t: CelTypeSpec): CelOverload =>
          member("list_${specName(t)}_max_${specName(t)}", [CelTypeSpec.listOf(t)], t)
        }),
        fun("min", sortableSpecs().map { (t: CelTypeSpec): CelOverload =>
          member("list_${specName(t)}_min_${specName(t)}", [CelTypeSpec.listOf(t)], t)
        }),
        fun("indexOf", [member("list_a_index_of_int", [listOfA, tA], tInt)]),
        fun("lastIndexOf", [member("list_a_last_index_of_int", [listOfA, tA], tInt)]),
        fun("includes", [member("list_includes_dyn_dyn", [tDyn, tDyn], tBool)]),
      ]
    }

Kubernetes' names for the types in overload ids.

    let specName(t: CelTypeSpec): String {
      when (t.name) {
        durationTypeName -> "duration";
        timestampTypeName -> "timestamp";
        else -> t.name;
      }
    }

## Costs

Kubernetes': each call costs a traversal of its receiver, by
`traversalCost` below, so a list of numbers costs its length. Its
estimate is the list's size times the cost of an item, 1, plus a
tenth of its size, rounded up, for strings and bytes. A string's
`indexOf` and `lastIndexOf` cost a tenth of its size, as Kubernetes
prices them in place of cel-go, and so does any `includes` that isn't
on a list. Unlike cel-go's, a string's traversal is its length in
UTF-8 bytes, rounded down.

    let k8sListsCost(args: List<CelValue>): Int {
      if (args.isEmpty) { 1 } else { traversalCost(args[0]) }
    }

    let traversalCost(v: CelValue): Int {
      when (v) {
        is CelString -> (utf8Size(v.value) / 10);
        is CelBytes -> v.bytes.length / 10;
        is CelList -> do {
          var cost = 0;
          for (let item of v.items) { cost = saturatedSum(cost, traversalCost(item)); }
          cost
        }
        is CelMap -> do {
          var cost = 0;
          for (var i = 0; i < v.keys.length; i += 1) {
            cost = saturatedSum(cost, saturatedSum(traversalCost(v.keys[i]), traversalCost(v.values[i])));
          }
          cost
        }
        else -> 1;
      }
    }

    let saturatedSum(a: Int, b: Int): Int { saturate(a.toFloat64() + b.toFloat64()).toInt32Unsafe() }

    let utf8Size(s: String): Int {
      var n = 0;
      s.forEach { (c: Int): Void => n += utf8Length(c); };
      n
    }

The estimate of a call of `name`, or null for a function that isn't
the library's; a string's `indexOf` and `lastIndexOf` are priced here
too, in place of the strings extension.

    let k8sListsEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.isEmpty || !isOneOf(name, ["isSorted", "sum", "min", "max", "indexOf", "lastIndexOf", "includes"])) { return null; }
      let t = args[0];
      let itemType = elementType(t.type, 0);
      let isList = isKnown(t.type, ["list"]);
      let one = fixedCost(1.0);
      let item = if (!isList) {
        one
      } else if (isKnown(itemType, textNames) || itemType == null || isDynType(itemType as CelTypeSpec orelse panic())) {
        let size = itemOf(t, 0, 0.0, 0.0);
        let text = new CostRange(1.0 + factorFloat(size.minSize, traversalFactor), plusCost(1.0, factorFloat(size.maxSize, traversalFactor)));
        if (isKnown(itemType, textNames)) { text } else { either(one, text) }
      } else {
        one
      };
      let cost = if (isList || name == "includes") {
        new CostRange(timesCost(t.minSize, item.min), timesCost(t.maxSize, item.max))
      } else {
        new CostRange(factorFloat(t.minSize, traversalFactor), factorFloat(t.maxSize, traversalFactor))
      };
      when (name) {
        "isSorted", "includes" -> sizedEstimate(cost, tBool);
        "indexOf", "lastIndexOf" -> sizedEstimate(cost, tInt);
        else -> do {
          let picked = itemOf(t, 0, cost.min, cost.max);
          new Estimate(cost.min, cost.max, picked.minSize, picked.maxSize, picked.type)
        }
      }
    }

## Tests

Kubernetes' own cases, from `TestValidationExpressions`' "stdlib list
functions" in `k8s.io/apiextensions-apiserver/pkg/apiserver/schema/cel/validation_test.go`,
with its variables as literals.

    let k8sRun(source: String): String { runIn(source, extensionsEnv(["kubernetes"])) }

    test("kubernetes list functions") {
      let ints = "[1, 2, 2, 3]";
      for (let check of [
        "${ints}.sum() == 8", "${ints}.min() == 1", "${ints}.max() == 3", "[].sum() == 0", "${ints}.isSorted()",
        "[2, 1].isSorted() == false", "${ints}.indexOf(2) == 1", "${ints}.lastIndexOf(2) == 2",
        "${ints}.indexOf(10) == -1", "${ints}.lastIndexOf(10) == -1",
        "[1.0, 2.0, 2.0, 3.0].sum() == 8.0", "[1.0, 2.0, 2.0, 3.0].min() == 1.0", "[1.0, 2.0, 2.0, 3.0].max() == 3.0",
        "[2.0, 1.0].isSorted() == false", "[1.0, 2.0, 2.0, 3.0].indexOf(2.0) == 1",
        "[duration('1s'), duration('1m'), duration('1m'), duration('1h')].sum() == duration('1h2m1s')",
        "[duration('1s'), duration('1m'), duration('1h')].min() == duration('1s')",
        "[duration('1s'), duration('1m'), duration('1h')].max() == duration('1h')",
        "[duration('1m'), duration('1s')].isSorted() == false",
        "[duration('1s'), duration('1m'), duration('1m')].lastIndexOf(duration('1m')) == 2",
        "['a', 'b', 'b', 'c'].min() == 'a'", "['a', 'b', 'b', 'c'].max() == 'c'", "['a', 'b', 'b', 'c'].isSorted()",
        "['b', 'a'].isSorted() == false", "['a', 'b', 'b', 'c'].indexOf('b') == 1", "['a', 'b', 'b', 'c'].lastIndexOf('x') == -1",
        "[timestamp('2000-01-01T00:00:00Z'), timestamp('2010-01-01T00:00:00Z')].max() == timestamp('2010-01-01T00:00:00.000Z')",
        "[[1], [2]].indexOf([1]) == 0", "[{'a': 1}, {'b': 2}].lastIndexOf({'b': 2}) == 1",
        "([0] + []).min() == 0", "dyn([]).sum() == 0", "dyn([1, 2]).sum() == 3", "dyn([1.0, 2.0]).sum() == 3.0",
        "[1, 2, 3].includes(2)", "![1, 2, 3].includes(4)", "'model-a'.includes('model-a')", "!'model-a'.includes('model-b')",
        "[1].isSorted() && [].isSorted() && [false, true].isSorted()",
      ]) {
        assert(k8sRun(check) == "true") { check };
      }
      assert(k8sRun("[].min()") == "error(min called on empty list)");
      assert(k8sRun("[].max()") == "error(max called on empty list)");
      assert(k8sRun("[[1], [2]].min()") == "error(found no matching overload for 'min' applied to '(list)')");
      assert(k8sRun("[1, 2u].sum()") == "error(found no matching overload for '_+_' applied to '(int, uint)')");
      assert(k8sRun("[9223372036854775807, 1].sum()") == "error(integer overflow)");
      assert(k8sRun("'abcb'.indexOf('b') == 1 && 'abcb'.lastIndexOf('b') == 3") == "true");
      assert(k8sRun("dyn([1, 'a']).min()") == "1");
      assert(k8sRun("[1, 2.5, 2u].max()") == "2.5");
      assert(runIn("'ab'.indexOf('b')", extensionsEnv(["kubernetes.lists"])) == "error(found no matching overload for 'indexOf' applied to '(string, string)')");
      assert(runIn("[1, 2].indexOf(2)", extensionsEnv(["kubernetes.lists"])) == "1");
    }

Checked, as Kubernetes declares them: `sum` takes numbers and
durations, the rest any type that orders.

    test("kubernetes list declarations") {
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([], []));
      let check(source: String): String { checked(source, env) };
      assert(check("[1, 2].sum()") == "int");
      assert(check("[duration('1s')].sum()") == "google.protobuf.Duration");
      assert(check("['a'].max()") == "string");
      assert(check("[1].indexOf(1) + 'a'.indexOf('a')") == "int");
      assert(check("['a', 'b'].sum()") == "1:11: found no matching overload for 'sum' applied to 'list(string).()'");
      assert(check("[[1], [2]].min()") == "1:11: found no matching overload for 'min' applied to 'list(list(int)).()'");
      assert(check("[{'a': 1}, {'b': 2}].max()") == "1:21: found no matching overload for 'max' applied to 'list(map(string, int)).()'");
      assert(check("1.includes(1)") == "bool");
    }

Kubernetes' cost cases (`TestListsCost`, `TestIndexOfCost`, and
`TestIncludesCost` in `library/cost_test.go`), each an estimate and
what it costs: a literal list of 5 costs 10, and the call 5.

    test("kubernetes list costs") {
      let strings = "['012345678901', '012345678901', '012345678901', '012345678901', '012345678901']";
      let uints = "[uint(1), uint(2), uint(3), uint(4), uint(5)]";
      let durations = "[duration('1s'), duration('2s'), duration('3s'), duration('4s'), duration('5s')]";
      for (let call of [".sum()", ".isSorted()", ".max()", ".min()"]) {
        assert(k8sCosts("[1, 2, 3, 4, 5]${call}") == "15..15 15");
        assert(k8sCosts("${uints}${call}") == "20..20 20");
        assert(k8sCosts("[1.0, 2.0, 3.0, 4.0, 5.0]${call}") == "15..15 15");
        assert(k8sCosts("${durations}${call}") == "20..20 20");
      }
      for (let call of [".isSorted()", ".max()", ".min()"]) {
        assert(k8sCosts("[false, true, false, true, false]${call}") == "15..15 15");
        assert(k8sCosts("${strings}${call}") == "15..25 15");
      }
      for (let call of [".indexOf", ".lastIndexOf", ".includes"]) {
        assert(k8sCosts("[1, 2, 3, 4, 5]${call}(3)") == "15..15 15");
        assert(k8sCosts("${uints}${call}(uint(3))") == "21..21 21");
        assert(k8sCosts("${strings}${call}('x')") == "15..25 15");
        assert(k8sCosts("${durations}${call}(duration('3s'))") == "21..21 21");
      }
      let long = "'01234567890123456789012345678901234567890123456789'";
      assert(k8sCosts("${long}.indexOf('123')") == "5..5 5");
      assert(k8sCosts("${long}.lastIndexOf('123')") == "5..5 5");
      assert(k8sCosts("${long}.includes('123')") == "50..50 5");
    }

The estimate and the actual cost of `source` in Kubernetes'
environment, unchecked.

    let k8sCosts(source: String): String {
      let k8s = extensionsEnv(["kubernetes"]);
      let program = CelProgram.compile(source, k8s) orelse panic();
      "${program.estimateCost().toString()} ${leastLimit(source, k8s).toString()}"
    }
