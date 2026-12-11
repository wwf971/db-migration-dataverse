"""Two versions of a document compared (doc/dmt_core_plan.md#two-versions-compared), whatever the document
is: a versioned plan of Migration check input, a migration check plan, a migration plan. Two ways, both
answered at once:

    as lines      the texts of the two versions, line by line, as git shows a change: hunks of lines kept,
                  taken out and put in, with what changed inside a line whose words stayed (text_diff)
    as items      the items of a list of the document (the actions of a plan) matched one to one, the same
                  item found by its id, else by what it is about (its key: the two tables of an action),
                  else by how much of it is alike; each pair compared key by key (value_diff), the rest of
                  the document compared the same way (document_compare)

**A difference of spacing alone is told apart** (a space more, an empty line more, a tab for spaces): it
is said and shown, marked `isSpacing`, and never counted as a change of what the document says. A line
taken out and put in again with other spacing is one such pair; a blank line put in or taken out is one;
a text value whose words stayed is one; a pair of items all of whose changes are of spacing is `spacing`,
never `changed`.

Pure: nothing of dmt is imported, and every answer is plain data (paths, kinds, the values before and after,
the pieces of a text), worded by whoever shows it.

    path       where in the document: a list of segments, a key of a mapping (a text), an item of a list
               found by its key ({ item: key }) or by its place ({ index: n })
    change     { path, kind: added | removed | changed | order, before?, after?, isSpacing?, pieceList? }
               pieceList: { before: [piece], after: [piece] } of a text changed, piece { text, kind: same |
               removed | added }
"""
from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

SPACE_REGEX = re.compile(r'\s+')
# a text longer than this is compared as a whole when it changed, its pieces not looked for
PIECE_TEXT_MAX = 4000
# lines of a block taken out and put in are paired for their pieces while the block is no larger
PAIR_BLOCK_MAX = 400
# two lines are one changed line (pieces shown) when at least so much of them is alike
LINE_ALIKE_MIN = 0.45
# two items are the same item, by how much of what they say is alike, from so much on
ITEM_ALIKE_MIN = 0.5


def spacing_free(text: str) -> str:
    return SPACE_REGEX.sub('', text)


def is_spacing_only(before: Any, after: Any) -> bool:
    """whether two texts differ only in their spacing (spaces, tabs, line breaks, empty lines)"""
    return isinstance(before, str) and isinstance(after, str) and before != after and spacing_free(before) == spacing_free(after)


def piece_list_of(before: str, after: str) -> Dict[str, List[dict]]:
    """what changed inside a text whose words mostly stayed: { before: [piece], after: [piece] }, a piece
    { text, kind: same | removed | added, isSpacing? } (isSpacing: a piece of spacing alone)"""
    if len(before) > PIECE_TEXT_MAX or len(after) > PIECE_TEXT_MAX:
        return {'before': [{'text': before, 'kind': 'removed'}], 'after': [{'text': after, 'kind': 'added'}]}
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    out_before: List[dict] = []
    out_after: List[dict] = []

    def add(target: List[dict], text: str, kind: str) -> None:
        if not text:
            return
        piece = {'text': text, 'kind': kind, **({'isSpacing': True} if kind != 'same' and not text.strip() else {})}
        if target and target[-1]['kind'] == kind and bool(target[-1].get('isSpacing')) == bool(piece.get('isSpacing')):
            target[-1]['text'] += text
        else:
            target.append(piece)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            add(out_before, before[i1:i2], 'same')
            add(out_after, after[j1:j2], 'same')
        else:
            add(out_before, before[i1:i2], 'removed')
            add(out_after, after[j1:j2], 'added')
    return {'before': out_before, 'after': out_after}


# ---------- as lines

def _line(kind: str, text: str, before_no: Optional[int], after_no: Optional[int], **more) -> dict:
    out = {'kind': kind, 'text': text}
    if before_no is not None:
        out['from'] = before_no
    if after_no is not None:
        out['to'] = after_no
    out.update({key: value for key, value in more.items() if value not in (None, False)})
    return out


def _block_lines(a: Sequence[str], b: Sequence[str], i0: int, j0: int) -> List[dict]:
    """a block of lines taken out (a) and put in (b) as git shows it, the lines paired where they can be: a
    line put in again with other spacing (isSpacing), a line whose words mostly stayed (its pieces); an empty
    line put in or taken out is of spacing too"""
    out: List[dict] = []
    if len(a) + len(b) > PAIR_BLOCK_MAX:
        out.extend(_line('removed', line, i0 + k + 1, None, isSpacing=not line.strip()) for k, line in enumerate(a))
        out.extend(_line('added', line, None, j0 + k + 1, isSpacing=not line.strip()) for k, line in enumerate(b))
        return out
    # first the lines equal but for their spacing, then what is left of the block, a line paired with the
    # line at its place when they are alike enough
    matcher = SequenceMatcher(None, [spacing_free(one) for one in a], [spacing_free(one) for one in b], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1):
                before, after = a[i1 + k], b[j1 + k]
                pieces = piece_list_of(before, after)
                out.append(_line('removed', before, i0 + i1 + k + 1, None, isSpacing=True, pieceList=pieces['before']))
                out.append(_line('added', after, None, j0 + j1 + k + 1, isSpacing=True, pieceList=pieces['after']))
            continue
        removed = list(range(i1, i2))
        added = list(range(j1, j2))
        piece_by: Dict[Tuple[str, int], List[dict]] = {}
        # the lines with words paired by their place among those with words: an empty line is spacing alone
        worded_removed = [index for index in removed if a[index].strip()]
        worded_added = [index for index in added if b[index].strip()]
        for k in range(min(len(worded_removed), len(worded_added))):
            before, after = a[worded_removed[k]], b[worded_added[k]]
            if SequenceMatcher(None, before, after, autojunk=False).ratio() >= LINE_ALIKE_MIN:
                pieces = piece_list_of(before, after)
                piece_by[('removed', worded_removed[k])] = pieces['before']
                piece_by[('added', worded_added[k])] = pieces['after']
        for index in removed:
            out.append(_line('removed', a[index], i0 + index + 1, None, isSpacing=not a[index].strip(), pieceList=piece_by.get(('removed', index))))
        for index in added:
            out.append(_line('added', b[index], None, j0 + index + 1, isSpacing=not b[index].strip(), pieceList=piece_by.get(('added', index))))
    return out


def text_diff(before: str, after: str, context: int = 3) -> dict:
    """Two texts compared line by line, as git shows a change:

        { isSame, isSpacingOnly, count: { added, removed, spacing }, lineCount: { before, after },
          hunkList: [{ fromStart, fromCount, toStart, toCount, lineList: [line] }] }

    a line { kind: same | removed | added, text, from? (its number before), to? (after), isSpacing?,
    pieceList? (what changed inside it) }. Hunks hold the lines changed with `context` lines around them;
    context None: one hunk of every line. count says the lines taken out and put in, those of spacing apart"""
    a = before.splitlines()
    b = after.splitlines()
    matcher = SequenceMatcher(None, a, b, autojunk=False)
    line_list: List[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            line_list.extend(_line('same', a[i1 + k], i1 + k + 1, j1 + k + 1) for k in range(i2 - i1))
        else:
            line_list.extend(_block_lines(a[i1:i2], b[j1:j2], i1, j1))
    changed = [index for index, one in enumerate(line_list) if one['kind'] != 'same']
    count = {'added': sum(1 for one in line_list if one['kind'] == 'added' and not one.get('isSpacing')),
             'removed': sum(1 for one in line_list if one['kind'] == 'removed' and not one.get('isSpacing')),
             'spacing': sum(1 for one in line_list if one['kind'] != 'same' and one.get('isSpacing'))}
    hunk_list: List[dict] = []
    if changed:
        if context is None:
            span_list = [(0, len(line_list) - 1)]
        else:
            span_list = []
            for index in changed:
                low, high = max(0, index - context), min(len(line_list) - 1, index + context)
                if span_list and low <= span_list[-1][1] + 1:
                    span_list[-1] = (span_list[-1][0], max(span_list[-1][1], high))
                else:
                    span_list.append((low, high))
        for low, high in span_list:
            lines = line_list[low:high + 1]
            hunk_list.append({'fromStart': _start_of(line_list, low, 'from'), 'fromCount': sum(1 for one in lines if 'from' in one),
                              'toStart': _start_of(line_list, low, 'to'), 'toCount': sum(1 for one in lines if 'to' in one), 'lineList': lines})
    return {'isSame': before == after, 'isSpacingOnly': bool(changed) and not count['added'] and not count['removed'], 'count': count,
            'lineCount': {'before': len(a), 'after': len(b)}, 'hunkList': hunk_list}


def _start_of(line_list: List[dict], low: int, side: str) -> int:
    """the number of the first line of a side a hunk starting at low holds (git: the line before it when it holds none)"""
    for one in line_list[low:]:
        if side in one:
            return one[side]
    before = [one[side] for one in line_list[:low] if side in one]
    return before[-1] if before else 0


# ---------- as values

ListKeyOf = Callable[[Tuple[Any, ...]], Optional[Callable[[Any], Any]]]


def _plain(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _path_text(path: Sequence[Any]) -> Tuple[Any, ...]:
    """a path as list_key_of is asked it: the keys of mappings, an item of a list as '[]'"""
    return tuple('[]' if isinstance(one, dict) else one for one in path)


def value_diff(before: Any, after: Any, list_key_of: Optional[ListKeyOf] = None, path: Tuple[Any, ...] = (), skip: Sequence[str] = ()) -> List[dict]:
    """What changed from one value to another, key by key: [change]. A mapping is compared key by key (skip:
    keys of the first level left out); a list whose items list_key_of(path) gives a key for is compared item by
    item (added, removed, changed, its order: one change `order`); another list of mappings, by the place of
    what stayed alike; a list of plain values, as one value. Two texts differing in spacing alone are a change
    isSpacing; a text changed says its pieces"""
    out: List[dict] = []
    if isinstance(before, dict) and isinstance(after, dict):
        key_list = [key for key in before if key not in skip] + [key for key in after if key not in before and key not in skip]
        for key in key_list:
            where = (*path, key)
            if key not in after:
                out.append({'path': list(where), 'kind': 'removed', 'before': before[key]})
            elif key not in before:
                out.append({'path': list(where), 'kind': 'added', 'after': after[key]})
            else:
                out.extend(value_diff(before[key], after[key], list_key_of, where))
        return out
    if isinstance(before, list) and isinstance(after, list):
        key_of = list_key_of(_path_text(path)) if list_key_of else None
        if key_of:
            return _keyed_list_diff(before, after, key_of, list_key_of, path)
        if any(isinstance(one, (dict, list)) for one in [*before, *after]):
            return _placed_list_diff(before, after, list_key_of, path)
    if _plain(before) == _plain(after):
        return []
    change = {'path': list(path), 'kind': 'changed', 'before': before, 'after': after}
    if is_spacing_only(before, after):
        change['isSpacing'] = True
    if isinstance(before, str) and isinstance(after, str):
        change['pieceList'] = piece_list_of(before, after)
    return [change]


def _keyed_list_diff(before: list, after: list, key_of, list_key_of, path) -> List[dict]:
    """the items of two lists found by their keys: each added, removed or compared; their order once"""
    def keyed(items: list) -> List[Tuple[str, Any]]:
        seen: Dict[str, int] = {}
        out = []
        for one in items:
            key = _plain(key_of(one))
            seen[key] = seen.get(key, 0) + 1
            # two items of one key are told apart by their turn
            out.append((key if seen[key] == 1 else f'{key}#{seen[key]}', one))
        return out
    a = keyed(before)
    b = keyed(after)
    a_by = dict(a)
    b_by = dict(b)
    out: List[dict] = []
    for key, one in a:
        if key not in b_by:
            out.append({'path': [*path, {'item': _item_label(key_of(one))}], 'kind': 'removed', 'before': one})
    for key, one in b:
        where = (*path, {'item': _item_label(key_of(one))})
        if key not in a_by:
            out.append({'path': list(where), 'kind': 'added', 'after': one})
        else:
            out.extend(value_diff(a_by[key], one, list_key_of, where))
    kept_before = [key for key, _one in a if key in b_by]
    kept_after = [key for key, _one in b if key in a_by]
    if kept_before != kept_after:
        out.append({'path': list(path), 'kind': 'order', 'before': [_item_label(key_of(a_by[key])) for key in kept_before],
                    'after': [_item_label(key_of(b_by[key])) for key in kept_after]})
    return out


def _item_label(key: Any) -> Any:
    if isinstance(key, (list, tuple)):
        return ' → '.join(str(one) for one in key if one not in (None, ''))
    return key


def _placed_list_diff(before: list, after: list, list_key_of, path) -> List[dict]:
    """two lists of mappings without keys: what stayed alike aligned, a pair at one place compared"""
    matcher = SequenceMatcher(None, [_plain(one) for one in before], [_plain(one) for one in after], autojunk=False)
    out: List[dict] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        paired = min(i2 - i1, j2 - j1) if tag == 'replace' else 0
        for k in range(paired):
            out.extend(value_diff(before[i1 + k], after[j1 + k], list_key_of, (*path, {'index': j1 + k})))
        for k in range(i1 + paired, i2):
            out.append({'path': [*path, {'index': k}], 'kind': 'removed', 'before': before[k]})
        for k in range(j1 + paired, j2):
            out.append({'path': [*path, {'index': k}], 'kind': 'added', 'after': after[k]})
    return out


# ---------- the items of a list, matched

def leaf_set(value: Any, path: str = '', skip: Sequence[str] = ('id',)) -> set:
    """what a value says, as a set of `where=what` (a list's items under one place, whatever their order;
    texts without their spacing): what two items are held alike by"""
    out = set()
    if isinstance(value, dict):
        for key, one in value.items():
            if key in skip and not path:
                continue
            out |= leaf_set(one, f'{path}.{key}', ())
    elif isinstance(value, list):
        for one in value:
            out |= leaf_set(one, f'{path}[]', ())
    else:
        out.add(f'{path}={spacing_free(value) if isinstance(value, str) else _plain(value)}')
    return out


def alike_of(before: Any, after: Any) -> float:
    """how much of what two items say is alike, 0 to 1: the share of what either says that both say"""
    a, b = leaf_set(before), leaf_set(after)
    return len(a & b) / len(a | b) if a or b else 1.0


def items_match(before: List[Any], after: List[Any], id_of: Callable[[Any], Any], key_of: Callable[[Any], Any],
                alike: Callable[[Any, Any], float] = alike_of) -> List[dict]:
    """The items of two lists matched one to one, as a person would pair them:

        1. the same id                             how: id
        2. the same key (what it is about)         how: key    (several of one key: the most alike first)
        3. alike enough, the most alike first      how: alike  (score: how much of what they say is alike, 0 to 1,
                                                               alike_of: from ITEM_ALIKE_MIN on), and about
                                                               something near: keys of parts (tuples) sharing one
                                                               part, or an item without a key (two actions of no
                                                               table in common are two actions, however alike)

    Answers [{ before: index | None, after: index | None, how?, score? }] in the order of the second list,
    an item of the first alone standing after the pair of the item before it there"""
    pair_by_before: Dict[int, Tuple[int, str, float]] = {}
    taken_after: set = set()
    after_by_id: Dict[str, int] = {}
    for index, one in enumerate(after):
        said = id_of(one)
        if said not in (None, '') and _plain(said) not in after_by_id:
            after_by_id[_plain(said)] = index
    for index, one in enumerate(before):
        said = id_of(one)
        if said in (None, ''):
            continue
        found = after_by_id.get(_plain(said))
        if found is not None and found not in taken_after:
            pair_by_before[index] = (found, 'id', 1.0)
            taken_after.add(found)
    def ratio(i: int, j: int) -> float:
        return alike(before[i], after[j])
    # by key: among those of one key, the most alike paired first
    left = [index for index in range(len(before)) if index not in pair_by_before]
    right = [index for index in range(len(after)) if index not in taken_after]
    by_key: Dict[str, Tuple[List[int], List[int]]] = {}
    for index in left:
        key = key_of(before[index])
        if key not in (None, '', (), []):
            by_key.setdefault(_plain(key), ([], []))[0].append(index)
    for index in right:
        key = key_of(after[index])
        if key not in (None, '', (), []) and _plain(key) in by_key:
            by_key[_plain(key)][1].append(index)
    for i_list, j_list in by_key.values():
        scored = sorted(((ratio(i, j), i, j) for i in i_list for j in j_list), reverse=True)
        for score, i, j in scored:
            if i in pair_by_before or j in taken_after:
                continue
            pair_by_before[i] = (j, 'key', round(score, 3))
            taken_after.add(j)
    # alike: what is left, the most alike pairs first, of keys near enough
    left = [index for index in range(len(before)) if index not in pair_by_before]
    right = [index for index in range(len(after)) if index not in taken_after]
    if left and right and len(left) * len(right) <= 2500:
        scored = sorted(((ratio(i, j), i, j) for i in left for j in right if _key_near(key_of(before[i]), key_of(after[j]))), reverse=True)
        for score, i, j in scored:
            if score < ITEM_ALIKE_MIN:
                break
            if i in pair_by_before or j in taken_after:
                continue
            pair_by_before[i] = (j, 'alike', round(score, 3))
            taken_after.add(j)
    # in the order of the second list; one of the first alone after the pair of the one before it there
    out: List[dict] = []
    before_of_after = {j: (i, how, score) for i, (j, how, score) in pair_by_before.items()}
    alone_after: Dict[int, List[int]] = {}
    for index in range(len(before)):
        if index in pair_by_before:
            continue
        anchor = next((pair_by_before[k][0] for k in range(index - 1, -1, -1) if k in pair_by_before), -1)
        alone_after.setdefault(anchor, []).append(index)
    for index in alone_after.get(-1, []):
        out.append({'before': index, 'after': None})
    for j in range(len(after)):
        if j in before_of_after:
            i, how, score = before_of_after[j]
            out.append({'before': i, 'after': j, 'how': how, 'score': score})
        else:
            out.append({'before': None, 'after': j})
        for index in alone_after.get(j, []):
            out.append({'before': index, 'after': None})
    return out


def _key_near(a: Any, b: Any) -> bool:
    """whether two keys are of something near: either none; tuples sharing a part said; else equal"""
    if a in (None, '', (), []) or b in (None, '', (), []):
        return True
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return any(x not in (None, '') and x == y for x, y in zip(a, b))
    return _plain(a) == _plain(b)


def _moved_set(pair_list: List[dict]) -> set:
    """the pairs standing in another order than before: those outside the longest run kept in order"""
    matched = [(one['before'], one['after']) for one in pair_list if one['before'] is not None and one['after'] is not None]
    seq = [i for i, _j in sorted(matched, key=lambda pair: pair[1])]
    # the longest increasing subsequence of the places before, in the order after
    tail: List[int] = []
    tail_at: List[int] = []
    parent = [-1] * len(seq)
    import bisect
    for k, value in enumerate(seq):
        at = bisect.bisect_left(tail, value)
        if at == len(tail):
            tail.append(value)
            tail_at.append(k)
        else:
            tail[at] = value
            tail_at[at] = k
        parent[k] = tail_at[at - 1] if at > 0 else -1
    kept = set()
    k = tail_at[-1] if tail_at else -1
    while k >= 0:
        kept.add(seq[k])
        k = parent[k]
    return {i for i in seq if i not in kept}


def document_compare(before: dict, after: dict, item_key: str, id_of: Callable[[Any], Any], key_of: Callable[[Any], Any], label_of: Callable[[Any], str],
                     dump: Callable[[Any], str], list_key_of: Optional[ListKeyOf] = None, item_skip: Sequence[str] = ('id',), context: int = 3) -> dict:
    """Two versions of a document compared both ways:

        text       text_diff of the two as dump writes them
        part       what changed of the document but its items (value_diff, item_key left out)
        itemList   the items of item_key matched (items_match), each
                   { status: same | spacing | changed | added | removed, how?, score?, isMoved?,
                     before?: { index, id, label }, after?: { index, id, label }, changeList }
                   (item_skip: keys of an item never compared, its id)
        count      { same, spacing, changed, added, removed, moved }, and of the rest of the document:
                   { partChanged, partSpacing }"""
    before_item = list(before.get(item_key) or [])
    after_item = list(after.get(item_key) or [])
    pair_list = items_match(before_item, after_item, id_of, key_of)
    moved = _moved_set(pair_list)
    item_list: List[dict] = []
    count = {'same': 0, 'spacing': 0, 'changed': 0, 'added': 0, 'removed': 0, 'moved': 0}
    for pair in pair_list:
        i, j = pair['before'], pair['after']
        one: Dict[str, Any] = {}
        if i is not None:
            one['before'] = {'index': i, 'id': id_of(before_item[i]), 'label': label_of(before_item[i])}
        if j is not None:
            one['after'] = {'index': j, 'id': id_of(after_item[j]), 'label': label_of(after_item[j])}
        if i is None:
            one['status'], one['changeList'] = 'added', []
        elif j is None:
            one['status'], one['changeList'] = 'removed', []
        else:
            change_list = value_diff(before_item[i], after_item[j], _item_list_key(list_key_of, item_key), (), skip=item_skip)
            one['changeList'] = change_list
            one['status'] = 'same' if not change_list else 'spacing' if all(change.get('isSpacing') for change in change_list) else 'changed'
            one['how'] = pair.get('how')
            if pair.get('score') is not None:
                one['score'] = pair['score']
            if i in moved:
                one['isMoved'] = True
                count['moved'] += 1
        count[one['status']] += 1
        item_list.append(one)
    part = value_diff({key: value for key, value in before.items() if key != item_key}, {key: value for key, value in after.items() if key != item_key}, list_key_of)
    count['partChanged'] = sum(1 for one in part if not one.get('isSpacing'))
    count['partSpacing'] = sum(1 for one in part if one.get('isSpacing'))
    return {'text': text_diff(dump(before), dump(after), context), 'part': part, 'itemList': item_list, 'count': count}


def _item_list_key(list_key_of: Optional[ListKeyOf], item_key: str) -> Optional[ListKeyOf]:
    """list_key_of asked of a path inside an item as of the same path under the list of items"""
    if not list_key_of:
        return None
    return lambda path: list_key_of((item_key, '[]', *path))
