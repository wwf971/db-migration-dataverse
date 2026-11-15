// Rows as the steps of the batch pass them on: a row, and what a step does with a list of rows
// (join, group, sort) the way SQL does it. Written once for every batch made by tsql2csharp:
// what is particular to this batch is in Batch.cs.
using System;
using System.Collections.Generic;

namespace {{Namespace}}
{
    /// <summary>
    /// One row: the values of its columns by name (the case of a name does not matter).
    /// A column the row does not have is NULL, as a column of Dataverse that is empty is not answered.
    /// A row is not changed once a step has answered it: steps share rows.
    /// </summary>
    public sealed class Row
    {
        private readonly Dictionary<string, object> valueByName = new Dictionary<string, object>(StringComparer.OrdinalIgnoreCase);

        public object this[string name]
        {
            get
            {
                object value;
                return valueByName.TryGetValue(name, out value) ? value : null;
            }
            set { valueByName[name] = value; }
        }

        public IEnumerable<KeyValuePair<string, object>> Pairs
        {
            get { return valueByName; }
        }
    }

    public enum JoinKind
    {
        Inner,
        Left,
        Cross
    }

    /// <summary>The rows of one group of GROUP BY. First: one of them, for what is the same in all (what is grouped by).</summary>
    public sealed class RowGroup
    {
        public readonly Row First;
        public readonly List<Row> Rows = new List<Row>();

        public RowGroup(Row first)
        {
            First = first;
        }
    }

    /// <summary>A column ORDER BY sorts by.</summary>
    public sealed class OrderKey
    {
        public readonly string Column;
        public readonly bool IsDescending;

        public OrderKey(string column, bool isDescending)
        {
            Column = column;
            IsDescending = isDescending;
        }
    }

    /// <summary>What a window function numbers the rows of a partition by.</summary>
    public enum WindowKind
    {
        /// <summary>ROW_NUMBER: 1, 2, 3 ... whatever the rows hold.</summary>
        RowNumber,
        /// <summary>RANK: rows equal in the order have the same number, and the numbers after them are skipped (1, 1, 3).</summary>
        Rank,
        /// <summary>DENSE_RANK: rows equal in the order have the same number, and none is skipped (1, 1, 2).</summary>
        DenseRank
    }

    /// <summary>A value ORDER BY of OVER sorts by.</summary>
    public sealed class WindowOrder
    {
        public readonly Func<Row, object> Value;
        public readonly bool IsDescending;

        public WindowOrder(Func<Row, object> value, bool isDescending)
        {
            Value = value;
            IsDescending = isDescending;
        }
    }

    public static class Rows
    {
        private static readonly List<Row> None = new List<Row>();

        /// <summary>The same rows, each column named prefix + name: the rows of a query in FROM, under its alias.</summary>
        public static List<Row> Prefix(List<Row> rows, string prefix)
        {
            var result = new List<Row>(rows.Count);
            foreach (var row in rows) result.Add(Merge(null, row, prefix));
            return result;
        }

        /// <summary>The rows that pass a test, in their order.</summary>
        public static List<Row> Where(List<Row> rows, Func<Row, bool> test)
        {
            var result = new List<Row>();
            foreach (var row in rows)
            {
                if (test(row)) result.Add(row);
            }
            return result;
        }

        /// <summary>
        /// JOIN: each row of the left side with each row of the right side that has the same key and
        /// passes the test. A key holding NULL equals nothing, as in SQL. Left: a row of the left side
        /// that finds none is kept, the columns of the right side NULL.
        /// leftKey, rightKey: null when ON names no equal values (every pair of rows is tested).
        /// on: the rest of ON, tested on the joined row; null when there is none.
        /// </summary>
        public static List<Row> Join(List<Row> left, List<Row> right, string rightPrefix, JoinKind kind,
            Func<Row, object[]> leftKey, Func<Row, object[]> rightKey, Func<Row, bool> on)
        {
            Dictionary<string, List<Row>> rightByKey = null;
            if (leftKey != null && rightKey != null)
            {
                rightByKey = new Dictionary<string, List<Row>>(StringComparer.Ordinal);
                foreach (var row in right)
                {
                    var key = Sql.KeyText(rightKey(row), false);
                    if (key == null) continue;
                    List<Row> list;
                    if (!rightByKey.TryGetValue(key, out list))
                    {
                        list = new List<Row>();
                        rightByKey[key] = list;
                    }
                    list.Add(row);
                }
            }
            var result = new List<Row>();
            foreach (var leftRow in left)
            {
                var candidates = right;
                if (rightByKey != null)
                {
                    var key = Sql.KeyText(leftKey(leftRow), false);
                    if (key == null || !rightByKey.TryGetValue(key, out candidates)) candidates = None;
                }
                var isMatched = false;
                foreach (var rightRow in candidates)
                {
                    var merged = Merge(leftRow, rightRow, rightPrefix);
                    if (on != null && !on(merged)) continue;
                    isMatched = true;
                    result.Add(merged);
                }
                // the columns of the right side are missing from the row: NULL
                if (!isMatched && kind == JoinKind.Left) result.Add(leftRow);
            }
            return result;
        }

        /// <summary>GROUP BY: the rows that have the same key, in the order their first row comes. NULL keys are one group.</summary>
        public static List<RowGroup> Group(List<Row> rows, Func<Row, object[]> key)
        {
            var groups = new List<RowGroup>();
            var groupByKey = new Dictionary<string, RowGroup>(StringComparer.Ordinal);
            foreach (var row in rows)
            {
                var text = Sql.KeyText(key(row), true);
                RowGroup group;
                if (!groupByKey.TryGetValue(text, out group))
                {
                    group = new RowGroup(row);
                    groupByKey[text] = group;
                    groups.Add(group);
                }
                group.Rows.Add(row);
            }
            return groups;
        }

        /// <summary>Aggregates without GROUP BY: every row is one group, which is there even when there is no row.</summary>
        public static List<RowGroup> GroupAll(List<Row> rows)
        {
            var group = new RowGroup(rows.Count > 0 ? rows[0] : new Row());
            group.Rows.AddRange(rows);
            return new List<RowGroup> { group };
        }

        /// <summary>
        /// EXISTS (SELECT ... WHERE its column = a column of the row AND ...), and value IN (SELECT ...):
        /// the same rows in the same order, each with one more column holding what the test answers for
        /// it, which the step after this one reads.
        ///   EXISTS   true when a row of the other side has the same key and passes the test, else false
        ///   IN       (value and otherValue given) true when such a row holds the value; unknown (NULL)
        ///            when none does and the value, or what one of them holds, is NULL; else false
        /// key, otherKey: null when the query names no equal values (every row of the other side is tested).
        /// on: the rest of what the query tests of the row, on the row joined with a row of the other
        /// side (its columns called otherPrefix + name); null when there is none.
        /// </summary>
        public static List<Row> Exists(List<Row> rows, List<Row> other, string column, string otherPrefix,
            Func<Row, object[]> key, Func<Row, object[]> otherKey, Func<Row, bool> on, Func<Row, object> value = null, Func<Row, object> otherValue = null)
        {
            Dictionary<string, List<Row>> otherByKey = null;
            if (key != null && otherKey != null)
            {
                otherByKey = new Dictionary<string, List<Row>>(StringComparer.Ordinal);
                foreach (var row in other)
                {
                    var text = Sql.KeyText(otherKey(row), false);
                    if (text == null) continue;
                    List<Row> list;
                    if (!otherByKey.TryGetValue(text, out list))
                    {
                        list = new List<Row>();
                        otherByKey[text] = list;
                    }
                    list.Add(row);
                }
            }
            var result = new List<Row>(rows.Count);
            foreach (var row in rows)
            {
                var candidates = other;
                if (otherByKey != null)
                {
                    var text = Sql.KeyText(key(row), false);
                    if (text == null || !otherByKey.TryGetValue(text, out candidates)) candidates = None;
                }
                bool? answer = false;
                var wanted = value == null ? null : value(row);
                foreach (var otherRow in candidates)
                {
                    if (on != null && !on(Merge(row, otherRow, otherPrefix))) continue;
                    var equal = value == null ? true : Sql.Eq(wanted, otherValue(otherRow));
                    if (equal == true)
                    {
                        answer = true;
                        break;
                    }
                    if (equal == null) answer = null;
                }
                var copy = Merge(null, row, "");
                copy[column] = answer;
                result.Add(copy);
            }
            return result;
        }

        /// <summary>
        /// CROSS APPLY STRING_SPLIT(text, separator): each row once per part of its text, with one more
        /// column holding the part. An empty text is one empty part, as in SQL Server. A row whose text
        /// (or the separator) is NULL has no part: it is left out, or kept with the column NULL (isOuter:
        /// OUTER APPLY).
        /// </summary>
        public static List<Row> Split(List<Row> rows, string column, Func<Row, object> text, object separator, bool isOuter)
        {
            var result = new List<Row>();
            var separators = separator == null ? null : new[] { Sql.ToText(separator) };
            foreach (var row in rows)
            {
                var value = text(row);
                if (value == null || separators == null)
                {
                    if (isOuter) result.Add(row);
                    continue;
                }
                foreach (var part in Sql.ToText(value).Split(separators, StringSplitOptions.None))
                {
                    var copy = Merge(null, row, "");
                    copy[column] = part;
                    result.Add(copy);
                }
            }
            return result;
        }

        /// <summary>
        /// ROW_NUMBER(), RANK(), DENSE_RANK() OVER (PARTITION BY ... ORDER BY ...): the same rows in the
        /// same order, each with one more column holding its number among the rows of its partition, in
        /// the order named. NULL comes first, as in SQL Server; rows equal in the order are numbered in
        /// the order they come in (ROW_NUMBER), SQL Server promising none.
        /// partition: null when OVER names none (every row is of one partition).
        /// </summary>
        public static List<Row> Number(List<Row> rows, string column, WindowKind kind, Func<Row, object[]> partition, params WindowOrder[] order)
        {
            var numbers = new long[rows.Count];
            foreach (var members in Partitions(rows, partition))
            {
                var values = new object[members.Count][];
                for (var index = 0; index < members.Count; index++)
                {
                    values[index] = new object[order.Length];
                    for (var at = 0; at < order.Length; at++) values[index][at] = order[at].Value(rows[members[index]]);
                }
                Comparison<int> compare = (a, b) =>
                {
                    for (var at = 0; at < order.Length; at++)
                    {
                        var compared = Sql.CompareForOrder(values[a][at], values[b][at]);
                        if (compared != 0) return order[at].IsDescending ? -compared : compared;
                    }
                    return 0;
                };
                var sorted = new int[members.Count];
                for (var index = 0; index < sorted.Length; index++) sorted[index] = index;
                Array.Sort(sorted, (a, b) =>
                {
                    var compared = compare(a, b);
                    return compared != 0 ? compared : a.CompareTo(b);
                });
                long rank = 0, dense = 0;
                for (var index = 0; index < sorted.Length; index++)
                {
                    if (index == 0 || compare(sorted[index - 1], sorted[index]) != 0)
                    {
                        rank = index + 1;
                        dense++;
                    }
                    numbers[members[sorted[index]]] = kind == WindowKind.RowNumber ? index + 1 : kind == WindowKind.Rank ? rank : dense;
                }
            }
            var result = new List<Row>(rows.Count);
            for (var index = 0; index < rows.Count; index++)
            {
                var row = Merge(null, rows[index], "");
                row[column] = numbers[index];
                result.Add(row);
            }
            return result;
        }

        /// <summary>
        /// An aggregate OVER (PARTITION BY ...): the same rows in the same order, each with one more
        /// column holding what the aggregate answers over the rows of its partition.
        /// </summary>
        public static List<Row> Over(List<Row> rows, string column, Func<Row, object[]> partition, Func<RowGroup, object> value)
        {
            var values = new object[rows.Count];
            foreach (var members in Partitions(rows, partition))
            {
                var group = new RowGroup(rows[members[0]]);
                foreach (var index in members) group.Rows.Add(rows[index]);
                var one = value(group);
                foreach (var index in members) values[index] = one;
            }
            var result = new List<Row>(rows.Count);
            for (var index = 0; index < rows.Count; index++)
            {
                var row = Merge(null, rows[index], "");
                row[column] = values[index];
                result.Add(row);
            }
            return result;
        }

        // The places of the rows of each partition, in the order the rows come in. NULL is a value like another.
        private static List<List<int>> Partitions(List<Row> rows, Func<Row, object[]> partition)
        {
            var list = new List<List<int>>();
            var byKey = new Dictionary<string, List<int>>(StringComparer.Ordinal);
            for (var index = 0; index < rows.Count; index++)
            {
                var key = partition == null ? "" : Sql.KeyText(partition(rows[index]), true);
                List<int> members;
                if (!byKey.TryGetValue(key, out members))
                {
                    members = new List<int>();
                    byKey[key] = members;
                    list.Add(members);
                }
                members.Add(index);
            }
            return list;
        }

        /// <summary>DISTINCT: the first of the rows that have the same values in these columns.</summary>
        public static List<Row> Distinct(List<Row> rows, params string[] columns)
        {
            var result = new List<Row>();
            var seen = new HashSet<string>(StringComparer.Ordinal);
            var values = new object[columns.Length];
            foreach (var row in rows)
            {
                for (var index = 0; index < columns.Length; index++) values[index] = row[columns[index]];
                if (seen.Add(Sql.KeyText(values, true))) result.Add(row);
            }
            return result;
        }

        /// <summary>ORDER BY: NULL comes first, as in SQL Server; rows that are equal keep their order.</summary>
        public static List<Row> OrderBy(List<Row> rows, params OrderKey[] keys)
        {
            var order = new int[rows.Count];
            for (var index = 0; index < order.Length; index++) order[index] = index;
            Array.Sort(order, (a, b) =>
            {
                foreach (var key in keys)
                {
                    var compared = Sql.CompareForOrder(rows[a][key.Column], rows[b][key.Column]);
                    if (compared != 0) return key.IsDescending ? -compared : compared;
                }
                return a.CompareTo(b);
            });
            var result = new List<Row>(rows.Count);
            foreach (var index in order) result.Add(rows[index]);
            return result;
        }

        /// <summary>TOP: the first rows.</summary>
        public static List<Row> Top(List<Row> rows, object count)
        {
            var limit = count == null ? 0 : Sql.ToInt(count);
            return limit >= rows.Count ? rows : rows.GetRange(0, Math.Max(0, limit));
        }

        /// <summary>The different values of a key in the rows, NULL left out: what a read by key asks for.</summary>
        public static List<object> Keys(List<Row> rows, Func<Row, object> key)
        {
            var result = new List<object>();
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var row in rows)
            {
                var value = key(row);
                if (value != null && seen.Add(Sql.KeyText(new[] { value }, false))) result.Add(value);
            }
            return result;
        }

        private static Row Merge(Row left, Row right, string rightPrefix)
        {
            var merged = new Row();
            if (left != null)
            {
                foreach (var pair in left.Pairs) merged[pair.Key] = pair.Value;
            }
            foreach (var pair in right.Pairs) merged[rightPrefix + pair.Key] = pair.Value;
            return merged;
        }
    }
}
