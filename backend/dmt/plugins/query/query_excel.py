"""A result of the plugin Query as an Excel workbook (doc/dmt_impl_plugin_query.md#a-result-as-excel):
what a person hands on. Its sheets, in the look of the documents of the tool (dmt/util/excel_sheet.py):

    Query        what was asked: its name, the database, when, how many rows; the text as written, and
                 the FetchXML sent
    Result       the rows: a column a column of the query, headed by its display name and its key; a value
                 as the database shows it (the label of an option, the name of what a lookup refers to)
    Values held  the same rows with the values as the database holds them, when some differ from what is shown

    workbook_bytes_of(result, row_iter, language)   the workbook, as bytes
    workbook_file_name(result, language)            the name its file gets when none is given
"""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable, List

from dmt.util.excel import language_check, time_text, workbook_bytes, workbook_new
from dmt.util.excel_sheet import cell, rows_sheet_write, sheet_name_safe, sheet_spec, sheet_write

EXTENSION = '.xlsx'
NUMBER_TYPE_SET = {'Integer', 'BigInt', 'Decimal', 'Double', 'Money'}
STATE_LABEL = {'done': 'Done', 'failed': 'Failed', 'cancelled': 'Stopped', 'interrupted': 'Interrupted', 'running': 'Running'}
WORD_JA = {
    'Query': 'クエリ', 'Result': '結果', 'Values held': '保持値', 'Name': '名前', 'Description': '説明', 'Database': 'データベース', 'Table': 'テーブル', 'Run at': '実行日時', 'State': '状態',
    'Rows': '行数', 'Columns': '列数', 'Written in': '記述言語', 'Item': '項目', 'Value': '値', '■ What was asked': '■ 実行内容', '■ The text as written': '■ 記述したクエリ',
    '■ The FetchXML sent': '■ 送信した FetchXML', '■ Rows': '■ 行', 'Done': '完了', 'Failed': '失敗', 'Stopped': '停止', 'Interrupted': '中断', 'Running': '実行中', 'No.': 'No.',
    '{count} (more rows follow: a run reads {max} at most)': '{count}（続きあり：1 回の実行で読む行数は最大 {max}）', 'Error': 'エラー',
    'The values as the database shows them: the label of an option, the name of what a lookup refers to. The sheet "{sheet}" holds them as the database holds them.':
        'データベースの表示どおりの値（選択肢のラベル、検索列が参照するレコードの名前）。データベースが保持する値はシート「{sheet}」にあります。',
    'The values as the database holds them: the number of an option, the id a lookup holds.': 'データベースが保持する値（選択肢の数値、検索列が保持する ID）。',
    'SQL (written as FetchXML when it runs)': 'SQL（実行時に FetchXML に変換）', 'FetchXML': 'FetchXML',
}


def word_of_language(language: str) -> Callable[..., str]:
    def word(text: str, **param) -> str:
        out = WORD_JA.get(text, text) if language == 'ja' else text
        return re.sub(r'\{(\w+)\}', lambda match: str(param.get(match.group(1), '')), out) if param else out
    return word


def value_text(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def column_head(column: dict) -> str:
    """the heading of a column: its display name over its key, or its key alone"""
    return f'{column["name"]}\n{column["key"]}' if column.get('name') and column['name'] != column['key'] else column['key']


def workbook_bytes_of(result: dict, row_iter: Callable[[], Iterable[dict]], language: str = 'ja') -> bytes:
    language = language_check(language)
    word = word_of_language(language)
    query = result.get('query') or {}
    column_list: List[dict] = result.get('columnList') or []
    book = workbook_new(f'query result; database={(result.get("database") or {}).get("name") or ""}; run={result.get("timeStart") or ""}', language)
    book.remove(book.active)
    taken: List[str] = []

    def tab(name: str) -> str:
        out = sheet_name_safe(name, taken)
        taken.append(out)
        return out

    row_count = int(result.get('rowCount') or 0)
    row_text = word('{count} (more rows follow: a run reads {max} at most)', count=row_count, max=query.get('rowMax')) if result.get('isMore') else str(row_count)
    fact_list = [(word('Name'), result.get('name') or ''), (word('Database'), (result.get('database') or {}).get('name') or ''), (word('Table'), result.get('table') or ''),
                 (word('Run at'), time_text(result.get('timeStart'))), (word('State'), word(STATE_LABEL.get(result.get('state'), result.get('state') or ''))),
                 (word('Rows'), row_text), (word('Columns'), str(len(column_list))),
                 (word('Written in'), word('SQL (written as FetchXML when it runs)') if query.get('language') == 'sql' else 'FetchXML')]
    if query.get('description'):
        fact_list.insert(1, (word('Description'), query['description']))
    if result.get('error'):
        fact_list.append((word('Error'), result['error']))
    # ----- what was asked
    row_list: list = [('title', result.get('name') or word('Query')), None, ('section', word('■ What was asked')), ('head', [word('Item'), cell(word('Value'), span=3)])]
    row_list += [('body', [what, cell(value, span=3)]) for what, value in fact_list]
    row_list += [None, ('section', word('■ The text as written')), ('body', [cell(query.get('text') or '', span=4)])]
    if query.get('language') == 'sql':
        row_list += [None, ('section', word('■ The FetchXML sent')), ('body', [cell(result.get('fetchXml') or '', span=4)])]
    sheet_write(book.create_sheet(tab(word('Query'))), sheet_spec(word('Query'), 4, row_list))
    # ----- the rows, as shown; and as held when some differ
    align_list = [None] + ['right' if column.get('type') in NUMBER_TYPE_SET or column.get('aggregate') in ('count', 'countcolumn', 'sum', 'avg') else None for column in column_list]
    head_list = [word('No.')] + [column_head(column) for column in column_list]
    is_text_held = [False]

    def shown_rows(is_held: bool):
        for index, row in enumerate(row_iter(), 1):
            value, text = row.get('v') or {}, row.get('t') or {}
            if text:
                is_text_held[0] = True
            yield [str(index)] + [value_text(value.get(column['key'])) if is_held else (value_text(text.get(column['key'])) or value_text(value.get(column['key']))) for column in column_list]

    held_name = word('Values held')
    result_sheet = book.create_sheet(tab(word('Result')))
    rows_sheet_write(result_sheet, result.get('name') or word('Result'), [(word('Database'), (result.get('database') or {}).get('name') or ''), (word('Run at'), time_text(result.get('timeStart'))), (word('Rows'), row_text)],
                     head_list, shown_rows(False), align_list, section=word('■ Rows'),
                     lead=word('The values as the database shows them: the label of an option, the name of what a lookup refers to. The sheet "{sheet}" holds them as the database holds them.', sheet=held_name))
    if is_text_held[0]:
        rows_sheet_write(book.create_sheet(tab(held_name)), result.get('name') or held_name, [(word('Rows'), row_text)], head_list, shown_rows(True), align_list, section=word('■ Rows'),
                         lead=word('The values as the database holds them: the number of an option, the id a lookup holds.'))
    else:
        # nothing is shown otherwise than it is held: the sheet promised is not there, and its line neither
        result_sheet.cell(3, 1).value = ''
    return workbook_bytes(book)


def workbook_file_name(result: dict, language: str = 'ja') -> str:
    word = word_of_language(language)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(result.get('name') or word('Query'))).strip(' .') or word('Query')
    stamp = re.sub(r'[^0-9]', '', str(result.get('timeStart') or ''))[:12]
    return f'{name[:80]}{"_" + stamp if stamp else ""}{EXTENSION}'
