"""Names compared (doc/dmt_impl_suggest.md#names-compared): what every suggestion tells from a logical
name and a display name. Nothing here knows a table from a column.

    name_core       a logical name without the prefix of its publisher (new_member, cr1a2_member: member)
    name_norm       a name as it is compared: one form of width and case, no space or punctuation
    name_score      how alike two things named { logical, name } are: 0..1, with why
    NameIndex       many names indexed by the three-letter pieces they hold, so one name is held
                    against the few that share some with it, never against all of them
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, Iterable, List, Optional, Tuple

# the prefix a publisher gives every custom name of a solution: two to eight letters and digits,
# starting with a letter, then "_" (Dataverse: the customization prefix)
_PREFIX_REGEX = re.compile(r'^[a-z][a-z0-9]{1,7}_(?=.)')
_DROP_REGEX = re.compile(r'[\s_\-./・･、,:;()\[\]{}（）「」『』【】]+')

SCORE_SAME_LOGICAL = 1.0
SCORE_SAME_CORE = 0.95
SCORE_SAME_DISPLAY = 0.9
# a likeness of letters alone never counts as much as an equal name
SCORE_ALIKE_MAX = 0.8


def name_prefix(logical: str) -> str:
    """the prefix of a custom logical name with its "_" (new_), '' when it has none"""
    found = _PREFIX_REGEX.match(str(logical or '').lower())
    return found.group(0) if found else ''


def name_core(logical: str) -> str:
    """a logical name without the prefix of its publisher: what two solutions call the same thing"""
    text = str(logical or '').lower()
    return text[len(name_prefix(text)):]


def name_norm(text: str) -> str:
    """a name as it is compared: full and half width one form (NFKC), lower case, no space, no punctuation"""
    return _DROP_REGEX.sub('', unicodedata.normalize('NFKC', str(text or '')).lower())


def text_alike(one: str, two: str) -> float:
    """how alike two normalized texts are, 0..1: the share of letters in common in their order, a text
    holding the other whole counted for what it holds"""
    if not one or not two:
        return 0.0
    if one == two:
        return 1.0
    ratio = SequenceMatcher(None, one, two, autojunk=False).ratio()
    short, long_ = (one, two) if len(one) <= len(two) else (two, one)
    if len(short) >= 3 and short in long_:
        ratio = max(ratio, 0.6 + 0.4 * len(short) / len(long_))
    return ratio


def name_score(source: dict, target: dict) -> Tuple[float, str]:
    """How alike two things named { logical, name } are: (score 0..1, why).

        1.00  the same logical name
        0.95  the same logical name but for the prefix of its publisher
        0.90  the same display name
        ≤0.80 names alike: the likeness of the nearer of the two names, scaled
    """
    source_logical, target_logical = str(source.get('logical') or '').lower(), str(target.get('logical') or '').lower()
    if source_logical and source_logical == target_logical:
        return SCORE_SAME_LOGICAL, 'the same logical name'
    source_core, target_core = name_norm(name_core(source_logical)), name_norm(name_core(target_logical))
    if source_core and source_core == target_core:
        return SCORE_SAME_CORE, 'the same logical name but for its prefix'
    source_name, target_name = name_norm(source.get('name') or ''), name_norm(target.get('name') or '')
    if source_name and source_name == target_name:
        return SCORE_SAME_DISPLAY, 'the same display name'
    alike_core, alike_name = text_alike(source_core, target_core), text_alike(source_name, target_name)
    if alike_name >= alike_core:
        return SCORE_ALIKE_MAX * alike_name, 'display names alike'
    return SCORE_ALIKE_MAX * alike_core, 'logical names alike'


def _piece_set(text: str) -> set:
    return {text[index:index + 3] for index in range(max(1, len(text) - 2))} if text else set()


class NameIndex:
    """names { logical, name } indexed for a search by likeness: candidate_list(one) answers the few
    that share pieces of three letters with it (those with an equal name always among them), so a
    thousand names are never held one against another"""

    def __init__(self, entry_list: Iterable[dict]):
        self.entry_list = list(entry_list)
        self._by_piece: Dict[str, List[int]] = {}
        self._by_exact: Dict[str, List[int]] = {}
        for index, entry in enumerate(self.entry_list):
            for text in self._text_list(entry):
                self._by_exact.setdefault(text, []).append(index)
                for piece in _piece_set(text):
                    self._by_piece.setdefault(piece, []).append(index)

    @staticmethod
    def _text_list(entry: dict) -> List[str]:
        return [text for text in {name_norm(name_core(entry.get('logical') or '')), name_norm(entry.get('name') or '')} if text]

    def candidate_list(self, entry: dict, limit: int = 40) -> List[dict]:
        count: Dict[int, int] = {}
        for text in self._text_list(entry):
            for index in self._by_exact.get(text, []):
                count[index] = count.get(index, 0) + 1000
            for piece in _piece_set(text):
                for index in self._by_piece.get(piece, []):
                    count[index] = count.get(index, 0) + 1
        chosen = sorted(count, key=lambda index: (-count[index], index))[:limit]
        return [self.entry_list[index] for index in chosen]


def name_entry_match(entry: dict, text: Optional[str]) -> bool:
    """whether a word a person wrote (a logical name or a display name) names the thing { logical, name }"""
    wanted = name_norm(text or '')
    if not wanted:
        return False
    return wanted == name_norm(entry.get('logical') or '') or wanted == name_norm(entry.get('name') or '')
