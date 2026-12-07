"""Excel workbooks a person reads (doc/dmt_impl_export_file.md#excel): what every Excel export of the tool
writes the same way, so a new one is its rows and its words, not its styling. openpyxl writes them; no
Excel is needed on the machine. An export file is written and downloaded by dmt/util/export_file.py.

    language_check(language)       'en' or 'ja': the words of a workbook (its sheets, its headings)
    word_of(labels_ja, language)   word(text, **param): a text in the language, {param} filled
    char_size, text_width          how wide a text is in a cell: a wide (CJK) character as two,
                                   W M w m @ % as one and a half, a combining mark as none
    lines_wrap, width_unwrapped    a text broken into the lines a column shows; a column no line of
                                   which wraps
    head_write(sheet, textList)    the heading row: bold white on dark blue, 22pt high, frozen
    cell_write(sheet, row, col, value, ...)   a cell in the font of its workbook; a text is always
                                   text, never a formula
    SheetWriter                    a sheet written row by row under its heading: blocks of rows
                                   merged, columns as wide as what was written in them
    workbook_new(description, language)   a workbook in the font of its language (font_of): Calibri,
                                   Yu Gothic UI in Japanese; workbook_bytes(book)
    file_name_check(name)          the name of an Excel file a person chose, with .xlsx
    time_text(value)               a time as a person reads it, with its zone: 2026-12-07 10:21:05 +09:00

Start reading at SheetWriter.
"""
from __future__ import annotations

import io
import re
import unicodedata
from typing import Callable, Dict, Iterable, List, Optional

from dmt.core.error import invalid
from dmt.util.export_file import file_name_check as _file_name_check

EXTENSION = '.xlsx'
LANGUAGE_LIST = ('en', 'ja')
FONT_NAME = 'Calibri'
# the font of a workbook by its language: Japanese reads in a font made for it
FONT_BY_LANGUAGE = {'en': 'Calibri', 'ja': 'Yu Gothic UI'}
FONT_SIZE = 11
HEAD_FILL = '263A50'
HEAD_HEIGHT = 22
# Excel's widest column
WIDTH_MAX = 255
# a fill a band of rows is told apart by: light blue, white; and the amber of something to look at
BAND_FILL = ('EEF4FC', 'FFFFFF')
NOTE_FILL = 'FFF2DC'


def language_check(language) -> str:
    if not isinstance(language, str) or language not in LANGUAGE_LIST:
        raise invalid('Excel language must be en or ja')
    return language


def font_of(language: str) -> str:
    return FONT_BY_LANGUAGE.get(language, FONT_NAME)


def font_name_of(sheet) -> str:
    """the font of the workbook a sheet is of (workbook_new), Calibri for one made otherwise"""
    return getattr(sheet.parent, 'dmt_font_name', FONT_NAME)


def word_of(labels_ja: Dict[str, str], language: str) -> Callable[..., str]:
    """word(text, **param): the text in the language of the workbook (its Japanese from labels_ja, the
    text itself when it has none), its {name} filled from param"""
    def word(text: str, **param) -> str:
        out = labels_ja.get(text, text) if language == 'ja' else text
        return re.sub(r'\{(\w+)\}', lambda match: str(param.get(match.group(1), '')), out) if param else out
    return word


def char_size(char: str) -> float:
    return 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in 'WFA' else 1.5 if char in 'WMwm@%' else 1


def text_width(text: str) -> float:
    return sum(char_size(char) for char in text)


def lines_wrap(text: str, width: int) -> List[str]:
    """the lines of a text in a column of a width, broken where Excel would break them: room is left for
    proportional Latin and wide CJK characters"""
    lines = []
    for paragraph in text.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4).split('\n'):
        line, used = '', 0.0
        for char in paragraph:
            size = char_size(char)
            if used + size > width - 3 and line:
                lines.append(line)
                line, used = '', 0.0
            line += char
            used += size
        lines.append(line)
    return lines


def width_unwrapped(lines: Iterable[str], least: int, most: int = WIDTH_MAX) -> int:
    """a column wide enough that no line of it wraps, between least and most"""
    return min(most, max([least] + [int(text_width(line)) + 4 for line in lines]))


def cell_write(sheet, row: int, column: int, value, bold: bool = False, fill: Optional[str] = None, wrap: bool = True, color: Optional[str] = None,
               size: Optional[float] = None):
    """a cell in the font of the workbook, top aligned; a text is always text: a name starting with =
    is never a formula"""
    from openpyxl.styles import Alignment, Font, PatternFill
    cell = sheet.cell(row, column, value)
    if isinstance(value, str):
        cell.data_type = 's'
    cell.font = Font(name=font_name_of(sheet), size=size or FONT_SIZE, bold=bold, **({'color': color} if color else {}))
    cell.alignment = Alignment(vertical='top', wrap_text=wrap)
    if fill:
        cell.fill = PatternFill('solid', fgColor=fill)
    return cell


def head_write(sheet, text_list: List[str], row: int = 1, wrap: bool = False) -> None:
    """the heading row of a table: bold white on dark blue, a little higher than a row, frozen under"""
    from openpyxl.styles import Alignment
    for index, text in enumerate(text_list, 1):
        cell = cell_write(sheet, row, index, text, bold=True, fill=HEAD_FILL, color='FFFFFF')
        cell.alignment = Alignment(vertical='center', wrap_text=wrap)
    sheet.row_dimensions[row].height = HEAD_HEIGHT
    # by its name: asking the sheet for the cell would make the row under it, and the rows written start below
    sheet.freeze_panes = f'A{row + 1}'


class SheetWriter:
    """A sheet written row by row under its heading. Each column is as wide as the longest text written
    in it (its heading included), at most width_max; a block of rows (a thing with a row per part of it)
    has its first cells merged down it, so a filter on any other column keeps whole rows.

        writer = SheetWriter(book.create_sheet(name), ['#', 'Table', ...])
        first = writer.row([1, 'account', ...], fill=BAND_FILL[0])
        writer.row(['', '', ...])
        writer.merge(first, writer.last, [1, 2])
        writer.end()
    """

    def __init__(self, sheet, head_list: List[str], width_max: int = 60):
        self.sheet = sheet
        self.width_max = width_max
        self.width = [int(text_width(text)) + 4 for text in head_list]
        head_write(sheet, head_list, wrap=True)

    @property
    def last(self) -> int:
        return self.sheet.max_row

    def row(self, value_list: list, fill: Optional[str] = None, fill_by: Optional[Dict[int, str]] = None) -> int:
        """a row at the end; fill: of every cell, fill_by: of some (by column, from 1). Answers its number"""
        row = self.sheet.max_row + 1
        for index, value in enumerate(value_list, 1):
            cell_write(self.sheet, row, index, value, fill=(fill_by or {}).get(index) or fill)
            if isinstance(value, str) and index <= len(self.width):
                self.width[index - 1] = max(self.width[index - 1], min(self.width_max, int(text_width(value)) + 3))
        return row

    def merge(self, row_from: int, row_to: int, column_list: List[int]) -> None:
        if row_to > row_from:
            for column in column_list:
                self.sheet.merge_cells(start_row=row_from, start_column=column, end_row=row_to, end_column=column)

    def end(self) -> None:
        from openpyxl.utils import get_column_letter
        for index, width in enumerate(self.width, 1):
            self.sheet.column_dimensions[get_column_letter(index)].width = width


def time_text(value) -> str:
    """a time as a person reads it, with its zone: 2026-12-07 10:21:05 +09:00"""
    found = re.match(r'^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$', str(value or ''))
    if not found:
        return str(value or '')
    zone = found.group(3) or ''
    return f'{found.group(1)} {found.group(2)}{" " + ("+00:00" if zone == "Z" else zone) if zone else ""}'


def workbook_new(description: str = '', language: str = 'en'):
    """an empty workbook in the font of its language, the cells left empty too; description: what it
    was made of, in its properties"""
    from openpyxl import Workbook
    book = Workbook()
    book.properties.description = description
    book.dmt_font_name = font_of(language)
    # the font of a cell given none: the first font of the workbook, which its Normal style names; without
    # the scheme of the theme, which Excel would show in its place
    book._fonts[0].name = book.dmt_font_name
    book._fonts[0].scheme = None
    return book


def workbook_bytes(book) -> bytes:
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def file_name_check(name) -> Optional[str]:
    """the name of an Excel file a person chose, with .xlsx; None keeps the default"""
    return _file_name_check(name, EXTENSION, 'Excel file name')
