//! A tour of Celvet, from Rust: CEL expressions compiled once and
//! evaluated against variables, the same in every language.
//!
//! The same program exists for each language Celvet supports, and they
//! all print the same text. See demos/README.md for how to run them.

use std::sync::Arc;

use celvet::builders::{CelDeclarationsBuilder, CelEnvBuilder, CelFunctionBuilder, CelOverloadBuilder, CelVariableBuilder};
use celvet::{
    all_extensions, cel_from_json_tree, cel_null, cel_string_list, cel_string_map, cel_to_json, CelBool, CelDouble, CelEnv, CelImplementation, CelInt,
    CelProgram, CelString, CelTypeSpec, CelValue, CelvetError,
};
use temper_core::{cast, Map, Mapped};
use temper_std::json::{parse_json, JsonProducer, JsonSyntaxTreeTrait, JsonTextProducer};

fn str(value: &str) -> CelValue {
    CelValue::new(CelString::new(value))
}

fn int(value: i64) -> CelValue {
    CelValue::new(CelInt::new(value))
}

/// A Temper map, in order, from Rust pairs: the variables a program
/// evaluates with, or what `cel_string_map` makes a CEL map from.
fn variables(entries: Vec<(&str, CelValue)>) -> Mapped<Arc<String>, CelValue> {
    let entries: Vec<_> = entries.into_iter().map(|(name, value)| (Arc::new(name.to_string()), value)).collect();
    Mapped::new(Map::new(entries))
}

/// A CEL list of strings.
fn strings(items: &[&str]) -> CelValue {
    let items: Vec<_> = items.iter().map(|item| Arc::new(item.to_string())).collect();
    CelValue::new(cel_string_list(items))
}

/// A CEL map with string keys, in order.
fn map(entries: Vec<(&str, CelValue)>) -> CelValue {
    CelValue::new(cel_string_map(variables(entries)))
}

// snippet: run
/// Compiles and evaluates `source`, printing the result or the error.
fn run(source: &str, vars: &Mapped<Arc<String>, CelValue>, env: Option<CelEnv>) {
    println!("> {source}");
    match CelProgram::compile(source, env) {
        Err(CelvetError::CelSyntaxError(error)) => {
            println!("syntax error at {}: {}", error.offset(), error.message())
        }
        Err(error) => panic!("{error:?}"),
        Ok(program) => match program.evaluate(vars.clone(), None) {
            Ok(value) => println!("{}", value.to_string()),
            Err(error) => println!("error: {}", error.message()),
        },
    }
}
// end snippet

struct User {
    name: &'static str,
    roles: &'static [&'static str],
}

/// A request to check against the policy.
struct Request {
    method: &'static str,
    path: &'static str,
    user: Option<&'static User>,
    owner: Option<&'static str>,
}

impl Request {
    /// The request as a CEL map, without the fields it lacks.
    fn to_cel(&self) -> CelValue {
        let mut entries = vec![("method", str(self.method)), ("path", str(self.path))];
        if let Some(user) = self.user {
            entries.push(("user", map(vec![("name", str(user.name)), ("roles", strings(user.roles))])));
        }
        if let Some(owner) = self.owner {
            entries.push(("owner", str(owner)));
        }
        map(entries)
    }
}

fn main() {
    let ada = variables(vec![
        ("name", str("Ada")),
        ("age", int(36)),
        ("score", CelValue::new(CelDouble::new(4.5))),
        ("admin", CelValue::new(CelBool::new(true))),
        ("manager", CelValue::new(cel_null())),
        ("tags", strings(&["math", "engines"])),
        ("langs", map(vec![("en", str("native")), ("fr", str("fluent"))])),
    ]);

    println!("== Variables of every kind");
    run("name + ' Lovelace'", &ada, None);
    run("age * 2 + 1", &ada, None);
    run("score / 2.0", &ada, None);
    run("admin && manager == null", &ada, None);
    run("tags[1] + ' and ' + tags[0]", &ada, None);
    run("langs['fr']", &ada, None);
    run("size(tags) + size(langs)", &ada, None);
    run("age == 36.0 && 36u == age", &ada, None);
    run("[type(age), type(score), type(manager)]", &ada, None);
    run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", &ada, None);

    println!();
    println!("== Errors");
    run("age +", &ada, None);
    run("'unclosed", &ada, None);
    run("9223372036854775807 + 1", &ada, None);
    run("langs['de']", &ada, None);
    run("age / 0", &ada, None);
    run("langs['de'] == 'gut' || age > 30", &ada, None);
    run("age / 0 > 1 && !admin", &ada, None);

    println!();
    println!("== has() and macros");
    run("has(langs.fr) && !has(langs.de)", &ada, None);
    run("tags.all(t, size(t) >= 4)", &ada, None);
    run("tags.exists(t, t.startsWith('eng'))", &ada, None);
    run("tags.exists_one(t, t.contains('a'))", &ada, None);
    run("tags.map(t, size(t))", &ada, None);
    run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", &ada, None);
    run("langs.all(code, code.size() == 2)", &ada, None);

    println!();
    println!("== Optional values");
    run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", &ada, None);
    run("[?langs.?de, ?langs.?fr, ?tags[?5]]", &ada, None);
    run("langs.?fr.optMap(l, l + '!')", &ada, None);

    println!();
    println!("== Strings and RE2 patterns");
    run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", &ada, None);
    run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", &ada, None);
    run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", &ada, None);
    run("name.matches('(?i)^ADA$')", &ada, None);
    run("name.matches('[')", &ada, None);

    println!();
    println!("== Extensions");
    // Extensions come in by the environment: here every one of them.
    let extended = CelEnvBuilder {}.options().extensions(all_extensions()).build();
    run("'%s is %d, scoring %.2f'.format([name, age, score])", &ada, Some(extended.clone()));
    run("tags.join(' & ').upperAscii()", &ada, Some(extended.clone()));
    run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", &ada, Some(extended.clone()));
    run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", &ada, Some(extended.clone()));
    run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", &ada, Some(extended.clone()));
    run("regex.extract('release-1.2', '-([0-9.]+)$')", &ada, Some(extended));

    println!();
    println!("== Timestamps and durations");
    run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", &ada, None);
    run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", &ada, None);
    run("duration('1h') - duration('90m') < duration('0')", &ada, None);
    run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", &ada, None);

    println!();
    println!("== JSON in and out");
    // Plain JSON, read with Temper's std/json, as a variable, and a
    // result back as JSON text.
    let tree = parse_json(r#"{"id": 7, "items": ["tea", "cake"], "paid": true}"#).expect("it's JSON");
    let order = cel_from_json_tree(tree).expect("it fits CEL");
    println!("{}", order.to_string());
    let summary = CelProgram::compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}", None)
        .expect("it compiles");
    println!("> {}", summary.source());
    let result = summary.evaluate(variables(vec![("order", order)]), None).expect("it evaluates");
    let out = JsonTextProducer::new(None);
    cel_to_json(result).expect("it's JSON").produce(JsonProducer::new(out.clone()));
    println!("{}", out.to_json_string().expect("it's whole"));

    println!();
    println!("== Names in a container");
    // Rust has no property bags: celvet::builders names each setting.
    let in_acme = CelEnvBuilder {}.options().container(Arc::new("acme".to_string())).build();
    run("limit * 2", &variables(vec![("acme.limit", int(10))]), Some(in_acme));

    println!();
    println!("== A host function, declared and checked");
    // The checker knows `name` and `acme.greet`; the implementation is
    // bound to the overload's id when the program runs.
    let text = CelTypeSpec::string_type();
    let s = |text: &str| Arc::new(text.to_string());
    let greet_string = CelOverloadBuilder { id: s("acme_greet_string"), parameters: Arc::new(vec![text.clone()]), result: text.clone() }.build();
    let declarations = CelDeclarationsBuilder {}
        .options()
        .variables(Arc::new(vec![CelVariableBuilder { name: s("name"), r#type: text.clone() }.build()]))
        .functions(Arc::new(vec![CelFunctionBuilder { name: s("acme.greet"), overloads: Arc::new(vec![greet_string]) }.build()]))
        .build();
    let greeting = CelEnvBuilder {}.options().declarations(declarations).build();
    let greet = CelProgram::compile("acme.greet(name)", Some(greeting)).expect("it checks");
    println!("> {}", greet.source());
    println!("{}, cost {}", greet.result_type().to_string(), greet.estimate_cost().to_string());
    let hello: CelImplementation = Arc::new(|args| {
        let name = cast::<CelString>(args[0].clone()).expect("a string");
        CelValue::new(CelString::new(format!("Hello, {}!", name.value())))
    });
    let functions = Mapped::new(Map::new(vec![(s("acme_greet_string"), hello)]));
    match greet.evaluate(variables(vec![("name", str("Ada"))]), Some(functions)) {
        Ok(value) => println!("{}", value.to_string()),
        Err(error) => println!("error: {}", error.message()),
    }

    println!();
    println!("== An access policy, compiled once");
    // snippet: policy
    let policy = CelProgram::compile(
        "\
has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
)",
        None,
    )
    .expect("the policy is valid CEL");
    // end snippet
    println!("{}", policy.source());
    // snippet: policy
    let reader = &User { name: "alice", roles: &["reader"] };
    let admin = &User { name: "carol", roles: &["admin"] };
    let requests = [
        Request { method: "GET", path: "/docs/intro", user: Some(reader), owner: None },
        Request { method: "DELETE", path: "/docs/intro", user: Some(reader), owner: None },
        Request { method: "DELETE", path: "/docs/intro", user: Some(admin), owner: None },
        Request { method: "PUT", path: "/docs/alice-notes", user: Some(reader), owner: Some("alice") },
        Request { method: "PUT", path: "/docs/plan", user: Some(reader), owner: None },
        Request { method: "GET", path: "/docs/intro", user: None, owner: None },
    ];
    for request in &requests {
        let who = request.user.map_or("nobody", |user| user.name);
        let label = format!("{} {} by {who}", request.method, request.path);
        // Fail closed: a rule that can't decide denies.
        match policy.evaluate(variables(vec![("request", request.to_cel())]), None) {
            Ok(allowed) => {
                let allow = cast::<CelBool>(allowed).is_some_and(|b| b.value());
                println!("{label}: {}", if allow { "allow" } else { "deny" });
            }
            Err(error) => println!("{label}: deny ({})", error.message()),
        }
    }
    // end snippet
}
