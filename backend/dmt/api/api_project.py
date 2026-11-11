"""The apis of a project and its doc page (doc/dmt_impl_project.md, dmt_impl_doc_page.md)."""
from __future__ import annotations

import os
from typing import Optional

from dmt.api.registry import api, api_list
from dmt.core.error import invalid
from dmt.core.graph import project_graph
from dmt.core.home import home_dir, home_project_dir, home_project_dir_new, home_project_root_list, recent_add, recent_list, recent_remove
from dmt.core.project import Project, project_init
from dmt.docpage.bridge import DocServer, doc_page_init

@api('api/list', 'every api: name, parameters', is_project=False)
def api_api_list(ctx):
    return {'apiList': api_list()}


@api('project/init', 'a new project in a folder: the project file, and its doc page through react-doc', is_project=False)
def api_project_init(ctx, dir: str = '', name: str = '', description: str = '', isDocPage: bool = True):
    """without dir, in the data folder, in a folder named after the project"""
    if not dir and not name:
        raise invalid('a new project needs a name, or a folder')
    project = project_init(os.path.abspath(os.path.expanduser(dir)) if dir else home_project_dir_new(name), name, description)
    out = {'project': project.describe()}
    if isDocPage:
        out['docPage'] = doc_page_init(project, name)
    recent_add(project.root)
    return out


@api('project/get', 'what the project is')
def api_project_get(ctx):
    return ctx.project.describe()


@api('project/update', 'the name and the description of the project')
def api_project_update(ctx, name: Optional[str] = None, description: Optional[str] = None):
    patch = {key: value for key, value in (('name', name), ('description', description)) if value is not None}
    ctx.project.update(patch)
    return ctx.project.describe()


@api('project/recent/list', 'the projects opened last', is_project=False)
def api_project_recent_list(ctx):
    out = []
    for one in recent_list():
        try:
            out.append({**Project(one['root']).describe(), 'timeOpened': one.get('time')})
        except Exception:
            continue
    return {'projectList': out}


@api('home/get', 'the data folder: where it is, the projects standing in it and those opened last, the one open last first', is_project=False)
def api_home_get(ctx):
    seen, out = set(), []
    time_by_root = {one['root']: one.get('time') for one in recent_list()}
    for root in [*time_by_root, *home_project_root_list()]:
        root = os.path.abspath(root)
        if root in seen:
            continue
        seen.add(root)
        try:
            out.append({**Project(root).describe(), 'timeOpened': time_by_root.get(root), 'isInDataDir': os.path.dirname(root) == home_project_dir()})
        except Exception:
            continue
    return {'dataDir': home_dir(), 'projectDir': home_project_dir(), 'projectList': out}


@api('home/workspace', 'the workspace the app works in when it starts, so nobody starts by choosing one: the one opened last, else the first standing in the data folder, else a new one made there', is_project=False)
def api_home_workspace(ctx):
    root_list = [one['root'] for one in recent_list()] + home_project_root_list()
    for root in root_list:
        try:
            project = Project(root)
        except Exception:
            continue
        recent_add(project.root)
        return project.describe()
    project = project_init(home_project_dir_new('workspace'), 'Workspace', '')
    try:
        doc_page_init(project, project.name)
    except Exception:
        # without react-doc here there is no doc page yet: everything else works (doc/init makes it later)
        pass
    recent_add(project.root)
    return project.describe()


@api('project/forget', 'a project taken off the list of those opened last (its folder is left as it is)', is_project=False)
def api_project_forget(ctx, dir: str):
    recent_remove(os.path.abspath(os.path.expanduser(dir)))
    return {}


@api('project/graph', 'the resources of the project as a graph: each with its path, what holds it, what it uses')
def api_project_graph(ctx):
    return project_graph(ctx.project)


@api('resource/rename', 'a resource given another name, by its path: a connection, a database, a pool, a canvas, a plan, an execution, a verification. Its id and its path stay')
def api_resource_rename(ctx, path: str, name: str):
    from dmt.core.resource_rename import resource_rename
    return resource_rename(ctx.project, path, name)


@api('project/open', 'a project opened: checked, and put first among the recent ones', is_project=False)
def api_project_open(ctx, dir: str):
    project = Project(os.path.abspath(os.path.expanduser(dir)))
    recent_add(project.root)
    return project.describe()


@api('doc/init', 'the doc page of the project, made by react-doc init page')
def api_doc_init(ctx, title: str = ''):
    return doc_page_init(ctx.project, title)


@api('doc/server/status', 'whether the react-doc server of the doc page runs, and its url')
def api_doc_server_status(ctx):
    return DocServer(ctx.project).status()


@api('doc/server/start', 'starts react-doc dev on the doc page of the project (once), answers its url')
def api_doc_server_start(ctx, port: Optional[int] = None):
    return DocServer(ctx.project).start(port=port)


@api('doc/server/stop', 'stops the react-doc server of the project')
def api_doc_server_stop(ctx):
    return DocServer(ctx.project).stop()


@api('example/create', 'a project of example data: the migration schema of the illustration made executable, two local databases with rows', is_project=False)
def api_example_create(ctx, dir: str = '', rowCount: int = 300, isWebApi: bool = False):
    """without dir, in the data folder (project/example, example-2, ...)"""
    from dmt.example.build import example_create
    if not dir:
        count = 1
        while os.path.exists(os.path.join(home_project_dir(), 'example' if count == 1 else f'example-{count}')):
            count += 1
        dir = os.path.join(home_project_dir(), 'example' if count == 1 else f'example-{count}')
    if os.path.exists(os.path.join(dir, 'dmt-project.yaml')):
        raise invalid(f'{dir} is a project already')
    out = example_create(os.path.abspath(os.path.expanduser(dir)), row_count=rowCount, is_webapi=isWebApi)
    recent_add(out['project']['root'])
    return out
