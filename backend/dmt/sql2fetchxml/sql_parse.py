"""A SELECT statement read into a tree (doc/s2f_impl_translate.md).

Written for this tool from the grammar of T-SQL's SELECT; it reads more than FetchXML can say (CASE,
arithmetic, HAVING, subqueries), so that what cannot be translated is refused where it stands, by its
name, rather than as a syntax error.

    sql_parse(text) -> select        raises SqlError(text, offset, length): what is not SQL; and its
                                     kind FetchXmlLimit: SQL that FetchXML has no way to say
    sql_parse_wide(text) -> select   the same statement read as widely as T-SQL writes it, for what
                                     computes the rest itself (tsql2csharp, doc/s2f_impl_tsql2csharp.md):
                                     WITH (cteList), a query in FROM (table.select). What it has no
                                     rule for is a ConvertLimit

    select   { type: select, isDistinct, top, itemList: [{ expr, alias }], table, joinList: [{ kind, table, on }],
               where, groupList, having, orderList: [{ expr, isDesc }], offset, fetch, hintList, optionList }
    table    { name, alias, hintList, select, pivot, func }  name: the last part of a.b.c, as written; select: a query in FROM
             func: a function answering rows, called by APPLY (join kind apply, isOuter): STRING_SPLIT(text, ',') alias
             pivot { table, agg, valueColumn, forColumn, valueList: [{ name }] }: table PIVOT ( agg(value) FOR column IN ([a], ...) ) alias
    expr     column { table, name } | star { table } | literal { kind: string | number | null, value }
             | param { name } | func { name, argList, isStar, isDistinct, isOver, over } | binary { op, left, right }
             over { partitionList, orderList: [{ expr, isDesc }], frame }: what stands in OVER ( ... ), frame as written
             | unary { op, operand } | case { operand, whenList: [{ when, then }], else }
             | cast { expr, typeName, typeArgList, style } (CAST and CONVERT) | subquery { select }
    cond     and | or { itemList } | not { item } | compare { op, left, right } | in { expr, itemList | select, isNot }
             | like { expr, pattern, isNot } | between { expr, low, high, isNot } | null { expr, isNot } | exists { select }

Every node says where it stands in the text (pos, end), so a problem points at it.
"""
from __future__ import annotations

import re
from typing import List, Optional


class SqlError(Exception):
    """kind: sql, the statement is not SQL as it can be read; fetchxml, it is SQL, and FetchXML
    cannot say it (FetchXmlLimit)"""
    kind = 'sql'

    def __init__(self, text: str, offset: int, length: int = 1):
        super().__init__(text)
        self.text = text
        self.offset = offset
        self.length = max(1, length)


class FetchXmlLimit(SqlError):
    """valid SQL that FetchXML has no way to say: refused where it stands, by its name"""
    kind = 'fetchxml'


class ConvertLimit(SqlError):
    """valid T-SQL that the conversion reading it widely has no rule for: flagged where it stands, never guessed"""
    kind = 'convert'


class Token:
    __slots__ = ('kind', 'text', 'value', 'offset', 'length')

    def __init__(self, kind: str, text: str, value, offset: int):
        self.kind = kind          # word | name | string | number | param | op | end
        self.text = text          # as written
        self.value = value        # a word in capitals; a name or a string without its quotes
        self.offset = offset
        self.length = len(text)

    @property
    def end(self) -> int:
        return self.offset + self.length


_TOKEN = re.compile(r"""
    (?P<space>\s+)
  | (?P<comment>--[^\n]*)
  | (?P<string>[Nn]?'(?:[^']|'')*')
  | (?P<bracket>\[(?:[^\]]|\]\])*\])
  | (?P<dquote>"(?:[^"]|"")*")
  | (?P<backtick>`[^`]*`)
  | (?P<number>0[xX][0-9A-Fa-f]+|\d+\.\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\d+(?:[eE][+-]?\d+)?)
  | (?P<param>@@?[A-Za-z_#][\w#$@]*)
  | (?P<word>[A-Za-z_#\u0080-￿][\w#$@\u0080-￿]*)
  | (?P<op><>|!=|<=|>=|!<|!>|[-+*/%=<>(),.;])
""", re.X | re.S)


def sql_token_list(text: str, comment_list: Optional[list] = None) -> List[Token]:
    """comment_list: filled with the comments of the text, (offset, text without its marks)"""
    out: List[Token] = []
    offset = 0
    while offset < len(text):
        if text.startswith('/*', offset):
            # a comment may hold anything, a quote too, and another comment: T-SQL ends it where its own */ stands
            end = _comment_end(text, offset)
            if end < 0:
                raise SqlError('a comment that never ends: */ is missing', offset, len(text) - offset)
            if comment_list is not None:
                comment_list.append((offset, text[offset + 2:end - 2].strip()))
            offset = end
            continue
        found = _TOKEN.match(text, offset)
        if not found:
            char = text[offset]
            if char == "'":
                raise SqlError('a text that never ends: its closing quote is missing', offset, len(text) - offset)
            if char in '["`':
                raise SqlError('a quoted name that never ends', offset, len(text) - offset)
            raise SqlError(f'{char!r} is not part of SQL', offset)
        kind = found.lastgroup
        raw = found.group()
        if kind == 'string':
            body = raw[2:-1] if raw[0] in 'Nn' else raw[1:-1]
            out.append(Token('string', raw, body.replace("''", "'"), offset))
        elif kind == 'bracket':
            out.append(Token('name', raw, raw[1:-1].replace(']]', ']'), offset))
        elif kind == 'dquote':
            out.append(Token('name', raw, raw[1:-1].replace('""', '"'), offset))
        elif kind == 'backtick':
            out.append(Token('name', raw, raw[1:-1], offset))
        elif kind == 'word':
            out.append(Token('word', raw, raw.upper(), offset))
        elif kind in ('number', 'param', 'op'):
            out.append(Token(kind, raw, raw, offset))
        elif kind == 'comment' and comment_list is not None:
            comment_list.append((offset, raw[2:].strip()))
        offset = found.end()
    out.append(Token('end', '', '', len(text)))
    return out


def _comment_end(text: str, start: int) -> int:
    """where the comment that starts with /* at start ends, -1 when it never does"""
    depth = 0
    index = start
    while index < len(text) - 1:
        pair = text[index:index + 2]
        if pair == '/*':
            depth += 1
            index += 2
        elif pair == '*/':
            depth -= 1
            index += 2
            if depth == 0:
                return index
        else:
            index += 1
    return -1


# the words that are never a name written without quotes: where one stands, an alias ends
RESERVED = set("""SELECT FROM WHERE GROUP BY HAVING ORDER UNION EXCEPT INTERSECT JOIN INNER LEFT RIGHT FULL OUTER CROSS
ON AND OR NOT IN IS NULL LIKE BETWEEN AS ASC DESC OFFSET FETCH OPTION WITH TOP DISTINCT ALL EXISTS CASE WHEN THEN ELSE
END FOR INTO ESCAPE APPLY PIVOT UNPIVOT LIMIT OVER SET VALUES INSERT UPDATE DELETE MERGE""".split())
COMPARE_OP = ('=', '<>', '!=', '<', '<=', '>', '>=', '!<', '!>')
# what starts a T-SQL batch rather than a statement: variables, a statement built as text and run
STATEMENT_BATCH = {'DECLARE', 'SET', 'EXEC', 'EXECUTE'}
STATEMENT_OTHER = {'INSERT': 'INSERT', 'UPDATE': 'UPDATE', 'DELETE': 'DELETE', 'MERGE': 'MERGE', 'CREATE': 'CREATE', 'ALTER': 'ALTER',
                   'DROP': 'DROP', 'EXEC': 'EXEC', 'EXECUTE': 'EXECUTE', 'DECLARE': 'DECLARE', 'SET': 'SET', 'TRUNCATE': 'TRUNCATE'}


def sql_parse(text: str) -> dict:
    """the one SELECT statement of the text"""
    parser = _Parser(sql_token_list(text))
    select = parser.statement()
    return select


def sql_parse_wide(text: str, comment_list: Optional[list] = None) -> dict:
    """the one SELECT statement of the text, read as widely as T-SQL writes it: a common table
    expression (cteList of the select), a query in FROM (select of a table)"""
    return _Parser(sql_token_list(text, comment_list), is_wide=True).statement()


def sql_parse_expr(token_list: List[Token]) -> dict:
    """one expression, of tokens already read (the value a variable of a batch is given)"""
    parser = _Parser([*token_list, Token('end', '', '', token_list[-1].end if token_list else 0)], is_wide=True)
    expr = parser.expr()
    rest = parser.peek()
    if rest.kind != 'end':
        raise SqlError(f'{rest.text!r} was not expected here', rest.offset, rest.length)
    return expr


class _Parser:
    def __init__(self, token_list: List[Token], is_wide: bool = False):
        self.token_list = token_list
        self.index = 0
        # read for a conversion that computes what FetchXML cannot say: what FetchXML alone refuses is read
        self.is_wide = is_wide

    def limit(self, text: str, offset: int, length: int = 1, wide: str = '') -> SqlError:
        """what FetchXML cannot say; read widely, what the conversion has no rule for (wide: said its way)"""
        return ConvertLimit(wide or text, offset, length) if self.is_wide else FetchXmlLimit(text, offset, length)

    # ---------- the statement: the part to read first
    def statement(self) -> dict:
        start = self.peek()
        if start.kind == 'end':
            raise SqlError('there is no SQL to translate', 0)
        cte_list = []
        if self.at_word('WITH'):
            if not self.is_wide:
                raise FetchXmlLimit('a common table expression (WITH ... AS) cannot be written in FetchXML: write the query on its tables', start.offset, start.length)
            cte_list = self.cte_list()
        if start.kind == 'word' and start.value in STATEMENT_BATCH:
            raise FetchXmlLimit(f'{start.value} makes this a T-SQL batch: variables and a statement built as text and run by EXEC are '
                                'SQL Server\'s own, which FetchXML (and Dataverse) has no way to run. One SELECT statement is translated here; '
                                'T-SQL to C# takes the batch as it is, and writes it as a program running the FetchXML queries it needs', start.offset, start.length)
        if start.kind == 'word' and start.value in STATEMENT_OTHER:
            raise FetchXmlLimit(f'only SELECT is translated: FetchXML reads rows, {start.value} is not a query', start.offset, start.length)
        select = self.select()
        select['cteList'] = cte_list
        while self.take_op(';'):
            pass
        rest = self.peek()
        if rest.kind != 'end':
            if rest.kind == 'word' and rest.value in ('SELECT', *STATEMENT_OTHER):
                raise self.limit('one statement is translated at a time: a FetchXML query is one SELECT', rest.offset, rest.length,
                                 'one SELECT is converted: the program written from it answers one result')
            raise SqlError(f'{rest.text!r} was not expected here', rest.offset, rest.length)
        return select

    def cte_list(self) -> list:
        """WITH name [(column, ...)] AS ( select ), ..."""
        self.next()
        out = []
        while True:
            start = self.peek()
            name = self.name_take('the name of a common table expression')
            column_list = []
            if self.take_op('('):
                column_list = self.list_of(lambda: self.name_take('the name of a column'))
                self.expect_op(')')
            self.expect_word('AS')
            self.expect_op('(')
            select = self.select()
            close = self.expect_op(')')
            out.append({'name': name, 'columnList': column_list, 'select': select, 'pos': start.offset, 'end': close.end})
            if not self.take_op(','):
                return out

    def select(self) -> dict:
        start = self.expect_word('SELECT')
        node = {'type': 'select', 'pos': start.offset, 'isDistinct': False, 'top': None, 'itemList': [], 'table': None, 'joinList': [], 'where': None,
                'groupList': [], 'having': None, 'orderList': [], 'offset': None, 'fetch': None, 'hintList': [], 'optionList': []}
        if self.take_word('DISTINCT'):
            node['isDistinct'] = True
        else:
            self.take_word('ALL')
        if self.at_word('TOP'):
            node['top'] = self.top()
        node['itemList'] = self.list_of(self.select_item)
        if self.at_word('INTO'):
            raise self.limit('SELECT ... INTO writes a table: FetchXML only reads', self.peek().offset, 4, 'SELECT ... INTO writes a table: what writes is written by hand')
        if not self.at_word('FROM'):
            token = self.peek()
            raise SqlError('FROM is missing: a FetchXML query reads the rows of a table', token.offset, token.length)
        self.next()
        node['table'] = self.table_ref()
        if self.at_op(','):
            raise self.limit('tables listed with a comma cannot be translated: join them with JOIN ... ON', self.peek().offset, 1,
                             'tables listed with a comma have no rule yet: join them with JOIN ... ON')
        while True:
            join = self.join()
            if not join:
                break
            node['joinList'].append(join)
        if self.take_word('WHERE'):
            node['where'] = self.cond()
        if self.at_word('GROUP'):
            self.next()
            self.expect_word('BY')
            node['groupList'] = self.list_of(self.expr)
        if self.at_word('HAVING'):
            token = self.next()
            node['having'] = {'pos': token.offset, 'end': token.end, 'cond': self.cond()}
        if self.at_word('ORDER'):
            self.next()
            self.expect_word('BY')
            node['orderList'] = self.list_of(self.order_item)
        if self.at_word('OFFSET'):
            token = self.next()
            node['offset'] = self.expr()
            node['offset']['pos'] = token.offset
            if not (self.take_word('ROWS') or self.take_word('ROW')):
                raise SqlError('OFFSET is followed by a number and ROWS', self.peek().offset, self.peek().length)
            if self.take_word('FETCH'):
                if not (self.take_word('NEXT') or self.take_word('FIRST')):
                    raise SqlError('FETCH is followed by NEXT', self.peek().offset, self.peek().length)
                node['fetch'] = self.expr()
                if not (self.take_word('ROWS') or self.take_word('ROW')):
                    raise SqlError('FETCH NEXT is followed by a number and ROWS ONLY', self.peek().offset, self.peek().length)
                self.expect_word('ONLY')
        if self.at_word('LIMIT'):
            token = self.peek()
            raise SqlError('LIMIT is not T-SQL: write SELECT TOP n, or OFFSET ... FETCH NEXT ...', token.offset, token.length)
        if self.at_word('OPTION'):
            self.next()
            self.expect_op('(')
            node['optionList'] = self.list_of(self.option_item)
            self.expect_op(')')
        for word in ('UNION', 'EXCEPT', 'INTERSECT'):
            if self.at_word(word):
                token = self.peek()
                raise self.limit(f'{word} joins the rows of two queries: a FetchXML query is one SELECT. Translate each and join their rows afterwards', token.offset, token.length,
                                 f'{word} has no rule yet: convert each SELECT and join their rows by hand')
        if self.at_word('FOR'):
            token = self.peek()
            raise self.limit('FOR XML / FOR JSON shapes the answer: FetchXML answers rows', token.offset, token.length, 'FOR XML / FOR JSON has no rule: the program answers rows')
        node['end'] = self.token_list[self.index - 1].end
        return node

    # ---------- the parts of a statement
    def top(self) -> dict:
        start = self.next()
        is_paren = self.take_op('(')
        token = self.peek()
        if token.kind not in ('number', 'param'):
            raise SqlError('TOP is followed by a number', token.offset, token.length)
        self.next()
        if is_paren:
            self.expect_op(')')
        if self.at_word('PERCENT'):
            raise self.limit('TOP ... PERCENT cannot be written in FetchXML: it takes a number of rows', self.peek().offset, 7, 'TOP ... PERCENT has no rule yet')
        if self.at_word('WITH'):
            raise self.limit('TOP ... WITH TIES cannot be written in FetchXML', self.peek().offset, 4, 'TOP ... WITH TIES has no rule yet')
        return {'type': 'param' if token.kind == 'param' else 'literal', 'kind': 'number', 'value': token.text, 'name': token.text, 'pos': start.offset, 'end': self.token_list[self.index - 1].end}

    def select_item(self) -> dict:
        start = self.peek()
        expr = self.expr()
        alias = self.alias_take()
        return {'expr': expr, 'alias': alias, 'pos': start.offset, 'end': self.token_list[self.index - 1].end}

    def alias_take(self) -> Optional[str]:
        """[AS] alias: a name, a quoted name, a text"""
        if self.take_word('AS'):
            token = self.next()
            if token.kind not in ('word', 'name', 'string'):
                raise SqlError('AS is followed by a name', token.offset, token.length)
            return token.text if token.kind == 'word' else token.value
        token = self.peek()
        if token.kind in ('name', 'string') or (token.kind == 'word' and token.value not in RESERVED):
            self.next()
            return token.text if token.kind == 'word' else token.value
        return None

    def table_ref(self) -> dict:
        start = self.peek()
        if self.at_op('('):
            if not self.is_wide:
                raise FetchXmlLimit('a query in FROM (a derived table) cannot be written in FetchXML: name a table', start.offset)
            self.next()
            select = self.select()
            self.expect_op(')')
            alias = self.alias_take()
            if not alias:
                raise SqlError('a query in FROM is given a name: ( SELECT ... ) AS name', self.peek().offset, self.peek().length)
            return self.pivot_take({'name': alias, 'partList': [alias], 'alias': alias, 'hintList': [], 'select': select, 'pivot': None, 'pos': start.offset,
                                    'end': self.token_list[self.index - 1].end})
        part_list = [self.name_take('the name of a table')]
        while self.take_op('.'):
            part_list.append(self.name_take('the name of a table'))
        if self.at_op('('):
            raise self.limit('a function in FROM cannot be written in FetchXML: name a table', self.peek().offset, 1, 'a function in FROM has no rule: name a table')
        node = {'name': part_list[-1], 'partList': part_list, 'alias': None, 'hintList': [], 'select': None, 'pivot': None, 'pos': start.offset, 'end': self.token_list[self.index - 1].end}
        self.hint_take(node)
        node['alias'] = self.alias_take()
        self.hint_take(node)
        node['end'] = self.token_list[self.index - 1].end
        return self.pivot_take(node)

    def pivot_take(self, table: dict) -> dict:
        """table PIVOT ( aggregate(value) FOR column IN ([a], [b], ...) ) [AS] alias: the rows of the
        table with one column per value named, a table of its own under the alias"""
        while self.at_word('PIVOT', 'UNPIVOT'):
            start = self.peek()
            if start.value == 'UNPIVOT':
                raise self.limit('UNPIVOT turns columns into rows: a FetchXML query answers the rows of a table as they are', start.offset, start.length,
                                 'UNPIVOT has no rule yet: write it as a UNION of one SELECT per column, by hand')
            if not self.is_wide:
                raise FetchXmlLimit('PIVOT turns rows into columns: a FetchXML query answers the rows of a table as they are. T-SQL to C# computes it after reading', start.offset, start.length)
            self.next()
            self.expect_op('(')
            agg = self.expr()
            if agg['type'] != 'func' or agg['isStar'] or agg['isOver'] or len(agg['argList']) != 1 or agg['argList'][0]['type'] != 'column':
                raise SqlError('PIVOT is followed by an aggregate of one column: PIVOT ( MAX(column) FOR ... )', agg['pos'], agg['end'] - agg['pos'])
            self.expect_word('FOR')
            for_start = self.peek()
            for_name = self.name_take('the column PIVOT makes columns of')
            while self.take_op('.'):
                for_name = self.name_take('the column PIVOT makes columns of')
            for_column = {'name': for_name, 'pos': for_start.offset, 'end': self.token_list[self.index - 1].end}
            self.expect_word('IN')
            self.expect_op('(')
            value_list = self.list_of(self.pivot_value)
            self.expect_op(')')
            self.expect_op(')')
            alias = self.alias_take()
            if not alias:
                raise SqlError('a PIVOT is given a name: PIVOT ( ... ) AS name', self.peek().offset, self.peek().length)
            end = self.token_list[self.index - 1].end
            pivot = {'table': table, 'agg': agg, 'valueColumn': agg['argList'][0], 'forColumn': for_column, 'valueList': value_list, 'pos': start.offset, 'end': end}
            table = {'name': alias, 'partList': [alias], 'alias': alias, 'hintList': [], 'select': None, 'pivot': pivot, 'pos': table['pos'], 'end': end}
        return table

    def pivot_value(self) -> dict:
        """[a] in the list of a PIVOT: a value of the column, written as the name of the column it becomes"""
        token = self.peek()
        if token.kind not in ('name', 'word', 'number'):
            raise SqlError('a value of the column was expected, written as a name: [value]' + (f', not {token.text!r}' if token.kind != 'end' else ''), token.offset, token.length)
        self.next()
        return {'name': token.value if token.kind == 'name' else token.text, 'pos': token.offset, 'end': token.end}

    def hint_take(self, node: dict) -> None:
        """WITH (NOLOCK, ...) after a table"""
        if self.at_word('WITH') and self.peek(1).kind == 'op' and self.peek(1).text == '(':
            self.next()
            self.next()
            node['hintList'].extend(self.list_of(lambda: self.name_take('a table hint').upper()))
            self.expect_op(')')

    def join(self) -> Optional[dict]:
        start = self.peek()
        kind = None
        if self.take_word('INNER'):
            kind = 'inner'
        elif self.at_word('LEFT', 'RIGHT', 'FULL'):
            kind = self.next().value.lower()
            self.take_word('OUTER')
        elif self.at_word('CROSS'):
            self.next()
            if self.at_word('APPLY'):
                return self.apply(start, False)
            kind = 'cross'
        elif self.at_word('OUTER') and self.peek(1).kind == 'word' and self.peek(1).value == 'APPLY':
            self.next()
            return self.apply(start, True)
        if not self.at_word('JOIN'):
            if kind:
                raise SqlError('JOIN is missing', self.peek().offset, self.peek().length)
            return None
        self.next()
        table = self.table_ref()
        on = None
        if kind != 'cross':
            if not self.at_word('ON'):
                raise SqlError('ON is missing: a join says which columns are equal', self.peek().offset, self.peek().length)
            self.next()
            on = self.cond()
        return {'kind': kind or 'inner', 'table': table, 'on': on, 'pos': start.offset, 'end': self.token_list[self.index - 1].end}

    def apply(self, start: Token, is_outer: bool) -> dict:
        """CROSS | OUTER APPLY function(values) alias: the rows the function answers for each row so
        far. Of a query ( SELECT ... ) it has no rule"""
        word = 'OUTER APPLY' if is_outer else 'CROSS APPLY'
        apply = self.next()
        if not self.is_wide:
            raise FetchXmlLimit(f'{word} cannot be written in FetchXML', start.offset, apply.end - start.offset)
        token = self.peek()
        if not (token.kind == 'word' and token.value not in RESERVED and self.peek(1).kind == 'op' and self.peek(1).text == '('):
            raise ConvertLimit(f'{word} of a query has no rule yet (of STRING_SPLIT it has): write it as a join', start.offset, apply.end - start.offset)
        func = self.func(self.next())
        alias = self.alias_take()
        if not alias:
            raise SqlError(f'what {word} answers is given a name: {word} {token.text}(...) name', self.peek().offset, self.peek().length)
        end = self.token_list[self.index - 1].end
        table = {'name': alias, 'partList': [alias], 'alias': alias, 'hintList': [], 'select': None, 'pivot': None, 'func': func, 'pos': token.offset, 'end': end}
        return {'kind': 'apply', 'isOuter': is_outer, 'table': table, 'on': None, 'pos': start.offset, 'end': end}

    def order_item(self) -> dict:
        expr = self.expr()
        is_desc = False
        if self.take_word('DESC'):
            is_desc = True
        else:
            self.take_word('ASC')
        return {'expr': expr, 'isDesc': is_desc}

    def option_item(self) -> dict:
        start = self.peek()
        word_list = []
        depth = 0
        while True:
            token = self.peek()
            if token.kind == 'end' or (depth == 0 and token.kind == 'op' and token.text in (',', ')')):
                break
            if token.kind == 'op' and token.text == '(':
                depth += 1
            if token.kind == 'op' and token.text == ')':
                depth -= 1
            word_list.append(token.value if token.kind == 'word' else token.text)
            self.next()
        return {'text': ' '.join(word_list), 'pos': start.offset, 'end': self.token_list[self.index - 1].end}

    # ---------- conditions
    def cond(self) -> dict:
        item_list = [self.cond_and()]
        while self.take_word('OR'):
            item_list.append(self.cond_and())
        return item_list[0] if len(item_list) == 1 else {'type': 'or', 'itemList': item_list, 'pos': item_list[0]['pos'], 'end': item_list[-1]['end']}

    def cond_and(self) -> dict:
        item_list = [self.cond_not()]
        while self.take_word('AND'):
            item_list.append(self.cond_not())
        return item_list[0] if len(item_list) == 1 else {'type': 'and', 'itemList': item_list, 'pos': item_list[0]['pos'], 'end': item_list[-1]['end']}

    def cond_not(self) -> dict:
        if self.at_word('NOT'):
            start = self.next()
            item = self.cond_not()
            return {'type': 'not', 'item': item, 'pos': start.offset, 'end': item['end']}
        return self.predicate()

    def predicate(self) -> dict:
        start = self.peek()
        if self.at_word('EXISTS'):
            self.next()
            self.expect_op('(')
            select = self.select()
            close = self.expect_op(')')
            return {'type': 'exists', 'select': select, 'pos': start.offset, 'end': close.end}
        if self.at_op('('):
            # ( condition ), unless what follows shows it was ( value ) of a comparison
            saved = self.index
            try:
                self.next()
                inner = self.cond()
                close = self.expect_op(')')
                after = self.peek()
                is_value = (after.kind == 'op' and after.text in (*COMPARE_OP, '+', '-', '*', '/', '%')) or (after.kind == 'word' and after.value in ('IS', 'IN', 'LIKE', 'BETWEEN'))
                is_not_value = after.kind == 'word' and after.value == 'NOT' and self.peek(1).kind == 'word' and self.peek(1).value in ('IN', 'LIKE', 'BETWEEN')
                if not is_value and not is_not_value:
                    return {**inner, 'pos': start.offset, 'end': close.end} if inner['type'] in ('and', 'or') else inner
            except SqlError as error:
                first_error = error
            else:
                first_error = None
            self.index = saved
            try:
                return self.predicate_of_expr()
            except SqlError:
                if first_error:
                    raise first_error
                raise
        return self.predicate_of_expr()

    def predicate_of_expr(self) -> dict:
        left = self.expr()
        token = self.peek()
        if token.kind == 'op' and token.text in COMPARE_OP:
            self.next()
            if self.at_word('ALL', 'ANY', 'SOME'):
                raise self.limit(f'a comparison with {self.peek().value} of a query cannot be written in FetchXML', self.peek().offset, self.peek().length,
                                 f'a comparison with {self.peek().value} of a query has no rule yet')
            right = self.expr()
            return {'type': 'compare', 'op': token.text, 'left': left, 'right': right, 'pos': left['pos'], 'end': right['end']}
        if self.at_word('IS'):
            self.next()
            is_not = bool(self.take_word('NOT'))
            close = self.expect_word('NULL')
            return {'type': 'null', 'expr': left, 'isNot': is_not, 'pos': left['pos'], 'end': close.end}
        is_not = False
        if self.at_word('NOT'):
            self.next()
            is_not = True
        if self.take_word('IN'):
            self.expect_op('(')
            if self.at_word('SELECT'):
                select = self.select()
                close = self.expect_op(')')
                return {'type': 'in', 'expr': left, 'select': select, 'isNot': is_not, 'pos': left['pos'], 'end': close.end}
            item_list = self.list_of(self.expr)
            close = self.expect_op(')')
            return {'type': 'in', 'expr': left, 'itemList': item_list, 'isNot': is_not, 'pos': left['pos'], 'end': close.end}
        if self.take_word('LIKE'):
            pattern = self.expr()
            end = pattern['end']
            escape = None
            if self.take_word('ESCAPE'):
                escape = self.expr()
                end = escape['end']
            return {'type': 'like', 'expr': left, 'pattern': pattern, 'escape': escape, 'isNot': is_not, 'pos': left['pos'], 'end': end}
        if self.take_word('BETWEEN'):
            low = self.expr()
            self.expect_word('AND')
            high = self.expr()
            return {'type': 'between', 'expr': left, 'low': low, 'high': high, 'isNot': is_not, 'pos': left['pos'], 'end': high['end']}
        if is_not:
            raise SqlError('NOT is followed by IN, LIKE or BETWEEN here', token.offset, token.length)
        raise SqlError('a condition compares something: =, <>, <, >, IN, LIKE, BETWEEN or IS NULL is missing', left['pos'], left['end'] - left['pos'])

    # ---------- expressions
    def expr(self) -> dict:
        left = self.expr_term()
        while self.peek().kind == 'op' and self.peek().text in ('+', '-'):
            op = self.next().text
            right = self.expr_term()
            left = {'type': 'binary', 'op': op, 'left': left, 'right': right, 'pos': left['pos'], 'end': right['end']}
        return left

    def expr_term(self) -> dict:
        left = self.expr_unary()
        while self.peek().kind == 'op' and self.peek().text in ('*', '/', '%'):
            op = self.next().text
            right = self.expr_unary()
            left = {'type': 'binary', 'op': op, 'left': left, 'right': right, 'pos': left['pos'], 'end': right['end']}
        return left

    def expr_unary(self) -> dict:
        token = self.peek()
        if token.kind == 'op' and token.text in ('-', '+'):
            self.next()
            operand = self.expr_unary()
            if operand['type'] == 'literal' and operand['kind'] == 'number':
                value = operand['value'] if token.text == '+' else (operand['value'][1:] if operand['value'].startswith('-') else '-' + operand['value'])
                return {**operand, 'value': value, 'pos': token.offset}
            return {'type': 'unary', 'op': token.text, 'operand': operand, 'pos': token.offset, 'end': operand['end']}
        return self.expr_primary()

    def expr_primary(self) -> dict:
        token = self.peek()
        if token.kind == 'number':
            self.next()
            return {'type': 'literal', 'kind': 'number', 'value': token.text, 'pos': token.offset, 'end': token.end}
        if token.kind == 'string':
            self.next()
            return {'type': 'literal', 'kind': 'string', 'value': token.value, 'pos': token.offset, 'end': token.end}
        if token.kind == 'param':
            self.next()
            return {'type': 'param', 'name': token.text, 'pos': token.offset, 'end': token.end}
        if token.kind == 'op' and token.text == '*':
            self.next()
            return {'type': 'star', 'table': None, 'pos': token.offset, 'end': token.end}
        if token.kind == 'op' and token.text == '(':
            self.next()
            if self.at_word('SELECT'):
                select = self.select()
                close = self.expect_op(')')
                return {'type': 'subquery', 'select': select, 'pos': token.offset, 'end': close.end}
            inner = self.expr()
            close = self.expect_op(')')
            return {**inner, 'pos': token.offset, 'end': close.end}
        if token.kind == 'word' and token.value == 'NULL':
            self.next()
            return {'type': 'literal', 'kind': 'null', 'value': None, 'pos': token.offset, 'end': token.end}
        if token.kind == 'word' and token.value == 'CASE':
            return self.case()
        is_call = token.kind == 'word' and self.peek(1).kind == 'op' and self.peek(1).text == '('
        if is_call and token.value in ('CAST', 'TRY_CAST'):
            self.next()
            self.next()
            inner = self.expr()
            self.expect_word('AS')
            type_name, type_arg_list = self.type_take()
            close = self.expect_op(')')
            return {'type': 'cast', 'expr': inner, 'typeName': type_name, 'typeArgList': type_arg_list, 'style': None, 'pos': token.offset, 'end': close.end}
        if is_call and token.value in ('CONVERT', 'TRY_CONVERT'):
            # CONVERT(type, value [, style]): a cast whose type comes first
            self.next()
            self.next()
            type_name, type_arg_list = self.type_take()
            self.expect_op(',')
            inner = self.expr()
            style = self.expr() if self.take_op(',') else None
            close = self.expect_op(')')
            return {'type': 'cast', 'expr': inner, 'typeName': type_name, 'typeArgList': type_arg_list, 'style': style, 'pos': token.offset, 'end': close.end}
        if is_call and token.value == 'IIF':
            # IIF(condition, a, b): CASE WHEN condition THEN a ELSE b END
            self.next()
            self.next()
            when = self.cond()
            self.expect_op(',')
            then = self.expr()
            self.expect_op(',')
            other = self.expr()
            close = self.expect_op(')')
            return {'type': 'case', 'operand': None, 'whenList': [{'when': when, 'then': then}], 'else': other, 'pos': token.offset, 'end': close.end}
        if is_call and token.value in ('LEFT', 'RIGHT'):
            # the functions LEFT(text, n) and RIGHT(text, n): words of a join anywhere else
            return self.func(self.next())
        if token.kind == 'name' or (token.kind == 'word' and token.value not in RESERVED):
            return self.name_expr()
        if token.kind == 'end':
            raise SqlError('the statement ends where a value was expected', token.offset)
        raise SqlError(f'{token.text!r} was not expected here', token.offset, token.length)

    def name_expr(self) -> dict:
        """a column (a.b), every column of a table (a.*), or a function called"""
        start = self.peek()
        first = self.next()
        if first.kind == 'word' and self.at_op('('):
            return self.func(first)
        part_list = [first.text if first.kind == 'word' else first.value]
        while self.at_op('.'):
            self.next()
            token = self.peek()
            if token.kind == 'op' and token.text == '*':
                self.next()
                return {'type': 'star', 'table': part_list[-1], 'pos': start.offset, 'end': token.end}
            part_list.append(self.name_take('the name of a column'))
        return {'type': 'column', 'table': part_list[-2] if len(part_list) > 1 else None, 'name': part_list[-1], 'pos': start.offset, 'end': self.token_list[self.index - 1].end}

    def func(self, name_token: Token) -> dict:
        self.expect_op('(')
        node = {'type': 'func', 'name': name_token.value.lower(), 'argList': [], 'isStar': False, 'isDistinct': False, 'isOver': False, 'over': None, 'pos': name_token.offset}
        if self.take_word('DISTINCT'):
            node['isDistinct'] = True
        else:
            self.take_word('ALL')
        if self.at_op('*'):
            self.next()
            node['isStar'] = True
        elif not self.at_op(')'):
            node['argList'] = self.list_of(self.expr)
        close = self.expect_op(')')
        node['end'] = close.end
        if self.at_word('OVER') and self.peek(1).kind == 'op' and self.peek(1).text == '(':
            node['over'] = self.over()
            node['isOver'] = True
            node['end'] = node['over']['end']
        return node

    def over(self) -> dict:
        """OVER ( [PARTITION BY value, ...] [ORDER BY value [DESC], ...] [ROWS | RANGE ...] ): the rows a
        window function is computed over. The frame (ROWS ...) is kept as it is written"""
        start = self.next()
        self.expect_op('(')
        node = {'partitionList': [], 'orderList': [], 'frame': '', 'pos': start.offset}
        if self.at_word('PARTITION'):
            self.next()
            self.expect_word('BY')
            node['partitionList'] = self.list_of(self.expr)
        if self.at_word('ORDER'):
            self.next()
            self.expect_word('BY')
            node['orderList'] = self.list_of(self.order_item)
        word_list = []
        depth = 0
        while self.peek().kind != 'end' and not (depth == 0 and self.at_op(')')):
            token = self.next()
            depth += 1 if token.kind == 'op' and token.text == '(' else -1 if token.kind == 'op' and token.text == ')' else 0
            word_list.append(token.text)
        if word_list and str(word_list[0]).upper() not in ('ROWS', 'RANGE'):
            token = self.token_list[self.index - len(word_list)]
            raise SqlError(f'{token.text!r} was not expected in OVER ( PARTITION BY ... ORDER BY ... )', token.offset, token.length)
        node['frame'] = ' '.join(word_list)
        node['end'] = self.expect_op(')').end
        return node

    def case(self) -> dict:
        """CASE WHEN condition THEN value ... [ELSE value] END, or CASE value WHEN value THEN value ..."""
        start = self.next()
        operand = None if self.at_word('WHEN') else self.expr()
        when_list = []
        while self.take_word('WHEN'):
            when = self.cond() if operand is None else self.expr()
            self.expect_word('THEN')
            when_list.append({'when': when, 'then': self.expr()})
        if not when_list:
            token = self.peek()
            raise SqlError('CASE is followed by WHEN ... THEN', token.offset, token.length)
        other = self.expr() if self.take_word('ELSE') else None
        if not self.at_word('END'):
            if self.peek().kind == 'end':
                raise SqlError('a CASE that never ends: END is missing', start.offset, 4)
            raise SqlError(f'END of the CASE was expected, not {self.peek().text!r}', self.peek().offset, self.peek().length)
        close = self.next()
        return {'type': 'case', 'operand': operand, 'whenList': when_list, 'else': other, 'pos': start.offset, 'end': close.end}

    def type_take(self):
        """the name of a type and what stands in its brackets: varchar(10) is ('varchar', ['10'])"""
        name = self.name_take('the name of a type').lower()
        arg_list = []
        if self.take_op('('):
            while not self.at_op(')') and self.peek().kind != 'end':
                token = self.next()
                if not (token.kind == 'op' and token.text == ','):
                    arg_list.append(token.text.lower())
            self.expect_op(')')
        return name, arg_list

    # ---------- the tokens
    def peek(self, ahead: int = 0) -> Token:
        return self.token_list[min(self.index + ahead, len(self.token_list) - 1)]

    def next(self) -> Token:
        token = self.peek()
        if token.kind != 'end':
            self.index += 1
        return token

    def at_word(self, *word: str) -> bool:
        token = self.peek()
        return token.kind == 'word' and token.value in word

    def take_word(self, word: str) -> Optional[Token]:
        return self.next() if self.at_word(word) else None

    def expect_word(self, word: str) -> Token:
        token = self.peek()
        if not self.at_word(word):
            raise SqlError(f'{word} was expected' + (f', not {token.text!r}' if token.kind != 'end' else ': the statement ends here'), token.offset, token.length)
        return self.next()

    def at_op(self, op: str) -> bool:
        token = self.peek()
        return token.kind == 'op' and token.text == op

    def take_op(self, op: str) -> Optional[Token]:
        return self.next() if self.at_op(op) else None

    def expect_op(self, op: str) -> Token:
        token = self.peek()
        if not self.at_op(op):
            raise SqlError(f'{op!r} was expected' + (f', not {token.text!r}' if token.kind != 'end' else ': the statement ends here'), token.offset, token.length)
        return self.next()

    def name_take(self, what: str) -> str:
        token = self.peek()
        if token.kind == 'name':
            self.next()
            return token.value
        if token.kind == 'word' and token.value not in RESERVED:
            self.next()
            return token.text
        raise SqlError(f'{what} was expected' + (f', not {token.text!r}' if token.kind != 'end' else ': the statement ends here'), token.offset, token.length)

    def list_of(self, read) -> list:
        out = [read()]
        while self.take_op(','):
            out.append(read())
        return out
