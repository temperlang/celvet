# Real CEL

CEL as people write it: the rules in Kubernetes' and Gateway API's
CRDs, Kubernetes' admission policies and tests, cel-go's examples,
codelab, and policies, and the examples in CEL's language definition
and strings extension (all Apache-2.0; credited in NOTICE).
`scripts/corpus_json.py` gathers them here as JSON, one file per
source, and `scripts/corpus_tests.py` turns that into the Temper tests
`src/corpus-*.temper.md`, whose harness, `src/corpus.temper.md`, says
what each case must do. Regenerate both after changing either script:

    uv run --group corpus scripts/corpus_json.py <downloads>
    uv run scripts/corpus_tests.py

The sources' files aren't kept here, only what the JSON takes from
them. `<downloads>` holds them as fetched, read-only, at the versions
in each JSON file's `source`:

- `gateway-api/<tag>-<channel>.yaml`: each release's
  `standard-install.yaml` and `experimental-install.yaml`, from
  `https://github.com/kubernetes-sigs/gateway-api/releases/download/<tag>/`
  (releases before v0.8 have no CEL rules).
- `kubernetes/<path, / as _>`, `cel-go/<path>`, and `cel-spec/<path>`:
  the files the JSON lists, from
  `https://raw.githubusercontent.com/<repo>/<commit>/<path>`; the
  language definition is Celvet's own `vendor/cel-spec` copy.

A CRD rule is kept with its schema node, pruned to what types it or
bounds its costs, once however many releases have it. Policies' and
examples' expressions come with their declarations, and, where the
source gives them, inputs and results; cel-go's examples' Go data is
transcribed by hand, as CEL literals, in the script. Kubernetes'
Go tests give only expressions written as whole literals.

<!-- table -->
| Source | CRD rules | Expressions | Pass | Missing in Celvet | Source oddities |
|---|---:|---:|---:|---:|---:|
| cel-go | 0 | 295 | 268 | 18 | 9 |
| cel-spec | 0 | 164 | 152 | 2 | 10 |
| gateway-api | 300 | 16 | 316 | 0 | 0 |
| kubernetes | 26 | 77 | 92 | 11 | 0 |

What Celvet is missing: protobuf messages and Go types (out of
scope), IANA time-zone names, Kubernetes' authorizer library, and
MutatingAdmissionPolicy's typed `Object` values. The oddities:
examples that are wrong (`-2 * 6 // 12`, `string(123u) // "123u"`),
that use the strings extension without saying so, or that use `error`
and `value` as placeholders, and cel-go's policies that test errors.
Each is listed, with its reason, in `scripts/corpus_tests.py`.
