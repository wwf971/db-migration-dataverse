"""The plugin Table comparison (doc/dmt_impl_plugin_table_compare.md): two tables held together row by
row: which rows are in one alone, which are in both and the same, which are in both and differ. What is
compared and how is a **comparison**, kept to run again; what a run found is a **result**, kept with the
comparison as it was, looked at row by row and handed on as an Excel workbook.

    compare_store.py   the comparisons of an instance, each a file; its results
    compare_run.py     a comparison made what the Migration check runs (its row comparison), run, and
                       the rows of the target no row of the source found
    compare_excel.py   a result as an Excel workbook
    compare_api.py     its apis: plugin/table-compare/…

**A comparison is a row comparison of the Migration check, and is run by it**: its definition is a check
action of the fixed input format (dmt/check_input/input_format.py: its two tables carried in it, the
rows of each side, how a row finds its row, the column rules), translated by the one module that
translates the format (dmt/check/check_input_import.py) and judged by the kind RowCompare of
dmt/check/check_action.py. Nothing of how a row is found or a column compared is written twice here.

A plugin of the mechanism (doc/dmt_core_plugin.md): everything it keeps lies in the folder of its
instance, and what it asks of its host is the two databases, named and tolerated when one is gone.
"""
from dmt.plugins.plugin_core import PluginDeclare, PluginItemKind, plugin_register
from dmt.plugins.table_compare.compare_store import (COMPARISON_FORMAT, compare_graph, compare_rename, compare_summary, comparison_folder, comparison_item_need, comparison_item_summary,
                                                     comparison_remove)

PLUGIN_ID = 'table-compare'

TABLE_COMPARE_PLUGIN = plugin_register(PluginDeclare(
    PLUGIN_ID, 'Table comparison', 'Compare two tables row by row: which rows are in one alone, which are the same, which differ. A comparison is kept to run again; what a run found can be kept with it and written as an Excel workbook.',
    icon='arrow-right-left', version=1, need_list=[{'type': 'database', 'what': 'the database each of the two tables is read from'}],
    graph=compare_graph, rename=compare_rename, summary=compare_summary,
    item_list=[PluginItemKind('comparison', 'Table comparison', 'Comparisons', comparison_folder, remove=comparison_remove, summary=comparison_item_summary, need=comparison_item_need,
                              label_new='New comparison', file_format=COMPARISON_FORMAT)]))

from dmt.plugins.table_compare import compare_api  # noqa: E402,F401 (registers its apis)
