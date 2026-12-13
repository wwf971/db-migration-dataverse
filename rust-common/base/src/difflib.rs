//! python's `difflib.SequenceMatcher` without junk (`isjunk` None, `autojunk` False), over any sequence of
//! items compared by equality: the same matching blocks, the same opcodes, the same ratio, so what python
//! pairs and says changed (two names compared, two texts compared line by line) Rust pairs and says alike.

use std::collections::HashMap;
use std::hash::Hash;

/// what a run of the first sequence is to the second: kept, replaced, taken out, put in
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Tag {
    Equal,
    Replace,
    Delete,
    Insert,
}

/// one opcode: what a[i1..i2] is to b[j1..j2]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Opcode {
    pub tag: Tag,
    pub i1: usize,
    pub i2: usize,
    pub j1: usize,
    pub j2: usize,
}

pub struct SequenceMatcher<'a, T> {
    a: &'a [T],
    b: &'a [T],
    b2j: HashMap<&'a T, Vec<usize>>,
}

impl<'a, T: Eq + Hash> SequenceMatcher<'a, T> {
    pub fn new(a: &'a [T], b: &'a [T]) -> SequenceMatcher<'a, T> {
        let mut b2j: HashMap<&'a T, Vec<usize>> = HashMap::new();
        for (index, one) in b.iter().enumerate() {
            b2j.entry(one).or_default().push(index);
        }
        SequenceMatcher { a, b, b2j }
    }

    /// the longest block of a[alo..ahi] equal to one of b[blo..bhi], the first such in a, then in b:
    /// (i, j, size)
    fn longest(&self, alo: usize, ahi: usize, blo: usize, bhi: usize) -> (usize, usize, usize) {
        let (a, b) = (self.a, self.b);
        let (mut besti, mut bestj, mut bestsize) = (alo, blo, 0usize);
        let mut j2len: HashMap<usize, usize> = HashMap::new();
        for (i, one) in a.iter().enumerate().take(ahi).skip(alo) {
            let mut next: HashMap<usize, usize> = HashMap::new();
            for &j in self.b2j.get(one).map(Vec::as_slice).unwrap_or(&[]) {
                if j < blo {
                    continue;
                }
                if j >= bhi {
                    break;
                }
                let k = if j > 0 { j2len.get(&(j - 1)).copied().unwrap_or(0) } else { 0 } + 1;
                next.insert(j, k);
                if k > bestsize {
                    besti = i + 1 - k;
                    bestj = j + 1 - k;
                    bestsize = k;
                }
            }
            j2len = next;
        }
        while besti > alo && bestj > blo && a[besti - 1] == b[bestj - 1] {
            besti -= 1;
            bestj -= 1;
            bestsize += 1;
        }
        while besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] == b[bestj + bestsize] {
            bestsize += 1;
        }
        (besti, bestj, bestsize)
    }

    /// the blocks of a equal to blocks of b, in order, adjacent ones joined, ended by (len a, len b, 0)
    pub fn matching_blocks(&self) -> Vec<(usize, usize, usize)> {
        let (la, lb) = (self.a.len(), self.b.len());
        let mut queue = vec![(0, la, 0, lb)];
        let mut found: Vec<(usize, usize, usize)> = Vec::new();
        while let Some((alo, ahi, blo, bhi)) = queue.pop() {
            let (i, j, k) = self.longest(alo, ahi, blo, bhi);
            if k > 0 {
                found.push((i, j, k));
                if alo < i && blo < j {
                    queue.push((alo, i, blo, j));
                }
                if i + k < ahi && j + k < bhi {
                    queue.push((i + k, ahi, j + k, bhi));
                }
            }
        }
        found.sort();
        let (mut i1, mut j1, mut k1) = (0, 0, 0);
        let mut out = Vec::new();
        for (i2, j2, k2) in found {
            if i1 + k1 == i2 && j1 + k1 == j2 {
                k1 += k2;
            } else {
                if k1 > 0 {
                    out.push((i1, j1, k1));
                }
                (i1, j1, k1) = (i2, j2, k2);
            }
        }
        if k1 > 0 {
            out.push((i1, j1, k1));
        }
        out.push((la, lb, 0));
        out
    }

    /// how to turn a into b: runs kept, replaced, taken out, put in
    pub fn opcodes(&self) -> Vec<Opcode> {
        let (mut i, mut j) = (0, 0);
        let mut out = Vec::new();
        for (ai, bj, size) in self.matching_blocks() {
            let tag = if i < ai && j < bj {
                Some(Tag::Replace)
            } else if i < ai {
                Some(Tag::Delete)
            } else if j < bj {
                Some(Tag::Insert)
            } else {
                None
            };
            if let Some(tag) = tag {
                out.push(Opcode { tag, i1: i, i2: ai, j1: j, j2: bj });
            }
            (i, j) = (ai + size, bj + size);
            if size > 0 {
                out.push(Opcode { tag: Tag::Equal, i1: ai, i2: i, j1: bj, j2: j });
            }
        }
        out
    }

    /// how many items the matching blocks hold in all
    pub fn matching_count(&self) -> usize {
        self.matching_blocks().iter().map(|one| one.2).sum()
    }

    /// how alike the two are, 0 to 1: twice the items matched over the items of both (1 for two empty)
    pub fn ratio(&self) -> f64 {
        let length = self.a.len() + self.b.len();
        if length == 0 { 1.0 } else { 2.0 * self.matching_count() as f64 / length as f64 }
    }
}

/// the characters of a text, as python indexes a text
pub fn chars_of(text: &str) -> Vec<char> {
    text.chars().collect()
}

/// how alike two texts are, character by character: SequenceMatcher(None, a, b, autojunk=False).ratio()
pub fn text_ratio(before: &str, after: &str) -> f64 {
    let (a, b) = (chars_of(before), chars_of(after));
    SequenceMatcher::new(&a, &b).ratio()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn codes(a: &str, b: &str) -> Vec<(char, usize, usize, usize, usize)> {
        let (a, b) = (chars_of(a), chars_of(b));
        SequenceMatcher::new(&a, &b)
            .opcodes()
            .into_iter()
            .map(|one| {
                let tag = match one.tag {
                    Tag::Equal => 'e',
                    Tag::Replace => 'r',
                    Tag::Delete => 'd',
                    Tag::Insert => 'i',
                };
                (tag, one.i1, one.i2, one.j1, one.j2)
            })
            .collect()
    }

    // the expected opcodes and ratios python's difflib gave
    #[test]
    fn opcodes_are_python_ones() {
        assert_eq!(codes("qabxcd", "abycdf"), vec![('d', 0, 1, 0, 0), ('e', 1, 3, 0, 2), ('r', 3, 4, 2, 3), ('e', 4, 6, 3, 5), ('i', 6, 6, 5, 6)]);
        assert_eq!(codes("", "ab"), vec![('i', 0, 0, 0, 2)]);
        assert_eq!(codes("ab", "ab"), vec![('e', 0, 2, 0, 2)]);
        assert_eq!(codes("", ""), vec![]);
        assert_eq!(codes("private Thread currentThread;", "private volatile Thread currentThread;"), vec![('e', 0, 6, 0, 6), ('i', 6, 6, 6, 15), ('e', 6, 29, 15, 38)]);
        assert!((text_ratio("abcd", "bcde") - 0.75).abs() < 1e-12);
        assert_eq!(text_ratio("", ""), 1.0);
        let (a, b) = (vec!["a", "b", "c", "b"], vec!["b", "c", "x", "b"]);
        assert_eq!(SequenceMatcher::new(&a, &b).matching_blocks(), vec![(1, 0, 2), (3, 3, 1), (4, 4, 0)]);
    }
}
