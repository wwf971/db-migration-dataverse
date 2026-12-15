"""Where the type system is (types/README.md): the python package type_system lies apart from the backend, general,
knowing nothing of this tool. A build carries it beside the package dmt (resources/backend/type_system); the checkout
keeps it in types/python/.

    type_package_ensure()   type_system importable: its folder put on the path, where it is not already
"""
from __future__ import annotations

import importlib.util
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def type_package_ensure() -> None:
    if importlib.util.find_spec('type_system') is not None:
        return
    for folder in (BACKEND_DIR, os.path.join(os.path.dirname(BACKEND_DIR), 'types', 'python')):
        if os.path.isfile(os.path.join(folder, 'type_system', '__init__.py')):
            if folder not in sys.path:
                sys.path.append(folder)
            return
    raise ImportError('the type system is not found: types/python/type_system beside the backend')
