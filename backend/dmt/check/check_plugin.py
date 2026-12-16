"""The plugins the tool Migration check holds (doc/chk_impl.md#plugins, the mechanism: doc/dmt_core_plugin.md):
the same small tools of their own Migration check input holds, Query and Table comparison, shown under
/check/plugin, each keeping what it keeps in a folder of its own of the workspace of the tools
(plugin/check/{plugin}/). The two tools never share an instance: each works in its own workspace.

The tool holds **one instance of each** (isSingle): a person sees the plugin, never an instance. What a
plugin asks for (a database) is answered from the workspace of the tools: its databases.
"""
from __future__ import annotations

from dmt.core.project import Project
from dmt.plugins import plugin_load
from dmt.plugins.plugin_core import host_declare

HOST_ID = 'check'
PLUGIN_LIST = ['query', 'table-compare']


def main_project_check(project: Project) -> Project:
    """the project an api of a plugin of the migration check was called on: a workspace of the tools, never the
    input workspace (which holds plugins of its own, under /check-input)"""
    from dmt.check_input.input_home import project_role_refuse
    project_role_refuse(project)
    return project


plugin_load()
CHECK_PLUGIN_HOST = host_declare(HOST_ID, '/check', PLUGIN_LIST, is_single=True, project_check=main_project_check)
