# The sets extension

cel-go's sets extension (`ext.Sets()`, which Kubernetes enables):
lists as sets, compared by CEL's `==`, so `1`, `1u`, and `1.0` are
one item, and NaN is no item at all.

- `sets.contains(a, b)` is whether every item of `b` is in `a`
  (always for an empty `b`).
- `sets.equivalent(a, b)` is whether each contains the other, whatever
  their sizes.
- `sets.intersects(a, b)` is whether some item is in both.

## Functions

    let setsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (args.length != 2 || !(args[0] is CelList) || !(args[1] is CelList)) { return noOverload(name, args); }
      let a = (args[0] as CelList orelse panic()).items;
      let b = (args[1] as CelList orelse panic()).items;
      when (code) {
        fnSetsContains -> celBool(containsAll(a, b));
        fnSetsEquivalent -> celBool(containsAll(a, b) && containsAll(b, a));
        else -> do {
          for (let x of a) {
            if (hasItem(b, x)) { return celTrue; }
          }
          celFalse
        }
      }
    }

    let containsAll(a: List<CelValue>, b: List<CelValue>): Boolean {
      for (let x of b) {
        if (!hasItem(a, x)) { return false; }
      }
      true
    }

    let hasItem(items: List<CelValue>, x: CelValue): Boolean {
      for (let item of items) {
        if (celEquals(item, x)) { return true; }
      }
      false
    }

The codes of the extension's functions, which the
[planner](plan.temper.md) looks up by name.

    let fnSetsContains = 400;
    let fnSetsEquivalent = 401;
    let fnSetsIntersects = 402;

    let addSetsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("sets.contains", fnSetsContains);
      codes.set("sets.equivalent", fnSetsEquivalent);
      codes.set("sets.intersects", fnSetsIntersects);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.

    let setsFunctions: List<CelFunction> = [
      fun("sets.contains", [ov("list_sets_contains_list", [listOfA, listOfA], tBool)]),
      fun("sets.equivalent", [ov("list_sets_equivalent_list", [listOfA, listOfA], tBool)]),
      fun("sets.intersects", [ov("list_sets_intersects_list", [listOfA, listOfA], tBool)]),
    ];

## Costs

cel-go's: 1, plus the product of the lists' sizes, twice that for
`sets.equivalent`.

    let setsCost(code: Int, args: List<CelValue>): Int {
      if (args.length != 2) { return 1; }
      let factor = if (code == fnSetsEquivalent) { 2.0 } else { 1.0 };
      saturate(1.0 + timesCost(timesCost(sizeOf(args[0]), sizeOf(args[1])), factor)).toInt32Unsafe()
    }

    let setsEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length != 2 || !isOneOf(name, ["sets.contains", "sets.equivalent", "sets.intersects"])) { return null; }
      let factor = if (name == "sets.equivalent") { 2.0 } else { 1.0 };
      let a = args[0];
      let b = args[1];
      new Estimate(
        1.0 + timesCost(timesCost(a.minSize, b.minSize), factor),
        plusCost(1.0, timesCost(timesCost(a.maxSize, b.maxSize), factor)),
        1.0, 1.0, tBool,
      )
    }

## Tests

Beside the conformance suite's `sets_ext` cases.

    test("sets") {
      assert(run("sets.contains([1, 2], [2.0, 1u])") == "true");
      assert(run("sets.contains([1], [])") == "true");
      assert(run("sets.equivalent([1, 1], [1u])") == "true");
      assert(run("sets.intersects([double('NaN')], [double('NaN')])") == "false");
      assert(run("sets.intersects(dyn(1), [1])") == "error(found no matching overload for 'sets.intersects' applied to '(int, list)')");
      assert(checked("sets.contains([1], ['a'])") == "1:1: found no matching overload for 'sets.contains' applied to '(list(int), list(string))'");
      assert(checked("sets.contains([1], [dyn('a')])") == "bool");
    }

    test("sets costs") {
      assert(actualCost("sets.contains(xs, [1, 2])") == 18);
      assert(actualCost("sets.equivalent(xs, xs)") == 21);
      assert(estimated("sets.contains(xs, xs)") == "3..12");
    }
