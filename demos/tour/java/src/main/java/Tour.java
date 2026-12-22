// A tour of Celvet, from Java: CEL expressions compiled once and
// evaluated against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

import celvet.CelBool;
import celvet.CelDouble;
import celvet.CelEnv;
import celvet.CelEvaluationException;
import celvet.CelInt;
import celvet.CelList;
import celvet.CelMap;
import celvet.CelNull;
import celvet.CelProgram;
import celvet.CelString;
import celvet.CelSyntaxException;
import celvet.CelType;
import celvet.CelUint;
import celvet.CelValue;
import celvet.CelvetGlobal;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

public class Tour {
    /** A map with string keys, in order. */
    static CelValue map(Map<String, CelValue> entries) {
        List<CelValue> keys = entries.keySet().stream().<CelValue>map(CelString::new).toList();
        return CelvetGlobal.celMapOf(keys, new ArrayList<>(entries.values()));
    }

    /** A list of strings. */
    static CelValue strings(List<String> items) {
        return new CelList(items.stream().<CelValue>map(CelString::new).toList());
    }

    /** A CEL value as CEL text. */
    static String show(CelValue value) {
        return switch (value) {
            case CelNull n -> "null";
            case CelBool b -> String.valueOf(b.isValue());
            case CelInt n -> String.valueOf(n.getValue());
            case CelUint n -> CelvetGlobal.uintToString(n.getBits()) + "u";
            case CelDouble x -> String.valueOf(x.getValue());
            case CelString s -> "\"" + s.getValue() + "\"";
            case CelType t -> t.getName();
            case CelList l -> l.getItems().stream().map(Tour::show).collect(Collectors.joining(", ", "[", "]"));
            case CelMap m -> IntStream.range(0, m.getLength())
                .mapToObj(i -> show(m.getKeys().get(i)) + ": " + show(m.getValues().get(i)))
                .collect(Collectors.joining(", ", "{", "}"));
            default -> "<" + CelvetGlobal.typeName(value) + ">";
        };
    }

    // snippet: run
    /** Compiles and evaluates `source`, printing the result or the error. */
    static void run(String source, Map<String, CelValue> vars, CelEnv env) {
        System.out.println("> " + source);
        try {
            CelProgram program = CelProgram.compile(source, env);
            System.out.println(show(program.evaluate(vars)));
        } catch (CelSyntaxException error) {
            System.out.println("syntax error at " + error.getOffset() + ": " + error.getMessage());
        } catch (CelEvaluationException error) {
            System.out.println("error: " + error.getMessage());
        }
    }
    // end snippet

    static void run(String source, Map<String, CelValue> vars) {
        run(source, vars, null);
    }

    record User(String name, List<String> roles) {}

    /** A request to check against the policy; user and owner may be null. */
    record Request(String method, String path, User user, String owner) {
        /** The request as a CEL map, without the fields it lacks. */
        CelValue toCel() {
            Map<String, CelValue> entries = new LinkedHashMap<>();
            entries.put("method", new CelString(method));
            entries.put("path", new CelString(path));
            if (user != null) {
                entries.put("user", map(Map.of("name", new CelString(user.name()), "roles", strings(user.roles()))));
            }
            if (owner != null) {
                entries.put("owner", new CelString(owner));
            }
            return map(entries);
        }
    }

    public static void main(String[] args) {
        Map<String, CelValue> ada = new LinkedHashMap<>();
        ada.put("name", new CelString("Ada"));
        ada.put("age", new CelInt(36));
        ada.put("score", new CelDouble(4.5));
        ada.put("admin", new CelBool(true));
        ada.put("manager", CelvetGlobal.celNull);
        ada.put("tags", strings(List.of("math", "engines")));
        ada.put("langs", map(Map.of("en", new CelString("native"), "fr", new CelString("fluent"))));

        System.out.println("== Variables of every kind");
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

        System.out.println();
        System.out.println("== Errors");
        run("age +", ada);
        run("'unclosed", ada);
        run("9223372036854775807 + 1", ada);
        run("langs['de']", ada);
        run("age / 0", ada);
        run("langs['de'] == 'gut' || age > 30", ada);
        run("age / 0 > 1 && !admin", ada);

        System.out.println();
        System.out.println("== has() and macros");
        run("has(langs.fr) && !has(langs.de)", ada);
        run("tags.all(t, size(t) >= 4)", ada);
        run("tags.exists(t, t.startsWith('eng'))", ada);
        run("tags.exists_one(t, t.contains('a'))", ada);
        run("tags.map(t, size(t))", ada);
        run("[1, 2, 3, 4, 5, 6].filter(n, n % 2 == 0).map(n, n * n)", ada);
        run("langs.all(code, code.size() == 2)", ada);

        System.out.println();
        System.out.println("== Strings and RE2 patterns");
        run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
        run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
        run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
        run("name.matches('(?i)^ADA$')", ada);
        run("name.matches('[')", ada);

        System.out.println();
        System.out.println("== Names in a container");
        run("limit * 2", Map.of("acme.limit", new CelInt(10)), new CelEnv.Builder().container("acme").build());

        System.out.println();
        System.out.println("== An access policy, compiled once");
        // snippet: policy
        CelProgram policy = CelProgram.compile("""
            has(request.user) && (
              'admin' in request.user.roles
              || request.method == 'GET' && request.path.startsWith('/docs/')
              || request.method == 'PUT'
                && request.path.matches('^/docs/[a-z0-9-]+$')
                && request.user.name == request.owner
            )""");
        // end snippet
        System.out.println(policy.getSource());
        // snippet: policy
        User reader = new User("alice", List.of("reader"));
        List<Request> requests = List.of(
            new Request("GET", "/docs/intro", reader, null),
            new Request("DELETE", "/docs/intro", reader, null),
            new Request("DELETE", "/docs/intro", new User("carol", List.of("admin")), null),
            new Request("PUT", "/docs/alice-notes", reader, "alice"),
            new Request("PUT", "/docs/plan", reader, null),
            new Request("GET", "/docs/intro", null, null));
        for (Request request : requests) {
            String who = request.user() != null ? request.user().name() : "nobody";
            String label = request.method() + " " + request.path() + " by " + who;
            // Fail closed: a rule that can't decide denies.
            try {
                CelValue allowed = policy.evaluate(Map.of("request", request.toCel()));
                boolean allow = allowed instanceof CelBool b && b.isValue();
                System.out.println(label + ": " + (allow ? "allow" : "deny"));
            } catch (CelEvaluationException error) {
                System.out.println(label + ": deny (" + error.getMessage() + ")");
            }
        }
        // end snippet
    }
}
