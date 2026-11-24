"""Suggestions (doc/dmt_impl_suggest.md): what the tool tells from names and types, proposed and never
decided. Each is a function of tables in the neutral form (dmt/schema/snapshot_format.py) with nothing
of a migration or of a check in it, declared once in SUGGEST_LIST so a tool lists what it can ask for:

    table-match     the tables of a target a source table most likely corresponds to
    column-match    the columns of two tables matched one to one
    column-rank     the columns of a target table a source column most likely corresponds to
    choice-derive   the option sets the columns of some tables use

Whoever uses one (the check plan, the scopes, a form of the app) gives it its tables and takes its
answer; the apis are suggest/* (dmt/api/api_scope.py).
"""
from __future__ import annotations

from dmt.suggest.suggest_choice import CHOICE_KIND_DEFAULT, CHOICE_KIND_LIST, choice_kind_check, choice_list_of_tables
from dmt.suggest.suggest_column import EXCLUDE_DEFAULT, MATCH_SCORE_MIN, column_match, column_rank, column_score, exclude_match
from dmt.suggest.suggest_name import NameIndex, name_core, name_entry_match, name_norm, name_prefix, name_score
from dmt.suggest.suggest_table import PAIR_SCORE_MIN, table_pair, table_rank, table_score

# what each suggestion is, for whoever lists them (suggest/list); option: what a caller may say, with its default
SUGGEST_LIST = [
    {'id': 'table-match', 'label': 'Corresponding table', 'api': 'suggest/table/match',
     'description': 'Given a source table, the tables of the target it most likely corresponds to: by their names (logical, without the prefix of the publisher, display), the names and types of their columns, and how many columns each has.',
     'optionList': [{'key': 'scoreMin', 'type': 'number', 'default': PAIR_SCORE_MIN, 'label': 'Least likeliness of a pair proposed'}]},
    {'id': 'column-match', 'label': 'Matching columns', 'api': 'suggest/column/match',
     'description': 'Given a pair of tables, their columns matched one to one by their names and types; some columns are left out.',
     'optionList': [{'key': 'excludeList', 'type': 'string-list', 'default': list(EXCLUDE_DEFAULT), 'label': 'Columns left out', 'config': 'check.columnMatchExcludeList'},
                    {'key': 'scoreMin', 'type': 'number', 'default': MATCH_SCORE_MIN, 'label': 'Least likeliness of a pair proposed'}]},
    {'id': 'column-rank', 'label': 'Corresponding column', 'api': 'suggest/column/rank',
     'description': 'Given a column of a source table, the columns of a target table it most likely corresponds to.',
     'optionList': []},
    {'id': 'choice-derive', 'label': 'Option sets of tables', 'api': 'scope/derive',
     'description': 'The option sets the columns of some tables use: the local ones, the global ones, or both. What an option set scope is derived from a table scope by.',
     'optionList': [{'key': 'kind', 'type': 'enum', 'valueList': list(CHOICE_KIND_LIST), 'default': CHOICE_KIND_DEFAULT, 'label': 'Which option sets'}]},
]

__all__ = ['CHOICE_KIND_DEFAULT', 'CHOICE_KIND_LIST', 'EXCLUDE_DEFAULT', 'MATCH_SCORE_MIN', 'NameIndex', 'PAIR_SCORE_MIN', 'SUGGEST_LIST', 'choice_kind_check',
           'choice_list_of_tables', 'column_match', 'column_rank', 'column_score', 'exclude_match', 'name_core', 'name_entry_match', 'name_norm', 'name_prefix',
           'name_score', 'table_pair', 'table_rank', 'table_score']
