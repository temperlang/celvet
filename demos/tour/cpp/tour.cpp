// A tour of Celvet, from C++: CEL expressions compiled once and evaluated
// against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they all
// print the same text. See demos/README.md for how to run them.

#include <initializer_list>
#include <iostream>
#include <memory>
#include <sstream>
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

// CEL values from C++ ones.
static Value str(std::string const & value) { return celvet::CelString::make(value); }
static Value integer(int64_t value) { return celvet::CelInt::make(value); }

static Value strings(std::vector<std::string> const & items) {
  auto list = std::make_shared<std::vector<Value>>();
  for (auto const & item : items) {
    list->push_back(str(item));
  }
  return celvet::CelList::make(list);
}

// A map with string keys, in order.
static Value map(std::vector<std::pair<std::string, Value>> const & entries) {
  auto keys = std::make_shared<std::vector<Value>>();
  auto values = std::make_shared<std::vector<Value>>();
  for (auto const & entry : entries) {
    keys->push_back(str(entry.first));
    values->push_back(entry.second);
  }
  return celvet::celMapOf(keys, values);
}

static Vars variables(std::initializer_list<std::pair<char const *, Value>> entries) {
  auto vars = temper::core::Map::make<Str, Value>();
  for (auto const & entry : entries) {
    temper::core::MapBuilder::set(vars, Str(entry.first), entry.second);
  }
  return vars;
}

// A CEL value as CEL text.
static std::string show(Value const & value) {
  using std::dynamic_pointer_cast;
  std::ostringstream out;
  if (dynamic_pointer_cast<celvet::CelNull>(value)) {
    out << "null";
  } else if (auto b = dynamic_pointer_cast<celvet::CelBool>(value)) {
    out << (b->value ? "true" : "false");
  } else if (auto n = dynamic_pointer_cast<celvet::CelInt>(value)) {
    out << n->value;
  } else if (auto u = dynamic_pointer_cast<celvet::CelUint>(value)) {
    out << celvet::uintToString(u->bits).str() << "u";
  } else if (auto x = dynamic_pointer_cast<celvet::CelDouble>(value)) {
    out << x->value;
  } else if (auto s = dynamic_pointer_cast<celvet::CelString>(value)) {
    out << '"' << s->value.str() << '"';
  } else if (auto t = dynamic_pointer_cast<celvet::CelType>(value)) {
    out << t->name.str();
  } else if (auto l = dynamic_pointer_cast<celvet::CelList>(value)) {
    out << "[";
    for (size_t i = 0; i < l->items->size(); i += 1) {
      out << (i ? ", " : "") << show((*l->items)[i]);
    }
    out << "]";
  } else if (auto m = dynamic_pointer_cast<celvet::CelMap>(value)) {
    out << "{";
    for (size_t i = 0; i < m->keys->size(); i += 1) {
      out << (i ? ", " : "") << show((*m->keys)[i]) << ": " << show((*m->values)[i]);
    }
    out << "}";
  } else {
    out << "<" << celvet::typeName(value).str() << ">";
  }
  return out.str();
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
    std::cout << show(value.value()) << "\n";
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
    std::vector<std::pair<std::string, Value>> entries = {{"method", str(method)}, {"path", str(path)}};
    if (user) {
      entries.push_back({"user", map({{"name", str(user->name)}, {"roles", strings(user->roles)}})});
    }
    if (owner) {
      entries.push_back({"owner", str(owner)});
    }
    return map(entries);
  }
};

int main() {
  auto ada = variables({
      {"name", str("Ada")},
      {"age", integer(36)},
      {"score", celvet::CelDouble::make(4.5)},
      {"admin", celvet::CelBool::make(true)},
      {"manager", celvet::celNull()},
      {"tags", strings({"math", "engines"})},
      {"langs", map({{"en", str("native")}, {"fr", str("fluent")}})},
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

  std::cout << "\n== Strings and RE2 patterns\n";
  run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
  run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
  run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
  run("name.matches('(?i)^ADA$')", ada);
  run("name.matches('[')", ada);

  std::cout << "\n== Names in a container\n";
  run("limit * 2", variables({{"acme.limit", integer(10)}}), celvet::CelEnv::make(Str("acme")));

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
