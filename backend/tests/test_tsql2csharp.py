"""tsql2csharp: a T-SQL batch resolved into its statement, the statement planned as FetchXML reads and
steps, the plan written as a C# program; what has no rule flagged at its place in the text given."""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

from dmt.api.registry import ApiContext, api_call
from dmt.core.project import project_init
from dmt.sql2fetchxml.example import example_get, example_list
from dmt.sql2fetchxml.sql_parse import ConvertLimit, SqlError, sql_parse_wide
from dmt.sql2fetchxml.sql_translate import TableLookup, sql_translate
from dmt.sql2fetchxml.tsql2csharp import tsql2csharp
from dmt.sql2fetchxml.tsql_batch import batch_resolve

HERE = os.path.dirname(os.path.abspath(__file__))
# the examples the tool ships (dmt/sql2fetchxml/example/): the survey is a batch run by EXEC, the totals a batch of variables
EXAMPLE = example_get('csharp-survey')['sql']
EXAMPLE_TOTAL = example_get('csharp-total')['sql']
# one join per number of a question, ROW_NUMBER and PIVOT, a pre-filter that joins another table
EXAMPLE_QUESTION = example_get('csharp-question')['sql']
# values given by a report screen, each a test added by IF; STRING_SPLIT; a query in FROM answering *; a label through a common table expression
EXAMPLE_TOPIC = example_get('csharp-topic')['sql']
# a query inside a condition: NOT EXISTS in the ON of a join, IN in WHERE
EXAMPLE_PICTURE = example_get('csharp-picture')['sql']


def file_of(out: dict, path: str) -> str:
    return next(one['text'] for one in out['fileList'] if one['path'] == path)


def csharp_bracket_problem(text: str) -> str:
    """'' when the brackets of a C# source close in order, outside its texts and comments; else what is wrong"""
    stack = []
    pair = {')': '(', ']': '[', '}': '{'}
    index, line = 0, 1
    while index < len(text):
        char = text[index]
        if char == '\n':
            line += 1
        if text.startswith('//', index):
            index = text.find('\n', index)
            if index < 0:
                break
            continue
        if char == '"':
            index += 1
            while text[index] != '"':
                if text[index] == '\n':
                    return f'line {line}: a text that does not end on its line'
                index += 2 if text[index] == '\\' else 1
        elif char == "'":
            # 'a', '\\n', '\\u001F'
            index = text.find("'", index + (3 if text[index + 1] == '\\' else 2))
            if index < 0 or '\n' in text[index - 8:index]:
                return f'line {line}: a character that does not end'
        elif char in '([{':
            stack.append((char, line))
        elif char in ')]}':
            if not stack or stack.pop()[0] != pair[char]:
                return f'line {line}: {char} closes nothing'
        index += 1
    return f'line {stack[-1][1]}: {stack[-1][0]} is never closed' if stack else ''


class TestBatch(unittest.TestCase):
    def test_texts_joined_and_run(self):
        text = "declare @where nvarchar(max) = N' where statecode = 0'\ndeclare @sql nvarchar(max) = N'select name from account' + @where\nexec(@sql)"
        out = batch_resolve(text)
        self.assertTrue(out['isBatch'])
        self.assertEqual(out['sql'], 'select name from account where statecode = 0')
        # each character of the statement knows where it stands in the batch
        at = out['sql'].index('statecode')
        self.assertEqual(text[out['origin'][at]:out['origin'][at] + 9], 'statecode')

    def test_set_add_and_quotes(self):
        out = batch_resolve("declare @s nvarchar(max) = ''\nset @s = 'select name from account '\nset @s += 'where name = ''a'''\nexecute (@s);")
        self.assertEqual(out['sql'], "select name from account where name = 'a'")

    def test_statement_written_out(self):
        text = "set nocount on\ndeclare @n int = 3\nselect top 5 name -- the name\nfrom account where numberofemployees > @n"
        out = batch_resolve(text)
        self.assertEqual(out['sql'], text[text.index('select'):])
        self.assertEqual(out['variableByName']['@n']['tokenList'][0].text, '3')
        self.assertFalse(batch_resolve('select name from account')['isBatch'])

    def test_sp_executesql_gives_its_parameters(self):
        out = batch_resolve("exec sp_executesql N'select name from account where revenue > @r', N'@r int', @r = 100")
        self.assertEqual(out['sql'], 'select name from account where revenue > @r')
        self.assertEqual(out['variableByName']['@r']['tokenList'][0].text, '100')

    def test_what_cannot_be_resolved(self):
        def refused(text: str, word: str, at: str, kind=ConvertLimit):
            with self.assertRaises(SqlError) as raised:
                batch_resolve(text)
            self.assertIsInstance(raised.exception, kind)
            self.assertIn(word, raised.exception.text)
            self.assertEqual(text[raised.exception.offset:raised.exception.offset + len(at)], at)
        refused("if 1 = 1 select name from account", 'IF decides', 'if')
        refused("exec dbo.usp_report @from = 1", 'stored procedure', 'exec')
        refused("declare @t table (id int)\nselect id from @t", 'holds rows', '@t')
        refused("declare @w nvarchar(10) = (select top 1 name from t)\nexec('select name from ' + @w)", 'not the same at every run', '@w')
        refused("select name from account\nselect name from contact", 'several results', 'select name from contact')
        refused("declare @a int = 1", 'no SELECT', 'declare')
        refused("set @a = 1\nselect 1", 'never declared', '@a', SqlError)

    def test_a_variable_never_declared_is_refused(self):
        # a name mistyped is never taken for a value given from outside: only those a person names as inputs are
        head = "declare @fromText nvarchar(30) = ''\ndeclare @sql nvarchar(max) = N'select name from account where 1=1 '\n"
        for body, at in (("if @fromTxt <> '' set @sql = @sql + 'and createdon >= ''' + @fromText + ''''", '@fromTxt'),
                         ("if @fromText <> '' set @sql = @sql + 'and createdon >= ''' + @fromTxt + ''''", '@fromTxt'),
                         ("set @sql = @sql + 'and name = ''' + @nam + ''''", '@nam'),
                         ("set @sql = @sqll + 'and 1=1'", '@sqll')):
            text = head + body + '\nexec(@sql)'
            with self.assertRaises(SqlError) as raised:
                batch_resolve(text)
            self.assertIn('never declared', raised.exception.text)
            self.assertEqual(text[raised.exception.offset:raised.exception.offset + len(at)], at)
        with self.assertRaises(SqlError) as raised:
            batch_resolve(head + "set @sql = @sql + 'and name = ''' + @fromTxt + ''''\nexec(@sql)")
        self.assertIn('Is it @fromText?', raised.exception.text)
        self.assertEqual(batch_resolve(head + "set @sql = @sql + 'and name = ''' + @name + ''''\nexec(@sql)", ['name'])['sql'].split('\n')[-1],
                         'select name from account where 1=1 and name = @name')

    def test_value_put_into_the_text_and_test_added_by_if(self):
        text = """declare @fromText nvarchar(30) = case when @from is not null then convert(varchar(10), @from, 120) end
declare @area nvarchar(10) = N'east'
declare @sql nvarchar(max) = N'select name from account where statecode = 0 -- it''s active
'
if @fromText <> ''
  set @sql = @sql + 'and createdon >= ''' + @fromText + ''' and 1=1'
if @fromText <> '' begin set @sql += 'and name like ''%' + @fromText + '%'''; end
set @sql = @sql + 'and area in (''' + @area + ''') and owner = ''' + @who + ''''
exec(@sql)"""
        out = batch_resolve(text, ['from', '@who'])
        # a value not known before the batch runs stands in the statement as its variable: alone in a text written out, the variable
        # itself; inside one, joined to its parts. A text known before stands as it is. A test added by IF holds whenever the IF does not
        self.assertEqual(out['sql'].split('\n')[1:], [" and (iif(@fromText <> '', 1, 0) = 0 or (createdon >= @fromText and 1=1))",
                                                       " and (iif(@fromText <> '', 1, 0) = 0 or (name like '%' + @fromText + '%'))",
                                                       "and area in ('east') and owner = @who"])
        at = out['sql'].index('createdon')
        self.assertEqual(text[out['origin'][at]:out['origin'][at] + 9], 'createdon')
        self.assertEqual([(note[0][:16], text[note[1]:note[1] + note[2]]) for note in out['noteList']], [("IF @fromText <> ", "if @fromText <> ''")] * 2)

        def refused(body: str, word: str, at: str):
            with self.assertRaises(ConvertLimit) as raised:
                batch_resolve("declare @v nvarchar(9) = case when @p = 1 then 'x' end\ndeclare @s nvarchar(max) = 'select name from account where 1=1 '\n" + body + "\nexec(@s)")
            self.assertIn(word, raised.exception.text)
            self.assertEqual(("declare @v nvarchar(9) = case when @p = 1 then 'x' end\ndeclare @s nvarchar(max) = 'select name from account where 1=1 '\n" + body)[raised.exception.offset:][:len(at)], at)
        refused("if @v <> '' set @s = @s + 'order by name'", 'not a test joined by AND', "'order by name'")
        refused("if @v <> '' set @s = @s + 'and a = 1) or (b = 2'", 'not a test joined by AND', "'and a = 1")
        refused("if @v <> '' set @s = 'select 1'", 'only where it adds a test', 'if')
        refused("if @v <> '' set @s = @s + 'and a = 1' else set @s = @s + 'and a = 2'", 'IF ... ELSE', 'else')
        refused("if @v <> '' print 'x'", 'only where it adds a test', 'if')

    def test_quote_in_a_comment_opens_no_text(self):
        # a comment may hold a quote, and another comment: neither starts a text or ends the comment early
        text = "/* built and EXEC'd below /* the texts */ joined */\ndeclare @s nvarchar(max) = N'select name -- it''s the name\nfrom account'\nexec(@s)"
        out = batch_resolve(text)
        self.assertEqual(out['sql'], "select name -- it's the name\nfrom account")
        self.assertEqual(out['commentList'][0], (0, "built and EXEC'd below /* the texts */ joined"))
        with self.assertRaises(SqlError) as raised:
            batch_resolve("select 1 /* never /* closed */")
        self.assertIn('comment that never ends', raised.exception.text)


class TestParseWide(unittest.TestCase):
    def test_what_fetchxml_alone_refuses_is_read(self):
        select = sql_parse_wide("with t as (select a, max(b) as b from x group by a) select iif(t.b > 1, 'y', 'n') as f, convert(varchar(10), d.made, 120) c, left(d.n, 3) "
                                "from (select * from y) d join t on t.a = d.a")
        self.assertEqual([one['name'] for one in select['cteList']], ['t'])
        self.assertIsNotNone(select['table']['select'])
        case, cast, left = [one['expr'] for one in select['itemList']]
        self.assertEqual((case['type'], len(case['whenList'])), ('case', 1))
        self.assertEqual((cast['type'], cast['typeName'], cast['typeArgList'], cast['style']['value']), ('cast', 'varchar', ['10'], '120'))
        self.assertEqual((left['type'], left['name']), ('func', 'left'))

    def test_pivot_and_over(self):
        select = sql_parse_wide("select p.a, [1] as first, [x y] second from (select a, k, v, rank() over (partition by a, b order by c desc, d) n from t) s "
                                "pivot (max(v) for k in ([1], [x y])) as p join u on u.a = p.a")
        table = select['table']
        self.assertEqual((table['name'], table['select']), ('p', None))
        pivot = table['pivot']
        self.assertEqual((pivot['table']['alias'], pivot['agg']['name'], pivot['valueColumn']['name'], pivot['forColumn']['name'], [one['name'] for one in pivot['valueList']]),
                         ('s', 'max', 'v', 'k', ['1', 'x y']))
        over = pivot['table']['select']['itemList'][3]['expr']['over']
        self.assertEqual(([one['name'] for one in over['partitionList']], [(one['expr']['name'], one['isDesc']) for one in over['orderList']], over['frame']),
                         (['a', 'b'], [('c', True), ('d', False)], ''))
        frame = sql_parse_wide('select sum(v) over (order by d rows between 1 preceding and current row) s from t')['itemList'][0]['expr']['over']
        self.assertEqual(frame['frame'], 'rows between 1 preceding and current row')
        applied = sql_parse_wide("select a.name, s.value from account a outer apply string_split(a.tags, ',') s")['joinList'][0]
        self.assertEqual((applied['kind'], applied['isOuter'], applied['table']['alias'], applied['table']['func']['name'], len(applied['table']['func']['argList'])),
                         ('apply', True, 's', 'string_split', 2))
        # one FetchXML query answers the rows of a table as they are
        self.assertIn('PIVOT turns rows into columns', ' '.join(one['text'] for one in sql_translate('select a from t pivot (max(v) for k in ([1])) p')['problemList']))


class TestConvert(unittest.TestCase):
    def converted(self, sql: str, **more) -> dict:
        out = tsql2csharp(sql, more.pop('name', 'Test'), **more)
        self.assertTrue(out['isConverted'], [one for one in out['problemList'] if one['level'] == 'error'])
        for file in out['fileList']:
            self.assertNotIn('{{', file['text'], file['path'])
            if file['path'].endswith('.cs'):
                self.assertEqual(csharp_bracket_problem(file['text']), '', file['path'])
        return out

    def refused(self, sql: str, word: str, at: str, kind: str = 'convert') -> dict:
        out = tsql2csharp(sql, 'Test')
        self.assertFalse(out['isConverted'])
        self.assertEqual((out['fileList'], out['plan']), ([], None))
        error_list = [one for one in out['problemList'] if one['level'] == 'error']
        found = next((one for one in error_list if word in one['text']), None)
        self.assertIsNotNone(found, error_list)
        self.assertEqual(found['kind'], kind)
        self.assertEqual(sql[found['offset']:found['offset'] + len(at)], at)
        self.assertEqual(out['isSqlValid'], kind != 'sql')
        return out

    def test_example_plan(self):
        out = self.converted(EXAMPLE, name='Course survey answers')
        self.assertEqual(out['name'], 'CourseSurveyAnswers')
        plan = out['plan']
        self.assertEqual([(one['kind'], one['var']) for one in plan['stepList']],
                         [('read', 'r2'), ('filter', 'r2Kept'), ('read', 'cr_surveyanswer'), ('select', 'q'), ('group', 'answer'), ('join', 'joined'), ('select', 'result'), ('output', '')])
        # the steps of the query joined stand beside the rows they are joined to
        self.assertEqual([one['lane'] for one in plan['stepList']], [0, 0, 1, 1, 1, 0, 0, 0])
        # the surveys (the report's pre-filter) and the course fold into the read of the responses, each joined on its own key;
        # the 30 days are narrowed in the query and tested exactly after it
        read1, read2 = plan['readList']
        fetch = ET.fromstring(read1['fetchXml'])
        self.assertEqual((fetch.get('no-lock'), fetch.find('entity').get('name')), ('true', 'cr_surveyresponse'))
        link_list = fetch.findall('entity/link-entity')
        self.assertEqual([(one.get('name'), one.get('from'), one.get('to'), one.get('link-type'), one.get('alias')) for one in link_list],
                         [('cr_survey', 'cr_surveyid', 'cr_surveyid', 'inner', 's'), ('cr_course', 'cr_courseid', 'cr_courseid', 'outer', 'c')])
        self.assertEqual(sorted((one.get('attribute'), one.get('operator'), one.get('value')) for one in fetch.findall('entity/filter/condition')),
                         [('modifiedon', 'ge', '{modifiedon_from}'), ('statuscode', 'eq', '1')])
        self.assertEqual(sorted(one.get('attribute') for one in link_list[0].findall('filter/condition')), ['cr_surveytype', 'statuscode'])
        attribute_list = [one.get('name') for one in fetch.findall('entity/attribute')]
        # a label is read as its column: cr_learnername is the label of cr_learner, channel.Value that of cr_channel; nothing is read from StringMap
        self.assertIn('cr_learner', attribute_list)
        self.assertIn('cr_channel', attribute_list)
        self.assertNotIn('cr_learnername', attribute_list)
        self.assertEqual(read1['parameterList'], ['modifiedon_from'])
        # the answers are read by the keys of the responses kept
        self.assertEqual((read2['table'], read2['key']), ('cr_surveyanswer', {'attribute': 'cr_surveyresponseid', 'fromVar': 'r2Kept'}))
        self.assertIn('<value>{keys}</value>', read2['fetchXml'])
        self.assertEqual([one['id'] for one in plan['stepList'] if one['keyInput']], ['s3'])
        self.assertEqual(plan['columnList'][:3], [{'name': 'cr_surveyresponseid', 'label': 'response id'}, {'name': 'survey', 'label': 'survey'}, {'name': 'answeredon', 'label': 'answered on'}])
        self.assertEqual(plan['nameColumnList'], [{'table': 'cr_surveyresponse', 'column': 'cr_learnername', 'base': 'cr_learner', 'as': 'label', 'isGuess': True}])

    def test_example_places_and_notes(self):
        out = self.converted(EXAMPLE)
        # a step says where it comes from in the text as it was given: inside the text of a variable
        join = next(one for one in out['plan']['stepList'] if one['title'] == 'Join a')
        self.assertTrue(EXAMPLE[join['offset']:].startswith('left join answer a'))
        self.assertEqual(join['line'], EXAMPLE[:join['offset']].count('\n') + 1)
        text_by_level = {level: ' | '.join(one['text'] for one in out['problemList'] if one['level'] == level) for level in ('error', 'warning', 'note')}
        self.assertEqual(text_by_level['error'], '')
        self.assertIn('cr_learnername is taken as the label of the column cr_learner', text_by_level['warning'])
        self.assertIn('EntityView ev is left out', text_by_level['note'])
        self.assertIn('StringMap channel is left out', text_by_level['note'])
        self.assertIn('LangId', text_by_level['note'])
        # a guess the usual case bears out is tagged as such; what needs a person to act is not
        tag_by_text = {one['text']: one['tagList'] for one in out['problemList']}
        self.assertEqual(next(tag for text, tag in tag_by_text.items() if 'cr_learnername is taken as the label' in text), ['not-critical'])
        self.assertTrue(all(tag == [] for text, tag in tag_by_text.items() if 'is left out' in text))

    def test_example_program(self):
        out = self.converted(EXAMPLE, name='Course survey answers')
        path_list = [one['path'] for one in out['fileList']]
        self.assertEqual(path_list[:6], ['README.md', 'CourseSurveyAnswers.csproj', 'Program.cs', 'Batch.cs', 'Query/01-r.fetchxml', 'Query/02-cr_surveyanswer.fetchxml'])
        for path in ('Runtime/Sql.cs', 'Runtime/Rows.cs', 'Runtime/Dataverse.cs', 'batch.settings', 'plan.json', 'source/original.sql', 'source/statement.sql'):
            self.assertIn(path, path_list)
        batch = file_of(out, 'Batch.cs')
        for part in ('namespace CourseSurveyAnswers', 'new Column("survey", "survey")',
                     'var r2 = Step01Read(service);', 'var result = Step07Select(joined);', 'return result;',
                     '["modifiedon_from"] = Dataverse.Low(', 'Sql.DateAdd("hour", -9, Sql.Cast("date", Sql.DateAdd("day", -30, Sql.GetDate())))),',
                     'Dataverse.Read(service, Query.Text("01-r.fetchxml"), "r", parameter, true);',
                     'Sql.Cast("varchar(10)", Sql.DateAdd("hour", 9, r["r.modifiedon"]), 120),',
                     'var keys = Rows.Keys(r2Kept, r => r["r.cr_surveyresponseid"]);',
                     'foreach (var g in Rows.Group(q, r => new object[] { r["cr_surveyresponseid"] }))', '["q1"] = Sql.Max(g.Rows, r => r["q1"]),',
                     'return Rows.Join(r2Kept, answer, "a.", JoinKind.Left,', 'r => new object[] { r["cr_surveyresponseid"] },',
                     '["learner"] = r["r.cr_learner@label"],', '["channel"] = r["r.cr_channel@label"],', '["course"] = r["c.cr_name"],  // course',
                     ': (object)"poor"),', 'Sql.Coalesce(r["r.cr_city"], ""),', '["q4"] = r["a.q4"],  // answer 4'):
            self.assertIn(part, batch)
        # a step knows the lines its method stands on
        step = next(one for one in out['plan']['stepList'] if one['method'] == 'Step06Join')
        line_list = batch.split('\n')
        self.assertIn('private static List<Row> Step06Join(', line_list[step['fileLine'] + 1])
        self.assertEqual(line_list[step['fileLineEnd'] - 1].strip(), '}')
        self.assertEqual(file_of(out, 'source/statement.sql').strip().split('\n')[0], 'with answer as (')
        self.assertIn('<TargetFramework>net8.0</TargetFramework>', file_of(out, 'CourseSurveyAnswers.csproj'))
        self.assertEqual([one['kind'] for one in json.loads(file_of(out, 'plan.json'))['stepList']][:3], ['read', 'filter', 'read'])
        readme = file_of(out, 'README.md')
        self.assertIn('| 6 | Join a |', readme)
        self.assertIn('**warning** (not critical), line 37', readme)

    def test_joined_table_read_of_its_own(self):
        out = self.converted(EXAMPLE_TOTAL)
        plan = out['plan']
        self.assertEqual([one['kind'] for one in plan['stepList']], ['read', 'read', 'join', 'filter', 'group', 'order', 'top', 'output'])
        course, enrollment = plan['readList']
        # the trainer is one row per course (joined on its key): a link-entity; the enrollments are several: a read of their own,
        # by the keys of the courses, saying the test of WHERE on them and narrowed by the date the batch computes
        self.assertEqual([one['table'] for one in course['linkList']], ['systemuser'])
        self.assertEqual((enrollment['table'], enrollment['key'], enrollment['parameterList']), ('cr_enrollment', {'attribute': 'cr_courseid', 'fromVar': 'c'}, ['createdon_from']))
        fetch = ET.fromstring(enrollment['fetchXml'])
        self.assertEqual(sorted((one.get('attribute'), one.get('operator')) for one in fetch.findall('entity/filter/condition')),
                         [('cr_courseid', 'in'), ('createdon', 'ge'), ('statecode', 'eq')])
        self.assertEqual(next(one for one in plan['stepList'] if one['kind'] == 'filter')['text'], 'e.createdon >= @since')

    def test_options(self):
        out = self.converted(EXAMPLE_TOTAL, option={'sdk': 'xrm-tooling', 'isKeyedRead': False, 'isLinkMany': True})
        self.assertIn('<TargetFramework>net48</TargetFramework>', file_of(out, 'Test.csproj'))
        self.assertIn('Microsoft.CrmSdk.XrmTooling.CoreAssembly', file_of(out, 'Test.csproj'))
        read_list = out['plan']['readList']
        # the enrollments, which may be several for one course, are a link-entity now: the pages of the read are asked for without the cookie
        self.assertEqual([one['table'] for one in read_list], ['cr_course'])
        self.assertEqual(([one['table'] for one in read_list[0]['linkList']], read_list[0]['isPagingCookie']), (['cr_enrollment', 'systemuser'], False))
        out = self.converted(EXAMPLE, option={'isKeyedRead': False, 'nameColumn': {'cr_surveyresponse.cr_learnername': 'column'}})
        self.assertEqual([one['key'] for one in out['plan']['readList']], [None, None])
        self.assertIn('<attribute name="cr_learnername" />', out['plan']['readList'][0]['fetchXml'])
        self.assertIn('["learner"] = r["r.cr_learnername"],', file_of(out, 'Batch.cs'))
        self.assertEqual(api_call('sql2fetchxml/tsql2csharp/convert', {'sql': 'select name from account', 'option': {'sdk': 'java'}})['code'], -1)

    def test_every_example_is_written(self):
        for one in example_list():
            if one['target'] == 'csharp':
                self.converted(one['sql'], name=one['name'])
            else:
                self.assertTrue(sql_translate(one['sql'])['isOk'], one['id'])

    def test_names_of_a_database_decide_a_label(self):
        class Known(TableLookup):
            is_known = True

            def table(self, logical):
                return {'new_thing': {'primaryId': 'new_thingid', 'columnSet': {'new_thingid', 'new_typename', 'new_kind'}}}.get(logical)
        out = tsql2csharp('select t.new_typename, t.new_kindname from new_thing t', 'Test', lookup=Known())
        self.assertEqual([(one['column'], one['as'], one['isGuess']) for one in out['plan']['nameColumnList']], [('new_typename', 'column', False), ('new_kindname', 'label', False)])

    def test_group_having_order_top_and_variables(self):
        out = self.converted('''declare @days int = 30
declare @since datetime = dateadd(day, -@days, getdate())
select top 10 a.name, o.fullname as owner, count(*) as cnt, sum(c.revenue) as total
from account a join contact c on c.parentcustomerid = a.accountid join systemuser o on o.systemuserid = a.ownerid
where a.statecode = 0 and c.createdon >= @since and a.name like 'A%' and @who = a.accountnumber
group by a.name, o.fullname having count(*) > 1 order by total desc, a.name''', option={'inputList': ['@who']})
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'filter', 'read', 'join', 'filter', 'group', 'order', 'top', 'output'])
        self.assertEqual([(one['name'], one['source']) for one in out['plan']['parameterList']], [('since', 'declare'), ('who', 'setting')])
        batch = file_of(out, 'Batch.cs')
        for part in ('p.Since = Sql.DateAdd("day", -30, Sql.GetDate());', 'p.Who = settings.Parameter("who");', 'var having = Sql.Gt(Sql.Count(g.Rows), 1);',
                     '["total"] = Sql.Sum(g.Rows, r => r["c.revenue"]),', 'return Rows.OrderBy(result, new OrderKey("total", true), new OrderKey("name", false));',
                     'return Rows.Top(resultSorted, 10);', 'Sql.Ge(r["c.createdon"], p.Since)'):
            self.assertIn(part, batch)
        self.assertIn('Parameter.who = ', file_of(out, 'batch.settings'))
        self.assertIn('@who is given from outside the text', ' '.join(one['text'] for one in out['problemList']))
        # the owner is one row per account (joined on its key): a link-entity; the contacts are several: a read of their own, by key
        self.assertEqual([(one['table'], [link['table'] for link in one['linkList']]) for one in out['plan']['readList']], [('account', ['systemuser']), ('contact', [])])

    def test_outer_join_test_stays_a_step(self):
        out = self.converted('select a.name from account a left join contact c on c.contactid = a.primarycontactid and c.statecode = 0 where c.fullname is null order by len(a.name)')
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'filter', 'select', 'order', 'output'])
        fetch = ET.fromstring(out['plan']['readList'][0]['fetchXml'])
        # what ON tests of the joined table is the filter of its link-entity; what WHERE tests of it is tested after reading
        self.assertEqual(fetch.find('entity/link-entity/filter/condition').get('attribute'), 'statecode')
        self.assertIsNone(fetch.find('entity/filter'))
        self.assertIn('// for ORDER BY: len(a.name)', file_of(out, 'Batch.cs'))

    def test_query_in_from_read_as_its_table(self):
        # a pre-filter that joins: the table itself under the name of the query, its joins and tests said by the read
        out = self.converted("select x.name, x.revenue from (select account.* from account with (nolock) inner join systemuser u on u.systemuserid = account.ownerid "
                             "and u.isdisabled = 0 where account.statecode = 0) x where x.revenue > 10")
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'select', 'output'])
        fetch = ET.fromstring(out['plan']['readList'][0]['fetchXml'])
        self.assertEqual((fetch.get('no-lock'), fetch.find('entity').get('name'), fetch.find('entity/link-entity').get('alias')), ('true', 'account', 'u'))
        self.assertEqual(sorted(one.get('attribute') for one in fetch.findall('entity/filter/condition')), ['revenue', 'statecode'])
        self.assertEqual(fetch.find('entity/link-entity/filter/condition').get('attribute'), 'isdisabled')
        self.assertIn('is read as the table account, called x', ' '.join(one['text'] for one in out['problemList'] if one['level'] == 'note'))
        # a table of the statement has the name of a table joined inside: the one inside is called otherwise
        out = self.converted('select x.name, u.fullname from (select a.* from account a join systemuser u on u.systemuserid = a.ownerid) x join systemuser u on u.systemuserid = x.createdby')
        self.assertEqual(sorted(one.get('alias') for one in ET.fromstring(out['plan']['readList'][0]['fetchXml']).findall('entity/link-entity')), ['u', 'x_u'])
        # what the query names besides t.* is a column of it, read from the table it joins; written without its table too
        out = self.converted("select x.owner, x.name, x.since, mail from (select u.fullname as owner, a.*, u.internalemailaddress mail, year(u.createdon) as since from account a "
                             "join systemuser u on u.systemuserid = a.ownerid) x join contact c on c.contactid = x.primarycontactid where x.owner like 'A%'")
        fetch = ET.fromstring(out['plan']['readList'][0]['fetchXml'])
        link = next(one for one in fetch.findall('entity/link-entity') if one.get('alias') == 'u')
        self.assertEqual(sorted(one.get('name') for one in link.findall('attribute')), ['createdon', 'fullname', 'internalemailaddress'])
        self.assertEqual((link.find('filter/condition').get('attribute'), link.find('filter/condition').get('operator')), ('fullname', 'like'))
        batch = file_of(out, 'Batch.cs')
        for part in ('["owner"] = r["u.fullname"],', '["mail"] = r["u.internalemailaddress"],', '["since"] = Sql.Year(r["u.createdon"]),'):
            self.assertIn(part, batch)
        self.assertIn('x.owner, x.mail, x.since are read from the tables it joins', ' '.join(one['text'] for one in out['problemList'] if one['level'] == 'note'))
        # left joined, its rows are not those of the table with the joins said beside: it stays the query it is, its * the columns named of it
        out = self.converted('select c.fullname, x.name from contact c left join (select a.*, u.fullname owner from account a join systemuser u on u.systemuserid = a.ownerid) x '
                             'on x.accountid = c.parentcustomerid')
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'read', 'select', 'join', 'select', 'output'])
        self.assertEqual(sorted(one.get('name') for one in ET.fromstring(out['plan']['readList'][1]['fetchXml']).findall('entity/attribute')), ['accountid', 'name'])
        batch = file_of(out, 'Batch.cs')
        for part in ('["name"] = r["a.name"],', '["accountid"] = r["a.accountid"],', '["owner"] = r["u.fullname"],', '["name"] = r["x.name"],'):
            self.assertIn(part, batch)
        self.refused('select name from (select a.*, u.* from account a join systemuser u on u.systemuserid = a.ownerid) x', '* of several tables', 'u.*')
        self.refused('select * from account', '* stands only', '*')

    def test_report_script(self):
        out = self.converted(EXAMPLE_TOPIC, name='Enrollments by topic')
        plan = out['plan']
        self.assertEqual([(one['kind'], one['var']) for one in plan['stepList']],
                         [('read', 'e'), ('filter', 'eKept'), ('read', 'c'), ('select', 'given'), ('join', 'joined'), ('select', 'enrolled'), ('prefix', 'x'), ('split', 'xSplit'),
                          ('select', 'result'), ('order', 'resultSorted'), ('output', '')])
        # the * of the query in FROM is the columns named of it; its join on a key is a link-entity; it is read by the keys of the enrollments
        course = ET.fromstring(plan['readList'][1]['fetchXml'])
        self.assertEqual(([one.get('name') for one in course.findall('entity/attribute')], course.find('entity/link-entity').get('name'), plan['readList'][1]['key']['fromVar']),
                         (['cr_name', 'cr_topics', 'cr_courseid'], 'systemuser', 'eKept'))
        self.assertEqual([(one['name'], one['source'], one['typeText']) for one in plan['parameterList']], [('fromText', 'declare', 'nvarchar(30)'), ('toText', 'declare', 'nvarchar(30)')])
        batch = file_of(out, 'Batch.cs')
        for part in ('Sql.True(Sql.IsNotNull(Sql.Cast("datetime", "2026-10-01")))',                    # a text given to a datetime variable is a date
                     'Sql.Eq((Sql.True(Sql.Ne(p.FromText, "")) ? (object)1 : (object)0), 0),', 'Sql.Ge(Sql.DateAdd("hour", 9, r["e.createdon"]), p.FromText)),',
                     '["trainer"] = r["u.fullname"],', '["cr_level@label"] = r["e.cr_level@label"],', '["level"] = r["x.cr_level@label"],',
                     'return Rows.Split(x, "t.value",', 'r => r["x.cr_topics"],', '";", false);'):
            self.assertIn(part, batch)
        self.assertNotIn('Sql.Eq(1, 1)', batch)
        text_by_level = {level: ' | '.join(one['text'] for one in out['problemList'] if one['level'] == level) for level in ('warning', 'note')}
        self.assertIn('@to is declared and given no value', text_by_level['warning'])
        self.assertIn("IF @fromText <> '' adds a test", text_by_level['note'])
        self.assertIn('StringMap level is left out: level.Value is the label of x.cr_level, which x answers with the column it passes on', text_by_level['note'])
        self.assertEqual(file_of(out, 'source/statement.sql').split('\n')[7], " and (iif(@fromText <> '', 1, 0) = 0 or (dateadd(hour, 9, e.createdon) >= @fromText and 1=1))")

    def test_apply_and_labels_of_another_select(self):
        out = self.converted("select a.name, s.value as tag from account a outer apply string_split(a.description, ',') s where s.value <> 'x'")
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'split', 'filter', 'select', 'output'])
        self.assertIn('",", true);', file_of(out, 'Batch.cs'))
        self.refused("select a.name, s.value, s.ordinal from account a cross apply string_split(a.description, ',') s", 's has no column ordinal', 's.ordinal', 'sql')
        self.refused("select a.name, s.value from account a cross apply string_split(a.description, ',', 1) s", 'third value', 'string_split')
        self.refused('select a.name, s.x from account a cross apply openjson(a.description) s', 'OPENJSON has no rule', 'openjson')
        self.refused('select a.name, s.fullname from account a cross apply (select top 1 c.fullname from contact c where c.parentcustomerid = a.accountid) s', 'APPLY of a query', 'cross apply')
        # the label of a computed column, or of a column another SELECT renamed from another column, has no rule
        label = "left join StringMap m on x.kind = m.AttributeValue and m.AttributeName = 'industrycode'"
        self.converted(f'select x.name, m.Value from (select a.name, a.industrycode as kind from account a) x {label}')
        self.refused(f'select x.name, m.Value from (select a.name, a.industrycode + 1 as kind from account a) x {label}', 'label of a computed value', 'x.kind')
        self.refused(f'select x.name, m.Value from (select a.name, a.statuscode as kind from account a) x {label}', 'labels of another column', 'x.kind')

    def test_tests_of_on_and_names_without_a_table(self):
        # an inner join testing the table before it tests it as WHERE does: the read of that table says it, and the join is still a link-entity
        out = self.converted('select a.name, o.fullname from account a inner join systemuser o on o.systemuserid = a.ownerid and a.statecode = 0 and o.isdisabled = 0 where a.statecode = 0')
        fetch = ET.fromstring(out['plan']['readList'][0]['fetchXml'])
        self.assertEqual(([one.get('attribute') for one in fetch.findall('entity/filter/condition')], fetch.find('entity/link-entity/filter/condition').get('attribute')),
                         (['statecode'], 'isdisabled'))
        # DATEADD(hour, 9, column) against a value of the run is narrowed in the read, and tested exactly after it
        out = self.converted('select a.name from account a where dateadd(hour, 9, a.createdon) >= @since', option={'inputList': ['since']})
        self.assertEqual(out['plan']['readList'][0]['parameterList'], ['createdon_from'])
        self.assertIn('["createdon_from"] = Dataverse.Low(Sql.DateAdd("hour", -9, p.Since)),', file_of(out, 'Batch.cs'))
        # a variable named only inside the text run, never declared, is refused where it stands there
        self.refused("exec sp_executesql N'select name from account where revenue > @rr', N'@r int', @r = 100", 'never declared. Is it @r?', '@rr', kind='sql')
        # a column written without its table is of the table the statement names it of elsewhere
        out = self.converted('select a.name, c.fullname, revenue from account a join contact c on c.parentcustomerid = a.accountid where exists_flag = 1 and a.exists_flag is not null '
                             'and c.fullname is not null order by a.revenue')
        self.assertIn('["revenue"] = r["a.revenue"],', file_of(out, 'Batch.cs'))
        self.assertIn('revenue is taken as a column of a: the statement names it of the table account elsewhere', ' '.join(one['text'] for one in out['problemList'] if one['level'] == 'note'))

    def test_query_inside_a_condition(self):
        out = self.converted(EXAMPLE_PICTURE, name='Courses with their latest picture')
        plan = out['plan']
        self.assertEqual([(one['kind'], one['lane']) for one in plan['stepList']],
                         [('read', 0), ('read', 1), ('select', 1), ('exists', 0), ('filter', 0), ('read', 1), ('read', 2), ('filter', 2), ('select', 2), ('exists', 1), ('filter', 1), ('join', 0),
                          ('select', 0), ('order', 0), ('output', 0)])
        self.assertEqual([one['title'] for one in plan['stepList'] if one['kind'] in ('exists', 'filter')],
                         ['Test IN', 'Keep the rows of WHERE', 'Keep the rows of WHERE', 'Test EXISTS', 'Keep the rows of ON'])
        # the notes are read by the keys of the courses kept; the notes of the query inside ON by the keys of those notes, with what the query tests of them itself
        course, enrollment, note, later = plan['readList']
        self.assertEqual((enrollment['key'], note['key'], later['key']), (None, {'attribute': 'objectid', 'fromVar': 'cTestedKept'}, {'attribute': 'objectid', 'fromVar': 'n'}))
        self.assertEqual([(one.get('attribute'), one.get('operator')) for one in ET.fromstring(later['fetchXml']).findall('entity/filter/condition')], [('documentbody', 'not-null'), ('objectid', 'in')])
        batch = file_of(out, 'Batch.cs')
        for part in ('return Rows.Exists(c, exists1, "#exists1", "#exists1.",', 'l => l["c.cr_courseid"], r => r["#in"]);', 'var test = (bool?)r["#exists1"];',
                     '["#k1"] = r["n2.objectid"],', 'return Rows.Exists(n, exists2, "#exists2", "#exists2.",', 'l => new object[] { l["n.objectid"] },', 'r => new object[] { r["#k1"] },',
                     'row => Sql.True(Sql.Gt(row["#exists2.#k2"], row["n.createdon"])));', 'var test = Sql.Not((bool?)r["#exists2"]);', 'return Rows.Join(cTestedKept, nTestedKept, "", JoinKind.Left,',
                     'Sql.Reverse(r["n.filename"])', '114),'):
            self.assertIn(part, batch)
        # in WHERE, tied to the rows by equal values: the rows of the query are read by the keys of those rows
        out = self.converted('select a.name from account a where exists (select top 1 1 from contact c where c.parentcustomerid = a.accountid and c.statecode = 0) and a.statecode = 0')
        self.assertEqual([one['kind'] for one in out['plan']['stepList']], ['read', 'read', 'select', 'exists', 'filter', 'select', 'output'])
        self.assertEqual(out['plan']['readList'][1]['key'], {'attribute': 'parentcustomerid', 'fromVar': 'a'})
        # NOT IN is unknown beside a NULL, as SQL has it: the step answers true, false or NULL, and the test says NOT of it
        out = self.converted('select a.name, case when exists (select 1 from contact c where c.parentcustomerid = a.accountid) then 1 else 0 end has from account a '
                             'where a.ownerid not in (select u.systemuserid from systemuser u where u.isdisabled = 1)')
        batch = file_of(out, 'Batch.cs')
        for part in ('l => l["a.ownerid"], r => r["#in"]);', 'var test = Sql.Not((bool?)r["#exists1"]);', '["has"] = (Sql.True((bool?)r["#exists2"]) ? (object)1 : (object)0),'):
            self.assertIn(part, batch)
        # in the ON of an inner join it is a test of the rows joined; of a left join it has a rule only on the table joined alone
        out = self.converted('select a.name, c.fullname from account a join contact c on c.parentcustomerid = a.accountid '
                             'and exists (select 1 from task t where t.regardingobjectid = c.contactid and t.ownerid = a.ownerid)')
        self.assertEqual([(one['kind'], one['title']) for one in out['plan']['stepList']][2:6],
                         [('join', 'Join c'), ('read', 'Read task'), ('select', 'Compute the columns of exists1'), ('exists', 'Test EXISTS')])
        self.refused('select a.name, c.fullname from account a left join contact c on c.parentcustomerid = a.accountid '
                     'and exists (select 1 from task t where t.regardingobjectid = c.contactid and t.ownerid = a.ownerid)', 'ON of a LEFT JOIN', 'exists')
        self.refused('select a.name from account a where exists (select c.parentcustomerid from contact c where c.parentcustomerid = a.accountid group by c.parentcustomerid having count(*) > 1)',
                     'groups or aggregates', 'exists')
        self.refused('select a.name from account a where a.accountid in (select c.parentcustomerid, c.contactid from contact c)', 'answering one column', 'a.accountid in', 'sql')
        self.refused('select a.name from account a where exists (select 1 from contact c join task t on t.regardingobjectid = a.accountid where c.statecode = 0)', 'elsewhere than in a test', 'a.accountid')
        self.refused('select a.ownerid, count(*) n from account a where a.statecode = 0 group by a.ownerid having exists (select 1 from contact c where c.ownerid = a.ownerid)', 'none where it stands', 'exists')

    def test_columns_without_their_table_are_said_once(self):
        out = self.converted('select name, revenue, c.fullname, dateadd(hh, 9, createdon) made from account a join contact c on c.parentcustomerid = a.accountid')
        self.assertEqual([one['text'] for one in out['problemList'] if one['level'] == 'warning'],
                         ['3 columns written without their table are taken as columns of a (name, revenue, createdon): write one as table.column when it is of another table'])
        # the part of a date DATEADD names is no column: the * of a query stands for the columns named of it only
        out = self.converted('select dateadd(hh, 9, createdon) made from (select distinct a.* from account a) x')
        self.assertEqual([one.get('name') for one in ET.fromstring(out['plan']['readList'][0]['fetchXml']).findall('entity/attribute')], ['createdon'])

    def test_window_functions(self):
        out = self.converted('''select a.name, row_number() over (partition by a.ownerid order by a.revenue desc, a.name) as n, dense_rank() over (order by a.revenue) d,
count(*) over (partition by a.ownerid) as owned, sum(a.revenue) over () total
from account a where a.statecode = 0''')
        self.assertEqual([(one['kind'], one['var']) for one in out['plan']['stepList']], [('read', 'a'), ('window', 'aOver'), ('select', 'result'), ('output', '')])
        batch = file_of(out, 'Batch.cs')
        for part in ('output = Rows.Number(output, "#window1", WindowKind.RowNumber,', 'r => new object[] { r["a.ownerid"] },',
                     'new WindowOrder(r => r["a.revenue"], true),', 'new WindowOrder(r => r["a.name"], false));',
                     'output = Rows.Number(output, "#window2", WindowKind.DenseRank,', 'output = Rows.Over(output, "#window3",', 'g => Sql.Count(g.Rows));',
                     'g => Sql.Sum(g.Rows, r => r["a.revenue"]));', '["n"] = r["#window1"],', '["total"] = r["#window4"],'):
            self.assertIn(part, batch)
        # the columns a window is computed with are read
        self.assertEqual([one.get('name') for one in ET.fromstring(out['plan']['readList'][0]['fetchXml']).findall('entity/attribute')], ['name', 'ownerid', 'revenue'])
        self.assertIn('numbered in the order they were read', ' '.join(one['text'] for one in out['problemList'] if one['level'] == 'note'))
        self.refused('select name, sum(revenue) over (order by createdon) s from account', 'running value', 'sum(revenue)')
        self.refused('select name, sum(revenue) over (partition by ownerid rows unbounded preceding) s from account', 'frame of rows', 'sum(revenue)')
        self.refused('select name, lag(revenue) over (order by createdon) s from account', 'LAG has no rule', 'lag(revenue)')
        self.refused('select ownerid, count(*) c, row_number() over (order by ownerid) n from account group by ownerid', 'with GROUP BY', 'row_number()')
        self.refused('select name from account where row_number() over (order by name) = 1', 'stands in the SELECT list', 'row_number()', 'sql')
        self.refused('select name, row_number() over (partition by ownerid) n from account', 'ORDER BY is missing', 'row_number()', 'sql')

    def test_pivot(self):
        out = self.converted('''select p.accountid, p.[1] as first, p.[2] as second
from (select c.parentcustomerid as accountid, row_number() over (partition by c.parentcustomerid order by c.createdon) as pos, c.fullname
      from contact c where c.statecode = 0) s
pivot (max(fullname) for pos in ([1], [2])) p''')
        self.assertEqual([(one['kind'], one['var']) for one in out['plan']['stepList']],
                         [('read', 'c'), ('window', 'cNumbered'), ('select', 's'), ('pivot', 'p2'), ('select', 'result'), ('output', '')])
        self.assertEqual(out['plan']['stepList'][3]['text'], 'one row per accountid; a column per pos (1, 2): max(fullname)')
        batch = file_of(out, 'Batch.cs')
        for part in ('foreach (var g in Rows.Group(s, r => new object[] { r["accountid"] }))', '["accountid"] = g.First["accountid"],',
                     '["1"] = Sql.Max(', 'r => (Sql.True(Sql.Eq(r["pos"], "1")) ? (object)r["fullname"] : (object)null)),', '["first"] = r["1"],'):
            self.assertIn(part, batch)
        self.refused('select p.[1] from contact pivot (max(fullname) for statecode in ([1])) p', 'groups by every column', 'contact')
        self.refused('select p.[1] from (select a, k, v from t) s pivot (max(v) for z in ([1])) p', 'no column z', 'z', 'sql')
        self.refused('select p.[1] from (select a, k, v from t) s pivot (max(v) for k in ([1], [a])) p', 'two columns called a', '[a]', 'sql')
        self.refused('select a from (select a, k, v from t) s unpivot (v for k in (a, b)) p', 'UNPIVOT has no rule', 'unpivot')

    def test_table_joined_several_times_is_read_once(self):
        out = self.converted(EXAMPLE_QUESTION, name='Survey answers by question')
        plan = out['plan']
        self.assertEqual([one['kind'] for one in plan['stepList']],
                         ['read', 'filter', 'read', 'join', 'join', 'join', 'read', 'read', 'join', 'window', 'select', 'pivot', 'select', 'join', 'window', 'select', 'output'])
        response, answer, asked, question = plan['readList']
        # the pre-filter joins the surveys it keeps: a link-entity of the read of the responses, here and in the common table expression
        for read in (response, asked):
            link = ET.fromstring(read['fetchXml']).find('entity/link-entity')
            self.assertEqual((link.get('name'), link.get('link-type'), sorted(one.get('attribute') for one in link.findall('filter/condition'))), ('cr_survey', 'inner', ['cr_surveytype', 'statuscode']))
        # the three joins of the answers are one read: what all test once, the number of each as IN, by the keys of the responses kept
        self.assertEqual((answer['table'], answer['alias'], answer['joinList'], answer['key'], answer['file']),
                         ('cr_surveyanswer', '', ['a1', 'a2', 'a3'], {'attribute': 'cr_surveyresponseid', 'fromVar': 'r2Kept'}, 'Query/02-cr_surveyanswer.fetchxml'))
        fetch = ET.fromstring(answer['fetchXml'])
        self.assertEqual([(one.get('attribute'), one.get('operator'), [value.text for value in one.findall('value')]) for one in fetch.findall('entity/filter/condition')],
                         [('statecode', 'eq', []), ('cr_questionno', 'in', ['1', '2', '3']), ('cr_surveyresponseid', 'in', ['{keys}'])])
        self.assertEqual(sorted(one.get('name') for one in fetch.findall('entity/attribute')), ['cr_answer', 'cr_question', 'cr_questionno', 'cr_surveyresponseid', 'statecode'])
        self.assertEqual([one['inputList'] for one in plan['stepList'][3:6]], [['s2', 's3'], ['s4', 's3'], ['s5', 's3']])
        # the responses of the common table expression are read by the keys of the rows it is joined to: ROW_NUMBER is partitioned by that key
        self.assertEqual((asked['key'], question['key']), ({'attribute': 'cr_surveyresponseid', 'fromVar': 'joined3'}, {'attribute': 'cr_surveyresponseid', 'fromVar': 'r3'}))
        batch = file_of(out, 'Batch.cs')
        for part in ('return Dataverse.ReadByKey(service, Query.Text("02-cr_surveyanswer.fetchxml"), "", keys, null, true);',
                     'var right = Rows.Where(cr_surveyanswer, r => Sql.True(Sql.And(Sql.Eq(r["cr_questionno"], 2), Sql.Eq(r["statecode"], 0))));',
                     'return Rows.Join(joined, right, "a2.", JoinKind.Left,', 'r => new object[] { r["cr_surveyresponseid"] },',
                     'Sql.Format(Sql.DateAdd("hour", 9, r["r.createdon"]), "yyyy/MM/dd HH:mm"),', '["responses"] = r["#window1"],'):
            self.assertIn(part, batch)
        # joins that test nothing in common, or nothing at all, are still one read
        out = self.converted('select a.name, c1.fullname f1, c2.fullname f2, c3.fullname f3 from account a left join contact c1 on c1.parentcustomerid = a.accountid and c1.jobtitle = \'x\' '
                             'left join contact c2 on c2.parentcustomerid = a.accountid and c2.statecode = 0 and c2.gendercode = 2 left join contact c3 on a.accountid = c3.parentcustomerid')
        self.assertEqual([one['table'] for one in out['plan']['readList']], ['account', 'contact'])
        self.assertEqual([one.get('attribute') for one in ET.fromstring(out['plan']['readList'][1]['fetchXml']).findall('entity/filter//condition')], ['parentcustomerid'])
        self.assertIn('return Rows.Join(joined2, contact, "c3.", JoinKind.Left,', file_of(out, 'Batch.cs'))
        out = self.converted('select a.name, c1.fullname f1, c2.fullname f2 from account a left join contact c1 on c1.parentcustomerid = a.accountid and c1.jobtitle = \'x\' '
                             'left join contact c2 on c2.parentcustomerid = a.accountid and c2.statecode = 0 and c2.gendercode = 2')
        fetch = ET.fromstring(out['plan']['readList'][1]['fetchXml'])
        self.assertEqual(fetch.find('entity/filter/filter').get('type'), 'or')
        self.assertEqual(sorted(one.get('attribute') for one in fetch.findall('entity/filter/filter//condition')), ['gendercode', 'jobtitle', 'statecode'])
        # the joins that differ only in the value of one column are said together, beside the one that tests something else
        out = self.converted('select a.name, c0.fullname f0, c1.fullname f1, c2.fullname f2 from account a left join contact c0 on c0.parentcustomerid = a.accountid and c0.gendercode = 9 '
                             'left join contact c1 on c1.parentcustomerid = a.accountid and c1.importance = 1 and c1.gendercode <> 9 '
                             'left join contact c2 on c2.parentcustomerid = a.accountid and c2.importance = 2 and c2.gendercode <> 9')
        either = ET.fromstring(out['plan']['readList'][1]['fetchXml']).find('entity/filter/filter')
        self.assertEqual((either.get('type'), [(one.get('attribute'), one.get('operator')) for one in either.findall('condition')]), ('or', [('gendercode', 'eq')]))
        self.assertEqual([(one.get('attribute'), one.get('operator'), [value.text for value in one.findall('value')]) for one in either.findall('filter/condition')],
                         [('gendercode', 'ne', []), ('gendercode', 'not-null', []), ('importance', 'in', ['1', '2'])])
        # joined by another key, a table is read for itself
        out = self.converted('select a.name, c1.fullname f1, c2.fullname f2 from account a left join contact c1 on c1.parentcustomerid = a.accountid left join contact c2 on c2.accountid = a.accountid')
        self.assertEqual([one['table'] for one in out['plan']['readList']], ['account', 'contact', 'contact'])

    def test_no_rule_is_flagged_at_its_place(self):
        self.refused('select name from account union select fullname from contact', 'UNION', 'union')
        self.refused('select name, (select max(fullname) from contact) m from account', 'a query that answers a value', '(select max')
        self.refused('select a.name from account a right join contact c on c.parentcustomerid = a.accountid', 'RIGHT JOIN', 'right join')
        self.refused('select Name from EntityView', 'holds metadata', 'EntityView')
        self.refused('select a.name, v.LogicalName from account a join AttributeView v on v.Name = a.name', 'AttributeView', 'AttributeView')
        self.refused("select a.name, s.Value from account a join StringMap s on s.AttributeValue = a.industrycode and s.AttributeName = 'statuscode'", 'labels of another column', 'a.industrycode')
        self.refused('select name from', 'the name of a table was expected', '', 'sql')
        self.refused('select name, max(max(revenue)) from account group by name', 'aggregate inside an aggregate', 'max(revenue)', 'sql')
        # in a batch, the place is where the text stands in the variable that holds it
        self.refused("declare @s nvarchar(max) = 'select name, frobnicate(name) x from account'\nexec(@s)", 'FROBNICATE has no rule', 'frobnicate(name)')
        self.refused("declare @x int = 1\nset @x = @x + datepart(day, getdate())\nselect name from account where n = @x", 'several times', '@x', 'convert')


def dotnet_find() -> str:
    """the dotnet of this machine (DMT_DOTNET, else the one on the path), '' when it has none"""
    return os.environ.get('DMT_DOTNET') or shutil.which('dotnet') or ''


@unittest.skipUnless(dotnet_find(), 'no .NET SDK on this machine (dotnet on the path, or DMT_DOTNET): the program is checked as text only')
class TestProgramRuns(unittest.TestCase):
    """the program written from an example, compiled and run on a stand-in for Dataverse
    (tests/tsql2csharp_harness/: the stand-in, and a folder of rows per example): what it writes is
    what the T-SQL would answer on those rows. The first run fetches the SDK package from NuGet"""

    def program_run(self, sql: str, name: str, harness: str) -> list:
        """the lines the harness of an example prints: the steps, the requests sent, the CSV file"""
        root = tempfile.mkdtemp(prefix='dmt-tsql2csharp-run-')
        self.addCleanup(shutil.rmtree, root, True)
        answer = api_call('sql2fetchxml/tsql2csharp/export', {'sql': sql, 'name': name, 'dir': root})
        self.assertEqual(answer['code'], 0, answer['message'])
        shutil.copytree(os.path.join(HERE, 'tsql2csharp_harness'), os.path.join(root, 'harness'))
        env = {**os.environ, 'DOTNET_CLI_TELEMETRY_OPTOUT': '1', 'DOTNET_NOLOGO': '1'}
        # the program itself builds with nothing to say: the sources keep to what the compiler takes without a warning
        built = subprocess.run([dotnet_find(), 'build', '-c', 'Release'], cwd=answer['data']['dir'], env=env, capture_output=True, text=True, timeout=900)
        self.assertEqual(built.returncode, 0, built.stdout[-3000:])
        self.assertIn('0 Warning(s)', built.stdout)
        done = subprocess.run([dotnet_find(), 'run', '-c', 'Release'], cwd=os.path.join(root, 'harness', harness), env=env, capture_output=True, text=True, timeout=900)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-3000:])
        return [line.rstrip() for line in done.stdout.split('\n') if line.strip()]

    def test_question_program_answers_the_rows(self):
        line_list = self.program_run(EXAMPLE_QUESTION, 'Survey answers by question', 'question')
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


class TestApi(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix='dmt-tsql2csharp-')
        project_init(self.root, 'sql')
        self.ctx = ApiContext(self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def call(self, api: str, **param):
        answer = api_call(api, param, self.ctx)
        self.assertEqual(answer['code'], 0, answer['message'])
        return answer['data']

    def test_example_exported(self):
        example_list = self.call('sql2fetchxml/example/list', target='csharp')['exampleList']
        self.assertEqual([one['id'] for one in example_list], ['csharp-enrollment', 'csharp-total', 'csharp-survey', 'csharp-question', 'csharp-topic', 'csharp-picture'])
        example = example_list[2]
        self.assertTrue(self.call('sql2fetchxml/tsql2csharp/convert', sql=example['sql'], name=example['name'])['isConverted'])
        done = self.call('sql2fetchxml/tsql2csharp/export', sql=example['sql'], name=example['name'], dir=self.root)
        self.assertEqual(done['dir'], os.path.join(self.root, 'CourseSurveyAnswers'))
        self.assertTrue(os.path.isfile(os.path.join(done['dir'], 'Query', '01-r.fetchxml')))
        # C# sources carry the mark of utf-8; the queries do not
        with open(os.path.join(done['dir'], 'Batch.cs'), 'rb') as handle:
            self.assertTrue(handle.read().startswith(b'\xef\xbb\xbf'))
        with open(os.path.join(done['dir'], 'Query', '01-r.fetchxml'), 'rb') as handle:
            self.assertTrue(handle.read().startswith(b'<fetch'))
        packed = self.call('sql2fetchxml/tsql2csharp/zip', sql=example['sql'], name=example['name'])
        name_list = zipfile.ZipFile(io.BytesIO(base64.b64decode(packed['base64']))).namelist()
        self.assertEqual(packed['fileName'], 'CourseSurveyAnswers.zip')
        self.assertIn('CourseSurveyAnswers/Runtime/Sql.cs', name_list)
        self.assertEqual(len(name_list), done['fileCount'])
        self.assertEqual(api_call('sql2fetchxml/tsql2csharp/export', {'sql': 'select 1 +', 'dir': self.root}, self.ctx)['code'], -1)

    def test_query_made_at_once(self):
        # a new query needs nothing: it is given the next free name and the first example of its target
        one = self.call('sql2fetchxml/query/create')
        two = self.call('sql2fetchxml/query/create', target='csharp')
        self.assertEqual((one['name'], one['target'], one['sql']), ('Query 1', 'fetchxml', example_get('fetchxml-account')['sql']))
        self.assertEqual((two['name'], two['target'], two['sql']), ('Query 2', 'csharp', example_get('csharp-enrollment')['sql']))

    def test_query_kept_as_a_program(self):
        query = self.call('sql2fetchxml/query/create', sql=EXAMPLE, name='Survey answers', target='csharp', csharpOption={'sdk': 'xrm-tooling', 'isKeyedRead': True})
        # only what differs from the defaults is kept
        self.assertEqual((query['target'], query['csharpOption']), ('csharp', {'sdk': 'xrm-tooling'}))
        query = self.call('sql2fetchxml/query/update', id=query['id'], csharpOption={'isLinkMany': True})
        self.assertEqual(query['csharpOption'], {'isLinkMany': True})
        self.assertEqual(self.call('sql2fetchxml/query/create', sql='select name from account')['target'], 'fetchxml')
        self.assertEqual(api_call('sql2fetchxml/query/update', {'id': query['id'], 'target': 'python'}, self.ctx)['code'], -1)
        graph = self.call('sql2fetchxml/graph')
        self.assertIn('/sql2fetchxml/csharp/playground', [one['path'] for one in graph['nodeList']])
        # the overview of the playgrounds holds none of them, and points at each
        self.assertIn({'source': '/sql2fetchxml/playground', 'target': '/sql2fetchxml/csharp/playground', 'label': 'lists it'}, graph['edgeList'])
        self.assertEqual([one['path'] for one in graph['nodeList'] if one['parent'] == '/sql2fetchxml/playground'], [])
        # a query stands under the conversion it is written as
        self.assertEqual(next(one for one in graph['nodeList'] if one['path'] == query['path'])['parent'], '/sql2fetchxml/csharp')


if __name__ == '__main__':
    unittest.main()
