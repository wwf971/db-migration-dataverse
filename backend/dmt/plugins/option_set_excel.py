"""Option-set Excel workflow: one saved scan version in, a reusable .xlsx file out."""
from __future__ import annotations

import base64
import io
import json
import os
import re
import unicodedata
from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid, not_found
from dmt.core.message import message_action
from dmt.schema.database_object import (DatabaseObject, KIND_CHOICE_LIST, NAME_LIST_FORMAT, choice_scan_param_of_note,
                                        register_list_kind)
from dmt.util.fileio import text_write_atomic, yaml_read
from dmt.util.ids import id_new

SCAN = 'scan-choice-list'
# complete scans of earlier versions of the tool were a data item of their own; still read
KIND_EARLIER = 'option-set-list'
KIND_LIST = (KIND_CHOICE_LIST, KIND_EARLIER)
KINDS_OF_SCOPE = {'global': ['global'], 'all': ['global', 'local']}
COLUMNS = {'displayName': ('Display name', 34), 'name': ('Logical name', 34), 'type': ('Type', 14), 'values': ('Values and labels', 70),
           'usageTable': ('Used in: table', 30), 'usageColumn': ('Used in: column', 30)}
# the table columns using a set: one use a line, the table and its column on the same line of the two
USAGE_COLUMNS = ('usageTable', 'usageColumn')
# a version scanned without the table columns has nothing for "Used in": the api leaves it out unless asked
COLUMNS_DEFAULT = ['displayName', 'name', 'type', 'values']
# columns holding one item a line: a set taller than a row continues them on the next rows; the others repeat
LIST_COLUMNS = {'values', *USAGE_COLUMNS}
# Excel's widest column
WIDTH_MAX = 255
LABELS_JA = {'Logical name': '\u8ad6\u7406\u540d', 'Type': '\u7a2e\u985e', 'Display name': '\u8868\u793a\u540d',
             'Used in: table': '\u4f7f\u7528\u7b87\u6240\uff1a\u30c6\u30fc\u30d6\u30eb', 'Used in: column': '\u4f7f\u7528\u7b87\u6240\uff1a\u5217',
             'Values and labels': '\u6574\u6570\u5024\u3068\u30e9\u30d9\u30eb', 'Global': '\u30b0\u30ed\u30fc\u30d0\u30eb',
             'Local': '\u30ed\u30fc\u30ab\u30eb', 'Option sets': '\u9078\u629e\u80a2\u30bb\u30c3\u30c8'}
LCID = {'en': '1033', 'ja': '1041'}
MAX_LINES = 25  # Excel's row-height limit is 409 points; 25 * 16 + 4 fits.
FILE_NAME_MAX = 150
FILE_NAME_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
FILE_NAME_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'{port}{n}' for port in ('COM', 'LPT') for n in range(1, 10))}


def file_name_check(name) -> Optional[str]:
    """the download name a person chose, with .xlsx; None keeps the default"""
    if name is None:
        return None
    if not isinstance(name, str) or not name.strip():
        raise invalid('Excel file name must be nonempty text')
    name = name.strip()
    if not name.lower().endswith('.xlsx'):
        name += '.xlsx'
    stem = name[:-len('.xlsx')]
    if (FILE_NAME_FORBIDDEN.search(name) or not stem or stem.rstrip(' .') != stem
            or stem.split('.')[0].strip().upper() in FILE_NAME_RESERVED or len(name) > FILE_NAME_MAX):
        raise invalid(f'Excel file name cannot contain < > : " / \\ | ? * or control characters, end with a dot or space, '
                      f'be a reserved Windows name, or exceed {FILE_NAME_MAX} characters')
    return name


def _file_name_default(export_id: str) -> str:
    return f'option-sets-{export_id}.xlsx'


def _parameters(language: str, columns: Optional[List[str]], kinds: Optional[List[str]], refresh: bool):
    if not isinstance(language, str) or language not in LCID:
        raise invalid('Excel language must be en or ja')
    columns = list(COLUMNS_DEFAULT) if columns is None else columns
    kinds = ['global', 'local'] if kinds is None else kinds
    for name, selected, allowed in (('columns', columns, COLUMNS), ('kinds', kinds, ('global', 'local'))):
        if (not isinstance(selected, list) or not selected or
                any(not isinstance(one, str) or one not in allowed for one in selected) or len(set(selected)) != len(selected)):
            raise invalid(f'Excel {name} must be a nonempty list of distinct values from {list(allowed)}')
    if not isinstance(refresh, bool):
        raise invalid('Excel refresh must be a boolean')
    return columns, kinds


def _char_size(char: str) -> float:
    return 0 if unicodedata.combining(char) else 2 if unicodedata.east_asian_width(char) in 'WFA' else 1.5 if char in 'WMwm@%' else 1


def _lines(text: str, width: int) -> List[str]:
    """Insert explicit wraps, allowing room for proportional Latin and wide CJK characters."""
    lines = []
    for paragraph in text.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4).split('\n'):
        line, used = '', 0.0
        for char in paragraph:
            size = _char_size(char)
            if used + size > width - 3 and line:
                lines.append(line)
                line, used = '', 0.0
            line += char
            used += size
        lines.append(line)
    return lines


def _width_unwrapped(lines: List[str], least: int) -> int:
    """a column wide enough that no line of it wraps (up to Excel's widest)"""
    return min(WIDTH_MAX, max([least] + [int(sum(_char_size(char) for char in line)) + 4 for line in lines]))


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
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    columns, kinds = _parameters(language, columns, kinds, False)
    if not isinstance(exclude_boolean, bool):
        raise invalid('Excel excludeBoolean must be a boolean')
    translate = lambda text: LABELS_JA.get(text, text) if language == 'ja' else text
    localized = lambda one, key: str((one.get(key + 'ByLanguage') or {}).get(LCID[language]) or one.get(key) or '')
    book = Workbook()
    book.properties.description = provenance
    sheet = book.active
    sheet.title = translate('Option sets')
    sheet.freeze_panes = 'A2'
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
            width[key] = _width_unwrapped([line for values in rows for line in values[key].split('\n')], COLUMNS[key][1])
    for index, key in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width[key]
        cell = sheet.cell(1, index, translate(COLUMNS[key][0]))
        cell.font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='263A50')
        cell.alignment = Alignment(vertical='center')
    sheet.row_dimensions[1].height = 22
    for values in rows:
        wrapped = {key: _lines(values[key], width[key]) for key in columns}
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
                cell = sheet.cell(row, index, text)
                cell.data_type = 's'  # Metadata is text, never an Excel formula.
                cell.font = Font(name='Calibri', size=11)
                cell.alignment = Alignment(wrap_text=True, vertical='top')
            sheet.row_dimensions[row].height = height * 16 + 4
    sheet.auto_filter.ref = sheet.dimensions
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue(), len(rows), sheet.max_row - 1


def snapshot_read(known: DatabaseObject, version: Optional[str] = None, item_key: str = KIND_CHOICE_LIST):
    if item_key not in KIND_LIST:
        raise invalid(f'an option-set scan is a version of {list(KIND_LIST)}')
    versions = known.item_version_list(item_key)
    if version is None:
        version = next(one['versionId'] for one in versions if one['isHead'])
    if not isinstance(version, str) or not any(one['versionId'] == version for one in versions):
        raise invalid('Choose a saved option-set scan version')
    snapshot = known.item_data_of(item_key, version)
    if snapshot.get('format') != NAME_LIST_FORMAT or snapshot.get('kind') != item_key:
        raise invalid('Excel input must match the selected option-set scan data item')
    # option-set lists saved before local ones could be scanned into them held global ones only, unmarked
    snapshot = {**snapshot, 'itemList': [{**one, 'isGlobal': one.get('isGlobal', True)} for one in snapshot['itemList']]}
    return snapshot, version


def version_list_of(known: DatabaseObject) -> List[dict]:
    """every saved option-set scan version, the newest first, with the parameters it was scanned with:
    [{ itemKey, versionId, time, note, isHead, scope, columns }]. The parameters are the tag of the note;
    a version without one was saved before the scan had parameters: the global-only scan (global,
    no columns), or the complete scan of earlier versions (all; columns when every set has them)"""
    out = []
    for item_key in KIND_LIST:
        if not known.name_list_get(item_key):
            continue
        for one in known.item_version_list(item_key):
            param = choice_scan_param_of_note(one.get('note'))
            if param is None and item_key == KIND_CHOICE_LIST:
                param = {'scope': 'global', 'columns': False}
            if param is None:
                items = snapshot_read(known, one['versionId'], item_key)[0]['itemList']
                param = {'scope': 'all', 'columns': bool(items) and all('usageList' in choice for choice in items)}
            out.append({'itemKey': item_key, 'versionId': one['versionId'], 'time': one.get('time'), 'note': one.get('note') or '',
                        'isHead': bool(one.get('isHead')), **param})
    # a time is written to the hundredth of a second: two versions saved within one are told apart by
    # their ids, which sort by when they were made
    return sorted(out, key=lambda one: (one['time'] or '', one['versionId'] or ''), reverse=True)


def _version_chosen(known: DatabaseObject, item_key: str, version: Optional[str]) -> dict:
    """a version of the list, with its parameters; without a version, the head of the item"""
    found = [one for one in version_list_of(known) if one['itemKey'] == item_key and (one['versionId'] == version if version else one['isHead'])]
    if not found:
        raise invalid('Choose a saved option-set scan version')
    return found[0]


def export_run(project, database_id: str, version: Optional[str] = None, language: str = 'en',
               columns: Optional[List[str]] = None, kinds: Optional[List[str]] = None, refresh: bool = False,
               item_key: str = KIND_CHOICE_LIST, file_name: Optional[str] = None, exclude_boolean: bool = False) -> dict:
    """one saved version exported, or (refresh) the option sets scanned first with what the export
    needs: local ones when local rows are asked for, the table columns when "Used in" is"""
    file_name = file_name_check(file_name)
    if not isinstance(exclude_boolean, bool):
        raise invalid('Excel excludeBoolean must be a boolean')
    if item_key not in KIND_LIST:
        raise invalid(f'an option-set scan is a version of {list(KIND_LIST)}')
    known = DatabaseObject(project, database_id)
    chosen = None
    if not refresh and kinds is None:
        chosen = _version_chosen(known, item_key, version)
        kinds = KINDS_OF_SCOPE[chosen['scope']]
    columns, kinds = _parameters(language, columns, kinds, refresh)
    if not refresh:
        chosen = chosen or _version_chosen(known, item_key, version)
        if any(kind not in KINDS_OF_SCOPE[chosen['scope']] for kind in kinds):
            raise invalid('This scan version holds global option sets only: choose a version with local ones, or scan again first')
        if any(key in columns for key in USAGE_COLUMNS) and not chosen['columns']:
            raise invalid('This scan version did not record the table columns using each set: choose a version with them, or scan again first')
        version, item_key = chosen['versionId'], chosen['itemKey']
    else:
        scan = {'scope': 'all' if 'local' in kinds else 'global', 'columns': any(key in columns for key in USAGE_COLUMNS)}
        version, item_key = known.scan_run(SCAN, param=scan)['version'], KIND_CHOICE_LIST
    snapshot, version = snapshot_read(known, version, item_key)
    data, count, rows = workbook_bytes(snapshot['itemList'], language, columns, kinds,
                                       f'database={database_id}; item={item_key}; version={version}; read={snapshot["time"]}',
                                       exclude_boolean)
    export_id = id_new()
    folder = project.path('export', 'option-set-excel')
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, export_id + '.xlsx')
    file_name = file_name or _file_name_default(export_id)
    text_write_atomic(os.path.join(folder, export_id + '.json'), json.dumps({'fileName': file_name}, ensure_ascii=False))
    temporary = path + '.tmp'
    try:
        with open(temporary, 'xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return {'exportId': export_id, 'fileName': file_name, 'optionSetCount': count, 'rowCount': rows,
            'scan': next(({'scope': one['scope'], 'columns': one['columns']} for one in version_list_of(known)
                          if one['itemKey'] == item_key and one['versionId'] == version), None),
            'database': database_id, 'itemKey': item_key, 'version': version, 'timeRead': snapshot['time'], 'language': language}


@api('option-set-excel/input', 'every saved option-set scan version with the parameters it was scanned with, and the export parameters')
def api_input(ctx, id: str):
    known = DatabaseObject(ctx.project, id)
    return {'versionList': version_list_of(known), 'canScan': bool(known.database.get('connection')),
            'columnList': [{'id': key, 'label': label} for key, (label, _) in COLUMNS.items()]}


@api('option-set-excel/export', 'export one saved option-set scan version as Excel; refresh (scan first, with what the export needs) only when explicitly requested')
def api_export(ctx, id: str, version: Optional[str] = None, language: str = 'en',
               columns: Optional[List[str]] = None, kinds: Optional[List[str]] = None, refresh: bool = False, itemKey: str = KIND_CHOICE_LIST,
               fileName: Optional[str] = None, excludeBoolean: bool = False):
    return export_run(ctx.project, id, version, language, columns, kinds, refresh, itemKey, fileName, excludeBoolean)


@api('option-set-excel/download', 'download a previously generated Excel file as base64')
def api_download(ctx, exportId: str):
    if not isinstance(exportId, str) or not re.fullmatch(r'[a-z0-9]+', exportId):
        raise invalid('Invalid Excel export id')
    path = ctx.project.path('export', 'option-set-excel', exportId + '.xlsx')
    if not os.path.isfile(path):
        raise not_found('The Excel file is no longer present; export the saved scan again')
    with open(path, 'rb') as stream:
        data = base64.b64encode(stream.read()).decode('ascii')
    # exports from before file names could be chosen have no sidecar
    meta = yaml_read(ctx.project.path('export', 'option-set-excel', exportId + '.json'), {}) or {}
    return {'fileName': meta.get('fileName') or _file_name_default(exportId), 'base64': data,
            'mimeType': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}


@message_action('database.option-sets.export', 'Export: option sets as Excel', 'database')
def export_action(project, target: str, param: dict):
    parts = target.strip('/').split('/')
    if len(parts) != 2:
        raise invalid('Excel export must target a database')
    param = dict(param)
    item_key = param.pop('itemKey', KIND_CHOICE_LIST)
    file_name = param.pop('fileName', None)
    exclude_boolean = param.pop('excludeBoolean', False)
    result = export_run(project, parts[1], item_key=item_key, file_name=file_name, exclude_boolean=exclude_boolean, **param)
    return {'title': 'Excel export ready', 'content': [{'type': 'component', 'name': 'option-set-excel', 'data': result}]}


register_list_kind(KIND_EARLIER, 'All option sets (earlier scans)', is_choice=True)
