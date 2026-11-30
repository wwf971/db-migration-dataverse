"""The text of a YAML file a person may edit (doc/dmt_impl_yaml_text.md).

A file the tool writes and a person may open, comment and keep in git (a resource file, a file opened
as External) is written so that **what the person wrote around the values stays as it was**: their
comments, the order of their keys, their quoting, their blank lines. Parsing the file, changing the
value and dumping it again would lose all of it, so the new text is the text before with only the lines
of what changed rewritten.

That is done by react-doc's YAML utilities (@react-doc/main/doc_page_impl_yaml_utils.md, *A whole
value*: `yamlTextUpdateBuild` of `main/frontend/plugin/doc-yaml-edit.ts`), TypeScript on the `yaml`
parser of npm, run through react-doc's runner of them (`doc-yaml-runner.ts`: one request as JSON on
stdin, one answer as JSON on stdout), bundled by the app into one file:

    the runner   DMT_YAML_RUNNER, else app/build/yaml-runner/yaml-runner.cjs of this repository (made by
                 `node script-build/yaml-runner-build.js` in app/, and by every build of the app, whose
                 packages carry it in resources/yaml-runner/)
    the runtime  DMT_NODE_RUNTIME, an Electron run as Node (ELECTRON_RUN_AS_NODE=1: the app gives its own),
                 else DMT_NODE, else node on the path (Node.js 18 or later)

The runner reads and writes YAML 1.1 with times as text: what PyYAML's safe loader reads, times kept as
strings (yaml_text_read), so a string "yes" is written quoted and a date stays the text it was.

Without a runner or a runtime, or when it fails or refuses, the text is the backend's own dump (block
style, unicode, keys in the order given) and says so: isKept False, and why. Nothing here raises for a
missing runtime. Whatever the runner answers is read back here and must be the value, else the dump.

Start reading at yaml_text_write.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from typing import Any, Optional, Tuple

import yaml

from dmt.util.fileio import yaml_dump
from dmt.util.process import windowless_kwargs

# the longest the runner may take for one text (a file of a few MB is well under a second)
RUNNER_TIMEOUT_SEC = 20
RUNNER_FILE_NAME = 'yaml-runner.cjs'
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RUNNER_DEFAULT = os.path.join(_REPO_ROOT, 'app', 'build', 'yaml-runner', RUNNER_FILE_NAME)
# how the runner reads the text before and writes what changed: as PyYAML reads, times as text
RUNNER_OPTION = {'version': '1.1', 'isTimeText': True}
# an answer that is no answer of the runner: it could not be run, or said nothing readable
CODE_NOT_RUN = -9


class _TextTimeLoader(yaml.SafeLoader):
    """PyYAML's safe loader, a time (2026-11-30, 2026-11-30T10:00:00+09:00) read as the text it is: the
    tool keeps times as strings, so a file it wrote reads back as it was"""


_TextTimeLoader.yaml_implicit_resolvers = {
    first: [(tag, regex) for tag, regex in resolver_list if tag != 'tag:yaml.org,2002:timestamp']
    for first, resolver_list in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def yaml_text_read(text: Optional[str]) -> Any:
    """the value of a YAML text (None for an empty one), times as text; a text that does not parse raises
    yaml.YAMLError"""
    if not text or not text.strip():
        return None
    return yaml.load(text, Loader=_TextTimeLoader)


def runner_path() -> str:
    """the runner of the YAML utilities, '' when there is none"""
    for one in (os.environ.get('DMT_YAML_RUNNER') or '', RUNNER_DEFAULT):
        if one and os.path.isfile(one):
            return one
    return ''


def runtime_of() -> Tuple[list, dict]:
    """the command starting a Node runtime and the environment it is started with: ([], {}) when there
    is none"""
    env = dict(os.environ)
    electron = os.environ.get('DMT_NODE_RUNTIME') or ''
    if electron and os.path.isfile(electron):
        env['ELECTRON_RUN_AS_NODE'] = '1'
        return [electron], env
    node = os.environ.get('DMT_NODE') or shutil.which('node') or ''
    if node and (os.path.isfile(node) or shutil.which(node)):
        return [node], env
    return [], {}


def runner_call(request: dict) -> dict:
    """one request answered by the runner: { code, message?, data? }; code CODE_NOT_RUN when it could not
    be run or answered nothing readable (message: why)"""
    runner = runner_path()
    if not runner:
        return {'code': CODE_NOT_RUN, 'message': 'the runner of the YAML utilities is not built (node script-build/yaml-runner-build.js in app/)'}
    command, env = runtime_of()
    if not command:
        return {'code': CODE_NOT_RUN, 'message': 'there is no Node runtime for the YAML utilities (DMT_NODE_RUNTIME, DMT_NODE, or node on the path)'}
    try:
        done = subprocess.run(command + [runner], input=json.dumps(request).encode('utf-8'), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=RUNNER_TIMEOUT_SEC, **windowless_kwargs())
    except subprocess.TimeoutExpired:
        return {'code': CODE_NOT_RUN, 'message': f'the YAML utilities took longer than {RUNNER_TIMEOUT_SEC} s'}
    except OSError as error:
        return {'code': CODE_NOT_RUN, 'message': f'the YAML utilities could not be started: {error}'}
    try:
        answer = json.loads(done.stdout.decode('utf-8') or 'null')
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or not isinstance(answer.get('code'), int):
        said = (done.stderr.decode('utf-8', 'replace') or '').strip().splitlines()
        return {'code': CODE_NOT_RUN, 'message': 'the YAML utilities answered nothing readable' + (f': {said[-1]}' if said else '')}
    return answer


def _dump(plain: Any, why: str) -> dict:
    return {'text': yaml_dump(plain), 'isKept': False, 'why': f'{why}: written as the tool writes it'}


def yaml_text_write(value: Any, text_before: Optional[str] = None) -> dict:
    """The text of a YAML file holding value: { text, isKept, why }.

    With text_before (the file as it is) and the runner, the text before with only what differs
    rewritten, every comment, order, quoting and blank line of the rest kept (isKept True; why ''). Else
    the backend's own dump (isKept False), why saying what kept it from being kept: no text before, no
    runner or runtime, a refusal of the runner (a text before that does not parse), an answer not
    reading back as the value. value is plain data (what JSON holds); it is never changed"""
    plain = json.loads(json.dumps(value))
    if text_before is None or not text_before.strip():
        return _dump(plain, 'there was no text before')
    answer = runner_call({'op': 'update', 'text': text_before, 'value': plain, 'option': RUNNER_OPTION})
    text = (answer.get('data') or {}).get('text') if answer.get('code') == 0 else None
    if not isinstance(text, str):
        return _dump(plain, answer.get('message') or 'the YAML utilities refused')
    try:
        is_same = yaml_text_read(text) == plain
    except yaml.YAMLError:
        is_same = False
    if not is_same:
        return _dump(plain, 'what the YAML utilities wrote did not read back as the value')
    return {'text': text, 'isKept': True, 'why': ''}
