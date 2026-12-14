"""Where the example data of the tool is (example-data/README.md): its python package dmt_example lies apart from the
backend, with the rest of the example data (the tables of the small example, its Rust version). A build carries it
beside the package dmt (resources/backend/dmt_example); the checkout keeps it in example-data/python/.

    example_package_ensure()   dmt_example importable: its folder put on the path, where it is not already
"""
from __future__ import annotations

import importlib.util
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def example_package_ensure() -> None:
    if importlib.util.find_spec('dmt_example') is not None:
        return
    for folder in (BACKEND_DIR, os.path.join(os.path.dirname(BACKEND_DIR), 'example-data', 'python')):
        if os.path.isfile(os.path.join(folder, 'dmt_example', '__init__.py')):
            if folder not in sys.path:
                sys.path.append(folder)
            return
