# The lists extension

cel-go's lists extension (`ext.Lists()`, which Kubernetes enables), at
the version CEL's conformance suite expects (version 3): functions on
lists, and `lists.range`. Positions count from 0.

- `l.slice(i, j)` is the items from `i` up to `j`; a negative
  position, `i` past `j`, or `j` past the end is an error.
- `l.flatten()` flattens one level of lists in `l`, and
  `l.flatten(n)` `n` levels (none for 0; a negative `n` is an error).
- `l.distinct()` keeps the first of each run of equal items, by CEL's
  `==`, so `[1, 1.0, 1u].distinct()` is `[1]`.
- `l.reverse()` is `l` backwards (and with the strings extension,
  `s.reverse()` still reverses a string).
- `lists.range(n)` is `[0, 1, ..., n - 1]`, for `n` from 0 to
  1,000,000, cel-go's default limit.
- `l.sort()` sorts items of one type that orders, `int`, `uint`,
  `double`, `bool`, `string`, `bytes`, `duration`, or `timestamp`;
  and `l.sortBy(x, key)`, a macro, sorts `l` by `key` of each item `x`,
  whose keys must be so too. Items of another type, or of two types,
  are an error, as in cel-go. Unlike cel-go, the sort is stable, so
  equal keys keep their order on every backend, and a NaN key is an
  error, where cel-go's order is then unspecified.

`sortBy` expands as in cel-go: `l.sortBy(x, key)` binds `l` to a name
no expression can write, then calls the internal
`@sortByAssociatedKeys` with the list of keys, `l.map(x, key)`. Its
target must be a list, a name, a selection, a call, or a
comprehension. With `macros: false`, `sortBy` is an unknown function.

Left out: version 5's `hasOnly`, `hasAny`, `hasAll`, and `hasExactly`,
which the suite doesn't test, and cel-go's option to change
`lists.range`'s limit.

## Functions

`args` are never errors, as for every standard function; a receiver
comes first.

    let listsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      let n = args.length;
      if (n == 0) { return noOverload(name, args); }
      let a = args[0];
      if (code == fnListsRange) {
        return if (n == 1 && a is CelInt) { listsRange(a.value) } else { noOverload(name, args) };
      }
      if (!(a is CelList)) { return noOverload(name, args); }
      let items = (a as CelList orelse panic()).items;
      if (n == 1) {
        return when (code) {
          fnListReverse -> reverseList(items);
          fnDistinct -> distinct(items);
          fnSort -> sortByKeys(a, items);
          fnFlatten -> flattened(items, 1i64);
          else -> noOverload(name, args);
        };
      }
      let b = args[1];
      if (n == 2) {
        return when (code) {
          fnFlatten -> if (b is CelInt) { flattened(items, b.value) } else { noOverload(name, args) };
          fnSortByKeys -> if (b is CelList) { sortByKeys(a, b.items) } else { noOverload(name, args) };
          else -> noOverload(name, args);
        };
      }
      let c = args[2];
      if (n == 3 && code == fnListSlice && b is CelInt && c is CelInt) { return slice(items, b.value, c.value); }
      noOverload(name, args)
    }

The codes of the extension's functions, from fnListSlice to
fnDistinct, which the [planner](plan.temper.md) looks up by name.

    let fnListSlice = 300;
    let fnFlatten = 301;
    let fnSort = 302;
    let fnSortByKeys = 303;
    let fnListsRange = 304;
    let fnListReverse = 305;
    let fnDistinct = 306;

    let addListsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("slice", fnListSlice);
      codes.set("flatten", fnFlatten);
      codes.set("sort", fnSort);
      codes.set("@sortByAssociatedKeys", fnSortByKeys);
      codes.set("lists.range", fnListsRange);
      codes.set("reverse", fnListReverse);
      codes.set("distinct", fnDistinct);
    }

### Slicing, flattening, and the rest

Errors are worded as cel-go words them.

    let slice(items: List<CelValue>, start: Int64, end: Int64): CelValue {
      let where = "cannot slice(${start.toString()}, ${end.toString()})";
      if (start < 0i64 || end < 0i64) { return new CelError("${where}, negative indexes not supported"); }
      if (start > end) { return new CelError("${where}, start index must be less than or equal to end index"); }
      if (end > items.length.toInt64()) { return new CelError("${where}, list is length ${items.length.toString()}"); }
      new CelList(items.slice(start.toInt32Unsafe(), end.toInt32Unsafe()))
    }

    let flattened(items: List<CelValue>, depth: Int64): CelValue {
      if (depth < 0i64) { return new CelError("level must be non-negative"); }
      let out = new ListBuilder<CelValue>();
      flattenInto(out, items, depth);
      new CelList(out.toList())
    }

    let flattenInto(out: ListBuilder<CelValue>, items: List<CelValue>, depth: Int64): Void {
      for (let item of items) {
        if (depth > 0i64 && item is CelList) {
          flattenInto(out, (item as CelList orelse panic()).items, depth - 1i64);
        } else {
          out.add(item);
        }
      }
    }

    let distinct(items: List<CelValue>): CelValue {
      let out = new ListBuilder<CelValue>();
      for (let item of items) {
        var seen = false;
        for (let kept of out.toList()) {
          if (celEquals(item, kept)) {
            seen = true;
            break;
          }
        }
        if (!seen) { out.add(item); }
      }
      new CelList(out.toList())
    }

    let reverseList(items: List<CelValue>): CelValue {
      let out = new ListBuilder<CelValue>();
      for (var i = items.length - 1; i >= 0; i -= 1) { out.add(items[i]); }
      new CelList(out.toList())
    }

    let maxRange = 1_000_000i64;

    let listsRange(n: Int64): CelValue {
      if (n < 0i64) { return new CelError("lists.range: size must be non-negative, got ${n.toString()}"); }
      if (n > maxRange) { return new CelError("lists.range: size ${n.toString()} exceeds maximum allowed (${maxRange.toString()})"); }
      let out = new ListBuilder<CelValue>();
      for (var i = 0i64; i < n; i += 1i64) { out.add(new CelInt(i)); }
      new CelList(out.toList())
    }

### Sorting

`list`'s items sorted by `keys`, one for each, which must be of one
type that orders, and not NaN; `sort` is a list sorted by itself.
Temper's `==` treats NaN as equal to itself, in every language, so
`k.value == NaN` finds a NaN key (the tests check it, first and later).

    let sortableTypes = ["int", "uint", "double", "bool", "string", "bytes", durationTypeName, timestampTypeName];

    let sortByKeys(list: CelValue, keys: List<CelValue>): CelValue {
      let items = (list as CelList orelse panic()).items;
      if (items.length != keys.length) {
        return new CelError("@sortByAssociatedKeys() expected a list of the same size as the associated keys list, but got ${items.length.toString()} and ${keys.length.toString()} elements respectively");
      }
      if (items.isEmpty) { return list; }
      let type = typeName(keys[0]);
      if (!isOneOf(type, sortableTypes)) { return new CelError("list elements must be comparable"); }
      for (let k of keys) {
        if (typeName(k) != type) { return new CelError("list elements must have the same type"); }
        if (k is CelDouble && k.value == NaN) { return new CelError("NaN values cannot be ordered"); }
      }
      let order = new ListBuilder<Int>();
      for (var i = 0; i < keys.length; i += 1) { order.add(i); }
      let sorted = order.toList().sorted { (i: Int, j: Int): Int => orderOf(keys[i], keys[j]) };
      new CelList(sorted.map { (i: Int): CelValue => items[i] })
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.
`sort` and `@sortByAssociatedKeys` have an overload for each type
that orders.

    let listsFunctions(): List<CelFunction> {
      [
        fun("slice", [member("list_slice", [listOfA, tInt, tInt], listOfA)]),
        fun("flatten", [
          member("list_flatten", [CelTypeSpec.listOf(listOfA)], listOfA),
          member("list_flatten_int", [CelTypeSpec.listOf(tDyn), tInt], CelTypeSpec.listOf(tDyn)),
        ]),
        fun("sort", sortableSpecs().map { (t: CelTypeSpec): CelOverload =>
          member("list_${t.name}_sort", [CelTypeSpec.listOf(t)], CelTypeSpec.listOf(t))
        }),
        fun("@sortByAssociatedKeys", sortableSpecs().map { (t: CelTypeSpec): CelOverload =>
          member("list_${t.name}_sortByAssociatedKeys", [listOfA, CelTypeSpec.listOf(t)], listOfA)
        }),
        fun("lists.range", [ov("lists_range", [tInt], CelTypeSpec.listOf(tInt))]),
        fun("reverse", [member("list_reverse", [listOfA], listOfA)]),
        fun("distinct", [member("list_distinct", [listOfA], listOfA)]),
      ]
    }

    let sortableSpecs(): List<CelTypeSpec> { [tInt, tUint, tDouble, tBool, tDuration, tTimestamp, tString, tBytes] }

## The extension

An [extension object](extensions.temper.md), which `listsExtension()`
gives.

    export let listsExtension(): CelExtension { new ListsExtension() }

    class ListsExtension extends Extension {
      public get name(): String { "lists" }
      public functions(): List<CelFunction> { listsFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addListsCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { listsFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { listsCost(code, args, result) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { listsEstimate(name, args, literals) }
      public get hasMacros(): Boolean { true }

`l.sortBy(x, key)`, as cel-go expands it: `l` bound to a name no
expression can write, sorted by `l.map(x, key)`. The expansion is at
most five levels higher than its arguments.

      public macro(parser: MacroParser, offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr? throws CelSyntaxError {
        if (name != "sortBy" || args.length != 2) { return null; }
        let problem = sortByProblem(target);
        if (problem != null) { throw parser.failAt(problem, target.offset); }
        let input = new CelIdent(offset, sortByInput);
        let keys = try parser.receiverCall(offset, input, "map", args, below);
        try parser.rise(below + 5, offset);
        parser.bind(offset, sortByInput, target, new CelCall(offset, input, "@sortByAssociatedKeys", [keys]))
      }
    }

## The sortBy macro

Whether `sortBy`'s target is of a kind cel-go takes, or the syntax
error's message.

    let sortByProblem(target: CelExpr): String? {
      let fits = when (target) {
        is CelLiteral -> target.value is CelList;
        is CelMapExpr -> false;
        is CelStructExpr -> false;
        else -> true;
      };
      if (fits) { null } else { "sortBy can only be applied to a list, identifier, comprehension, call or select expression" }
    }

    let sortByInput = "@__sortBy_input__";

## Costs

cel-go's latest, in its default sizing: each call costs 1, plus 10
for the list it makes, plus its work. `slice`, `flatten`, `reverse`,
and `lists.range` work by the result's length; `distinct` by 2.1 times
the square of the list's; `sort` by 2 times the square of the list's
(2.1 for strings and bytes, which compare by traversing); and
`@sortByAssociatedKeys` the same by its keys. Each product is rounded
up once.

    let listsCost(code: Int, args: List<CelValue>, result: CelValue): Int {
      if (args.isEmpty) { return 1; }
      let a = args[0];
      let cost = when (code) {
        fnDistinct -> 11.0 + squareCost(sizeOf(a), 21.0);
        fnSort -> 11.0 + squareCost(sizeOf(a), compareFactor(a));
        fnSortByKeys -> if (args.length == 2) { 11.0 + squareCost(sizeOf(args[1]), compareFactor(args[1])) } else { 11.0 };
        else -> 11.0 + sizeOf(result);
      };
      saturate(cost).toInt32Unsafe()
    }

`n * n * tenths / 10`, rounded up exactly.

    let squareCost(n: Float64, tenths: Float64): Float64 { ceilFloat(saturate(n * n * tenths) / 10.0) }

Comparing a list's items costs 2.1 for strings and bytes, by the
first item, as cel-go's tracker has it, and 2 for the rest, in tenths.

    let compareFactor(list: CelValue): Float64 {
      if (!(list is CelList)) { return 20.0; }
      let items = (list as CelList orelse panic()).items;
      if (!items.isEmpty && (items[0] is CelString || items[0] is CelBytes)) { 21.0 } else { 20.0 }
    }

Estimates use the same model over the arguments' size ranges, with
the value of a literal argument where there is one (`literals`, the
target's first); null for a function that isn't the extension's, and
for a string's `reverse`.
`flatten` of anything but a literal is bounded only for a depth of 0
or 1, where cel-go also follows the levels' types; a `sort`'s items
of unknown type may be strings.

    let listsEstimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
      if (args.isEmpty) { return null; }
      let t = args[0];
      let item = minOf(t.itemMaxSize, unboundedFloat);
      when (name) {
        "slice" -> if (args.length == 3) {
          let start = literalInt(literals, 1);
          let end = literalInt(literals, 2);
          if (start != null && end != null && start >= 0 && end >= start) {
            let n = (end - start).toFloat64();
            new Estimate(11.0 + n, plusCost(11.0, minOf(n, t.maxSize)), n, minOf(n, t.maxSize), t.type, t.itemMaxSize)
          } else {
            new Estimate(11.0, plusCost(11.0, t.maxSize), 0.0, t.maxSize, t.type, t.itemMaxSize)
          }
        } else { null };
        "lists.range" -> do {
          let n = literalInt(literals, 0);
          let type = CelTypeSpec.listOf(tInt);
          if (n != null && n >= 0) {
            let size = n.toFloat64();
            new Estimate(11.0 + size, 11.0 + size, size, size, type, 1.0)
          } else {
            new Estimate(11.0, unboundedFloat, 0.0, unboundedFloat, type, 1.0)
          }
        }
        "reverse" -> if (isKnown(t.type, ["string"])) { null } else {
          new Estimate(11.0 + t.minSize, plusCost(11.0, t.maxSize), t.minSize, t.maxSize, t.type, t.itemMaxSize)
        };
        "distinct" -> new Estimate(
          11.0 + squareCost(t.minSize, 21.0), plusCost(11.0, squareCost(t.maxSize, 21.0)),
          minOf(t.minSize, 1.0), t.maxSize, t.type, t.itemMaxSize,
        );
        "sort" -> sortEstimate(t, t);
        "@sortByAssociatedKeys" -> if (args.length == 2) { sortEstimate(t, args[1]) } else { null };
        "flatten" -> do {
          let depth = if (args.length == 2) { literalInt(literals, 1) } else { 1 };
          let target = if (literals.isEmpty) { null } else { literals[0] };
          if (target is CelList && depth != null && depth >= 0) {
            let v = flattened((target as CelList orelse panic()).items, depth.toInt64());
            let n = sizeOf(v);
            new Estimate(11.0 + n, 11.0 + n, n, n, CelTypeSpec.listOf(tDyn))
          } else if (depth == 0) {
            new Estimate(11.0 + t.minSize, plusCost(11.0, t.maxSize), t.minSize, t.maxSize, t.type, t.itemMaxSize)
          } else if (depth == 1) {
            let most = timesCost(t.maxSize, maxOf(item, 1.0));
            new Estimate(11.0, plusCost(11.0, most), 0.0, most, null)
          } else {
            new Estimate(11.0, unboundedFloat, 0.0, unboundedFloat, null)
          }
        }
        else -> null;
      }
    }

    let sortEstimate(t: Estimate, keys: Estimate): Estimate {
      let itemType = elementType(keys.type, 0);
      let text = isKnown(itemType, textNames);
      let other = isKnownOther(itemType, textNames);
      let least = if (text) { 21.0 } else { 20.0 };
      let most = if (other) { 20.0 } else { 21.0 };
      new Estimate(
        11.0 + squareCost(keys.minSize, least), plusCost(11.0, squareCost(keys.maxSize, most)),
        t.minSize, t.maxSize, t.type, t.itemMaxSize,
      )
    }

The value of literal argument `i`, when it's an int in range.

    let literalInt(literals: List<CelValue?>, i: Int): Int? {
      if (i >= literals.length) { return null; }
      let v = literals[i];
      if (v is CelInt && v.value >= 0i64 && v.value <= maxRange) { v.value.toInt32Unsafe() } else { null }
    }

## Tests

Beside the conformance suite's `lists_ext` cases: the errors' words,
the order of equals, and the macro's checks.

    test("slicing, flattening, and ranges") {
      assert(run("[1, 2, 3, 4].slice(1, 3)") == "[2, 3]");
      assert(run("[1, 2].slice(-1, 1)") == "error(cannot slice(-1, 1), negative indexes not supported)");
      assert(run("[1, 2].slice(2, 1)") == "error(cannot slice(2, 1), start index must be less than or equal to end index)");
      assert(run("[1, 2].slice(1, 3)") == "error(cannot slice(1, 3), list is length 2)");
      assert(run("[1, [2, [3, [4]]]].flatten(2)") == "[1, 2, 3, [4]]");
      assert(run("[1, [2]].flatten(-1)") == "error(level must be non-negative)");
      assert(run("dyn(1).flatten()") == "error(found no matching overload for 'flatten' applied to '(int)')");
      assert(run("lists.range(3)") == "[0, 1, 2]");
      assert(run("lists.range(-1)") == "error(lists.range: size must be non-negative, got -1)");
      assert(run("lists.range(1000001)") == "error(lists.range: size 1000001 exceeds maximum allowed (1000000))");
    }

    test("distinct and reverse") {
      assert(run("[1, 1.0, 1u, 2, 'a', 'a'].distinct()") == "[1, 2, \"a\"]");
      assert(run("[[1], [1.0], {'a': 1}, {'a': 1u}].distinct()") == "[[1], {\"a\": 1}]");
      assert(run("[1, 2, 3].reverse()") == "[3, 2, 1]");
      assert(run("'abc'.reverse()") == "\"cba\"");
    }

Sorting is stable, and keys must be of one type that orders.

    test("sorting") {
      assert(run("[b'b', b'a', b''].sort()") == "[b\"\", b\"a\", b\"b\"]");
      assert(run("['bb', 'a', 'ab', 'b'].sortBy(s, size(s))") == "[\"a\", \"b\", \"bb\", \"ab\"]");
      assert(run("[1u, 0u].sort()") == "[0u, 1u]");
      assert(run("[18446744073709551615u, 1u].sort()") == "[1u, 18446744073709551615u]");
      assert(run("[-0.0, -1.5].sort()") == "[-1.5, -0.0]");
      assert(run("[1, 2.0].sort()") == "error(list elements must have the same type)");
      assert(run("[null].sort()") == "error(list elements must be comparable)");
      assert(run("[1.0, double('NaN')].sort()") == "error(NaN values cannot be ordered)");
      assert(run("[double('NaN'), 1.0].sort()") == "error(NaN values cannot be ordered)");
      assert(run("[1, 2, 3].sortBy(x, x == 2 ? -double('NaN') : 1.0)") == "error(NaN values cannot be ordered)");
      assert(run("[1, 2].sortBy(x, 0.0 / 0.0)") == "error(NaN values cannot be ordered)");
      assert(run("{'a': 1}.sortBy(k, k)") == "syntax error at 0: sortBy can only be applied to a list, identifier, comprehension, call or select expression");
      assert(run("[1].sortBy(1, 1)") == "syntax error at 3: argument must be a simple name");
      assert(run("[2, 1].map(x, x).sortBy(x, x)") == "[1, 2]");
    }

    test("checked lists") {
      assert(checked("[1, 2].slice(0, 1)") == "list(int)");
      assert(checked("[[1], [2]].flatten()") == "list(int)");
      assert(checked("[[1], [2]].flatten(1)") == "list(dyn)");
      assert(checked("['b', 'a'].sort()") == "list(string)");
      assert(checked("[{'a': 1}].sort()") == "1:11: found no matching overload for 'sort' applied to 'list(map(string, int)).()'");
      assert(checked("[{'a': 1}].sortBy(m, m.a)") == "list(map(string, int))");
      assert(checked("lists.range(3)") == "list(int)");
      assert(checked("'abc'.reverse()") == "string");
      assert(checked("[1].reverse()") == "list(int)");
      assert(checked("[1].distinct()") == "list(int)");
    }

    test("lists costs") {
      assert(actualCost("xs.reverse()") == 15);
      assert(actualCost("xs.distinct()") == 31);
      assert(actualCost("xs.sort()") == 30);
      assert(actualCost("['b', 'a'].sort()") == 30);
      assert(actualCost("lists.range(3)") == 14);
      assert(actualCost("xs.slice(1, 3)") == 14);
      assert(actualCost("[[1], [2, 3]].flatten()") == 44);
      assert(actualCost("xs.sortBy(e, -e)") == 95);
      assert(estimated("xs.reverse()") == "12..15");
      assert(estimated("xs.sort()") == "12..30");
      assert(estimated("lists.range(5)") == "16..16");
      assert(estimated("xs.slice(1, 3)") == "14..14");
      assert(estimated("[[1], [2, 3]].flatten()") == "44..44");
    }
