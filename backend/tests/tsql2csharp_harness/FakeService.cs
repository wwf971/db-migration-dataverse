// A stand-in for Dataverse, for the programs tsql2csharp writes from the examples to run without one
// (tests/test_tsql2csharp.py, TestProgramRuns; doc/s2f_impl_tsql2csharp.md#checking-a-program).
//
//   FakeService   answers RetrieveMultiple(FetchExpression) from rows held here, two rows a page,
//                 applying the filters and the link-entities of the query
//   Table.Row     a row of a table, as the SDK holds it
//
// Each folder beside this file is the harness of one example: rows chosen so that every rule of the
// example decides something, Batch.Run on them, and the CSV file printed for the test to read.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Xml.Linq;
using Microsoft.Xrm.Sdk;
using Microsoft.Xrm.Sdk.Query;

internal sealed class FakeService : IOrganizationService
{
    public readonly Dictionary<string, List<Entity>> Tables = new Dictionary<string, List<Entity>>();
    public readonly List<string> Requests = new List<string>();

    public EntityCollection RetrieveMultiple(QueryBase query)
    {
        var fetch = XDocument.Parse(((FetchExpression)query).Query).Root;
        var entity = fetch.Element("entity");
        var name = entity.Attribute("name").Value;
        Requests.Add(name + " page " + (string)fetch.Attribute("page") + " cookie " + ((string)fetch.Attribute("paging-cookie") ?? "-") + " values " + entity.Descendants("value").Count());
        var rows = new List<Entity>();
        foreach (var row in Tables[name].Where(one => Pass(one, entity.Element("filter"))))
        {
            var candidates = new List<Entity> { row };
            foreach (var link in entity.Elements("link-entity"))
            {
                var next = new List<Entity>();
                foreach (var left in candidates)
                {
                    var matches = Tables[link.Attribute("name").Value].Where(one => Text(Get(one, link.Attribute("from").Value)) == Text(Get(left, link.Attribute("to").Value)) && Get(left, link.Attribute("to").Value) != null && Pass(one, link.Element("filter"))).ToList();
                    foreach (var right in matches)
                    {
                        var joined = Copy(left);
                        foreach (var pair in right.Attributes) joined[link.Attribute("alias").Value + "." + pair.Key] = new AliasedValue(right.LogicalName, pair.Key, pair.Value);
                        foreach (var pair in right.FormattedValues) joined.FormattedValues[link.Attribute("alias").Value + "." + pair.Key] = pair.Value;
                        next.Add(joined);
                    }
                    if (matches.Count == 0 && link.Attribute("link-type").Value == "outer") next.Add(left);
                }
                candidates = next;
            }
            rows.AddRange(candidates);
        }
        const int size = 2;   // small pages, so the paging of the program is run
        var page = (int?)fetch.Attribute("page") ?? 1;
        var answer = new EntityCollection(rows.Skip((page - 1) * size).Take(size).ToList());
        answer.MoreRecords = rows.Count > page * size;
        answer.PagingCookie = answer.MoreRecords ? "<cookie page=\"" + page + "\" />" : null;
        return answer;
    }

    private static Entity Copy(Entity source)
    {
        var copy = new Entity(source.LogicalName, source.Id);
        foreach (var pair in source.Attributes) copy[pair.Key] = pair.Value;
        foreach (var pair in source.FormattedValues) copy.FormattedValues[pair.Key] = pair.Value;
        return copy;
    }

    private static object Get(Entity row, string attribute) { return row.Contains(attribute) ? row[attribute] : null; }

    private static string Text(object value)
    {
        if (value is OptionSetValue) return ((OptionSetValue)value).Value.ToString(CultureInfo.InvariantCulture);
        if (value is EntityReference) return ((EntityReference)value).Id.ToString("D");
        if (value is Guid) return ((Guid)value).ToString("D");
        return Convert.ToString(value, CultureInfo.InvariantCulture);
    }

    private static bool Pass(Entity row, XElement filter)
    {
        if (filter == null) return true;
        var results = filter.Elements("condition").Select(condition => Test(row, condition)).Concat(filter.Elements("filter").Select(inner => Pass(row, inner))).ToList();
        return (string)filter.Attribute("type") == "or" ? results.Any(one => one) : results.All(one => one);
    }

    private static bool Test(Entity row, XElement condition)
    {
        var value = Get(row, condition.Attribute("attribute").Value);
        var wanted = (string)condition.Attribute("value");
        switch (condition.Attribute("operator").Value)
        {
            case "eq": return value != null && Text(value) == wanted;
            // as not-in: a row whose column is empty passes
            case "ne": return value == null || Text(value) != wanted;
            case "in": return value != null && condition.Elements("value").Any(one => string.Equals(one.Value, Text(value), StringComparison.OrdinalIgnoreCase));
            // of Dataverse, a row whose column is empty passes not-in: the query says not-null beside it
            case "not-in": return value == null || !condition.Elements("value").Any(one => string.Equals(one.Value, Text(value), StringComparison.OrdinalIgnoreCase));
            case "ge": return value != null && (DateTime)value >= DateTime.Parse(wanted, CultureInfo.InvariantCulture, DateTimeStyles.AdjustToUniversal);
            case "not-null": return value != null;
            case "null": return value == null;
            default: throw new NotSupportedException("the stand-in has no operator " + condition.Attribute("operator").Value);
        }
    }

    public Guid Create(Entity entity) { throw new NotSupportedException(); }
    public Entity Retrieve(string entityName, Guid id, ColumnSet columnSet) { throw new NotSupportedException(); }
    public void Update(Entity entity) { throw new NotSupportedException(); }
    public void Delete(string entityName, Guid id) { throw new NotSupportedException(); }
    public OrganizationResponse Execute(OrganizationRequest request) { throw new NotSupportedException(); }
    public void Associate(string entityName, Guid entityId, Relationship relationship, EntityReferenceCollection relatedEntities) { throw new NotSupportedException(); }
    public void Disassociate(string entityName, Guid entityId, Relationship relationship, EntityReferenceCollection relatedEntities) { throw new NotSupportedException(); }
}

internal static class Table
{
    /// <summary>A row of a table: its id, then name, value, name, value ...; a name ending in @label is the text shown for the column.</summary>
    public static Entity Row(string table, Guid id, params object[] pairs)
    {
        var row = new Entity(table, id);
        row[table + "id"] = id;
        for (var index = 0; index < pairs.Length; index += 2)
        {
            var name = (string)pairs[index];
            if (name.EndsWith("@label")) row.FormattedValues[name.Substring(0, name.Length - 6)] = (string)pairs[index + 1];
            else if (pairs[index + 1] != null) row[name] = pairs[index + 1];
        }
        return row;
    }
}
