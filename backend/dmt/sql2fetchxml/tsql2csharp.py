"""tsql2csharp: T-SQL that ran on the SQL Server of a Dataverse database, written as a C# program
that reads Dataverse through the API and runs as a batch (doc/s2f_impl_tsql2csharp.md).

    tsql2csharp(sql, name, option, lookup) -> { isConverted, isSqlValid, name, problemList, statement, plan, fileList }

        the batch        tsql_batch.py     variables, texts joined, EXEC: resolved into the one SELECT it runs
        the statement    sql_parse.py      read widely: WITH, a query in FROM, CASE, every expression
        the plan         tsql_plan.py      the FetchXML reads, and the steps computed on what they answer
        the program      tsql_csharp.py    the plan as the files of a C# project

A text is never half converted: with one error there is no plan and no file. An error says its kind:
sql (the text is not T-SQL as it can be read), convert (valid T-SQL that has no rule here: flagged
at its place, never guessed). Every place is a place of the text as it was given, also of what a
variable of the batch holds.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import List, Optional

from dmt.core.error import invalid
from dmt.sql2fetchxml.sql_parse import SqlError, sql_parse_wide
from dmt.sql2fetchxml.sql_translate import ProblemList, TableLookup
from dmt.sql2fetchxml.tsql_batch import batch_resolve
from dmt.sql2fetchxml.tsql_csharp import SDK, SDK_DEFAULT, class_name_of, csharp_file_list
from dmt.sql2fetchxml.tsql_plan import LINK_ENTITY_MAX, plan_build

# what a person may decide of a conversion (doc/s2f_impl_tsql2csharp.md#options)
OPTION_DEFAULT = {'sdk': SDK_DEFAULT, 'isKeyedRead': True, 'isLinkMany': False, 'linkEntityMax': LINK_ENTITY_MAX, 'nameColumn': {}, 'inputList': []}
NAME_DEFAULT = 'TsqlBatch'
VARIABLE_NAME = re.compile(r'^@?[A-Za-z_#][\w#$@]*$')


def input_list_check(input_list) -> List[str]:
    """the variables given from outside the text, as names without @: each is a setting of the program"""
    if not isinstance(input_list, list) or any(not isinstance(one, str) or not VARIABLE_NAME.match(one.strip()) or one.strip().startswith('@@') for one in input_list):
        raise invalid('inputList is a list of the names of variables (@name) given from outside the text')
    out: List[str] = []
    for one in input_list:
        name = one.strip().lstrip('@')
        if name.lower() not in (taken.lower() for taken in out):
            out.append(name)
    return out


def option_check(option: Optional[dict]) -> dict:
    out = {**OPTION_DEFAULT, **(option or {})}
    unknown = set(out) - set(OPTION_DEFAULT)
    if unknown:
        raise invalid(f'a conversion has no option {", ".join(sorted(unknown))}')
    if out['sdk'] not in SDK:
        raise invalid(f'the sdk is one of {", ".join(SDK)}')
    for key in ('isKeyedRead', 'isLinkMany'):
        if not isinstance(out[key], bool):
            raise invalid(f'{key} is true or false')
    if not isinstance(out['linkEntityMax'], int) or isinstance(out['linkEntityMax'], bool) or not 0 <= out['linkEntityMax'] <= 15:
        raise invalid('linkEntityMax is a number from 0 to 15')
    if not isinstance(out['nameColumn'], dict) or any(value not in ('label', 'column') for value in out['nameColumn'].values()):
        raise invalid('nameColumn says of each table.column whether it is a label or a column')
    out['inputList'] = input_list_check(out['inputList'])
    return out


# where the parts of a program stand, by its language: the file of the steps, the file that starts it,
# the file of the FetchXML of a read (plan_for_reader tells the app)
CSHARP_FILE = {'batch': 'Batch.cs', 'start': 'Program.cs', 'read': lambda read: read.file}


def tsql2csharp(sql: str, name: str = '', option: Optional[dict] = None, lookup: Optional[TableLookup] = None) -> dict:
    return program_convert(sql, name, option_check(option), lookup, csharp_file_list, CSHARP_FILE)


def program_convert(sql: str, name: str, option: dict, lookup: Optional[TableLookup], file_list_of, file_of: dict) -> dict:
    """the pipeline of a program, whatever its language (tsql2javascript.py is the other): the batch
    resolved, the statement read, the plan built, and the plan written by file_list_of(plan, name,
    option, info). option: checked by the caller, of its language"""
    class_name = class_name_of(name, NAME_DEFAULT)
    problem = ProblemList(sql)
    out = {'isConverted': False, 'isSqlValid': True, 'name': class_name, 'option': option, 'problemList': [], 'statement': {'sql': '', 'isBatch': False}, 'plan': None, 'fileList': []}
    try:
        batch = batch_resolve(sql, option.get('inputList') or [])
    except SqlError as error:
        problem.add('error', error.text, error.offset, error.length, error.kind)
        return {**out, **problem_view(problem)}
    statement, origin = batch['sql'], batch['origin']
    for text, offset, length in batch['noteList']:
        problem.add('note', text, offset, length)
    out['statement'] = {'sql': statement.strip('\n') + '\n', 'isBatch': batch['isBatch']}

    def place_of(offset: int, length: int):
        """a place of the statement as a place of the text given"""
        if not origin:
            return 0, 1
        start = origin[max(0, min(offset, len(origin) - 1))]
        end = origin[max(0, min(offset + max(length, 1) - 1, len(origin) - 1))] + 1
        return start, max(1, end - start)

    inner = ProblemList(statement)
    plan = None
    try:
        comment_list: list = []
        select = sql_parse_wide(statement, comment_list)
        plan = plan_build(statement, select, inner, comment_list, batch['variableByName'], sql, option, lookup)
    except SqlError as error:
        inner.add('error', error.text, error.offset, error.length, error.kind)
    for one in inner.item_list:
        offset, length = place_of(one['offset'], one['length'])
        # read for this conversion, what FetchXML alone cannot say is no limit: what is refused has no rule here
        problem.add(one['level'], one['text'], offset, length, 'convert' if one['kind'] == 'fetchxml' else one['kind'], one['tagList'])
    out.update(problem_view(problem))
    if plan is None or problem.is_error:
        return out
    line_of = lambda pos: sql.count('\n', 0, place_of(pos, 1)[0]) + 1  # noqa: E731
    info = {'title': name.strip() or class_name, 'original': sql, 'statement': statement, 'isBatch': batch['isBatch'], 'problemList': out['problemList'], 'lineOf': line_of}
    file_list = file_list_of(plan, class_name, option, info)
    out.update({'isConverted': True, 'fileList': file_list, 'plan': plan_for_reader(plan, place_of, file_of)})
    return out


def problem_view(problem: ProblemList) -> dict:
    item_list = problem.item_list
    return {'problemList': item_list, 'isSqlValid': not any(one['level'] == 'error' and one['kind'] == 'sql' for one in item_list)}


def plan_for_reader(plan: dict, place_of, file_of: Optional[dict] = None) -> dict:
    """the plan as the app draws it: the steps in the order they run with where each comes from in
    the text and where it stands in the file of the steps (Batch.cs, batch.js), the reads with their
    FetchXML, the columns. file_of: where the parts of the program stand (CSHARP_FILE)"""
    file_of = file_of or CSHARP_FILE
    read_by_id = {read.id: read for read in plan['readList']}
    step_list = []
    for step in plan['stepList']:
        offset, length = place_of(step['pos'], max(1, step['end'] - step['pos']))
        read = read_by_id.get(step['detail'].get('read')) if step['kind'] == 'read' else None
        step_list.append({'id': step['id'], 'index': step['index'], 'kind': step['kind'], 'title': step['title'], 'text': step['text'], 'var': step['var'] if step['kind'] != 'output' else '',
                          'inputList': step['inputList'], 'keyInput': step['keyInput'], 'lane': step['lane'], 'offset': offset, 'length': length, 'line': step.get('line') or 0,
                          'file': file_of['start'] if step['kind'] == 'output' else file_of['batch'], 'fileLine': step.get('fileLine') or 0, 'fileLineEnd': step.get('fileLineEnd') or 0,
                          'method': step.get('method') or '',
                          'read': read.id if read else None})
    return {
        'stepList': step_list,
        'readList': [{'id': read.id, 'index': read.index, 'file': file_of['read'](read), 'table': read.root.table, 'alias': read.alias, 'label': read.root.label, 'fetchXml': read.fetch_xml,
                      'linkList': [{'table': one['source'].table, 'alias': one['source'].key, 'kind': one['kind']} for one in read.link_list],
                      'parameterList': [one['name'] for one in read.param_list], 'key': {'attribute': read.key['attribute'], 'fromVar': read.key['fromVar']} if read.key else None,
                      'isPagingCookie': read.is_paging_cookie, 'step': read.step['id'] if read.step else None,
                      'joinList': [member['source'].alias for member in read.member_list or []]} for read in plan['readList']],
        'columnList': plan['columnList'],
        'parameterList': [{'name': one['name'], 'source': one['source'], 'sql': one['sqlText'], 'typeText': one['typeText']} for one in plan['parameterList']],
        'nameColumnList': plan['nameColumnList'],
    }


# the files of a program that hold C#: written with the mark of utf-8, which the compilers of .NET Framework need to read them as utf-8
BOM_EXT = ('.cs', '.csproj')


def file_bytes(file: dict) -> bytes:
    text = file['text'].replace('\r\n', '\n')
    return text.encode('utf-8-sig' if file['path'].endswith(BOM_EXT) else 'utf-8')


def folder_zip(root: str, file_list: List[dict]) -> bytes:
    """the folder of a program as a zip"""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for file in file_list:
            archive.writestr(f'{root}/{file["path"]}', file_bytes(file))
    return buffer.getvalue()
