// A tour of Celvet, from C++: CEL expressions compiled once and evaluated
// against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they all
// print the same text. See demos/README.md for how to run them.

#include <initializer_list>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "celvet/init.hpp"
#include "temper-core/core.hpp"

using celvet::CelValue;
using temper::core::Str;

using Value = std::shared_ptr<CelValue>;
// The variables a program evaluates with, by name.
using Vars = std::shared_ptr<temper::core::Mapped::Ordered<Str, Value>>;

static Value str(std::string const & value) { return celvet::CelString::make(value); }

// A Temper map, in order, from C++ pairs: the variables a program
// evaluates with, or what celStringMap makes a CEL map from.
static Vars variables(std::initializer_list<std::pair<char const *, Value>> entries) {
  auto vars = temper::core::Map::make<Str, Value>();
  for (auto const & entry : entries) {
    temper::core::MapBuilder::set(vars, Str(entry.first), entry.second);
  }
  return vars;
}

// A Temper list, from C++ items.
template <typename T>
static std::shared_ptr<std::vector<T>> list(std::initializer_list<T> items) {
  return std::make_shared<std::vector<T>>(items);
}

static Value strings(std::vector<std::string> const & items) {
  auto list = std::make_shared<std::vector<Str>>();
  for (auto const & item : items) {
    list->push_back(Str(item));
  }
  return celvet::celStringList(list);
}

// snippet: run
// Compiles and evaluates `source`, printing the result or the error.
// Temper's errors come back in an Expected, the error or the value.
static void run(std::string const & source, Vars const & vars, std::shared_ptr<celvet::CelEnv> const & env = nullptr) {
  std::cout << "> " << source << "\n";
  auto program = celvet::CelProgram::compile(source, env);
  if (!program.has_value()) {
    // For now every compile error is a syntax error.
    if (auto error = std::dynamic_pointer_cast<celvet::CelSyntaxError>(program.error())) {
      std::cout << "syntax error at " << error->offset << ": " << error->message.str() << "\n";
    } else {
      std::cout << "error: " << program.error()->get_message().str() << "\n";
    }
    return;
  }
  auto value = program.value()->evaluate(vars);
  if (value.has_value()) {
    std::cout << value.value()->toString().str() << "\n";
  } else {
    std::cout << "error: " << value.error()->message.str() << "\n";
  }
}
// end snippet

struct User {
  std::string name;
  std::vector<std::string> roles;
};

// A request to check against the policy; user and owner may be null.
struct Request {
  std::string method;
  std::string path;
  User const * user;
  char const * owner;

  // The request as a CEL map, without the fields it lacks.
  Value toCel() const {
    auto entries = variables({{"method", str(method)}, {"path", str(path)}});
    if (user) {
      Value cel = celvet::celStringMap(variables({{"name", str(user->name)}, {"roles", strings(user->roles)}}));
      temper::core::MapBuilder::set(entries, Str("user"), cel);
    }
    if (owner) {
      temper::core::MapBuilder::set(entries, Str("owner"), str(owner));
    }
    return celvet::celStringMap(entries);
  }
};

int main() {
  auto ada = variables({
      {"name", str("Ada")},
      {"age", celvet::CelInt::make(36)},
      {"score", celvet::CelDouble::make(4.5)},
      {"admin", celvet::CelBool::make(true)},
      {"manager", celvet::celNull()},
      {"tags", strings({"math", "engines"})},
      {"langs", celvet::celStringMap(variables({{"en", str("native")}, {"fr", str("fluent")}}))},
  });

  std::cout << "== Variables of every kind\n";
  run("name + ' Lovelace'", ada);
  run("age * 2 + 1", ada);
  run("score / 2.0", ada);
  run("admin && manager == null", ada);
  run("tags[1] + ' and ' + tags[0]", ada);
  run("langs['fr']", ada);
  run("size(tags) + size(langs)", ada);
  run("age == 36.0 && 36u == age", ada);
  run("[type(age), type(score), type(manager)]", ada);
  run("{'who': name, 'adult': age >= 18, 'next': [age + 1, score + 0.25]}", ada);

  std::cout << "\n== Errors\n";
  run("age +", ada);
  run("'unclosed", ada);
  run("9223372036854775807 + 1", ada);
  run("langs['de']", ada);
  run("age / 0", ada);
  run("langs['de'] == 'gut' || age > 30", ada);
  run("age / 0 > 1 && !admin", ada);

  std::cout << "\n== has() and macros\n";
  run("has(langs.fr) && !has(langs.de)", ada);
  run("tags.all(t, size(t) >= 4)", ada);
  run("tags.exists(t, t.startsWith('eng'))", ada);
  run("tags.exists_one(t, t.contains('a'))", ada);
  run("tags.map(t, size(t))", ada);
  run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada);
  run("langs.all(code, code.size() == 2)", ada);

  std::cout << "\n== Optional values\n";
  run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada);
  run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada);
  run("langs.?fr.optMap(l, l + '!')", ada);

  std::cout << "\n== Strings and RE2 patterns\n";
  run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
  run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
  run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
  run("name.matches('(?i)^ADA$')", ada);
  run("name.matches('[')", ada);

  std::cout << "\n== Extensions\n";
  // Extensions come in by the environment, CelEnv's fifth setting: here
  // every one of them.
  auto extended = celvet::CelEnv::make(nullptr, nullptr, nullptr, nullptr, celvet::allExtensions());
  run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended);
  run("tags.join(' & ').upperAscii()", ada, extended);
  run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended);
  run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended);
  run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended);
  run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended);

  std::cout << "\n== Timestamps and durations\n";
  run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada);
  run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada);
  run("duration('1h') - duration('90m') < duration('0')", ada);
  run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada);

  std::cout << "\n== JSON in and out\n";
  {
    // Plain JSON, read with Temper's std/json, as a variable, and a
    // result back as JSON text.
    auto tree = temper_std::parseJson(Str(R"({"id": 7, "items": ["tea", "cake"], "paid": true})")).value();
    auto order = celvet::celFromJsonTree(tree).value();
    std::cout << order->toString().str() << "\n";
    auto summary = celvet::CelProgram::compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}", nullptr).value();
    std::cout << "> " << summary->get_source().str() << "\n";
    auto result = summary->evaluate(variables({{"order", order}})).value();
    auto out = temper_std::JsonTextProducer::make();
    celvet::celToJson(result).value()->produce(out);
    std::cout << out->toJsonString().value().str() << "\n";
  }

  std::cout << "\n== Names in a container\n";
  run("limit * 2", variables({{"acme.limit", celvet::CelInt::make(10)}}), celvet::CelEnv::make(Str("acme")));

  std::cout << "\n== A host function, declared and checked\n";
  {
    // The checker knows `name` and `acme.greet`; the implementation is
    // bound to the overload's id when the program runs. CelEnv takes its
    // settings in order: container, macros, declarations, and costLimit.
    using namespace celvet;
    auto text = CelTypeSpec::stringType();
    auto overloads = list<std::shared_ptr<CelOverload>>({CelOverload::make("acme_greet_string", list<std::shared_ptr<CelTypeSpec>>({text}), text)});
    auto declarations = CelDeclarations::make(
        list<std::shared_ptr<CelVariable>>({CelVariable::make("name", text)}),
        list<std::shared_ptr<CelFunction>>({CelFunction::make("acme.greet", overloads)}));
    auto greet = CelProgram::compile("acme.greet(name)", CelEnv::make(nullptr, nullptr, declarations)).value();
    std::cout << "> " << greet->get_source().str() << "\n";
    std::cout << greet->get_resultType()->toString().str() << ", cost " << greet->estimateCost()->toString().str() << "\n";
    auto functions = temper::core::Map::make<Str, CelImplementation>();
    temper::core::MapBuilder::set(functions, Str("acme_greet_string"), CelImplementation([](auto args) -> Value {
      auto name = std::dynamic_pointer_cast<CelString>((*args)[0]);
      return CelString::make("Hello, " + name->value.str() + "!");
    }));
    std::cout << greet->evaluate(variables({{"name", str("Ada")}}), functions).value()->toString().str() << "\n";
  }

  std::cout << "\n== An access policy, compiled once\n";
  // snippet: policy
  auto policy = celvet::CelProgram::compile(R"(has(request.user) && (
  'admin' in request.user.roles
  || request.method == 'GET' && request.path.startsWith('/docs/')
  || request.method == 'PUT'
    && request.path.matches('^/docs/[a-z0-9-]+$')
    && request.user.name == request.owner
))").value();
  // end snippet
  std::cout << policy->source.str() << "\n";
  // snippet: policy
  User reader{"alice", {"reader"}};
  User admin{"carol", {"admin"}};
  std::vector<Request> requests = {
      {"GET", "/docs/intro", &reader, nullptr},
      {"DELETE", "/docs/intro", &reader, nullptr},
      {"DELETE", "/docs/intro", &admin, nullptr},
      {"PUT", "/docs/alice-notes", &reader, "alice"},
      {"PUT", "/docs/plan", &reader, nullptr},
      {"GET", "/docs/intro", nullptr, nullptr},
  };
  for (auto const & request : requests) {
    std::string label = request.method + " " + request.path + " by " + (request.user ? request.user->name : "nobody");
    // Fail closed: a rule that can't decide denies.
    auto allowed = policy->evaluate(variables({{"request", request.toCel()}}));
    if (allowed.has_value()) {
      auto b = std::dynamic_pointer_cast<celvet::CelBool>(allowed.value());
      std::cout << label << ": " << (b && b->value ? "allow" : "deny") << "\n";
    } else {
      std::cout << label << ": deny (" << allowed.error()->message.str() << ")\n";
    }
  }
  // end snippet
  return 0;
}
