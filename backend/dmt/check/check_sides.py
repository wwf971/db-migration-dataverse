"""The rows of an action that are not the same, side by side (doc/chk_impl_ui.md#side-by-side): the row of
the source at the left, the row or rows of the target it found at the right, and of the columns only those
in which something is wrong. The app draws it with the kit's PairedTables; the Migration check execution
tool answers the same from Rust (rust-common/check/src/sides.rs), key for key.

    shape_of_spec(spec)                 what the view needs of an action: its tables, how its rows are found
                                        (the columns of its key), its columns compared
    side_by_side(shape, row_list)       a page of rows (their outcomes, as an execution keeps them) as groups

What it answers:

    { by: guid | key | expression,
      source, target: { table, tableName },
      keyList: [{ id, source, target, sourceName, targetName }],       the columns a row is looked for with
      columnList: [{ id, source, target, sourceName, targetName, count }],   the columns compared in which
                                        a row of the page has something wrong, the most often first
      groupList: [{ id, outcome, reason?, cause?, targetCount?,
                    source: { id, keyBy, cellBy, isGone? },
                    targetList: [{ id, keyBy, cellBy, outcome?, reason?, cause?, isFilteredTarget? }] }] }

    a cell: { state, value?, after?, part?, why?, as?, step?, table? }
      state   value      a value as the row holds it (a key; a column of an ambiguous row, held against
                         the rows it found)
              same       the same as the other side (a key a row was found by; a column a row found is
                         the same in): value, when the run kept it (the outcome's same: a run made
                         before kept none), null when the column is empty
              differ     not the same as the other side: value, and after (the value after its steps,
                         whenever it had steps: null when it became empty)
              refused    a step refused the value (step), so the row was not judged
              not-found  the record a lookup refers to is not there (value: its id, table)
              empty      a column of the key is empty, so the row was not looked for

A group is a source row: different (one row of the target beside it), missing (none), ambiguous (each of
the first rows it found, judged against it: candidateList; their number targetCount), failed (why, on the
cell it concerns; the row of the target beside it when it had one). Every word is the app's.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from dmt.logic import logic_leaf_list

PROBLEM_OUTCOME_LIST = ('different', 'missing', 'ambiguous', 'failed')


def _name_of(spec: dict, side: str, logical: str) -> str:
    """the display name of a column of one side, as the columns compared say it; else its logical name"""
    for column in spec.get('columnList') or []:
        if column.get(side) == logical and column.get(f'{side}Name'):
            return column[f'{side}Name']
    return logical


def shape_of_spec(spec: dict) -> dict:
    """what the view needs of an action, from its spec (doc/chk_impl_action.md#the-spec), or from its receipt
    (#the-receipt: its columns without their display names)"""
    identify = spec.get('identify') or {}
    by = identify.get('by') or 'guid'
    if by == 'key':
        pair_list = identify.get('columnList') or []
    elif by == 'expression':
        pair_list = logic_leaf_list(identify.get('expression'))
    else:
        pair_list = []
    key_list: List[dict] = []
    for pair in pair_list:
        if by == 'expression' and any(one['source'] == pair['source'] for one in key_list):
            continue
        key_list.append({'source': pair['source'], 'target': pair['target'],
                         'sourceName': pair.get('sourceName') or _name_of(spec, 'source', pair['source']), 'targetName': pair.get('targetName') or _name_of(spec, 'target', pair['target'])})
    def side_of(side: str) -> dict:
        said = spec.get(side) or {}
        table = said.get('table')
        if isinstance(table, dict):
            return {'table': table.get('logical') or '', 'tableName': table.get('name') or ''}
        return {'table': table or '', 'tableName': said.get('tableName') or table or ''}
    return {'by': by, 'source': side_of('source'), 'target': side_of('target'), 'keyList': key_list,
            'columnList': [{'id': column['id'], 'source': column.get('source') or '', 'target': column.get('target') or '',
                            'sourceName': column.get('sourceName') or column.get('source') or '', 'targetName': column.get('targetName') or column.get('target') or ''}
                           for column in spec.get('columnList') or [] if column.get('judge') != 'ignore']}


def _cell(state: str, **more) -> dict:
    return {'state': state, **{key: value for key, value in more.items() if value is not None}}


class _Builder:
    def __init__(self, shape: dict):
        self.shape = shape
        self.key_list = [{'id': f'k{index}', **key} for index, key in enumerate(shape.get('keyList') or [])]
        self.column_list = [dict(column) for column in shape.get('columnList') or []]
        self.count: Dict[str, int] = {}

    # ---------- which column a name is

    def column_id(self, name: str) -> str:
        """the column compared a name of an outcome is (the target's logical name, else the source's); one
        the action does not say (an older outcome) becomes a column of its own"""
        for column in self.column_list:
            if (column.get('target') or column.get('source')) == name:
                return column['id']
        for column in self.column_list:
            if column.get('source') == name:
                return column['id']
        column = {'id': f'x{len(self.column_list)}', 'source': name, 'target': name, 'sourceName': name, 'targetName': name}
        self.column_list.append(column)
        return column['id']

    def same_by(self, said: dict) -> Dict[str, dict]:
        """what a row judged kept of the columns it found the same (its same), by the column compared: a name
        the action does not say is left out (never a column of its own: nothing is wrong in it)"""
        out: Dict[str, dict] = {}
        for one in said.get('same') or []:
            name = one.get('column') or ''
            cid = one['rule'] if one.get('rule') and any(column['id'] == one['rule'] for column in self.column_list) else next(
                (column['id'] for column in self.column_list if (column.get('target') or column.get('source')) == name), None)
            if cid:
                out[cid] = one
        return out

    @staticmethod
    def same_cell(kept: Optional[dict], side: str) -> dict:
        """a cell the same as the other side, with its value when the run kept it (empty: null, said so)"""
        if kept is None:
            return _cell('same')
        return {'state': 'same', 'value': kept.get(side), **({'part': kept['part']} if kept.get('part') else {})}

    def key_id(self, source: str) -> Optional[str]:
        return next((key['id'] for key in self.key_list if key['source'] == source), None)

    # ---------- the cells of a row

    def key_cell_by(self, row: dict) -> Dict[str, dict]:
        """the keys of a source row: the values it was looked for with"""
        said = row.get('keyValue') or {}
        return {key['id']: _cell('value', value=said.get(key['source'])) for key in self.key_list if key['source'] in said}

    def key_same_by(self) -> Dict[str, dict]:
        return {key['id']: _cell('same') for key in self.key_list}

    def diff_cell(self, cell_by_source: dict, cell_by_target: dict, one: dict, source_state: str = 'differ') -> str:
        cid = one['rule'] if one.get('rule') and any(column['id'] == one['rule'] for column in self.column_list) else self.column_id(one.get('column') or '')
        cell_by_source[cid] = _cell(source_state, value=one.get('source'), part=one.get('part'))
        cell_by_target[cid] = _cell('differ', value=one.get('target'), part=one.get('part'))
        # what a value became after its steps, said whenever it had steps (empty is something it became)
        if 'expected' in one:
            cell_by_source[cid]['after'] = one['expected']
        if 'actual' in one:
            cell_by_target[cid]['after'] = one['actual']
        # of a column compared through steps: the kind of the difference, and what the two values were read as
        for cell in (cell_by_source[cid], cell_by_target[cid]):
            cell.update({key: one[key] for key in ('why', 'as') if one.get(key)})
        return cid

    def not_judged_cell(self, said: dict, source_key: dict, source_cell: dict, target_cell: dict) -> Optional[str]:
        """the cell a row not judged concerns, marked with why; answers the column compared it is in"""
        cause = said.get('cause')
        if cause == 'key-not-made':
            kid = self.key_id(said.get('column') or '')
            if kid:
                source_key[kid] = _cell('refused', value=said.get('value'), step=said.get('step'))
            return None
        if cause == 'key-empty':
            for column in said.get('columnList') or []:
                kid = self.key_id(column)
                if kid:
                    source_key[kid] = _cell('empty')
            return None
        if cause in ('step-refused', 'record-not-found'):
            cid = self.column_id(said.get('column') or '')
            cell = _cell('refused', value=said.get('value'), step=said.get('step')) if cause == 'step-refused' else _cell('not-found', value=said.get('record'), table=said.get('table'))
            (target_cell if said.get('side') == 'target' else source_cell)[cid] = cell
            return cid
        return None

    # ---------- a group

    def group_of(self, row: dict) -> Optional[dict]:
        outcome = row.get('outcome')
        if outcome not in PROBLEM_OUTCOME_LIST:
            return None
        source = {'id': row.get('id'), 'keyBy': self.key_cell_by(row), 'cellBy': {}}
        group: Dict[str, Any] = {'id': row.get('id'), 'outcome': outcome, 'source': source, 'targetList': []}
        marked: List[str] = []
        if outcome == 'different':
            target = {'id': row.get('targetId') or row.get('id'), 'keyBy': self.key_same_by(), 'cellBy': {}, 'sameBy': self.same_by(row)}
            for one in row.get('diff') or []:
                marked.append(self.diff_cell(source['cellBy'], target['cellBy'], one))
            group['targetList'].append(target)
        elif outcome == 'ambiguous':
            group['targetCount'] = row.get('targetCount') or len(row.get('targetIdList') or [])
            candidate_list = row.get('candidateList')
            if candidate_list is None:
                candidate_list = [{'targetId': tid} for tid in row.get('targetIdList') or []]
            for one in candidate_list:
                target = {'id': one.get('targetId'), 'keyBy': self.key_same_by(), 'cellBy': {}, 'sameBy': self.same_by(one)}
                for key in ('outcome', 'reason', 'cause'):
                    if one.get(key):
                        target[key] = one[key]
                if one.get('isFilteredTarget'):
                    target['isFilteredTarget'] = True
                for diff in one.get('diff') or []:
                    marked.append(self.diff_cell(source['cellBy'], target['cellBy'], diff, 'value'))
                if one.get('outcome') == 'failed':
                    found = self.not_judged_cell(one, {}, {}, target['cellBy'])
                    if found:
                        marked.append(found)
                group['targetList'].append(target)
        elif outcome == 'failed':
            for key in ('reason', 'cause'):
                if row.get(key):
                    group[key] = row[key]
            if row.get('cause') == 'row-gone':
                source['isGone'] = True
            target = {'id': row.get('targetId'), 'keyBy': self.key_same_by(), 'cellBy': {}} if row.get('targetId') else None
            found = self.not_judged_cell(row, source['keyBy'], source['cellBy'], target['cellBy'] if target else {})
            if found:
                marked.append(found)
            if target:
                group['targetList'].append(target)
        for cid in dict.fromkeys(marked):
            self.count[cid] = self.count.get(cid, 0) + 1
        return group

    def build(self, row_list: List[dict]) -> dict:
        group_list = [group for group in (self.group_of(row) for row in row_list) if group]
        order = {column['id']: index for index, column in enumerate(self.column_list)}
        shown = sorted((column for column in self.column_list if self.count.get(column['id'])), key=lambda column: (-self.count[column['id']], order[column['id']]))
        # what is known the same: a column shown that a row found (judged whole) does not differ in, on both
        # sides; of an ambiguous row, on each row it found that was judged, and at the left a column none of
        # them differs in
        shown_id = [column['id'] for column in shown]
        # with what each holds there, when the run kept it (sameBy, taken off once it is said)
        for group in group_list:
            if group['outcome'] == 'different':
                target = group['targetList'][0]
                for cid in shown_id:
                    if cid not in group['source']['cellBy']:
                        kept = target['sameBy'].get(cid)
                        group['source']['cellBy'][cid] = self.same_cell(kept, 'source')
                        target['cellBy'][cid] = self.same_cell(kept, 'target')
            elif group['outcome'] == 'ambiguous':
                judged = [target for target in group['targetList'] if target.get('outcome') in ('same', 'different')]
                for cid in shown_id:
                    if judged and cid not in group['source']['cellBy']:
                        group['source']['cellBy'][cid] = self.same_cell(next((target['sameBy'][cid] for target in judged if cid in target['sameBy']), None), 'source')
                    for target in judged:
                        target['cellBy'].setdefault(cid, self.same_cell(target['sameBy'].get(cid), 'target'))
            for target in group['targetList']:
                target.pop('sameBy', None)
        return {'by': self.shape.get('by') or 'guid', 'source': self.shape.get('source') or {}, 'target': self.shape.get('target') or {},
                'keyList': self.key_list, 'columnList': [{**column, 'count': self.count[column['id']]} for column in shown], 'groupList': group_list}


def side_by_side(shape: dict, row_list: List[dict]) -> dict:
    """a page of the rows of an action, side by side: a group a row that is not the same"""
    return _Builder(shape).build(row_list)
