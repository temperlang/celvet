// A tour of Celvet, from Java: CEL expressions compiled once and
// evaluated against variables, the same in every language.
//
// The same program exists for each language Celvet supports, and they
// all print the same text. See demos/README.md for how to run them.

import celvet.CelBool;
import celvet.CelDeclarations;
import celvet.CelDouble;
import celvet.CelEnv;
import celvet.CelEvaluationException;
import celvet.CelFunction;
import celvet.CelImplementation;
import celvet.CelInt;
import celvet.CelOverload;
import celvet.CelProgram;
import celvet.CelString;
import celvet.CelSyntaxException;
import celvet.CelTypeSpec;
import celvet.CelValue;
import celvet.CelVariable;
import celvet.CelvetGlobal;
import java.util.LinkedHashMap;
import temper.std.json.JsonGlobal;
import temper.std.json.JsonTextProducer;
import java.util.List;
import java.util.Map;

public class Tour {
    // snippet: run
    /** Compiles and evaluates `source`, printing the result or the error. */
    static void run(String source, Map<String, CelValue> vars, CelEnv env) {
        System.out.println("> " + source);
        try {
            CelProgram program = CelProgram.compile(source, env);
            System.out.println(program.evaluate(vars));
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
                Map<String, CelValue> userEntries = Map.of("name", new CelString(user.name()), "roles", CelvetGlobal.celStringList(user.roles()));
                entries.put("user", CelvetGlobal.celStringMap(userEntries));
            }
            if (owner != null) {
                entries.put("owner", new CelString(owner));
            }
            return CelvetGlobal.celStringMap(entries);
        }
    }

    public static void main(String[] args) {
        Map<String, CelValue> ada = new LinkedHashMap<>();
        ada.put("name", new CelString("Ada"));
        ada.put("age", new CelInt(36));
        ada.put("score", new CelDouble(4.5));
        ada.put("admin", new CelBool(true));
        ada.put("manager", CelvetGlobal.celNull);
        ada.put("tags", CelvetGlobal.celStringList(List.of("math", "engines")));
        ada.put("langs", CelvetGlobal.celStringMap(Map.of("en", new CelString("native"), "fr", new CelString("fluent"))));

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
        System.out.println("== Optional values");
        run("langs.?de.orValue('-') + ' ' + langs.?fr.orValue('-')", ada);
        run("[?langs.?de, ?langs.?fr, ?tags[?5]]", ada);
        run("langs.?fr.optMap(l, l + '!')", ada);

        System.out.println();
        System.out.println("== Strings and RE2 patterns");
        run("name.startsWith('A') && name.endsWith('a') && name.contains('d')", ada);
        run("string(score) + '/' + string(age) + '/' + string(int('42') + 1)", ada);
        run("'release-1.2'.matches('^release-[0-9]+[.][0-9]+$')", ada);
        run("name.matches('(?i)^ADA$')", ada);
        run("name.matches('[')", ada);

        System.out.println();
        System.out.println("== Extensions");
        // Extensions come in by the environment: here every one of them.
        CelEnv extended = new CelEnv.Builder().extensions(CelvetGlobal.allExtensions()).build();
        run("'%s is %d, scoring %.2f'.format([name, age, score])", ada, extended);
        run("tags.join(' & ').upperAscii()", ada, extended);
        run("math.greatest(age, 40) + math.bitShiftLeft(1, 3)", ada, extended);
        run("tags.sortBy(t, size(t)).map(t, base64.encode(bytes(t)))", ada, extended);
        run("[cidr('10.0.0.0/8').containsIP('10.1.2.3'), ip('2001:DB8::0:1')]", ada, extended);
        run("regex.extract('release-1.2', '-([0-9.]+)$')", ada, extended);

        System.out.println();
        System.out.println("== Timestamps and durations");
        run("timestamp('2009-02-13T23:31:30Z') + duration('1h30m')", ada);
        run("timestamp('2009-02-13T23:31:30Z').getHours('+05:30')", ada);
        run("duration('1h') - duration('90m') < duration('0')", ada);
        run("string(timestamp(1234567890)) + ' ' + string(duration('1m1ms'))", ada);

        System.out.println();
        System.out.println("== JSON in and out");
        // Plain JSON, read with Temper's std/json, as a variable, and a
        // result back as JSON text.
        try {
            var order = CelvetGlobal.celFromJsonTree(JsonGlobal.parseJson("{\"id\": 7, \"items\": [\"tea\", \"cake\"], \"paid\": true}"));
            System.out.println(order);
            var summary = CelProgram.compile("{'id': int(order.id), 'count': size(order.items), 'at': timestamp(1234567890)}");
            System.out.println("> " + summary.getSource());
            var out = new JsonTextProducer();
            CelvetGlobal.celToJson(summary.evaluate(Map.of("order", order))).produce(out);
            System.out.println(out.toJsonString());
        } catch (Exception error) {
            throw new RuntimeException(error);
        }

        System.out.println();
        System.out.println("== Names in a container");
        run("limit * 2", Map.of("acme.limit", new CelInt(10)), new CelEnv.Builder().container("acme").build());

        System.out.println();
        System.out.println("== A host function, declared and checked");
        // The checker knows `name` and `acme.greet`; the implementation is
        // bound to the overload's id when the program runs.
        var text = CelTypeSpec.getStringType();
        var greeting = new CelEnv.Builder().declarations(new CelDeclarations(
            List.of(new CelVariable("name", text)),
            List.of(new CelFunction("acme.greet", List.of(new CelOverload("acme_greet_string", List.of(text), text))))
        )).build();
        try {
            var greet = CelProgram.compile("acme.greet(name)", greeting);
            System.out.println("> " + greet.getSource());
            System.out.println(greet.getResultType() + ", cost " + greet.estimateCost());
            CelImplementation hello = callArgs -> new CelString("Hello, " + ((CelString) callArgs.get(0)).getValue() + "!");
            System.out.println(greet.evaluate(Map.of("name", new CelString("Ada")), Map.of("acme_greet_string", hello)));
        } catch (Exception error) {
            throw new RuntimeException(error);
        }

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
