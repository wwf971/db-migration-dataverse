"""A plan written as a JavaScript program that runs as a batch on Node.js and reads Dataverse through
its Web API (doc/s2f_impl_tsql2javascript.md#the-program).

    javascript_file_list(plan, name, option, info) -> the files of a folder: [{ path, lang, what, text }]

        package.json, main.js         a program of Node.js: connect, run the steps, write a CSV file
        batch.js                      the plan itself: one function per step, called in order by run
        query/NN-table.fetchxml       the reads, as files the program reads beside itself
        runtime/*.js                  what every such program needs (javascript/runtime/): rows,
                                      T-SQL's meaning, the Web API, the settings, the CSV file
        batch.settings, README.md, plan.json, source/*.sql

It is the second writer of the same plan as tsql_csharp.py, and says everything the way that one
does: an expression is written with the functions of runtime/sql.js (one per function of
tsql_function.py, the name of its C# method with its first letter small), every value as SQL Server
holds it and NULL null; nothing is decided here that the plan did not decide. batch.js, sql.js and
rows.js need nothing of Node.js; main.js, settings.js, query.js and csv.js do (the files, the
command line), and dataverse.js needs fetch.

Start reading at BatchWriter.write.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List

from dmt.sql2fetchxml.sql_translate import tag_text
from dmt.sql2fetchxml.tsql_csharp import BINARY_METHOD, COMPARE_METHOD, EXPR_MAX, KIND_WORD, LINE_MAX, cell, comment_safe, wrap_list
from dmt.sql2fetchxml.tsql_function import AGGREGATE, FUNCTION
from dmt.sql2fetchxml.tsql_plan import col_list_of, walk

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'javascript')
RUNTIME_LIST = [('rows.js', 'A row, and what a step does with rows: join, group, sort'), ('sql.js', 'What T-SQL means: NULL, comparison, decimals, the functions'),
                ('dataverse.js', 'A FetchXML query sent through the Web API, every page, as rows; the connection'), ('query.js', 'The FetchXML files, read beside the program'),
                ('csv.js', 'The result written as a CSV file'), ('settings.js', 'The settings: command line, environment, batch.settings')]
# where a program runs, and with what it reads Dataverse (doc/s2f_impl_tsql2javascript.md#where-it-runs)
RUNTIME = {
    'node-webapi': {'label': 'Node.js 18 or later, Dataverse Web API v9.2 (fetch)', 'node': '>=18', 'apiVersion': '9.2'},
}
RUNTIME_DEFAULT = 'node-webapi'
WINDOW_KIND = {'row_number': 'RowNumber', 'rank': 'Rank', 'dense_rank': 'DenseRank'}
# the largest whole number a number of JavaScript holds exactly; a larger one is written as a decimal
SAFE_MAX = 9007199254740991


def js_name_of(csharp_name: str) -> str:
    """the function of sql.js of a method of Sql.cs: its first letter small (DateAdd is dateAdd)"""
    return csharp_name[0].lower() + csharp_name[1:]


def read_file_of(read) -> str:
    """where the FetchXML of a read stands in the folder: query/NN-table.fetchxml"""
    return 'query/' + read.file.split('/')[-1]


def package_name_of(name: str) -> str:
    """a name npm takes: small letters, words joined by -"""
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '-', name).lower() or 'tsql-batch'


def javascript_file_list(plan: dict, name: str, option: dict, info: dict) -> List[dict]:
    """info: { title, original, statement, isBatch, problemList, lineOf(pos) -> the line of the text given }"""
    runtime = RUNTIME[option.get('runtime') or RUNTIME_DEFAULT]
    title = info.get('title') or name
    replace = {'{{Name}}': name, '{{Title}}': comment_safe(title)}

    def template(file: str) -> str:
        with open(os.path.join(TEMPLATE_DIR, file), 'r', encoding='utf-8') as handle:
            text = handle.read()
        for key, value in replace.items():
            text = text.replace(key, value)
        return text

    batch = BatchWriter(plan, name, info).write()
    package = {'name': package_name_of(name), 'version': '1.0.0', 'description': f'{title}: a batch made by tsql2javascript', 'private': True, 'type': 'module',
               'main': 'main.js', 'scripts': {'start': 'node main.js'}, 'engines': {'node': runtime['node']}}
    file_list = [
        {'path': 'README.md', 'lang': 'markdown', 'what': 'What the batch does, how it is run, set and scheduled, what to check', 'text': ''},
        {'path': 'package.json', 'lang': 'json', 'what': f'The package: {runtime["label"]}; it needs no other package', 'text': json.dumps(package, ensure_ascii=False, indent=2) + '\n'},
        {'path': 'main.js', 'lang': 'javascript', 'what': 'The start of the program: connect, run the steps, write the CSV file', 'text': template('main.js')},
        {'path': 'batch.js', 'lang': 'javascript', 'what': 'The statement as steps, in the order they run: written from the T-SQL', 'text': batch},
        *[{'path': read_file_of(read), 'lang': 'xml', 'what': f'Read {read.index}: {read.root.table}', 'text': read.fetch_xml + '\n'} for read in plan['readList']],
        *[{'path': f'runtime/{file}', 'lang': 'javascript', 'what': what, 'text': template(f'runtime/{file}')} for file, what in RUNTIME_LIST],
        {'path': 'batch.settings', 'lang': 'text', 'what': 'The settings of the batch, each off until its line is uncommented', 'text': settings_text(plan, name)},
        {'path': 'plan.json', 'lang': 'json', 'what': 'The plan as data: the steps, the reads, the columns', 'text': json.dumps(plan_view(plan), ensure_ascii=False, indent=2) + '\n'},
        {'path': 'source/original.sql', 'lang': 'sql', 'what': 'The T-SQL as it was given', 'text': info['original']},
    ]
    if info.get('isBatch'):
        file_list.append({'path': 'source/statement.sql', 'lang': 'sql', 'what': 'The one statement the batch builds and runs', 'text': info['statement'].strip('\n') + '\n'})
    file_list[0]['text'] = readme_text(plan, name, runtime, info, file_list)
    return file_list


def plan_view(plan: dict) -> dict:
    """the plan as data for whoever reads it: without the expressions, which batch.js holds as code"""
    return {
        'stepList': [{key: step.get(key) for key in ('index', 'id', 'kind', 'title', 'text', 'var', 'inputList', 'keyInput', 'lane', 'method', 'line', 'fileLine', 'fileLineEnd')} for step in plan['stepList']],
        'readList': [{'index': read.index, 'id': read.id, 'file': read_file_of(read), 'table': read.root.table, 'alias': read.alias,
                      'linkList': [{'table': one['source'].table, 'alias': one['source'].key, 'kind': one['kind']} for one in read.link_list],
                      'parameterList': [one['name'] for one in read.param_list], 'key': {'attribute': read.key['attribute'], 'from': read.key['fromVar']} if read.key else None,
                      'isPagingCookie': read.is_paging_cookie} for read in plan['readList']],
        'columnList': plan['columnList'],
        'parameterList': [{'name': one['name'], 'source': one['source'], 'sql': one['sqlText']} for one in plan['parameterList']],
    }


class Js:
    """an expression of the plan written in JavaScript: every value as SQL Server holds it, NULL null,
    a condition true, false or null (unknown), each function a function of Sql.

    indent: the column the line of the expression starts at. What is too long for a line is broken
    after the bracket of a call, one value per line, a level deeper"""

    def __init__(self, row: str, group: str = ''):
        self.row = row          # what holds the row a column is read from
        self.group = group      # in a group step: what holds the group an aggregate is computed over

    def call(self, name: str, arg_list: list, indent: int) -> str:
        one_line = f'{name}({", ".join(one(indent) for one in arg_list)})'
        if '\n' not in one_line and indent + len(one_line) <= EXPR_MAX:
            return one_line
        pad = ' ' * (indent + 2)
        return f'{name}(\n{pad}' + f',\n{pad}'.join(one(indent + 2) for one in arg_list) + ')'

    def arg(self, node: dict):
        return lambda indent: self.value(node, indent)

    def value(self, node: dict, indent: int = 0) -> str:
        kind = node['type']
        if kind == 'literal':
            if node['kind'] == 'null':
                return 'null'
            return string_text(node['value']) if node['kind'] == 'string' else number_text(str(node['value']))
        if kind == 'col':
            return f'{self.row}.get({string_text(node["key"])})'
        if kind == 'var':
            return f'p.{field_name_of(node["name"])}'
        if kind == 'part':
            return string_text(node['name'])
        if kind == 'func':
            if node['name'] in ('#low', '#high'):
                return self.call(f'Dataverse.{"low" if node["name"] == "#low" else "high"}', [self.arg(node['argList'][0])], indent)
            return self.call(f'Sql.{js_name_of(FUNCTION[node["name"]][2])}', [self.arg(one) for one in node['argList']], indent)
        if kind == 'binary':
            # a + b + c is one call: Sql.add adds from the left, as T-SQL does
            operand_list = self.chain(node) if node['op'] == '+' else [node['left'], node['right']]
            return self.call(f'Sql.{js_name_of(BINARY_METHOD[node["op"]])}', [self.arg(one) for one in operand_list], indent)
        if kind == 'unary':
            operand = node['operand']
            if node['op'] == '+':
                return self.value(operand, indent)
            if operand['type'] == 'literal' and operand['kind'] == 'number' and not str(operand['value']).startswith('-'):
                return number_text(f'-{operand["value"]}')
            return self.call('Sql.neg', [self.arg(operand)], indent)
        if kind == 'cast':
            style = [lambda indent: str(node['style'])] if node['style'] is not None else []
            return self.call('Sql.cast', [lambda indent: string_text(node['typeText']), self.arg(node['expr']), *style], indent)
        if kind == 'case':
            return self.case(node, indent)
        if kind == 'agg':
            return self.aggregate(node, indent)
        raise ValueError(f'no JavaScript for a value of the kind {kind}')

    def chain(self, node: dict) -> List[dict]:
        if node['type'] == 'binary' and node['op'] == '+':
            return [*self.chain(node['left']), node['right']]
        return [node]

    def case(self, node: dict, indent: int) -> str:
        """CASE as a chain of ? : read from the top, like its WHENs"""
        def test_of(one: dict, inner: int) -> str:
            test = self.cond(one['when'], inner) if node['operand'] is None else self.call('Sql.eq', [self.arg(node['operand']), self.arg(one['when'])], inner)
            return f'Sql.isTrue({test})'
        other_of = lambda inner: self.value(node['else'], inner) if node['else'] else 'null'  # noqa: E731
        one_line = '(' + ' : '.join([*[f'{test_of(one, indent)} ? {self.value(one["then"], indent)}' for one in node['whenList']], other_of(indent)]) + ')'
        if '\n' not in one_line and indent + len(one_line) <= EXPR_MAX:
            return one_line
        inner = indent + 2
        pad = ' ' * inner
        part_list = []
        for one in node['whenList']:
            part = f'{test_of(one, inner)} ? {self.value(one["then"], inner)}'
            if '\n' in part or inner + len(part) > EXPR_MAX:
                part = f'{test_of(one, inner)}\n{pad}  ? {self.value(one["then"], inner + 2)}'
            part_list.append(part)
        part_list.append(other_of(inner))
        return f'(\n{pad}' + f'\n{pad}: '.join(part_list) + ')'

    def aggregate(self, node: dict, indent: int) -> str:
        rows = f'{self.group}.rows'
        if node['arg'] is None:
            return f'Sql.count({rows})'
        method = 'countDistinct' if node['isDistinct'] and node['name'] in ('count', 'count_big') else js_name_of(AGGREGATE[node['name']])
        return self.call(f'Sql.{method}', [lambda indent: rows, lambda indent: f'(r) => {Js("r").value(node["arg"], indent)}'], indent)

    def cond(self, node: dict, indent: int = 0) -> str:
        kind = node['type']
        if kind in ('and', 'or'):
            return self.call(f'Sql.{kind}', [(lambda indent, one=one: self.cond(one, indent)) for one in node['itemList']], indent)
        if kind == 'not':
            return self.call('Sql.not', [lambda indent: self.cond(node['item'], indent)], indent)
        if kind == 'compare':
            return self.call(f'Sql.{js_name_of(COMPARE_METHOD[node["op"]])}', [self.arg(node['left']), self.arg(node['right'])], indent)
        if kind == 'null':
            return self.call(f'Sql.{"isNotNull" if node["isNot"] else "isNull"}', [self.arg(node['expr'])], indent)
        if kind == 'mark':
            # what EXISTS or IN answered for the row, in the step before: true, false, or unknown (IN beside a NULL)
            text = f'{self.row}.get({string_text(node["column"])})'
            return f'Sql.not({text})' if node['isNot'] else text
        if kind == 'like':
            text = self.call('Sql.like', [self.arg(node['expr']), self.arg(node['pattern'])], indent)
        elif kind == 'between':
            text = self.call('Sql.between', [self.arg(node['expr']), self.arg(node['low']), self.arg(node['high'])], indent)
        elif kind == 'in':
            text = self.call('Sql.in', [self.arg(node['expr']), *[self.arg(one) for one in node['itemList']]], indent)
        else:
            raise ValueError(f'no JavaScript for a condition of the kind {kind}')
        return f'Sql.not({text})' if node['isNot'] else text


class BatchWriter:
    """batch.js: the columns of the result, the variables of the batch, run calling the steps in
    order, and one function per step"""

    def __init__(self, plan: dict, name: str, info: dict):
        self.plan = plan
        self.name = name
        self.info = info
        self.line_list: List[str] = []
        self.step_by_id: Dict[str, dict] = {one['id']: one for one in plan['stepList']}
        self.read_by_id = {read.id: read for read in plan['readList']}
        self.is_parameter = bool(plan['parameterList'])

    # ---------- the file: the part to read first
    def write(self) -> str:
        plan = self.plan
        step_list = [one for one in plan['stepList'] if one['kind'] != 'output']
        for step in plan['stepList']:
            step['method'] = f'step{step["index"]:02d}{KIND_WORD[step["kind"]]}' if step['kind'] != 'output' else ''
            step['line'] = self.info['lineOf'](step['pos'])
        self.head()
        self.column_list()
        if self.is_parameter:
            self.parameter_class()
        self.run(step_list)
        for step in step_list:
            self.add()
            step['fileLine'] = len(self.line_list) + 1
            self.step_function(step)
            step['fileLineEnd'] = len(self.line_list)
        return '\n'.join(self.line_list) + '\n'

    def add(self, text: str = '', level: int = 0) -> None:
        pad = '  ' * level
        for index, line in enumerate(text.split('\n')):
            self.line_list.append((pad + line if index == 0 or not line.startswith(' ') else line).rstrip() if line else '')

    def comment(self, text: str, level: int) -> None:
        for line in wrap_list(text, LINE_MAX - 2 * level - 3):
            self.add(f'// {line}' if line else '//', level)

    def head(self) -> None:
        title = self.info.get('title') or self.name
        self.comment(f'{title}: the T-SQL written as reads of Dataverse (FetchXML through the Web API) and steps computed on what they answer.', 0)
        self.comment('Generated by tsql2javascript from source/original.sql. What every such batch needs is in runtime/; this file is what is particular to this one.', 0)
        self.add('//')
        what_list = [step['title'] + (f' ({read_file_of(self.read_by_id[step["detail"]["read"]])})' if step['kind'] == 'read' else '') for step in self.plan['stepList']]
        width = max(len(one) for one in what_list)
        self.add(f'//   step  {"what":<{width}}  rows called')
        for step, what in zip(self.plan['stepList'], what_list):
            self.add(f'//   {step["index"]:>4}  {what:<{width}}  {step["var"] if step["kind"] != "output" else "(main.js: the CSV file)"}')
        self.add('//')
        self.comment('A value is as SQL Server holds it (a decimal a Decimal, a uniqueidentifier a Guid, a date a Date in UTC), NULL is null, and each function of T-SQL '
                     'is a function of Sql (runtime/sql.js), so that an expression answers what SQL Server answered. A row names its columns "alias.column"; the label of a '
                     'choice or a lookup (what the database views call {column}name) is "alias.column@label".', 0)
        self.add("import { Column, JoinKind, OrderKey, Row, Rows, WindowKind, WindowOrder } from './runtime/rows.js';")
        self.add("import { Dataverse } from './runtime/dataverse.js';")
        self.add("import { query } from './runtime/query.js';")
        self.add("import { Sql } from './runtime/sql.js';")
        self.add()

    def column_list(self) -> None:
        self.comment('The columns of the result, in the order of the SELECT list: its name, and what the comment beside it in the T-SQL calls it.', 0)
        self.add('export const columnList = [')
        for column in self.plan['columnList']:
            self.add(f'new Column({string_text(column["name"])}, {string_text(column["label"])}),', 1)
        self.add('];')
        self.add()

    def parameter_class(self) -> None:
        self.comment('The variables of the T-SQL batch that the statement names, computed once when the batch starts.', 0)
        self.add('export class Parameter {')
        for one in self.plan['parameterList']:
            self.comment(f'@{one["name"]}' + (f' {one["typeText"]} = {one["sqlText"]}' if one['source'] == 'declare' else ': given no value in the T-SQL; the setting Parameter.' + one['name']), 1)
            self.add(f'{field_name_of(one["name"])} = null;', 1)
        self.add()
        self.add('static read(settings) {', 1)
        self.add('const p = new Parameter();', 2)
        for one in self.plan['parameterList']:
            value = Js('').value(one['expr'], 8) if one['source'] == 'declare' else f'settings.parameter({string_text(one["name"])})'
            self.add(f'p.{field_name_of(one["name"])} = {value};', 2)
        self.add('return p;', 2)
        self.add('}', 1)
        self.add('}')
        self.add()

    def run(self, step_list: List[dict]) -> None:
        self.comment('The steps, in the order they run: each answers rows, which later steps take. The details of a step are in its function below. '
                     'service: the Dataverse of runtime/dataverse.js; log(text): where what is done is said.', 0)
        self.add('export async function run(service, settings, log) {')
        if self.is_parameter:
            self.add('const p = Parameter.read(settings);', 1)
            self.add()
        for step in step_list:
            self.comment(f'{step["index"]}. {step["title"]}', 1)
            self.add(f'const {step["var"]} = {"await " if step["kind"] == "read" else ""}{step["method"]}({", ".join(self.argument_list(step))});', 1)
            said = string_text(f'Step {step["index"]}  {step["title"]}: ')
            self.add(f'log({said} + {step["var"]}.length + " rows");', 1)
            self.add()
        self.add(f'return {step_list[-1]["var"]};', 1)
        self.add('}')

    # ---------- a step
    def input_list(self, step: dict) -> List[dict]:
        return [self.step_by_id[one] for one in step['inputList']]

    def is_parameter_used(self, step: dict) -> bool:
        found = []
        what = [step['detail']]
        if step['kind'] == 'read':
            what.append([one['expr'] for one in self.read_by_id[step['detail']['read']].param_list])
        walk(what, lambda node: found.append(node) if node['type'] == 'var' else None)
        return bool(found)

    def argument_list(self, step: dict) -> List[str]:
        """what a step is given: the service (a read), the rows of the steps before it, the variables of the batch"""
        out = []
        if step['kind'] == 'read':
            out.append('service')
            if step['keyInput']:
                out.append(self.step_by_id[step['keyInput']]['var'])
        out.extend(one['var'] for one in self.input_list(step))
        if self.is_parameter_used(step):
            out.append('p')
        return out

    def step_function(self, step: dict) -> None:
        kind = step['kind']
        self.comment(f'Step {step["index"]}, {kind}: {step["text"]}', 0)
        if step['line']:
            self.comment(f'(line {step["line"]} of the T-SQL)', 0)
        self.add(f'{"async " if kind == "read" else ""}function {step["method"]}({", ".join(self.argument_list(step))}) {{')
        getattr(self, f'step_{kind}')(step)
        self.add('}')

    def step_read(self, step: dict) -> None:
        read = self.read_by_id[step['detail']['read']]
        file = read_file_of(read).split('/')[-1]
        parameter = 'null'
        if read.param_list:
            parameter = 'parameter'
            self.comment('What the query tests is wider than the T-SQL, by a second at most: it only narrows what is read, and the next step tests exactly.', 1)
            self.add('const parameter = {', 1)
            for one in read.param_list:
                self.add(f'{string_text(one["name"])}: {Js("").value(one["expr"], 6)},', 2)
            self.add('};', 1)
        cookie = 'true' if read.is_paging_cookie else 'false'
        if not read.is_paging_cookie:
            self.comment('A linked table of this query can have several rows for one: its pages are asked for by their number, without the paging cookie.', 1)
        if read.member_list is not None:
            self.comment(f'Read once for the {len(read.member_list)} joins of {read.root.table}: the rows any of them tests for. Their columns have no alias yet ("column"): '
                         'each join takes its own rows and names their columns.', 1)
        if read.key:
            source = self.step_by_id[step['keyInput']]['var']
            self.comment(f'Only the rows the join needs: those whose {read.key["attribute"]} is a key of {source}.', 1)
            self.add(f'const keys = Rows.keys({source}, (r) => {Js("r").value(read.key["fromExpr"], 8)});', 1)
            self.add(f'return service.readByKey(query({string_text(file)}), {string_text(read.alias)}, keys, {parameter}, {cookie});', 1)
        else:
            self.add(f'return service.read(query({string_text(file)}), {string_text(read.alias)}, {parameter}, {cookie});', 1)

    def step_prefix(self, step: dict) -> None:
        self.add(f'return Rows.prefix({self.input_list(step)[0]["var"]}, {string_text(step["detail"]["prefix"])});', 1)

    def step_filter(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.add('const output = [];', 1)
        self.add(f'for (const r of {source}) {{', 1)
        self.add(f'const test = {Js("r").cond(step["detail"]["cond"], 8)};', 2)
        self.add('if (Sql.isTrue(test)) output.push(r);', 2)
        self.add('}', 1)
        self.add('return output;', 1)

    def key_pair(self, key_list: List[dict]) -> tuple:
        if not key_list:
            return 'null', 'null'
        return ('(l) => [' + ', '.join(Js('l').value(one['left'], 8) for one in key_list) + ']',
                '(r) => [' + ', '.join(Js('r').value(one['right'], 8) for one in key_list) + ']')

    def step_join(self, step: dict) -> None:
        detail = step['detail']
        left, right = [one['var'] for one in self.input_list(step)]
        kind = {'inner': 'Inner', 'left': 'Left', 'cross': 'Cross'}[detail['kind']]
        left_key, right_key = self.key_pair(detail['keyList'])
        on = f'(row) => Sql.isTrue({Js("row").cond(detail["on"], 8)})' if detail['on'] else 'null'
        if detail.get('rightCond'):
            self.comment(f'Of the rows of {right}, read once for several joins, those of this join.', 1)
            self.add(f'const right = Rows.where({right}, (r) => Sql.isTrue({Js("r").cond(detail["rightCond"], 8)}));', 1)
            right = 'right'
        if detail['rightPrefix']:
            self.comment(f'The columns of {right} are called "{detail["rightPrefix"]}column" in the joined rows.', 1)
        self.add(f'return Rows.join({left}, {right}, {string_text(detail["rightPrefix"])}, JoinKind.{kind},', 1)
        self.add(f'{left_key},', 2)
        self.add(f'{right_key},', 2)
        self.add(f'{on});', 2)

    def step_select(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.add(f'return {source}.map((r) => Row.of({{', 1)
        self.item_list(step['detail']['itemList'], Js('r'), 2)
        self.add('}));', 1)

    def step_group(self, step: dict) -> None:
        detail = step['detail']
        source = self.input_list(step)[0]['var']
        self.add('const output = [];', 1)
        if detail['keyList']:
            key = ', '.join(Js('r').value(one, 8) for one in detail['keyList'])
            self.add(f'for (const g of Rows.group({source}, (r) => [{key}])) {{', 1)
        else:
            self.comment('Aggregates with no GROUP BY: every row is one group, which is there even when there is no row.', 1)
            self.add(f'for (const g of Rows.groupAll({source})) {{', 1)
        writer = Js('g.first', 'g')
        if detail['having']:
            self.comment('HAVING', 2)
            self.add(f'const having = {writer.cond(detail["having"], 8)};', 2)
            self.add('if (!Sql.isTrue(having)) continue;', 2)
        self.comment('g.rows: the rows of the group; g.first: one of them, for what is the same in all (what is grouped by).', 2)
        self.add('output.push(Row.of({', 2)
        self.item_list(detail['itemList'], writer, 3)
        self.add('}));', 2)
        self.add('}', 1)
        self.add('return output;', 1)

    def step_exists(self, step: dict) -> None:
        detail = step['detail']
        left, right = [one['var'] for one in self.input_list(step)]
        self.comment(f'Each row with what the query answers for it, as the column {detail["column"]}: the step after this one tests it. The rows of the query ({right}) are '
                     + ('looked up by the values that tie them to the row' if detail['keyList'] else 'the same for every row')
                     + (f', and tested on the row joined with each (their columns called "{detail["rightPrefix"]}column").' if detail['on'] else '.'), 1)
        left_key, right_key = self.key_pair(detail['keyList'])
        on = f'(row) => Sql.isTrue({Js("row").cond(detail["on"], 8)})' if detail['on'] else 'null'
        self.add(f'return Rows.exists({left}, {right}, {string_text(detail["column"])}, {string_text(detail["rightPrefix"])},', 1)
        self.add(f'{left_key},', 2)
        self.add(f'{right_key},', 2)
        if detail['value'] is None:
            self.add(f'{on});', 2)
        else:
            self.add(f'{on},', 2)
            self.add(f'(l) => {Js("l").value(detail["value"], 8)}, (r) => {Js("r").value(detail["valueRight"], 8)});', 2)

    def step_split(self, step: dict) -> None:
        detail = step['detail']
        self.comment('Each row once per part of its text; the part is the column ' + detail['column'] + '. A row whose text is NULL has no part: it is '
                     + ('kept, the column NULL.' if detail['isOuter'] else 'left out.'), 1)
        self.add(f'return Rows.split({self.input_list(step)[0]["var"]}, {string_text(detail["column"])},', 1)
        self.add(f'(r) => {Js("r").value(detail["text"], 10)},', 2)
        self.add(f'{Js("").value(detail["separator"], 8) if not col_list_of(detail["separator"]) else "null"}, {"true" if detail["isOuter"] else "false"});', 2)

    def step_pivot(self, step: dict) -> None:
        """a PIVOT is a GROUP BY of the columns it does not name, with an aggregate per column it makes"""
        self.step_group(step)

    def step_window(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.comment('Each adds a column to the rows, which the step after this one names. The rows are not sorted: only numbered.', 1)
        self.add(f'let output = {source};', 1)
        for window in step['detail']['windowList']:
            self.comment(window['sqlText'], 1)
            partition = 'null'
            if window['partitionList']:
                partition = '(r) => [' + ', '.join(Js('r').value(one, 8) for one in window['partitionList']) + ']'
            if window['kind'] == 'aggregate':
                self.add(f'output = Rows.over(output, {string_text(window["column"])},', 1)
                self.add(f'{partition},', 2)
                self.add(f'(g) => {Js("g.first", "g").value(window["agg"], 10)});', 2)
                continue
            self.add(f'output = Rows.number(output, {string_text(window["column"])}, WindowKind.{WINDOW_KIND[window["kind"]]},', 1)
            self.add(f'{partition},', 2)
            order_list = [f'new WindowOrder((r) => {Js("r").value(one["expr"], 10)}, {"true" if one["isDesc"] else "false"})' for one in window['orderList']]
            self.add(',\n'.join(order_list) + ');', 2)
        self.add('return output;', 1)

    def item_list(self, item_list: List[dict], writer: Js, level: int) -> None:
        """the columns of a row: each with what the T-SQL calls it and, when it is computed, the T-SQL it is computed from"""
        for item in item_list:
            expr = item['expr']
            value = writer.value(expr, 2 * level)
            is_plain = expr['type'] == 'col' and not expr['isLabel'] and not expr.get('isWindow')
            if is_plain:
                self.add(f'{string_text(item["name"])}: {value},' + (f'  // {comment_safe(item["label"])}' if item['label'] else ''), level)
                continue
            sql_line_list = [line.rstrip() for line in item['sqlText'].strip().split('\n')]
            hidden = '' if not item['isHidden'] else 'for the SELECT around this one, the label of: ' if item.get('isLabelPassed') else 'for ORDER BY: '
            first = (f'{item["label"]}: ' if item['label'] else '') + hidden + sql_line_list[0].strip()
            if expr['type'] == 'col' and expr['isLabel'] and not item.get('isLabelPassed'):
                first += f'  (the label of {expr["name"]})'
            self.add(f'// {comment_safe(first)}', level)
            for line in sql_line_list[1:]:
                self.add(f'//   {comment_safe(line.strip())}', level)
            self.add(f'{string_text(item["name"])}: {value},', level)

    def step_distinct(self, step: dict) -> None:
        self.add(f'return Rows.distinct({self.input_list(step)[0]["var"]}, {", ".join(string_text(one) for one in step["detail"]["columnList"])});', 1)

    def step_order(self, step: dict) -> None:
        key = ', '.join(f'new OrderKey({string_text(one["column"])}, {"true" if one["isDesc"] else "false"})' for one in step['detail']['keyList'])
        self.add(f'return Rows.orderBy({self.input_list(step)[0]["var"]}, {key});', 1)

    def step_top(self, step: dict) -> None:
        self.add(f'return Rows.top({self.input_list(step)[0]["var"]}, {Js("").value(step["detail"]["count"], 8)});', 1)


# ---------- the other files

def settings_text(plan: dict, name: str) -> str:
    line_list = [
        f'# The settings of {name}. A line that starts with # is off. Each can also be given on the command line (--Output path)',
        '# or as an environment variable (BATCH_OUTPUT), which wins over this file: runtime/settings.js.',
        '',
        '# How Dataverse is reached. It holds a secret: give it as the environment variable BATCH_CONNECTION of the account the',
        '# batch runs as, not here. An application user of the environment (an app registration with a client secret):',
        '# Connection = AuthType=ClientSecret;Url=https://yourorg.crm.dynamics.com;ClientId=...;ClientSecret=...;TenantId=...',
        '# or a token got elsewhere (az account get-access-token --resource https://yourorg.crm.dynamics.com):',
        '# Connection = AuthType=Token;Url=https://yourorg.crm.dynamics.com;Token=...',
        '',
        '# The version of the Web API.',
        '# ApiVersion = 9.2',
        '',
        '# Where the result is written. {date} is the day of the run (yyyyMMdd).',
        f'# Output = {name}-{{date}}.csv',
        '',
        '# The first line of the file: name (the names of the columns), label (what the comments of the T-SQL call them), none.',
        '# OutputHeader = name',
        '',
        '# utf-8 (with the mark Excel reads it by) or utf-16le; another (shift_jis) needs the package iconv-lite beside the batch.',
        '# OutputEncoding = utf-8',
        '',
        '# The clock GETDATE() of the T-SQL read: that of the SQL Server. Here it is the clock of this machine, unless a zone is named (IANA).',
        '# GetDateTimeZone = Asia/Tokyo',
    ]
    for one in plan['parameterList']:
        if one['source'] == 'setting':
            line_list.extend(['', f'# @{one["name"]} of the T-SQL, which is given no value there.', f'Parameter.{one["name"]} = '])
    return '\n'.join(line_list) + '\n'


def readme_text(plan: dict, name: str, runtime: dict, info: dict, file_list: List[dict]) -> str:
    out = [f'# {info.get("title") or name}', '',
           'A batch: a program of Node.js that reads Dataverse with FetchXML through its Web API, computes the rest itself, and writes the result as a CSV file. '
           'It was written by **tsql2javascript** from a T-SQL ' + ('batch' if info.get('isBatch') else 'statement') + ' that ran on the SQL Server of the database (`source/original.sql`). '
           'The database itself cannot be reached where Dataverse is online, so what the statement said in one piece is said here as reads and steps.', '',
           '## The steps', '', '| | step | what | rows called |', '| --- | --- | --- | --- |']
    read_by_id = {read.id: read for read in plan['readList']}
    for step in plan['stepList']:
        what = cell(step['text'])
        if step['kind'] == 'read':
            what += f' (`{read_file_of(read_by_id[step["detail"]["read"]])}`)'
        out.append(f'| {step["index"]} | {cell(step["title"])} | {what} | {"`" + step["var"] + "`" if step["kind"] != "output" else ""} |')
    out.extend(['', 'Each step is a function of `batch.js`, called in this order by `run`. A read sends one FetchXML query (`GET {table set}?fetchXml=...`) and takes every page of its answer.', '',
                '## Run', '',
                f'{runtime["label"]}. It needs no package of npm: nothing to install.', '', '```', f'node main.js --Connection "..." --Output result.csv', '```', '',
                'The program ends with 0 when the file was written, with 1 when anything failed (the reason is on the error output). ',
                'To run it every night with the Windows Task Scheduler, or with cron:', '', '```',
                f'schtasks /Create /TN "{name}" /SC DAILY /ST 02:00 /TR "node C:\\batch\\{name}\\main.js" /RU <account>',
                f'0 2 * * *  cd /opt/batch/{name} && node main.js', '```', '',
                '## Settings', '', 'Given on the command line (`--Name value`), as an environment variable (`BATCH_NAME`), or in `batch.settings` beside the program; the first that has one wins.', '',
                '| setting | |', '| --- | --- |',
                '| `Connection` | `AuthType=ClientSecret;Url=...;ClientId=...;ClientSecret=...[;TenantId=...]` (an application user of the environment), or `AuthType=Token;Url=...;Token=...`. '
                'It holds a secret: give it as the environment variable `BATCH_CONNECTION` of the account the batch runs as |',
                f'| `ApiVersion` | The version of the Web API: `{runtime["apiVersion"]}` by default |',
                f'| `Output` | Where the CSV file is written; `{{date}}` is the day of the run. By default `{name}-{{date}}.csv` |',
                '| `OutputHeader` | `name` (the names of the columns), `label` (what the comments of the T-SQL call them), `none` |',
                '| `OutputEncoding` | `utf-8` (with its mark, which Excel reads) or `utf-16le`; another, such as `shift_jis`, with the package `iconv-lite` installed beside the batch |',
                '| `GetDateTimeZone` | The clock `GETDATE()` read: that of the SQL Server, as an IANA name (`Asia/Tokyo`). By default the clock of the machine the batch runs on |'])
    out.extend(f'| `Parameter.{one["name"]}` | `@{one["name"]}` of the T-SQL, which is given no value there |' for one in plan['parameterList'] if one['source'] == 'setting')
    said_list = [one for one in info.get('problemList') or [] if one['level'] in ('warning', 'note')]
    out.extend(['', '## What to check', '',
                'The program has not run against the data yet. Run it beside the original on the same data and compare the rows before it replaces the original. '
                'What the conversion decided, each with its line in `source/original.sql`:', ''])
    out.extend(f'- **{one["level"]}**{tag_text(one.get("tagList", ()))}, line {one["line"]}: {one["text"]}' for one in said_list)
    if not said_list:
        out.append('- Nothing was decided that needs a look.')
    out.extend(['', 'What can differ from SQL Server whatever the statement:', '',
                '- **Labels** (what the database views call `{column}name`, and what `StringMap` holds) are the formatted values of the Web API, in the language of the account the batch runs as.',
                '- **Dates** are compared and written in UTC, as the database stores them, so `DATEADD(hour, 9, ...)` of the T-SQL still means what it meant. '
                '`GETDATE()` is the clock of the machine the batch runs on (`GetDateTimeZone`).',
                '- **Numbers** are kept apart by the type of their column, read from the metadata of each table when the batch starts: a whole number stays whole (7 / 2 is 3), '
                'a decimal or money is exact. A float column holding a whole value is taken as a whole number.',
                '- **Text** is compared without regard to case and to spaces at the end, as the usual collation of Dataverse does (`Sql.textCompare`).',
                '- **Security**: the batch sees the rows its application user may read. The SQL Server login saw every row.',
                '', '## Files', '', '| file | |', '| --- | --- |'])
    out.extend(f'| `{one["path"]}` | {cell(one["what"])} |' for one in file_list)
    return '\n'.join(out) + '\n'


# ---------- small things

def field_name_of(name: str) -> str:
    """a variable of the batch as a field of the program: @SinceDays is sinceDays"""
    out = re.sub(r'[^A-Za-z0-9_]', '', name)
    if not out or not (out[0].isalpha() or out[0] == '_'):
        out = f'v{out}'
    return out[0].lower() + out[1:]


def string_text(value: str) -> str:
    """a text as JavaScript writes it"""
    out = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r').replace('\n', '\\n').replace('\t', '\\t').replace('\0', '\\u0000')
    return '"' + out.replace('\u2028', '\\u2028').replace('\u2029', '\\u2029') + '"'


def number_text(value: str) -> str:
    """a number of T-SQL as JavaScript writes it: a whole number a number (a decimal when it is too
    large to be held exactly), a number with a point a decimal (Sql.decimal), one with an exponent a float"""
    text = value.strip()
    sign = '-' if text.startswith('-') else ''
    body = text.lstrip('+-')
    if body.lower().startswith('0x'):
        return sign + body
    if re.fullmatch(r'\d+', body):
        number = int(body)
        return sign + str(number) if number <= SAFE_MAX else f'Sql.decimal("{sign}{number}")'
    if 'e' in body.lower():
        return sign + (f'0{body}' if body.startswith('.') else body)
    if body.endswith('.'):
        body += '0'
    return f'Sql.decimal("{sign}{"0" + body if body.startswith(".") else body}")'
