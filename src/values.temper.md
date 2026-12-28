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
with `mapKeys`, a map list's key fields.

    export class CelList(
      public items: List<CelValue>,
      public listType: String = "atomic",
      public mapKeys: List<String> = [],
    ) extends CelValue {
      public toString(): String { celText(this) }
    }

A map keeps its entries in the order given, and an index from each
key's [`mapKey`](#map-keys) to its position, so `1`, `1u`, and `1.0`
find the same entry, as CEL's numeric equality says. A Kubernetes
object, as a [schema](k8s-schemas.temper.md) reads it, is a map from
its fields' escaped names, with `unknownFields`, the rest of its data,
by the data's names, which count in equality but can't be found.

    export class CelMap(
      public keys: List<CelValue>,
      public values: List<CelValue>,
      private index: Map<String, Int>,
      public unknownFields: CelMap? = null,
    ) extends CelValue {
      public get length(): Int { keys.length }

The value for `key`, or null when the map has no such key. An object
also finds a field by its name in the data: `x-y` for `x__dash__y`,
`namespace` for `__namespace__`, as Kubernetes does.

      public lookup(key: CelValue): CelValue? {
        let k = mapKey(key);
        if (k == null) { return null; }
        var i = index.getOr(k, -1);
        if (i < 0 && unknownFields != null && key is CelString) {
          let escaped = k8sEscape((key as CelString orelse panic()).value);
          if (escaped != null) { i = index.getOr("s${escaped}", -1); }
        }
        if (i < 0) { null } else { values[i] }
      }

      public toString(): String { celText(this) }
    }

A map from keys and values, or an error when a key isn't an `int`,
`uint`, `bool`, or `string`, or appears twice.

    export let celMapOf(keys: List<CelValue>, values: List<CelValue>): CelValue {
      let index = new MapBuilder<String, Int>();
      for (var i = 0; i < keys.length; i += 1) {
        let key = keys[i];
        if (key is CelError) { return key; }
        if (!isKeyType(key)) { return new CelError("unsupported key type"); }
        let k = mapKey(key) ?? "";
        if (index.has(k)) { return new CelError("Failed with repeated key"); }
        index.set(k, i);
      }
      new CelMap(keys, values, index.toMap())
    }

A map with string keys, from a host's map (a Python `dict`, a
JavaScript `Map`, a Java `Map`, …), in its order, and a list of
strings, from a host's list.

    export let celStringMap(entries: Mapped<String, CelValue>): CelMap {
      let keys = new ListBuilder<CelValue>();
      let values = new ListBuilder<CelValue>();
      let index = new MapBuilder<String, Int>();
      for (let entry of entries.toList()) {
        let k = new CelString(entry.key);
        index.set(mapKey(k) ?? "", keys.length);
        keys.add(k);
        values.add(entry.value);
      }
      new CelMap(keys.toList(), values.toList(), index.toMap())
    }

An object, from its fields, by their escaped names, and its unknown
fields.

    let celObjectOf(fields: Mapped<String, CelValue>, unknownFields: CelMap): CelMap {
      let keys = new ListBuilder<CelValue>();
      let values = new ListBuilder<CelValue>();
      let index = new MapBuilder<String, Int>();
      for (let entry of fields.toList()) {
        index.set("s${entry.key}", keys.length);
        keys.add(new CelString(entry.key));
        values.add(entry.value);
      }
      new CelMap(keys.toList(), values.toList(), index.toMap(), unknownFields)
    }

    export let celStringList(items: List<String>): CelList {
      new CelList(items.map { (item: String): CelValue => new CelString(item) })
    }

    let isKeyType(v: CelValue): Boolean {
      v is CelInt || v is CelUint || v is CelBool || v is CelString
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

The text an index finds a key by: one for each number on the number
line, whichever type holds it, so that `int`, `uint`, and integral
`double` keys meet. A `double` with a fraction, or out of the integer
ranges, finds nothing; other types have no keys.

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
        is CelString -> "s${v.value}";
        else -> null;
      }
    }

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
      if (isNumber(a) && isNumber(b)) {
        return celBool(compareNumbers(a, b) == 0);
      }
      when (a) {
        is CelNull -> celBool(b is CelNull);
        is CelBool -> celBool(b is CelBool && a.value == (b as CelBool).value orelse false);
        is CelString -> celBool(b is CelString && a.value == (b as CelString).value orelse false);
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
