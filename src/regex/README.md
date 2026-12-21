# RE2 dialect (copied)

Celvet's `matches` parses its patterns with the RE2 dialect of the
Temper regex parser, copied here so Celvet has no dependency to fetch.
These are internal modules, not Celvet's API, though every module of a
Temper library is built with it.

- `re2/`: `parseRe2`, which gives a `std/regex` node that matches
  anywhere in a text, and `compileRe2`.
- `shared/`: the errors it throws, `RegexError` and `RegexSyntaxError`,
  and small helpers.

**Source:** [temperlang/temper-regex-parser](https://github.com/temperlang/temper-regex-parser),
its `re2/` and `shared/` at commit
390698e7744e2a180f5229ddb2642aaeb0fc6f57 (recorded in `SOURCE`),
unchanged. It is licensed under Apache-2.0 OR MIT, as Celvet is.

To see whether the copy still matches its source, or what changed
upstream since (with `--rev`):

    uv run scripts/check_regex_copy.py

Fix bugs upstream first, then copy again and update `SOURCE`.
