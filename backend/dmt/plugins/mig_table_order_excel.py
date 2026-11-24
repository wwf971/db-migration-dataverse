"""A migration order of tables written as an Excel workbook (doc/dmt_impl_plugin_mig_table_order_excel.md):
one order computed before (`database/order/run`) in, one .xlsx out; nothing is read from the database.

    Summary              what the order is of (the database, what it was computed from, the scope), its
                         figures, and a line per level: how many tables, how many of them in cycles
    Visualization        at its top the matrix of the lookups as cells, then the views of the order the app
                         draws (Levels, With lookups, Swimlanes) as shapes of Excel, a group each, when the app
                         sends them (pictureList). The matrix: a row and a column per table in the order they are migrated in, a
                         dot where the row looks the column up (red: deferred), the levels divided by thick
                         lines, a cycle a cross (its rows and its columns amber, lighter where they cross)
    Order                the tables in the order they are migrated in, a block each: its place, its
                         level, its cycle, its two names (merged down the block), then one row per
                         lookup: the column (both names), the table looked up (both names), where that
                         table stands (an earlier level, the same cycle, itself, outside the order) and
                         whether the lookup is written with the row or deferred to a second pass
    Cycles               a block per cycle: its tables in the order they are written, each with the
                         lookups deferred (one row each)
    Looked up from outside   the tables looked up that are not among those ordered (taken to be there
                         already), with the tables and columns looking each up

Start reading at export_run.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.core.message import message_action
from dmt.schema.mig_table_order import TableOrderStore
from dmt.util.excel import (BAND_FILL, EXTENSION, NOTE_FILL, SheetWriter, cell_write, file_name_check, font_of, language_check, text_width, word_of,
                            workbook_new)
from dmt.util.excel import workbook_bytes as book_bytes
from dmt.util.excel_drawing import PX_PER_ROW, drawing_add, picture_check
from dmt.util.export_file import export_read, export_write

FOLDER = ('export', 'mig-table-order-excel')
LABELS_JA = {
    'Summary': '概要', 'Order': '移行順序', 'Cycles': '循環', 'Looked up from outside': '順序外の参照先',
    'Migration order': '移行順序', 'Database': 'データベース', 'Computed from': '算出元', 'Scope': 'スコープ', 'Planned': '計画日時',
    'the active reading': 'アクティブな読み取り', 'every table read': '読み取ったすべてのテーブル',
    'Tables': 'テーブル', 'Levels': 'レベル', 'Cycles found': '循環', 'Tables in cycles': '循環内のテーブル', 'Lookups deferred': '後回しのルックアップ',
    'Tables looking themselves up': '自己参照のテーブル', 'Tables looked up from outside': '順序外の参照先テーブル',
    'Level': 'レベル', 'Of them in cycles': 'うち循環内', 'nothing to wait for': '待つものなし',
    '#': '#', 'Cycle': '循環', 'Table': 'テーブル', 'Table (logical name)': 'テーブル（論理名）',
    'Lookup column': 'ルックアップ列', 'Lookup column (logical name)': 'ルックアップ列（論理名）',
    'Looks up': '参照先', 'Looks up (logical name)': '参照先（論理名）', 'Where it stands': '参照先の位置', 'Written': '書き込み', 'Required': '必須',
    'Level {number}': 'レベル {number}', 'Cycle {number}': '循環 {number}', 'Cycle {number} ({count} tables)': '循環 {number}（{count} テーブル）',
    'an earlier level: {level}': '前のレベル：{level}', 'the same cycle': '同じ循環', 'itself': '自分自身', 'outside the order: there already': '順序外：既にあるもの',
    'with the row': '行と一緒に', 'deferred: a second pass': '後回し：2 回目の書き込み', 'yes': 'はい', 'no': 'いいえ',
    'Written in the cycle': '循環内の書き込み順', 'Deferred lookup': '後回しのルックアップ', 'Deferred lookup (logical name)': '後回しのルックアップ（論理名）',
    'Looked up by': '参照元', 'Looked up by (logical name)': '参照元（論理名）', 'none': 'なし', 'an N:N relationship': 'N:N 関係',
    'Visualization': '可視化', 'With lookups': 'ルックアップつき', 'Swimlanes': 'スイムレーン', 'Matrix of the lookups': 'ルックアップの行列',
    'A block per level, in the order they are migrated in': 'レベルごとに 1 ブロック、移行する順',
    'The levels left to right, a line from each table looked up to the table looking it up': 'レベルを左から右へ。参照される側から参照する側へ線を引きます',
    'A lane per level, top to bottom: a line from each table to each table it looks up in an earlier level': 'レベルごとに 1 レーン（上から下）。各テーブルから前のレベルの参照先へ線を引きます',
    'A row and a column per table, in the order they are migrated in: a dot where the table of the row looks up the table of the column. '
    'Thick lines divide the levels; a cycle is a cross, its rows and its columns amber, lighter where they cross.':
        'テーブルごとに 1 行・1 列（移行する順）。行のテーブルが列のテーブルを参照するところに点を打ちます。太線でレベルを区切り、循環は十字（その行と列を琥珀色、交差部分を淡色）で示します。',
    '● looks it up, written with the row': '● 参照（行と一緒に書き込み）', '● (red) looks it up, deferred to a second pass': '●（赤）参照（後回し：2 回目の書き込み）',
    '↻ looks itself up, deferred to a second pass': '↻ 自己参照（後回し：2 回目の書き込み）',
    'Looks up →': '参照先 →', '↓ Looked up by': '↓ 参照元', 'deferred': '後回し',
}
LEVEL_FILL = BAND_FILL
CYCLE_FILL = NOTE_FILL
# the views of the app drawn on the sheet Visualization, in this order (the app sends what it draws)
PICTURE_LIST = [('level', 'Levels', 'A block per level, in the order they are migrated in'),
                ('lookup', 'With lookups', 'The levels left to right, a line from each table looked up to the table looking it up'),
                ('lane', 'Swimlanes', 'A lane per level, top to bottom: a line from each table to each table it looks up in an earlier level')]
# the matrix: a cycle's rows and columns bright, lighter where they cross; the diagonal grey; a deferred lookup red
CROSS_FILL = 'FFD978'
CROSS_CENTER_FILL = 'FFF3D1'
DIAGONAL_FILL = 'EEF1F5'
DOT_COLOR = '334155'
DEFER_COLOR = 'DC2626'
# a table looking itself up: on the diagonal, the mark of a loop on amber
SELF_FILL = 'FBD38D'
SELF_COLOR = 'B45309'
MATRIX_COLUMN_WIDTH = 3.3


def pictures_check(picture_list) -> List[dict]:
    """the views the app drew, checked: [{ id: level | lookup | lane, picture }], each once"""
    if picture_list is None:
        return []
    if not isinstance(picture_list, list):
        raise invalid('pictureList is a list of { id, picture }')
    known = {one[0] for one in PICTURE_LIST}
    out = {}
    for one in picture_list:
        if not isinstance(one, dict) or one.get('id') not in known or one['id'] in out:
            raise invalid(f'a picture of an order is one of {sorted(known)}, each once')
        out[one['id']] = picture_check(one.get('picture'))
    return [{'id': key, 'picture': out[key]} for key, _, _ in PICTURE_LIST if key in out]


def matrix_write(sheet, result: dict, word, top: int) -> int:
    """the matrix of the lookups of an order from a row of a sheet on: answers the last row written"""
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    table_list = sorted(result.get('tableList') or [], key=lambda one: one.get('order', 0))
    if not table_list:
        return top
    index_of = {one['logical']: index for index, one in enumerate(table_list)}
    head_column = 4  # #, level, table, its logical name
    first_row, first_column = top + 2, head_column + 1
    # a cycle crosses the matrix: its rows and its columns
    cycle_index_set = [set(index_of[logical] for logical in group['tableList'] if logical in index_of) for group in result.get('groupList') or [] if group.get('isCycle')]
    in_cycle = {index: number for number, indexes in enumerate(cycle_index_set) for index in indexes}
    level_start = {index for index, one in enumerate(table_list) if index > 0 and one['level'] != table_list[index - 1]['level']}
    thick = Side(style='thick', color='334155')

    def fill_of(row_index, column_index):
        row_cycle, column_cycle = in_cycle.get(row_index), in_cycle.get(column_index)
        if row_cycle is not None and row_cycle == column_cycle:
            return CROSS_CENTER_FILL
        if row_cycle is not None or column_cycle is not None:
            return CROSS_FILL
        return DIAGONAL_FILL if row_index == column_index else None

    # the heads: the names of the columns standing up, their numbers under them
    for column, text in enumerate((word('#'), word('Level'), word('Table'), word('Table (logical name)')), 1):
        cell_write(sheet, top + 1, column, text, bold=True, size=9)
    cell_write(sheet, top, head_column, word('Looks up →'), size=9, color='64748B')
    cell_write(sheet, top + 1, head_column, word('Table (logical name)') + '   ' + word('↓ Looked up by'), bold=True, size=9)
    longest = 0
    for index, table in enumerate(table_list):
        column = first_column + index
        name = table.get('name') or table['logical']
        longest = max(longest, text_width(name))
        cell = cell_write(sheet, top, column, name, size=9, fill=fill_of(-1, index) if index in in_cycle else None)
        cell.alignment = Alignment(text_rotation=90, vertical='bottom', horizontal='center', wrap_text=False)
        cell_write(sheet, top + 1, column, index + 1, size=8, color='64748B').alignment = Alignment(horizontal='center')
        sheet.column_dimensions[get_column_letter(column)].width = MATRIX_COLUMN_WIDTH
    sheet.row_dimensions[top].height = min(300, max(40, longest * 6 + 8))
    # a row per table: its heads, then a cell per table it may look up
    edge_by = {}
    for edge in result.get('edgeList') or []:
        if edge['source'] in index_of and edge['target'] in index_of:
            edge_by[(index_of[edge['source']], index_of[edge['target']])] = edge
    for index, table in enumerate(table_list):
        row = first_row + index
        for column, value in enumerate((index + 1, word('Level {number}', number=table['level'] + 1), table.get('name') or table['logical'], table['logical']), 1):
            cell_write(sheet, row, column, value, size=9, wrap=False, fill=CROSS_FILL if index in in_cycle else None)
        sheet.row_dimensions[row].height = 18
        for column_index in range(len(table_list)):
            fill = fill_of(index, column_index)
            edge = edge_by.get((index, column_index))
            if not fill and not edge:
                continue
            is_self = bool(edge) and index == column_index
            cell = cell_write(sheet, row, first_column + column_index, ('↻' if is_self else '●') if edge else None, size=10 if is_self else 9, fill=SELF_FILL if is_self else fill,
                              wrap=False, bold=is_self, color=SELF_COLOR if is_self else DEFER_COLOR if edge and edge.get('isDeferred') else DOT_COLOR)
            cell.alignment = Alignment(horizontal='center', vertical='center')
            if edge:
                target = table_list[column_index]
                line_list = [f'{table.get("name") or table["logical"]} → {target.get("name") or target["logical"]}']
                line_list += [f'{column.get("name") or column.get("logical")} ({column.get("logical")})' for column in edge.get('columnList') or []]
                if edge.get('isDeferred'):
                    line_list.append(word('deferred'))
                cell.comment = Comment('\n'.join(line_list), 'dmt', width=260, height=40 + 16 * len(line_list))
    # the levels divided by thick lines, the matrix framed: only the cells on a line are touched, so a
    # matrix of a thousand tables stays a few thousand cells
    last_row, last_column = first_row + len(table_list) - 1, first_column + len(table_list) - 1

    def side_set(row, column, **side):
        cell = sheet.cell(row, column)
        border = cell.border
        cell.border = Border(top=side.get('top', border.top), left=side.get('left', border.left), bottom=side.get('bottom', border.bottom), right=side.get('right', border.right))

    for index in [0, *sorted(level_start)]:
        for column in range(1, last_column + 1):
            side_set(first_row + index, column, top=thick)
        for row in range(top, last_row + 1):
            side_set(row, first_column + index, left=thick)
    for column in range(1, last_column + 1):
        side_set(last_row, column, bottom=thick)
    for row in range(top, last_row + 1):
        side_set(row, last_column, right=thick)
    return last_row


def visualization_write(sheet, result: dict, word, picture_list: List[dict]) -> List[dict]:
    """the sheet Visualization: the matrix at its top, then a caption and a picture under it per view; answers
    where the pictures stand ([{ row, column, picture, name }], rows counted from 0)"""
    from openpyxl.utils import get_column_letter
    cell_write(sheet, 1, 1, word('Visualization'), bold=True, size=14, wrap=False)
    cell_write(sheet, 3, 1, word('Matrix of the lookups'), bold=True, size=12, wrap=False)
    cell_write(sheet, 4, 1, word('A row and a column per table, in the order they are migrated in: a dot where the table of the row looks up the table of the column. '
                                 'Thick lines divide the levels; a cycle is a cross, its rows and its columns amber, lighter where they cross.'), size=9, color='64748B', wrap=False)
    cell_write(sheet, 5, 1, word('\u25cf looks it up, written with the row'), size=9, color=DOT_COLOR, wrap=False)
    cell_write(sheet, 6, 1, word('\u25cf (red) looks it up, deferred to a second pass'), size=9, color=DEFER_COLOR, wrap=False)
    cell_write(sheet, 7, 1, word('\u21bb looks itself up, deferred to a second pass'), size=9, color=SELF_COLOR, wrap=False)
    for column, width in enumerate((5, 9, 28, 28), 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    row = matrix_write(sheet, result, word, 9) + 3
    anchor_list = []
    for one in picture_list:
        _, title, description = next(item for item in PICTURE_LIST if item[0] == one['id'])
        cell_write(sheet, row, 1, word(title), bold=True, size=12, wrap=False)
        cell_write(sheet, row + 1, 1, word(description), size=9, color='64748B', wrap=False)
        anchor_list.append({'row': row + 1, 'column': 0, 'picture': one['picture'], 'name': word(title)})
        # the rows under the picture of one height whatever the font of the workbook makes the default:
        # where the next stands is counted in them; two rows between pictures
        row_count = int(one['picture']['height'] // PX_PER_ROW + 1)
        for covered in range(row + 2, row + 2 + row_count + 2):
            sheet.row_dimensions[covered].height = PX_PER_ROW * 0.75
        row += 2 + row_count + 2
    return anchor_list


def _file_name_default(export_id: str) -> str:
    return f'migration-order-{export_id}.xlsx'


def workbook_bytes(order: dict, database_name: str, language: str = 'en', picture_list: Optional[List[dict]] = None) -> tuple:
    """the workbook of an order (TableOrderStore.get): (bytes, the rows of the sheet Order). picture_list: the views
    the app drew (pictures_check), drawn on the sheet Visualization"""
    picture_list = pictures_check(picture_list)
    word = word_of(LABELS_JA, language_check(language))

    result = order.get('result') or {}
    table_list = result.get('tableList') or []
    table_by = {one['logical']: one for one in table_list}
    group_list = result.get('groupList') or []
    cycle_number = {one['id']: number for number, one in enumerate((one for one in group_list if one.get('isCycle')), 1)}
    external_list = result.get('externalList') or []
    external_by = {one['logical']: one for one in external_list}
    name_of = lambda logical: (table_by.get(logical) or external_by.get(logical) or {}).get('name') or ''  # noqa: E731
    level_word = lambda level: word('Level {number}', number=level + 1)  # noqa: E731
    cycle_word = lambda group: word('Cycle {number}', number=cycle_number[group]) if group in cycle_number else ''  # noqa: E731
    book = workbook_new(f'database={order.get("database")}; order={order.get("id")}; planned={order.get("time")}', language)

    # ---------- Summary
    summary = book.active
    summary.title = word('Summary')
    count = result.get('count') or {}
    source = order.get('from') or {}
    scope = order.get('scope') or {}
    pair_list = [
        ('Migration order', order.get('name') or ''), ('Database', database_name),
        ('Computed from', source.get('name') if source.get('kind') == 'canvas' else word('the active reading')),
        ('Scope', scope.get('text') or scope.get('name') or word('every table read')), ('Planned', order.get('time') or ''),
        ('Tables', count.get('table', 0)), ('Levels', count.get('level', 0)), ('Cycles found', count.get('cycle', 0)), ('Tables in cycles', count.get('cycleTable', 0)),
        ('Lookups deferred', count.get('deferred', 0)), ('Tables looking themselves up', count.get('self', 0)), ('Tables looked up from outside', count.get('external', 0)),
    ]
    for row, (label, value) in enumerate(pair_list, 1):
        cell_write(summary, row, 1, word(label), bold=True)
        cell_write(summary, row, 2, value)
    summary.column_dimensions['A'].width = 30
    summary.column_dimensions['B'].width = 60
    level_head = len(pair_list) + 2
    for index, text in enumerate((word('Level'), word('Tables'), word('Of them in cycles')), 1):
        cell_write(summary, level_head, index, text, bold=True)
    for offset, level in enumerate(result.get('levelList') or [], 1):
        in_cycle = sum(len(one['tableList']) for one in group_list if one['level'] == level['level'] and one.get('isCycle'))
        cell_write(summary, level_head + offset, 1, level_word(level['level']))
        cell_write(summary, level_head + offset, 2, level['tableCount'])
        cell_write(summary, level_head + offset, 3, in_cycle)

    # ---------- Visualization: the views of the app as shapes, the matrix as cells
    visualization = book.create_sheet(word('Visualization'))
    anchor_list = visualization_write(visualization, result, word, picture_list)

    # ---------- Order: a block per table, a row per lookup
    sheet = SheetWriter(book.create_sheet(word('Order')), [word(one) for one in ('#', 'Level', 'Cycle', 'Table', 'Table (logical name)', 'Lookup column', 'Lookup column (logical name)',
                                                                            'Looks up', 'Looks up (logical name)', 'Where it stands', 'Written', 'Required')])
    lookup_by: Dict[str, List[dict]] = {}
    for edge in result.get('edgeList') or []:
        target = table_by.get(edge['target']) or {}
        source = table_by.get(edge['source']) or {}
        where = (word('itself') if edge.get('isSelf') else word('the same cycle') if edge.get('isInGroup')
                 else word('an earlier level: {level}', level=level_word(target.get('level', 0))))
        rank = 2 if edge.get('isSelf') else 1 if edge.get('isInGroup') else 0
        for column in edge.get('columnList') or []:
            lookup_by.setdefault(edge['source'], []).append({'rank': rank, 'level': target.get('level', 0), 'column': column, 'target': edge['target'], 'where': where,
                                                            'isDeferred': bool(edge.get('isDeferred')), 'order': source.get('order', 0)})
    for external in external_list:
        # an order computed before kept the tables looking it up, not their columns
        column_list = external.get('columnList') or [{'table': logical, 'logical': '', 'name': ''} for logical in external.get('byList') or []]
        for column in column_list:
            lookup_by.setdefault(column['table'], []).append({'rank': 3, 'level': 0, 'column': column, 'target': external['logical'], 'where': word('outside the order: there already'), 'isDeferred': False})
    for table in table_list:
        fill = LEVEL_FILL[table['level'] % 2]
        cycle = cycle_word(table['group'])
        lookup_list = sorted(lookup_by.get(table['logical']) or [], key=lambda one: (one['rank'], one['level'], one['target'], one['column'].get('logical') or ''))
        identity = [table['order'], level_word(table['level']), cycle, table.get('name') or '', table['logical']]
        first = None
        for lookup in lookup_list or [None]:
            if lookup is None:
                cell_list = identity + [''] * 7
            else:
                column = lookup['column']
                column_name = word('an N:N relationship') if column.get('isManyToMany') else column.get('name') or ''
                cell_list = identity + [column_name, column.get('logical') or '', name_of(lookup['target']), lookup['target'], lookup['where'],
                                        word('deferred: a second pass') if lookup['isDeferred'] else word('with the row'), word('yes') if column.get('isRequired') else word('no')]
            row = sheet.row(cell_list if first is None else [''] * 5 + cell_list[5:], fill, {3: CYCLE_FILL} if cycle else None)
            first = first or row
        sheet.merge(first, sheet.sheet.max_row, [1, 2, 3, 4, 5])
    sheet.end()
    order_row_count = sheet.sheet.max_row - 1

    # ---------- Cycles: a block per cycle, its tables in the order written, the lookups deferred
    cycles = SheetWriter(book.create_sheet(word('Cycles')), [word(one) for one in ('Cycle', 'Level', 'Written in the cycle', 'Table', 'Table (logical name)',
                                                                             'Deferred lookup', 'Deferred lookup (logical name)', 'Looks up', 'Looks up (logical name)', 'Required')])
    for group in (one for one in group_list if one.get('isCycle')):
        block_first = cycles.sheet.max_row + 1
        for position, logical in enumerate(group['tableList'], 1):
            deferred = [one for one in group.get('deferList') or [] if one['table'] == logical]
            table_first = None
            for one in deferred or [None]:
                cell_list = [word('Cycle {number} ({count} tables)', number=cycle_number[group['id']], count=len(group['tableList'])), level_word(group['level']),
                             position, name_of(logical), logical]
                cell_list += ([one.get('columnName') or '', one['column'], name_of(one['target']), one['target'], word('yes') if one.get('isRequired') else word('no')]
                              if one else [word('none'), '', '', '', ''])
                row = cycles.row(cell_list if table_first is None else [''] * 5 + cell_list[5:], CYCLE_FILL if position % 2 else None)
                table_first = table_first or row
            cycles.merge(table_first, cycles.sheet.max_row, [3, 4, 5])
        cycles.merge(block_first, cycles.sheet.max_row, [1, 2])
    cycles.end()

    # ---------- Looked up from outside
    outside = SheetWriter(book.create_sheet(word('Looked up from outside')), [word(one) for one in ('Table', 'Table (logical name)', 'Looked up by', 'Looked up by (logical name)',
                                                                                              'Lookup column', 'Lookup column (logical name)')])
    for external in external_list:
        first = None
        for column in external.get('columnList') or [{'table': logical, 'logical': '', 'name': ''} for logical in external.get('byList') or []]:
            cell_list = [external.get('name') or '', external['logical'], name_of(column['table']), column['table'], column.get('name') or '', column.get('logical') or '']
            row = outside.row(cell_list if first is None else ['', ''] + cell_list[2:])
            first = first or row
        if first:
            outside.merge(first, outside.sheet.max_row, [1, 2])
    outside.end()
    return drawing_add(book_bytes(book), visualization.title, anchor_list, font_of(language)), order_row_count


def export_run(project, database_id: str, order_id: str, language: str = 'en', file_name: Optional[str] = None, picture_list: Optional[List[dict]] = None) -> dict:
    """an order kept under a database written as a workbook in the export folder of the workspace"""
    file_name = file_name_check(file_name)
    store = TableOrderStore(project, database_id)
    order = store.get(order_id)
    data, row_count = workbook_bytes(order, store.known.database.get('name') or database_id, language, picture_list)
    export_id = export_write(project, FOLDER, data, EXTENSION, {'fileName': file_name or '', 'database': database_id, 'order': order_id})
    file_name = file_name or _file_name_default(export_id)
    count = (order.get('result') or {}).get('count') or {}
    return {'exportId': export_id, 'fileName': file_name, 'database': database_id, 'order': order_id, 'name': order.get('name'), 'time': order.get('time'),
            'tableCount': count.get('table', 0), 'levelCount': count.get('level', 0), 'cycleCount': count.get('cycle', 0), 'rowCount': row_count, 'language': language}


@api('mig-table-order-excel/export', 'a migration order kept under a database written as an Excel workbook: its tables level by level, a row per lookup, its cycles, the tables looked up from outside')
def api_export(ctx, id: str, order: str, language: str = 'en', fileName: Optional[str] = None, pictureList: Optional[List[dict]] = None):
    return export_run(ctx.project, id, order, language, fileName, pictureList)


@api('mig-table-order-excel/download', 'a migration order written as Excel before, as base64')
def api_download(ctx, exportId: str):
    file = export_read(ctx.project, FOLDER, exportId, EXTENSION, _file_name_default(exportId), 'The Excel file is no longer present; export the migration order again')
    return {key: file[key] for key in ('fileName', 'base64', 'mimeType')}


@message_action('database.order.export', 'Export: migration order as Excel', 'database',
                param_logged=lambda param: {**{key: value for key, value in param.items() if key != 'pictureList'},
                                            **({'pictureList': [one.get('id') for one in param['pictureList'] if isinstance(one, dict)]} if isinstance(param.get('pictureList'), list) else {})})
def export_action(project, target: str, param: dict):
    """param { order, language?, fileName?, pictureList? }"""
    parts = target.strip('/').split('/')
    if len(parts) != 2 or not param.get('order'):
        raise invalid('An Excel export of a migration order names its database and the order')
    result = export_run(project, parts[1], str(param['order']), param.get('language') or 'en', param.get('fileName'), param.get('pictureList'))
    return {'title': 'Excel export ready', 'content': [{'type': 'component', 'name': 'mig-table-order-excel', 'data': result}]}
