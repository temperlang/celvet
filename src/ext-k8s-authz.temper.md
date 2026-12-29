# Kubernetes' authorizer library

Kubernetes' `kubernetes.authz` and `kubernetes.authzSelectors`
(`library.Authz()` and `library.AuthzSelectors()`, from
`k8s.io/apiserver/pkg/cel/library/authz.go`): authorization checks,
for admission policies and webhooks' match conditions, which declare
the variable `authorizer`. (Translated from Kubernetes, Apache-2.0,
Copyright The Kubernetes Authors; see NOTICE.) Kubernetes' environment
has the library everywhere, and only admission declares `authorizer`,
so it's one of `kubernetesExtensions()`, and a host declares the
variables.

- `authorizer.path(p)` checks a non-resource path (`/healthz`); an
  empty or blank one is an error.
- `authorizer.group(g).resource(r)` checks a resource (`r` not blank),
  then `.subresource(s)`, `.namespace(n)`, `.name(n)`,
  `.fieldSelector(s)`, and `.labelSelector(s)` narrow it.
- `authorizer.serviceAccount(namespace, name)` checks as that service
  account, not the request's user: its name must be a DNS subdomain
  and its namespace a DNS label.
- `.check(verb)` asks the authorizer, and gives its decision:
  `.allowed()`, `.reason()`, `.errored()`, and `.error()` (the empty
  string for none).

The types are `kubernetes.authorization.Authorizer`, `PathCheck`,
`GroupCheck`, `ResourceCheck`, and `Decision`. A host declares
`kubernetesAuthorizerVariables()`, as Kubernetes does: `authorizer`,
an `Authorizer`, and `authorizer.requestResource`, a `ResourceCheck`
of the request's own resource; and binds them to
`kubernetesAuthorizer(a)` and `kubernetesRequestResource(a, ...)`.

    let authorizerTypeName = "kubernetes.authorization.Authorizer";
    let pathCheckTypeName = "kubernetes.authorization.PathCheck";
    let groupCheckTypeName = "kubernetes.authorization.GroupCheck";
    let resourceCheckTypeName = "kubernetes.authorization.ResourceCheck";
    let decisionTypeName = "kubernetes.authorization.Decision";
    let tAuthorizer = CelTypeSpec.opaque(authorizerTypeName);
    let tPathCheck = CelTypeSpec.opaque(pathCheckTypeName);
    let tGroupCheck = CelTypeSpec.opaque(groupCheckTypeName);
    let tResourceCheck = CelTypeSpec.opaque(resourceCheckTypeName);
    let tDecision = CelTypeSpec.opaque(decisionTypeName);

    export let kubernetesAuthorizerVariables(): List<CelVariable> {
      [new CelVariable("authorizer", tAuthorizer), new CelVariable("authorizer.requestResource", tResourceCheck)]
    }

## The host's authorizer

The host decides: Celvet gives it each check as a `CelAuthzRequest`,
as Kubernetes' authorizers get theirs (`authorizer.Attributes`), and
it answers with a `CelAuthzDecision`. Kubernetes' `NoOpinion` and
`Deny` are both not `allowed`.

    export @fun interface CelAuthorizer(request: CelAuthzRequest): CelAuthzDecision;

A check: its `verb`, and either a non-resource `path`, or a resource
request's group (`""` the core group), resource, and the rest (each
`""` when unset). `user` is null for the request's own user, or a
service account's user name, `system:serviceaccount:<namespace>:<name>`,
whose groups are `system:serviceaccounts` and
`system:serviceaccounts:<namespace>`. The selectors are as written;
Kubernetes parses them, and leaves out one that doesn't parse.

    export class CelAuthzRequest(
      public user: String? = null,
      public verb: String = "",
      public path: String? = null,
      public group: String = "",
      public resource: String = "",
      public subresource: String = "",
      public namespace: String = "",
      public name: String = "",
      public fieldSelector: String = "",
      public labelSelector: String = "",
    ) {}

    export class CelAuthzDecision(
      public allowed: Boolean,
      public reason: String = "",
      /** Why the check failed, or null when it didn't. */
      public error: String? = null,
    ) {}

`authorizer`'s value, checking as the request's user, and
`authorizer.requestResource`'s, a resource check of the request's
resource.

    export let kubernetesAuthorizer(authorizer: CelAuthorizer): CelValue {
      new AuthzValue(authzAuthorizer, authorizer, new CelAuthzRequest(), null)
    }

    export let kubernetesRequestResource(
      authorizer: CelAuthorizer, group: String, resource: String,
      subresource: String = "", namespace: String = "", name: String = "",
    ): CelValue {
      new AuthzValue(authzResourceCheck, authorizer, { group, resource, subresource, namespace, name }, null)
    }

## Values

Each of the five types is an `AuthzValue` of its kind, with the
request it builds (and, for a decision, the decision). It's an
[opaque value](values.temper.md#opaque-values), written as the calls
that make it: `authorizer.group("apps").resource("pods")`, which
evaluates back to it (a decision by asking again). Two are equal when
their kinds, requests, and decisions are, whichever authorizer they
ask.

    class AuthzValue(
      public kind: Int,
      public authorizer: CelAuthorizer,
      public request: CelAuthzRequest,
      public decision: CelAuthzDecision?,
    ) extends CelOpaque {
      public get typeName(): String {
        when (kind) {
          authzAuthorizer -> authorizerTypeName;
          authzPathCheck -> pathCheckTypeName;
          authzGroupCheck -> groupCheckTypeName;
          authzResourceCheck -> resourceCheckTypeName;
          else -> decisionTypeName;
        }
      }
      public equals(other: CelValue): Boolean {
        if (!(other is AuthzValue)) { return false; }
        let o = other as AuthzValue orelse panic();
        kind == o.kind && sameRequest(request, o.request) && sameDecision(decision, o.decision)
      }
      public toString(): String { authzText(this) }
    }

    let authzAuthorizer = 0;
    let authzPathCheck = 1;
    let authzGroupCheck = 2;
    let authzResourceCheck = 3;
    let authzDecision = 4;

    let sameRequest(a: CelAuthzRequest, b: CelAuthzRequest): Boolean {
      sameText(a.user, b.user) && a.verb == b.verb && sameText(a.path, b.path) &&
        a.group == b.group && a.resource == b.resource && a.subresource == b.subresource &&
        a.namespace == b.namespace && a.name == b.name &&
        a.fieldSelector == b.fieldSelector && a.labelSelector == b.labelSelector
    }

    let sameDecision(a: CelAuthzDecision?, b: CelAuthzDecision?): Boolean {
      if (a == null || b == null) { return a == null && b == null; }
      a.allowed == b.allowed && a.reason == b.reason && sameText(a.error, b.error)
    }

    let sameText(a: String?, b: String?): Boolean {
      if (a == null || b == null) { a == null && b == null } else { a == b }
    }

    let authzText(v: AuthzValue): String {
      let r = v.request;
      let out = new StringBuilder();
      out.append("authorizer");
      let user = r.user;
      if (user != null) {
        let account = cutAt(user, "${serviceAccountPrefix}:");
        let parts = if (account == null || account[0] != "") { null } else { cutAt(account[1], ":") };
        if (parts != null) {
          out.append(".serviceAccount(${celQuoted(parts[0])}, ${celQuoted(parts[1])})");
        }
      }
      let path = r.path;
      if (path != null) {
        out.append(".path(${celQuoted(path)})");
      } else if (v.kind >= authzGroupCheck) {
        out.append(".group(${celQuoted(r.group)})");
        if (v.kind >= authzResourceCheck) {
          out.append(".resource(${celQuoted(r.resource)})");
          for (let part of [
            ["subresource", r.subresource], ["namespace", r.namespace], ["name", r.name],
            ["fieldSelector", r.fieldSelector], ["labelSelector", r.labelSelector],
          ]) {
            if (part[1] != "") { out.append(".${part[0]}(${celQuoted(part[1])})"); }
          }
        }
      }
      if (v.kind == authzDecision) { out.append(".check(${celQuoted(r.verb)})"); }
      out.toString()
    }

    let serviceAccountPrefix = "system:serviceaccount";

    let celQuoted(s: String): String { celText(new CelString(s)) }

## The extension

An [extension object](extensions.temper.md), which
`kubernetesAuthzExtension()` gives; Kubernetes' estimates come before
cel-go's. It's both of Kubernetes' libraries, as its newest
environment has them.

    export let kubernetesAuthzExtension(): CelExtension { new K8sAuthzExtension() }

    class K8sAuthzExtension extends Extension {
      public get name(): String { "kubernetes.authz" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sAuthzFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sAuthzCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sAuthzFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sAuthzCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { k8sAuthzEstimate(name, args) }
      public types(): List<CelTypeSpec> { [tAuthorizer, tPathCheck, tGroupCheck, tResourceCheck, tDecision] }
    }

## Functions

Each takes a value of its kind and strings, as its declarations say.

    let k8sAuthzFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (args.isEmpty || !(args[0] is AuthzValue)) { return noOverload(name, args); }
      let v = args[0] as AuthzValue orelse panic();
      let texts = new ListBuilder<String>();
      for (var i = 1; i < args.length; i += 1) {
        let a = args[i];
        if (!(a is CelString)) { return noOverload(name, args); }
        texts.add((a as CelString orelse panic()).value);
      }
      let s = texts.toList();
      let kind = authzKind(code);
      let fits = v.kind == kind || code == fnAuthzCheck && v.kind == authzPathCheck;
      if (!fits || s.length != authzArity(code)) { return noOverload(name, args); }
      let r = v.request;
      when (code) {
        fnAuthzPath -> if (isBlank(s[0])) { new CelError("path must not be empty") } else {
          new AuthzValue(authzPathCheck, v.authorizer, { user: r.user, path: s[0] }, null)
        };
        fnAuthzGroup -> new AuthzValue(authzGroupCheck, v.authorizer, { user: r.user, group: s[0] }, null);
        fnAuthzServiceAccount -> if (!dns1123SubdomainProblems(s[1], charactersLong).isEmpty) {
          new CelError("Invalid service account name")
        } else if (!dns1123LabelProblems(s[0]).isEmpty) {
          new CelError("Invalid service account namespace")
        } else {
          new AuthzValue(authzAuthorizer, v.authorizer, { user: "${serviceAccountPrefix}:${s[0]}:${s[1]}" }, null)
        };
        fnAuthzResource -> if (isBlank(s[0])) { new CelError("resource must not be empty") } else {
          new AuthzValue(authzResourceCheck, v.authorizer, { user: r.user, group: r.group, resource: s[0] }, null)
        };
        fnAuthzSubresource, fnAuthzNamespace, fnAuthzName, fnAuthzFieldSelector, fnAuthzLabelSelector ->
          new AuthzValue(authzResourceCheck, v.authorizer, narrowed(r, code, s[0]), null);
        fnAuthzCheck -> do {
          let asked = withVerb(r, s[0]);
          let authorize = v.authorizer;
          new AuthzValue(authzDecision, authorize, asked, authorize(asked))
        }
        else -> do {
          let d = v.decision ?? new CelAuthzDecision(false);
          when (code) {
            fnAuthzAllowed -> celBool(d.allowed);
            fnAuthzReason -> new CelString(d.reason);
            fnAuthzErrored -> celBool(d.error != null);
            else -> new CelString(d.error ?? "");
          }
        }
      }
    }

The kind of value each function takes (`check` a path check's too),
and how many strings.

    let authzKind(code: Int): Int {
      when (code) {
        fnAuthzPath, fnAuthzGroup, fnAuthzServiceAccount -> authzAuthorizer;
        fnAuthzResource -> authzGroupCheck;
        fnAuthzAllowed, fnAuthzReason, fnAuthzErrored, fnAuthzError -> authzDecision;
        else -> authzResourceCheck;
      }
    }

    let authzArity(code: Int): Int {
      when (code) {
        fnAuthzServiceAccount -> 2;
        fnAuthzAllowed, fnAuthzReason, fnAuthzErrored, fnAuthzError -> 0;
        else -> 1;
      }
    }

A request with one more part, or with its verb.

    let narrowed(r: CelAuthzRequest, code: Int, s: String): CelAuthzRequest {
      new CelAuthzRequest(
        r.user, r.verb, r.path, r.group, r.resource,
        if (code == fnAuthzSubresource) { s } else { r.subresource },
        if (code == fnAuthzNamespace) { s } else { r.namespace },
        if (code == fnAuthzName) { s } else { r.name },
        if (code == fnAuthzFieldSelector) { s } else { r.fieldSelector },
        if (code == fnAuthzLabelSelector) { s } else { r.labelSelector },
      )
    }

    let withVerb(r: CelAuthzRequest, verb: String): CelAuthzRequest {
      new CelAuthzRequest(
        r.user, verb, r.path, r.group, r.resource, r.subresource, r.namespace, r.name, r.fieldSelector, r.labelSelector,
      )
    }

Whether `s` is empty or only Go's white space, as `strings.TrimSpace`
trims it.

    let isBlank(s: String): Boolean { trimSpace(s) == "" }

    let fnAuthzPath = 971;
    let fnAuthzGroup = 972;
    let fnAuthzServiceAccount = 973;
    let fnAuthzResource = 974;
    let fnAuthzSubresource = 975;
    let fnAuthzNamespace = 976;
    let fnAuthzName = 977;
    let fnAuthzCheck = 978;
    let fnAuthzErrored = 979;
    let fnAuthzError = 980;
    let fnAuthzAllowed = 981;
    let fnAuthzReason = 982;
    let fnAuthzFieldSelector = 983;
    let fnAuthzLabelSelector = 984;

    let addK8sAuthzCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("path", fnAuthzPath);
      codes.set("group", fnAuthzGroup);
      codes.set("serviceAccount", fnAuthzServiceAccount);
      codes.set("resource", fnAuthzResource);
      codes.set("subresource", fnAuthzSubresource);
      codes.set("namespace", fnAuthzNamespace);
      codes.set("name", fnAuthzName);
      codes.set("check", fnAuthzCheck);
      codes.set("errored", fnAuthzErrored);
      codes.set("error", fnAuthzError);
      codes.set("allowed", fnAuthzAllowed);
      codes.set("reason", fnAuthzReason);
      codes.set("fieldSelector", fnAuthzFieldSelector);
      codes.set("labelSelector", fnAuthzLabelSelector);
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids,
and the types' names as type values. `check` takes either kind of
check, so the call goes by its receiver's kind.

    let k8sAuthzFunctions(): List<CelFunction> {
      [
        fun("path", [member("authorizer_path", [tAuthorizer, tString], tPathCheck)]),
        fun("group", [member("authorizer_group", [tAuthorizer, tString], tGroupCheck)]),
        fun("serviceAccount", [member("authorizer_serviceaccount", [tAuthorizer, tString, tString], tAuthorizer)]),
        fun("resource", [member("groupcheck_resource", [tGroupCheck, tString], tResourceCheck)]),
        fun("subresource", [member("resourcecheck_subresource", [tResourceCheck, tString], tResourceCheck)]),
        fun("namespace", [member("resourcecheck_namespace", [tResourceCheck, tString], tResourceCheck)]),
        fun("name", [member("resourcecheck_name", [tResourceCheck, tString], tResourceCheck)]),
        fun("check", [
          member("pathcheck_check", [tPathCheck, tString], tDecision),
          member("resourcecheck_check", [tResourceCheck, tString], tDecision),
        ]),
        fun("errored", [member("decision_errored", [tDecision], tBool)]),
        fun("error", [member("decision_error", [tDecision], tString)]),
        fun("allowed", [member("decision_allowed", [tDecision], tBool)]),
        fun("reason", [member("decision_reason", [tDecision], tString)]),
        fun("fieldSelector", [member("authorizer_fieldselector", [tResourceCheck, tString], tResourceCheck)]),
        fun("labelSelector", [member("authorizer_labelselector", [tResourceCheck, tString], tResourceCheck)]),
      ]
    }

## Costs

Kubernetes': a check costs 350,000, so that an expression has room for
only two within Kubernetes' limit of 1,000,000 a call; a selector
costs a list (10), a tenth of its size, rounded up, and a struct and a
list (50) for each requirement it may hold, one every two characters;
the rest cost 1. `==` costs 1.

    let authzCheckCost = 350000;

    let k8sAuthzCost(code: Int, args: List<CelValue>): Int {
      when (code) {
        fnAuthzCheck -> authzCheckCost;
        fnAuthzFieldSelector, fnAuthzLabelSelector -> if (args.length >= 2) {
          selectorCost(valueSize(args[1]).toFloat64()).toInt32Unsafe()
        } else { 1 };
        else -> 1;
      }
    }

    let selectorCost(size: Float64): Float64 {
      plusCost(plusCost(listCreateCost.toFloat64(), factorFloat(size, traversalFactor)), factorFloat(factorFloat(size, 0.5), 50.0))
    }

Estimates go by name alone, as Kubernetes' do.

    let k8sAuthzEstimate(name: String, args: List<Estimate>): Estimate? {
      when (name) {
        "_==_" -> do {
          for (let t of [authorizerTypeName, pathCheckTypeName, groupCheckTypeName, resourceCheckTypeName, decisionTypeName]) {
            let found = k8sEqualsEstimate(args, t);
            if (found != null) { return found; }
          }
          null
        }
        "check" -> sizedEstimate(fixedCost(authzCheckCost.toFloat64()), tDecision);
        "path" -> sizedEstimate(fixedCost(1.0), tPathCheck);
        "group" -> sizedEstimate(fixedCost(1.0), tGroupCheck);
        "serviceAccount" -> sizedEstimate(fixedCost(1.0), tAuthorizer);
        "resource", "subresource", "namespace", "name" -> sizedEstimate(fixedCost(1.0), tResourceCheck);
        "allowed", "errored" -> sizedEstimate(fixedCost(1.0), tBool);
        "reason", "error" -> sizedEstimate(fixedCost(1.0), tString);
        "fieldSelector", "labelSelector" -> if (args.length >= 2) {
          sizedEstimate(new CostRange(selectorCost(args[1].minSize), selectorCost(args[1].maxSize)), tResourceCheck)
        } else { null };
        else -> null;
      }
    }

## Tests

An authorizer for the tests: it allows all but `delete`, and says
what it was asked; a resource `broken` fails.

    let testAuthorizer(request: CelAuthzRequest): CelAuthzDecision {
      let r = request;
      let asked = "${r.user ?? "-"} ${r.verb} ${r.path ?? "-"} ${r.group}/${r.resource}/${r.subresource} ${r.namespace}/${r.name} ${r.fieldSelector};${r.labelSelector}";
      if (r.resource == "broken") { return new CelAuthzDecision(false, asked, "webhook down"); }
      new CelAuthzDecision(r.verb != "delete", asked)
    }

    let authzEnv(): CelEnv {
      {
        extensions: kubernetesExtensions(),
        declarations: new CelDeclarations(kubernetesAuthorizerVariables()),
      }
    }

    let authzVars(): Map<String, CelValue> {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("authorizer", kubernetesAuthorizer(fn (r: CelAuthzRequest): CelAuthzDecision { testAuthorizer(r) }));
      vars.set("authorizer.requestResource", kubernetesRequestResource(
        fn (r: CelAuthzRequest): CelAuthzDecision { testAuthorizer(r) }, "apps", "deployments", "status", "test", "backend",
      ));
      vars.toMap()
    }

    let authzRun(source: String): String {
      do { outcome(CelProgram.compile(source, authzEnv()), authzVars()) } catch (e) { "compile error: ${describe(e)}" }
    }

The estimate and the actual cost, as `k8sCosts` gives them.

    let authzCosts(source: String): String {
      let program = CelProgram.compile(source, authzEnv()) orelse panic();
      let details = program.evaluateDetails(authzVars(), noImplementations, 10_000_000);
      "${program.estimateCost().toString()} ${(details.actualCost ?? -1).toString()}"
    }

Kubernetes' cost cases (`TestAuthzLibrary` in `library/cost_test.go`).

    test("kubernetes authorizer costs") {
      assert(authzCosts("authorizer.path('/healthz')") == "2..2 2");
      assert(authzCosts("authorizer.group('apps').resource('deployments').subresource('status').namespace('test').name('backend')") == "6..6 6");
      let selector = "'spec.nodeName=example-node-name.fully.qualified.domain.name.example.com'";
      assert(authzCosts("authorizer.group('').resource('pods').fieldSelector(${selector})") == "1821..1821 1821");
      assert(authzCosts("authorizer.group('').resource('pods').labelSelector(${selector})") == "1821..1821 1821");
      assert(authzCosts("authorizer.path('/healthz').check('get').allowed()") == "350003..350003 350003");
      let check = "authorizer.group('apps').resource('deployments').subresource('status').namespace('test').name('backend').check('create')";
      for (let accessor of ["allowed", "reason", "errored", "error"]) {
        assert(authzCosts("${check}.${accessor}()") == "350007..350007 350007") { accessor };
      }
    }

Kubernetes' integration test of its limit of 1,000,000 a call
(`Test_CostLimitForValidation`): three checks go over it, two don't.

    test("kubernetes authorizer cost limit") {
      let check = "authorizer.group('apps').resource('deployments').subresource('status').namespace('test').name('backend').check('create').allowed()";
      let limited: CelEnv = { extensions: authzEnv().extensions, declarations: authzEnv().declarations, costLimit: 1_000_000 };
      let three = CelProgram.compile("${check} && ${check} && ${check}", limited) orelse panic();
      let thrown = do { three.evaluate(authzVars()); "" } catch (e) { e.message };
      assert(thrown == "actual cost limit exceeded");
      let two = CelProgram.compile("${check} && ${check}", limited) orelse panic();
      assert((two.evaluate(authzVars()) orelse panic()).toString() == "true");
    }

The types, and what the authorizer is asked.

    test("kubernetes authorizer") {
      let env = authzEnv();
      assert(checked("authorizer.path('/healthz')", env) == pathCheckTypeName);
      assert(checked("authorizer.group('apps')", env) == groupCheckTypeName);
      assert(checked("authorizer.group('apps').resource('pods').name('x')", env) == resourceCheckTypeName);
      assert(checked("authorizer.serviceAccount('default', 'robot')", env) == authorizerTypeName);
      assert(checked("authorizer.path('/').check('get')", env) == decisionTypeName);
      assert(checked("authorizer.requestResource.check('get').allowed()", env) == "bool");
      assert(checked("authorizer.requestResource.check('get').error()", env) == "string");
      assert(checked("authorizer.group('apps').check('get')", env) == "1:25: found no matching overload for 'check' applied to 'kubernetes.authorization.GroupCheck.(string)'");
      assert(checked("authorizer.path(1)", env) == "1:11: found no matching overload for 'path' applied to 'kubernetes.authorization.Authorizer.(int)'");
      let plain: CelEnv = { declarations: new CelDeclarations([new CelVariable("authorizer", CelTypeSpec.dynType)]) };
      assert(checked("authorizer.path('/')", plain) == "1:11: undeclared reference to 'path' (in container '')");
      for (let c of [
        ["authorizer.path('/healthz').check('get').reason()", "\"- get /healthz // / ;\""],
        ["authorizer.path('/healthz').check('get').allowed()", "true"],
        ["authorizer.path('/healthz').check('delete').allowed()", "false"],
        ["authorizer.group('apps').resource('deployments').subresource('status').namespace('test').name('backend').check('create').reason()",
          "\"- create - apps/deployments/status test/backend ;\""],
        ["authorizer.group('').resource('pods').fieldSelector('spec.nodeName=a').labelSelector('app=b').check('list').reason()",
          "\"- list - /pods/ / spec.nodeName=a;app=b\""],
        ["authorizer.serviceAccount('default', 'robot').group('').resource('pods').check('get').reason()",
          "\"system:serviceaccount:default:robot get - /pods/ / ;\""],
        ["authorizer.requestResource.check('update').reason()", "\"- update - apps/deployments/status test/backend ;\""],
        ["authorizer.requestResource.subresource('').namespace('other').check('get').reason()", "\"- get - apps/deployments/ other/backend ;\""],
        ["authorizer.group('').resource('broken').check('get').errored()", "true"],
        ["authorizer.group('').resource('broken').check('get').error()", "\"webhook down\""],
        ["authorizer.group('').resource('pods').check('get').errored()", "false"],
        ["authorizer.group('').resource('pods').check('get').error()", "\"\""],
        ["authorizer.path('')", "error(path must not be empty)"],
        ["authorizer.path(' \\t')", "error(path must not be empty)"],
        ["authorizer.group('apps').resource(' ')", "error(resource must not be empty)"],
        ["authorizer.serviceAccount('default', 'Robot!')", "error(Invalid service account name)"],
        ["authorizer.serviceAccount('a.b', 'robot')", "error(Invalid service account namespace)"],
        ["authorizer.serviceAccount('a.b', 'Robot!')", "error(Invalid service account name)"],
        ["type(authorizer) == kubernetes.authorization.Authorizer", "true"],
        ["type(authorizer.requestResource.check('get')) == kubernetes.authorization.Decision", "true"],
        ["authorizer.group('apps') == authorizer.group('apps')", "true"],
        ["authorizer.group('apps') == authorizer.group('')", "false"],
      ]) {
        assert(authzRun(c[0]) == c[1]) { "${c[0]}: ${authzRun(c[0])}" };
      }
    }

Each value is written as the calls that make it.

    test("kubernetes authorizer values") {
      for (let c of [
        "authorizer",
        "authorizer.serviceAccount(\"default\", \"robot\")",
        "authorizer.path(\"/healthz\")",
        "authorizer.serviceAccount(\"default\", \"robot\").group(\"apps\")",
        "authorizer.group(\"\").resource(\"pods\").namespace(\"ns\").labelSelector(\"app=b\")",
        "authorizer.group(\"apps\").resource(\"deployments\").subresource(\"status\").namespace(\"test\").name(\"backend\")",
        "authorizer.path(\"/healthz\").check(\"get\")",
      ]) {
        assert(authzRun(c) == c) { "${c}: ${authzRun(c)}" };
      }
      assert(authzRun("authorizer.requestResource") == "authorizer.group(\"apps\").resource(\"deployments\").subresource(\"status\").namespace(\"test\").name(\"backend\")");
      assert(authzCosts("authorizer.group('a') == authorizer.group('a')") == "5..5 5");
    }
