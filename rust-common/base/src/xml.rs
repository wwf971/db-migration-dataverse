//! XML read and written as the python backend reads and writes it (python's `xml.etree.ElementTree` on expat):
//! a document read into a tree of elements, refused in expat's words at the place expat names, and a tree written
//! back as `ElementTree.tostring(…, encoding='unicode')` writes it. What the app reads as XML is FetchXML.
//!
//! ```text
//! parse(text)        the root element; or ParseError { message, line, column }: "mismatched tag: line 3, column 2"
//! Element            tag, attributes in their order, text (what stands before its first child), tail (what
//!                    stands after it, in its parent), children. A namespace makes a tag {uri}name, as python's
//! Element::to_text   the tree written: <a x="1" /> for an element holding nothing
//! ```
//!
//! As python's: comments and processing instructions are left out of the tree, the text around them joined; an
//! attribute's spaces, tabs and line ends are each a space; a line end of a text is a line feed. Not read: the
//! entities a DOCTYPE declares (a document with one is read, its entities said undefined).

use std::fmt;

#[derive(Debug, Clone, PartialEq, Default)]
pub struct Element {
    pub tag: String,
    pub attr: Vec<(String, String)>,
    pub text: Option<String>,
    pub tail: Option<String>,
    pub children: Vec<Element>,
}

impl Element {
    pub fn new(tag: &str) -> Element {
        Element { tag: tag.to_string(), ..Element::default() }
    }

    /// an attribute's value, as `el.get(name)`
    pub fn get(&self, name: &str) -> Option<&str> {
        self.attr.iter().find(|(key, _)| key == name).map(|(_, value)| value.as_str())
    }

    /// an attribute given a value: where it stands when it is there, else last
    pub fn set(&mut self, name: &str, value: &str) {
        match self.attr.iter_mut().find(|(key, _)| key == name) {
            Some(found) => found.1 = value.to_string(),
            None => self.attr.push((name.to_string(), value.to_string())),
        }
    }

    pub fn remove(&mut self, name: &str) {
        self.attr.retain(|(key, _)| key != name);
    }

    /// the first child of a tag, as `el.find(tag)`
    pub fn find(&self, tag: &str) -> Option<&Element> {
        self.children.iter().find(|one| one.tag == tag)
    }

    /// the children of a tag in their order, as `el.findall(tag)`
    pub fn find_all<'a>(&'a self, tag: &'a str) -> impl Iterator<Item = &'a Element> + 'a {
        self.children.iter().filter(move |one| one.tag == tag)
    }

    /// the tree written as `ElementTree.tostring(el, encoding='unicode')` writes it
    pub fn to_text(&self) -> String {
        let mut prefix_by: Vec<(String, String)> = Vec::new();
        self.prefix_collect(&mut prefix_by);
        let mut out = String::new();
        self.write(&mut out, &prefix_by, true);
        out
    }

    fn prefix_collect(&self, prefix_by: &mut Vec<(String, String)>) {
        let mut add = |name: &str| {
            if let Some((uri, _)) = name.strip_prefix('{').and_then(|rest| rest.split_once('}')) {
                if !prefix_by.iter().any(|(known, _)| known == uri) {
                    let prefix = known_prefix(uri).map(str::to_string).unwrap_or_else(|| format!("ns{}", prefix_by.iter().filter(|(_, prefix)| prefix != "xml").count()));
                    prefix_by.push((uri.to_string(), prefix));
                }
            }
        };
        add(&self.tag);
        for (key, _) in &self.attr {
            add(key);
        }
        for child in &self.children {
            child.prefix_collect(prefix_by);
        }
    }

    fn write(&self, out: &mut String, prefix_by: &[(String, String)], is_root: bool) {
        let qname = |name: &str| match name.strip_prefix('{').and_then(|rest| rest.split_once('}')) {
            Some((uri, local)) => {
                let prefix = prefix_by.iter().find(|(known, _)| known == uri).map(|(_, prefix)| prefix.as_str()).unwrap_or("");
                if prefix.is_empty() { local.to_string() } else { format!("{prefix}:{local}") }
            }
            None => name.to_string(),
        };
        let tag = qname(&self.tag);
        out.push('<');
        out.push_str(&tag);
        if is_root {
            let mut declared: Vec<&(String, String)> = prefix_by.iter().filter(|(_, prefix)| prefix != "xml").collect();
            declared.sort_by(|one, two| one.1.cmp(&two.1));
            for (uri, prefix) in declared {
                out.push_str(&format!(" xmlns{}=\"{}\"", if prefix.is_empty() { String::new() } else { format!(":{prefix}") }, escape_attribute(uri)));
            }
        }
        for (key, value) in &self.attr {
            out.push_str(&format!(" {}=\"{}\"", qname(key), escape_attribute(value)));
        }
        let text = self.text.as_deref().unwrap_or("");
        if !text.is_empty() || !self.children.is_empty() {
            out.push('>');
            out.push_str(&escape_text(text));
            for child in &self.children {
                child.write(out, prefix_by, false);
            }
            out.push_str(&format!("</{tag}>"));
        } else {
            out.push_str(" />");
        }
        if let Some(tail) = self.tail.as_deref().filter(|tail| !tail.is_empty()) {
            out.push_str(&escape_text(tail));
        }
    }
}

fn known_prefix(uri: &str) -> Option<&'static str> {
    Some(match uri {
        "http://www.w3.org/XML/1998/namespace" => "xml",
        "http://www.w3.org/1999/xhtml" => "html",
        "http://www.w3.org/1999/02/22-rdf-syntax-ns#" => "rdf",
        "http://schemas.xmlsoap.org/wsdl/" => "wsdl",
        "http://www.w3.org/2001/XMLSchema" => "xs",
        "http://www.w3.org/2001/XMLSchema-instance" => "xsi",
        "http://purl.org/dc/elements/1.1/" => "dc",
        _ => return None,
    })
}

fn escape_text(text: &str) -> String {
    text.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
}

fn escape_attribute(text: &str) -> String {
    escape_text(text).replace('"', "&quot;").replace('\r', "&#13;").replace('\n', "&#10;").replace('\t', "&#09;")
}

/// a document refused, in expat's words at its place (python's `ET.ParseError`): line from 1, column from 0
#[derive(Debug, Clone, PartialEq)]
pub struct ParseError {
    pub message: String,
    pub line: usize,
    pub column: usize,
}

impl fmt::Display for ParseError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: line {}, column {}", self.message, self.line, self.column)
    }
}

impl std::error::Error for ParseError {}

const INVALID: &str = "not well-formed (invalid token)";
const UNCLOSED: &str = "unclosed token";
const NO_ELEMENT: &str = "no element found";
const XML_DECL_MISPLACED: &str = "XML or text declaration not at start of entity";
const JUNK: &str = "junk after document element";
const NAMESPACE_XML: &str = "http://www.w3.org/XML/1998/namespace";

fn is_space(c: char) -> bool {
    matches!(c, ' ' | '\t' | '\n' | '\r')
}

fn is_xml_char(c: char) -> bool {
    matches!(c, '\t' | '\n' | '\r' | '\u{20}'..='\u{D7FF}' | '\u{E000}'..='\u{FFFD}' | '\u{10000}'..='\u{10FFFF}')
}

/// a character a name may begin with (a colon is a namespace's, read apart)
fn is_name_start(c: char) -> bool {
    c.is_ascii_alphabetic() || c == '_' || (!c.is_ascii() && c.is_alphabetic())
}

fn is_name_char(c: char) -> bool {
    is_name_start(c) || c.is_ascii_digit() || c == '.' || c == '-' || (!c.is_ascii() && (c.is_alphanumeric() || c == '\u{B7}' || ('\u{300}'..='\u{36F}').contains(&c)))
}

/// a character a reference may name (expat's checkCharRefNumber)
fn char_of_reference(number: u32) -> Option<char> {
    if number < 0x20 && !matches!(number, 0x9 | 0xA | 0xD) || number == 0xFFFE || number == 0xFFFF {
        return None;
    }
    char::from_u32(number)
}

struct Parser {
    chars: Vec<char>,
    start: usize,
}

/// an element read so far: its name as written, its namespaces
struct Open {
    element: Element,
    name: String,
    namespace_list: Vec<(String, String)>,
}

impl Parser {
    fn error(&self, message: &str, index: usize) -> ParseError {
        let (mut line, mut column) = (1, 0);
        let mut at = self.start;
        while at < index.min(self.chars.len()) {
            match self.chars[at] {
                '\n' => {
                    line += 1;
                    column = 0;
                }
                '\r' => {
                    line += 1;
                    column = 0;
                    if self.chars.get(at + 1) == Some(&'\n') && at + 1 < index {
                        at += 1;
                    }
                }
                _ => column += 1,
            }
            at += 1;
        }
        ParseError { message: message.to_string(), line, column }
    }

    fn invalid(&self, index: usize) -> ParseError {
        self.error(INVALID, index)
    }

    fn unclosed(&self, index: usize) -> ParseError {
        self.error(UNCLOSED, index)
    }

    /// where the input ends inside the root, as expat says it: before a line end that may be half of one
    fn end(&self) -> usize {
        let length = self.chars.len();
        if self.chars.last() == Some(&'\r') { length - 1 } else { length }
    }

    fn at(&self, index: usize) -> Option<char> {
        self.chars.get(index).copied()
    }

    fn starts(&self, index: usize, said: &str) -> bool {
        said.chars().enumerate().all(|(offset, c)| self.at(index + offset) == Some(c))
    }

    fn name_end(&self, mut index: usize) -> usize {
        while self.at(index).is_some_and(is_name_char) {
            index += 1;
        }
        index
    }

    fn space_end(&self, mut index: usize) -> usize {
        while self.at(index).is_some_and(is_space) {
            index += 1;
        }
        index
    }

    /// the end of a name of a tag or an attribute from its first character (a name's start): one colon at most,
    /// a name's start after it
    fn qname_end(&self, start: usize) -> Result<usize, ParseError> {
        let mut index = start + 1;
        let mut had_colon = false;
        loop {
            match self.at(index) {
                Some(':') => {
                    if had_colon {
                        return Err(self.invalid(index));
                    }
                    had_colon = true;
                    index += 1;
                    match self.at(index) {
                        None => return Ok(index),
                        Some(c) if is_name_start(c) => index += 1,
                        Some(_) => return Err(self.invalid(index)),
                    }
                }
                Some(c) if is_name_char(c) => index += 1,
                _ => return Ok(index),
            }
        }
    }

    /// <!-- … --> from its '<': the index after it
    fn comment(&self, start: usize) -> Result<usize, ParseError> {
        let mut index = start + 4;
        loop {
            let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
            if c == '-' && self.at(index + 1) == Some('-') {
                return match self.at(index + 2) {
                    None => Err(self.unclosed(start)),
                    Some('>') => Ok(index + 3),
                    Some(_) => Err(self.invalid(index + 2)),
                };
            }
            if !is_xml_char(c) {
                return Err(self.invalid(index));
            }
            index += 1;
        }
    }

    /// <?target … ?> from its '<': the index after it. The declaration of XML: read at the start of the document
    /// (misplaced empty), refused in the words given anywhere else
    fn instruction(&self, start: usize, misplaced: &str) -> Result<usize, ParseError> {
        let name_start = start + 2;
        match self.at(name_start) {
            None => return Err(self.unclosed(start)),
            Some(c) if !is_name_start(c) => return Err(self.invalid(name_start)),
            _ => {}
        }
        let name_end = self.name_end(name_start);
        let target: String = self.chars[name_start..name_end].iter().collect();
        let is_declaration = target == "xml";
        if target.eq_ignore_ascii_case("xml") && !is_declaration {
            return Err(self.invalid(name_end));
        }
        match self.at(name_end) {
            None => return Err(self.unclosed(start)),
            Some('?') => match self.at(name_end + 1) {
                None => return Err(self.unclosed(start)),
                Some('>') if !is_declaration => return Ok(name_end + 2),
                Some('>') => {}
                Some(_) => return Err(self.invalid(name_end + 1)),
            },
            Some(c) if is_space(c) => {}
            Some(_) => return Err(self.invalid(name_end)),
        }
        let mut index = name_end;
        let close = loop {
            let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
            if c == '?' && self.at(index + 1) == Some('>') {
                break index;
            }
            if !is_xml_char(c) {
                return Err(self.invalid(index));
            }
            index += 1;
        };
        if is_declaration {
            if !misplaced.is_empty() {
                return Err(self.error(misplaced, start));
            }
            self.xml_declaration(start, close)?;
        }
        Ok(close + 2)
    }

    /// the declaration of XML read as expat reads it (doParseXmlDecl): version first, then encoding, then standalone.
    /// close: the '?' of its '?>'
    fn xml_declaration(&self, start: usize, close: usize) -> Result<(), ParseError> {
        let bad = |at: usize| Err(self.error("XML declaration not well-formed", at));
        let ascii = |at: usize| if at >= close { None } else { self.at(at).filter(char::is_ascii) };
        let is_space_at = |at: usize| ascii(at).is_some_and(is_space);
        // a pseudo-attribute from where it may begin: Ok(None) when there are no more; Err(where it went wrong)
        let pseudo = |index: usize| -> std::result::Result<Option<(String, String, usize, usize)>, usize> {
            if index == close {
                return Ok(None);
            }
            if !is_space_at(index) {
                return Err(index);
            }
            let mut at = index;
            while is_space_at(at) {
                at += 1;
            }
            if at == close {
                return Ok(None);
            }
            let name_start = at;
            let name_end = loop {
                match ascii(at) {
                    None => return Err(at),
                    Some('=') => break at,
                    Some(c) if is_space(c) => {
                        let name_end = at;
                        while is_space_at(at) {
                            at += 1;
                        }
                        if ascii(at) != Some('=') {
                            return Err(at);
                        }
                        break name_end;
                    }
                    Some(_) => at += 1,
                }
            };
            if at == name_start {
                return Err(at);
            }
            at += 1;
            while is_space_at(at) {
                at += 1;
            }
            let open = match ascii(at) {
                Some(c @ ('"' | '\'')) => c,
                _ => return Err(at),
            };
            at += 1;
            let value_start = at;
            loop {
                match ascii(at) {
                    Some(c) if c == open => break,
                    Some(c) if c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_') => at += 1,
                    _ => return Err(at),
                }
            }
            let name: String = self.chars[name_start..name_end].iter().collect();
            let value: String = self.chars[value_start..at].iter().collect();
            Ok(Some((name, value, value_start, at + 1)))
        };
        let mut said = match pseudo(start + 5) {
            Err(at) => return bad(at),
            Ok(None) => return bad(start + 5),
            Ok(Some(said)) => said,
        };
        if said.0 != "version" {
            return bad(self.name_start_of(&said, start));
        }
        said = match pseudo(said.3) {
            Err(at) => return bad(at),
            Ok(None) => return Ok(()),
            Ok(Some(said)) => said,
        };
        if said.0 == "encoding" {
            if !said.1.chars().next().is_some_and(|c| c.is_ascii_alphabetic()) {
                return bad(said.2);
            }
            said = match pseudo(said.3) {
                Err(at) => return bad(at),
                Ok(None) => return Ok(()),
                Ok(Some(said)) => said,
            };
        }
        if said.0 != "standalone" {
            return bad(self.name_start_of(&said, start));
        }
        if said.1 != "yes" && said.1 != "no" {
            return bad(said.2);
        }
        let mut at = said.3;
        while is_space_at(at) {
            at += 1;
        }
        if at != close { bad(at) } else { Ok(()) }
    }

    /// where the name of a pseudo-attribute begins: back from its value over the quote, the spaces, the '=' and
    /// the spaces before them
    fn name_start_of(&self, said: &(String, String, usize, usize), floor: usize) -> usize {
        let mut at = said.2 - 1;
        // the '=' and the spaces around it
        while at > floor && self.chars[at - 1] != '=' {
            at -= 1;
        }
        at -= 1;
        while at > floor && is_space(self.chars[at - 1]) {
            at -= 1;
        }
        at - said.0.chars().count()
    }

    /// <!DOCTYPE …> with an internal subset in brackets: passed over
    fn doctype(&self, start: usize) -> Result<usize, ParseError> {
        let mut index = start + 9;
        let mut depth = 0usize;
        let mut quote: Option<char> = None;
        loop {
            let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
            match (quote, c) {
                (Some(open), c) if c == open => quote = None,
                (Some(_), _) => {}
                (None, '"' | '\'') => quote = Some(c),
                (None, '[') => depth += 1,
                (None, ']') => depth = depth.saturating_sub(1),
                (None, '>') if depth == 0 => return Ok(index + 1),
                _ => {}
            }
            index += 1;
        }
    }

    /// '<!' before the root or after it: a comment, a DOCTYPE (before), else refused as expat refuses it
    fn declaration(&self, start: usize, misplaced: &str) -> Result<usize, ParseError> {
        match self.at(start + 2) {
            None => Err(self.unclosed(start)),
            Some('-') => match self.at(start + 3) {
                None => Err(self.unclosed(start)),
                Some('-') => self.comment(start),
                Some(_) => Err(self.invalid(start + 3)),
            },
            Some('[') => Err(self.error(misplaced, start)),
            Some(c) if c.is_ascii_alphabetic() || c == '_' => {
                let mut index = start + 2;
                while self.at(index).is_some_and(|c| c.is_ascii_alphabetic() || c == '_') {
                    index += 1;
                }
                match self.at(index) {
                    None => Err(self.unclosed(start)),
                    Some(c) if is_space(c) || c == '%' || c == '[' => {
                        let keyword: String = self.chars[start + 2..index].iter().collect();
                        if misplaced != JUNK && keyword == "DOCTYPE" { self.doctype(start) } else { Err(self.error(misplaced, start)) }
                    }
                    Some(_) => Err(self.invalid(index)),
                }
            }
            Some(_) => Err(self.invalid(start + 2)),
        }
    }

    /// one thing before the root or after it, from where it begins (not a space): the index after it, or None when
    /// it is the root's start tag. What may not stand there is refused as expat refuses it: a syntax error before
    /// the root, junk after it
    fn misc(&self, index: usize, is_prolog: bool) -> Result<Option<usize>, ParseError> {
        let misplaced = if is_prolog { "syntax error" } else { JUNK };
        let c = self.chars[index];
        match c {
            '<' => match self.at(index + 1) {
                None => Err(self.unclosed(index)),
                Some('?') => self.instruction(index, if !is_prolog { JUNK } else if index == self.start { "" } else { XML_DECL_MISPLACED }).map(Some),
                Some('!') => self.declaration(index, misplaced).map(Some),
                Some(c) if is_name_start(c) => {
                    if is_prolog {
                        Ok(None)
                    } else {
                        Err(self.error(JUNK, index))
                    }
                }
                Some(_) => Err(self.invalid(index + 1)),
            },
            '"' | '\'' => {
                let mut at = index + 1;
                loop {
                    match self.at(at) {
                        None => return Err(self.unclosed(index)),
                        Some(said) if said == c => break,
                        Some(said) if !is_xml_char(said) => return Err(self.invalid(at)),
                        _ => at += 1,
                    }
                }
                match self.at(at + 1) {
                    None => Err(self.error(misplaced, index)),
                    Some(next) if is_space(next) || matches!(next, '>' | '%' | '[') => Err(self.error(misplaced, index)),
                    Some(_) => Err(self.invalid(at + 1)),
                }
            }
            '%' => match self.at(index + 1) {
                None => Err(self.error(misplaced, index)),
                Some(next) if is_space(next) => Err(self.error(misplaced, index)),
                Some(next) if is_name_start(next) => {
                    let end = self.name_end(index + 1);
                    match self.at(end) {
                        None => Err(self.unclosed(index)),
                        Some(';') => Err(self.error(if is_prolog { "illegal parameter entity reference" } else { JUNK }, index)),
                        Some(_) => Err(self.invalid(end)),
                    }
                }
                Some(_) => Err(self.invalid(index + 1)),
            },
            '#' => match self.at(index + 1) {
                None => Err(self.unclosed(index)),
                Some(next) if is_name_start(next) => {
                    let end = self.name_end(index + 1);
                    match self.at(end) {
                        Some(after) if !(is_space(after) || matches!(after, '>' | ')' | ',' | '|' | '[' | '%')) => Err(self.invalid(end)),
                        _ => Err(self.error(misplaced, index)),
                    }
                }
                Some(_) => Err(self.invalid(index + 1)),
            },
            '(' | ')' | '>' | '[' | ']' | ',' | '|' => Err(self.error(misplaced, index)),
            c if is_name_char(c) || c == ':' => {
                let mut end = index + 1;
                while self.at(end).is_some_and(|said| is_name_char(said) || said == ':') {
                    end += 1;
                }
                match self.at(end) {
                    // a colon asks for what follows it
                    None if self.chars[end - 1] == ':' => Err(self.unclosed(index)),
                    None => Err(self.error(misplaced, index)),
                    Some(next) if is_space(next) || matches!(next, '>' | ')' | ',' | '|' | '[' | '%' | '+' | '*' | '?') => Err(self.error(misplaced, index)),
                    Some(_) => Err(self.invalid(end)),
                }
            }
            _ => Err(self.invalid(index)),
        }
    }

    /// &…; from its '&': (what it stands for, the index after it). unclosed_at: where a reference cut short is said
    /// (its own '&' in a text, the start of its tag in an attribute); undefined_at likewise for an undefined entity
    fn reference(&self, start: usize, unclosed_at: usize, undefined_at: usize) -> Result<(String, usize), ParseError> {
        let mut index = start + 1;
        match self.at(index) {
            None => Err(self.unclosed(unclosed_at)),
            Some('#') => {
                index += 1;
                let is_hex = self.at(index) == Some('x');
                if is_hex {
                    index += 1;
                }
                let digit_start = index;
                loop {
                    match self.at(index) {
                        None => return Err(self.unclosed(unclosed_at)),
                        Some(';') if index > digit_start => break,
                        Some(c) if (is_hex && c.is_ascii_hexdigit()) || (!is_hex && c.is_ascii_digit()) => index += 1,
                        Some(_) => return Err(self.invalid(index)),
                    }
                }
                let digits: String = self.chars[digit_start..index].iter().collect();
                let number = u32::from_str_radix(&digits, if is_hex { 16 } else { 10 }).ok();
                match number.and_then(char_of_reference) {
                    Some(c) => Ok((c.to_string(), index + 1)),
                    None => Err(self.error("reference to invalid character number", start)),
                }
            }
            Some(c) if is_name_start(c) => {
                let end = self.name_end(index);
                match self.at(end) {
                    None => return Err(self.unclosed(unclosed_at)),
                    Some(';') => {}
                    Some(_) => return Err(self.invalid(end)),
                }
                let name: String = self.chars[index..end].iter().collect();
                let said = match name.as_str() {
                    "lt" => "<",
                    "gt" => ">",
                    "amp" => "&",
                    "quot" => "\"",
                    "apos" => "'",
                    _ => return Err(self.error("undefined entity", undefined_at)),
                };
                Ok((said.to_string(), end + 1))
            }
            Some(_) => Err(self.invalid(index)),
        }
    }

    /// a start tag from its '<': (the element with its namespaces, whether it is empty, the index after it)
    fn start_tag(&self, start: usize, parent_namespace: &[(String, String)]) -> Result<(Open, bool, usize), ParseError> {
        let name_end = self.qname_end(start + 1)?;
        let name: String = self.chars[start + 1..name_end].iter().collect();
        // the attributes as written: (name, where it is, the bounds of its value)
        let mut written: Vec<(String, usize, usize, usize)> = Vec::new();
        let mut index = name_end;
        let is_empty;
        loop {
            let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
            if c == '>' {
                is_empty = false;
                index += 1;
                break;
            }
            if c == '/' {
                match self.at(index + 1) {
                    None => return Err(self.unclosed(start)),
                    Some('>') => {
                        is_empty = true;
                        index += 2;
                        break;
                    }
                    Some(_) => return Err(self.invalid(index + 1)),
                }
            }
            if !is_space(c) {
                return Err(self.invalid(index));
            }
            index = self.space_end(index);
            let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
            if c == '>' || c == '/' {
                continue;
            }
            if !is_name_start(c) {
                return Err(self.invalid(index));
            }
            let key_start = index;
            index = self.qname_end(index)?;
            let key: String = self.chars[key_start..index].iter().collect();
            index = self.space_end(index);
            match self.at(index) {
                None => return Err(self.unclosed(start)),
                Some('=') => index += 1,
                Some(_) => return Err(self.invalid(index)),
            }
            index = self.space_end(index);
            let quote = match self.at(index) {
                None => return Err(self.unclosed(start)),
                Some(c @ ('"' | '\'')) => c,
                Some(_) => return Err(self.invalid(index)),
            };
            index += 1;
            let value_start = index;
            loop {
                let Some(c) = self.at(index) else { return Err(self.unclosed(start)) };
                if c == quote {
                    break;
                }
                if c == '<' || !is_xml_char(c) {
                    return Err(self.invalid(index));
                }
                if c == '&' {
                    // its form now; what it stands for once the tag is whole
                    match self.reference(index, start, start) {
                        Ok((_, after)) => index = after,
                        Err(error) if error.message == "undefined entity" || error.message == "reference to invalid character number" => {
                            index = self.chars[index..].iter().position(|one| *one == ';').map_or(index + 1, |at| index + at + 1);
                        }
                        Err(error) => return Err(error),
                    }
                    continue;
                }
                index += 1;
            }
            written.push((key, key_start, value_start, index));
            index += 1;
            match self.at(index) {
                None => return Err(self.unclosed(start)),
                Some(c) if is_space(c) || c == '>' || c == '/' => {}
                Some(_) => return Err(self.invalid(index)),
            }
        }
        // the attributes in their order: twice the same is refused, then the value read
        let mut attr: Vec<(String, String)> = Vec::new();
        for (key, key_at, value_start, value_end) in &written {
            if attr.iter().any(|(known, _)| known == key) {
                return Err(self.error("duplicate attribute", *key_at));
            }
            let mut value = String::new();
            let mut at = *value_start;
            while at < *value_end {
                let c = self.chars[at];
                if c == '&' {
                    let (said, after) = self.reference(at, start, start)?;
                    value.push_str(&said);
                    at = after;
                    continue;
                }
                if c == '\r' && self.at(at + 1) == Some('\n') {
                    at += 1;
                }
                value.push(if is_space(c) { ' ' } else { c });
                at += 1;
            }
            attr.push((key.clone(), value));
        }
        // the namespaces it declares, then its name and those of its attributes as python names them
        let mut namespace_list = parent_namespace.to_vec();
        for (key, value) in &attr {
            if key == "xmlns" {
                namespace_list.push((String::new(), value.clone()));
            } else if let Some(prefix) = key.strip_prefix("xmlns:") {
                namespace_list.push((prefix.to_string(), value.clone()));
            }
        }
        let resolve = |qname: &str, is_element: bool| -> Option<String> {
            match qname.split_once(':') {
                Some((prefix, local)) => {
                    if prefix == "xml" {
                        return Some(format!("{{{NAMESPACE_XML}}}{local}"));
                    }
                    let uri = namespace_list.iter().rev().find(|(known, _)| known == prefix).map(|(_, uri)| uri.clone())?;
                    Some(if uri.is_empty() { local.to_string() } else { format!("{{{uri}}}{local}") })
                }
                None if is_element => match namespace_list.iter().rev().find(|(known, _)| known.is_empty()) {
                    Some((_, uri)) if !uri.is_empty() => Some(format!("{{{uri}}}{qname}")),
                    _ => Some(qname.to_string()),
                },
                None => Some(qname.to_string()),
            }
        };
        let tag = resolve(&name, true).ok_or_else(|| self.error("unbound prefix", start))?;
        let mut element = Element::new(&tag);
        for (key, value) in attr {
            if key == "xmlns" || key.starts_with("xmlns:") {
                continue;
            }
            let said = resolve(&key, false).ok_or_else(|| self.error("unbound prefix", start))?;
            if element.attr.iter().any(|(known, _)| *known == said) {
                return Err(self.error("duplicate attribute", start));
            }
            element.attr.push((said, value));
        }
        Ok((Open { element, name, namespace_list }, is_empty, index))
    }

    fn parse(&self) -> Result<Element, ParseError> {
        let mut index = self.start;
        // the prolog: the declaration of XML first of all, comments, instructions, a DOCTYPE, spaces
        loop {
            let Some(c) = self.at(index) else { return Err(self.error(NO_ELEMENT, self.chars.len())) };
            if is_space(c) {
                index += 1;
                continue;
            }
            match self.misc(index, true)? {
                Some(after) => index = after,
                None => break,
            }
        }
        let (root, after) = self.content(index)?;
        index = after;
        // after the root: spaces, comments, instructions
        loop {
            let Some(c) = self.at(index) else { return Ok(root) };
            if is_space(c) {
                index += 1;
                continue;
            }
            match self.misc(index, false)? {
                Some(after) => index = after,
                None => return Err(self.error(JUNK, index)),
            }
        }
    }

    /// the root from its '<' to its end: (the root, the index after it)
    fn content(&self, root_start: usize) -> Result<(Element, usize), ParseError> {
        let length = self.chars.len();
        let mut stack: Vec<Open> = Vec::new();
        let mut data = String::new();
        // where what is read goes: the text of the element last begun, or the tail of the one last ended
        let mut last_ended: Option<Element> = None;
        let flush = |data: &mut String, stack: &mut Vec<Open>, last_ended: &mut Option<Element>| {
            if data.is_empty() {
                return;
            }
            let said = std::mem::take(data);
            match last_ended {
                Some(ended) => ended.tail = Some(said),
                None => {
                    if let Some(open) = stack.last_mut() {
                        open.element.text = Some(said);
                    }
                }
            }
        };
        let put_ended = |stack: &mut Vec<Open>, last_ended: &mut Option<Element>| {
            if let Some(ended) = last_ended.take() {
                if let Some(open) = stack.last_mut() {
                    open.element.children.push(ended);
                }
            }
        };
        let mut index = root_start;
        loop {
            let Some(c) = self.at(index) else { return Err(self.error(NO_ELEMENT, self.end())) };
            match c {
                '<' => match self.at(index + 1) {
                    None => return Err(self.unclosed(index)),
                    Some('/') => {
                        let name_start = index + 2;
                        match self.at(name_start) {
                            None => return Err(self.unclosed(index)),
                            Some(c) if !is_name_start(c) => return Err(self.invalid(name_start)),
                            _ => {}
                        }
                        let mut name_end = name_start;
                        while self.at(name_end).is_some_and(|c| is_name_char(c) || c == ':') {
                            name_end += 1;
                        }
                        let close = self.space_end(name_end);
                        match self.at(close) {
                            None => return Err(self.unclosed(index)),
                            Some('>') => {}
                            Some(_) => return Err(self.invalid(close)),
                        }
                        let name: String = self.chars[name_start..name_end].iter().collect();
                        if stack.last().is_none_or(|open| open.name != name) {
                            return Err(self.error("mismatched tag", name_start));
                        }
                        flush(&mut data, &mut stack, &mut last_ended);
                        put_ended(&mut stack, &mut last_ended);
                        let open = stack.pop().expect("an element open");
                        index = close + 1;
                        if stack.is_empty() {
                            return Ok((open.element, index));
                        }
                        last_ended = Some(open.element);
                    }
                    Some('!') => {
                        if self.starts(index, "<!--") {
                            index = self.comment(index)?;
                        } else if self.starts(index, "<![CDATA[") {
                            let mut at = index + 9;
                            loop {
                                let Some(c) = self.at(at) else {
                                    // said where the last piece that might still have been whole begins
                                    let tail = self.chars[index + 9..].iter().rev().take_while(|one| **one == ']').count().min(2);
                                    let end = if self.chars.last() == Some(&'\r') { length - 1 } else { length - tail };
                                    return Err(self.error("unclosed CDATA section", end));
                                };
                                if c == ']' && self.starts(at, "]]>") {
                                    index = at + 3;
                                    break;
                                }
                                if !is_xml_char(c) {
                                    return Err(self.invalid(at));
                                }
                                if c == '\r' {
                                    if self.at(at + 1) == Some('\n') {
                                        at += 1;
                                    }
                                    data.push('\n');
                                } else {
                                    data.push(c);
                                }
                                at += 1;
                            }
                        } else {
                            // what it began as and is not: refused at the first character that differs
                            let expected: Vec<char> = match self.at(index + 2) {
                                Some('-') => "<!--".chars().collect(),
                                Some('[') => "<![CDATA[".chars().collect(),
                                None => return Err(self.unclosed(index)),
                                Some(_) => return Err(self.invalid(index + 2)),
                            };
                            // the six characters after '<![' are asked for at once: fewer is a token cut short
                            if expected.len() == 9 && self.chars.len() < index + 9 {
                                return Err(self.unclosed(index));
                            }
                            let differ = (0..expected.len()).find(|offset| self.at(index + offset) != Some(expected[*offset]));
                            return match differ.map(|offset| index + offset) {
                                Some(at) if self.at(at).is_some() => Err(self.invalid(at)),
                                _ => Err(self.unclosed(index)),
                            };
                        }
                    }
                    Some('?') => index = self.instruction(index, XML_DECL_MISPLACED)?,
                    Some(c) if is_name_start(c) => {
                        let parent: Vec<(String, String)> = stack.last().map(|open| open.namespace_list.clone()).unwrap_or_default();
                        let (open, is_empty, after) = self.start_tag(index, &parent)?;
                        flush(&mut data, &mut stack, &mut last_ended);
                        put_ended(&mut stack, &mut last_ended);
                        index = after;
                        if is_empty {
                            if stack.is_empty() {
                                return Ok((open.element, index));
                            }
                            last_ended = Some(open.element);
                        } else {
                            stack.push(open);
                        }
                    }
                    Some(_) => return Err(self.invalid(index + 1)),
                },
                '&' => {
                    let (said, after) = self.reference(index, index, index)?;
                    data.push_str(&said);
                    index = after;
                }
                ']' if self.starts(index, "]]>") => return Err(self.invalid(index + 2)),
                '\r' => {
                    data.push('\n');
                    index += if self.at(index + 1) == Some('\n') { 2 } else { 1 };
                }
                c if !is_xml_char(c) => return Err(self.invalid(index)),
                c => {
                    data.push(c);
                    index += 1;
                }
            }
        }
    }
}

/// a document read: its root, as `ET.fromstring(text)` reads it
pub fn parse(text: &str) -> Result<Element, ParseError> {
    let chars: Vec<char> = text.chars().collect();
    let start = usize::from(chars.first() == Some(&'\u{FEFF}'));
    Parser { chars, start }.parse()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn said(text: &str) -> String {
        match parse(text) {
            Ok(root) => root.to_text(),
            Err(error) => error.to_string(),
        }
    }

    #[test]
    fn a_document_read_and_written_as_python_does() {
        assert_eq!(said("<a x='1'/>"), "<a x=\"1\" />");
        assert_eq!(said("<a x=\"\t\n\r\n y\"/>"), "<a x=\"    y\" />");
        assert_eq!(said("<a>&amp;&lt;&gt;&quot;&apos;</a>"), "<a>&amp;&lt;&gt;\"'</a>");
        assert_eq!(said("<a x=\"&lt;&#10;&#x9;\"/>"), "<a x=\"&lt;&#10;&#09;\" />");
        assert_eq!(said("<a>x<!--c-->y<b/>z<!--d-->w</a>"), "<a>xy<b />zw</a>");
        assert_eq!(said("<a xmlns=\"u\"/>"), "<ns0:a xmlns:ns0=\"u\" />");
        assert_eq!(said("<a xml:lang=\"x\"/>"), "<a xml:lang=\"x\" />");
        assert_eq!(said("\u{FEFF}<?xml version=\"1.0\"?><!DOCTYPE a><a/>"), "<a />");
        let root = parse("<a>x\r\ny\rz<b/>tail</a>").unwrap();
        assert_eq!((root.text.as_deref(), root.children[0].tail.as_deref()), (Some("x\ny\nz"), Some("tail")));
    }

    #[test]
    fn a_document_refused_in_the_words_of_expat() {
        for (text, error) in [
            ("", "no element found: line 1, column 0"),
            ("abc", "syntax error: line 1, column 0"),
            ("<fetch><entity", "unclosed token: line 1, column 7"),
            ("<fetch><entity name=\"a\">", "no element found: line 1, column 24"),
            ("<fetch></fetch>x", "junk after document element: line 1, column 15"),
            ("<a>\n<b>\n</a>", "mismatched tag: line 3, column 2"),
            ("<a x=\"1\" x=\"2\"/>", "duplicate attribute: line 1, column 9"),
            ("<a>A & B</a>", "not well-formed (invalid token): line 1, column 6"),
            ("<a>&foo;</a>", "undefined entity: line 1, column 3"),
            ("<a x=\"&foo;\"/>", "undefined entity: line 1, column 0"),
            ("<a x=\"&#1;\"/>", "reference to invalid character number: line 1, column 6"),
            ("<a><![CDATA[x</a>", "unclosed CDATA section: line 1, column 17"),
            ("<a>é<b x=\"é\"></a>", "mismatched tag: line 1, column 15"),
            ("<a><b></b></a></a>", "not well-formed (invalid token): line 1, column 15"),
            ("<a/><!x>", "not well-formed (invalid token): line 1, column 7"),
            ("<a><?XML x?></a>", "not well-formed (invalid token): line 1, column 8"),
            (" <?xml version=\"1.0\"?><a/>", "XML or text declaration not at start of entity: line 1, column 1"),
            ("<a:b/>", "unbound prefix: line 1, column 0"),
            ("<fetch>\n  <entity name=\"x\">\n    <attribute name=\"y\"\n  </entity>\n</fetch>", "not well-formed (invalid token): line 4, column 2"),
        ] {
            assert_eq!(said(text), error, "{text:?}");
        }
    }
}
