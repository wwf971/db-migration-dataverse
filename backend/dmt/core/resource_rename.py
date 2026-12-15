"""A resource given another name (doc/dmt_impl_project.md#renaming): one way for every kind, by its
path. A name is for people: the id of a resource and its path never change, so nothing naming it has
to follow."""
from __future__ import annotations

from dmt.core.error import invalid, not_found
from dmt.core.project import Project


def resource_rename(project: Project, path: str, name: str) -> dict:
    """answers { path, name }"""
    name = str(name or '').strip()
    if not name:
        raise invalid('a name is not empty')
    part = [one for one in str(path or '').split('/') if one]
    kind = part[0] if part else ''
    from dmt.kind.kind_graph import kind_path_parse
    from dmt.plugins.plugin_core import host_of_path
    if kind_path_parse(path):
        # an item of a plugin of the framework: its record's name (dmt/kind/kind_graph.py)
        from dmt.kind.kind_graph import kind_rename
        kind_rename(project, path, name)
    elif host_of_path(path) and len(part) > 2:
        # a thing of a plugin, or an instance of one: the plugin's to rename (dmt/plugins/plugin_graph.py)
        from dmt.plugins.plugin_graph import plugin_rename
        plugin_rename(project, path, name)
    elif len(part) == 2 and kind in ('connection', 'database', 'pool'):
        from dmt.core.resource import ConnectionStore, DatabaseStore, PoolStore
        store = {'connection': ConnectionStore, 'database': DatabaseStore, 'pool': PoolStore}[kind](project)
        store.update(part[1], {'name': name})
        if kind == 'database':
            from dmt.schema.database_object import DatabaseObject
            DatabaseObject(project, part[1]).rename(name)
    elif len(part) == 4 and kind == 'database' and part[2] == 'canvas':
        from dmt.schema.database_object import DatabaseObject
        DatabaseObject(project, part[1]).canvas_update(part[3], {'name': name})
    elif len(part) == 4 and kind == 'database' and part[2] == 'scope':
        from dmt.scope.scope_store import scope_update
        scope_update(project, part[1], part[3], {'name': name})
    elif len(part) == 5 and kind == 'check' and part[1] == 'plan' and part[3] == 'scope':
        from dmt.scope.scope_store import scope_update
        scope_update(project, part[2], part[4], {'name': name})
    elif len(part) == 4 and kind == 'mig-plan' and part[2] == 'scope':
        from dmt.scope.scope_store import scope_update
        scope_update(project, part[1], part[3], {'name': name})
    elif len(part) == 4 and kind == 'mig-plan' and part[2] == 'table':
        # a table of a plan's own: the name its latest version says (the versions before keep theirs)
        from dmt.mig.mig_plan import plan_table_set
        plan_table_set(project, part[1], part[3], {'name': name})
    elif len(part) == 2 and kind == 'mig-plan':
        from dmt.mig.mig_plan import plan_update
        plan_update(project, part[1], {'name': name})
    elif len(part) == 2 and kind == 'mig-exec':
        from dmt.mig.mig_exec import exec_update
        exec_update(project, part[1], {'name': name})
    elif len(part) == 2 and kind == 'diagram':
        from dmt.mig.diagram import diagram_update
        diagram_update(project, part[1], {'name': name})
    elif len(part) == 3 and kind == 'sql2fetchxml' and part[1] in ('query', 'group', 'tsql'):
        from dmt.sql2fetchxml.tsql_store import TsqlStore
        store = TsqlStore(project)
        if part[1] == 'query':
            store.query_update(part[2], {'name': name})
        elif part[1] == 'tsql':
            store.tsql_update(part[2], {'name': name})
        else:
            store.group_update(part[2], {'name': name})
    elif len(part) == 3 and kind == 'check' and part[1] in ('plan', 'exec'):
        if part[1] == 'plan':
            from dmt.check.check_plan import plan_update
            plan_update(project, part[2], {'name': name})
        else:
            from dmt.check.check_exec import exec_update
            exec_update(project, part[2], {'name': name})
    elif len(part) == 5 and kind == 'check' and part[1] == 'plan' and part[3] == 'table':
        # a table of a plan's own: the name its latest version says (the versions before keep theirs)
        from dmt.check.check_plan import plan_table_set
        plan_table_set(project, part[2], part[4], {'name': name})
    elif len(part) == 5 and kind == 'check-input' and part[1] == 'versioned-plan' and part[3] == 'action':
        # an action a versioned plan holds: its name in the latest version of the plan
        from dmt.check_input.input_store import InputStore
        store = InputStore(project)
        plan = store.versioned.latest(part[2])
        action = next((one for one in plan.get('actionList') or [] if one['id'] == part[4]), None)
        if not action:
            raise not_found(f'the plan holds no action {part[4]} in its latest version')
        action['name'] = name
        store.versioned.write_latest(part[2], plan)
    elif len(part) == 3 and kind == 'check-input':
        # a resource of the input tool: its name in its file, and where the others name it
        from dmt.check_input.input_format import name_shown
        from dmt.check_input.input_store import InputStore
        store = InputStore(project)
        store.name_follow(part[1], part[2], name_shown(store.update(part[1], part[2], {'name': name})))
    elif kind == 'api':
        raise invalid('an API system is built in: it keeps its name')
    else:
        raise invalid(f'nothing at {path} can be renamed')
    return {'path': '/' + '/'.join(part), 'name': name}
