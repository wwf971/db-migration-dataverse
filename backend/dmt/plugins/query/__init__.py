"""The plugin Query (doc/dmt_impl_plugin_query.md): a database asked directly, in SQL or in FetchXML, its
rows shown; the queries kept to ask again, and what a query answered kept with the query as it was, to
look at later and to hand on as an Excel workbook.

    query_store.py   the queries of an instance, each a file; its results (what a run answered)
    query_run.py     a query made a FetchXML query (SQL: by the translation of sql2fetchxml) and run
    query_excel.py   a result as an Excel workbook
    query_api.py     its apis: plugin/query/…

A plugin of the mechanism (doc/dmt_core_plugin.md): everything it keeps lies in the folder of its
instance, and the one thing it asks of its host is a database, named and tolerated when it is gone.
"""
from dmt.plugins.plugin_core import PluginDeclare, PluginItemKind, plugin_register
from dmt.plugins.query.query_store import QUERY_FORMAT, query_folder, query_graph, query_item_need, query_item_summary, query_remove, query_rename, query_summary

PLUGIN_ID = 'query'

QUERY_PLUGIN = plugin_register(PluginDeclare(
    PLUGIN_ID, 'Query', 'Ask a database directly, in SQL or in FetchXML, and read its rows. Queries are kept to ask again; what one answered can be kept with it and written as an Excel workbook.',
    icon='search', version=1, need_list=[{'type': 'database', 'what': 'the database a query is asked of'}],
    graph=query_graph, rename=query_rename, summary=query_summary,
    item_list=[PluginItemKind('query', 'Query', 'Queries', query_folder, remove=query_remove, summary=query_item_summary, need=query_item_need, file_format=QUERY_FORMAT)]))

from dmt.plugins.query import query_api  # noqa: E402,F401 (registers its apis)
