# The regex extension

cel-go's regex extension (`ext.Regex()`), at the version CEL's
conformance suite expects (version 0, its only one): RE2 patterns that
extract and replace text, read as [`matches`](functions.temper.md#regular-expressions)
reads them, but with groups capturing, numbered by their `(` as RE2
numbers them, named or not.

- `regex.extract(s, re)` is the first match of `re` in `s`, as an
  optional, or `optional.none()` for none. With a capturing group,
  it's what the group captured instead, and none if that's empty or
  the group took no part.
- `regex.extractAll(s, re)` is every match, or with a group what it
  captured, but for empty captures.
- `regex.replace(s, re, r)` replaces every match with `r`, and
  `regex.replace(s, re, r, n)` the first `n` (all for a negative `n`,
  none for 0, when not even `re` is read). In `r`, `\0` is the match,
  `\1` to `\9` what those groups captured (nothing if they took no
  part), and `\\` a backslash; any other backslash is an error, as is
  a group the pattern doesn't have, once something matches.

Matches don't overlap. As Go finds them, each search starts where the
last match ended, or one code point past an empty match, and an empty
match right where the last ended doesn't count, so `x*` in `abc`
matches before each code point and at the end. `^` and `\b` see the
whole text, so `^a` in `aa` matches once.

More than one capturing group is an error for `extract` and
`extractAll`. Unlike cel-go, a capture in a repeat must follow
`std/regex`'s rules, so that every host gives the same capture: a
repeat holding one can't match empty text where it may stop, and a
repeat that may run more than once must set each capture in it on
every pass, so `(a)+` and `(a|b)*` are fine but `(a?)*` and
`(?:(a)|b)*` aren't. Break them, and the
pattern is invalid. The suite's cases keep to them.

    let { Capture, Match, Or, RegexNode, Repeat, Sequence } = import("std/regex");
    let { compileRe2Captures } = import("../deps/temper-regex-parser/re2");

## The extension

An [extension object](extensions.temper.md), which `regexExtension()`
gives.

    export let regexExtension(): CelExtension { new RegexExtension() }

    class RegexExtension extends Extension {
      public get name(): String { "regex" }
      public functions(): List<CelFunction> { regexFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addRegexCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { regexFunction(code, name, args, pattern) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { regexCost(code, args, result) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { regexEstimate(name, args) }

The pattern, each function's second argument, compiles with the
program when it's a literal, its groups capturing.

      public patternArgument(code: Int, member: Boolean, count: Int): Int { if (!member && count >= 2) { 1 } else { -1 } }
      public compile(source: String): Pattern { compileCaptures(source) }
    }

## Functions

`compiled` is the pattern, compiled with the program when it's a
literal.

    let regexFunction(code: Int, name: String, args: List<CelValue>, compiled: Pattern?): CelValue {
      let n = args.length;
      if (n < 2 || !(args[0] is CelString) || !(args[1] is CelString)) { return noOverload(name, args); }
      let text = (args[0] as CelString orelse panic()).value;
      let source = (args[1] as CelString orelse panic()).value;
      if (code == fnRegexReplace && n >= 3 && args[2] is CelString) {
        let replacement = (args[2] as CelString orelse panic()).value;
        if (n == 3) { return replaced(text, source, compiled, replacement, -1i64); }
        let count = args[3];
        if (n == 4 && count is CelInt) { return replaced(text, source, compiled, replacement, count.value); }
        return noOverload(name, args);
      }
      if (n != 2 || code == fnRegexReplace) { return noOverload(name, args); }
      let pattern = compiled ?? compileCaptures(source);
      let regex = pattern.regex;
      if (regex == null) { return new CelError(pattern.error); }
      if (pattern.groups > 1) {
        return new CelError("regular expression has more than one capturing group: ${quote(source)}");
      }
      if (code == fnRegexExtract) {
        let match = regex.find(text);
        if (match == null) { return celOptionalNone; }
        let part = extracted(match, pattern.groups);
        return if (pattern.groups == 1 && part.isEmpty) { celOptionalNone } else { new CelOptional(new CelString(part)) };
      }
      let parts = new ListBuilder<CelValue>();
      for (let match of allMatches(regex, text, -1i64)) {
        let part = extracted(match, pattern.groups);
        if (pattern.groups == 0 || !part.isEmpty) { parts.add(new CelString(part)); }
      }
      new CelList(parts.toList())
    }

The match, or with a group, what it captured.

    let extracted(match: Match, groups: Int): String {
      if (groups == 0) { match.full.value } else { captured(match, 1) }
    }

    let captured(match: Match, group: Int): String {
      if (group == 0) { return match.full.value; }
      match.groups.getOr("g${group.toString()}", null)?.value ?? ""
    }

Up to `limit` matches (all for a negative one), as Go's
`FindAllStringSubmatchIndex` finds them.

    let allMatches(regex: Regex, text: String, limit: Int64): List<Match> {
      let found = new ListBuilder<Match>();
      var pos = String.begin;
      var last = String.begin;
      var any = false;
      while (limit < 0i64 || found.length.toInt64() < limit) {
        let match = regex.find(text, pos);
        if (match == null) { break; }
        let full = match.full;
        let empty = full.end == pos;
        let accepted = !(empty && any && full.begin == last);
        last = full.end;
        any = true;
        if (accepted) { found.add(match); }
        if (!empty) {
          pos = full.end;
        } else if (text.hasIndex(pos)) {
          pos = text.next(pos);
        } else {
          break;
        }
      }
      found.toList()
    }

`regex.replace`, which reads neither the pattern nor the replacement
for a `count` of 0, and the replacement only once something matches.

    let replaced(text: String, source: String, compiled: Pattern?, replacement: String, count: Int64): CelValue {
      if (count == 0i64) { return new CelString(text); }
      let pattern = compiled ?? compileCaptures(source);
      let regex = pattern.regex;
      if (regex == null) { return new CelError(pattern.error); }
      let matches = allMatches(regex, text, count);
      if (matches.isEmpty) { return new CelString(text); }
      let parts = replacementParts(replacement, pattern.groups);
      if (parts is CelError) { return parts; }
      let pieces = (parts as CelList orelse panic()).items;
      let out = new StringBuilder();
      var from = String.begin;
      for (let match of matches) {
        out.appendBetween(text, from, match.full.begin);
        for (let piece of pieces) {
          when (piece) {
            is CelString -> out.append(piece.value);
            is CelInt -> out.append(captured(match, piece.value.toInt32Unsafe()));
            else -> do {}
          }
        }
        from = match.full.end;
      }
      out.appendBetween(text, from, text.end);
      new CelString(out.toString())
    }

A replacement's pieces, in order, text as strings and group references
as ints, or why it isn't valid, in cel-go's words.

    let replacementParts(replacement: String, groups: Int): CelValue {
      let pieces = new ListBuilder<CelValue>();
      let text = new StringBuilder();
      var escaped = false;
      for (let c of codePoints(replacement)) {
        if (!escaped) {
          if (c == char'\\') { escaped = true; } else { text.appendCodePoint(c) orelse panic(); }
          continue;
        }
        escaped = false;
        if (c == char'\\') {
          text.append("\\");
          continue;
        }
        if (c < char'0' || c > char'9') {
          return new CelError("invalid replacement string: '${replacement}' \\ must be followed by a digit or \\");
        }
        let group = c - char'0';
        if (group > groups) {
          return new CelError("replacement string references group ${group.toString()} but regex has only ${groups.toString()} group(s)");
        }
        pieces.add(new CelString(text.toString()));
        text.clear();
        pieces.add(new CelInt(group.toInt64()));
      }
      if (escaped) {
        return new CelError("invalid replacement string: '${replacement}' \\ not allowed at end");
      }
      pieces.add(new CelString(text.toString()));
      new CelList(pieces.toList())
    }

A pattern with its groups capturing, and how many there are.

    let compileCaptures(source: String): Pattern {
      do {
        let regex = compileRe2Captures(source);
        new Pattern(regex, "", captureCount(regex.data))
      } catch (e) {
        new Pattern(null, "invalid regular expression: ${e.message}")
      }
    }

    let captureCount(node: RegexNode): Int {
      when (node) {
        is Capture -> 1 + captureCount(node.item);
        is Sequence -> captureCounts(node.items);
        is Or -> captureCounts(node.items);
        is Repeat -> captureCount(node.item);
        else -> 0;
      }
    }

    let captureCounts(nodes: List<RegexNode>): Int {
      var n = 0;
      for (let node of nodes) { n += captureCount(node); }
      n
    }

The codes of the extension's functions, which the
[planner](plan.temper.md) looks up by name, and whose second argument
it compiles once when it's a literal.

    let fnRegexExtract = 700;
    let fnRegexExtractAll = 701;
    let fnRegexReplace = 702;

    let addRegexCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("regex.extract", fnRegexExtract);
      codes.set("regex.extractAll", fnRegexExtractAll);
      codes.set("regex.replace", fnRegexReplace);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.

    let regexFunctions(): List<CelFunction> {
      [
        fun("regex.extract", [ov("regex_extract_string_string", [tString, tString], CelTypeSpec.optionalOf(tString))]),
        fun("regex.extractAll", [ov("regex_extractAll_string_string", [tString, tString], CelTypeSpec.listOf(tString))]),
        fun("regex.replace", [
          ov("regex_replace_string_string_string", [tString, tString, tString], tString),
          ov("regex_replace_string_string_string_int", [tString, tString, tString, tInt], tString),
        ]),
      ]
    }

## Costs

cel-go's cost models (from version 1 on, in its default sizing): a
search costs a tenth of the text's size plus 1 times a quarter of the
pattern's plus 1, rounded up once, and each call 1, plus the search,
plus its result: `extract`'s optional 1, plus what it holds;
`extractAll`'s list 10, plus its length; `replace`'s string its
length, at most the text with each of its gaps (one more than its
size) replaced by the replacement with each of those references the
whole text.

    let regexCost(code: Int, args: List<CelValue>, result: CelValue): Int {
      if (args.length < 2) { return 1; }
      let search = searchCost(sizeOf(args[0]), sizeOf(args[1]));
      let out = when (code) {
        fnRegexExtract -> when (result) {
          is CelOptional -> 1.0 + sizeOf(result.value ?? new CelString(""));
          else -> 0.0;
        };
        fnRegexExtractAll -> 10.0 + sizeOf(result);
        else -> sizeOf(result);
      };
      saturate(1.0 + search + out).toInt32Unsafe()
    }

`(t + 1) / 10 * (p + 1) / 4`, rounded up.

    let searchCost(t: Float64, p: Float64): Float64 {
      ceilFloat(timesCost(plusCost(t, 1.0), plusCost(p, 1.0)) / 40.0)
    }

    let regexEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length < 2) { return null; }
      let t = args[0];
      let p = args[1];
      let least = 1.0 + searchCost(t.minSize, p.minSize);
      let most = plusCost(1.0, searchCost(t.maxSize, p.maxSize));
      when (name) {
        "regex.extract" -> do {
          let size = plusCost(t.maxSize, 1.0);
          new Estimate(least + 1.0, plusCost(most, size), 1.0, size, CelTypeSpec.optionalOf(tString))
        }
        "regex.extractAll" -> do {
          let size = plusCost(t.maxSize, 1.0);
          new Estimate(least + 10.0, plusCost(plusCost(most, 10.0), size), 0.0, size, CelTypeSpec.listOf(tString), t.maxSize)
        }
        "regex.replace" -> if (args.length >= 3) {
          let gaps = plusCost(t.maxSize, 1.0);
          let size = plusCost(t.maxSize, timesCost(timesCost(gaps, args[2].maxSize), gaps));
          new Estimate(least, plusCost(most, size), 0.0, size, tString)
        } else { null };
        else -> null;
      }
    }

## Tests

Beside the conformance suite's `regex_ext` cases: Go's empty matches,
groups that take no part, replacements read only when needed, errors,
and `std/regex`'s rules for captures in repeats.

    test("regex.extract") {
      assert(run("regex.extract('hello world', 'hello(.*)')") == "optional.of(\" world\")");
      assert(run("regex.extract('The color is red', 'The color is \\\\w+')") == "optional.of(\"The color is red\")");
      assert(run("regex.extract('abc', 'x*')") == "optional.of(\"\")");
      assert(run("regex.extract('ac', 'a(b)?c')") == "optional.none()");
      assert(run("regex.extract('', '\\\\w+')") == "optional.none()");
      assert(run("regex.extract('a😀b', '.(.).')") == "optional.of(\"😀\")");
      assert(run("regex.extract('ab', '(a)(b)')") == "error(regular expression has more than one capturing group: \"(a)(b)\")");
      assert(run("regex.extract('ab', '((a)b)')") == "error(regular expression has more than one capturing group: \"((a)b)\")");
      assert(run("regex.extract('ab', '(')") == "error(invalid regular expression: at position 1: missing ')')");
      assert(run("regex.extract('ab', '(a|b)*')") == "optional.of(\"b\")");
      assert(isError("regex.extract('ab', '(a?)*')"));
      assert(isError("regex.extract('ab', '(?:(a)|b)*')"));
      assert(run("regex.extract('aab', '(a)+b')") == "optional.of(\"a\")");
      assert(run("regex.extract('ab', '(?P<x>a)(?:b)')") == "optional.of(\"a\")");
      assert(checked("regex.extract('a', 'b')") == "optional_type(string)");
      assert(checked("regex.extract('a', 1)") == "1:1: found no matching overload for 'regex.extract' applied to '(string, int)'");
      assert(run("regex.extract(dyn('a'), dyn(1))") == "error(found no matching overload for 'regex.extract' applied to '(string, int)')");
    }

    test("regex.extractAll") {
      assert(run("regex.extractAll('abc', 'x*')") == "[\"\", \"\", \"\", \"\"]");
      assert(run("regex.extractAll('abc', 'b*')") == "[\"\", \"b\", \"\"]");
      assert(run("regex.extractAll('a b c', '(\\\\S*)\\\\s*')") == "[\"a\", \"b\", \"c\"]");
      assert(run("regex.extractAll('key=; key=', 'key=([^;]*)')") == "[]");
      // The suite's case with ',', which C#'s std/regex can't run yet.
      assert(run("regex.extractAll('val=a; val=; val=c', 'val=([^;]*)')") == "[\"a\", \"c\"]");
      assert(run("regex.extractAll('héé', 'é')") == "[\"é\", \"é\"]");
      assert(run("regex.extractAll('', 'x*')") == "[\"\"]");
      assert(checked("regex.extractAll('a', 'b')") == "list(string)");
    }

    test("regex.replace") {
      assert(run("regex.replace('abc', 'b(.)', 'x\\\\1')") == "\"axc\"");
      assert(run("regex.replace('foo bar', 'foo', '\\\\\\\\')") == "\"\\\\ bar\"");
      assert(run("regex.replace('a.b.c', '\\\\.', '-', 1)") == "\"a-b.c\"");
      assert(run("regex.replace('banana', 'a', 'x', -100)") == "\"bxnxnx\"");
      assert(run("regex.replace('a😀b', '', '-')") == "\"-a-😀-b-\"");
      assert(run("regex.replace('%(foo) %2', '%\\\\((\\\\w+)\\\\)', '\u{24}{\\\\1}')") == "\"\u{24}{foo} %2\"");
      // The replacement is read only once something matches, and
      // nothing at all for a count of 0.
      assert(run("regex.replace('abc', 'x', '\\\\')") == "\"abc\"");
      assert(run("regex.replace('abc', '(', 'x', 0)") == "\"abc\"");
      assert(run("regex.replace('abc', '(', 'x', 1)") == "error(invalid regular expression: at position 1: missing ')')");
      assert(run("regex.replace('abc', 'b', '\\\\')") == "error(invalid replacement string: '\\' \\ not allowed at end)");
      assert(run("regex.replace('abc', 'b', 'x\\\\y')") == "error(invalid replacement string: 'x\\y' \\ must be followed by a digit or \\)");
      assert(run("regex.replace('abc', '(b)', '\\\\2')") == "error(replacement string references group 2 but regex has only 1 group(s))");
      assert(checked("regex.replace('a', 'b', 'c', 1)") == "string");
      assert(checked("regex.replace('a', 'b', 1)") == "1:1: found no matching overload for 'regex.replace' applied to '(string, string, int)'");
    }

cel-go's own cost tests' actual costs and estimates, but where an
`==` with an empty side costs nothing, as in Celvet's standard
functions, where cel-go's latest models charge every call at least 1
(24 for the third and 24..39 for its estimate, 4 and 4..11 for the
last).

    test("regex costs") {
      assert(actualCost("regex.extract('hello world', 'hello (.*)') == optional.of('world')") == 13);
      assert(actualCost("regex.extract('hello world', 'goodbye (.*)') == optional.none()") == 8);
      assert(actualCost("regex.extractAll('id:123, id:456', 'assa') == []") == 23);
      assert(actualCost("regex.extractAll('id:123, id:456', r'id:\\d+') == ['id:123', 'id:456']") == 27);
      assert(actualCost("regex.extractAll('a b c', r'(\\S*)\\s*') == ['a', 'b', 'c']") == 27);
      assert(actualCost("regex.replace('hello world hello', 'hello', 'hi') == 'hi world hi'") == 17);
      assert(actualCost("regex.replace('ac', 'a(b)?c', r'[\\1]') == '[]'") == 5);
      assert(actualCost("regex.replace('aaaaaa', 'a', '-what-') == '-what--what--what--what--what--what-'") == 42);
      assert(actualCost("regex.replace('banana', 'a', 'x', 0) == 'banana'") == 9);
      assert(actualCost("regex.replace('foo bar', r'(foo bar)', '') == ''") == 3);
      assert(estimated("regex.extract('hello world', 'hello (.*)') == optional.of('world')") == "8..19");
      assert(estimated("regex.extractAll('id:123, id:456', 'assa') == []") == "23..38");
      assert(estimated("regex.extractAll('id:123, id:456', r'id:\\d+') == ['id:123', 'id:456']") == "25..40");
      assert(estimated("regex.replace('hello world hello', 'hello', 'hi') == 'hi world hi'") == "5..671");
      assert(estimated("regex.replace('banana', 'a', 'x', 0) == 'banana'") == "3..58");
      assert(estimated("regex.replace('foo bar', r'(foo bar)', '') == ''") == "3..10");
    }
