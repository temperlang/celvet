# The encoders extension

cel-go's encoders extension (`ext.Encoders()`, which Kubernetes
enables), at the version CEL's conformance suite expects: base64.

- `base64.encode(b)` is bytes `b` in base64 (RFC 4648's standard
  alphabet), padded.
- `base64.decode(s)` reads base64, padded or not, as Go's
  `StdEncoding`, then `RawStdEncoding`, do: line breaks (`\r`, `\n`)
  are skipped, and bits past the last byte needn't be zero. Anything
  else is an error, `illegal base64 data at input byte 4`, at the
  first bad byte of the UTF-8 text.

Left out: later versions' `base64.encodeUrl` and `base64.decodeUrl`,
and the JSON and YAML functions, which the suite doesn't test.

## The extension

An [extension object](extensions.temper.md), which `encodersExtension()`
gives.

    export let encodersExtension(): CelExtension { new EncodersExtension() }

    class EncodersExtension extends Extension {
      public get name(): String { "encoders" }
      public functions(): List<CelFunction> { encodersFunctions() }
      public addCodes(codes: MapBuilder<String, Int>): Void { addEncodersCodes(codes) }
      public call(code: Int, name: String, args: List<CelValue>, pattern: Pattern?): CelValue { encodersFunction(code, name, args) }
      public cost(code: Int, args: List<CelValue>, result: CelValue): Int { encodersCost(args) }
      public estimate(name: String, args: List<Estimate>, literals: List<CelValue?>): Estimate? { encodersEstimate(name, args) }
    }

## Functions

    let encodersFunction(code: Int, name: String, args: List<CelValue>): CelValue {
      if (args.length == 1) {
        let a = args[0];
        if (code == fnBase64Encode && a is CelBytes) { return new CelString(base64(a.bytes)); }
        if (code == fnBase64Decode && a is CelString) { return base64Decode(a.value); }
      }
      noOverload(name, args)
    }

Padded, a text is groups of four digits, the last of which may end in
one or two `=`; unpadded, its last group may have two or three.

    let base64Decode(s: String): CelValue {
      let digits = new ListBuilder<Int>();
      var pads = 0;
      var byte = 0;
      for (let c of codePoints(s)) {
        if (c == char'\r' || c == char'\n') {
          byte += 1;
          continue;
        }
        if (c == char'=') {
          pads += 1;
        } else {
          let d = base64Digit(c);
          if (d < 0 || pads > 0) { return badBase64(byte); }
          digits.add(d);
        }
        byte += utf8Length(c);
      }
      let n = digits.length;
      let rest = n % 4;
      if (rest == 1 || (pads > 0 && (rest == 0 || pads != 4 - rest))) {
        return badBase64(byte - pads);
      }
      let out = new ListBuilder<Int>();
      var bits = 0;
      var held = 0;
      for (let d of digits.toList()) {
        bits = ((bits << 6) | d) & 0xFFFF;
        held += 6;
        if (held >= 8) {
          held -= 8;
          out.add((bits >> held) & 255);
        }
      }
      new CelBytes(out.toList())
    }

    let badBase64(byte: Int): CelError { new CelError("illegal base64 data at input byte ${byte.toString()}") }

    let base64Digit(c: Int): Int {
      if (c >= char'A' && c <= char'Z') { return c - char'A'; }
      if (c >= char'a' && c <= char'z') { return c - char'a' + 26; }
      if (c >= char'0' && c <= char'9') { return c - char'0' + 52; }
      if (c == char'+') { return 62; }
      if (c == char'/') { return 63; }
      -1
    }

    let utf8Length(c: Int): Int {
      if (c < 0x80) { 1 } else if (c < 0x800) { 2 } else if (c < 0x10000) { 3 } else { 4 }
    }

The codes of the extension's functions, which the
[planner](plan.temper.md) looks up by name.

    let fnBase64Encode = 500;
    let fnBase64Decode = 501;

    let addEncodersCodes(codes: MapBuilder<String, Int>): Void {
      codes.set("base64.encode", fnBase64Encode);
      codes.set("base64.decode", fnBase64Decode);
    }

## Declarations

For the [checker](checker.temper.md), with cel-go's overload ids.

    let encodersFunctions(): List<CelFunction> {
      [
        fun("base64.decode", [ov("base64_decode_string", [tString], tBytes)]),
        fun("base64.encode", [ov("base64_encode_bytes", [tBytes], tString)]),
      ]
    }

## Costs

cel-go's: 1, plus a tenth of the argument's size, rounded up. Encoding
n bytes gives 4n/3 to 4n/3 + 3 digits, and decoding n digits at most
3n/4 bytes.

    let encodersCost(args: List<CelValue>): Int {
      if (args.length != 1) { return 1; }
      saturate(1.0 + tenthUp(sizeOf(args[0]))).toInt32Unsafe()
    }

    let encodersEstimate(name: String, args: List<Estimate>): Estimate? {
      if (args.length != 1) { return null; }
      let a = args[0];
      let cost = new CostRange(1.0 + tenthUp(a.minSize), plusCost(1.0, tenthUp(a.maxSize)));
      when (name) {
        "base64.encode" -> new Estimate(
          cost.min, cost.max, ceilFloat(a.minSize * 4.0 / 3.0), plusCost(ceilFloat(a.maxSize * 4.0 / 3.0), 3.0), tString,
        );
        "base64.decode" -> new Estimate(cost.min, cost.max, 0.0, maxOf(1.0, ceilFloat(a.maxSize * 0.75)), tBytes);
        else -> null;
      }
    }

## Tests

Beside the conformance suite's `encoders_ext` cases: padding, line
breaks, and bad input.

    test("base64") {
      assert(run("base64.encode(b'')") == "\"\"");
      assert(run("base64.encode(b'\\xff\\xfe')") == "\"//4=\"");
      assert(run("base64.decode('//4=')") == "b\"\\xff\\xfe\"");
      assert(run("base64.decode('//4')") == "b\"\\xff\\xfe\"");
      assert(run("base64.decode('aGVs\\nbG8=')") == "b\"hello\"");
      assert(run("base64.decode('aGVsbG9=')") == "b\"hello\"");
      assert(run("base64.decode('a*cd')") == "error(illegal base64 data at input byte 1)");
      assert(run("base64.decode('aGVsbG8==')") == "error(illegal base64 data at input byte 7)");
      assert(run("base64.decode('aG=s')") == "error(illegal base64 data at input byte 3)");
      assert(run("base64.decode('é')") == "error(illegal base64 data at input byte 0)");
      assert(run("base64.decode('abcde')") == "error(illegal base64 data at input byte 5)");
      assert(checked("base64.encode('a')") == "1:1: found no matching overload for 'base64.encode' applied to '(string)'");
    }

    test("encoders costs") {
      assert(actualCost("base64.encode(b'hello')") == 2);
      assert(actualCost("base64.decode(s)") == 3);
      assert(estimated("base64.decode(s)") == "2..4");
    }
