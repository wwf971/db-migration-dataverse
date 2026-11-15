// What T-SQL means, for the steps of batch.js: an expression of the statement is written there with
// these functions, so that it answers what SQL Server answered.
//
//   NULL         is null (undefined is taken for it). A function or an operator given NULL answers
//                NULL; a comparison with NULL is neither true nor false (null), and WHERE keeps a row
//                only when its test is true.
//   values       are what dataverse.js makes of what the Web API answers, by the type of each column
//                (read once per table from the metadata):
//                  text                     a string
//                  a whole number           a number with no fraction (int, bigint, a choice)
//                  decimal, money           a Decimal: exact, with its scale, as SQL Server holds it
//                  float                    a number (one holding a whole value is taken as whole)
//                  yes/no                   a boolean
//                  date and time            a Date whose UTC fields hold the date and time as the
//                                           database holds them (in UTC); GETDATE() holds the time of
//                                           its zone the same way
//                  uniqueidentifier         a Guid
//   text         is compared as the usual collations of Dataverse do: the case of letters does not
//                matter, and neither do spaces at the end (Sql.textCompare, to change it).
//
// One function per function of T-SQL that tsql2javascript has a rule for (the name of tsql_function.py,
// its first letter small). Written once for every batch it makes: what is particular to this batch
// is in batch.js. Nothing here needs Node.js: it runs wherever JavaScript does.

// ---------- the values that are not of JavaScript

const SCALE_MAX = 28;
const DIGIT_MAX = 29;
const TEN = 10n;
const pow10 = (count) => TEN ** BigInt(count);

/** A decimal of T-SQL (decimal, numeric, money): a whole number and how many of its digits are after the point. */
export class Decimal {
  constructor(mantissa, scale = 0) {
    this.mantissa = BigInt(mantissa);
    this.scale = scale;
  }

  static of(value) {
    if (value instanceof Decimal) return value;
    if (typeof value === 'bigint') return new Decimal(value, 0);
    if (typeof value === 'boolean') return new Decimal(value ? 1n : 0n, 0);
    if (typeof value === 'number') {
      if (!Number.isFinite(value)) throw new Error(`Arithmetic overflow error converting ${value} to data type numeric.`);
      return Number.isSafeInteger(value) ? new Decimal(BigInt(value), 0) : Decimal.parse(String(value));
    }
    return Decimal.parse(String(value));
  }

  static parse(text) {
    const found = /^([+-]?)(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(String(text).trim());
    if (!found || (found[2] === '' && (found[3] ?? '') === '')) throw new Error(`Error converting data type varchar to numeric: '${text}'.`);
    const [, sign, whole, fraction = '', exponent = '0'] = found;
    let mantissa = BigInt((whole + fraction) || '0');
    let scale = fraction.length - Number(exponent);
    if (scale < 0) {
      mantissa *= pow10(-scale);
      scale = 0;
    }
    return new Decimal(sign === '-' ? -mantissa : mantissa, scale).fit();
  }

  // no more than 28 digits after the point, and 29 in all: rounded, halves away from zero
  fit() {
    let out = this;
    if (out.scale > SCALE_MAX) out = out.round(SCALE_MAX);
    while (out.scale > 0 && digitCount(out.mantissa) > DIGIT_MAX) out = out.round(out.scale - 1);
    return out;
  }

  rescale(scale) {
    return scale >= this.scale ? new Decimal(this.mantissa * pow10(scale - this.scale), scale) : this.round(scale);
  }

  /** ROUND(value, digits) of a decimal: halves away from zero; a scale already smaller stays. */
  round(digits) {
    if (digits >= this.scale) return this;
    const unit = pow10(this.scale - digits);
    return new Decimal(divRound(this.mantissa, unit), digits);
  }

  floor() {
    const unit = pow10(this.scale);
    const quotient = this.mantissa / unit;
    return new Decimal(this.mantissa < 0n && quotient * unit !== this.mantissa ? quotient - 1n : quotient, 0);
  }

  ceiling() {
    const unit = pow10(this.scale);
    const quotient = this.mantissa / unit;
    return new Decimal(this.mantissa > 0n && quotient * unit !== this.mantissa ? quotient + 1n : quotient, 0);
  }

  neg() { return new Decimal(-this.mantissa, this.scale); }
  abs() { return this.mantissa < 0n ? this.neg() : this; }
  isZero() { return this.mantissa === 0n; }

  plus(other) {
    const scale = Math.max(this.scale, other.scale);
    return new Decimal(this.rescale(scale).mantissa + other.rescale(scale).mantissa, scale).fit();
  }

  minus(other) { return this.plus(other.neg()); }

  times(other) {
    return new Decimal(this.mantissa * other.mantissa, this.scale + other.scale).fit();
  }

  // As .NET divides decimals: the scale of the two first, more digits only while there is a remainder
  dividedBy(other) {
    if (other.isZero()) throw new Error('Divide by zero error encountered.');
    let scale = Math.max(this.scale - other.scale, 0);
    let numerator = this.mantissa * pow10(scale - this.scale + other.scale);
    const denominator = other.mantissa;
    while (numerator % denominator !== 0n && scale < SCALE_MAX && digitCount(numerator / denominator) < DIGIT_MAX) {
      numerator *= TEN;
      scale += 1;
    }
    return new Decimal(divRound(numerator, denominator), scale).fit();
  }

  // the remainder has the sign of the number divided
  mod(other) {
    if (other.isZero()) throw new Error('Divide by zero error encountered.');
    const scale = Math.max(this.scale, other.scale);
    return new Decimal(this.rescale(scale).mantissa % other.rescale(scale).mantissa, scale);
  }

  compare(other) {
    const scale = Math.max(this.scale, other.scale);
    const a = this.rescale(scale).mantissa;
    const b = other.rescale(scale).mantissa;
    return a < b ? -1 : a > b ? 1 : 0;
  }

  isWhole() { return this.mantissa % pow10(this.scale) === 0n; }
  toNumber() { return Number(this.toString()); }

  /** As SQL Server writes it: every digit of its scale. */
  toString() {
    const sign = this.mantissa < 0n ? '-' : '';
    const digits = (this.mantissa < 0n ? -this.mantissa : this.mantissa).toString().padStart(this.scale + 1, '0');
    return this.scale === 0 ? sign + digits : `${sign}${digits.slice(0, -this.scale)}.${digits.slice(-this.scale)}`;
  }

  /** Without the zeros at the end: 1.50 and 1.5 are one value. */
  toShortString() {
    const text = this.toString();
    return text.includes('.') ? text.replace(/0+$/, '').replace(/\.$/, '') : text;
  }
}

const digitCount = (value) => (value < 0n ? -value : value).toString().length;
// a / b, rounded halves away from zero
function divRound(a, b) {
  const quotient = a / b;
  const rest = a % b;
  if (rest === 0n) return quotient;
  const twice = (rest < 0n ? -rest : rest) * 2n;
  const limit = b < 0n ? -b : b;
  if (twice < limit) return quotient;
  return (a < 0n) !== (b < 0n) ? quotient - 1n : quotient + 1n;
}

/** A uniqueidentifier. Written in capitals, as SQL Server writes it; compared by its digits. */
export class Guid {
  constructor(text) {
    const found = /^[{(]?([0-9a-f]{8})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{12})[)}]?$/i.exec(String(text).trim());
    if (!found) throw new Error(`Conversion failed when converting from a character string to uniqueidentifier: '${text}'.`);
    this.text = found.slice(1).join('-').toLowerCase();
  }

  compareTo(other) { return this.text < other.text ? -1 : this.text > other.text ? 1 : 0; }
  toString() { return this.text.toUpperCase(); }
}

// ---------- what can be set

const MONTH = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTH_LONG = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const DAY_LONG = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
const DAY_MS = 86400000;

let statementTimeUtc = null;
const ordinalCollator = new Intl.Collator('en', { sensitivity: 'variant' });

export const Sql = {
  /** The zone of GETDATE(): the clock of the SQL Server the statement ran on, as an IANA name (Asia/Tokyo). The zone of this machine when null (the setting GetDateTimeZone). */
  timeZone: null,

  /** How texts are compared: 'ignoreCase', as Dataverse is installed, or 'ordinal'. */
  textCompare: 'ignoreCase',

  // ---------- the values of the statement

  /** A number written with a point in the T-SQL: a decimal. */
  decimal(text) { return Decimal.parse(text); },

  // ---------- true, false, unknown

  /** WHERE, ON, HAVING, WHEN: only what is true passes; unknown (a comparison with NULL) does not. */
  isTrue(value) { return value === true; },

  and(...list) {
    let isUnknown = false;
    for (const one of list) {
      if (one === false) return false;
      if (one == null) isUnknown = true;
    }
    return isUnknown ? null : true;
  },

  or(...list) {
    let isUnknown = false;
    for (const one of list) {
      if (one === true) return true;
      if (one == null) isUnknown = true;
    }
    return isUnknown ? null : false;
  },

  not(value) { return value == null ? null : !value; },
  isNull(value) { return value == null; },
  isNotNull(value) { return value != null; },

  // ---------- comparison

  eq(a, b) { const c = Sql.compare(a, b); return c === null ? null : c === 0; },
  ne(a, b) { const c = Sql.compare(a, b); return c === null ? null : c !== 0; },
  lt(a, b) { const c = Sql.compare(a, b); return c === null ? null : c < 0; },
  le(a, b) { const c = Sql.compare(a, b); return c === null ? null : c <= 0; },
  gt(a, b) { const c = Sql.compare(a, b); return c === null ? null : c > 0; },
  ge(a, b) { const c = Sql.compare(a, b); return c === null ? null : c >= 0; },

  between(value, low, high) { return Sql.and(Sql.ge(value, low), Sql.le(value, high)); },

  /** IN (a, b, ...): true when it equals one; unknown when it equals none and a NULL is among them. */
  in(value, ...list) {
    let isUnknown = false;
    for (const one of list) {
      const equal = Sql.eq(value, one);
      if (equal === true) return true;
      if (equal === null) isUnknown = true;
    }
    return isUnknown ? null : false;
  },

  /** LIKE: % any text, _ any character, [abc] one of these characters. */
  like(value, pattern) {
    if (value == null || pattern == null) return null;
    const text = Sql.toText(pattern);
    let source = '^';
    for (let index = 0; index < text.length; index += 1) {
      const char = text[index];
      if (char === '%') source += '.*';
      else if (char === '_') source += '.';
      else if (char === '[') {
        const close = text.indexOf(']', index + 1);
        if (close < 0) { source += '\\['; continue; }
        const inner = text.slice(index + 1, close);
        const isNot = inner.startsWith('^');
        source += `${isNot ? '[^' : '['}${(isNot ? inner.slice(1) : inner).replace(/[\\\]\[]/g, '\\$&')}]`;
        index = close;
      } else source += char.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&');
    }
    return new RegExp(`${source}$`, Sql.textCompare === 'ignoreCase' ? 'si' : 's').test(Sql.toText(value));
  },

  /** How two values compare (less than 0, 0, more than 0), null when either is NULL. */
  compare(a, b) {
    if (a == null || b == null) return null;
    return compareValues(a, b);
  },

  /** For ORDER BY: NULL is before everything else. */
  compareForOrder(a, b) {
    if (a == null || b == null) return a == null ? (b == null ? 0 : -1) : 1;
    return compareValues(a, b);
  },

  /**
   * The values of a key as one text: two keys are equal in SQL exactly when their texts are.
   * isNullKept false (a join): null when a value is NULL, since NULL equals nothing.
   * isNullKept true (GROUP BY, DISTINCT): NULL is a value like another.
   */
  keyText(values, isNullKept) {
    let text = '';
    for (const value of values) {
      if (value == null) {
        if (!isNullKept) return null;
        text += '-\u001F';
        continue;
      }
      if (typeof value === 'string') text += `T${Sql.textCompare === 'ignoreCase' ? trimEndSpace(value).toUpperCase() : trimEndSpace(value)}`;
      else if (value instanceof Guid) text += `G${value.text}`;
      else if (value instanceof Date) text += `D${value.getTime()}`;
      else if (value instanceof Decimal) text += `N${value.toShortString()}`;
      else if (typeof value === 'number') text += `N${String(value)}`;
      else if (typeof value === 'boolean') text += `N${value ? 1 : 0}`;
      else text += `O${String(value)}`;
      text += '\u001F';
    }
    return text;
  },

  // ---------- numbers

  /** a + b: texts are joined; numbers added (a text beside a number is read as a number); a date and a number of days. a + b + c: from the left, as T-SQL adds. */
  add(a, b, ...more) {
    let sum = add2(a, b);
    for (const one of more) sum = add2(sum, one);
    return sum;
  },

  sub(a, b) {
    if (a == null || b == null) return null;
    if (a instanceof Date && b instanceof Date) return (a.getTime() - b.getTime()) / DAY_MS;
    if (a instanceof Date) return addDays(a, -toDouble(b));
    return arithmetic('-', a, b);
  },

  mul(a, b) { return a == null || b == null ? null : arithmetic('*', a, b); },
  div(a, b) { return a == null || b == null ? null : arithmetic('/', a, b); },
  mod(a, b) { return a == null || b == null ? null : arithmetic('%', a, b); },

  neg(a) {
    if (a == null) return null;
    if (isWhole(a)) return -toWhole(a);
    if (isDouble(a)) return -toDouble(a);
    return toDecimal(a).neg();
  },

  abs(value) {
    if (value == null) return null;
    if (isWhole(value)) return Math.abs(toWhole(value));
    if (isDouble(value)) return Math.abs(toDouble(value));
    return toDecimal(value).abs();
  },

  /** ROUND(value, digits): halves away from zero, as SQL Server rounds. */
  round(value, digits) {
    if (value == null || digits == null) return null;
    const count = Sql.toInt(digits);
    if (isDouble(value)) {
      const unit = 10 ** Math.max(0, count);
      return Math.sign(value) * Math.round(Math.abs(value) * unit) / unit;
    }
    const exact = toDecimal(value);
    if (count >= 0) return exact.round(Math.min(SCALE_MAX, count));
    const unit = new Decimal(pow10(-count), 0);
    return exact.dividedBy(unit).round(0).times(unit);
  },

  floor(value) {
    if (value == null) return null;
    if (isWhole(value)) return toWhole(value);
    if (isDouble(value)) return Math.floor(toDouble(value));
    return toDecimal(value).floor();
  },

  ceiling(value) {
    if (value == null) return null;
    if (isWhole(value)) return toWhole(value);
    if (isDouble(value)) return Math.ceil(toDouble(value));
    return toDecimal(value).ceiling();
  },

  // ---------- text

  left(value, count) {
    if (value == null || count == null) return null;
    const text = Sql.toText(value);
    const length = Sql.toInt(count);
    if (length < 0) throw new Error('LEFT: the number of characters is negative.');
    return text.slice(0, length);
  },

  right(value, count) {
    if (value == null || count == null) return null;
    const text = Sql.toText(value);
    const length = Sql.toInt(count);
    if (length < 0) throw new Error('RIGHT: the number of characters is negative.');
    return length >= text.length ? text : text.slice(text.length - length);
  },

  /** LEN: the spaces at the end are not counted. */
  len(value) { return value == null ? null : trimEndSpace(Sql.toText(value)).length; },

  replace(value, find, replacement) {
    if (value == null || find == null || replacement == null) return null;
    const text = Sql.toText(value);
    const what = Sql.toText(find);
    const put = Sql.toText(replacement);
    if (what.length === 0) return text;
    const isIgnoreCase = Sql.textCompare === 'ignoreCase';
    const hay = isIgnoreCase ? text.toLowerCase() : text;
    const needle = isIgnoreCase ? what.toLowerCase() : what;
    let out = '';
    let start = 0;
    for (let found = hay.indexOf(needle, start); found >= 0; found = hay.indexOf(needle, start)) {
      out += text.slice(start, found) + put;
      start = found + what.length;
    }
    return out + text.slice(start);
  },

  upper(value) { return value == null ? null : Sql.toText(value).toUpperCase(); },
  lower(value) { return value == null ? null : Sql.toText(value).toLowerCase(); },
  lTrim(value) { return value == null ? null : Sql.toText(value).replace(/^ +/, ''); },
  rTrim(value) { return value == null ? null : trimEndSpace(Sql.toText(value)); },
  trim(value) { return value == null ? null : Sql.toText(value).replace(/^ +| +$/g, ''); },

  /** SUBSTRING(value, start, length): the first character is 1. */
  substring(value, start, length) {
    if (value == null || start == null || length == null) return null;
    const text = Sql.toText(value);
    const count = Sql.toInt(length);
    if (count < 0) throw new Error('SUBSTRING: the length is negative.');
    let begin = Sql.toInt(start) - 1;
    let end = begin + count;
    if (begin < 0) begin = 0;
    if (end > text.length) end = text.length;
    return end <= begin ? '' : text.slice(begin, end);
  },

  /** CHARINDEX(find, value [, start]): where it stands, the first character being 1; 0 when it is not there. */
  charIndex(find, value, start = 1) {
    if (find == null || value == null) return null;
    const text = Sql.toText(value);
    const from = Math.max(0, (start == null ? 1 : Sql.toInt(start)) - 1);
    if (from > text.length) return 0;
    const isIgnoreCase = Sql.textCompare === 'ignoreCase';
    return (isIgnoreCase ? text.toLowerCase() : text).indexOf(isIgnoreCase ? Sql.toText(find).toLowerCase() : Sql.toText(find), from) + 1;
  },

  /** CONCAT: NULL counts as an empty text. */
  concat(...list) { return list.map((one) => Sql.toText(one) ?? '').join(''); },

  /** REVERSE(text): its characters from the last to the first. */
  reverse(value) { return value == null ? null : Sql.toText(value).split('').reverse().join(''); },

  replicate(value, count) {
    if (value == null || count == null) return null;
    return Sql.toText(value).repeat(Math.max(0, Sql.toInt(count)));
  },

  space(count) { return count == null ? null : ' '.repeat(Math.max(0, Sql.toInt(count))); },

  /** FORMAT(value, format): the format strings of .NET, which T-SQL takes as they are; those of formatText. */
  format(value, format) {
    if (value == null || format == null) return null;
    if (value instanceof Date) return dateFormat(value, Sql.toText(format));
    if (isNumber(value)) return numberFormat(value, Sql.toText(format));
    return Sql.toText(value);
  },

  // ---------- empty values

  /** ISNULL(a, b), COALESCE(a, b, ...): the first that is not NULL. */
  coalesce(...list) {
    for (const one of list) if (one != null) return one;
    return null;
  },

  nullIf(a, b) { return Sql.isTrue(Sql.eq(a, b)) ? null : a; },

  // ---------- dates

  /** GETDATE(): the time the batch started, on the clock of timeZone. The same all through a run, as it is all through a statement. */
  getDate() { return zoneTimeOf(Sql.getUtcDate(), Sql.timeZone); },

  getUtcDate() {
    if (statementTimeUtc === null) statementTimeUtc = new Date(Date.now());
    return statementTimeUtc;
  },

  year(date) { return date == null ? null : Sql.toDateTime(date).getUTCFullYear(); },
  month(date) { return date == null ? null : Sql.toDateTime(date).getUTCMonth() + 1; },
  day(date) { return date == null ? null : Sql.toDateTime(date).getUTCDate(); },

  /** EOMONTH: the last day of the month of a date. */
  eoMonth(date) {
    if (date == null) return null;
    const value = Sql.toDateTime(date);
    return new Date(Date.UTC(value.getUTCFullYear(), value.getUTCMonth() + 1, 0));
  },

  dateFromParts(year, month, day) {
    if (year == null || month == null || day == null) return null;
    return dateOf(Sql.toInt(year), Sql.toInt(month), Sql.toInt(day));
  },

  /** DATEADD(part, number, date). part: year, quarter, month, dayofyear, day, week, weekday, hour, minute, second, millisecond. */
  dateAdd(part, number, date) {
    if (number == null || date == null) return null;
    const value = Sql.toDateTime(date);
    const count = Sql.toInt(number);
    switch (part) {
      case 'year': return addMonths(value, count * 12);
      case 'quarter': return addMonths(value, count * 3);
      case 'month': return addMonths(value, count);
      case 'dayofyear':
      case 'day':
      case 'weekday': return addDays(value, count);
      case 'week': return addDays(value, count * 7);
      case 'hour': return new Date(value.getTime() + count * 3600000);
      case 'minute': return new Date(value.getTime() + count * 60000);
      case 'second': return new Date(value.getTime() + count * 1000);
      case 'millisecond': return new Date(value.getTime() + count);
      default: throw new Error(`DATEADD: the part ${part} has no rule in sql.js.`);
    }
  },

  /** DATEDIFF(part, start, end): how many borders of the part lie between the two (from 23:59 to 00:01 is 1 day). */
  dateDiff(part, start, end) {
    if (start == null || end == null) return null;
    const a = Sql.toDateTime(start);
    const b = Sql.toDateTime(end);
    const unitDiff = (unit) => Math.floor(b.getTime() / unit) - Math.floor(a.getTime() / unit);
    switch (part) {
      case 'year': return b.getUTCFullYear() - a.getUTCFullYear();
      case 'quarter': return (b.getUTCFullYear() - a.getUTCFullYear()) * 4 + Math.floor(b.getUTCMonth() / 3) - Math.floor(a.getUTCMonth() / 3);
      case 'month': return (b.getUTCFullYear() - a.getUTCFullYear()) * 12 + b.getUTCMonth() - a.getUTCMonth();
      case 'dayofyear':
      case 'day':
      case 'weekday': return Math.round((dayOf(b).getTime() - dayOf(a).getTime()) / DAY_MS);
      case 'week': return Math.round((weekStart(b).getTime() - weekStart(a).getTime()) / DAY_MS / 7);
      case 'hour': return unitDiff(3600000);
      case 'minute': return unitDiff(60000);
      case 'second': return unitDiff(1000);
      case 'millisecond': return unitDiff(1);
      default: throw new Error(`DATEDIFF: the part ${part} has no rule in sql.js.`);
    }
  },

  /** DATEPART(part, date). A week starts on Sunday, the first day of the week being 1 (the default of SQL Server, DATEFIRST 7). */
  datePart(part, date) {
    if (date == null) return null;
    const value = Sql.toDateTime(date);
    const dayOfYear = Math.round((dayOf(value).getTime() - Date.UTC(value.getUTCFullYear(), 0, 1)) / DAY_MS) + 1;
    switch (part) {
      case 'year': return value.getUTCFullYear();
      case 'quarter': return Math.floor(value.getUTCMonth() / 3) + 1;
      case 'month': return value.getUTCMonth() + 1;
      case 'dayofyear': return dayOfYear;
      case 'day': return value.getUTCDate();
      case 'week': return Math.floor((dayOfYear + new Date(Date.UTC(value.getUTCFullYear(), 0, 1)).getUTCDay() - 1) / 7) + 1;
      case 'weekday': return value.getUTCDay() + 1;
      case 'hour': return value.getUTCHours();
      case 'minute': return value.getUTCMinutes();
      case 'second': return value.getUTCSeconds();
      case 'millisecond': return value.getUTCMilliseconds();
      default: throw new Error(`DATEPART: the part ${part} has no rule in sql.js.`);
    }
  },

  // ---------- CAST and CONVERT

  /** CAST(value AS type), CONVERT(type, value [, style]). type as it is written: varchar(10), int, date, decimal(10,2). */
  cast(type, value, style = 0) {
    if (value == null) return null;
    const open = type.indexOf('(');
    const name = (open < 0 ? type : type.slice(0, open)).trim().toLowerCase();
    const inner = open < 0 ? [] : type.slice(open + 1).replace(/[) ]+$/, '').split(',');
    switch (name) {
      case 'char':
      case 'varchar':
      case 'nchar':
      case 'nvarchar':
      case 'text':
      case 'ntext':
      case 'sysname': {
        const text = value instanceof Date ? dateText(value, style) : Sql.toText(value);
        // a text type with no length is 30 characters long in CAST and CONVERT
        const length = inner.length === 0 ? 30 : inner[0].trim() === 'max' ? Infinity : Number.parseInt(inner[0].trim(), 10);
        return text.length > length ? text.slice(0, length) : text;
      }
      case 'int':
      case 'smallint':
      case 'tinyint':
        return Sql.toInt(value);
      case 'bigint':
        return toWhole(value);
      case 'decimal':
      case 'numeric':
        return toDecimal(value).rescale(inner.length > 1 ? Number.parseInt(inner[1].trim(), 10) : 0);
      case 'money':
      case 'smallmoney':
        return toDecimal(value).rescale(4);
      case 'float':
      case 'real':
        return toDouble(value);
      case 'bit':
        if (typeof value === 'string') {
          const text = value.trim().toLowerCase();
          return text === 'true' || (text !== 'false' && !toDecimal(value).isZero());
        }
        return !toDecimal(value).isZero();
      case 'date':
        return dayOf(Sql.toDateTime(value));
      case 'datetime':
      case 'datetime2':
      case 'smalldatetime':
        return Sql.toDateTime(value);
      case 'uniqueidentifier':
        return toGuid(value);
      default:
        throw new Error(`CAST / CONVERT to ${type} has no rule in sql.js.`);
    }
  },

  // ---------- a value as another type

  /**
   * A value as text; null for NULL. A number as SQL Server writes it; a date and time as
   * yyyy-MM-dd HH:mm:ss, which is also what the CSV file holds (CONVERT with a style writes a date another way).
   */
  toText(value) {
    if (value == null) return null;
    if (typeof value === 'string') return value;
    if (value instanceof Date) return dateTimeText(value, value.getUTCMilliseconds() !== 0);
    if (typeof value === 'boolean') return value ? '1' : '0';
    if (value instanceof Guid || value instanceof Decimal) return value.toString();
    if (typeof value === 'number') return Number.isInteger(value) && Math.abs(value) < 1e15 ? String(value) : doubleText(value);
    return String(value);
  },

  /** A whole number of int: a number with a fraction loses it, as CAST to int does. */
  toInt(value) {
    const whole = toWhole(value);
    if (whole > 2147483647 || whole < -2147483648) throw new Error(`Arithmetic overflow error converting ${whole} to data type int.`);
    return whole;
  },

  /** A value as a date and time: a text is read as SQL Server reads the usual ways of writing a date. */
  toDateTime(value) {
    if (value instanceof Date) return value;
    if (typeof value === 'string') return dateParse(value);
    // a number is that many days after 1900-01-01
    return addDays(new Date(Date.UTC(1900, 0, 1)), toDouble(value));
  },

  // ---------- aggregates: over the rows of a group, NULL left out

  /** COUNT(*), and with a value COUNT(value): the rows where it is not NULL. */
  count(rows, value) {
    if (!value) return rows.length;
    let count = 0;
    for (const row of rows) if (value(row) != null) count += 1;
    return count;
  },

  /** COUNT(DISTINCT value) */
  countDistinct(rows, value) {
    const seen = new Set();
    for (const row of rows) {
      const one = value(row);
      if (one != null) seen.add(Sql.keyText([one], false));
    }
    return seen.size;
  },

  /** SUM: NULL when no row has a value. */
  sum(rows, value) {
    let sum = null;
    for (const row of rows) {
      const one = value(row);
      if (one != null) sum = sum === null ? one : arithmetic('+', sum, one);
    }
    return sum;
  },

  /** AVG: of whole numbers a whole number, as in SQL. */
  avg(rows, value) {
    const sum = Sql.sum(rows, value);
    return sum === null ? null : arithmetic('/', sum, Sql.count(rows, value));
  },

  min(rows, value) {
    let least = null;
    for (const row of rows) {
      const one = value(row);
      if (one != null && (least === null || compareValues(one, least) < 0)) least = one;
    }
    return least;
  },

  max(rows, value) {
    let most = null;
    for (const row of rows) {
      const one = value(row);
      if (one != null && (most === null || compareValues(one, most) > 0)) most = one;
    }
    return most;
  },
};

// ---------- what the functions above share

const isWhole = (value) => (typeof value === 'number' && Number.isInteger(value)) || typeof value === 'boolean';
const isDouble = (value) => typeof value === 'number' && !Number.isInteger(value);
const isNumber = (value) => typeof value === 'number' || typeof value === 'boolean' || value instanceof Decimal;
const trimEndSpace = (text) => text.replace(/ +$/, '');

// Two values that are not NULL, compared as SQL Server does when their types differ: a text
// beside a date is read as a date, a text beside a number as a number.
function compareValues(a, b) {
  if (typeof a === 'string' && typeof b === 'string') return compareText(a, b);
  if (a instanceof Date || b instanceof Date) return order(Sql.toDateTime(a).getTime(), Sql.toDateTime(b).getTime());
  if (a instanceof Guid || b instanceof Guid) return toGuid(a).compareTo(toGuid(b));
  if (isNumber(a) || isNumber(b)) {
    if (isWhole(a) && isWhole(b)) return order(toWhole(a), toWhole(b));
    if (isDouble(a) || isDouble(b)) return order(toDouble(a), toDouble(b));
    return toDecimal(a).compare(toDecimal(b));
  }
  return compareText(Sql.toText(a), Sql.toText(b));
}

const order = (a, b) => (a < b ? -1 : a > b ? 1 : 0);

// Equal exactly when their keys are (keyText); else in the order of the letters, the case of letters set aside
function compareText(a, b) {
  const x = trimEndSpace(a);
  const y = trimEndSpace(b);
  if (Sql.textCompare !== 'ignoreCase') return x === y ? 0 : ordinalCollator.compare(x, y) || order(x, y);
  const upperX = x.toUpperCase();
  const upperY = y.toUpperCase();
  if (upperX === upperY) return 0;
  return ordinalCollator.compare(upperX, upperY) || order(upperX, upperY);
}

function add2(a, b) {
  if (a == null || b == null) return null;
  if (typeof a === 'string' && typeof b === 'string') return a + b;
  if (a instanceof Date) return addDays(a, toDouble(b));
  if (b instanceof Date) return addDays(b, toDouble(a));
  return arithmetic('+', a, b);
}

// Whole numbers stay whole (7 / 2 is 3, as in SQL); a float makes the result a float; else decimal.
function arithmetic(op, a, b) {
  if (isWhole(a) && isWhole(b)) {
    const x = toWhole(a);
    const y = toWhole(b);
    let out;
    switch (op) {
      case '+': out = x + y; break;
      case '-': out = x - y; break;
      case '*': out = x * y; break;
      case '/': if (y === 0) throw new Error('Divide by zero error encountered.'); out = Math.trunc(x / y); break;
      default: if (y === 0) throw new Error('Divide by zero error encountered.'); out = x % y;
    }
    if (!Number.isSafeInteger(out)) throw new Error(`Arithmetic overflow: ${x} ${op} ${y} is beyond what a whole number of JavaScript holds exactly.`);
    return out;
  }
  if (isDouble(a) || isDouble(b)) {
    const x = toDouble(a);
    const y = toDouble(b);
    switch (op) {
      case '+': return x + y;
      case '-': return x - y;
      case '*': return x * y;
      case '/': return x / y;
      default: return x % y;
    }
  }
  const p = toDecimal(a);
  const q = toDecimal(b);
  switch (op) {
    case '+': return p.plus(q);
    case '-': return p.minus(q);
    case '*': return p.times(q);
    case '/': return p.dividedBy(q);
    default: return p.mod(q);
  }
}

function toWhole(value) {
  if (typeof value === 'number') return Math.trunc(value);
  if (typeof value === 'boolean') return value ? 1 : 0;
  // the fraction cut off, toward zero
  if (value instanceof Decimal) return Number(value.mantissa / pow10(value.scale));
  if (typeof value === 'string') {
    const text = value.trim();
    if (!/^[+-]?\d+$/.test(text)) throw new Error(`Conversion failed when converting the varchar value '${value}' to data type int.`);
    return Number(text);
  }
  return Math.trunc(toDouble(value));
}

function toDecimal(value) {
  return Decimal.of(value);
}

function toDouble(value) {
  if (typeof value === 'number') return value;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (value instanceof Decimal) return value.toNumber();
  if (typeof value === 'string') {
    const number = Number(value.trim());
    if (value.trim() === '' || Number.isNaN(number)) throw new Error(`Error converting data type varchar to float: '${value}'.`);
    return number;
  }
  return Number(value);
}

function toGuid(value) {
  return value instanceof Guid ? value : new Guid(Sql.toText(value));
}

// a number of JavaScript as .NET writes a double: as many digits as tell it apart, E for the very small and the very large
function doubleText(value) {
  if (!Number.isFinite(value)) return String(value);
  const exponent = value === 0 ? 0 : Math.floor(Math.log10(Math.abs(value)));
  if (exponent >= -5 && exponent < 15) return String(value);
  const [mantissa, power] = value.toExponential().split('e');
  const sign = power.startsWith('-') ? '-' : '+';
  return `${mantissa}E${sign}${power.replace(/^[+-]/, '').padStart(2, '0')}`;
}

// ---------- dates: a Date whose UTC fields are the date and time

function dateOf(year, month, day) {
  if (month < 1 || month > 12 || day < 1 || day > daysInMonth(year, month - 1)) throw new Error(`Cannot construct data type date, some of the arguments have values which are not valid: ${year}, ${month}, ${day}.`);
  const out = new Date(Date.UTC(2000, month - 1, day));
  out.setUTCFullYear(year);
  return out;
}

const daysInMonth = (year, monthIndex) => new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate();
const dayOf = (value) => new Date(Date.UTC(value.getUTCFullYear(), value.getUTCMonth(), value.getUTCDate()));
const weekStart = (value) => new Date(dayOf(value).getTime() - value.getUTCDay() * DAY_MS);

// as .NET adds days: to the nearest millisecond
function addDays(value, days) {
  const millis = days * DAY_MS;
  return new Date(value.getTime() + (millis >= 0 ? Math.floor(millis + 0.5) : Math.ceil(millis - 0.5)));
}

// as .NET adds months: the day kept when the month has it, else the last day of the month
function addMonths(value, count) {
  const total = value.getUTCFullYear() * 12 + value.getUTCMonth() + count;
  const year = Math.floor(total / 12);
  const month = total - year * 12;
  const out = new Date(value.getTime());
  out.setUTCDate(1);
  out.setUTCFullYear(year, month, Math.min(value.getUTCDate(), daysInMonth(year, month)));
  return out;
}

// the time of an instant on the clock of a zone (an IANA name), as a Date whose UTC fields are that time
function zoneTimeOf(instant, zone) {
  if (!zone) return new Date(instant.getTime() - instant.getTimezoneOffset() * 60000);
  const part = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: zone, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' })
    .formatToParts(instant).map((one) => [one.type, one.value]));
  return new Date(Date.UTC(Number(part.year), Number(part.month) - 1, Number(part.day), Number(part.hour), Number(part.minute), Number(part.second), instant.getUTCMilliseconds()));
}

const pad = (value, length = 2) => String(value).padStart(length, '0');

function dateTimeText(value, isMillisecond) {
  const text = `${pad(value.getUTCFullYear(), 4)}-${pad(value.getUTCMonth() + 1)}-${pad(value.getUTCDate())} ${pad(value.getUTCHours())}:${pad(value.getUTCMinutes())}:${pad(value.getUTCSeconds())}`;
  return isMillisecond ? `${text}.${pad(value.getUTCMilliseconds(), 3)}` : text;
}

// A date as the style of CONVERT writes it.
function dateText(value, style) {
  const y = pad(value.getUTCFullYear(), 4);
  const M = pad(value.getUTCMonth() + 1);
  const d = pad(value.getUTCDate());
  const H = pad(value.getUTCHours());
  const m = pad(value.getUTCMinutes());
  const s = pad(value.getUTCSeconds());
  const f = pad(value.getUTCMilliseconds(), 3);
  switch (style) {
    case 0:
    case 100: {
      const hour = value.getUTCHours();
      return `${MONTH[value.getUTCMonth()]} ${String(value.getUTCDate()).padStart(2)} ${y} ${String(((hour + 11) % 12) + 1).padStart(2)}:${m}${hour < 12 ? 'AM' : 'PM'}`;
    }
    case 20:
    case 120: return `${y}-${M}-${d} ${H}:${m}:${s}`;
    case 21:
    case 121: return `${y}-${M}-${d} ${H}:${m}:${s}.${f}`;
    case 126: return value.getUTCMilliseconds() === 0 ? `${y}-${M}-${d}T${H}:${m}:${s}` : `${y}-${M}-${d}T${H}:${m}:${s}.${f}`;
    case 23: return `${y}-${M}-${d}`;
    case 111: return `${y}/${M}/${d}`;
    case 11: return `${y.slice(2)}/${M}/${d}`;
    case 112: return `${y}${M}${d}`;
    case 12: return `${y.slice(2)}${M}${d}`;
    case 102: return `${y}.${M}.${d}`;
    case 101: return `${M}/${d}/${y}`;
    case 103: return `${d}/${M}/${y}`;
    case 8:
    case 108: return `${H}:${m}:${s}`;
    case 14:
    case 114: return `${H}:${m}:${s}:${f}`;
    default: throw new Error(`CONVERT: the style ${style} has no rule in sql.js.`);
  }
}

// the usual ways of writing a date that SQL Server reads: yyyy-MM-dd, yyyy/MM/dd, yyyy.MM.dd and yyyyMMdd, a time after a space or T
function dateParse(text) {
  const trimmed = text.trim();
  const found = /^(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,7}))?)?)?(Z)?$/.exec(trimmed)
    ?? /^(\d{4})()(\d{2})(\d{2})(?: (\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,7}))?)?)?(Z)?$/.exec(trimmed);
  if (!found) throw new Error(`Conversion failed when converting date and/or time from character string: '${text}'.`);
  const [, year, , month, day, hour = '0', minute = '0', second = '0', fraction = ''] = found;
  const out = dateOf(Number(year), Number(month), Number(day));
  if (Number(hour) > 23 || Number(minute) > 59 || Number(second) > 59) throw new Error(`Conversion failed when converting date and/or time from character string: '${text}'.`);
  out.setUTCHours(Number(hour), Number(minute), Number(second), Math.round(Number(`0.${fraction || '0'}`) * 1000));
  return out;
}

// FORMAT of a date: the custom formats of .NET (yyyy MM dd HH mm ss fff tt, quoted texts), and d D t T
function dateFormat(value, format) {
  const standard = { d: 'MM/dd/yyyy', D: 'dddd, dd MMMM yyyy', t: 'HH:mm', T: 'HH:mm:ss', s: "yyyy'-'MM'-'dd'T'HH':'mm':'ss", u: "yyyy'-'MM'-'dd HH':'mm':'ss'Z'" }[format];
  const pattern = standard ?? format;
  if (pattern.length === 1 && !standard) throw new Error(`FORMAT: the format "${format}" has no rule in sql.js.`);
  const hour = value.getUTCHours();
  const token = {
    yyyy: () => pad(value.getUTCFullYear(), 4), yy: () => pad(value.getUTCFullYear() % 100), MMMM: () => MONTH_LONG[value.getUTCMonth()], MMM: () => MONTH[value.getUTCMonth()],
    MM: () => pad(value.getUTCMonth() + 1), M: () => String(value.getUTCMonth() + 1), dddd: () => DAY_LONG[value.getUTCDay()], ddd: () => DAY_LONG[value.getUTCDay()].slice(0, 3),
    dd: () => pad(value.getUTCDate()), d: () => String(value.getUTCDate()), HH: () => pad(hour), H: () => String(hour), hh: () => pad(((hour + 11) % 12) + 1), h: () => String(((hour + 11) % 12) + 1),
    mm: () => pad(value.getUTCMinutes()), m: () => String(value.getUTCMinutes()), ss: () => pad(value.getUTCSeconds()), s: () => String(value.getUTCSeconds()),
    fff: () => pad(value.getUTCMilliseconds(), 3), ff: () => pad(Math.floor(value.getUTCMilliseconds() / 10)), f: () => String(Math.floor(value.getUTCMilliseconds() / 100)),
    tt: () => (hour < 12 ? 'AM' : 'PM'), t: () => (hour < 12 ? 'A' : 'P'),
  };
  let out = '';
  for (let index = 0; index < pattern.length;) {
    const char = pattern[index];
    if (char === "'" || char === '"') {
      const close = pattern.indexOf(char, index + 1);
      out += pattern.slice(index + 1, close < 0 ? pattern.length : close);
      index = close < 0 ? pattern.length : close + 1;
      continue;
    }
    if (char === '\\') { out += pattern[index + 1] ?? ''; index += 2; continue; }
    const name = Object.keys(token).find((one) => pattern.startsWith(one, index));
    if (name) { out += token[name](); index += name.length; continue; }
    out += char;
    index += 1;
  }
  return out;
}

// FORMAT of a number: N2, F2, D5, P1, X and the custom formats of 0, #, the point and the comma
function numberFormat(value, format) {
  const standard = /^([NnFfDdPpXx])(\d{0,2})$/.exec(format);
  const exact = toDecimal(value);
  if (standard) {
    const [, kind, digitText] = standard;
    const digits = digitText === '' ? null : Number(digitText);
    switch (kind.toUpperCase()) {
      case 'N': return grouped(exact.rescale(digits ?? 2).toString());
      case 'F': return exact.rescale(digits ?? 2).toString();
      case 'D': {
        if (!exact.isWhole()) throw new Error('FORMAT: D takes a whole number.');
        const text = exact.round(0).toString();
        return text.startsWith('-') ? `-${text.slice(1).padStart(digits ?? 0, '0')}` : text.padStart(digits ?? 0, '0');
      }
      case 'P': return `${grouped(exact.times(new Decimal(100n, 0)).rescale(digits ?? 2).toString())} %`;
      default: {
        if (!exact.isWhole()) throw new Error('FORMAT: X takes a whole number.');
        const text = BigInt(exact.round(0).toString()).toString(16);
        return (kind === 'X' ? text.toUpperCase() : text).padStart(digits ?? 0, '0');
      }
    }
  }
  const custom = /^([^0#.,]*)([0#,]*)(?:\.([0#]*))?([^0#.,]*)$/.exec(format);
  if (!custom || !/[0#]/.test(format)) throw new Error(`FORMAT: the format "${format}" has no rule in sql.js.`);
  const [, prefix, wholePart, fractionPart = '', suffix] = custom;
  const fractionMin = (fractionPart.match(/0/g) ?? []).length;
  const fractionMax = fractionPart.length;
  let text = exact.rescale(fractionMax).toString();
  const isNegative = text.startsWith('-');
  if (isNegative) text = text.slice(1);
  let [whole, fraction = ''] = text.split('.');
  while (fraction.length > fractionMin && fraction.endsWith('0')) fraction = fraction.slice(0, -1);
  const wholeMin = (wholePart.match(/0/g) ?? []).length;
  whole = whole.replace(/^0+/, '').padStart(wholeMin, '0');
  if (wholePart.includes(',')) whole = grouped(whole);
  const body = whole + (fraction ? `.${fraction}` : '');
  return `${prefix}${isNegative && /[1-9]/.test(body) ? '-' : ''}${body}${suffix}`;
}

// the digits of a number with a comma between each three
function grouped(text) {
  const [whole, fraction] = text.split('.');
  const sign = whole.startsWith('-') ? '-' : '';
  const digits = sign ? whole.slice(1) : whole;
  return sign + digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction !== undefined ? `.${fraction}` : '');
}
