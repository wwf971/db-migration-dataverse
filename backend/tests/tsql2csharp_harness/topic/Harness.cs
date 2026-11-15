// The program tsql2csharp writes from the example dmt/sql2fetchxml/example/csharp-topic.sql, compiled and run on the
// stand-in for Dataverse (../FakeService.cs).
//
//   Harness       rows chosen so that every rule of the example decides something (an enrollment a second
//                 before the period, one on its first second, one long after it since no end is given, one
//                 not active, one of no course, a course with several topics), Batch.Run on them, and the
//                 CSV file printed for the test to read
using System;
using System.Collections.Generic;
using System.Text;
using EnrollmentsByTopic;
using Microsoft.Xrm.Sdk;

internal static class Harness
{
    private static int Main()
    {
        Console.OutputEncoding = Encoding.UTF8;
        Guid course1 = Guid.NewGuid(), course2 = Guid.NewGuid(), trainer1 = Guid.NewGuid(), trainer2 = Guid.NewGuid();
        var service = new FakeService();
        service.Tables["systemuser"] = new List<Entity> { Table.Row("systemuser", trainer1, "fullname", "Tanaka"), Table.Row("systemuser", trainer2, "fullname", "Ito") };
        service.Tables["cr_course"] = new List<Entity>
        {
            Table.Row("cr_course", course1, "cr_name", "Intro to SQL", "cr_topics", "sql;data", "cr_trainerid", new EntityReference("systemuser", trainer1)),
            Table.Row("cr_course", course2, "cr_name", "Leadership", "cr_topics", "people", "cr_trainerid", new EntityReference("systemuser", trainer2)),
        };
        // the period starts on 2026-10-01 in Japan: 2026-09-30 15:00 as the database holds it
        var first = new DateTime(2026, 9, 30, 15, 0, 0, DateTimeKind.Utc);
        Func<string, int, string, Guid?, int, DateTime, Entity> enrollment = (learner, level, levelLabel, course, state, created) => Table.Row("cr_enrollment", Guid.NewGuid(),
            "cr_learner", new EntityReference("contact", Guid.NewGuid()) { Name = learner }, "cr_level", new OptionSetValue(level), "cr_level@label", levelLabel,
            "cr_courseid", course == null ? null : new EntityReference("cr_course", course.Value), "statecode", new OptionSetValue(state), "createdon", created);
        service.Tables["cr_enrollment"] = new List<Entity>
        {
            enrollment("Suzuki", 2, "Advanced", course2, 0, first),                       // the first second of the period
            enrollment("TooEarly", 1, "Beginner", course1, 0, first.AddSeconds(-1)),      // the second before it
            enrollment("Sato", 1, "Beginner", course1, 0, first.AddDays(400)),            // long after: no end is given
            enrollment("Inactive", 1, "Beginner", course1, 1, first.AddDays(1)),
            enrollment("NoCourse", 1, "Beginner", null, 0, first.AddDays(1)),             // no course, no topic: no row
        };

        var rows = Batch.Run(service, null, text => Console.WriteLine("  " + text));
        Console.WriteLine();
        foreach (var request in service.Requests) Console.WriteLine("request: " + request);
        Console.WriteLine();
        var path = System.IO.Path.Combine(AppContext.BaseDirectory, "out.csv");
        Csv.Write(path, Batch.ColumnList, rows, new UTF8Encoding(false), "label");
        Console.WriteLine(System.IO.File.ReadAllText(path));
        return 0;
    }
}
