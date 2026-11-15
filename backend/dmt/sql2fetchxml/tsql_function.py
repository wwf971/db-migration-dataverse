"""The functions of T-SQL that tsql2csharp has a rule for (doc/s2f_impl_tsql2csharp.md#functions):
what the plan accepts, and what the program written from it calls (Runtime/Sql.cs has one method
per line here). A function that is not here is flagged where it stands, never guessed.

    FUNCTION    name -> (fewest values, most values, the method of Sql)      most: -1 for any number
    DATE_FUNCTION   the functions whose first value names a part of a date (DATEADD(hour, ...))
    AGGREGATE   name -> the method of Sql computing it over the rows of a group
"""
from __future__ import annotations

FUNCTION = {
    # text
    'left': (2, 2, 'Left'), 'right': (2, 2, 'Right'), 'len': (1, 1, 'Len'), 'replace': (3, 3, 'Replace'), 'upper': (1, 1, 'Upper'), 'lower': (1, 1, 'Lower'),
    'ltrim': (1, 1, 'LTrim'), 'rtrim': (1, 1, 'RTrim'), 'trim': (1, 1, 'Trim'), 'substring': (3, 3, 'Substring'), 'charindex': (2, 3, 'CharIndex'),
    'concat': (2, -1, 'Concat'), 'replicate': (2, 2, 'Replicate'), 'space': (1, 1, 'Space'), 'format': (2, 2, 'Format'), 'reverse': (1, 1, 'Reverse'),
    # empty values
    'isnull': (2, 2, 'Coalesce'), 'coalesce': (1, -1, 'Coalesce'), 'nullif': (2, 2, 'NullIf'),
    # numbers
    'abs': (1, 1, 'Abs'), 'round': (2, 2, 'Round'), 'floor': (1, 1, 'Floor'), 'ceiling': (1, 1, 'Ceiling'),
    # dates
    'getdate': (0, 0, 'GetDate'), 'sysdatetime': (0, 0, 'GetDate'), 'current_timestamp': (0, 0, 'GetDate'), 'getutcdate': (0, 0, 'GetUtcDate'), 'sysutcdatetime': (0, 0, 'GetUtcDate'),
    'year': (1, 1, 'Year'), 'month': (1, 1, 'Month'), 'day': (1, 1, 'Day'), 'eomonth': (1, 1, 'EoMonth'), 'datefromparts': (3, 3, 'DateFromParts'),
    'dateadd': (3, 3, 'DateAdd'), 'datediff': (3, 3, 'DateDiff'), 'datepart': (2, 2, 'DatePart'),
}
DATE_FUNCTION = {'dateadd', 'datediff', 'datepart'}
# the parts of a date as T-SQL names them, by the one name Sql.cs knows each by
DATE_PART = {'year': 'year', 'yy': 'year', 'yyyy': 'year', 'quarter': 'quarter', 'qq': 'quarter', 'q': 'quarter', 'month': 'month', 'mm': 'month', 'm': 'month',
             'dayofyear': 'dayofyear', 'dy': 'dayofyear', 'y': 'dayofyear', 'day': 'day', 'dd': 'day', 'd': 'day', 'week': 'week', 'wk': 'week', 'ww': 'week',
             'weekday': 'weekday', 'dw': 'weekday', 'w': 'weekday', 'hour': 'hour', 'hh': 'hour', 'minute': 'minute', 'mi': 'minute', 'n': 'minute',
             'second': 'second', 'ss': 'second', 's': 'second', 'millisecond': 'millisecond', 'ms': 'millisecond'}
# the parts that are a length of time: adding one is undone by taking it away (a month is not: its length changes)
DATE_PART_FIXED = {'week', 'day', 'hour', 'minute', 'second', 'millisecond'}
# the functions that answer the same value all through a statement, with no column in them
NOW_FUNCTION = {'getdate', 'sysdatetime', 'current_timestamp', 'getutcdate', 'sysutcdatetime'}
AGGREGATE = {'count': 'Count', 'count_big': 'Count', 'sum': 'Sum', 'avg': 'Avg', 'min': 'Min', 'max': 'Max'}

# the types CAST and CONVERT have a rule for (Sql.Cast)
TYPE_TEXT = {'char', 'varchar', 'nchar', 'nvarchar', 'text', 'ntext', 'sysname'}
TYPE_OTHER = {'int', 'bigint', 'smallint', 'tinyint', 'decimal', 'numeric', 'float', 'real', 'money', 'smallmoney', 'bit', 'date', 'datetime', 'datetime2', 'smalldatetime',
              'uniqueidentifier'}
# the styles of CONVERT a date is written by (Sql.Cast): each writes a date so that its texts sort as its dates do, in so many characters
DATE_STYLE_SORTABLE = {20: 10, 120: 10, 21: 10, 121: 10, 23: 10, 126: 10, 111: 10, 102: 10, 112: 8}
DATE_STYLE = {0, 100, 101, 103, 108, 8, 114, 14, 11, 12, *DATE_STYLE_SORTABLE}
