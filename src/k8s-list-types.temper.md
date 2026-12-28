# Kubernetes list types

A [schema](k8s-schemas.temper.md)'s array with
`x-kubernetes-list-type` `set` or `map` reads as a `CelList` of that
`listType`, which compares and joins as Kubernetes' does
(`unstructuredSetList` and `unstructuredMapList` in its `common`
package):

- `==` on a `set` ignores order: the other list has as many items,
  each one of the set's, and between them all of the set's. Items
  meet as Go compares them, by type and value, so `1` isn't `1.0`,
  and a list or map item is an error, `listSet operations are only
  supported on lists of scalar values`.
- `==` on a `map` list pairs items by their key fields
  (`x-kubernetes-list-map-keys`, a missing one counting as `null`), in
  any order: the other list has as many items, each with a key the map
  list has and equal to its item there, and between them all its keys.
- `set + list` appends the list's items the set lacks, and
  `map + list` puts each of the list's items in place of the item with
  its key, appending the rest; either gives a list of the same type.

Only the left side's type counts, as in Kubernetes: `['b', 'a'] ==
self.set` compares in order. Every other function and macro gives a
plain list. A map list finds its keys by the data's names, where
Kubernetes looks escaped names up in the raw data, so that a key field
that needs escaping (`k.`) counts as missing there; Kubernetes' own
checks keep map lists' keys unique, so this shows only on data they'd
reject.

    let listTypeEquality(a: CelList, b: CelList): CelValue {
      if (a.items.length != b.items.length) { return celFalse; }
      if (a.listType == "set") {
        let own = new MapBuilder<String, Boolean>();
        for (let item of a.items) {
          let k = setItemKey(item);
          if (k == null) { return setItemsError(); }
          own.set(k, true);
        }
        let seen = new MapBuilder<String, Boolean>();
        var count = 0;
        for (let item of b.items) {
          let k = setItemKey(item);
          if (k == null) { return setItemsError(); }
          if (!own.has(k)) { return celFalse; }
          if (!seen.has(k)) {
            seen.set(k, true);
            count += 1;
          }
        }
        return celBool(count == own.toMap().keys().length);
      }
      let own = new MapBuilder<String, Int>();
      var keys = 0;
      for (var i = 0; i < a.items.length; i += 1) {
        let k = mapItemKey(a.items[i], a.mapKeys);
        if (!own.has(k)) { keys += 1; }
        own.set(k, i);
      }
      let seen = new MapBuilder<String, Boolean>();
      var count = 0;
      for (let item of b.items) {
        let k = mapItemKey(item, a.mapKeys);
        let i = own.getOr(k, -1);
        if (i < 0) { return celFalse; }
        let e = celEquality(a.items[i], item);
        if (!isCelTrue(e)) { return e; }
        if (!seen.has(k)) {
          seen.set(k, true);
          count += 1;
        }
      }
      celBool(count == keys)
    }

    let listTypeSum(a: CelList, b: CelList): CelValue {
      let out = a.items.toListBuilder();
      if (a.listType == "set") {
        let own = new MapBuilder<String, Boolean>();
        for (let item of a.items) {
          let k = setItemKey(item);
          if (k == null) { return setItemsError(); }
          own.set(k, true);
        }
        for (let item of b.items) {
          let k = setItemKey(item);
          if (k == null) { return setItemsError(); }
          if (!own.has(k)) {
            own.set(k, true);
            out.add(item);
          }
        }
        return new CelList(out.toList(), "set");
      }
      let at = new MapBuilder<String, Int>();
      for (var i = 0; i < a.items.length; i += 1) { at.set(mapItemKey(a.items[i], a.mapKeys), i); }
      for (let item of b.items) {
        let i = at.getOr(mapItemKey(item, a.mapKeys), -1);
        if (i < 0) { out.add(item); } else { out.set(i, item); }
      }
      new CelList(out.toList(), "map", a.mapKeys)
    }

    let setItemsError(): CelError { new CelError("listSet operations are only supported on lists of scalar values") }

A set item's key, by its type and value, or null for a list or map.

    let setItemKey(v: CelValue): String? {
      if (v is CelList || v is CelMap) { return null; }
      rawKey(v)
    }

    let rawKey(v: CelValue): String { "${typeName(v)} ${v.toString()}" }

A map list item's key: its key fields' values, `null` where it has
none, each by its type and value, written with `,` between (CEL text
quotes strings, so the commas between can't be confused with theirs).

    let mapItemKey(v: CelValue, keys: List<String>): String {
      keys.join(",", fn (name: String): String {
        let found = if (v is CelMap) { keyField(v as CelMap orelse panic(), name) } else { null };
        rawKey(found ?? celNull)
      })
    }

An object's field by the data's name, kept unseen when it can't be
escaped (`k!`).

    let keyField(m: CelMap, name: String): CelValue? {
      let key = new CelString(name);
      m.lookup(key) ?? m.unknownFields?.lookup(key)
    }

## Tests

`set` and `map` lists by Kubernetes' own cases (`TestValidationExpressions`).

    test("kubernetes rules: listSets") {
      let failures = k8sRules("{'type': 'object', 'properties': {'val1': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'set'}, 'val2': {'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'set'}}}", "{'val1': ['a', 'b', 'c'], 'val2': ['a', 'c', 'b']}", false, [
        "self.val1 == ['c', 'b', 'a']",
        "self.val1 == self.val2",
        "'a' in self.val1",
        "self.val2[0] in self.val1",
        "!('x' in self.val1)",
        "self.val1 + self.val2 == ['a', 'b', 'c']",
        "self.val1 + ['c', 'd'] == ['a', 'b', 'c', 'd']",
        "self.val1.join('-') == 'a-b-c'",
        "['a', 'b', 'c'].join('-') == 'a-b-c'",
        "self.val1.join() == 'abc'",
        "['a', 'b', 'c'].join() == 'abc'",
        "sets.contains(['a', 'b'], [])",
        "sets.contains(['a', 'b'], ['b'])",
        "!sets.contains(['a', 'b'], ['c'])",
        "sets.equivalent([], [])",
        "sets.equivalent(['c', 'b', 'a'], ['b', 'c', 'a'])",
        "!sets.equivalent(['a', 'b'], ['b', 'c'])",
        "sets.intersects(['a', 'b'], ['b', 'c'])",
        "!sets.intersects([], [])",
        "!sets.intersects(['a', 'b'], [])",
        "!sets.intersects(['a', 'b'], ['c', 'd'])",
        "sets.contains([1, 2], [2])",
        "sets.contains([true, false], [false])",
        "sets.contains([1.25, 1.5], [1.5])",
        "sets.contains([{'a': 1}, {'b': 2}], [{'b': 2}])",
        "sets.contains([[1, 2], [3, 4]], [[3, 4]])",
        "sets.contains([timestamp('2000-01-01T00:00:00.000+01:00'), timestamp('2012-01-01T00:00:00.000+01:00')], [timestamp('2012-01-01T00:00:00.000+01:00')])",
        "sets.contains([duration('1h'), duration('2h')], [duration('2h')])",
        "sets.equivalent([1, 2], [1, 2])",
        "sets.equivalent([true, false], [true, false])",
        "sets.equivalent([1.25, 1.5], [1.25, 1.5])",
        "sets.equivalent([{'a': 1}, {'b': 2}], [{'a': 1}, {'b': 2}])",
        "sets.equivalent([[1, 2], [3, 4]], [[1, 2], [3, 4]])",
        "sets.equivalent([timestamp('2012-01-01T00:00:00.000+01:00')], [timestamp('2012-01-01T00:00:00.000+01:00')])",
        "sets.equivalent([duration('1h'), duration('2h')], [duration('1h'), duration('2h')])",
        "sets.intersects([1, 2], [2])",
        "sets.intersects([true, false], [false])",
        "sets.intersects([1.25, 1.5], [1.5])",
        "sets.intersects([{'a': 1}, {'b': 2}], [{'b': 2}])",
        "sets.intersects([[1, 2], [3, 4]], [[3, 4]])",
        "sets.intersects([timestamp('2000-01-01T00:00:00.000+01:00'), timestamp('2012-01-01T00:00:00.000+01:00')], [timestamp('2012-01-01T00:00:00.000+01:00')])",
        "sets.intersects([duration('1h'), duration('2h')], [duration('2h')])",
      ], [
      ]);
      assert(failures == "") { failures };
    }

    test("kubernetes rules: listMaps") {
      let failures = k8sRules("{'type': 'object', 'properties': {'objs': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'object', 'properties': {'k': {'type': 'string'}, 'v': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['k']}, 'x-kubernetes-list-type': 'atomic'}}}", "{'objs': [[{'k': 'a', 'v': '1'}, {'k': 'b', 'v': '2'}], [{'k': 'b', 'v': '2'}, {'k': 'a', 'v': '1'}], [{'k': 'b', 'v': '3'}, {'k': 'a', 'v': '1'}], [{'k': 'c', 'v': '4'}]]}", false, [
        "self.objs[0] == self.objs[1]",
        "self.objs[0] + self.objs[2] == self.objs[2]",
        "self.objs[2] + self.objs[0] == self.objs[0]",
        "self.objs[0] == [self.objs[0][0], self.objs[0][1]]",
        "self.objs[0] == [self.objs[0][1], self.objs[0][0]]",
        "self.objs[2] + [self.objs[0][0], self.objs[0][1]] == self.objs[0]",
        "size(self.objs[0] + [self.objs[3][0]]) == 3",
      ], [
        ["self.objs[0] == {'k': 'a', 'v': '1'}", "no matching overload for '_==_'"],
      ]);
      assert(failures == "") { failures };
    }

Only the left side's type counts; items meet by type and value; map
lists pair by every key field; `+` keeps the left side's type; list
or map items of a set give an error.

    test("set and map lists") {
      let s = "{'type': 'object', 'properties': {'set': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'set'}, 'nums': {'type': 'array', 'items': {'type': 'number'}, 'x-kubernetes-list-type': 'set'}, 'lists': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'integer'}}, 'x-kubernetes-list-type': 'set'}, 'pairs': {'type': 'array', 'items': {'type': 'object', 'properties': {'a': {'type': 'string'}, 'b': {'type': 'integer'}, 'v': {'type': 'string'}}}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': ['a', 'b']}, 'other': {'type': 'object', 'properties': {'set': {'type': 'array', 'items': {'type': 'integer'}, 'x-kubernetes-list-type': 'set'}}}}}";
      let data = "{'set': [3, 1, 2], 'nums': [1.0, 2.5], 'lists': [[1], [2]], 'pairs': [{'a': 'x', 'b': 1, 'v': 'p'}, {'a': 'x', 'b': 2, 'v': 'q'}, {'a': 'y', 'b': 1}], 'other': {'set': [1, 2, 3]}}";
      let failures = k8sRules(s, data, false, [
        "self.set == [1, 2, 3]", "self.set != [1, 2, 4]", "self.set != [1, 2]", "self.set == [1, 1, 2, 3].filter(x, x != 1) + [1]",
        "[1, 2, 3] != self.set", "self.set + [4, 1] == [4, 2, 3, 1]", "size(self.set + [4, 4]) == 4",
        "[3, 1] + self.set == [3, 1, 3, 1, 2]", "self.set.filter(x, true) != [1, 2, 3]",
        "self.nums == [2.5, 1.0]", "self.nums != [1.0, 2.0]", "dyn(self.set) != [1.0, 2.0, 3.0]", "dyn(self.set) == [3, 2, 1]",
        "self.pairs == [self.pairs[2], self.pairs[0], self.pairs[1]]", "self.pairs != [self.pairs[0], self.pairs[0], self.pairs[1]]",
        "(self.pairs + [self.pairs[1]]) == self.pairs",
        "(self.pairs + [dyn({'a': 'y', 'b': 1, 'v': 'r'})])[2].v == 'r'",
        "size(self.pairs + [self.pairs[0], dyn({'a': 'z', 'b': 1})]) == 4",
        "self.other == dyn({'set': [3, 2, 1]})", "self.other.set + [] == [1, 2, 3]",
      ], [
        ["self.lists == [[2], [1]]", "listSet operations are only supported on lists of scalar values"],
        ["self.lists != [[1], [2]]", "listSet operations are only supported on lists of scalar values"],
        ["self.lists + [[3]] == []", "listSet operations are only supported on lists of scalar values"],
      ]);
      assert(failures == "") { failures };
    }

A list type must be one of Kubernetes', and a map list must name its
keys.

    test("list type schemas") {
      for (let c of [
        ["{'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'bag'}", "invalid x-kubernetes-list-type, expected 'map', 'set' or 'atomic' but got bag"],
        ["{'type': 'array', 'items': {'type': 'object'}, 'x-kubernetes-list-type': 'map'}", "x-kubernetes-list-map-keys must be specified if x-kubernetes-list-type is map"],
        ["{'type': 'array', 'items': {'type': 'object'}, 'x-kubernetes-list-type': 'map', 'x-kubernetes-list-map-keys': 'k'}", "'x-kubernetes-list-map-keys' must be a list of strings"],
      ]) {
        assert(schemaError(c[0]) == "declaration error: ${c[1]}") { "${c[0]}: ${schemaError(c[0])}" };
      }
      assert(schemaError("{'type': 'array', 'items': {'type': 'string'}, 'x-kubernetes-list-type': 'set'}") == "list(string)");
    }
