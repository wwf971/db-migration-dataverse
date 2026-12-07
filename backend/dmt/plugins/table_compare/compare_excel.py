"""A result of the plugin Table comparison as an Excel workbook (doc/dmt_impl_plugin_table_compare.md#a-result-as-excel):
what a person hands on. Its sheets, in the look of the documents of the tool (dmt/util/excel_sheet.py):

    Result                 what was compared (the two databases and tables, the rows of each side), how a row
                           found its row, what was found: the rows of each outcome counted (each count a link
                           to its sheet), the columns that differ, the columns compared
    a sheet per outcome    the rows of it, when it has some: Different, Only in the source, Only in the target,
                           Several rows for one key, Not judged, The same. A column a compared column of each side;
                           a cell that differs is filled
    the comparison         as it was when it ran, frozen: **the sheet of an action of the input tool**
                           (dmt/check_input/input_excel.py action_sheet, through sheet_spec_list): its tables, the
                           rows checked, how a row finds its row, the column rules. One layout of an action, here too

    workbook_bytes_of(result, rows_of, language)   the workbook, as bytes; rows_of(set): the rows of a set
    workbook_file_name(result, language)           the name its file gets when none is given
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from dmt.check_input.input_excel import sheet_spec_list
from dmt.driver.base import lookup_name_key
from dmt.plugins.table_compare.compare_store import COUNT_KEY_BY_SET, action_resource
from dmt.util.excel import NOTE_FILL, language_check, time_text, workbook_bytes, workbook_new
from dmt.util.excel_sheet import cell, rows_sheet_write, sheet_name_safe, sheet_spec, sheet_write

EXTENSION = '.xlsx'
# the order of the sheets of the rows: what is not the same first
SET_SHEET_LIST = ['different', 'source-only', 'target-only', 'ambiguous', 'failed', 'same']
SET_LABEL = {'same': 'The same', 'different': 'Different', 'source-only': 'Only in the source', 'target-only': 'Only in the target', 'ambiguous': 'Several rows for one key', 'failed': 'Not judged'}
SET_WHAT = {
    'same': 'Rows of the source whose row was found in the target, every compared column the same.',
    'different': 'Rows of the source whose row was found in the target, and a compared column differs: the cells that differ are filled.',
    'source-only': 'Rows of the source that no row of the target is the row of.',
    'target-only': 'Rows of the target that no row of the source is the row of.',
    'ambiguous': 'Rows of the source whose key several rows of the target have: no one row to compare with.',
    'failed': 'Rows that could not be judged, with why.',
}
STATE_LABEL = {'done': 'Done', 'failed': 'Failed', 'cancelled': 'Stopped', 'interrupted': 'Interrupted', 'running': 'Running'}
WORD_JA = {
    'Result': '結果', 'Comparison': '比較', 'Table comparison': 'テーブル比較', 'Item': '項目', 'Source': '移行元', 'Target': '移行先', 'Value': '値', 'Database': 'データベース', 'Table': 'テーブル',
    'Rows compared': '比較する行', 'Every row': 'すべての行', 'Rows found by': '行の特定方法', 'The same id': '同じ ID', 'Key: {columns}': 'キー：{columns}', 'Run at': '実行日時', 'Ended at': '終了日時',
    'State': '状態', 'Done': '完了', 'Failed': '失敗', 'Stopped': '停止', 'Interrupted': '中断', 'Running': '実行中', 'Error': 'エラー',
    '■ What was compared': '■ 比較対象', '■ How it was compared': '■ 比較方法', '■ What was found': '■ 比較結果', '■ Columns that differ': '■ 差分のある列', '■ Columns compared': '■ 比較した列',
    '■ Notes': '■ 補足', '■ Rows': '■ 行', 'Outcome': '結果区分', 'Rows': '行数', 'Sheet': 'シート', 'Meaning': '意味', 'Column': '列', 'Rows that differ': '差分のある行数', 'No.': 'No.',
    'Column of the source': '移行元の列', 'Column of the target': '移行先の列', 'How compared': '比較方法', 'Compared': '比較',
    'The same': '一致', 'Different': '不一致', 'Only in the source': '移行元のみ', 'Only in the target': '移行先のみ', 'Several rows for one key': 'キー重複', 'Not judged': '判定不可',
    'Rows of the source whose row was found in the target, every compared column the same.': '移行先に対応する行があり、比較したすべての列が一致した移行元の行。',
    'Rows of the source whose row was found in the target, and a compared column differs: the cells that differ are filled.': '移行先に対応する行があり、比較した列に差分がある移行元の行。差分のあるセルに色を付けています。',
    'Rows of the source that no row of the target is the row of.': '移行先に対応する行がない移行元の行。',
    'Rows of the target that no row of the source is the row of.': '移行元に対応する行がない移行先の行。',
    'Rows of the source whose key several rows of the target have: no one row to compare with.': '同じキーを持つ行が移行先に複数あり、比較する相手を 1 行に決められない移行元の行。',
    'Rows that could not be judged, with why.': '判定できなかった行と、その理由。',
    'Rows of the source read': '読み取った移行元の行', 'Left out by the conditions of the source': '移行元の条件で対象外', 'Left out by the conditions of the target': '移行先の条件で対象外',
    'Rows of the source compared': '比較した移行元の行', 'Rows of the target read': '読み取った移行先の行', 'Row id': '行 ID', 'Row id of the target': '移行先の行 ID', 'Key': 'キー',
    'Columns that differ': '差分のある列', 'Why': '理由', 'Rows of the target with this key': 'このキーを持つ移行先の行数', '(source)': '（移行元）', '(target)': '（移行先）',
    'compared': '比較する', 'not compared': '比較しない', 'not compared: {why}': '比較しない：{why}', 'left out: {why}': '除外：{why}',
    'The comparison as it was when it ran is in the sheet "{sheet}".': '実行時点の比較定義はシート「{sheet}」にあります。', 'no row': '該当なし',
    'Every row compared is the same, and neither table holds a row the other lacks.': '比較したすべての行が一致し、片方だけにある行もありません。',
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


def side_value_text(row: Optional[dict], logical: Optional[str]) -> str:
    """a value of a row as a cell says it: what it holds; of a lookup read with its name, the name and the id"""
    if not row or not logical:
        return ''
    held, name = row.get(logical), row.get(lookup_name_key(logical))
    return f'{name} ({held})' if name not in (None, '') and held not in (None, '') else value_text(held)


def table_text(table: dict) -> str:
    return f'{table["name"]} ({table["logical"]})' if table.get('name') and table['name'] != table.get('logical') else str(table.get('logical') or '')


def identify_text(result: dict, word: Callable[..., str]) -> str:
    identify = (result.get('spec') or {}).get('identify') or {}
    if identify.get('by') != 'key':
        return word('The same id')
    return word('Key: {columns}', columns=', '.join(one['source'] if one.get('source') == one.get('target') else f'{one.get("source")} → {one.get("target")}' for one in identify.get('columnList') or []))


def compared_column_list(result: dict) -> List[dict]:
    """the pairs of columns a sheet of rows shows: the primary names first (when read and not compared), then the columns compared"""
    spec = result.get('spec') or {}
    table = result.get('table') or {}
    out = [{'source': column.get('source'), 'target': column.get('target')} for column in spec.get('columnList') or [] if column.get('judge') != 'ignore']
    name = {side: (table.get(side) or {}).get('primaryName') for side in ('source', 'target')}
    is_named = {'source': any(one['source'] == name['source'] for one in out), 'target': any(one['target'] == name['target'] for one in out)}
    first = {'source': name['source'] if name['source'] in (spec.get('readSource') or []) and not is_named['source'] else None,
             'target': name['target'] if name['target'] in (spec.get('readTarget') or []) and not is_named['target'] else None}
    return ([{**first, 'isName': True}] if first['source'] or first['target'] else []) + out


def set_sheet_rows(result: dict, name: str, row_iter: Iterable[dict], word: Callable[..., str]) -> Tuple[List[str], Iterable[list], List[Optional[str]]]:
    """the heading and the rows of the sheet of a set"""
    is_by_key = ((result.get('spec') or {}).get('identify') or {}).get('by') == 'key'
    column_list = compared_column_list(result)
    has_source, has_target = name != 'target-only', name in ('same', 'different', 'failed', 'target-only')
    head = [word('No.'), word('Row id')]
    if has_source and has_target and is_by_key:
        head.append(word('Row id of the target'))
    if is_by_key:
        head.append(word('Key'))
    if name == 'different':
        head.append(word('Columns that differ'))
    if name in ('failed', 'target-only'):
        head.append(word('Why'))
    if name == 'ambiguous':
        head.append(word('Rows of the target with this key'))
    for column in column_list:
        if has_source and column.get('source'):
            head.append(f'{column["source"]}\n{word("(source)")}' if has_target else column['source'])
        if has_target and column.get('target'):
            head.append(f'{column["target"]}\n{word("(target)")}' if has_source else column['target'])

    def rows():
        for index, row in enumerate(row_iter, 1):
            diff_by: Dict[str, dict] = {}
            for one in row.get('diff') or []:
                diff_by[str(one.get('column'))] = one
            out: list = [str(index), str(row.get('id') or '')]
            if has_source and has_target and is_by_key:
                out.append(str(row.get('targetId') or ''))
            if is_by_key:
                out.append(str(row.get('key') or ''))
            if name == 'different':
                out.append(', '.join(diff_by))
            if name in ('failed', 'target-only'):
                out.append(str(row.get('reason') or ''))
            if name == 'ambiguous':
                out.append(str(row.get('targetCount') or ''))
            for column in column_list:
                # a rule that differs is named by its target column (check_action.column_judge), else by its source
                is_diff = (column.get('target') or column.get('source')) in diff_by
                for side, has in (('source', has_source), ('target', has_target)):
                    if has and column.get(side):
                        text = side_value_text(row.get(side), column[side])
                        out.append({'w': text, 'fill': NOTE_FILL} if is_diff else text)
            yield out
    return head, rows(), [None] * len(head)


def workbook_bytes_of(result: dict, rows_of: Callable[[str], Iterable[dict]], language: str = 'ja') -> bytes:
    language = language_check(language)
    word = word_of_language(language)
    frozen = result.get('comparison') or {}
    database, table, spec, count = result.get('database') or {}, result.get('table') or {}, result.get('spec') or {}, result.get('count') or {}
    book = workbook_new(f'table comparison; source={(database.get("source") or {}).get("name") or ""}; target={(database.get("target") or {}).get("name") or ""}; run={result.get("timeStart") or ""}', language)
    book.remove(book.active)
    # the comparison as it was: the sheets of an action of the input tool (written last, named first so no other sheet takes their names)
    definition_spec_list = sheet_spec_list(action_resource(frozen), lambda kind, rid: None, language) if (frozen.get('action') or {}).get('source', {}).get('table') else []
    taken: List[str] = [one['name'] for one in definition_spec_list]

    def tab(name: str) -> str:
        out = sheet_name_safe(name, taken)
        taken.append(out)
        return out

    summary_tab = tab(word('Result'))
    set_tab = {name: tab(word(SET_LABEL[name])) for name in SET_SHEET_LIST if int(count.get(COUNT_KEY_BY_SET[name]) or 0) > 0}
    side_said = lambda key, default='': [str(((key_by.get(side)) or default)) for side, key_by in (('source', key), ('target', key))]
    row_list: list = [('title', result.get('name') or word('Table comparison')), None, ('section', word('■ What was compared')), ('head', [word('Item'), word('Source'), word('Target')]),
                      ('body', [word('Database'), (database.get('source') or {}).get('name') or '', (database.get('target') or {}).get('name') or '']),
                      ('body', [word('Table'), table_text(table.get('source') or {}), table_text(table.get('target') or {})]),
                      ('body', [word('Rows compared'), ' · '.join(part for part in (spec.get('rowSetText'), spec.get('filterText')) if part) or word('Every row'), spec.get('targetFilterText') or word('Every row')]),
                      None, ('section', word('■ How it was compared')), ('head', [word('Item'), cell(word('Value'), span=2)]),
                      ('body', [word('Rows found by'), cell(identify_text(result, word), span=2)]),
                      ('body', [word('Run at'), cell(time_text(result.get('timeStart')), span=2)]), ('body', [word('Ended at'), cell(time_text(result.get('timeEnd')), span=2)]),
                      ('body', [word('State'), cell(word(STATE_LABEL.get(result.get('state'), result.get('state') or '')), span=2)])]
    if result.get('error'):
        row_list.append(('body', [word('Error'), cell(result['error'], span=2)]))
    row_list += [None, ('section', word('■ What was found')), ('head', [word('Outcome'), word('Rows'), word('Meaning')])]
    for name in SET_SHEET_LIST:
        number = int(count.get(COUNT_KEY_BY_SET[name]) or 0)
        row_list.append(('body', [cell(word(SET_LABEL[name]), link=set_tab.get(name)), cell(str(number), align='right'), word(SET_WHAT[name])]))
    for label, key in (('Rows of the source read', 'read'), ('Left out by the conditions of the source', 'filtered'), ('Left out by the conditions of the target', 'filteredTarget'),
                       ('Rows of the source compared', 'checked'), ('Rows of the target read', 'targetRead')):
        if key in count:
            row_list.append(('body', [word(label), cell(str(count.get(key) or 0), align='right'), '']))
    if result.get('isClean'):
        row_list += [None, ('text', word('Every row compared is the same, and neither table holds a row the other lacks.'))]
    if result.get('columnDiffList'):
        row_list += [None, ('section', word('■ Columns that differ')), ('head', [word('Column'), word('Rows that differ'), ''])]
        row_list += [('body', [one['column'], cell(str(one['count']), align='right'), '']) for one in result['columnDiffList']]
    row_list += [None, ('section', word('■ Columns compared')), ('head', [word('Column of the source'), word('Column of the target'), word('How compared')])]
    for column in spec.get('columnList') or []:
        row_list.append(('body', [column.get('source') or '', column.get('target') or '', word('compared') if column.get('judge') != 'ignore' else word('not compared')]))
    for one in spec.get('leftOutList') or []:
        row_list.append(('body', [one.get('source') or '', one.get('target') or '', word('left out: {why}', why=one.get('why') or '')]))
    note_list = [str(one) for one in (result.get('noteList') or []) + (spec.get('noteList') or [])] + [f'{one.get("where") or ""}: {one.get("message") or ""}'.strip(': ') for one in result.get('problemList') or []]
    if definition_spec_list:
        note_list.append(word('The comparison as it was when it ran is in the sheet "{sheet}".', sheet=definition_spec_list[0]['name']))
    if note_list:
        row_list += [None, ('section', word('■ Notes'))] + [('text', one) for one in note_list]
    sheet_write(book.create_sheet(summary_tab), sheet_spec(summary_tab, 3, row_list))
    # ----- the rows of each outcome that has some
    fact_list = [(word('Source'), f'{(database.get("source") or {}).get("name") or ""} · {table_text(table.get("source") or {})}'),
                 (word('Target'), f'{(database.get("target") or {}).get("name") or ""} · {table_text(table.get("target") or {})}'), (word('Run at'), time_text(result.get('timeStart')))]
    for name, sheet_name in set_tab.items():
        head, rows, align = set_sheet_rows(result, name, rows_of(name), word)
        rows_sheet_write(book.create_sheet(sheet_name), f'{result.get("name") or word("Table comparison")}: {word(SET_LABEL[name])}',
                         [*fact_list, (word('Rows'), str(int(count.get(COUNT_KEY_BY_SET[name]) or 0)))], head, rows, align, section=word('■ Rows'), lead=word(SET_WHAT[name]))
    for spec_one in definition_spec_list:
        sheet_write(book.create_sheet(spec_one['name']), spec_one)
    return workbook_bytes(book)


def workbook_file_name(result: dict, language: str = 'ja') -> str:
    word = word_of_language(language)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(result.get('name') or word('Table comparison'))).strip(' .') or word('Table comparison')
    stamp = re.sub(r'[^0-9]', '', str(result.get('timeStart') or ''))[:12]
    return f'{word("Table comparison")}_{name[:80]}{"_" + stamp if stamp else ""}{EXTENSION}'
