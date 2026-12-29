# Timestamps and durations

CEL's two abstract types, named for the protobuf messages they come
from: `google.protobuf.Timestamp`, a moment from 0001-01-01 to
9999-12-31 UTC with nanoseconds, and `google.protobuf.Duration`, a
span of up to about 10,000 years either way, also with nanoseconds
(the language definition's "Overflow"). Both are pure Temper: a
calendar of their own (proleptic Gregorian, as RFC 3339 says), and no
host clock or time-zone library.

A timestamp holds whole `seconds` since 1970-01-01T00:00:00Z, toward
minus infinity, and `nanos` from 0 to 999,999,999 past them, as
`google.protobuf.Timestamp` does; a duration holds `seconds` and
`nanos` with the same sign, as `google.protobuf.Duration` does
(-1.5 s is -1 s and -500,000,000 ns). Hosts make them with those
parts, within range; CEL makes them with `timestamp(text)`,
`timestamp(seconds)`, and `duration(text)`.

    export class CelTimestamp(public seconds: Int64, public nanos: Int) extends CelValue {
      public toString(): String { celText(this) }
    }

    export class CelDuration(public seconds: Int64, public nanos: Int) extends CelValue {
      public toString(): String { celText(this) }
    }

    let timestampTypeName = "google.protobuf.Timestamp";
    let durationTypeName = "google.protobuf.Duration";

    let nanosPerSecond = 1_000_000_000;
    let nanosPerSecond64 = 1_000_000_000i64;
    let secondsPerDay = 86400i64;

The ranges: timestamps from `0001-01-01T00:00:00Z` to
`9999-12-31T23:59:59.999999999Z`, and durations' seconds within
±315,576,000,000 (10,000 years of 365.25 days), nanos within
±999,999,999.

    let minTimestampSeconds = -62135596800i64;
    let maxTimestampSeconds = 253402300799i64;
    let maxDurationSeconds = 315576000000i64;

    let timestampRange(): CelError { new CelError("timestamp out of range") }
    let durationRange(): CelError { new CelError("duration out of range") }

A timestamp from seconds and nanos from 0 up, or a range error.

    let timestampOf(seconds: Int64, nanos: Int): CelValue {
      if (seconds < minTimestampSeconds || seconds > maxTimestampSeconds) { return timestampRange(); }
      new CelTimestamp(seconds, nanos)
    }

A duration from seconds toward minus infinity and nanos from 0 up, as
arithmetic gives them, or a range error.

    let durationOf(seconds: Int64, nanos: Int): CelValue {
      var s = seconds;
      var n = nanos;
      if (s < 0i64 && n > 0) {
        s += 1i64;
        n -= nanosPerSecond;
      }
      if (s > maxDurationSeconds || s < -maxDurationSeconds) { return durationRange(); }
      new CelDuration(s, n)
    }

A duration's seconds toward minus infinity, and its nanos from 0 up.

    let floorSeconds(d: CelDuration): Int64 { if (d.nanos < 0) { d.seconds - 1i64 } else { d.seconds } }
    let floorNanos(d: CelDuration): Int { if (d.nanos < 0) { d.nanos + nanosPerSecond } else { d.nanos } }

Values a host made out of range are range errors before any
arithmetic, so the sums below never overflow.

    let validTimestamp(t: CelTimestamp): Boolean {
      t.seconds >= minTimestampSeconds && t.seconds <= maxTimestampSeconds && t.nanos >= 0 && t.nanos < nanosPerSecond
    }

    let validDuration(d: CelDuration): Boolean {
      d.seconds >= -maxDurationSeconds && d.seconds <= maxDurationSeconds &&
        d.nanos > -nanosPerSecond && d.nanos < nanosPerSecond &&
        (d.seconds >= 0i64 || d.nanos <= 0) && (d.seconds <= 0i64 || d.nanos >= 0)
    }

## Arithmetic

`timestamp ± duration`, `duration + timestamp`, `timestamp - timestamp`,
and `duration ± duration`, each a range error past its type's range.

    let timeArithmetic(name: String, a: CelValue, b: CelValue): CelValue {
      if (a is CelTimestamp && !validTimestamp(a) || b is CelTimestamp && !validTimestamp(b as CelTimestamp orelse panic())) {
        return timestampRange();
      }
      if (a is CelDuration && !validDuration(a) || b is CelDuration && !validDuration(b as CelDuration orelse panic())) {
        return durationRange();
      }
      when (a) {
        is CelTimestamp -> when (b) {
          is CelDuration -> when (name) {
            "_+_" -> shiftTimestamp(a, floorSeconds(b), floorNanos(b));
            "_-_" -> shiftTimestamp(a, -floorSeconds(b) - 1i64, nanosPerSecond - floorNanos(b));
            else -> noOverload(name, [a, b]);
          };
          is CelTimestamp -> if (name == "_-_") {
            sumOf(a.seconds, a.nanos, -b.seconds - 1i64, nanosPerSecond - b.nanos, false)
          } else {
            noOverload(name, [a, b])
          };
          else -> noOverload(name, [a, b]);
        };
        is CelDuration -> when (b) {
          is CelDuration -> when (name) {
            "_+_" -> sumOf(floorSeconds(a), floorNanos(a), floorSeconds(b), floorNanos(b), false);
            "_-_" -> sumOf(floorSeconds(a), floorNanos(a), -floorSeconds(b) - 1i64, nanosPerSecond - floorNanos(b), false);
            else -> noOverload(name, [a, b]);
          };
          is CelTimestamp -> if (name == "_+_") {
            shiftTimestamp(b, floorSeconds(a), floorNanos(a))
          } else {
            noOverload(name, [a, b])
          };
          else -> noOverload(name, [a, b]);
        };
        else -> noOverload(name, [a, b]);
      }
    }

(Subtracting `s` seconds and `n` nanos adds `-s - 1` seconds and
`10^9 - n` nanos, which keeps both parts in their ranges.)

    let shiftTimestamp(t: CelTimestamp, seconds: Int64, nanos: Int): CelValue {
      sumOf(t.seconds, t.nanos, seconds, nanos, true)
    }

    let sumOf(s1: Int64, n1: Int, s2: Int64, n2: Int, isTimestamp: Boolean): CelValue {
      var s = s1 + s2;
      var n = n1 + n2;
      if (n >= nanosPerSecond) {
        s += 1i64;
        n -= nanosPerSecond;
      }
      if (isTimestamp) { timestampOf(s, n) } else { durationOf(s, n) }
    }

    let negateDuration(d: CelDuration): CelValue {
      if (!validDuration(d)) { return durationRange(); }
      new CelDuration(-d.seconds, -d.nanos)
    }

## Comparison

Timestamps and durations each order among themselves: -1, 0, or 1, or
3 for any other pair, as `compare` in
[functions](functions.temper.md#comparison) wants.

    let compareTime(a: CelValue, b: CelValue): Int {
      when (a) {
        is CelTimestamp -> when (b) {
          is CelTimestamp -> compareParts(a.seconds, a.nanos, b.seconds, b.nanos);
          else -> 3;
        };
        is CelDuration -> when (b) {
          is CelDuration -> compareParts(a.seconds, a.nanos, b.seconds, b.nanos);
          else -> 3;
        };
        else -> 3;
      }
    }

Seconds first, then nanos, which works for both kinds, since a
duration's parts share a sign.

    let compareParts(s1: Int64, n1: Int, s2: Int64, n2: Int): Int {
      if (s1 != s2) { return if (s1 < s2) { -1 } else { 1 }; }
      if (n1 < n2) { -1 } else if (n1 > n2) { 1 } else { 0 }
    }

## Conversions

`timestamp(x)` from a timestamp, an `int` of seconds since the epoch,
or RFC 3339 text; `duration(x)` from a duration or Go's duration text.
There's no `duration(int)`: neither the language definition nor cel-go
has one.

    let toTimestamp(a: CelValue): CelValue {
      when (a) {
        is CelTimestamp -> a;
        is CelInt -> timestampOf(a.value, 0);
        is CelString -> parseTimestamp(a.value);
        else -> noOverload("timestamp", [a]);
      }
    }

    let toDuration(a: CelValue): CelValue {
      when (a) {
        is CelDuration -> a;
        is CelString -> parseDuration(a.value);
        else -> noOverload("duration", [a]);
      }
    }

`int(timestamp)` is its seconds since the epoch, toward minus
infinity, and `int(duration)` its nanoseconds, as in cel-go, a range
error past `int`'s (about 292 years).

    let timestampToInt(t: CelTimestamp): CelValue { new CelInt(t.seconds) }

    let durationToInt(d: CelDuration): CelValue {
      let scaled = multiplyInt(d.seconds, nanosPerSecond64);
      if (scaled is CelInt) {
        let total = addInt(scaled.value, d.nanos.toInt64());
        if (total is CelInt) { return total; }
      }
      rangeError("int")
    }

### RFC 3339

Text as RFC 3339 writes a moment, as cel-go reads it:
`2009-02-13T23:31:30Z`, with `T` and `Z` in either case, a fraction of
a second of any length (past nanoseconds ignored), and `Z` or an
offset, `+01:00`. No leap seconds, and no spaces.

    let parseTimestamp(text: String): CelValue {
      let bad = new CelError("invalid RFC 3339 timestamp: '${text}'");
      let c = codePoints(text);
      if (c.length < 20) { return bad; }
      let year = digitsAt(c, 0, 4);
      let month = digitsAt(c, 5, 2);
      let day = digitsAt(c, 8, 2);
      let hour = digitsAt(c, 11, 2);
      let minute = digitsAt(c, 14, 2);
      let second = digitsAt(c, 17, 2);
      if (c[4] != char'-' || c[7] != char'-' || c[13] != char':' || c[16] != char':' || !isLetter(c[10], char't')) {
        return bad;
      }
      if (year < 0 || month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month) ||
          hour < 0 || hour > 23 || minute < 0 || minute > 59 || second < 0 || second > 59) {
        return bad;
      }
      var i = 19;
      var nanos = 0;
      if (c[i] == char'.') {
        i += 1;
        var count = 0;
        while (i < c.length && isDigit(c[i])) {
          if (count < 9) { nanos = nanos * 10 + c[i] - char'0'; }
          count += 1;
          i += 1;
        }
        if (count == 0) { return bad; }
        while (count < 9) {
          nanos *= 10;
          count += 1;
        }
      }
      var offset = 0i64;
      let rest = c.length - i;
      if (rest == 1 && isLetter(c[i], char'z')) {
        offset = 0i64;
      } else if (rest == 6 && (c[i] == char'+' || c[i] == char'-') && c[i + 3] == char':') {
        let hours = digitsAt(c, i + 1, 2);
        let minutes = digitsAt(c, i + 4, 2);
        if (hours < 0 || hours > 23 || minutes < 0 || minutes > 59) { return bad; }
        offset = (hours * 3600 + minutes * 60).toInt64();
        if (c[i] == char'-') { offset = -offset; }
      } else {
        return bad;
      }
      let days = daysFromCivil(year, month, day).toInt64();
      let seconds = days * secondsPerDay + (hour * 3600 + minute * 60 + second).toInt64() - offset;
      timestampOf(seconds, nanos)
    }

    let isLetter(c: Int, lower: Int): Boolean { c == lower || c == lower - 32 }

The number in `n` decimal digits at `start`, or -1 (also for more than 6 digits).

    let digitsAt(c: List<Int>, start: Int, n: Int): Int {
      if (n > 6) { return -1; }
      var v = 0;
      for (var i = start; i < start + n; i += 1) {
        if (i >= c.length || !isDigit(c[i])) { return -1; }
        v = v * 10 + c[i] - char'0';
      }
      v
    }

A timestamp as RFC 3339 in UTC, with as many digits of fraction as it
needs, as Go's `RFC3339Nano` writes it: `2009-02-13T23:31:30.5Z`.

    let timestampText(t: CelTimestamp): String {
      let f = fieldsOf(t, 0i64);
      let out = new StringBuilder();
      pad(out, f.year, 4);
      out.append("-");
      pad(out, f.month, 2);
      out.append("-");
      pad(out, f.day, 2);
      out.append("T");
      pad(out, f.hour, 2);
      out.append(":");
      pad(out, f.minute, 2);
      out.append(":");
      pad(out, f.second, 2);
      fraction(out, t.nanos);
      out.append("Z");
      out.toString()
    }

    let pad(out: StringBuilder, n: Int, width: Int): Void {
      let digits = n.toString();
      for (var i = digits.countBetween(String.begin, digits.end); i < width; i += 1) { out.append("0"); }
      out.append(digits);
    }

Nanos from 1 up as a fraction, `.5` or `.000000001`, without
trailing zeros; nothing for none.

    let fraction(out: StringBuilder, nanos: Int): Void {
      if (nanos == 0) { return; }
      var n = nanos;
      var width = 9;
      while (n % 10 == 0) {
        n = n / 10;
        width -= 1;
      }
      out.append(".");
      pad(out, n, width);
    }

### Go durations

Text as Go's `time.ParseDuration` reads it, which cel-go uses: a sign,
then one or more numbers, each with a unit (`h`, `m`, `s`, `ms`, `us`,
`µs`, or `μs`, `ns`) and maybe a fraction (`1.5h`, `.5s`, `1.s`); `0`
alone needs none. Unlike Go, which multiplies a fraction by its unit
in floating point, the fraction here is exact, cut to whole
nanoseconds.

    let parseDuration(text: String): CelValue {
      let bad = new CelError("invalid duration: '${text}'");
      let c = codePoints(text);
      var i = 0;
      var negative = false;
      if (i < c.length && (c[i] == char'-' || c[i] == char'+')) {
        negative = c[i] == char'-';
        i += 1;
      }
      if (c.length - i == 1 && c[i] == char'0') { return new CelDuration(0i64, 0); }
      if (i == c.length) { return bad; }
      var seconds = 0i64;
      var nanos = 0i64;
      while (i < c.length) {
        var whole = 0i64;
        var digits = 0;
        while (i < c.length && isDigit(c[i])) {
          // Past 10^13 seconds would be out of range in any unit.
          if (whole < 10_000_000_000_000_000i64) { whole = whole * 10i64 + (c[i] - char'0').toInt64(); }
          digits += 1;
          i += 1;
        }
        let fractionDigits = new ListBuilder<Int>();
        if (i < c.length && c[i] == char'.') {
          i += 1;
          while (i < c.length && isDigit(c[i])) {
            fractionDigits.add(c[i] - char'0');
            i += 1;
          }
        }
        if (digits == 0 && fractionDigits.isEmpty) { return bad; }
        let unitStart = i;
        while (i < c.length && !isDigit(c[i]) && c[i] != char'.') { i += 1; }
        let unit = unitNanos(c.slice(unitStart, i));
        if (unit == 0i64) { return bad; }
        if (unit >= nanosPerSecond64) {
          let perUnit = unit / nanosPerSecond64 orelse panic();
          if (whole > 10_000_000_000_000i64) { return durationRange(); }
          seconds += whole * perUnit;
        } else {
          let perSecond = nanosPerSecond64 / unit orelse panic();
          seconds += whole / perSecond orelse panic();
          nanos += (whole % perSecond orelse panic()) * unit;
        }
        // The fraction times the unit, cut to whole nanos, by Horner's rule
        // from the last digit: each step's cut loses nothing the next needs.
        var part = 0i64;
        for (var k = fractionDigits.length - 1; k >= 0; k -= 1) {
          part = (fractionDigits[k].toInt64() * unit + part) / 10i64 orelse panic();
        }
        seconds += part / nanosPerSecond64 orelse panic();
        nanos += part % nanosPerSecond64 orelse panic();
        seconds += nanos / nanosPerSecond64 orelse panic();
        nanos = nanos % nanosPerSecond64 orelse panic();
        if (seconds > 10_000_000_000_000i64) { return durationRange(); }
      }
      let n = nanos.toInt32() orelse panic();
      if (!negative) { return durationOf(seconds, n); }
      if (n == 0) { durationOf(-seconds, 0) } else { durationOf(-seconds - 1i64, nanosPerSecond - n) }
    }

A unit's length in nanos, or 0 for none.

    let unitNanos(unit: List<Int>): Int64 {
      let n = unit.length;
      if (n == 1) {
        return when (unit[0]) {
          char'h' -> 3_600_000_000_000i64;
          char'm' -> 60_000_000_000i64;
          char's' -> nanosPerSecond64;
          else -> 0i64;
        };
      }
      if (n == 2 && unit[1] == char's') {
        return when (unit[0]) {
          char'm' -> 1_000_000i64;
          char'u', 0xB5, 0x3BC -> 1_000i64;
          char'n' -> 1i64;
          else -> 0i64;
        };
      }
      0i64
    }

A duration as seconds, with as many digits of fraction as it needs,
and `s`: `3723.5s`, `-0.000000001s`, `0s`. (cel-go writes the
seconds as a double, so it rounds where this doesn't.)

    let durationText(d: CelDuration): String {
      let out = new StringBuilder();
      if (d.seconds < 0i64 || d.nanos < 0) { out.append("-"); }
      let s = if (d.seconds < 0i64) { -d.seconds } else { d.seconds };
      out.append(s.toString());
      fraction(out, if (d.nanos < 0) { -d.nanos } else { d.nanos });
      out.append("s");
      out.toString()
    }

## Calendar

Days since 1970-01-01 in the proleptic Gregorian calendar, and back,
by Howard Hinnant's algorithms (`days_from_civil` and
`civil_from_days`, public domain), which count in 400-year eras.

    let daysFromCivil(year: Int, month: Int, day: Int): Int {
      let y = if (month <= 2) { year - 1 } else { year };
      let era = floorDivide(y, 400);
      let yearOfEra = y - era * 400;
      let shiftedMonth = if (month > 2) { month - 3 } else { month + 9 };
      let dayOfYear = (153 * shiftedMonth + 2) / 5 + day - 1;
      let dayOfEra = yearOfEra * 365 + yearOfEra / 4 - yearOfEra / 100 + dayOfYear;
      era * 146097 + dayOfEra - 719468
    }

    let floorDivide(a: Int, b: Int): Int {
      let q = a / b orelse panic();
      if (q * b > a) { q - 1 } else { q }
    }

    let isLeapYear(year: Int): Boolean {
      year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
    }

    let monthDays = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

    let daysInMonth(year: Int, month: Int): Int {
      if (month == 2 && isLeapYear(year)) { 29 } else { monthDays[month - 1] }
    }

A moment's fields, in a time zone `offset` seconds east of UTC.

    class TimeFields(
      public year: Int,
      public month: Int,
      public day: Int,
      public dayOfYear: Int,
      public dayOfWeek: Int,
      public hour: Int,
      public minute: Int,
      public second: Int,
    ) {}

    let fieldsOf(t: CelTimestamp, offset: Int64): TimeFields {
      let local = t.seconds + offset;
      var days = local / secondsPerDay orelse panic();
      if (days * secondsPerDay > local) { days -= 1i64; }
      let secondOfDay = (local - days * secondsPerDay).toInt32() orelse panic();
      let z = (days.toInt32() orelse panic()) + 719468;
      let era = floorDivide(z, 146097);
      let dayOfEra = z - era * 146097;
      let yearOfEra = (dayOfEra - dayOfEra / 1460 + dayOfEra / 36524 - dayOfEra / 146096) / 365;
      let dayOfShiftedYear = dayOfEra - (365 * yearOfEra + yearOfEra / 4 - yearOfEra / 100);
      let shiftedMonth = (5 * dayOfShiftedYear + 2) / 153;
      let day = dayOfShiftedYear - (153 * shiftedMonth + 2) / 5 + 1;
      let month = if (shiftedMonth < 10) { shiftedMonth + 3 } else { shiftedMonth - 9 };
      let year = if (month <= 2) { yearOfEra + era * 400 + 1 } else { yearOfEra + era * 400 };
      let dayNumber = days.toInt32() orelse panic();
      new TimeFields(
        year, month, day,
        dayNumber - daysFromCivil(year, 1, 1),
        // 1970-01-01 was a Thursday.
        (dayNumber % 7 + 11) % 7,
        secondOfDay / 3600, secondOfDay / 60 % 60, secondOfDay % 60,
      )
    }

## Accessors

A timestamp's parts, in UTC or in the time zone `zone`: the year,
the month from 0, the day of the year from 0, the day of the month
from 0 (`getDayOfMonth`) or 1 (`getDate`), the day of the week from 0
for Sunday, the hours, minutes, seconds, and milliseconds. A
duration's hours, minutes, and seconds are the whole of it in those
units, toward zero, and its milliseconds only the part under a
second, as the language definition says; with `celGoCompatible`,
all of it in milliseconds, as cel-go gives it.

    let timePart(code: Int, name: String, args: List<CelValue>): CelValue {
      let a = args[0];
      let zoned = args.length > 1;
      when (a) {
        is CelTimestamp -> do {
          var offset = 0i64;
          if (zoned) {
            let zone = args[1];
            if (!(zone is CelString)) { return noOverload(name, args); }
            let found = zoneOffset((zone as CelString orelse panic()).value);
            if (!(found is CelInt)) { return found; }
            offset = (found as CelInt orelse panic()).value;
          }
          if (!validTimestamp(a)) { return timestampRange(); }
          let f = fieldsOf(a, offset);
          let part = when (code) {
            fnGetFullYear -> f.year;
            fnGetMonth -> f.month - 1;
            fnGetDayOfYear -> f.dayOfYear;
            fnGetDayOfMonth -> f.day - 1;
            fnGetDate -> f.day;
            fnGetDayOfWeek -> f.dayOfWeek;
            fnGetHours -> f.hour;
            fnGetMinutes -> f.minute;
            fnGetSeconds -> f.second;
            else -> a.nanos / 1_000_000;
          };
          new CelInt(part.toInt64())
        }
        is CelDuration -> do {
          if (zoned) { return noOverload(name, args); }
          when (code) {
            fnGetHours -> new CelInt(a.seconds / 3600i64 orelse panic());
            fnGetMinutes -> new CelInt(a.seconds / 60i64 orelse panic());
            fnGetSeconds -> new CelInt(a.seconds);
            fnGetMilliseconds -> new CelInt((a.nanos / 1_000_000).toInt64());
            fnGetMillisecondsCelGo -> new CelInt(a.seconds * 1000i64 + (a.nanos / 1_000_000).toInt64());
            else -> noOverload(name, args);
          }
        }
        else -> noOverload(name, args);
      }
    }

### Time zones

`UTC`, or a fixed offset, `+05:30`, `-02:00`, or unsigned and east,
`02:00`, as cel-go reads them: hours to 23 either way, and minutes to
59, which `-` makes west too (`-00:30` is half an hour west). A
`CelInt` of seconds east of UTC, or an error.

IANA names (`America/New_York`) need the time-zone database's rules
for every year, which Celvet doesn't have yet in pure Temper (see
[the plan](../docs/plan.md#open-questions), question 3), so they're
an error, not a guess.

    let zoneOffset(zone: String): CelValue {
      if (zone == "UTC") { return new CelInt(0i64); }
      let c = codePoints(zone);
      var colon = -1;
      for (var i = 0; i < c.length; i += 1) {
        if (c[i] == char':') {
          colon = i;
          break;
        }
      }
      if (colon < 0) {
        return new CelError("unsupported time zone '${zone}': Celvet has only UTC and offsets such as '+01:00' yet");
      }
      let bad = new CelError("invalid time zone offset '${zone}'");
      let west = c[0] == char'-';
      let start = if (west || c[0] == char'+') { 1 } else { 0 };
      let hours = digitsAt(c, start, colon - start);
      let minutes = digitsAt(c, colon + 1, c.length - colon - 1);
      if (colon == start || colon == c.length - 1 || hours < 0 || hours > 23 || minutes < 0 || minutes > 59) {
        return bad;
      }
      let seconds = (hours * 3600 + minutes * 60).toInt64();
      new CelInt(if (west) { -seconds } else { seconds })
    }

## Tests

    test("timestamps from text and back") {
      assert(run("timestamp('2009-02-13T23:31:30Z')") == "timestamp(\"2009-02-13T23:31:30Z\")");
      assert(run("int(timestamp('2009-02-13T23:31:30Z'))") == "1234567890");
      assert(run("string(timestamp('2009-02-13T23:31:30.5Z'))") == "\"2009-02-13T23:31:30.5Z\"");
      assert(run("string(timestamp('2009-02-13t23:31:30.000000001z'))") == "\"2009-02-13T23:31:30.000000001Z\"");
      assert(run("string(timestamp('2009-02-14T01:31:30+02:00'))") == "\"2009-02-13T23:31:30Z\"");
      assert(run("string(timestamp('2009-02-13T20:01:30-03:30'))") == "\"2009-02-13T23:31:30Z\"");
      assert(run("string(timestamp('1969-12-31T23:59:59.999Z'))") == "\"1969-12-31T23:59:59.999Z\"");
      assert(run("int(timestamp('1969-12-31T23:59:59.999Z'))") == "-1");
      assert(run("string(timestamp('0001-01-01T00:00:00Z'))") == "\"0001-01-01T00:00:00Z\"");
      assert(run("string(timestamp('2024-02-29T00:00:00Z'))") == "\"2024-02-29T00:00:00Z\"");
      assert(run("timestamp(0)") == "timestamp(\"1970-01-01T00:00:00Z\")");
      assert(run("timestamp(-62135596800) == timestamp('0001-01-01T00:00:00Z')") == "true");
      assert(run("timestamp(timestamp(5)) == timestamp(5)") == "true");
      assert(run("type(timestamp(0)) == google.protobuf.Timestamp") == "true");
      assert(run("type(timestamp(0))") == "google.protobuf.Timestamp");
    }

Text that isn't RFC 3339, or a time out of range (years 1 to 9999),
is an error.

    test("bad timestamps") {
      assert(isError("timestamp('2009-02-13')"));
      assert(isError("timestamp('2009-02-13T23:31:30')"));
      assert(isError("timestamp('2009-02-13 23:31:30Z')"));
      assert(isError("timestamp('2009-02-30T00:00:00Z')"));
      assert(isError("timestamp('2023-02-29T00:00:00Z')"));
      assert(isError("timestamp('2009-13-01T00:00:00Z')"));
      assert(isError("timestamp('2009-02-13T24:00:00Z')"));
      assert(isError("timestamp('2009-02-13T23:60:00Z')"));
      assert(isError("timestamp('2009-02-13T23:31:60Z')"));
      assert(isError("timestamp('2009-02-13T23:31:30.Z')"));
      assert(isError("timestamp('2009-02-13T23:31:30+2:00')"));
      assert(isError("timestamp('2009-02-13T23:31:30+24:00')"));
      assert(isError("timestamp('2009-02-13T1/:31:30Z')"));
      assert(isError("timestamp('2009-02-13T23:31:30+1/:00')"));
      assert(isError("timestamp(' 2009-02-13T23:31:30Z')"));
      assert(isError("timestamp('0000-12-31T23:59:59Z')"));
      assert(isError("timestamp('0001-01-01T00:00:00+00:01')"));
      assert(isError("timestamp('9999-12-31T23:59:59-00:01')"));
      assert(isError("timestamp(253402300800)"));
      assert(isError("timestamp(1.0)"));
    }

Durations are written as Go writes them: a sign, then numbers, each
with a unit (`h`, `m`, `s`, `ms`, `us` or `µs`, `ns`), maybe with a
fraction; `0` alone needs no unit. As text, a duration is its seconds
with what fraction it needs.

    test("durations from text and back") {
      assert(run("duration('1h2m3.5s')") == "duration(\"3723.5s\")");
      assert(run("string(duration('1m1ms'))") == "\"60.001s\"");
      assert(run("string(duration('0'))") == "\"0s\"");
      assert(run("string(duration('-1.5h'))") == "\"-5400s\"");
      assert(run("string(duration('+1us'))") == "\"0.000001s\"");
      assert(run("string(duration('1\u{B5}s1\u{3BC}s'))") == "\"0.000002s\"");
      assert(run("string(duration('-1ns'))") == "\"-0.000000001s\"");
      assert(run("string(duration('.5s1.ms'))") == "\"0.501s\"");
      assert(run("string(duration('0.000000001h'))") == "\"0.0000036s\"");
      assert(run("string(duration('1.0000000001s'))") == "\"1s\"");
      assert(run("string(duration('315576000000s999999999ns'))") == "\"315576000000.999999999s\"");
      assert(run("int(duration('1.5s'))") == "1500000000");
      assert(run("int(duration('-1ns'))") == "-1");
      assert(isError("int(duration('9223372037s'))"));
      assert(run("duration(duration('2s')) == duration('2000ms')") == "true");
      assert(run("type(duration('1s')) == google.protobuf.Duration") == "true");
    }

    test("bad durations") {
      assert(isError("duration('')"));
      assert(isError("duration('1')"));
      assert(isError("duration('1d')"));
      assert(isError("duration('s')"));
      assert(isError("duration('.s')"));
      assert(isError("duration('1h 2m')"));
      assert(isError("duration('--1s')"));
      assert(isError("duration('315576000001s')"));
      assert(isError("duration('99999999999999999999s')"));
      assert(isError("duration('9223372036854775807h')"));
      assert(isError("duration(1)"));
    }

    test("time arithmetic") {
      assert(run("timestamp('2009-02-13T23:00:00Z') + duration('1h30m')") == "timestamp(\"2009-02-14T00:30:00Z\")");
      assert(run("duration('1ns') + timestamp(0)") == "timestamp(\"1970-01-01T00:00:00.000000001Z\")");
      assert(run("timestamp(0) - duration('1ns')") == "timestamp(\"1969-12-31T23:59:59.999999999Z\")");
      assert(run("timestamp(1) - timestamp(0)") == "duration(\"1s\")");
      assert(run("timestamp(0) - timestamp('1970-01-01T00:00:01.25Z')") == "duration(\"-1.25s\")");
      assert(run("duration('1.5s') + duration('-2s')") == "duration(\"-0.5s\")");
      assert(run("duration('1s') - duration('1.000000001s')") == "duration(\"-0.000000001s\")");
      assert(run("-duration('1.5s')") == "duration(\"-1.5s\")");
      assert(run("-duration('-0.25s')") == "duration(\"0.25s\")");
      assert(run("-duration('0')") == "duration(\"0s\")");
      assert(isError("timestamp('9999-12-31T23:59:59Z') + duration('1s')"));
      assert(isError("duration('315576000000s') + duration('1s')"));
      assert(isError("-duration('1s') + 1"));
      assert(isError("timestamp(0) + timestamp(0)"));
      assert(isError("duration('1s') - timestamp(0)"));
      assert(isError("duration('1s') * 2"));
    }

    test("time comparisons") {
      assert(run("timestamp(0) < timestamp('1970-01-01T00:00:00.000000001Z')") == "true");
      assert(run("timestamp(1) >= timestamp(1) && timestamp(1) <= timestamp(1)") == "true");
      assert(run("timestamp(-1) > timestamp(0)") == "false");
      assert(run("duration('-1ns') < duration('0') && duration('1m') > duration('59s')") == "true");
      assert(run("duration('1h') == duration('60m') && duration('1h') != duration('61m')") == "true");
      assert(run("timestamp(0) == duration('0')") == "false");
      assert(run("[timestamp(0)] == [timestamp(0)] && duration('1s') in [duration('1000ms')]") == "true");
      assert(isError("timestamp(0) < duration('0')"));
      assert(isError("timestamp(0) < 0"));
      assert(isError("{timestamp(0): 1}"));
    }

The parts of a timestamp, in UTC or in a time zone: months, days of
the month and of the year, and days of the week (Sunday first) count
from 0, `getDate` from 1.

    test("timestamp parts") {
      let t = "timestamp('2009-02-13T23:31:30.123456789Z')";
      assert(run("[${t}.getFullYear(), ${t}.getMonth(), ${t}.getDayOfYear(), ${t}.getDayOfMonth(), ${t}.getDate()]") == "[2009, 1, 43, 12, 13]");
      assert(run("[${t}.getDayOfWeek(), ${t}.getHours(), ${t}.getMinutes(), ${t}.getSeconds(), ${t}.getMilliseconds()]") == "[5, 23, 31, 30, 123]");
      assert(run("timestamp('2024-12-31T12:00:00Z').getDayOfYear()") == "365");
      assert(run("timestamp('0001-01-01T00:00:00Z').getDayOfWeek()") == "1");
      assert(run("timestamp('1969-12-31T23:59:59.999Z').getMilliseconds()") == "999");
      assert(run("timestamp('1969-12-31T23:59:59Z').getFullYear()") == "1969");
      assert(run("timestamp('9999-12-31T23:59:59Z').getDayOfWeek()") == "5");
    }

A time zone is `UTC` or a fixed offset, `+05:30`, `-02:00`, or
`02:00` (east). Names from the IANA database, such as
`America/New_York`, are an error for now.

    test("time zones") {
      let t = "timestamp('2009-02-13T23:31:30Z')";
      assert(run("${t}.getHours('+02:00')") == "1");
      assert(run("${t}.getHours('02:00')") == "1");
      assert(run("${t}.getDate('+02:00')") == "14");
      assert(run("${t}.getMinutes('-02:30')") == "1");
      assert(run("${t}.getHours('-02:30')") == "21");
      assert(run("${t}.getMinutes('-00:30')") == "1");
      assert(run("${t}.getFullYear('UTC')") == "2009");
      assert(run("timestamp('2009-12-31T23:00:00Z').getFullYear('+01:00')") == "2010");
      assert(run("timestamp('2009-01-01T00:00:00Z').getDayOfYear('-00:01')") == "365");
      assert(run("${t}.getSeconds('-00:00')") == "30");
      assert(isError("${t}.getHours('+24:00')"));
      assert(isError("${t}.getHours('+02:60')"));
      assert(isError("${t}.getHours('0200')"));
      assert(isError("${t}.getHours('+1/:00')"));
      assert(isError("${t}.getHours('America/New_York')"));
      assert(isError("${t}.getHours(1)"));
    }

A duration's hours, minutes, and seconds are the whole duration in
those units, toward zero; its milliseconds are only the part under a
second.

    test("duration parts") {
      assert(run("duration('10000s').getHours()") == "2");
      assert(run("duration('-3730s').getMinutes()") == "-62");
      assert(run("duration('3730.9s').getSeconds()") == "3730");
      assert(run("duration('123.321456789s').getMilliseconds()") == "321");
      assert(run("duration('-1.5s').getMilliseconds()") == "-500");
      assert(isError("duration('1s').getDate()"));
    }

With [`celGoCompatible`](eval.temper.md#cel-go-compatibility), or
Kubernetes' environment, a duration's milliseconds are all of it, as
cel-go gives them, checked or not; a timestamp's are the same either
way.

    test("cel-go's duration milliseconds") {
      let envs: List<CelEnv> = [
        { celGoCompatible: true }, { celGoCompatible: true, declarations: new CelDeclarations([]) },
        extensionsEnv(["kubernetes"]), extensionsEnv(["kubernetes"], new CelDeclarations([])),
      ];
      for (let env of envs) {
        assert(runIn("duration('123.321456789s').getMilliseconds()", env) == "123321");
        assert(runIn("duration('-1.5s').getMilliseconds()", env) == "-1500");
        assert(runIn("timestamp('2009-02-13T23:31:30.123Z').getMilliseconds()", env) == "123");
        assert(runIn("duration('1.5s').getSeconds()", env) == "1");
      }
      assert(runIn("duration('1.5s').getMilliseconds()", extensionsEnv(["kubernetes.lists"])) == "500");
    }

The checker knows them all.

    test("time types") {
      assert(checked("timestamp('2009-02-13T23:31:30Z') - duration('1h')") == "google.protobuf.Timestamp");
      assert(checked("timestamp(1) - timestamp(0)") == "google.protobuf.Duration");
      assert(checked("timestamp(0).getHours('UTC') + duration('1s').getSeconds()") == "int");
      assert(checked("string(duration('1s')) + string(timestamp(0))") == "string");
      assert(checked("timestamp(0) < timestamp(1) && -duration('1s') < duration('0')") == "bool");
      assert(checked("type(timestamp(0)) == google.protobuf.Timestamp") == "bool");
      assert(checked("timestamp(0) + timestamp(0)").indexOf("found no matching overload for '_+_'") is StringIndex);
      assert(checked("duration('1s').getDate()").indexOf("found no matching overload for 'getDate'") is StringIndex);
    }

Each call costs 1, as in cel-go.

    test("time costs") {
      assert(actualCost("timestamp('2009-02-13T23:31:30Z') + duration('1h') > timestamp(0)") == 5);
      assert(actualCost("timestamp(0).getHours('+01:00')") == 2);
      assert(actualCost("timestamp(0) == timestamp(1)") == 3);
      assert(estimated("timestamp('2009-02-13T23:31:30Z') + duration('1h') > timestamp(0)") == "5..5");
      assert(estimated("timestamp(0) == timestamp(1) && duration('1s').getSeconds() == 1") == "3..6");
    }
