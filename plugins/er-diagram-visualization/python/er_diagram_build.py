"""The ER diagram of a table scan result, built and written as one HTML page (../README.md#the-html-page): the tables
as cards, their lookups between them, each option set a scene of its own; the page holds the diagram viewer and the
diagram, and opens anywhere with no app and no network.

    items_build(doc, db, choice_doc, is_scoped)   the items of the diagram, of a scan result as it is kept
    html_build(data, js, css)                     the page of a diagram
    viewer_read()                                 the viewer bundle (app/frontend/viewer, built: DMT_VIEWER_DIR)

Pure but for the viewer bundle read from its folder: what is drawn is what was handed over.
"""
from __future__ import annotations

import json
import os
from typing import Optional

from dmt.core.error import not_found
from dmt.schema.snapshot_format import CHOICE_TYPE_SET, SchemaIndex
from dmt.util.fileio import text_read

DATA_KIND = 'database-er'
DATA_FORMAT = 'dmt.diagram-data/1'
VIEWER_JS = 'diagram-viewer.js'
VIEWER_CSS = 'diagram-viewer.css'
# the checkout: plugins/{plugin}/python/ is three folders under it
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
