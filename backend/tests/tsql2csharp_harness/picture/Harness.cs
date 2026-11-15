// The program tsql2csharp writes from the example dmt/sql2fetchxml/example/csharp-picture.sql, compiled and run on the
// stand-in for Dataverse (../FakeService.cs).
//
//   Harness       rows chosen so that every rule of the example decides something (a course nobody is
//                 enrolled in, one with no note, one whose notes are an earlier picture, the latest picture,
//                 a later file that is no picture and a later picture with nothing in it), Batch.Run on
//                 them, and the CSV file printed for the test to read
using System;
using System.Collections.Generic;
using System.Text;
using CoursesWithTheirLatestPicture;
using Microsoft.Xrm.Sdk;

internal static class Harness
{
    private static int Main()
    {
        Console.OutputEncoding = Encoding.UTF8;
        Guid course1 = Guid.NewGuid(), course2 = Guid.NewGuid(), course3 = Guid.NewGuid();
        var service = new FakeService();
        service.Tables["cr_course"] = new List<Entity>
        {
            Table.Row("cr_course", course1, "cr_code", "SQL1", "cr_name", "Intro to SQL"),
            Table.Row("cr_course", course2, "cr_code", "LEAD", "cr_name", "Leadership"),             // no note
            Table.Row("cr_course", course3, "cr_code", "NONE", "cr_name", "Nobody enrolled"),
        };
        Func<Guid, int, Entity> enrollment = (course, state) => Table.Row("cr_enrollment", Guid.NewGuid(), "cr_courseid", new EntityReference("cr_course", course), "statecode", new OptionSetValue(state));
        service.Tables["cr_enrollment"] = new List<Entity> { enrollment(course1, 0), enrollment(course1, 0), enrollment(course2, 0), enrollment(course3, 1) };
        // 20:30:15 as the database holds it: 05:30:15 of the next day in Japan
        var added = new DateTime(2026, 11, 1, 20, 30, 15, DateTimeKind.Utc);
        Func<Guid, string, string, string, DateTime, Entity> note = (course, mime, file, body, created) => Table.Row("annotation", Guid.NewGuid(), "objectid", new EntityReference("cr_course", course),
            "mimetype", mime, "filename", file, "documentbody", body, "createdon", created);
        service.Tables["annotation"] = new List<Entity>
        {
            note(course1, "image/png", "first.png", "AAAA", added),
            note(course1, "image/jpeg", "room.final.jpg", "BBBB", added.AddMinutes(5)),              // the latest picture
            note(course1, "application/pdf", "later.pdf", "CCCC", added.AddMinutes(10)),             // later, no picture
            note(course1, "image/png", "empty.png", null, added.AddMinutes(20)),                     // later, a picture with nothing in it
            note(course3, "image/png", "of-a-course-nobody-is-enrolled-in.png", "DDDD", added),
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
