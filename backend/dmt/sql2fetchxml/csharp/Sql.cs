// What T-SQL means, for the steps of Batch.cs: an expression of the statement is written there with
// these methods, so that it answers what SQL Server answered.
//
//   NULL         is null. A function or an operator given NULL answers NULL; a comparison with NULL is
//                neither true nor false (bool? null), and WHERE keeps a row only when its test is true.
//   values       are what Dataverse.cs makes of what the API answers: text (string), whole numbers
//                (int, long), other numbers (decimal, double), yes/no (bool), date and time
//                (DateTime, in UTC as the database stores it), Guid.
//   text         is compared as the usual collations of Dataverse do: the case of letters does not
//                matter, and neither do spaces at the end (TextCompare, to change it).
//
// One method per function of T-SQL that tsql2csharp has a rule for. Written once for every batch it
// makes: what is particular to this batch is in Batch.cs.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;

namespace {{Namespace}}
{
    public static class Sql
    {
        // ---------- what can be set

        /// <summary>The zone of GETDATE(): the clock of the SQL Server the statement ran on. The zone of this machine unless set (the setting GetDateTimeZone).</summary>
        public static TimeZoneInfo TimeZone = TimeZoneInfo.Local;

        /// <summary>How texts are compared: by the collation of the database. Without regard to case, as Dataverse is installed.</summary>
        public static CompareOptions TextCompare = CompareOptions.IgnoreCase;

        private static readonly CultureInfo Invariant = CultureInfo.InvariantCulture;
        private static DateTime? statementTimeUtc;

        // ---------- true, false, unknown

        /// <summary>WHERE, ON, HAVING, WHEN: only what is true passes; unknown (a comparison with NULL) does not.</summary>
        public static bool True(bool? value)
        {
            return value == true;
        }

        public static bool? And(params bool?[] list)
        {
            var isUnknown = false;
            foreach (var one in list)
            {
                if (one == false) return false;
                if (one == null) isUnknown = true;
            }
            return isUnknown ? (bool?)null : true;
        }

        public static bool? Or(params bool?[] list)
        {
            var isUnknown = false;
            foreach (var one in list)
            {
                if (one == true) return true;
                if (one == null) isUnknown = true;
            }
            return isUnknown ? (bool?)null : false;
        }

        public static bool? Not(bool? value)
        {
            return value == null ? (bool?)null : !value.Value;
        }

        public static bool? IsNull(object value)
        {
            return value == null;
        }

        public static bool? IsNotNull(object value)
        {
            return value != null;
        }

        // ---------- comparison

        public static bool? Eq(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value == 0; }
        public static bool? Ne(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value != 0; }
        public static bool? Lt(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value < 0; }
        public static bool? Le(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value <= 0; }
        public static bool? Gt(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value > 0; }
        public static bool? Ge(object a, object b) { var c = Compare(a, b); return c == null ? (bool?)null : c.Value >= 0; }

        public static bool? Between(object value, object low, object high)
        {
            return And(Ge(value, low), Le(value, high));
        }

        /// <summary>IN (a, b, ...): true when it equals one; unknown when it equals none and a NULL is among them.</summary>
        public static bool? In(object value, params object[] list)
        {
            var isUnknown = false;
            foreach (var one in list)
            {
                var equal = Eq(value, one);
                if (equal == true) return true;
                if (equal == null) isUnknown = true;
            }
            return isUnknown ? (bool?)null : false;
        }

        /// <summary>LIKE: % any text, _ any character, [abc] one of these characters.</summary>
        public static bool? Like(object value, object pattern)
        {
            if (value == null || pattern == null) return null;
            var regex = new StringBuilder("^");
            var text = ToText(pattern);
            for (var index = 0; index < text.Length; index++)
            {
                var c = text[index];
                if (c == '%') regex.Append(".*");
                else if (c == '_') regex.Append('.');
                else if (c == '[')
                {
                    var close = text.IndexOf(']', index + 1);
                    if (close < 0) { regex.Append("\\["); continue; }
                    var inner = text.Substring(index + 1, close - index - 1);
                    var isNot = inner.StartsWith("^", StringComparison.Ordinal);
                    regex.Append(isNot ? "[^" : "[").Append((isNot ? inner.Substring(1) : inner).Replace("\\", "\\\\").Replace("]", "\\]").Replace("[", "\\[")).Append(']');
                    index = close;
                }
                else regex.Append(Regex.Escape(c.ToString()));
            }
            regex.Append('$');
            var options = RegexOptions.Singleline | RegexOptions.CultureInvariant;
            if ((TextCompare & CompareOptions.IgnoreCase) != 0) options |= RegexOptions.IgnoreCase;
            return Regex.IsMatch(ToText(value), regex.ToString(), options);
        }

        /// <summary>How two values compare (less than 0, 0, more than 0), null when either is NULL.</summary>
        public static int? Compare(object a, object b)
        {
            if (a == null || b == null) return null;
            return CompareValues(a, b);
        }

        /// <summary>For ORDER BY: NULL is before everything else.</summary>
        public static int CompareForOrder(object a, object b)
        {
            if (a == null || b == null) return a == null ? (b == null ? 0 : -1) : 1;
            return CompareValues(a, b);
        }

        // Two values that are not NULL, compared as SQL Server does when their types differ: a text
        // beside a date is read as a date, a text beside a number as a number.
        private static int CompareValues(object a, object b)
        {
            if (a is string && b is string) return CompareText((string)a, (string)b);
            if (a is DateTime || b is DateTime) return ToDateTime(a).CompareTo(ToDateTime(b));
            if (a is Guid || b is Guid) return ToGuid(a).CompareTo(ToGuid(b));
            if (IsNumber(a) || IsNumber(b))
            {
                if (a is double || a is float || b is double || b is float) return ToDouble(a).CompareTo(ToDouble(b));
                return ToDecimal(a).CompareTo(ToDecimal(b));
            }
            return CompareText(ToText(a), ToText(b));
        }

        private static int CompareText(string a, string b)
        {
            return Invariant.CompareInfo.Compare(a.TrimEnd(' '), b.TrimEnd(' '), TextCompare);
        }

        /// <summary>
        /// The values of a key as one text: two keys are equal in SQL exactly when their texts are.
        /// isNullKept false (a join): null when a value is NULL, since NULL equals nothing.
        /// isNullKept true (GROUP BY, DISTINCT): NULL is a value like another.
        /// </summary>
        public static string KeyText(object[] values, bool isNullKept)
        {
            var text = new StringBuilder();
            foreach (var value in values)
            {
                if (value == null)
                {
                    if (!isNullKept) return null;
                    text.Append("-\u001F");
                    continue;
                }
                if (value is string) text.Append('T').Append((TextCompare & CompareOptions.IgnoreCase) != 0 ? ((string)value).TrimEnd(' ').ToUpperInvariant() : ((string)value).TrimEnd(' '));
                else if (value is Guid) text.Append('G').Append(((Guid)value).ToString("D"));
                else if (value is DateTime) text.Append('D').Append(((DateTime)value).Ticks.ToString(Invariant));
                else if (value is double || value is float) text.Append('N').Append(ToDouble(value).ToString("R", Invariant));
                else if (IsNumber(value)) text.Append('N').Append(ToDecimal(value).ToString("G29", Invariant));
                else text.Append('O').Append(Convert.ToString(value, Invariant));
                text.Append('\u001F');
            }
            return text.ToString();
        }

        // ---------- numbers

        /// <summary>a + b: texts are joined; numbers added (a text beside a number is read as a number); a date and a number of days.</summary>
        public static object Add(object a, object b)
        {
            if (a == null || b == null) return null;
            if (a is string && b is string) return (string)a + (string)b;
            if (a is DateTime) return ((DateTime)a).AddDays(ToDouble(b));
            if (b is DateTime) return ((DateTime)b).AddDays(ToDouble(a));
            return Arithmetic('+', a, b);
        }

        /// <summary>a + b + c ...: added from the left, as T-SQL adds.</summary>
        public static object Add(object a, object b, params object[] more)
        {
            var sum = Add(a, b);
            foreach (var one in more) sum = Add(sum, one);
            return sum;
        }

        public static object Sub(object a, object b)
        {
            if (a == null || b == null) return null;
            if (a is DateTime && b is DateTime) return ((DateTime)a - (DateTime)b).TotalDays;
            if (a is DateTime) return ((DateTime)a).AddDays(-ToDouble(b));
            return Arithmetic('-', a, b);
        }

        public static object Mul(object a, object b) { return a == null || b == null ? null : Arithmetic('*', a, b); }
        public static object Div(object a, object b) { return a == null || b == null ? null : Arithmetic('/', a, b); }
        public static object Mod(object a, object b) { return a == null || b == null ? null : Arithmetic('%', a, b); }

        public static object Neg(object a)
        {
            if (a == null) return null;
            if (IsWhole(a)) return -ToLong(a);
            if (a is double || a is float) return -ToDouble(a);
            return -ToDecimal(a);
        }

        // Whole numbers stay whole (7 / 2 is 3, as in SQL); a double makes the result a double; else decimal.
        private static object Arithmetic(char op, object a, object b)
        {
            if (IsWhole(a) && IsWhole(b))
            {
                long x = ToLong(a), y = ToLong(b);
                switch (op)
                {
                    case '+': return checked(x + y);
                    case '-': return checked(x - y);
                    case '*': return checked(x * y);
                    case '/': return x / y;
                    default: return x % y;
                }
            }
            if (a is double || a is float || b is double || b is float)
            {
                double x = ToDouble(a), y = ToDouble(b);
                switch (op)
                {
                    case '+': return x + y;
                    case '-': return x - y;
                    case '*': return x * y;
                    case '/': return x / y;
                    default: return x % y;
                }
            }
            decimal p = ToDecimal(a), q = ToDecimal(b);
            switch (op)
            {
                case '+': return p + q;
                case '-': return p - q;
                case '*': return p * q;
                case '/': return p / q;
                default: return p % q;
            }
        }

        public static object Abs(object value)
        {
            if (value == null) return null;
            if (IsWhole(value)) return Math.Abs(ToLong(value));
            if (value is double || value is float) return Math.Abs(ToDouble(value));
            return Math.Abs(ToDecimal(value));
        }

        /// <summary>ROUND(value, digits): halves away from zero, as SQL Server rounds.</summary>
        public static object Round(object value, object digits)
        {
            if (value == null || digits == null) return null;
            var count = ToInt(digits);
            if (value is double || value is float) return Math.Round(ToDouble(value), Math.Max(0, count), MidpointRounding.AwayFromZero);
            if (count >= 0) return Math.Round(ToDecimal(value), Math.Min(28, count), MidpointRounding.AwayFromZero);
            var unit = (decimal)Math.Pow(10, -count);
            return Math.Round(ToDecimal(value) / unit, 0, MidpointRounding.AwayFromZero) * unit;
        }

        public static object Floor(object value)
        {
            if (value == null) return null;
            if (IsWhole(value)) return ToLong(value);
            if (value is double || value is float) return Math.Floor(ToDouble(value));
            return Math.Floor(ToDecimal(value));
        }

        public static object Ceiling(object value)
        {
            if (value == null) return null;
            if (IsWhole(value)) return ToLong(value);
            if (value is double || value is float) return Math.Ceiling(ToDouble(value));
            return Math.Ceiling(ToDecimal(value));
        }

        // ---------- text

        public static object Left(object value, object count)
        {
            if (value == null || count == null) return null;
            var text = ToText(value);
            var length = ToInt(count);
            if (length < 0) throw new ArgumentException("LEFT: the number of characters is negative.");
            return length >= text.Length ? text : text.Substring(0, length);
        }

        public static object Right(object value, object count)
        {
            if (value == null || count == null) return null;
            var text = ToText(value);
            var length = ToInt(count);
            if (length < 0) throw new ArgumentException("RIGHT: the number of characters is negative.");
            return length >= text.Length ? text : text.Substring(text.Length - length);
        }

        /// <summary>LEN: the spaces at the end are not counted.</summary>
        public static object Len(object value)
        {
            return value == null ? null : (object)ToText(value).TrimEnd(' ').Length;
        }

        public static object Replace(object value, object find, object replacement)
        {
            if (value == null || find == null || replacement == null) return null;
            string text = ToText(value), what = ToText(find), put = ToText(replacement);
            if (what.Length == 0) return text;
            var comparison = (TextCompare & CompareOptions.IgnoreCase) != 0 ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
            var result = new StringBuilder();
            var start = 0;
            while (true)
            {
                var found = text.IndexOf(what, start, comparison);
                if (found < 0) break;
                result.Append(text, start, found - start).Append(put);
                start = found + what.Length;
            }
            return result.Append(text, start, text.Length - start).ToString();
        }

        public static object Upper(object value) { return value == null ? null : ToText(value).ToUpperInvariant(); }
        public static object Lower(object value) { return value == null ? null : ToText(value).ToLowerInvariant(); }
        public static object LTrim(object value) { return value == null ? null : ToText(value).TrimStart(' '); }
        public static object RTrim(object value) { return value == null ? null : ToText(value).TrimEnd(' '); }
        public static object Trim(object value) { return value == null ? null : ToText(value).Trim(' '); }

        /// <summary>SUBSTRING(value, start, length): the first character is 1.</summary>
        public static object Substring(object value, object start, object length)
        {
            if (value == null || start == null || length == null) return null;
            var text = ToText(value);
            var count = ToInt(length);
            if (count < 0) throw new ArgumentException("SUBSTRING: the length is negative.");
            long begin = (long)ToInt(start) - 1;
            long end = begin + count;
            if (begin < 0) begin = 0;
            if (end > text.Length) end = text.Length;
            return end <= begin ? "" : text.Substring((int)begin, (int)(end - begin));
        }

        /// <summary>CHARINDEX(find, value [, start]): where it stands, the first character being 1; 0 when it is not there.</summary>
        public static object CharIndex(object find, object value)
        {
            return CharIndex(find, value, 1);
        }

        public static object CharIndex(object find, object value, object start)
        {
            if (find == null || value == null) return null;
            var text = ToText(value);
            var from = Math.Max(0, (start == null ? 1 : ToInt(start)) - 1);
            if (from > text.Length) return 0;
            var comparison = (TextCompare & CompareOptions.IgnoreCase) != 0 ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
            return text.IndexOf(ToText(find), from, comparison) + 1;
        }

        /// <summary>CONCAT: NULL counts as an empty text.</summary>
        public static object Concat(params object[] list)
        {
            var text = new StringBuilder();
            foreach (var one in list) text.Append(ToText(one));
            return text.ToString();
        }

        /// <summary>REVERSE(text): its characters from the last to the first.</summary>
        public static object Reverse(object value)
        {
            if (value == null) return null;
            var characters = ToText(value).ToCharArray();
            Array.Reverse(characters);
            return new string(characters);
        }

        public static object Replicate(object value, object count)
        {
            if (value == null || count == null) return null;
            var text = new StringBuilder();
            for (var index = ToInt(count); index > 0; index--) text.Append(ToText(value));
            return text.ToString();
        }

        public static object Space(object count)
        {
            return count == null ? null : new string(' ', Math.Max(0, ToInt(count)));
        }

        /// <summary>FORMAT(value, format): the format strings of .NET, which T-SQL takes as they are.</summary>
        public static object Format(object value, object format)
        {
            if (value == null || format == null) return null;
            var formattable = value as IFormattable;
            return formattable == null ? ToText(value) : formattable.ToString(ToText(format), Invariant);
        }

        // ---------- empty values

        /// <summary>ISNULL(a, b), COALESCE(a, b, ...): the first that is not NULL.</summary>
        public static object Coalesce(params object[] list)
        {
            foreach (var one in list)
            {
                if (one != null) return one;
            }
            return null;
        }

        public static object NullIf(object a, object b)
        {
            return True(Eq(a, b)) ? null : a;
        }

        // ---------- dates

        /// <summary>GETDATE(): the time the batch started, on the clock of TimeZone. The same all through a run, as it is all through a statement.</summary>
        public static object GetDate()
        {
            return TimeZoneInfo.ConvertTimeFromUtc((DateTime)GetUtcDate(), TimeZone);
        }

        public static object GetUtcDate()
        {
            if (statementTimeUtc == null)
            {
                var now = DateTime.UtcNow;
                statementTimeUtc = new DateTime(now.Ticks - now.Ticks % TimeSpan.TicksPerMillisecond, DateTimeKind.Utc);
            }
            return statementTimeUtc.Value;
        }

        public static object Year(object date) { return date == null ? null : (object)ToDateTime(date).Year; }
        public static object Month(object date) { return date == null ? null : (object)ToDateTime(date).Month; }
        public static object Day(object date) { return date == null ? null : (object)ToDateTime(date).Day; }

        /// <summary>EOMONTH: the last day of the month of a date.</summary>
        public static object EoMonth(object date)
        {
            if (date == null) return null;
            var value = ToDateTime(date);
            return new DateTime(value.Year, value.Month, DateTime.DaysInMonth(value.Year, value.Month));
        }

        public static object DateFromParts(object year, object month, object day)
        {
            if (year == null || month == null || day == null) return null;
            return new DateTime(ToInt(year), ToInt(month), ToInt(day));
        }

        /// <summary>DATEADD(part, number, date). part: year, quarter, month, dayofyear, day, week, weekday, hour, minute, second, millisecond.</summary>
        public static object DateAdd(string part, object number, object date)
        {
            if (number == null || date == null) return null;
            var value = ToDateTime(date);
            var count = ToInt(number);
            switch (part)
            {
                case "year": return value.AddYears(count);
                case "quarter": return value.AddMonths(count * 3);
                case "month": return value.AddMonths(count);
                case "dayofyear":
                case "day":
                case "weekday": return value.AddDays(count);
                case "week": return value.AddDays(count * 7.0);
                case "hour": return value.AddHours(count);
                case "minute": return value.AddMinutes(count);
                case "second": return value.AddSeconds(count);
                case "millisecond": return value.AddMilliseconds(count);
                default: throw new NotSupportedException("DATEADD: the part " + part + " has no rule in Sql.cs.");
            }
        }

        /// <summary>DATEDIFF(part, start, end): how many borders of the part lie between the two (from 23:59 to 00:01 is 1 day).</summary>
        public static object DateDiff(string part, object start, object end)
        {
            if (start == null || end == null) return null;
            DateTime a = ToDateTime(start), b = ToDateTime(end);
            switch (part)
            {
                case "year": return b.Year - a.Year;
                case "quarter": return (b.Year - a.Year) * 4 + (b.Month - 1) / 3 - (a.Month - 1) / 3;
                case "month": return (b.Year - a.Year) * 12 + b.Month - a.Month;
                case "dayofyear":
                case "day":
                case "weekday": return (int)(b.Date - a.Date).TotalDays;
                case "week": return (int)((WeekStart(b) - WeekStart(a)).TotalDays / 7);
                case "hour": return (int)(b.Ticks / TimeSpan.TicksPerHour - a.Ticks / TimeSpan.TicksPerHour);
                case "minute": return (int)(b.Ticks / TimeSpan.TicksPerMinute - a.Ticks / TimeSpan.TicksPerMinute);
                case "second": return (int)(b.Ticks / TimeSpan.TicksPerSecond - a.Ticks / TimeSpan.TicksPerSecond);
                case "millisecond": return (int)(b.Ticks / TimeSpan.TicksPerMillisecond - a.Ticks / TimeSpan.TicksPerMillisecond);
                default: throw new NotSupportedException("DATEDIFF: the part " + part + " has no rule in Sql.cs.");
            }
        }

        /// <summary>DATEPART(part, date). A week starts on Sunday, the first day of the week being 1 (the default of SQL Server, DATEFIRST 7).</summary>
        public static object DatePart(string part, object date)
        {
            if (date == null) return null;
            var value = ToDateTime(date);
            switch (part)
            {
                case "year": return value.Year;
                case "quarter": return (value.Month - 1) / 3 + 1;
                case "month": return value.Month;
                case "dayofyear": return value.DayOfYear;
                case "day": return value.Day;
                case "week": return (value.DayOfYear + (int)new DateTime(value.Year, 1, 1).DayOfWeek - 1) / 7 + 1;
                case "weekday": return (int)value.DayOfWeek + 1;
                case "hour": return value.Hour;
                case "minute": return value.Minute;
                case "second": return value.Second;
                case "millisecond": return value.Millisecond;
                default: throw new NotSupportedException("DATEPART: the part " + part + " has no rule in Sql.cs.");
            }
        }

        private static DateTime WeekStart(DateTime value)
        {
            return value.Date.AddDays(-(int)value.DayOfWeek);
        }

        // ---------- CAST and CONVERT

        /// <summary>CAST(value AS type), CONVERT(type, value [, style]). type as it is written: varchar(10), int, date, decimal(10,2).</summary>
        public static object Cast(string type, object value)
        {
            return Cast(type, value, 0);
        }

        public static object Cast(string type, object value, int style)
        {
            if (value == null) return null;
            var open = type.IndexOf('(');
            var name = (open < 0 ? type : type.Substring(0, open)).Trim().ToLowerInvariant();
            var inner = open < 0 ? new string[0] : type.Substring(open + 1).TrimEnd(')', ' ').Split(',');
            switch (name)
            {
                case "char":
                case "varchar":
                case "nchar":
                case "nvarchar":
                case "text":
                case "ntext":
                case "sysname":
                    var text = value is DateTime ? DateText((DateTime)value, style) : ToText(value);
                    // a text type with no length is 30 characters long in CAST and CONVERT
                    var length = inner.Length == 0 ? 30 : inner[0].Trim() == "max" ? int.MaxValue : int.Parse(inner[0].Trim(), Invariant);
                    return text.Length > length ? text.Substring(0, length) : text;
                case "int":
                case "smallint":
                case "tinyint":
                    return ToInt(value);
                case "bigint":
                    return ToLong(value);
                case "decimal":
                case "numeric":
                    return Math.Round(ToDecimal(value), inner.Length > 1 ? int.Parse(inner[1].Trim(), Invariant) : 0, MidpointRounding.AwayFromZero);
                case "money":
                case "smallmoney":
                    return Math.Round(ToDecimal(value), 4, MidpointRounding.AwayFromZero);
                case "float":
                case "real":
                    return ToDouble(value);
                case "bit":
                    if (value is string) return string.Equals(((string)value).Trim(), "true", StringComparison.OrdinalIgnoreCase) || (!string.Equals(((string)value).Trim(), "false", StringComparison.OrdinalIgnoreCase) && ToDecimal(value) != 0);
                    return ToDecimal(value) != 0;
                case "date":
                    return ToDateTime(value).Date;
                case "datetime":
                case "datetime2":
                case "smalldatetime":
                    return ToDateTime(value);
                case "uniqueidentifier":
                    return ToGuid(value);
                default:
                    throw new NotSupportedException("CAST / CONVERT to " + type + " has no rule in Sql.cs.");
            }
        }

        // A date as the style of CONVERT writes it.
        private static string DateText(DateTime value, int style)
        {
            switch (style)
            {
                case 0:
                case 100:
                    return value.ToString("MMM", Invariant) + " " + value.Day.ToString(Invariant).PadLeft(2) + " " + value.ToString("yyyy", Invariant) + " "
                        + ((value.Hour + 11) % 12 + 1).ToString(Invariant).PadLeft(2) + ":" + value.ToString("mm", Invariant) + (value.Hour < 12 ? "AM" : "PM");
                case 20:
                case 120: return value.ToString("yyyy-MM-dd HH:mm:ss", Invariant);
                case 21:
                case 121: return value.ToString("yyyy-MM-dd HH:mm:ss.fff", Invariant);
                case 126: return value.ToString(value.Millisecond == 0 ? "yyyy-MM-ddTHH:mm:ss" : "yyyy-MM-ddTHH:mm:ss.fff", Invariant);
                case 23: return value.ToString("yyyy-MM-dd", Invariant);
                case 111: return value.ToString("yyyy/MM/dd", Invariant);
                case 11: return value.ToString("yy/MM/dd", Invariant);
                case 112: return value.ToString("yyyyMMdd", Invariant);
                case 12: return value.ToString("yyMMdd", Invariant);
                case 102: return value.ToString("yyyy.MM.dd", Invariant);
                case 101: return value.ToString("MM/dd/yyyy", Invariant);
                case 103: return value.ToString("dd/MM/yyyy", Invariant);
                case 8:
                case 108: return value.ToString("HH:mm:ss", Invariant);
                case 14:
                case 114: return value.ToString("HH:mm:ss:fff", Invariant);
                default: throw new NotSupportedException("CONVERT: the style " + style + " has no rule in Sql.cs.");
            }
        }

        // ---------- a value as another type

        /// <summary>
        /// A value as text; null for NULL. A number as SQL Server writes it; a date and time as
        /// yyyy-MM-dd HH:mm:ss, which is also what the CSV file holds (CONVERT with a style writes a date another way).
        /// </summary>
        public static string ToText(object value)
        {
            if (value == null) return null;
            var text = value as string;
            if (text != null) return text;
            if (value is DateTime)
            {
                var date = (DateTime)value;
                return date.ToString(date.Millisecond == 0 ? "yyyy-MM-dd HH:mm:ss" : "yyyy-MM-dd HH:mm:ss.fff", Invariant);
            }
            if (value is bool) return (bool)value ? "1" : "0";
            if (value is Guid) return ((Guid)value).ToString("D").ToUpperInvariant();
            return Convert.ToString(value, Invariant);
        }

        public static int ToInt(object value)
        {
            return checked((int)ToLong(value));
        }

        // A number with a fraction loses it, as CAST to int does.
        public static long ToLong(object value)
        {
            if (value is int) return (int)value;
            if (value is long) return (long)value;
            if (value is bool) return (bool)value ? 1 : 0;
            if (value is string) return long.Parse(((string)value).Trim(), NumberStyles.Integer, Invariant);
            if (value is double || value is float) return checked((long)Math.Truncate(ToDouble(value)));
            return checked((long)Math.Truncate(ToDecimal(value)));
        }

        public static decimal ToDecimal(object value)
        {
            if (value is decimal) return (decimal)value;
            if (value is bool) return (bool)value ? 1 : 0;
            if (value is string) return decimal.Parse(((string)value).Trim(), NumberStyles.Float, Invariant);
            return Convert.ToDecimal(value, Invariant);
        }

        public static double ToDouble(object value)
        {
            if (value is double) return (double)value;
            if (value is bool) return (bool)value ? 1 : 0;
            if (value is string) return double.Parse(((string)value).Trim(), NumberStyles.Float, Invariant);
            return Convert.ToDouble(value, Invariant);
        }

        private static readonly string[] DateFormats =
        {
            "yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd HH:mm:ss.fff", "yyyy-MM-dd HH:mm", "yyyy-MM-ddTHH:mm:ss", "yyyy-MM-ddTHH:mm:ss.fff", "yyyy-MM-dd",
            "yyyy/MM/dd HH:mm:ss", "yyyy/MM/dd HH:mm", "yyyy/MM/dd", "yyyy/M/d", "yyyy.MM.dd", "yyyyMMdd", "yyyyMMdd HH:mm:ss",
        };

        /// <summary>A value as a date and time: a text is read as SQL Server reads the usual ways of writing a date.</summary>
        public static DateTime ToDateTime(object value)
        {
            if (value is DateTime) return (DateTime)value;
            if (value is DateTimeOffset) return ((DateTimeOffset)value).UtcDateTime;
            var text = value as string;
            if (text != null)
            {
                DateTime parsed;
                if (DateTime.TryParseExact(text.Trim(), DateFormats, Invariant, DateTimeStyles.None, out parsed)) return parsed;
                return DateTime.Parse(text, Invariant, DateTimeStyles.None);
            }
            // a number is that many days after 1900-01-01
            return new DateTime(1900, 1, 1).AddDays(ToDouble(value));
        }

        public static Guid ToGuid(object value)
        {
            return value is Guid ? (Guid)value : Guid.Parse(ToText(value).Trim());
        }

        private static bool IsWhole(object value)
        {
            return value is int || value is long || value is short || value is byte || value is bool;
        }

        private static bool IsNumber(object value)
        {
            return IsWhole(value) || value is decimal || value is double || value is float;
        }

        // ---------- aggregates: over the rows of a group, NULL left out

        /// <summary>COUNT(*)</summary>
        public static object Count(List<Row> rows)
        {
            return rows.Count;
        }

        /// <summary>COUNT(value): the rows where it is not NULL.</summary>
        public static object Count(List<Row> rows, Func<Row, object> value)
        {
            var count = 0;
            foreach (var row in rows)
            {
                if (value(row) != null) count++;
            }
            return count;
        }

        /// <summary>COUNT(DISTINCT value)</summary>
        public static object CountDistinct(List<Row> rows, Func<Row, object> value)
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var row in rows)
            {
                var one = value(row);
                if (one != null) seen.Add(KeyText(new[] { one }, false));
            }
            return seen.Count;
        }

        /// <summary>SUM: NULL when no row has a value.</summary>
        public static object Sum(List<Row> rows, Func<Row, object> value)
        {
            object sum = null;
            foreach (var row in rows)
            {
                var one = value(row);
                if (one != null) sum = sum == null ? one : Arithmetic('+', sum, one);
            }
            return sum;
        }

        /// <summary>AVG: of whole numbers a whole number, as in SQL.</summary>
        public static object Avg(List<Row> rows, Func<Row, object> value)
        {
            var sum = Sum(rows, value);
            return sum == null ? null : Arithmetic('/', sum, (long)(int)Count(rows, value));
        }

        public static object Min(List<Row> rows, Func<Row, object> value)
        {
            object least = null;
            foreach (var row in rows)
            {
                var one = value(row);
                if (one != null && (least == null || CompareValues(one, least) < 0)) least = one;
            }
            return least;
        }

        public static object Max(List<Row> rows, Func<Row, object> value)
        {
            object most = null;
            foreach (var row in rows)
            {
                var one = value(row);
                if (one != null && (most == null || CompareValues(one, most) > 0)) most = one;
            }
            return most;
        }
    }
}
