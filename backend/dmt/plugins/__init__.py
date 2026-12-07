"""Plugins (doc/dmt_core_plugin.md). Two things are called so here:

    a plugin of the mechanism   a template of a small tool of its own, instantiated into folders of data
                                of their own and shown by a host tool: plugin_core.py (declared),
                                plugin_instance.py (its folders), plugin_resource.py (what it asks of its
                                host), plugin_result.py (what it did, kept), plugin_graph.py, plugin_api.py.
                                Each lives in a folder of its own: query/, table_compare/
    a slot action               the earlier, lighter thing: an action added to a menu of a page, keeping
                                nothing (option_set_excel.py, er_diagram_html.py, mig_table_order_excel.py)

Both register their apis, message actions and scans when the api registry loads (register).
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
    from dmt.plugins import option_set_excel  # noqa: F401
    from dmt.plugins import er_diagram_html  # noqa: F401
    from dmt.plugins import mig_table_order_excel  # noqa: F401
    from dmt.plugins import plugin_api  # noqa: F401
    plugin_load()
