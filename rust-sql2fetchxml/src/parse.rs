//! A SELECT statement read into a tree (doc/s2f_impl_translate.md), as python's
//! `dmt/sql2fetchxml/sql_parse.py` reads it, node for node: written for this tool from the grammar of
//! T-SQL's SELECT; it reads more than FetchXML can say (CASE, arithmetic, HAVING, subqueries), so that
//! what cannot be translated is refused where it stands, by its name, rather than as a syntax error.
//!
//! ```text
//! sql_parse(text) -> select        an error SqlError { kind, text, offset, length }: sql, what is not
//!                                  SQL; fetchxml, SQL that FetchXML has no way to say
//! sql_parse_wide(text) -> select   the same statement read as widely as T-SQL writes it, for what
//!                                  computes the rest itself (tsql2csharp): WITH (cteList), a query in
//!                                  FROM (table.select). What it has no rule for is of kind convert
//! ```
//!
//! The nodes are those of python (its docstring says each); every node says where it stands in the
//! text (pos, end: offsets in characters, as python counts them), so a problem points at it.

use std::sync::OnceLock;

use regex::Regex;
use serde_json::{Value, json};

use crate::node::{b, l, n, obj, py_repr, s, t};

/// what kind of error: the statement is not SQL as it can be read (sql); it is SQL, and FetchXML cannot
/// say it (fetchxml); valid T-SQL that the conversion reading it widely has no rule for (convert)
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ErrorKind {
    Sql,
    FetchXml,
    Convert,
}

impl ErrorKind {
    pub fn word(self) -> &'static str {
        match self {
            ErrorKind::Sql => "sql",
            ErrorKind::FetchXml => "fetchxml",
            ErrorKind::Convert => "convert",
        }
    }
}

#[derive(Clone, Debug)]
pub struct SqlError {
    pub kind: ErrorKind,
    pub text: String,
    pub offset: usize,
    pub length: usize,
}

impl SqlError {
    pub fn new(kind: ErrorKind, text: impl Into<String>, offset: usize, length: usize) -> SqlError {
        SqlError { kind, text: text.into(), offset, length: length.max(1) }
    }

    pub fn sql(text: impl Into<String>, offset: usize, length: usize) -> SqlError {
        SqlError::new(ErrorKind::Sql, text, offset, length)
    }

    pub fn fetchxml(text: impl Into<String>, offset: usize, length: usize) -> SqlError {
        SqlError::new(ErrorKind::FetchXml, text, offset, length)
    }

    pub fn convert(text: impl Into<String>, offset: usize, length: usize) -> SqlError {
        SqlError::new(ErrorKind::Convert, text, offset, length)
    }
}

pub type Read<T> = Result<T, SqlError>;

#[derive(Clone, Debug)]
pub struct Token {
    /// word | name | string | number | param | op | end
    pub kind: &'static str,
    /// as written
    pub text: String,
    /// a word in capitals; a name or a string without its quotes
    pub value: String,
    pub offset: usize,
    pub length: usize,
}

impl Token {
    fn new(kind: &'static str, text: &str, value: String, offset: usize) -> Token {
        Token { kind, text: text.to_string(), value, offset, length: text.chars().count() }
    }

    pub fn end(&self) -> usize {
        self.offset + self.length
    }

    pub fn end_token(offset: usize) -> Token {
        Token { kind: "end", text: String::new(), value: String::new(), offset, length: 0 }
    }
}

fn token_regex() -> &'static Regex {
    static FOUND: OnceLock<Regex> = OnceLock::new();
    FOUND.get_or_init(|| {
        Regex::new(concat!(
            r"^(?:(?P<space>[\s\x{1c}-\x{1f}]+)",
            r"|(?P<comment>--[^\n]*)",
            r"|(?P<string>[Nn]?'(?:[^']|'')*')",
            r"|(?P<bracket>\[(?:[^\]]|\]\])*\])",
            r#"|(?P<dquote>"(?:[^"]|"")*")"#,
            r"|(?P<backtick>`[^`]*`)",
            r"|(?P<number>0[xX][0-9A-Fa-f]+|\d+\.\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\d+(?:[eE][+-]?\d+)?)",
            r"|(?P<param>@@?[A-Za-z_#][\w#$@]*)",
            r"|(?P<word>[A-Za-z_#\x{80}-\x{FFFF}][\w#$@\x{80}-\x{FFFF}]*)",
            r"|(?P<op><>|!=|<=|>=|!<|!>|[-+*/%=<>(),.;]))",
        ))
        .expect("the tokens of SQL")
    })
}

const GROUP_LIST: [&str; 10] = ["space", "comment", "string", "bracket", "dquote", "backtick", "number", "param", "word", "op"];

/// the tokens of a text; comment_list: filled with the comments of the text, (offset, text without its marks)
pub fn sql_token_list(text: &str, mut comment_list: Option<&mut Vec<(usize, String)>>) -> Read<Vec<Token>> {
    let chars: Vec<char> = text.chars().collect();
    // the byte where each character starts
    let mut byte_of: Vec<usize> = text.char_indices().map(|(at, _)| at).collect();
    byte_of.push(text.len());
    let char_at = |byte: usize| byte_of.partition_point(|one| *one < byte);
    let mut out: Vec<Token> = Vec::new();
    let mut offset = 0usize;
    while offset < chars.len() {
        if chars[offset] == '/' && chars.get(offset + 1) == Some(&'*') {
            // a comment may hold anything, a quote too, and another comment: T-SQL ends it where its own */ stands
            let end = comment_end(&chars, offset).ok_or_else(|| SqlError::sql("a comment that never ends: */ is missing", offset, chars.len() - offset))?;
            if let Some(list) = comment_list.as_deref_mut() {
                let inner: String = chars[offset + 2..end - 2].iter().collect();
                list.push((offset, dmt_base::value::strip(&inner).to_string()));
            }
            offset = end;
            continue;
        }
        let rest = &text[byte_of[offset]..];
        let Some(found) = token_regex().captures(rest) else {
            let one = chars[offset];
            if one == '\'' {
                return Err(SqlError::sql("a text that never ends: its closing quote is missing", offset, chars.len() - offset));
            }
            if "[\"`".contains(one) {
                return Err(SqlError::sql("a quoted name that never ends", offset, chars.len() - offset));
            }
            return Err(SqlError::sql(format!("{} is not part of SQL", py_repr(&one.to_string())), offset, 1));
        };
        let kind = GROUP_LIST.iter().copied().find(|name| found.name(name).is_some()).unwrap_or("op");
        let raw = found.get(0).map(|one| one.as_str()).unwrap_or("");
        let raw_chars: Vec<char> = raw.chars().collect();
        match kind {
            "string" => {
                let body: String = if matches!(raw_chars[0], 'N' | 'n') { raw_chars[2..raw_chars.len() - 1].iter().collect() } else { raw_chars[1..raw_chars.len() - 1].iter().collect() };
                out.push(Token::new("string", raw, body.replace("''", "'"), offset));
            }
            "bracket" => out.push(Token::new("name", raw, raw_chars[1..raw_chars.len() - 1].iter().collect::<String>().replace("]]", "]"), offset)),
            "dquote" => out.push(Token::new("name", raw, raw_chars[1..raw_chars.len() - 1].iter().collect::<String>().replace("\"\"", "\""), offset)),
            "backtick" => out.push(Token::new("name", raw, raw_chars[1..raw_chars.len() - 1].iter().collect(), offset)),
            "word" => out.push(Token::new("word", raw, raw.to_uppercase(), offset)),
            "number" | "param" | "op" => out.push(Token::new(kind, raw, raw.to_string(), offset)),
            "comment" => {
                if let Some(list) = comment_list.as_deref_mut() {
                    list.push((offset, dmt_base::value::strip(&raw[2..]).to_string()));
                }
            }
            _ => {}
        }
        offset = char_at(byte_of[offset] + raw.len());
    }
    out.push(Token::end_token(chars.len()));
    Ok(out)
}

/// where the comment that starts with /* at start ends, None when it never does
fn comment_end(chars: &[char], start: usize) -> Option<usize> {
    let mut depth = 0i64;
    let mut index = start;
    while index + 1 < chars.len() {
        if chars[index] == '/' && chars[index + 1] == '*' {
            depth += 1;
            index += 2;
        } else if chars[index] == '*' && chars[index + 1] == '/' {
            depth -= 1;
            index += 2;
            if depth == 0 {
                return Some(index);
            }
        } else {
            index += 1;
        }
    }
    None
}

/// the words that are never a name written without quotes: where one stands, an alias ends
pub const RESERVED: &[&str] = &[
    "SELECT", "FROM", "WHERE", "GROUP", "BY", "HAVING", "ORDER", "UNION", "EXCEPT", "INTERSECT", "JOIN", "INNER", "LEFT", "RIGHT", "FULL", "OUTER", "CROSS", "ON", "AND", "OR", "NOT", "IN", "IS", "NULL",
    "LIKE", "BETWEEN", "AS", "ASC", "DESC", "OFFSET", "FETCH", "OPTION", "WITH", "TOP", "DISTINCT", "ALL", "EXISTS", "CASE", "WHEN", "THEN", "ELSE", "END", "FOR", "INTO", "ESCAPE", "APPLY",
    "PIVOT", "UNPIVOT", "LIMIT", "OVER", "SET", "VALUES", "INSERT", "UPDATE", "DELETE", "MERGE",
];

pub fn is_reserved(word: &str) -> bool {
    RESERVED.contains(&word)
}

pub const COMPARE_OP: [&str; 9] = ["=", "<>", "!=", "<", "<=", ">", ">=", "!<", "!>"];
/// what starts a T-SQL batch rather than a statement: variables, a statement built as text and run
pub const STATEMENT_BATCH: [&str; 4] = ["DECLARE", "SET", "EXEC", "EXECUTE"];
pub const STATEMENT_OTHER: [&str; 12] = ["INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "EXEC", "EXECUTE", "DECLARE", "SET", "TRUNCATE"];

/// the one SELECT statement of the text
pub fn sql_parse(text: &str) -> Read<Value> {
    Parser::new(sql_token_list(text, None)?, false).statement()
}

/// the one SELECT statement of the text, read as widely as T-SQL writes it: a common table expression
/// (cteList of the select), a query in FROM (select of a table)
pub fn sql_parse_wide(text: &str, comment_list: Option<&mut Vec<(usize, String)>>) -> Read<Value> {
    Parser::new(sql_token_list(text, comment_list)?, true).statement()
}

/// one expression, of tokens already read (the value a variable of a batch is given)
pub fn sql_parse_expr(token_list: &[Token]) -> Read<Value> {
    let end = token_list.last().map(Token::end).unwrap_or(0);
    let mut list = token_list.to_vec();
    list.push(Token::end_token(end));
    let mut parser = Parser::new(list, true);
    let expr = parser.expr()?;
    let rest = parser.peek(0).clone();
    if rest.kind != "end" {
        return Err(SqlError::sql(format!("{} was not expected here", py_repr(&rest.text)), rest.offset, rest.length));
    }
    Ok(expr)
}

pub struct Parser {
    token_list: Vec<Token>,
    index: usize,
    /// read for a conversion that computes what FetchXML cannot say: what FetchXML alone refuses is read
    is_wide: bool,
}

impl Parser {
    pub fn new(token_list: Vec<Token>, is_wide: bool) -> Parser {
        Parser { token_list, index: 0, is_wide }
    }

    /// what FetchXML cannot say; read widely, what the conversion has no rule for (wide: said its way)
    fn limit(&self, text: &str, offset: usize, length: usize, wide: &str) -> SqlError {
        if self.is_wide { SqlError::convert(if wide.is_empty() { text } else { wide }, offset, length) } else { SqlError::fetchxml(text, offset, length) }
    }

    fn last_end(&self) -> usize {
        self.token_list[self.index.saturating_sub(1)].end()
    }

    // ---------- the statement: the part to read first
    pub fn statement(&mut self) -> Read<Value> {
        let start = self.peek(0).clone();
        if start.kind == "end" {
            return Err(SqlError::sql("there is no SQL to translate", 0, 1));
        }
        let mut cte_list = Vec::new();
        if self.at_word(&["WITH"]) {
            if !self.is_wide {
                return Err(SqlError::fetchxml("a common table expression (WITH ... AS) cannot be written in FetchXML: write the query on its tables", start.offset, start.length));
            }
            cte_list = self.cte_list()?;
        }
        if start.kind == "word" && STATEMENT_BATCH.contains(&start.value.as_str()) {
            return Err(SqlError::fetchxml(
                format!(
                    "{} makes this a T-SQL batch: variables and a statement built as text and run by EXEC are SQL Server's own, which FetchXML (and Dataverse) has no way to run. One SELECT statement is translated here; T-SQL to C# takes the batch as it is, and writes it as a program running the FetchXML queries it needs",
                    start.value
                ),
                start.offset,
                start.length,
            ));
        }
        if start.kind == "word" && STATEMENT_OTHER.contains(&start.value.as_str()) {
            return Err(SqlError::fetchxml(format!("only SELECT is translated: FetchXML reads rows, {} is not a query", start.value), start.offset, start.length));
        }
        let mut select = self.select()?;
        select["cteList"] = Value::Array(cte_list);
        while self.take_op(";").is_some() {}
        let rest = self.peek(0).clone();
        if rest.kind != "end" {
            if rest.kind == "word" && (rest.value == "SELECT" || STATEMENT_OTHER.contains(&rest.value.as_str())) {
                return Err(self.limit("one statement is translated at a time: a FetchXML query is one SELECT", rest.offset, rest.length, "one SELECT is converted: the program written from it answers one result"));
            }
            return Err(SqlError::sql(format!("{} was not expected here", py_repr(&rest.text)), rest.offset, rest.length));
        }
        Ok(select)
    }

    /// WITH name [(column, ...)] AS ( select ), ...
    fn cte_list(&mut self) -> Read<Vec<Value>> {
        self.next();
        let mut out = Vec::new();
        loop {
            let start = self.peek(0).clone();
            let name = self.name_take("the name of a common table expression")?;
            let mut column_list = Vec::new();
            if self.take_op("(").is_some() {
                column_list = self.list_of(|parser| parser.name_take("the name of a column").map(Value::from))?;
                self.expect_op(")")?;
            }
            self.expect_word("AS")?;
            self.expect_op("(")?;
            let select = self.select()?;
            let close = self.expect_op(")")?;
            out.push(obj(vec![("name", json!(name)), ("columnList", Value::Array(column_list)), ("select", select), ("pos", json!(start.offset)), ("end", json!(close.end()))]));
            if self.take_op(",").is_none() {
                return Ok(out);
            }
        }
    }

    pub fn select(&mut self) -> Read<Value> {
        let start = self.expect_word("SELECT")?;
        let mut node = obj(vec![
            ("type", json!("select")),
            ("pos", json!(start.offset)),
            ("isDistinct", json!(false)),
            ("top", Value::Null),
            ("itemList", json!([])),
            ("table", Value::Null),
            ("joinList", json!([])),
            ("where", Value::Null),
            ("groupList", json!([])),
            ("having", Value::Null),
            ("orderList", json!([])),
            ("offset", Value::Null),
            ("fetch", Value::Null),
            ("hintList", json!([])),
            ("optionList", json!([])),
        ]);
        if self.take_word("DISTINCT").is_some() {
            node["isDistinct"] = json!(true);
        } else {
            self.take_word("ALL");
        }
        if self.at_word(&["TOP"]) {
            node["top"] = self.top()?;
        }
        node["itemList"] = Value::Array(self.list_of(|parser| parser.select_item())?);
        if self.at_word(&["INTO"]) {
            let offset = self.peek(0).offset;
            return Err(self.limit("SELECT ... INTO writes a table: FetchXML only reads", offset, 4, "SELECT ... INTO writes a table: what writes is written by hand"));
        }
        if !self.at_word(&["FROM"]) {
            let token = self.peek(0).clone();
            return Err(SqlError::sql("FROM is missing: a FetchXML query reads the rows of a table", token.offset, token.length));
        }
        self.next();
        node["table"] = self.table_ref()?;
        if self.at_op(",") {
            let offset = self.peek(0).offset;
            return Err(self.limit("tables listed with a comma cannot be translated: join them with JOIN ... ON", offset, 1, "tables listed with a comma have no rule yet: join them with JOIN ... ON"));
        }
        let mut join_list = Vec::new();
        while let Some(join) = self.join()? {
            join_list.push(join);
        }
        node["joinList"] = Value::Array(join_list);
        if self.take_word("WHERE").is_some() {
            node["where"] = self.cond()?;
        }
        if self.at_word(&["GROUP"]) {
            self.next();
            self.expect_word("BY")?;
            node["groupList"] = Value::Array(self.list_of(|parser| parser.expr())?);
        }
        if self.at_word(&["HAVING"]) {
            let token = self.next();
            let cond = self.cond()?;
            node["having"] = obj(vec![("pos", json!(token.offset)), ("end", json!(token.end())), ("cond", cond)]);
        }
        if self.at_word(&["ORDER"]) {
            self.next();
            self.expect_word("BY")?;
            node["orderList"] = Value::Array(self.list_of(|parser| parser.order_item())?);
        }
        if self.at_word(&["OFFSET"]) {
            let token = self.next();
            let mut offset = self.expr()?;
            offset["pos"] = json!(token.offset);
            node["offset"] = offset;
            if self.take_word("ROWS").is_none() && self.take_word("ROW").is_none() {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("OFFSET is followed by a number and ROWS", token.offset, token.length));
            }
            if self.take_word("FETCH").is_some() {
                if self.take_word("NEXT").is_none() && self.take_word("FIRST").is_none() {
                    let token = self.peek(0).clone();
                    return Err(SqlError::sql("FETCH is followed by NEXT", token.offset, token.length));
                }
                node["fetch"] = self.expr()?;
                if self.take_word("ROWS").is_none() && self.take_word("ROW").is_none() {
                    let token = self.peek(0).clone();
                    return Err(SqlError::sql("FETCH NEXT is followed by a number and ROWS ONLY", token.offset, token.length));
                }
                self.expect_word("ONLY")?;
            }
        }
        if self.at_word(&["LIMIT"]) {
            let token = self.peek(0).clone();
            return Err(SqlError::sql("LIMIT is not T-SQL: write SELECT TOP n, or OFFSET ... FETCH NEXT ...", token.offset, token.length));
        }
        if self.at_word(&["OPTION"]) {
            self.next();
            self.expect_op("(")?;
            node["optionList"] = Value::Array(self.list_of(|parser| Ok(parser.option_item()))?);
            self.expect_op(")")?;
        }
        for word in ["UNION", "EXCEPT", "INTERSECT"] {
            if self.at_word(&[word]) {
                let token = self.peek(0).clone();
                return Err(self.limit(
                    &format!("{word} joins the rows of two queries: a FetchXML query is one SELECT. Translate each and join their rows afterwards"),
                    token.offset,
                    token.length,
                    &format!("{word} has no rule yet: convert each SELECT and join their rows by hand"),
                ));
            }
        }
        if self.at_word(&["FOR"]) {
            let token = self.peek(0).clone();
            return Err(self.limit("FOR XML / FOR JSON shapes the answer: FetchXML answers rows", token.offset, token.length, "FOR XML / FOR JSON has no rule: the program answers rows"));
        }
        node["end"] = json!(self.last_end());
        Ok(node)
    }

    // ---------- the parts of a statement
    fn top(&mut self) -> Read<Value> {
        let start = self.next();
        let is_paren = self.take_op("(").is_some();
        let token = self.peek(0).clone();
        if token.kind != "number" && token.kind != "param" {
            return Err(SqlError::sql("TOP is followed by a number", token.offset, token.length));
        }
        self.next();
        if is_paren {
            self.expect_op(")")?;
        }
        if self.at_word(&["PERCENT"]) {
            let offset = self.peek(0).offset;
            return Err(self.limit("TOP ... PERCENT cannot be written in FetchXML: it takes a number of rows", offset, 7, "TOP ... PERCENT has no rule yet"));
        }
        if self.at_word(&["WITH"]) {
            let offset = self.peek(0).offset;
            return Err(self.limit("TOP ... WITH TIES cannot be written in FetchXML", offset, 4, "TOP ... WITH TIES has no rule yet"));
        }
        Ok(obj(vec![
            ("type", json!(if token.kind == "param" { "param" } else { "literal" })),
            ("kind", json!("number")),
            ("value", json!(token.text)),
            ("name", json!(token.text)),
            ("pos", json!(start.offset)),
            ("end", json!(self.last_end())),
        ]))
    }

    fn select_item(&mut self) -> Read<Value> {
        let start = self.peek(0).clone();
        let expr = self.expr()?;
        let alias = self.alias_take()?;
        Ok(obj(vec![("expr", expr), ("alias", alias.map(Value::from).unwrap_or(Value::Null)), ("pos", json!(start.offset)), ("end", json!(self.last_end()))]))
    }

    /// [AS] alias: a name, a quoted name, a text
    pub fn alias_take(&mut self) -> Read<Option<String>> {
        if self.take_word("AS").is_some() {
            let token = self.next();
            if !matches!(token.kind, "word" | "name" | "string") {
                return Err(SqlError::sql("AS is followed by a name", token.offset, token.length));
            }
            return Ok(Some(if token.kind == "word" { token.text } else { token.value }));
        }
        let token = self.peek(0).clone();
        if token.kind == "name" || token.kind == "string" || (token.kind == "word" && !is_reserved(&token.value)) {
            self.next();
            return Ok(Some(if token.kind == "word" { token.text } else { token.value }));
        }
        Ok(None)
    }

    fn table_ref(&mut self) -> Read<Value> {
        let start = self.peek(0).clone();
        if self.at_op("(") {
            if !self.is_wide {
                return Err(SqlError::fetchxml("a query in FROM (a derived table) cannot be written in FetchXML: name a table", start.offset, 1));
            }
            self.next();
            let select = self.select()?;
            self.expect_op(")")?;
            let Some(alias) = self.alias_take()? else {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("a query in FROM is given a name: ( SELECT ... ) AS name", token.offset, token.length));
            };
            let table = obj(vec![
                ("name", json!(alias)),
                ("partList", json!([alias])),
                ("alias", json!(alias)),
                ("hintList", json!([])),
                ("select", select),
                ("pivot", Value::Null),
                ("pos", json!(start.offset)),
                ("end", json!(self.last_end())),
            ]);
            return self.pivot_take(table);
        }
        let mut part_list = vec![self.name_take("the name of a table")?];
        while self.take_op(".").is_some() {
            part_list.push(self.name_take("the name of a table")?);
        }
        if self.at_op("(") {
            let offset = self.peek(0).offset;
            return Err(self.limit("a function in FROM cannot be written in FetchXML: name a table", offset, 1, "a function in FROM has no rule: name a table"));
        }
        let mut node = obj(vec![
            ("name", json!(part_list.last().cloned().unwrap_or_default())),
            ("partList", json!(part_list)),
            ("alias", Value::Null),
            ("hintList", json!([])),
            ("select", Value::Null),
            ("pivot", Value::Null),
            ("pos", json!(start.offset)),
            ("end", json!(self.last_end())),
        ]);
        self.hint_take(&mut node)?;
        node["alias"] = self.alias_take()?.map(Value::from).unwrap_or(Value::Null);
        self.hint_take(&mut node)?;
        node["end"] = json!(self.last_end());
        self.pivot_take(node)
    }

    /// table PIVOT ( aggregate(value) FOR column IN ([a], [b], ...) ) [AS] alias: the rows of the table with
    /// one column per value named, a table of its own under the alias
    fn pivot_take(&mut self, mut table: Value) -> Read<Value> {
        while self.at_word(&["PIVOT", "UNPIVOT"]) {
            let start = self.peek(0).clone();
            if start.value == "UNPIVOT" {
                return Err(self.limit(
                    "UNPIVOT turns columns into rows: a FetchXML query answers the rows of a table as they are",
                    start.offset,
                    start.length,
                    "UNPIVOT has no rule yet: write it as a UNION of one SELECT per column, by hand",
                ));
            }
            if !self.is_wide {
                return Err(SqlError::fetchxml(
                    "PIVOT turns rows into columns: a FetchXML query answers the rows of a table as they are. T-SQL to C# computes it after reading",
                    start.offset,
                    start.length,
                ));
            }
            self.next();
            self.expect_op("(")?;
            let agg = self.expr()?;
            let arg_list = l(&agg, "argList");
            if t(&agg) != "func" || b(&agg, "isStar") || b(&agg, "isOver") || arg_list.len() != 1 || t(&arg_list[0]) != "column" {
                return Err(SqlError::sql("PIVOT is followed by an aggregate of one column: PIVOT ( MAX(column) FOR ... )", n(&agg, "pos"), n(&agg, "end") - n(&agg, "pos")));
            }
            self.expect_word("FOR")?;
            let for_start = self.peek(0).clone();
            let mut for_name = self.name_take("the column PIVOT makes columns of")?;
            while self.take_op(".").is_some() {
                for_name = self.name_take("the column PIVOT makes columns of")?;
            }
            let for_column = obj(vec![("name", json!(for_name)), ("pos", json!(for_start.offset)), ("end", json!(self.last_end()))]);
            self.expect_word("IN")?;
            self.expect_op("(")?;
            let value_list = self.list_of(|parser| parser.pivot_value())?;
            self.expect_op(")")?;
            self.expect_op(")")?;
            let Some(alias) = self.alias_take()? else {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("a PIVOT is given a name: PIVOT ( ... ) AS name", token.offset, token.length));
            };
            let end = self.last_end();
            let value_column = agg["argList"][0].clone();
            let table_pos = table["pos"].clone();
            let pivot = obj(vec![
                ("table", table),
                ("agg", agg),
                ("valueColumn", value_column),
                ("forColumn", for_column),
                ("valueList", Value::Array(value_list)),
                ("pos", json!(start.offset)),
                ("end", json!(end)),
            ]);
            table = obj(vec![
                ("name", json!(alias)),
                ("partList", json!([alias])),
                ("alias", json!(alias)),
                ("hintList", json!([])),
                ("select", Value::Null),
                ("pivot", pivot),
                ("pos", table_pos),
                ("end", json!(end)),
            ]);
        }
        Ok(table)
    }

    /// [a] in the list of a PIVOT: a value of the column, written as the name of the column it becomes
    fn pivot_value(&mut self) -> Read<Value> {
        let token = self.peek(0).clone();
        if !matches!(token.kind, "name" | "word" | "number") {
            let tail = if token.kind != "end" { format!(", not {}", py_repr(&token.text)) } else { String::new() };
            return Err(SqlError::sql(format!("a value of the column was expected, written as a name: [value]{tail}"), token.offset, token.length));
        }
        self.next();
        Ok(obj(vec![("name", json!(if token.kind == "name" { token.value.clone() } else { token.text.clone() })), ("pos", json!(token.offset)), ("end", json!(token.end()))]))
    }

    /// WITH (NOLOCK, ...) after a table
    fn hint_take(&mut self, node: &mut Value) -> Read<()> {
        if self.at_word(&["WITH"]) && self.peek(1).kind == "op" && self.peek(1).text == "(" {
            self.next();
            self.next();
            let hint_list = self.list_of(|parser| parser.name_take("a table hint").map(|one| Value::from(one.to_uppercase())))?;
            if let Some(list) = node["hintList"].as_array_mut() {
                list.extend(hint_list);
            }
            self.expect_op(")")?;
        }
        Ok(())
    }

    fn join(&mut self) -> Read<Option<Value>> {
        let start = self.peek(0).clone();
        let mut kind: Option<String> = None;
        if self.take_word("INNER").is_some() {
            kind = Some("inner".into());
        } else if self.at_word(&["LEFT", "RIGHT", "FULL"]) {
            kind = Some(self.next().value.to_lowercase());
            self.take_word("OUTER");
        } else if self.at_word(&["CROSS"]) {
            self.next();
            if self.at_word(&["APPLY"]) {
                return self.apply(&start, false).map(Some);
            }
            kind = Some("cross".into());
        } else if self.at_word(&["OUTER"]) && self.peek(1).kind == "word" && self.peek(1).value == "APPLY" {
            self.next();
            return self.apply(&start, true).map(Some);
        }
        if !self.at_word(&["JOIN"]) {
            if kind.is_some() {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("JOIN is missing", token.offset, token.length));
            }
            return Ok(None);
        }
        self.next();
        let table = self.table_ref()?;
        let mut on = Value::Null;
        if kind.as_deref() != Some("cross") {
            if !self.at_word(&["ON"]) {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("ON is missing: a join says which columns are equal", token.offset, token.length));
            }
            self.next();
            on = self.cond()?;
        }
        Ok(Some(obj(vec![("kind", json!(kind.unwrap_or_else(|| "inner".into()))), ("table", table), ("on", on), ("pos", json!(start.offset)), ("end", json!(self.last_end()))])))
    }

    /// CROSS | OUTER APPLY function(values) alias: the rows the function answers for each row so far. Of a
    /// query ( SELECT ... ) it has no rule
    fn apply(&mut self, start: &Token, is_outer: bool) -> Read<Value> {
        let word = if is_outer { "OUTER APPLY" } else { "CROSS APPLY" };
        let apply = self.next();
        if !self.is_wide {
            return Err(SqlError::fetchxml(format!("{word} cannot be written in FetchXML"), start.offset, apply.end() - start.offset));
        }
        let token = self.peek(0).clone();
        if !(token.kind == "word" && !is_reserved(&token.value) && self.peek(1).kind == "op" && self.peek(1).text == "(") {
            return Err(SqlError::convert(format!("{word} of a query has no rule yet (of STRING_SPLIT it has): write it as a join"), start.offset, apply.end() - start.offset));
        }
        let name_token = self.next();
        let func = self.func(&name_token)?;
        let Some(alias) = self.alias_take()? else {
            let next = self.peek(0).clone();
            return Err(SqlError::sql(format!("what {word} answers is given a name: {word} {}(...) name", token.text), next.offset, next.length));
        };
        let end = self.last_end();
        let table = obj(vec![
            ("name", json!(alias)),
            ("partList", json!([alias])),
            ("alias", json!(alias)),
            ("hintList", json!([])),
            ("select", Value::Null),
            ("pivot", Value::Null),
            ("func", func),
            ("pos", json!(token.offset)),
            ("end", json!(end)),
        ]);
        Ok(obj(vec![("kind", json!("apply")), ("isOuter", json!(is_outer)), ("table", table), ("on", Value::Null), ("pos", json!(start.offset)), ("end", json!(end))]))
    }

    fn order_item(&mut self) -> Read<Value> {
        let expr = self.expr()?;
        let mut is_desc = false;
        if self.take_word("DESC").is_some() {
            is_desc = true;
        } else {
            self.take_word("ASC");
        }
        Ok(obj(vec![("expr", expr), ("isDesc", json!(is_desc))]))
    }

    fn option_item(&mut self) -> Value {
        let start = self.peek(0).clone();
        let mut word_list: Vec<String> = Vec::new();
        let mut depth = 0i64;
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" || (depth == 0 && token.kind == "op" && (token.text == "," || token.text == ")")) {
                break;
            }
            if token.kind == "op" && token.text == "(" {
                depth += 1;
            }
            if token.kind == "op" && token.text == ")" {
                depth -= 1;
            }
            word_list.push(if token.kind == "word" { token.value.clone() } else { token.text.clone() });
            self.next();
        }
        obj(vec![("text", json!(word_list.join(" "))), ("pos", json!(start.offset)), ("end", json!(self.last_end()))])
    }

    // ---------- conditions
    pub fn cond(&mut self) -> Read<Value> {
        let mut item_list = vec![self.cond_and()?];
        while self.take_word("OR").is_some() {
            item_list.push(self.cond_and()?);
        }
        Ok(Self::joined("or", item_list))
    }

    fn joined(kind: &str, mut item_list: Vec<Value>) -> Value {
        if item_list.len() == 1 {
            return item_list.remove(0);
        }
        let (pos, end) = (item_list[0]["pos"].clone(), item_list[item_list.len() - 1]["end"].clone());
        obj(vec![("type", json!(kind)), ("itemList", Value::Array(item_list)), ("pos", pos), ("end", end)])
    }

    fn cond_and(&mut self) -> Read<Value> {
        let mut item_list = vec![self.cond_not()?];
        while self.take_word("AND").is_some() {
            item_list.push(self.cond_not()?);
        }
        Ok(Self::joined("and", item_list))
    }

    fn cond_not(&mut self) -> Read<Value> {
        if self.at_word(&["NOT"]) {
            let start = self.next();
            let item = self.cond_not()?;
            let end = item["end"].clone();
            return Ok(obj(vec![("type", json!("not")), ("item", item), ("pos", json!(start.offset)), ("end", end)]));
        }
        self.predicate()
    }

    fn predicate(&mut self) -> Read<Value> {
        let start = self.peek(0).clone();
        if self.at_word(&["EXISTS"]) {
            self.next();
            self.expect_op("(")?;
            let select = self.select()?;
            let close = self.expect_op(")")?;
            return Ok(obj(vec![("type", json!("exists")), ("select", select), ("pos", json!(start.offset)), ("end", json!(close.end()))]));
        }
        if self.at_op("(") {
            // ( condition ), unless what follows shows it was ( value ) of a comparison
            let saved = self.index;
            let first: Read<Option<Value>> = (|| {
                self.next();
                let inner = self.cond()?;
                let close = self.expect_op(")")?;
                let after = self.peek(0).clone();
                let is_value = (after.kind == "op" && (COMPARE_OP.contains(&after.text.as_str()) || ["+", "-", "*", "/", "%"].contains(&after.text.as_str())))
                    || (after.kind == "word" && ["IS", "IN", "LIKE", "BETWEEN"].contains(&after.value.as_str()));
                let is_not_value = after.kind == "word" && after.value == "NOT" && self.peek(1).kind == "word" && ["IN", "LIKE", "BETWEEN"].contains(&self.peek(1).value.as_str());
                if !is_value && !is_not_value {
                    if matches!(t(&inner), "and" | "or") {
                        let mut out = inner;
                        out["pos"] = json!(start.offset);
                        out["end"] = json!(close.end());
                        return Ok(Some(out));
                    }
                    return Ok(Some(inner));
                }
                Ok(None)
            })();
            let first_error = match first {
                Ok(Some(found)) => return Ok(found),
                Ok(None) => None,
                Err(error) => Some(error),
            };
            self.index = saved;
            return match self.predicate_of_expr() {
                Ok(found) => Ok(found),
                Err(error) => Err(first_error.unwrap_or(error)),
            };
        }
        self.predicate_of_expr()
    }

    fn predicate_of_expr(&mut self) -> Read<Value> {
        let left = self.expr()?;
        let token = self.peek(0).clone();
        let left_pos = left["pos"].clone();
        if token.kind == "op" && COMPARE_OP.contains(&token.text.as_str()) {
            self.next();
            if self.at_word(&["ALL", "ANY", "SOME"]) {
                let found = self.peek(0).clone();
                return Err(self.limit(
                    &format!("a comparison with {} of a query cannot be written in FetchXML", found.value),
                    found.offset,
                    found.length,
                    &format!("a comparison with {} of a query has no rule yet", found.value),
                ));
            }
            let right = self.expr()?;
            let end = right["end"].clone();
            return Ok(obj(vec![("type", json!("compare")), ("op", json!(token.text)), ("left", left), ("right", right), ("pos", left_pos), ("end", end)]));
        }
        if self.at_word(&["IS"]) {
            self.next();
            let is_not = self.take_word("NOT").is_some();
            let close = self.expect_word("NULL")?;
            return Ok(obj(vec![("type", json!("null")), ("expr", left), ("isNot", json!(is_not)), ("pos", left_pos), ("end", json!(close.end()))]));
        }
        let mut is_not = false;
        if self.at_word(&["NOT"]) {
            self.next();
            is_not = true;
        }
        if self.take_word("IN").is_some() {
            self.expect_op("(")?;
            if self.at_word(&["SELECT"]) {
                let select = self.select()?;
                let close = self.expect_op(")")?;
                return Ok(obj(vec![("type", json!("in")), ("expr", left), ("select", select), ("isNot", json!(is_not)), ("pos", left_pos), ("end", json!(close.end()))]));
            }
            let item_list = self.list_of(|parser| parser.expr())?;
            let close = self.expect_op(")")?;
            return Ok(obj(vec![("type", json!("in")), ("expr", left), ("itemList", Value::Array(item_list)), ("isNot", json!(is_not)), ("pos", left_pos), ("end", json!(close.end()))]));
        }
        if self.take_word("LIKE").is_some() {
            let pattern = self.expr()?;
            let mut end = pattern["end"].clone();
            let mut escape = Value::Null;
            if self.take_word("ESCAPE").is_some() {
                escape = self.expr()?;
                end = escape["end"].clone();
            }
            return Ok(obj(vec![("type", json!("like")), ("expr", left), ("pattern", pattern), ("escape", escape), ("isNot", json!(is_not)), ("pos", left_pos), ("end", end)]));
        }
        if self.take_word("BETWEEN").is_some() {
            let low = self.expr()?;
            self.expect_word("AND")?;
            let high = self.expr()?;
            let end = high["end"].clone();
            return Ok(obj(vec![("type", json!("between")), ("expr", left), ("low", low), ("high", high), ("isNot", json!(is_not)), ("pos", left_pos), ("end", end)]));
        }
        if is_not {
            return Err(SqlError::sql("NOT is followed by IN, LIKE or BETWEEN here", token.offset, token.length));
        }
        Err(SqlError::sql("a condition compares something: =, <>, <, >, IN, LIKE, BETWEEN or IS NULL is missing", n(&left, "pos"), n(&left, "end") - n(&left, "pos")))
    }

    // ---------- expressions
    pub fn expr(&mut self) -> Read<Value> {
        let mut left = self.expr_term()?;
        while self.peek(0).kind == "op" && (self.peek(0).text == "+" || self.peek(0).text == "-") {
            let op = self.next().text;
            let right = self.expr_term()?;
            left = Self::binary(&op, left, right);
        }
        Ok(left)
    }

    fn binary(op: &str, left: Value, right: Value) -> Value {
        let (pos, end) = (left["pos"].clone(), right["end"].clone());
        obj(vec![("type", json!("binary")), ("op", json!(op)), ("left", left), ("right", right), ("pos", pos), ("end", end)])
    }

    fn expr_term(&mut self) -> Read<Value> {
        let mut left = self.expr_unary()?;
        while self.peek(0).kind == "op" && ["*", "/", "%"].contains(&self.peek(0).text.as_str()) {
            let op = self.next().text;
            let right = self.expr_unary()?;
            left = Self::binary(&op, left, right);
        }
        Ok(left)
    }

    fn expr_unary(&mut self) -> Read<Value> {
        let token = self.peek(0).clone();
        if token.kind == "op" && (token.text == "-" || token.text == "+") {
            self.next();
            let operand = self.expr_unary()?;
            if t(&operand) == "literal" && s(&operand, "kind") == "number" {
                let written = s(&operand, "value").to_string();
                let value = if token.text == "+" { written } else if let Some(rest) = written.strip_prefix('-') { rest.to_string() } else { format!("-{written}") };
                let mut out = operand;
                out["value"] = json!(value);
                out["pos"] = json!(token.offset);
                return Ok(out);
            }
            let end = operand["end"].clone();
            return Ok(obj(vec![("type", json!("unary")), ("op", json!(token.text)), ("operand", operand), ("pos", json!(token.offset)), ("end", end)]));
        }
        self.expr_primary()
    }

    fn expr_primary(&mut self) -> Read<Value> {
        let token = self.peek(0).clone();
        let literal = |kind: &str, value: Value| obj(vec![("type", json!("literal")), ("kind", json!(kind)), ("value", value), ("pos", json!(token.offset)), ("end", json!(token.end()))]);
        if token.kind == "number" {
            self.next();
            return Ok(literal("number", json!(token.text)));
        }
        if token.kind == "string" {
            self.next();
            return Ok(literal("string", json!(token.value)));
        }
        if token.kind == "param" {
            self.next();
            return Ok(obj(vec![("type", json!("param")), ("name", json!(token.text)), ("pos", json!(token.offset)), ("end", json!(token.end()))]));
        }
        if token.kind == "op" && token.text == "*" {
            self.next();
            return Ok(obj(vec![("type", json!("star")), ("table", Value::Null), ("pos", json!(token.offset)), ("end", json!(token.end()))]));
        }
        if token.kind == "op" && token.text == "(" {
            self.next();
            if self.at_word(&["SELECT"]) {
                let select = self.select()?;
                let close = self.expect_op(")")?;
                return Ok(obj(vec![("type", json!("subquery")), ("select", select), ("pos", json!(token.offset)), ("end", json!(close.end()))]));
            }
            let mut inner = self.expr()?;
            let close = self.expect_op(")")?;
            inner["pos"] = json!(token.offset);
            inner["end"] = json!(close.end());
            return Ok(inner);
        }
        if token.kind == "word" && token.value == "NULL" {
            self.next();
            return Ok(literal("null", Value::Null));
        }
        if token.kind == "word" && token.value == "CASE" {
            return self.case();
        }
        let is_call = token.kind == "word" && self.peek(1).kind == "op" && self.peek(1).text == "(";
        if is_call && (token.value == "CAST" || token.value == "TRY_CAST") {
            self.next();
            self.next();
            let inner = self.expr()?;
            self.expect_word("AS")?;
            let (type_name, type_arg_list) = self.type_take()?;
            let close = self.expect_op(")")?;
            return Ok(obj(vec![
                ("type", json!("cast")),
                ("expr", inner),
                ("typeName", json!(type_name)),
                ("typeArgList", json!(type_arg_list)),
                ("style", Value::Null),
                ("pos", json!(token.offset)),
                ("end", json!(close.end())),
            ]));
        }
        if is_call && (token.value == "CONVERT" || token.value == "TRY_CONVERT") {
            // CONVERT(type, value [, style]): a cast whose type comes first
            self.next();
            self.next();
            let (type_name, type_arg_list) = self.type_take()?;
            self.expect_op(",")?;
            let inner = self.expr()?;
            let style = if self.take_op(",").is_some() { self.expr()? } else { Value::Null };
            let close = self.expect_op(")")?;
            return Ok(obj(vec![
                ("type", json!("cast")),
                ("expr", inner),
                ("typeName", json!(type_name)),
                ("typeArgList", json!(type_arg_list)),
                ("style", style),
                ("pos", json!(token.offset)),
                ("end", json!(close.end())),
            ]));
        }
        if is_call && token.value == "IIF" {
            // IIF(condition, a, b): CASE WHEN condition THEN a ELSE b END
            self.next();
            self.next();
            let when = self.cond()?;
            self.expect_op(",")?;
            let then = self.expr()?;
            self.expect_op(",")?;
            let other = self.expr()?;
            let close = self.expect_op(")")?;
            return Ok(obj(vec![
                ("type", json!("case")),
                ("operand", Value::Null),
                ("whenList", json!([obj(vec![("when", when), ("then", then)])])),
                ("else", other),
                ("pos", json!(token.offset)),
                ("end", json!(close.end())),
            ]));
        }
        if is_call && (token.value == "LEFT" || token.value == "RIGHT") {
            // the functions LEFT(text, n) and RIGHT(text, n): words of a join anywhere else
            let name_token = self.next();
            return self.func(&name_token);
        }
        if token.kind == "name" || (token.kind == "word" && !is_reserved(&token.value)) {
            return self.name_expr();
        }
        if token.kind == "end" {
            return Err(SqlError::sql("the statement ends where a value was expected", token.offset, 1));
        }
        Err(SqlError::sql(format!("{} was not expected here", py_repr(&token.text)), token.offset, token.length))
    }

    /// a column (a.b), every column of a table (a.*), or a function called
    fn name_expr(&mut self) -> Read<Value> {
        let start = self.peek(0).clone();
        let first = self.next();
        if first.kind == "word" && self.at_op("(") {
            return self.func(&first);
        }
        let mut part_list = vec![if first.kind == "word" { first.text.clone() } else { first.value.clone() }];
        while self.at_op(".") {
            self.next();
            let token = self.peek(0).clone();
            if token.kind == "op" && token.text == "*" {
                self.next();
                return Ok(obj(vec![("type", json!("star")), ("table", json!(part_list.last().cloned().unwrap_or_default())), ("pos", json!(start.offset)), ("end", json!(token.end()))]));
            }
            part_list.push(self.name_take("the name of a column")?);
        }
        let table = if part_list.len() > 1 { json!(part_list[part_list.len() - 2]) } else { Value::Null };
        Ok(obj(vec![("type", json!("column")), ("table", table), ("name", json!(part_list[part_list.len() - 1])), ("pos", json!(start.offset)), ("end", json!(self.last_end()))]))
    }

    fn func(&mut self, name_token: &Token) -> Read<Value> {
        self.expect_op("(")?;
        let mut node = obj(vec![
            ("type", json!("func")),
            ("name", json!(name_token.value.to_lowercase())),
            ("argList", json!([])),
            ("isStar", json!(false)),
            ("isDistinct", json!(false)),
            ("isOver", json!(false)),
            ("over", Value::Null),
            ("pos", json!(name_token.offset)),
        ]);
        if self.take_word("DISTINCT").is_some() {
            node["isDistinct"] = json!(true);
        } else {
            self.take_word("ALL");
        }
        if self.at_op("*") {
            self.next();
            node["isStar"] = json!(true);
        } else if !self.at_op(")") {
            node["argList"] = Value::Array(self.list_of(|parser| parser.expr())?);
        }
        let close = self.expect_op(")")?;
        node["end"] = json!(close.end());
        if self.at_word(&["OVER"]) && self.peek(1).kind == "op" && self.peek(1).text == "(" {
            let over = self.over()?;
            node["end"] = over["end"].clone();
            node["over"] = over;
            node["isOver"] = json!(true);
        }
        Ok(node)
    }

    /// OVER ( [PARTITION BY value, ...] [ORDER BY value [DESC], ...] [ROWS | RANGE ...] ): the rows a window
    /// function is computed over. The frame (ROWS ...) is kept as it is written
    fn over(&mut self) -> Read<Value> {
        let start = self.next();
        self.expect_op("(")?;
        let mut node = obj(vec![("partitionList", json!([])), ("orderList", json!([])), ("frame", json!("")), ("pos", json!(start.offset))]);
        if self.at_word(&["PARTITION"]) {
            self.next();
            self.expect_word("BY")?;
            node["partitionList"] = Value::Array(self.list_of(|parser| parser.expr())?);
        }
        if self.at_word(&["ORDER"]) {
            self.next();
            self.expect_word("BY")?;
            node["orderList"] = Value::Array(self.list_of(|parser| parser.order_item())?);
        }
        let mut word_list: Vec<String> = Vec::new();
        let mut depth = 0i64;
        while self.peek(0).kind != "end" && !(depth == 0 && self.at_op(")")) {
            let token = self.next();
            depth += if token.kind == "op" && token.text == "(" {
                1
            } else if token.kind == "op" && token.text == ")" {
                -1
            } else {
                0
            };
            word_list.push(token.text);
        }
        if let Some(first) = word_list.first() {
            if !["ROWS", "RANGE"].contains(&first.to_uppercase().as_str()) {
                let token = self.token_list[self.index - word_list.len()].clone();
                return Err(SqlError::sql(format!("{} was not expected in OVER ( PARTITION BY ... ORDER BY ... )", py_repr(&token.text)), token.offset, token.length));
            }
        }
        node["frame"] = json!(word_list.join(" "));
        node["end"] = json!(self.expect_op(")")?.end());
        Ok(node)
    }

    /// CASE WHEN condition THEN value ... [ELSE value] END, or CASE value WHEN value THEN value ...
    fn case(&mut self) -> Read<Value> {
        let start = self.next();
        let operand = if self.at_word(&["WHEN"]) { Value::Null } else { self.expr()? };
        let mut when_list = Vec::new();
        while self.take_word("WHEN").is_some() {
            let when = if operand.is_null() { self.cond()? } else { self.expr()? };
            self.expect_word("THEN")?;
            let then = self.expr()?;
            when_list.push(obj(vec![("when", when), ("then", then)]));
        }
        if when_list.is_empty() {
            let token = self.peek(0).clone();
            return Err(SqlError::sql("CASE is followed by WHEN ... THEN", token.offset, token.length));
        }
        let other = if self.take_word("ELSE").is_some() { self.expr()? } else { Value::Null };
        if !self.at_word(&["END"]) {
            let token = self.peek(0).clone();
            if token.kind == "end" {
                return Err(SqlError::sql("a CASE that never ends: END is missing", start.offset, 4));
            }
            return Err(SqlError::sql(format!("END of the CASE was expected, not {}", py_repr(&token.text)), token.offset, token.length));
        }
        let close = self.next();
        Ok(obj(vec![("type", json!("case")), ("operand", operand), ("whenList", Value::Array(when_list)), ("else", other), ("pos", json!(start.offset)), ("end", json!(close.end()))]))
    }

    /// the name of a type and what stands in its brackets: varchar(10) is ('varchar', ['10'])
    fn type_take(&mut self) -> Read<(String, Vec<String>)> {
        let name = self.name_take("the name of a type")?.to_lowercase();
        let mut arg_list = Vec::new();
        if self.take_op("(").is_some() {
            while !self.at_op(")") && self.peek(0).kind != "end" {
                let token = self.next();
                if !(token.kind == "op" && token.text == ",") {
                    arg_list.push(token.text.to_lowercase());
                }
            }
            self.expect_op(")")?;
        }
        Ok((name, arg_list))
    }

    // ---------- the tokens
    pub fn peek(&self, ahead: usize) -> &Token {
        &self.token_list[(self.index + ahead).min(self.token_list.len() - 1)]
    }

    pub fn next(&mut self) -> Token {
        let token = self.peek(0).clone();
        if token.kind != "end" {
            self.index += 1;
        }
        token
    }

    pub fn at_word(&self, word: &[&str]) -> bool {
        let token = self.peek(0);
        token.kind == "word" && word.contains(&token.value.as_str())
    }

    pub fn take_word(&mut self, word: &str) -> Option<Token> {
        if self.at_word(&[word]) { Some(self.next()) } else { None }
    }

    pub fn expect_word(&mut self, word: &str) -> Read<Token> {
        let token = self.peek(0).clone();
        if !self.at_word(&[word]) {
            let tail = if token.kind != "end" { format!(", not {}", py_repr(&token.text)) } else { ": the statement ends here".to_string() };
            return Err(SqlError::sql(format!("{word} was expected{tail}"), token.offset, token.length));
        }
        Ok(self.next())
    }

    pub fn at_op(&self, op: &str) -> bool {
        let token = self.peek(0);
        token.kind == "op" && token.text == op
    }

    pub fn take_op(&mut self, op: &str) -> Option<Token> {
        if self.at_op(op) { Some(self.next()) } else { None }
    }

    pub fn expect_op(&mut self, op: &str) -> Read<Token> {
        let token = self.peek(0).clone();
        if !self.at_op(op) {
            let tail = if token.kind != "end" { format!(", not {}", py_repr(&token.text)) } else { ": the statement ends here".to_string() };
            return Err(SqlError::sql(format!("{} was expected{tail}", py_repr(op)), token.offset, token.length));
        }
        Ok(self.next())
    }

    pub fn name_take(&mut self, what: &str) -> Read<String> {
        let token = self.peek(0).clone();
        if token.kind == "name" {
            self.next();
            return Ok(token.value);
        }
        if token.kind == "word" && !is_reserved(&token.value) {
            self.next();
            return Ok(token.text);
        }
        let tail = if token.kind != "end" { format!(", not {}", py_repr(&token.text)) } else { ": the statement ends here".to_string() };
        Err(SqlError::sql(format!("{what} was expected{tail}"), token.offset, token.length))
    }

    pub fn list_of(&mut self, mut read: impl FnMut(&mut Parser) -> Read<Value>) -> Read<Vec<Value>> {
        let mut out = vec![read(self)?];
        while self.take_op(",").is_some() {
            out.push(read(self)?);
        }
        Ok(out)
    }
}
