"""ER diagram visualization (../README.md): the tables of a table scan result drawn as an ER diagram, kept as an item
of the plugin; a diagram written as one HTML page, a special export.

A plugin of the framework (doc/dmt_core_resource.md#a-plugin): it is handed what it takes (a scan result held by a
database or loaded here, an option set scan result, a table scope) and never reads a store of another resource.

    er_diagram_build.py    the diagram itself (its items, of a scan result) and its page
"""
import re

from dmt.core.error import invalid
from dmt.kind.kind_resource import PluginResource
from dmt.scope.scope_set import schema_scoped
from dmt.util.export_file import file_name_check
from dmt.util.ids import id_new, name_default, time_now

TYPE_DIAGRAM = 'dmt.diagram-data/1'
DATA_KIND = 'database-er'


def _said_of(taken: dict) -> dict:
    """what was taken, as the diagram says it: its name, when it was read, who holds it"""
    return {'name': taken['record'].get('name') or '', 'timeRead': taken['data'].get('time'), 'heldBy': taken['ref']['resource'], 'item': taken['ref']['item'],
            **({'hash': taken['ref']['hash']} if taken['ref'].get('hash') else {}), **({'version': taken['ref']['version']} if taken['ref'].get('version') else {})}


class Resource(PluginResource):
    def action_draw(self, param, taken):
        from er_diagram_build import items_build
        scan = taken['scan']
        doc = scan['data']
        if not (doc.get('schema') or {}).get('tableList'):
            raise invalid(f'{scan["record"].get("name") or "the scan result"} holds no table: draw from a scan of tables')
        scope_said = None
        if taken.get('scope'):
            scoped = schema_scoped(doc['schema'], taken['scope']['data'], param.get('groupList'))
            error = next((one for one in scoped['problemList'] if one['level'] == 'error'), None)
            if error:
                raise invalid(error['message'])
            doc = {**doc, 'schema': scoped['schema'], 'tableTime': {logical: time for logical, time in (doc.get('tableTime') or {}).items() if logical in {table['logical'] for table in scoped['schema']['tableList']}}}
            scope_said = {**scoped['said'], 'heldBy': taken['scope']['ref']['resource'], 'tableCount': len(scoped['schema']['tableList']), 'tableTotal': len(scan['data']['schema']['tableList'])}
        elif param.get('groupList'):
            raise invalid('groups are of a scope: none was given')
        option_sets = taken.get('optionSets')
        choice_doc = None
        if option_sets:
            # a list scanned before local sets could be scanned held global ones only, unmarked
            choice_doc = {**option_sets['data'], 'itemList': [{**one, 'isGlobal': one.get('isGlobal', True)} for one in option_sets['data'].get('itemList') or []]}
        held_by = scan['ref']['resource']
        db = re.sub(r'[^A-Za-z0-9_-]+', '-', str(held_by.get('id') or 'scan'))
        built = items_build(doc, db, choice_doc, is_scoped=bool(scope_said))
        scan_name = doc.get('name') or scan['record'].get('name') or ''
        name = str(param.get('name') or '').strip() or name_default('ER diagram', [one.get('name') for one in self.items.list(TYPE_DIAGRAM)])
        data = {'format': TYPE_DIAGRAM, 'kind': DATA_KIND, 'name': name, 'time': time_now(),
                'database': {'id': str(held_by.get('id') or ''), 'name': held_by.get('name') if held_by.get('kind') == 'database' else scan['record'].get('name') or scan_name}, 'db': db,
                'canvas': {'id': doc.get('id') or '', 'name': scan_name + (f' · {scope_said["text"]}' if scope_said else ''), 'action': doc.get('action'), 'time': doc.get('time'),
                           'isSystemColumnShown': bool(doc.get('isSystemColumnShown'))},
                'itemList': built['itemList'], 'choiceAsideList': built['choiceAsideList'],
                'source': {'scan': _said_of(scan), 'optionSets': {**_said_of(option_sets), 'scan': option_sets['data'].get('scan')} if option_sets else None, 'scope': scope_said}}
        return {'diagram': {'data': data, 'name': name},
                'summary': {'tableCount': built['tableCount'], 'choiceCount': built['choiceCount'], 'choiceAsideCount': len(built['choiceAsideList'])}}

    def export_page(self, param, item, taken):
        from er_diagram_build import html_build, viewer_read
        diagram, record = item['data'], item['record']
        file_name = file_name_check(param.get('fileName'), '.html')
        source = diagram.get('source') or {}
        scan, option_sets = source.get('scan') or {}, source.get('optionSets')
        # the page as the viewer reads it: what the diagram was drawn from, said in the words the viewer knows
        said = {'object': '', 'objectName': '', 'database': diagram['database'].get('id') or '',
                'canvas': {'key': scan.get('item') or '', 'itemId': scan.get('item') or '', 'versionId': scan.get('version') or str(scan.get('hash') or '')[:10], 'time': scan.get('timeRead'),
                           'action': (diagram.get('canvas') or {}).get('action'), 'name': scan.get('name') or ''},
                'choiceList': {'key': option_sets.get('item') or '', 'itemId': option_sets.get('item') or '', 'versionId': option_sets.get('version') or str(option_sets.get('hash') or '')[:10],
                               'time': option_sets.get('timeRead'), 'scan': option_sets.get('scan')} if option_sets else None,
                **({'tableScope': source['scope']} if source.get('scope') else {})}
        js, css = viewer_read()
        data = {**diagram, 'exportId': id_new(), 'timeExported': time_now(), 'language': param.get('language') or 'en', 'source': said}
        count = sum(1 for one in diagram.get('itemList') or [] if one.get('kind') == 'schema-table')
        return {'data': html_build(data, js, css), 'fileName': file_name or f'{(diagram.get("name") or "er-diagram").replace("/", "-")}.html',
                'summary': {'tableCount': count, 'choiceCount': len(diagram.get('itemList') or []) - count, 'choiceAsideCount': len(diagram.get('choiceAsideList') or [])}}
