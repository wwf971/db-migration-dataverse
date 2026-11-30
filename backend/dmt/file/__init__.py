"""Resource files (doc/dmt_impl_file.md): a resource written as a file a person keeps, sends and opens
again, as a pack of YAML (one .yaml, or a .zip of a folder of YAML files); exported, imported, or
opened as External, the file staying the truth.

    file_kind.py      what each kind of resource puts into its file (FILE_KIND), the tools taking it
    file_pack.py      a pack: built from the workspace, read from and written to a file (both containers)
    file_external.py  a file opened as External: its data folder external/{id}, the temp and back files,
                      Save, Save As, Discard, Close
    file_import.py    a pack written into the workspace: imported (a copy), or materialized for External
"""
