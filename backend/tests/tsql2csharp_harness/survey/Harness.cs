// The program tsql2csharp writes from the example dmt/sql2fetchxml/example/csharp-survey.sql, compiled and run on the
// stand-in for Dataverse (../FakeService.cs).
//
//   Harness       rows chosen so that every rule of the example decides something (a response too old,
//                 one a second outside the 30 days, a survey of another type, an answer removed, a
//                 response with no survey), Batch.Run on them, and the CSV file printed for the test to read
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using CourseSurveyAnswers;
using Microsoft.Xrm.Sdk;

internal static class Harness
{
    private static int Main()
    {
        Console.OutputEncoding = Encoding.UTF8;
        // the clock of the statement is Japan's, whatever this machine's is
        Sql.TimeZone = TimeZoneInfo.FindSystemTimeZoneById("Asia/Tokyo");
        var now = DateTime.UtcNow;
        Guid survey1 = Guid.NewGuid(), survey2 = Guid.NewGuid(), course1 = Guid.NewGuid();
        var response = Enumerable.Range(0, 8).Select(_ => Guid.NewGuid()).ToArray();
        Func<Guid, EntityReference> surveyOf = id => new EntityReference("cr_survey", id);
        Func<string, EntityReference> learnerOf = name => new EntityReference("contact", Guid.NewGuid()) { Name = name };
        // the edge of the 30 days: the day of (modifiedon + 9h) against the day of (now in Japan - 30 days)
        var japanToday = TimeZoneInfo.ConvertTimeFromUtc(now, Sql.TimeZone).Date;
        var edgeIn = DateTime.SpecifyKind(japanToday.AddDays(-30).AddHours(-9), DateTimeKind.Utc);              // 00:00 Japan of the first day kept
        var edgeOut = edgeIn.AddSeconds(-1);                                                                    // 23:59:59 Japan of the day before
        var service = new FakeService();
        service.Tables["cr_survey"] = new List<Entity>
        {
            Table.Row("cr_survey", survey1, "cr_name", "Spring survey", "statuscode", new OptionSetValue(1), "cr_surveytype", new OptionSetValue(100000001)),
            Table.Row("cr_survey", survey2, "cr_name", "Event survey", "statuscode", new OptionSetValue(1), "cr_surveytype", new OptionSetValue(100000002)),
        };
        service.Tables["cr_course"] = new List<Entity> { Table.Row("cr_course", course1, "cr_name", "Intro to SQL") };
        service.Tables["cr_surveyresponse"] = new List<Entity>
        {
            Table.Row("cr_surveyresponse", response[0], "cr_learner", learnerOf("Sato"), "cr_rating", 5, "cr_city", "Osaka", "cr_country", "Japan", "cr_channel", new OptionSetValue(2), "cr_channel@label", "Web",
                "cr_courseid", new EntityReference("cr_course", course1), "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(1),
                "createdon", new DateTime(2026, 11, 1, 20, 30, 0, DateTimeKind.Utc), "modifiedon", now.AddDays(-1)),
            Table.Row("cr_surveyresponse", response[1], "cr_learner", learnerOf("Suzuki"), "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(1),
                "createdon", new DateTime(2026, 11, 2, 3, 0, 0, DateTimeKind.Utc), "modifiedon", now.AddDays(-2)),
            Table.Row("cr_surveyresponse", response[2], "cr_learner", learnerOf("TooOld"), "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(1), "createdon", now.AddDays(-60), "modifiedon", now.AddDays(-40)),
            Table.Row("cr_surveyresponse", response[3], "cr_learner", learnerOf("Inactive"), "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(2), "createdon", now.AddDays(-3), "modifiedon", now.AddDays(-3)),
            Table.Row("cr_surveyresponse", response[4], "cr_learner", learnerOf("OtherSurvey"), "cr_surveyid", surveyOf(survey2), "statuscode", new OptionSetValue(1), "createdon", now.AddDays(-3), "modifiedon", now.AddDays(-3)),
            Table.Row("cr_surveyresponse", response[5], "cr_learner", learnerOf("EdgeIn"), "cr_rating", 2, "cr_country", "Japan", "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(1),
                "createdon", edgeIn, "modifiedon", edgeIn),
            Table.Row("cr_surveyresponse", response[6], "cr_learner", learnerOf("EdgeOut"), "cr_surveyid", surveyOf(survey1), "statuscode", new OptionSetValue(1), "createdon", edgeOut, "modifiedon", edgeOut),
            Table.Row("cr_surveyresponse", response[7], "cr_learner", learnerOf("NoSurvey"), "statuscode", new OptionSetValue(1), "createdon", now.AddDays(-1), "modifiedon", now.AddDays(-1)),
        };
        Func<int, int, string, int, Entity> answer = (index, question, text, state) => Table.Row("cr_surveyanswer", Guid.NewGuid(), "cr_surveyresponseid", new EntityReference("cr_surveyresponse", response[index]),
            "cr_questionno", question, "cr_answer", text, "statecode", new OptionSetValue(state));
        service.Tables["cr_surveyanswer"] = new List<Entity>
        {
            answer(0, 1, "yes", 0), answer(0, 3, "by mail", 0), answer(0, 2, "REMOVED", 1), answer(5, 2, "two", 0), answer(5, 9, "ninth question, no column", 0), answer(2, 1, "of a response not kept", 0),
        };

        var rows = Batch.Run(service, null, text => Console.WriteLine("  " + text));
        Console.WriteLine();
        foreach (var request in service.Requests) Console.WriteLine("request: " + request);
        Console.WriteLine();
        var path = System.IO.Path.Combine(AppContext.BaseDirectory, "out.csv");
        Csv.Write(path, Batch.ColumnList, rows, new UTF8Encoding(false), "label");
        Console.WriteLine(System.IO.File.ReadAllText(path).Replace(response[0].ToString("D").ToUpperInvariant(), "<R0>").Replace(response[1].ToString("D").ToUpperInvariant(), "<R1>").Replace(response[5].ToString("D").ToUpperInvariant(), "<R5>"));
        return 0;
    }
}
