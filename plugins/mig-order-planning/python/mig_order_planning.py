"""Migration order planning (../README.md): the tables of table scan results put in the order they can be migrated
in, kept as migration orders of the plugin; an order written as an Excel workbook, a special export.

A plugin of the framework (doc/dmt_core_resource.md#a-plugin): it is handed what it takes (scan results held by a
database or loaded here, a table scope) and never reads a store of another resource.

    mig_order_compute.py     the order itself: a function of table definitions
    mig_order_workbook.py    the workbook of an order
"""
from dmt.core.error import invalid
from dmt.kind.kind_resource import PluginResource
from dmt.schema.snapshot_format import schema_joined
from dmt.scope.scope_set import schema_scoped
from dmt.util.export_file import file_name_check
from dmt.util.ids import name_default, time_now

from mig_order_compute import table_order_compute

TYPE_ORDER = 'dmt.table-order/1'


def _count(number: int, word: str) -> str:
    return f'{number} {word}' + ('' if number == 1 else 's')


def source_said(scan_list: list, time_read) -> dict:
    """what an order was planned from, said and never followed: the scan results it took, each with who held it"""
    def file_of(scan: dict) -> dict:
        # a scan result loaded from a file: who held it when the file was written, as the file said
        origin = scan['record'].get('origin') or {}
        held = (origin.get('file') or {}).get('heldBy') if origin.get('by') == 'file' else None
        return {'fileOf': held} if isinstance(held, dict) and held else {}
    each_list = [{'name': scan['record'].get('name') or '', 'timeRead': scan['data'].get('time'), 'heldBy': scan['ref']['resource'], 'item': scan['ref']['item'],
                  **({'version': scan['ref']['version']} if scan['ref'].get('version') else {}), **file_of(scan)} for scan in scan_list]
    holder_list = list({(one['heldBy'].get('kind'), one['heldBy'].get('id')): one['heldBy'] for one in each_list}.values())
    return {'name': ', '.join(one['name'] for one in each_list), 'timeRead': time_read, 'scanList': each_list,
            # of one holder (a database): who; of several, each scan result says its own
            **({'heldBy': holder_list[0]} if len(holder_list) == 1 else {})}


class Resource(PluginResource):
    def action_plan(self, param, taken):
        scan_list = taken['scan']
        # several scan results: a table as it was read last, whichever read it (the rule of the active reading)
        joined = schema_joined([scan['data'] for scan in scan_list])
        schema = joined['schema']
        if not schema.get('tableList'):
            raise invalid(f'{", ".join(scan["record"].get("name") or "the scan result" for scan in scan_list)} holds no table: plan from a scan of tables')
        name_by = {table['logical']: table.get('name') or '' for table in schema['tableList']}
        scope_said, warning_list = None, []
        if taken.get('scope'):
            scoped = schema_scoped(schema, taken['scope']['data'], param.get('groupList'))
            error = next((one for one in scoped['problemList'] if one['level'] == 'error'), None)
            if error:
                raise invalid(error['message'])
            warning_list = [one['message'] for one in scoped['problemList']]
            schema, scope_said = scoped['schema'], {**scoped['said'], 'heldBy': taken['scope']['ref']['resource'], 'item': taken['scope']['ref']['item']}
        elif param.get('groupList'):
            raise invalid('groups are of a scope: none was given')
        result = table_order_compute(schema)
        for one in result['externalList']:
            # a table looked up from outside the order is named when the scan read it (a scope left it out)
            one['name'] = name_by.get(one['logical'], '')
        name = str(param.get('name') or '').strip() or name_default('Migration order', [one.get('name') for one in self.items.list(TYPE_ORDER)])
        data = {'format': TYPE_ORDER, 'name': name, 'time': time_now(), 'source': source_said(scan_list, joined['time']), 'scope': scope_said, 'warningList': warning_list, 'result': result}
        return {'order': {'data': data, 'name': name}, 'summary': {**result['count'], 'isOrdered': result['isOrdered']}}

    def item_digest(self, type_ref, data):
        if type_ref != TYPE_ORDER or not isinstance(data, dict):
            return {}
        result = data.get('result') or {}
        count = result.get('count') or {}
        source, scope = data.get('source') or {}, data.get('scope') or {}
        return {'summary': {'count': count, 'isOrdered': bool(result.get('isOrdered')),
                            # what it was planned from, in the few words a list says: the scan results and who held them, the scope
                            'source': {'name': source.get('name') or '', 'scanList': [{key: one.get(key) for key in ('name', 'heldBy', 'item', 'version') if one.get(key)} for one in source.get('scanList') or []]},
                            'scope': {key: scope.get(key) for key in ('name', 'text', 'heldBy', 'item', 'groupList') if scope.get(key)} if scope else None},
                'text': ' · '.join(part for part in (_count(count.get('table') or 0, 'table'), _count(count.get('cycle') or 0, 'cycle') if count.get('cycle') else '') if part),
                'status': 'warning' if count.get('cycle') else ''}

    def item_of_before(self, type_ref, data, said):
        """an order a file of a database carried before orders were this plugin's: it said `from` (a canvas of that
        database, or its active reading), where an order says `source` now"""
        if type_ref != TYPE_ORDER or not isinstance(data, dict) or data.get('source'):
            return data
        before = data.get('from') or {}
        held_by = said.get('of') or {}
        name = before.get('name') if before.get('kind') == 'canvas' else 'every table as read last'
        scan = {'name': name or '', 'timeRead': before.get('timeRead'), 'heldBy': held_by, **({'item': f'canvas.{before["canvas"]}'} if before.get('canvas') else {}),
                **({'version': before['versionId']} if before.get('versionId') and before.get('canvas') else {})}
        scope = data.get('scope')
        if isinstance(scope, dict) and scope.get('scope'):
            scope = {**{key: value for key, value in scope.items() if key not in ('holder', 'scope', 'path')}, 'heldBy': held_by, 'item': f'scope.{scope["scope"]}'}
        return {**{key: value for key, value in data.items() if key != 'from'}, 'source': {'name': scan['name'], 'timeRead': scan['timeRead'], 'scanList': [scan], 'heldBy': held_by}, 'scope': scope}

    def export_workbook(self, param, item, taken):
        from mig_order_workbook import workbook_bytes
        order, record = item['data'], item['record']
        file_name = file_name_check(param.get('fileName'))
        # the name of the order is its record's: a person may have named it since it was planned
        said = {**order, 'name': record.get('name') or order.get('name') or ''}
        data, row_count = workbook_bytes(said, record['id'], param.get('language') or 'en', param.get('pictureList'))
        count = (order.get('result') or {}).get('count') or {}
        return {'data': data, 'fileName': file_name or f'{(said["name"] or "migration-order").replace("/", "-")}.xlsx', 'paramUnloggedList': ['pictureList'],
                'summary': {'tableCount': count.get('table', 0), 'levelCount': count.get('level', 0), 'cycleCount': count.get('cycle', 0), 'rowCount': row_count}}
