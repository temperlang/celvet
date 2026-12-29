//! Times Celvet in Rust against cel-rust (the `cel` crate), for
//! scripts/bench.py.
//!
//!     target/release/bench check WORKLOADS
//!     target/release/bench time PLAN WORKLOADS
//!     target/release/bench mem LIBRARY WORKLOADS COPIES
//!
//! See ../README.md for the formats and what each task does.

use std::collections::HashMap;
use std::hint::black_box;
use std::io::Write;
use std::sync::Arc;
use std::time::Instant;

use cel::{Context, Env, Value};
use celvet::{CelBool, CelBytes, CelDouble, CelInt, CelList, CelMap, CelNull, CelProgram, CelString, CelUint, CelValue, CelvetError};
use temper_core::{cast, Map, Mapped};

type Vars = Mapped<Arc<String>, CelValue>;

fn compile(source: &str) -> CelProgram {
    CelProgram::compile(source.to_string(), None).unwrap_or_else(|error| panic!("{error:?}"))
}

fn evaluate(program: &CelProgram, vars: &Vars) -> Result<CelValue, String> {
    program.evaluate(vars.clone(), None).map_err(|error| error.message().to_string())
}

/// A workload's variables, from its literal, evaluated once.
fn variables(literal: &str) -> Vars {
    let empty = Mapped::new(Map::new(Vec::<(Arc<String>, CelValue)>::new()));
    let values = cast::<CelMap>(evaluate(&compile(literal), &empty).unwrap()).unwrap();
    let entries: Vec<_> = values
        .keys()
        .iter()
        .zip(values.values().iter())
        .map(|(key, value)| (cast::<CelString>(key.clone()).unwrap().value(), value.clone()))
        .collect();
    Mapped::new(Map::new(entries))
}

// Values as text, the same in every worker (see ../README.md).

fn show_string(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' | '\\' => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn show_double(x: f64) -> String {
    let text = x.to_string();
    if text.contains(['.', 'e', 'i', 'N']) {
        text
    } else {
        format!("{text}.0")
    }
}

fn show_bytes(bytes: impl Iterator<Item = u8>) -> String {
    format!("b\"{}\"", bytes.map(|b| format!("{b:02x}")).collect::<String>())
}

fn show_entries(entries: impl Iterator<Item = (String, String)>) -> String {
    format!("{{{}}}", entries.map(|(k, v)| format!("{k}: {v}")).collect::<Vec<_>>().join(", "))
}

fn show(value: &CelValue) -> String {
    if cast::<CelNull>(value.clone()).is_some() {
        "null".to_string()
    } else if let Some(b) = cast::<CelBool>(value.clone()) {
        b.value().to_string()
    } else if let Some(n) = cast::<CelInt>(value.clone()) {
        n.value().to_string()
    } else if let Some(u) = cast::<CelUint>(value.clone()) {
        // A uint's 64 bits, held in a signed i64.
        format!("{}u", u.bits() as u64)
    } else if let Some(d) = cast::<CelDouble>(value.clone()) {
        show_double(d.value())
    } else if let Some(s) = cast::<CelString>(value.clone()) {
        show_string(&s.value())
    } else if let Some(b) = cast::<CelBytes>(value.clone()) {
        show_bytes(b.bytes().iter().map(|b| *b as u8))
    } else if let Some(l) = cast::<CelList>(value.clone()) {
        let items: Vec<_> = l.items().iter().map(show).collect();
        format!("[{}]", items.join(", "))
    } else if let Some(m) = cast::<CelMap>(value.clone()) {
        show_entries(m.keys().iter().zip(m.values().iter()).map(|(k, v)| (show(k), show(v))))
    } else {
        format!("<{}>", celvet::type_name(value.clone()))
    }
}

/// cel-rust's standard environment, shared by every program.
fn cel_env() -> Arc<Env> {
    Arc::new(Env::stdlib())
}

fn cel_compile(env: &Env, source: &str) -> cel::Program {
    env.compile(source).unwrap_or_else(|error| panic!("{error}"))
}

/// A workload's variables in a cel-rust context, from its literal,
/// evaluated once by cel-rust.
fn cel_context(env: &Arc<Env>, literal: &str) -> Context<'static, 'static> {
    let mut context = Context::with_env(env.clone());
    let Value::Map(values) = cel_compile(env, literal).execute(&Context::with_env(env.clone())).unwrap() else {
        panic!("variables aren't a map")
    };
    for (key, value) in values.map.iter() {
        let cel::objects::Key::String(name) = key else { panic!("variable name isn't a string") };
        context.add_variable_from_value(name.as_str(), value.clone());
    }
    context
}

fn cel_key(key: &cel::objects::Key) -> String {
    use cel::objects::Key;
    match key {
        Key::Int(n) => n.to_string(),
        Key::Uint(n) => format!("{n}u"),
        Key::Bool(b) => b.to_string(),
        Key::String(s) => show_string(s),
    }
}

fn cel_show(value: &Value) -> String {
    match value {
        Value::Null => "null".to_string(),
        Value::Bool(b) => b.to_string(),
        Value::Int(n) => n.to_string(),
        Value::UInt(n) => format!("{n}u"),
        Value::Float(x) => show_double(*x),
        Value::String(s) => show_string(s),
        Value::Bytes(b) => show_bytes(b.iter().copied()),
        Value::List(items) => format!("[{}]", items.iter().map(cel_show).collect::<Vec<_>>().join(", ")),
        Value::Map(m) => show_entries(m.map.iter().map(|(k, v)| (cel_key(k), cel_show(v)))),
        Value::Timestamp(_) => "<timestamp>".to_string(),
        Value::Duration(_) => "<duration>".to_string(),
        _ => "<other>".to_string(),
    }
}

/// cel-rust's result as text, or the first line of its error, or of its
/// panic, caught.
fn cel_check(env: &Arc<Env>, workload: &Workload) -> String {
    let error = |prefix: &str, error: String| format!("{prefix}{}", error.lines().next().unwrap_or(""));
    let run = || match env.compile(&workload.expression) {
        Err(e) => error("compile error: ", e.to_string()),
        Ok(program) => match program.execute(&cel_context(env, &workload.vars)) {
            Ok(value) => cel_show(&value),
            Err(e) => error("error: ", e.to_string()),
        },
    };
    std::panic::catch_unwind(std::panic::AssertUnwindSafe(run)).unwrap_or_else(|panic| {
        let message = panic.downcast_ref::<String>().cloned()
            .or_else(|| panic.downcast_ref::<&str>().map(|s| s.to_string()))
            .unwrap_or_default();
        error("error: panicked: ", message)
    })
}

struct Workload {
    name: String,
    expression: String,
    vars: String,
}

fn read_workloads(path: &str) -> Vec<Workload> {
    std::fs::read_to_string(path)
        .unwrap()
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| {
            let fields: Vec<_> = line.split('\t').collect();
            Workload { name: fields[0].into(), expression: unescape(fields[1]), vars: unescape(fields[2]) }
        })
        .collect()
}

/// Undoes scripts/bench.py's escape_field.
fn unescape(field: &str) -> String {
    let mut out = String::new();
    let mut chars = field.chars();
    while let Some(c) = chars.next() {
        if c == '\\' {
            match chars.next() {
                Some('t') => out.push('\t'),
                Some('n') => out.push('\n'),
                Some(other) => out.push(other),
                None => out.push(c),
            }
        } else {
            out.push(c);
        }
    }
    out
}

/// Per-op seconds for each sample, and the ops per sample.
fn measure<T>(op: impl Fn() -> T, warmup_ms: f64, sample_ms: f64, samples: usize, budget_ms: f64) -> (Vec<f64>, usize) {
    let start = Instant::now();
    let mut count = 0;
    let elapsed = loop {
        black_box(op());
        count += 1;
        let elapsed = start.elapsed().as_secs_f64();
        if elapsed * 1000.0 >= warmup_ms && count >= 2 {
            break elapsed;
        }
    };
    let per_op = elapsed / count as f64;
    let inner = ((sample_ms / 1000.0 / per_op).round() as usize).max(1);
    let samples = samples.min((budget_ms / 1000.0 / (per_op * inner as f64)) as usize).max(3);
    let times = (0..samples)
        .map(|_| {
            let begin = Instant::now();
            for _ in 0..inner {
                black_box(op());
            }
            begin.elapsed().as_secs_f64() / inner as f64
        })
        .collect();
    (times, inner)
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut out = std::io::stdout().lock();
    match args[0].as_str() {
        "check" => {
            for workload in read_workloads(&args[1]) {
                let result = match CelProgram::compile(workload.expression.clone(), None) {
                    Err(CelvetError::CelSyntaxError(error)) => format!("compile error: {}", error.message()),
                    Err(error) => format!("compile error: {error:?}"),
                    Ok(program) => match evaluate(&program, &variables(&workload.vars)) {
                        Ok(value) => show(&value),
                        Err(message) => format!("error: {message}"),
                    },
                };
                writeln!(out, "celvet\t{}\t{}", workload.name, result).unwrap();
                writeln!(out, "cel-rust\t{}\t{}", workload.name, cel_check(&cel_env(), &workload)).unwrap();
            }
        }
        "time" => {
            let workloads: HashMap<_, _> = read_workloads(&args[2]).into_iter().map(|w| (w.name.clone(), w)).collect();
            let plan = std::fs::read_to_string(&args[1]).unwrap();
            let mut lines = plan.lines().filter(|line| !line.is_empty());
            let header: Vec<f64> = lines.next().unwrap().split(' ').map(|x| x.parse().unwrap()).collect();
            let (warmup, sample, samples, budget) = (header[0], header[1], header[2] as usize, header[3]);
            for line in lines {
                let fields: Vec<_> = line.split('\t').collect();
                let (library, task, name) = (fields[0], fields[1], fields[2]);
                let workload = &workloads[name];
                let env = cel_env();
                let (times, inner, shown) = if library == "cel-rust" {
                    if task == "compile" {
                        let (times, inner) = measure(|| cel_compile(&env, &workload.expression), warmup, sample, samples, budget);
                        (times, inner, "compiled".to_string())
                    } else {
                        let program = cel_compile(&env, &workload.expression);
                        let context = cel_context(&env, &workload.vars);
                        let shown = cel_show(&program.execute(&context).unwrap());
                        let (times, inner) = measure(|| program.execute(&context), warmup, sample, samples, budget);
                        (times, inner, shown)
                    }
                } else if task == "compile" {
                    let (times, inner) = measure(|| compile(&workload.expression), warmup, sample, samples, budget);
                    (times, inner, "compiled".to_string())
                } else {
                    let program = compile(&workload.expression);
                    let vars = variables(&workload.vars);
                    let shown = show(&evaluate(&program, &vars).unwrap());
                    let (times, inner) = measure(|| evaluate(&program, &vars), warmup, sample, samples, budget);
                    (times, inner, shown)
                };
                let times: Vec<_> = times.iter().map(|t| format!("{t:.9e}")).collect();
                writeln!(out, "{library}\t{task}\t{name}\t{inner}\t{shown}\t{}", times.join(" ")).unwrap();
                out.flush().unwrap();
            }
        }
        _ => {
            // Keeps COPIES programs of every workload, evaluating each once.
            let copies: usize = args[3].parse().unwrap();
            if args[1] == "cel-rust" {
                let env = cel_env();
                let mut kept = Vec::new();
                for workload in read_workloads(&args[2]) {
                    let context = cel_context(&env, &workload.vars);
                    for _ in 0..copies {
                        let program = cel_compile(&env, &workload.expression);
                        program.execute(&context).unwrap();
                        kept.push(program);
                    }
                }
                writeln!(out, "{}", kept.len()).unwrap();
            } else if args[1] != "none" {
                let mut kept = Vec::new();
                for workload in read_workloads(&args[2]) {
                    let vars = variables(&workload.vars);
                    for _ in 0..copies {
                        let program = compile(&workload.expression);
                        evaluate(&program, &vars).unwrap();
                        kept.push(program);
                    }
                }
                writeln!(out, "{}", kept.len()).unwrap();
            }
            // Peak resident memory of this process image, from Linux.
            let status = std::fs::read_to_string("/proc/self/status").unwrap();
            let line = status.lines().find(|line| line.starts_with("VmHWM:")).unwrap();
            writeln!(out, "peak {}", line.split_whitespace().nth(1).unwrap()).unwrap();
        }
    }
}
