"""The migration order of tables (../README.md): in which order tables can be migrated, told from what was read of
them and nothing else.

A row holding a lookup can only be written once the row it refers to exists. So a table comes after
every table its columns look up, and the tables are ordered by those lookups:

    edge      table A -> table B   a column of A looks up rows of B: B comes first. The id columns of
                                   the table of an N:N relationship look up the two tables it joins.
                                   A lookup the platform writes itself (who made a row, who changed it,
                                   what follows its owner: SYSTEM_COLUMN_REASON) orders nothing: a
                                   migration does not write it
    group     the tables that can reach each other along edges (a strongly connected component):
              one table alone, nearly always. A group of several is a cycle: none of them can come
              first with every lookup written, so some lookups are deferred (written in a second
              pass, once the rows of the whole group exist)
    self      a column looking up rows of its own table (a parent of the same table): an edge from
              the table to itself. It orders nothing between tables, and is deferred the same way
    level     the groups with nothing left to wait for stand at level 0; a group stands one level
              past the farthest group it waits for. The groups of one level are independent of each
              other: migrated in any order, or side by side

table_order_compute is pure: a schema in the neutral form (dmt/schema/snapshot_format.py) in, the order out.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from dmt.schema.snapshot_format import LOOKUP_TYPE_SET, SYSTEM_COLUMN_REASON



def _edge_list_of(table_list: List[dict], many_to_many_list: List[dict]) -> Tuple[Dict[Tuple[str, str], List[dict]], Dict[str, dict]]:
    """the lookups between the tables given, by (table, table looked up), each with its columns; and
    the tables looked up that are not among them, by logical name"""
    table_set = {table['logical'] for table in table_list}
    edge_by: Dict[Tuple[str, str], List[dict]] = {}
    external: Dict[str, dict] = {}

    def add(source: str, target: str, column: dict) -> None:
        if target in table_set:
            edge_by.setdefault((source, target), []).append(column)
        else:
            one = external.setdefault(target, {'logical': target, 'byList': [], 'columnList': []})
            if source not in one['byList']:
                one['byList'].append(source)
            # which columns look it up, so what is written of the order (an Excel) says it column by column
            one['columnList'].append({'table': source, **column})
    relation_by_intersect = {rel.get('intersect'): rel for rel in many_to_many_list or []}
    for table in table_list:
        for column in table.get('columnList') or []:
            # a lookup the platform writes itself is not written by a migration: it orders nothing
            if column.get('type') not in LOOKUP_TYPE_SET or column['logical'] in SYSTEM_COLUMN_REASON:
                continue
            for target in column.get('targetList') or []:
                add(table['logical'], target, {'logical': column['logical'], 'name': column.get('name') or '', 'isRequired': bool(column.get('isRequired'))})
        # the table of an N:N relationship holds two ids, not lookups: it refers to the two tables it joins
        rel = relation_by_intersect.get(table['logical'])
        if rel:
            for target, column in ((rel.get('table1'), rel.get('column1')), (rel.get('table2'), rel.get('column2'))):
                if target:
                    add(table['logical'], target, {'logical': column or '', 'name': '', 'isRequired': True, 'isManyToMany': True})
    return edge_by, external


def _component_list(node_list: List[str], next_by: Dict[str, List[str]]) -> List[List[str]]:
    """the strongly connected components of a graph (Tarjan, without recursion: a database has
    thousands of tables), each a list of nodes; a component comes out after every component it reaches"""
    index_of: Dict[str, int] = {}
    low: Dict[str, int] = {}
    on_stack: set = set()
    stack: List[str] = []
    out: List[List[str]] = []
    counter = 0
    for root in node_list:
        if root in index_of:
            continue
        work = [(root, 0)]
        while work:
            node, at = work.pop()
            if at == 0:
                index_of[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            following = next_by.get(node, [])
            descended = False
            while at < len(following):
                other = following[at]
                at += 1
                if other not in index_of:
                    work.append((node, at))
                    work.append((other, 0))
                    descended = True
                    break
                if other in on_stack:
                    low[node] = min(low[node], index_of[other])
            if descended:
                continue
            if low[node] == index_of[node]:
                component = []
                while True:
                    top = stack.pop()
                    on_stack.discard(top)
                    component.append(top)
                    if top == node:
                        break
                out.append(component)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
    return out


def _cycle_order(member_list: List[str], edge_by: Dict[Tuple[str, str], List[dict]]) -> Tuple[List[str], List[Tuple[str, str]]]:
    """The tables of a cycle in an order they can be written in, and the lookups deferred for it.
    Taken one by one: the table with the fewest required lookups to tables not yet placed (then the
    fewest lookups at all, then its name); its lookups to tables placed after it are deferred. So a
    lookup that may be empty is deferred rather than one that must be filled"""
    member_set = set(member_list)
    placed: List[str] = []
    placed_set: set = set()
    deferred: List[Tuple[str, str]] = []
    rest = sorted(member_list)
    while rest:
        def cost(table: str) -> tuple:
            waiting = [(table, other) for other in member_set if other != table and other not in placed_set and (table, other) in edge_by]
            required = sum(1 for key in waiting if any(column.get('isRequired') for column in edge_by[key]))
            return (required, len(waiting), table)
        chosen = min(rest, key=cost)
        for other in sorted(member_set):
            if other != chosen and other not in placed_set and (chosen, other) in edge_by:
                deferred.append((chosen, other))
        placed.append(chosen)
        placed_set.add(chosen)
        rest.remove(chosen)
    return placed, deferred


def table_order_compute(schema: dict, logical_list: Optional[Iterable[str]] = None) -> dict:
    """The order the tables of a schema can be migrated in (the module's docstring):

        { tableList: [{ logical, name, order, group, level, isSelf, isInCycle, lookupCount, lookedUpCount }],   in the order
          groupList: [{ id, index, level, tableList: [logical], isCycle, isSelf, deferList: [{ table, column, columnName, target, isRequired }] }],
          levelList: [{ level, groupList: [id], tableCount }],
          edgeList:  [{ source, target, columnList: [{ logical, name, isRequired }], isSelf, isInGroup, isDeferred }],
          externalList: [{ logical, byList, columnList: [{ table, logical, name, isRequired }] }],     tables looked up that are not among those ordered, and the columns looking each up
          count: { table, group, level, cycle, cycleTable, self, edge, deferred, external },
          isOrdered }      no cycle: a plain order of tables (self lookups apart)

    logical_list: the tables to order (a scope); without it every table of the schema. A lookup to a
    table left out orders nothing: that table is taken to be there already."""
    wanted = set(logical_list) if logical_list is not None else None
    table_list = [table for table in schema.get('tableList') or [] if wanted is None or table['logical'] in wanted]
    table_by = {table['logical']: table for table in table_list}
    edge_by, external = _edge_list_of(table_list, schema.get('relationshipManyToManyList') or [])
    node_list = sorted(table_by)
    next_by: Dict[str, List[str]] = {logical: [] for logical in node_list}
    for (source, target) in sorted(edge_by):
        if source != target:
            next_by[source].append(target)
    component_list = _component_list(node_list, next_by)
    group_of: Dict[str, int] = {}
    for number, component in enumerate(component_list):
        for logical in component:
            group_of[logical] = number
    # the level of a group: one past the farthest group it waits for (the components come out
    # dependencies first, so each level is known when it is asked)
    level_of: List[int] = []
    for number, component in enumerate(component_list):
        waited = {group_of[target] for logical in component for target in next_by[logical] if group_of[target] != number}
        level_of.append(max((level_of[other] for other in waited), default=-1) + 1)
    order = sorted(range(len(component_list)), key=lambda number: (level_of[number], min(component_list[number])))
    group_list: List[dict] = []
    deferred_set: set = set()
    table_out: List[dict] = []
    for index, number in enumerate(order):
        member_list = component_list[number]
        is_cycle = len(member_list) > 1
        placed, deferred = _cycle_order(member_list, edge_by) if is_cycle else (list(member_list), [])
        defer_key_list = [*deferred, *[(logical, logical) for logical in placed if (logical, logical) in edge_by]]
        deferred_set.update(defer_key_list)
        group_id = f'g{index + 1}'
        group_list.append({'id': group_id, 'index': index, 'level': level_of[number], 'tableList': placed, 'isCycle': is_cycle,
                           'isSelf': any((logical, logical) in edge_by for logical in placed),
                           'deferList': [{'table': source, 'column': column['logical'], 'columnName': column.get('name') or '', 'target': target, 'isRequired': bool(column.get('isRequired'))}
                                         for source, target in defer_key_list for column in edge_by[(source, target)]]})
        for logical in placed:
            table = table_by[logical]
            table_out.append({'logical': logical, 'name': table.get('name') or '', 'order': len(table_out) + 1, 'group': group_id, 'level': level_of[number],
                              'isSelf': (logical, logical) in edge_by, 'isInCycle': is_cycle, 'isIntersect': bool(table.get('isIntersect')),
                              'lookupCount': sum(1 for (source, target) in edge_by if source == logical and target != logical),
                              'lookedUpCount': sum(1 for (source, target) in edge_by if target == logical and source != logical)})
    group_id_of = {one['logical']: one['group'] for one in table_out}
    edge_list = [{'source': source, 'target': target, 'columnList': column_list, 'isSelf': source == target,
                  'isInGroup': group_id_of[source] == group_id_of[target], 'isDeferred': (source, target) in deferred_set}
                 for (source, target), column_list in sorted(edge_by.items())]
    level_count = max(level_of, default=-1) + 1
    level_list = [{'level': level, 'groupList': [one['id'] for one in group_list if one['level'] == level], 'tableCount': sum(len(one['tableList']) for one in group_list if one['level'] == level)}
                  for level in range(level_count)]
    cycle_list = [one for one in group_list if one['isCycle']]
    return {'tableList': table_out, 'groupList': group_list, 'levelList': level_list, 'edgeList': edge_list,
            'externalList': sorted(external.values(), key=lambda one: one['logical']),
            'count': {'table': len(table_out), 'group': len(group_list), 'level': level_count, 'cycle': len(cycle_list), 'cycleTable': sum(len(one['tableList']) for one in cycle_list),
                      'self': sum(1 for one in table_out if one['isSelf']), 'edge': len(edge_list), 'deferred': sum(len(one['deferList']) for one in group_list), 'external': len(external)},
            'isOrdered': not cycle_list}
