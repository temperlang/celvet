# Parser

Text to a [`CelExpr`](ast.temper.md), following the grammar in CEL's
[language definition](../vendor/cel-spec/doc/langdef.md#syntax): a
lexer makes tokens, and a recursive-descent parser builds the tree,
reading binary operators by precedence climbing. The first syntax
error stops it, with its offset.

Celvet's errors share one root, `CelvetError`: a `CelSyntaxError`
here, and a [`CelEvaluationError`](eval.temper.md) when a program runs.
A `CelSyntaxError` says why source text isn't CEL, and where: its
offset counts code points from the start, so it's the same in every
language, and its line and column count from 1, a column in code
points too, as the [checker's issues](checker.temper.md#errors) do.
`format()` shows it as cel-go does, under its source line.

    export sealed interface CelvetError extends Error {}

    export class CelSyntaxError(
      public message: String,
      public offset: Int,
      public line: Int,
      public column: Int,
      /** The source text it's in. */
      public source: String,
    ) extends CelvetError {
      public format(): String { formatIssue(source, line, column, message) }

      public toString(): String { "${message} at ${offset.toString()}" }
    }

The error `message` at `offset` in `source`, with its line and column.

    let syntaxError(source: String, message: String, offset: Int): CelSyntaxError {
      let at = positionAt(source, offset);
      new CelSyntaxError(message, offset, at.line, at.column, source)
    }

A line and column, from 1, at an offset in code points.

    class TextPosition(public line: Int, public column: Int) {}

    let positionAt(source: String, offset: Int): TextPosition {
      var line = 1;
      var column = 1;
      var n = 0;
      var i = String.begin;
      while (n < offset && source.hasIndex(i)) {
        if (source[i] == char'\n') {
          line += 1;
          column = 1;
        } else {
          column += 1;
        }
        n += 1;
        i = source.next(i);
      }
      new TextPosition(line, column)
    }

An error as cel-go formats it: where, why, the source line, and a
caret under the column.

    let formatIssue(source: String, line: Int, column: Int, message: String): String {
      let text = source.split("\n")[line - 1];
      let caret = new StringBuilder();
      for (var c = 1; c < column; c += 1) { caret.append("."); }
      "ERROR: <input>:${line.toString()}:${column.toString()}: ${message}\n | ${text}\n | ${caret.toString()}^"
    }

## Tokens

    let tokEnd = 0;
    let tokIdent = 1;
    let tokNumber = 2;
    let tokString = 3;
    let tokBytes = 4;
    let tokPunct = 5;
    // A `quoted` field name, in backticks.
    let tokQuoted = 6;

`text` is the identifier, the punctuation, or the number as written;
strings carry their value, and bytes their octets.

    class Token(
      public kind: Int,
      public text: String,
      public offset: Int,
      public bytes: List<Int>,
    ) {}

    let noBytes: List<Int> = [];

The words that can't be identifiers: CEL's keywords, which can't be
field names either, and words kept for languages that embed CEL.

    let keywords = ["false", "in", "null", "true"];
    let reservedWords = [
      "as", "break", "const", "continue", "else", "for", "function", "if", "import",
      "let", "loop", "namespace", "package", "return", "var", "void", "while",
    ];

    let isOneOf(word: String, words: List<String>): Boolean {
      for (let w of words) {
        if (w == word) { return true; }
      }
      false
    }

## Lexer

    let isDigit(c: Int): Boolean { c >= char'0' && c <= char'9' }
    let isHexDigit(c: Int): Boolean {
      isDigit(c) || c >= char'a' && c <= char'f' || c >= char'A' && c <= char'F'
    }
    let hexValue(c: Int): Int {
      if (isDigit(c)) { c - char'0' } else if (c >= char'a') { c - char'a' + 10 } else { c - char'A' + 10 }
    }
    let isIdentStart(c: Int): Boolean {
      c >= char'a' && c <= char'z' || c >= char'A' && c <= char'Z' || c == char'_'
    }
    let isIdentPart(c: Int): Boolean { isIdentStart(c) || isDigit(c) }

    class Lexer(private source: String) {
      private var pos: StringIndex = String.begin;
      private var offset: Int = 0;

      private peekAt(n: Int): Int {
        var i = pos;
        for (var k = 0; k < n; k += 1) {
          if (!source.hasIndex(i)) { return -1; }
          i = source.next(i);
        }
        if (source.hasIndex(i)) { source[i] } else { -1 }
      }

      private peek(): Int { peekAt(0) }

      private advance(): Int {
        let c = source[pos];
        pos = source.next(pos);
        offset += 1;
        c
      }

The error at `at`, for `throw fail(...)`.

      private fail(message: String, at: Int): CelSyntaxError {
        syntaxError(source, message, at)
      }

      public tokens(): List<Token> throws CelSyntaxError {
        let out = new ListBuilder<Token>();
        while (true) {
          skipSpace();
          let start = offset;
          let startPos = pos;
          let c = peek();
          if (c < 0) {
            out.add(new Token(tokEnd, "", start, noBytes));
            break;
          }
          if (c == char'"' || c == char'\'') {
            out.add(try stringToken(start, false, false));
          } else if ((c == char'r' || c == char'R') && isQuote(peekAt(1))) {
            advance();
            out.add(try stringToken(start, true, false));
          } else if ((c == char'b' || c == char'B') && isQuote(peekAt(1))) {
            advance();
            out.add(try stringToken(start, false, true));
          } else if ((c == char'b' || c == char'B') && (peekAt(1) == char'r' || peekAt(1) == char'R') && isQuote(peekAt(2))) {
            advance();
            advance();
            out.add(try stringToken(start, true, true));
          } else if (isIdentStart(c)) {
            while (isIdentPart(peek())) { advance(); }
            out.add(new Token(tokIdent, source.slice(startPos, pos), start, noBytes));
          } else if (isDigit(c) || c == char'.' && isDigit(peekAt(1))) {
            out.add(try numberToken(start, startPos));
          } else if (c == char'`') {
            advance();
            let nameStart = pos;
            while (peek() >= 0 && peek() != char'`') {
              let q = peek();
              if (!(isIdentPart(q) || q == char'.' || q == char'-' || q == char'/' || q == char' ')) {
                throw fail("invalid character in quoted identifier", offset);
              }
              advance();
            }
            if (peek() < 0 || pos == nameStart) { throw fail("bad quoted identifier", start); }
            let name = source.slice(nameStart, pos);
            advance();
            out.add(new Token(tokQuoted, name, start, noBytes));
          } else {
            out.add(new Token(tokPunct, try punct(start), start, noBytes));
          }
        }
        out.toList()
      }

      private isQuote(c: Int): Boolean { c == char'"' || c == char'\'' }

      private skipSpace(): Void {
        while (true) {
          let c = peek();
          if (c == char' ' || c == char'\t' || c == char'\n' || c == char'\r' || c == 12) {
            advance();
          } else if (c == char'/' && peekAt(1) == char'/') {
            while (peek() >= 0 && peek() != char'\n') { advance(); }
          } else {
            break;
          }
        }
      }

      private punct(start: Int): String throws CelSyntaxError {
        let c = advance();
        let n = peek();
        let two = if (c == char'=' && n == char'=') {
          "=="
        } else if (c == char'!' && n == char'=') {
          "!="
        } else if (c == char'<' && n == char'=') {
          "<="
        } else if (c == char'>' && n == char'=') {
          ">="
        } else if (c == char'&' && n == char'&') {
          "&&"
        } else if (c == char'|' && n == char'|') {
          "||"
        } else {
          ""
        };
        if (two != "") {
          advance();
          return two;
        }
        let one = String.fromCodePoint(c) orelse "?";
        if ("+-*/%<>!?:.,()[]{}".indexOf(one) is StringIndex) {
          return one;
        }
        throw fail("unexpected character '${one}'", start);
      }

Numbers are kept as written, and read by the parser, which knows whether
a `-` comes before.

      private numberToken(start: Int, startPos: StringIndex): Token throws CelSyntaxError {
        if (peek() == char'0' && (peekAt(1) == char'x' || peekAt(1) == char'X')) {
          advance();
          advance();
          if (!isHexDigit(peek())) { throw fail("invalid hex literal", start); }
          while (isHexDigit(peek())) { advance(); }
        } else {
          while (isDigit(peek())) { advance(); }
          if (peek() == char'.' && isDigit(peekAt(1))) {
            advance();
            while (isDigit(peek())) { advance(); }
          }
          if (peek() == char'e' || peek() == char'E') {
            let sign = peekAt(1);
            if (isDigit(sign) || (sign == char'+' || sign == char'-') && isDigit(peekAt(2))) {
              advance();
              if (!isDigit(peek())) { advance(); }
              while (isDigit(peek())) { advance(); }
            } else {
              throw fail("invalid exponent", start);
            }
          }
        }
        if (peek() == char'u' || peek() == char'U') { advance(); }
        if (isIdentPart(peek())) { throw fail("invalid number", start); }
        new Token(tokNumber, source.slice(startPos, pos), start, noBytes)
      }

### Strings and bytes

A string's value, or with `isBytes`, its octets: the UTF-8 of its text,
except that `\x` and octal escapes give single octets.

      private stringToken(start: Int, raw: Boolean, isBytes: Boolean): Token throws CelSyntaxError {
        let quote = advance();
        let triple = peek() == quote && peekAt(1) == quote;
        if (triple) {
          advance();
          advance();
        }
        let text = new StringBuilder();
        let bytes = new ListBuilder<Int>();
        while (true) {
          let c = peek();
          if (c < 0) { throw fail("unterminated string", start); }
          if (c == quote) {
            if (!triple) {
              advance();
              break;
            }
            if (peekAt(1) == quote && peekAt(2) == quote) {
              advance();
              advance();
              advance();
              break;
            }
          }
          if (!triple && (c == char'\n' || c == char'\r')) { throw fail("newline in string", start); }
          advance();
          if (c != char'\\' || raw) {
            addCodePoint(text, bytes, c, isBytes);
            if (c == char'\\' && raw && peek() == quote && !triple) {
              // A raw string still can't end at a quote after a backslash.
              addCodePoint(text, bytes, advance(), isBytes);
            }
            continue;
          }
          let escapeAt = offset - 1;
          let e = advance();
          if (e == char'x' || e == char'X') {
            let v = try hexDigits(2, escapeAt);
            if (isBytes) { bytes.add(v); } else { addCodePoint(text, bytes, v, false); }
          } else if (e == char'u') {
            addCodePoint(text, bytes, try codePointEscape(4, escapeAt), isBytes);
          } else if (e == char'U') {
            if (isBytes) { throw fail("\\U is not allowed in bytes", escapeAt); }
            addCodePoint(text, bytes, try codePointEscape(8, escapeAt), false);
          } else if (e >= char'0' && e <= char'3') {
            let d1 = advance();
            let d2 = advance();
            if (!(d1 >= char'0' && d1 <= char'7' && d2 >= char'0' && d2 <= char'7')) {
              throw fail("invalid octal escape", escapeAt);
            }
            let v = (e - char'0') * 64 + (d1 - char'0') * 8 + (d2 - char'0');
            if (isBytes) { bytes.add(v); } else { addCodePoint(text, bytes, v, false); }
          } else {
            let v = when (e) {
              char'a' -> 7;
              char'b' -> 8;
              char'f' -> 12;
              char'n' -> 10;
              char'r' -> 13;
              char't' -> 9;
              char'v' -> 11;
              char'\\', char'?', char'"', char'\'', char'`' -> e;
              else -> -1;
            };
            if (v < 0) { throw fail("invalid escape sequence", escapeAt); }
            addCodePoint(text, bytes, v, isBytes);
          }
        }
        if (isBytes) {
          new Token(tokBytes, "", start, bytes.toList())
        } else {
          new Token(tokString, text.toString(), start, noBytes)
        }
      }

      private hexDigits(n: Int, at: Int): Int throws CelSyntaxError {
        var v = 0;
        for (var k = 0; k < n; k += 1) {
          let d = advance();
          if (!isHexDigit(d)) { throw fail("invalid hex escape", at); }
          v = v * 16 + hexValue(d);
        }
        v
      }

      private codePointEscape(n: Int, at: Int): Int throws CelSyntaxError {
        if (n == 8) {
          let high = try hexDigits(4, at);
          let low = try hexDigits(4, at);
          if (high > 0x10) { throw fail("invalid code point", at); }
          let v = high * 65536 + low;
          if (v >= 0xD800 && v <= 0xDFFF) { throw fail("invalid code point", at); }
          return v;
        }
        let v = try hexDigits(n, at);
        if (v >= 0xD800 && v <= 0xDFFF) { throw fail("invalid code point", at); }
        v
      }
    }

    let addCodePoint(text: StringBuilder, bytes: ListBuilder<Int>, c: Int, isBytes: Boolean): Void {
      if (isBytes) {
        utf8Encode(c, bytes);
      } else {
        text.appendCodePoint(c) orelse panic();
      }
    }

    let utf8Encode(c: Int, out: ListBuilder<Int>): Void {
      if (c < 0x80) {
        out.add(c);
      } else if (c < 0x800) {
        out.add(0xC0 | (c >> 6));
        out.add(0x80 | (c & 0x3F));
      } else if (c < 0x10000) {
        out.add(0xE0 | (c >> 12));
        out.add(0x80 | ((c >> 6) & 0x3F));
        out.add(0x80 | (c & 0x3F));
      } else {
        out.add(0xF0 | (c >> 18));
        out.add(0x80 | ((c >> 12) & 0x3F));
        out.add(0x80 | ((c >> 6) & 0x3F));
        out.add(0x80 | (c & 0x3F));
      }
    }

## Parser

Nesting is limited, so that a deep expression is a syntax error rather
than a host stack overflow, in parsing or anywhere after. Brackets nest
at most 100 deep (each expression nested in parentheses, a list, or a
call's arguments is a level), and the tree is at most 100 high
(`1 + 1 + 1` is three: two `+` over the literals; a macro is three
higher than its arguments, for its expansion). The parser tracks the height of what
it builds, so it stops before building anything higher, which Rust and
C++ would recurse down to free. CEL requires at least 12 levels of
nesting and 24 to 32 repetitions. cel-go limits its parser's recursion,
operator chains included, to 250 by default; 100 fits in Python's
default limit of 1,000 frames, with room for the caller's.

    let maxDepth = 100;

    class Parser(private source: String, private macros: Boolean, private builtins: Builtins = allBuiltins) {
      private var toks: List<Token> = [];
      private var at: Int = 0;
      private var depth: Int = 0;
      /** The height of the expression last parsed (for a list of them, the greatest). */
      private var height: Int = 0;

      public parseAll(): CelExpr throws CelSyntaxError {
        let lexer = new Lexer(source);
        toks = try lexer.tokens();
        let e = try expr();
        if (peek().kind != tokEnd) { throw fail("unexpected '${peek().text}'"); }
        e
      }

      private peek(): Token { toks[at] }
      private next(): Token {
        let t = toks[at];
        if (t.kind != tokEnd) { at += 1; }
        t
      }

      private isPunct(text: String): Boolean {
        let t = toks[at];
        t.kind == tokPunct && t.text == text
      }

      private accept(text: String): Boolean {
        if (isPunct(text)) {
          at += 1;
          return true;
        }
        false
      }

      private expect(text: String): Void throws CelSyntaxError {
        if (!accept(text)) {
          let t = peek();
          throw fail(if (t.kind == tokEnd) { "expected '${text}' at end of input" } else { "expected '${text}', found '${t.text}'" });
        }
      }

The error at the next token, or at `offset`, for `throw fail(...)`.

      private fail(message: String): CelSyntaxError {
        failAt(message, peek().offset)
      }

      private failAt(message: String, offset: Int): CelSyntaxError {
        syntaxError(source, message, offset)
      }

      private call(offset: Int, name: String, args: List<CelExpr>): CelExpr {
        new CelCall(offset, null, name, args)
      }

Sets `height` for a node at `offset` over children at most `below`
high, or fails if that's too high.

      private rise(below: Int, offset: Int): Void throws CelSyntaxError {
        height = below + 1;
        if (height > maxDepth) { throw failAt("expression nested too deeply", offset); }
      }

`Expr = ConditionalOr ["?" ConditionalOr ":" Expr]`

      private expr(): CelExpr throws CelSyntaxError {
        depth += 1;
        if (depth > maxDepth) { throw fail("expression nested too deeply"); }
        let condition = try binary(1);
        var result = condition;
        if (isPunct("?")) {
          let below = height;
          let offset = next().offset;
          let whenTrue = try binary(1);
          let belowTrue = below.max(height);
          try expect(":");
          let whenFalse = try expr();
          try rise(belowTrue.max(height), offset);
          result = call(offset, "_?_:_", [condition, whenTrue, whenFalse]);
        }
        depth -= 1;
        result
      }

The binary operators, by precedence climbing: operands, and operators
of at least `minLevel` (see `binaryLevel`) between them, in a loop, so
that a chain of them doesn't recurse, and they group to the left.

      private binary(minLevel: Int): CelExpr throws CelSyntaxError {
        var left = try unary();
        while (true) {
          let t = peek();
          let level = binaryLevel(t);
          if (level < minLevel) { break; }
          next();
          if (level <= 2) {
            left = try logicalChain(t, left);
          } else {
            let name = if (t.kind == tokIdent) { "@in" } else { "_${t.text}_" };
            let below = height;
            let right = try binary(level + 1);
            try rise(below.max(height), t.offset);
            left = call(t.offset, name, [left, right]);
          }
        }
        left
      }

A chain of `&&` or `||`, after its first operand `left` and operator
`first`, becomes a balanced tree, as in cel-go, so that even a long one
is shallow: `a || b || c || d` is `(a || b) || (c || d)`. CEL's `&&`
and `||` are commutative, also over errors, so the grouping can't
change a value.

      private logicalChain(first: Token, left: CelExpr): CelExpr throws CelSyntaxError {
        let name = "_${first.text}_";
        let level = binaryLevel(first);
        let leftHeight = height;
        let right = try binary(level + 1);
        if (!isPunct(first.text)) {
          try rise(leftHeight.max(height), first.offset);
          return call(first.offset, name, [left, right]);
        }
        let terms = new ListBuilder<CelExpr>();
        let heights = new ListBuilder<Int>();
        let offsets = new ListBuilder<Int>();
        terms.add(left);
        heights.add(leftHeight);
        terms.add(right);
        heights.add(height);
        offsets.add(first.offset);
        while (isPunct(first.text)) {
          offsets.add(next().offset);
          terms.add(try binary(level + 1));
          heights.add(height);
        }
        try balanced(name, terms.toList(), heights.toList(), offsets.toList(), 0, offsets.length - 1)
      }

The tree joining `terms[lo]` to `terms[hi + 1]`, whose heights are in
`heights`, by the operators at `offsets[lo]` to `offsets[hi]`, split
at the middle operator.

      private balanced(name: String, terms: List<CelExpr>, heights: List<Int>, offsets: List<Int>, lo: Int, hi: Int): CelExpr throws CelSyntaxError {
        let mid = (lo + hi + 1) >> 1;
        var left = terms[mid];
        if (mid == lo) {
          height = heights[mid];
        } else {
          left = try balanced(name, terms, heights, offsets, lo, mid - 1);
        }
        let leftHeight = height;
        var right = terms[mid + 1];
        if (mid == hi) {
          height = heights[mid + 1];
        } else {
          right = try balanced(name, terms, heights, offsets, mid + 1, hi);
        }
        try rise(leftHeight.max(height), offsets[mid]);
        call(offsets[mid], name, [left, right])
      }

A run of `!` and `-` prefixes, read in a loop and applied from the
innermost. A `-` straight before a number makes a negative literal, so
that `-9223372036854775808`, the least `int`, can be written.

      private unary(): CelExpr throws CelSyntaxError {
        let first = at;
        while (isPunct("!") || isPunct("-")) { at += 1; }
        var end = at;
        var e = if (end > first && toks[end - 1].text == "-" && peek().kind == tokNumber) {
          end -= 1;
          try number(toks[end].offset, next(), true)
        } else {
          try primary()
        };
        e = try member(e);
        for (var i = end - 1; i >= first; i -= 1) {
          let t = toks[i];
          try rise(height, t.offset);
          e = call(t.offset, if (t.text == "!") { "!_" } else { "-_" }, [e]);
        }
        e
      }

`Member = Primary | Member "." ["?"] SELECTOR ["(" [ExprList] ")"] | Member "[" ["?"] Expr "]"`,
after `start`, whose height is `height`. A `?` makes a selection or
index [optional](optional.temper.md): `a.?b`, `a[?k]`.

      private member(start: CelExpr): CelExpr throws CelSyntaxError {
        var e = start;
        while (true) {
          if (isPunct(".")) {
            let offset = next().offset;
            let optional = accept("?");
            let t = next();
            if (t.kind == tokQuoted) {
              try rise(height, offset);
              e = new CelSelect(offset, e, t.text, false, optional);
            } else if (t.kind == tokIdent && !isOneOf(t.text, keywords)) {
              if (!optional && isPunct("(")) {
                next();
                let below = height;
                let args = try exprList(")");
                e = try receiverCall(offset, e, t.text, args, below.max(height));
              } else {
                try rise(height, offset);
                e = new CelSelect(offset, e, t.text, false, optional);
              }
            } else {
              throw failAt("expected a field name after '.'", t.offset);
            }
          } else if (isPunct("[")) {
            let offset = next().offset;
            let optional = accept("?");
            let below = height;
            let index = try expr();
            try expect("]");
            try rise(below.max(height), offset);
            e = call(offset, if (optional) { "_[?_]" } else { "_[_]" }, [e, index]);
          } else if (isPunct("{") && qualifiedName(e) != null) {
            e = try structLiteral(e);
          } else {
            break;
          }
        }
        e
      }

      private primary(): CelExpr throws CelSyntaxError {
        let t = next();
        height = 1;
        if (t.kind == tokNumber) { return try number(t.offset, t, false); }
        if (t.kind == tokString) { return new CelLiteral(t.offset, new CelString(t.text)); }
        if (t.kind == tokBytes) { return new CelLiteral(t.offset, new CelBytes(t.bytes)); }
        if (t.kind == tokIdent) { return try identOrCall(t.offset, t.text, ""); }
        if (t.kind == tokPunct) {
          when (t.text) {
            "." -> do {
              let name = next();
              if (name.kind != tokIdent || isOneOf(name.text, keywords)) {
                throw failAt("expected a name after '.'", name.offset);
              }
              return try identOrCall(t.offset, name.text, ".");
            }
            "(" -> do {
              let e = try expr();
              try expect(")");
              return e;
            }
            "[" -> do {
              let optionals = new ListBuilder<Boolean>();
              let elements = try exprList("]", optionals);
              try rise(height, t.offset);
              return listExpr(t.offset, elements, someOptional(optionals.toList()));
            }
            "{" -> return try mapLiteral(t.offset);
            else -> do {}
          }
        }
        throw failAt(if (t.kind == tokEnd) { "unexpected end of input" } else { "unexpected '${t.text}'" }, t.offset);
      }

      private identOrCall(offset: Int, name: String, prefix: String): CelExpr throws CelSyntaxError {
        height = 1;
        when (name) {
          "true" -> return new CelLiteral(offset, celTrue);
          "false" -> return new CelLiteral(offset, celFalse);
          "null" -> return new CelLiteral(offset, celNull);
          else -> do {}
        }
        if (isOneOf(name, keywords) || isOneOf(name, reservedWords)) {
          throw failAt("reserved identifier '${name}'", offset);
        }
        if (isPunct("(")) {
          next();
          let args = try exprList(")");
          return try globalCall(offset, "${prefix}${name}", args);
        }
        new CelIdent(offset, "${prefix}${name}")
      }

`ExprList`, up to `close`, allowing a trailing comma (as list literals
do), with `height` the greatest of theirs, or 0 for none. With
`optionals`, for a list literal, each may start with `?`, and
`optionals` gets whether it does.

      private exprList(close: String, optionals: ListBuilder<Boolean>? = null): List<CelExpr> throws CelSyntaxError {
        let out = new ListBuilder<CelExpr>();
        var below = 0;
        while (!accept(close)) {
          if (optionals != null) { optionals.add(accept("?")); }
          out.add(try expr());
          below = below.max(height);
          if (!accept(",")) {
            try expect(close);
            break;
          }
        }
        height = below;
        out.toList()
      }

      private mapLiteral(offset: Int): CelExpr throws CelSyntaxError {
        let keys = new ListBuilder<CelExpr>();
        let values = new ListBuilder<CelExpr>();
        let optionals = new ListBuilder<Boolean>();
        var below = 0;
        while (!accept("}")) {
          optionals.add(accept("?"));
          keys.add(try expr());
          below = below.max(height);
          try expect(":");
          values.add(try expr());
          below = below.max(height);
          if (!accept(",")) {
            try expect("}");
            break;
          }
        }
        try rise(below, offset);
        mapExpr(offset, keys.toList(), values.toList(), someOptional(optionals.toList()))
      }

      private structLiteral(typeExpr: CelExpr): CelExpr throws CelSyntaxError {
        let offset = next().offset;
        let fields = new ListBuilder<String>();
        let values = new ListBuilder<CelExpr>();
        var below = 0;
        while (!accept("}")) {
          let t = next();
          if (!(t.kind == tokIdent || t.kind == tokQuoted)) {
            throw failAt("expected a field name", t.offset);
          }
          fields.add(t.text);
          try expect(":");
          values.add(try expr());
          below = below.max(height);
          if (!accept(",")) {
            try expect("}");
            break;
          }
        }
        try rise(below, offset);
        new CelStructExpr(offset, qualifiedName(typeExpr) ?? "", fields.toList(), values.toList())
      }

Numbers, as written, possibly after a `-`: `int`, `uint` with a `u`,
or `double` with a point or exponent. An integer out of range is a
syntax error, as in cel-go.

      private number(offset: Int, t: Token, negative: Boolean): CelExpr throws CelSyntaxError {
        height = 1;
        let text = t.text;
        let last = text[text.prev(text.end)];
        let isUint = last == char'u' || last == char'U';
        let isHex = startsWithText(text, "0x") || startsWithText(text, "0X");
        let isDouble = !isHex && (text.indexOf(".") is StringIndex || text.indexOf("e") is StringIndex || text.indexOf("E") is StringIndex);
        if (isDouble) {
          let v = parseDouble(text);
          if (v == null) { throw failAt("invalid double literal", offset); }
          return new CelLiteral(offset, new CelDouble(if (negative) { -v } else { v }));
        }
        let digits = if (isUint) { text.slice(String.begin, text.prev(text.end)) } else { text };
        if (isUint) {
          if (negative) { throw failAt("negative uint literal", offset); }
          let v = parseUnsigned(digits);
          if (v == null) { throw failAt("uint literal out of range", offset); }
          return new CelLiteral(offset, new CelUint(v));
        }
        let v = parseSigned(digits, negative);
        if (v == null) { throw failAt("int literal out of range", offset); }
        new CelLiteral(offset, new CelInt(v))
      }

## Macros

Calls that are macros become comprehensions here, as CEL's parsers do,
unless macros are off. `has(e.f)` becomes a test-only select.

      private globalCall(offset: Int, name: String, args: List<CelExpr>): CelExpr throws CelSyntaxError {
        if (macros && name == "has" && args.length == 1) {
          let arg = args[0];
          when (arg) {
            is CelSelect -> if (!arg.testOnly && !arg.optional) {
              return new CelSelect(offset, arg.operand, arg.field, true);
            };
            else -> do {}
          }
          throw failAt("invalid argument to has() macro", offset);
        }
        try rise(height, offset);
        new CelCall(offset, null, name, args)
      }

The comprehension macros, after a receiver: `e.all(x, p)`,
`e.exists(x, p)`, `e.exists_one(x, p)`, `e.map(x, t)`,
`e.map(x, p, t)`, and `e.filter(x, p)`, and, with that extension, the
[two-variable](ext-comprehensions.temper.md) ones. The accumulator is
`@result`, a name no expression can write. `below` is the greatest
height of the target and arguments; an expansion is at most three
levels higher than its arguments.

      private receiverCall(offset: Int, target: CelExpr, name: String, args: List<CelExpr>, below: Int): CelExpr throws CelSyntaxError {
        let n = args.length;
        let space = namespaceOf(target);
        if (space != null) {
          let full = "${space}.${name}";
          if (macros && builtins.has("math") && (full == "math.greatest" || full == "math.least")) {
            let problem = mathMacroProblem(target.offset, name, args);
            if (problem != null) { throw failAt(problem.message, problem.offset); }
            try rise(below + 1, target.offset);
            return mathMacro(target.offset, name, args);
          }
          if (macros && builtins.has("bindings") && full == "cel.bind" && n == 3) {
            let problem = bindProblem(args[0]);
            if (problem != null) { throw failAt(problem, args[0].offset); }
            try rise(below + 1, target.offset);
            return bind(target.offset, (args[0] as CelIdent orelse panic()).name, args[1], args[2]);
          }
          if (macros && builtins.has("block") && space == "cel" && isBlockMacro(name, n)) {
            let problem = blockProblem(name, args);
            if (problem != null) { throw failAt(problem.message, problem.offset); }
            try rise(if (name == "block") { below } else { 0 }, target.offset);
            return blockMacro(target.offset, name, args);
          }
          if (builtins.isFunction(full)) {
            try rise(below, target.offset);
            return new CelCall(target.offset, null, full, args);
          }
        }
        if (macros && (name == "optMap" || name == "optFlatMap") && n == 2) {
          return try optionalMacro(offset, target, name == "optMap", args, below);
        }
        if (macros && name == "sortBy" && n == 2 && builtins.has("lists")) {
          return try sortByMacro(offset, target, args, below);
        }
        if (macros && builtins.has("comprehensions") && isTwoVarMacro(name, n)) {
          try rise(below + 3, offset);
          let x = try macroVariable(args[0], offset);
          let y = try macroVariable(args[1], offset);
          if (x == y) { throw failAt("duplicate variable name: ${x}", offset); }
          return twoVarMacro(offset, target, name, x, y, args.slice(2, n));
        }
        let isMacro = macros && (
          (name == "all" || name == "exists" || name == "exists_one" || name == "filter") && n == 2 ||
          name == "map" && (n == 2 || n == 3)
        );
        if (!isMacro) {
          try rise(below, offset);
          return new CelCall(offset, target, name, args);
        }
        try rise(below + 3, offset);
        let x = try macroVariable(args[0], offset);
        let accu = "@result";
        let result = new CelIdent(offset, accu);
        when (name) {
          "all" -> new CelComprehension(
            offset, x, target, accu, new CelLiteral(offset, celTrue),
            call(offset, "@not_strictly_false", [result]),
            call(offset, "_&&_", [result, args[1]]),
            result,
          );
          "exists" -> new CelComprehension(
            offset, x, target, accu, new CelLiteral(offset, celFalse),
            call(offset, "@not_strictly_false", [call(offset, "!_", [result])]),
            call(offset, "_||_", [result, args[1]]),
            result,
          );
          "exists_one" -> new CelComprehension(
            offset, x, target, accu, new CelLiteral(offset, new CelInt(0i64)),
            new CelLiteral(offset, celTrue),
            call(offset, "_?_:_", [args[1], call(offset, "_+_", [result, new CelLiteral(offset, new CelInt(1i64))]), result]),
            call(offset, "_==_", [result, new CelLiteral(offset, new CelInt(1i64))]),
          );
          "map" -> do {
            let transform = args[n - 1];
            let append = call(offset, "_+_", [result, listExpr(offset, [transform])]);
            let step = if (n == 3) { call(offset, "_?_:_", [args[1], append, result]) } else { append };
            new CelComprehension(
              offset, x, target, accu, listExpr(offset, []),
              new CelLiteral(offset, celTrue), step, result,
            )
          }
          else -> new CelComprehension(
            offset, x, target, accu, listExpr(offset, []),
            new CelLiteral(offset, celTrue),
            call(offset, "_?_:_", [args[1], call(offset, "_+_", [result, listExpr(offset, [new CelIdent(offset, x)])]), result]),
            result,
          );
        }
      }

A macro's variable, a simple name.

      private macroVariable(v: CelExpr, offset: Int): String throws CelSyntaxError {
        let x = when (v) {
          is CelIdent -> v.name;
          else -> "";
        };
        if (x == "" || startsWithText(x, ".")) {
          throw failAt("argument must be a simple name", offset);
        }
        x
      }

The [optional](optional.temper.md) macros, as cel-go expands them:
`o.optMap(x, e)` is `o.hasValue() ? optional.of(e) : optional.none()`
with `x` bound to `o.value()` in `e` (by a comprehension over nothing,
as `cel.bind` is), and `optFlatMap` the same without `optional.of`.
`o` is evaluated once: unless it's a name, it's bound first, to
`@target`, a name no expression can write. The expansion is at most
four levels higher than its arguments.

      private optionalMacro(offset: Int, target: CelExpr, wrap: Boolean, args: List<CelExpr>, below: Int): CelExpr throws CelSyntaxError {
        try rise(below + 4, offset);
        let x = try macroVariable(args[0], offset);
        let named = target is CelIdent;
        let t = if (named) { target } else { new CelIdent(offset, "@target") };
        let bound = bind(offset, x, new CelCall(offset, t, "value", []), args[1]);
        let result = call(offset, "_?_:_", [
          new CelCall(offset, t, "hasValue", []),
          if (wrap) { call(offset, "optional.of", [bound]) } else { bound },
          call(offset, "optional.none", []),
        ]);
        if (named) { result } else { bind(offset, "@target", target, result) }
      }

The [lists](ext-lists.temper.md#the-sortby-macro) extension's
`l.sortBy(x, key)`, as cel-go expands it: `l` bound to a name no
expression can write, sorted by `l.map(x, key)`. The expansion is at
most five levels higher than its arguments.

      private sortByMacro(offset: Int, target: CelExpr, args: List<CelExpr>, below: Int): CelExpr throws CelSyntaxError {
        let problem = sortByProblem(target);
        if (problem != null) { throw failAt(problem, target.offset); }
        let input = new CelIdent(offset, sortByInput);
        let keys = try receiverCall(offset, input, "map", args, below);
        try rise(below + 5, offset);
        bind(offset, sortByInput, target, new CelCall(offset, input, "@sortByAssociatedKeys", [keys]))
      }

`e` with `name` bound to `value`.

      private bind(offset: Int, name: String, value: CelExpr, e: CelExpr): CelExpr {
        new CelComprehension(
          offset, "#unused", listExpr(offset, []), name, value,
          new CelLiteral(offset, celFalse), new CelIdent(offset, name), e,
        )
      }
    }

The namespace `target` names, as `optional` in `optional.of(x)`, or
null. A call of a built-in function in a namespace
(`optional.of`, `strings.quote`, `math.abs`) is that function, whatever
the namespace's name may mean otherwise, as cel-go resolves a
namespaced function before a variable; and with macros,
`math.greatest(...)` and `math.least(...)` are the
[math](ext-math.temper.md#the-macros) extension's macros, and
`cel.bind(x, init, e)` the [bindings](ext-bindings.temper.md)
extension's, and `cel.block`, `cel.index`, `cel.iterVar`, and
`cel.accuVar` the [block](ext-block.temper.md) extension's, when
those extensions are on.

    let namespaceOf(target: CelExpr): String? {
      when (target) {
        is CelIdent -> if (startsWithText(target.name, ".")) { withoutDot(target.name) } else { target.name };
        else -> null;
      }
    }

A literal's optional flags, or none when no item is optional.

    let someOptional(flags: List<Boolean>): List<Boolean> {
      for (let f of flags) {
        if (f) { return flags; }
      }
      []
    }

Each binary operator's level of precedence, from `||`, the lowest, at
1, to `*`, `/`, and `%` at 5; 0 for any other token.

    let binaryLevel(t: Token): Int {
      if (t.kind == tokIdent) { return if (t.text == "in") { 3 } else { 0 }; }
      if (t.kind != tokPunct) { return 0; }
      when (t.text) {
        "||" -> 1;
        "&&" -> 2;
        "<", "<=", ">", ">=", "==", "!=" -> 3;
        "+", "-" -> 4;
        "*", "/", "%" -> 5;
        else -> 0;
      }
    }

A dotted name for an identifier and the fields selected from it, as in
`a.b.c`, or null for any other expression.

    let qualifiedName(e: CelExpr): String? {
      when (e) {
        is CelIdent -> e.name;
        is CelSelect -> do {
          if (e.testOnly || e.optional) { return null; }
          let prefix = qualifiedName(e.operand);
          if (prefix == null) { null } else { "${prefix}.${e.field}" }
        }
        else -> null;
      }
    }

Whether `text` starts with `prefix`.

    let startsWithText(text: String, prefix: String): Boolean {
      var i = String.begin;
      var j = String.begin;
      while (prefix.hasIndex(j)) {
        if (!text.hasIndex(i) || text[i] != prefix[j]) { return false; }
        i = text.next(i);
        j = prefix.next(j);
      }
      true
    }

## Tests

    test("literals") {
      assert(run("-9223372036854775808") == "-9223372036854775808");
      assert(run("0x7fffffffffffffff") == "9223372036854775807");
      assert(run("18446744073709551615u") == "18446744073709551615u");
      assert(run("0xFFFFFFFFFFFFFFFFu") == "18446744073709551615u");
      assert(run(".5") == "0.5");
      assert(run("1e3") == "1000.0");
      assert(run("'\\x41\\101\\u0041\\U0001F600'") == "\"AAA\u{1F600}\"");
      assert(run("b'\\xff\\377\u{E9}'") == "b\"\\xff\\xff\\xc3\\xa9\"");
      assert(run("r'\\n'") == "\"\\\\n\"");
      assert(run("'''a\nb'''") == "\"a\\nb\"");
    }

    test("syntax errors") {
      assert(run("9223372036854775808") == "syntax error at 0: int literal out of range");
      assert(run("18446744073709551616u") == "syntax error at 0: uint literal out of range");
      assert(run("1 +") == "syntax error at 3: unexpected end of input");
      assert(run("'\\uD800'") == "syntax error at 1: invalid code point");
      assert(run("[1, 2") == "syntax error at 5: expected ']' at end of input");
      assert(run("a.true") == "syntax error at 2: expected a field name after '.'");
      assert(run("if") == "syntax error at 0: reserved identifier 'if'");
      assert(run("has(a)") == "syntax error at 0: invalid argument to has() macro");
      assert(run("[1].all(x.y, true)") == "syntax error at 3: argument must be a simple name");
      assert(run("1 = 2") == "syntax error at 2: unexpected character '='");
    }

A syntax error has a line and column, counted from 1 (a column in
code points), as each of a `CelCheckError`'s issues does, and
`format()` shows it under its source line, as cel-go does.

    test("syntax errors have lines and columns") {
      let where = do { CelProgram.compile("1 +\n  (2 *"); "" } catch (e) {
        when (e) {
          is CelSyntaxError -> "${e.offset.toString()} ${e.line.toString()}:${e.column.toString()}";
          else -> "other";
        }
      };
      assert(where == "10 2:7") { where }
      let report = do { CelProgram.compile("'é' + )"); "" } catch (e) {
        when (e) { is CelSyntaxError -> e.format(); else -> "other"; }
      };
      assert(report == "ERROR: <input>:1:7: unexpected ')'\n | 'é' + )\n | ......^") { report }
    }

An expression is at most 100 levels deep, both in how its brackets
nest and in its tree, so a long chain of operators, prefixes,
selections, or indexes is a syntax error rather than a host stack
overflow, at compile or evaluation. Chains of `&&` and `||` are the
exception: the parser balances them, as cel-go does, so any number of
terms is fine.

    let repeated(text: String, count: Int): String {
      let out = new StringBuilder();
      for (var i = 0; i < count; i += 1) { out.append(text); }
      out.toString()
    }

    let tooDeep(source: String): Boolean {
      let outcome = run(source);
      startsWithText(outcome, "syntax error at ") && outcome.indexOf(": expression nested too deeply") is StringIndex
    }

    test("nesting is bounded") {
      assert(run("1${repeated(" + 1", 99)}") == "100");
      assert(run("1${repeated(" + 1", 100)}") == "syntax error at 398: expression nested too deeply");
      assert(run("${repeated("-", 99)}1") == "-1");
      assert(tooDeep("${repeated("-", 100)}x"));
      assert(run("${repeated("!", 99)}true") == "false");
      assert(tooDeep("${repeated("!", 100)}true"));
      assert(isError("!!1") && isError("--'a'"));
      assert(run("${repeated("(", 99)}1${repeated(")", 99)}") == "1");
      assert(tooDeep("${repeated("(", 100)}1${repeated(")", 100)}"));
      assert(run("${repeated("[", 99)}1${repeated("]", 99)}") == "${repeated("[", 99)}1${repeated("]", 99)}");
      assert(tooDeep("${repeated("[", 100)}1${repeated("]", 100)}"));
      assert(run("${repeated("int(", 99)}1${repeated(")", 99)}") == "1");
      assert(tooDeep("${repeated("int(", 100)}1${repeated(")", 100)}"));
      assert(run("${repeated("[", 50)}1${repeated("]", 50)}${repeated("[0]", 49)}") == "[1]");
      assert(tooDeep("a${repeated("[0]", 100)}"));
      assert(tooDeep("a${repeated(".b", 100)}"));
      assert(tooDeep("a${repeated(".f()", 100)}"));
    }

    test("long chains are bounded") {
      assert(tooDeep("1${repeated(" + 1", 2999)}"));
      assert(tooDeep("1${repeated(" * 1", 2999)}"));
      assert(tooDeep("1${repeated(" < 1", 2999)}"));
      assert(tooDeep("${repeated("-", 3000)}1"));
      assert(tooDeep("${repeated("!", 3000)}true"));
      assert(tooDeep("a${repeated(".b", 3000)}"));
      assert(tooDeep("a${repeated("[0]", 3000)}"));
      assert(tooDeep("${repeated("(", 3000)}1${repeated(")", 3000)}"));
      assert(tooDeep("${repeated("[", 3000)}1${repeated("]", 3000)}"));
      assert(run("false${repeated(" || false", 2998)} || true") == "true");
      assert(run("true${repeated(" && true", 2999)}") == "true");
      assert(run("true${repeated(" && 1 / 0 == 1", 3000)} && false") == "false");
      assert(run("${repeated("1 == 1 && ", 3000)}1 + 1 == 2") == "true");
    }

List and map literals whose elements are all constants fold, as
they're parsed, into one literal, built once, which every evaluation
shares (values are immutable). One that would be an error, such as a
map with a repeated key, stays a literal expression, so it still
gives its error each time it's evaluated; so does one with anything
but constants in it, even a call that can't fail.

    let parsed(source: String): CelExpr {
      new Parser(source, true).parseAll() orelse panic()
    }

    test("constant literals fold") {
      assert(parsed("[1, 'a', [2.5, null], {'k': [true]}]") is CelLiteral);
      assert(parsed("{1: 'a', 'b': {}, true: []}") is CelLiteral);
      assert(parsed("[-1, b'x', 2u]") is CelLiteral);
      assert(parsed("[1, x]") is CelListExpr);
      assert(parsed("[1, -x]") is CelListExpr);
      assert(parsed("[1 + 1]") is CelListExpr);
      assert(parsed("{'a': x}") is CelMapExpr);
      assert(parsed("{1: 'a', 1: 'b'}") is CelMapExpr);
      assert(parsed("{1: 'a', 1u: 'b'}") is CelMapExpr);
      assert(parsed("{[1]: 2}") is CelMapExpr);
      let outer = parsed("[[1, 2], y]");
      assert(when (outer) {
        is CelListExpr -> outer.elements[0] is CelLiteral;
        else -> false;
      });
      assert(run("[1, [2, 3], {'a': [4]}]") == "[1, [2, 3], {\"a\": [4]}]");
      assert(run("{'a': [4]}['a'][0]") == "4");
      assert(run("'b' in ['a', 'b'] && !('c' in ['a', 'b'])") == "true");
      assert(run("[1, 2].map(x, x * 2) + [3]") == "[2, 4, 3]");
      assert(run("{1: 'a', 1: 'b'}") == "error(Failed with repeated key)");
      assert(run("{[1]: 2}") == "error(unsupported key type)");
      assert(run("[1, 1 / 0]") == "error(division by zero)");
      let program = CelProgram.compile("x in [1, 2, 3]") orelse panic();
      let vars = new MapBuilder<String, CelValue>();
      vars.set("x", new CelInt(2i64));
      assert(outcome(program, vars) == "true");
      vars.set("x", new CelInt(4i64));
      assert(outcome(program, vars) == "false");
    }
