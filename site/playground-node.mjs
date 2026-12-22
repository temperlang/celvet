// Evaluates the playground's expressions in Node, as the page does
// (playground.js), for runs given as JSON on standard input, and prints
// what each gave, as JSON. build.py runs it on the built site for the
// tour's expressions, and checks the results against the tour's
// transcript.
//
//     echo '[{"source": "x + 1", "bindings": "{\"x\": 41}"}]' | node site/playground-node.mjs site/build
//
// Each run compiles the expression first, then, if it compiles, reads
// the bindings and evaluates it, as the tour does. Loads Celvet from the
// built site's `lib/`, the files the page loads, resolving the page's
// import map names the same way.

import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { pathToFileURL } from "node:url";
import { bindings, compile, evaluate } from "./playground.js";

const build = pathToFileURL(`${process.argv[2] ?? "site/build"}/`);
// The page's import map, from its index.html, so Node loads what the page
// loads, the same way.
const page = readFileSync(new URL("index.html", build), "utf8");
const map = JSON.parse(/<script type="importmap">([\s\S]*?)<\/script>/.exec(page)?.[1] ?? "{}").imports ?? {};
registerHooks({
  resolve: (specifier, context, next) => {
    if (Object.hasOwn(map, specifier)) return { url: new URL(map[specifier], build).href, shortCircuit: true };
    return next(specifier, context);
  },
});

const celvet = await import("celvet");
const runs = JSON.parse(readFileSync(0, "utf8"));
const out = [];
for (const { source, bindings: text } of runs) {
  const compiled = compile(celvet, source);
  if ("error" in compiled) {
    out.push(compiled.error);
    continue;
  }
  const read = bindings(celvet, text);
  if ("problem" in read) {
    out.push({ ok: false, kind: "bindings", message: read.problem });
    continue;
  }
  out.push(evaluate(celvet, compiled.program, read.vars));
}
process.stdout.write(JSON.stringify(out, null, 1));
