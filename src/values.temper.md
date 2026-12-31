# Values

Every CEL value is a `CelValue`: null, a bool, an int, a uint, a
double, a string, bytes, a list, a map, a type, a
[timestamp or duration](time.temper.md), an
[optional](optional.temper.md), or an
[opaque](#opaque-values) value of an extension's, such as an IP
address. Evaluation errors
are values too (`CelError`), as CEL treats them: `&&`, `||`, and the
macros built on them may absorb an error from one side, and everything
else passes the first error on.

Each value's `toString()` is [CEL text](text.temper.md) for it: CEL
source that compiles and evaluates back to the same value (an error
excepted). It's what hosts show it by, too: Python's `str`, Lua's
`tostring`, and C#'s, Java's, and JavaScript's own `toString`.

    export sealed interface CelValue {
      toString(): String;
    }

    export class CelNull extends CelValue {
      public toString(): String { celText(this) }
    }
    export let celNull = new CelNull();

    export class CelBool(public value: Boolean) extends CelValue {
      public toString(): String { celText(this) }
    }
    export let celTrue = new CelBool(true);
    export let celFalse = new CelBool(false);
    export let celBool(value: Boolean): CelBool {
      if (value) { celTrue } else { celFalse }
    }

`int` is a signed 64-bit integer.

    export class CelInt(public value: Int64) extends CelValue {
      public toString(): String { celText(this) }
    }

`uint` is an unsigned 64-bit integer. Temper has no unsigned type, so
its 64 bits are held in an `Int64`: values from 2^63 up read as
negative there. [Numbers](numbers.temper.md) compares, divides, and
formats them as unsigned.

    export class CelUint(public bits: Int64) extends CelValue {
      public toString(): String { celText(this) }
    }

    export class CelDouble(public value: Float64) extends CelValue {
      public toString(): String { celText(this) }
    }

    export class CelString(public value: String) extends CelValue {
      public toString(): String { celText(this) }
    }

`bytes` are octets, each an `Int` from 0 to 255. (An interim type, until
Temper has bytes of its own, RFC 663.)

    export class CelBytes(public bytes: List<Int>) extends CelValue {
      public toString(): String { celText(this) }
    }

A list's `listType` is `atomic`, but for a Kubernetes list a
[schema](k8s-schemas.temper.md) reads as a `set` or a `map` list, whose
`==` and `+` work as Kubernetes' do ([list types](k8s-list-types.temper.md)),
with `mapKeys`, a map list's key fields. A list from
[`celFromJson`](host-json.temper.md) holds its `json` and reads its
items from it when they're first wanted.

    export class CelList extends CelValue {
      private itemList: List<CelValue>;
      public listType: String;
      public mapKeys: List<String>;
      private json: AnyValue?;
      private var read: List<CelValue>?;

      public constructor(items: List<CelValue>, listType: String = "atomic", mapKeys: List<String> = [], json: AnyValue? = null) {
        this.itemList = items;
        this.listType = listType;
        this.mapKeys = mapKeys;
        this.json = json;
        this.read = null;
      }

      public get items(): List<CelValue> {
        let source = json;
        if (source == null) { return itemList; }
        let r = read;
        if (r != null) { return r; }
        let made = readJsonArray(source);
        read = made;
        made
      }

Its size, from its `json` before its items are read.

      public get length(): Int {
        let source = json;
        if (source == null) { return itemList.length; }
        let r = read;
        if (r != null) { return r.length; }
        let n = jsonLength(source);
        if (n >= 0) { n } else { items.length }
      }

      public toString(): String { celText(this) }
    }

A map keeps its entries in the order given, and an index from each
key to its position: string keys by themselves, and other keys by
their [`mapKey`](#map-keys), so `1`, `1u`, and `1.0` find the same
entry, as CEL's numeric equality says. A Kubernetes object, as a
[schema](k8s-schemas.temper.md) reads it, is a map from its fields'
escaped names, with `unknownFields`, the rest of its data, by the
data's names, which count in equality but can't be found.

    export class CelMap extends CelValue {
      private keyList: List<CelValue>;
      private valueList: List<CelValue>;
      private strings: Map<String, Int>;
      private others: Map<String, Int>;
      public unknownFields: CelMap?;
      private json: AnyValue?;
      private var read: CelMap?;

      public constructor(
        keys: List<CelValue>,
        values: List<CelValue>,
        strings: Map<String, Int>,
        others: Map<String, Int>,
        unknownFields: CelMap? = null,
        json: AnyValue? = null,
      ) {
        this.keyList = keys;
        this.valueList = values;
        this.strings = strings;
        this.others = others;
        this.unknownFields = unknownFields;
        this.json = json;
        this.read = null;
      }

      public get keys(): List<CelValue> { if (json == null) { keyList } else { full().keyList } }
      public get values(): List<CelValue> { if (json == null) { valueList } else { full().valueList } }
      public get length(): Int {
        let source = json;
        if (source == null) { return keyList.length; }
        let r = read;
        if (r != null) { return r.length; }
        let n = jsonLength(source);
        if (n >= 0) { n } else { full().length }
      }

A map from [`celFromJson`](host-json.temper.md) holds its `json`, and
reads its entries, as a map of its own with no `json`, when they're
first wanted; its `length` comes from its `json` where that can say.

      private full(): CelMap {
        let source = json;
        if (source == null) { return this; }
        let r = read;
        if (r != null) { return r; }
        let made = readJsonObject(source);
        read = made;
        made
      }

The value for `key`, or null when the map has no such key.

      public lookup(key: CelValue): CelValue? {
        if (json != null) { return full().lookup(key); }
        if (key is CelString) { return field((key as CelString orelse panic()).value); }
        let k = mapKey(key);
        if (k == null) { return null; }
        let i = others.getOr(k, -1);
        if (i < 0) { null } else { valueList[i] }
      }

The value for the string key `name`, or null when there's none. An
object also finds a field by its name in the data: `x-y` for
`x__dash__y`, `namespace` for `__namespace__`, as Kubernetes does.

      public field(name: String): CelValue? {
        if (json != null) { return full().field(name); }
        var i = strings.getOr(name, -1);
        if (i < 0 && unknownFields != null) {
          let escaped = k8sEscape(name);
          if (escaped != null) { i = strings.getOr(escaped, -1); }
        }
        if (i < 0) { null } else { valueList[i] }
      }

      public toString(): String { celText(this) }
    }

A map from keys and values, or an error when a key isn't an `int`,
`uint`, `bool`, or `string`, or appears twice.

    export let celMapOf(keys: List<CelValue>, values: List<CelValue>): CelValue {
      let index = new KeyIndex();
      for (var i = 0; i < keys.length; i += 1) {
        let key = keys[i];
        if (key is CelError) { return key; }
        if (!isKeyType(key)) { return new CelError("unsupported key type"); }
        if (index.has(key)) { return new CelError("Failed with repeated key"); }
        index.set(key, i);
      }
      index.map(keys, values)
    }

A map with string keys, from a host's map (a Python `dict`, a
JavaScript `Map`, a Java `Map`, …), in its order, and a list of
strings, from a host's list.

    export let celStringMap(entries: Mapped<String, CelValue>): CelMap {
      celObjectOf(entries, null)
    }

An object, from its fields, by their escaped names, and its unknown
fields.

    let celObjectOf(fields: Mapped<String, CelValue>, unknownFields: CelMap?): CelMap {
      let keys = new ListBuilder<CelValue>();
      let values = new ListBuilder<CelValue>();
      let strings = new MapBuilder<String, Int>();
      for (let entry of fields.toList()) {
        strings.set(entry.key, keys.length);
        keys.add(new CelString(entry.key));
        values.add(entry.value);
      }
      new CelMap(keys.toList(), values.toList(), strings.toMap(), noKeys, unknownFields)
    }

    export let celStringList(items: List<String>): CelList {
      new CelList(items.map { (item: String): CelValue => new CelString(item) })
    }

    let isKeyType(v: CelValue): Boolean {
      v is CelString || v is CelInt || v is CelUint || v is CelBool
    }

A type, by its CEL name: `int`, `uint`, `double`, `bool`, `string`,
`bytes`, `list`, `map`, `null_type`, `type`,
`google.protobuf.Timestamp`, `google.protobuf.Duration`,
`optional_type`, `net.IP`, or `net.CIDR`.

    export class CelType(public name: String) extends CelValue {
      public toString(): String { celText(this) }
    }

An error, with a message saying what went wrong.

    export class CelError(public message: String) extends CelValue {
      public toString(): String { celText(this) }
    }

## Opaque values

An opaque value is an extension's: an [IP address or CIDR
range](ext-network.temper.md), or a Kubernetes
[URL](ext-k8s-urls.temper.md), [format](ext-k8s-format.temper.md),
[version](ext-k8s-semver.temper.md), or
[quantity](ext-k8s-quantity.temper.md). Each says its type's name,
whether it equals another value, by CEL's `==`, and its size, for
[costs](cost.temper.md); its `toString()` is its CEL text, and it has
no JSON form. So the core reaches no extension's code through them.

    export sealed interface CelOpaque extends CelValue {
      public get typeName(): String;
      public equals(other: CelValue): Boolean;
      public get size(): Int { 1 }
    }

## Map keys

The text a map's index finds a key other than a string by: one for
each number on the number line, whichever type holds it, so that
`int`, `uint`, and integral `double` keys meet. A `double` with a
fraction, or out of the integer ranges, finds nothing; strings are
indexed by themselves, and other types have no keys.

    let mapKey(v: CelValue): String? {
      when (v) {
        is CelInt -> "n${v.value.toString()}";
        is CelUint -> "n${uintToString(v.bits)}";
        is CelDouble -> do {
          let i = doubleToInt(v.value);
          if (i != null) {
            "n${i.toString()}"
          } else {
            let u = doubleToUint(v.value);
            if (u != null) { "n${uintToString(u)}" } else { null }
          }
        }
        is CelBool -> if (v.value) { "t" } else { "f" };
        else -> null;
      }
    }

A map's index as it's built, each half made when a key needs it.

    class KeyIndex {
      private var strings: MapBuilder<String, Int>? = null;
      private var others: MapBuilder<String, Int>? = null;

      public has(key: CelValue): Boolean {
        if (key is CelString) { return strings?.has((key as CelString orelse panic()).value) ?? false; }
        let k = mapKey(key);
        k != null && (others?.has(k) ?? false)
      }

Sets `key`, of a key type, to position `i`.

      public set(key: CelValue, i: Int): Void {
        if (key is CelString) {
          let s = strings ?? new MapBuilder<String, Int>();
          strings = s;
          s.set((key as CelString orelse panic()).value, i);
        } else {
          let o = others ?? new MapBuilder<String, Int>();
          others = o;
          o.set(mapKey(key) ?? "", i);
        }
      }

      public map(keys: List<CelValue>, values: List<CelValue>): CelMap {
        new CelMap(keys, values, strings?.toMap() ?? noKeys, others?.toMap() ?? noKeys)
      }
    }

    let noKeys = new Map<String, Int>([]);

`doubleToInt` and `doubleToUint` give an integral double's exact
integer when it's in range, and null otherwise.

    let doubleToInt(x: Float64): Int64? {
      if (truncate(x) != x) { return null; }
      checkedDoubleToInt(x)
    }

    let doubleToUint(x: Float64): Int64? {
      if (truncate(x) != x) { return null; }
      checkedDoubleToUint(x)
    }

## Types

Each value's type, as `type(x)` gives it.

    export let typeName(v: CelValue): String {
      when (v) {
        is CelNull -> "null_type";
        is CelBool -> "bool";
        is CelInt -> "int";
        is CelUint -> "uint";
        is CelDouble -> "double";
        is CelString -> "string";
        is CelBytes -> "bytes";
        is CelList -> "list";
        is CelMap -> "map";
        is CelType -> "type";
        is CelTimestamp -> timestampTypeName;
        is CelDuration -> durationTypeName;
        is CelOptional -> optionalTypeName;
        is CelOpaque -> v.typeName;
        else -> "error";
      }
    }

The names that mean types where no variable has them.

    let typeNames = [
      "bool", "bytes", "double", "int", "list", "map", "null_type", "string", "type", "uint",
      timestampTypeName, durationTypeName, optionalTypeName,
    ];

    let isTypeName(name: String): Boolean {
      for (let t of typeNames) {
        if (t == name) { return true; }
      }
      false
    }

## Equality

CEL's `==`: numbers equal across types by value on the number line, NaN
equal to nothing, lists by element, maps by key and value, optionals by
what they hold, addresses by bytes, ranges by address and prefix
length, Kubernetes' URLs by their text, formats by name, versions
by precedence, and quantities by value, Kubernetes objects with their
unknown fields too, Kubernetes' `set` and `map` lists by their
[list type](k8s-list-types.temper.md), and any other types never equal.
(Errors are handled before this, by the caller.) `celEquality` gives
`true`, `false`, or the error a Kubernetes `set` list gives for items
it can't compare; `celEquals` whether it's `true`.

    export let celEquals(a: CelValue, b: CelValue): Boolean { isCelTrue(celEquality(a, b)) }

    let isCelTrue(v: CelValue): Boolean {
      when (v) {
        is CelBool -> v.value;
        else -> false;
      }
    }

    let celEquality(a: CelValue, b: CelValue): CelValue {
      when (a) {
        is CelString -> celBool(b is CelString && a.value == (b as CelString).value orelse false);
        is CelInt, is CelUint, is CelDouble -> celBool(isNumber(b) && compareNumbers(a, b) == 0);
        is CelNull -> celBool(b is CelNull);
        is CelBool -> celBool(b is CelBool && a.value == (b as CelBool).value orelse false);
        is CelBytes -> celBool(b is CelBytes && compareBytes(a.bytes, (b as CelBytes).bytes orelse panic()) == 0);
        is CelType -> celBool(b is CelType && a.name == (b as CelType).name orelse false);
        is CelTimestamp, is CelDuration -> celBool(compareTime(a, b) == 0);
        is CelOpaque -> celBool(a.equals(b));
        is CelOptional -> do {
          if (!(b is CelOptional)) { return celFalse; }
          let x = a.value;
          let y = (b as CelOptional orelse panic()).value;
          if (x == null || y == null) { celBool(x == null && y == null) } else { celEquality(x, y) }
        }
        is CelList -> do {
          if (!(b is CelList)) { return celFalse; }
          let other = (b as CelList) orelse panic();
          if (a.listType != "atomic") { return listTypeEquality(a, other); }
          if (a.items.length != other.items.length) { return celFalse; }
          for (var i = 0; i < a.items.length; i += 1) {
            let e = celEquality(a.items[i], other.items[i]);
            if (!isCelTrue(e)) { return e; }
          }
          celTrue
        }
        is CelMap -> do {
          if (!(b is CelMap)) { return celFalse; }
          let other = (b as CelMap) orelse panic();
          if (a.length != other.length || !sameUnknownFields(a.unknownFields, other.unknownFields)) { return celFalse; }
          for (var i = 0; i < a.keys.length; i += 1) {
            let found = other.lookup(a.keys[i]);
            if (found == null) { return celFalse; }
            let e = celEquality(a.values[i], found);
            if (!isCelTrue(e)) { return e; }
          }
          celTrue
        }
        else -> celFalse;
      }
    }

Objects' unknown fields, none for other maps.

    let sameUnknownFields(a: CelMap?, b: CelMap?): Boolean {
      if (a == null || a.length == 0) { return b == null || b.length == 0; }
      b != null && celEquals(a, b)
    }

    let isNumber(v: CelValue): Boolean {
      v is CelInt || v is CelUint || v is CelDouble
    }

## Ordering

`compareNumbers` orders two numbers of any numeric types on the number
line: -1, 0, or 1, or 2 when either is NaN (unordered).

    let compareNumbers(a: CelValue, b: CelValue): Int {
      when (a) {
        is CelInt -> when (b) {
          is CelInt -> compareInt64(a.value, b.value);
          is CelUint -> if (a.value < 0i64 || b.bits < 0i64) { -1 } else { compareInt64(a.value, b.bits) };
          is CelDouble -> flip(compareDoubleInt(b.value, a.value));
          else -> 2;
        }
        is CelUint -> when (b) {
          is CelInt -> flip(compareNumbers(b, a));
          is CelUint -> compareUint(a.bits, b.bits);
          is CelDouble -> flip(compareDoubleUint(b.value, a.bits));
          else -> 2;
        }
        is CelDouble -> when (b) {
          is CelInt -> compareDoubleInt(a.value, b.value);
          is CelUint -> compareDoubleUint(a.value, b.bits);
          is CelDouble -> compareDoubles(a.value, b.value);
          else -> 2;
        }
        else -> 2;
      }
    }

Unordered stays unordered when flipped.

    let flip(c: Int): Int { if (c == 2) { 2 } else { -c } }

    let compareInt64(a: Int64, b: Int64): Int {
      if (a < b) { -1 } else if (a > b) { 1 } else { 0 }
    }

IEEE comparison: NaN is unordered, and the zeros are equal. (Temper's
own `<` and `==` order NaN and -0.0 for sorting.)

    let compareDoubles(a: Float64, b: Float64): Int {
      if (a == NaN || b == NaN) { return 2; }
      if (isZero(a) && isZero(b)) { return 0; }
      if (a < b) { -1 } else if (a > b) { 1 } else { 0 }
    }

    let isZero(x: Float64): Boolean { x == 0.0 || x == -0.0 }

A double against an int or a uint compares with the integer converted to
a double, as cel-go does, so the conversion may round: `9223372036854775807`
is not less than `9223372036854775808.0` (the conformance suite's
`not_lt_dyn_int_big_lossy_double`).

    let compareDoubleInt(x: Float64, i: Int64): Int {
      compareDoubles(x, intToDouble(i))
    }

    let compareDoubleUint(x: Float64, u: Int64): Int {
      compareDoubles(x, uintToDouble(u))
    }

Strings order by code point, bytes by octet, and `false` before `true`.

    let compareStrings(a: String, b: String): Int {
      var i = String.begin;
      var j = String.begin;
      while (true) {
        let aMore = a.hasIndex(i);
        let bMore = b.hasIndex(j);
        if (!aMore || !bMore) {
          return if (aMore) { 1 } else if (bMore) { -1 } else { 0 };
        }
        let ca = a[i];
        let cb = b[j];
        if (ca != cb) { return if (ca < cb) { -1 } else { 1 }; }
        i = a.next(i);
        j = b.next(j);
      }
      0
    }

    let compareBytes(a: List<Int>, b: List<Int>): Int {
      let n = a.length.min(b.length);
      for (var i = 0; i < n; i += 1) {
        if (a[i] != b[i]) { return if (a[i] < b[i]) { -1 } else { 1 }; }
      }
      if (a.length < b.length) { -1 } else if (a.length > b.length) { 1 } else { 0 }
    }

## Tests

    test("numbers compare across types") {
      assert(run("1 == 1u && 1u == 1.0 && 1.0 == 1") == "true");
      assert(run("{1: 'a'}[1u]") == "\"a\"");
      assert(run("{1u: 'a'}[1.0]") == "\"a\"");
      assert(isError("{1: 'a'}[1.5]"));
      assert(run("-1 < 0u") == "true");
      assert(run("18446744073709551615u > 9223372036854775807") == "true");
      assert(isError("1 + 1u"));
    }

Hosts make values from their own lists and maps of strings, keeping
the order.

    test("values from host data") {
      let tags = celStringList(["math", "engines"]);
      assert(tags.toString() == "[\"math\", \"engines\"]");
      let langs = celStringMap(new Map<String, CelValue>([
        new Pair<String, CelValue>("fr", new CelString("fluent")),
        new Pair<String, CelValue>("en", new CelString("native")),
      ]));
      assert(langs.toString() == "{\"fr\": \"fluent\", \"en\": \"native\"}");
      assert(langs.length == 2 && langs.lookup(new CelString("en")) is CelString);
      let vars = new MapBuilder<String, CelValue>();
      vars.set("tags", tags);
      vars.set("langs", langs);
      let both = CelProgram.compile("[tags[1], langs['en'], 'fr' in langs]") orelse panic();
      assert((both.evaluate(vars) orelse panic()).toString() == "[\"engines\", \"native\", true]");
      assert(celStringMap(new Map<String, CelValue>([])).toString() == "{}");
    }

A map's keys of each kind stay apart, a string key from a number or
bool spelled the same, and repeats are errors whichever way they're
spelled.

    test("map keys of each kind") {
      let m = "{'1': 'a', 1: 'b', true: 'c', 'true': 'd', 'n1': 'e', 't': 'f'}";
      assert(run("${m}['1'] + ${m}[1] + ${m}[1u] + ${m}[1.0] + ${m}[true] + ${m}['true'] + ${m}['n1'] + ${m}['t']") == "\"abbbcdef\"");
      assert(run("size(${m})") == "6");
      assert(run(m) == "{\"1\": \"a\", 1: \"b\", true: \"c\", \"true\": \"d\", \"n1\": \"e\", \"t\": \"f\"}");
      assert(run("{'a': 1, 2: 2} == {2: 2, 'a': 1}") == "true");
      assert(run("dyn({'1': 1}) == dyn({1: 1})") == "false");
      assert(isError("{1: 'a', 1u: 'b'}"));
      assert(isError("{'a': 1, 'a': 2}"));
      assert(isError("{true: 1, true: 2}"));
      assert(isError("dyn({'1': 1})[2]"));
      assert(isError("dyn({1: 1})['1']"));
      assert(run("{1: 'x'}.map(k, k)") == "[1]");
      assert(run("[1, 2].transformMapEntry(i, v, {string(v): i, v: i})") == "{\"1\": 0, 1: 0, \"2\": 1, 2: 1}");
      assert(isError("[1, 1].transformMapEntry(i, v, {string(v): i})"));
    }

`field` finds string keys only, and an object's fields by their
names in the data too.

    test("fields by name") {
      let m = celMapOf([new CelString("a"), new CelInt(1i64), celTrue], [new CelInt(10i64), new CelInt(11i64), new CelInt(12i64)]) as CelMap orelse panic();
      assert(m.field("a")?.toString() == "10");
      assert(m.field("b") == null);
      assert(m.field("1") == null && m.field("n1") == null && m.field("true") == null && m.field("t") == null);
      assert(m.field("x-y") == null);
      let five = new CelInt(5i64);
      let plain = celStringMap(new Map<String, CelValue>([new Pair<String, CelValue>("x__dash__y", five)]));
      assert(plain.field("x__dash__y")?.toString() == "5" && plain.field("x-y") == null);
      let object = celObjectOf(
        new Map<String, CelValue>([new Pair<String, CelValue>("x__dash__y", five), new Pair<String, CelValue>("__namespace__", celTrue)]),
        celStringMap(new Map<String, CelValue>([new Pair<String, CelValue>("z", five)])),
      );
      assert(object.field("x__dash__y")?.toString() == "5" && object.field("x-y")?.toString() == "5");
      assert(object.field("namespace")?.toString() == "true" && object.lookup(new CelString("namespace"))?.toString() == "true");
      assert(object.field("z") == null && object.field("y") == null);
    }
