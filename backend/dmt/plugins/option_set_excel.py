"""Option-set Excel workflow: one saved scan version in, a reusable .xlsx file out. The workbook is written
by the Excel utilities of the tool (dmt/util/excel.py), the file by its export files (dmt/util/export_file.py)."""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid
from dmt.core.message import message_action
from dmt.schema.database_object import (DatabaseObject, KIND_CHOICE_LIST, NAME_LIST_FORMAT, choice_scan_param_of_note,
                                        register_list_kind)
from dmt.util.excel import EXTENSION, cell_write, file_name_check, head_write, language_check, lines_wrap, width_unwrapped, workbook_new
from dmt.util.excel import workbook_bytes as book_bytes
from dmt.util.export_file import export_read, export_write

SCAN = 'scan-choice-list'
FOLDER = ('export', 'option-set-excel')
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
LABELS_JA = {'Logical name': '\u8ad6\u7406\u540d', 'Type': '\u7a2e\u985e', 'Display name': '\u8868\u793a\u540d',
             'Used in: table': '\u4f7f\u7528\u7b87\u6240\uff1a\u30c6\u30fc\u30d6\u30eb', 'Used in: column': '\u4f7f\u7528\u7b87\u6240\uff1a\u5217',
             'Values and labels': '\u6574\u6570\u5024\u3068\u30e9\u30d9\u30eb', 'Global': '\u30b0\u30ed\u30fc\u30d0\u30eb',
             'Local': '\u30ed\u30fc\u30ab\u30eb', 'Option sets': '\u9078\u629e\u80a2\u30bb\u30c3\u30c8'}
LCID = {'en': '1033', 'ja': '1041'}
MAX_LINES = 25  # Excel's row-height limit is 409 points; 25 * 16 + 4 fits.


def _file_name_default(export_id: str) -> str:
    return f'option-sets-{export_id}.xlsx'


def _parameters(language: str, columns: Optional[List[str]], kinds: Optional[List[str]], refresh: bool):
    language_check(language)
    columns = list(COLUMNS_DEFAULT) if columns is None else columns
    kinds = ['global', 'local'] if kinds is None else kinds
    for name, selected, allowed in (('columns', columns, COLUMNS), ('kinds', kinds, ('global', 'local'))):
        if (not isinstance(selected, list) or not selected or
                any(not isinstance(one, str) or one not in allowed for one in selected) or len(set(selected)) != len(selected)):
            raise invalid(f'Excel {name} must be a nonempty list of distinct values from {list(allowed)}')
    if not isinstance(refresh, bool):
        raise invalid('Excel refresh must be a boolean')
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

    columns, kinds = _parameters(language, columns, kinds, False)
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
               item_key: str = KIND_CHOICE_LIST, file_name: Optional[str] = None, exclude_boolean: bool = False,
               choice_scope: Optional[dict] = None) -> dict:
    """one saved version exported, or (refresh) the option sets scanned first with what the export
    needs: local ones when local rows are asked for, the table columns when "Used in" is. choice_scope:
    an option set scope of the database ({ scope, groupList? }) narrowing the sheet to its option sets,
    matched against the version exported (doc/dmt_core_scope.md#narrowing-a-view)"""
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
    item_list, scope_said = snapshot['itemList'], None
    if choice_scope:
        from dmt.scope.scope_set import reading_scoped, scope_ref_check
        choice_ref = scope_ref_check(choice_scope, 'choice')
        choice_ref = {**choice_ref, 'holder': choice_ref.get('holder') or known.id}
        scoped = reading_scoped(project, {'schema': {'tableList': [], 'choiceList': item_list}, 'tableTime': {}}, None, choice_ref)
        kept = {one['name'] for one in scoped['schema'].get('choiceList') or []}
        item_list = [one for one in item_list if one.get('name') in kept]
        if not item_list:
            raise invalid('no option set of this version is in the scope chosen: choose another scope, or none')
        concern = scoped.get('concern') or {}
        scope_said = {'ref': choice_ref, 'text': ((concern.get('choiceScope') or {}).get('text')) or choice_ref['scope'], 'count': len(item_list), 'total': len(snapshot['itemList'])}
    data, count, rows = workbook_bytes(item_list, language, columns, kinds,
                                       f'database={database_id}; item={item_key}; version={version}; read={snapshot["time"]}',
                                       exclude_boolean)
    export_id = export_write(project, FOLDER, data, EXTENSION, {'fileName': file_name or ''})
    file_name = file_name or _file_name_default(export_id)
    return {'exportId': export_id, 'fileName': file_name, 'optionSetCount': count, 'rowCount': rows,
            'scan': next(({'scope': one['scope'], 'columns': one['columns']} for one in version_list_of(known)
                          if one['itemKey'] == item_key and one['versionId'] == version), None),
            'database': database_id, 'itemKey': item_key, 'version': version, 'timeRead': snapshot['time'], 'language': language,
            **({'choiceScope': scope_said} if scope_said else {})}


@api('option-set-excel/input', 'every saved option-set scan version with the parameters it was scanned with, and the export parameters')
def api_input(ctx, id: str):
    known = DatabaseObject(ctx.project, id)
    return {'versionList': version_list_of(known), 'canScan': bool(known.database.get('connection')),
            'columnList': [{'id': key, 'label': label} for key, (label, _) in COLUMNS.items()]}


@api('option-set-excel/export', 'export one saved option-set scan version as Excel; refresh (scan first, with what the export needs) only when explicitly requested; choiceScope: narrowed to the option sets of a scope of the database')
def api_export(ctx, id: str, version: Optional[str] = None, language: str = 'en',
               columns: Optional[List[str]] = None, kinds: Optional[List[str]] = None, refresh: bool = False, itemKey: str = KIND_CHOICE_LIST,
               fileName: Optional[str] = None, excludeBoolean: bool = False, choiceScope: Optional[dict] = None):
    return export_run(ctx.project, id, version, language, columns, kinds, refresh, itemKey, fileName, excludeBoolean, choiceScope)


@api('option-set-excel/download', 'download a previously generated Excel file as base64')
def api_download(ctx, exportId: str):
    file = export_read(ctx.project, FOLDER, exportId, EXTENSION, _file_name_default(exportId), 'The Excel file is no longer present; export the saved scan again')
    return {key: file[key] for key in ('fileName', 'base64', 'mimeType')}


@message_action('database.option-sets.export', 'Export: option sets as Excel', 'database')
def export_action(project, target: str, param: dict):
    parts = target.strip('/').split('/')
    if len(parts) != 2:
        raise invalid('Excel export must target a database')
    param = dict(param)
    item_key = param.pop('itemKey', KIND_CHOICE_LIST)
    file_name = param.pop('fileName', None)
    exclude_boolean = param.pop('excludeBoolean', False)
    choice_scope = param.pop('choiceScope', None)
    result = export_run(project, parts[1], item_key=item_key, file_name=file_name, exclude_boolean=exclude_boolean, choice_scope=choice_scope, **param)
    return {'title': 'Excel export ready', 'content': [{'type': 'component', 'name': 'option-set-excel', 'data': result}]}


register_list_kind(KIND_EARLIER, 'All option sets (earlier scans)', is_choice=True)
