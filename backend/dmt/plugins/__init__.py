"""Plugins (doc/dmt_core_plugin.md). Two things are called so here:

    a plugin of the mechanism   a template of a small tool of its own, instantiated into folders of data
                                of their own and shown by a host tool: plugin_core.py (declared),
                                plugin_instance.py (its folders), plugin_resource.py (what it asks of its
                                host), plugin_result.py (what it did, kept), plugin_graph.py, plugin_api.py.
                                Each lives in a folder of its own: query/, table_compare/
    a plugin of the framework   a kind of resource in a folder of its own beside the backend, plugins/{id}/
                                (doc/dmt_core_resource.md, dmt/kind/): Migration order planning, ER diagram
                                visualization, Option set listing. The plugins of the mechanism move onto it

The plugins of the mechanism register their apis when the api registry loads (register).
"""

_is_loaded = False


def plugin_load() -> None:
    """the plugins of the mechanism made known: each package declares itself when it is imported"""
    global _is_loaded
    if _is_loaded:
        return
    _is_loaded = True
    from dmt.plugins import query  # noqa: F401
    from dmt.plugins import table_compare  # noqa: F401


def register() -> None:
    from dmt.plugins import plugin_api  # noqa: F401
    plugin_load()
