// Times cel-go, for scripts/bench_corpus.py: a reference point across
// languages, since Temper has no Go backend yet, so there's no Celvet in Go.
//
//	go build -o build/bench .
//	build/bench check WORKLOADS
//	build/bench time PLAN WORKLOADS
//	build/bench mem LIBRARY WORKLOADS COPIES
//
// Two libraries: cel-go, parsed only (unchecked, as Celvet compiles
// without declarations), and cel-go-checked, type-checked with every name
// in the workload's fourth field declared dyn. See ../README.md for the
// formats and what each task does.
package main

import (
	"bufio"
	"fmt"
	"math"
	"os"
	"runtime"
	"strconv"
	"strings"
	"time"

	"github.com/google/cel-go/cel"
	"github.com/google/cel-go/common/types"
	"github.com/google/cel-go/common/types/ref"
	"github.com/google/cel-go/common/types/traits"
)

type workload struct {
	name, expression, vars string
	names                  []string
}

// unescape undoes scripts/bench.py's escape_field.
func unescape(field string) string {
	var out strings.Builder
	for i := 0; i < len(field); i++ {
		if field[i] == '\\' && i+1 < len(field) {
			i++
			switch field[i] {
			case 't':
				out.WriteByte('\t')
			case 'n':
				out.WriteByte('\n')
			default:
				out.WriteByte(field[i])
			}
		} else {
			out.WriteByte(field[i])
		}
	}
	return out.String()
}

func readWorkloads(path string) []workload {
	data, err := os.ReadFile(path)
	if err != nil {
		panic(err)
	}
	var out []workload
	for _, line := range strings.Split(string(data), "\n") {
		if line == "" {
			continue
		}
		fields := strings.Split(line, "\t")
		w := workload{name: fields[0], expression: unescape(fields[1]), vars: unescape(fields[2])}
		if len(fields) > 3 && fields[3] != "" {
			w.names = strings.Split(fields[3], ",")
		}
		out = append(out, w)
	}
	return out
}

// A library: how it compiles a workload, and its environment for the
// workload's variables.
type library struct {
	name    string
	checked bool
	plain   *cel.Env
	// Checked environments, by workload: every name declared dyn, made
	// once, outside the timing.
	envs map[string]*cel.Env
}

func newLibrary(name string) *library {
	env, err := cel.NewEnv()
	if err != nil {
		panic(err)
	}
	return &library{name: name, checked: name == "cel-go-checked", plain: env, envs: map[string]*cel.Env{}}
}

func (l *library) env(w *workload) (*cel.Env, error) {
	if env := l.envs[w.name]; env != nil {
		return env, nil
	}
	var options []cel.EnvOption
	seen := map[string]bool{}
	names := append([]string{}, w.names...)
	for name := range l.variables(w) {
		names = append(names, name)
	}
	for _, name := range names {
		if !seen[name] {
			seen[name] = true
			options = append(options, cel.Variable(name, cel.DynType))
		}
	}
	env, err := l.plain.Extend(options...)
	if err == nil {
		l.envs[w.name] = env
	}
	return env, err
}

func (l *library) compile(w *workload) (cel.Program, error) {
	var ast *cel.Ast
	var iss *cel.Issues
	env := l.plain
	if l.checked {
		var err error
		if env, err = l.env(w); err != nil {
			return nil, err
		}
		ast, iss = env.Compile(w.expression)
	} else {
		ast, iss = env.Parse(w.expression)
	}
	if iss != nil && iss.Err() != nil {
		return nil, iss.Err()
	}
	return env.Program(ast)
}

// The workload's variables, from its literal, evaluated once by cel-go.
func (l *library) variables(w *workload) map[string]any {
	out := map[string]any{}
	ast, iss := l.plain.Parse(w.vars)
	if iss != nil && iss.Err() != nil {
		panic(iss.Err())
	}
	program, err := l.plain.Program(ast)
	if err != nil {
		panic(err)
	}
	value, _, err := program.Eval(map[string]any{})
	if err != nil {
		panic(err)
	}
	m := value.(traits.Mapper)
	for it := m.Iterator(); it.HasNext() == types.True; {
		key := it.Next()
		out[string(key.(types.String))] = m.Get(key)
	}
	return out
}

// Values as text, the same in every worker (see ../README.md).

func showString(s string) string {
	var out strings.Builder
	out.WriteByte('"')
	for _, c := range s {
		switch {
		case c == '"' || c == '\\':
			out.WriteByte('\\')
			out.WriteRune(c)
		case c < 0x20:
			fmt.Fprintf(&out, "\\u%04x", c)
		default:
			out.WriteRune(c)
		}
	}
	out.WriteByte('"')
	return out.String()
}

func showDouble(x float64) string {
	switch {
	case math.IsInf(x, 1):
		return "Inf"
	case math.IsInf(x, -1):
		return "-Inf"
	case math.IsNaN(x):
		return "NaN"
	}
	text := strconv.FormatFloat(x, 'g', -1, 64)
	if !strings.ContainsAny(text, ".e") {
		text += ".0"
	}
	return text
}

func show(v ref.Val) string {
	switch value := v.(type) {
	case types.Null:
		return "null"
	case types.Bool:
		return strconv.FormatBool(bool(value))
	case types.Int:
		return strconv.FormatInt(int64(value), 10)
	case types.Uint:
		return strconv.FormatUint(uint64(value), 10) + "u"
	case types.Double:
		return showDouble(float64(value))
	case types.String:
		return showString(string(value))
	case types.Bytes:
		return fmt.Sprintf("b\"%x\"", []byte(value))
	case *types.Err:
		return "error: " + firstLine(value.Error())
	case traits.Mapper:
		var entries []string
		for it := value.Iterator(); it.HasNext() == types.True; {
			key := it.Next()
			entries = append(entries, show(key)+": "+show(value.Get(key)))
		}
		return "{" + strings.Join(entries, ", ") + "}"
	case traits.Lister:
		var items []string
		for it := value.Iterator(); it.HasNext() == types.True; {
			items = append(items, show(it.Next()))
		}
		return "[" + strings.Join(items, ", ") + "]"
	}
	return "<" + v.Type().TypeName() + ">"
}

func firstLine(text string) string {
	text, _, _ = strings.Cut(text, "\n")
	return strings.ReplaceAll(text, "\t", " ")
}

// check gives the library's result, or the first line of its error, or of
// its panic, caught.
func check(l *library, w *workload) (result string) {
	defer func() {
		if p := recover(); p != nil {
			result = "error: panicked: " + firstLine(fmt.Sprint(p))
		}
	}()
	program, err := l.compile(w)
	if err != nil {
		return "compile error: " + firstLine(err.Error())
	}
	value, _, err := program.Eval(l.variables(w))
	if err != nil {
		return "error: " + firstLine(err.Error())
	}
	return show(value)
}

// measure gives per-op seconds for each sample, and the ops per sample.
func measure(op func(), warmupMs, sampleMs float64, samples int, budgetMs float64) ([]float64, int) {
	start := time.Now()
	count := 0
	var elapsed float64
	for {
		op()
		count++
		elapsed = time.Since(start).Seconds()
		if elapsed*1000 >= warmupMs && count >= 2 {
			break
		}
	}
	perOp := elapsed / float64(count)
	inner := max(1, int(math.Round(sampleMs/1000/perOp)))
	samples = max(3, min(samples, int(budgetMs/1000/(perOp*float64(inner)))))
	times := make([]float64, samples)
	for i := range times {
		runtime.GC()
		begin := time.Now()
		for range inner {
			op()
		}
		times[i] = time.Since(begin).Seconds() / float64(inner)
	}
	return times, inner
}

func main() {
	args := os.Args[1:]
	out := bufio.NewWriter(os.Stdout)
	defer out.Flush()
	libraries := map[string]*library{"cel-go": newLibrary("cel-go"), "cel-go-checked": newLibrary("cel-go-checked")}
	switch args[0] {
	case "check":
		workloads := readWorkloads(args[1])
		for _, name := range []string{"cel-go", "cel-go-checked"} {
			for i := range workloads {
				w := &workloads[i]
				fmt.Fprintf(out, "%s\t%s\t%s\n", name, w.name, check(libraries[name], w))
			}
		}
	case "time":
		byName := map[string]*workload{}
		workloads := readWorkloads(args[2])
		for i := range workloads {
			byName[workloads[i].name] = &workloads[i]
		}
		plan, err := os.ReadFile(args[1])
		if err != nil {
			panic(err)
		}
		lines := strings.Split(strings.TrimSpace(string(plan)), "\n")
		var header [4]float64
		for i, field := range strings.Fields(lines[0]) {
			header[i], _ = strconv.ParseFloat(field, 64)
		}
		for _, line := range lines[1:] {
			fields := strings.Split(line, "\t")
			l, task, w := libraries[fields[0]], fields[1], byName[fields[2]]
			var op func()
			shown := "compiled"
			if task == "compile" {
				if _, err := l.compile(w); err != nil {
					panic(err)
				}
				op = func() {
					if _, err := l.compile(w); err != nil {
						panic(err)
					}
				}
			} else {
				program, err := l.compile(w)
				if err != nil {
					panic(err)
				}
				vars := l.variables(w)
				value, _, err := program.Eval(vars)
				if err != nil {
					panic(err)
				}
				shown = show(value)
				op = func() { program.Eval(vars) }
			}
			times, inner := measure(op, header[0], header[1], int(header[2]), header[3])
			texts := make([]string, len(times))
			for i, t := range times {
				texts[i] = strconv.FormatFloat(t, 'e', 9, 64)
			}
			fmt.Fprintf(out, "%s\t%s\t%s\t%d\t%s\t%s\n", fields[0], task, w.name, inner, shown, strings.Join(texts, " "))
			out.Flush()
		}
	default:
		// Keeps COPIES programs of every workload, evaluating each once.
		copies, _ := strconv.Atoi(args[3])
		var kept []cel.Program
		if l := libraries[args[1]]; l != nil {
			workloads := readWorkloads(args[2])
			for i := range workloads {
				w := &workloads[i]
				vars := l.variables(w)
				for range copies {
					program, err := l.compile(w)
					if err != nil {
						panic(err)
					}
					program.Eval(vars)
					kept = append(kept, program)
				}
			}
		}
		fmt.Fprintln(out, len(kept))
		runtime.KeepAlive(kept)
		// Peak resident memory of this process image, from Linux.
		status, _ := os.ReadFile("/proc/self/status")
		for _, line := range strings.Split(string(status), "\n") {
			if strings.HasPrefix(line, "VmHWM:") {
				fmt.Fprintf(out, "peak %s\n", strings.Fields(line)[1])
			}
		}
	}
}
