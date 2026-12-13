//! A T-SQL batch read down to the one SELECT statement it runs (doc/s2f_impl_tsql2csharp.md#the-batch), as
//! python's `dmt/sql2fetchxml/tsql_batch.py` reads it: variables, a statement put together as text in several
//! of them, and EXEC running the text, resolved before anything is converted.
//!
//! ```text
//! batch_resolve(text, input_list) -> Batch { sql, origin, is_batch, variable_by_name, comment_list, note_list }
//!     input_list       the variables given from outside the text (a value of a report screen)
//!     sql              the one statement: the text EXEC runs, or the SELECT written in the batch
//!     origin           for each character of sql, where it stands in the text given
//!     variable_by_name the variables the statement may still name: { name, typeText, tokenList, isOpaque, pos }
//!     note_list        what was decided that changes how the statement reads: (text, offset, length)
//! an error: the batch is not T-SQL as it can be read (sql); it does what cannot be resolved before it
//! runs (convert)
//! ```
//!
//! Start reading at BatchReader::run.

use std::collections::{BTreeMap, HashSet};

use dmt_base::difflib::{SequenceMatcher, chars_of};

use crate::node::{is_digit, py_repr, words};
use crate::parse::{Read, SqlError, Token, sql_token_list};

/// what a statement of a batch starts with: where one stands outside brackets, the statement before it ends
const STATEMENT_START: [&str; 23] = [
    "DECLARE", "SET", "EXEC", "EXECUTE", "GO", "PRINT", "IF", "WHILE", "BEGIN", "USE", "RETURN", "INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "ALTER", "DROP", "TRUNCATE", "OPEN", "FETCH", "CLOSE",
    "DEALLOCATE",
];
/// what joins two SELECT of one statement: a SELECT after one of them starts no statement
const SET_OPERATOR: [&str; 4] = ["UNION", "ALL", "EXCEPT", "INTERSECT"];
pub const TYPE_TEXT: [&str; 7] = ["char", "varchar", "nchar", "nvarchar", "text", "ntext", "sysname"];
/// what a test added by IF cannot hold outside brackets: it would end the condition it is added to
const TEST_END: [&str; 13] = ["WHERE", "ORDER", "GROUP", "HAVING", "JOIN", "ON", "UNION", "EXCEPT", "INTERSECT", "SELECT", "FROM", "APPLY", "OPTION"];

fn no_rule(word: &str) -> Option<&'static str> {
    Some(match word {
        "IF" => "IF decides at run time what the batch does",
        "WHILE" => "WHILE repeats a part of the batch",
        "BEGIN" => "BEGIN ... END is a block of statements",
        "RETURN" => "RETURN ends the batch early",
        "INSERT" => "INSERT writes rows",
        "UPDATE" => "UPDATE writes rows",
        "DELETE" => "DELETE removes rows",
        "MERGE" => "MERGE writes rows",
        "CREATE" => "CREATE makes an object of the database",
        "ALTER" => "ALTER changes an object of the database",
        "DROP" => "DROP removes an object of the database",
        "TRUNCATE" => "TRUNCATE empties a table",
        "OPEN" | "FETCH" | "CLOSE" | "DEALLOCATE" => "a cursor goes through rows one at a time",
        _ => return None,
    })
}

/// a text, and for each of its characters where it stands in the text of the batch
#[derive(Clone, Debug, Default)]
pub struct Piece {
    pub text: Vec<char>,
    pub origin: Vec<usize>,
    pub is_number: bool,
}

impl Piece {
    pub fn new(text: &str, origin: Vec<usize>) -> Piece {
        Piece { text: text.chars().collect(), origin, is_number: false }
    }

    fn of(text: Vec<char>, origin: Vec<usize>) -> Piece {
        Piece { text, origin, is_number: false }
    }

    pub fn string(&self) -> String {
        self.text.iter().collect()
    }

    fn plus(&self, other: &Piece) -> Piece {
        Piece::of([self.text.clone(), other.text.clone()].concat(), [self.origin.clone(), other.origin.clone()].concat())
    }
}

/// a value that is not the same every time the batch runs: why, and where
struct NotConstant {
    text: String,
    offset: usize,
    length: usize,
}

enum ValueError {
    Not(NotConstant),
    Sql(SqlError),
}

impl From<SqlError> for ValueError {
    fn from(error: SqlError) -> ValueError {
        ValueError::Sql(error)
    }
}

fn not(text: impl Into<String>, offset: usize, length: usize) -> ValueError {
    ValueError::Not(NotConstant { text: text.into(), offset, length })
}

/// a variable of a batch
#[derive(Clone, Debug)]
pub struct Variable {
    pub name: String,
    pub type_text: String,
    pub value: Option<Piece>,
    /// the tokens of the value it was given, None when it was given none
    pub token_list: Option<Vec<Token>>,
    pub is_opaque: bool,
    pub pos: usize,
}

/// what a batch resolves to
pub struct Batch {
    pub sql: String,
    pub origin: Vec<usize>,
    pub is_batch: bool,
    /// by the name in small letters, in the order they were declared
    pub variable_by_name: Vec<(String, Variable)>,
    pub comment_list: Vec<(usize, String)>,
    pub note_list: Vec<(String, usize, usize)>,
}

pub fn batch_resolve(text: &str, input_list: &[String]) -> Read<Batch> {
    let mut batch = BatchReader::new(text, input_list)?;
    batch.run()?;
    batch.undeclared_check()?;
    batch.result()
}

/// a variable given from outside, as the variables of a batch are keyed: @name in small letters
pub fn input_key(name: &str) -> String {
    format!("@{}", dmt_base::value::strip(name).trim_start_matches('@').to_lowercase())
}

/// python's difflib.get_close_matches(word, possibility, n=1, cutoff=0.6): the one most alike
fn close_match(word: &str, possibility_list: &[String]) -> Option<String> {
    let b = chars_of(word);
    let mut best: Option<(f64, String)> = None;
    for one in possibility_list {
        let a = chars_of(one);
        let ratio = SequenceMatcher::new(&a, &b).ratio();
        if ratio >= 0.6 && best.as_ref().is_none_or(|(score, text)| ratio > *score || (ratio == *score && one > text)) {
            best = Some((ratio, one.clone()));
        }
    }
    best.map(|(_, text)| text)
}

/// what is said of a variable never declared: a name mistyped is the usual cause, so the declared name
/// closest to it is said, and how a value given from outside is named
pub fn undeclared_text(name: &str, known_list: &[String], what: &str) -> String {
    let mut known_by_key: Vec<(String, String)> = Vec::new();
    for one in known_list {
        let key = one.to_lowercase();
        match known_by_key.iter_mut().find(|(found, _)| *found == key) {
            Some(found) => found.1 = one.clone(),
            None => known_by_key.push((key, one.clone())),
        }
    }
    let key_list: Vec<String> = known_by_key.iter().map(|(key, _)| key.clone()).collect();
    let hint = close_match(&name.to_lowercase(), &key_list)
        .and_then(|close| known_by_key.iter().find(|(key, _)| *key == close).map(|(_, said)| format!(" Is it {said}?")))
        .unwrap_or_default();
    if what != "is named" {
        return format!("{name} {what}, and was never declared.{hint}");
    }
    format!(
        "{name} {what}, and was never declared.{hint} A variable given from outside the text (a value of a report screen) is named among the inputs of the options of the conversion: the program then takes it from its settings (Parameter.{})",
        name.trim_start_matches('@')
    )
}

struct Statement {
    piece: Piece,
    pos: usize,
    length: usize,
}

pub struct BatchReader {
    text: Vec<char>,
    input_set: HashSet<String>,
    comment_list: Vec<(usize, String)>,
    token_list: Vec<Token>,
    index: usize,
    variable: Vec<(String, Variable)>,
    statement_list: Vec<Statement>,
    note_list: Vec<(String, usize, usize)>,
    is_batch: bool,
}

fn is_op(token: &Token, op: &str) -> bool {
    token.kind == "op" && token.text == op
}

fn is_word(token: &Token, word: &str) -> bool {
    token.kind == "word" && token.value == word
}

impl BatchReader {
    fn new(text: &str, input_list: &[String]) -> Read<BatchReader> {
        let mut comment_list = Vec::new();
        let token_list = sql_token_list(text, Some(&mut comment_list))?;
        Ok(BatchReader {
            text: text.chars().collect(),
            input_set: input_list.iter().map(|name| input_key(name)).collect(),
            comment_list,
            token_list,
            index: 0,
            variable: Vec::new(),
            statement_list: Vec::new(),
            note_list: Vec::new(),
            is_batch: false,
        })
    }

    fn variable_get(&self, key: &str) -> Option<&Variable> {
        self.variable.iter().find(|(name, _)| name == key).map(|(_, one)| one)
    }

    fn variable_mut(&mut self, key: &str) -> Option<&mut Variable> {
        self.variable.iter_mut().find(|(name, _)| name == key).map(|(_, one)| one)
    }

    fn variable_put(&mut self, key: String, one: Variable) {
        match self.variable.iter_mut().find(|(name, _)| *name == key) {
            Some(found) => found.1 = one,
            None => self.variable.push((key, one)),
        }
    }

    fn slice(&self, pos: usize, end: usize) -> String {
        crate::node::char_slice(&self.text, pos, end)
    }

    // ---------- the batch: the part to read first
    fn run(&mut self) -> Read<()> {
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" {
                break;
            }
            if is_op(&token, ";") {
                self.next();
                continue;
            }
            if token.kind != "word" {
                return Err(SqlError::sql(format!("{} was not expected at the start of a statement", py_repr(&token.text)), token.offset, token.length));
            }
            match token.value.as_str() {
                "GO" => {
                    self.next();
                }
                "DECLARE" => self.declare()?,
                "SET" => self.set()?,
                "EXEC" | "EXECUTE" => self.exec()?,
                "IF" => self.if_test()?,
                "SELECT" | "WITH" => self.statement()?,
                "PRINT" | "USE" => {
                    // says something, or names the database: neither changes what is answered
                    self.is_batch = true;
                    self.next();
                    self.skip_to_statement_end();
                }
                word => match no_rule(word) {
                    Some(why) => {
                        return Err(SqlError::convert(
                            format!("{why}: a batch is resolved only when it is variables, texts joined and one statement run. Write this part by hand"),
                            token.offset,
                            token.length,
                        ));
                    }
                    None => return Err(SqlError::sql(format!("{} starts no statement of T-SQL that is read here", py_repr(&token.text)), token.offset, token.length)),
                },
            }
        }
        Ok(())
    }

    // ---------- variables never declared
    /// declared in the batch, a parameter of sp_executesql, given from outside, or a function of SQL Server (@@ROWCOUNT)
    fn is_known(&self, name: &str) -> bool {
        name.starts_with("@@") || self.variable_get(&name.to_lowercase()).is_some() || self.input_set.contains(&name.to_lowercase())
    }

    fn undeclared(&self, token: &Token, what: &str) -> SqlError {
        let mut known: Vec<String> = self.variable.iter().map(|(_, one)| one.name.clone()).collect();
        known.extend(self.input_set.iter().map(|key| format!("@{}", key.trim_start_matches('@'))));
        SqlError::sql(undeclared_text(&token.text, &known, what), token.offset, token.length)
    }

    /// what the batch names outside its texts: SQL Server refuses a variable never declared, and so is it here
    fn undeclared_check(&self) -> Read<()> {
        for token in &self.token_list {
            if token.kind == "param" && !self.is_known(&token.text) {
                return Err(self.undeclared(token, "is named"));
            }
        }
        Ok(())
    }

    fn result(self) -> Read<Batch> {
        if self.statement_list.is_empty() {
            return Err(SqlError::convert("the batch runs no SELECT: there is nothing to convert", 0, 1));
        }
        if self.statement_list.len() > 1 {
            let second = &self.statement_list[1];
            return Err(SqlError::convert(
                "the batch answers several results: one SELECT is converted, since the program written from it answers one. Convert each on its own",
                second.pos,
                second.length,
            ));
        }
        let piece = &self.statement_list[0].piece;
        let variable_by_name = self
            .variable
            .iter()
            .map(|(key, one)| (key.clone(), Variable { token_list: if one.is_opaque { None } else { one.token_list.clone() }, ..one.clone() }))
            .collect();
        Ok(Batch { sql: piece.string(), origin: piece.origin.clone(), is_batch: self.is_batch, variable_by_name, comment_list: self.comment_list, note_list: self.note_list })
    }

    // ---------- DECLARE @name type [= value], ...
    fn declare(&mut self) -> Read<()> {
        self.is_batch = true;
        self.next();
        loop {
            let name = self.peek(0).clone();
            if name.kind != "param" {
                return Err(SqlError::sql("DECLARE is followed by a variable: @name", name.offset, name.length));
            }
            self.next();
            self.take_word("AS");
            let type_token = self.peek(0).clone();
            if type_token.kind == "word" && (type_token.value == "TABLE" || type_token.value == "CURSOR") {
                return Err(SqlError::convert(
                    format!("a {} variable holds rows: a batch is resolved only when its variables hold single values", type_token.value.to_lowercase()),
                    name.offset,
                    type_token.end() - name.offset,
                ));
            }
            let type_text = self.type_take()?;
            self.variable_put(name.text.to_lowercase(), Variable { name: name.text.clone(), type_text, value: None, token_list: None, is_opaque: false, pos: name.offset });
            if self.take_op("=").is_some() {
                let token_list = self.value_token_list(true, false);
                self.assign(&name.text, token_list)?;
            }
            if self.take_op(",").is_none() {
                break;
            }
        }
        Ok(())
    }

    fn type_take(&mut self) -> Read<String> {
        let token = self.peek(0).clone();
        if token.kind != "word" && token.kind != "name" {
            return Err(SqlError::sql("the type of the variable was expected", token.offset, token.length));
        }
        self.next();
        let mut text = token.text.clone();
        if is_op(self.peek(0), "(") {
            let mut depth = 0i64;
            loop {
                let part = self.next();
                text.push_str(&part.text);
                if is_op(&part, "(") {
                    depth += 1;
                }
                if is_op(&part, ")") {
                    depth -= 1;
                    if depth == 0 {
                        break;
                    }
                }
                if part.kind == "end" {
                    return Err(SqlError::sql("the type of the variable never ends: ) is missing", token.offset, token.length));
                }
            }
        }
        Ok(text.to_lowercase())
    }

    // ---------- SET @name = value; SET @name += value; SET an option
    fn set(&mut self) -> Read<()> {
        self.is_batch = true;
        self.next();
        let name = self.peek(0).clone();
        if name.kind != "param" {
            // SET NOCOUNT ON, SET TRANSACTION ISOLATION LEVEL ...: how SQL Server works, not what is answered
            self.skip_to_statement_end();
            return Ok(());
        }
        self.next();
        if self.variable_get(&name.text.to_lowercase()).is_none() {
            return Err(self.undeclared(&name, "is given a value"));
        }
        let is_add = self.take_op("+").is_some();
        let equal = self.peek(0).clone();
        if self.take_op("=").is_none() {
            return Err(SqlError::sql(format!("= was expected after {}", name.text), equal.offset, equal.length));
        }
        let mut token_list = self.value_token_list(false, false);
        if is_add {
            // @a += x is @a = @a + x
            let mut joined = vec![
                Token { kind: "param", text: name.text.clone(), value: name.text.clone(), offset: name.offset, length: name.text.chars().count() },
                Token { kind: "op", text: "+".into(), value: "+".into(), offset: equal.offset, length: 1 },
            ];
            joined.extend(token_list);
            token_list = joined;
        }
        self.assign(&name.text, token_list)
    }

    // ---------- IF condition SET @text = @text + 'and ...'
    /// IF adding a test to a text: the one thing IF does in a batch that the statement can say itself. The
    /// text gets the test either way, written so that it holds whenever the IF does not
    fn if_test(&mut self) -> Read<()> {
        self.is_batch = true;
        let start = self.next();
        let no_rule = SqlError::convert(
            "IF decides at run time what the batch does: it has a rule only where it adds a test to a text (IF ... SET @sql = @sql + 'and ...'). Write this part by hand",
            start.offset,
            start.length,
        );
        let mut cond_list: Vec<Token> = Vec::new();
        let mut depth = 0i64;
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" {
                return Err(SqlError::sql("IF is followed by a condition and a statement", start.offset, start.length));
            }
            if depth == 0 && token.kind == "word" && (STATEMENT_START.contains(&token.value.as_str()) || token.value == "SELECT" || token.value == "WITH") {
                break;
            }
            depth += if is_op(&token, "(") {
                1
            } else if is_op(&token, ")") {
                -1
            } else {
                0
            };
            cond_list.push(self.next());
        }
        if cond_list.is_empty() {
            return Err(SqlError::sql("IF is followed by a condition", start.offset, start.length));
        }
        let is_block = self.take_word("BEGIN").is_some();
        loop {
            while self.take_op(";").is_some() {}
            let token = self.peek(0).clone();
            if is_block && is_word(&token, "END") {
                self.next();
                break;
            }
            if !(is_word(&token, "SET") && self.peek(1).kind == "param") {
                return Err(no_rule);
            }
            self.test_add(&cond_list, &start, &no_rule)?;
            if !is_block {
                break;
            }
        }
        while self.take_op(";").is_some() {}
        if is_word(self.peek(0), "ELSE") {
            let token = self.peek(0).clone();
            return Err(SqlError::convert("IF ... ELSE chooses between two texts at run time: it has no rule. Write this part by hand", token.offset, token.length));
        }
        let cond_text = words(&self.slice(cond_list[0].offset, cond_list[cond_list.len() - 1].end()));
        self.note_list.push((
            format!(
                "IF {cond_text} adds a test to the text only when it holds: the statement holds the test either way, written so that it passes every row when the IF does not (IIF({cond_text}, 1, 0) = 0 OR the test)"
            ),
            start.offset,
            cond_list[cond_list.len() - 1].end() - start.offset,
        ));
        Ok(())
    }

    /// SET @text = @text + 'and ...' under IF
    fn test_add(&mut self, cond_list: &[Token], start: &Token, no_rule: &SqlError) -> Read<()> {
        self.next();
        let name = self.next();
        let key = name.text.to_lowercase();
        if self.variable_get(&key).is_none() {
            return Err(self.undeclared(&name, "is given a value"));
        }
        let is_add = self.take_op("+").is_some();
        let equal = self.peek(0).clone();
        if self.take_op("=").is_none() {
            return Err(SqlError::sql(format!("= was expected after {}", name.text), equal.offset, equal.length));
        }
        let mut token_list = self.value_token_list(false, true);
        if !is_add {
            // @a = @a + x
            let is_self = token_list.len() > 2 && token_list[0].kind == "param" && token_list[0].text.to_lowercase() == key && is_op(&token_list[1], "+");
            if !is_self {
                return Err(no_rule.clone());
            }
            token_list = token_list[2..].to_vec();
        }
        if token_list.is_empty() || self.variable_get(&key).is_some_and(|one| one.value.is_none()) {
            return Err(no_rule.clone());
        }
        let piece = match Constant::new(self, &token_list).value() {
            Ok(piece) => piece,
            Err(ValueError::Sql(error)) => return Err(error),
            Err(ValueError::Not(error)) => {
                return Err(SqlError::convert(
                    format!("the text IF adds is not the same at every run: {}. It cannot be read before the batch runs: write this part by hand", error.text),
                    error.offset,
                    error.length,
                ));
            }
        };
        let piece_text = piece.string();
        let part_list = sql_token_list(&piece_text, None).unwrap_or_default();
        let mut depth = 0i64;
        let mut is_test = part_list.len() > 2 && is_word(&part_list[0], "AND");
        for part in part_list.iter().skip(1) {
            depth += if is_op(part, "(") {
                1
            } else if is_op(part, ")") {
                -1
            } else {
                0
            };
            if depth < 0 || (depth == 0 && part.kind == "word" && TEST_END.contains(&part.value.as_str())) {
                is_test = false;
            }
        }
        if !is_test || depth != 0 {
            return Err(SqlError::convert(
                "what IF adds to the text is not a test joined by AND ('and column = ...'): only such a test can be said by the statement itself. Write this part by hand",
                token_list[0].offset,
                token_list[token_list.len() - 1].end() - token_list[0].offset,
            ));
        }
        let at = part_list[1].offset;
        let said = |text: &str| Piece::new(text, vec![start.offset; text.chars().count()]);
        let (cond_start, cond_end) = (cond_list[0].offset, cond_list[cond_list.len() - 1].end());
        let cond = Piece::new(&self.slice(cond_start, cond_end), (cond_start..cond_end).collect());
        let rest: Vec<char> = piece.text[at.min(piece.text.len())..].to_vec();
        let kept = rest.len() - rest.iter().rev().take_while(|one| dmt_base::value::is_space(**one)).count();
        let tail = Piece::of(rest[..kept].to_vec(), piece.origin[at.min(piece.origin.len())..(at + kept).min(piece.origin.len())].to_vec());
        let before = self.variable_get(&key).and_then(|one| one.value.clone()).unwrap_or_default();
        let after = before.plus(&said(" and (iif(")).plus(&cond).plus(&said(", 1, 0) = 0 or (")).plus(&tail).plus(&said("))\n"));
        if let Some(variable) = self.variable_mut(&key) {
            variable.value = Some(after);
        }
        Ok(())
    }

    /// a variable given a value: a text that is the same at every run is kept as that text (what EXEC may
    /// run); anything else is kept as it is written, for the statement that names the variable
    fn assign(&mut self, name: &str, token_list: Vec<Token>) -> Read<()> {
        let key = name.to_lowercase();
        if token_list.is_empty() {
            let token = self.peek(0).clone();
            return Err(SqlError::sql(format!("a value was expected for {name}"), token.offset, token.length));
        }
        let value = match Constant::new(self, &token_list).value() {
            Ok(piece) => Some(piece),
            Err(ValueError::Not(_)) => None,
            Err(ValueError::Sql(error)) => return Err(error),
        };
        let is_self = token_list.iter().any(|token| token.kind == "param" && token.text.to_lowercase() == key);
        if let Some(variable) = self.variable_mut(&key) {
            variable.value = value;
            if variable.value.is_none() && (is_self || variable.token_list.is_some()) {
                // given a value several times, or from itself, by something computed at run time: what it
                // holds when the statement runs cannot be written as one expression
                variable.is_opaque = true;
            }
            variable.token_list = Some(token_list);
        }
        Ok(())
    }

    /// the tokens of a value: up to the end of the statement; in a list (DECLARE), up to a comma; under IF,
    /// up to its ELSE or the END of its block (not those of a CASE in the value)
    fn value_token_list(&mut self, is_list: bool, is_under_if: bool) -> Vec<Token> {
        let mut out = Vec::new();
        let (mut depth, mut case_depth) = (0i64, 0i64);
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" || (depth == 0 && self.is_statement_end(&token)) {
                break;
            }
            if is_word(&token, "CASE") {
                case_depth += 1;
            } else if token.kind == "word" && (token.value == "ELSE" || token.value == "END") && is_under_if && case_depth == 0 && depth == 0 {
                break;
            } else if is_word(&token, "END") {
                case_depth = (case_depth - 1).max(0);
            }
            if depth == 0 && is_list && is_op(&token, ",") {
                break;
            }
            if is_op(&token, "(") {
                depth += 1;
            }
            if is_op(&token, ")") {
                depth -= 1;
            }
            out.push(self.next());
        }
        out
    }

    fn is_statement_end(&self, token: &Token) -> bool {
        is_op(token, ";") || (token.kind == "word" && (STATEMENT_START.contains(&token.value.as_str()) || token.value == "SELECT" || token.value == "WITH"))
    }

    fn skip_to_statement_end(&mut self) {
        let mut depth = 0i64;
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" || (depth == 0 && self.is_statement_end(&token)) {
                return;
            }
            if is_op(&token, "(") {
                depth += 1;
            }
            if is_op(&token, ")") {
                depth -= 1;
            }
            self.next();
        }
    }

    // ---------- EXEC (text), EXEC sp_executesql text, ...
    fn exec(&mut self) -> Read<()> {
        self.is_batch = true;
        let start = self.next();
        let token = self.peek(0).clone();
        if is_op(&token, "(") {
            // EXEC ( text ): the brackets hold the text run
            let token_list = self.value_token_list(false, false);
            let piece = self.text_of(&token_list, &start)?;
            let end = token_list.last().map(Token::end).unwrap_or(start.end());
            self.statement_list.push(Statement { piece, pos: start.offset, length: end - start.offset });
            return Ok(());
        }
        if self.is_name_path("sp_executesql") {
            self.name_path_take();
            let arg_list = self.arg_list();
            if arg_list.is_empty() {
                let token = self.peek(0).clone();
                return Err(SqlError::sql("sp_executesql is followed by the text it runs", token.offset, token.length));
            }
            // the parameters of the text: declared in the second value, given by the ones after it
            let name_list = if arg_list.len() > 1 { self.parameter_name_list(&arg_list[1])? } else { Vec::new() };
            for (position, arg) in arg_list.iter().skip(2).enumerate() {
                let is_named = arg.len() > 2 && arg[0].kind == "param" && is_op(&arg[1], "=");
                let name = if is_named { Some(arg[0].text.clone()) } else { name_list.get(position).cloned() };
                let Some(name) = name.filter(|one| !one.is_empty()) else {
                    return Err(SqlError::sql("sp_executesql is given more values than the parameters it declares", arg[0].offset, arg[0].length));
                };
                self.variable_put(name.to_lowercase(), Variable { name: name.clone(), type_text: String::new(), value: None, token_list: None, is_opaque: false, pos: arg[0].offset });
                self.assign(&name, if is_named { arg[2..].to_vec() } else { arg.clone() })?;
            }
            let end = arg_list[arg_list.len() - 1].last().map(Token::end).unwrap_or(start.end());
            let piece = self.text_of(&arg_list[0], &start)?;
            self.statement_list.push(Statement { piece, pos: start.offset, length: end - start.offset });
            return Ok(());
        }
        Err(SqlError::convert(
            "EXEC of a stored procedure runs code kept in the database, which the API cannot reach: a batch is resolved only when EXEC runs a text (EXEC (@sql), EXEC sp_executesql @sql)",
            start.offset,
            self.peek(0).end() - start.offset,
        ))
    }

    /// sys.sp_executesql, dbo.sp_executesql ...
    fn is_name_path(&self, last: &str) -> bool {
        let mut ahead = 0;
        while matches!(self.peek(ahead).kind, "word" | "name") && is_op(self.peek(ahead + 1), ".") {
            ahead += 2;
        }
        matches!(self.peek(ahead).kind, "word" | "name") && self.peek(ahead).value.to_lowercase() == last
    }

    fn name_path_take(&mut self) {
        self.next();
        while self.take_op(".").is_some() {
            self.next();
        }
    }

    fn arg_list(&mut self) -> Vec<Vec<Token>> {
        let mut out = Vec::new();
        loop {
            let arg = self.value_token_list(true, false);
            if arg.is_empty() {
                break;
            }
            out.push(arg);
            if self.take_op(",").is_none() {
                break;
            }
        }
        out
    }

    /// N'@a int, @b nvarchar(10)': the names, in order
    fn parameter_name_list(&self, token_list: &[Token]) -> Read<Vec<String>> {
        let text = match Constant::new(self, token_list).value() {
            Ok(piece) => piece.string(),
            Err(ValueError::Not(_)) => return Ok(Vec::new()),
            Err(ValueError::Sql(error)) => return Err(error),
        };
        Ok(sql_token_list(&text, None)?.into_iter().filter(|token| token.kind == "param").map(|token| token.text).collect())
    }

    /// the text EXEC runs: it must be the same at every run
    fn text_of(&self, token_list: &[Token], start: &Token) -> Read<Piece> {
        let piece = match Constant::new(self, token_list).value() {
            Ok(piece) => piece,
            Err(ValueError::Sql(error)) => return Err(error),
            Err(ValueError::Not(error)) => {
                return Err(SqlError::convert(
                    format!("the text run by EXEC is not the same at every run: {}. It cannot be read before the batch runs: write the statement it builds by hand", error.text),
                    error.offset,
                    error.length,
                ));
            }
        };
        if piece.text.iter().all(|one| dmt_base::value::is_space(*one)) {
            return Err(SqlError::sql("EXEC runs an empty text", start.offset, start.length));
        }
        Ok(piece)
    }

    // ---------- a SELECT written in the batch
    fn statement(&mut self) -> Read<()> {
        let start = self.next();
        if start.value == "SELECT" && self.peek(0).kind == "param" && is_op(self.peek(1), "=") {
            return Err(SqlError::convert(
                "SELECT @variable = ... gives a variable a value from rows: a batch is resolved only when its variables are given values written out. Write the value with SET, or this part by hand",
                start.offset,
                self.peek(0).end() - start.offset,
            ));
        }
        let mut depth = 0i64;
        // of a statement that starts with WITH, the SELECT outside the brackets is its own
        let mut is_select_seen = start.value == "SELECT";
        let mut last = start.clone();
        loop {
            let token = self.peek(0).clone();
            if token.kind == "end" || (depth == 0 && is_op(&token, ";")) {
                break;
            }
            if depth == 0 && token.kind == "word" {
                if STATEMENT_START.contains(&token.value.as_str()) {
                    break;
                }
                if token.value == "SELECT" {
                    if is_select_seen && !(last.kind == "word" && SET_OPERATOR.contains(&last.value.as_str())) {
                        break;
                    }
                    is_select_seen = true;
                }
            }
            if is_op(&token, "(") {
                depth += 1;
            }
            if is_op(&token, ")") {
                depth -= 1;
            }
            last = self.next();
        }
        // as it is written, its comments with it
        let end = if self.peek(0).kind != "end" { self.peek(0).offset } else { self.text.len() };
        let raw = self.slice(start.offset, end);
        let raw = raw.trim_end_matches(dmt_base::value::is_space).to_string();
        let count = raw.chars().count();
        self.statement_list.push(Statement { piece: Piece::new(&raw, (start.offset..start.offset + count).collect()), pos: start.offset, length: count });
        Ok(())
    }

    // ---------- the tokens
    fn peek(&self, ahead: usize) -> &Token {
        &self.token_list[(self.index + ahead).min(self.token_list.len() - 1)]
    }

    fn next(&mut self) -> Token {
        let token = self.peek(0).clone();
        if token.kind != "end" {
            self.index += 1;
        }
        token
    }

    fn take_op(&mut self, op: &str) -> Option<Token> {
        if is_op(self.peek(0), op) { Some(self.next()) } else { None }
    }

    fn take_word(&mut self, word: &str) -> Option<Token> {
        if is_word(self.peek(0), word) { Some(self.next()) } else { None }
    }
}

/// the value of an expression that is the same at every run: texts written out, variables holding such
/// texts, joined by +; a number written out; such a value turned into a text (CAST, CONVERT)
struct Constant<'a> {
    batch: &'a BatchReader,
    token_list: &'a [Token],
    index: usize,
}

impl<'a> Constant<'a> {
    fn new(batch: &'a BatchReader, token_list: &'a [Token]) -> Constant<'a> {
        Constant { batch, token_list, index: 0 }
    }

    fn value(&mut self) -> Result<Piece, ValueError> {
        let piece = self.sum()?;
        if let Some(token) = self.token_list.get(self.index) {
            return Err(not(format!("{} is computed", token.text), token.offset, token.length));
        }
        Ok(piece)
    }

    fn peek(&self) -> Option<&'a Token> {
        self.token_list.get(self.index)
    }

    fn is_op(&self, op: &str) -> bool {
        self.peek().is_some_and(|token| is_op(token, op))
    }

    fn last(&self) -> &Token {
        &self.token_list[self.token_list.len() - 1]
    }

    fn expect_op(&mut self, op: &str) -> Result<(), ValueError> {
        if !self.is_op(op) {
            return Err(match self.peek() {
                Some(token) => not(format!("{op} was expected"), token.offset, token.length),
                None => not(format!("{op} was expected"), self.last().end(), 1),
            });
        }
        self.index += 1;
        Ok(())
    }

    fn sum(&mut self) -> Result<Piece, ValueError> {
        let mut piece = self.term()?;
        while self.is_op("+") {
            let plus = self.peek().cloned().unwrap_or_else(|| Token::end_token(0));
            self.index += 1;
            if let Some(spliced) = self.splice(&piece)? {
                piece = spliced;
                continue;
            }
            let other = self.term()?;
            if piece.is_number || other.is_number {
                return Err(not("a number is added", plus.offset, 1));
            }
            piece = piece.plus(&other);
        }
        Ok(piece)
    }

    /// a variable whose value is not known before the batch runs, put into the text inside a text written
    /// out there: the statement can name the variable instead
    fn splice(&mut self, piece: &Piece) -> Result<Option<Piece>, ValueError> {
        let Some(token) = self.peek().filter(|token| token.kind == "param") else { return Ok(None) };
        if piece.is_number {
            return Ok(None);
        }
        let variable = self.batch.variable_get(&token.text.to_lowercase());
        if variable.is_none() && !self.batch.is_known(&token.text) {
            return Err(ValueError::Sql(self.batch.undeclared(token, "is named")));
        }
        if variable.is_some_and(|one| one.value.is_some()) {
            return Ok(None);
        }
        if !is_text_open(&piece.text) {
            return Ok(None);
        }
        self.index += 1;
        let name = Piece::new(&token.text, (token.offset..token.end()).collect());
        let right = if self.index + 1 < self.token_list.len() && self.is_op("+") { Some(&self.token_list[self.index + 1]) } else { None };
        let short = &piece.text[..piece.text.len().saturating_sub(1)];
        if piece.text.last() == Some(&'\'') && !is_text_open(short) {
            if let Some(right) = right.filter(|right| right.kind == "string" && right.value.starts_with('\'')) {
                // the text holds the value and nothing else: the variable itself
                self.index += 2;
                let head = Piece::of(short.to_vec(), piece.origin[..piece.origin.len().saturating_sub(1)].to_vec());
                let tail_text: Vec<char> = right.value.chars().skip(1).collect();
                let tail = Piece::of(tail_text, string_origin(right).into_iter().skip(1).collect());
                return Ok(Some(head.plus(&name).plus(&tail)));
            }
        }
        let at = token.offset;
        Ok(Some(piece.plus(&Piece::new("' + ", vec![at; 4])).plus(&name).plus(&Piece::new(" + '", vec![at; 4]))))
    }

    fn term(&mut self) -> Result<Piece, ValueError> {
        let Some(token) = self.peek() else {
            return Err(not("a value is missing", self.last().end(), 1));
        };
        self.index += 1;
        if token.kind == "string" {
            return Ok(Piece::new(&token.value, string_origin(token)));
        }
        if token.kind == "number" {
            let mut out = Piece::new(&token.text, (token.offset..token.end()).collect());
            out.is_number = true;
            return Ok(out);
        }
        if token.kind == "param" {
            let Some(variable) = self.batch.variable_get(&token.text.to_lowercase()) else {
                if !self.batch.is_known(&token.text) {
                    return Err(ValueError::Sql(self.batch.undeclared(token, "is named")));
                }
                return Err(not(format!("{} is a parameter given from outside the batch", token.text), token.offset, token.length));
            };
            return match &variable.value {
                None => Err(not(format!("{} holds a value computed when the batch runs", token.text), token.offset, token.length)),
                Some(value) => Ok(value.clone()),
            };
        }
        if is_op(token, "(") {
            let piece = self.sum()?;
            self.expect_op(")")?;
            return Ok(piece);
        }
        if token.kind == "word" && (token.value == "CAST" || token.value == "CONVERT") && self.is_op("(") {
            return self.cast(token);
        }
        if token.kind == "word" && ["LTRIM", "RTRIM", "TRIM", "UPPER", "LOWER"].contains(&token.value.as_str()) && self.is_op("(") {
            self.index += 1;
            let piece = self.sum()?;
            self.expect_op(")")?;
            if token.value == "UPPER" || token.value == "LOWER" {
                let text = piece.string();
                let changed = if token.value == "UPPER" { text.to_uppercase() } else { text.to_lowercase() };
                return Ok(Piece::new(&changed, piece.origin));
            }
            let start = if token.value == "LTRIM" || token.value == "TRIM" { piece.text.iter().take_while(|one| **one == ' ').count() } else { 0 };
            let end = if token.value == "RTRIM" || token.value == "TRIM" { piece.text.len() - piece.text.iter().rev().take_while(|one| **one == ' ').count() } else { piece.text.len() };
            let end = end.max(start);
            return Ok(Piece::of(piece.text[start..end].to_vec(), piece.origin[start.min(piece.origin.len())..end.min(piece.origin.len())].to_vec()));
        }
        if token.kind == "word" && (token.value == "CHAR" || token.value == "NCHAR") && self.is_op("(") {
            self.index += 1;
            let code = self.peek();
            let Some(code) = code.filter(|code| code.kind == "number" && is_digit(&code.text)) else {
                return Err(not(format!("{}() of something computed", token.text), token.offset, token.length));
            };
            self.index += 1;
            self.expect_op(")")?;
            let one = code.text.parse::<u32>().ok().and_then(char::from_u32).unwrap_or('\u{fffd}');
            return Ok(Piece::of(vec![one], vec![token.offset]));
        }
        Err(not(format!("{} is computed when the batch runs", token.text), token.offset, token.length))
    }

    /// CAST(value AS varchar(n)), CONVERT(varchar(n), value): a value written out, as a text
    fn cast(&mut self, start: &Token) -> Result<Piece, ValueError> {
        self.index += 1;
        let (type_name, piece) = if start.value == "CONVERT" {
            let type_name = self.type_name()?;
            self.expect_op(",")?;
            (type_name, self.sum()?)
        } else {
            let piece = self.sum()?;
            if !self.peek().is_some_and(|token| is_word(token, "AS")) {
                return Err(not("AS was expected", start.offset, start.length));
            }
            self.index += 1;
            (self.type_name()?, piece)
        };
        self.expect_op(")")?;
        if !TYPE_TEXT.contains(&type_name.as_str()) {
            return Err(not(format!("{} to {type_name} is computed", start.text), start.offset, start.length));
        }
        Ok(Piece::of(piece.text, piece.origin))
    }

    fn type_name(&mut self) -> Result<String, ValueError> {
        let Some(token) = self.peek().filter(|token| token.kind == "word" || token.kind == "name") else {
            return Err(not("the name of a type was expected", self.last().end(), 1));
        };
        self.index += 1;
        if self.is_op("(") {
            while !self.is_op(")") {
                if self.peek().is_none() {
                    return Err(not(") was expected", token.offset, token.length));
                }
                self.index += 1;
            }
            self.index += 1;
        }
        Ok(token.text.to_lowercase())
    }
}

/// whether a SQL text ends inside a text written in quotes: what is added to it then stands in that text
fn is_text_open(text: &[char]) -> bool {
    let (mut index, count) = (0usize, text.len());
    let find = |from: usize, what: &[char]| -> Option<usize> { (from..count).find(|at| text[*at..].starts_with(what)) };
    while index < count {
        let one = text[index];
        if text[index..].starts_with(&['-', '-']) {
            match find(index, &['\n']) {
                Some(at) => index = at,
                None => return false,
            }
        } else if text[index..].starts_with(&['/', '*']) {
            match find(index + 2, &['*', '/']) {
                Some(at) => index = at + 2,
                None => return false,
            }
        } else if one == '\'' {
            index += 1;
            loop {
                match find(index, &['\'']) {
                    None => return true,
                    Some(at) => {
                        if text[at..].starts_with(&['\'', '\'']) {
                            index = at + 2;
                            continue;
                        }
                        index = at + 1;
                        break;
                    }
                }
            }
        } else if one == '[' || one == '"' {
            match find(index + 1, &[if one == '[' { ']' } else { '"' }]) {
                Some(at) => index = at + 1,
                None => return false,
            }
        } else {
            index += 1;
        }
    }
    false
}

/// where each character of a text written in quotes stands: '' between the quotes is one character
fn string_origin(token: &Token) -> Vec<usize> {
    let raw: Vec<char> = token.text.chars().collect();
    let mut index = if matches!(raw[0], 'N' | 'n') { 2 } else { 1 };
    let mut out = Vec::new();
    while index + 1 < raw.len() {
        out.push(token.offset + index);
        index += if raw[index] == '\'' { 2 } else { 1 };
    }
    out
}

/// the variables of a batch as the plan is given them, by the name in small letters
pub fn variable_map(batch: &Batch) -> BTreeMap<String, Variable> {
    batch.variable_by_name.iter().cloned().collect()
}
