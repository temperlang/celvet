# Kubernetes' URLs library

Kubernetes' `kubernetes.urls` (`library.URLs()`, from
`k8s.io/apiserver/pkg/cel/library/urls.go`): URLs, of type
`kubernetes.URL`, read as Go's `net/url` reads them. (Translated from
Kubernetes, Apache-2.0, Copyright The Kubernetes Authors, and from Go
1.21's `net/url`, BSD-3-Clause, Copyright 2009 The Go Authors; see
NOTICE.)

- `url(s)` is the URL `s`, which must be an absolute URI
  (`https://example.com/path`) or an absolute path (`/path`), as Go's
  `url.ParseRequestURI` takes them, with a `#fragment` too; `isURL(s)`
  is whether `s` is one, without a fragment (`#` is then just part of
  the path or the query).
- `getScheme()`, `getHost()` (with a port, and an IPv6 address in
  brackets), `getHostname()` (without either), `getPort()`, and
  `getEscapedPath()` are those parts, each `''` when there's none.
- `getQuery()` is the query's keys, each with its values, in order:
  `url('/p?k=a&k=b').getQuery()` is `{'k': ['a', 'b']}`. Keys and
  values are unescaped (`+` is a space); a pair with a bad escape or a
  `;` is left out.

Two URLs are equal when Go writes them the same. Go reads URLs as
bytes, so an escape that isn't UTF-8 (`%ff`) becomes U+FFFD in the
parts it's unescaped in. A host passes a URL as a `CelUrl` of its
text, read when it's used.

It's an [opaque value](values.temper.md#opaque-values), written
`url("...")`.

    export class CelUrl(public text: String) extends CelOpaque {
      public get typeName(): String { urlTypeName }
      public equals(other: CelValue): Boolean { other is CelUrl && urlText(this) == urlText(other as CelUrl orelse panic()) }
      public toString(): String { "url(${celText(new CelString(urlText(this)))})" }
    }

    let urlTypeName = "kubernetes.URL";
    let tUrl = CelTypeSpec.opaque(urlTypeName);

## The extension

An [extension object](extensions.temper.md), which
`kubernetesUrlsExtension()` gives; Kubernetes' estimates come before
cel-go's.

    export let kubernetesUrlsExtension(): CelExtension { new K8sUrlsExtension() }

    class K8sUrlsExtension extends Extension {
      public get name(): String { "kubernetes.urls" }
      public get estimatesFirst(): Boolean { true }
      public functions(): List<CelFunction> { k8sUrlsFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addK8sUrlsCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { k8sUrlsFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { k8sUrlsCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? {
        if (name == "_==_") { k8sEqualsEstimate(args, urlTypeName) } else { k8sUrlsEstimate(name, args) }
      }
      public types(): List<CelTypeSpec> { [tUrl] }
    }

## Functions

    let k8sUrlsFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (args.length != 1) { return noOverload(name, args); }
      let a = args[0];
      if (a is CelString) {
        if (code == fnUrl) {
          let problem = new UrlProblem();
          if (parseUrl(bytesOf(a.value), true, problem) == null) { return urlError(problem); }
          let parts = parseUrlWithFragment(bytesOf(a.value), problem);
          return if (parts == null) { urlError(problem) } else { new CelUrl(a.value) };
        }
        if (code == fnIsUrl) { return celBool(parseUrl(bytesOf(a.value), true, new UrlProblem()) != null); }
        return noOverload(name, args);
      }
      if (!(a is CelUrl)) { return noOverload(name, args); }
      let problem = new UrlProblem();
      let u = parseUrlWithFragment(bytesOf((a as CelUrl orelse panic()).text), problem);
      if (u == null) { return urlError(problem); }
      when (code) {
        fnGetScheme -> new CelString(u.scheme);
        fnGetHost -> new CelString(u.host);
        fnGetHostname -> new CelString(splitHostPort(u.host, true));
        fnGetPort -> new CelString(splitHostPort(u.host, false));
        fnGetEscapedPath -> new CelString(textOf(escapedPath(u)));
        fnGetQuery -> query(u.rawQuery);
        else -> noOverload(name, args);
      }
    }

    let urlError(problem: UrlProblem): CelError {
      new CelError("URL parse error during conversion from string: ${problem.why}")
    }

The URL as Go's `String()` writes it, or the text it was made from
when that doesn't read.

    let urlText(u: CelUrl): String {
      let parts = parseUrlWithFragment(bytesOf(u.text), new UrlProblem());
      if (parts == null) { u.text } else { textOf(urlString(parts)) }
    }

Go's `Values`: keys in the order they first appear.

    let query(raw: List<Int>): CelValue {
      let keys = new ListBuilder<String>();
      let values = new MapBuilder<String, ListBuilder<CelValue>>();
      var rest = raw;
      while (!rest.isEmpty) {
        let amp = indexByte(rest, char'&', 0);
        let pair = if (amp < 0) { rest } else { rest.slice(0, amp) };
        rest = if (amp < 0) { [] } else { rest.slice(amp + 1, rest.length) };
        if (pair.isEmpty || indexByte(pair, char';', 0) >= 0) { continue; }
        let eq = indexByte(pair, char'=', 0);
        let key = unescape(if (eq < 0) { pair } else { pair.slice(0, eq) }, encodeQueryComponent, null);
        let value = unescape(if (eq < 0) { [] } else { pair.slice(eq + 1, pair.length) }, encodeQueryComponent, null);
        if (key == null || value == null) { continue; }
        let k = textOf(key);
        let found = values.getOr(k, null);
        let list = if (found == null) {
          let made = new ListBuilder<CelValue>();
          values.set(k, made);
          keys.add(k);
          made
        } else { found };
        list.add(new CelString(textOf(value)));
      }
      celMapOf(
        keys.toList().map { (k: String): CelValue => new CelString(k) },
        keys.toList().map { (k: String): CelValue => new CelList((values.getOr(k, null) ?? new ListBuilder<CelValue>()).toList()) },
      )
    }

The codes of the library's functions, which the
[planner](plan.temper.md) looks up by name.

    let fnUrl = 920;
    let fnIsUrl = 921;
    let fnGetScheme = 922;
    let fnGetHost = 923;
    let fnGetHostname = 924;
    let fnGetPort = 925;
    let fnGetEscapedPath = 926;
    let fnGetQuery = 927;

    let addK8sUrlsCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("url", fnUrl);
      codes.set("isURL", fnIsUrl);
      codes.set("getScheme", fnGetScheme);
      codes.set("getHost", fnGetHost);
      codes.set("getHostname", fnGetHostname);
      codes.set("getPort", fnGetPort);
      codes.set("getEscapedPath", fnGetEscapedPath);
      codes.set("getQuery", fnGetQuery);
    }

## Reading URLs

What Go's `url.Parse` finds: Go's `URL` fields, as bytes but for the
scheme and host, and the user's name and password, if any.

    class UrlParts(
      public scheme: String,
      public opaque: List<Int>,
      public user: List<Int>?,
      public password: List<Int>?,
      public host: String,
      public path: List<Int>,
      public rawPath: List<Int>,
      public omitHost: Boolean,
      public forceQuery: Boolean,
      public rawQuery: List<Int>,
      public fragment: List<Int>,
      public rawFragment: List<Int>,
    ) {}

Why reading failed, in Go's words.

    class UrlProblem {
      public var why: String = "";
    }

Go's `url.Parse`: a fragment after the first `#`, then the rest as a
URL of any kind.

    let parseUrlWithFragment(raw: List<Int>, problem: UrlProblem): UrlParts? {
      let hash = indexByte(raw, char'#', 0);
      let u = if (hash < 0) { raw } else { raw.slice(0, hash) };
      let parts = parseUrl(u, false, problem);
      if (parts == null || hash < 0 || hash == raw.length - 1) {
        if (parts == null) { problem.why = "parse ${quote(textOf(u))}: ${problem.why}"; }
        return parts;
      }
      let f = raw.slice(hash + 1, raw.length);
      let fragment = unescape(f, encodeFragment, problem);
      if (fragment == null) {
        problem.why = "parse ${quote(textOf(raw))}: ${problem.why}";
        return null;
      }
      let rawFragment = if (sameBytes(escape(fragment, encodeFragment), f)) { [] } else { f };
      new UrlParts(
        parts.scheme, parts.opaque, parts.user, parts.password, parts.host, parts.path, parts.rawPath,
        parts.omitHost, parts.forceQuery, parts.rawQuery, fragment, rawFragment,
      )
    }

Go's `parse`: with `viaRequest`, as `url.ParseRequestURI` reads, only
an absolute URI or an absolute path.

    let parseUrl(raw: List<Int>, viaRequest: Boolean, problem: UrlProblem): UrlParts? {
      for (let b of raw) {
        if (b < 0x20 || b == 0x7F) { return fail(problem, "net/url: invalid control character in URL"); }
      }
      if (raw.isEmpty && viaRequest) { return fail(problem, "empty url"); }
      if (raw.length == 1 && raw[0] == char'*') {
        return new UrlParts("", [], null, null, "", [char'*'], [], false, false, [], [], []);
      }
      let colon = schemeEnd(raw);
      if (colon == 0) { return fail(problem, "missing protocol scheme"); }
      let scheme = if (colon < 0) { "" } else { asciiLower(textOf(raw.slice(0, colon))) };
      var rest = if (colon < 0) { raw } else { raw.slice(colon + 1, raw.length) };
      var forceQuery = false;
      var rawQuery: List<Int> = [];
      let question = indexByte(rest, char'?', 0);
      if (question >= 0 && question == rest.length - 1) {
        forceQuery = true;
        rest = rest.slice(0, question);
      } else if (question >= 0) {
        rawQuery = rest.slice(question + 1, rest.length);
        rest = rest.slice(0, question);
      }
      let rooted = !rest.isEmpty && rest[0] == char'/';
      if (!rooted) {
        if (scheme != "") {
          return new UrlParts(scheme, rest, null, null, "", [], [], false, forceQuery, rawQuery, [], []);
        }
        if (viaRequest) { return fail(problem, "invalid URI for request"); }
        let slash = indexByte(rest, char'/', 0);
        let segment = if (slash < 0) { rest } else { rest.slice(0, slash) };
        if (indexByte(segment, char':', 0) >= 0) { return fail(problem, "first path segment in URL cannot contain colon"); }
      }
      var user: List<Int>? = null;
      var password: List<Int>? = null;
      var host = "";
      var omitHost = false;
      let twoSlashes = rest.length >= 2 && rest[0] == char'/' && rest[1] == char'/';
      let threeSlashes = twoSlashes && rest.length >= 3 && rest[2] == char'/';
      if ((scheme != "" || !viaRequest && !threeSlashes) && twoSlashes) {
        var authority = rest.slice(2, rest.length);
        rest = [];
        let slash = indexByte(authority, char'/', 0);
        if (slash >= 0) {
          rest = authority.slice(slash, authority.length);
          authority = authority.slice(0, slash);
        }
        let at = lastIndexByte(authority, char'@');
        let parsedHost = parseHost(if (at < 0) { authority } else { authority.slice(at + 1, authority.length) }, problem);
        if (parsedHost == null) { return null; }
        host = textOf(parsedHost);
        if (at >= 0) {
          let userinfo = authority.slice(0, at);
          if (!validUserinfo(userinfo)) { return fail(problem, "net/url: invalid userinfo"); }
          let split = indexByte(userinfo, char':', 0);
          user = unescape(if (split < 0) { userinfo } else { userinfo.slice(0, split) }, encodeUserPassword, problem);
          if (user == null) { return null; }
          if (split >= 0) {
            password = unescape(userinfo.slice(split + 1, userinfo.length), encodeUserPassword, problem);
            if (password == null) { return null; }
          }
        }
      } else if (scheme != "" && rooted) {
        omitHost = true;
      }
      let path = unescape(rest, encodePath, problem);
      if (path == null) { return null; }
      let rawPath = if (sameBytes(escape(path, encodePath), rest)) { [] } else { rest };
      new UrlParts(scheme, [], user, password, host, path, rawPath, omitHost, forceQuery, rawQuery, [], [])
    }

    let fail(problem: UrlProblem, message: String): UrlParts? {
      problem.why = message;
      null
    }

Where a scheme (`[a-zA-Z][a-zA-Z0-9+.-]*`) ends at a `:`, -1 for
none, or 0 for a `:` first.

    let schemeEnd(raw: List<Int>): Int {
      for (var i = 0; i < raw.length; i += 1) {
        let c = raw[i];
        if (isAsciiLetter(c)) { continue; }
        if (c >= char'0' && c <= char'9' || c == char'+' || c == char'-' || c == char'.') {
          if (i == 0) { return -1; }
          continue;
        }
        return if (c == char':') { i } else { -1 };
      }
      -1
    }

Go's `parseHost`: `host[:port]`, maybe an IPv6 literal in brackets
with a `%25` zone, and only non-ASCII bytes escaped.

    let parseHost(host: List<Int>, problem: UrlProblem): List<Int>? {
      if (!host.isEmpty && host[0] == char'[') {
        let close = lastIndexByte(host, char']');
        if (close < 0) { problem.why = "missing ']' in host"; return null; }
        let colonPort = host.slice(close + 1, host.length);
        if (!validOptionalPort(colonPort)) {
          problem.why = "invalid port ${quote(textOf(colonPort))} after host";
          return null;
        }
        let zone = indexBytes(host.slice(0, close), [char'%', char'2', char'5']);
        if (zone >= 0) {
          let a = unescape(host.slice(0, zone), encodeHost, problem);
          if (a == null) { return null; }
          let b = unescape(host.slice(zone, close), encodeZone, problem);
          if (b == null) { return null; }
          let c = unescape(host.slice(close, host.length), encodeHost, problem);
          if (c == null) { return null; }
          let out = a.toListBuilder();
          out.addAll(b);
          out.addAll(c);
          return out.toList();
        }
      } else {
        let colon = lastIndexByte(host, char':');
        if (colon >= 0) {
          let colonPort = host.slice(colon, host.length);
          if (!validOptionalPort(colonPort)) {
            problem.why = "invalid port ${quote(textOf(colonPort))} after host";
            return null;
          }
        }
      }
      unescape(host, encodeHost, problem)
    }

`""` or `:` and digits.

    let validOptionalPort(port: List<Int>): Boolean {
      if (port.isEmpty) { return true; }
      if (port[0] != char':') { return false; }
      for (var i = 1; i < port.length; i += 1) {
        if (port[i] < char'0' || port[i] > char'9') { return false; }
      }
      true
    }

    let validUserinfo(s: List<Int>): Boolean {
      for (let c of s) {
        if (isAsciiLetter(c) || c >= char'0' && c <= char'9') { continue; }
        if (!isOneOfBytes(c, "-._:~!$&'()*+,;=%@")) { return false; }
      }
      true
    }

The host and port of `host:port`, without an IPv6 literal's brackets:
the host when `wantHost`, else the port.

    let splitHostPort(hostPort: String, wantHost: Boolean): String {
      let bytes = bytesOf(hostPort);
      var host = bytes;
      var port: List<Int> = [];
      let colon = lastIndexByte(bytes, char':');
      if (colon >= 0 && validOptionalPort(bytes.slice(colon, bytes.length))) {
        host = bytes.slice(0, colon);
        port = bytes.slice(colon + 1, bytes.length);
      }
      if (!wantHost) { return textOf(port); }
      if (host.length >= 2 && host[0] == char'[' && host[host.length - 1] == char']') {
        host = host.slice(1, host.length - 1);
      }
      textOf(host)
    }

## Writing URLs

Go's `EscapedPath`: the path as written, when it's a valid escaping of
it, or else escaped.

    let escapedPath(u: UrlParts): List<Int> {
      let raw = u.rawPath;
      if (!raw.isEmpty && validEncoded(raw, encodePath)) {
        let p = unescape(raw, encodePath, null);
        if (p != null && sameBytes(p, u.path)) { return raw; }
      }
      if (u.path.length == 1 && u.path[0] == char'*') { return u.path; }
      escape(u.path, encodePath)
    }

    let escapedFragment(u: UrlParts): List<Int> {
      let raw = u.rawFragment;
      if (!raw.isEmpty && validEncoded(raw, encodeFragment)) {
        let f = unescape(raw, encodeFragment, null);
        if (f != null && sameBytes(f, u.fragment)) { return raw; }
      }
      escape(u.fragment, encodeFragment)
    }

    let validEncoded(s: List<Int>, mode: Int): Boolean {
      for (let c of s) {
        if (isOneOfBytes(c, "!$&'()*+,;=:@[]%")) { continue; }
        if (shouldEscape(c, mode)) { return false; }
      }
      true
    }

Go's `URL.String()`.

    let urlString(u: UrlParts): List<Int> {
      let out = new ListBuilder<Int>();
      if (u.scheme != "") {
        out.addAll(bytesOf(u.scheme));
        out.add(char':');
      }
      if (!u.opaque.isEmpty) {
        out.addAll(u.opaque);
      } else {
        let user = u.user;
        if (u.scheme != "" || u.host != "" || user != null) {
          if (!(u.omitHost && u.host == "" && user == null)) {
            if (u.host != "" || !u.path.isEmpty || user != null) {
              out.add(char'/');
              out.add(char'/');
            }
            if (user != null) {
              out.addAll(escape(user, encodeUserPassword));
              let password = u.password;
              if (password != null) {
                out.add(char':');
                out.addAll(escape(password, encodeUserPassword));
              }
              out.add(char'@');
            }
            if (u.host != "") { out.addAll(escape(bytesOf(u.host), encodeHost)); }
          }
        }
        let path = escapedPath(u);
        if (!path.isEmpty && path[0] != char'/' && u.host != "") { out.add(char'/'); }
        if (out.length == 0) {
          let slash = indexByte(path, char'/', 0);
          let segment = if (slash < 0) { path } else { path.slice(0, slash) };
          if (indexByte(segment, char':', 0) >= 0) {
            out.add(char'.');
            out.add(char'/');
          }
        }
        out.addAll(path);
      }
      if (u.forceQuery || !u.rawQuery.isEmpty) {
        out.add(char'?');
        out.addAll(u.rawQuery);
      }
      if (!u.fragment.isEmpty) {
        out.add(char'#');
        out.addAll(escapedFragment(u));
      }
      out.toList()
    }

## Escapes

Go's encoding modes, which say where in a URL text is.

    let encodePath = 1;
    let encodePathSegment = 2;
    let encodeHost = 3;
    let encodeZone = 4;
    let encodeUserPassword = 5;
    let encodeQueryComponent = 6;
    let encodeFragment = 7;

Go's `shouldEscape`, by RFC 3986.

    let shouldEscape(c: Int, mode: Int): Boolean {
      if (isAsciiLetter(c) || c >= char'0' && c <= char'9') { return false; }
      if ((mode == encodeHost || mode == encodeZone) && isOneOfBytes(c, "!$&'()*+,;=:[]<>\"")) { return false; }
      if (isOneOfBytes(c, "-_.~")) { return false; }
      if (isOneOfBytes(c, "$&+,/:;=?@")) {
        when (mode) {
          encodePath -> return c == char'?';
          encodePathSegment -> return c == char'/' || c == char';' || c == char',' || c == char'?';
          encodeUserPassword -> return c == char'@' || c == char'/' || c == char'?' || c == char':';
          encodeQueryComponent -> return true;
          encodeFragment -> return false;
          else -> do {}
        }
      }
      if (mode == encodeFragment && isOneOfBytes(c, "!()*")) { return false; }
      true
    }

    let escape(s: List<Int>, mode: Int): List<Int> {
      let out = new ListBuilder<Int>();
      for (let c of s) {
        if (c == char' ' && mode == encodeQueryComponent) {
          out.add(char'+');
        } else if (shouldEscape(c, mode)) {
          out.add(char'%');
          out.add(upperHex(c >> 4));
          out.add(upperHex(c & 15));
        } else {
          out.add(c);
        }
      }
      out.toList()
    }

    let upperHex(n: Int): Int { if (n < 10) { char'0' + n } else { char'A' + n - 10 } }

Go's `unescape`: `%XX` escapes, each two hex digits, and in a query
`+` for a space; in a host, only non-ASCII bytes (and `%25`) may be
escaped. Null, with `problem` set when there is one, for a bad escape.

    let unescape(s: List<Int>, mode: Int, problem: UrlProblem?): List<Int>? {
      let out = new ListBuilder<Int>();
      var i = 0;
      while (i < s.length) {
        let c = s[i];
        if (c == char'%') {
          if (i + 2 >= s.length || !isHexDigit(s[i + 1]) || !isHexDigit(s[i + 2])) {
            return escapeProblem(problem, s.slice(i, if (i + 3 < s.length) { i + 3 } else { s.length }));
          }
          let v = hexValue(s[i + 1]) * 16 + hexValue(s[i + 2]);
          let percent25 = s[i + 1] == char'2' && s[i + 2] == char'5';
          if (mode == encodeHost && hexValue(s[i + 1]) < 8 && !percent25) {
            return escapeProblem(problem, s.slice(i, i + 3));
          }
          if (mode == encodeZone && !percent25 && v != char' ' && shouldEscape(v, encodeHost)) {
            return escapeProblem(problem, s.slice(i, i + 3));
          }
          out.add(v);
          i += 3;
        } else {
          if ((mode == encodeHost || mode == encodeZone) && c < 0x80 && shouldEscape(c, mode)) {
            if (problem != null) { problem.why = "invalid character ${quote(textOf([c]))} in host name"; }
            return null;
          }
          out.add(if (c == char'+' && mode == encodeQueryComponent) { char' ' } else { c });
          i += 1;
        }
      }
      out.toList()
    }

    let escapeProblem(problem: UrlProblem?, bad: List<Int>): List<Int>? {
      if (problem != null) { problem.why = "invalid URL escape ${quote(textOf(bad))}"; }
      null
    }

## Bytes

A string's UTF-8 bytes, and bytes as text, with U+FFFD for each byte
that isn't part of a UTF-8 character.

    let bytesOf(s: String): List<Int> {
      let out = new ListBuilder<Int>();
      s.forEach { (c: Int): Void => utf8Encode(c, out); };
      out.toList()
    }

    let textOf(bytes: List<Int>): String {
      let whole = utf8Decode(bytes);
      if (whole != null) { return whole; }
      let out = new StringBuilder();
      var i = 0;
      while (i < bytes.length) {
        let b = bytes[i];
        let n = if (b < 0x80) { 1 } else if (b >= 0xC2 && b < 0xE0) { 2 } else if (b >= 0xE0 && b < 0xF0) { 3 } else if (b >= 0xF0 && b < 0xF5) { 4 } else { 0 };
        let one = if (n > 0 && i + n <= bytes.length) { utf8Decode(bytes.slice(i, i + n)) } else { null };
        if (one == null) {
          out.append("\u{FFFD}");
          i += 1;
        } else {
          out.append(one);
          i += n;
        }
      }
      out.toString()
    }

    let indexByte(s: List<Int>, c: Int, from: Int): Int {
      for (var i = from; i < s.length; i += 1) {
        if (s[i] == c) { return i; }
      }
      -1
    }

    let lastIndexByte(s: List<Int>, c: Int): Int {
      for (var i = s.length - 1; i >= 0; i -= 1) {
        if (s[i] == c) { return i; }
      }
      -1
    }

    let indexBytes(s: List<Int>, part: List<Int>): Int {
      for (var i = 0; i + part.length <= s.length; i += 1) {
        var j = 0;
        while (j < part.length && s[i + j] == part[j]) { j += 1; }
        if (j == part.length) { return i; }
      }
      -1
    }

    let sameBytes(a: List<Int>, b: List<Int>): Boolean { compareBytes(a, b) == 0 }

    let isAsciiLetter(c: Int): Boolean { c >= char'a' && c <= char'z' || c >= char'A' && c <= char'Z' }

    let isOneOfBytes(c: Int, chars: String): Boolean {
      var found = false;
      chars.forEach { (x: Int): Void => if (x == c) { found = true; }; };
      found
    }

## Declarations

For the [checker](checker.temper.md), with Kubernetes' overload ids,
and the type's name, `kubernetes.URL`, as a type value.

    let k8sUrlsFunctions(): List<CelFunction> {
      [
        fun("url", [ov("string_to_url", [tString], tUrl)]),
        fun("getScheme", [member("url_get_scheme", [tUrl], tString)]),
        fun("getHost", [member("url_get_host", [tUrl], tString)]),
        fun("getHostname", [member("url_get_hostname", [tUrl], tString)]),
        fun("getPort", [member("url_get_port", [tUrl], tString)]),
        fun("getEscapedPath", [member("url_get_escaped_path", [tUrl], tString)]),
        fun("getQuery", [member("url_get_query", [tUrl], CelTypeSpec.mapOf(tString, CelTypeSpec.listOf(tString)))]),
        fun("isURL", [ov("is_url_string", [tString], tBool)]),
      ]
    }

## Costs

Kubernetes': `url(s)` costs a tenth of `s`'s size, rounded up, and the
rest 1. A URL's size is 1, as Kubernetes measures it, but its estimate
is its text's size, which bounds its parts' sizes (three times that
for the escaped path) and the cost of comparing two.

    let k8sUrlsCost(code: Int, args: List<CelValue>): Int {
      if (code == fnUrl && args.length == 1 && args[0] is CelString) { factorCost(valueSize(args[0]), traversalFactor) } else { 1 }
    }

    let k8sUrlsEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length != 1) { return null; }
      let a = args[0];
      let one = fixedCost(1.0);
      when (name) {
        "url" -> new Estimate(factorFloat(a.minSize, traversalFactor), factorFloat(a.maxSize, traversalFactor), a.minSize, a.maxSize, tUrl);
        "isURL" -> sizedEstimate(one, tBool);
        "getScheme", "getHost", "getHostname", "getPort" -> new Estimate(1.0, 1.0, 0.0, a.maxSize, tString);
        "getEscapedPath" -> new Estimate(1.0, 1.0, 0.0, timesCost(a.maxSize, 3.0), tString);
        "getQuery" -> new Estimate(1.0, 1.0, 0.0, a.maxSize, CelTypeSpec.mapOf(tString, CelTypeSpec.listOf(tString)), a.maxSize);
        else -> null;
      }
    }

## Tests

Kubernetes' own cases, from `TestValidationExpressions`' "URL
parsing", with its `self.url` as a literal.

    test("kubernetes urls") {
      let whole = "'https://user:pass@kubernetes.io:80/docs/home?k1=a&k2=b&k2=c#anchor'";
      for (let check of [
        "url('/path').getScheme() == ''", "url('https://example.com/').getScheme() == 'https'",
        "url('https://example.com:80/').getHost() == 'example.com:80'", "url('https://example.com/').getHost() == 'example.com'",
        "url('https://[::1]:80/').getHost() == '[::1]:80'", "url('https://[::1]/').getHost() == '[::1]'",
        "url('/path').getHost() == ''", "url('https://example.com:80/').getHostname() == 'example.com'",
        "url('https://127.0.0.1/').getHostname() == '127.0.0.1'", "url('https://[::1]/').getHostname() == '::1'",
        "url('/path').getHostname() == ''", "url('https://example.com:80/').getPort() == '80'",
        "url('https://example.com/').getPort() == ''", "url('/path').getPort() == ''",
        "url('https://example.com/path').getEscapedPath() == '/path'",
        "url('https://example.com/with space/').getEscapedPath() == '/with%20space/'",
        "url('https://example.com').getEscapedPath() == ''",
        "url('https://example.com/path?k1=a&k2=b&k2=c').getQuery() == { 'k1': ['a'], 'k2': ['b', 'c']}",
        "url('https://example.com/path?key with spaces=value with spaces').getQuery() == { 'key with spaces': ['value with spaces']}",
        "url('https://example.com/path?').getQuery() == {}", "url('https://example.com/path').getQuery() == {}",
        "url(${whole}).getScheme() == 'https'", "url(${whole}).getHost() == 'kubernetes.io:80'",
        "url(${whole}).getHostname() == 'kubernetes.io'", "url(${whole}).getPort() == '80'",
        "url(${whole}).getEscapedPath() == '/docs/home'", "url(${whole}).getQuery() == {'k1': ['a'], 'k2': ['b', 'c']}",
        "isURL('https://user:pass@example.com:80/path?query=val#fragment')", "isURL('/path') == true",
        "isURL('https://a:b:c/') == false", "isURL('../relative-path') == false",
      ]) {
        assert(k8sRun(check) == "true") { check };
      }
    }

The rest of Kubernetes' examples (`library/urls.go`), and Go's
escapes, as `net/url` reads and writes them.

    test("kubernetes url details") {
      assert(k8sRun("url('https://a:b:c/')") == "error(URL parse error during conversion from string: invalid port \":c\" after host)");
      assert(k8sRun("url('../relative-path')") == "error(URL parse error during conversion from string: invalid URI for request)");
      assert(k8sRun("url('')") == "error(URL parse error during conversion from string: empty url)");
      assert(k8sRun("url('https://example.com/path with spaces/').getEscapedPath()") == "\"/path%20with%20spaces/\"");
      assert(k8sRun("url('https://example.com/a%2Fb').getEscapedPath()") == "\"/a%2Fb\"");
      assert(k8sRun("url('https://example.com/%7e').getEscapedPath()") == "\"/%7e\"");
      assert(k8sRun("url('https://example.com/caf\u{E9}').getEscapedPath()") == "\"/caf%C3%A9\"");
      assert(k8sRun("url('/p?a=1&a=%zz&b;c=2&=3&d&e=x+y%21').getQuery()") == "{\"a\": [\"1\"], \"\": [\"3\"], \"d\": [\"\"], \"e\": [\"x y!\"]}");
      assert(k8sRun("url('HTTPS://Example.com/x#frag ment')") == "url(\"https://Example.com/x#frag%20ment\")");
      assert(k8sRun("url('https://example.com/x#a') == url('https://example.com/x#a')") == "true");
      assert(k8sRun("url('https://example.com/x') == url('https://example.com/y')") == "false");
      assert(k8sRun("url('https://example.com/%zz')") == "error(URL parse error during conversion from string: invalid URL escape \"%zz\")");
      assert(k8sRun("url('https://exa mple.com/')") == "error(URL parse error during conversion from string: invalid character \" \" in host name)");
      assert(k8sRun("url('https://[::1/')") == "error(URL parse error during conversion from string: missing ']' in host)");
      assert(k8sRun("url('mailto:someone@example.com').getScheme()") == "\"mailto\"");
      assert(k8sRun("url('https://u@h/').getHost()") == "\"h\"");
      assert(k8sRun("isURL('https://example.com/#frag') && isURL('*') && !isURL('example.com') && !isURL('a\\tb')") == "true");
      assert(k8sRun("type(url('/')) == kubernetes.URL") == "true");
      let env = extensionsEnv(["kubernetes"], new CelDeclarations([]));
      assert(checked("url('/').getQuery()", env) == "map(string, list(string))");
      assert(checked("url('/').getHost() + url('/').getPort()", env) == "string");
      let vars = new MapBuilder<String, CelValue>();
      vars.set("u", new CelUrl("https://example.com:8443/x"));
      assert(outcome(CelProgram.compile("u.getPort()", extensionsEnv(["kubernetes"])) orelse panic(), vars) == "\"8443\"");
    }

Kubernetes' cost cases (`TestURLsCost`): reading a URL of 25 code
points costs 3.

    test("kubernetes url costs") {
      let u = "url('https:://kubernetes.io/')";
      for (let call of [".getScheme()", ".getHostname()", ".getHost()", ".getPort()", ".getEscapedPath()", ".getQuery()"]) {
        assert(k8sCosts("${u}${call}") == "4..4 4");
      }
      assert(k8sCosts("${u} == url('https:://kubernetes.io/')") == "7..9 7");
      assert(k8sCosts("${u} == url('http://x.b')") == "5..5 5");
      assert(k8sCosts("isURL('https://example.com/')") == "1..1 1");
    }
