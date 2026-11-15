// The program tsql2javascript writes from the example dmt/sql2fetchxml/example/csharp-survey.sql, run on the
// stand-in for the Web API of Dataverse (../fake-webapi.mjs): ../../tsql2csharp_harness/survey/Harness.cs in JavaScript.
//
//   node harness.mjs {the folder of the program} [the longest address it sends as a GET]
//
//   harness       rows chosen so that every rule of the example decides something (a response too old,
//                 one a second outside the 30 days, a survey of another type, an answer removed, a
//                 response with no survey), run on them, and the CSV text printed for the test to read
import { randomUUID } from 'node:crypto';
import { FakeWebApi, lookup, programLoad, programRun, row } from '../fake-webapi.mjs';

const DAY = 86400000;
const program = await programLoad(process.argv[2], process.argv[3]);
// the clock of the statement is Japan's, whatever this machine's is
program.Sql.timeZone = 'Asia/Tokyo';
const now = new Date();
const daysAgo = (count) => new Date(now.getTime() - count * DAY);
const [survey1, survey2, course1] = [randomUUID(), randomUUID(), randomUUID()];
const response = Array.from({ length: 8 }, () => randomUUID());
const surveyOf = (id) => lookup('cr_survey', id);
const learnerOf = (name) => lookup('contact', randomUUID(), name);
// the edge of the 30 days: the day of (modifiedon + 9h) against the day of (now in Japan - 30 days)
const japan = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Tokyo', year: 'numeric', month: 'numeric', day: 'numeric' })
  .formatToParts(now).map((one) => [one.type, Number(one.value)]));
const edgeIn = new Date(Date.UTC(japan.year, japan.month - 1, japan.day - 30, -9));   // 00:00 Japan of the first day kept
const edgeOut = new Date(edgeIn.getTime() - 1000);                                      // 23:59:59 Japan of the day before
const fake = new FakeWebApi();
fake.table('cr_survey', { cr_name: 'String', statuscode: 'Status', cr_surveytype: 'Picklist' }, [
  row('cr_survey', survey1, { cr_name: 'Spring survey', statuscode: 1, cr_surveytype: 100000001 }),
  row('cr_survey', survey2, { cr_name: 'Event survey', statuscode: 1, cr_surveytype: 100000002 }),
]);
fake.table('cr_course', { cr_name: 'String' }, [row('cr_course', course1, { cr_name: 'Intro to SQL' })]);
fake.table('cr_surveyresponse', {
  cr_learner: 'Lookup', cr_rating: 'Integer', cr_city: 'String', cr_country: 'String', cr_channel: 'Picklist', cr_courseid: 'Lookup', cr_surveyid: 'Lookup',
  statuscode: 'Status', createdon: 'DateTime', modifiedon: 'DateTime',
}, [
  row('cr_surveyresponse', response[0], { cr_learner: learnerOf('Sato'), cr_rating: 5, cr_city: 'Osaka', cr_country: 'Japan', cr_channel: 2, 'cr_channel@label': 'Web',
    cr_courseid: lookup('cr_course', course1), cr_surveyid: surveyOf(survey1), statuscode: 1,
    createdon: new Date(Date.UTC(2026, 10, 1, 20, 30, 0)), modifiedon: daysAgo(1) }),
  row('cr_surveyresponse', response[1], { cr_learner: learnerOf('Suzuki'), cr_surveyid: surveyOf(survey1), statuscode: 1,
    createdon: new Date(Date.UTC(2026, 10, 2, 3, 0, 0)), modifiedon: daysAgo(2) }),
  row('cr_surveyresponse', response[2], { cr_learner: learnerOf('TooOld'), cr_surveyid: surveyOf(survey1), statuscode: 1, createdon: daysAgo(60), modifiedon: daysAgo(40) }),
  row('cr_surveyresponse', response[3], { cr_learner: learnerOf('Inactive'), cr_surveyid: surveyOf(survey1), statuscode: 2, createdon: daysAgo(3), modifiedon: daysAgo(3) }),
  row('cr_surveyresponse', response[4], { cr_learner: learnerOf('OtherSurvey'), cr_surveyid: surveyOf(survey2), statuscode: 1, createdon: daysAgo(3), modifiedon: daysAgo(3) }),
  row('cr_surveyresponse', response[5], { cr_learner: learnerOf('EdgeIn'), cr_rating: 2, cr_country: 'Japan', cr_surveyid: surveyOf(survey1), statuscode: 1,
    createdon: edgeIn, modifiedon: edgeIn }),
  row('cr_surveyresponse', response[6], { cr_learner: learnerOf('EdgeOut'), cr_surveyid: surveyOf(survey1), statuscode: 1, createdon: edgeOut, modifiedon: edgeOut }),
  row('cr_surveyresponse', response[7], { cr_learner: learnerOf('NoSurvey'), statuscode: 1, createdon: daysAgo(1), modifiedon: daysAgo(1) }),
]);
const answer = (index, question, text, state) => row('cr_surveyanswer', randomUUID(), { cr_surveyresponseid: lookup('cr_surveyresponse', response[index]),
  cr_questionno: question, cr_answer: text, statecode: state });
fake.table('cr_surveyanswer', { cr_surveyresponseid: 'Lookup', cr_questionno: 'Integer', cr_answer: 'String', statecode: 'State' }, [
  answer(0, 1, 'yes', 0), answer(0, 3, 'by mail', 0), answer(0, 2, 'REMOVED', 1), answer(5, 2, 'two', 0), answer(5, 9, 'ninth question, no column', 0), answer(2, 1, 'of a response not kept', 0),
]);

await programRun(program, fake, { [response[0]]: '<R0>', [response[1]]: '<R1>', [response[5]]: '<R5>' });
