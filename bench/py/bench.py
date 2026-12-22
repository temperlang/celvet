"""Times CEL implementations in Python, for scripts/bench.py.

    .venv/bin/python bench/py/bench.py check WORKLOADS
    .venv/bin/python bench/py/bench.py time PLAN WORKLOADS
    .venv/bin/python bench/py/bench.py mem LIBRARY WORKLOADS COPIES

See bench/README.md for the formats and what each task does.
"""

import gc
import sys
import time

import celpy
from celpy import celtypes
from celvet import CelBool, CelInt, CelList, CelProgram, CelString


def celvet_library():
    def compile(source):
        return CelProgram.compile(source, None)

    def variables(literal):
        values = CelProgram.compile(literal, None).evaluate({})
        return {key.value: value for key, value in zip(values.keys, values.values)}

    def show(value):
        if isinstance(value, CelBool):
            return "true" if value.value else "false"
        if isinstance(value, CelInt):
            return str(value.value)
        if isinstance(value, CelString):
            return f'"{value.value}"'
        if isinstance(value, CelList):
            return f"[{', '.join(show(item) for item in value.items)}]"
        return f"<{type(value).__name__}>"

    return compile, variables, lambda program, vars: program.evaluate(vars), show


def cel_python_library():
    env = celpy.Environment()

    def compile(source):
        return env.program(env.compile(source))

    def variables(literal):
        return {str(key): value for key, value in compile(literal).evaluate({}).items()}

    def show(value):
        # BoolType is an int too, so it comes first.
        if isinstance(value, celtypes.BoolType):
            return "true" if value else "false"
        if isinstance(value, celtypes.IntType):
            return str(int(value))
        # Concatenation gives a plain str.
        if isinstance(value, (celtypes.StringType, str)):
            return f'"{value}"'
        if isinstance(value, celtypes.ListType):
            return f"[{', '.join(show(item) for item in value)}]"
        return f"<{type(value).__name__}>"

    return compile, variables, lambda program, vars: program.evaluate(vars), show


LIBRARIES = {"celvet": celvet_library, "cel-python": cel_python_library}


def read_workloads(path):
    """Each workload's expression and variables literal, by name."""
    with open(path, encoding="utf-8") as file:
        return {name: (expression, vars) for name, expression, vars in
                (line.split("\t") for line in file.read().splitlines() if line)}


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


def check(workloads):
    for library, make in LIBRARIES.items():
        compile, variables, evaluate, show = make()
        for name, (expression, vars) in workloads.items():
            try:
                result = show(evaluate(compile(expression), variables(vars)))
            except Exception as error:  # noqa: BLE001 (any failure is a result here)
                result = f"error: {type(error).__name__}: {error}".replace("\n", " ").replace("\t", " ")[:200]
            print(library, name, result, sep="\t")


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
        check(read_workloads(args[0]))
    elif mode == "time":
        time_plan(args[0], read_workloads(args[1]))
    else:
        memory(args[0], read_workloads(args[1]), int(args[2]))
        print("peak", peak_kib())


if __name__ == "__main__":
    main()
