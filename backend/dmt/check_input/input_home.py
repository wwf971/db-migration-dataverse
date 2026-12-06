"""The input workspace (doc/chk_impl_input.md#the-input-workspace): where Migration check input keeps
everything it keeps, **a folder of its own, apart from every workspace of the tools that run something**.

    {input data folder}/            DMT_INPUT_DATA_DIR; else the data folder of the tool with "-input"
                                    after its name (data → data-input), so the two stand side by side
      dmt-project.yaml              a project like any other, saying what it is for (role: check-input)
      input/{kind}/{id}.yaml        the resources of the input tool, each a file of the fixed format
                                    (input_store.py, input_format.py)
      doc/, secret/, message/, …    what any workspace keeps for its base resources: the connections and
                                    databases imported to find tables by, and what was read from them

The two exchange nothing but files: a pack written here is read by the Migration check, a connection or a
database written there is read here. So no api of one reaches the other's folder: the input workspace is
opened by `check-input/workspace` alone (never as the workspace of the tools: project_role_refuse), and
the apis of the input resources refuse any other project (input_project_check).
"""
from __future__ import annotations

import os

from dmt.core.error import refused
from dmt.core.home import home_dir
from dmt.core.project import PROJECT_FILE_NAME, Project, project_init

INPUT_ROLE = 'check-input'
INPUT_DIR_SUFFIX = '-input'
INPUT_PROJECT_NAME = 'Migration check input'


def input_dir() -> str:
    """the folder of the input workspace: named by DMT_INPUT_DATA_DIR, else beside the data folder"""
    named = os.environ.get('DMT_INPUT_DATA_DIR')
    if named:
        return os.path.abspath(os.path.expanduser(named))
    return home_dir().rstrip('/\\') + INPUT_DIR_SUFFIX


def project_role_of(project: Project) -> str:
    return str(project.data.get('role') or '')


def input_project() -> Project:
    """the input workspace, made the first time it is asked for. A folder there that is a project of
    another role (or of none) is refused: nothing of another tool is ever taken for the input workspace"""
    root = input_dir()
    if os.path.isfile(os.path.join(root, PROJECT_FILE_NAME)):
        project = Project(root)
        if project_role_of(project) != INPUT_ROLE:
            raise refused(f'{root} holds a workspace that is not of Migration check input: name another folder for it (DMT_INPUT_DATA_DIR)')
        return project
    project = project_init(root, INPUT_PROJECT_NAME, 'The resources written with Migration check input: sent as packs, never read where they lie by another tool.')
    project.update({'role': INPUT_ROLE})
    return project


def input_project_check(project: Project) -> Project:
    """the project an api of the input resources was called on: the input workspace, or refused"""
    if project_role_of(project) != INPUT_ROLE:
        raise refused('the resources of Migration check input are kept in its own workspace alone (check-input/workspace answers it): a workspace of the other tools holds none, and takes them as a pack')
    return project


def project_role_refuse(project: Project) -> None:
    """a workspace of the tools that run something is never the input workspace: refused where one is opened"""
    if project_role_of(project) == INPUT_ROLE:
        raise refused('that folder is the workspace of Migration check input: it is opened by that tool alone, and gives what it holds as a pack')
