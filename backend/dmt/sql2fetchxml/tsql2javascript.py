"""tsql2javascript: T-SQL that ran on the SQL Server of a Dataverse database, written as a JavaScript
program that runs as a batch on Node.js and reads Dataverse through its Web API
(doc/s2f_impl_tsql2javascript.md).

    tsql2javascript(sql, name, option, lookup) -> { isConverted, isSqlValid, name, problemList, statement, plan, fileList }

It is tsql2csharp with another writer: the batch resolved, the statement read and the plan built are
the same (tsql2csharp.program_convert), and the plan is written by tsql_javascript.py. What is
refused, guessed or noted is therefore the same for both, at the same places.
"""
from __future__ import annotations

from typing import Optional

from dmt.core.error import invalid
from dmt.sql2fetchxml.sql_translate import TableLookup
from dmt.sql2fetchxml.tsql2csharp import input_list_check, program_convert
from dmt.sql2fetchxml.tsql_javascript import RUNTIME, RUNTIME_DEFAULT, javascript_file_list, read_file_of
from dmt.sql2fetchxml.tsql_plan import LINK_ENTITY_MAX

# what a person may decide of a conversion (doc/s2f_impl_tsql2javascript.md#options): where it runs in
# place of the SDK of C#, the rest as for C#
OPTION_DEFAULT = {'runtime': RUNTIME_DEFAULT, 'isKeyedRead': True, 'isLinkMany': False, 'linkEntityMax': LINK_ENTITY_MAX, 'nameColumn': {}, 'inputList': []}
JAVASCRIPT_FILE = {'batch': 'batch.js', 'start': 'main.js', 'read': read_file_of}


def option_check(option: Optional[dict]) -> dict:
    out = {**OPTION_DEFAULT, **(option or {})}
    unknown = set(out) - set(OPTION_DEFAULT)
    if unknown:
        raise invalid(f'a conversion to JavaScript has no option {", ".join(sorted(unknown))}')
    if out['runtime'] not in RUNTIME:
        raise invalid(f'the runtime is one of {", ".join(RUNTIME)}')
    for key in ('isKeyedRead', 'isLinkMany'):
        if not isinstance(out[key], bool):
            raise invalid(f'{key} is true or false')
    if not isinstance(out['linkEntityMax'], int) or isinstance(out['linkEntityMax'], bool) or not 0 <= out['linkEntityMax'] <= 15:
        raise invalid('linkEntityMax is a number from 0 to 15')
    if not isinstance(out['nameColumn'], dict) or any(value not in ('label', 'column') for value in out['nameColumn'].values()):
        raise invalid('nameColumn says of each table.column whether it is a label or a column')
    out['inputList'] = input_list_check(out['inputList'])
    return out


def tsql2javascript(sql: str, name: str = '', option: Optional[dict] = None, lookup: Optional[TableLookup] = None) -> dict:
    return program_convert(sql, name, option_check(option), lookup, javascript_file_list, JAVASCRIPT_FILE)
