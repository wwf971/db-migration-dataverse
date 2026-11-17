"""A plan written as a C# program that runs as a batch (doc/s2f_impl_tsql2csharp.md#the-program).

    csharp_file_list(plan, name, option, info) -> the files of a folder: [{ path, lang, what, text }]

        {Name}.csproj, Program.cs      a console program: connect, run the steps, write a CSV file
        Batch.cs                       the plan itself: one method per step, called in order by Run
        Query/NN-table.fetchxml        the reads, as files the program reads beside itself
        Runtime/*.cs                   what every such program needs (csharp/): rows, T-SQL's meaning, the SDK
        batch.settings, README.md, plan.json, source/*.sql

Only Batch.cs and the queries are particular to a statement. An expression of the statement is
written with the methods of Runtime/Sql.cs (one per function of tsql_function.py), every value an
object and NULL null, so that it answers what SQL Server answered; nothing is decided here that the
plan did not decide. The sources keep to C# 7.3, which both .NET Framework and .NET compile.

Start reading at BatchWriter.write.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional

from dmt.sql2fetchxml.sql_translate import tag_text
from dmt.sql2fetchxml.tsql_function import AGGREGATE, FUNCTION
from dmt.sql2fetchxml.tsql_plan import col_list_of, walk

TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'csharp')
RUNTIME_LIST = [('Rows.cs', 'A row, and what a step does with rows: join, group, sort'), ('Sql.cs', 'What T-SQL means: NULL, comparison, the functions'),
                ('Dataverse.cs', 'A FetchXML query sent through the SDK, every page, as rows; the connection'), ('Query.cs', 'The FetchXML files, read beside the program'),
                ('Csv.cs', 'The result written as a CSV file'), ('Settings.cs', 'The settings: command line, environment, batch.settings')]
SDK = {
    'dataverse-client': {'label': '.NET 8, Dataverse ServiceClient (online)', 'targetFramework': 'net8.0',
                         'package': '<PackageReference Include="Microsoft.PowerPlatform.Dataverse.Client" Version="1.*" />'},
    'xrm-tooling': {'label': '.NET Framework 4.8, CrmServiceClient (on-premises and online)', 'targetFramework': 'net48',
                    'package': '<PackageReference Include="Microsoft.CrmSdk.XrmTooling.CoreAssembly" Version="9.1.*" />'},
}
SDK_DEFAULT = 'dataverse-client'
COMPARE_METHOD = {'=': 'Eq', '<>': 'Ne', '!=': 'Ne', '<': 'Lt', '<=': 'Le', '>': 'Gt', '>=': 'Ge', '!<': 'Ge', '!>': 'Le'}
BINARY_METHOD = {'+': 'Add', '-': 'Sub', '*': 'Mul', '/': 'Div', '%': 'Mod'}
KIND_WORD = {'read': 'Read', 'filter': 'Filter', 'join': 'Join', 'exists': 'Exists', 'split': 'Split', 'window': 'Window', 'group': 'Group', 'pivot': 'Pivot', 'select': 'Select', 'distinct': 'Distinct', 'order': 'Order',
             'top': 'Top', 'prefix': 'Prefix'}
WINDOW_KIND = {'row_number': 'RowNumber', 'rank': 'Rank', 'dense_rank': 'DenseRank'}
LINE_MAX = 118
# an expression starts after what it is given to (["name"] = ...): it is broken a little before the end of the line
EXPR_MAX = 104


def class_name_of(name: str, fallback: str = 'TsqlBatch') -> str:
    """the name of the program, of what a person calls it: its letters and digits, each word with a capital"""
    part_list = [part for part in re.split(r'[^A-Za-z0-9]+', name or '') if part]
    out = ''.join(part[0].upper() + part[1:] for part in part_list)
    if not out:
        return fallback
    return out if out[0].isalpha() else f'Batch{out}'


def csharp_file_list(plan: dict, name: str, option: dict, info: dict) -> List[dict]:
    """info: { title, original, statement, isBatch, problemList, lineOf(pos) -> the line of the text given }"""
    sdk = SDK[option.get('sdk') or SDK_DEFAULT]
    replace = {'{{Namespace}}': name, '{{Name}}': name, '{{Title}}': info.get('title') or name, '{{TargetFramework}}': sdk['targetFramework'], '{{PackageReference}}': f'    {sdk["package"]}'}

    def template(file: str) -> str:
        with open(os.path.join(TEMPLATE_DIR, file), 'r', encoding='utf-8') as handle:
            text = handle.read()
        for key, value in replace.items():
            text = text.replace(key, value)
        return text

    batch = BatchWriter(plan, name, info).write()
    file_list = [
        {'path': 'README.md', 'lang': 'markdown', 'what': 'What the batch does, how it is built, set and scheduled, what to check', 'text': ''},
        {'path': f'{name}.csproj', 'lang': 'xml', 'what': f'The project: {sdk["label"]}', 'text': template('project.csproj')},
        {'path': 'Program.cs', 'lang': 'csharp', 'what': 'The start of the program: connect, run the steps, write the CSV file', 'text': template('Program.cs')},
        {'path': 'Batch.cs', 'lang': 'csharp', 'what': 'The statement as steps, in the order they run: written from the T-SQL', 'text': batch},
        *[{'path': read.file, 'lang': 'xml', 'what': f'Read {read.index}: {read.root.table}', 'text': read.fetch_xml + '\n'} for read in plan['readList']],
        *[{'path': f'Runtime/{file}', 'lang': 'csharp', 'what': what, 'text': template(file)} for file, what in RUNTIME_LIST],
        {'path': 'batch.settings', 'lang': 'text', 'what': 'The settings of the batch, each off until its line is uncommented', 'text': settings_text(plan, name)},
        {'path': 'plan.json', 'lang': 'json', 'what': 'The plan as data: the steps, the reads, the columns', 'text': json.dumps(plan_view(plan), ensure_ascii=False, indent=2) + '\n'},
        {'path': 'source/original.sql', 'lang': 'sql', 'what': 'The T-SQL as it was given', 'text': info['original']},
    ]
    if info.get('isBatch'):
        file_list.append({'path': 'source/statement.sql', 'lang': 'sql', 'what': 'The one statement the batch builds and runs', 'text': info['statement'].strip('\n') + '\n'})
    file_list[0]['text'] = readme_text(plan, name, sdk, info, file_list)
    return file_list


def plan_view(plan: dict) -> dict:
    """the plan as data for whoever reads it: without the expressions, which Batch.cs holds as code"""
    return {
        'stepList': [{key: step.get(key) for key in ('index', 'id', 'kind', 'title', 'text', 'var', 'inputList', 'keyInput', 'lane', 'method', 'line', 'fileLine', 'fileLineEnd')} for step in plan['stepList']],
        'readList': [{'index': read.index, 'id': read.id, 'file': read.file, 'table': read.root.table, 'alias': read.alias,
                      'linkList': [{'table': one['source'].table, 'alias': one['source'].key, 'kind': one['kind']} for one in read.link_list],
                      'parameterList': [one['name'] for one in read.param_list], 'key': {'attribute': read.key['attribute'], 'from': read.key['fromVar']} if read.key else None,
                      'isPagingCookie': read.is_paging_cookie} for read in plan['readList']],
        'columnList': plan['columnList'],
        'parameterList': [{'name': one['name'], 'source': one['source'], 'sql': one['sqlText']} for one in plan['parameterList']],
    }


class Cs:
    """an expression of the plan written in C#: every value an object, NULL null, a condition a bool?
    (true, false, or null for unknown), each function a method of Sql.

    indent: the column the line of the expression starts at. What is too long for a line is broken
    after the bracket of a call, one value per line, a level deeper"""

    def __init__(self, row: str, group: str = ''):
        self.row = row          # what holds the row a column is read from
        self.group = group      # in a group step: what holds the group an aggregate is computed over

    def call(self, name: str, arg_list: list, indent: int) -> str:
        """name(a, b, ...): arg_list holds, for each value, what writes it at an indent"""
        one_line = f'{name}({", ".join(one(indent) for one in arg_list)})'
        if '\n' not in one_line and indent + len(one_line) <= EXPR_MAX:
            return one_line
        pad = ' ' * (indent + 4)
        return f'{name}(\n{pad}' + f',\n{pad}'.join(one(indent + 4) for one in arg_list) + ')'

    def arg(self, node: dict):
        """a value given to a method. NULL written out is said to be one value: alone where any number
        of values is taken, null would be taken as no values at all"""
        if node['type'] == 'literal' and node['kind'] == 'null':
            return lambda indent: '(object)null'
        return lambda indent: self.value(node, indent)

    def value(self, node: dict, indent: int = 0) -> str:
        kind = node['type']
        if kind == 'literal':
            if node['kind'] == 'null':
                return 'null'
            return string_text(node['value']) if node['kind'] == 'string' else number_text(str(node['value']))
        if kind == 'col':
            return f'{self.row}[{string_text(node["key"])}]'
        if kind == 'var':
            return f'p.{field_name_of(node["name"])}'
        if kind == 'part':
            return string_text(node['name'])
        if kind == 'func':
            if node['name'] in ('#low', '#high'):
                return self.call(f'Dataverse.{"Low" if node["name"] == "#low" else "High"}', [self.arg(node['argList'][0])], indent)
            return self.call(f'Sql.{FUNCTION[node["name"]][2]}', [self.arg(one) for one in node['argList']], indent)
        if kind == 'binary':
            # a + b + c is one call: Sql.Add adds from the left, as T-SQL does
            operand_list = self.chain(node) if node['op'] == '+' else [node['left'], node['right']]
            return self.call(f'Sql.{BINARY_METHOD[node["op"]]}', [self.arg(one) for one in operand_list], indent)
        if kind == 'unary':
            operand = node['operand']
            if node['op'] == '+':
                return self.value(operand, indent)
            if operand['type'] == 'literal' and operand['kind'] == 'number' and not str(operand['value']).startswith('-'):
                return number_text(f'-{operand["value"]}')
            return self.call('Sql.Neg', [self.arg(operand)], indent)
        if kind == 'cast':
            style = [lambda indent: str(node['style'])] if node['style'] is not None else []
            return self.call('Sql.Cast', [lambda indent: string_text(node['typeText']), self.arg(node['expr']), *style], indent)
        if kind == 'case':
            return self.case(node, indent)
        if kind == 'agg':
            return self.aggregate(node, indent)
        # a condition where a value stands: 1, 0 or NULL would be T-SQL's bit; no statement of T-SQL writes it
        raise ValueError(f'no C# for a value of the kind {kind}')

    def chain(self, node: dict) -> List[dict]:
        """the values of a + b + c, from the left"""
        if node['type'] == 'binary' and node['op'] == '+':
            return [*self.chain(node['left']), node['right']]
        return [node]

    def case(self, node: dict, indent: int) -> str:
        """CASE as a chain of ? : read from the top, like its WHENs. Each answer is said to be an
        object, since they may be of different types"""
        def test_of(one: dict, inner: int) -> str:
            test = self.cond(one['when'], inner) if node['operand'] is None else self.call('Sql.Eq', [self.arg(node['operand']), self.arg(one['when'])], inner)
            return f'Sql.True({test})'
        other_of = lambda inner: f'(object){self.value(node["else"], inner)}' if node['else'] else '(object)null'  # noqa: E731
        one_line = '(' + ' : '.join([*[f'{test_of(one, indent)} ? (object){self.value(one["then"], indent)}' for one in node['whenList']], other_of(indent)]) + ')'
        if '\n' not in one_line and indent + len(one_line) <= EXPR_MAX:
            return one_line
        # one WHEN per line; a WHEN too long for its line answers on the line after it
        inner = indent + 4
        pad = ' ' * inner
        part_list = []
        for one in node['whenList']:
            part = f'{test_of(one, inner)} ? (object){self.value(one["then"], inner)}'
            if '\n' in part or inner + len(part) > EXPR_MAX:
                part = f'{test_of(one, inner)}\n{pad}    ? (object){self.value(one["then"], inner + 4)}'
            part_list.append(part)
        part_list.append(other_of(inner))
        return f'(\n{pad}' + f'\n{pad}: '.join(part_list) + ')'

    def aggregate(self, node: dict, indent: int) -> str:
        rows = f'{self.group}.Rows'
        if node['arg'] is None:
            return f'Sql.Count({rows})'
        method = 'CountDistinct' if node['isDistinct'] and node['name'] in ('count', 'count_big') else AGGREGATE[node['name']]
        return self.call(f'Sql.{method}', [lambda indent: rows, lambda indent: f'r => {Cs("r").value(node["arg"], indent)}'], indent)

    def cond(self, node: dict, indent: int = 0) -> str:
        kind = node['type']
        if kind in ('and', 'or'):
            return self.call(f'Sql.{"And" if kind == "and" else "Or"}', [(lambda indent, one=one: self.cond(one, indent)) for one in node['itemList']], indent)
        if kind == 'not':
            return self.call('Sql.Not', [lambda indent: self.cond(node['item'], indent)], indent)
        if kind == 'compare':
            return self.call(f'Sql.{COMPARE_METHOD[node["op"]]}', [self.arg(node['left']), self.arg(node['right'])], indent)
        if kind == 'null':
            return self.call(f'Sql.{"IsNotNull" if node["isNot"] else "IsNull"}', [self.arg(node['expr'])], indent)
        if kind == 'mark':
            # what EXISTS or IN answered for the row, in the step before: true, false, or unknown (IN beside a NULL)
            text = f'(bool?){self.row}[{string_text(node["column"])}]'
            return f'Sql.Not({text})' if node['isNot'] else text
        if kind == 'like':
            text = self.call('Sql.Like', [self.arg(node['expr']), self.arg(node['pattern'])], indent)
        elif kind == 'between':
            text = self.call('Sql.Between', [self.arg(node['expr']), self.arg(node['low']), self.arg(node['high'])], indent)
        elif kind == 'in':
            text = self.call('Sql.In', [self.arg(node['expr']), *[self.arg(one) for one in node['itemList']]], indent)
        else:
            raise ValueError(f'no C# for a condition of the kind {kind}')
        return f'Sql.Not({text})' if node['isNot'] else text


class BatchWriter:
    """Batch.cs: the columns of the result, the variables of the batch, Run calling the steps in
    order, and one method per step"""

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
            step['method'] = f'Step{step["index"]:02d}{KIND_WORD[step["kind"]]}' if step['kind'] != 'output' else ''
            step['line'] = self.info['lineOf'](step['pos'])
        self.head(step_list)
        self.add('namespace ' + self.name)
        self.add('{')
        self.add('public static class Batch', 1)
        self.add('{', 1)
        self.column_list()
        if self.is_parameter:
            self.parameter_class()
        self.run(step_list)
        for step in step_list:
            self.add()
            step['fileLine'] = len(self.line_list) + 1
            self.step_method(step)
            # the last line of the method: its closing brace
            step['fileLineEnd'] = len(self.line_list)
        self.add('}', 1)
        self.add('}')
        return '\n'.join(self.line_list) + '\n'

    def add(self, text: str = '', level: int = 0) -> None:
        """a line, or several (a text holding line breaks keeps its own indents after the first)"""
        pad = '    ' * level
        for index, line in enumerate(text.split('\n')):
            self.line_list.append((pad + line if index == 0 or not line.startswith(' ') else line).rstrip() if line else '')

    def comment(self, text: str, level: int) -> None:
        for line in wrap_list(text, LINE_MAX - 4 * level - 3):
            self.add(f'// {line}' if line else '//', level)

    def head(self, step_list: List[dict]) -> None:
        title = self.info.get('title') or self.name
        self.comment(f'{title}: the T-SQL written as reads of Dataverse (FetchXML) and steps computed on what they answer.', 0)
        self.comment('Generated by tsql2csharp from source/original.sql. What every such batch needs is in Runtime/; this file is what is particular to this one.', 0)
        self.add('//')
        what_list = [step['title'] + (f' ({self.read_by_id[step["detail"]["read"]].file})' if step['kind'] == 'read' else '') for step in self.plan['stepList']]
        width = max(len(one) for one in what_list)
        self.add(f'//   step  {"what":<{width}}  rows called')
        for step, what in zip(self.plan['stepList'], what_list):
            self.add(f'//   {step["index"]:>4}  {what:<{width}}  {step["var"] if step["kind"] != "output" else "(Program.cs: the CSV file)"}')
        self.add('//')
        self.comment('A value is an object, NULL is null, and each function of T-SQL is a method of Sql (Runtime/Sql.cs), so that an expression answers what SQL Server answered. '
                     'A row names its columns "alias.column"; the label of a choice or a lookup (what the database views call {column}name) is "alias.column@label".', 0)
        self.add('using System;')
        self.add('using System.Collections.Generic;')
        self.add('using Microsoft.Xrm.Sdk;')
        self.add()

    def column_list(self) -> None:
        self.comment('The columns of the result, in the order of the SELECT list: its name, and what the comment beside it in the T-SQL calls it.', 2)
        self.add('public static readonly Column[] ColumnList =', 2)
        self.add('{', 2)
        for column in self.plan['columnList']:
            self.add(f'new Column({string_text(column["name"])}, {string_text(column["label"])}),', 3)
        self.add('};', 2)
        self.add()

    def parameter_class(self) -> None:
        self.comment('The variables of the T-SQL batch that the statement names, computed once when the batch starts.', 2)
        self.add('public sealed class Parameter', 2)
        self.add('{', 2)
        for one in self.plan['parameterList']:
            self.comment(f'@{one["name"]}' + (f' {one["typeText"]} = {one["sqlText"]}' if one['source'] == 'declare' else ': given no value in the T-SQL; the setting Parameter.' + one['name']), 3)
            self.add(f'public object {field_name_of(one["name"])};', 3)
        self.add()
        self.add('public static Parameter Read(Settings settings)', 3)
        self.add('{', 3)
        self.add('var p = new Parameter();', 4)
        for one in self.plan['parameterList']:
            value = Cs('').value(one['expr'], 16) if one['source'] == 'declare' else f'settings.Parameter({string_text(one["name"])})'
            self.add(f'p.{field_name_of(one["name"])} = {value};', 4)
        self.add('return p;', 4)
        self.add('}', 3)
        self.add('}', 2)
        self.add()

    def run(self, step_list: List[dict]) -> None:
        self.comment('The steps, in the order they run: each answers rows, which later steps take. The details of a step are in its method below.', 2)
        self.add('public static List<Row> Run(IOrganizationService service, Settings settings, Action<string> log)', 2)
        self.add('{', 2)
        if self.is_parameter:
            self.add('var p = Parameter.Read(settings);', 3)
            self.add()
        for step in step_list:
            self.comment(f'{step["index"]}. {step["title"]}', 3)
            self.add(f'var {step["var"]} = {step["method"]}({", ".join(self.argument_list(step))});', 3)
            said = string_text(f'Step {step["index"]}  {step["title"]}: ')
            self.add(f'log({said} + {step["var"]}.Count + " rows");', 3)
            self.add()
        self.add(f'return {step_list[-1]["var"]};', 3)
        self.add('}', 2)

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

    def argument_list(self, step: dict, is_declared: bool = False) -> List[str]:
        """what a step is given: the service (a read), the rows of the steps before it, the variables of the batch"""
        out = []
        if step['kind'] == 'read':
            out.append('IOrganizationService service' if is_declared else 'service')
            if step['keyInput']:
                out.append(('List<Row> ' if is_declared else '') + self.step_by_id[step['keyInput']]['var'])
        out.extend(('List<Row> ' if is_declared else '') + one['var'] for one in self.input_list(step))
        if self.is_parameter_used(step):
            out.append('Parameter p' if is_declared else 'p')
        return out

    def step_method(self, step: dict) -> None:
        kind = step['kind']
        self.comment(f'Step {step["index"]}, {kind}: {step["text"]}', 2)
        if step['line']:
            self.comment(f'(line {step["line"]} of the T-SQL)', 2)
        self.add(f'private static List<Row> {step["method"]}({", ".join(self.argument_list(step, True))})', 2)
        self.add('{', 2)
        getattr(self, f'step_{kind}')(step)
        self.add('}', 2)

    def step_read(self, step: dict) -> None:
        read = self.read_by_id[step['detail']['read']]
        file = read.file.split('/')[-1]
        parameter = 'null'
        if read.param_list:
            parameter = 'parameter'
            self.comment('What the query tests is wider than the T-SQL, by a second at most: it only narrows what is read, and the next step tests exactly.', 3)
            self.add('var parameter = new Dictionary<string, object>', 3)
            self.add('{', 3)
            for one in read.param_list:
                self.add(f'[{string_text(one["name"])}] = {Cs("").value(one["expr"], 16)},', 4)
            self.add('};', 3)
        cookie = 'true' if read.is_paging_cookie else 'false'
        if not read.is_paging_cookie:
            self.comment('A linked table of this query can have several rows for one: its pages are asked for by their number, without the paging cookie.', 3)
        if read.member_list is not None:
            self.comment(f'Read once for the {len(read.member_list)} joins of {read.root.table}: the rows any of them tests for. Their columns have no alias yet ("column"): '
                         'each join takes its own rows and names their columns.', 3)
        if read.key:
            source = self.step_by_id[step['keyInput']]['var']
            self.comment(f'Only the rows the join needs: those whose {read.key["attribute"]} is a key of {source}.', 3)
            self.add(f'var keys = Rows.Keys({source}, r => {Cs("r").value(read.key["fromExpr"], 16)});', 3)
            self.add(f'return Dataverse.ReadByKey(service, Query.Text({string_text(file)}), {string_text(read.alias)}, keys, {parameter}, {cookie});', 3)
        else:
            self.add(f'return Dataverse.Read(service, Query.Text({string_text(file)}), {string_text(read.alias)}, {parameter}, {cookie});', 3)

    def step_prefix(self, step: dict) -> None:
        self.add(f'return Rows.Prefix({self.input_list(step)[0]["var"]}, {string_text(step["detail"]["prefix"])});', 3)

    def step_filter(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.add('var output = new List<Row>();', 3)
        self.add(f'foreach (var r in {source})', 3)
        self.add('{', 3)
        self.add(f'var test = {Cs("r").cond(step["detail"]["cond"], 16)};', 4)
        self.add('if (Sql.True(test)) output.Add(r);', 4)
        self.add('}', 3)
        self.add('return output;', 3)

    def step_join(self, step: dict) -> None:
        detail = step['detail']
        left, right = [one['var'] for one in self.input_list(step)]
        kind = {'inner': 'Inner', 'left': 'Left', 'cross': 'Cross'}[detail['kind']]
        if detail['keyList']:
            left_key = 'l => new object[] { ' + ', '.join(Cs('l').value(one['left'], 16) for one in detail['keyList']) + ' }'
            right_key = 'r => new object[] { ' + ', '.join(Cs('r').value(one['right'], 16) for one in detail['keyList']) + ' }'
        else:
            left_key = right_key = 'null'
        on = f'row => Sql.True({Cs("row").cond(detail["on"], 16)})' if detail['on'] else 'null'
        if detail.get('rightCond'):
            self.comment(f'Of the rows of {right}, read once for several joins, those of this join.', 3)
            self.add(f'var right = Rows.Where({right}, r => Sql.True({Cs("r").cond(detail["rightCond"], 16)}));', 3)
            right = 'right'
        if detail['rightPrefix']:
            self.comment(f'The columns of {right} are called "{detail["rightPrefix"]}column" in the joined rows.', 3)
        self.add(f'return Rows.Join({left}, {right}, {string_text(detail["rightPrefix"])}, JoinKind.{kind},', 3)
        self.add(f'{left_key},', 4)
        self.add(f'{right_key},', 4)
        self.add(f'{on});', 4)

    def step_select(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.add(f'var output = new List<Row>({source}.Count);', 3)
        self.add(f'foreach (var r in {source})', 3)
        self.add('{', 3)
        self.add('output.Add(new Row', 4)
        self.add('{', 4)
        self.item_list(step['detail']['itemList'], Cs('r'), 5)
        self.add('});', 4)
        self.add('}', 3)
        self.add('return output;', 3)

    def step_group(self, step: dict) -> None:
        detail = step['detail']
        source = self.input_list(step)[0]['var']
        self.add('var output = new List<Row>();', 3)
        if detail['keyList']:
            key = ', '.join(Cs('r').value(one, 16) for one in detail['keyList'])
            self.add(f'foreach (var g in Rows.Group({source}, r => new object[] {{ {key} }}))', 3)
        else:
            self.comment('Aggregates with no GROUP BY: every row is one group, which is there even when there is no row.', 3)
            self.add(f'foreach (var g in Rows.GroupAll({source}))', 3)
        self.add('{', 3)
        writer = Cs('g.First', 'g')
        if detail['having']:
            self.comment('HAVING', 4)
            self.add(f'var having = {writer.cond(detail["having"], 16)};', 4)
            self.add('if (!Sql.True(having)) continue;', 4)
        self.comment('g.Rows: the rows of the group; g.First: one of them, for what is the same in all (what is grouped by).', 4)
        self.add('output.Add(new Row', 4)
        self.add('{', 4)
        self.item_list(detail['itemList'], writer, 5)
        self.add('});', 4)
        self.add('}', 3)
        self.add('return output;', 3)

    def step_exists(self, step: dict) -> None:
        detail = step['detail']
        left, right = [one['var'] for one in self.input_list(step)]
        self.comment(f'Each row with what the query answers for it, as the column {detail["column"]}: the step after this one tests it. The rows of the query ({right}) are '
                     + ('looked up by the values that tie them to the row' if detail['keyList'] else 'the same for every row')
                     + (f', and tested on the row joined with each (their columns called "{detail["rightPrefix"]}column").' if detail['on'] else '.'), 3)
        if detail['keyList']:
            left_key = 'l => new object[] { ' + ', '.join(Cs('l').value(one['left'], 16) for one in detail['keyList']) + ' }'
            right_key = 'r => new object[] { ' + ', '.join(Cs('r').value(one['right'], 16) for one in detail['keyList']) + ' }'
        else:
            left_key = right_key = 'null'
        on = f'row => Sql.True({Cs("row").cond(detail["on"], 16)})' if detail['on'] else 'null'
        self.add(f'return Rows.Exists({left}, {right}, {string_text(detail["column"])}, {string_text(detail["rightPrefix"])},', 3)
        self.add(f'{left_key},', 4)
        self.add(f'{right_key},', 4)
        if detail['value'] is None:
            self.add(f'{on});', 4)
        else:
            self.add(f'{on},', 4)
            self.add(f'l => {Cs("l").value(detail["value"], 16)}, r => {Cs("r").value(detail["valueRight"], 16)});', 4)

    def step_split(self, step: dict) -> None:
        detail = step['detail']
        self.comment('Each row once per part of its text; the part is the column ' + detail['column'] + '. A row whose text is NULL has no part: it is '
                     + ('kept, the column NULL.' if detail['isOuter'] else 'left out.'), 3)
        self.add(f'return Rows.Split({self.input_list(step)[0]["var"]}, {string_text(detail["column"])},', 3)
        self.add(f'r => {Cs("r").value(detail["text"], 20)},', 4)
        self.add(f'{Cs("").value(detail["separator"], 16) if not col_list_of(detail["separator"]) else "null"}, {"true" if detail["isOuter"] else "false"});', 4)

    def step_pivot(self, step: dict) -> None:
        """a PIVOT is a GROUP BY of the columns it does not name, with an aggregate per column it makes"""
        self.step_group(step)

    def step_window(self, step: dict) -> None:
        source = self.input_list(step)[0]['var']
        self.comment('Each adds a column to the rows, which the step after this one names. The rows are not sorted: only numbered.', 3)
        self.add(f'var output = {source};', 3)
        for window in step['detail']['windowList']:
            self.comment(window['sqlText'], 3)
            partition = 'null'
            if window['partitionList']:
                partition = 'r => new object[] { ' + ', '.join(Cs('r').value(one, 16) for one in window['partitionList']) + ' }'
            if window['kind'] == 'aggregate':
                self.add(f'output = Rows.Over(output, {string_text(window["column"])},', 3)
                self.add(f'{partition},', 4)
                self.add(f'g => {Cs("g.First", "g").value(window["agg"], 20)});', 4)
                continue
            self.add(f'output = Rows.Number(output, {string_text(window["column"])}, WindowKind.{WINDOW_KIND[window["kind"]]},', 3)
            self.add(f'{partition},', 4)
            order_list = [f'new WindowOrder(r => {Cs("r").value(one["expr"], 20)}, {"true" if one["isDesc"] else "false"})' for one in window['orderList']]
            self.add(',\n'.join(order_list) + ');', 4)
        self.add('return output;', 3)

    def item_list(self, item_list: List[dict], writer: Cs, level: int) -> None:
        """the columns of a row: each with what the T-SQL calls it and, when it is computed, the T-SQL it is computed from"""
        for item in item_list:
            expr = item['expr']
            value = writer.value(expr, 4 * level)
            is_plain = expr['type'] == 'col' and not expr['isLabel'] and not expr.get('isWindow')
            if is_plain:
                self.add(f'[{string_text(item["name"])}] = {value},' + (f'  // {comment_safe(item["label"])}' if item['label'] else ''), level)
                continue
            sql_line_list = [line.rstrip() for line in item['sqlText'].strip().split('\n')]
            hidden = '' if not item['isHidden'] else 'for the SELECT around this one, the label of: ' if item.get('isLabelPassed') else 'for ORDER BY: '
            first = (f'{item["label"]}: ' if item['label'] else '') + hidden + sql_line_list[0].strip()
            if expr['type'] == 'col' and expr['isLabel'] and not item.get('isLabelPassed'):
                first += f'  (the label of {expr["name"]})'
            self.add(f'// {comment_safe(first)}', level)
            for line in sql_line_list[1:]:
                self.add(f'//   {comment_safe(line.strip())}', level)
            self.add(f'[{string_text(item["name"])}] = {value},', level)

    def step_distinct(self, step: dict) -> None:
        self.add(f'return Rows.Distinct({self.input_list(step)[0]["var"]}, {", ".join(string_text(one) for one in step["detail"]["columnList"])});', 3)

    def step_order(self, step: dict) -> None:
        key = ', '.join(f'new OrderKey({string_text(one["column"])}, {"true" if one["isDesc"] else "false"})' for one in step['detail']['keyList'])
        self.add(f'return Rows.OrderBy({self.input_list(step)[0]["var"]}, {key});', 3)

    def step_top(self, step: dict) -> None:
        self.add(f'return Rows.Top({self.input_list(step)[0]["var"]}, {Cs("").value(step["detail"]["count"], 16)});', 3)


# ---------- the other files

def settings_text(plan: dict, name: str) -> str:
    line_list = [
        f'# The settings of {name}. A line that starts with # is off. Each can also be given on the command line (--Output path)',
        '# or as an environment variable (BATCH_OUTPUT), which wins over this file: Runtime/Settings.cs.',
        '',
        '# How Dataverse is reached: a connection string of the SDK. It holds a secret: give it as the environment variable',
        '# BATCH_CONNECTION of the account the batch runs as, not here.',
        '# Connection = AuthType=ClientSecret;Url=https://yourorg.crm.dynamics.com;ClientId=...;ClientSecret=...',
        '',
        '# Where the result is written. {date} is the day of the run (yyyyMMdd).',
        f'# Output = {name}-{{date}}.csv',
        '',
        '# The first line of the file: name (the names of the columns), label (what the comments of the T-SQL call them), none.',
        '# OutputHeader = name',
        '',
        '# utf-8 (with the mark Excel reads it by), or a code page such as shift_jis.',
        '# OutputEncoding = utf-8',
        '',
        '# The clock GETDATE() of the T-SQL read: that of the SQL Server. Here it is the clock of this machine, unless a zone is named.',
        '# GetDateTimeZone = Tokyo Standard Time',
    ]
    for one in plan['parameterList']:
        if one['source'] == 'setting':
            line_list.extend(['', f'# @{one["name"]} of the T-SQL, which is given no value there.', f'Parameter.{one["name"]} = '])
    return '\n'.join(line_list) + '\n'


def readme_text(plan: dict, name: str, sdk: dict, info: dict, file_list: List[dict]) -> str:
    out = [f'# {info.get("title") or name}', '',
           'A batch: a console program that reads Dataverse with FetchXML, computes the rest itself, and writes the result as a CSV file. '
           'It was written by **tsql2csharp** from a T-SQL ' + ('batch' if info.get('isBatch') else 'statement') + ' that ran on the SQL Server of the database (`source/original.sql`). '
           'The database itself cannot be reached where Dataverse is online, so what the statement said in one piece is said here as reads and steps.', '',
           '## The steps', '', '| | step | what | rows called |', '| --- | --- | --- | --- |']
    read_by_id = {read.id: read for read in plan['readList']}
    for step in plan['stepList']:
        what = cell(step['text'])
        if step['kind'] == 'read':
            what += f' (`{read_by_id[step["detail"]["read"]].file}`)'
        out.append(f'| {step["index"]} | {cell(step["title"])} | {what} | {"`" + step["var"] + "`" if step["kind"] != "output" else ""} |')
    out.extend(['', 'Each step is a method of `Batch.cs`, called in this order by `Batch.Run`. A read sends one FetchXML query and takes every page of its answer.', '',
                '## Build and run', '',
                f'{sdk["label"]}.', '', '```', 'dotnet build -c Release', f'{name} --Connection "..." --Output result.csv', '```', '',
                'The program ends with 0 when the file was written, with 1 when anything failed (the reason is on the error output). ',
                'To run it every night with the Windows Task Scheduler:', '', '```',
                f'schtasks /Create /TN "{name}" /SC DAILY /ST 02:00 /TR "C:\\batch\\{name}\\{name}.exe" /RU <account>', '```', '',
                '## Settings', '', 'Given on the command line (`--Name value`), as an environment variable (`BATCH_NAME`), or in `batch.settings` beside the program; the first that has one wins.', '',
                '| setting | |', '| --- | --- |',
                '| `Connection` | The connection string of the SDK. It holds a secret: give it as the environment variable `BATCH_CONNECTION` of the account the batch runs as |',
                f'| `Output` | Where the CSV file is written; `{{date}}` is the day of the run. By default `{name}-{{date}}.csv` |',
                '| `OutputHeader` | `name` (the names of the columns), `label` (what the comments of the T-SQL call them), `none` |',
                '| `OutputEncoding` | `utf-8` (with its mark, which Excel reads), or a code page such as `shift_jis` |',
                '| `GetDateTimeZone` | The clock `GETDATE()` read: that of the SQL Server. By default the clock of the machine the batch runs on |'])
    out.extend(f'| `Parameter.{one["name"]}` | `@{one["name"]}` of the T-SQL, which is given no value there |' for one in plan['parameterList'] if one['source'] == 'setting')
    said_list = [one for one in info.get('problemList') or [] if one['level'] in ('warning', 'note')]
    out.extend(['', '## What to check', '',
                'The program has not run against the data yet. Run it beside the original on the same data and compare the rows before it replaces the original. '
                'What the conversion decided, each with its line in `source/original.sql`:', ''])
    out.extend(f'- **{one["level"]}**{tag_text(one.get("tagList", ()))}, line {one["line"]}: {one["text"]}' for one in said_list)
    if not said_list:
        out.append('- Nothing was decided that needs a look.')
    out.extend(['', 'What can differ from SQL Server whatever the statement:', '',
                '- **Labels** (what the database views call `{column}name`, and what `StringMap` holds) are read in the language of the account the batch runs as.',
                '- **Dates** are compared and written in UTC, as the database stores them, so `DATEADD(hour, 9, ...)` of the T-SQL still means what it meant. '
                '`GETDATE()` is the clock of the machine the batch runs on (`GetDateTimeZone`).',
                '- **Text** is compared without regard to case and to spaces at the end, as the usual collation of Dataverse does (`Sql.TextCompare`).',
                '- **Security**: the batch sees the rows its account may read. The SQL Server login saw every row.',
                '', '## Files', '', '| file | |', '| --- | --- |'])
    out.extend(f'| `{one["path"]}` | {cell(one["what"])} |' for one in file_list)
    return '\n'.join(out) + '\n'


# ---------- small things

def cell(text: str) -> str:
    return ' '.join(str(text).replace('|', '\\|').split())


def comment_safe(text: str) -> str:
    """a text inside a // comment: on one line"""
    return ' '.join(str(text).replace('\r', ' ').replace('\n', ' ').split())


def wrap_list(text: str, width: int) -> List[str]:
    """a text as lines of a comment, broken between words"""
    out = []
    for paragraph in str(text).split('\n'):
        line = ''
        for word in paragraph.split(' '):
            if line and len(line) + 1 + len(word) > width:
                out.append(line)
                line = word
            else:
                line = f'{line} {word}' if line else word
        out.append(line)
    return out


def field_name_of(name: str) -> str:
    """a variable of the batch as a field of the program: @sinceDays is SinceDays"""
    out = re.sub(r'[^A-Za-z0-9_]', '', name)
    if not out or not (out[0].isalpha() or out[0] == '_'):
        out = f'V{out}'
    return out[0].upper() + out[1:]


def string_text(value: str) -> str:
    """a text as C# writes it"""
    out = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('\r', '\\r').replace('\n', '\\n').replace('\t', '\\t').replace('\0', '\\0')
    return '"' + out.replace('\u2028', '\\u2028').replace('\u2029', '\\u2029').replace('\x85', '\\u0085') + '"'


def number_text(value: str) -> str:
    """a number of T-SQL as C# writes it: a whole number an int (a long when it is too large), a
    number with a fraction a decimal, one with an exponent a double"""
    text = value.strip()
    sign = '-' if text.startswith('-') else ''
    body = text.lstrip('+-')
    if body.lower().startswith('0x'):
        return sign + body
    if re.fullmatch(r'\d+', body):
        number = int(body)
        return sign + str(number) + ('' if number <= 2147483647 else 'L' if number <= 9223372036854775807 else 'm')
    if 'e' in body.lower():
        return sign + (f'0{body}' if body.startswith('.') else body)
    if body.endswith('.'):
        body += '0'
    return sign + (f'0{body}' if body.startswith('.') else body) + 'm'
