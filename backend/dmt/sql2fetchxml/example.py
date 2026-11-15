"""The examples of sql2fetchxml (doc/s2f_impl.md#examples): a list declared in example/example.yaml,
each text a file beside it. Every name in them is invented."""
from __future__ import annotations

import os
from typing import List, Optional

from dmt.core.error import not_found
from dmt.util.fileio import text_read, yaml_read

EXAMPLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'example')
# a program in JavaScript is written from the same T-SQL as one in C#: their examples are the same
EXAMPLE_TARGET_OF = {'javascript': 'csharp'}


def example_list(target: Optional[str] = None) -> List[dict]:
    """the examples, of one target or of every one, each with its text (target: the text it is for, fetchxml or csharp)"""
    item_list = (yaml_read(os.path.join(EXAMPLE_DIR, 'example.yaml'), {}) or {}).get('exampleList') or []
    wanted = EXAMPLE_TARGET_OF.get(target, target)
    return [{**one, 'sql': text_read(os.path.join(EXAMPLE_DIR, f'{one["id"]}.sql'))} for one in item_list if wanted in (None, one['target'])]


def example_get(example_id: str) -> dict:
    found = next((one for one in example_list() if one['id'] == example_id), None)
    if not found:
        raise not_found(f'no example {example_id}')
    return found
