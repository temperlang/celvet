//! Times Celvet in Rust, for scripts/bench.py. Rust has no other CEL
//! implementation approved here, so Celvet runs alone, for its own times.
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

use celvet::{CelBool, CelInt, CelList, CelMap, CelProgram, CelString, CelValue, CelvetError};
use temper_core::{cast, Map, Mapped};

type Vars = Mapped<Arc<String>, CelValue>;

fn compile(source: &str) -> CelProgram {
    CelProgram::compile(source.to_string(), None).unwrap_or_else(|error| panic!("{error:?}"))
}

fn evaluate(program: &CelProgram, vars: &Vars) -> Result<CelValue, String> {
    program.evaluate(vars.clone()).map_err(|error| error.message().to_string())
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

fn show(value: &CelValue) -> String {
    if let Some(b) = cast::<CelBool>(value.clone()) {
        b.value().to_string()
    } else if let Some(n) = cast::<CelInt>(value.clone()) {
        n.value().to_string()
    } else if let Some(s) = cast::<CelString>(value.clone()) {
        format!("\"{}\"", s.value())
    } else if let Some(l) = cast::<CelList>(value.clone()) {
        let items: Vec<_> = l.items().iter().map(show).collect();
        format!("[{}]", items.join(", "))
    } else {
        format!("<{}>", celvet::type_name(value.clone()))
    }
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
            Workload { name: fields[0].into(), expression: fields[1].into(), vars: fields[2].into() }
        })
        .collect()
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
                    Err(CelvetError::CelSyntaxError(error)) => format!("error: {}", error.message()),
                    Err(error) => format!("error: {error:?}"),
                    Ok(program) => match evaluate(&program, &variables(&workload.vars)) {
                        Ok(value) => show(&value),
                        Err(message) => format!("error: {message}"),
                    },
                };
                writeln!(out, "celvet\t{}\t{}", workload.name, result).unwrap();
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
                let (times, inner, shown) = if task == "compile" {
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
            if args[1] != "none" {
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
