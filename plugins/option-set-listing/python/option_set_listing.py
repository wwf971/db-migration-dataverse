"""Option set listing (../README.md): an option set scan result written as an Excel workbook, a special export of an
item a database holds, or of one loaded here from a file. The plugin makes no item of its own.

A plugin of the framework (doc/dmt_core_resource.md#a-plugin): it is handed what it writes of (the scan result, an
option set scope to narrow by) and never reads a store of another resource.

    option_set_workbook.py    the workbook itself: a function of option sets
"""
from dmt.core.error import invalid
from dmt.kind.kind_resource import PluginResource
from dmt.scope.scope_set import choice_list_scoped
from dmt.util.export_file import file_name_check

SCAN_DEFAULT = {'scope': 'global', 'columns': False}


class Resource(PluginResource):
    def export_workbook(self, param, item, taken):
        from option_set_workbook import KINDS_OF_SCOPE, USAGE_COLUMNS, parameters_checked, workbook_bytes
        scan_result, record = item['data'], item['record']
        file_name = file_name_check(param.get('fileName'))
        scan = {**SCAN_DEFAULT, **(scan_result.get('scan') or {})}
        # the rows asked for; when none is said, those the scan result holds
        kinds = KINDS_OF_SCOPE[scan['scope']] if param.get('kinds') is None else param['kinds']
        language = param.get('language') or 'en'
        columns, kinds = parameters_checked(language, param.get('columns'), kinds)
        if any(kind not in KINDS_OF_SCOPE[scan['scope']] for kind in kinds):
            raise invalid('This scan result holds global option sets only: choose one read with the local ones, or scan the option sets again with them')
        if any(key in columns for key in USAGE_COLUMNS) and not scan['columns']:
            raise invalid('This scan result did not record the table columns using each set: choose one that did, or scan the option sets again with their columns')
        # a list scanned before local sets could be scanned held global ones only, unmarked
        choice_list = [{**one, 'isGlobal': one.get('isGlobal', True)} for one in scan_result.get('itemList') or []]
        scope_said = None
        if taken.get('scope'):
            scoped = choice_list_scoped(choice_list, taken['scope']['data'], param.get('groupList'))
            error = next((one for one in scoped['problemList'] if one['level'] == 'error'), None)
            if error:
                raise invalid(error['message'])
            choice_list, scope_said = scoped['choiceList'], scoped['said']
        elif param.get('groupList'):
            raise invalid('groups are of a scope: none was given')
        held_by = item['ref']['resource']
        provenance = f'heldBy={held_by.get("kind")}:{held_by.get("id")}; item={item["ref"]["item"]}; read={scan_result.get("time")}'
        data, count, rows = workbook_bytes(choice_list, language, columns, kinds, provenance, bool(param.get('excludeBoolean')))
        return {'data': data, 'fileName': file_name or f'option-sets-{(held_by.get("name") or record.get("name") or "scan").replace("/", "-")}.xlsx',
                'summary': {'optionSetCount': count, 'rowCount': rows, 'scan': scan, 'timeRead': scan_result.get('time'), 'language': language, **({'choiceScope': scope_said} if scope_said else {})}}
