# Type checker

The checker gives a parsed expression its static type, from the
[declarations](declarations.temper.md) in its environment, following
the language definition's "Gradual Type Checking", with cel-go's
choices where it's silent. It never changes a value: it only rejects
expressions that can't be right, before they run. `CelProgram.compile`
checks whenever its environment has declarations (see
[the design](../docs/checker-design.md)).

## Errors

The checker reports every error it finds, in source order: each a
`CelCheckIssue` with its message, its offset in code points, and its
line and column, counted from 1 (a column in code points too).

    export class CelCheckIssue(
      public message: String,
      public offset: Int,
      public line: Int,
      public column: Int,
    ) {}

A `CelCheckError` holds them all, with the source they're in, and has
the first one's message as its own. `format()` writes them as cel-go
does, each with its source line and a caret under its column:

```text
ERROR: <input>:1:5: undeclared reference to 'y' (in container '')
 | x + y
 | ....^
```

    export class CelCheckError(
      public issues: List<CelCheckIssue>,
      public source: String,
    ) extends CelvetError {
      public get message(): String { issues[0].message }

      public format(): String {
        issues.join("\n", fn (i: CelCheckIssue): String { formatIssue(source, i.line, i.column, i.message) })
      }

      public toString(): String { message }
    }

    let issueAt(source: String, message: String, offset: Int): CelCheckIssue {
      let at = positionAt(source, offset);
      new CelCheckIssue(message, offset, at.line, at.column)
    }

The type of `expr`, or a `CelCheckError` with everything wrong in it.
Type parameters left unbound at the end are `dyn`. The ids of the
host's overloads that calls may use go in `used`, so evaluation can
make sure each has an implementation.

    let checkExpr(
      source: String,
      expr: CelExpr,
      container: String,
      declarations: CelDeclarations,
      used: MapBuilder<String, Boolean>,
      builtins: Builtins,
    ): CelTypeSpec throws CelCheckError {
      let checker = new Checker(source, container, declarations, used, builtins);
      let t = checker.check(expr, null);
      let issues = checker.issues.toList();
      if (!issues.isEmpty) {
        let sorted = issues.sorted { (a: CelCheckIssue, b: CelCheckIssue): Int => a.offset - b.offset };
        throw new CelCheckError(sorted, source);
      }
      checker.substitute(t, true)
    }

## Scopes

Comprehension variables, innermost first, with their types.

    class TypeScope(
      public name: String,
      public type: CelTypeSpec,
      public parent: TypeScope?,
    ) {}

    let findLocalType(scope: TypeScope?, name: String): CelTypeSpec? {
      if (scope == null) { return null; }
      if (scope.name == name) { return scope.type; }
      findLocalType(scope.parent, name)
    }

    let orElse(t: CelTypeSpec?, fallback: CelTypeSpec): CelTypeSpec {
      if (t == null) { fallback } else { t }
    }

A substitution made for a type parameter, and what it replaced, so a
failed attempt to assign one type to another can be undone.

    class Undo(public name: String, public previous: CelTypeSpec?) {}

## The checker

Type parameters are bound in `bindings` as checking goes: a call's
overloads get fresh parameters, named `%0`, `%1`, and so on (no CEL
name has `%`), which its arguments bind.

    class Checker {
      private source: String;
      private container: String;
      private variables: Map<String, CelTypeSpec>;
      private functions: Map<String, List<CelOverload>>;
      public issues: ListBuilder<CelCheckIssue>;
      private bindings: MapBuilder<String, CelTypeSpec>;
      private trail: ListBuilder<Undo>;
      private var fresh: Int;
      private used: MapBuilder<String, Boolean>;
      private builtinIds: Map<String, Boolean>;
      private builtins: Builtins;

      public constructor(source: String, container: String, declarations: CelDeclarations, used: MapBuilder<String, Boolean>, builtins: Builtins) {
        let variables = new MapBuilder<String, CelTypeSpec>();
        for (let v of standardVariables) { variables.set(v.name, v.type); }
        for (let t of builtins.types) { variables.set(t.name, CelTypeSpec.typeOf(t)); }
        for (let v of declarations.variables) { variables.set(v.name, v.type); }
        let functions = new MapBuilder<String, ListBuilder<CelOverload>>();
        for (let f of builtins.functions) { addOverloads(functions, f); }
        for (let f of declarations.functions) { addOverloads(functions, f); }
        let frozen = new MapBuilder<String, List<CelOverload>>();
        for (let entry of functions.toList()) { frozen.set(entry.key, entry.value.toList()); }
        this.source = source;
        this.container = container;
        this.variables = variables.toMap();
        this.functions = frozen.toMap();
        this.issues = new ListBuilder<CelCheckIssue>();
        this.bindings = new MapBuilder<String, CelTypeSpec>();
        this.trail = new ListBuilder<Undo>();
        this.fresh = 0;
        this.used = used;
        this.builtinIds = builtins.ids;
        this.builtins = builtins;
      }

      private error(message: String, offset: Int): CelTypeSpec {
        issues.add(issueAt(source, message, offset));
        CelTypeSpec.dynType
      }

The type of `e`, perhaps with type parameters still to be bound. An
error is reported, and gives `dyn`, so it doesn't cascade.

      public check(e: CelExpr, scope: TypeScope?): CelTypeSpec {
        when (e) {
          is CelLiteral -> valueType(e.value);
          is CelIdent -> ident(e, scope);
          is CelSelect -> select(e, scope);
          is CelCall -> call(e, scope);
          is CelListExpr -> do {
            var element: CelTypeSpec? = null;
            for (var i = 0; i < e.elements.length; i += 1) {
              let item = e.elements[i];
              element = join(element, itemType(item, check(item, scope), isOptionalItem(e.optionals, i)));
            }
            CelTypeSpec.listOf(orElse(element, newParam()))
          }
          is CelMapExpr -> do {
            var key: CelTypeSpec? = null;
            var value: CelTypeSpec? = null;
            for (var i = 0; i < e.keys.length; i += 1) {
              key = join(key, check(e.keys[i], scope));
              let v = e.values[i];
              value = join(value, itemType(v, check(v, scope), isOptionalItem(e.optionals, i)));
            }
            CelTypeSpec.mapOf(orElse(key, newParam()), orElse(value, newParam()))
          }
          is CelComprehension -> comprehension(e, scope);
          is CelBlock -> do {
            // Each slot sees those before it, by its own type.
            var slots: TypeScope? = scope;
            for (var i = 0; i < e.slots.length; i += 1) {
              slots = new TypeScope("${slotPrefix}${i.toString()}", check(e.slots[i], slots), slots);
            }
            check(e.result, slots)
          }
          is CelStructExpr -> messageLiteral(e, scope);
          else -> CelTypeSpec.dynType;
        }
      }

A message literal's type is its extension's, for a type one makes,
and each field's value must fit the field.

      private messageLiteral(e: CelStructExpr, scope: TypeScope?): CelTypeSpec {
        let owner = builtins.messageOwner(e.typeName, container);
        for (var i = 0; i < e.values.length; i += 1) {
          let t = check(e.values[i], scope);
          if (owner == null) { continue; }
          let field = owner.extension.messageField(owner.name, e.fields[i]);
          if (field == null) {
            error("undefined field '${e.fields[i]}'", e.offset);
          } else if (!isAssignable(field, t)) {
            error("expected type of field '${e.fields[i]}' is '${display(field)}' but provided type is '${display(t)}'", e.offset);
          }
        }
        if (owner == null) {
          return error("undeclared reference to '${e.typeName}' (in container '${container}')", e.offset);
        }
        owner.type
      }

An item's type in a list or map literal: for an optional one (`[?e]`,
`{?k: e}`), what `e`'s optional holds (or `e`'s own type, when it's
`dyn` or a parameter, as in cel-go).

      private itemType(e: CelExpr, t: CelTypeSpec, optional: Boolean): CelTypeSpec {
        if (!optional) { return t; }
        let r = substitute(t, false);
        if (isOptionalType(r)) { return r.parameters[0]; }
        if (isDynType(r) || r.isParameter) { return r; }
        error("expected type '${display(CelTypeSpec.optionalOf(r))}' but found '${display(r)}'", e.offset)
      }

A constant's type. Lists and maps of constants are folded into
constants as they're parsed, so their types are joined here as their
literals' would be.

      private valueType(v: CelValue): CelTypeSpec {
        when (v) {
          is CelNull -> CelTypeSpec.nullType;
          is CelBool -> CelTypeSpec.boolType;
          is CelInt -> CelTypeSpec.intType;
          is CelUint -> CelTypeSpec.uintType;
          is CelDouble -> CelTypeSpec.doubleType;
          is CelString -> CelTypeSpec.stringType;
          is CelBytes -> CelTypeSpec.bytesType;
          is CelTimestamp -> CelTypeSpec.timestampType;
          is CelDuration -> CelTypeSpec.durationType;
          is CelList -> do {
            var element: CelTypeSpec? = null;
            for (let item of v.items) { element = join(element, valueType(item)); }
            CelTypeSpec.listOf(orElse(element, newParam()))
          }
          is CelMap -> do {
            var key: CelTypeSpec? = null;
            var value: CelTypeSpec? = null;
            for (var i = 0; i < v.keys.length; i += 1) {
              key = join(key, valueType(v.keys[i]));
              value = join(value, valueType(v.values[i]));
            }
            CelTypeSpec.mapOf(orElse(key, newParam()), orElse(value, newParam()))
          }
          else -> CelTypeSpec.dynType;
        }
      }

### Names

As at run time: a comprehension variable, unless the name has a
leading dot, then the name in the container and outward.

      private ident(e: CelIdent, scope: TypeScope?): CelTypeSpec {
        if (!startsWithText(e.name, ".")) {
          let local = findLocalType(scope, e.name);
          if (local != null) { return local; }
        }
        lookupVariable(e.name) ??
          error("undeclared reference to '${withoutDot(e.name)}' (in container '${container}')", e.offset)
      }

      private lookupVariable(name: String): CelTypeSpec? {
        if (startsWithText(name, ".")) { return variables.get(withoutDot(name)) orelse null; }
        var prefix = container;
        while (prefix != "") {
          let found = variables.get("${prefix}.${name}") orelse null;
          if (found != null) { return found; }
          prefix = parentName(prefix);
        }
        variables.get(name) orelse null
      }

      private lookupFunction(name: String): List<CelOverload>? {
        functions.get(name) orelse null
      }

### Selection

`a.b.c` may be a qualified variable, as at run time. Otherwise a map's
field has its value type, an object's its field's type, and `dyn`'s
is `dyn`; other types have no fields. An object has only the fields
its type declares, even under `has(...)`, which is a `bool`. Selecting
from an `optional_type(T)` selects from `T`, and gives an optional, as
`.?` does.

      private select(e: CelSelect, scope: TypeScope?): CelTypeSpec {
        if (!e.testOnly) {
          let name = qualifiedName(e);
          if (name != null && (startsWithText(name, ".") || findLocalType(scope, firstPart(name)) == null)) {
            let found = lookupVariable(name);
            if (found != null) { return found; }
          }
        }
        let checked = substitute(check(e.operand, scope), false);
        let throughOptional = isOptionalType(checked);
        let operand = if (throughOptional) { substitute(checked.parameters[0], false) } else { checked };
        let field = if (operand.fields != null) {
          objectField(operand, e.field)?.type ?? error("undefined field '${e.field}'", e.offset)
        } else if (operand.name == "map" && !operand.isParameter) {
          operand.parameters[1]
        } else if (operand.isParameter) {
          isAssignable(CelTypeSpec.dynType, operand);
          CelTypeSpec.dynType
        } else if (isDynType(operand)) {
          CelTypeSpec.dynType
        } else {
          error("type '${display(operand)}' does not support field selection", e.offset)
        };
        if (e.testOnly) {
          CelTypeSpec.boolType
        } else if (throughOptional || e.optional) {
          CelTypeSpec.optionalOf(field)
        } else {
          field
        }
      }

### Calls

A call's type is its overload's result. Every overload whose
parameters its arguments can take is kept, since `dyn` arguments may
match several; when their results differ, the call is `dyn`.

      private call(e: CelCall, scope: TypeScope?): CelTypeSpec {
        let args = new ListBuilder<CelTypeSpec>();
        let target = e.target;
        if (target != null) { args.add(check(target, scope)); }
        for (let a of e.args) { args.add(check(a, scope)); }
        let overloads = lookupFunction(e.function);
        if (overloads == null) {
          return error("undeclared reference to '${e.function}' (in container '${container}')", e.offset);
        }
        let argTypes = args.toList();
        let isMember = target != null;
        var result: CelTypeSpec? = null;
        for (let o of overloads) {
          if (o.member != isMember || o.parameters.length != argTypes.length) { continue; }
          let renamed = new MapBuilder<String, CelTypeSpec>();
          let params = o.parameters.map { (p: CelTypeSpec): CelTypeSpec => instantiate(p, renamed) };
          if (isAssignableList(argTypes, params)) {
            if (!builtinIds.has(o.id)) { used.set(o.id, true); }
            let r = substitute(instantiate(o.result, renamed), false);
            let previous = result;
            result = if (previous == null) {
              r
            } else if (isDynType(previous) || sameType(previous, r)) {
              previous
            } else {
              CelTypeSpec.dynType
            };
          }
        }
        let found = result;
        if (found == null) {
          let shown = argTypes.map { (t: CelTypeSpec): String => display(t) };
          let text = if (isMember) {
            "${shown[0]}.(${shown.slice(1, shown.length).join(", ", fn (s: String): String { s })})"
          } else {
            "(${shown.join(", ", fn (s: String): String { s })})"
          };
          return error("found no matching overload for '${e.function}' applied to '${text}'", e.offset);
        }
        found
      }

An overload's type with its type parameters replaced by fresh ones,
the same fresh one for each name.

      private instantiate(t: CelTypeSpec, renamed: MapBuilder<String, CelTypeSpec>): CelTypeSpec {
        if (t.isParameter) {
          let found = renamed.get(t.name) orelse null;
          if (found != null) { return found; }
          let p = newParam();
          renamed.set(t.name, p);
          return p;
        }
        if (t.parameters.isEmpty) { return t; }
        rebuild(t, t.parameters.map { (p: CelTypeSpec): CelTypeSpec => instantiate(p, renamed) })
      }

      private newParam(): CelTypeSpec {
        let p = CelTypeSpec.param("%${fresh.toString()}");
        fresh += 1;
        p
      }

### Comprehensions

The variable ranges over a list's elements or a map's keys; over
`dyn`, or a parameter still free (as for `[]`), it's `dyn`. With two
variables, they're a list's `int` index and its item, a map's key and
value, or `dyn` and `dyn`. The loop condition must be a `bool`, and the
step keep the accumulator's type.

      private comprehension(e: CelComprehension, scope: TypeScope?): CelTypeSpec {
        let range = substitute(check(e.iterRange, scope), false);
        let accuType = check(e.accuInit, scope);
        let accuScope = new TypeScope(e.accuVar, accuType, scope);
        let varType = if (!range.isParameter && (range.name == "list" || range.name == "map")) {
          range.parameters[0]
        } else if (range.isParameter || isDynType(range)) {
          isAssignable(CelTypeSpec.dynType, range);
          CelTypeSpec.dynType
        } else {
          error("expression of type '${display(range)}' cannot be the range of a comprehension (must be list, map, or dynamic)", e.iterRange.offset)
        };
        let iterVar2 = e.iterVar2;
        let loopScope = if (iterVar2 == null) {
          new TypeScope(e.iterVar, varType, accuScope)
        } else {
          // An index and an item, a key and a value, or dyn and dyn.
          let second = if (!range.isParameter && range.name == "map") { range.parameters[1] } else { varType };
          let first = if (!range.isParameter && range.name == "list") { CelTypeSpec.intType } else { varType };
          new TypeScope(iterVar2, second, new TypeScope(e.iterVar, first, accuScope))
        };
        assertType(e.loopCondition, check(e.loopCondition, loopScope), CelTypeSpec.boolType);
        assertType(e.loopStep, check(e.loopStep, loopScope), accuType);
        substitute(check(e.result, accuScope), false)
      }

      private assertType(e: CelExpr, actual: CelTypeSpec, expected: CelTypeSpec): Void {
        if (!isAssignable(expected, actual)) {
          error("expected type '${display(expected)}' but found '${display(actual)}'", e.offset);
        }
      }

## Assignability

Whether a value of type `t1` may be used where `t2` is wanted, binding
type parameters as needed, as cel-go's checker does: `dyn` goes both
ways, `null` goes to opaque types and objects, an object only to the
same object type, and `type(T)` values go to any `type`. A failed
attempt binds nothing.

      private isAssignable(t1: CelTypeSpec, t2: CelTypeSpec): Boolean {
        let mark = trail.length;
        if (assignable(t1, t2)) { return true; }
        undoTo(mark);
        false
      }

      private isAssignableList(l1: List<CelTypeSpec>, l2: List<CelTypeSpec>): Boolean {
        let mark = trail.length;
        for (var i = 0; i < l1.length; i += 1) {
          if (!assignable(l1[i], l2[i])) {
            undoTo(mark);
            return false;
          }
        }
        true
      }

      private assignable(t1: CelTypeSpec, t2: CelTypeSpec): Boolean {
        if (t2.isParameter) {
          let r = substitution(t1, t2);
          if (r == subValid) { return true; }
          if (r == subInvalidBound) { return false; }
        }
        if (t1.isParameter) { return substitution(t2, t1) == subValid; }
        if (isDynType(t1)) {
          // `dyn` given for `list(A)` makes `A` dyn too: `['a'] + dyn([1])` is `list(dyn)`.
          for (let p of t2.parameters) { assignable(t1, p); }
          return true;
        }
        if (isDynType(t2)) { return true; }
        if (t1.name == "null_type") { return t2.name == "null_type" || isOpaque(t2); }
        if (t2.name == "null_type") { return isOpaque(t1); }
        if (t1.name != t2.name) { return false; }
        if (t1.fields != null || t2.fields != null) { return sameType(t1, t2); }
        if (t1.name == "type") {
          // Type values compare whatever their types, binding parameters where they can.
          if (t1.parameters.length == 1 && t2.parameters.length == 1) {
            isAssignable(t1.parameters[0], t2.parameters[0]);
          }
          return true;
        }
        if (t1.parameters.length != t2.parameters.length) { return false; }
        for (var i = 0; i < t1.parameters.length; i += 1) {
          if (!assignable(t1.parameters[i], t2.parameters[i])) { return false; }
        }
        true
      }

Whether `t` may be what parameter `p` stands for, binding `p` to the
more general of the two when it's already bound. `dyn` for a bound
parameter makes it `dyn` without widening what it was bound to, so
`xs == dyn(1)` leaves `xs`'s own element type alone.

      private substitution(t: CelTypeSpec, p: CelTypeSpec): Int {
        if (sameType(t, p)) { return subValid; }
        let bound = bindings.get(p.name) orelse null;
        if (bound != null) {
          if (sameType(t, bound)) { return subValid; }
          if (isDynType(t)) {
            bind(p, CelTypeSpec.dynType);
            return subValid;
          }
          if (assignable(t, bound)) {
            let general = mostGeneral(t, bound);
            if (notReferencedIn(p, general)) { bind(p, general); }
            return subValid;
          }
          return subInvalidBound;
        }
        if (notReferencedIn(p, t)) {
          bind(p, t);
          return subValid;
        }
        subInvalid
      }

      private bind(p: CelTypeSpec, t: CelTypeSpec): Void {
        trail.add(new Undo(p.name, bindings.get(p.name) orelse null));
        bindings.set(p.name, t);
      }

      private undoTo(mark: Int): Void {
        while (trail.length > mark) {
          let u = trail.removeLast();
          let previous = u.previous;
          if (previous == null) {
            bindings.remove(u.name) orelse panic();
          } else {
            bindings.set(u.name, previous);
          }
        }
      }

Whether parameter `p` is free of `t`, so binding it to `t` makes no
cycle.

      private notReferencedIn(p: CelTypeSpec, t: CelTypeSpec): Boolean {
        if (sameType(p, t)) { return false; }
        if (t.isParameter) {
          let bound = bindings.get(t.name) orelse null;
          return bound == null || notReferencedIn(p, bound);
        }
        for (let q of t.parameters) {
          if (!notReferencedIn(p, q)) { return false; }
        }
        true
      }

`t` with its bound parameters replaced, and with free ones `dyn`, if
`toDyn`.

      public substitute(t: CelTypeSpec, toDyn: Boolean): CelTypeSpec {
        let r = resolve(t);
        if (r.isParameter) { return if (toDyn) { CelTypeSpec.dynType } else { r }; }
        if (r.parameters.isEmpty) { return r; }
        rebuild(r, r.parameters.map { (q: CelTypeSpec): CelTypeSpec => substitute(q, toDyn) })
      }

`t`, or what it's bound to, followed through bound parameters.

      private resolve(t: CelTypeSpec): CelTypeSpec {
        var r = t;
        while (r.isParameter) {
          let bound = bindings.get(r.name) orelse null;
          if (bound == null) { break; }
          r = bound;
        }
        r
      }

A type in messages, with bound parameters replaced and free ones as
`dyn`.

      private display(t: CelTypeSpec): String { substitute(t, true).toString() }

## Joins

A list's element type, a map's key and value types: the join of their
elements', most general, so `[1, 'a']` is `list(dyn)`, and `[[], [1]]`
is `list(list(int))`. With `dyn` on either side the join is `dyn`,
binding nothing, so `[dyn(1), x]` leaves `x`'s type alone.

      private join(previous: CelTypeSpec?, current: CelTypeSpec): CelTypeSpec {
        if (previous == null) { return current; }
        if (isDynType(resolve(previous)) || isDynType(resolve(current))) { return CelTypeSpec.dynType; }
        if (isAssignable(previous, current)) { mostGeneral(previous, current) } else { CelTypeSpec.dynType }
      }

The more general of two assignable types, parameter by parameter:
`map(dyn, int)` and `map(string, dyn)` give `map(dyn, dyn)`, and
types of different kinds `dyn`. A free parameter is the most general
of all.

      private mostGeneral(t1: CelTypeSpec, t2: CelTypeSpec): CelTypeSpec {
        let a = resolve(t1);
        let b = resolve(t2);
        if (a.isParameter) { return a; }
        if (b.isParameter) { return b; }
        if (isDynType(a) || isDynType(b)) { return CelTypeSpec.dynType; }
        // `null` goes to opaque types, so `[optional.of(1), null]` is `list(optional_type(int))`.
        if (a.name == "null_type" && isOpaque(b)) { return b; }
        if (b.name == "null_type" && isOpaque(a)) { return a; }
        if (a.name != b.name || (a.fields != null || b.fields != null) && !sameType(a, b)) { return CelTypeSpec.dynType; }
        if (a.parameters.length != b.parameters.length) {
          return if (a.name == "type") { CelTypeSpec.typeType } else { CelTypeSpec.dynType };
        }
        if (a.parameters.isEmpty) { return a; }
        let params = new ListBuilder<CelTypeSpec>();
        for (var i = 0; i < a.parameters.length; i += 1) {
          params.add(mostGeneral(a.parameters[i], b.parameters[i]));
        }
        rebuild(a, params.toList())
      }
    }

    let subValid = 0;
    let subInvalid = 1;
    let subInvalidBound = 2;

`t`'s kind of type, with `parameters`.

    let rebuild(t: CelTypeSpec, parameters: List<CelTypeSpec>): CelTypeSpec {
      when (t.name) {
        "list" -> CelTypeSpec.listOf(parameters[0]);
        "map" -> CelTypeSpec.mapOf(parameters[0], parameters[1]);
        "type" -> CelTypeSpec.typeOf(parameters[0]);
        else -> CelTypeSpec.opaque(t.name, parameters);
      }
    }

    let addOverloads(functions: MapBuilder<String, ListBuilder<CelOverload>>, f: CelFunction): Void {
      if (!functions.has(f.name)) { functions.set(f.name, new ListBuilder<CelOverload>()); }
      (functions.get(f.name) orelse panic()).addAll(f.overloads);
    }

## Tests

Beside the conformance suite's `type_deduction` cases: declarations,
result types, and errors with their positions.

    let tInt64 = CelTypeSpec.intType;
    let tText = CelTypeSpec.stringType;

An environment declaring `vars` and `funs`.

    let declaring(vars: List<CelVariable>, funs: List<CelFunction> = []): CelEnv {
      { declarations: new CelDeclarations(vars, funs), extensions: celGoExtensions() }
    }

The result type of `source` checked in `env`, or its errors, each as
`line:column: message`.

    let checked(source: String, env: CelEnv = declaring([])): String {
      do {
        let program = CelProgram.compile(source, env);
        program.resultType.toString()
      } catch (e) {
        issuesText(e)
      }
    }

    let issuesText(e: CelvetError): String {
      when (e) {
        is CelCheckError -> e.issues.join("; ", fn (i: CelCheckIssue): String {
          "${i.line.toString()}:${i.column.toString()}: ${i.message}"
        });
        is CelSyntaxError -> "syntax error: ${e.toString()}";
        else -> "error";
      }
    }

    test("unchecked programs are dyn") {
      assert((CelProgram.compile("1 + 2") orelse panic()).resultType.toString() == "dyn");
    }

    test("result types") {
      assert(checked("1 + 2") == "int");
      assert(checked("1u * 2u") == "uint");
      assert(checked("'a' + 'b'") == "string");
      assert(checked("[1, 2]") == "list(int)");
      assert(checked("[1, 'a']") == "list(dyn)");
      assert(checked("[]") == "list(dyn)");
      assert(checked("{}") == "map(dyn, dyn)");
      assert(checked("{'a': [1]}") == "map(string, list(int))");
      assert(checked("1 < 2.0") == "bool");
      assert(checked("type(1)") == "type(int)");
      assert(checked("int") == "type(int)");
      assert(checked("dyn(1) + 1") == "int");
      assert(checked("[1, 2].map(x, x * 2)") == "list(int)");
      assert(checked("[1, 2].filter(x, x > 1)") == "list(int)");
      assert(checked("[1, 2].all(x, x > 1)") == "bool");
      assert(checked("{'a': 1}.exists_one(k, k == 'a')") == "bool");
      assert(checked("'abc'.size()") == "int");
      assert(checked("true ? 1 : 2") == "int");
    }

    test("variables") {
      let env = declaring([
        new CelVariable("x", tInt64),
        new CelVariable("m", CelTypeSpec.mapOf(tText, CelTypeSpec.listOf(tInt64))),
        new CelVariable("a.b", tText),
        new CelVariable("d", CelTypeSpec.dynType),
      ]);
      assert(checked("x + 1", env) == "int");
      assert(checked("m.k", env) == "list(int)");
      assert(checked("m['k'][0]", env) == "int");
      assert(checked("has(m.k)", env) == "bool");
      assert(checked("a.b", env) == "string");
      assert(checked("d.e.f", env) == "dyn");
      assert(checked("d + 1", env) == "int");
      assert(checked("[x].map(x, x)", env) == "list(int)");
    }

    test("container") {
      let env: CelEnv = {
        container: "acme.app",
        declarations: new CelDeclarations([new CelVariable("acme.limit", tInt64)]),
      };
      assert(checked("limit", env) == "int");
      assert(checked(".acme.limit", env) == "int");
    }

    test("host functions") {
      let env = declaring([], [
        new CelFunction("fn", [new CelOverload("fn_string_int", [tText, tInt64], tText)]),
        new CelFunction("twice", [new CelOverload("string_twice", [tText], tText, true)]),
        new CelFunction("first", [new CelOverload("first_list", [CelTypeSpec.listOf(CelTypeSpec.param("T"))], CelTypeSpec.param("T"))]),
      ]);
      assert(checked("fn('abc', 123)", env) == "string");
      assert(checked("'a'.twice()", env) == "string");
      assert(checked("first(['a'])", env) == "string");
      assert(checked("first([1]) + first([2])", env) == "int");
      assert(checked("fn(1, 2)", env) == "1:1: found no matching overload for 'fn' applied to '(int, int)'");
      assert(checked("twice('a')", env) == "1:1: found no matching overload for 'twice' applied to '(string)'");
      assert(checked("(1).twice()", env) == "1:4: found no matching overload for 'twice' applied to 'int.()'");
    }

Every error is reported, in source order, at its line and column.

    test("errors") {
      let env = declaring([new CelVariable("x", tInt64)]);
      assert(checked("y", env) == "1:1: undeclared reference to 'y' (in container '')");
      assert(checked("x + 'a'", env) == "1:3: found no matching overload for '_+_' applied to '(int, string)'");
      assert(checked("y + 1 == z", env) == "1:1: undeclared reference to 'y' (in container ''); 1:10: undeclared reference to 'z' (in container '')");
      assert(checked("x &&\n  y", env) == "1:3: found no matching overload for '_&&_' applied to '(int, dyn)'; 2:3: undeclared reference to 'y' (in container '')");
      assert(checked("x.f", env) == "1:2: type 'int' does not support field selection");
      assert(checked("x.all(i, i)", env) == "1:1: expression of type 'int' cannot be the range of a comprehension (must be list, map, or dynamic)");
      assert(checked("f(1)", env) == "1:1: undeclared reference to 'f' (in container '')");
      assert(checked("1 == 1u") == "1:3: found no matching overload for '_==_' applied to '(int, uint)'");
    }

`format()` adds cel-go's snippet of each line, with a caret under the
column.

    test("formatted errors") {
      let report = do {
        let program = CelProgram.compile("1 +\n  'a' + y", declaring([]));
        "compiled to ${program.resultType.toString()}"
      } catch (e) {
        when (e) {
          is CelCheckError -> e.format();
          else -> "other error";
        }
      };
      assert(report == "ERROR: <input>:1:3: found no matching overload for '_+_' applied to '(int, string)'\n | 1 +\n | ..^\nERROR: <input>:2:9: undeclared reference to 'y' (in container '')\n |   'a' + y\n | ........^") { report }
    }

A checked program evaluates as an unchecked one does.

    test("checked programs evaluate") {
      let env = declaring([new CelVariable("x", tInt64)]);
      let program = CelProgram.compile("[x, 2].map(i, i * x)", env) orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("x", new CelInt(3i64));
      assert((program.evaluate(vars) orelse panic()).toString() == "[9, 6]");
      assert(program.resultType.toString() == "list(int)");
    }

The checker recurses no deeper than the parser allows, so the deepest
expression that parses checks without overflowing any host's stack.

    test("deep expressions check") {
      let open = new StringBuilder();
      let close = new StringBuilder();
      for (var i = 0; i < 95; i += 1) {
        open.append("[");
        close.append("]");
      }
      let source = "${open.toString()}1${close.toString()}";
      assert(startsWithText(checked(source), "list(list(list("));
      let sum = new StringBuilder();
      sum.append("1");
      for (var i = 0; i < 95; i += 1) { sum.append(" + 1"); }
      assert(checked(sum.toString()) == "int");
    }
