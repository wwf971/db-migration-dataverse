"""A T-SQL batch read down to the one SELECT statement it runs (doc/s2f_impl_tsql2csharp.md#the-batch).

A script that ran on SQL Server is often not a statement but a batch: variables, a statement put
together as text in several of them, and EXEC running the text. Nothing but SQL Server runs that, so
the batch is resolved here, before anything is converted:

    declare @where nvarchar(max) = N' where statecode = 0'
    declare @sql nvarchar(max) = N'select name from account' + @where      ->  select name from account where statecode = 0
    exec(@sql)

    batch_resolve(text, input_list) -> { sql, origin, isBatch, variableByName, commentList, noteList }
        input_list       the variables given from outside the text (a value of a report screen), named
                         by a person: any other variable the batch names and never declares is an
                         error, as in SQL Server, with the declared name it is closest to
        sql              the one statement: the text EXEC runs, or the SELECT written in the batch
        origin           for each character of sql, where it stands in the text given: what is said
                         of the statement points at the script as it was written
        variableByName   the variables the statement may still name (@days): { name, typeText, tokenList }
                         tokenList: the tokens of the value it was given, None when it was given none
        noteList         what was decided that changes how the statement reads: [(text, offset, length)]
    raises SqlError: the batch is not T-SQL as it can be read; ConvertLimit: it does what cannot be
    resolved before it runs (text built from data, a procedure called)

Only a text that is the same every time the batch runs can be resolved: it is made of texts written
out and of variables given such texts. Two things a report script does with values of the run are
resolved all the same, since the statement can say them itself:

    'where name = ''' + @name + ''''          the value of a variable put into the text as a text written
                                              out: the statement names the variable (where name = @name)
    if @from <> '' set @sql = @sql + 'and createdon >= ''' + @from + ''''
                                              a test added only when IF holds: the statement tests
                                              and (iif(@from <> '', 1, 0) = 0 or (createdon >= @from))

Start reading at _Batch.run.
"""
from __future__ import annotations

import difflib
from typing import Dict, Iterable, List, Optional, Sequence

from dmt.sql2fetchxml.sql_parse import ConvertLimit, SqlError, Token, sql_token_list

# what a statement of a batch starts with: where one stands outside brackets, the statement before it ends
STATEMENT_START = {'DECLARE', 'SET', 'EXEC', 'EXECUTE', 'GO', 'PRINT', 'IF', 'WHILE', 'BEGIN', 'USE', 'RETURN', 'INSERT', 'UPDATE', 'DELETE', 'MERGE',
                   'CREATE', 'ALTER', 'DROP', 'TRUNCATE', 'OPEN', 'FETCH', 'CLOSE', 'DEALLOCATE'}
# what joins two SELECT of one statement: a SELECT after one of them starts no statement
SET_OPERATOR = {'UNION', 'ALL', 'EXCEPT', 'INTERSECT'}
TYPE_TEXT = {'char', 'varchar', 'nchar', 'nvarchar', 'text', 'ntext', 'sysname'}
# what a test added by IF cannot hold outside brackets: it would end the condition it is added to
TEST_END = {'WHERE', 'ORDER', 'GROUP', 'HAVING', 'JOIN', 'ON', 'UNION', 'EXCEPT', 'INTERSECT', 'SELECT', 'FROM', 'APPLY', 'OPTION'}
NO_RULE = {
    'IF': 'IF decides at run time what the batch does',
    'WHILE': 'WHILE repeats a part of the batch',
    'BEGIN': 'BEGIN ... END is a block of statements',
    'RETURN': 'RETURN ends the batch early',
    'INSERT': 'INSERT writes rows', 'UPDATE': 'UPDATE writes rows', 'DELETE': 'DELETE removes rows', 'MERGE': 'MERGE writes rows',
    'CREATE': 'CREATE makes an object of the database', 'ALTER': 'ALTER changes an object of the database', 'DROP': 'DROP removes an object of the database',
    'TRUNCATE': 'TRUNCATE empties a table',
    'OPEN': 'a cursor goes through rows one at a time', 'FETCH': 'a cursor goes through rows one at a time', 'CLOSE': 'a cursor goes through rows one at a time',
    'DEALLOCATE': 'a cursor goes through rows one at a time',
}


class Piece:
    """a text, and for each of its characters where it stands in the text of the batch"""
    __slots__ = ('text', 'origin', 'is_number')

    def __init__(self, text: str, origin: List[int], is_number: bool = False):
        self.text = text
        self.origin = origin
        self.is_number = is_number

    def __add__(self, other: 'Piece') -> 'Piece':
        return Piece(self.text + other.text, self.origin + other.origin)


class _NotConstant(Exception):
    """a value that is not the same every time the batch runs: why, and where"""

    def __init__(self, text: str, offset: int, length: int):
        super().__init__(text)
        self.text = text
        self.offset = offset
        self.length = length


def batch_resolve(text: str, input_list: Sequence[str] = ()) -> dict:
    batch = _Batch(text, input_list)
    batch.run()
    batch.undeclared_check()
    return batch.result()


def input_key(name: str) -> str:
    """a variable given from outside, as the variables of a batch are keyed: @name in small letters"""
    return '@' + name.strip().lstrip('@').lower()


def undeclared_text(name: str, known_list: Iterable[str], what: str = 'is named') -> str:
    """what is said of a variable never declared: a name mistyped is the usual cause, so the declared
    name closest to it is said, and how a value given from outside is named"""
    known_by_key = {one.lower(): one for one in known_list}
    close = difflib.get_close_matches(name.lower(), list(known_by_key), n=1, cutoff=0.6)
    hint = f' Is it {known_by_key[close[0]]}?' if close else ''
    if what != 'is named':
        return f'{name} {what}, and was never declared.{hint}'
    return (f'{name} {what}, and was never declared.{hint} A variable given from outside the text (a value of a report screen) is named among the inputs '
            f'of the options of the conversion: the program then takes it from its settings (Parameter.{name.lstrip("@")})')


class _Batch:
    def __init__(self, text: str, input_list: Sequence[str] = ()):
        self.text = text
        self.input_set = {input_key(name) for name in input_list}
        self.comment_list: list = []
        self.token_list = sql_token_list(text, self.comment_list)
        self.index = 0
        # by the name in small letters: { name, typeText, value: Piece | None, tokenList, isOpaque, pos }
        self.variable: Dict[str, dict] = {}
        self.statement_list: List[dict] = []
        self.note_list: List[tuple] = []
        self.is_batch = False

    # ---------- the batch: the part to read first
    def run(self) -> None:
        while True:
            token = self.peek()
            if token.kind == 'end':
                break
            if token.kind == 'op' and token.text == ';':
                self.next()
                continue
            if token.kind != 'word':
                raise SqlError(f'{token.text!r} was not expected at the start of a statement', token.offset, token.length)
            word = token.value
            if word == 'GO':
                self.next()
            elif word == 'DECLARE':
                self.declare()
            elif word == 'SET':
                self.set()
            elif word in ('EXEC', 'EXECUTE'):
                self.exec()
            elif word == 'IF':
                self.if_test()
            elif word in ('SELECT', 'WITH'):
                self.statement()
            elif word in ('PRINT', 'USE'):
                # says something, or names the database: neither changes what is answered
                self.is_batch = True
                self.next()
                self.skip_to_statement_end()
            elif word in NO_RULE:
                raise ConvertLimit(f'{NO_RULE[word]}: a batch is resolved only when it is variables, texts joined and one statement run. Write this part by hand', token.offset, token.length)
            else:
                raise SqlError(f'{token.text!r} starts no statement of T-SQL that is read here', token.offset, token.length)

    # ---------- variables never declared
    def is_known(self, name: str) -> bool:
        """declared in the batch, a parameter of sp_executesql, given from outside, or a function of
        SQL Server (@@ROWCOUNT)"""
        return name.startswith('@@') or name.lower() in self.variable or name.lower() in self.input_set

    def undeclared(self, token: Token, what: str = 'is named') -> SqlError:
        known = [one['name'] for one in self.variable.values()] + ['@' + key.lstrip('@') for key in self.input_set]
        return SqlError(undeclared_text(token.text, known, what), token.offset, token.length)

    def undeclared_check(self) -> None:
        """what the batch names outside its texts: SQL Server refuses a variable never declared, and so
        is it here, never taken for a value given from outside (a mistyped name would be)"""
        for token in self.token_list:
            if token.kind == 'param' and not self.is_known(token.text):
                raise self.undeclared(token)

    def result(self) -> dict:
        if not self.statement_list:
            raise ConvertLimit('the batch runs no SELECT: there is nothing to convert', 0, 1)
        if len(self.statement_list) > 1:
            second = self.statement_list[1]
            raise ConvertLimit('the batch answers several results: one SELECT is converted, since the program written from it answers one. Convert each on its own',
                               second['pos'], second['length'])
        piece = self.statement_list[0]['piece']
        variable_by_name = {key: {'name': one['name'], 'typeText': one['typeText'], 'tokenList': None if one['isOpaque'] else one['tokenList'], 'isOpaque': one['isOpaque'], 'pos': one['pos']}
                            for key, one in self.variable.items()}
        return {'sql': piece.text, 'origin': piece.origin, 'isBatch': self.is_batch, 'variableByName': variable_by_name, 'commentList': self.comment_list,
                'noteList': self.note_list}

    # ---------- DECLARE @name type [= value], ...
    def declare(self) -> None:
        self.is_batch = True
        self.next()
        while True:
            name = self.peek()
            if name.kind != 'param':
                raise SqlError('DECLARE is followed by a variable: @name', name.offset, name.length)
            self.next()
            self.take_word('AS')
            type_token = self.peek()
            if type_token.kind == 'word' and type_token.value in ('TABLE', 'CURSOR'):
                raise ConvertLimit(f'a {type_token.value.lower()} variable holds rows: a batch is resolved only when its variables hold single values', name.offset, type_token.end - name.offset)
            type_text = self.type_take()
            self.variable[name.text.lower()] = {'name': name.text, 'typeText': type_text, 'value': None, 'tokenList': None, 'isOpaque': False, 'pos': name.offset}
            if self.take_op('='):
                self.assign(name.text, self.value_token_list(is_list=True))
            if not self.take_op(','):
                break

    def type_take(self) -> str:
        token = self.peek()
        if token.kind not in ('word', 'name'):
            raise SqlError('the type of the variable was expected', token.offset, token.length)
        self.next()
        text = token.text
        if self.peek().kind == 'op' and self.peek().text == '(':
            depth = 0
            while True:
                part = self.next()
                text += part.text
                if part.kind == 'op' and part.text == '(':
                    depth += 1
                if part.kind == 'op' and part.text == ')':
                    depth -= 1
                    if depth == 0:
                        break
                if part.kind == 'end':
                    raise SqlError('the type of the variable never ends: ) is missing', token.offset, token.length)
        return text.lower()

    # ---------- SET @name = value; SET @name += value; SET an option
    def set(self) -> None:
        self.is_batch = True
        self.next()
        name = self.peek()
        if name.kind != 'param':
            # SET NOCOUNT ON, SET TRANSACTION ISOLATION LEVEL ...: how SQL Server works, not what is answered
            self.skip_to_statement_end()
            return
        self.next()
        if name.text.lower() not in self.variable:
            raise self.undeclared(name, 'is given a value')
        is_add = bool(self.take_op('+'))
        equal = self.peek()
        if not self.take_op('='):
            raise SqlError(f'= was expected after {name.text}', equal.offset, equal.length)
        token_list = self.value_token_list(is_list=False)
        if is_add:
            # @a += x is @a = @a + x
            token_list = [Token('param', name.text, name.text, name.offset), Token('op', '+', '+', equal.offset), *token_list]
        self.assign(name.text, token_list)

    # ---------- IF condition SET @text = @text + 'and ...'
    def if_test(self) -> None:
        """IF adding a test to a text: the one thing IF does in a batch that the statement can say
        itself. The text gets the test either way, written so that it holds whenever the IF does not:

            if @from <> '' set @sql = @sql + 'and createdon >= ''' + @from + ''''
                ->  and (iif(@from <> '', 1, 0) = 0 or (createdon >= @from))

        (IIF, since a condition that is unknown adds nothing, as one that is false)"""
        self.is_batch = True
        start = self.next()
        no_rule = ConvertLimit('IF decides at run time what the batch does: it has a rule only where it adds a test to a text (IF ... SET @sql = @sql + \'and ...\'). '
                               'Write this part by hand', start.offset, start.length)
        cond_list: List[Token] = []
        depth = 0
        while True:
            token = self.peek()
            if token.kind == 'end':
                raise SqlError('IF is followed by a condition and a statement', start.offset, start.length)
            if depth == 0 and token.kind == 'word' and (token.value in STATEMENT_START or token.value in ('SELECT', 'WITH')):
                break
            depth += 1 if token.kind == 'op' and token.text == '(' else -1 if token.kind == 'op' and token.text == ')' else 0
            cond_list.append(self.next())
        if not cond_list:
            raise SqlError('IF is followed by a condition', start.offset, start.length)
        is_block = bool(self.take_word('BEGIN'))
        while True:
            while self.take_op(';'):
                pass
            token = self.peek()
            if is_block and token.kind == 'word' and token.value == 'END':
                self.next()
                break
            if not (token.kind == 'word' and token.value == 'SET' and self.peek(1).kind == 'param'):
                raise no_rule
            self.test_add(cond_list, start, no_rule)
            if not is_block:
                break
        while self.take_op(';'):
            pass
        if self.peek().kind == 'word' and self.peek().value == 'ELSE':
            token = self.peek()
            raise ConvertLimit('IF ... ELSE chooses between two texts at run time: it has no rule. Write this part by hand', token.offset, token.length)
        cond_text = ' '.join(self.text[cond_list[0].offset:cond_list[-1].end].split())
        self.note_list.append((f'IF {cond_text} adds a test to the text only when it holds: the statement holds the test either way, written so that it passes every row when the IF does not '
                               f'(IIF({cond_text}, 1, 0) = 0 OR the test)', start.offset, cond_list[-1].end - start.offset))

    def test_add(self, cond_list: List[Token], start: Token, no_rule: ConvertLimit) -> None:
        """SET @text = @text + 'and ...' under IF"""
        self.next()
        name = self.next()
        variable = self.variable.get(name.text.lower())
        if variable is None:
            raise self.undeclared(name, 'is given a value')
        is_add = bool(self.take_op('+'))
        equal = self.peek()
        if not self.take_op('='):
            raise SqlError(f'= was expected after {name.text}', equal.offset, equal.length)
        token_list = self.value_token_list(is_list=False, is_under_if=True)
        if not is_add:
            # @a = @a + x
            is_self = len(token_list) > 2 and token_list[0].kind == 'param' and token_list[0].text.lower() == name.text.lower() and token_list[1].kind == 'op' and token_list[1].text == '+'
            if not is_self:
                raise no_rule
            token_list = token_list[2:]
        if not token_list or variable['value'] is None:
            raise no_rule
        try:
            piece = _Constant(self, token_list).value()
        except _NotConstant as error:
            raise ConvertLimit(f'the text IF adds is not the same at every run: {error.text}. It cannot be read before the batch runs: write this part by hand', error.offset, error.length)
        try:
            part_list = sql_token_list(piece.text)
        except SqlError:
            part_list = []
        depth, is_test = 0, len(part_list) > 2 and part_list[0].kind == 'word' and part_list[0].value == 'AND'
        for part in part_list[1:]:
            depth += 1 if part.kind == 'op' and part.text == '(' else -1 if part.kind == 'op' and part.text == ')' else 0
            if depth < 0 or (depth == 0 and part.kind == 'word' and part.value in TEST_END):
                is_test = False
        if not is_test or depth != 0:
            raise ConvertLimit('what IF adds to the text is not a test joined by AND (\'and column = ...\'): only such a test can be said by the statement itself. Write this part by hand',
                               token_list[0].offset, token_list[-1].end - token_list[0].offset)
        at = part_list[1].offset
        said = lambda text: Piece(text, [start.offset] * len(text))  # noqa: E731
        cond = Piece(self.text[cond_list[0].offset:cond_list[-1].end], list(range(cond_list[0].offset, cond_list[-1].end)))
        variable['value'] = variable['value'] + said(' and (iif(') + cond + said(', 1, 0) = 0 or (') + Piece(piece.text[at:].rstrip(), piece.origin[at:at + len(piece.text[at:].rstrip())]) + said('))\n')

    def assign(self, name: str, token_list: List[Token]) -> None:
        """a variable given a value: a text that is the same at every run is kept as that text (what
        EXEC may run); anything else is kept as it is written, for the statement that names the variable"""
        variable = self.variable[name.lower()]
        if not token_list:
            raise SqlError(f'a value was expected for {name}', self.peek().offset, self.peek().length)
        try:
            variable['value'] = _Constant(self, token_list).value()
        except _NotConstant:
            variable['value'] = None
        is_self = any(token.kind == 'param' and token.text.lower() == name.lower() for token in token_list)
        if variable['value'] is None and (is_self or variable['tokenList'] is not None):
            # given a value several times, or from itself, by something computed at run time: what it
            # holds when the statement runs cannot be written as one expression
            variable['isOpaque'] = True
        variable['tokenList'] = token_list

    def value_token_list(self, is_list: bool, is_under_if: bool = False) -> List[Token]:
        """the tokens of a value: up to the end of the statement; in a list (DECLARE), up to a comma;
        under IF, up to its ELSE or the END of its block (not those of a CASE in the value)"""
        out = []
        depth = 0
        case_depth = 0
        while True:
            token = self.peek()
            if token.kind == 'end' or (depth == 0 and self.is_statement_end(token)):
                break
            if token.kind == 'word' and token.value == 'CASE':
                case_depth += 1
            elif token.kind == 'word' and token.value in ('ELSE', 'END') and is_under_if and case_depth == 0 and depth == 0:
                break
            elif token.kind == 'word' and token.value == 'END':
                case_depth = max(0, case_depth - 1)
            if depth == 0 and is_list and token.kind == 'op' and token.text == ',':
                break
            if token.kind == 'op' and token.text == '(':
                depth += 1
            if token.kind == 'op' and token.text == ')':
                depth -= 1
            out.append(self.next())
        return out

    def is_statement_end(self, token: Token) -> bool:
        return (token.kind == 'op' and token.text == ';') or (token.kind == 'word' and token.value in (*STATEMENT_START, 'SELECT', 'WITH'))

    def skip_to_statement_end(self) -> None:
        depth = 0
        while True:
            token = self.peek()
            if token.kind == 'end' or (depth == 0 and self.is_statement_end(token)):
                return
            if token.kind == 'op' and token.text == '(':
                depth += 1
            if token.kind == 'op' and token.text == ')':
                depth -= 1
            self.next()

    # ---------- EXEC (text), EXEC sp_executesql text, ...
    def exec(self) -> None:
        self.is_batch = True
        start = self.next()
        token = self.peek()
        if token.kind == 'op' and token.text == '(':
            # EXEC ( text ): the brackets hold the text run
            token_list = self.value_token_list(is_list=False)
            self.statement_add(self.text_of(token_list, start), start.offset, token_list[-1].end - start.offset)
            return
        if self.is_name_path('sp_executesql'):
            self.name_path_take()
            arg_list = self.arg_list()
            if not arg_list:
                raise SqlError('sp_executesql is followed by the text it runs', self.peek().offset, self.peek().length)
            # the parameters of the text: declared in the second value, given by the ones after it
            name_list = self.parameter_name_list(arg_list[1]) if len(arg_list) > 1 else []
            for position, arg in enumerate(arg_list[2:]):
                is_named = len(arg) > 2 and arg[0].kind == 'param' and arg[1].kind == 'op' and arg[1].text == '='
                name = arg[0].text if is_named else (name_list[position] if position < len(name_list) else None)
                if not name:
                    raise SqlError('sp_executesql is given more values than the parameters it declares', arg[0].offset, arg[0].length)
                self.variable[name.lower()] = {'name': name, 'typeText': '', 'value': None, 'tokenList': None, 'isOpaque': False, 'pos': arg[0].offset}
                self.assign(name, arg[2:] if is_named else arg)
            end = arg_list[-1][-1].end
            self.statement_add(self.text_of(arg_list[0], start), start.offset, end - start.offset)
            return
        raise ConvertLimit('EXEC of a stored procedure runs code kept in the database, which the API cannot reach: a batch is resolved only when EXEC runs a text '
                           '(EXEC (@sql), EXEC sp_executesql @sql)', start.offset, self.peek().end - start.offset)

    def is_name_path(self, last: str) -> bool:
        """sys.sp_executesql, dbo.sp_executesql ..."""
        ahead = 0
        while self.peek(ahead).kind in ('word', 'name') and self.peek(ahead + 1).kind == 'op' and self.peek(ahead + 1).text == '.':
            ahead += 2
        return self.peek(ahead).kind in ('word', 'name') and str(self.peek(ahead).value).lower() == last

    def name_path_take(self) -> None:
        self.next()
        while self.take_op('.'):
            self.next()

    def arg_list(self) -> List[List[Token]]:
        out = []
        while True:
            arg = self.value_token_list(is_list=True)
            if not arg:
                break
            out.append(arg)
            if not self.take_op(','):
                break
        return out

    def parameter_name_list(self, token_list: List[Token]) -> List[str]:
        """N'@a int, @b nvarchar(10)': the names, in order"""
        try:
            text = _Constant(self, token_list).value().text
        except _NotConstant:
            return []
        return [token.text for token in sql_token_list(text) if token.kind == 'param']

    def text_of(self, token_list: List[Token], start: Token) -> Piece:
        """the text EXEC runs: it must be the same at every run"""
        try:
            piece = _Constant(self, token_list).value()
        except _NotConstant as error:
            raise ConvertLimit(f'the text run by EXEC is not the same at every run: {error.text}. It cannot be read before the batch runs: write the statement it builds by hand',
                               error.offset, error.length)
        if not piece.text.strip():
            raise SqlError('EXEC runs an empty text', start.offset, start.length)
        return piece

    # ---------- a SELECT written in the batch
    def statement(self) -> None:
        start = self.next()
        if start.value == 'SELECT' and self.peek().kind == 'param' and self.peek(1).kind == 'op' and self.peek(1).text == '=':
            raise ConvertLimit('SELECT @variable = ... gives a variable a value from rows: a batch is resolved only when its variables are given values written out. '
                               'Write the value with SET, or this part by hand', start.offset, self.peek().end - start.offset)
        depth = 0
        # of a statement that starts with WITH, the SELECT outside the brackets is its own
        is_select_seen = start.value == 'SELECT'
        last = start
        while True:
            token = self.peek()
            if token.kind == 'end' or (depth == 0 and token.kind == 'op' and token.text == ';'):
                break
            if depth == 0 and token.kind == 'word':
                if token.value in STATEMENT_START:
                    break
                if token.value == 'SELECT':
                    if is_select_seen and not (last.kind == 'word' and last.value in SET_OPERATOR):
                        break
                    is_select_seen = True
            if token.kind == 'op' and token.text == '(':
                depth += 1
            if token.kind == 'op' and token.text == ')':
                depth -= 1
            last = self.next()
        # as it is written, its comments with it
        end = self.peek().offset if self.peek().kind != 'end' else len(self.text)
        raw = self.text[start.offset:end].rstrip()
        self.statement_add(Piece(raw, list(range(start.offset, start.offset + len(raw)))), start.offset, len(raw))

    def statement_add(self, piece: Piece, pos: int, length: int) -> None:
        self.statement_list.append({'piece': piece, 'pos': pos, 'length': length})

    # ---------- the tokens
    def peek(self, ahead: int = 0) -> Token:
        return self.token_list[min(self.index + ahead, len(self.token_list) - 1)]

    def next(self) -> Token:
        token = self.peek()
        if token.kind != 'end':
            self.index += 1
        return token

    def take_op(self, op: str) -> Optional[Token]:
        token = self.peek()
        return self.next() if token.kind == 'op' and token.text == op else None

    def take_word(self, word: str) -> Optional[Token]:
        token = self.peek()
        return self.next() if token.kind == 'word' and token.value == word else None


class _Constant:
    """the value of an expression that is the same at every run: texts written out, variables holding
    such texts, joined by +; a number written out; such a value turned into a text (CAST, CONVERT)"""

    def __init__(self, batch: _Batch, token_list: List[Token]):
        self.batch = batch
        self.token_list = token_list
        self.index = 0

    def value(self) -> Piece:
        piece = self.sum()
        if self.index < len(self.token_list):
            token = self.token_list[self.index]
            raise _NotConstant(f'{token.text} is computed', token.offset, token.length)
        return piece

    def peek(self) -> Optional[Token]:
        return self.token_list[self.index] if self.index < len(self.token_list) else None

    def is_op(self, op: str) -> bool:
        token = self.peek()
        return token is not None and token.kind == 'op' and token.text == op

    def expect_op(self, op: str) -> None:
        token = self.peek()
        if not self.is_op(op):
            last = self.token_list[-1]
            raise _NotConstant(f'{op} was expected', token.offset if token else last.end, token.length if token else 1)
        self.index += 1

    def sum(self) -> Piece:
        piece = self.term()
        while self.is_op('+'):
            plus = self.peek()
            self.index += 1
            spliced = self.splice(piece)
            if spliced is not None:
                piece = spliced
                continue
            other = self.term()
            if piece.is_number or other.is_number:
                raise _NotConstant('a number is added', plus.offset, 1)
            piece = piece + other
        return piece

    def splice(self, piece: Piece) -> Optional[Piece]:
        """a variable whose value is not known before the batch runs, put into the text inside a text
        written out there: the statement can name the variable instead.

            'where name = ''' + @name + ''''        ->  where name = @name
            'where name like ''%' + @name + '%'''   ->  where name like '%' + @name + '%'

        Both say what the batch built, a value holding a quote aside (which broke the original)"""
        token = self.peek()
        if token is None or token.kind != 'param' or piece.is_number:
            return None
        variable = self.batch.variable.get(token.text.lower())
        if variable is None and not self.batch.is_known(token.text):
            raise self.batch.undeclared(token)
        if variable is not None and variable['value'] is not None:
            return None
        if not _is_text_open(piece.text):
            return None
        self.index += 1
        name = Piece(token.text, list(range(token.offset, token.end)))
        right = self.token_list[self.index + 1] if self.index + 1 < len(self.token_list) and self.is_op('+') else None
        if piece.text.endswith("'") and _is_text_open(piece.text[:-1]) is False and right is not None and right.kind == 'string' and right.value.startswith("'"):
            # the text holds the value and nothing else: the variable itself
            self.index += 2
            return Piece(piece.text[:-1], piece.origin[:-1]) + name + Piece(right.value[1:], _string_origin(right)[1:])
        at = [token.offset]
        return piece + Piece("' + ", at * 4) + name + Piece(" + '", at * 4)

    def term(self) -> Piece:
        token = self.peek()
        if token is None:
            last = self.token_list[-1]
            raise _NotConstant('a value is missing', last.end, 1)
        self.index += 1
        if token.kind == 'string':
            return Piece(token.value, _string_origin(token))
        if token.kind == 'number':
            return Piece(token.text, list(range(token.offset, token.end)), is_number=True)
        if token.kind == 'param':
            variable = self.batch.variable.get(token.text.lower())
            if not variable:
                if not self.batch.is_known(token.text):
                    raise self.batch.undeclared(token)
                raise _NotConstant(f'{token.text} is a parameter given from outside the batch', token.offset, token.length)
            if variable['value'] is None:
                raise _NotConstant(f'{token.text} holds a value computed when the batch runs', token.offset, token.length)
            return variable['value']
        if token.kind == 'op' and token.text == '(':
            piece = self.sum()
            self.expect_op(')')
            return piece
        if token.kind == 'word' and token.value in ('CAST', 'CONVERT') and self.is_op('('):
            return self.cast(token)
        if token.kind == 'word' and token.value in ('LTRIM', 'RTRIM', 'TRIM', 'UPPER', 'LOWER') and self.is_op('('):
            self.index += 1
            piece = self.sum()
            self.expect_op(')')
            if token.value in ('UPPER', 'LOWER'):
                return Piece(piece.text.upper() if token.value == 'UPPER' else piece.text.lower(), piece.origin)
            start = len(piece.text) - len(piece.text.lstrip(' ')) if token.value in ('LTRIM', 'TRIM') else 0
            end = len(piece.text.rstrip(' ')) if token.value in ('RTRIM', 'TRIM') else len(piece.text)
            return Piece(piece.text[start:end], piece.origin[start:end])
        if token.kind == 'word' and token.value in ('CHAR', 'NCHAR') and self.is_op('('):
            self.index += 1
            code = self.peek()
            if code is None or code.kind != 'number' or not code.text.isdigit():
                raise _NotConstant(f'{token.text}() of something computed', token.offset, token.length)
            self.index += 1
            self.expect_op(')')
            return Piece(chr(int(code.text)), [token.offset])
        raise _NotConstant(f'{token.text} is computed when the batch runs', token.offset, token.length)

    def cast(self, start: Token) -> Piece:
        """CAST(value AS varchar(n)), CONVERT(varchar(n), value): a value written out, as a text"""
        self.index += 1
        if start.value == 'CONVERT':
            type_name = self.type_name()
            self.expect_op(',')
            piece = self.sum()
        else:
            piece = self.sum()
            token = self.peek()
            if token is None or token.kind != 'word' or token.value != 'AS':
                raise _NotConstant('AS was expected', start.offset, start.length)
            self.index += 1
            type_name = self.type_name()
        self.expect_op(')')
        if type_name not in TYPE_TEXT:
            raise _NotConstant(f'{start.text} to {type_name} is computed', start.offset, start.length)
        return Piece(piece.text, piece.origin)

    def type_name(self) -> str:
        token = self.peek()
        if token is None or token.kind not in ('word', 'name'):
            raise _NotConstant('the name of a type was expected', self.token_list[-1].end, 1)
        self.index += 1
        if self.is_op('('):
            while not self.is_op(')'):
                if self.peek() is None:
                    raise _NotConstant(') was expected', token.offset, token.length)
                self.index += 1
            self.index += 1
        return token.text.lower()


def _is_text_open(text: str) -> bool:
    """whether a SQL text ends inside a text written in quotes: what is added to it then stands in that text"""
    index, count = 0, len(text)
    while index < count:
        char = text[index]
        if text.startswith('--', index):
            index = text.find('\n', index)
            if index < 0:
                return False
        elif text.startswith('/*', index):
            index = text.find('*/', index + 2)
            if index < 0:
                return False
            index += 2
        elif char == "'":
            index += 1
            while True:
                index = text.find("'", index)
                if index < 0:
                    return True
                if text.startswith("''", index):
                    index += 2
                    continue
                index += 1
                break
        elif char in '["':
            index = text.find(']' if char == '[' else '"', index + 1)
            if index < 0:
                return False
            index += 1
        else:
            index += 1
    return False


def _string_origin(token: Token) -> List[int]:
    """where each character of a text written in quotes stands: '' between the quotes is one character"""
    raw = token.text
    index = 2 if raw[0] in 'Nn' else 1
    out = []
    while index < len(raw) - 1:
        out.append(token.offset + index)
        index += 2 if raw[index] == "'" else 1
    return out
