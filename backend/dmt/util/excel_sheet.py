"""A sheet laid out as a document a person reads (doc/dmt_impl_export_file.md#a-sheet-as-a-document): the
look of the sheets of the design document of the migration check (the doc page db-migration-doc draws
them so), for any workbook of the tool that is read rather than filtered. A title, sections, words
running on, tables with their headings filled and every cell edged, a value running down several rows
merged, a cell leading to another sheet, tables of values beside the sheet.

A sheet is first said as rows, then written:

    spec = sheet_spec(name, columnCount, [
        ('title', 'Members'), None,
        ('section', '■ Basics'),
        ('head', ['Item', cell('Value', span=2)]),
        ('body', ['Table', cell('new_member', span=2)]),
        ('body', [UP, 'more', 'cells']),          # UP: the cell above runs down into this row
        ('text', 'words running on over the columns of the sheet'),
    ], noteList)
    sheet_write(book.create_sheet(sheet_name_safe(name, taken)), spec)

    rows_sheet_write(sheet, title, factList, headList, rowList)   many rows of one table under a few facts:
                                           the same look, written row by row (a result of thousands of rows)

Every cell is a text (a name starting with = is never a formula), in the font of its workbook
(dmt/util/excel.py). Start reading at sheet_write.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from dmt.util.excel import cell_write, lines_wrap, text_width

SHEET_NAME_MAX = 31                 # Excel's longest name of a sheet
# what a name of a sheet may not hold: Excel refuses these, and a Japanese Excel their full-width forms too
SHEET_NAME_FORBIDDEN = re.compile(r'[\\/*?:\[\]：￥／？＊［］]')
TEXT_PT = 10
TITLE_PT = 16
HEAD_FILL = 'DCE6F1'
NOTE_TITLE_FILL = 'F2F2F2'
LINK_COLOR = '0563C1'
LINE_PT = 15                        # a line of words, for a row that wraps (10pt)
WIDTH_MIN, WIDTH_CAP, WIDTH_SPAN_CAP = 6, 44, 90
NOTE_GAP_COLUMNS = 2                # between the right of a sheet's cells and the tables of values
GAP_WIDTH = 3


class _Up:
    """in a row of a table: the cell above runs down into this row"""

    def __repr__(self):
        return 'UP'


UP = _Up()


def cell(words: Any, span: int = 1, align: Optional[str] = None, bold: bool = False, link: Optional[str] = None) -> dict:
    """a cell of a table: its words, the columns it takes, how it is aligned; link: the sheet it leads to"""
    return {'w': '' if words is None else str(words), 'span': span, 'align': align, 'bold': bold, 'link': link}


def sheet_name_safe(name: str, taken: Optional[List[str]] = None) -> str:
    """a name Excel takes for a sheet: none of the characters it refuses (their full-width forms neither),
    no apostrophe at its ends, at most 31 characters; one the workbook has not yet (taken: without case)"""
    text = SHEET_NAME_FORBIDDEN.sub('_', str(name or '')).strip().strip("'") or '_'
    text = text[:SHEET_NAME_MAX]
    lowered = {one.lower() for one in taken or []}
    out, count = text, 2
    while out.lower() in lowered:
        tail = f' ({count})'
        out, count = text[:SHEET_NAME_MAX - len(tail)] + tail, count + 1
    return out


def sheet_spec(name: str, column_count: int, row_list: list, note_list: Optional[list] = None, note_at: Optional[int] = None) -> dict:
    """a sheet as rows: ('title' | 'section' | 'text', words), ('head' | 'body', [cell | words | UP]), None (an
    empty row). note_list: the tables of values beside it, from the row note_at (of row_list; none: its first heading)"""
    return {'name': name, 'columnCount': column_count, 'rowList': row_list, 'noteList': list(note_list or []), 'noteAt': note_at}


def cell_place_list(spec: dict) -> List[dict]:
    """the cells of the tables of a sheet, each where it stands: { w, span, align, bold, link, row (of
    rowList), col (from 0), down (the rows it takes: the rows under it saying UP), kind }"""
    placed: List[dict] = []
    at: Dict[Tuple[int, int], dict] = {}
    for r, row in enumerate(spec['rowList']):
        if not row or row[0] not in ('head', 'body'):
            continue
        kind, cell_list = row
        col = 0
        for value in cell_list:
            if value is UP:
                above = at.get((r - 1, col))
                if above is None:
                    raise ValueError(f'row {r} of the sheet {spec["name"]} runs a cell down from nothing')
                above['down'] += 1
                at[(r, col)] = above
                col += above['span']
                continue
            one = dict(value) if isinstance(value, dict) else cell(value)
            one.update(row=r, col=col, down=1, kind=kind)
            placed.append(one)
            at[(r, col)] = one
            col += one['span']
        if col > spec['columnCount']:
            raise ValueError(f'row {r} of the sheet {spec["name"]} takes {col} columns of {spec["columnCount"]}')
    return placed


def note_group_list(item_list: List[Tuple[str, str]]) -> List[Tuple[int, int, str]]:
    """the rows of the first column of a table of values, a value written once over the rows repeating it: [(first row, rows, value)]"""
    out: List[Tuple[int, int, str]] = []
    for index, (value, _meaning) in enumerate(item_list):
        if out and (not value or value == out[-1][2]):
            out[-1] = (out[-1][0], out[-1][1] + 1, out[-1][2])
        else:
            out.append((index, 1, value))
    return out


def _edged(sheet, row_from: int, column_from: int, row_to: int, column_to: int) -> None:
    """every cell of a range edged: a merged cell draws its edge from each cell it covers"""
    from openpyxl.styles import Border, Side
    thin = Side(style='thin', color='000000')
    for row in range(row_from, row_to + 1):
        for column in range(column_from, column_to + 1):
            sheet.cell(row, column).border = Border(left=thin, right=thin, top=thin, bottom=thin)


def _table_cell(sheet, row: int, column: int, words: str, row_to: Optional[int] = None, column_to: Optional[int] = None, is_head: bool = False, fill: Optional[str] = None,
                align: Optional[str] = None, bold: bool = False, link: Optional[str] = None):
    """a cell of a table: its words as text, edged, merged over the rows and columns it takes"""
    from openpyxl.styles import Alignment, Font
    row_to, column_to = row_to or row, column_to or column
    written = cell_write(sheet, row, column, words, bold=bold or is_head, fill=fill, size=TEXT_PT)
    written.alignment = Alignment(horizontal='center' if is_head else align, vertical='center' if is_head or (row_to == row and '\n' not in words) else 'top', wrap_text=True)
    _edged(sheet, row, column, row_to, column_to)
    if row_to > row or column_to > column:
        sheet.merge_cells(start_row=row, start_column=column, end_row=row_to, end_column=column_to)
    if link:
        # a cell leading to a sheet of the workbook: a link to its first cell, looking like one
        from openpyxl.worksheet.hyperlink import Hyperlink
        written.hyperlink = Hyperlink(ref=written.coordinate, location="'" + link.replace("'", "''") + "'!A1", display=words)
        written.font = Font(name=written.font.name, size=TEXT_PT, bold=written.font.bold, color=LINK_COLOR, underline='single')
    return written


def sheet_write(sheet, spec: dict) -> None:
    """A sheet said as rows, written into a worksheet: its title large, its sections bold, its tables edged
    with their headings filled, the tables of values beside it; each column as wide as what it holds (a
    cell over several columns widening the last of them), a row whose words wrap as high as its lines"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    count = spec['columnCount']
    placed = cell_place_list(spec)
    # ----- the widths: a column as wide as its longest cell of one column, then the cells over several
    width = [WIDTH_MIN] * count
    # room for its longest line and a little more, in whole characters: what lines_wrap then takes as not wrapping
    need = lambda words, bold=False: math.ceil(max((text_width(line) for line in words.split('\n')), default=0) * (1.08 if bold else 1)) + 4
    for one in placed:
        if one['span'] == 1:
            width[one['col']] = max(width[one['col']], min(WIDTH_CAP, need(one['w'], one['bold'] or one['kind'] == 'head')))
    for one in placed:
        if one['span'] > 1:
            have = sum(width[one['col']:one['col'] + one['span']])
            lack = min(WIDTH_SPAN_CAP, need(one['w'], one['bold'] or one['kind'] == 'head')) - have
            if lack > 0:
                width[one['col'] + one['span'] - 1] += lack
    note_list = spec['noteList']
    note_column = count + NOTE_GAP_COLUMNS + 1
    note_width = [WIDTH_MIN, WIDTH_MIN]
    for title, item_list, head in note_list:
        note_width[0] = max(note_width[0], need(head[0], True), *(need(value) for value, _ in item_list))
        note_width[1] = max(note_width[1], need(head[1], True), need(title, True) - note_width[0], *(need(meaning) for _, meaning in item_list))
    for index, one in enumerate(width):
        sheet.column_dimensions[get_column_letter(index + 1)].width = math.ceil(one)
    if note_list:
        for index in range(NOTE_GAP_COLUMNS):
            sheet.column_dimensions[get_column_letter(count + 1 + index)].width = GAP_WIDTH
        for index, one in enumerate(note_width):
            sheet.column_dimensions[get_column_letter(note_column + index)].width = math.ceil(one)
    # ----- the rows
    line_count: Dict[int, int] = {}
    total = sum(width)
    for r, row in enumerate(spec['rowList']):
        if not row:
            continue
        kind, said = row
        excel_row = r + 1
        if kind == 'title':
            written = cell_write(sheet, excel_row, 1, said, bold=True, wrap=False, size=TITLE_PT)
            written.alignment = Alignment(vertical='center', wrap_text=False)
            sheet.row_dimensions[excel_row].height = TITLE_PT * 1.6
        elif kind == 'section':
            cell_write(sheet, excel_row, 1, said, bold=True, wrap=False, size=TEXT_PT).alignment = Alignment(vertical='center', wrap_text=False)
        elif kind == 'text':
            # words running on: over the columns of the sheet, wrapping at its right (never under the tables beside it)
            written = cell_write(sheet, excel_row, 1, said, size=TEXT_PT)
            written.alignment = Alignment(vertical='top', wrap_text=True)
            if count > 1:
                sheet.merge_cells(start_row=excel_row, start_column=1, end_row=excel_row, end_column=count)
            line_count[r] = len(lines_wrap(said, int(total)))
    for one in placed:
        row, column = one['row'] + 1, one['col'] + 1
        _table_cell(sheet, row, column, one['w'], row + one['down'] - 1, column + one['span'] - 1, is_head=one['kind'] == 'head', fill=HEAD_FILL if one['kind'] == 'head' else None,
                    align=one['align'], bold=one['bold'], link=one['link'])
        # the lines its words take in the columns it has, shared by the rows it runs down
        lines = len(lines_wrap(one['w'], max(4, int(sum(width[one['col']:one['col'] + one['span']])))))
        per_row = -(-lines // one['down'])
        for r in range(one['row'], one['row'] + one['down']):
            line_count[r] = max(line_count.get(r, 1), per_row)
    # ----- the tables of values beside it: its title a row across it, its heading, a row a value
    note_row = (spec['noteAt'] if spec['noteAt'] is not None else next((r for r, row in enumerate(spec['rowList']) if row and row[0] == 'head'), 0)) + 1
    for title, item_list, head in note_list:
        _table_cell(sheet, note_row, note_column, title, column_to=note_column + 1, fill=NOTE_TITLE_FILL, bold=True)
        _table_cell(sheet, note_row + 1, note_column, head[0], is_head=True, fill=HEAD_FILL)
        _table_cell(sheet, note_row + 1, note_column + 1, head[1], is_head=True, fill=HEAD_FILL)
        for first, rows, value in note_group_list(item_list):
            _table_cell(sheet, note_row + 2 + first, note_column, value, row_to=note_row + 2 + first + rows - 1)
        for index, (_value, meaning) in enumerate(item_list):
            _table_cell(sheet, note_row + 2 + index, note_column + 1, meaning)
        note_row += 2 + len(item_list) + 1
    # a row whose words wrap is as high as its lines: Excel fits no row to a merged cell by itself
    for r, lines in line_count.items():
        if lines > 1:
            sheet.row_dimensions[r + 1].height = lines * LINE_PT
    sheet.sheet_view.showGridLines = False


# ---------- many rows of one table

def rows_sheet_write(sheet, title: str, fact_list: Sequence[Tuple[str, str]], head_list: Sequence[str], row_iter, align_list: Optional[Sequence[Optional[str]]] = None,
                     section: str = '', lead: str = '', width_cap: int = WIDTH_CAP, fact_head: Optional[Tuple[str, str]] = None) -> dict:
    """A sheet of many rows of one table, in the look of sheet_write: its title, a few facts about it (a
    table of two columns: what, its value over the columns beside), words running on, then the table: its
    heading filled and frozen, a filter on it, every cell edged, each column as wide as what it holds (at
    most width_cap).

        row_iter     rows, each a list of cells: a text, or { w, fill?, bold?, color? } (a cell marked)
        align_list   how each column is aligned (right: numbers); none: left

    Answers { headRow, rowCount }. Written row by row with the styles made once, so thousands of rows
    take a moment, not a minute"""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from dmt.util.excel import font_name_of
    count = max(1, len(head_list))
    font_name = font_name_of(sheet)
    thin = Side(style='thin', color='000000')
    edge = Border(left=thin, right=thin, top=thin, bottom=thin)
    font_plain, font_bold = Font(name=font_name, size=TEXT_PT), Font(name=font_name, size=TEXT_PT, bold=True)
    head_fill = PatternFill('solid', fgColor=HEAD_FILL)
    align_by = {None: Alignment(vertical='top', wrap_text=True), 'right': Alignment(horizontal='right', vertical='top', wrap_text=True), 'center': Alignment(horizontal='center', vertical='top', wrap_text=True)}
    fill_by: Dict[str, Any] = {}
    font_by: Dict[Tuple[bool, Optional[str]], Any] = {(False, None): font_plain, (True, None): font_bold}
    width = [WIDTH_MIN] * count
    need = lambda words, bold=False: math.ceil(max((text_width(line) for line in words.split('\n')), default=0) * (1.08 if bold else 1)) + 4

    def put(row: int, column: int, words: str, font=font_plain, alignment=None, fill=None, is_edged: bool = True):
        written = sheet.cell(row, column, words)
        written.data_type = 's'
        written.font = font
        written.alignment = alignment or align_by[None]
        if fill is not None:
            written.fill = fill
        if is_edged:
            written.border = edge
        return written

    row = 1
    written = cell_write(sheet, row, 1, title, bold=True, wrap=False, size=TITLE_PT)
    written.alignment = Alignment(vertical='center', wrap_text=False)
    sheet.row_dimensions[row].height = TITLE_PT * 1.6
    row += 2
    if lead:
        cell_write(sheet, row, 1, lead, size=TEXT_PT).alignment = Alignment(vertical='top', wrap_text=True)
        if count > 1:
            sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=count)
        row += 2
    # the facts: what, and its value over the columns beside it (as many as the table has, six at most)
    span_to = max(2, min(count, 6))
    fact_line: Dict[int, str] = {}
    if fact_list:
        if fact_head:
            put(row, 1, fact_head[0], font_bold, Alignment(horizontal='center', vertical='center', wrap_text=True), head_fill)
            put(row, 2, fact_head[1], font_bold, Alignment(horizontal='center', vertical='center', wrap_text=True), head_fill)
            for column in range(3, span_to + 1):
                sheet.cell(row, column).border = edge
            if span_to > 2:
                sheet.merge_cells(start_row=row, start_column=2, end_row=row, end_column=span_to)
            row += 1
        for what, value in fact_list:
            put(row, 1, str(what), font_bold, fill=PatternFill('solid', fgColor=NOTE_TITLE_FILL))
            put(row, 2, '' if value is None else str(value))
            for column in range(3, span_to + 1):
                sheet.cell(row, column).border = edge
            if span_to > 2:
                sheet.merge_cells(start_row=row, start_column=2, end_row=row, end_column=span_to)
            width[0] = max(width[0], min(width_cap, need(str(what), True)))
            fact_line[row] = '' if value is None else str(value)
            row += 1
        row += 1
    if section:
        cell_write(sheet, row, 1, section, bold=True, wrap=False, size=TEXT_PT).alignment = Alignment(vertical='center', wrap_text=False)
        row += 1
    head_row = row
    for index, text in enumerate(head_list, 1):
        put(row, index, str(text), font_bold, Alignment(horizontal='center', vertical='center', wrap_text=True), head_fill)
        width[index - 1] = max(width[index - 1], min(width_cap, need(str(text), True)))
    row += 1
    aligned = [align_by.get(one) or align_by[None] for one in (list(align_list or []) + [None] * count)[:count]]
    line_by_row: Dict[int, int] = {}
    cell_list_by_row: List[Tuple[int, List[str]]] = []
    row_count = 0
    for value_list in row_iter:
        text_list: List[str] = []
        for index in range(count):
            value = value_list[index] if index < len(value_list) else ''
            said = value if isinstance(value, dict) else None
            words = str((said or {}).get('w', '') if said is not None else ('' if value is None else value))
            font, fill = font_plain, None
            if said is not None:
                if said.get('fill'):
                    fill = fill_by.setdefault(said['fill'], PatternFill('solid', fgColor=said['fill']))
                key = (bool(said.get('bold')), said.get('color'))
                if key != (False, None):
                    font = font_by.setdefault(key, Font(name=font_name, size=TEXT_PT, bold=key[0], **({'color': key[1]} if key[1] else {})))
            put(row, index + 1, words, font, aligned[index], fill)
            if words:
                width[index] = max(width[index], min(width_cap, need(words)))
            text_list.append(words)
        cell_list_by_row.append((row, text_list))
        row += 1
        row_count += 1
    for index, one in enumerate(width, 1):
        sheet.column_dimensions[get_column_letter(index)].width = math.ceil(one)
    # a row whose words wrap is as high as its lines (Excel fits a row to no merged cell, and a file nobody
    # opened in Excel has no heights at all)
    for at, text_list in cell_list_by_row:
        lines = max((len(lines_wrap(words, max(4, int(width[index])))) for index, words in enumerate(text_list) if words), default=1)
        if lines > 1:
            line_by_row[at] = lines
    span_width = int(sum(width[1:span_to]))
    for at, words in fact_line.items():
        lines = len(lines_wrap(words, max(4, span_width))) if words else 1
        if lines > 1:
            line_by_row[at] = lines
    for at, lines in line_by_row.items():
        sheet.row_dimensions[at].height = min(409, lines * LINE_PT)
    sheet.freeze_panes = f'A{head_row + 1}'
    if row_count:
        sheet.auto_filter.ref = f'A{head_row}:{get_column_letter(count)}{head_row + row_count}'
    sheet.sheet_view.showGridLines = False
    return {'headRow': head_row, 'rowCount': row_count}
