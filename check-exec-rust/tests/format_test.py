"""The input format as the Migration check execution tool reads it, held against the format itself
(doc/chk_impl_exec_tool.md#tests).

The format `dmt.check-input/1` is declared in one module, backend/dmt/check_input/input_format.py. This
tool reads the same files in Rust (core/src/format.rs) and keeps the lists of the format a second
time. They must say the same: a value added to the format that this tool does not read yet (a way of
comparing, an operator of a step, a condition) fails here, and is decided: read it, or say so.

    python3 tests/format_test.py [--chkexec PATH]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL_DIR = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(TOOL_DIR), 'backend'))

from dmt.check_input import input_format as F  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--chkexec', default=os.path.join(TOOL_DIR, 'target', 'debug', 'chkexec'))
    args = parser.parse_args()
    answer = json.loads(subprocess.run([args.chkexec, 'call', 'format/list'], capture_output=True, text=True, check=True).stdout)
    ours = answer['data']
    theirs = {
        'format': F.FORMAT, 'kindList': F.KIND_LIST, 'checkList': F.CHECK_LIST, 'identifyByList': F.IDENTIFY_BY_LIST, 'compareList': F.COMPARE_LIST,
        'lookupByList': F.LOOKUP_BY_LIST, 'choiceByList': F.CHOICE_BY_LIST, 'onMissingList': F.ON_MISSING_LIST, 'filterOpList': F.FILTER_OP_LIST,
        'logicOpList': F.LOGIC_OP_LIST, 'logicDepthMax': F.LOGIC_DEPTH_MAX, 'stepParamByOp': F.STEP_PARAM_BY_OP,
        'planOptionLimit': {key: list(bound) for key, bound in F.PLAN_OPTION_LIMIT.items()},
        'tableFromKindList': F.TABLE_FROM_KIND_LIST, 'versionAliasMax': F.VERSION_ALIAS_MAX,
    }
    differ = [key for key in theirs if ours.get(key) != theirs[key]]
    for key in differ:
        print(f'{key}:\n  the format : {theirs[key]}\n  this tool  : {ours.get(key)}')
    print('PASSED: the lists of the format are the same in both' if not differ else f'FAILED: {len(differ)} lists differ')
    return 1 if differ else 0


if __name__ == '__main__':
    sys.exit(main())
