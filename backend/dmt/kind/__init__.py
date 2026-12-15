"""Resources and plugins, the framework (doc/dmt_core_resource.md): a kind of resource declared once, the items it
holds and how each came to be, its actions and their executions kept, what is found by type, an item written as a
file or as a special export, the one api every kind answers.

    kind_declare.py    a kind declared (dmt.kind/1), the kinds and the types of this program
    kind_store.py      the files of an instance of a plugin: items, executions, records of special exports
    kind_resource.py   a resource as the framework asks it; the instance of a plugin; the code of a kind found
    kind_find.py       references held against what is there; what is found by type; an input handed over
    kind_host.py       a plugin run by the main program of another language: its host (a child process), the protocol
    core/              the kinds of the core, a file each, and their types (core/type/)

The apis: dmt/api/api_kind.py. The type system under it: types/README.md (dmt/type_package.py finds it).
"""
