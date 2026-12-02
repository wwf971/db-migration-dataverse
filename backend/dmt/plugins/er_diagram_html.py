"""The ER diagram of a database as one HTML file (doc/dmt_impl_plugin_er_diagram_html.md): one saved
version of one canvas made by a scan, and at most one saved version of the option-set list, in; a
page of scenes out, which opens offline, where a table or an option set is clicked into.

    the page of a database   Download the ER diagram › the panel: canvas, version, option sets, file name
        │ message database.er.export (/database/{id})
        ▼
    export_run          the versions read (nothing from the database) → the items the views draw →
                        the viewer bundle + the items, one file
        ▼
    {project}/export/er-diagram/{exportId}.html   + {exportId}.json: its file name and its source

The page is drawn by the viewer bundle of the app (app/frontend/viewer/, built into
app/frontend/dist/viewer/): the scenes cloud-dev-vis draws of a canvas made by a scan
(migrationDbProviderBuild), from the items written into the page.
"""
from __future__ import annotations

import json
import os
import re
from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import invalid, not_found
from dmt.core.message import message_action
from dmt.plugins.option_set_excel import KIND_LIST, snapshot_read, version_list_of
from dmt.schema.database_object import KIND_CHOICE_LIST, SCAN_ACTION_BY_ID, DatabaseObject
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, SchemaIndex
from dmt.util.export_file import export_read, export_write
from dmt.util.export_file import file_name_check as _file_name_check
from dmt.util.fileio import text_read
from dmt.util.ids import id_new, time_now

DATA_KIND = 'database-er'
DATA_FORMAT = 'dmt.diagram-data/1'
FOLDER = ('export', 'er-diagram')
VIEWER_JS = 'diagram-viewer.js'
VIEWER_CSS = 'diagram-viewer.css'
# the folder of the repository (db-migration/): backend/dmt/plugins/ is three below it
REPOSITORY_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
LANGUAGE_LIST = ('en', 'ja')


def viewer_dir() -> str:
    """where the viewer bundle is: DMT_VIEWER_DIR (the app passes the one beside its renderer), else the
    build of the checkout"""
    return os.environ.get('DMT_VIEWER_DIR') or os.path.join(REPOSITORY_DIR, 'app', 'frontend', 'dist', 'viewer')


def viewer_read() -> tuple:
    """(js, css) of the viewer bundle, or an error saying how to build it"""
    folder = viewer_dir()
    js_file, css_file = os.path.join(folder, VIEWER_JS), os.path.join(folder, VIEWER_CSS)
    if not os.path.isfile(js_file):
        raise not_found(f'the diagram viewer is not built ({js_file} is missing): run "npm run build:viewer" in app/, '
                        'or set DMT_VIEWER_DIR to the folder holding it')
    return text_read(js_file), text_read(css_file) if os.path.isfile(css_file) else ''


def file_name_check(name) -> Optional[str]:
    """the download name a person chose, with .html (the rules of every export); None keeps the default"""
    return _file_name_check(name, '.html', 'a file name')


def _canvas_key(canvas_id: str) -> str:
    return f'canvas.{canvas_id}'


def canvas_list_of(known: DatabaseObject) -> List[dict]:
    """the canvases made by a scan, those holding tables first, the newest first: [{ id, name, action,
    actionLabel, time, versionList: [{ versionId, time, note, isHead }] }]. A canvas of a person is no
    reading of the database as a whole, and is not offered"""
    out = []
    for one in known.canvas_summary_list():
        if one.get('origin') != 'action':
            continue
        versions = known.item_version_list(_canvas_key(one['id']))
        out.append({'id': one['id'], 'name': one.get('name') or one['id'], 'action': one.get('action'),
                    'actionLabel': (SCAN_ACTION_BY_ID.get(one.get('action')) or {}).get('label') or one.get('action') or '',
                    'time': one.get('time'), 'tableCount': one.get('tableCount') or 0,
                    'versionList': sorted(({'versionId': v['versionId'], 'time': v.get('time'), 'note': v.get('note') or '', 'isHead': bool(v.get('isHead'))}
                                           for v in versions), key=lambda v: v['time'] or '', reverse=True)})
    out.sort(key=lambda one: one['time'] or '', reverse=True)
    # an ER diagram is of tables: the scan of option sets alone is offered last
    out.sort(key=lambda one: not one['tableCount'])
    return out


def input_get(project, database_id: str) -> dict:
    """what the panel offers: the canvases made by a scan with their versions, the saved option-set
    versions, and the defaults. Reads nothing from the database"""
    known = DatabaseObject(project, database_id)
    canvas_list = canvas_list_of(known)
    choice_list = version_list_of(known)
    head = next((one for one in choice_list if one['itemKey'] == KIND_CHOICE_LIST and one['isHead']), None)
    return {'database': {'id': known.id, 'name': known.database.get('name') or known.id},
            'canvasList': canvas_list, 'choiceVersionList': choice_list,
            'canvasDefault': canvas_list[0]['id'] if canvas_list else None,
            'choiceDefault': {'itemKey': head['itemKey'], 'versionId': head['versionId']} if head else None}


def _choice_merge(schema: dict, choice_doc: Optional[dict]) -> tuple:
    """the option sets of a canvas, those of the list taking the place of the sets of the same name; and
    the global sets of the list no column of the canvas uses, apart: (schema, aside)"""
    if not choice_doc:
        return schema, []
    from_list = {one['name']: one for one in choice_doc.get('itemList') or []}
    used = {column.get('choice') for table in schema.get('tableList') or [] for column in table.get('columnList') or [] if column.get('choice')}
    held = {one['name'] for one in schema.get('choiceList') or []}
    merged = [from_list.get(one['name'], one) for one in schema.get('choiceList') or []]
    # a set a column uses and the canvas lacks (a canvas holding the tables of a scan of global sets only)
    merged += [from_list[name] for name in sorted(used - held) if name in from_list]
    aside = [one for name, one in sorted(from_list.items()) if one.get('isGlobal', True) and name not in used and name not in held]
    return {**schema, 'choiceList': merged}, aside


def items_build(doc: dict, db: str, choice_doc: Optional[dict] = None, is_scoped: bool = False) -> dict:
    """the items the views of cloud-dev-vis draw, as canvas_view makes them of a canvas, from one version
    of it (and one of the option-set list): { itemList, choiceAsideList, tableCount, choiceCount }.
    Nothing else is read: a table looked up from the canvas and not on it is named by what the canvas holds"""
    # the functions drawing a table and an option set as the scenes of a migration plan draw them
    from dmt.schema.schema_item import SYSTEM_COLUMN_SKIP, choice_item_build, table_item_build
    schema, aside = _choice_merge(doc.get('schema') or {}, choice_doc)
    # narrowed by a table scope: the option sets its tables use, none beside them (as the app draws it)
    if is_scoped:
        aside = []
    index = SchemaIndex(schema)
    present = [table['logical'] for table in index.table_list()]
    key_by_logical = {logical: f'canvas.{db}.table.{logical}' for logical in present}
    choice_key = lambda choice: f'canvas.{db}.choice.{choice["name"]}'
    choice_needed: dict = {}
    skip = set() if doc.get('isSystemColumnShown') else SYSTEM_COLUMN_SKIP
    item_list = []
    for logical in present:
        data = table_item_build(index, logical, db, key_by_logical, choice_key, choice_needed, column_skip=skip, is_external_named=True,
                                choice_type_set=CHOICE_TYPE_SET)
        item_list.append({'key': key_by_logical[logical], 'kind': 'schema-table', 'name': data['name'], 'path': f'/canvas/schema/{db}/table/{logical}', 'data': data})
    # a whole scan holds option sets no column of its tables uses: they are drawn too, as the app draws it
    if doc.get('action') == 'scan-all' and not is_scoped:
        for choice in index.choice_by_name.values():
            choice_needed.setdefault(choice_key(choice), choice)
    for key, choice in choice_needed.items():
        item_list.append({'key': key, 'kind': 'schema-choice', 'name': choice.get('displayName') or choice['name'],
                          'path': f'/canvas/schema/{db}/choice/{choice["name"]}', 'data': choice_item_build(choice, db)})
    aside_list = [{'key': choice_key(choice), 'kind': 'schema-choice', 'name': choice.get('displayName') or choice['name'],
                   'path': f'/canvas/schema/{db}/choice/{choice["name"]}', 'data': choice_item_build(choice, db)} for choice in aside]
    return {'itemList': item_list, 'choiceAsideList': aside_list, 'tableCount': len(present), 'choiceCount': len(choice_needed)}


def _json_script(data) -> str:
    """json inside a script element: nothing in it can end the element or be read as markup"""
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def _attr(text: str) -> str:
    return str(text).replace('&', '&amp;').replace('"', '&quot;').replace('<', '&lt;').replace('>', '&gt;')


def source_line(source: dict) -> str:
    """the source in one line, for the meta of the page and the properties of whatever names it"""
    canvas = source['canvas']
    part = [f'database={source["database"]}', f'object={source["object"]}', f'item={canvas["key"]}', f'version={canvas["versionId"]}', f'read={canvas["time"]}']
    if source.get('choiceList'):
        choice = source['choiceList']
        part += [f'choiceItem={choice["key"]}', f'choiceVersion={choice["versionId"]}', f'choiceRead={choice["time"]}']
    return '; '.join(part)


def html_build(data: dict, js: str, css: str) -> str:
    title = f'{data["database"]["name"]} — {data["canvas"]["name"]}'
    # a script or a style element ends at its first closing tag, wherever it stands
    js = js.replace('</script', '<\\/script')
    css = css.replace('</style', '<\\/style')
    return ('<!doctype html>\n'
            f'<html lang="{_attr(data.get("language") or "en")}">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<meta name="generator" content="db-migration-tool: ER diagram export">\n'
            f'<meta name="dmt-source" content="{_attr(source_line(data["source"]))}">\n'
            f'<title>{_attr(title)}</title>\n<style>\n{css}\n</style>\n</head>\n<body>\n'
            '<div id="dmt-viewer-root"></div>\n'
            f'<script type="application/json" id="dmt-diagram-data">{_json_script(data)}</script>\n'
            f'<script>\n{js}\n</script>\n</body>\n</html>\n')


def _version_of(versions: List[dict], version: Optional[str], what: str) -> dict:
    found = next((one for one in versions if (one['versionId'] == version if version else one.get('isHead'))), None)
    if not found:
        raise invalid(f'choose a saved version of {what}')
    return found


def export_run(project, database_id: str, canvas: Optional[str] = None, canvasVersion: Optional[str] = None,
               isChoiceList: bool = True, choiceItemKey: str = KIND_CHOICE_LIST, choiceVersion: Optional[str] = None,
               fileName: Optional[str] = None, language: str = 'en', tableScope: Optional[dict] = None) -> dict:
    """one saved version of a canvas made by a scan, with one version of the option-set list or none,
    written as one HTML file. Defaults: the newest canvas made by a scan; its head; the head of the
    option-set list when there is one. tableScope: a table scope of the database ({ scope, groupList? })
    narrowing what is drawn to its tables, and the option sets they use (doc/dmt_core_scope.md#narrowing-a-view)"""
    file_name = file_name_check(fileName)
    if not isinstance(isChoiceList, bool):
        raise invalid('isChoiceList is true or false')
    if language not in LANGUAGE_LIST:
        raise invalid(f'the language is one of {list(LANGUAGE_LIST)}')
    known = DatabaseObject(project, database_id)
    canvas_list = canvas_list_of(known)
    if not canvas_list:
        raise not_found('the database has no canvas made by a scan: run "Scan: every table" (or another scan of tables) first')
    chosen = next((one for one in canvas_list if one['id'] == canvas), None) if canvas else canvas_list[0]
    if not chosen:
        raise invalid(f'the database has no canvas {canvas} made by a scan: a canvas made by hand is not exported')
    canvas_key = _canvas_key(chosen['id'])
    canvas_version = _version_of(chosen['versionList'], canvasVersion, f'the canvas {chosen["name"]}')
    doc = known.item_data_of(canvas_key, canvas_version['versionId'])
    if (doc or {}).get('origin') != 'action':
        raise invalid('only a canvas made by a scan is exported: it is what the database was when it was read')
    detail = known.item_detail(canvas_key, canvas_version['versionId'], preview_max=1)
    scope_said = None
    if tableScope:
        from dmt.scope.scope_set import reading_scoped, scope_ref_check
        table_ref = scope_ref_check(tableScope, 'table')
        table_ref = {**table_ref, 'holder': table_ref.get('holder') or known.id}
        scoped = reading_scoped(project, {'schema': doc.get('schema') or {}, 'tableTime': doc.get('tableTime') or {}}, table_ref, None)
        if not scoped['schema'].get('tableList'):
            raise invalid('nothing of the canvas is in the scope chosen: choose another scope, or none')
        doc = {**doc, 'schema': scoped['schema'], 'tableTime': scoped['tableTime']}
        concern = scoped.get('concern') or {}
        scope_said = {'ref': table_ref, 'text': ((concern.get('tableScope') or {}).get('text')) or table_ref['scope'],
                      'tableCount': concern.get('tableCount'), 'tableTotal': concern.get('tableTotal')}
    choice_doc, choice_source = None, None
    if isChoiceList:
        if choiceItemKey not in KIND_LIST:
            raise invalid(f'an option-set list is a version of {list(KIND_LIST)}')
        versions = [one for one in version_list_of(known) if one['itemKey'] == choiceItemKey]
        if versions or choiceVersion:
            picked = _version_of(versions, choiceVersion, 'the option sets')
            choice_doc, _ = snapshot_read(known, picked['versionId'], choiceItemKey)
            choice_source = {'key': choiceItemKey, 'itemId': known.item_detail(choiceItemKey, picked['versionId'], preview_max=1)['itemId'],
                             'versionId': picked['versionId'], 'time': choice_doc.get('time'), 'scan': {'scope': picked['scope'], 'columns': picked['columns']}}
    db = known.id
    built = items_build(doc, db, choice_doc, is_scoped=bool(scope_said))
    source = {'object': detail['object'], 'objectName': detail['objectName'], 'database': known.id,
              'canvas': {'key': canvas_key, 'itemId': detail['itemId'], 'versionId': canvas_version['versionId'], 'time': doc.get('time'),
                         'action': doc.get('action'), 'name': doc.get('name')},
              'choiceList': choice_source, **({'tableScope': scope_said} if scope_said else {})}
    export_id = id_new()
    data = {'kind': DATA_KIND, 'format': DATA_FORMAT, 'exportId': export_id, 'timeExported': time_now(), 'language': language,
            'database': {'id': known.id, 'name': known.database.get('name') or known.id}, 'db': db,
            'canvas': {'id': chosen['id'], 'name': (doc.get('name') or chosen['name']) + (f' · {scope_said["text"]}' if scope_said else ''), 'action': doc.get('action'), 'time': doc.get('time'),
                       'isSystemColumnShown': bool(doc.get('isSystemColumnShown'))},
            'itemList': built['itemList'], 'choiceAsideList': built['choiceAsideList'], 'source': source}
    js, css = viewer_read()
    file_name = file_name or f'er-{re.sub(r"[^A-Za-z0-9_-]+", "-", known.id)}-{export_id}.html'
    result = {'exportId': export_id, 'fileName': file_name, 'tableCount': built['tableCount'], 'choiceCount': built['choiceCount'],
              'choiceAsideCount': len(built['choiceAsideList']), 'source': source}
    export_write(project, FOLDER, html_build(data, js, css), '.html', result, export_id)
    return result


@api('er-diagram-html/input', 'the canvases made by a scan with their versions and the saved option-set versions an ER diagram can be made of; reads nothing from the database')
def api_input(ctx, id: str):
    return input_get(ctx.project, id)


@api('er-diagram-html/export', 'one saved version of a canvas made by a scan, with one saved version of the option-set list or none, written as one HTML file of its scenes; tableScope: narrowed to the tables of a scope of the database')
def api_export(ctx, id: str, canvas: Optional[str] = None, canvasVersion: Optional[str] = None, isChoiceList: bool = True,
               choiceItemKey: str = KIND_CHOICE_LIST, choiceVersion: Optional[str] = None, fileName: Optional[str] = None, language: str = 'en',
               tableScope: Optional[dict] = None):
    return export_run(ctx.project, id, canvas, canvasVersion, isChoiceList, choiceItemKey, choiceVersion, fileName, language, tableScope)


@api('er-diagram-html/download', 'an ER diagram made before, as base64, with its file name and its source')
def api_download(ctx, exportId: str):
    file = export_read(ctx.project, FOLDER, exportId, '.html', f'er-{exportId}.html', 'the HTML file is no longer there: export the ER diagram again')
    return {'fileName': file['fileName'], 'base64': file['base64'], 'mimeType': file['mimeType'], 'source': file['meta'].get('source')}


@message_action('database.er.export', 'Export: ER diagram as HTML', 'database')
def export_action(project, target: str, param: dict):
    parts = target.strip('/').split('/')
    if len(parts) != 2 or parts[0] != 'database':
        raise invalid('an ER diagram is exported from a database')
    result = export_run(project, parts[1], **dict(param or {}))
    return {'title': 'ER diagram ready', 'content': [{'type': 'component', 'name': 'er-diagram-html', 'data': result}]}
