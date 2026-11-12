"""Application configuration, independent of any migration project."""
from dmt.api.registry import api
from dmt.core.config import config_get, config_update


@api('config/get', 'effective application-wide settings from the data folder', is_project=False)
def api_config_get(ctx):
    return config_get()


@api('config/update', 'update application settings; restart the app to apply network trust to all sessions', is_project=False)
def api_config_update(ctx, patch: dict):
    return config_update(patch)
