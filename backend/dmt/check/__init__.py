"""The tool Migration check (doc/chk_impl.md): whether the rows of a source table are in a target table, and
the same. Apart from the pipeline of a migration (schema, plan, execution), and standing on the same
databases, connections and readings.

    check_action.py   the actions, each a function of its parameters answering a receipt
    check_rule.py     how a row is found in the target, how each column is judged the same
    check_plan.py     the check plan: parameters, actions, its own option set maps; resolving it
    check_exec.py     the check execution: a frozen plan run, its batches, its report
    check_graph.py    its resources as a graph of the root /check
"""
