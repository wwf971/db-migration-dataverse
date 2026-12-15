"""An option set scan result written as an Excel workbook (../README.md#the-excel-workbook): each option set a row,
or a row per value: its display name, its logical name, global or local, its values with their labels, the columns
using it. Pure: the option sets handed over in, the bytes of the workbook out.
"""
from __future__ import annotations

from typing import List, Optional

from dmt.core.error import invalid
from dmt.util.excel import cell_write, head_write, language_check, lines_wrap, width_unwrapped, workbook_new
from dmt.util.excel import workbook_bytes as book_bytes

KINDS_OF_SCOPE = {'global': ['global'], 'all': ['global', 'local']}
COLUMNS = {'displayName': ('Display name', 34), 'name': ('Logical name', 34), 'type': ('Type', 14), 'values': ('Values and labels', 70),
           'usageTable': ('Used in: table', 30), 'usageColumn': ('Used in: column', 30)}
# the table columns using a set: one use a line, the table and its column on the same line of the two
USAGE_COLUMNS = ('usageTable', 'usageColumn')
# a version scanned without the table columns has nothing for "Used in": the api leaves it out unless asked
COLUMNS_DEFAULT = ['displayName', 'name', 'type', 'values']
# columns holding one item a line: a set taller than a row continues them on the next rows; the others repeat
LIST_COLUMNS = {'values', *USAGE_COLUMNS}
LABELS_JA = {'Logical name': '\u8ad6\u7406\u540d', 'Type': '\u7a2e\u985e', 'Display name': '\u8868\u793a\u540d',
             'Used in: table': '\u4f7f\u7528\u7b87\u6240\uff1a\u30c6\u30fc\u30d6\u30eb', 'Used in: column': '\u4f7f\u7528\u7b87\u6240\uff1a\u5217',
             'Values and labels': '\u6574\u6570\u5024\u3068\u30e9\u30d9\u30eb', 'Global': '\u30b0\u30ed\u30fc\u30d0\u30eb',
             'Local': '\u30ed\u30fc\u30ab\u30eb', 'Option sets': '\u9078\u629e\u80a2\u30bb\u30c3\u30c8'}
LCID = {'en': '1033', 'ja': '1041'}
MAX_LINES = 25  # Excel's row-height limit is 409 points; 25 * 16 + 4 fits.


def parameters_checked(language: str, columns: Optional[List[str]], kinds: Optional[List[str]]):
    """the columns and the rows of a workbook as asked for, checked: (columns, kinds)"""
    language_check(language)
    columns = list(COLUMNS_DEFAULT) if columns is None else columns
    kinds = ['global', 'local'] if kinds is None else kinds
    for name, selected, allowed in (('columns', columns, COLUMNS), ('kinds', kinds, ('global', 'local'))):
        if (not isinstance(selected, list) or not selected or
                any(not isinstance(one, str) or one not in allowed for one in selected) or len(set(selected)) != len(selected)):
            raise invalid(f'Excel {name} must be a nonempty list of distinct values from {list(allowed)}')
    return columns, kinds


def is_boolean_choice(choice: dict) -> bool:
    """a two-option (Yes/No) set. Complete scans record it; older snapshots are judged by values
    exactly 0 and 1, keeping statecode (a State set that often has just those values)"""
    if 'isBoolean' in choice:
        return bool(choice['isBoolean'])
    values = [option.get('value') for option in choice.get('optionList') or []]
    return sorted(value for value in values if isinstance(value, int)) == [0, 1] and len(values) == 2 \
        and not choice['name'].endswith('_statecode')


def _is_kept(choice: dict, kinds: List[str], exclude_boolean: bool) -> bool:
    kind = 'global' if choice.get('isGlobal') else 'local'
    return kind in kinds and not (exclude_boolean and is_boolean_choice(choice))


def workbook_bytes(choices: List[dict], language: str = 'en', columns: Optional[List[str]] = None,
                   kinds: Optional[List[str]] = None, provenance: str = '', exclude_boolean: bool = False):
    from openpyxl.utils import get_column_letter

    columns, kinds = parameters_checked(language, columns, kinds)
    if not isinstance(exclude_boolean, bool):
        raise invalid('Excel excludeBoolean must be a boolean')
    translate = lambda text: LABELS_JA.get(text, text) if language == 'ja' else text
    localized = lambda one, key: str((one.get(key + 'ByLanguage') or {}).get(LCID[language]) or one.get(key) or '')
    book = workbook_new(provenance, language)
    sheet = book.active
    sheet.title = translate('Option sets')
    named = lambda display, logical: f'{display}({logical})' if display else logical
    rows = []
    for choice in sorted(choices, key=lambda one: (not one.get('isGlobal'), one['name'].casefold(), one['name'])):
        kind = 'global' if choice.get('isGlobal') else 'local'
        if not _is_kept(choice, kinds, exclude_boolean):
            continue
        pairs = []
        for option in choice.get('optionList') or []:
            value = option.get('value')
            if not isinstance(value, int) or isinstance(value, bool):
                raise invalid(f'option set {choice["name"]} has a non-integer value: {value!r}')
            pairs.append(f'{value}: {localized(option, "label")}')
        uses = choice.get('usageList') or []
        rows.append({'name': choice['name'], 'type': translate('Global' if kind == 'global' else 'Local'),
                     'displayName': localized(choice, 'displayName'), 'values': '\n'.join(pairs),
                     'usageTable': '\n'.join(named(localized(use, 'tableDisplayName'), use['table']) for use in uses),
                     'usageColumn': '\n'.join(named(localized(use, 'columnDisplayName'), use['column']) for use in uses)})
    # a use is never broken over two lines: the columns of the uses are as wide as their longest
    width = {key: COLUMNS[key][1] for key in columns}
    for key in USAGE_COLUMNS:
        if key in width:
            width[key] = width_unwrapped([line for values in rows for line in values[key].split('\n')], COLUMNS[key][1])
    for index, key in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width[key]
    head_write(sheet, [translate(COLUMNS[key][0]) for key in columns])
    for values in rows:
        wrapped = {key: lines_wrap(values[key], width[key]) for key in columns}
        line_count = max(len(lines) for lines in wrapped.values())
        for offset in range(0, line_count, MAX_LINES):
            row = sheet.max_row + 1
            height = 1
            for index, key in enumerate(columns, 1):
                lines = wrapped[key]
                is_repeated = key not in LIST_COLUMNS and len(lines) <= MAX_LINES
                part = lines if is_repeated else lines[offset:offset + MAX_LINES]
                height = max(height, len(part))
                text = values[key] if line_count <= MAX_LINES or is_repeated else '\n'.join(part)
                cell_write(sheet, row, index, text)
            sheet.row_dimensions[row].height = height * 16 + 4
    sheet.auto_filter.ref = sheet.dimensions
    return book_bytes(book), len(rows), sheet.max_row - 1
