"""A SELECT statement written as the FetchXML query asking for the same rows
(doc/s2f_impl_translate.md#what-becomes-what).

Written for this tool from the public description of FetchXML (Microsoft Learn: the FetchXML
reference) and of SQL; no code of another translator is in it. FetchXML says less than SQL does:
what it cannot say is a problem of the translation, pointing at the place in the text, never an
exception and never a query that asks for something else.

    sql_translate(sql, lookup=None) -> { isOk, isSqlValid, fetchXml, problemList, table, isAggregate }
        problem   { level: error | warning | note, kind, text, offset, length, line, column }
                  kind of an error: sql, the statement itself is wrong (not SQL, a name it does not
                  have); fetchxml, it is valid SQL that FetchXML cannot say (HAVING, a computed column)
        isOk      no error: fetchXml is the query. With an error it is empty
        isSqlValid   no error of the kind sql: what stops the translation, if anything, is FetchXML
        lookup    what is known of the tables (TableLookup): the column counted by COUNT(*), the
                  names checked. Without one, names are taken as written

Start reading at FetchBuilder.build.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from dmt.sql2fetchxml.sql_parse import SqlError, sql_parse

TOP_MAX = 5000
COMPARE_OPERATOR = {'=': 'eq', '<>': 'ne', '!=': 'ne', '<': 'lt', '<=': 'le', '>': 'gt', '>=': 'ge', '!<': 'ge', '!>': 'le'}
OPERATOR_FLIP = {'lt': 'gt', 'gt': 'lt', 'le': 'ge', 'ge': 'le'}
OPERATOR_NOT = {'eq': 'ne', 'ne': 'eq', 'lt': 'ge', 'ge': 'lt', 'gt': 'le', 'le': 'gt', 'like': 'not-like', 'not-like': 'like', 'in': 'not-in',
                'not-in': 'in', 'between': 'not-between', 'not-between': 'between', 'null': 'not-null', 'not-null': 'null',
                'begins-with': 'not-begin-with', 'not-begin-with': 'begins-with', 'ends-with': 'not-end-with', 'not-end-with': 'ends-with',
                'eq-userid': 'ne-userid', 'ne-userid': 'eq-userid', 'eq-businessid': 'ne-businessid', 'ne-businessid': 'eq-businessid',
                'under': 'not-under', 'not-under': 'under', 'contain-values': 'not-contain-values', 'not-contain-values': 'contain-values'}
# SQL leaves a row out when the column tested is empty, whatever the test; FetchXML's negative
# operators keep such rows (as "does not equal" of a view does). So each is written with not-null
OPERATOR_NULL_KEPT = {'ne', 'not-like', 'not-in', 'not-between', 'not-begin-with', 'not-end-with'}
# OPTION (...) of SQL as the options of fetch, by the hint without its spaces
OPTION_HINT = {'FORCEORDER': 'ForceOrder', 'LOOPJOIN': 'LoopJoin', 'MERGEJOIN': 'MergeJoin', 'HASHJOIN': 'HashJoin', 'NO_PERFORMANCE_SPOOL': 'NO_PERFORMANCE_SPOOL',
               "USEHINT('DISABLE_OPTIMIZER_ROWGOAL')": 'DisableRowGoal', "USEHINT('ENABLE_QUERY_OPTIMIZER_HOTFIXES')": 'EnableOptimizerHotfixes',
               "USEHINT('ENABLE_HIST_AMENDMENT_FOR_ASC_KEYS')": 'ENABLE_HIST_AMENDMENT_FOR_ASC_KEYS'}
# a schema before the name of the table that says where its rows are read from (datasource of fetch)
DATASOURCE_BY_SCHEMA = {'archive': 'retained', 'bin': 'bin'}
AGGREGATE = {'count': 'countcolumn', 'count_big': 'countcolumn', 'sum': 'sum', 'avg': 'avg', 'min': 'min', 'max': 'max'}
DATE_GROUP_FUNC = {'year': 'year', 'month': 'month', 'day': 'day'}
DATE_PART = {'year': 'year', 'yy': 'year', 'yyyy': 'year', 'quarter': 'quarter', 'qq': 'quarter', 'q': 'quarter', 'month': 'month', 'mm': 'month',
             'm': 'month', 'week': 'week', 'wk': 'week', 'ww': 'week', 'day': 'day', 'dd': 'day', 'd': 'day'}

# The operators of a FetchXML condition that SQL has no word for, by how many values each takes. In
# SQL they are written as a function the column is compared with, the name of the operator without
# its hyphens: createdon = lastxdays(7), ownerid = equserid()
OPERATOR_VALUE_COUNT = {
    0: """yesterday today tomorrow last-seven-days next-seven-days last-week this-week next-week last-month this-month next-month
          last-year this-year next-year this-fiscal-year this-fiscal-period next-fiscal-year next-fiscal-period last-fiscal-year
          last-fiscal-period eq-userid ne-userid eq-userteams eq-useroruserteams eq-useroruserhierarchy eq-useroruserhierarchyandteams
          eq-businessid ne-businessid eq-userlanguage""".split(),
    1: """on on-or-before on-or-after last-x-hours next-x-hours last-x-days next-x-days last-x-weeks next-x-weeks last-x-months
          next-x-months last-x-years next-x-years olderthan-x-minutes olderthan-x-hours olderthan-x-days olderthan-x-weeks
          olderthan-x-months olderthan-x-years in-fiscal-year in-fiscal-period last-x-fiscal-years last-x-fiscal-periods
          next-x-fiscal-years next-x-fiscal-periods begins-with not-begin-with ends-with not-end-with under eq-or-under not-under
          above eq-or-above""".split(),
    2: 'in-fiscal-period-and-year in-or-before-fiscal-period-and-year in-or-after-fiscal-period-and-year'.split(),
    -1: 'contain-values not-contain-values'.split(),
}
OPERATOR_FUNC = {name.replace('-', ''): (name, count) for count, name_list in OPERATOR_VALUE_COUNT.items() for name in name_list}
# the tables of activities share one primary key; any other table is taken to have {table}id
ACTIVITY_TABLE_SET = set("""activitypointer appointment email fax letter phonecall task socialactivity campaignactivity campaignresponse
serviceappointment recurringappointmentmaster opportunityclose orderclose quoteclose incidentresolution bulkoperation""".split())


class TableLookup:
    """what is known of the tables of a database. The one here knows nothing: names are taken as written"""
    label = ''

    def table(self, logical: str) -> Optional[dict]:
        """{ primaryId, columnSet: set of names or None } of a table, None when it is not known"""
        return None

    @property
    def is_known(self) -> bool:
        """whether table() is to be believed: a table it does not answer is then missing"""
        return False


def sql_translate(sql: str, lookup: Optional[TableLookup] = None) -> dict:
    problem = ProblemList(sql)
    fetch = None
    builder = None
    try:
        select = sql_parse(sql)
        builder = FetchBuilder(sql, select, lookup or TableLookup(), problem)
        fetch = builder.build()
    except SqlError as error:
        problem.add('error', error.text, error.offset, error.length, error.kind)
    except Stop:
        pass
    is_ok = fetch is not None and not problem.is_error
    return {'isOk': is_ok, 'isSqlValid': not any(one['kind'] == 'sql' for one in problem.item_list), 'fetchXml': xml_text(fetch) if is_ok else '', 'problemList': problem.item_list,
            'table': builder.root.table if builder and builder.root else '', 'isAggregate': bool(builder and builder.is_aggregate)}


class Stop(Exception):
    """a part of the statement that cannot be translated: its problem is recorded, the other parts are still read"""


# What a problem may be tagged with, beside its level: said by whoever raises it, drawn by the app as a
# badge (PROBLEM_TAG of app/frontend/src/sql2fetchxml-context.js), never read from its words.
# not-critical: a warning about a guess the usual case bears out; the result is right unless the guess is wrong
TAG_NOT_CRITICAL = 'not-critical'
TAG_LIST = (TAG_NOT_CRITICAL,)


def tag_text(tag_list: Sequence[str]) -> str:
    """the tags of a problem as words after its level, for a text written by the backend: ' (not critical)'"""
    return ''.join(f' ({tag.replace("-", " ")})' for tag in tag_list)


class ProblemList:
    LEVEL_ORDER = {'error': 0, 'warning': 1, 'note': 2}

    def __init__(self, text: str):
        self.text = text
        self._list: List[dict] = []
        self._seen = set()

    def add(self, level: str, text: str, offset: int = 0, length: int = 0, kind: str = '', tag_list: Sequence[str] = ()) -> None:
        """kind: of an error, sql or fetchxml (fetchxml when not said); a warning and a note have none.
        tag_list: tags of TAG_LIST"""
        if (level, text, offset) in self._seen:
            return
        self._seen.add((level, text, offset))
        offset = max(0, min(offset, len(self.text)))
        line_start = self.text.rfind('\n', 0, offset) + 1
        self._list.append({'level': level, 'kind': (kind or 'fetchxml') if level == 'error' else '', 'text': text, 'offset': offset, 'length': max(0, min(length, len(self.text) - offset)),
                           'line': self.text.count('\n', 0, offset) + 1, 'column': offset - line_start + 1, 'tagList': list(tag_list)})

    @property
    def is_error(self) -> bool:
        return any(one['level'] == 'error' for one in self._list)

    @property
    def item_list(self) -> List[dict]:
        return sorted(self._list, key=lambda one: (self.LEVEL_ORDER[one['level']], one['offset']))


class El:
    """an element of the query"""

    def __init__(self, tag: str, attr: Optional[dict] = None, text: Optional[str] = None):
        self.tag = tag
        self.attr = {key: value for key, value in (attr or {}).items() if value is not None}
        self.child_list: List['El'] = []
        self.text = text

    def add(self, child: 'El') -> 'El':
        self.child_list.append(child)
        return child


def _escape(text: str, is_attr: bool) -> str:
    out = str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return out.replace('"', '&quot;').replace('\n', '&#10;').replace('\r', '&#13;').replace('\t', '&#9;') if is_attr else out


def xml_text(el: El, indent: int = 0) -> str:
    pad = '  ' * indent
    head = f'{pad}<{el.tag}' + ''.join(f' {key}="{_escape(value, True)}"' for key, value in el.attr.items())
    if el.text is not None:
        return f'{head}>{_escape(el.text, False)}</{el.tag}>'
    if not el.child_list:
        return f'{head} />'
    return '\n'.join([f'{head}>', *[xml_text(child, indent + 1) for child in el.child_list], f'{pad}</{el.tag}>'])


class Source:
    """a table of the statement: the entity of the query, or a link-entity under another"""

    def __init__(self, table: str, alias: str, parent: Optional['Source'] = None, link_type: str = ''):
        self.table = table
        self.alias = alias
        self.parent = parent
        self.link_type = link_type                 # '' for the entity
        self.link_attr: dict = {}
        self.attr_list: List[El] = []
        self.order_list: List[El] = []
        self.cond_list: List[El] = []              # what its own filter holds
        self.link_list: List['Source'] = []
        self.is_all = False
        self.is_returned = True                    # False: a table only tested (IN, EXISTS): none of its columns is answered

    @property
    def is_root(self) -> bool:
        return self.parent is None

    @property
    def is_inner_path(self) -> bool:
        """inner joined all the way up: a condition on it may stand in its own filter"""
        source = self
        while source.parent is not None:
            if source.link_type != 'inner':
                return False
            source = source.parent
        return True


class FetchBuilder:
    def __init__(self, text: str, select: dict, lookup: TableLookup, problem: ProblemList):
        self.text = text
        self.select = select
        self.lookup = lookup
        self.problem = problem
        self.root: Optional[Source] = None
        self.source_list: List[Source] = []
        self.source_by_name: Dict[str, Source] = {}
        self.is_aggregate = False
        self.is_no_lock = False
        self.root_cond_list: List[El] = []
        self.cond_source: Dict[int, Source] = {}
        # the other table of a condition comparing the columns of two
        self.cond_source_other: Dict[int, Source] = {}
        self.datasource: Optional[str] = None
        # the attributes of the SELECT list, to find what ORDER BY names: [{ item, source, el, key }]
        self.output_list: List[dict] = []
        self.alias_taken = set()

    # ---------- the translation: the part to read first
    def build(self) -> Optional[El]:
        select = self.select
        self.root = self.source_add(select['table'], None, '')
        for join in select['joinList']:
            self.part(self.join_add, join)
        self.is_aggregate = bool(select['groupList']) or any(item['expr']['type'] == 'func' and item['expr']['name'] in AGGREGATE and not item['expr']['isOver']
                                                             for item in select['itemList'])
        self.part(self.select_list)
        self.part(self.where)
        if select['having']:
            self.problem.add('error', 'HAVING cannot be written in FetchXML: it has no filter on what was aggregated. Read the groups and keep those wanted afterwards',
                             select['having']['pos'], select['having']['end'] - select['having']['pos'])
        self.part(self.order_by)
        fetch = El('fetch', self.fetch_attr())
        fetch.add(self.source_el(self.root))
        return fetch

    def part(self, fn, *arg) -> None:
        """one part of the statement translated; a part that cannot be says why and the others go on,
        so every problem of a statement is listed at once"""
        try:
            fn(*arg)
        except Stop:
            pass
        except SqlError as error:
            self.problem.add('error', error.text, error.offset, error.length, error.kind)

    def stop(self, text: str, node: dict, kind: str = 'fetchxml') -> Stop:
        """an error at a node. kind: fetchxml, valid SQL that FetchXML cannot say (most are); sql, the
        statement itself is wrong"""
        self.problem.add('error', text, node.get('pos', 0), node.get('end', node.get('pos', 0) + 1) - node.get('pos', 0), kind)
        return Stop()

    def warn(self, text: str, node: dict, level: str = 'warning', tag_list: Sequence[str] = ()) -> None:
        self.problem.add(level, text, node.get('pos', 0), node.get('end', node.get('pos', 0) + 1) - node.get('pos', 0), tag_list=tag_list)

    def snippet(self, node: dict) -> str:
        text = ' '.join(self.text[node['pos']:node['end']].split())
        return text if len(text) <= 60 else text[:57] + '...'

    # ---------- the tables
    def source_add(self, table: dict, parent: Optional[Source], link_type: str, scope: Optional[dict] = None) -> Source:
        logical = table['name'].lower()
        alias = table['alias'] or table['name']
        by_name = self.source_by_name if scope is None else scope
        if alias.lower() in by_name:
            raise self.stop(f'two tables are called {alias}: give one of them another alias', table, 'sql')
        source = Source(logical, alias, parent, link_type)
        by_name[alias.lower()] = source
        self.alias_taken.add(alias.lower())
        self.source_list.append(source)
        schema = table['partList'][-2].lower() if len(table['partList']) > 1 else ''
        if schema in DATASOURCE_BY_SCHEMA:
            self.datasource = DATASOURCE_BY_SCHEMA[schema]
        elif schema == 'metadata':
            raise self.stop(f'metadata.{table["name"]} is not a table of rows: FetchXML reads data, the metadata is read another way', table)
        if any(hint in ('NOLOCK', 'READUNCOMMITTED') for hint in table['hintList']):
            self.is_no_lock = True
        for hint in table['hintList']:
            if hint not in ('NOLOCK', 'READUNCOMMITTED'):
                self.warn(f'the table hint {hint} has no word in FetchXML and is left out', table, 'note')
        if self.lookup.is_known and self.lookup.table(logical) is None:
            self.warn(f'{self.lookup.label or "the database"} has no table {logical}, by the names read from it', table)
        if parent is not None:
            parent.link_list.append(source)
        return source

    def join_add(self, join: dict) -> None:
        """JOIN b ON b.y = a.x: a link-entity of b under a, from its column y to a's column x. What
        else ON says of b is the filter of the link-entity"""
        kind = join['kind']
        if kind == 'right':
            raise self.stop('RIGHT JOIN cannot be written in FetchXML: start FROM the table kept whole and LEFT JOIN the other', join)
        if kind == 'full':
            raise self.stop('FULL JOIN cannot be written in FetchXML: a link-entity keeps every row of one side only', join)
        if kind == 'cross':
            raise self.stop('CROSS JOIN cannot be written in FetchXML: a link-entity joins on two equal columns', join)
        link_type = 'inner' if kind == 'inner' else 'outer'
        scope_before = dict(self.source_by_name)
        source = self.source_add(join['table'], None, link_type)
        conjunct_list = list(self.conjunct_iter(join['on'], False))
        link = None
        for index, (cond, is_not) in enumerate(conjunct_list):
            pair = None if is_not else self.column_pair(cond)
            if not pair:
                continue
            (one, one_source), (two, two_source) = pair
            if one_source is source and two_source is not source and two_source.alias.lower() in scope_before:
                link = (index, one, two, two_source)
            elif two_source is source and one_source is not source and one_source.alias.lower() in scope_before:
                link = (index, two, one, one_source)
            if link:
                break
        if not link:
            self.source_forget(source)
            raise self.stop(f'the join of {source.alias} needs two equal columns in ON ({source.alias}.column = other.column): FetchXML joins on nothing else', join)
        index, column_own, column_parent, parent = link
        source.parent = parent
        parent.link_list.append(source)
        source.link_attr = {'name': source.table, 'from': column_own['name'].lower(), 'to': column_parent['name'].lower(), 'link-type': link_type, 'alias': source.alias}
        for other, (cond, is_not) in enumerate(conjunct_list):
            if other == index:
                continue
            el = self.cond_el(cond, is_not)
            used = self.source_set_of(el)
            if used <= {source}:
                source.cond_list.append(el)
            elif link_type == 'inner':
                # an inner join keeps the rows its ON accepts: what ON says of another table is said as WHERE says it
                self.cond_place(el)
            else:
                raise self.stop(f'ON of a LEFT JOIN may only test the joined table ({source.alias}): FetchXML cannot test another table there. Move {self.snippet(cond)} to WHERE if that is meant',
                                cond)

    def source_forget(self, source: Source) -> None:
        self.source_by_name.pop(source.alias.lower(), None)
        if source in self.source_list:
            self.source_list.remove(source)

    def column_pair(self, cond: dict):
        """a.x = b.y as ((x, a), (y, b)), else None"""
        if cond['type'] != 'compare' or cond['op'] != '=' or cond['left']['type'] != 'column' or cond['right']['type'] != 'column':
            return None
        return (cond['left'], self.column_source(cond['left'])), (cond['right'], self.column_source(cond['right']))

    def column_source(self, column: dict, scope: Optional[dict] = None, source_inner: Optional[Source] = None) -> Source:
        """the table a column is of. scope, source_inner: the names and the table of a subquery, looked at first"""
        if column['table']:
            key = column['table'].lower()
            visible_list = [*(scope or {}).values(), *self.source_by_name.values()]
            # by its alias; else by its own name, while it has an alias
            found = (scope or {}).get(key) or self.source_by_name.get(key) or next((one for one in visible_list if one.table == key), None)
            if not found:
                raise self.stop(f'no table of the statement is called {column["table"]}', column, 'sql')
            self.column_check(found, column)
            return found
        if source_inner is not None:
            return source_inner
        candidate_list = list(self.source_by_name.values())
        if len(candidate_list) == 1:
            self.column_check(candidate_list[0], column)
            return candidate_list[0]
        name = column['name'].lower()
        known_list = [(one, (self.lookup.table(one.table) or {}).get('columnSet')) for one in candidate_list]
        if all(column_set is not None for one, column_set in known_list):
            owner_list = [one for one, column_set in known_list if name in column_set]
            if len(owner_list) == 1:
                return owner_list[0]
            if len(owner_list) > 1:
                raise self.stop(f'{column["name"]} is a column of {", ".join(one.alias for one in owner_list)}: say which, as {owner_list[0].alias}.{column["name"]}', column, 'sql')
            self.warn(f'no table of the statement has a column {name}, by what was read of them', column)
            return self.root
        self.warn(f'{column["name"]} is taken as a column of {self.root.alias}, the first table: write it as table.{column["name"]} when it is of a joined one', column)
        return self.root

    def column_check(self, source: Source, column: dict) -> None:
        column_set = (self.lookup.table(source.table) or {}).get('columnSet')
        if column_set is not None and column['name'].lower() not in column_set:
            self.warn(f'the table {source.table} has no column {column["name"].lower()}, by what was read of it', column)

    # ---------- the SELECT list
    def select_list(self) -> None:
        if self.is_aggregate:
            self.select_list_aggregate()
            return
        for item in self.select['itemList']:
            self.part(self.select_item, item)
        for source in self.source_list:
            # every column is asked for: a column named again adds nothing, unless it is renamed
            if source.is_all:
                source.attr_list = [el for el in source.attr_list if el.tag == 'all-attributes' or 'alias' in el.attr]

    def select_item(self, item: dict) -> None:
        expr = item['expr']
        if expr['type'] == 'star':
            target_list = [self.source_by_name.get(expr['table'].lower())] if expr['table'] else [one for one in self.source_list if one.is_returned]
            if target_list == [None]:
                raise self.stop(f'no table of the statement is called {expr["table"]}', expr, 'sql')
            for source in target_list:
                if not source.is_all:
                    source.is_all = True
                    source.attr_list.insert(0, El('all-attributes'))
            return
        if expr['type'] != 'column':
            raise self.stop(f'{self.snippet(expr)} is computed: FetchXML answers columns as they are stored. Select the columns and compute afterwards', expr)
        source = self.column_source(expr)
        name = expr['name'].lower()
        alias = item['alias'] if item['alias'] and item['alias'].lower() != name else None
        el = next((one for one in source.attr_list if one.attr.get('name') == name and one.attr.get('alias') == alias), None)
        if not el:
            el = El('attribute', {'name': name, 'alias': alias})
            source.attr_list.append(el)
        self.output_list.append({'item': item, 'source': source, 'el': el, 'key': ('column', id(source), name)})

    # ---------- aggregates
    def aggregate_of(self, expr: dict) -> Optional[str]:
        """the aggregate a function of SQL is in FetchXML, None for anything else"""
        if expr['type'] != 'func' or expr['name'] not in AGGREGATE:
            return None
        if expr['isOver']:
            raise self.stop(f'{self.snippet(expr)} is a window function: FetchXML has none', expr)
        is_row_count = expr['isStar'] or (len(expr['argList']) == 1 and expr['argList'][0]['type'] == 'literal' and expr['argList'][0]['kind'] != 'null')
        if expr['name'] in ('count', 'count_big') and is_row_count and not expr['isDistinct']:
            return 'count'
        return AGGREGATE[expr['name']]

    def group_key_of(self, expr: dict):
        """what a GROUP BY entry groups by: (kind, table, column, date grouping), and its column"""
        if expr['type'] == 'column':
            source = self.column_source(expr)
            return ('column', id(source), expr['name'].lower(), ''), source, expr
        if expr['type'] == 'func' and not expr['isOver']:
            grouping, column = None, None
            if expr['name'] in DATE_GROUP_FUNC and len(expr['argList']) == 1:
                grouping, column = DATE_GROUP_FUNC[expr['name']], expr['argList'][0]
            elif expr['name'] == 'datepart' and len(expr['argList']) == 2 and expr['argList'][0]['type'] == 'column' and not expr['argList'][0]['table']:
                grouping, column = DATE_PART.get(expr['argList'][0]['name'].lower()), expr['argList'][1]
                if not grouping:
                    raise self.stop(f'FetchXML groups dates by year, quarter, month, week or day, not by {expr["argList"][0]["name"]}', expr)
            if grouping and column['type'] == 'column':
                source = self.column_source(column)
                return ('column', id(source), column['name'].lower(), grouping), source, column
        raise self.stop(f'{self.snippet(expr)} is computed: FetchXML groups by a column, or by the year, quarter, month, week or day of a date', expr)

    def alias_new(self, wanted: str) -> str:
        alias, count = wanted, 1
        while alias.lower() in self.alias_taken:
            count += 1
            alias = f'{wanted}_{count}'
        self.alias_taken.add(alias.lower())
        return alias

    def select_list_aggregate(self) -> None:
        """with an aggregate or GROUP BY, every attribute is an aggregate or what the rows are grouped
        by, each under an alias"""
        group_list = []
        for expr in self.select['groupList']:
            try:
                key, source, column = self.group_key_of(expr)
                group_list.append({'key': key, 'source': source, 'column': column, 'expr': expr, 'el': None})
            except Stop:
                pass
        for item in self.select['itemList']:
            self.part(self.select_item_aggregate, item, group_list)
        for group in group_list:
            if group['el'] is None:
                # grouped by and not selected: FetchXML answers it all the same
                self.group_attr(group, None)
                self.warn(f'{self.snippet(group["expr"])} is grouped by, so FetchXML answers it as a column too (as {group["el"].attr["alias"]})', group['expr'], 'note')

    def group_attr(self, group: dict, alias: Optional[str]) -> El:
        key = group['key']
        el = El('attribute', {'name': key[2], 'groupby': 'true', 'dategrouping': key[3] or None,
                              'alias': alias or self.alias_new(key[2] + (f'_{key[3]}' if key[3] else ''))})
        if alias:
            self.alias_taken.add(alias.lower())
        group['el'] = el
        group['source'].attr_list.append(el)
        return el

    def select_item_aggregate(self, item: dict, group_list: List[dict]) -> None:
        expr = item['expr']
        if expr['type'] == 'star':
            raise self.stop('* cannot stand beside an aggregate or GROUP BY: name the columns grouped by', expr, 'sql')
        aggregate = self.aggregate_of(expr)
        if aggregate:
            if aggregate == 'count':
                source = self.root
                name = self.primary_id_of(source, expr)
                wanted = 'count'
            else:
                if len(expr['argList']) != 1 or expr['argList'][0]['type'] != 'column':
                    raise self.stop(f'{self.snippet(expr)} aggregates something computed: FetchXML aggregates one column', expr)
                source = self.column_source(expr['argList'][0])
                name = expr['argList'][0]['name'].lower()
                wanted = f'{name}_{expr["name"] if expr["name"] != "count_big" else "count"}'
            if expr['isDistinct'] and aggregate != 'countcolumn':
                raise self.stop(f'{self.snippet(expr)}: FetchXML counts distinct values (COUNT(DISTINCT column)) and aggregates nothing else distinctly', expr)
            alias = item['alias'] or self.alias_new(wanted)
            self.alias_taken.add(alias.lower())
            el = El('attribute', {'name': name, 'aggregate': aggregate, 'distinct': 'true' if expr['isDistinct'] else None, 'alias': alias})
            source.attr_list.append(el)
            self.output_list.append({'item': item, 'source': source, 'el': el, 'key': ('aggregate', aggregate, id(source), name, expr['isDistinct'])})
            return
        key, source, column = self.group_key_of(expr)
        group = next((one for one in group_list if one['key'] == key), None)
        if not group:
            raise self.stop(f'{self.snippet(expr)} is neither aggregated nor in GROUP BY', expr, 'sql')
        el = group['el'] or self.group_attr(group, item['alias'])
        self.output_list.append({'item': item, 'source': source, 'el': el, 'key': key})

    def primary_id_of(self, source: Source, node: dict) -> str:
        """the column COUNT(*) counts: the primary key of the table, which every row has"""
        known = self.lookup.table(source.table)
        if known and known.get('primaryId'):
            return known['primaryId']
        if source.table in ACTIVITY_TABLE_SET:
            return 'activityid'
        self.warn(f'COUNT(*) is written as the count of {source.table}id, taken to be the primary key of {source.table}: choose a database whose table names were read to have it looked up',
                  node, 'note')
        return f'{source.table}id'

    # ---------- WHERE
    def where(self) -> None:
        if not self.select['where']:
            return
        for cond, is_not in self.conjunct_iter(self.select['where'], False):
            self.part(self.where_conjunct, cond, is_not)

    def where_conjunct(self, cond: dict, is_not: bool) -> None:
        if cond['type'] == 'exists' or (cond['type'] == 'in' and cond.get('select')):
            self.subquery_link(cond, is_not != bool(cond.get('isNot')))
            return
        self.cond_place(self.cond_el(cond, is_not))

    def conjunct_iter(self, cond: dict, is_not: bool):
        """the conditions that must all hold: AND taken apart, NOT (a OR b) too"""
        if cond['type'] == 'not':
            yield from self.conjunct_iter(cond['item'], not is_not)
        elif (cond['type'] == 'and' and not is_not) or (cond['type'] == 'or' and is_not):
            for item in cond['itemList']:
                yield from self.conjunct_iter(item, is_not)
        else:
            yield cond, is_not

    def cond_place(self, el: El) -> None:
        """where a condition of WHERE stands: in the filter of the one table it tests when that table
        is inner joined all the way up, else in the filter of the entity, naming the table it tests
        (entityname), which is tested after the join as WHERE is"""
        used = self.source_set_of(el)
        only = next(iter(used)) if len(used) == 1 else None
        if only is not None and not only.is_root and only.is_inner_path:
            only.cond_list.append(el)
            return
        self.entity_name_set(el)
        self.root_cond_list.append(el)

    def source_set_of(self, el: El) -> set:
        if el.tag == 'condition':
            other = self.cond_source_other.get(id(el))
            return {self.cond_source[id(el)], other} if other else {self.cond_source[id(el)]}
        out = set()
        for child in el.child_list:
            out |= self.source_set_of(child)
        return out

    def entity_name_set(self, el: El) -> None:
        if el.tag == 'condition':
            source = self.cond_source[id(el)]
            if not source.is_root:
                el.attr = {'entityname': source.alias, **el.attr}
            return
        for child in el.child_list:
            self.entity_name_set(child)

    def cond_el(self, cond: dict, is_not: bool, scope: Optional[dict] = None, source_inner: Optional[Source] = None) -> El:
        """a condition of SQL as a filter or a condition. is_not: its opposite is wanted (NOT is
        pushed down to the conditions, each said by its opposite operator)"""
        kind = cond['type']
        if kind == 'not':
            return self.cond_el(cond['item'], not is_not, scope, source_inner)
        if kind in ('and', 'or'):
            filter_type = kind if not is_not else ('or' if kind == 'and' else 'and')
            el = El('filter', {'type': filter_type})
            for item in cond['itemList']:
                child = self.cond_el(item, is_not, scope, source_inner)
                if child.tag == 'filter' and child.attr.get('type') == filter_type:
                    el.child_list.extend(child.child_list)
                else:
                    el.add(child)
            return el
        if kind == 'exists' or (kind == 'in' and cond.get('select')):
            raise self.stop(f'{self.snippet(cond)}: a query inside a condition is translated only where every condition must hold (joined by AND at the top of WHERE)', cond)
        resolve = lambda column: self.column_source(column, scope, source_inner)  # noqa: E731
        if kind == 'compare':
            return self.cond_compare(cond, is_not, resolve)
        column = cond['expr']
        if column['type'] != 'column':
            raise self.stop(f'{self.snippet(column)} is computed: a FetchXML condition tests a column as it is stored', column)
        source = resolve(column)
        if kind == 'null':
            return self.condition(source, column, 'not-null' if cond['isNot'] != is_not else 'null')
        if kind == 'like':
            if cond['escape']:
                raise self.stop('LIKE ... ESCAPE cannot be written in FetchXML', cond['escape'])
            if cond['pattern']['type'] != 'literal' or cond['pattern']['kind'] != 'string':
                raise self.stop('LIKE is followed by a pattern written as a text', cond['pattern'])
            return self.condition(source, column, 'not-like' if cond['isNot'] != is_not else 'like', value=cond['pattern']['value'])
        if kind == 'between':
            return self.condition(source, column, 'not-between' if cond['isNot'] != is_not else 'between',
                                  value_list=[self.value_of(cond['low']), self.value_of(cond['high'])])
        if kind == 'in':
            return self.condition(source, column, 'not-in' if cond['isNot'] != is_not else 'in', value_list=[self.value_of(item) for item in cond['itemList']])
        raise self.stop(f'{self.snippet(cond)} cannot be written in FetchXML', cond)

    def cond_compare(self, cond: dict, is_not: bool, resolve) -> El:
        operator = COMPARE_OPERATOR[cond['op']]
        left, right = cond['left'], cond['right']
        if left['type'] != 'column' and right['type'] == 'column':
            left, right = right, left
            operator = OPERATOR_FLIP.get(operator, operator)
        if left['type'] != 'column':
            raise self.stop(f'{self.snippet(left)} is computed: a FetchXML condition compares a column, as it is stored, with a value', left)
        source = resolve(left)
        if right['type'] == 'func' and right['name'] in OPERATOR_FUNC:
            # a FetchXML operator written as a function: createdon = lastxdays(7)
            name, count = OPERATOR_FUNC[right['name']]
            if operator not in ('eq', 'ne'):
                raise self.stop(f'{right["name"]}() is the FetchXML operator {name}: a column is compared with it by = only', cond)
            if (operator == 'ne') != is_not:
                if name not in OPERATOR_NOT:
                    raise self.stop(f'the FetchXML operator {name} has no opposite: {self.snippet(cond)} cannot be said', cond)
                name = OPERATOR_NOT[name]
            if count >= 0 and len(right['argList']) != count:
                raise self.stop(f'{right["name"]}() takes {count} value{"" if count == 1 else "s"}: it is the FetchXML operator {name}', right, 'sql')
            value_list = [self.value_of(arg) for arg in right['argList']]
            if count == 1:
                return self.condition(source, left, name, value=value_list[0])
            return self.condition(source, left, name, value_list=value_list if count != 0 else None)
        if is_not:
            operator = OPERATOR_NOT[operator]
        if right['type'] == 'column' and not right['table'] and right['name'].upper() == 'CURRENT_USER':
            if operator not in ('eq', 'ne'):
                raise self.stop('CURRENT_USER is compared by = or <>: it is the FetchXML operator eq-userid', cond)
            return self.condition(source, left, 'eq-userid' if operator == 'eq' else 'ne-userid')
        if right['type'] == 'column':
            other = resolve(right)
            self.warn('a column compared with a column is written with valueof, which Dataverse online understands; an on-premises server may refuse it', cond, 'note')
            if other is source:
                return self.condition(source, left, operator, value_of=right['name'].lower())
            if other.is_root:
                # the entity has no alias to name: its column is the one tested, the other the value
                source, other, left, right, operator = other, source, right, left, OPERATOR_FLIP.get(operator, operator)
            el = self.condition(source, left, operator, value_of=f'{other.alias}.{right["name"].lower()}')
            self.cond_source_other[id(el)] = other
            return el
        if right['type'] == 'literal' and right['kind'] == 'null':
            raise self.stop(f'{self.snippet(cond)} is never true in SQL: write IS NULL or IS NOT NULL', cond, 'sql')
        return self.condition(source, left, operator, value=self.value_of(right))

    def value_of(self, node: dict) -> str:
        if node['type'] == 'literal' and node['kind'] != 'null':
            return str(node['value'])
        if node['type'] == 'param':
            self.warn(f'the parameter {node["name"]} is written as it is: put its value in its place before the query is sent', node)
            return node['name']
        if node['type'] == 'func' and node['name'] in ('getdate', 'getutcdate', 'sysdatetime', 'sysutcdatetime', 'current_timestamp', 'dateadd', 'datediff'):
            raise self.stop(f'{self.snippet(node)} is computed: FetchXML has operators for dates in its place, written as functions: createdon = today(), '
                            'createdon = lastxdays(7), createdon = olderthanxmonths(3)', node)
        raise self.stop(f'{self.snippet(node)} is computed: a FetchXML condition compares a column with a value written out', node)

    def condition(self, source: Source, column: dict, operator: str, value: Optional[str] = None, value_list: Optional[List[str]] = None, value_of: Optional[str] = None) -> El:
        el = El('condition', {'attribute': column['name'].lower(), 'operator': operator, 'value': value, 'valueof': value_of})
        for one in value_list or []:
            el.add(El('value', text=one))
        self.cond_source[id(el)] = source
        if operator in OPERATOR_NULL_KEPT and value_of is None:
            filled = El('condition', {'attribute': el.attr['attribute'], 'operator': 'not-null'})
            self.cond_source[id(filled)] = source
            both = El('filter', {'type': 'and'})
            both.child_list = [el, filled]
            return both
        return el

    # ---------- a query inside WHERE: IN (SELECT ...), EXISTS (SELECT ...)
    def subquery_link(self, cond: dict, is_not: bool) -> None:
        """the rows having (or not having) a row of another table: a link-entity that tests without
        answering columns. Not having one is an outer join whose row is missing"""
        sub = cond['select']
        for key, word in (('joinList', 'JOIN'), ('groupList', 'GROUP BY'), ('having', 'HAVING'), ('top', 'TOP'), ('offset', 'OFFSET')):
            if sub[key]:
                raise self.stop(f'a query inside a condition reads one table with WHERE: its {word} cannot be written in FetchXML', sub)
        scope: Dict[str, Source] = {}
        source = self.source_add(sub['table'], None, 'in', scope)
        source.is_returned = False
        conjunct_list = list(self.conjunct_iter(sub['where'], False)) if sub['where'] else []
        if cond['type'] == 'in':
            if cond['expr']['type'] != 'column':
                raise self.stop(f'{self.snippet(cond["expr"])} is computed: IN (SELECT ...) tests a column', cond['expr'])
            item = sub['itemList'][0]['expr'] if len(sub['itemList']) == 1 else None
            if not item or item['type'] != 'column':
                raise self.stop('the query of IN selects one column: the one compared', sub)
            parent, column_parent, column_own = self.column_source(cond['expr']), cond['expr'], item
            self.column_source(item, scope, source)
            link_type = 'in'
        else:
            link = None
            for index, (inner, inner_not) in enumerate(conjunct_list):
                if inner_not or inner['type'] != 'compare' or inner['op'] != '=' or inner['left']['type'] != 'column' or inner['right']['type'] != 'column':
                    continue
                left_source = self.column_source(inner['left'], scope, source)
                right_source = self.column_source(inner['right'], scope, source)
                if left_source is source and right_source is not source:
                    link = (index, inner['left'], inner['right'], right_source)
                elif right_source is source and left_source is not source:
                    link = (index, inner['right'], inner['left'], left_source)
                if link:
                    break
            if not link:
                raise self.stop(f'EXISTS needs, in the WHERE of its query, a column of {source.alias} equal to a column of a table outside it: that is what FetchXML joins on', cond)
            index, column_own, column_parent, parent = link
            del conjunct_list[index]
            link_type = 'exists'
        if is_not:
            # its alias is named by the condition of the entity: it must be the only one of that name
            link_type = 'outer'
            if source.alias.lower() in self.source_by_name or sum(1 for one in self.source_list if one.alias.lower() == source.alias.lower()) > 1:
                source.alias = self.alias_new(source.alias)
        source.link_type = link_type
        source.parent = parent
        parent.link_list.append(source)
        source.link_attr = {'name': source.table, 'from': column_own['name'].lower(), 'to': column_parent['name'].lower(), 'link-type': link_type,
                            'alias': source.alias if is_not else None}
        for inner, inner_not in conjunct_list:
            el = self.cond_el(inner, inner_not, scope, source)
            if not self.source_set_of(el) <= {source}:
                raise self.stop(f'{self.snippet(inner)} tests a table outside the query it stands in: only the two equal columns may', inner)
            source.cond_list.append(el)
        if is_not:
            missing = self.condition(source, column_own, 'null')
            self.entity_name_set(missing)
            self.root_cond_list.append(missing)
            if cond['type'] == 'in':
                self.warn('NOT IN (SELECT ...) is written as the rows with no such row in the other table: unlike SQL, a NULL among the values of the query does not empty the answer',
                          cond, 'note')
        else:
            self.warn(f'{"IN (SELECT ...)" if link_type == "in" else "EXISTS"} is written as a link-entity of link-type {link_type}, which Dataverse online understands; '
                      'an on-premises server may refuse it', cond, 'note')

    # ---------- ORDER BY
    def order_by(self) -> None:
        entry_list = []
        for order in self.select['orderList']:
            try:
                entry_list.append(self.order_entry(order))
            except Stop:
                pass
        # the orders of the entity come first in FetchXML: an order of a joined table standing before
        # one of the entity must be written on the entity, naming its table
        last_root = max([index for index, entry in enumerate(entry_list) if entry['source'].is_root], default=-1)
        for index, entry in enumerate(entry_list):
            source, attr = entry['source'], entry['attr']
            if not source.is_root and index < last_root and not self.is_aggregate:
                self.root.order_list.append(El('order', {'entityname': source.alias, **attr}))
                self.warn('an order by a joined table standing before one by the first table is written with entityname, which Dataverse online understands; an on-premises server may refuse it',
                          entry['node'], 'note')
            else:
                source.order_list.append(El('order', attr))

    def order_entry(self, order: dict) -> dict:
        expr = order['expr']
        descending = 'true' if order['isDesc'] else None
        output = None
        if expr['type'] == 'literal' and expr['kind'] == 'number':
            # ORDER BY 2: the second of the SELECT list
            index = int(expr['value']) if expr['value'].isdigit() else 0
            output = next((one for one in self.output_list if one['item'] is (self.select['itemList'][index - 1] if 0 < index <= len(self.select['itemList']) else None)), None)
            if not output:
                raise self.stop(f'ORDER BY {expr["value"]} names no column of the SELECT list that FetchXML answers', expr, 'sql')
        elif expr['type'] == 'column' and not expr['table']:
            output = next((one for one in self.output_list if one['item']['alias'] and one['item']['alias'].lower() == expr['name'].lower()), None)
        if not output and self.is_aggregate:
            aggregate = self.aggregate_of(expr)
            if aggregate == 'count':
                key_start = ('aggregate', 'count')
                output = next((one for one in self.output_list if one['key'][:2] == key_start), None)
            elif aggregate and len(expr['argList']) == 1 and expr['argList'][0]['type'] == 'column':
                key = ('aggregate', aggregate, id(self.column_source(expr['argList'][0])), expr['argList'][0]['name'].lower(), expr['isDistinct'])
                output = next((one for one in self.output_list if one['key'] == key), None)
            else:
                key = self.group_key_of(expr)[0]
                output = next((one for one in self.output_list if one['key'] == key), None)
                if not output:
                    # grouped by, not selected: its attribute was added with an alias of its own
                    for source in self.source_list:
                        for el in source.attr_list:
                            if el.attr.get('groupby') and (('column', id(source), el.attr['name'], el.attr.get('dategrouping') or '') == key):
                                return {'source': source, 'attr': {'alias': el.attr['alias'], 'descending': descending}, 'node': expr}
            if not output:
                raise self.stop(f'{self.snippet(expr)}: with aggregates, FetchXML orders by what the SELECT list answers. Add it there', expr)
        if output and self.is_aggregate:
            return {'source': output['source'], 'attr': {'alias': output['el'].attr['alias'], 'descending': descending}, 'node': expr}
        if output:
            return {'source': output['source'], 'attr': {'attribute': output['el'].attr['name'], 'descending': descending}, 'node': expr}
        if expr['type'] != 'column':
            raise self.stop(f'{self.snippet(expr)} is computed: FetchXML orders by a column as it is stored', expr)
        return {'source': self.column_source(expr), 'attr': {'attribute': expr['name'].lower(), 'descending': descending}, 'node': expr}

    # ---------- the fetch element and the elements of the tables
    def fetch_attr(self) -> dict:
        select = self.select
        attr: dict = {}
        if select['top']:
            attr['top'] = self.number_of(select['top'], 'TOP')
            if attr['top'].isdigit() and int(attr['top']) > TOP_MAX:
                self.warn(f'top is at most {TOP_MAX} in FetchXML: for more rows leave TOP out and read page after page', select['top'])
        if select['offset'] is not None:
            offset_node = select['offset']
            if select['fetch'] is None:
                self.problem.add('error', 'OFFSET without FETCH NEXT cannot be written in FetchXML: it reads pages of a given size', offset_node['pos'], 6)
            else:
                offset, count = self.number_of(offset_node, 'OFFSET'), self.number_of(select['fetch'], 'FETCH NEXT')
                if offset.isdigit() and count.isdigit() and int(count) > 0 and int(offset) % int(count) == 0:
                    attr['count'] = count
                    attr['page'] = str(int(offset) // int(count) + 1)
                    if int(count) > TOP_MAX:
                        self.warn(f'a page is at most {TOP_MAX} rows in FetchXML', select['fetch'])
                else:
                    self.problem.add('error', 'FetchXML reads whole pages: OFFSET must be a multiple of the rows fetched (OFFSET 50 ROWS FETCH NEXT 25 ROWS ONLY is page 3 of 25)',
                                     offset_node['pos'], select['fetch']['end'] - offset_node['pos'])
                if select['top']:
                    self.problem.add('error', 'TOP and OFFSET ... FETCH cannot stand together', select['top']['pos'], 3, 'sql')
        if select['isDistinct']:
            attr['distinct'] = 'true'
        if self.is_aggregate:
            attr['aggregate'] = 'true'
        if self.is_no_lock:
            attr['no-lock'] = 'true'
        if self.datasource:
            attr['datasource'] = self.datasource
        hint_list = []
        for option in select['optionList']:
            hint = OPTION_HINT.get(option['text'].replace(' ', '').upper())
            if hint:
                hint_list.append(hint)
            else:
                self.warn(f'OPTION ({option["text"]}) has no word in FetchXML and is left out', option, 'note')
        if hint_list:
            attr['options'] = ','.join(hint_list)
        return attr

    def number_of(self, node: dict, what: str) -> str:
        if node['type'] == 'param':
            self.warn(f'the parameter {node["name"]} is written as it is: put its value in its place before the query is sent', node)
            return node['name']
        if node['type'] == 'literal' and node['kind'] == 'number' and str(node['value']).isdigit():
            return str(node['value'])
        raise self.stop(f'{what} is followed by a whole number', node, 'sql')

    def source_el(self, source: Source) -> El:
        el = El('entity', {'name': source.table}) if source.is_root else El('link-entity', source.link_attr)
        el.child_list.extend(source.attr_list)
        el.child_list.extend(source.order_list)
        cond_list = self.root_cond_list if source.is_root else source.cond_list
        if len(cond_list) == 1 and cond_list[0].tag == 'filter':
            el.add(cond_list[0])
        elif cond_list:
            both = el.add(El('filter', {'type': 'and'}))
            for one in cond_list:
                both.child_list.extend(one.child_list if one.tag == 'filter' and one.attr.get('type') == 'and' else [one])
        for link in source.link_list:
            el.add(self.source_el(link))
        return el
