# Conformance data

CEL's conformance suite, from `vendor/cel-conformance` (the commit is
in its `SOURCE` file; credited in NOTICE), converted to JSON here by
`scripts/conformance_json.py`, one file per suite, and from these to the
Temper tests `src/conformance-*.temper.md` by
`scripts/conformance_tests.py`. Regenerate both after changing either
script or `skips.toml`:

    uv run scripts/conformance_json.py && uv run scripts/conformance_tests.py

A case is skipped, with its reason recorded in the JSON, when it needs
something Celvet doesn't have yet (the phases are in docs/plan.md) or
won't have (protobuf messages); the converter finds those from each
case's contents. Cases Celvet should pass but doesn't yet are listed by
hand, with reasons, in `skips.toml`. Every case not skipped runs on
every backend; none is skipped for one backend only. Each runs
unchecked and type-checked against its `type_env`, as the JSON's
`check` says (`disable_check` cases unchecked only, `check_only` ones
checked only), and checked, its result type must be its
`deduced_type`.

<!-- table -->
| Suite | Cases | Run | Skipped |
|---|---:|---:|---|
| basic | 42 | 42 |  |
| bindings_ext | 8 | 0 | extension library: phase 4 (8) |
| block_ext | 37 | 0 | extension library: phase 4 (37) |
| comparisons | 524 | 450 | protobuf messages: out of scope (72); timestamps and durations: phase 2 (2) |
| conversions | 109 | 106 | timestamps and durations: phase 2 (3) |
| dynamic | 226 | 0 | protobuf messages: out of scope (226) |
| encoders_ext | 4 | 0 | extension library: phase 4 (4) |
| enums | 39 | 0 | protobuf messages: out of scope (39) |
| fields | 60 | 60 |  |
| fp_math | 30 | 30 |  |
| integer_math | 64 | 64 |  |
| lists | 39 | 39 |  |
| lists_ext | 52 | 0 | extension library: phase 4 (52) |
| logic | 30 | 30 |  |
| macros | 44 | 44 |  |
| macros2 | 46 | 0 | extension library: phase 4 (46) |
| math_ext | 199 | 0 | extension library: phase 4 (199) |
| namespace | 14 | 14 |  |
| network_ext | 69 | 0 | extension library: phase 4 (69) |
| optionals | 112 | 0 | extension library: phase 4 (112) |
| parse | 219 | 193 | protobuf messages: out of scope (26) |
| plumbing | 5 | 5 |  |
| proto2 | 118 | 0 | protobuf messages: out of scope (118) |
| proto2_ext | 18 | 0 | extension library: phase 4 (18) |
| proto3 | 129 | 0 | protobuf messages: out of scope (129) |
| regex_ext | 56 | 0 | extension library: phase 4 (56) |
| sets_ext | 112 | 0 | extension library: phase 4 (112) |
| string | 51 | 51 |  |
| string_ext | 216 | 0 | extension library: phase 4 (216) |
| timestamps | 94 | 0 | protobuf messages: out of scope (2); timestamps and durations: phase 2 (92) |
| type_deduction | 106 | 47 | optional types: phase 4 (22); protobuf messages: out of scope (37) |
| unknowns | 0 | 0 |  |
| wrappers | 51 | 0 | protobuf messages: out of scope (51) |
| **all** | 2923 | 1175 | 1748 |
<!-- /table -->
