// The program tsql2javascript writes from the example dmt/sql2fetchxml/example/csharp-topic.sql, run on the
// stand-in for the Web API of Dataverse (../fake-webapi.mjs): ../../tsql2csharp_harness/topic/Harness.cs in JavaScript.
//
//   node harness.mjs {the folder of the program} [the longest address it sends as a GET]
//
//   harness       rows chosen so that every rule of the example decides something (an enrollment a second
//                 before the period, one on its first second, one long after it since no end is given, one
//                 not active, one of no course, a course with several topics), run on them, and the
//                 CSV text printed for the test to read
import { randomUUID } from 'node:crypto';
import { FakeWebApi, lookup, programLoad, programRun, row } from '../fake-webapi.mjs';

const DAY = 86400000;
const program = await programLoad(process.argv[2], process.argv[3]);
const [course1, course2, trainer1, trainer2] = [randomUUID(), randomUUID(), randomUUID(), randomUUID()];
const fake = new FakeWebApi();
fake.table('systemuser', { fullname: 'String' }, [row('systemuser', trainer1, { fullname: 'Tanaka' }), row('systemuser', trainer2, { fullname: 'Ito' })]);
fake.table('cr_course', { cr_name: 'String', cr_topics: 'String', cr_trainerid: 'Lookup' }, [
  row('cr_course', course1, { cr_name: 'Intro to SQL', cr_topics: 'sql;data', cr_trainerid: lookup('systemuser', trainer1) }),
  row('cr_course', course2, { cr_name: 'Leadership', cr_topics: 'people', cr_trainerid: lookup('systemuser', trainer2) }),
]);
// the period starts on 2026-10-01 in Japan: 2026-09-30 15:00 as the database holds it
const first = new Date(Date.UTC(2026, 8, 30, 15, 0, 0));
const after = (milliseconds) => new Date(first.getTime() + milliseconds);
const enrollment = (learner, level, levelLabel, course, state, created) => row('cr_enrollment', randomUUID(), {
  cr_learner: lookup('contact', randomUUID(), learner), cr_level: level, 'cr_level@label': levelLabel,
  cr_courseid: course == null ? null : lookup('cr_course', course), statecode: state, createdon: created });
fake.table('cr_enrollment', { cr_learner: 'Lookup', cr_level: 'Picklist', cr_courseid: 'Lookup', statecode: 'State', createdon: 'DateTime' }, [
  enrollment('Suzuki', 2, 'Advanced', course2, 0, first),                       // the first second of the period
  enrollment('TooEarly', 1, 'Beginner', course1, 0, after(-1000)),              // the second before it
  enrollment('Sato', 1, 'Beginner', course1, 0, after(400 * DAY)),              // long after: no end is given
  enrollment('Inactive', 1, 'Beginner', course1, 1, after(DAY)),
  enrollment('NoCourse', 1, 'Beginner', null, 0, after(DAY)),                   // no course, no topic: no row
]);

await programRun(program, fake);
