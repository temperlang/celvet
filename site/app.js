// @ts-check
// Celvet's site: the language tabs, and the playground. Everything else
// is built into the page by build.py, so it shows before, and without,
// any script.

import { bindings, compile, evaluate, lineAt } from "./playground.js";

const DEFAULT_LANGUAGE = "py";

// Each row of tabs. Choosing a language in one chooses it in all.
const groups = /** @type {HTMLElement[]} */ ([...document.querySelectorAll('[role="tablist"]')]).map(
  (list) => /** @type {HTMLButtonElement[]} */ ([...list.querySelectorAll('[role="tab"]')]),
);

/**
 * Shows one language's code in every row of tabs.
 *
 * @param {string} lang
 * @param {HTMLButtonElement} [focus] the tab to focus
 */
function choose(lang, focus) {
  for (const tabs of groups) {
    if (!tabs.some((tab) => tab.dataset.lang === lang)) continue;
    for (const tab of tabs) {
      const on = tab.dataset.lang === lang;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      for (const id of (tab.getAttribute("aria-controls") ?? "").split(" ")) {
        const panel = document.getElementById(id);
        if (panel) panel.hidden = !on;
      }
    }
  }
  focus?.focus();
}

for (const tabs of groups) {
  for (const [i, tab] of tabs.entries()) {
    tab.addEventListener("click", () => choose(tab.dataset.lang ?? DEFAULT_LANGUAGE));
    // Arrow keys move along the tabs, and Home and End go to either end, as
    // ARIA's tabs pattern has it.
    tab.addEventListener("keydown", (event) => {
      const last = tabs.length - 1;
      const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: last }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const to = tabs[(next + tabs.length) % tabs.length];
      choose(to.dataset.lang ?? DEFAULT_LANGUAGE, to);
    });
  }
}

// The playground: Celvet, from the page's import map, loaded on first
// use, run on each edit (playground.js, which the build also runs in
// Node).

const sourceInput = /** @type {HTMLTextAreaElement} */ (document.getElementById("play-source"));
const varsInput = /** @type {HTMLTextAreaElement} */ (document.getElementById("play-vars"));
const varsStatus = /** @type {HTMLElement} */ (document.getElementById("play-vars-status"));
const output = /** @type {HTMLElement} */ (document.getElementById("play-output"));
const type = /** @type {HTMLElement} */ (document.getElementById("play-type"));
const note = /** @type {HTMLElement} */ (document.getElementById("play-note"));
// The examples' variables, by the id each example names.
/** @type {Record<string, string>} */
const examples = JSON.parse(document.getElementById("play-all-vars")?.textContent ?? "{}");

/** @type {Promise<import("./playground.js").Celvet> | undefined} */
let loading;

function load() {
  // A name the import map resolves, kept in a variable so TypeScript
  // doesn't look for it.
  const name = "celvet";
  loading ??= import(name);
  return loading;
}

/**
 * A span with a class and text.
 *
 * @param {string} cls
 * @param {string} text
 */
function span(cls, text) {
  const node = document.createElement("span");
  node.className = cls;
  node.textContent = text;
  return node;
}

/**
 * Shows the result, as build.py writes it.
 *
 * @param {(Node | string)[]} body
 * @param {string} label
 * @param {string} typeName
 */
function show(body, label, typeName) {
  const pre = document.createElement("pre");
  pre.className = "term result";
  pre.tabIndex = 0;
  pre.setAttribute("aria-label", label);
  pre.append(...body);
  output.replaceChildren(pre);
  type.textContent = typeName;
}

// The last variables read, so editing the expression doesn't read them
// again.
/** @type {{ text: string, read: ReturnType<typeof bindings> } | undefined} */
let lastVars;

// Each run waits for the library, so only the latest one shows.
let runs = 0;

/** Evaluates the expression with the variables, and shows the result. */
async function run() {
  const ticket = ++runs;
  const source = sourceInput.value;
  const text = varsInput.value;
  try {
    const celvet = await load();
    if (ticket !== runs) return;
    if (lastVars?.text !== text) lastVars = { text, read: bindings(celvet, text) };
    const read = lastVars.read;
    varsStatus.textContent = "problem" in read ? read.problem : "";
    varsStatus.classList.toggle("bad", "problem" in read);
    varsInput.toggleAttribute("aria-invalid", "problem" in read);
    const compiled = compile(celvet, source);
    sourceInput.toggleAttribute("aria-invalid", "error" in compiled);
    if ("error" in compiled) {
      const error = compiled.error;
      if (error.ok || error.kind !== "syntax") return;
      const at = lineAt(source, error.offset);
      show(
        [
          span("stderr", `syntax error at ${error.offset}: ${error.message}\n`),
          `  ${at.text}\n`,
          span("caret", `  ${" ".repeat(at.column)}^`),
        ],
        "Why the expression isn't valid CEL",
        "",
      );
    } else if ("problem" in read) {
      show([span("comp-note", "Fix the variables to see the result.")], "No result", "");
    } else {
      const result = evaluate(celvet, compiled.program, read.vars);
      if (result.ok) {
        show([span("value", result.text)], "The result", result.type);
      } else {
        show([span("stderr", `error: ${result.message}`)], "The error the expression ended in", "");
      }
    }
    note.textContent = "Run here, in your browser, by Celvet’s JavaScript build.";
  } catch (error) {
    // Not Celvet's errors: a host's own, such as running out of stack.
    show([span("stderr", String(error instanceof Error ? error.message : error))], "Couldn't run the expression", "");
  }
}

sourceInput.addEventListener("input", run);
varsInput.addEventListener("input", run);
for (const chip of /** @type {HTMLButtonElement[]} */ ([...document.querySelectorAll(".chip")])) {
  chip.addEventListener("click", () => {
    sourceInput.value = chip.dataset.source ?? "";
    // Examples share variables, so edits to them stay until an example
    // needs others.
    const vars = examples[chip.dataset.vars ?? ""];
    if (vars !== undefined && chip.dataset.vars !== varsInput.dataset.loaded) {
      varsInput.value = vars;
      varsInput.dataset.loaded = chip.dataset.vars;
    }
    run();
    sourceInput.focus();
  });
}
