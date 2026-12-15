"""The api registry (doc/dmt_impl_api.md): every capability of the tool is an api with a name
(`execution/run`), parameters and an answer { code, data, message }. The transports only carry calls:

    in-process   the cli calls api_call directly (dmt <command>, dmt call <name>)
    http         dmt serve: POST /api/{name} with the parameters as JSON; what the ui uses
    stdio        dmt stdio: one JSON call per line in, one answer per line out; for a parent process
                 or an agent that would rather not open a port

A new transport (a socket of Electron's, a message queue) is a new carrier of api_call; a new
capability is a new api, offered by every transport at once.
"""
from __future__ import annotations

import inspect
import threading
import os
import traceback
from typing import Any, Callable, Dict, List, Optional

from dmt.core.error import CODE_INVALID, CODE_NOT_FOUND, DmtError, invalid, not_found
from dmt.core.project import Project, project_find


class ApiEntry:
    def __init__(self, name: str, fn: Callable, description: str, is_project: bool):
        self.name = name
        self.fn = fn
        self.description = description
        self.is_project = is_project
        self.param_list = [p for p in inspect.signature(fn).parameters.values() if p.name != 'ctx']

    def describe(self) -> dict:
        return {'name': self.name, 'description': self.description, 'isProject': self.is_project,
                'paramList': [{'name': p.name, 'isRequired': p.default is inspect.Parameter.empty and p.kind != p.VAR_KEYWORD}
                              for p in self.param_list if p.kind != p.VAR_KEYWORD]}


API_BY_NAME: Dict[str, ApiEntry] = {}


def api(name: str, description: str = '', is_project: bool = True):
    """registers fn(ctx, **param) as the api name; is_project: it works on a project (ctx.project)"""
    def wrap(fn):
        API_BY_NAME[name] = ApiEntry(name, fn, description or (fn.__doc__ or '').strip().split('\n')[0], is_project)
        return fn
    return wrap


class ApiContext:
    """what a call runs in: the project (its folder named by the call, else the default of the transport)"""

    def __init__(self, project_root: Optional[str] = None, caller: str = ''):
        self.project_root = project_root
        self.caller = caller
        self._project: Optional[Project] = None

    @property
    def project(self) -> Project:
        if self._project is None:
            root = self.project_root or project_find()
            if not root:
                raise not_found('no project: name one (project) or call from inside its folder')
            self._project = Project(root)
        return self._project


def api_call(name: str, param: Optional[dict] = None, ctx: Optional[ApiContext] = None) -> dict:
    # every answer is { code, message, data } and nothing else at the top level, whatever the call was:
    # an api that fails to load, parameters that are no object, a project that is no path
    try:
        _load()
    except Exception as error:
        return {'code': -1, 'data': {'trace': traceback.format_exc()[-3000:]}, 'message': f'the apis did not load: {type(error).__name__}: {error}'}
    entry = API_BY_NAME.get(name)
    if not entry:
        return {'code': CODE_NOT_FOUND, 'data': None, 'message': f'no api {name}'}
    if param is not None and not isinstance(param, dict):
        return {'code': CODE_INVALID, 'data': None, 'message': f'the parameters of {name} are a JSON object'}
    param = dict(param or {})
    project_root = param.pop('project', None)
    ctx = ctx or ApiContext()
    if project_root:
        if not isinstance(project_root, str):
            return {'code': CODE_INVALID, 'data': None, 'message': 'the parameter project is the path of a folder'}
        ctx = ApiContext(os.path.abspath(os.path.expanduser(project_root)), ctx.caller)
    accepted = {p.name for p in entry.param_list}
    is_var = any(p.kind == p.VAR_KEYWORD for p in entry.param_list)
    unknown = [key for key in param if key not in accepted]
    if unknown and not is_var:
        return {'code': CODE_INVALID, 'data': None, 'message': f'{name} takes no {", ".join(unknown)}: it takes {", ".join(sorted(accepted)) or "nothing"}'}
    missing = [p.name for p in entry.param_list if p.default is inspect.Parameter.empty and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL) and p.name not in param]
    if missing:
        return {'code': CODE_INVALID, 'data': None, 'message': f'{name} needs {", ".join(missing)}'}
    # a write asks the lease of the area of the workspace of this call (dmt/core/app_instance.py)
    from dmt.core.app_instance import WRITE_ROOT
    from dmt.core.workspace_object import call_begin
    root_token = WRITE_ROOT.set(ctx.project_root or '')
    # what another process wrote before this call (the Rust backend passing it on) is seen by it
    call_begin()
    try:
        from dmt.schema.frontend_object_write import write_count
        count_before = write_count()
        data = entry.fn(ctx, **param)
        if ctx._project is not None and write_count() != count_before:
            _external_sync(ctx._project)
        return {'code': 0, 'data': data, 'message': ''}
    except DmtError as error:
        return {'code': error.code, 'data': error.data, 'message': error.message}
    except (ValueError, TypeError, KeyError) as error:
        return {'code': CODE_INVALID, 'data': None, 'message': f'{type(error).__name__}: {error}'}
    except Exception as error:
        return {'code': -1, 'data': {'trace': traceback.format_exc()[-3000:]}, 'message': f'{type(error).__name__}: {error}'}
    finally:
        WRITE_ROOT.reset(root_token)


def _external_sync(project) -> None:
    """after a call that wrote: the temp files of the files opened as External whose items changed
    (dmt/file/file_external.py). Whatever transport carried the call; never a failure of the call"""
    try:
        project.workspace.external_sync()
    except Exception:
        pass


def api_list() -> List[dict]:
    _load()
    return [entry.describe() for entry in sorted(API_BY_NAME.values(), key=lambda one: one.name)]


_is_loaded = False
_load_lock = threading.RLock()


def _load() -> None:
    """the modules of the apis, imported once. A call arriving while another thread imports them
    (the server loads them in the background as it starts) waits for the import to end: it must
    never see a registry that is only partly filled"""
    global _is_loaded
    if _is_loaded:
        return
    with _load_lock:
        if _is_loaded:
            return
        _load_now()
        _is_loaded = True


def _load_now() -> None:
    from dmt.api import api_kind  # noqa: F401
    from dmt.api import api_canvas, api_check, api_check_input, api_config, api_file, api_message, api_mig, api_pack, api_pool, api_project, api_resource, api_scope, api_sql2fetchxml, api_tutorial  # noqa: F401 (registers)
    from dmt.plugins import register
    register()
