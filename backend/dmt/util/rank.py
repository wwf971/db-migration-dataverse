"""Ranks: the order a person gives things that have none of their own (the queries of a group, the
groups of a conversion), each kept as a text of its own, so that moving one thing changes one text.

    rank_between(low, high) -> a rank that sorts after low and before high ('' : no bound on that side)

A rank is a text of the digits 0-9a-z, compared as texts are: 'i' < 'r' < 'ri'. Between two of them
there is always another, a digit longer when they stand next to each other, so nothing else is ever
renumbered. No rank ends in 0: nothing sorts between 'a' and 'a0'.
"""
from __future__ import annotations

from typing import Iterable, List, Optional

ALPHABET = '0123456789abcdefghijklmnopqrstuvwxyz'
BASE = len(ALPHABET)


def rank_is(rank) -> bool:
    return isinstance(rank, str) and bool(rank) and all(char in ALPHABET for char in rank) and not rank.endswith('0')


def rank_between(low: Optional[str] = '', high: Optional[str] = '') -> str:
    """a rank after low and before high; either may be empty (the first, the last)"""
    low, high = low or '', high or ''
    if high and low >= high:
        raise ValueError(f'no rank stands between {low!r} and {high!r}')
    out = ''
    index = 0
    while True:
        digit_low = ALPHABET.index(low[index]) if index < len(low) else 0
        digit_high = ALPHABET.index(high[index]) if index < len(high) else BASE
        if digit_high - digit_low > 1:
            return out + ALPHABET[(digit_low + digit_high) // 2]
        # the same digit, or two next to each other: it is kept, and the rank is a digit longer.
        # Past two digits next to each other the upper bound holds no more
        out += ALPHABET[digit_low]
        if digit_high != digit_low:
            high = ''
        index += 1


def rank_list_fill(rank_list: Iterable[Optional[str]]) -> List[str]:
    """the ranks of things standing in an order, those that have none given one between their
    neighbours; one out of order (not after the one before it) is given a new one too"""
    given = [rank if rank_is(rank) else '' for rank in rank_list]
    out: List[str] = []
    for index, rank in enumerate(given):
        low = out[-1] if out else ''
        if rank and rank > low:
            out.append(rank)
            continue
        high = next((later for later in given[index + 1:] if later and later > low), '')
        out.append(rank_between(low, high))
    return out
