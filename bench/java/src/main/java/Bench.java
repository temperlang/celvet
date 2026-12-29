// Times CEL implementations in Java, for scripts/bench.py.
//
//     build/install/celvet-bench/bin/celvet-bench check WORKLOADS
//     build/install/celvet-bench/bin/celvet-bench time PLAN WORKLOADS
//     build/install/celvet-bench/bin/celvet-bench mem LIBRARY WORKLOADS COPIES
//
// See ../README.md for the formats and what each task does.

import celvet.CelBool;
import celvet.CelBytes;
import celvet.CelDouble;
import celvet.CelInt;
import celvet.CelList;
import celvet.CelMap;
import celvet.CelNull;
import celvet.CelProgram;
import celvet.CelString;
import celvet.CelUint;
import celvet.CelValue;
import celvet.CelvetGlobal;
import dev.cel.common.CelAbstractSyntaxTree;
import dev.cel.common.types.SimpleType;
import dev.cel.compiler.CelCompiler;
import dev.cel.compiler.CelCompilerBuilder;
import dev.cel.compiler.CelCompilerFactory;
import dev.cel.parser.CelStandardMacro;
import dev.cel.runtime.CelRuntime;
import dev.cel.runtime.CelRuntimeFactory;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.stream.Collectors;

public class Bench {
    /** What the bench needs of a library. */
    interface Library {
        Object compile(String source) throws Exception;

        Object variables(String literal) throws Exception;

        Object evaluate(Object program, Object vars) throws Exception;

        String show(Object value);
    }

    static Map<String, CelValue> celvetVariables(String literal) throws Exception {
        CelMap values = (CelMap) CelProgram.compile(literal).evaluate(Map.of());
        Map<String, CelValue> vars = new LinkedHashMap<>();
        for (int i = 0; i < values.getLength(); i += 1) {
            vars.put(((CelString) values.getKeys().get(i)).getValue(), values.getValues().get(i));
        }
        return vars;
    }

    // Values as text, the same in every worker (see ../README.md).

    static String showString(String s) {
        StringBuilder out = new StringBuilder("\"");
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') out.append('\\').append(c);
            else if (c < 0x20) out.append(String.format("\\u%04x", (int) c));
            else out.append(c);
        }
        return out.append('"').toString();
    }

    static String showDouble(double x) {
        String text = Double.toString(x);
        return text.matches(".*[.EIN].*") ? text : text + ".0";
    }

    static String showBytes(byte[] bytes) {
        StringBuilder out = new StringBuilder("b\"");
        for (byte b : bytes) out.append(String.format("%02x", b & 255));
        return out.append('"').toString();
    }

    static String showCelvet(Object value) {
        if (value instanceof CelNull) return "null";
        if (value instanceof CelBool b) return String.valueOf(b.isValue());
        if (value instanceof CelInt n) return String.valueOf(n.getValue());
        // A uint's 64 bits, held in a signed long.
        if (value instanceof CelUint u) return Long.toUnsignedString(u.getBits()) + "u";
        if (value instanceof CelDouble d) return showDouble(d.getValue());
        if (value instanceof CelString s) return showString(s.getValue());
        if (value instanceof CelBytes b) {
            byte[] bytes = new byte[b.getBytes().size()];
            for (int i = 0; i < bytes.length; i += 1) bytes[i] = (byte) (int) b.getBytes().get(i);
            return showBytes(bytes);
        }
        if (value instanceof CelList l) {
            return l.getItems().stream().map(Bench::showCelvet).collect(Collectors.joining(", ", "[", "]"));
        }
        if (value instanceof CelMap m) {
            List<String> entries = new ArrayList<>();
            for (int i = 0; i < m.getLength(); i += 1) {
                entries.add(showCelvet(m.getKeys().get(i)) + ": " + showCelvet(m.getValues().get(i)));
            }
            return String.join(", ", entries).transform(text -> "{" + text + "}");
        }
        return "<" + CelvetGlobal.typeName((CelValue) value) + ">";
    }

    static Library celvet() {
        return new Library() {
            public Object compile(String source) throws Exception {
                return CelProgram.compile(source);
            }

            public Object variables(String literal) throws Exception {
                return celvetVariables(literal);
            }

            @SuppressWarnings("unchecked")
            public Object evaluate(Object program, Object vars) throws Exception {
                return ((CelProgram) program).evaluate((Map<String, CelValue>) vars);
            }

            public String show(Object value) {
                return showCelvet(value);
            }
        };
    }

    /** cel-java's values: Java's, Guava's UnsignedLong, and its own bytes and null. */
    static String showJava(Object value) {
        if (value == null || value instanceof dev.cel.common.values.NullValue
            || value instanceof com.google.protobuf.NullValue) return "null";
        if (value instanceof Boolean || value instanceof Long) return String.valueOf(value);
        if (value instanceof com.google.common.primitives.UnsignedLong u) return u + "u";
        if (value instanceof Double d) return showDouble(d);
        if (value instanceof String s) return showString(s);
        if (value instanceof dev.cel.common.values.CelByteString b) return showBytes(b.toByteArray());
        if (value instanceof com.google.protobuf.ByteString b) return showBytes(b.toByteArray());
        if (value instanceof List<?> l) return l.stream().map(Bench::showJava).collect(Collectors.joining(", ", "[", "]"));
        if (value instanceof Map<?, ?> m) {
            return m.entrySet().stream().map(e -> showJava(e.getKey()) + ": " + showJava(e.getValue()))
                .collect(Collectors.joining(", ", "{", "}"));
        }
        return "<" + value.getClass().getSimpleName() + ">";
    }

    /**
     * cel-java, from source to a program: parsed only, as Celvet does, or
     * also type-checked, with every variable declared dyn. Both run on its
     * planner runtime, which takes parsed-only expressions; the standard
     * one, deprecated since, takes only checked ones.
     */
    static Library celJava(boolean checked, List<String> names) {
        CelCompilerBuilder builder =
            CelCompilerFactory.standardCelCompilerBuilder().setStandardMacros(CelStandardMacro.STANDARD_MACROS);
        if (checked) {
            for (String name : names) {
                builder.addVar(name, SimpleType.DYN);
            }
        }
        CelCompiler compiler = builder.build();
        CelRuntime runtime = CelRuntimeFactory.plannerRuntimeBuilder().build();
        return new Library() {
            public Object compile(String source) throws Exception {
                CelAbstractSyntaxTree ast = checked ? compiler.compile(source).getAst() : compiler.parse(source).getAst();
                return runtime.createProgram(ast);
            }

            public Object variables(String literal) throws Exception {
                return runtime.createProgram(compiler.parse(literal).getAst()).eval();
            }

            @SuppressWarnings("unchecked")
            public Object evaluate(Object program, Object vars) throws Exception {
                return ((CelRuntime.Program) program).eval((Map<String, ?>) vars);
            }

            public String show(Object value) {
                return showJava(value);
            }
        };
    }

    /** A workload, and the names it needs declared beyond its variables, if any. */
    record Workload(String expression, String vars, List<String> names) {}

    /** Undoes scripts/bench.py's escape_field. */
    static String unescape(String field) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < field.length(); i += 1) {
            char c = field.charAt(i);
            if (c == '\\' && i + 1 < field.length()) {
                char next = field.charAt(++i);
                out.append(next == 't' ? '\t' : next == 'n' ? '\n' : next);
            } else {
                out.append(c);
            }
        }
        return out.toString();
    }

    static Map<String, Workload> readWorkloads(String path) throws Exception {
        Map<String, Workload> workloads = new LinkedHashMap<>();
        for (String line : Files.readAllLines(Path.of(path), StandardCharsets.UTF_8)) {
            if (line.isEmpty()) continue;
            String[] fields = line.split("\t", -1);
            List<String> names = fields.length > 3 && !fields[3].isEmpty() ? List.of(fields[3].split(",")) : List.of();
            workloads.put(fields[0], new Workload(unescape(fields[1]), unescape(fields[2]), names));
        }
        return workloads;
    }

    static String failure(String prefix, Exception error) {
        String result = (prefix + error).replaceAll("[\t\n]", " ");
        return result.substring(0, Math.min(200, result.length()));
    }

    static Map<String, Library> libraries(Map<String, Workload> workloads) throws Exception {
        List<String> names = new ArrayList<>();
        for (Workload workload : workloads.values()) {
            List<String> found = new ArrayList<>(workload.names());
            try {
                found.addAll(celvetVariables(workload.vars()).keySet());
            } catch (Exception error) {
                // A literal Celvet can't evaluate declares nothing.
            }
            for (String name : found) {
                if (!names.contains(name)) names.add(name);
            }
        }
        Map<String, Library> libraries = new LinkedHashMap<>();
        libraries.put("celvet", celvet());
        libraries.put("cel-java", celJava(false, names));
        libraries.put("cel-java-checked", celJava(true, names));
        return libraries;
    }

    interface Op {
        Object run() throws Exception;
    }

    static Object last;

    /** Where each op's result goes, so the JIT can't drop the work. */
    static volatile Object sink;

    /** Per-op seconds for each sample, then the ops per sample, last. */
    static double[] measure(Op op, double warmupMs, double sampleMs, int samples, double budgetMs) throws Exception {
        int count = 0;
        double elapsed;
        long start = System.nanoTime();
        while (true) {
            last = op.run();
            count += 1;
            elapsed = (System.nanoTime() - start) / 1e9;
            if (elapsed * 1000 >= warmupMs && count >= 2) break;
        }
        double perOp = elapsed / count;
        int inner = Math.max(1, (int) Math.round(sampleMs / 1000 / perOp));
        samples = Math.max(3, Math.min(samples, (int) (budgetMs / 1000 / (perOp * inner))));
        double[] times = new double[samples + 1];
        for (int i = 0; i < samples; i += 1) {
            System.gc();
            long begin = System.nanoTime();
            for (int j = 0; j < inner; j += 1) sink = op.run();
            times[i] = (System.nanoTime() - begin) / 1e9 / inner;
        }
        times[samples] = inner;
        return times;
    }

    public static void main(String[] args) throws Exception {
        String mode = args[0];
        Map<String, Workload> workloads = readWorkloads(mode.equals("check") ? args[1] : args[2]);
        Map<String, Library> libraries = libraries(workloads);
        if (mode.equals("check")) {
            for (var library : libraries.entrySet()) {
                Library lib = library.getValue();
                for (var workload : workloads.entrySet()) {
                    String result;
                    Workload w = workload.getValue();
                    Object program = null;
                    try {
                        program = lib.compile(w.expression());
                        result = null;
                    } catch (Exception error) {
                        result = failure("compile error: ", error);
                    }
                    if (result == null) {
                        try {
                            result = lib.show(lib.evaluate(program, lib.variables(w.vars())));
                        } catch (Exception error) {
                            result = failure("error: ", error);
                        }
                    }
                    System.out.println(library.getKey() + "\t" + workload.getKey() + "\t" + result);
                }
            }
        } else if (mode.equals("time")) {
            List<String> lines = Files.readAllLines(Path.of(args[1]), StandardCharsets.UTF_8);
            String[] header = lines.get(0).split(" ");
            for (String line : lines.subList(1, lines.size())) {
                if (line.isEmpty()) continue;
                String[] fields = line.split("\t");
                String library = fields[0], task = fields[1], name = fields[2];
                Library lib = libraries.get(library);
                Workload workload = workloads.get(name);
                Op op;
                if (task.equals("compile")) {
                    op = () -> lib.compile(workload.expression());
                } else {
                    Object program = lib.compile(workload.expression());
                    Object vars = lib.variables(workload.vars());
                    op = () -> lib.evaluate(program, vars);
                }
                double[] times = measure(op, Double.parseDouble(header[0]), Double.parseDouble(header[1]),
                    Integer.parseInt(header[2]), Double.parseDouble(header[3]));
                int samples = times.length - 1;
                StringBuilder shown = new StringBuilder();
                for (int i = 0; i < samples; i += 1) {
                    shown.append(i > 0 ? " " : "").append(String.format(Locale.ROOT, "%.9g", times[i]));
                }
                String check = task.equals("compile") ? "compiled" : lib.show(last);
                System.out.println(String.join("\t", library, task, name, String.valueOf((int) times[samples]), check,
                    shown.toString()));
            }
        } else if (!args[1].equals("none")) {
            // Keeps COPIES programs of every workload, evaluating each once.
            Library lib = libraries.get(args[1]);
            int copies = Integer.parseInt(args[3]);
            List<Object> kept = new ArrayList<>();
            for (Workload workload : workloads.values()) {
                Object vars = lib.variables(workload.vars());
                for (int i = 0; i < copies; i += 1) {
                    Object program = lib.compile(workload.expression());
                    lib.evaluate(program, vars);
                    kept.add(program);
                }
            }
            System.out.println(kept.size());
        }
        if (mode.equals("mem")) {
            // Peak resident memory of this process image, from Linux.
            for (String line : Files.readAllLines(Path.of("/proc/self/status"))) {
                if (line.startsWith("VmHWM:")) System.out.println("peak " + line.split("\\s+")[1]);
            }
        }
    }
}
