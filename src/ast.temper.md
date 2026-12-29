# Expressions

A parsed CEL expression is a tree of `CelExpr` nodes, the same shapes as
CEL's own `cel.expr.Expr`: literals, identifiers, field selection,
calls, list and map literals, message literals, and comprehensions.
Operators are calls with CEL's names for them (`_+_`, `_[_]`, `!_`,
`@in`, and so on), and the [macros](parser.temper.md#macros) expand to
comprehensions as they're parsed.

Each node keeps `offset`, where it starts in the source, in code points
from the start. The tree is internal: a `CelProgram` keeps it private.

    sealed interface CelExpr {
      public get offset(): Int;
    }

A literal's `cost` is what building it would cost (see
[cost](cost.temper.md)): 0 for a scalar, more for a list or map
literal folded into a constant, below.

    class CelLiteral(public offset: Int, public value: CelValue, public cost: Int = 0) extends CelExpr {}

An identifier, possibly qualified by dots in the source; `name` starts
with `.` for a name written with a leading dot, which resolves only at
the root, not in the container or among comprehension variables.

    class CelIdent(public offset: Int, public name: String) extends CelExpr {}

`operand.field`, or with `testOnly`, `has(operand.field)`, or with
`optional`, `operand.?field` (see [optionals](optional.temper.md)).

    class CelSelect(
      public offset: Int,
      public operand: CelExpr,
      public field: String,
      public testOnly: Boolean,
      public optional: Boolean = false,
    ) extends CelExpr {}

A call of a function, as `f(args)`, or on a receiver, as
`target.f(args)`.

    class CelCall(
      public offset: Int,
      public target: CelExpr?,
      public function: String,
      public args: List<CelExpr>,
    ) extends CelExpr {}

A list or map literal's `optionals` say which elements or entries are
optional, written `[?e]` and `{?k: e}`, which add `e`'s value only if
it has one; they're empty when none is.

    class CelListExpr(
      public offset: Int,
      public elements: List<CelExpr>,
      public optionals: List<Boolean> = [],
    ) extends CelExpr {}

    class CelMapExpr(
      public offset: Int,
      public keys: List<CelExpr>,
      public values: List<CelExpr>,
      public optionals: List<Boolean> = [],
    ) extends CelExpr {}

Whether item `i` is optional, by `optionals`.

    let isOptionalItem(optionals: List<Boolean>, i: Int): Boolean {
      i < optionals.length && optionals[i]
    }

A list or map literal whose elements are all constants is itself a
constant: the parser makes it with `listExpr` and `mapExpr`, which
build its value once, as a `CelLiteral`, instead of a node that builds
it on every evaluation. Values are immutable, so every evaluation can
share it. A map that would be an error (a repeated key, or a key of
the wrong type) stays a `CelMapExpr`, giving its error when evaluated,
as before. Nested literals fold from the inside out, so
`[[1, 2], x]` keeps a prebuilt `[1, 2]`.

    let listExpr(offset: Int, elements: List<CelExpr>, optionals: List<Boolean> = []): CelExpr {
      if (!optionals.isEmpty) { return new CelListExpr(offset, elements, optionals); }
      let values = literalValues(elements);
      if (values == null) {
        new CelListExpr(offset, elements)
      } else {
        new CelLiteral(offset, new CelList(values), listCreateCost + literalCosts(elements))
      }
    }

    let mapExpr(offset: Int, keys: List<CelExpr>, values: List<CelExpr>, optionals: List<Boolean> = []): CelExpr {
      if (!optionals.isEmpty) { return new CelMapExpr(offset, keys, values, optionals); }
      let k = literalValues(keys);
      let v = literalValues(values);
      if (k != null && v != null) {
        let map = celMapOf(k, v);
        if (!(map is CelError)) {
          return new CelLiteral(offset, map, mapCreateCost + literalCosts(keys) + literalCosts(values));
        }
      }
      new CelMapExpr(offset, keys, values)
    }

What building the literals `exprs` costs: the lists and maps among
them, nested ones too.

    let literalCosts(exprs: List<CelExpr>): Int {
      var sum = 0;
      for (let e of exprs) {
        when (e) {
          is CelLiteral -> sum += e.cost;
          else -> do {}
        }
      }
      sum
    }

The values of `exprs`, or null unless all are literals.

    let literalValues(exprs: List<CelExpr>): List<CelValue>? {
      let out = new ListBuilder<CelValue>();
      for (let e of exprs) {
        when (e) {
          is CelLiteral -> out.add(e.value);
          else -> return null;
        }
      }
      out.toList()
    }

`Type{field: value, ...}`, a message literal: of a type an extension
makes, such as Kubernetes' [mutations'](ext-k8s-mutation.temper.md)
`Object`, or else an error.

    class CelStructExpr(
      public offset: Int,
      public typeName: String,
      public fields: List<String>,
      public values: List<CelExpr>,
    ) extends CelExpr {}

A comprehension, which the macros expand to: for each element of
`iterRange` (each key, for a map), bound to `iterVar`, while
`loopCondition` holds, set `accuVar` to `loopStep`, starting from
`accuInit`; then evaluate `result`. With a second variable `iterVar2`,
from the [two-variable](ext-comprehensions.temper.md) macros,
`iterVar` is each index of a list, or key of a map, and `iterVar2` its
item, or value.

    class CelComprehension(
      public offset: Int,
      public iterVar: String,
      public iterRange: CelExpr,
      public accuVar: String,
      public accuInit: CelExpr,
      public loopCondition: CelExpr,
      public loopStep: CelExpr,
      public result: CelExpr,
      public iterVar2: String? = null,
    ) extends CelExpr {}

A [block](ext-block.temper.md), cel-go's `cel.@block`: `result`, in
which `@index0` and on name the values of `slots`, each run when
first used.

    class CelBlock(public offset: Int, public slots: List<CelExpr>, public result: CelExpr) extends CelExpr {}
