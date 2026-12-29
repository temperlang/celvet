"""Times CEL implementations in Python, for scripts/bench.py.

    .venv/bin/python bench/py/bench.py check WORKLOADS [LIBRARY]
    .venv/bin/python bench/py/bench.py time PLAN WORKLOADS
    .venv/bin/python bench/py/bench.py mem LIBRARY WORKLOADS COPIES
    .venv/bin/python bench/py/bench.py core WORKLOADS

See bench/README.md for the formats and what each task does.
"""

import gc
import json
import sys
import time

import celpy
from celpy import celtypes
from celpy.evaluation import CELEvalError
from celvet import (CelBool, CelBytes, CelDeclarations, CelDouble, CelEnv, CelInt, CelList, CelMap, CelNull,
                    CelProgram, CelString, CelTypeSpec, CelUint, CelVariable, type_name)


def show_double(x):
    text = repr(float(x))
    return text if any(c in text for c in ".enia") else text + ".0"


def celvet_library():
    def compile(source):
        return CelProgram.compile(source, None)

    def variables(literal):
        values = CelProgram.compile(literal, None).evaluate({})
        return {key.value: value for key, value in zip(values.keys, values.values)}

    def show(value):
        if isinstance(value, CelNull):
            return "null"
        if isinstance(value, CelBool):
            return "true" if value.value else "false"
        if isinstance(value, CelInt):
            return str(value.value)
        if isinstance(value, CelUint):
            # A uint's 64 bits, held in a signed int.
            return f"{value.bits & 0xFFFF_FFFF_FFFF_FFFF}u"
        if isinstance(value, CelDouble):
            return show_double(value.value)
        if isinstance(value, CelString):
            return json.dumps(value.value, ensure_ascii=False)
        if isinstance(value, CelBytes):
            return 'b"' + bytes(value.bytes).hex() + '"'
        if isinstance(value, CelList):
            return f"[{', '.join(show(item) for item in value.items)}]"
        if isinstance(value, CelMap):
            return "{" + ", ".join(f"{show(k)}: {show(v)}" for k, v in zip(value.keys, value.values)) + "}"
        return f"<{type_name(value)}>"

    return compile, variables, lambda program, vars: program.evaluate(vars), show


def cel_python_library():
    env = celpy.Environment()

    def compile(source):
        return env.program(env.compile(source))

    def variables(literal):
        return {str(key): value for key, value in compile(literal).evaluate({}).items()}

    def show(value):
        if value is None:
            return "null"
        if isinstance(value, CELEvalError):
            return f"error: {value.args[0] if value.args else value}"
        # BoolType is an int too, so it comes first.
        if isinstance(value, (celtypes.BoolType, bool)):
            return "true" if value else "false"
        if isinstance(value, celtypes.UintType):
            return f"{int(value)}u"
        # Some operators give plain Python values.
        if isinstance(value, int):
            return str(int(value))
        if isinstance(value, float):
            return show_double(value)
        # Concatenation gives a plain str.
        if isinstance(value, (celtypes.StringType, str)):
            return json.dumps(str(value), ensure_ascii=False)
        if isinstance(value, bytes):
            return 'b"' + bytes(value).hex() + '"'
        if isinstance(value, list):
            return f"[{', '.join(show(item) for item in value)}]"
        if isinstance(value, dict):
            return "{" + ", ".join(f"{show(k)}: {show(v)}" for k, v in value.items()) + "}"
        return f"<{type(value).__name__}>"

    return compile, variables, lambda program, vars: program.evaluate(vars), show


LIBRARIES = {"celvet": celvet_library, "cel-python": cel_python_library}


def unescape(field):
    """Undoes scripts/bench.py's `escape_field`."""
    return field.replace("\\\\", "\0").replace("\\t", "\t").replace("\\n", "\n").replace("\0", "\\")


def read_workloads(path):
    """Each workload's expression and variables literal, by name."""
    with open(path, encoding="utf-8") as file:
        rows = [line.split("\t") for line in file.read().splitlines() if line]
    return {row[0]: (unescape(row[1]), unescape(row[2])) for row in rows}


def read_names(path):
    """Each workload's names to declare, for checking, if the file has them."""
    with open(path, encoding="utf-8") as file:
        rows = [line.split("\t") for line in file.read().splitlines() if line]
    return {row[0]: [n for n in (row[3] if len(row) > 3 else "").split(",") if n] for row in rows}


def failure(prefix, error):
    return f"{prefix}{type(error).__name__}: {error}".replace("\n", " ").replace("\t", " ")[:200]


def measure(op, warmup_ms, sample_ms, samples, budget_ms):
    """Per-op seconds for each sample, the ops per sample, and the last result."""
    count = 0
    start = time.perf_counter()
    while True:
        result = op()
        count += 1
        elapsed = time.perf_counter() - start
        if elapsed * 1000 >= warmup_ms and count >= 2:
            break
    per_op = elapsed / count
    inner = max(1, round(sample_ms / 1000 / per_op))
    samples = max(3, min(samples, int(budget_ms / 1000 / (per_op * inner))))
    times = []
    for _ in range(samples):
        gc.collect()
        start = time.perf_counter()
        for _ in range(inner):
            op()
        times.append((time.perf_counter() - start) / inner)
    return times, inner, result


def check(workloads, only=None):
    for library, make in LIBRARIES.items():
        if only and library != only:
            continue
        compile, variables, evaluate, show = make()
        for name, (expression, vars) in workloads.items():
            try:
                program = compile(expression)
            except Exception as error:  # noqa: BLE001 (any failure is a result here)
                print(library, name, failure("compile error: ", error), sep="\t")
                continue
            try:
                result = show(evaluate(program, variables(vars)))
            except Exception as error:  # noqa: BLE001
                result = failure("error: ", error)
            print(library, name, result, sep="\t")


def core(path):
    """Whether each workload is standard CEL: empty if Celvet compiles it
    type-checked with no extensions, every variable declared `dyn`, and
    otherwise why not."""
    workloads, names = read_workloads(path), read_names(path)
    for name, (expression, vars) in workloads.items():
        declared = list(names[name])
        try:
            declared += [n for n in celvet_library()[1](vars) if n not in declared]
        except Exception:  # noqa: BLE001
            pass
        env = CelEnv(declarations=CelDeclarations([CelVariable(n, CelTypeSpec.dyn_type) for n in declared]))
        try:
            CelProgram.compile(expression, env)
            reason = ""
        except Exception as error:  # noqa: BLE001
            reason = failure("", error)
        print(name, reason, sep="\t")


def time_plan(plan_path, workloads):
    with open(plan_path, encoding="utf-8") as plan:
        warmup_ms, sample_ms, samples, budget_ms = (int(x) for x in plan.readline().split())
        jobs = [line.split("\t") for line in plan.read().splitlines() if line]
    made = {}
    for library, task, name in jobs:
        if library not in made:
            made[library] = LIBRARIES[library]()
        compile, variables, evaluate, show = made[library]
        expression, vars = workloads[name]
        if task == "compile":
            op = lambda: compile(expression)  # noqa: E731
        else:
            program, activation = compile(expression), variables(vars)
            op = lambda: evaluate(program, activation)  # noqa: E731
        times, inner, result = measure(op, warmup_ms, sample_ms, samples, budget_ms)
        shown = "compiled" if task == "compile" else show(result)
        print(library, task, name, inner, shown, " ".join(f"{t:.9g}" for t in times), sep="\t", flush=True)


def memory(library, workloads, copies):
    """Keeps `copies` programs of every workload, evaluating each once."""
    made = {lib: make() for lib, make in LIBRARIES.items()}
    if library == "none":
        return
    compile, variables, evaluate, _ = made[library]
    kept = []
    for expression, vars in workloads.values():
        activation = variables(vars)
        for _ in range(copies):
            program = compile(expression)
            evaluate(program, activation)
            kept.append(program)
    print(len(kept))


def peak_kib():
    """This process's peak resident memory, which Linux keeps per process
    image, so a runner forked from a bigger process can't hide it."""
    with open("/proc/self/status", encoding="utf-8") as status:
        return next(line.split()[1] for line in status if line.startswith("VmHWM:"))


def main():
    mode, *args = sys.argv[1:]
    if mode == "check":
        check(read_workloads(args[0]), args[1] if len(args) > 1 else None)
    elif mode == "core":
        core(args[0])
    elif mode == "time":
        time_plan(args[0], read_workloads(args[1]))
    else:
        memory(args[0], read_workloads(args[1]), int(args[2]))
        print("peak", peak_kib())


if __name__ == "__main__":
    main()
