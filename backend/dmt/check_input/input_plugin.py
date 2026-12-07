"""The plugins Migration check input holds (doc/chk_impl_input.md#plugins, the mechanism:
doc/dmt_core_plugin.md): small tools of their own shown under /check-input/plugin, each keeping what it
keeps in a folder of its own of the input workspace (plugin/check-input/{plugin}/).

The tool holds **one instance of each** (isSingle): a person sees the plugin, never an instance. What a
plugin asks for (a database) is answered from the input workspace: the databases imported to find
tables by.
"""
from __future__ import annotations

from dmt.check_input.input_home import input_project_check
from dmt.plugins import plugin_load
from dmt.plugins.plugin_core import host_declare

HOST_ID = 'check-input'
PLUGIN_LIST = ['query', 'table-compare']

plugin_load()
INPUT_PLUGIN_HOST = host_declare(HOST_ID, '/check-input', PLUGIN_LIST, is_single=True, project_check=input_project_check)
