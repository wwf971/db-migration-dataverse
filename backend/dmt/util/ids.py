"""Ids and times. Every resource gets its id here (id_new), never from a person and never from its
name: it says nothing of what it names (ai-skills/app-dev/references/id-format.md). An id is base36 of the microseconds since the epoch, so ids sort by
creation, are ASCII and short (11 characters), as the ids of react-doc are."""
from __future__ import annotations

import datetime
import re
import threading
import time
import uuid

_lock = threading.Lock()
_last = 0
_ALPHABET = '0123456789abcdefghijklmnopqrstuvwxyz'

SLUG_REGEX = re.compile(r'^[a-z0-9][a-z0-9_.-]*$')


def base36(number: int) -> str:
    if number == 0:
        return '0'
    out = ''
    while number:
        number, rem = divmod(number, 36)
        out = _ALPHABET[rem] + out
    return out


def id_new() -> str:
    global _last
    with _lock:
        now = int(time.time() * 1_000_000)
        if now <= _last:
            now = _last + 1
        _last = now
    return base36(now)


def name_default(word: str, name_list) -> str:
    """the name of a resource made without one: its kind and a number no other has ("Connection 3")"""
    taken = {str(name) for name in name_list}
    count = len(taken) + 1
    while f'{word} {count}' in taken:
        count += 1
    return f'{word} {count}'


def slug_check(text: str, what: str = 'an id') -> str:
    if not isinstance(text, str) or not SLUG_REGEX.match(text):
        raise ValueError(f'{what} is lowercase ASCII letters, digits, "_", "-" and ".", starting with a letter or digit: {text!r}')
    return text


def slug_from(text: str, fallback: str = 'item') -> str:
    """an ASCII folder name from any name: what is not ASCII gives way"""
    slug = re.sub(r'[^a-z0-9_.-]+', '-', str(text or '').lower()).strip('-.')
    return slug[:48] or fallback


def time_now() -> str:
    """ISO 8601 with the local offset, to the millisecond"""
    return datetime.datetime.now().astimezone().isoformat(timespec='milliseconds')


def time_stamp() -> str:
    """a time as the asset layer of react-doc writes it: 20261105_13012598+09 (to the hundredth of a
    second, with the offset of the zone it was written in)"""
    now = datetime.datetime.now().astimezone()
    offset = now.utcoffset() or datetime.timedelta(0)
    minutes = int(offset.total_seconds() // 60)
    sign = '+' if minutes >= 0 else '-'
    hour, minute = divmod(abs(minutes), 60)
    zone = f'{sign}{hour:02d}' + (f'{minute:02d}' if minute else '')
    return now.strftime('%Y%m%d_%H%M%S') + f'{now.microsecond // 10000:02d}{zone}'


def time_mono() -> float:
    return time.monotonic()


def guid_new() -> str:
    return str(uuid.uuid4())


def guid_is(text) -> bool:
    try:
        uuid.UUID(str(text))
        return True
    except ValueError:
        return False


def guid_sort_key(guid: str) -> str:
    """The order SQL Server gives a uniqueidentifier, which a Dataverse database sorts and compares
    its ids in: the last group of the text first, then the fourth, then the bytes of the first three
    groups, each read as stored (little endian). A keyset scan (`id gt last`) and a partition of the
    ids by ranges hold only in this order, so the local database uses it too."""
    text = str(guid).lower().replace('{', '').replace('}', '')
    part = text.split('-')
    if len(part) != 5:
        return text

    def reverse(hex_text: str) -> str:
        return ''.join(reversed([hex_text[i:i + 2] for i in range(0, len(hex_text), 2)]))
    return part[4] + part[3] + reverse(part[2]) + reverse(part[1]) + reverse(part[0])


def guid_partition_bound_list(count: int) -> list:
    """count + 1 bounds dividing every id into count ranges [bound[i], bound[i+1]) in the order of
    guid_sort_key: they vary the first two digits of the last group, which that order reads first.
    count is a power of two up to 256; None stands for no bound."""
    if count <= 1:
        return [None, None]
    if count > 256 or 256 % count:
        raise ValueError('a partition count is a power of two from 1 to 256')
    step = 256 // count
    bound_list = [None]
    for index in range(1, count):
        value = index * step
        bound_list.append(f'00000000-0000-0000-0000-{_ALPHABET[value // 16]}{_ALPHABET[value % 16]}0000000000')
    bound_list.append(None)
    return bound_list


def range_count_fit(count) -> int:
    """the power of two from 1 to 256 nearest below a count of ranges"""
    count = max(1, min(256, int(count or 1)))
    fit = 1
    while fit * 2 <= count:
        fit *= 2
    return fit
