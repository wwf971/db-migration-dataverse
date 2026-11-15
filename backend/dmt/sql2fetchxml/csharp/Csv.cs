// The result written as a CSV file: one line per row, the columns in the order of the SELECT list.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;

namespace {{Namespace}}
{
    /// <summary>A column of the result: its name in the statement, and what a comment beside it calls it.</summary>
    public sealed class Column
    {
        public readonly string Name;
        public readonly string Label;

        public Column(string name, string label)
        {
            Name = name;
            Label = label;
        }
    }

    public static class Csv
    {
        /// <summary>header: name (the names of the columns), label (what their comments call them), none.</summary>
        public static void Write(string path, IList<Column> columns, IList<Row> rows, Encoding encoding, string header)
        {
            var folder = Path.GetDirectoryName(Path.GetFullPath(path));
            if (!string.IsNullOrEmpty(folder)) Directory.CreateDirectory(folder);
            // written beside its place and moved there: a file half written is never taken for the result
            var partial = path + ".partial";
            using (var writer = new StreamWriter(partial, false, encoding))
            {
                writer.NewLine = "\r\n";
                if (!string.Equals(header, "none", StringComparison.OrdinalIgnoreCase))
                {
                    var isLabel = string.Equals(header, "label", StringComparison.OrdinalIgnoreCase);
                    var names = new List<string>();
                    foreach (var column in columns) names.Add(isLabel && !string.IsNullOrEmpty(column.Label) ? column.Label : column.Name);
                    writer.WriteLine(Line(names));
                }
                var values = new List<string>(columns.Count);
                foreach (var row in rows)
                {
                    values.Clear();
                    foreach (var column in columns) values.Add(Sql.ToText(row[column.Name]) ?? "");
                    writer.WriteLine(Line(values));
                }
            }
            if (File.Exists(path)) File.Delete(path);
            File.Move(partial, path);
        }

        private static string Line(IList<string> values)
        {
            var line = new StringBuilder();
            for (var index = 0; index < values.Count; index++)
            {
                if (index > 0) line.Append(',');
                var value = values[index];
                if (value.IndexOfAny(new[] { ',', '"', '\r', '\n' }) >= 0) line.Append('"').Append(value.Replace("\"", "\"\"")).Append('"');
                else line.Append(value);
            }
            return line.ToString();
        }
    }
}
