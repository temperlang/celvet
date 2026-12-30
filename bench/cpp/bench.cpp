// Times Celvet in C++, for scripts/bench.py. C++ has no other CEL
// implementation here (cel-cpp builds only with Bazel), so Celvet runs
// alone, for its own times.
//
//     ./build/bench check WORKLOADS
//     ./build/bench time PLAN WORKLOADS
//     ./build/bench mem LIBRARY WORKLOADS COPIES
//
// See ../README.md for the formats and what each task does.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#include <vector>

#include "celvet/init.hpp"
#include "temper-core/core.hpp"

using celvet::CelValue;
using temper::core::Str;

using Value = std::shared_ptr<CelValue>;
using Program = std::shared_ptr<celvet::CelProgram>;
using Vars = std::shared_ptr<temper::core::Mapped::Ordered<Str, Value>>;

static Program compile(std::string const & source) {
  auto program = celvet::CelProgram::compile(Str(source));
  if (!program.has_value()) {
    throw std::runtime_error("compile: " + program.error()->get_message().str());
  }
  return program.value();
}

static Value evaluate(Program const & program, Vars const & vars) {
  auto value = program->evaluate(vars);
  if (!value.has_value()) {
    throw std::runtime_error("evaluate: " + value.error()->message.str());
  }
  return value.value();
}

// A workload's variables, from its literal, evaluated once.
static Vars variables(std::string const & literal) {
  auto map = std::dynamic_pointer_cast<celvet::CelMap>(evaluate(compile(literal), temper::core::Map::make<Str, Value>()));
  auto vars = temper::core::Map::make<Str, Value>();
  for (size_t i = 0; i < map->keys->size(); i += 1) {
    auto key = std::dynamic_pointer_cast<celvet::CelString>((*map->keys)[i]);
    temper::core::MapBuilder::set(vars, key->value, (*map->values)[i]);
  }
  return vars;
}

static std::string show(Value const & value) {
  using std::dynamic_pointer_cast;
  std::ostringstream out;
  if (auto b = dynamic_pointer_cast<celvet::CelBool>(value)) {
    out << (b->value ? "true" : "false");
  } else if (auto n = dynamic_pointer_cast<celvet::CelInt>(value)) {
    out << n->value;
  } else if (auto s = dynamic_pointer_cast<celvet::CelString>(value)) {
    out << '"' << s->value.str() << '"';
  } else if (auto l = dynamic_pointer_cast<celvet::CelList>(value)) {
    out << "[";
    for (size_t i = 0; i < l->items->size(); i += 1) {
      out << (i ? ", " : "") << show((*l->items)[i]);
    }
    out << "]";
  } else {
    out << "<" << celvet::typeName(value).str() << ">";
  }
  return out.str();
}

static std::vector<std::string> split(std::string const & line) {
  std::vector<std::string> fields;
  std::istringstream in(line);
  std::string field;
  while (std::getline(in, field, '\t')) {
    fields.push_back(field);
  }
  return fields;
}

static std::vector<std::string> readLines(std::string const & path) {
  std::ifstream in(path);
  std::vector<std::string> lines;
  std::string line;
  while (std::getline(in, line)) {
    if (!line.empty()) lines.push_back(line);
  }
  return lines;
}

struct Workload {
  std::string name, expression, vars;
};

// Undoes scripts/bench.py's escape_field: `\\`, `\t`, and `\n`.
static std::string unescape(std::string const & field) {
  std::string out;
  for (size_t i = 0; i < field.size(); ++i) {
    char c = field[i];
    if (c == '\\' && i + 1 < field.size()) {
      c = field[++i];
      c = c == 't' ? '\t' : c == 'n' ? '\n' : c;
    }
    out += c;
  }
  return out;
}

static std::vector<Workload> readWorkloads(std::string const & path) {
  std::vector<Workload> workloads;
  for (auto const & line : readLines(path)) {
    auto fields = split(line);
    workloads.push_back({fields[0], unescape(fields[1]), unescape(fields[2])});
  }
  return workloads;
}

using Clock = std::chrono::steady_clock;

static double since(Clock::time_point start) {
  return std::chrono::duration<double>(Clock::now() - start).count();
}

// Per-op seconds for each sample; sets the ops per sample.
static std::vector<double> measure(std::function<void()> const & op, double warmupMs, double sampleMs, int samples,
                                   double budgetMs, long & inner) {
  long count = 0;
  double elapsed;
  auto start = Clock::now();
  for (;;) {
    op();
    count += 1;
    elapsed = since(start);
    if (elapsed * 1000 >= warmupMs && count >= 2) break;
  }
  double perOp = elapsed / count;
  inner = std::max(1L, std::lround(sampleMs / 1000 / perOp));
  samples = std::max(3, std::min(samples, static_cast<int>(budgetMs / 1000 / (perOp * inner))));
  std::vector<double> times;
  for (int i = 0; i < samples; i += 1) {
    auto begin = Clock::now();
    for (long j = 0; j < inner; j += 1) op();
    times.push_back(since(begin) / inner);
  }
  return times;
}

int main(int argc, char ** argv) {
  std::string mode = argv[1];
  if (mode == "check") {
    for (auto const & workload : readWorkloads(argv[2])) {
      std::string result;
      try {
        result = show(evaluate(compile(workload.expression), variables(workload.vars)));
      } catch (std::exception const & error) {
        result = std::string("error: ") + error.what();
        for (auto & c : result) {
          if (c == '\t' || c == '\n') c = ' ';
        }
      }
      std::cout << "celvet\t" << workload.name << "\t" << result << "\n";
    }
  } else if (mode == "time") {
    std::map<std::string, Workload> workloads;
    for (auto & workload : readWorkloads(argv[3])) workloads[workload.name] = workload;
    auto lines = readLines(argv[2]);
    std::istringstream header(lines[0]);
    double warmupMs, sampleMs, budgetMs;
    int samples;
    header >> warmupMs >> sampleMs >> samples >> budgetMs;
    for (size_t i = 1; i < lines.size(); i += 1) {
      auto fields = split(lines[i]);
      auto const & library = fields[0];
      auto const & task = fields[1];
      auto const & workload = workloads.at(fields[2]);
      long inner = 0;
      std::vector<double> times;
      std::string shown = "compiled";
      if (task == "compile") {
        times = measure([&] { compile(workload.expression); }, warmupMs, sampleMs, samples, budgetMs, inner);
      } else {
        auto program = compile(workload.expression);
        auto vars = variables(workload.vars);
        shown = show(evaluate(program, vars));
        times = measure([&] { evaluate(program, vars); }, warmupMs, sampleMs, samples, budgetMs, inner);
      }
      std::cout << library << "\t" << task << "\t" << workload.name << "\t" << inner << "\t" << shown << "\t";
      for (size_t j = 0; j < times.size(); j += 1) {
        char text[32];
        std::snprintf(text, sizeof text, "%.9g", times[j]);
        std::cout << (j ? " " : "") << text;
      }
      std::cout << std::endl;
    }
  } else if (std::string(argv[2]) != "none") {
    // Keeps COPIES programs of every workload, evaluating each once.
    long copies = std::stol(argv[4]);
    std::vector<Program> kept;
    for (auto const & workload : readWorkloads(argv[3])) {
      auto vars = variables(workload.vars);
      for (long i = 0; i < copies; i += 1) {
        auto program = compile(workload.expression);
        evaluate(program, vars);
        kept.push_back(program);
      }
    }
    std::cout << kept.size() << "\n";
  }
  if (mode == "mem") {
    // Peak resident memory of this process image, from Linux.
    std::ifstream status("/proc/self/status");
    std::string line;
    while (std::getline(status, line)) {
      if (line.rfind("VmHWM:", 0) == 0) {
        std::istringstream in(line.substr(6));
        long kib;
        in >> kib;
        std::cout << "peak " << kib << "\n";
      }
    }
  }
  return 0;
}
