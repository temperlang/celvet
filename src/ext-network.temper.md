# The network extension

cel-go's network extension (`ext.Network()`, version 1, which mirrors
Kubernetes' IP and CIDR libraries): IP addresses and CIDR ranges, two
opaque types, `net.IP` and `net.CIDR`, read as Go's `net/netip` reads
them, strictly.

- `ip(s)` is the IPv4 or IPv6 address `s`, and `isIP(s)` whether `s`
  is one. IPv4 is four decimal fields with no leading zeros; IPv6 is
  hex groups, case aside, with one `::` and maybe a dotted IPv4 tail
  (`64:ff9b::192.0.2.33`). A zone (`fe80::1%en0`) and an IPv4-mapped
  IPv6 address (`::ffff:1.2.3.4`) are errors.
- `cidr(s)` is the range `s`, an address and a prefix length after a
  `/` (`10.0.0.0/8`, up to 32 for IPv4 and 128 for IPv6, without
  leading zeros), and `isCIDR(s)` whether `s` is one. The address
  keeps any host bits it's written with (`10.0.0.1/8`).
- `string(x)` writes an address or range back: IPv6 in RFC 5952's
  canonical form, lowercase, without leading zeros, its longest run of
  two or more zero groups as `::` (the first, if two are as long);
  `ip.isCanonical(s)` is whether `s` is already that.
- An address's `family()` is 4 or 6, and `isUnspecified()`,
  `isLoopback()`, `isGlobalUnicast()`, `isLinkLocalUnicast()`, and
  `isLinkLocalMulticast()` test it as Go does: a private address is
  still global unicast, and multicast, link-local, loopback, and the
  unspecified and broadcast IPv4 addresses aren't.
- A range's `containsIP(a)` and `containsCIDR(r)` (each also from a
  string) test its first `prefixLength()` bits, and the families;
  `ip()` is its address, `masked()` the range with its host bits
  cleared, and `isMask()` whether they're clear already.

Addresses are equal by family and bytes, ranges by address and prefix
length too, so `cidr('10.0.0.1/8') != cidr('10.0.0.0/8')`. Left out:
cel-go's validators, which make an invalid literal (`ip('x')`) a
compile error in its `Compile`: here it's an evaluation error, as the
suite has it.

## Kubernetes

Kubernetes' IP and CIDR libraries (`library.IP()` and `library.CIDR()`
in `k8s.io/apiserver/pkg/cel/library`) are this extension: cel-go
copied them, with the same functions, overload ids, type names, and
costs, and Kubernetes' environment (`kubernetesExtensions()`) brings
it in (see [Kubernetes' libraries](ext-k8s.temper.md)). They differ
only where Celvet follows cel-go: errors' wording (Kubernetes writes
`IP Address 'x' parse error during conversion from string: ...`), and
comparing two IPv6 addresses, which Kubernetes' estimator prices at 1
and cel-go's by size.

A host passes addresses and ranges as values too: a `CelIp` holds an
address's bytes, 4 for IPv4 or 16 for IPv6, each an `Int` from 0 to
255, and a `CelCidr` an address and a prefix length.

They're [opaque values](values.temper.md#opaque-values): equal by
bytes, and for ranges by prefix length too, sized by their bytes (a
range's prefix, rounded up), and written `ip("::1")` and
`cidr("10.0.0.0/8")`.

    export class CelIp(public bytes: List<Int>) extends CelOpaque {
      public get typeName(): String { ipTypeName }
      public equals(other: CelValue): Boolean {
        other is CelIp && compareBytes(bytes, (other as CelIp orelse panic()).bytes) == 0
      }
      public get size(): Int { bytes.length }
      public toString(): String { "ip(\"${ipText(this)}\")" }
    }

    export class CelCidr(public ip: CelIp, public prefixLength: Int) extends CelOpaque {
      public get typeName(): String { cidrTypeName }
      public equals(other: CelValue): Boolean {
        if (!(other is CelCidr)) { return false; }
        let o = other as CelCidr orelse panic();
        prefixLength == o.prefixLength && compareBytes(ip.bytes, o.ip.bytes) == 0
      }
      public get size(): Int { (prefixLength + 7) / 8 }
      public toString(): String { "cidr(\"${cidrText(this)}\")" }
    }

    let ipTypeName = "net.IP";
    let cidrTypeName = "net.CIDR";
    let tIp = CelTypeSpec.opaque(ipTypeName);
    let tCidr = CelTypeSpec.opaque(cidrTypeName);

## The extension

An [extension object](extensions.temper.md), which
`networkExtension()` gives.

    export let networkExtension(): CelExtension { new NetworkExtension() }

    class NetworkExtension extends Extension {
      public get name(): String { "network" }
      public functions(): List<CelFunction> { networkFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addNetworkCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { networkFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { networkCost(code, args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { networkEstimate(name, args) }
      public types(): List<CelTypeSpec> { [tIp, tCidr] }
    }

## Reading addresses

What reading an address found: its bytes, or a problem.

    let addressOk = 0;
    let addressBad = 1;
    let addressZone = 2;
    let addressMapped = 3;

    class AddressRead(public bytes: List<Int>, public problem: Int) {}

    let badAddress = new AddressRead([], addressBad);

    let parseIp(text: String): CelValue {
      let read = readAddress(codePoints(text), 0, -1);
      when (read.problem) {
        addressOk -> new CelIp(read.bytes);
        addressZone -> new CelError("IP Address with zone value is not allowed");
        addressMapped -> mappedError();
        else -> new CelError("IP Address '${text}' parse error during conversion from string");
      }
    }

    let mappedError(): CelError { new CelError("IPv4-mapped IPv6 address is not allowed") }

The last `/` ends the address, as in Go.

    let parseCidr(text: String): CelValue {
      let cps = codePoints(text);
      var slash = -1;
      for (var i = 0; i < cps.length; i += 1) {
        if (cps[i] == char'/') { slash = i; }
      }
      let bad = new CelError("network address parse error during conversion from string");
      if (slash < 0) { return bad; }
      let read = readAddress(cps, 0, slash);
      if (read.problem == addressBad) { return bad; }
      if (read.problem == addressZone) { return new CelError("CIDR with zone value is not allowed"); }
      let bits = prefixLengthOf(cps, slash + 1);
      if (bits < 0 || bits > read.bytes.length * 8) { return bad; }
      if (read.problem == addressMapped) { return mappedError(); }
      new CelCidr(new CelIp(read.bytes), bits)
    }

Decimal digits from `begin` to the end, without a leading zero
(unless the digit is all), or -1.

    let prefixLengthOf(cps: List<Int>, begin: Int): Int {
      let n = cps.length - begin;
      if (n < 1 || n > 3 || (n > 1 && cps[begin] == char'0')) { return -1; }
      var value = 0;
      for (var i = begin; i < cps.length; i += 1) {
        let d = cps[i] - char'0';
        if (d < 0 || d > 9) { return -1; }
        value = value * 10 + d;
      }
      value
    }

As Go's `netip.ParseAddr`: the first `.`, `:`, or `%` says what the
text from `begin` to `end` (-1 for the end of `cps`) may be.

    let readAddress(cps: List<Int>, begin: Int, end: Int): AddressRead {
      let last = if (end < 0) { cps.length } else { end };
      for (var i = begin; i < last; i += 1) {
        let c = cps[i];
        if (c == char'.') {
          let bytes = readIpv4(cps, begin, last);
          return if (bytes == null) { badAddress } else { new AddressRead(bytes, addressOk) };
        }
        if (c == char':') { return readIpv6(cps, begin, last); }
        if (c == char'%') { break; }
      }
      badAddress
    }

Four decimal fields, each 0 to 255, without leading zeros.

    let readIpv4(cps: List<Int>, begin: Int, end: Int): List<Int>? {
      let fields = new ListBuilder<Int>();
      var value = 0;
      var digits = 0;
      for (var i = begin; i < end; i += 1) {
        let c = cps[i];
        if (c >= char'0' && c <= char'9') {
          if (digits == 1 && value == 0) { return null; }
          value = value * 10 + (c - char'0');
          digits += 1;
          if (value > 255) { return null; }
        } else if (c == char'.') {
          if (i == begin || i == end - 1 || cps[i - 1] == char'.' || fields.length == 3) { return null; }
          fields.add(value);
          value = 0;
          digits = 0;
        } else {
          return null;
        }
      }
      if (fields.length < 3) { return null; }
      fields.add(value);
      fields.toList()
    }

An IPv6 address, maybe with a zone after `%`, which must not be empty.
Go's `parseIPv6`, a group at a time: up to four hex digits, then `:`,
`::` once, or a dotted IPv4 tail in the last 32 bits. (Translated from
Go's `net/netip`, BSD-3-Clause, Copyright 2009 The Go Authors; see
NOTICE.)

    let readIpv6(cps: List<Int>, begin: Int, end: Int): AddressRead {
      var stop = end;
      for (var i = begin; i < end; i += 1) {
        if (cps[i] == char'%') {
          stop = i;
          break;
        }
      }
      if (stop == end - 1) { return badAddress; }
      let bytes = readIpv6Bytes(cps, begin, stop);
      if (bytes == null) { return badAddress; }
      if (stop < end) { return new AddressRead(bytes, addressZone); }
      if (isMapped(bytes)) { return new AddressRead(bytes, addressMapped); }
      new AddressRead(bytes, addressOk)
    }

    let readIpv6Bytes(cps: List<Int>, begin: Int, end: Int): List<Int>? {
      let ip = new ListBuilder<Int>();
      for (var k = 0; k < 16; k += 1) { ip.add(0); }
      var ellipsis = -1;
      var s = begin;
      if (end - s >= 2 && cps[s] == char':' && cps[s + 1] == char':') {
        ellipsis = 0;
        s += 2;
        if (s == end) { return ip.toList(); }
      }
      var i = 0;
      while (i < 16) {
        var off = 0;
        var acc = 0;
        while (s + off < end) {
          let c = cps[s + off];
          if (!isHexDigit(c)) { break; }
          acc = acc * 16 + hexValue(c);
          if (off > 3 || acc > 0xFFFF) { return null; }
          off += 1;
        }
        if (off == 0) { return null; }
        if (s + off < end && cps[s + off] == char'.') {
          if ((ellipsis < 0 && i != 12) || i + 4 > 16) { return null; }
          let tail = readIpv4(cps, s, end);
          if (tail == null) { return null; }
          for (let b of tail) {
            ip.set(i, b);
            i += 1;
          }
          s = end;
          break;
        }
        ip.set(i, acc >> 8);
        ip.set(i + 1, acc & 255);
        i += 2;
        s += off;
        if (s == end) { break; }
        if (cps[s] != char':' || s + 1 == end) { return null; }
        s += 1;
        if (cps[s] == char':') {
          if (ellipsis >= 0) { return null; }
          ellipsis = i;
          s += 1;
          if (s == end) { break; }
        }
      }
      if (s != end) { return null; }
      if (i < 16) {
        if (ellipsis < 0) { return null; }
        let n = 16 - i;
        for (var j = i - 1; j >= ellipsis; j -= 1) { ip.set(j + n, ip[j]); }
        for (var j = ellipsis; j < ellipsis + n; j += 1) { ip.set(j, 0); }
      } else if (ellipsis >= 0) {
        return null;
      }
      ip.toList()
    }

`::ffff:a.b.c.d`, an IPv4 address in IPv6.

    let isMapped(bytes: List<Int>): Boolean {
      if (bytes.length != 16 || bytes[10] != 255 || bytes[11] != 255) { return false; }
      for (var i = 0; i < 10; i += 1) {
        if (bytes[i] != 0) { return false; }
      }
      true
    }

## Text

An address as Go's `netip.Addr.String()` writes it: IPv4 dotted, and
IPv6 by RFC 5952. A range's address, as written, then its length.

    let ipText(ip: CelIp): String {
      let bytes = ip.bytes;
      let out = new StringBuilder();
      if (isIpv4(ip)) {
        for (var i = 0; i < 4; i += 1) {
          if (i > 0) { out.append("."); }
          out.append(byteAt(bytes, i).toString());
        }
        return out.toString();
      }
      var zeroStart = -1;
      var zeroEnd = -1;
      for (var i = 0; i < 8; i += 1) {
        var j = i;
        while (j < 8 && groupAt(bytes, j) == 0) { j += 1; }
        if (j - i >= 2 && j - i > zeroEnd - zeroStart) {
          zeroStart = i;
          zeroEnd = j;
        }
      }
      var i = 0;
      while (i < 8) {
        if (i == zeroStart) {
          out.append("::");
          i = zeroEnd;
          if (i >= 8) { break; }
        } else if (i > 0) {
          out.append(":");
        }
        writeGroup(groupAt(bytes, i), out);
        i += 1;
      }
      out.toString()
    }

    let cidrText(c: CelCidr): String { "${ipText(c.ip)}/${c.prefixLength.toString()}" }

    let isIpv4(ip: CelIp): Boolean { ip.bytes.length == 4 }

    let byteAt(bytes: List<Int>, i: Int): Int { bytes.getOr(i, 0) }

    let groupAt(bytes: List<Int>, i: Int): Int { byteAt(bytes, 2 * i) * 256 + byteAt(bytes, 2 * i + 1) }

A group in hex, without leading zeros.

    let writeGroup(n: Int, out: StringBuilder): Void {
      var shift = 12;
      while (shift > 0 && (n >> shift) == 0) { shift -= 4; }
      while (shift >= 0) {
        out.append(hexDigits[(n >> shift) & 15]);
        shift -= 4;
      }
    }

## Functions

    let networkFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (args.length == 1) {
        let a = args[0];
        when (a) {
          is CelString -> when (code) {
            fnIp -> return parseIp(a.value);
            fnCidr -> return parseCidr(a.value);
            fnIsIp -> return celBool(parseIp(a.value) is CelIp);
            fnIsCidr -> return celBool(parseCidr(a.value) is CelCidr);
            fnIpIsCanonical -> do {
              let ip = parseIp(a.value);
              return when (ip) {
                is CelIp -> celBool(ipText(ip) == a.value);
                else -> ip;
              };
            }
            else -> do {}
          };
          is CelIp -> when (code) {
            fnNetworkString -> return new CelString(ipText(a));
            fnFamily -> return new CelInt(if (isIpv4(a)) { 4i64 } else { 6i64 });
            fnIsUnspecified -> return celBool(isUnspecified(a));
            fnIsLoopback -> return celBool(isLoopback(a));
            fnIsGlobalUnicast -> return celBool(isGlobalUnicast(a));
            fnIsLinkLocalUnicast -> return celBool(isLinkLocalUnicast(a));
            fnIsLinkLocalMulticast -> return celBool(isLinkLocalMulticast(a));
            else -> do {}
          };
          is CelCidr -> when (code) {
            fnNetworkString -> return new CelString(cidrText(a));
            fnIp -> return a.ip;
            fnPrefixLength -> return new CelInt(a.prefixLength.toInt64());
            fnMasked -> return masked(a);
            fnIsMask -> return celBool(celEquals(masked(a).ip, a.ip));
            else -> do {}
          };
          else -> do {}
        }
      }
      if (args.length == 2) {
        let range = args[0];
        let b = args[1];
        if (range is CelCidr) {
          if (code == fnContainsIp) {
            let ip = if (b is CelString) { parseIp(b.value) } else { b };
            when (ip) {
              is CelIp -> return celBool(ip.bytes.length == range.ip.bytes.length && samePrefix(range.ip, ip, range.prefixLength));
              is CelError -> return ip;
              else -> do {}
            }
          }
          if (code == fnContainsCidr) {
            let other = if (b is CelString) { parseCidr(b.value) } else { b };
            when (other) {
              is CelCidr -> return celBool(
                other.ip.bytes.length == range.ip.bytes.length && range.prefixLength <= other.prefixLength &&
                  samePrefix(range.ip, other.ip, range.prefixLength)
              );
              is CelError -> return other;
              else -> do {}
            }
          }
        }
      }
      noOverload(name, args)
    }

Whether `a` and `b` agree in their first `bits` bits.

    let samePrefix(a: CelIp, b: CelIp, bits: Int): Boolean {
      var left = bits;
      var i = 0;
      while (left >= 8) {
        if (byteAt(a.bytes, i) != byteAt(b.bytes, i)) { return false; }
        i += 1;
        left -= 8;
      }
      if (left <= 0) { return true; }
      let mask = (255 << (8 - left)) & 255;
      (byteAt(a.bytes, i) & mask) == (byteAt(b.bytes, i) & mask)
    }

    let masked(c: CelCidr): CelCidr {
      let out = new ListBuilder<Int>();
      var left = c.prefixLength;
      for (let b of c.ip.bytes) {
        out.add(if (left >= 8) { b } else if (left <= 0) { 0 } else { b & ((255 << (8 - left)) & 255) });
        left -= 8;
      }
      new CelCidr(new CelIp(out.toList()), c.prefixLength)
    }

Go's address classes.

    let isUnspecified(ip: CelIp): Boolean {
      for (let b of ip.bytes) {
        if (b != 0) { return false; }
      }
      true
    }

    let isLoopback(ip: CelIp): Boolean {
      let bytes = ip.bytes;
      if (isIpv4(ip)) { return bytes[0] == 127; }
      for (var i = 0; i < 15; i += 1) {
        if (byteAt(bytes, i) != 0) { return false; }
      }
      byteAt(bytes, 15) == 1
    }

    let isMulticast(ip: CelIp): Boolean {
      let first = byteAt(ip.bytes, 0);
      if (isIpv4(ip)) { (first & 0xF0) == 0xE0 } else { first == 0xFF }
    }

    let isLinkLocalUnicast(ip: CelIp): Boolean {
      let bytes = ip.bytes;
      if (isIpv4(ip)) { bytes[0] == 169 && bytes[1] == 254 } else { byteAt(bytes, 0) == 0xFE && (byteAt(bytes, 1) & 0xC0) == 0x80 }
    }

    let isLinkLocalMulticast(ip: CelIp): Boolean {
      let bytes = ip.bytes;
      if (isIpv4(ip)) { bytes[0] == 224 && bytes[1] == 0 && bytes[2] == 0 } else { byteAt(bytes, 0) == 0xFF && (byteAt(bytes, 1) & 0x0F) == 0x02 }
    }

    let isGlobalUnicast(ip: CelIp): Boolean {
      let broadcast = isIpv4(ip) && ip.bytes[0] == 255 && ip.bytes[1] == 255 && ip.bytes[2] == 255 && ip.bytes[3] == 255;
      !broadcast && !isUnspecified(ip) && !isLoopback(ip) && !isMulticast(ip) && !isLinkLocalUnicast(ip)
    }

The codes of the extension's functions, which the
[planner](plan.temper.md) looks up by name. `ip` is both `ip(s)` and
a range's `ip()`.

    let fnIp = 800;
    let fnCidr = 801;
    let fnIsIp = 802;
    let fnIsCidr = 803;
    let fnIpIsCanonical = 804;
    let fnFamily = 805;
    let fnIsUnspecified = 806;
    let fnIsLoopback = 807;
    let fnIsGlobalUnicast = 808;
    let fnIsLinkLocalUnicast = 809;
    let fnIsLinkLocalMulticast = 810;
    let fnContainsIp = 811;
    let fnContainsCidr = 812;
    let fnIsMask = 813;
    let fnMasked = 814;
    let fnPrefixLength = 815;
    let fnNetworkString = 816;

    let addNetworkCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("ip", fnIp);
      codes.set("cidr", fnCidr);
      codes.set("isIP", fnIsIp);
      codes.set("isCIDR", fnIsCidr);
      codes.set("ip.isCanonical", fnIpIsCanonical);
      codes.set("family", fnFamily);
      codes.set("isUnspecified", fnIsUnspecified);
      codes.set("isLoopback", fnIsLoopback);
      codes.set("isGlobalUnicast", fnIsGlobalUnicast);
      codes.set("isLinkLocalUnicast", fnIsLinkLocalUnicast);
      codes.set("isLinkLocalMulticast", fnIsLinkLocalMulticast);
      codes.set("containsIP", fnContainsIp);
      codes.set("containsCIDR", fnContainsCidr);
      codes.set("isMask", fnIsMask);
      codes.set("masked", fnMasked);
      codes.set("prefixLength", fnPrefixLength);
      codes.set("string", fnNetworkString);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids, and
the types' names, `net.IP` and `net.CIDR`, as type values.

    let networkFunctions(): List<CelFunction> {
      [
        fun("cidr", [ov("string_to_cidr", [tString], tCidr)]),
        fun("string", [ov("cidr_to_string", [tCidr], tString), ov("ip_to_string", [tIp], tString)]),
        fun("containsCIDR", [
          member("cidr_contains_cidr", [tCidr, tCidr], tBool),
          member("cidr_contains_cidr_string", [tCidr, tString], tBool),
        ]),
        fun("containsIP", [
          member("cidr_contains_ip_ip", [tCidr, tIp], tBool),
          member("cidr_contains_ip_string", [tCidr, tString], tBool),
        ]),
        fun("family", [member("ip_family", [tIp], tInt)]),
        fun("ip", [ov("string_to_ip", [tString], tIp), member("cidr_ip", [tCidr], tIp)]),
        fun("ip.isCanonical", [ov("ip_is_canonical", [tString], tBool)]),
        fun("isCIDR", [ov("is_cidr", [tString], tBool)]),
        fun("isGlobalUnicast", [member("ip_is_global_unicast", [tIp], tBool)]),
        fun("isIP", [ov("is_ip", [tString], tBool)]),
        fun("isLinkLocalMulticast", [member("ip_is_link_local_multicast", [tIp], tBool)]),
        fun("isLinkLocalUnicast", [member("ip_is_link_local_unicast", [tIp], tBool)]),
        fun("isLoopback", [member("ip_is_loopback", [tIp], tBool)]),
        fun("isMask", [member("cidr_is_mask", [tCidr], tBool)]),
        fun("isUnspecified", [member("ip_is_unspecified", [tIp], tBool)]),
        fun("masked", [member("cidr_masked", [tCidr], tCidr)]),
        fun("prefixLength", [member("cidr_prefix_length", [tCidr], tInt)]),
      ]
    }

## Costs

cel-go's (version 1): reading text costs a tenth of its size, rounded
up, and `ip.isCanonical` two tenths, with no charge for the call; a
range's tests cost by its size, its prefix length in bytes (rounded
up), as `containsIP` a tenth of twice that, `containsCIDR` that plus a
tenth of it plus 1, each plus what reading a string argument costs;
everything else 1. An address's size is its 4 or 16 bytes. Estimates
take an address to have 4 to 16 bytes and a range 0 to 16 (`/0` has
none), and `string()` to give 2 to 45 code points, the bound
cel-expr/cel-go uses.

    let networkCost(code: Int, args: List<CelValue>): Int {
      if (args.length == 0) { return 1; }
      let a = args[0];
      when (code) {
        fnIp -> if (a is CelString) { textCost(a) } else { 1 };
        fnCidr, fnIsIp, fnIsCidr -> textCost(a);
        fnIpIsCanonical -> factorCost(2 * valueSize(a), traversalFactor);
        fnContainsIp, fnContainsCidr -> do {
          if (args.length != 2) { return 1; }
          let size = valueSize(a);
          var cost = factorCost(size + size, traversalFactor);
          if (code == fnContainsCidr) { cost += factorCost(size, traversalFactor) + 1; }
          let b = args[1];
          if (b is CelString) { cost += textCost(b); }
          cost
        }
        else -> 1;
      }
    }

    let textCost(v: CelValue): Int { factorCost(valueSize(v), traversalFactor) }

The size of an address or a range, or null for any other type.

    let networkSize(t: CelTypeSpec?): CostRange? {
      if (isKnown(t, [ipTypeName])) { return new CostRange(4.0, 16.0); }
      if (isKnown(t, [cidrTypeName])) { return new CostRange(0.0, 16.0); }
      null
    }

    let networkEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length == 0) { return null; }
      let a = args[0];
      let text = new CostRange(factorFloat(a.minSize, traversalFactor), factorFloat(a.maxSize, traversalFactor));
      let one = fixedCost(1.0);
      when (name) {
        "ip" -> do {
          let cost = if (isKnown(a.type, ["string"])) { text } else if (isKnown(a.type, [cidrTypeName])) { one } else { either(text, one) };
          sizedEstimate(cost, tIp)
        }
        "cidr" -> sizedEstimate(text, tCidr);
        "isIP", "isCIDR" -> sizedEstimate(text, tBool);
        "ip.isCanonical" -> sizedEstimate(
          new CostRange(factorFloat(a.minSize, traversalFactor * 2.0), factorFloat(a.maxSize, traversalFactor * 2.0)), tBool,
        );
        "family", "prefixLength" -> sizedEstimate(one, tInt);
        "isUnspecified", "isLoopback", "isGlobalUnicast", "isLinkLocalUnicast", "isLinkLocalMulticast", "isMask" -> sizedEstimate(one, tBool);
        "masked" -> sizedEstimate(one, tCidr);
        "string" -> if (networkSize(a.type) != null) { new Estimate(1.0, 1.0, 2.0, 45.0, tString) } else { null };
        "containsIP", "containsCIDR" -> do {
          if (args.length != 2) { return null; }
          let b = args[1];
          // Twice 4 to 16 bytes, at a tenth, and for a range, a tenth of 4 to 16 more, and 1.
          let own = if (name == "containsIP") { new CostRange(1.0, 4.0) } else { new CostRange(3.0, 7.0) };
          let withText = new CostRange(own.min + factorFloat(b.minSize, traversalFactor), plusCost(own.max, factorFloat(b.maxSize, traversalFactor)));
          let other = if (name == "containsIP") { ipTypeName } else { cidrTypeName };
          let cost = if (isKnown(b.type, ["string"])) { withText } else if (isKnown(b.type, [other])) { own } else { either(own, withText) };
          sizedEstimate(cost, tBool)
        }
        else -> null;
      }
    }

    let sizedEstimate(cost: CostRange, type: CelTypeSpec): Estimate {
      let sized = sizedBy(type, cost.min, cost.max);
      new Estimate(cost.min, cost.max, sized.minSize, sized.maxSize, type)
    }

## Tests

Beside the conformance suite's `network_ext` cases: Go's strict
address syntax, RFC 5952's canonical text, prefixes, and the
address classes, each as Go's `net/netip` gives them.

    test("ip addresses") {
      assert(run("ip('192.168.0.1')") == "ip(\"192.168.0.1\")");
      assert(run("string(ip('2001:DB8:0:0:0:0:0:1'))") == "\"2001:db8::1\"");
      assert(run("string(ip('0:0:0:0:0:0:0:0'))") == "\"::\"");
      assert(run("string(ip('1:0:0:2:0:0:0:3'))") == "\"1:0:0:2::3\"");
      assert(run("string(ip('1:0:0:2:0:0:3:4'))") == "\"1::2:0:0:3:4\"");
      assert(run("string(ip('1:0:2:3:4:5:6:7'))") == "\"1:0:2:3:4:5:6:7\"");
      assert(run("string(ip('2001:0db8::0001'))") == "\"2001:db8::1\"");
      assert(run("string(ip('1::'))") == "\"1::\"");
      assert(run("string(ip('64:ff9b::192.0.2.33'))") == "\"64:ff9b::c000:221\"");
      assert(run("string(ip('::1.2.3.4'))") == "\"::102:304\"");
      assert(run("string(ip('::fffe:1.2.3.4'))") == "\"::fffe:102:304\"");
      assert(run("string(ip('1:2:3:4:5:6:1.2.3.4'))") == "\"1:2:3:4:5:6:102:304\"");
      assert(run("ip('1.2.3.4') == ip('1.2.3.4') && ip('::1') == ip('0::1')") == "true");
      assert(run("ip('1.2.3.4') == ip('::102:304')") == "false");
      assert(run("type(ip('::1'))") == "net.IP");
      for (let bad of [
        "", "1.2.3", "1.2.3.4.5", "1.2.3.04", "1.2.3.256", "1..2.3", "1.2.3.", ".1.2.3", "1.2.3.4 ",
        "1:2:3:4:5:6:7::8", "1:2:3:4:5:6:7:8:9", "12345::", "1:2", ":1", "1:", "1:::2", "::1::2",
        "1:2:3:4:5:6:7:1.2.3.4", "1::1.2.3", "::1.2.3.4:5", "g::1", "%eth0", "fe80::1%", "1.2.3.4%x",
        "١.2.3.4",
      ]) {
        assert(isError("ip('${bad}')"));
        assert(run("isIP('${bad}')") == "false");
      }
      assert(run("ip('1.2.3.4.5')") == "error(IP Address '1.2.3.4.5' parse error during conversion from string)");
      assert(run("ip('fe80::1%en0')") == "error(IP Address with zone value is not allowed)");
      assert(run("ip('fe80::1x%en0')") == "error(IP Address 'fe80::1x%en0' parse error during conversion from string)");
      assert(run("ip('::ffff:1.2.3.4')") == "error(IPv4-mapped IPv6 address is not allowed)");
      assert(run("ip('::ffff:102:304')") == "error(IPv4-mapped IPv6 address is not allowed)");
      assert(run("isIP('::') && isIP('1.2.3.4') && !isIP('1.2.3.4/8')") == "true");
      assert(run("ip.isCanonical('2001:db8::1') && !ip.isCanonical('2001:db8:0:0:0:0:0:1')") == "true");
      assert(run("ip.isCanonical('::ffff:1.2.3.4')") == "error(IPv4-mapped IPv6 address is not allowed)");
    }

Go's classes: private addresses are still global unicast, and
link-local and multicast ones aren't.

    test("ip classes") {
      assert(run("[ip('1.2.3.4').family(), ip('::1').family()]") == "[4, 6]");
      assert(run("[ip('10.0.0.1'), ip('0.0.0.0'), ip('255.255.255.255'), ip('127.0.0.1'), ip('224.0.0.1'), ip('169.254.1.1'), ip('::'), ip('::1'), ip('fe80::1'), ip('ff02::1'), ip('fd00::1')].map(a, a.isGlobalUnicast())") == "[true, false, false, false, false, false, false, false, false, false, true]");
      assert(run("[ip('127.255.0.1'), ip('128.0.0.1'), ip('::1'), ip('::2')].map(a, a.isLoopback())") == "[true, false, true, false]");
      assert(run("[ip('169.254.0.0'), ip('169.255.0.0'), ip('febf::1'), ip('fec0::1')].map(a, a.isLinkLocalUnicast())") == "[true, false, true, false]");
      assert(run("[ip('224.0.0.255'), ip('224.0.1.0'), ip('ff12::1'), ip('ff05::1')].map(a, a.isLinkLocalMulticast())") == "[true, false, true, false]");
      assert(run("[ip('0.0.0.0'), ip('::'), ip('0.0.0.1')].map(a, a.isUnspecified())") == "[true, true, false]");
    }

A prefix keeps the address it's written with; `masked()` clears its
host bits.

    test("cidr ranges") {
      assert(run("cidr('10.0.0.1/8')") == "cidr(\"10.0.0.1/8\")");
      assert(run("string(cidr('2001:DB8::1/64'))") == "\"2001:db8::1/64\"");
      assert(run("string(cidr('10.0.0.1/8').masked())") == "\"10.0.0.0/8\"");
      assert(run("string(cidr('192.168.255.255/20').masked())") == "\"192.168.240.0/20\"");
      assert(run("string(cidr('2001:db8::1/64').masked())") == "\"2001:db8::/64\"");
      assert(run("string(cidr('1.2.3.4/0').masked()) + ' ' + string(cidr('1.2.3.4/32').masked())") == "\"0.0.0.0/0 1.2.3.4/32\"");
      assert(run("[cidr('10.0.0.0/8').isMask(), cidr('10.0.0.1/8').isMask()]") == "[true, false]");
      assert(run("cidr('10.0.0.5/8').ip()") == "ip(\"10.0.0.5\")");
      assert(run("cidr('::/0').prefixLength()") == "0");
      assert(run("cidr('10.0.0.0/8') == cidr('10.0.0.1/8')") == "false");
      assert(run("type(cidr('::/0'))") == "net.CIDR");
      assert(run("[cidr('10.0.0.0/8').containsIP('10.255.255.255'), cidr('10.0.0.0/8').containsIP('11.0.0.0')]") == "[true, false]");
      assert(run("[cidr('::/0').containsIP(ip('2001:db8::1')), cidr('0.0.0.0/0').containsIP(ip('::1'))]") == "[true, false]");
      assert(run("cidr('10.0.0.1/8').containsIP('10.9.9.9')") == "true");
      assert(run("[cidr('10.0.0.0/8').containsCIDR('10.1.0.0/16'), cidr('10.0.0.0/16').containsCIDR('10.0.0.0/8')]") == "[true, false]");
      assert(run("[cidr('0.0.0.0/0').containsCIDR('::/0'), cidr('10.0.0.0/8').containsCIDR('11.0.0.0/16')]") == "[false, false]");
      assert(run("cidr('192.168.1.0/24').containsCIDR('192.168.1.128/25')") == "true");
      assert(run("[isCIDR('10.0.0.1/8'), isCIDR('::/0'), isCIDR('::/128'), isCIDR('0.0.0.0/0')]") == "[true, true, true, true]");
      for (let bad of ["10.0.0.0", "10.0.0.0/", "10.0.0.0/33", "::/129", "10.0.0.0/08", "10.0.0.0/+8", "10.0.0.0/-0", "/8", "10.0.0/8", "10.0.0.0/8/8", "10.0.0.0/999999999999"]) {
        assert(isError("cidr('${bad}')"));
        assert(run("isCIDR('${bad}')") == "false");
      }
      assert(run("cidr('10.0.0.0/')") == "error(network address parse error during conversion from string)");
      assert(run("cidr('fe80::1%en0/24')") == "error(CIDR with zone value is not allowed)");
      assert(run("cidr('::ffff:1.2.3.4/120')") == "error(IPv4-mapped IPv6 address is not allowed)");
      assert(run("cidr('10.0.0.0/8').containsIP('x')") == "error(IP Address 'x' parse error during conversion from string)");
    }

Hosts pass addresses and ranges as values too, an address by its 4
or 16 bytes.

    test("network values from hosts") {
      let vars = new MapBuilder<String, CelValue>();
      vars.set("addr", new CelIp([10, 1, 2, 3]));
      vars.set("lan", new CelCidr(new CelIp([10, 0, 0, 0]), 8));
      let program = CelProgram.compile("lan.containsIP(addr) && string(addr) == '10.1.2.3'", { extensions: [networkExtension()] }) orelse panic();
      assert(outcome(program, vars) == "true");
      let json = do { celToJson(new CelIp([10, 1, 2, 3])); "" } catch (e) { e.message };
      assert(json == "net.IP values have no JSON form");
    }

    test("network types") {
      assert(checked("ip('1.2.3.4')") == "net.IP");
      assert(checked("cidr('::/0').masked()") == "net.CIDR");
      assert(checked("cidr('::/0').ip().family()") == "int");
      assert(checked("cidr('::/0').containsIP('::1') && cidr('::/0').containsCIDR(cidr('::/8'))") == "bool");
      assert(checked("type(ip('::1')) == net.IP") == "bool");
      assert(checked("string(cidr('::/0'))") == "string");
      assert(checked("isIP(cidr('::/0'))") == "1:1: found no matching overload for 'isIP' applied to '(net.CIDR)'");
      assert(checked("ip('::1').masked()") == "1:10: found no matching overload for 'masked' applied to 'net.IP.()'");
      assert(run("ip('::1').masked()") == "error(found no matching overload for 'masked' applied to '(net.IP)')");
    }

cel-go's own cost tests (`ext/network_test.go`), and the size of a
range, its prefix length in bytes, rounded up.

    test("network costs") {
      assert(actualCost("ip('192.168.0.1')") == 2);
      assert(actualCost("isCIDR('192.168.0.0/16')") == 2);
      assert(actualCost("ip.isCanonical('192.168.0.1')") == 3);
      assert(actualCost("cidr('192.168.0.0/16').containsIP(ip('192.169.0.1'))") == 5);
      assert(actualCost("cidr('192.168.0.0/16').containsIP('192.0.0.1')") == 4);
      assert(actualCost("cidr('192.168.0.0/16').containsCIDR(cidr('192.0.0.0/30'))") == 7);
      assert(actualCost("cidr('192.168.0.0/16').containsCIDR('192.0.0.0/30')") == 7);
      assert(actualCost("ip('2001:db8:3333:4444:5555:6666:7777:8888').isGlobalUnicast()") == 5);
      assert(actualCost("cidr('2001:db8::/32').masked()") == 3);
      assert(actualCost("cidr('2001:db8::/64').containsIP('2001:db8::1')") == 6);
      assert(actualCost("ip('1.2.3.4') == ip('1.2.3.4')") == 3);
      assert(estimated("ip('192.168.0.1')") == "2..2");
      assert(estimated("ip.isCanonical('192.168.0.1')") == "3..3");
      assert(estimated("cidr('192.168.0.0/16').containsIP(ip('192.169.0.1'))") == "5..8");
      assert(estimated("cidr('192.168.0.0/16').containsIP('192.0.0.1')") == "4..7");
      assert(estimated("cidr('192.168.0.0/16').containsCIDR(cidr('192.0.0.0/30'))") == "7..11");
      assert(estimated("cidr('192.168.0.0/16').containsCIDR('192.0.0.0/30')") == "7..11");
      assert(estimated("ip('192.168.0.1').family()") == "3..3");
      assert(estimated("cidr('2001:db8::/32').prefixLength()") == "3..3");
    }
