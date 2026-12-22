//! A tour of Celvet, from Rust: CEL expressions compiled once and
//! evaluated against variables, the same in every language.
//!
//! The same program exists for each language Celvet supports, and they
//! all print the same text. See demos/README.md for how to run them.

use std::sync::Arc;

use celvet::{
    cel_map_of, cel_null, type_name, uint_to_string, CelBool, CelDouble, CelEnv, CelInt,
    CelList, CelMap, CelNull, CelProgram, CelString, CelType, CelUint, CelValue, CelvetError,
};
use temper_core::{cast, Map, Mapped};

// CEL values from Rust ones.
fn str(value: &str) -> CelValue {
    CelValue::new(CelString::new(value))
}

fn int(value: i64) -> CelValue {
    CelValue::new(CelInt::new(value))
}

fn list(items: Vec<CelValue>) -> CelValue {
    CelValue::new(CelList::new(items))
}

/// A map with string keys.
fn map(entries: Vec<(&str, CelValue)>) -> CelValue {
    let (keys, values): (Vec<_>, Vec<_>) = entries.into_iter().map(|(key, value)| (str(key), value)).unzip();
    cel_map_of(keys, values)
}

/// CEL variables, by name.
fn variables(entries: Vec<(&str, CelValue)>) -> Mapped<Arc<String>, CelValue> {
    let entries: Vec<_> = entries.into_iter().map(|(name, value)| (Arc::new(name.to_string()), value)).collect();
    Mapped::new(Map::new(entries))
}

/// A CEL value as CEL text.
fn show(value: &CelValue) -> String {
    let value = value.clone();
    if cast::<CelNull>(value.clone()).is_some() {
        "null".to_string()
    } else if let Some(b) = cast::<CelBool>(value.clone()) {
        b.value().to_string()
    } else if let Some(n) = cast::<CelInt>(value.clone()) {
        n.value().to_string()
    } else if let Some(n) = cast::<CelUint>(value.clone()) {
        format!("{}u", uint_to_string(n.bits()))
    } else if let Some(x) = cast::<CelDouble>(value.clone()) {
        x.value().to_string()
    } else if let Some(s) = cast::<CelString>(value.clone()) {
        format!("\"{}\"", s.value())
    } else if let Some(t) = cast::<CelType>(value.clone()) {
        t.name().to_string()
    } else if let Some(l) = cast::<CelList>(value.clone()) {
        let items: Vec<_> = l.items().iter().map(show).collect();
        format!("[{}]", items.join(", "))
    } else if let Some(m) = cast::<CelMap>(value.clone()) {
        let values = m.values();
        let entries: Vec<_> =
            m.keys().iter().zip(values.iter()).map(|(k, v)| format!("{}: {}", show(k), show(v))).collect();
        format!("{{{}}}", entries.join(", "))
    } else {
        format!("<{}>", type_name(value))
    }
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
        Ok(program) => match program.evaluate(vars.clone()) {
            Ok(value) => println!("{}", show(&value)),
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
            let roles = user.roles.iter().map(|role| str(role)).collect();
            entries.push(("user", map(vec![("name", str(user.name)), ("roles", list(roles))])));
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
        ("tags", list(vec![str("math"), str("engines")])),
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
    println!("== Strings and RE2 patterns");
    run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", &ada, None);
    run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", &ada, None);
    run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", &ada, None);
    run("name.matches('(?i)^ADA$')", &ada, None);
    run("name.matches('[')", &ada, None);

    println!();
    println!("== Names in a container");
    run("limit * 2", &variables(vec![("acme.limit", int(10))]), Some(CelEnv::new(Some("acme"), None)));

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
        match policy.evaluate(variables(vec![("request", request.to_cel())])) {
            Ok(allowed) => {
                let allow = cast::<CelBool>(allowed).is_some_and(|b| b.value());
                println!("{label}: {}", if allow { "allow" } else { "deny" });
            }
            Err(error) => println!("{label}: deny ({})", error.message()),
        }
    }
    // end snippet
}
