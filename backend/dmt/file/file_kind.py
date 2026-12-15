"""What each kind of resource puts into its file (doc/dmt_impl_file.md#what-a-file-holds), declared in
one place: FILE_KIND.

A resource is one item of the workspace object, or a few under its key ({db}.canvas.{id},
{plan}.scope.{id}). Its file holds **its main item and the parts its kind declares** (partList: the
suffixes of the keys under its own, '.table-list' one key, '.canvas.*' every key starting so), each
item at its head: never its other versions, never a secret, never run data, never what was made from
it (an execution, a frozen plan, a report: resources of their own).

    label        what a person calls it
    pathPrefix   where it stands in the path system (/database/{id}); its key is the id after it
    toolList     the tools taking it (the ids of app/frontend/src/tool.js): a tool opens a file of a
                 kind it shows, and says which tool takes any other
    partList     the parts under its key that go into its file
    draft        the part holding what a person changed and did not save yet ({ base, document }: a
                 plan's {id}.draft, of a check or of a migration). Not a part of what is saved: what is saved is the document
                 the draft holds, else the head; a file opened as External keeps it in its temp file
    container    the container a new file is written in: yaml (one file, every item inline: small
                 resources) or zip (a folder of YAML files: a resource holding readings)
    lang         the language of the main item in the workspace (json for the documents written on
                 every change)
    secretKeyList  keys never written into a file, wherever they stand in its data: a connection's
                 secrets lie in secret/{id}.yaml and are never items, and where one is read from on
                 this machine (auth.password: env:NAME, file:/path) is cut too (SECRET_KEY_LIST)
    isExternal   whether a file of it can be opened as External (else exported and imported only)
    isReadOnly   what a file of it holds is never changed here: opened, it is read, closed, written as
                 another file (Save As), never saved (a report: what an execution did)
    isRunFile    the files of its run folder (run/{folder}/{key}/) go into its file with it, as files of
                 the zip (run/...): a report holding the execution as it was (every row's outcome).
                 A pack carrying files is a zip: a YAML file carries none
    bareFormat   a file whose format starts so is read as a resource of the kind, its main item alone
                 (a report a version before wrote as JSON or YAML: dmt.check-report/1)
    heldUnder    **a kind held by another resource** (a scope of a database or of a plan): its key is
                 {holder}{heldUnder}{id}, its path the holder's and pathPart and its id, so it has no
                 pathPrefix of its own. Written as a file alone like any other, its file saying what held it
                 (heldBy); **imported into a holder a person chooses**, of holderKindList, by the function
                 its own module registers (held_import_register), never under the key it had; never
                 opened as External (it is a part of its holder there)

A new kind of resource a person makes gets its line here, its tool in toolList, and a round trip in
tests/test_file.py.
"""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.core.resource import SECRET_KEY_LIST

# the tools of the app (app/frontend/src/tool.js): those working on databases show the base resources
TOOL_MIGRATION = 'migration'
TOOL_CHECK = 'check'
TOOL_SQL2FETCHXML = 'sql2fetchxml'
# Migration check input (doc/chk_impl_input.md): it works in a workspace of its own, and takes there the
# files of the base resources it finds tables through (a connection, a pool, a database with what was read
# of it, a scope of a database). Its own resources are no kinds of this list: they are files of a format of
# their own, sent as packs (dmt/check_input/input_pack.py)
TOOL_CHECK_INPUT = 'check-input'
TOOL_LIST = [TOOL_MIGRATION, TOOL_CHECK, TOOL_CHECK_INPUT, TOOL_SQL2FETCHXML]
TOOL_LABEL = {TOOL_MIGRATION: 'Migration', TOOL_CHECK: 'Migration check', TOOL_CHECK_INPUT: 'Migration check input', TOOL_SQL2FETCHXML: 'SQL to FetchXML'}
TOOL_BASE_LIST = [TOOL_MIGRATION, TOOL_CHECK, TOOL_CHECK_INPUT]

CONTAINER_LIST = ['yaml', 'zip']
EXTENSION_BY_CONTAINER = {'yaml': '.yaml', 'zip': '.zip'}

FILE_KIND: Dict[str, dict] = {
    'connection': {'label': 'Connection', 'pathPrefix': '/connection/', 'toolList': TOOL_BASE_LIST, 'partList': [], 'container': 'yaml', 'lang': 'yaml',
                   'secretKeyList': list(SECRET_KEY_LIST), 'isExternal': True},
    'pool': {'label': 'Connection pool', 'pathPrefix': '/pool/', 'toolList': TOOL_BASE_LIST, 'partList': [], 'container': 'yaml', 'lang': 'yaml', 'isExternal': True},
    # a database with its active reading: the heads of its name lists and canvases (every table as read
    # last) and its scopes. (The migration orders a file of before carries, .table-order.*, are a plugin's
    # now: loaded as its items, dmt/kind/kind_before.py)
    'database': {'label': 'Database', 'pathPrefix': '/database/', 'toolList': TOOL_BASE_LIST,
                 'partList': ['.table-list', '.choice-list', '.canvas.*', '.scope.*'], 'container': 'zip', 'lang': 'yaml', 'isExternal': True},
    # a migration plan as a person works on it (its changes not saved folded in): its tables, its table
    # maps, its option set mappings in it; with its own scopes. What it compiles to is never written:
    # it is computed when the plan is read
    'mig-plan': {'label': 'Migration plan', 'pathPrefix': '/mig-plan/', 'toolList': [TOOL_MIGRATION], 'partList': ['.scope.*'], 'draft': '.draft',
                 'container': 'yaml', 'lang': 'json', 'isExternal': True},
    # a migration check plan as a person works on it (its changes not saved folded in), with its own scopes
    'check-plan': {'label': 'Migration check plan', 'pathPrefix': '/check/plan/', 'toolList': [TOOL_CHECK], 'partList': ['.scope.*'], 'draft': '.draft',
                   'container': 'yaml', 'lang': 'json', 'isExternal': True},
    'diagram': {'label': 'Diagram', 'pathPrefix': '/diagram/', 'toolList': [TOOL_MIGRATION], 'partList': [], 'container': 'yaml', 'lang': 'yaml', 'isExternal': True},
    # what an execution did, written as a file of its own (doc/dmt_impl_execution.md#a-report-as-a-file):
    # the report, and as the person chose, the plan as the execution froze it and the execution as it was
    # (with its run folder). Read only: it says which execution it is of, and relates to nothing
    'mig-report': {'label': 'Migration execution report', 'pathPrefix': '/mig-report/', 'toolList': [TOOL_MIGRATION], 'partList': ['.plan', '.exec'], 'container': 'zip',
                   'lang': 'json', 'isExternal': True, 'isReadOnly': True, 'isRunFile': True, 'bareFormat': 'dmt.mig-report/'},
    # a scope of a database or of a plan (doc/dmt_core_scope.md#a-scope-as-a-file): a part of what holds it,
    # written alone and imported into a holder a person chooses, a copy saying where it came from
    'scope': {'label': 'Scope', 'pathPrefix': None, 'heldUnder': '.scope.', 'pathPart': '/scope/', 'holderKindList': ['database', 'check-plan', 'mig-plan'],
              'toolList': TOOL_BASE_LIST, 'partList': [], 'container': 'yaml', 'lang': 'yaml', 'isExternal': False},
    'check-report': {'label': 'Migration check execution report', 'pathPrefix': '/check/report/', 'toolList': [TOOL_CHECK], 'partList': ['.plan', '.exec'], 'container': 'zip', 'lang': 'json',
                     'isExternal': True, 'isReadOnly': True, 'isRunFile': True, 'bareFormat': 'dmt.check-report/'},
}

# the folder of a pack (zip) holding the files of the run folder of its resource
RUN_FILE_FOLDER = 'run'

# what places a pack of a held kind into a holder: held_import(project, holder_id, pack, file_name, name) ->
# { key, kind, name, path, folder }, registered by the module of the kind (a scope: dmt/scope/scope_store.py)
HELD_IMPORT: Dict[str, Callable[..., dict]] = {}


def held_import_register(kind: str, fn: Callable[..., dict]) -> None:
    HELD_IMPORT[kind] = fn


def kind_declared(kind: str) -> dict:
    found = FILE_KIND.get(str(kind or ''))
    if not found:
        raise invalid(f'a {kind or "thing"} is not written as a file: a file holds one of {", ".join(FILE_KIND)}')
    return found


def kind_list() -> List[dict]:
    """the kinds a file may hold, as the app asks for them: [{ kind, label, pathPrefix, toolList, container, isExternal }]"""
    return [{'kind': kind, 'label': one['label'], 'pathPrefix': one['pathPrefix'], 'toolList': list(one['toolList']), 'container': one['container'],
             'isExternal': bool(one.get('isExternal')), 'isReadOnly': bool(one.get('isReadOnly')), 'isRunFile': bool(one.get('isRunFile')),
             'partList': list(one['partList']),
             **({'heldUnder': one['heldUnder'], 'pathPart': one['pathPart'], 'holderKindList': list(one['holderKindList'])} if one.get('heldUnder') else {})}
            for kind, one in FILE_KIND.items()]


def kind_of_bare(value) -> Optional[str]:
    """the kind a file holding a main item alone is of (its format starts with the kind's bareFormat), else None"""
    said = str(value.get('format') or '') if isinstance(value, dict) else ''
    return next((kind for kind, one in FILE_KIND.items() if one.get('bareFormat') and said.startswith(one['bareFormat'])), None)


def part_match(pattern: str, suffix: str) -> bool:
    if pattern.endswith('*'):
        return suffix.startswith(pattern[:-1]) and len(suffix) > len(pattern) - 1
    return suffix == pattern


def part_of(kind: str, main_key: str, key: str, is_draft_taken: bool = False) -> Optional[str]:
    """the part a key is of a resource: '' its main item, its suffix ('.scope.ab') when its kind puts it
    into its file (or its draft, when taken); None when it is no part of it"""
    if key == main_key:
        return ''
    if not key.startswith(main_key + '.'):
        return None
    suffix = key[len(main_key):]
    declared = FILE_KIND.get(kind) or {}
    if is_draft_taken and declared.get('draft') and suffix == declared['draft']:
        return suffix
    return suffix if any(part_match(pattern, suffix) for pattern in declared.get('partList') or []) else None


def draft_of(kind: str) -> str:
    return str((FILE_KIND.get(kind) or {}).get('draft') or '')


def path_of(kind: str, key: str, holder_kind: str = '') -> str:
    """the path of a resource of the app; of a held kind, given the kind of its holder"""
    declared = kind_declared(kind)
    if declared.get('heldUnder'):
        holder_key, own = held_key_split(kind, key)
        if holder_kind not in declared['holderKindList']:
            raise invalid(f'a {declared["label"].lower()} is held by one of {", ".join(declared["holderKindList"])}, not by {holder_kind or "nothing"}')
        return f'{path_of(holder_kind, holder_key)}{declared["pathPart"]}{own}'
    return f'{declared["pathPrefix"]}{key}'


def held_key_split(kind: str, key: str) -> Tuple[str, str]:
    """(the key of its holder, its own id) of a key of a held kind"""
    under = kind_declared(kind).get('heldUnder') or ''
    if not under or under not in str(key):
        raise invalid(f'{key} is no key of a {kind_declared(kind)["label"].lower()}: it is {{holder}}{under}{{id}}')
    holder_key, _, own = str(key).rpartition(under)
    return holder_key, own


def kind_of_path(path: str) -> Optional[Tuple[str, str]]:
    """(kind, key) of the resource a path of the app names, the path of its page or of what it holds
    (/database/{id}/canvas/{c}: the database); a held one standing under it (/database/{id}/scope/{s}:
    the scope {id}.scope.{s}) before its holder. None when it names no resource written as a file"""
    text = str(path or '')
    for kind, one in sorted(((kind, one) for kind, one in FILE_KIND.items() if one.get('pathPrefix')), key=lambda pair: -len(pair[1]['pathPrefix'])):
        if text.startswith(one['pathPrefix']):
            key, _, rest = text[len(one['pathPrefix']):].partition('/')
            if not key:
                continue
            for held, declared in FILE_KIND.items():
                if declared.get('heldUnder') and kind in declared['holderKindList'] and ('/' + rest).startswith(declared['pathPart']):
                    own = ('/' + rest)[len(declared['pathPart']):].split('/', 1)[0]
                    if own:
                        return held, f'{key}{declared["heldUnder"]}{own}'
            return kind, key
    return None


def tool_takes(kind: str, tool: str) -> bool:
    return tool in (FILE_KIND.get(kind) or {}).get('toolList', [])


def secret_cut(kind: str, data):
    """the data of an item with every key naming a secret cut, wherever it stands"""
    key_set = set((FILE_KIND.get(kind) or {}).get('secretKeyList') or [])
    if not key_set:
        return data

    def cut(value):
        if isinstance(value, dict):
            return {key: cut(one) for key, one in value.items() if key not in key_set}
        if isinstance(value, list):
            return [cut(one) for one in value]
        return value
    return cut(data)
