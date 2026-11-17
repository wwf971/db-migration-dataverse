"""The plan of a T-SQL SELECT statement: the FetchXML queries that read its rows from Dataverse, and
the steps computed on what they answer (doc/s2f_impl_tsql2csharp.md#the-plan).

One FetchXML query says a table, the tables joined to it by a key, and tests of their columns
against values. Everything else a statement says (CASE, text and date functions, a pivot, a join of
two results, GROUP BY of something computed) is computed after reading. So a statement becomes:

    reads   each a FetchXML query, folded as far as FetchXML goes; a read may take the keys of the
            rows an earlier step answered (only the rows a join needs are read)
    steps   in the order they run: read, filter, join, exists, split, window, group, pivot, select, distinct, order, top, output

    plan_build(...) -> { parameterList, readList, stepList, columnList, nameColumnList }

The plan is data: what writes a program from it (tsql_csharp.py) decides nothing about the query.
What has no rule is a problem at its place (error: there is no plan), never a guess.

Start reading at Planner.block.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Dict, List, Optional, Sequence

from dmt.sql2fetchxml.sql_parse import COMPARE_OP, SqlError, sql_parse_expr
from dmt.sql2fetchxml.sql_translate import ACTIVITY_TABLE_SET, TAG_NOT_CRITICAL, FetchBuilder, ProblemList, Stop, TableLookup, xml_text
from dmt.sql2fetchxml.tsql_function import (AGGREGATE, DATE_FUNCTION, DATE_PART, DATE_PART_FIXED, DATE_STYLE, DATE_STYLE_SORTABLE, FUNCTION, NOW_FUNCTION, TYPE_OTHER,
                                            TYPE_TEXT)
from dmt.sql2fetchxml.tsql_batch import input_key, undeclared_text
# the views of the database that hold metadata: the API has them as metadata, not as rows
VIEW_ENTITY = {'entityview', 'entitylogicalview'}
VIEW_LABEL = {'stringmap', 'stringmapbase', 'filteredstringmap'}
VIEW_METADATA_OTHER = {'attributeview', 'attributelogicalview', 'localizedlabelview', 'optionsetview', 'attributepicklistvalueview', 'relationshipview', 'entityrelationshipview',
                       'entitykeyview'}
# columns that end in "name" and are columns of their own, not the label of another column
NAME_COLUMN_OWN = {'name', 'fullname', 'firstname', 'lastname', 'middlename', 'nickname', 'surname', 'domainname', 'logicalname', 'schemaname', 'uniquename', 'displayname',
                   'filename', 'username', 'companyname', 'yomifullname', 'yomifirstname', 'yomilastname', 'yomimiddlename', 'yominame'}
LABEL_SUFFIX = '@label'
LINK_ENTITY_MAX = 10
OPTION_DEFAULT = {'isKeyedRead': True, 'isLinkMany': False, 'linkEntityMax': LINK_ENTITY_MAX, 'nameColumn': {}, 'inputList': []}
# the window functions that number the rows of a partition in the order OVER names
WINDOW_NUMBER = {'row_number', 'rank', 'dense_rank'}
DATE_TEXT = re.compile(r'^\s*\d{4}[-/.]?\d{1,2}[-/.]?\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?)?\s*$')


def plan_build(sql: str, select: dict, problem: ProblemList, comment_list: Optional[list] = None, variable_by_name: Optional[dict] = None, text_original: str = '',
               option: Optional[dict] = None, lookup: Optional[TableLookup] = None) -> Optional[dict]:
    """the plan of a statement read widely (sql_parse_wide), None when a part of it has no rule: the
    problems say which, each at its place in sql"""
    planner = Planner(sql, select, problem, comment_list or [], variable_by_name or {}, text_original, {**OPTION_DEFAULT, **(option or {})}, lookup or TableLookup())
    try:
        planner.plan()
    except SqlError as error:
        problem.add('error', error.text, error.offset, error.length, error.kind)
        return None
    except Stop:
        return None
    finally:
        planner.guess_flush()
    return None if problem.is_error else planner.result()


class Source:
    """a table of a SELECT: a table of Dataverse (entity), the rows of another SELECT (sub: a common
    table expression, a query in FROM, a PIVOT), the parts of a text (split: APPLY STRING_SPLIT), or
    a view of the database holding metadata, which is written away (meta-entity: EntityView;
    meta-label: StringMap)"""

    def __init__(self, node: dict, join: Optional[dict]):
        self.node = node
        self.join = join
        self.alias = node['alias'] or node['name']
        self.key = self.alias.lower()
        # what its ON says, AND taken apart; without the tests an inner join makes of the tables before it, which are tests of WHERE (Planner.on_where_list)
        self.on_list: List[dict] = conjunct_list(join['on']) if join else []
        self.kind = ''
        self.table = ''                       # entity: its logical name
        self.label = ''                       # what a comment beside it calls it
        self.sub_select: Optional[dict] = None
        self.cte: Optional[dict] = None
        self.pivot: Optional[dict] = None     # sub: table PIVOT ( ... ), the rows of the table turned
        # a table joined inside a query in FROM that was read as its table (Planner.select_merge): no
        # column of it is named outside that query
        self.is_merged = bool(node.get('isMerged'))
        # the table a query in FROM was read as: the columns that query names besides its own, each
        # what it is computed from ( SELECT u.name AS owner, t.* FROM t JOIN u ... ): { name: expression }
        self.column_by_name: Dict[str, dict] = node.get('columnByName') or {}
        self.raw = ''                         # entity: the name of the table as the statement writes it, in small letters
        # sub answering * (a query in FROM): the columns the SELECT around it names of it, which its * stands for
        self.star_use: Optional[List[str]] = None
        # sub: the columns whose label the SELECT around it asks for (a StringMap joined there): { name: { attribute, entity, node } }
        self.label_need: Dict[str, dict] = {}
        self.column_list: Optional[List[str]] = None   # sub: the names of its columns, in small letters
        self.prefix = f'{self.key}.'          # what stands before the name of its columns in a row
        self.read: Optional['ReadSpec'] = None
        self.parent: Optional['Source'] = None    # entity folded into a read as a link-entity: what it hangs under
        self.link_kind = ''
        self.meta: dict = {}
        self.attr: Dict[str, bool] = {}       # entity: the columns the steps use
        self.is_no_lock = False

    @property
    def is_inner_path(self) -> bool:
        """the first table of its read, or joined to it by inner joins all the way up"""
        source = self
        while source.parent is not None:
            if source.link_kind != 'inner':
                return False
            source = source.parent
        return True


class ReadSpec:
    """one FetchXML query: a table, the tables linked to it, what is tested there"""

    def __init__(self, index: int, root: Source):
        self.index = index
        self.id = f'read{index}'
        self.root = root
        self.source_list: List[Source] = [root]
        self.link_list: List[dict] = []       # [{ source, kind, pair: (own, parent column), condList }]
        self.where_list: List[dict] = []      # tests said by the query itself
        self.pre_list: List[dict] = []        # tests that only narrow what is read: the step after tests exactly
        self.param_list: List[dict] = []      # [{ name, expr, sqlText }]: the values of the tests, computed when the program runs
        self.key: Optional[dict] = None       # { attribute, fromVar, fromExpr, fromStep }: read only the rows of these keys
        self.is_paging_cookie = True
        # a table read once for several joins of it (Planner.share_by_key): [{ source, condList }], what
        # each join tests of the table. Its rows name their columns without an alias; each join names them
        self.member_list: Optional[List[dict]] = None
        self.step: Optional[dict] = None
        self.fetch_xml = ''
        self.file = ''

    @property
    def alias(self) -> str:
        """what the columns of the first table are called in the rows read: alias.column"""
        return '' if self.member_list is not None else self.root.key

    @property
    def name(self) -> str:
        """what the read is called: by the alias of its table, or by the table when several joins share it"""
        return self.root.table if self.member_list is not None else self.root.key


class ReadBuilder(FetchBuilder):
    """the FetchXML of a read, written by the translation of sql2fetchxml from the part of the
    statement the plan folded. A value computed when the program runs stands as {name}"""

    def value_of(self, node: dict) -> str:
        if node['type'] == 'placeholder':
            return '{' + node['name'] + '}'
        return super().value_of(node)


class Scope:
    """the tables of one SELECT, and what a name written in it means"""

    def __init__(self, planner: 'Planner', select: dict):
        self.planner = planner
        self.select = select
        self.source_list: List[Source] = []
        self.by_key: Dict[str, Source] = {}
        # tests the tables written away leave behind (an inner join of StringMap keeps the rows that have a value)
        self.extra_list: List[dict] = []

    def add(self, source: Source) -> None:
        if source.key in self.by_key:
            raise self.planner.stop(f'two tables are called {source.alias}: give one of them another alias', source.node, 'sql')
        self.source_list.append(source)
        self.by_key[source.key] = source

    @property
    def row_list(self) -> List[Source]:
        """the tables that have rows: the metadata views are written away"""
        return [one for one in self.source_list if one.kind in ('entity', 'sub', 'split')]

    def source_of(self, column: dict) -> Source:
        planner = self.planner
        if column['table']:
            key = column['table'].lower()
            found = self.by_key.get(key) or next((one for one in self.source_list if one.kind == 'entity' and one.table == key), None)
            if not found:
                raise planner.stop(f'no table of this SELECT is called {column["table"]}', column, 'sql')
            return found
        row_list = [one for one in self.row_list if not one.is_merged]
        if len(row_list) == 1:
            return row_list[0]
        name = column['name'].lower()
        named_list = [one for one in row_list if name in one.column_by_name]
        if len(named_list) == 1:
            return named_list[0]
        owner_list = [one for one in row_list if name in planner.column_set_of(one)]
        if len(owner_list) == 1:
            return owner_list[0]
        if len(owner_list) > 1:
            raise planner.stop(f'{column["name"]} is a column of {", ".join(one.alias for one in owner_list)}: say which, as {owner_list[0].alias}.{column["name"]}', column, 'sql')
        # written with its table elsewhere in the statement: a column of that table
        seen_list = [one for one in row_list if one.kind == 'entity' and name in planner.column_seen.get(one.raw, ())]
        if len(seen_list) == 1 and len({one.raw for one in row_list if one.kind == 'entity'}) > 1:
            planner.warn(f'{column["name"]} is taken as a column of {seen_list[0].alias}: the statement names it of the table {seen_list[0].node["name"] if seen_list[0].raw == seen_list[0].node["name"].lower() else seen_list[0].raw} '
                         'elsewhere, and of no other table here', column, 'note')
            return seen_list[0]
        unknown_list = [one for one in row_list if one.kind == 'entity' and planner.column_set_known(one) is None]
        if not unknown_list:
            raise planner.stop(f'no table of this SELECT has a column {column["name"]}', column, 'sql')
        planner.guess_add(unknown_list[0], column)
        return unknown_list[0]


class Planner:
    def __init__(self, sql: str, select: dict, problem: ProblemList, comment_list: list, variable_by_name: dict, text_original: str, option: dict, lookup: TableLookup):
        self.sql = sql
        self.select = select
        self.problem = problem
        self.comment_list = sorted(comment_list)
        self.variable_by_name = variable_by_name
        self.text_original = text_original
        self.option = option
        self.lookup = lookup
        self.step_list: List[dict] = []
        self.read_list: List[ReadSpec] = []
        self.parameter_list: List[dict] = []
        self.parameter_by_key: Dict[str, dict] = {}
        self.cte_by_key: Dict[str, dict] = {}
        self.var_taken = set()
        self.name_column_list: List[dict] = []
        self.column_list: List[dict] = []
        # while the value a variable was given is read: what is said of it points at where the variable is named
        self.place_override: Optional[dict] = None
        # while the SELECT list of a block is read: the window functions (OVER) it names, each a column
        # computed by the step before it. None anywhere else: a window function stands nowhere else
        self.window_list: Optional[List[dict]] = None
        # the columns the statement names with their table (a.name), by table: what a column written
        # without its table is most likely of
        self.column_seen: Dict[str, set] = {}
        # the columns written without their table that were taken as columns of the first table whose columns are
        # not known: said once per table (guess_flush), [{ source, nodeList }]
        self.guess_list: List[dict] = []
        # the queries inside conditions (EXISTS, IN (SELECT ...)): each a column of the rows it is tested for,
        # computed by a step of its own (mark_step): [{ column, kind, node, scope, source, select, pairList, condList, value, step }]
        self.mark_list: List[dict] = []
        self.mark_by_node: Dict[int, dict] = {}

    # ---------- the plan: the part to read first
    def plan(self) -> None:
        for cte in self.select.get('cteList') or []:
            key = cte['name'].lower()
            if key in self.cte_by_key:
                raise self.stop(f'two common table expressions are called {cte["name"]}', cte, 'sql')
            self.cte_by_key[key] = {'node': cte, 'result': None, 'useCount': 0}
        for select in [*[cte['node']['select'] for cte in self.cte_by_key.values()], self.select]:
            self.column_seen_collect(select)
        self.cte_use_count(self.select)
        for cte in self.cte_by_key.values():
            self.cte_use_count(cte['node']['select'], cte)
        result = self.block(self.select, 'result', 0)
        for spec in self.mark_list:
            if spec['step'] is None:
                raise self.stop(f'{self.snippet(spec["node"])}: a query inside a condition has a rule in WHERE, in the ON of a join and in the SELECT list, and none where it stands here',
                                spec['node'])
        self.column_list = [{'name': one['name'], 'label': one['label']} for one in result['columnList']]
        count = len(self.column_list)
        self.step('output', 'Write the result', f'{count} column{"" if count == 1 else "s"}, as a CSV file', 'result', [result['step']], 0, self.select, {})

    def result(self) -> dict:
        for read in self.read_list:
            self.read_finish(read)
        return None if self.problem.is_error else {
            'parameterList': self.parameter_list, 'readList': self.read_list, 'stepList': self.step_list, 'columnList': self.column_list, 'nameColumnList': self.name_column_list}

    def block(self, select: dict, hint: str, lane: int, ask: Optional[dict] = None) -> dict:
        """one SELECT as steps, the last of which answers its rows:

            the first table      a read (the tables that fold into its FetchXML with it), or the rows of another SELECT
            WHERE                tests the read says itself; the others a filter, as early as their tables are there
            the other joins      each a read or another SELECT, joined to the rows so far
            OVER                 a window step: the rows numbered, before the SELECT list names the number
            GROUP BY, HAVING     a group step: one row per group
            the SELECT list      a select step (in a group step, its rows)
            DISTINCT, ORDER BY, TOP

        ask: what the SELECT around a query in FROM wants of it beyond what it names:
             { columnList: the columns its * stands for (None: a * has no rule here), labelByName: the
               columns whose label is asked for too }

        -> { step, var, columnList: [{ name, label }], lineage: { column: { read, attribute } } }
        """
        select = self.select_merge(select)
        scope = self.scope_build(select)
        self.star_use_set(scope, select, ask)
        first = scope.source_list[0]
        if first.kind == 'sub' and len(scope.row_list) == 1:
            # the only table of the SELECT: its columns keep their own names
            first.prefix = ''
        where_list = [*[self.resolve(scope, cond) for cond in conjunct_list(select['where'])], *scope.extra_list, *self.on_where_list(scope)]
        main: Optional[ReadSpec] = None
        if first.kind == 'entity':
            main = self.read_new(first)
            self.link_fold(scope, main)
            where_list = [cond for cond in where_list if not self.where_fold(scope, main, cond)]
            current = self.read_step(main, lane)
            first_result = None
        else:
            first_result = self.sub_plan(first, lane)
            current = first_result['step']
            if len(scope.row_list) > 1:
                current = self.step('prefix', f'Name the columns of {first.alias}', f'{first.alias}.column, to tell them from the columns joined', self.var_new(first.key), [current], lane,
                                    first.node, {'prefix': first.prefix})
        there = {one.key for one in (main.source_list if main else [first])}
        # the tests of WHERE that name only what is read so far come before the joins: fewer rows are joined
        early_list = [cond for cond in where_list if refs_of(cond) <= there]
        late_list = [cond for cond in where_list if not refs_of(cond) <= there]
        if early_list:
            current = self.filter_step(scope, early_list, current, lane, select)
        share_by_key = self.share_by_key(scope)
        for source in scope.source_list[1:]:
            if source.kind in ('entity', 'sub') and source.key not in there:
                # a test of WHERE on a table inner joined and read on its own is said by its read: an
                # inner join keeps a row of it only where WHERE would, so it is the same before the join
                own_list = [cond for cond in late_list if source.kind == 'entity' and source.join['kind'] == 'inner' and fold_source(cond) == source.key]
                late_list = [cond for cond in late_list if not any(cond is one for one in own_list)]
                # what it cannot say exactly of that table alone, it may narrow (the filter after the join tests exactly)
                narrow_list = [cond for cond in late_list if source.kind == 'entity' and source.join['kind'] == 'inner' and refs_of(cond) == {source.key}]
                # narrowed for itself, a table is read for itself
                share = share_by_key.get(source.key) if not narrow_list else None
                current = self.join_step(scope, source, current, there, lane, own_list, narrow_list, share)
                there.add(source.key)
            elif source.kind == 'split' and source.key not in there:
                current = self.split_step(scope, source, current, there, lane)
                there.add(source.key)
        if late_list:
            current = self.filter_step(scope, late_list, current, lane, select)
        lineage_of = lambda expr: self.lineage_of(scope, first, first_result, expr)  # noqa: E731
        return self.block_end(scope, select, hint, current, lane, lineage_of, ask)

    def on_where_list(self, scope: Scope) -> List[dict]:
        """the tests an inner join makes, in its ON, of the tables before it and not of its own:

            FROM a INNER JOIN b ON a.id = b.id AND a.statecode = 0      a.statecode = 0 is a test of WHERE

        An inner join keeps a row only where its ON holds, so such a test keeps the same rows said
        in WHERE, where the read of the table it tests can say it itself"""
        out = []
        for source in scope.source_list[1:]:
            if source.kind not in ('entity', 'sub') or source.join['kind'] != 'inner':
                continue
            kept = []
            for cond in source.on_list:
                try:
                    resolved = self.resolve(scope, cond)
                except Stop:
                    # what is wrong is said once, however often it is read: the join itself is planned later
                    kept.append(cond)
                    continue
                if refs_of(resolved) and source.key not in refs_of(resolved) and key_pair_of(resolved, source) is None:
                    out.append(resolved)
                else:
                    kept.append(cond)
            source.on_list = kept
        return out

    def block_end(self, scope: Scope, select: dict, hint: str, current: dict, lane: int, lineage_of, ask: Optional[dict] = None) -> dict:
        """GROUP BY and the SELECT list, DISTINCT, ORDER BY, TOP"""
        is_aggregate = bool(select['groupList']) or bool(select['having']) or any(has_aggregate(item['expr']) for item in select['itemList'])
        saved, self.window_list = self.window_list, []
        try:
            item_list = self.item_list(scope, self.star_written(scope, select, ask), is_aggregate)
            order_list = self.order_list(scope, select, item_list, is_aggregate)
        finally:
            window_list, self.window_list = self.window_list, saved
        self.label_pass(scope, item_list, is_aggregate, ask)
        for item in item_list:
            self.use(scope, item['expr'])
        if is_aggregate and mark_list_of([item['expr'] for item in item_list]):
            raise self.stop('a query inside a condition of a SELECT with GROUP BY or aggregates has no rule yet', mark_list_of([item['expr'] for item in item_list])[0])
        current = self.mark_plan([item['expr'] for item in item_list], current, lane)
        if window_list:
            current = self.window_step(scope, window_list, current, lane)
        lineage: Dict[str, dict] = {}
        if is_aggregate:
            key_list = [self.resolve(scope, expr) for expr in select['groupList']]
            having = self.resolve(scope, select['having']['cond'], is_group=True) if select['having'] else None
            for expr in [*key_list, having]:
                self.use(scope, expr)
            key_set = {one['key'] for one in key_list if one['type'] == 'col'}
            for item in item_list:
                if item['expr']['type'] == 'col' and item['expr']['key'] in key_set and lineage_of(item['expr']):
                    lineage[item['name'].lower()] = lineage_of(item['expr'])
            text = ('one row per ' + ', '.join(self.snippet(expr) for expr in select['groupList'])) if key_list else 'one row of all rows'
            current = self.step('group', f'Group into {hint}' if hint != 'result' else 'Group', text, self.var_new(hint), [current], lane, select,
                                {'keyList': key_list, 'having': having, 'itemList': item_list})
        else:
            # a read narrowed by keys loses whole partitions only when the key is what every window is
            # partitioned by: the numbers of the rows left are then what they were
            whole_set = set.intersection(*[{one['key'] for one in window['partitionList'] if one['type'] == 'col'} for window in window_list]) if window_list else None
            for item in item_list:
                if item['expr']['type'] == 'col' and lineage_of(item['expr']) and (whole_set is None or item['expr']['key'] in whole_set):
                    lineage[item['name'].lower()] = lineage_of(item['expr'])
            count = len([one for one in item_list if not one['isHidden']])
            current = self.step('select', f'Compute the columns of {hint}' if hint != 'result' else 'Compute the columns', f'{count} column{"" if count == 1 else "s"}',
                                self.var_new(hint), [current], lane, select, {'itemList': item_list})
        if select['isDistinct']:
            current = self.step('distinct', 'Keep distinct rows', 'DISTINCT', self.var_new(f'{hint}Distinct'), [current], lane, select,
                                {'columnList': [one['name'] for one in item_list if not one['isHidden']]})
        if order_list:
            current = self.step('order', 'Sort', 'ORDER BY ' + ', '.join(one['sqlText'] for one in order_list), self.var_new(f'{hint}Sorted'), [current], lane, select,
                                {'keyList': [{'column': one['column'], 'isDesc': one['isDesc']} for one in order_list]})
        if select['offset'] is not None:
            raise self.stop('OFFSET ... FETCH has no rule yet: write TOP, or page the rows by hand', select['offset'])
        if select['top']:
            count = self.resolve(scope, select['top'])
            current = self.step('top', 'Keep the first rows', f'TOP {self.snippet(select["top"])[3:].strip() or ""}'.strip(), self.var_new(f'{hint}Top'), [current], lane, select, {'count': count})
            # the first rows of all rows are not the first rows of some: no read of it may be narrowed by keys
            lineage = {}
        column_list = [{'name': one['name'], 'label': one['label']} for one in item_list if not one['isHidden']]
        return {'step': current, 'var': current['var'], 'columnList': column_list, 'lineage': lineage, 'labelSet': set((ask or {}).get('labelByName') or {})}

    # ---------- a query in FROM answering *, the label of a column of another SELECT
    def star_use_set(self, scope: Scope, select: dict, ask: Optional[dict]) -> None:
        """of each query in FROM that answers * ( SELECT c.*, ... ): the columns this SELECT names of
        it, which are what its * stands for, since the program reads named columns. When this SELECT
        answers the * of that query in turn, what is asked of this one is asked of it too"""
        for source in scope.source_list:
            if source.kind != 'sub' or source.column_list is not None or source.cte is not None or source.pivot is not None:
                continue
            is_only = len([one for one in scope.row_list if not one.is_merged]) == 1
            part_list = [[item['expr'] for item in select['itemList']], [join['on'] for join in select['joinList']], [join['table'].get('func') for join in select['joinList']],
                         select['where'], select['groupList'], select['having'], [one['expr'] for one in select['orderList']]]
            found = [node for node in column_node_list(part_list) if (node['table'] or '').lower() == source.key or (is_only and not node['table'])]
            name_list = [node['name'].lower() for node in found]
            is_passed = any(item['expr']['type'] == 'star' and (item['expr']['table'] or source.alias).lower() == source.key for item in select['itemList'])
            if is_passed and ask and ask.get('columnList') is not None:
                name_list.extend(ask['columnList'])
            source.star_use = list(dict.fromkeys(name_list))

    def star_written(self, scope: Scope, select: dict, ask: Optional[dict]) -> dict:
        """the SELECT with its * written out: t.* is the columns of t the SELECT around this one names
        of it and this one does not name itself"""
        if not any(item['expr']['type'] == 'star' for item in select['itemList']):
            return select
        star_list = [item['expr'] for item in select['itemList'] if item['expr']['type'] == 'star']
        if not ask or ask.get('columnList') is None:
            raise self.stop('* stands only in a query in FROM (its columns are those the SELECT around it names) and in COUNT(*): name the columns, since the program writes fixed columns',
                            star_list[0])
        if len(star_list) > 1:
            raise self.stop('a SELECT answering the * of several tables has no rule: which table a column is of is not known here. Name the columns of all but one', star_list[1])
        star = star_list[0]
        if star['table']:
            source = scope.by_key.get(star['table'].lower()) or next((one for one in scope.source_list if one.kind == 'entity' and one.table == star['table'].lower()), None)
            if source is None:
                raise self.stop(f'no table of this SELECT is called {star["table"]}', star, 'sql')
        else:
            row_list = [one for one in scope.row_list if not one.is_merged]
            if len(row_list) != 1:
                raise self.stop('* of several tables has no rule: which table a column is of is not known here. Say which, as t.*', star)
            source = row_list[0]
        named = {(item['alias'] or (item['expr']['name'] if item['expr']['type'] == 'column' else '')).lower() for item in select['itemList'] if item['expr']['type'] != 'star'}
        known = self.column_set_known(source) if source.kind != 'entity' else None
        name_list = [name for name in ask['columnList'] if name not in named and (known is None or name in known)]
        out = []
        for item in select['itemList']:
            if item['expr']['type'] != 'star':
                out.append(item)
                continue
            out.extend({'expr': {'type': 'column', 'table': source.alias, 'name': name, 'pos': star['pos'], 'end': star['end']}, 'alias': None, 'pos': item['pos'], 'end': item['end']}
                       for name in name_list)
        if not out:
            raise self.stop(f'{self.snippet(star)}: the SELECT around this query names no column of it', star, 'sql')
        return {**select, 'itemList': out}

    def label_pass(self, scope: Scope, item_list: List[dict], is_aggregate: bool, ask: Optional[dict]) -> None:
        """the label of a column this SELECT answers, asked for by the SELECT around it (a StringMap
        joined there to a column of this one): answered with the rows, as the column name@label,
        when the column is one of a table read from Dataverse, passed on as it is"""
        for name, want in ((ask or {}).get('labelByName') or {}).items():
            item = next((one for one in item_list if one['name'].lower() == name and not one['isHidden']), None)
            expr = item['expr'] if item else None
            source = scope.by_key.get(expr['alias']) if expr and expr['type'] == 'col' and not expr['isLabel'] else None
            if is_aggregate or source is None or source.kind != 'entity':
                raise self.stop(f'a StringMap labels {self.snippet(want["node"])}, which is not a column of a table read from Dataverse where it comes from: the label of a computed value has no rule',
                                want['node'])
            if expr['name'] != want['attribute']:
                raise self.stop(f'a StringMap joins the values of {self.snippet(want["node"])} (the column {expr["name"]} of {source.table}) with the labels of the column {want["attribute"]}: '
                                'the labels of another column have no rule', want['node'])
            if want['entity'] and want['entity'] != source.table:
                raise self.stop(f'a StringMap takes its labels from the table {want["entity"]}, and {self.snippet(want["node"])} is a column of {source.table}: the labels of another table have no rule',
                                want['node'])
            item_list.append({'name': f'{item["name"]}{LABEL_SUFFIX}', 'label': '', 'expr': col_node(source, expr['name'], True, expr), 'sqlText': item['sqlText'], 'isHidden': True,
                              'isLabelPassed': True, 'pos': item['pos'], 'end': item['end'], 'source': {'alias': None}})

    def column_seen_collect(self, select: dict) -> None:
        """column_seen, of one SELECT and the queries in its FROM"""
        table_by_alias: Dict[str, str] = {}
        for table in [select['table'], *[join['table'] for join in select['joinList']]]:
            key = (table['alias'] or table['name']).lower()
            while table.get('pivot'):
                table = table['pivot']['table']
            if table['select'] is not None:
                self.column_seen_collect(table['select'])
                # ( SELECT t.* FROM t ... ) x: the columns of x are those of t
                inner = table['select']
                if any(item['expr']['type'] == 'star' and (item['expr']['table'] or inner['table']['name']).lower() in (inner['table']['name'].lower(), (inner['table']['alias'] or '').lower())
                       for item in inner['itemList']) and inner['table']['select'] is None and not inner['table'].get('pivot'):
                    table_by_alias[key] = inner['table']['name'].lower()
            elif not table.get('func') and not (len(table['partList']) == 1 and table['name'].lower() in self.cte_by_key):
                table_by_alias[key] = table['name'].lower()
        part_list = [[item['expr'] for item in select['itemList']], [join['on'] for join in select['joinList']], select['where'], select['groupList'], select['having'],
                     [one['expr'] for one in select['orderList']]]

        def visit(node: dict) -> None:
            if node['type'] == 'column' and node['table'] and node['table'].lower() in table_by_alias:
                self.column_seen.setdefault(table_by_alias[node['table'].lower()], set()).add(node['name'].lower())
        walk(part_list, visit)

    # ---------- the tables of a SELECT
    def scope_build(self, select: dict) -> Scope:
        scope = Scope(self, select)
        scope.add(self.source_new(select['table'], None))
        for join in select['joinList']:
            if join['kind'] in ('right', 'full'):
                raise self.stop(f'{join["kind"].upper()} JOIN has no rule yet: start FROM the table kept whole and LEFT JOIN the other', join)
            scope.add(self.source_new(join['table'], join))
        if scope.source_list[0].kind not in ('entity', 'sub'):
            raise self.stop(f'{scope.source_list[0].node["name"]} holds metadata, not rows: a SELECT that reads FROM it has no rule (the metadata API has what it holds)', select['table'])
        for source in scope.source_list:
            if source.kind == 'meta-entity':
                self.meta_entity_read(scope, source)
        for source in scope.source_list:
            if source.kind == 'meta-label':
                self.meta_label_read(scope, source)
        return scope

    def source_new(self, node: dict, join: Optional[dict]) -> Source:
        source = Source(node, join)
        source.label = self.label_after(node['end'])
        name = node['name'].lower()
        source.is_no_lock = any(hint in ('NOLOCK', 'READUNCOMMITTED') for hint in node['hintList'])
        if node.get('func'):
            func = node['func']
            if func['name'] != 'string_split':
                raise self.stop(f'APPLY of the function {func["name"].upper()} has no rule yet (of STRING_SPLIT it has)', func)
            if len(func['argList']) != 2:
                raise self.stop('STRING_SPLIT takes a text and what its parts are separated by: with a third value (the place of each part) it has no rule yet', func,
                                'convert' if len(func['argList']) == 3 else 'sql')
            source.kind, source.column_list = 'split', ['value']
            return source
        if node.get('pivot'):
            source.kind, source.pivot = 'sub', node['pivot']
            source.column_list = self.pivot_column_list(node['pivot'])
            return source
        if node['select'] is not None:
            table = trivial_table(node['select'])
            if table is not None:
                # ( SELECT t.* FROM t ): the table itself, under the name of the query
                source.is_no_lock = any(hint in ('NOLOCK', 'READUNCOMMITTED') for hint in table['hintList'])
                node, name = {**table, 'alias': source.alias}, table['name'].lower()
            else:
                source.kind, source.sub_select = 'sub', node['select']
                source.column_list = self.column_name_list(node['select'])
                return source
        if len(node['partList']) == 1 and name in self.cte_by_key:
            source.kind, source.cte = 'sub', self.cte_by_key[name]
            source.sub_select = source.cte['node']['select']
            source.column_list = [one.lower() for one in source.cte['node']['columnList']] or self.column_name_list(source.sub_select)
            return source
        if name in VIEW_ENTITY:
            source.kind = 'meta-entity'
        elif name in VIEW_LABEL:
            source.kind = 'meta-label'
        elif name in VIEW_METADATA_OTHER:
            raise self.stop(f'{node["name"]} is a view of the database holding metadata: the API has no such table, and reading it has no rule yet (EntityView and StringMap have). '
                            'Read what it holds with the metadata API, by hand', node)
        else:
            source.kind, source.table, source.raw = 'entity', self.entity_name(node), name
        return source

    def select_merge(self, select: dict) -> dict:
        """a query in FROM that answers every column of its first table and only joins and tests,
        as the pre-filter of a report is written when it filters by another table:

            FROM ( SELECT t.* FROM t JOIN u ON ... WHERE ... ) x      ->      FROM t x JOIN u ON ... WHERE ...

        is read as that table under the name of the query, its joins and tests said beside those of
        the statement: the read of t then says them itself. What it names besides ( SELECT u.name AS
        owner, t.* ... ) is a column of x computed from the tables joined: x.owner is u.name. The rows are the same when the query is
        the first table of the SELECT, or inner joined and holding only inner joins. The tables
        joined inside it keep their names where no table of the statement has them"""
        taken = {(one['alias'] or one['name']).lower() for one in [select['table'], *[join['table'] for join in select['joinList']]]}
        where_list: List[dict] = []
        join_list: List[dict] = []
        table = select['table']
        found = self.merged_of(table, taken, ('inner', 'left'))
        if found:
            table = found['table']
            join_list.extend(found['joinList'])
            where_list.extend(found['whereList'])
        for join in select['joinList']:
            found = self.merged_of(join['table'], taken, ('inner',)) if join['kind'] == 'inner' else None
            join_list.append({**join, 'table': found['table']} if found else join)
            if found:
                join_list.extend(found['joinList'])
                where_list.extend(found['whereList'])
        if table is select['table'] and len(join_list) == len(select['joinList']) and not where_list:
            return select
        if select['where'] is not None:
            where_list.append(select['where'])
        where = and_of(where_list, {'pos': where_list[0]['pos'], 'end': where_list[-1]['end']}) if where_list else None
        return {**select, 'table': table, 'joinList': join_list, 'where': where}

    def merged_of(self, node: dict, taken: set, kind_list: tuple) -> Optional[dict]:
        """the table, the joins and the tests a query in FROM is read as (select_merge), None when it
        says more than that"""
        inner = node['select']
        if inner is None or node.get('pivot') or trivial_table(inner) is not None:
            return None
        if inner['groupList'] or inner['having'] or inner['orderList'] or inner['top'] or inner['isDistinct'] or inner['offset'] is not None:
            return None
        base = inner['table']
        if base['select'] is not None or base.get('pivot') or (len(base['partList']) == 1 and base['name'].lower() in self.cte_by_key):
            return None
        base_key = (base['alias'] or base['name']).lower()
        star_list = [item['expr'] for item in inner['itemList'] if item['expr']['type'] == 'star']
        if len(star_list) != 1 or (star_list[0]['table'] or '').lower() != base_key:
            return None
        # what it names besides: each a value of a row, called by a name
        named_list = [item for item in inner['itemList'] if item['expr']['type'] != 'star']
        name_list = [(item['alias'] or (item['expr']['name'] if item['expr']['type'] == 'column' else '')).lower() for item in named_list]
        if not all(name_list) or len(set(name_list)) != len(name_list) or has_aggregate([item['expr'] for item in named_list]):
            return None
        if any(join['kind'] not in kind_list for join in inner['joinList']):
            return None
        cond_list = [cond for cond in [*[join['on'] for join in inner['joinList']], inner['where']] if cond is not None]
        # a column written without its table would be looked for among the tables of the statement, a
        # query inside a condition has tables of its own: either is left as the query it is
        plain = []
        walk([cond_list, [item['expr'] for item in named_list]],
             lambda one: plain.append(one) if one['type'] in ('select', 'star') or (one['type'] == 'column' and not one['table']) or (one['type'] == 'func' and one['isOver']) else None)
        if plain:
            return None
        alias = node['alias']
        name_by_key = {base_key: alias}
        join_list = []
        for join in inner['joinList']:
            key = (join['table']['alias'] or join['table']['name']).lower()
            name, count = join['table']['alias'], 1
            while (name or join['table']['name']).lower() in taken:
                name = f'{alias}_{key}' + (str(count) if count > 1 else '')
                count += 1
            taken.add((name or join['table']['name']).lower())
            name_by_key[key] = name or join['table']['name']
            join_list.append({**join, 'table': {**join['table'], 'alias': name, 'isMerged': True}})

        def renamed(cond: dict) -> dict:
            out = copy.deepcopy(cond)
            walk(out, lambda one: one.update({'table': name_by_key.get(one['table'].lower(), one['table'])}) if one['type'] == 'column' else None)
            return out
        join_list = [{**join, 'on': renamed(join['on']) if join['on'] is not None else None} for join in join_list]
        said = ' and '.join(part for part in ('its joins' if join_list else '', 'its tests' if inner['where'] is not None else '') if part)
        column_by_name = {name: renamed(item['expr']) for name, item in zip(name_list, named_list)}
        named = f'; {", ".join(f"{alias}.{name}" for name in name_list)} {"is" if len(name_list) == 1 else "are"} read from the tables it joins' if name_list else ''
        self.warn(f'the query in FROM called {alias} answers every column of {base["name"]} and only filters its rows: it is read as the table {base["name"]}, called {alias}, '
                  f'{said or "what it names"} said beside those of the statement{named}', node, 'note')
        return {'table': {**base, 'alias': alias, 'columnByName': column_by_name, 'pos': node['pos'], 'end': node['end']}, 'joinList': join_list,
                'whereList': [renamed(cond) for cond in conjunct_list(inner['where'])]}

    def pivot_column_list(self, pivot: dict) -> List[str]:
        """the columns a PIVOT answers: every column of its table it does not name (it groups by
        them), then one per value of its list"""
        table = pivot['table']
        if table.get('pivot'):
            column_list: Optional[List[str]] = self.pivot_column_list(table['pivot'])
        elif table['select'] is not None:
            column_list = self.column_name_list(table['select'])
        elif len(table['partList']) == 1 and table['name'].lower() in self.cte_by_key:
            cte = self.cte_by_key[table['name'].lower()]['node']
            column_list = [one.lower() for one in cte['columnList']] or self.column_name_list(cte['select'])
        else:
            column_list = None
        if column_list is None:
            raise self.stop('PIVOT groups by every column of its table that it does not name: of a table, or of a query answering *, they are not known here. '
                            'Write the PIVOT over a query in FROM that names its columns: ( SELECT a, b, c FROM t ) x PIVOT ( ... ) p', table)
        agg = pivot['agg']
        if agg['name'] not in AGGREGATE:
            raise self.stop(f'PIVOT takes an aggregate ({", ".join(sorted(one.upper() for one in AGGREGATE))}), not {agg["name"].upper()}', agg, 'sql')
        value_name, for_name = pivot['valueColumn']['name'].lower(), pivot['forColumn']['name'].lower()
        for name, node in ((value_name, pivot['valueColumn']), (for_name, pivot['forColumn'])):
            if name not in column_list:
                raise self.stop(f'the table of the PIVOT has no column {node["name"]}', node, 'sql')
        key_list = [name for name in column_list if name not in (value_name, for_name)]
        for value in pivot['valueList']:
            if value['name'].lower() in key_list or [one['name'].lower() for one in pivot['valueList']].count(value['name'].lower()) > 1:
                raise self.stop(f'the PIVOT answers two columns called {value["name"]}', value, 'sql')
        return [*key_list, *[one['name'].lower() for one in pivot['valueList']]]

    def entity_name(self, node: dict) -> str:
        """the table of Dataverse a name of the database means: FilteredAccount and AccountBase are account"""
        name = node['name'].lower()
        schema = node['partList'][-2].lower() if len(node['partList']) > 1 else ''
        if schema not in ('', 'dbo'):
            self.warn(f'{".".join(node["partList"])}: the schema {schema} is left out, the table is read as {name}', node, 'note')
        if len(node['partList']) > 2:
            self.warn(f'{".".join(node["partList"])} names a database: the program reads the one environment it is connected to', node)
        if self.lookup.is_known and self.lookup.table(name) is not None:
            return name
        if name.startswith('filtered') and len(name) > len('filtered'):
            self.warn(f'{node["name"]} is a filtered view of the database: the table {name[8:]} is read, and the API applies the security of the account the program runs as', node, 'note')
            return name[8:]
        for suffix in ('extensionbase', 'base'):
            if name.endswith(suffix) and len(name) > len(suffix) + 2:
                self.warn(f'{node["name"]} is taken as a base table of the database: the table {name[:-len(suffix)]} is read. If {name} is a table of its own, give it an alias and '
                          'say so in the options', node, tag_list=[TAG_NOT_CRITICAL])
                return name[:-len(suffix)]
        return name

    def column_name_list(self, select: dict) -> Optional[List[str]]:
        """the names of the columns a SELECT answers, None when it answers every column of a table"""
        out = []
        for item in select['itemList']:
            expr = item['expr']
            if expr['type'] == 'star':
                return None
            name = item['alias'] or (expr['name'] if expr['type'] == 'column' else '')
            if name:
                out.append(name.lower())
        return out

    def column_set_known(self, source: Source) -> Optional[set]:
        """the columns a table is known to have, None when they are not known"""
        if source.kind in ('sub', 'split'):
            return set(source.column_list) if source.column_list is not None else None
        return (self.lookup.table(source.table) or {}).get('columnSet')

    def column_set_of(self, source: Source) -> set:
        return self.column_set_known(source) or set()

    # ---------- the metadata views of the database, written away
    def meta_entity_read(self, scope: Scope, source: Source) -> None:
        """JOIN EntityView ev ON ev.Name = 'account': ev stands for the table account. The API knows
        the table of a row, so nothing is read"""
        entity = None
        for cond in conjunct_list(source.join['on'] if source.join else None):
            side_list = [cond.get('left'), cond.get('right')] if cond['type'] == 'compare' and cond['op'] == '=' else []
            column = next((one for one in side_list if one['type'] == 'column' and (one['table'] or '').lower() == source.key and one['name'].lower() in ('name', 'logicalname')), None)
            value = next((one for one in side_list if one['type'] == 'literal' and one['kind'] == 'string'), None)
            if column is None or value is None:
                raise self.stop(f'{self.snippet(cond)}: a join of EntityView has a rule only when it names a table ({source.alias}.Name = \'table\')', cond)
            entity = value['value'].lower()
        if not entity:
            raise self.stop(f'the join of EntityView {source.alias} names no table ({source.alias}.Name = \'table\'): it has no rule', source.node)
        source.meta = {'entity': entity}
        self.warn(f'EntityView {source.alias} is left out: it only names the table {entity}, which the API knows without it', source.node, 'note')

    def meta_label_read(self, scope: Scope, source: Source) -> None:
        """JOIN StringMap sm ON t.col = sm.AttributeValue AND sm.AttributeName = 'col' AND ...ObjectTypeCode:
        sm.Value is the label of t.col, which the API answers with the row. Nothing is read"""
        target, attribute, entity, is_language = None, None, None, False
        for cond in conjunct_list(source.join['on'] if source.join else None):
            pair = [cond.get('left'), cond.get('right')] if cond['type'] == 'compare' and cond['op'] == '=' else None
            own = next((one for one in pair or [] if one['type'] == 'column' and (one['table'] or '').lower() == source.key), None)
            other = next((one for one in pair or [] if one is not own), None)
            name = own['name'].lower() if own else ''
            if name == 'attributevalue' and other['type'] == 'column':
                target = other
            elif name == 'attributename' and other['type'] == 'literal' and other['kind'] == 'string':
                attribute = other['value'].lower()
            elif name == 'objecttypecode' and other['type'] == 'column' and other['table'] and scope.by_key.get(other['table'].lower()) is not None \
                    and scope.by_key[other['table'].lower()].kind == 'meta-entity' and other['name'].lower() == 'objecttypecode':
                entity = scope.by_key[other['table'].lower()].meta.get('entity')
            elif name == 'objecttypecode' and other['type'] == 'literal' and other['kind'] == 'number':
                entity = ''
            elif name == 'langid' and other['type'] in ('literal', 'param'):
                is_language = True
            else:
                raise self.stop(f'{self.snippet(cond)}: a join of StringMap has a rule only as the label of a column (column = {source.alias}.AttributeValue, '
                                f'{source.alias}.AttributeName = \'column\', ObjectTypeCode of its table)', cond)
        if target is None or attribute is None:
            raise self.stop(f'the join of StringMap {source.alias} does not say which column it labels (column = {source.alias}.AttributeValue and '
                            f'{source.alias}.AttributeName = \'column\'): it has no rule', source.node)
        owner = scope.source_of(target)
        if owner.kind == 'sub' and owner.pivot is None and target['name'].lower() not in owner.column_by_name:
            # a column of another SELECT: that SELECT answers its label with it, when it passes on a column of a table (label_pass)
            name = target['name'].lower()
            if owner.column_list is not None and name not in owner.column_list:
                raise self.stop(f'{owner.alias} has no column {target["name"]}', target, 'sql')
            owner.label_need[name] = {'attribute': attribute, 'entity': entity or '', 'node': target}
            source.meta = {'target': owner.key, 'column': name}
            if source.join['kind'] == 'inner':
                scope.extra_list.append({'type': 'null', 'expr': col_node(owner, name, False, target), 'isNot': True, 'pos': target['pos'], 'end': target['end']})
            self.warn(f'StringMap {source.alias} is left out: {source.alias}.Value is the label of {owner.alias}.{name}, which {owner.alias} answers with the column it passes on', source.node, 'note')
            return
        if owner.kind != 'entity':
            raise self.stop(f'StringMap {source.alias} labels {self.snippet(target)}, which is not a column of a table read from Dataverse: the label of a computed value has no rule', target)
        if target['name'].lower() != attribute:
            raise self.stop(f'StringMap {source.alias} joins the values of {self.snippet(target)} with the labels of the column {attribute}: the labels of another column have no rule', target)
        if entity and entity != owner.table:
            raise self.stop(f'StringMap {source.alias} takes its labels from the table {entity}, and {self.snippet(target)} is a column of {owner.table}: '
                            'the labels of another table have no rule', target)
        source.meta = {'target': owner.key, 'column': attribute}
        if source.join['kind'] == 'inner':
            # an inner join keeps the rows that have a label: those whose column is not empty
            scope.extra_list.append({'type': 'null', 'expr': col_node(owner, attribute, False, target), 'isNot': True, 'pos': target['pos'], 'end': target['end']})
        self.warn(f'StringMap {source.alias} is left out: {source.alias}.Value is the label of {owner.alias}.{attribute}, which the API answers with the row'
                  + ('' if is_language else '. The original joined the labels of every language (it tests no LangId): where two languages are installed its rows doubled; the program reads one label, '
                     'in the language of the account it runs as'), source.node, 'note')

    # ---------- names
    def column(self, scope: Scope, node: dict) -> dict:
        """a column written in the statement as the value of a row: { type: col, key, alias, name, isLabel }"""
        source = scope.source_of(node)
        name = node['name'].lower()
        if source.kind == 'meta-label':
            owner = scope.by_key[source.meta['target']]
            if name == 'value':
                return col_node(owner, source.meta['column'], True, node)
            if name == 'attributevalue':
                return col_node(owner, source.meta['column'], False, node)
            raise self.stop(f'{self.snippet(node)}: of a StringMap written as a label, only Value (the label) and AttributeValue (the value) have a rule', node)
        if source.kind == 'meta-entity':
            raise self.stop(f'{self.snippet(node)}: a column of EntityView has a rule only in the join of a StringMap (ObjectTypeCode)', node)
        if source.kind in ('sub', 'split', 'exists'):
            if source.column_list is not None and name not in source.column_list:
                raise self.stop(f'{source.alias} has no column {node["name"]}' + (' (STRING_SPLIT answers the column value)' if source.kind == 'split' else ''), node, 'sql')
            return col_node(source, name, False, node)
        if name in source.column_by_name:
            # a column the query in FROM named, of a table it joins: what it is computed from
            return self.resolve(scope, source.column_by_name[name])
        base = self.name_column_base(source, name, node)
        return col_node(source, base, True, node) if base else col_node(source, name, False, node)

    def name_column_base(self, source: Source, name: str, node: dict) -> str:
        """a column `{x}name` of the views of the database is the label of the column x (a choice, a
        lookup, a yes/no), which the API answers with x. The column x when name is such a label, else ''"""
        base = name[:-4]
        # new_lastname is a last name, new_name a name: columns of their own, whatever stands before the first _
        word = name.split('_', 1)[-1]
        if not name.endswith('name') or not base or base.endswith('_') or name in NAME_COLUMN_OWN or word in NAME_COLUMN_OWN:
            return ''
        chosen = (self.option.get('nameColumn') or {}).get(f'{source.table}.{name}')
        known = self.column_set_known(source)
        is_guess = False
        if chosen in ('label', 'column'):
            is_label = chosen == 'label'
        elif known is not None and (name in known or base in known):
            is_label = name not in known
        else:
            # the label of new_xxx is new_xxxname; a name with no prefix is more often a column of its own
            is_label = '_' in base
            is_guess = True
        entry = next((one for one in self.name_column_list if one['table'] == source.table and one['column'] == name), None)
        if not entry:
            self.name_column_list.append({'table': source.table, 'column': name, 'base': base, 'as': 'label' if is_label else 'column', 'isGuess': is_guess})
            if is_guess and is_label:
                self.warn(f'{source.table}.{name} is taken as the label of the column {base} (a view of the database names the label of a choice or a lookup this way): '
                          f'the column {base} is read with its label. If {name} is a column of its own, say so in the options', node, tag_list=[TAG_NOT_CRITICAL])
        return base if is_label else ''

    def parameter(self, node: dict) -> dict:
        """@name in the statement: a variable of the batch (the value it was given, computed when the
        program starts), or one a person named as given from outside (a setting of the program). Any
        other is never declared: an error, as in SQL Server, never a setting (a mistyped name would be)"""
        key = node['name'].lower()
        if key in self.parameter_by_key:
            return {'type': 'var', 'name': self.parameter_by_key[key]['name'], 'pos': node['pos'], 'end': node['end']}
        variable = self.variable_by_name.get(key)
        name = node['name'].lstrip('@')
        input_set = {input_key(one) for one in self.option.get('inputList') or []}
        if variable is None and not key.startswith('@@') and key not in input_set:
            raise self.stop(undeclared_text(node['name'], [one['name'] for one in self.variable_by_name.values()] + ['@' + one.lstrip('@') for one in self.option.get('inputList') or []]),
                            node, kind='sql')
        if variable is None:
            self.warn(f'{node["name"]} is given from outside the text (an input of the options): the program takes it from its settings (Parameter.{name}), as a text', node, level='note')
            entry = {'name': name, 'expr': None, 'sqlText': '', 'source': 'setting', 'typeText': ''}
        elif variable.get('isOpaque'):
            raise self.stop(f'{node["name"]} is given a value several times, or from itself, by something computed when the batch runs: what it holds here has no rule. Write its value by hand', node)
        elif not variable['tokenList']:
            self.warn(f'{node["name"]} is declared and given no value: it is NULL', node, tag_list=[TAG_NOT_CRITICAL])
            return {'type': 'literal', 'kind': 'null', 'value': None, 'pos': node['pos'], 'end': node['end']}
        else:
            token_list = variable['tokenList']
            sql_text = self.text_original[token_list[0].offset:token_list[-1].end]
            # what is said of the value points at where the variable is named: the value stands elsewhere in the text
            saved, self.place_override = self.place_override, self.place_override or node
            try:
                expr = self.resolve(None, sql_parse_expr(token_list))
            finally:
                self.place_override = saved
            if expr['type'] == 'literal':
                # a value written out: it stands in the place of the variable, as the type the variable has
                # (a text given to a datetime variable is a date from then on)
                type_found = re.match(r'\s*([a-z0-9_]+)\s*(?:\(([^)]*)\))?', variable['typeText'] or '')
                if expr['kind'] == 'string' and type_found and type_found.group(1) in TYPE_OTHER:
                    arg_list = [part.strip() for part in (type_found.group(2) or '').split(',') if part.strip()]
                    return {'type': 'cast', 'expr': {**expr, 'pos': node['pos'], 'end': node['end']}, 'typeName': type_found.group(1), 'typeArgList': arg_list,
                            'typeText': type_found.group(1) + (f'({",".join(arg_list)})' if arg_list else ''), 'style': None, 'pos': node['pos'], 'end': node['end']}
                return {**expr, 'pos': node['pos'], 'end': node['end']}
            entry = {'name': name, 'expr': expr, 'sqlText': ' '.join(sql_text.split()), 'source': 'declare', 'typeText': variable['typeText']}
        self.parameter_by_key[key] = entry
        self.parameter_list.append(entry)
        return {'type': 'var', 'name': name, 'pos': node['pos'], 'end': node['end']}

    # ---------- expressions and conditions, with their names resolved
    def resolve(self, scope: Optional[Scope], node: dict, is_group: bool = False, is_in_aggregate: bool = False) -> dict:
        """an expression or a condition of the statement as the plan keeps it: each column the value
        of a row (col), each variable a value of the program (var), each function one that has a rule.
        is_group: of a SELECT with GROUP BY, where aggregates may stand"""
        kind = node['type']
        again = lambda one, **more: self.resolve(scope, one, is_group, more.get('is_in_aggregate', is_in_aggregate))  # noqa: E731
        place = {'pos': node['pos'], 'end': node['end']}
        if kind == 'literal':
            return {'type': 'literal', 'kind': node['kind'], 'value': node['value'], **place}
        if kind == 'param':
            return self.parameter(node)
        if kind == 'column':
            if not node['table'] and node['name'].lower() == 'current_timestamp':
                return {'type': 'func', 'name': 'current_timestamp', 'argList': [], **place}
            if scope is None:
                raise self.stop(f'{self.snippet(node)}: the value of a variable names no column', node, 'sql')
            return {**self.column(scope, node), **place}
        if kind == 'star':
            raise self.stop('* stands only in ( SELECT t.* FROM t ) and in COUNT(*): name the columns, since the program writes fixed columns', node)
        if kind == 'func':
            return self.func(scope, node, is_group, is_in_aggregate)
        if kind == 'binary':
            return {'type': 'binary', 'op': node['op'], 'left': again(node['left']), 'right': again(node['right']), **place}
        if kind == 'unary':
            return {'type': 'unary', 'op': node['op'], 'operand': again(node['operand']), **place}
        if kind == 'case':
            return {'type': 'case', 'operand': again(node['operand']) if node['operand'] else None,
                    'whenList': [{'when': again(one['when']), 'then': again(one['then'])} for one in node['whenList']],
                    'else': again(node['else']) if node['else'] else None, **place}
        if kind == 'cast':
            return self.cast(node, again(node['expr']), place)
        if kind in ('and', 'or'):
            # 1 = 1, written so that a test can be added after it, tests nothing
            item_list = [one for one in node['itemList'] if not (kind == 'and' and is_always_true(one))] or node['itemList'][:1]
            return again(item_list[0]) if len(item_list) == 1 else {'type': kind, 'itemList': [again(one) for one in item_list], **place}
        if kind == 'not':
            return {'type': 'not', 'item': again(node['item']), **place}
        if kind == 'compare':
            if node['op'] not in COMPARE_OP:
                raise self.stop(f'{node["op"]} has no rule', node)
            return {'type': 'compare', 'op': node['op'], 'left': again(node['left']), 'right': again(node['right']), **place}
        if kind == 'null':
            return {'type': 'null', 'expr': again(node['expr']), 'isNot': node['isNot'], **place}
        if kind == 'like':
            if node['escape']:
                raise self.stop('LIKE ... ESCAPE has no rule yet', node['escape'])
            return {'type': 'like', 'expr': again(node['expr']), 'pattern': again(node['pattern']), 'isNot': node['isNot'], **place}
        if kind == 'between':
            return {'type': 'between', 'expr': again(node['expr']), 'low': again(node['low']), 'high': again(node['high']), 'isNot': node['isNot'], **place}
        if kind == 'in' and not node.get('select'):
            return {'type': 'in', 'expr': again(node['expr']), 'itemList': [again(one) for one in node['itemList']], 'isNot': node['isNot'], **place}
        if kind in ('in', 'exists') and scope is not None:
            return self.subquery_test(scope, node, place)
        if kind in ('in', 'exists', 'subquery'):
            raise self.stop(f'{self.snippet(node)}: a query that answers a value (inside an expression, or in the value of a variable) has no rule yet. '
                            'Write it as a join (of a common table expression, or of a query in FROM)', node)
        raise self.stop(f'{self.snippet(node)} has no rule', node)

    def func(self, scope: Optional[Scope], node: dict, is_group: bool, is_in_aggregate: bool) -> dict:
        name = node['name']
        place = {'pos': node['pos'], 'end': node['end']}
        if node['isOver']:
            return self.window(scope, node, is_group, place)
        if name in WINDOW_NUMBER:
            raise self.stop(f'{name.upper()} numbers rows in an order: OVER ( ORDER BY ... ) is missing', node, 'sql')
        if name in AGGREGATE:
            if is_in_aggregate:
                raise self.stop(f'{self.snippet(node)}: an aggregate inside an aggregate is not T-SQL', node, 'sql')
            if not is_group:
                raise self.stop(f'{self.snippet(node)}: an aggregate stands in the SELECT list, HAVING or ORDER BY of a SELECT', node, 'sql')
            is_star = node['isStar'] or (len(node['argList']) == 1 and node['argList'][0]['type'] == 'literal' and node['argList'][0]['kind'] != 'null')
            if not is_star and len(node['argList']) != 1:
                raise self.stop(f'{name.upper()} takes one value', node, 'sql')
            if is_star and name not in ('count', 'count_big'):
                raise self.stop(f'{name.upper()}(*) is not T-SQL', node, 'sql')
            return {'type': 'agg', 'name': name, 'arg': None if is_star else self.resolve(scope, node['argList'][0], is_group, True), 'isDistinct': node['isDistinct'], **place}
        if name not in FUNCTION:
            raise self.stop(f'the function {name.upper()} has no rule yet (Runtime/Sql.cs of the program has no method for it): write it by hand, or with functions that have one', node)
        fewest, most, _ = FUNCTION[name]
        count = len(node['argList'])
        if count < fewest or (most >= 0 and count > most):
            raise self.stop(f'{name.upper()} takes {fewest if fewest == most else f"{fewest} or more" if most < 0 else f"{fewest} to {most}"} value{"" if fewest == most == 1 else "s"}', node, 'sql')
        arg_list = list(node['argList'])
        out_list = []
        if name in DATE_FUNCTION:
            part = arg_list.pop(0)
            part_name = DATE_PART.get(part['name'].lower()) if part['type'] == 'column' and not part['table'] else None
            if not part_name:
                raise self.stop(f'{self.snippet(part)} is not a part of a date {name.upper()} knows (year, month, day, hour ...)', part, 'sql')
            out_list.append({'type': 'part', 'name': part_name, 'pos': part['pos'], 'end': part['end']})
        out_list.extend(self.resolve(scope, one, is_group, is_in_aggregate) for one in arg_list)
        return {'type': 'func', 'name': name, 'argList': out_list, **place}

    def window(self, scope: Optional[Scope], node: dict, is_group: bool, place: dict) -> dict:
        """a window function: a column of the rows, computed by a step of its own before the SELECT
        list (window_step). ROW_NUMBER, RANK and DENSE_RANK number the rows of a partition in an
        order; an aggregate OVER ( PARTITION BY ... ) is the same value for every row of a partition"""
        name, over = node['name'], node['over']
        if self.window_list is None or scope is None:
            raise self.stop(f'{self.snippet(node)}: a window function (OVER) stands in the SELECT list or in ORDER BY', node, 'sql')
        if is_group:
            raise self.stop(f'{self.snippet(node)}: a window function in a SELECT with GROUP BY or aggregates has no rule yet. Group in a query in FROM, and number its rows in the SELECT around it', node)
        if over['frame']:
            raise self.stop(f'{self.snippet(node)}: a frame of rows in OVER ({over["frame"].split()[0].upper()} ...) has no rule yet', node)
        agg = None
        if name in WINDOW_NUMBER:
            if node['argList'] or node['isStar']:
                raise self.stop(f'{name.upper()}() takes no value', node, 'sql')
            if not over['orderList']:
                raise self.stop(f'{name.upper()} numbers rows in an order: ORDER BY is missing in its OVER', node, 'sql')
        elif name in AGGREGATE:
            if over['orderList']:
                raise self.stop(f'{self.snippet(node)}: an aggregate OVER ( ... ORDER BY ... ) is a running value, which has no rule yet (OVER ( PARTITION BY ... ) alone has)', node)
            agg = self.func(scope, {**node, 'isOver': False, 'over': None}, True, False)
        else:
            raise self.stop(f'the window function {name.upper()} has no rule yet (ROW_NUMBER, RANK, DENSE_RANK and the aggregates have)', node)
        partition_list = [self.resolve(scope, one) for one in over['partitionList']]
        order_list = [{'expr': self.resolve(scope, one['expr']), 'isDesc': one['isDesc']} for one in over['orderList']]
        if name == 'row_number':
            self.warn(f'{self.snippet(node)}: rows that are equal in its ORDER BY are numbered in the order they were read. SQL Server promises no order among them either: '
                      'when the numbers must be the same at every run, add a column that tells such rows apart', node, 'note')
        column = f'#window{len(self.window_list) + 1}'
        self.window_list.append({'column': column, 'kind': name if agg is None else 'aggregate', 'agg': agg, 'partitionList': partition_list, 'orderList': order_list,
                                 'sqlText': ' '.join(self.sql[node['pos']:node['end']].split()), **place})
        return {'type': 'col', 'key': column, 'alias': '#window', 'name': column, 'isLabel': False, 'isWindow': True, **place}

    def cast(self, node: dict, expr: dict, place: dict) -> dict:
        name = node['typeName']
        if name not in TYPE_TEXT and name not in TYPE_OTHER:
            raise self.stop(f'CAST / CONVERT to {name} has no rule yet', node)
        style = None
        if node['style'] is not None:
            if node['style']['type'] != 'literal' or node['style']['kind'] != 'number' or not str(node['style']['value']).isdigit():
                raise self.stop('the style of CONVERT is a number written out', node['style'], 'sql')
            style = int(node['style']['value'])
            if name in TYPE_TEXT and style not in DATE_STYLE:
                raise self.stop(f'the style {style} of CONVERT has no rule yet (Runtime/Sql.cs writes dates by 120, 111, 112, 23, 126, 101, 103, 108 and their short forms)', node['style'])
        type_text = name + (f'({",".join(node["typeArgList"])})' if node['typeArgList'] else '')
        return {'type': 'cast', 'expr': expr, 'typeName': name, 'typeArgList': list(node['typeArgList']), 'typeText': type_text, 'style': style, **place}

    def use(self, scope: Scope, expr: Optional[dict]) -> None:
        """the columns a step computes with are read: each becomes an attribute of the FetchXML of its table"""
        for col in col_list_of(expr):
            source = scope.by_key.get(col['alias'])
            if source is not None and source.kind == 'entity':
                source.attr[col['name']] = source.attr.get(col['name'], False) or col['isLabel']

    # ---------- the reads
    def read_new(self, root: Source) -> ReadSpec:
        read = ReadSpec(len(self.read_list) + 1, root)
        root.read = read
        self.read_list.append(read)
        return read

    def read_step(self, read: ReadSpec, lane: int) -> dict:
        root = read.root
        table_text = root.table + (f' ({root.label})' if root.label else '')
        link_text = ''.join(f', with {one["source"].table} ({"inner" if one["kind"] == "inner" else "outer"})' for one in read.link_list)
        read.step = self.step('read', f'Read {root.table}', table_text + link_text, self.var_new(read.name), [], lane, root.node, {'read': read.id})
        return read.step

    def share_by_key(self, scope: Scope) -> Dict[str, dict]:
        """the joins of a SELECT that read the same table by the same key and differ only in what
        they test of it, as a script writes one join per number of a question:

            LEFT JOIN answer a1 ON a1.responseid = r.responseid AND a1.questionno = 1
            LEFT JOIN answer a2 ON a2.responseid = r.responseid AND a2.questionno = 2  ...

        Such a table is read once, for the rows any of the joins tests for, and each join takes its
        own rows of what was read. By the alias of each table that shares a read: { read }"""
        list_by_text: Dict[str, List[Source]] = {}
        for source in scope.source_list[1:]:
            if source.kind != 'entity' or source.read is not None or source.join['kind'] not in ('inner', 'left'):
                continue
            if has_node(source.on_list, 'select'):
                # tested by a query of its own, a table is read for itself
                continue
            pair_list = []
            for cond in source.on_list:
                try:
                    resolved = self.resolve(scope, cond)
                except Stop:
                    # what is wrong is said once, however often it is read: the join itself is planned later
                    pair_list = []
                    break
                pair = key_pair_of(resolved, source)
                if pair:
                    pair_list.append(f'{plain_text(pair[0])} = {pair[1]["name"]}')
            if pair_list:
                list_by_text.setdefault(json.dumps([source.table, source.is_no_lock, sorted(pair_list)]), []).append(source)
        out: Dict[str, dict] = {}
        for source_list in list_by_text.values():
            if len(source_list) > 1:
                share = {'read': None}
                out.update({source.key: share for source in source_list})
        return out

    def is_primary_key(self, source: Source, column: str) -> bool:
        known = self.lookup.table(source.table)
        if known and known.get('primaryId'):
            return known['primaryId'] == column
        return column == f'{source.table}id' or (source.table in ACTIVITY_TABLE_SET and column == 'activityid')

    def link_fold(self, scope: Scope, read: ReadSpec) -> None:
        """the joins the FetchXML of a read says itself, as link-entities: an inner or left join of a
        table of Dataverse on two equal columns, to a table already in the read, whose ON tests
        nothing else but its own columns against values. A join that may find several rows for one
        is kept for a read of its own unless the options say otherwise: paging a query whose
        link-entity multiplies rows can lose rows

        A join folded is read before the joins computed afterwards, whatever their order in the
        statement: joins whose ON names only what stands before them answer the same rows in either order."""
        is_progress = True
        while is_progress:
            is_progress = False
            for source in scope.source_list[1:]:
                if source.kind != 'entity' or source.read is not None or source.join['kind'] not in ('inner', 'left'):
                    continue
                if len(read.link_list) >= int(self.option['linkEntityMax']):
                    return
                link = self.link_of(scope, read, source)
                if link:
                    source.read, source.parent, source.link_kind = read, link['parent'], link['kind']
                    read.source_list.append(source)
                    read.link_list.append(link)
                    if not link['isOne']:
                        read.is_paging_cookie = False
                    is_progress = True

    def link_of(self, scope: Scope, read: ReadSpec, source: Source) -> Optional[dict]:
        pair, cond_list = None, []
        in_read = {one.key for one in read.source_list}
        for cond in source.on_list:
            try:
                resolved = self.resolve(scope, cond)
            except Stop:
                return None
            sides = [resolved.get('left'), resolved.get('right')] if resolved['type'] == 'compare' and resolved['op'] == '=' else []
            if pair is None and len(sides) == 2 and all(one['type'] == 'col' and not one['isLabel'] for one in sides):
                own = next((one for one in sides if one['alias'] == source.key), None)
                other = next((one for one in sides if one is not own and one['alias'] in in_read), None)
                if own is not None and other is not None:
                    pair = (own, other)
                    continue
            if fold_source(resolved) != source.key:
                return None
            cond_list.append(resolved)
        if pair is None:
            return None
        parent = scope.by_key[pair[1]['alias']]
        kind = source.join['kind']
        # an inner join under an outer one would, in FetchXML, drop only the rows of the outer table
        if kind == 'inner' and not parent.is_inner_path:
            return None
        is_one = self.is_primary_key(source, pair[0]['name'])
        if not is_one and not self.option['isLinkMany']:
            return None
        return {'source': source, 'kind': kind, 'parent': parent, 'pair': pair, 'condList': cond_list, 'isOne': is_one}

    def where_fold(self, scope: Scope, read: ReadSpec, cond: dict) -> bool:
        """a test of WHERE said by the FetchXML of the read. True: said wholly there, nothing is left
        to test. False: it is tested by a filter step; the read may still say a wider test of its own
        (pre), so that fewer rows are read"""
        in_read = {one.key: one for one in read.source_list}
        key = fold_source(cond)
        if key in in_read and in_read[key].is_inner_path:
            # said once, when WHERE and the ON of an inner join both test it
            if plain_text(cond) not in {plain_text(one) for one in read.where_list}:
                read.where_list.append(cond)
            return True
        if refs_of(cond) <= set(in_read) and cond['type'] == 'compare':
            self.where_narrow(read, in_read, cond)
        return False

    def where_narrow(self, read: ReadSpec, in_read: Dict[str, Source], cond: dict) -> None:
        """column >= a value computed when the program runs, and CONVERT(varchar(10), DATEADD(hour, 9, column), 120) >= a date:
        the read tests the column against a bound that keeps every row the exact test keeps. The exact test stays a step"""
        op = {'!<': '>=', '!>': '<=', '!=': '<>'}.get(cond['op'], cond['op'])
        if op == '<>':
            return
        for left, right, way in ((cond['left'], cond['right'], op), (cond['right'], cond['left'], {'<': '>', '>': '<', '<=': '>=', '>=': '<='}.get(op, op))):
            if col_list_of(right):
                continue
            column, low, high = None, None, None
            if left['type'] == 'col' and not left['isLabel']:
                # the column itself against a value computed when the program runs, or against a date written as a text
                if right['type'] == 'literal':
                    if right['kind'] != 'string' or not DATE_TEXT.match(right['value']):
                        continue
                    self.warn(f'{self.snippet(cond)}: {left["name"]} is taken to be a date, since it is compared with a text that reads as one. The read narrows by it as a date '
                              '(in UTC, as the database stores it)', cond, 'note')
                    right = {'type': 'cast', 'expr': right, 'typeName': 'datetime', 'typeArgList': [], 'typeText': 'datetime', 'style': None, 'pos': right['pos'], 'end': right['end']}
                column, low, high = left, right, right
            elif date_shift_of(left) is not None:
                # DATEADD(hour, 9, column) >= value  is  column >= DATEADD(hour, -9, value): the value read as a date and time
                shift = date_shift_of(left)
                column = shift['column']
                low = high = func_node('dateadd', [part_node(shift['part']), {'type': 'unary', 'op': '-', 'operand': shift['count'], 'pos': 0, 'end': 0}, right])
            else:
                found = date_wrap_of(left)
                day = date_day_of(right, found)
                if found is None or day is None:
                    continue
                column = found['column']
                undo = (lambda value: func_node('dateadd', [part_node(found['part']), {'type': 'unary', 'op': '-', 'operand': found['count']}, value])) if found['part'] else (lambda value: value)
                # the day of (column + k) >= D  is  column >= D - k;  <= D  is  column < D + 1 day - k
                low, high = undo(day), undo(func_node('dateadd', [part_node('day'), number_node(1), day]))
            source = in_read.get(column['alias'])
            if source is None or not source.is_inner_path:
                continue
            if way in ('>', '>=', '='):
                self.narrow_add(read, column, '>=', func_node('#low', [low]), 'from')
            if way in ('<', '<=', '='):
                self.narrow_add(read, column, '<=', func_node('#high', [high]), 'to')
            return

    def narrow_add(self, read: ReadSpec, column: dict, op: str, value: dict, word: str) -> None:
        name = f'{column["name"]}_{word}'
        count = 1
        while any(one['name'] == name for one in read.param_list):
            count += 1
            name = f'{column["name"]}_{word}{count}'
        read.param_list.append({'name': name, 'expr': value, 'sqlText': ''})
        read.pre_list.append({'type': 'compare', 'op': op, 'left': column, 'right': {'type': 'placeholder', 'name': name, 'pos': column['pos'], 'end': column['end']},
                              'pos': column['pos'], 'end': column['end']})

    def read_finish(self, read: ReadSpec) -> None:
        """the FetchXML of a read, written by the translation of sql2fetchxml from the part of the statement folded into it"""
        place = {'pos': read.root.node['pos'], 'end': read.root.node['end']}
        table_of = lambda source: {'name': source.table, 'partList': [source.table], 'alias': source.alias, 'hintList': ['NOLOCK'] if source.is_no_lock else [], 'select': None,  # noqa: E731
                                   'pos': source.node['pos'], 'end': source.node['end']}
        item_list = [{'expr': {'type': 'column', 'table': source.alias, 'name': name, **place}, 'alias': None, **place} for source in read.source_list for name in source.attr]
        if read.member_list is not None:
            # every column a join of it uses, each once
            name_list = list(dict.fromkeys(name for member in read.member_list for name in member['source'].attr))
            item_list = [{'expr': {'type': 'column', 'table': read.root.alias, 'name': name, **place}, 'alias': None, **place} for name in name_list]
            read.where_list = share_where(read, place)
        join_list = []
        for link in read.link_list:
            on_list = [{'type': 'compare', 'op': '=', 'left': link['pair'][0], 'right': link['pair'][1], **place}, *link['condList']]
            join_list.append({'kind': link['kind'], 'table': table_of(link['source']), 'on': narrow_of(and_of(on_list, place), read), **place})
        where_list = [*read.where_list, *read.pre_list]
        if read.key:
            where_list.append({'type': 'in', 'expr': col_node(read.root, read.key['attribute'], False, place), 'itemList': [{'type': 'placeholder', 'name': 'keys', **place}], 'isNot': False, **place})
        select = {'type': 'select', 'isDistinct': False, 'top': None, 'itemList': item_list, 'table': table_of(read.root), 'joinList': join_list,
                  'where': narrow_of(and_of(where_list, place), read) if where_list else None, 'groupList': [], 'having': None, 'orderList': [], 'offset': None, 'fetch': None,
                  'hintList': [], 'optionList': [], 'cteList': [], **place}
        said = ProblemList(self.sql)
        fetch = None
        try:
            fetch = ReadBuilder(self.sql, select, self.lookup, said).build()
        except (Stop, SqlError):
            pass
        for one in said.item_list:
            if one['level'] == 'error' or fetch is None:
                self.problem.add('error', f'the FetchXML of the read of {read.root.table} could not be written: {one["text"]}', one['offset'], one['length'], 'convert')
            else:
                self.problem.add(one['level'], one['text'], one['offset'], one['length'], tag_list=one['tagList'])
        read.fetch_xml = xml_text(fetch) if fetch is not None else ''
        read.file = f'Query/{read.index:02d}-{identifier_of(read.name)}.fetchxml'
        step = read.step
        if step is not None:
            test_count = len(read.where_list)
            said_list = []
            if read.member_list is not None:
                alias_list = [member['source'].alias for member in read.member_list]
                said_list.append(f'once for the {len(alias_list)} joins of it ({", ".join(alias_list[:3])}{" ..." if len(alias_list) > 3 else ""})'
                                 + (': the rows any of them tests for' if test_count else ''))
            elif test_count:
                said_list.append(f'{test_count} test{"" if test_count == 1 else "s"} of WHERE')
            if read.pre_list:
                said_list.append('narrowed by ' + ', '.join(one['name'] for one in read.param_list))
            if read.key:
                said_list.append(f'only the rows whose {read.key["attribute"]} is a key of {read.key["fromVar"]}')
            if said_list:
                step['text'] += '; ' + '; '.join(said_list)

    # ---------- the steps
    def step(self, kind: str, title: str, text: str, var: str, input_list: List[dict], lane: int, node: dict, detail: dict) -> dict:
        step = {'id': f's{len(self.step_list) + 1}', 'index': len(self.step_list) + 1, 'kind': kind, 'title': title, 'text': text, 'var': var,
                'inputList': [one['id'] for one in input_list], 'keyInput': None, 'lane': lane, 'pos': node.get('pos', 0), 'end': node.get('end', 0), 'detail': detail}
        self.step_list.append(step)
        return step

    def filter_step(self, scope: Scope, cond_list: List[dict], current: dict, lane: int, select: dict, title: str = 'Keep the rows of WHERE') -> dict:
        for cond in cond_list:
            self.use(scope, cond)
        # a query inside a test (EXISTS) is answered for each row first, as a column of it
        current = self.mark_plan(cond_list, current, lane)
        place = {'pos': cond_list[0]['pos'], 'end': cond_list[-1]['end']}
        cond = and_of(cond_list, place)
        text = ' AND '.join(self.snippet(one) for one in cond_list)
        return self.step('filter', title, text, self.var_new(f'{current["var"]}Kept'), [current], lane, place, {'cond': cond})

    # ---------- a query inside a condition: EXISTS, IN (SELECT ...)
    def subquery_test(self, scope: Scope, node: dict, place: dict) -> dict:
        """EXISTS (SELECT ...) and value IN (SELECT ...) as the plan keeps them: a column of the rows
        the condition is tested for (mark), computed by a step before the test (mark_step).

            EXISTS (SELECT 1 FROM note n2 WHERE n2.objectid = n.objectid AND n2.createdon > n.createdon AND n2.kind = 1)

            the query            SELECT n2.objectid, n2.createdon FROM note n2 WHERE n2.kind = 1: what it tests
                                 of its own tables, answering the columns its other tests name
            the tests that name a table around it (n)
                                 n2.objectid = n.objectid   equal values: the rows of the query are looked up by them
                                 n2.createdon > n.createdon tested on the row joined with a row of the query

        Such a test stands in the WHERE of the query, joined by AND: anywhere else it has no rule"""
        cached = self.mark_by_node.get(id(node))
        if cached is not None:
            return cached['mark']
        select, value = node['select'], node.get('expr')
        kind = 'EXISTS' if node['type'] == 'exists' else 'IN'
        said = f'{self.snippet(node)}: {kind} of a query'
        if select['groupList'] or select['having'] or has_aggregate([item['expr'] for item in select['itemList']]):
            raise self.stop(f'{said} that groups or aggregates has no rule yet. Write it as a join of a query in FROM', node)
        if kind == 'IN' and (select['top'] or select['offset'] is not None):
            raise self.stop(f'{said} with TOP has no rule yet', node)
        if kind == 'IN' and (len(select['itemList']) != 1 or select['itemList'][0]['expr']['type'] == 'star'):
            raise self.stop(f'{said} answering one column is what IN takes', node, 'sql')
        inner_set = {(table['alias'] or table['name']).lower() for table in [select['table'], *[join['table'] for join in select['joinList']]]}
        is_outer = lambda column: bool(column['table']) and column['table'].lower() not in inner_set and column['table'].lower() in scope.by_key  # noqa: E731
        outer_list, own_list = [], []
        for cond in conjunct_list(select['where']):
            (outer_list if any(is_outer(one) for one in column_node_list(cond)) else own_list).append(cond)
        elsewhere = [one for one in column_node_list([[item['expr'] for item in select['itemList']], [join['on'] for join in select['joinList']],
                                                       [join['table'].get('func') for join in select['joinList']]]) if is_outer(one)]
        if elsewhere:
            raise self.stop(f'{self.snippet(elsewhere[0])}: the query of {kind} names a table of the statement around it elsewhere than in a test of its WHERE joined by AND: this has no rule yet',
                            elsewhere[0])
        if has_node(outer_list, 'select'):
            raise self.stop(f'{said} holding another query that names the statement around it has no rule yet', node)
        column = f'#exists{len(self.mark_list) + 1}'
        # the columns of its own tables that the tests naming the statement around it use: what the query answers
        name_by_column: Dict[str, str] = {}
        item_list: List[dict] = []
        rewritten_list = []
        for cond in outer_list:
            cond = copy.deepcopy(cond)
            for one in column_node_list(cond):
                if is_outer(one):
                    continue
                text = f'{(one["table"] or "").lower()}.{one["name"].lower()}'
                if text not in name_by_column:
                    name_by_column[text] = f'#k{len(name_by_column) + 1}'
                    item_list.append({'expr': dict(one), 'alias': name_by_column[text], 'pos': one['pos'], 'end': one['end']})
                one['table'], one['name'] = column, name_by_column[text]
            rewritten_list.append(cond)
        if kind == 'IN':
            item = select['itemList'][0]
            item_list.append({'expr': item['expr'], 'alias': '#in', 'pos': item['pos'], 'end': item['end']})
        if not item_list:
            item_list.append({'expr': {'type': 'literal', 'kind': 'number', 'value': '1', **place}, 'alias': '#one', **place})
        where = and_of(own_list, {'pos': own_list[0]['pos'], 'end': own_list[-1]['end']}) if own_list else None
        inner = {**select, 'itemList': item_list, 'where': where, 'isDistinct': False, 'top': None if kind == 'EXISTS' else select['top'], 'orderList': [], 'cteList': []}
        source = Source({'name': column, 'partList': [column], 'alias': column, 'hintList': [], 'select': inner, 'pivot': None, **place}, None)
        source.kind, source.column_list, source.is_merged = 'exists', [one['alias'] for one in item_list], True
        scope.add(source)
        pair_list, cond_list = [], []
        for cond in rewritten_list:
            resolved = self.resolve(scope, cond)
            pair = None
            if resolved['type'] == 'compare' and resolved['op'] == '=':
                for own, other in ((resolved['left'], resolved['right']), (resolved['right'], resolved['left'])):
                    if own['type'] == 'col' and own['alias'] == source.key and not any(one['alias'] == source.key for one in col_list_of(other)):
                        pair = (other, own)
                        break
            if pair:
                pair_list.append(pair)
            else:
                cond_list.append(resolved)
        value = self.resolve(scope, value) if kind == 'IN' else None
        mark = {'type': 'mark', 'column': column, 'isNot': bool(node.get('isNot')), 'outerList': [*[pair[0] for pair in pair_list], *cond_list, *([value] if value else [])], **place}
        spec = {'mark': mark, 'column': column, 'kind': kind, 'node': node, 'scope': scope, 'source': source, 'select': inner, 'pairList': pair_list, 'condList': cond_list, 'value': value,
                'step': None}
        self.mark_list.append(spec)
        self.mark_by_node[id(node)] = spec
        return mark

    def mark_plan(self, expr_list: list, current: dict, lane: int) -> dict:
        """the queries inside these conditions that no step answers yet, each answered for the rows so far"""
        for mark in mark_list_of(expr_list):
            spec = next(one for one in self.mark_list if one['column'] == mark['column'])
            if spec['step'] is None:
                current = self.mark_step(spec, current, lane)
        return current

    def mark_step(self, spec: dict, current: dict, lane: int) -> dict:
        """the rows so far, each with what EXISTS or IN answers for it: the rows of the query, planned
        beside them (read by the keys of these rows where the query is tied to them by equal values),
        looked up by those values and tested by the rest of what ties them"""
        scope, source = spec['scope'], spec['source']
        index = spec['column'][len('#exists'):]
        result = self.block(spec['select'], f'exists{index}', lane + 1)
        self.use(scope, [[pair[0] for pair in spec['pairList']], spec['condList'], spec['value']])
        if self.option['isKeyedRead']:
            for outer, own in spec['pairList']:
                found = result['lineage'].get(own['name'])
                if found and found['read'].key is None and found['read'].step is not None:
                    found['read'].key = {'attribute': found['attribute'], 'fromVar': current['var'], 'fromExpr': outer, 'fromStep': current['id']}
                    found['read'].step['keyInput'] = current['id']
                    found['read'].step['detail']['keyExpr'] = outer
                    break
        # the rows of the query name their columns without the name the test knows them by
        own_of = lambda name: {'type': 'col', 'key': name, 'alias': source.key, 'name': name, 'isLabel': False, 'pos': spec['mark']['pos'], 'end': spec['mark']['end']}  # noqa: E731
        cond_list = spec['condList']
        detail = {'column': spec['column'], 'rightPrefix': source.prefix, 'keyList': [{'left': outer, 'right': own_of(own['name'])} for outer, own in spec['pairList']],
                  'on': and_of(cond_list, {'pos': cond_list[0]['pos'], 'end': cond_list[-1]['end']}) if cond_list else None,
                  'value': spec['value'], 'valueRight': own_of('#in') if spec['kind'] == 'IN' else None}
        spec['step'] = self.step('exists', f'Test {spec["kind"]}', self.snippet(spec['node']), self.var_new(f'{current["var"]}Tested'), [current, result['step']], lane, spec['node'], detail)
        return spec['step']

    def guess_add(self, source: Source, column: dict) -> None:
        entry = next((one for one in self.guess_list if one['source'] is source), None)
        if entry is None:
            entry = {'source': source, 'nodeList': []}
            self.guess_list.append(entry)
        if not any(one['name'].lower() == column['name'].lower() for one in entry['nodeList']):
            entry['nodeList'].append(self.place_override or column)
            entry.setdefault('nameList', []).append(column['name'])

    def guess_flush(self) -> None:
        """the columns written without their table, taken as columns of the first table whose columns
        are not known: said once per table, since a SELECT list may hold a hundred of them"""
        for entry in self.guess_list:
            alias, name_list, node = entry['source'].alias, entry['nameList'], entry['nodeList'][0]
            if len(name_list) == 1:
                text = f'{name_list[0]} is taken as a column of {alias}: write it as table.{name_list[0]} when it is of another table'
            else:
                text = (f'{len(name_list)} columns written without their table are taken as columns of {alias} ({", ".join(name_list[:6])}{" ..." if len(name_list) > 6 else ""}): '
                        'write one as table.column when it is of another table')
            self.problem.add('warning', text, node.get('pos', 0), max(1, node.get('end', node.get('pos', 0) + 1) - node.get('pos', 0)))
        self.guess_list = []

    def window_step(self, scope: Scope, window_list: List[dict], current: dict, lane: int) -> dict:
        """the window functions of a SELECT list: each a column added to the rows (#window1 ...), which
        the SELECT list then names"""
        for window in window_list:
            self.use(scope, [window['partitionList'], [one['expr'] for one in window['orderList']], window['agg']])
        is_number = all(one['kind'] in WINDOW_NUMBER for one in window_list)
        place = {'pos': window_list[0]['pos'], 'end': window_list[-1]['end']}
        return self.step('window', 'Number the rows' if is_number else 'Compute over the rows', '; '.join(one['sqlText'] for one in window_list),
                         self.var_new(f'{current["var"]}{"Numbered" if is_number else "Over"}'), [current], lane, place, {'windowList': window_list})

    def pivot_plan(self, source: Source, lane: int) -> dict:
        """table PIVOT ( MAX(value) FOR column IN ([a], [b]) ) p: one row per different values of the
        columns the PIVOT does not name, with a column per value of its list:

            a   =   MAX(CASE WHEN column = 'a' THEN value END)

        which is a GROUP BY, and is computed as one. A value of the list is written as a name: it
        is compared as a text, which a number or a date beside it reads as its own type"""
        pivot = source.pivot
        inner = self.source_new(pivot['table'], None)
        result = self.sub_plan(inner, lane)
        place = {'pos': pivot['pos'], 'end': pivot['end']}
        value_name, for_name = pivot['valueColumn']['name'].lower(), pivot['forColumn']['name'].lower()
        # the rows of the table name their columns as its SELECT list does
        col = lambda name, node: {'type': 'col', 'key': name, 'alias': inner.key, 'name': name.lower(), 'isLabel': False, 'pos': node['pos'], 'end': node['end']}  # noqa: E731
        key_list = [one for one in result['columnList'] if one['name'].lower() not in (value_name, for_name)]
        item_list = [{'name': one['name'], 'label': one['label'], 'expr': col(one['name'], place), 'sqlText': one['name'], 'isHidden': False, **place, 'source': {'alias': None}}
                     for one in key_list]
        agg = pivot['agg']
        for value in pivot['valueList']:
            when = {'type': 'compare', 'op': '=', 'left': col(pivot['forColumn']['name'], pivot['forColumn']),
                    'right': {'type': 'literal', 'kind': 'string', 'value': value['name'], 'pos': value['pos'], 'end': value['end']}, 'pos': value['pos'], 'end': value['end']}
            case = {'type': 'case', 'operand': None, 'whenList': [{'when': when, 'then': col(pivot['valueColumn']['name'], pivot['valueColumn'])}], 'else': None, **place}
            item_list.append({'name': value['name'], 'label': '', 'expr': {'type': 'agg', 'name': agg['name'], 'arg': case, 'isDistinct': agg['isDistinct'], **place},
                              'sqlText': f'{self.snippet(agg)} FOR {pivot["forColumn"]["name"]} = [{value["name"]}]', 'isHidden': False, 'pos': value['pos'], 'end': value['end'],
                              'source': {'alias': None}})
        value_text = ', '.join(one['name'] for one in pivot['valueList'])
        text = (('one row per ' + ', '.join(one['name'] for one in key_list)) if key_list else 'one row of all rows') + \
            f'; a column per {pivot["forColumn"]["name"]} ({value_text}): {self.snippet(agg)}'
        step = self.step('pivot', f'Pivot into {source.alias}', text, self.var_new(source.key), [result['step']], lane, place,
                         {'keyList': [col(one['name'], place) for one in key_list], 'having': None, 'itemList': item_list})
        # a column the PIVOT groups by comes from its table unchanged: a read behind it may take keys
        lineage = {one['name'].lower(): result['lineage'][one['name'].lower()] for one in key_list if one['name'].lower() in result['lineage']}
        return {'step': step, 'var': step['var'], 'columnList': [{'name': one['name'], 'label': one['label']} for one in item_list], 'lineage': lineage}

    def sub_plan(self, source: Source, lane: int) -> dict:
        """the rows of another SELECT (a common table expression, a query in FROM, a PIVOT): its steps,
        planned where it is first used; used again, a common table expression is computed once"""
        if source.pivot is not None:
            if source.label_need:
                want = next(iter(source.label_need.values()))
                raise self.stop(f'a StringMap labels {self.snippet(want["node"])}, a column of a PIVOT: the label of a computed value has no rule', want['node'])
            return self.pivot_plan(source, lane)
        if source.cte is not None:
            if source.cte['result'] is None:
                if source.cte.get('isPlanning'):
                    raise self.stop(f'the common table expression {source.alias} reads itself: a recursive one has no rule', source.node)
                source.cte['isPlanning'] = True
                source.cte['result'] = self.block(source.sub_select, identifier_of(source.cte['node']['name'].lower()), lane, {'columnList': None, 'labelByName': source.label_need})
                source.cte['isPlanning'] = False
            result = source.cte['result']
            missing = next((want for name, want in source.label_need.items() if name not in result['labelSet']), None)
            if missing:
                raise self.stop(f'a StringMap labels {self.snippet(missing["node"])}, a column of a common table expression already computed without its label where it is first used: '
                                'this has no rule yet. Join the StringMap where the common table expression is first used, or inside it', missing['node'])
            if source.cte['node']['columnList']:
                raise self.stop(f'the common table expression {source.cte["node"]["name"]} renames its columns in brackets: this has no rule yet; name them with AS in its SELECT', source.cte['node'])
            return result
        return self.block(source.sub_select, identifier_of(source.key), lane, {'columnList': source.star_use, 'labelByName': source.label_need})

    def split_step(self, scope: Scope, source: Source, current: dict, there: set, lane: int) -> dict:
        """CROSS APPLY STRING_SPLIT(text, ',') s: each row once per part of its text, the part as the
        column s.value. A row whose text is NULL has no part: CROSS APPLY leaves it out, OUTER APPLY
        keeps it with a NULL"""
        text, separator = [self.resolve(scope, one) for one in source.node['func']['argList']]
        unknown = refs_of([text, separator]) - there
        if unknown:
            raise self.stop(f'{self.snippet(source.node)} names {", ".join(sorted(unknown))}, which is joined later', source.node, 'sql')
        self.use(scope, [text, separator])
        is_outer = bool(source.join['isOuter'])
        return self.step('split', f'Split into {source.alias}', f'{"OUTER" if is_outer else "CROSS"} APPLY {self.snippet(source.node)}', self.var_new(f'{current["var"]}Split'), [current], lane,
                         source.join, {'column': f'{source.prefix}value', 'text': text, 'separator': separator, 'isOuter': is_outer})

    def join_step(self, scope: Scope, source: Source, current: dict, there: set, lane: int, where_own: Optional[List[dict]] = None,
                  where_narrow: Optional[List[dict]] = None, share: Optional[dict] = None) -> dict:
        """a join computed on rows read: the rows so far (left) with a read of a table, or with the
        rows of another SELECT (right), by the equal values ON names, and whatever else ON says.
        share: the table is read once for several joins (share_by_key); this join takes its rows of it"""
        kind = source.join['kind']
        key_list, on_list, own_list = [], [], []
        # the tests of ON holding a query (EXISTS): of the table joined alone, tested on its rows before the join; else, of an inner join, after it
        before_list, after_list = [], []
        for cond in source.on_list:
            resolved = self.resolve(scope, cond)
            sides = (resolved['left'], resolved['right']) if resolved['type'] == 'compare' and resolved['op'] == '=' else None
            pair = None
            for left, right in ((sides, sides[::-1]) if sides else ()):
                if refs_of(left) and refs_of(left) <= there and refs_of(right) == {source.key}:
                    pair = (left, right)
                    break
            if pair:
                key_list.append(pair)
            elif source.kind == 'entity' and fold_source(resolved) == source.key:
                own_list.append(resolved)
            else:
                unknown = refs_of(resolved) - there - {source.key}
                if unknown:
                    raise self.stop(f'{self.snippet(cond)} names {", ".join(sorted(unknown))}, which is joined later', cond, 'sql')
                if not mark_list_of(resolved):
                    on_list.append(resolved)
                elif source.kind == 'entity' and share is None and refs_of(resolved) <= {source.key}:
                    before_list.append(resolved)
                elif kind == 'inner':
                    after_list.append(resolved)
                else:
                    raise self.stop(f'{self.snippet(cond)}: a query inside the ON of a LEFT JOIN has a rule only when it names the table joined alone, and that table is a table of Dataverse. '
                                    'Write it as a join of a query in FROM', cond)
        for left, right in key_list:
            self.use(scope, left)
            self.use(scope, right)
        for cond in on_list:
            self.use(scope, cond)
        right_lane = lane + 1
        right_cond = None
        if source.kind == 'entity' and share is not None:
            # what the join tests of the table alone is tested here, on the rows read for all the joins
            cond_list = [*own_list, *(where_own or [])]
            for cond in cond_list:
                self.use(scope, cond)
            read = share['read']
            if read is None:
                read = share['read'] = self.read_new(source)
                read.member_list = []
                self.read_step(read, right_lane)
            source.read = read
            read.member_list.append({'source': source, 'condList': cond_list})
            right = read.step
            lineage = {pair[1]['name']: {'read': read, 'attribute': pair[1]['name']} for pair in key_list if pair[1]['type'] == 'col' and not pair[1]['isLabel']}
            right_prefix = source.prefix
            right_key_list = [prefix_strip(pair[1], source) for pair in key_list]
            right_cond = prefix_strip(and_of(cond_list, {'pos': cond_list[0]['pos'], 'end': cond_list[-1]['end']}), source) if cond_list else None
        elif source.kind == 'entity':
            read = self.read_new(source)
            read.where_list.extend([*own_list, *(where_own or [])])
            for cond in where_narrow or []:
                self.where_narrow(read, {source.key: source}, cond)
            right = self.read_step(read, right_lane)
            lineage = {pair[1]['name']: {'read': read, 'attribute': pair[1]['name']} for pair in key_list if pair[1]['type'] == 'col' and not pair[1]['isLabel']}
            right_prefix = ''
            right_key_list = [pair[1] for pair in key_list]
        else:
            result = self.sub_plan(source, right_lane)
            right, lineage = result['step'], result['lineage']
            right_prefix = source.prefix
            # the rows of the other SELECT name their columns without the alias until they are joined
            right_key_list = [prefix_strip(pair[1], source) for pair in key_list]
        # only the rows a join needs: the read behind the right side takes the keys of the left side
        is_single_use = source.cte is None or source.cte['useCount'] == 1
        if self.option['isKeyedRead'] and kind in ('inner', 'left') and is_single_use:
            for left, right_key in key_list:
                found = lineage.get(right_key['name']) if right_key['type'] == 'col' and not right_key['isLabel'] else None
                if found and found['read'].key is None and found['read'].step is not None:
                    found['read'].key = {'attribute': found['attribute'], 'fromVar': current['var'], 'fromExpr': left, 'fromStep': current['id']}
                    found['read'].step['keyInput'] = current['id']
                    found['read'].step['detail']['keyExpr'] = left
                    break
        if before_list:
            # after the keys of the read are set: the rows of the table are read by the keys of the rows so far, then tested
            right = self.filter_step(scope, before_list, right, right_lane, source.join, f'Keep the rows of ON')
        text = f'{current["var"]} {kind.upper()} JOIN {source.alias}' + (' ON ' + ' AND '.join(self.snippet(one) for one in conjunct_list(source.join['on'])) if source.join['on'] else '')
        joined = self.join_made(source, kind, text, current, right, lane, right_prefix, right_cond, key_list, right_key_list, on_list)
        return self.filter_step(scope, after_list, joined, lane, source.join, 'Keep the rows of ON') if after_list else joined

    def join_made(self, source: Source, kind: str, text: str, current: dict, right: dict, lane: int, right_prefix: str, right_cond: Optional[dict], key_list: list, right_key_list: list,
                  on_list: list) -> dict:
        return self.step('join', f'Join {source.alias}', text, self.var_new('joined'), [current, right], lane, source.join,
                         {'kind': kind, 'rightPrefix': right_prefix, 'rightCond': right_cond,
                          'keyList': [{'left': pair[0], 'right': right_key} for pair, right_key in zip(key_list, right_key_list)],
                          'on': and_of(on_list, {'pos': on_list[0]['pos'], 'end': on_list[-1]['end']}) if on_list else None})

    def lineage_of(self, scope: Scope, first: Source, first_result: Optional[dict], expr: dict) -> Optional[dict]:
        """the column of a read a column of the rows comes from unchanged: of the first table only,
        whose rows the joins of the SELECT keep or drop whole"""
        if expr['type'] != 'col' or expr['isLabel'] or expr['alias'] != first.key:
            return None
        if first.kind == 'entity':
            return {'read': first.read, 'attribute': expr['name']}
        return (first_result or {}).get('lineage', {}).get(expr['name'])

    # ---------- the SELECT list, ORDER BY
    def item_list(self, scope: Scope, select: dict, is_aggregate: bool) -> List[dict]:
        out = []
        taken = set()
        for index, item in enumerate(select['itemList']):
            expr = self.resolve(scope, item['expr'], is_group=is_aggregate)
            name = item['alias'] or (item['expr']['name'] if item['expr']['type'] == 'column' else '')
            if not name:
                name = f'column{index + 1}'
                self.warn(f'{self.snippet(item["expr"])} has no name: the column is called {name}. Name it with AS', item['expr'], tag_list=[TAG_NOT_CRITICAL])
            if name.lower() in taken:
                count = 2
                while f'{name}_{count}'.lower() in taken:
                    count += 1
                self.warn(f'two columns are called {name}: the later one is called {name}_{count}', item['expr'], tag_list=[TAG_NOT_CRITICAL])
                name = f'{name}_{count}'
            taken.add(name.lower())
            out.append({'name': name, 'label': self.label_after(item['end']), 'expr': expr, 'sqlText': self.sql[item['expr']['pos']:item['expr']['end']], 'isHidden': False,
                        'pos': item['pos'], 'end': item['end'], 'source': item})
        return out

    def order_list(self, scope: Scope, select: dict, item_list: List[dict], is_aggregate: bool) -> List[dict]:
        """what ORDER BY sorts by, each a column of the rows the SELECT list answers: one it names
        (by its name, its place, or the same expression), else a column added for the sort alone"""
        out = []
        for order in select['orderList']:
            expr = order['expr']
            found = None
            if expr['type'] == 'literal' and expr['kind'] == 'number':
                index = int(expr['value']) if str(expr['value']).isdigit() else 0
                if not 0 < index <= len(select['itemList']):
                    raise self.stop(f'ORDER BY {expr["value"]} names no column of the SELECT list', expr, 'sql')
                found = item_list[index - 1]
            elif expr['type'] == 'column' and not expr['table']:
                found = next((one for one in item_list if not one['isHidden'] and one['source']['alias'] and one['name'].lower() == expr['name'].lower()), None)
            if found is None:
                text = ' '.join(self.sql[expr['pos']:expr['end']].split()).lower()
                found = next((one for one in item_list if not one['isHidden'] and ' '.join(one['sqlText'].split()).lower() == text), None)
            if found is None:
                if select['isDistinct']:
                    raise self.stop(f'{self.snippet(expr)}: with DISTINCT, ORDER BY names a column of the SELECT list', expr, 'sql')
                found = {'name': f'#order{len(out) + 1}', 'label': '', 'expr': self.resolve(scope, expr, is_group=is_aggregate), 'sqlText': self.sql[expr['pos']:expr['end']],
                         'isHidden': True, 'pos': expr['pos'], 'end': expr['end'], 'source': {'alias': None}}
                item_list.append(found)
            out.append({'column': found['name'], 'isDesc': order['isDesc'], 'sqlText': self.snippet(expr) + (' DESC' if order['isDesc'] else '')})
        return out

    # ---------- what is said, and small things
    def cte_use_count(self, select: dict, owner: Optional[dict] = None) -> None:
        """how many times each common table expression is read"""
        for table in [select['table'], *[join['table'] for join in select['joinList']]]:
            while table.get('pivot'):
                table = table['pivot']['table']
            if table['select'] is not None:
                self.cte_use_count(table['select'], owner)
            elif not table.get('func') and len(table['partList']) == 1 and table['name'].lower() in self.cte_by_key:
                self.cte_by_key[table['name'].lower()]['useCount'] += 1

    def label_after(self, end: int) -> str:
        """what a comment standing right after a part of the statement, on its line, calls it"""
        for offset, text in self.comment_list:
            if offset < end:
                continue
            if self.sql[end:offset].strip(' \t,') != '':
                return ''
            for part in text.split('--'):
                part = re.sub(r'^(\[[^\]]*\]\s*)+', '', part.strip()).strip()
                if part:
                    return part
            return ''
        return ''

    def var_new(self, wanted: str) -> str:
        """a name for the rows of a step, as the program calls them"""
        base = identifier_of(wanted) or 'rows'
        name, count = base, 1
        while name in self.var_taken or name in CSHARP_WORD or name in JS_WORD:
            count += 1
            name = f'{base}{count}'
        self.var_taken.add(name)
        return name

    def snippet(self, node: dict) -> str:
        text = ' '.join(self.sql[node['pos']:node['end']].split())
        return text if len(text) <= 80 else text[:77] + '...'

    def stop(self, text: str, node: dict, kind: str = 'convert') -> Stop:
        """an error at a node. kind: convert, valid T-SQL the conversion has no rule for; sql, the statement itself is wrong"""
        node = self.place_override or node
        self.problem.add('error', text, node.get('pos', 0), max(1, node.get('end', node.get('pos', 0) + 1) - node.get('pos', 0)), kind)
        return Stop()

    def warn(self, text: str, node: dict, level: str = 'warning', tag_list: Sequence[str] = ()) -> None:
        node = self.place_override or node
        self.problem.add(level, text, node.get('pos', 0), max(1, node.get('end', node.get('pos', 0) + 1) - node.get('pos', 0)), tag_list=tag_list)


# ---------- the nodes of the plan

# the words of C#, and the names the methods of a program use themselves (r: the row of a loop, output:
# the rows a step answers ...): the rows of a step are never called by one of them
CSHARP_WORD = set("""abstract as base bool break byte case catch char checked class const continue decimal default delegate do double else enum event explicit extern false
finally fixed float for foreach goto if implicit in int interface internal is lock long namespace new null object operator out override params private protected public readonly ref
return sbyte sealed short sizeof stackalloc static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using virtual void volatile while
service settings log row rows key keys group left right merged r l g p test having parameter output""".split())
# the same of JavaScript (tsql_javascript.py writes the plan as a program of Node.js too): its words, and
# what batch.js imports and declares (query: the text of a read, columnList, run)
JS_WORD = set("""arguments await debugger delete eval export extends function import instanceof let super typeof var with yield
query run columnList""".split())


def identifier_of(text: str) -> str:
    """a name the program can use, of a name of the statement: its letters and digits, the first in small"""
    out = re.sub(r'[^A-Za-z0-9_]', '', text)
    if not out or not (out[0].isalpha() or out[0] == '_'):
        out = 'rows' + out
    return out[0].lower() + out[1:]


def col_node(source: Source, name: str, is_label: bool, place: dict) -> dict:
    return {'type': 'col', 'key': f'{source.prefix}{name}{LABEL_SUFFIX if is_label else ""}', 'alias': source.key, 'name': name, 'isLabel': is_label,
            'pos': place.get('pos', 0), 'end': place.get('end', 0)}


def func_node(name: str, arg_list: List[dict]) -> dict:
    place = next(({'pos': one['pos'], 'end': one['end']} for one in arg_list if 'pos' in one), {'pos': 0, 'end': 0})
    return {'type': 'func', 'name': name, 'argList': arg_list, **place}


def part_node(name: str) -> dict:
    return {'type': 'part', 'name': name, 'pos': 0, 'end': 0}


def number_node(value: int) -> dict:
    return {'type': 'literal', 'kind': 'number', 'value': str(value), 'pos': 0, 'end': 0}


def and_of(cond_list: List[dict], place: dict) -> dict:
    return cond_list[0] if len(cond_list) == 1 else {'type': 'and', 'itemList': list(cond_list), 'pos': place.get('pos', 0), 'end': place.get('end', 0)}


def conjunct_list(cond: Optional[dict]) -> List[dict]:
    """the conditions that must all hold: AND taken apart"""
    if cond is None:
        return []
    if cond['type'] == 'and':
        return [one for item in cond['itemList'] for one in conjunct_list(item)]
    return [] if is_always_true(cond) else [cond]


def is_always_true(cond: dict) -> bool:
    """1 = 1: a value written out, equal to itself"""
    if cond.get('type') != 'compare' or cond['op'] != '=':
        return False
    left, right = cond['left'], cond['right']
    return left['type'] == right['type'] == 'literal' and left['kind'] == right['kind'] != 'null' and str(left['value']) == str(right['value'])


def walk(node, visit) -> None:
    """every node of an expression or a condition"""
    if isinstance(node, dict):
        if 'type' in node:
            visit(node)
        for key, value in node.items():
            if key not in ('source',):
                walk(value, visit)
    elif isinstance(node, list):
        for one in node:
            walk(one, visit)


def col_list_of(expr: Optional[dict]) -> List[dict]:
    out: List[dict] = []
    walk(expr, lambda node: out.append(node) if node['type'] == 'col' else None)
    return out


def refs_of(expr: Optional[dict]) -> set:
    """the tables an expression names (not what a step adds to the rows: #window, #exists)"""
    return {col['alias'] for col in col_list_of(expr) if not col['alias'].startswith('#')}


def mark_list_of(expr) -> List[dict]:
    """the queries inside conditions (EXISTS, IN) an expression of the plan holds"""
    out: List[dict] = []
    walk(expr, lambda node: out.append(node) if node['type'] == 'mark' else None)
    return out


def has_node(node, kind: str) -> bool:
    """whether a part of the statement holds a node of a kind (select: a query inside it)"""
    found: List[dict] = []
    walk(node, lambda one: found.append(one) if one['type'] == kind else None)
    return bool(found)


def column_node_list(node) -> List[dict]:
    """the columns a part of the statement (not yet resolved) names: not the part of a date DATEADD
    names (hour), nor CURRENT_TIMESTAMP, which are read as names too"""
    part_set = set()
    found: List[dict] = []

    def visit(one: dict) -> None:
        if one['type'] == 'func' and one['name'] in DATE_FUNCTION and one['argList']:
            part_set.add(id(one['argList'][0]))
        if one['type'] == 'column' and id(one) not in part_set and not (not one['table'] and one['name'].lower() == 'current_timestamp'):
            found.append(one)
    walk(node, visit)
    return found


def has_aggregate(node) -> bool:
    """whether an expression of the statement (not yet resolved) holds an aggregate of its own SELECT"""
    if isinstance(node, list):
        return any(has_aggregate(one) for one in node)
    if not isinstance(node, dict):
        return False
    if node.get('type') == 'func' and node.get('name') in AGGREGATE and not node.get('isOver'):
        return True
    if node.get('type') in ('subquery', 'exists') or 'select' in node:
        return False
    return any(has_aggregate(value) for key, value in node.items() if key not in ('pos', 'end'))


def fold_source(cond: dict) -> Optional[str]:
    """the one table a condition tests in a way FetchXML says itself (columns as they are stored
    against values written out, joined by AND, OR, NOT), else None. A date written as a text is not
    such a value: FetchXML would read it in the time zone of the account, the database read it as
    it is stored"""
    kind = cond['type']
    if kind in ('and', 'or'):
        key_set = {fold_source(one) for one in cond['itemList']}
        return next(iter(key_set)) if len(key_set) == 1 else None
    if kind == 'not':
        return fold_source(cond['item'])
    is_column = lambda node: node['type'] == 'col' and not node['isLabel']  # noqa: E731
    is_value = lambda node: node['type'] == 'literal' and node['kind'] != 'null' and not (node['kind'] == 'string' and DATE_TEXT.match(node['value']))  # noqa: E731
    if kind == 'compare':
        left, right = cond['left'], cond['right']
        if is_column(left) and is_value(right):
            return left['alias']
        if is_column(right) and is_value(left):
            return right['alias']
        return None
    if kind == 'null':
        return cond['expr']['alias'] if is_column(cond['expr']) else None
    if kind == 'like':
        return cond['expr']['alias'] if is_column(cond['expr']) and cond['pattern']['type'] == 'literal' and cond['pattern']['kind'] == 'string' else None
    if kind == 'between':
        return cond['expr']['alias'] if is_column(cond['expr']) and is_value(cond['low']) and is_value(cond['high']) else None
    if kind == 'in':
        return cond['expr']['alias'] if is_column(cond['expr']) and cond['itemList'] and all(is_value(one) for one in cond['itemList']) else None
    return None


def key_pair_of(cond: dict, source: Source) -> Optional[tuple]:
    """(a value of other tables, the column of the table) when a condition of ON says the two are equal"""
    if cond['type'] != 'compare' or cond['op'] != '=':
        return None
    for other, own in ((cond['left'], cond['right']), (cond['right'], cond['left'])):
        if own['type'] == 'col' and not own['isLabel'] and own['alias'] == source.key and refs_of(other) and source.key not in refs_of(other):
            return other, own
    return None


def plain_text(node) -> str:
    """an expression of the plan as a text that is the same wherever it stands in the statement"""
    def strip(one):
        if isinstance(one, list):
            return [strip(item) for item in one]
        if isinstance(one, dict):
            return {key: strip(value) for key, value in one.items() if key not in ('pos', 'end')}
        return one
    return json.dumps(strip(node), sort_keys=True, ensure_ascii=False)


def share_where(read: ReadSpec, place: dict) -> List[dict]:
    """what a table read once for several joins tests: the rows any of the joins tests for.

        every join tests statuscode = 1, and each a number of its own
            ->  statuscode = 1 AND questionno IN (1, 2, ...)

    What every join tests is tested once; what each tests besides is joined by OR, the joins that
    differ only in the value of one column said together (IN):

        one join tests kind = 9, the others kind <> 9 and a number each
            ->  kind = 9 OR (kind <> 9 AND questionno IN (1, 2, ...))

    A join that tests nothing more takes every row: nothing more is tested"""
    root = read.root

    def as_root(cond: dict, source: Source) -> dict:
        out = copy.deepcopy(cond)
        for col in col_list_of(out):
            if col['alias'] == source.key:
                col['alias'], col['key'] = root.key, f'{root.prefix}{col["name"]}{LABEL_SUFFIX if col["isLabel"] else ""}'
        return out
    cond_list_list = [[as_root(cond, member['source']) for cond in member['condList']] for member in read.member_list]
    text_set_list = [{plain_text(cond) for cond in cond_list} for cond_list in cond_list_list]
    common_list = [cond for cond in cond_list_list[0] if all(plain_text(cond) in text_set for text_set in text_set_list)]
    common_set = {plain_text(cond) for cond in common_list}
    rest_list = [[cond for cond in cond_list if plain_text(cond) not in common_set] for cond_list in cond_list_list]
    out = list(common_list)
    if not all(rest_list):
        return out
    # the same test of several joins is said once
    rest_list = value_tests_joined(list({plain_text(rest): rest for rest in rest_list}.values()), place)
    if len(rest_list) == 1:
        out.extend(rest_list[0])
    else:
        out.append({'type': 'or', 'itemList': [and_of(rest, place) for rest in rest_list], **place})
    return out


def value_tests_joined(rest_list: List[List[dict]], place: dict) -> List[List[dict]]:
    """lists of tests, of which one must hold: those that differ only in the value one column is
    equal to are one list, testing the column with IN. The column that joins the most is taken"""
    best: Dict[str, list] = {}
    column_set = {plain_text(value_test_of(cond)[0]) for rest in rest_list for cond in rest if value_test_of(cond)}
    for column in sorted(column_set):
        group_by_other: Dict[str, list] = {}
        for index, rest in enumerate(rest_list):
            test_list = [cond for cond in rest if value_test_of(cond) and plain_text(value_test_of(cond)[0]) == column]
            if len(test_list) == 1:
                other = json.dumps(sorted(plain_text(cond) for cond in rest if cond is not test_list[0]))
                group_by_other.setdefault(other, []).append((index, test_list[0]))
        group_by_other = {other: group for other, group in group_by_other.items() if len(group) > 1}
        if sum(len(group) for group in group_by_other.values()) > sum(len(group) for group in best.values()):
            best = group_by_other
    if not best:
        return rest_list
    joined = {index for group in best.values() for index, _ in group}
    out = [rest for index, rest in enumerate(rest_list) if index not in joined]
    for group in best.values():
        first_rest, first_test = rest_list[group[0][0]], group[0][1]
        test = {'type': 'in', 'expr': value_test_of(first_test)[0], 'itemList': [value_test_of(cond)[1] for _, cond in group], 'isNot': False, **place}
        out.append([*[cond for cond in first_rest if cond is not first_test], test])
    return out


def value_test_of(cond: dict) -> Optional[tuple]:
    """(column, value) of column = value, a value written out"""
    if cond['type'] != 'compare' or cond['op'] != '=' or fold_source(cond) is None:
        return None
    return (cond['left'], cond['right']) if cond['left']['type'] == 'col' else (cond['right'], cond['left'])


def narrow_of(cond: dict, read: ReadSpec) -> dict:
    """a condition of the plan as the translation of sql2fetchxml reads it: each column by the alias of its table"""
    alias_by_key = {source.key: source.alias for source in read.source_list}

    def turn(node):
        if isinstance(node, list):
            return [turn(one) for one in node]
        if not isinstance(node, dict):
            return node
        if node.get('type') == 'col':
            return {'type': 'column', 'table': alias_by_key.get(node['alias'], node['alias']), 'name': node['name'], 'pos': node['pos'], 'end': node['end']}
        out = {key: turn(value) for key, value in node.items()}
        if out.get('type') == 'like':
            out['escape'] = None
        return out
    return turn(cond)


def prefix_strip(expr: dict, source: Source) -> dict:
    """an expression on the rows of another SELECT before they are joined: its columns by their own names"""
    out = copy.deepcopy(expr)
    for col in col_list_of(out):
        if col['alias'] == source.key:
            col['key'] = col['name'] + (LABEL_SUFFIX if col['isLabel'] else '')
    return out


def trivial_table(select: dict) -> Optional[dict]:
    """( SELECT t.* FROM t ): the table t, when the query says nothing more"""
    if select['joinList'] or select['where'] or select['groupList'] or select['having'] or select['orderList'] or select['top'] or select['isDistinct'] or select['offset'] is not None:
        return None
    if len(select['itemList']) != 1 or select['itemList'][0]['expr']['type'] != 'star' or select['table']['select'] is not None or select['table'].get('pivot'):
        return None
    star, table = select['itemList'][0]['expr'], select['table']
    if star['table'] and star['table'].lower() not in (table['name'].lower(), (table['alias'] or '').lower()):
        return None
    return table


def is_constant(expr: dict) -> bool:
    """no column in it: the same value for every row"""
    return not col_list_of(expr)


def date_wrap_of(expr: dict) -> Optional[dict]:
    """CONVERT(varchar(10), DATEADD(hour, 9, column), 120), CAST(column AS date): the day of a column,
    after a length of time is added: { column, part, count, style }"""
    if expr['type'] != 'cast':
        return None
    style = date_style_of(expr)
    if style is None:
        return None
    inner = expr['expr']
    if inner['type'] == 'col' and not inner['isLabel']:
        return {'column': inner, 'part': '', 'count': None, 'style': style}
    if inner['type'] == 'func' and inner['name'] == 'dateadd' and inner['argList'][0]['name'] in DATE_PART_FIXED and is_constant(inner['argList'][1]) \
            and inner['argList'][2]['type'] == 'col' and not inner['argList'][2]['isLabel']:
        return {'column': inner['argList'][2], 'part': inner['argList'][0]['name'], 'count': inner['argList'][1], 'style': style}
    return None


def date_shift_of(expr: dict) -> Optional[dict]:
    """DATEADD(hour, 9, column): a column after a length of time is added: { column, part, count }"""
    if expr['type'] == 'func' and expr['name'] == 'dateadd' and expr['argList'][0]['name'] in DATE_PART_FIXED and is_constant(expr['argList'][1]) \
            and expr['argList'][2]['type'] == 'col' and not expr['argList'][2]['isLabel']:
        return {'column': expr['argList'][2], 'part': expr['argList'][0]['name'], 'count': expr['argList'][1]}
    return None


def date_style_of(cast: dict):
    """how a cast writes the day of a date: 'date' for CAST(x AS date), the style of CONVERT when it
    writes the day so that its texts sort as its days do; None for any other cast"""
    if cast['typeName'] == 'date':
        return 'date'
    if cast['typeName'] in TYPE_TEXT and cast['style'] in DATE_STYLE_SORTABLE and cast['typeArgList'] == [str(DATE_STYLE_SORTABLE[cast['style']])]:
        return cast['style']
    return None


def date_day_of(expr: dict, wrap: Optional[dict]) -> Optional[dict]:
    """the day the other side of the comparison is, as an expression: the same cast of a date with no column in it"""
    if wrap is None or expr['type'] != 'cast' or date_style_of(expr) != wrap['style'] or not is_constant(expr['expr']):
        return None
    return {'type': 'cast', 'expr': expr['expr'], 'typeName': 'date', 'typeArgList': [], 'typeText': 'date', 'style': None, 'pos': expr['pos'], 'end': expr['end']}


__all__ = ['plan_build', 'LABEL_SUFFIX', 'OPTION_DEFAULT', 'NOW_FUNCTION', 'identifier_of', 'col_list_of', 'walk']
