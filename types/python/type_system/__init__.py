"""The type system (../../README.md): what a piece of data is, declared once: its format, how it is checked, its
versions and what each still reads, the types it is made of. General: it knows nothing of the program using it.

    from type_system import TypeSet
    types = TypeSet()
    types.load(folder, by='whoever declares them')
    types.check(value)                          the problems of a value, each at its place
    types.given_where_asked(given, asked)       whether, and how, one type serves where another is asked for
"""
from .type_schema import place_value_list, schema_check, schema_keyword_problem, schema_part_list
from .type_set import (DECLARE_FORMAT, HOW_AS_OLDER, HOW_NARROWED, HOW_NO, HOW_PART, HOW_SAME, HOW_UPGRADE, TypeDeclareError, TypeSet, ref_of, ref_parse)

__all__ = ['DECLARE_FORMAT', 'HOW_AS_OLDER', 'HOW_NARROWED', 'HOW_NO', 'HOW_PART', 'HOW_SAME', 'HOW_UPGRADE', 'TypeDeclareError', 'TypeSet', 'place_value_list', 'ref_of', 'ref_parse',
           'schema_check', 'schema_keyword_problem', 'schema_part_list']
