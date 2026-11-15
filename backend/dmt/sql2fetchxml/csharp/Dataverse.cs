// Reading Dataverse for the steps of Batch.cs: a FetchXML query sent through the SDK
// (IOrganizationService.RetrieveMultiple), every page of its answer, as rows.
//
//   a row        Row: the columns of the first table as "alias.column", those of a linked table as
//                "alias.column" too (the alias its link-entity has in the query). A table read once
//                for several joins has no alias yet: its columns are "column", and each join names them
//   a value      as SQL Server holds it: a choice is its number (int), a lookup the id of the row it
//                points at (Guid), money a decimal; a date and time is in UTC
//   a label      what the database views call {column}name (the text of a choice, the name of the
//                row a lookup points at): "alias.column@label"
//
// Written once for every batch made by tsql2csharp: what is particular to this batch is in Batch.cs.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Security;
using System.Text;
using System.Xml.Linq;
using Microsoft.Xrm.Sdk;
using Microsoft.Xrm.Sdk.Query;

namespace {{Namespace}}
{
    public static class Dataverse
    {
        /// <summary>The rows of a page: the most Dataverse answers at once.</summary>
        public const int PageSize = 5000;

        /// <summary>The keys of one request of a read by key: a query cannot name any number of values.</summary>
        public const int KeyChunkSize = 500;

        public const string LabelSuffix = "@label";

        /// <summary>
        /// The connection of the batch, of a connection string of the SDK:
        ///   online        AuthType=ClientSecret;Url=https://org.crm.dynamics.com;ClientId=...;ClientSecret=...
        ///   on-premises   AuthType=AD;Url=http://server/org;Domain=...;Username=...;Password=...   (.NET Framework only)
        /// </summary>
        public static IOrganizationService Connect(string connectionString)
        {
#if NETFRAMEWORK
            var client = new Microsoft.Xrm.Tooling.Connector.CrmServiceClient(connectionString);
            if (!client.IsReady) throw new InvalidOperationException("The connection to Dataverse failed: " + client.LastCrmError, client.LastCrmException);
            return client;
#else
            var client = new Microsoft.PowerPlatform.Dataverse.Client.ServiceClient(connectionString);
            if (!client.IsReady) throw new InvalidOperationException("The connection to Dataverse failed: " + client.LastError, client.LastException);
            return client;
#endif
        }

        /// <summary>
        /// Every row a FetchXML query answers.
        /// rootAlias: what the columns of its first table are called in the rows ("alias.column"); "" when
        /// the rows are those of a table read once for several joins, each of which names them itself.
        /// parameters: the values that stand in the query as {name}; a NULL among them answers no row,
        /// since a comparison with NULL is never true.
        /// isPagingCookie: false for a query whose link-entity can find several rows for one: the
        /// pages are then asked for by their number alone (a paging cookie can lose rows there).
        /// </summary>
        public static List<Row> Read(IOrganizationService service, string fetchXml, string rootAlias, IDictionary<string, object> parameters, bool isPagingCookie)
        {
            var rows = new List<Row>();
            var text = Fill(fetchXml, parameters);
            if (text != null) ReadPages(service, text, rootAlias, isPagingCookie, rows);
            return rows;
        }

        /// <summary>
        /// The rows of a query whose column is one of the keys: the query holds {keys} as the values of
        /// an "in" condition, and is sent once per KeyChunkSize keys. No key, no request.
        /// </summary>
        public static List<Row> ReadByKey(IOrganizationService service, string fetchXml, string rootAlias, IList<object> keys, IDictionary<string, object> parameters, bool isPagingCookie)
        {
            var rows = new List<Row>();
            var text = Fill(fetchXml, parameters);
            if (text == null) return rows;
            const string place = "<value>{keys}</value>";
            if (text.IndexOf(place, StringComparison.Ordinal) < 0) throw new InvalidOperationException("The query read by key has no " + place + ".");
            for (var start = 0; start < keys.Count; start += KeyChunkSize)
            {
                var values = new StringBuilder();
                for (var index = start; index < keys.Count && index < start + KeyChunkSize; index++)
                {
                    values.Append("<value>").Append(SecurityElement.Escape(ValueText(keys[index]))).Append("</value>");
                }
                ReadPages(service, text.Replace(place, values.ToString()), rootAlias, isPagingCookie, rows);
            }
            return rows;
        }

        /// <summary>A value as a FetchXML condition takes it. A date and time is written in UTC, with Z: the query then reads it as the database holds it.</summary>
        public static string ValueText(object value)
        {
            if (value is DateTime) return ((DateTime)value).ToString("yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture) + "Z";
            if (value is Guid) return ((Guid)value).ToString("D");
            if (value is bool) return (bool)value ? "1" : "0";
            return Sql.ToText(value);
        }

        /// <summary>
        /// The bound a read tests in place of "column &gt;= value": the same value, a date and time one
        /// second earlier (a query compares to the second). It only narrows what is read: the step
        /// after the read tests exactly.
        /// </summary>
        public static object Low(object value)
        {
            return value is DateTime ? ((DateTime)value).AddSeconds(-1) : value;
        }

        /// <summary>The bound a read tests in place of "column &lt;= value": a date and time one second later.</summary>
        public static object High(object value)
        {
            return value is DateTime ? ((DateTime)value).AddSeconds(1) : value;
        }

        // The query with its {name} places filled; null when a value is NULL (no row can pass).
        private static string Fill(string fetchXml, IDictionary<string, object> parameters)
        {
            var text = fetchXml;
            if (parameters == null) return text;
            foreach (var pair in parameters)
            {
                if (pair.Value == null) return null;
                text = text.Replace("{" + pair.Key + "}", SecurityElement.Escape(ValueText(pair.Value)));
            }
            return text;
        }

        private static void ReadPages(IOrganizationService service, string fetchXml, string rootAlias, bool isPagingCookie, List<Row> rows)
        {
            var document = XDocument.Parse(fetchXml);
            var fetch = document.Root;
            // a query with top answers its rows at once, and takes no page
            var isPaged = fetch.Attribute("top") == null;
            if (isPaged) fetch.SetAttributeValue("count", PageSize);
            var page = 1;
            while (true)
            {
                if (isPaged) fetch.SetAttributeValue("page", page);
                var answer = service.RetrieveMultiple(new FetchExpression(document.ToString(SaveOptions.DisableFormatting)));
                foreach (var entity in answer.Entities) rows.Add(ToRow(entity, rootAlias));
                if (!isPaged || !answer.MoreRecords) break;
                page++;
                if (isPagingCookie && !string.IsNullOrEmpty(answer.PagingCookie)) fetch.SetAttributeValue("paging-cookie", answer.PagingCookie);
            }
        }

        /// <summary>A row of the answer of the SDK as a Row.</summary>
        public static Row ToRow(Entity entity, string rootAlias)
        {
            var row = new Row();
            foreach (var pair in entity.Attributes)
            {
                // a column of a linked table comes as "alias.column", holding an AliasedValue
                var name = Name(pair.Key, rootAlias);
                var value = pair.Value;
                var aliased = value as AliasedValue;
                if (aliased != null) value = aliased.Value;
                var reference = value as EntityReference;
                if (reference != null && reference.Name != null) row[name + LabelSuffix] = reference.Name;
                row[name] = Plain(value);
            }
            foreach (var pair in entity.FormattedValues)
            {
                row[Name(pair.Key, rootAlias) + LabelSuffix] = pair.Value;
            }
            return row;
        }

        // What a column of the answer is called in a row: a column of a linked table comes as "alias.column" already.
        private static string Name(string column, string rootAlias)
        {
            return column.IndexOf('.') >= 0 || rootAlias.Length == 0 ? column : rootAlias + "." + column;
        }

        // A value of the SDK as SQL Server holds it in the column.
        private static object Plain(object value)
        {
            var choice = value as OptionSetValue;
            if (choice != null) return choice.Value;
            var reference = value as EntityReference;
            if (reference != null) return reference.Id;
            var money = value as Money;
            if (money != null) return money.Value;
            var choices = value as OptionSetValueCollection;
            if (choices != null)
            {
                // several choices: their numbers, as the database writes them in one text
                var text = new StringBuilder();
                foreach (var one in choices) text.Append(text.Length > 0 ? "," : "").Append(one.Value.ToString(CultureInfo.InvariantCulture));
                return text.ToString();
            }
            return value;
        }
    }
}
