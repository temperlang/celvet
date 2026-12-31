# /// script
# requires-python = ">=3.11"
# ///
"""Times reading host values into Celvet against evaluating rules on them.

Usage, from anywhere in the repo, after building the libraries:

    temper build -b csharp -b js -b lua -b py
    uv run scripts/bench_host.py [csharp] [js] [lua] [py] [--rounds N] [--lock FILE]

On Kubernetes objects as `kubectl get -o json` shows them, from small
to near the API server's size limit, times the ways a C#, JavaScript,
Lua, or Python program can turn its own values (a `JsonElement`, a
plain object, a table, a dict) into Celvet's, and each of a few admission-style rules, on a value
already read and on one `celFromJson` reads as the rule reaches it,
then writes `bench/results/<date>-host.json` and a summary,
`bench/results/<date>-host.md`, with reading's share of the time.
Workers are `bench/csharp/Host.cs`, `bench/js/host.js`,
`bench/lua/host.lua`, and `bench/py/host.py`. `DOTNET` and `LUA` name
the .NET 10 SDK's `dotnet` and the Lua, as for scripts/bench.py.
"""

import argparse
import datetime
import json
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench import BENCH, BUILD, DOTNET, LANGUAGES, RESULTS, ROOT, locked, machine  # noqa: E402

DOCS_FILE = BUILD / "host-docs.json"

WORKERS = {
    "csharp": {"dir": BENCH / "csharp", "run": [DOTNET, "bin/Release/net10.0/Bench.dll", "host"],
               "build": LANGUAGES["csharp"]["build"], "after": LANGUAGES["csharp"]["after"]},
    "js": {"dir": BENCH / "js", "run": ["node", "--expose-gc", "--preserve-symlinks", "host.js"],
           "build": [["npm", "ci", "--silent", "--no-audit", "--no-fund"]]},
    "lua": {"dir": BENCH / "lua", "run": LANGUAGES["lua"]["run"][:1] + ["host.lua"], "build": []},
    "py": {"dir": ROOT, "run": [".venv/bin/python", "bench/py/host.py"], "build": [["uv", "sync", "-q", "--group", "bench"]]},
}

NAMES = {"csharp": "C#", "js": "JavaScript", "lua": "Lua", "py": "Python"}
# The host's own parser, or for Lua the usual one, lua-cjson.
NATIVE = {"csharp": "`JsonDocument.Parse`", "js": "`JSON.parse`", "lua": "lua-cjson's `decode`", "py": "`json.loads`"}

# Ways to read all of a host value, each a sum of the workers' phases.
PATHS = [
    ("text, `parseJson`, `celFromJsonTree`", ["dumps", "parse", "from_json_tree"],
     "the value written out as JSON text, then read as a `std/json` tree"),
    ("`parseJson`, `celFromJsonTree`", ["parse", "from_json_tree"], "the same, for a program that has the text"),
    ("own walk, `celStringMap`", ["string_map"], "the program's own walk, with `celStringMap` and the value classes"),
    ("`celFromJson`, all read", ["read_all"], "the connected reader, with every map and list read"),
]


# Kubernetes objects, shaped as `kubectl get -o json` shows them: metadata
# with labels, annotations, and managedFields, and status where there is
# one. Sizes are in the summary.

def managed_fields(n):
    return [
        {"apiVersion": "apps/v1", "fieldsType": "FieldsV1",
         "fieldsV1": {"f:metadata": {"f:labels": {".": {}, "f:app": {}}}, "f:spec": {"f:replicas": {}}},
         "manager": f"manager-{i}", "operation": "Update", "time": "2026-12-01T10:00:00Z"}
        for i in range(n)
    ]


def metadata(name, labels, annotations, managed):
    return {
        "name": name, "namespace": "shop", "uid": "5f2c1a6e-0b8e-4c55-9d7c-0d6f3c1b2a90",
        "resourceVersion": "48213377", "generation": 7, "creationTimestamp": "2026-11-02T08:14:55Z",
        "labels": {"app": name, **{f"team.example.com/l{i}": f"v{i}" for i in range(labels - 1)}},
        "annotations": {f"example.com/a{i}": "x" * 40 for i in range(annotations)},
        "managedFields": managed_fields(managed),
    }


def container(i):
    return {
        "name": f"c{i}", "image": f"registry.example.com/shop/app-{i}:1.4.{i}", "imagePullPolicy": "IfNotPresent",
        "args": ["--port=8080", "--log-level=info"],
        "env": [{"name": f"VAR_{k}", "value": f"value-{k}"} for k in range(12)]
        + [{"name": "POD_NAME", "valueFrom": {"fieldRef": {"apiVersion": "v1", "fieldPath": "metadata.name"}}}],
        "ports": [{"containerPort": 8080 + i, "name": "http", "protocol": "TCP"}],
        "resources": {"limits": {"cpu": "500m", "memory": "512Mi"}, "requests": {"cpu": "100m", "memory": "128Mi"}},
        "readinessProbe": {"httpGet": {"path": "/ready", "port": 8080 + i, "scheme": "HTTP"}, "periodSeconds": 10,
                           "failureThreshold": 3, "successThreshold": 1, "timeoutSeconds": 1},
        "securityContext": {"runAsNonRoot": True, "allowPrivilegeEscalation": False,
                            "capabilities": {"drop": ["ALL"]}, "readOnlyRootFilesystem": True},
        "volumeMounts": [{"name": "config", "mountPath": "/etc/app", "readOnly": True}],
        "terminationMessagePath": "/dev/termination-log", "terminationMessagePolicy": "File",
    }


def pod_spec(containers):
    return {
        "containers": [container(i) for i in range(containers)],
        "volumes": [{"name": "config", "configMap": {"name": "app-config", "defaultMode": 420}}],
        "restartPolicy": "Always", "terminationGracePeriodSeconds": 30, "dnsPolicy": "ClusterFirst",
        "serviceAccountName": "shop", "securityContext": {"runAsUser": 1000, "fsGroup": 2000},
        "schedulerName": "default-scheduler",
    }


LABEL_RULE = {"name": "label", "expr": "has(object.metadata.labels) && 'app' in object.metadata.labels"}

DOCS = [
    {
        "name": "service",
        "about": "small: a Service with two ports",
        "doc": {
            "apiVersion": "v1", "kind": "Service", "metadata": metadata("shop-web", 2, 0, 0),
            "spec": {"type": "ClusterIP", "selector": {"app": "shop-web"}, "clusterIP": "10.96.12.7",
                     "ports": [{"name": "http", "port": 80, "targetPort": 8080, "protocol": "TCP"},
                               {"name": "https", "port": 443, "targetPort": 8443, "protocol": "TCP"}]},
        },
        "rules": [
            {"name": "type", "expr": "object.spec.type != 'NodePort'"},
            {"name": "ports", "expr": "object.spec.ports.all(p, p.port > 0 && p.port < 65536)"},
        ],
    },
    {
        "name": "deployment",
        "about": "typical: a Deployment with two containers",
        "doc": {
            "apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata("shop-web", 4, 3, 3),
            "spec": {
                "replicas": 3, "revisionHistoryLimit": 10, "selector": {"matchLabels": {"app": "shop-web"}},
                "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": "25%", "maxUnavailable": "25%"}},
                "template": {"metadata": {"labels": {"app": "shop-web"}}, "spec": pod_spec(2)},
            },
            "status": {"replicas": 3, "readyReplicas": 3, "updatedReplicas": 3, "availableReplicas": 3,
                       "observedGeneration": 7,
                       "conditions": [{"type": t, "status": "True", "reason": "R", "message": "m" * 60,
                                       "lastTransitionTime": "2026-12-01T10:00:00Z"}
                                      for t in ("Available", "Progressing")]},
        },
        "rules": [
            {"name": "replicas", "expr": "object.spec.replicas <= 5"},
            LABEL_RULE,
            {"name": "images",
             "expr": "object.spec.template.spec.containers.all(c, c.image.startsWith('registry.example.com/'))"},
            {"name": "limits", "expr": "object.spec.template.spec.containers.all(c, has(c.resources.limits)"
                                       " && 'memory' in c.resources.limits)"},
            {"name": "nonroot", "expr": "object.spec.template.spec.containers.all(c, has(c.securityContext)"
                                        " && c.securityContext.runAsNonRoot == true)"},
        ],
    },
    {
        "name": "pod",
        "about": "many containers: a Pod with 30, a stress case (most have one to three)",
        "doc": {
            "apiVersion": "v1", "kind": "Pod", "metadata": metadata("batch-runner", 5, 4, 4), "spec": pod_spec(30),
            "status": {"phase": "Running", "podIP": "10.0.3.17",
                       "containerStatuses": [{"name": f"c{i}", "ready": True, "restartCount": 0,
                                              "image": f"registry.example.com/shop/app-{i}:1.4.{i}",
                                              "state": {"running": {"startedAt": "2026-12-01T10:00:00Z"}}}
                                             for i in range(30)]},
        },
        "rules": [
            LABEL_RULE,
            {"name": "images", "expr": "object.spec.containers.all(c, c.image.startsWith('registry.example.com/'))"},
            {"name": "limits",
             "expr": "object.spec.containers.all(c, has(c.resources.limits) && 'memory' in c.resources.limits)"},
            {"name": "env",
             "expr": "!object.spec.containers.exists(c, c.env.exists(e, e.name == 'AWS_SECRET_ACCESS_KEY'))"},
        ],
    },
    {
        "name": "configmap",
        "about": "large: a ConfigMap of 2,000 keys, near its 1 MiB limit",
        "doc": {
            "apiVersion": "v1", "kind": "ConfigMap", "metadata": metadata("routes", 2, 1, 1),
            "data": {f"route-{i:04}.yaml": ("path: /shop/item\nbackend: shop-web\n" * 12)[:400] for i in range(2000)},
        },
        "rules": [
            LABEL_RULE,
            {"name": "size", "expr": "object.data.size() <= 5000"},
            {"name": "keys", "expr": "object.data.all(k, k.endsWith('.yaml'))"},
        ],
    },
    {
        "name": "crd",
        "about": "large: a custom resource with a list of 3,000 rules",
        "doc": {
            "apiVersion": "net.example.com/v1", "kind": "AllowList", "metadata": metadata("egress", 2, 1, 1),
            "spec": {"defaultAction": "Deny",
                     "rules": [{"name": f"rule-{i}", "cidr": f"10.{i // 256 % 256}.{i % 256}.0/24",
                                "port": 443 + i % 3, "protocol": "TCP", "action": "Allow"} for i in range(3000)]},
        },
        "rules": [
            {"name": "action", "expr": "object.spec.defaultAction in ['Allow', 'Deny']"},
            {"name": "count", "expr": "object.spec.rules.size() <= 5000"},
            {"name": "ports", "expr": "object.spec.rules.all(r, r.port > 0 && r.port < 65536)"},
        ],
    },
]


def run(language, rounds, lock):
    """Each phase's per-round medians, in µs, by document."""
    worker = WORKERS[language]
    samples = {}
    with locked(lock):
        for command in worker["build"]:
            subprocess.run(command, cwd=worker["dir"], check=True)
        for _ in range(rounds):
            out = subprocess.run(worker["run"] + [str(DOCS_FILE)], cwd=worker["dir"], check=True,
                                 capture_output=True, text=True).stdout
            for line in out.splitlines():
                row = json.loads(line)
                samples.setdefault(row["doc"], {}).setdefault(row["phase"], []).append(row["us"])
        for command in worker.get("after", []):
            subprocess.run(command, cwd=worker["dir"], check=False)
    return samples


def fmt_us(us):
    return f"{us / 1000:.1f} ms" if us >= 1000 else f"{us:.0f} µs"


def summary(results):
    m = results["machine"]
    lines = [f"# Host values, {results['date']}", "",
             f"{m['cpu']}, {m['cores']} threads, {m['memory_gib']} GiB, {m['where']}.", "",
             "Each way of reading all of a Kubernetes object; then each rule, evaluated on a value `celFromJson`"
             " reads as the rule reaches it (as per request), and on one already read, and reading's share of"
             " the first. Medians of the rounds, with their ranges.", ""]
    lines += [f"- {label}: {about}." for label, _, about in PATHS]
    for language, docs in results["languages"].items():
        lines += ["", f"## {NAMES[language]}"]
        for doc in DOCS:
            phases = docs[doc["name"]]
            med = {p: statistics.median(v) for p, v in phases.items()}
            size = len(json.dumps(doc["doc"], separators=(",", ":")))
            lines += ["", f"### {doc['name']}: {doc['about']} ({size / 1000:.1f} kB of JSON)", "",
                      "| read all by | time |", "|---|---|"]
            for label, parts, _ in PATHS:
                if any(p not in med for p in parts):
                    continue  # a way this host doesn't have
                us = sum(med[p] for p in parts)
                lo = sum(min(phases[p]) for p in parts)
                hi = sum(max(phases[p]) for p in parts)
                lines.append(f"| {label} | {fmt_us(us)} ({fmt_us(lo)} to {fmt_us(hi)}) |")
            if "loads" in med:
                lines += ["", f"The host's own parser, {NATIVE[language]}, {fmt_us(med['loads'])}."]
            lines += ["",
                      "| rule | read as reached, and evaluated | evaluated, already read | reading's share |",
                      "|---|---|---|---|"]
            for r in doc["rules"]:
                fresh, warm = phases["fresh:" + r["name"]], phases["eval:" + r["name"]]
                f, e = statistics.median(fresh), statistics.median(warm)
                lines.append(f"| `{r['name']}` | {fmt_us(f)} ({fmt_us(min(fresh))} to {fmt_us(max(fresh))}) |"
                             f" {fmt_us(e)} | {max(0.0, (f - e) / f):.0%} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("languages", nargs="*", help="csharp, js, lua, py, or all (the default)")
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--lock", help="a file to hold an exclusive flock on while building and timing")
    parser.add_argument("--summary", metavar="JSON", help="print a results file's summary again, and rewrite it")
    args = parser.parse_args()
    if args.summary:
        path = Path(args.summary)
        text = summary(json.loads(path.read_text()))
        path.with_suffix(".md").write_text(text, encoding="utf-8")
        print(text)
        return
    for language in args.languages:
        if language not in WORKERS:
            parser.error(f"no worker for {language}; there are {', '.join(WORKERS)}")
    BUILD.mkdir(exist_ok=True)
    DOCS_FILE.write_text(json.dumps(DOCS), encoding="utf-8")
    date = datetime.date.today().isoformat()
    path = RESULTS / f"{date}-host.json"
    results = json.loads(path.read_text()) if path.exists() else {"languages": {}}
    results.update(date=date, machine=machine())
    for language in args.languages or WORKERS:
        results["languages"][language] = run(language, args.rounds, args.lock)
    path.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")
    text = summary(results)
    (RESULTS / f"{date}-host.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
