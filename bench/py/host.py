"""Times reading Python's own values into Celvet, for scripts/bench_host.py.

    .venv/bin/python bench/py/host.py DOCS

For each document in DOCS (JSON, written by bench_host.py), prints one
JSON line per phase with its median µs: `dumps` (json.dumps), `parse`
(std/json's parse_json of that text), `from_json_tree`
(cel_from_json_tree of that tree), `loads` (json.loads, for scale),
`string_map` (a walk in Python with cel_string_map and the value
classes), `from_json` (cel_from_json, which reads nothing yet),
`read_all` (cel_from_json and every map and list in it read), and for
each rule, `eval:RULE` (on a value already read) and `fresh:RULE`
(cel_from_json, read as the rule reaches it, and evaluated, as per
request). Every reading gives each rule `true`.
"""

import gc
import json
import statistics
import sys
import time

from celvet import (CelDouble, CelList, CelMap, CelProgram, CelString, cel_bool, cel_from_json, cel_from_json_tree,
                    cel_null, cel_string_map)
from temper_std.json import parse_json


def string_map(x):
    """A value as cel_from_json_tree gives it, by the generated API alone."""
    if isinstance(x, str):
        return CelString(x)
    if isinstance(x, bool):
        return cel_bool(x)
    if isinstance(x, (int, float)):
        return CelDouble(float(x))
    if isinstance(x, dict):
        return cel_string_map({k: string_map(v) for k, v in x.items()})
    if isinstance(x, list):
        return CelList([string_map(v) for v in x])
    if x is None:
        return cel_null
    raise TypeError(type(x))


def read_all(v):
    """Reads every map and list in a value."""
    if isinstance(v, CelMap):
        for item in v.values:
            read_all(item)
    elif isinstance(v, CelList):
        for item in v.items:
            read_all(item)
    return v


def measure(op, budget=0.6, samples=7):
    """Median µs per op, after 0.1 s of warmup."""
    count, start = 0, time.perf_counter()
    while True:
        op()
        count += 1
        elapsed = time.perf_counter() - start
        if elapsed >= 0.1 and count >= 2:
            break
    inner = max(1, round(budget / samples / (elapsed / count)))
    times = []
    for _ in range(samples):
        gc.collect()
        start = time.perf_counter()
        for _ in range(inner):
            op()
        times.append((time.perf_counter() - start) / inner)
    return statistics.median(times) * 1e6


def main(path):
    with open(path, encoding="utf-8") as f:
        docs = json.load(f)
    for d in docs:
        doc = d["doc"]
        text = json.dumps(doc)
        tree = parse_json(text)

        def out(phase, us):
            print(json.dumps({"doc": d["name"], "phase": phase, "us": us}), flush=True)

        out("dumps", measure(lambda: json.dumps(doc)))
        out("parse", measure(lambda: parse_json(text)))
        out("from_json_tree", measure(lambda: cel_from_json_tree(tree)))
        out("loads", measure(lambda: json.loads(text)))
        out("string_map", measure(lambda: string_map(doc)))
        out("from_json", measure(lambda: cel_from_json(doc)))
        out("read_all", measure(lambda: read_all(cel_from_json(doc))))
        value = read_all(cel_from_json(doc))
        for r in d["rules"]:
            program = CelProgram.compile(r["expr"], None)
            for v in (cel_from_json_tree(tree), string_map(doc), value, cel_from_json(doc)):
                result = str(program.evaluate({"object": v}))
                if result != "true":
                    raise SystemExit(f"{d['name']} {r['name']}: {result}")
            out("eval:" + r["name"], measure(lambda: program.evaluate({"object": value})))
            out("fresh:" + r["name"], measure(lambda: program.evaluate({"object": cel_from_json(doc)})))


if __name__ == "__main__":
    main(sys.argv[1])
