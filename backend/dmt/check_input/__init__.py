"""Migration check input (doc/chk_impl_input.md): the tool other people write the resources of a migration
check with, kept apart from the tool that runs it. Its resources are files of a format of its own, fixed
(doc/chk_impl_input_format.md: input_format.py), kept in a workspace of its own (input_home.py,
input_store.py), sent as a pack (input_pack.py) and written as Excel workbooks (input_excel.py); the
Migration check reads a pack and makes its own resources of it (dmt/check/check_input_import.py).

    input_format.py    the format: what a resource of each kind may say, checked and put in its form
    input_home.py      the input workspace: where it is, the project it is
    input_store.py     the resources of the input workspace: made, read, changed, copied, removed
    input_version.py   a plan kept in versions (the plan a person makes): its history on the general version
                       system, linear by this tool's constraints; two versions compared
    input_problem.py   what keeps a resource from being used: said, never refused
    input_pack.py      a pack: resources chosen written as one zip, read, taken into the workspace
    input_table.py     a table found by words and its columns copied in once, from a database as read
    input_excel.py     a resource as an Excel workbook
    input_graph.py     the resources of the tool as a graph of its own root
    input_example.py   what an example added to the input workspace writes there: a plan in three versions

Nothing of dmt/check is imported by the format: the format stays while the tool behind it is changed.
"""
