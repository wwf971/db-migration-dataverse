"""Application configuration, independent of any migration project (doc/dmt_impl_config.md): the
settings a person chooses (config.yaml), and the shape the app was left in (ui-state.json)."""
from typing import List, Optional


from dmt.api.registry import api
from dmt.core.config import config_get, config_update
from dmt.core.ui_state import entry_list_describe, ui_state_get, ui_state_prune, ui_state_reset, ui_state_update


@api('config/get', 'effective application-wide settings from the data folder', is_project=False)
def api_config_get(ctx):
    return config_get()


@api('config/update', 'update application settings; restart the app to apply network trust to all sessions', is_project=False)
def api_config_update(ctx, patch: dict):
    return config_update(patch)


@api('ui-state/get', 'the shape the app was left in, of one build target: its valid entries; and every stale entry of the file (with targetIdList, a target not in it is stale too)', is_project=False)
def api_ui_state_get(ctx, target: str, targetIdList: Optional[List[str]] = None):
    return ui_state_get(target, targetIdList)


@api('ui-state/update', 'entries of the shape of a build target written (a value null removes one); each must be a valid entry of its type', is_project=False)
def api_ui_state_update(ctx, target: str, patch: dict):
    return ui_state_update(target, patch)


@api('ui-state/prune', 'every stale entry removed: one the app no longer declares, a value not of its type, and with targetIdList a target not in it', is_project=False)
def api_ui_state_prune(ctx, targetIdList: Optional[List[str]] = None):
    return ui_state_prune(targetIdList)


@api('ui-state/reset', 'everything remembered of a build target forgotten: it starts as its defaults say', is_project=False)
def api_ui_state_reset(ctx, target: str):
    return ui_state_reset(target)


@api('ui-state/entry/list', 'the valid entries of the shape: their keys, types and defaults', is_project=False)
def api_ui_state_entry_list(ctx):
    return {'entryList': entry_list_describe()}
