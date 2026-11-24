"""Scopes (doc/dmt_core_scope.md): sets of tables and sets of option sets, kept under the resource
that holds them, and what a tool takes to be of concern through them.

    scope_match.py   the items of a scope held against the names of a reading
    scope_store.py   the scopes of a holder (a database, a check plan): made, changed, imported, derived
    scope_set.py     a reading narrowed by scopes: the tables and option sets of concern
"""
from __future__ import annotations

from dmt.scope.scope_match import SCOPE_TYPE_LIST, EntryIndex, entry_of, item_list_check, item_of_entry, scope_match, scope_type_check
from dmt.scope.scope_set import reading_scoped, scope_ref_check
from dmt.scope.scope_store import KIND_SCOPE, ScopeStore, holder_of, holder_register, key_scope, scope_path

__all__ = ['KIND_SCOPE', 'SCOPE_TYPE_LIST', 'EntryIndex', 'ScopeStore', 'entry_of', 'holder_of', 'holder_register', 'item_list_check', 'item_of_entry', 'key_scope',
           'reading_scoped', 'scope_match', 'scope_path', 'scope_ref_check', 'scope_type_check']
