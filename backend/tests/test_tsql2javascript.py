"""tsql2javascript: the plan of a T-SQL batch written as a JavaScript program of Node.js that reads Dataverse
through its Web API; the files it is written as, and the program run on a stand-in for the Web API
(tests/tsql2javascript_harness/) answering what the C# program answers on the same rows."""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from dmt.api.registry import api_call
from dmt.sql2fetchxml.example import example_get, example_list
from dmt.sql2fetchxml.tsql2csharp import file_bytes
from dmt.sql2fetchxml.tsql2javascript import tsql2javascript

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS_DIR = os.path.join(HERE, 'tsql2javascript_harness')
# the examples of C# are the examples of JavaScript: the same plan, another writer
EXAMPLE = example_get('csharp-survey')['sql']
EXAMPLE_QUESTION = example_get('csharp-question')['sql']
EXAMPLE_TOPIC = example_get('csharp-topic')['sql']
EXAMPLE_PICTURE = example_get('csharp-picture')['sql']
RUNTIME_FILE_LIST = ['runtime/rows.js', 'runtime/sql.js', 'runtime/dataverse.js', 'runtime/query.js', 'runtime/csv.js', 'runtime/settings.js']


def file_of(out: dict, path: str) -> str:
    return next(one['text'] for one in out['fileList'] if one['path'] == path)


NODE_SKIP = 'no Node.js 18 or later on this machine (node on the path, or DMT_NODE): the program is checked as text only'


def node_find() -> str:
    """the node of this machine (DMT_NODE, else the one on the path) when it runs and is Node.js 18 or later
    (which has fetch), else ''"""
    node = os.environ.get('DMT_NODE') or shutil.which('node') or ''
    if not node:
        return ''
    try:
        done = subprocess.run([node, '--version'], capture_output=True, text=True, timeout=30)
    except OSError:
        return ''
    found = re.match(r'v(\d+)\.', done.stdout.strip())
    return node if found and int(found.group(1)) >= 18 else ''


def folder_write(out: dict, root: str) -> str:
    """the files of a conversion written as the export writes them: {root}/{Name}"""
    folder = os.path.join(root, out['name'])
    for one in out['fileList']:
        path = os.path.join(folder, *one['path'].split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(file_bytes(one))
    return folder


class TestFiles(unittest.TestCase):
    """the files of the program of every example, as text: nothing is run"""

    def test_every_example_is_written(self):
        for example in example_list('csharp'):
            out = tsql2javascript(example['sql'], example['name'])
            self.assertTrue(out['isConverted'], (example['id'], out['problemList']))
            path_list = [one['path'] for one in out['fileList']]
            self.assertEqual(path_list[:4], ['README.md', 'package.json', 'main.js', 'batch.js'], example['id'])
            # one query per read, beside the program, as the plan names it
            self.assertEqual([one for one in path_list if one.startswith('query/')], [read['file'] for read in out['plan']['readList']], example['id'])
            for read in out['plan']['readList']:
                self.assertTrue(read['file'].endswith('.fetchxml'))
                self.assertTrue(file_of(out, read['file']).startswith('<fetch'), read['file'])
            self.assertEqual([one for one in path_list if one.startswith('runtime/')], RUNTIME_FILE_LIST, example['id'])
            for path in ('batch.settings', 'plan.json', 'source/original.sql'):
                self.assertIn(path, path_list)
            package = json.loads(file_of(out, 'package.json'))
            self.assertEqual((package['type'], package['main'], package['scripts']['start']), ('module', 'main.js', 'node main.js'), example['id'])
            self.assertNotIn('dependencies', package)
            main = file_of(out, 'main.js')
            self.assertNotIn('{{', main)
            self.assertIn("import { columnList, run } from './batch.js';", main)
            batch = file_of(out, 'batch.js')
            self.assertIn('export const columnList = [', batch)
            self.assertIn('export async function run(service, settings, log) {', batch)
            # batch.js needs nothing but its runtime
            self.assertEqual(sorted(set(re.findall(r"^import .* from '([^']+)';$", batch, re.M))),
                             ['./runtime/dataverse.js', './runtime/query.js', './runtime/rows.js', './runtime/sql.js'], example['id'])
            # JavaScript is written without the mark of utf-8 (a C# source has it)
            for one in out['fileList']:
                if one['path'].endswith('.js'):
                    self.assertFalse(file_bytes(one).startswith(b'\xef\xbb\xbf'), one['path'])

    def test_every_source_is_read_by_node(self):
        node = node_find()
        if not node:
            self.skipTest(NODE_SKIP)
        root = tempfile.mkdtemp(prefix='dmt-tsql2javascript-check-')
        self.addCleanup(shutil.rmtree, root, True)
        for example in example_list('csharp'):
            out = tsql2javascript(example['sql'], example['name'])
            folder = folder_write(out, root)
            for one in out['fileList']:
                if one['path'].endswith('.js'):
                    done = subprocess.run([node, '--check', os.path.join(folder, *one['path'].split('/'))], capture_output=True, text=True, timeout=60)
                    self.assertEqual(done.returncode, 0, f'{example["id"]} {one["path"]}: {done.stderr[-2000:]}')
            # batch.js and its runtime load together: every name imported is exported
            done = subprocess.run([node, '--input-type=module', '-e', "const batch = await import(process.argv[1]); "
                                   "console.log(typeof batch.run, batch.columnList.map((one) => one.name).join(','))",
                                   pathlib.Path(folder, 'batch.js').as_uri()], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, f'{example["id"]}: {done.stderr[-2000:]}')
            self.assertEqual(done.stdout.strip(), 'function ' + ','.join(one['name'] for one in out['plan']['columnList']), example['id'])


class TestProgramRuns(unittest.TestCase):
    """the program written from an example, run by Node.js on a stand-in for the Web API of Dataverse
    (tests/tsql2javascript_harness/: the stand-in, and a folder of rows per example, the rows of the C#
    harness): what it writes is what the T-SQL would answer on those rows, and what the C# program writes"""

    def setUp(self):
        self.node = node_find()
        if not self.node:
            self.skipTest(NODE_SKIP)

    def program_run(self, sql: str, name: str, harness: str, url_max: int = 0) -> list:
        """the lines the harness of an example prints: the steps, the requests sent, the CSV text.
        url_max: the longest address the program sends as a GET, when given (a longer one goes inside a $batch)"""
        root = tempfile.mkdtemp(prefix='dmt-tsql2javascript-run-')
        self.addCleanup(shutil.rmtree, root, True)
        answer = api_call('sql2fetchxml/tsql2javascript/export', {'sql': sql, 'name': name, 'dir': root})
        self.assertEqual(answer['code'], 0, answer['message'])
        command = [self.node, os.path.join(HARNESS_DIR, harness, 'harness.mjs'), answer['data']['dir'], *([str(url_max)] if url_max else [])]
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding='utf-8', timeout=300)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-3000:])
        # the program runs with nothing to say on the error output
        self.assertEqual(done.stderr, '')
        return [line.rstrip() for line in done.stdout.split('\n') if line.strip()]

    def question_check(self, line_list: list) -> None:
        csv_list = line_list[line_list.index('response id,answered on,responses to its survey,number 1,question 1,answer 1,number 2,question 2,answer 2,number 3,question 3,answer 3'):]
        # a numbered survey has its answers by their number (a removed one is none); a feedback form its first two questions in the
        # order they were asked; one that is not active, or was never answered, is a row all the same; all four are of one survey
        self.assertEqual(csv_list[1:], ['<R0>,2026/11/02 05:30,4,1,Was it useful?,yes,,,,3,How did you hear of it?,by mail',
                                        '<R1>,2026/11/02 12:00,4,,How was the room?,,,Why did you come?,,,,',
                                        '<R4>,2026/11/03 09:05,4,,,,,,,,,',
                                        '<R5>,2026/11/03 10:00,4,,,,,,,,,'])
        step_list = [line.strip() for line in line_list if line.strip().startswith('Step')]
        for step in ('Step 1  Read cr_surveyresponse: 4 rows', 'Step 3  Read cr_surveyanswer: 2 rows', 'Step 10  Number the rows: 4 rows', 'Step 12  Pivot into turned: 2 rows',
                     'Step 15  Compute over the rows: 4 rows'):
            self.assertIn(step, step_list)
        # the answers of the three joins are asked for once (three numbers and the four keys); the survey of the pre-filter is a link of each read of the responses
        self.assertEqual([line[9:] for line in line_list if line.startswith('request: ')],
                         ['cr_surveyresponse page 1 cookie - values 2', 'cr_surveyresponse page 2 cookie <cookie page="1" /> values 2', 'cr_surveyanswer page 1 cookie - values 7',
                          'cr_surveyresponse page 1 cookie - values 7', 'cr_surveyanswer page 1 cookie - values 2', 'cr_surveyanswer page 2 cookie <cookie page="1" /> values 2'])

    def test_question_program_answers_the_rows(self):
        self.question_check(self.program_run(EXAMPLE_QUESTION, 'Survey answers by question', 'question'))

    def test_topic_program_answers_the_rows(self):
        line_list = self.program_run(EXAMPLE_TOPIC, 'Enrollments by topic', 'topic')
        # the first second of the period is kept and the second before it is not; no end is given, so none is tested; an enrollment
        # of no course has no topic and no row; a course of two topics is two rows; the label of the level comes through the common table expression
        self.assertEqual(line_list[line_list.index('learner,course,trainer,level,topic'):],
                         ['learner,course,trainer,level,topic', 'Sato,Intro to SQL,Tanaka,Beginner,data', 'Sato,Intro to SQL,Tanaka,Beginner,sql', 'Suzuki,Leadership,Ito,Advanced,people'])
        step_list = [line.strip() for line in line_list if line.strip().startswith('Step')]
        for step in ('Step 1  Read cr_enrollment: 4 rows', 'Step 2  Keep the rows of WHERE: 3 rows', 'Step 3  Read cr_course: 2 rows', 'Step 8  Split into t: 3 rows'):
            self.assertIn(step, step_list)

    def test_picture_program_answers_the_rows(self):
        line_list = self.program_run(EXAMPLE_PICTURE, 'Courses with their latest picture', 'picture')
        # a course nobody is enrolled in is no row; one with no note has no picture; of the notes of the other, the latest picture that holds
        # something is the one named: by the code, the day and the time in Japan, and the ending of its file name
        self.assertEqual(line_list[line_list.index('code,course,picture'):], ['code,course,picture', 'LEAD,Leadership,', 'SQL1,Intro to SQL,SQL1_20261102053515.jpg'])
        step_list = [line.strip() for line in line_list if line.strip().startswith('Step')]
        for step in ('Step 4  Test IN: 3 rows', 'Step 5  Keep the rows of WHERE: 2 rows', 'Step 6  Read annotation: 3 rows', 'Step 10  Test EXISTS: 3 rows', 'Step 11  Keep the rows of ON: 2 rows'):
            self.assertIn(step, step_list)

    def test_example_program_answers_the_rows(self):
        line_list = self.program_run(EXAMPLE, 'Course survey answers', 'survey')
        csv_list = line_list[line_list.index('response id,survey,answered on,learner,rating,where from,how they heard of it,course,answer 1,answer 2,answer 3,answer 4'):]
        # a removed answer is no answer; a response with no course and no place has them empty; the labels come with the row
        self.assertEqual(csv_list[1:3], ['<R0>,Spring survey,2026/11/02,Sato,good,Osaka (Japan),Web,Intro to SQL,yes,,by mail,',
                                         '<R1>,Spring survey,2026/11/02,Suzuki,none,,,,,,,'])
        # the first second of the 30 days is kept, the second before it is not (the query let it through; the step after it did not)
        self.assertEqual(len(csv_list), 4)
        self.assertTrue(csv_list[3].startswith('<R5>,Spring survey,') and csv_list[3].endswith(',EdgeIn,fair, (Japan),,,,two,,'), csv_list[3])
        self.assertIn('Step 1  Read cr_surveyresponse: 4 rows', [line.strip() for line in line_list])
        self.assertIn('Step 2  Keep the rows of WHERE: 3 rows', [line.strip() for line in line_list])
        # the answers are read by the keys of the three responses kept, page after page
        self.assertIn('request: cr_surveyanswer page 2 cookie <cookie page="1" /> values 3', line_list)

    def test_long_address_sent_in_a_batch(self):
        # every address taken as too long for a GET: each request (the metadata of each table, each page) goes inside a $batch,
        # and the program answers the same rows
        line_list = self.program_run(EXAMPLE_QUESTION, 'Survey answers by question', 'question', url_max=1)
        self.question_check(line_list)
        said = next(line for line in line_list if line.startswith('in a $batch: '))
        found = re.fullmatch(r'in a \$batch: (\d+) of (\d+) requests', said)
        # six pages and the metadata of the three tables
        self.assertEqual((found.group(1), found.group(2)), ('9', '9'))


if __name__ == '__main__':
    unittest.main()
