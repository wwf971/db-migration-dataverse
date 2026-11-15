// The program tsql2javascript writes from the example dmt/sql2fetchxml/example/csharp-question.sql, run on the
// stand-in for the Web API of Dataverse (../fake-webapi.mjs): ../../tsql2csharp_harness/question/Harness.cs in JavaScript.
//
//   node harness.mjs {the folder of the program} [the longest address it sends as a GET]
//
//   harness       rows chosen so that every rule of the example decides something (a survey the pre-filter
//                 drops, a response too old, an answer removed, a feedback form whose questions were asked
//                 in another order than they are held, one that is not active, one never answered),
//                 run on them, and the CSV text printed for the test to read
import { randomUUID } from 'node:crypto';
import { FakeWebApi, lookup, programLoad, programRun, row } from '../fake-webapi.mjs';

const DAY = 86400000;
const NUMBERED = 100000000;
const FEEDBACK = 100000001;
const program = await programLoad(process.argv[2], process.argv[3]);
// the clock of the statement is Japan's, whatever this machine's is
program.Sql.timeZone = 'Asia/Tokyo';
const now = new Date();
const daysAgo = (count) => new Date(now.getTime() - count * DAY);
const [survey1, survey2] = [randomUUID(), randomUUID()];
const response = Array.from({ length: 6 }, () => randomUUID());
const fake = new FakeWebApi();
fake.table('cr_survey', { statuscode: 'Status', cr_surveytype: 'Picklist' }, [
  row('cr_survey', survey1, { statuscode: 1, cr_surveytype: 100000000 }),
  row('cr_survey', survey2, { statuscode: 1, cr_surveytype: 100000002 }),
]);
const responseOf = (index, survey, form, status, created, modified) => row('cr_surveyresponse', response[index], {
  cr_surveyid: lookup('cr_survey', survey), cr_form: form, statuscode: status, createdon: created, modifiedon: modified });
fake.table('cr_surveyresponse', { cr_surveyid: 'Lookup', cr_form: 'Picklist', statuscode: 'Status', createdon: 'DateTime', modifiedon: 'DateTime' }, [
  responseOf(0, survey1, NUMBERED, 1, new Date(Date.UTC(2026, 10, 1, 20, 30, 0)), daysAgo(1)),
  responseOf(1, survey1, FEEDBACK, 1, new Date(Date.UTC(2026, 10, 2, 3, 0, 0)), daysAgo(2)),
  responseOf(2, survey2, NUMBERED, 1, daysAgo(1), daysAgo(1)),                                        // a survey the pre-filter drops
  responseOf(3, survey1, NUMBERED, 1, daysAgo(60), daysAgo(40)),                                      // too old
  responseOf(4, survey1, FEEDBACK, 2, new Date(Date.UTC(2026, 10, 3, 0, 5, 0)), daysAgo(3)),          // not active: kept, its questions not asked for
  responseOf(5, survey1, FEEDBACK, 1, new Date(Date.UTC(2026, 10, 3, 1, 0, 0)), daysAgo(1)),          // never answered
]);
const asked = new Date(Date.UTC(2026, 10, 2, 3, 0, 0));
const minutesAfter = (count) => new Date(asked.getTime() + count * 60000);
const answer = (index, number, question, text, state, created) => row('cr_surveyanswer', randomUUID(), {
  cr_surveyresponseid: lookup('cr_surveyresponse', response[index]), cr_questionno: number, cr_question: question, cr_answer: text,
  statecode: state, createdon: created });
fake.table('cr_surveyanswer', { cr_surveyresponseid: 'Lookup', cr_questionno: 'Integer', cr_question: 'String', cr_answer: 'String', statecode: 'State', createdon: 'DateTime' }, [
  answer(0, 1, 'Was it useful?', 'yes', 0, asked), answer(0, 3, 'How did you hear of it?', 'by mail', 0, asked), answer(0, 2, 'REMOVED', 'removed', 1, asked),
  // held in another order than they were asked in: ROW_NUMBER numbers them by when they were asked
  answer(1, null, 'Why did you come?', 'curious', 0, minutesAfter(2)), answer(1, null, 'How was the room?', 'cold', 0, minutesAfter(1)),
  answer(1, null, 'A third question, no column', 'none', 0, minutesAfter(3)),
  answer(3, 1, 'Of a response not kept', 'no', 0, asked),
]);

await programRun(program, fake, Object.fromEntries(response.map((id, index) => [id, `<R${index}>`])));
