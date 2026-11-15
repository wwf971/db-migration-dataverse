// The program tsql2csharp writes from the example dmt/sql2fetchxml/example/csharp-question.sql, compiled and run on the
// stand-in for Dataverse (../FakeService.cs).
//
//   Harness       rows chosen so that every rule of the example decides something (a survey the pre-filter
//                 drops, a response too old, an answer removed, a feedback form whose questions were asked
//                 in another order than they are held, one that is not active, one never answered),
//                 Batch.Run on them, and the CSV file printed for the test to read
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using Microsoft.Xrm.Sdk;
using SurveyAnswersByQuestion;

internal static class Harness
{
    private const int Numbered = 100000000, Feedback = 100000001;

    private static int Main()
    {
        Console.OutputEncoding = Encoding.UTF8;
        // the clock of the statement is Japan's, whatever this machine's is
        Sql.TimeZone = TimeZoneInfo.FindSystemTimeZoneById("Asia/Tokyo");
        var now = DateTime.UtcNow;
        Guid survey1 = Guid.NewGuid(), survey2 = Guid.NewGuid();
        var response = Enumerable.Range(0, 6).Select(_ => Guid.NewGuid()).ToArray();
        var service = new FakeService();
        service.Tables["cr_survey"] = new List<Entity>
        {
            Table.Row("cr_survey", survey1, "statuscode", new OptionSetValue(1), "cr_surveytype", new OptionSetValue(100000000)),
            Table.Row("cr_survey", survey2, "statuscode", new OptionSetValue(1), "cr_surveytype", new OptionSetValue(100000002)),
        };
        Func<int, Guid, int, int, DateTime, DateTime, Entity> responseOf = (index, survey, form, status, created, modified) => Table.Row("cr_surveyresponse", response[index],
            "cr_surveyid", new EntityReference("cr_survey", survey), "cr_form", new OptionSetValue(form), "statuscode", new OptionSetValue(status), "createdon", created, "modifiedon", modified);
        service.Tables["cr_surveyresponse"] = new List<Entity>
        {
            responseOf(0, survey1, Numbered, 1, new DateTime(2026, 11, 1, 20, 30, 0, DateTimeKind.Utc), now.AddDays(-1)),
            responseOf(1, survey1, Feedback, 1, new DateTime(2026, 11, 2, 3, 0, 0, DateTimeKind.Utc), now.AddDays(-2)),
            responseOf(2, survey2, Numbered, 1, now.AddDays(-1), now.AddDays(-1)),                                        // a survey the pre-filter drops
            responseOf(3, survey1, Numbered, 1, now.AddDays(-60), now.AddDays(-40)),                                      // too old
            responseOf(4, survey1, Feedback, 2, new DateTime(2026, 11, 3, 0, 5, 0, DateTimeKind.Utc), now.AddDays(-3)),   // not active: kept, its questions not asked for
            responseOf(5, survey1, Feedback, 1, new DateTime(2026, 11, 3, 1, 0, 0, DateTimeKind.Utc), now.AddDays(-1)),   // never answered
        };
        var asked = new DateTime(2026, 11, 2, 3, 0, 0, DateTimeKind.Utc);
        Func<int, int?, string, string, int, DateTime, Entity> answer = (index, number, question, text, state, created) => Table.Row("cr_surveyanswer", Guid.NewGuid(),
            "cr_surveyresponseid", new EntityReference("cr_surveyresponse", response[index]), "cr_questionno", number, "cr_question", question, "cr_answer", text,
            "statecode", new OptionSetValue(state), "createdon", created);
        service.Tables["cr_surveyanswer"] = new List<Entity>
        {
            answer(0, 1, "Was it useful?", "yes", 0, asked), answer(0, 3, "How did you hear of it?", "by mail", 0, asked), answer(0, 2, "REMOVED", "removed", 1, asked),
            // held in another order than they were asked in: ROW_NUMBER numbers them by when they were asked
            answer(1, null, "Why did you come?", "curious", 0, asked.AddMinutes(2)), answer(1, null, "How was the room?", "cold", 0, asked.AddMinutes(1)),
            answer(1, null, "A third question, no column", "none", 0, asked.AddMinutes(3)),
            answer(3, 1, "Of a response not kept", "no", 0, asked),
        };

        var rows = Batch.Run(service, null, text => Console.WriteLine("  " + text));
        Console.WriteLine();
        foreach (var request in service.Requests) Console.WriteLine("request: " + request);
        Console.WriteLine();
        var path = System.IO.Path.Combine(AppContext.BaseDirectory, "out.csv");
        Csv.Write(path, Batch.ColumnList, rows, new UTF8Encoding(false), "label");
        var csv = System.IO.File.ReadAllText(path);
        for (var index = 0; index < response.Length; index++) csv = csv.Replace(response[index].ToString("D").ToUpperInvariant(), "<R" + index + ">");
        Console.WriteLine(csv);
        return 0;
    }
}
