// The program tsql2javascript writes from the example dmt/sql2fetchxml/example/csharp-picture.sql, run on the
// stand-in for the Web API of Dataverse (../fake-webapi.mjs): ../../tsql2csharp_harness/picture/Harness.cs in JavaScript.
//
//   node harness.mjs {the folder of the program} [the longest address it sends as a GET]
//
//   harness       rows chosen so that every rule of the example decides something (a course nobody is
//                 enrolled in, one with no note, one whose notes are an earlier picture, the latest picture,
//                 a later file that is no picture and a later picture with nothing in it), run on
//                 them, and the CSV text printed for the test to read
import { randomUUID } from 'node:crypto';
import { FakeWebApi, lookup, programLoad, programRun, row } from '../fake-webapi.mjs';

const program = await programLoad(process.argv[2], process.argv[3]);
const [course1, course2, course3] = [randomUUID(), randomUUID(), randomUUID()];
const fake = new FakeWebApi();
fake.table('cr_course', { cr_code: 'String', cr_name: 'String' }, [
  row('cr_course', course1, { cr_code: 'SQL1', cr_name: 'Intro to SQL' }),
  row('cr_course', course2, { cr_code: 'LEAD', cr_name: 'Leadership' }),             // no note
  row('cr_course', course3, { cr_code: 'NONE', cr_name: 'Nobody enrolled' }),
]);
const enrollment = (course, state) => row('cr_enrollment', randomUUID(), { cr_courseid: lookup('cr_course', course), statecode: state });
fake.table('cr_enrollment', { cr_courseid: 'Lookup', statecode: 'State' }, [enrollment(course1, 0), enrollment(course1, 0), enrollment(course2, 0), enrollment(course3, 1)]);
// 20:30:15 as the database holds it: 05:30:15 of the next day in Japan
const added = new Date(Date.UTC(2026, 10, 1, 20, 30, 15));
const minutesAfter = (count) => new Date(added.getTime() + count * 60000);
const note = (course, mime, file, body, created) => row('annotation', randomUUID(), { objectid: lookup('cr_course', course),
  mimetype: mime, filename: file, documentbody: body, createdon: created });
fake.table('annotation', { objectid: 'Lookup', mimetype: 'String', filename: 'String', documentbody: 'Memo', createdon: 'DateTime' }, [
  note(course1, 'image/png', 'first.png', 'AAAA', added),
  note(course1, 'image/jpeg', 'room.final.jpg', 'BBBB', minutesAfter(5)),              // the latest picture
  note(course1, 'application/pdf', 'later.pdf', 'CCCC', minutesAfter(10)),             // later, no picture
  note(course1, 'image/png', 'empty.png', null, minutesAfter(20)),                     // later, a picture with nothing in it
  note(course3, 'image/png', 'of-a-course-nobody-is-enrolled-in.png', 'DDDD', added),
]);

await programRun(program, fake);
