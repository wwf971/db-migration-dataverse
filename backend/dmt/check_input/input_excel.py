"""A resource of Migration check input as an Excel workbook (doc/chk_impl_input.md#a-resource-as-excel):
what a person hands to whoever reads tables rather than tools. Its sheets are those the design document
of the migration check shows a plan in (the doc page db-migration-doc: 基本情報, アクション, a sheet an
action, 選択肢の対応), in its words and its look, each a worksheet of its own here:

    plan         Basics · Actions · a sheet per action found · Option set mappings · a sheet per scope named
    action       its sheet (· Option set mappings, when a rule of it goes through one kept as a resource)
    scope        its sheet
    choice-map   Option set mappings, holding it alone

    workbook_bytes_of(resource, resource_find, language)   the workbook, as bytes
    workbook_file_name(resource, language)                 the name its file gets when none is given

A sheet is first said as rows (title, section, text, head, body: sheet_*), then written (sheet_write): a
heading row filled, every cell of a table edged, a value running over several rows merged down them
(UP), a cell naming another sheet a link to it; beside it, two columns to its right, the tables of the
values a cell may hold (NOTE_*), so a reader of the workbook knows what may be written. Every cell is a
text (a name starting with = is never a formula), in the font of the language (dmt/util/excel.py).

Start reading at workbook_bytes_of; the words are WORD_JA and the NOTE_* tables.
"""
from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from dmt.check_input.input_format import (CHECK_ROW_COMPARE, KIND_ACTION, KIND_CHOICE_MAP, KIND_PLAN, KIND_SCOPE, LOGIC_OP_LIST, SIDE_LIST, action_name_default, name_shown)
from dmt.core.error import invalid
from dmt.util.excel import cell_write, language_check, lines_wrap, text_width, workbook_bytes, workbook_new

EXTENSION = '.xlsx'
SHEET_NAME_MAX = 31                 # Excel's longest name of a sheet
# what a name of a sheet may not hold: Excel refuses these, and a Japanese Excel their full-width forms too
SHEET_NAME_FORBIDDEN = re.compile(r'[\\/*?:\[\]：￥／？＊［］]')
TEXT_PT = 10
TITLE_PT = 16
HEAD_FILL = 'DCE6F1'
NOTE_TITLE_FILL = 'F2F2F2'
LINK_COLOR = '0563C1'
LINE_PT = 15                        # a line of words, for a row that wraps (10pt)
WIDTH_MIN, WIDTH_CAP, WIDTH_SPAN_CAP = 6, 44, 90
NOTE_GAP_COLUMNS = 2                # between the right of a sheet's cells and the tables of values
GAP_WIDTH = 3
# the columns of an action's sheet, shared by its parts (one sheet of Excel has one set of columns): No (対象), the
# source's column and its type, the target's and its type, how they are compared, a setting and its value, a note
ACTION_COLUMN_COUNT = 9


class _Up:
    """in a row of a table: the cell above runs down into this row"""

    def __repr__(self):
        return 'UP'


UP = _Up()


def cell(words: Any, span: int = 1, align: Optional[str] = None, bold: bool = False, link: Optional[str] = None) -> dict:
    """a cell of a table: its words, the columns it takes, how it is aligned; link: the sheet it leads to"""
    return {'w': '' if words is None else str(words), 'span': span, 'align': align, 'bold': bold, 'link': link}


# ---------- the words

WORD_JA = {
    # sheets and titles
    'Basics': '基本情報', 'Actions': 'アクション', 'Option set mappings': '選択肢の対応', 'Action {number}': 'アクション{number}', 'Action {number}_{pair}': 'アクション{number}_{pair}',
    'Scope_{name}': '範囲_{name}', 'Migration check plan: basics': '検証計画：基本情報', 'Migration check plan: actions': '検証計画：アクション',
    'Migration check plan: option set mappings': '検証計画：選択肢の対応', 'Table scope: {name}': 'テーブルの範囲：{name}', 'Option set scope: {name}': '選択肢の範囲：{name}',
    'The name of the plan, its two databases, the options of its run': '計画の名前、2 つのデータベース、実行のオプション',
    'Run from the top. What an action says in full is on its sheet': '上から順に実行する。アクションごとの詳しいことは、そのシート',
    'For each mapping, the values of the source and the value of the target each is written as (a column rule of an action names it)':
        '対応表ごとに、移行元の値と、それに当たる移行先の値（アクションの列の対応から名前で使う）',
    'Action {number}: {kind} ({source} → {target})': 'アクション {number}：{kind}（{source} → {target}）',
    # heads
    'Item': '項目', 'Value': '値', 'Meaning': '説明', 'No': 'No', 'Kind': '種類', 'Source table': '移行元テーブル', 'Target table': '移行先テーブル', 'Rows found by': '行の特定方法',
    'Rows compared': '比べる行', 'Sheet': 'シート', 'Side': '対象', 'Condition (group)': '条件（グループ）', 'Column': '列', 'Type': '型', 'Condition': '条件', 'Note': '備考',
    'Source column': '移行元の列', 'Target column': '移行先の列', 'Compared': '比べ方', 'Setting': '設定', 'Setting value': '設定値', 'Mapping': '対応表',
    'Source column (option set)': '移行元の列（選択肢）', 'Target column (option set)': '移行先の列（選択肢）', 'Source value': '移行元の値', 'Target value': '移行先の値',
    'A value without a pair': '対応がない値', 'Logical name': '論理名', 'Display name': '表示名', 'Groups': 'グループ', 'Name': '名前', 'Count': '件数', 'ID': 'ID',
    # sections
    '■ The action': '■ アクションの情報', '■ The conditions of the rows compared (of the source and of the target, each)': '■ 比べる行の条件（移行元と移行先、それぞれ）',
    '■ The columns': '■ 列の対応', '■ The ids of the rows given': '■ 指定した行の ID', '■ What it names': '■ 対象', '■ Groups': '■ グループ',
    # basics
    'Name of the plan': '計画の名前', 'What tells the plan apart': '計画を見分ける名前', 'Description': '説明', 'Source': '移行元', 'Target': '移行先',
    'The database rows are read from': '移行元のデータベース', 'The database they are looked for in': '移行先のデータベース',
    'Batch size': 'バッチサイズ', 'Rows read at once': '一度に読む行数', 'Batches at once': '同時に実行するバッチ数', 'Rows a result lists': '結果の見本', 'Tries again': '再試行回数',
    'The rows of the source compared in one batch': '1 バッチで比べる移行元の行の数', 'The rows read at once inside a batch': 'バッチの中で一度に読む行の数',
    'At most so many batches compared side by side': '並行して比べるバッチの数の上限', 'The rows of each result a report lists': '結果ごとにレポートに載せる行の数',
    'How often a batch that failed is tried again': '失敗したバッチを試し直す回数', '(empty)': '（空）', 'Empty: as the tool running it decides': '空なら実行するツールの既定値',
    'Table scope ({side})': 'テーブルの範囲（{side}）', 'Option set scope ({side})': '選択肢の範囲（{side}）', 'The tables of concern: on its sheet': '対象とするテーブル（そのシート）',
    'The option sets of concern: on its sheet': '対象とする選択肢（そのシート）', '(not found)': '（見つからない）', '(not chosen)': '（未設定）', '—': '—',
    # the action
    'Row comparison': 'テーブル比較', 'Row count': '件数比較', 'The order of the actions (run from the top)': 'アクションの順番（上から順に実行する）',
    'Empty: "source table → target table"': '空なら「移行元テーブル → 移行先テーブル」', 'A table of the database of the parameter "source"': 'パラメーター「移行元」のデータベースのテーブル',
    'A table of the database of the parameter "target"': 'パラメーター「移行先」のデータベースのテーブル', 'Which rows of the source are compared (the conditions below)': '移行元のどの行を比べるか（条件は下）',
    'Every row': '全件', 'Rows given': '指定した行', 'Rows given ({count})': '指定した行（{count} 件）', 'Narrowed by conditions': '条件で絞る',
    'The same GUID': '同じ GUID', 'The same values in columns': '同じ列の値', 'The row with the GUID of the source row': '移行元の行と同じ GUID の行',
    'The row holding the same values in the columns chosen': '選んだ列の値が同じ行', '  Column of the key {number}': '　特定に使う列 {number}', '    Step {number}': '　　変換 {number}',
    'Types: {source} → {target}. ': '型：{source} → {target}。', 'The value of the source as it is': '移行元の値をそのまま', 'The value of the source through steps (the rows below)': '移行元の値を変換して（下の行）',
    'How columns are compared': '列の比べ方', 'The columns of this sheet': 'このシートの「列の対応」', 'Written column by column (below)': '列ごとに書く（下）',
    'Empty: the batch size of the plan': '空なら計画のバッチサイズ', 'Disabled': '無効にする', 'Yes': 'はい', 'No (it runs)': 'いいえ', 'Yes: passed over when the plan runs': 'はい：計画を実行するとき飛ばす',
    '(no condition: every row)': '（条件なし：すべての行）', 'condition': '条件',
    '※ The rows meeting the conditions are counted on each side, and the two counts compared': '※ 条件を満たす行の数を、両側で比べる',
    '※ A row the conditions of the source or of the target leave out is counted, not compared. A source row with no row in the target is missing, whatever the conditions':
        '※ 移行元の条件で外れた行・移行先の条件で外れた行は、比べないで数える。移行先に行がなければ、条件によらず欠落',
    '※ A row count compares no column': '※ 件数比較は列を比べない', '※ No column is compared yet': '※ 比べる列はまだない', '(none)': '（なし）',
    'The same value': '同じ値', 'Through steps': '変換して比べる', 'The same record': '同じレコード', 'Option set': '選択肢', 'Not compared (abandoned)': '比べない（廃棄）',
    'Step {number}': '変換 {number}', 'Target step {number}': '移行先の変換 {number}', 'Lookup': 'ルックアップ', 'ID and name': 'ID と名前', 'Columns of the records referred to': '参照先の列',
    'Tables referred to': '参照先のテーブル', 'Label': 'ラベル', '(a mapping of this column alone)': '（この列だけの対応）', '  Pair {number}': '　対応 {number}',
    ' and ': ' かつ ', ' or ': ' または ', 'none of ({items})': 'いずれでもない（{items}）',
    # groups, conditions
    'all of (AND)': 'すべてを満たす（AND）', 'any of (OR)': 'いずれかを満たす（OR）', 'none of (NOT)': 'いずれも満たさない（NOT）',
    'is': '等しい', 'is not': '等しくない', 'is more than': 'より大きい', 'is at least': '以上', 'is less than': 'より小さい', 'is at most': '以下', 'contains': 'を含む',
    'starts with': 'で始まる', 'ends with': 'で終わる', 'is one of': 'いずれか', 'is empty': '空', 'is not empty': '空でない', ', ': '、', 'yes': 'はい', 'no': 'いいえ',
    # steps
    'Trim spaces': '前後の空白を除く', 'Collapse spaces': '空白をまとめる', 'Lower case': '小文字に', 'Upper case': '大文字に', 'Full-width to half-width': '全角→半角',
    'Full-width to half-width (katakana too)': '全角→半角（カタカナも）', 'Half-width to full-width': '半角→全角', 'Half-width to full-width (letters and digits too)': '半角→全角（英数字も）',
    'NFKC': 'NFKC', 'Digits only': '数字だけ', 'Replace: "{pattern}" → "{to}"': '置換：「{pattern}」→「{to}」', 'Replace (regular expression): "{pattern}" → "{to}"': '置換（正規表現）：「{pattern}」→「{to}」',
    'The first {length} characters': '先頭から {length} 文字', 'Format: {template}': '書式：{template}', 'UPN (DOMAIN\\user → user@domain)': 'UPN（DOMAIN\\user → user@domain）',
    'UPN (DOMAIN\\user → user@domain): {domain}': 'UPN（DOMAIN\\user → user@domain）：{domain}', 'Round': '丸める', 'Round ({digits} decimal places)': '丸める（小数 {digits} 桁）',
    'Date only': '日付に', 'Date only (zone {zone})': '日付に（タイムゾーン {zone}）', 'As text': '文字列に', 'As a number': '数値に', 'As a whole number': '整数に',
    'Empty as nothing': '空なら値なし', 'A value when empty: {value}': '既定値：{value}', 'Always a value: {value}': '定数：{value}', 'Refuse a longer text (at most {max} characters)': '長さを確かめる（最大 {max} 文字）',
    'Refuse an empty value': '必須を確かめる',
    # a value without a pair
    'The row cannot be judged': '判定不可', 'Compared as empty': '空として比べる', 'Compared as it is': 'そのまま比べる',
    # scopes
    'Tables': 'テーブル', 'Option sets': '選択肢', 'Items': '件数', '(no pair yet)': '（対応なし）', '(no mapping)': '（対応表なし）', '(nothing named yet)': '（対象なし）',
    'Column: {column}': '列：{column}', '{name} ({logical})': '{name}（{logical}）', '{value}: {label}': '{value}：{label}', '{meaning} ({more})': '{meaning}（{more}）',
    # file names
    'Migration check plan': '検証計画', 'Check action': 'アクション', 'Scope': '範囲', 'Option set mapping': '選択肢の対応',
    # types
    'Unique identifier': '一意識別子', 'Text': 'テキスト', 'Multiline text': '複数行テキスト', 'Whole number': '整数', 'Big integer': '大きい整数', 'Decimal number': '10 進数', 'Float': '浮動小数点数',
    'Currency': '通貨', 'Yes/No': 'はい/いいえ', 'DateTime': '日時', 'Choice': '選択肢', 'Choices': '複数選択肢', 'Status': '状態', 'Status reason': 'ステータス', 'Customer': '顧客',
    'Owner': '所有者', 'Entity name': 'エンティティ名', 'Virtual': '仮想', 'Party list': 'パーティ リスト', 'Calendar rules': 'カレンダー ルール', 'Managed property': '管理プロパティ',
}
TYPE_LABEL = {'Uniqueidentifier': 'Unique identifier', 'String': 'Text', 'Memo': 'Multiline text', 'Integer': 'Whole number', 'BigInt': 'Big integer', 'Decimal': 'Decimal number', 'Double': 'Float',
              'Money': 'Currency', 'Boolean': 'Yes/No', 'DateTime': 'DateTime', 'Picklist': 'Choice', 'MultiSelectPicklist': 'Choices', 'State': 'Status', 'Status': 'Status reason', 'Lookup': 'Lookup',
              'Customer': 'Customer', 'Owner': 'Owner', 'EntityName': 'Entity name', 'Virtual': 'Virtual', 'PartyList': 'Party list', 'CalendarRules': 'Calendar rules', 'ManagedProperty': 'Managed property'}
CHECK_LABEL = {'row-compare': 'Row comparison', 'row-count': 'Row count'}
COMPARE_LABEL = {'same': 'The same value', 'pipeline': 'Through steps', 'lookup': 'The same record', 'choice': 'Option set', 'ignore': 'Not compared (abandoned)'}
GROUP_LABEL = {'and': 'all of (AND)', 'or': 'any of (OR)', 'not': 'none of (NOT)'}
FILTER_OP_LABEL = {'eq': 'is', 'ne': 'is not', 'gt': 'is more than', 'ge': 'is at least', 'lt': 'is less than', 'le': 'is at most', 'contains': 'contains', 'starts-with': 'starts with',
                   'ends-with': 'ends with', 'in': 'is one of', 'is-empty': 'is empty', 'is-not-empty': 'is not empty'}
ON_MISSING_LABEL = {'fail': 'The row cannot be judged', 'null': 'Compared as empty', 'keep': 'Compared as it is'}
OPTION_ROW_LIST = [('batchSize', 'Batch size', 'The rows of the source compared in one batch'), ('pageSize', 'Rows read at once', 'The rows read at once inside a batch'),
                   ('maxConcurrency', 'Batches at once', 'At most so many batches compared side by side'), ('sampleMax', 'Rows a result lists', 'The rows of each result a report lists'),
                   ('retryMax', 'Tries again', 'How often a batch that failed is tried again')]
FILE_WORD = {KIND_PLAN: 'Migration check plan', KIND_ACTION: 'Check action', KIND_SCOPE: 'Scope', KIND_CHOICE_MAP: 'Option set mapping'}

# The tables of the values a cell may hold, beside a sheet: (title, [(value, meaning)], the heading of its two columns).
# A value repeated on rows one after another is written once over them. In Japanese they are the notes of the design
# document (db-migration-doc script-figure/migration_check_figures.py NOTE_*), word for word
NOTE_JA = {
    'kind': ('種類', [('件数比較', '条件を満たす行の数を、両側で比べる'), ('テーブル比較', '移行元の行ごとに移行先の行を探し、'), ('テーブル比較', '列を比べる')], ('種類', '説明')),
    'identify': ('行の特定方法（テーブル比較）', [('同じ GUID', '移行元の行と同じ GUID の行（既定）'), ('同じ列の値', '選んだ列の値が同じ行'), ('同じ列の値', '変換を挟める。複数の列も')], ('行の特定方法', '説明')),
    'read': ('比べる行（テーブル比較）', [('全件', '移行元のすべての行（既定）'), ('指定した行', '行の ID を並べる'), ('指定した行', '（前の実行の結果から作れる）'),
                                 ('条件で絞る', '移行元・移行先それぞれに条件を足す'), ('条件で絞る', 'AND・OR・NOT で組み合わせる')], ('比べる行', '説明')),
    'group': ('条件（グループ）', [('すべてを満たす（AND）', '中の条件をすべて満たす行'), ('いずれかを満たす（OR）', '中の条件のどれかを満たす行'),
                             ('いずれも満たさない（NOT）', '中の条件をどれも満たさない行'), ('入れ子', 'グループの中にグループを何段でも')], ('グループ', '意味')),
    'op': ('条件', [('等しい／等しくない', 'どの型でも'), ('より大きい／以上', 'テキスト・数値・日時（型の順）'), ('より小さい／以下', 'テキスト・数値・日時（型の順）'),
                  ('を含む／で始まる／で終わる', 'テキスト'), ('いずれか', 'どの型でも（値は「、」で区切る）'), ('空／空でない', 'どの型でも')], ('条件', '使える型')),
    'compare': ('比べ方', [('同じ値', '型のとおり（空＝空、日時は時点）'), ('変換して比べる', '値を変換して比べる（移行先側も）'), ('変換して比べる', '移行元の列なし：定数と比べる'),
                        ('同じレコード', 'ルックアップ：ID か名前が同じ'), ('同じレコード', 'または参照先の列が同じ'), ('選択肢', '値かラベルが同じ'), ('選択肢', 'または対応表で変換'),
                        ('比べない（廃棄）', '比べない（理由を残す）')], ('比べ方', '説明')),
    'step': ('変換（上から順に）', [('テキスト', '前後の空白を除く／空白をまとめる'), ('テキスト', '小文字に／大文字に'), ('テキスト', '全角→半角／半角→全角／NFKC'),
                              ('テキスト', '数字だけ／置換（正規表現も）'), ('テキスト', '先頭から n 文字'), ('テキスト', 'UPN（DOMAIN\\user → user@domain）'),
                              ('値を作る', '書式（{列}：その列、{値}：この値）'), ('値を作る', '定数／既定値（値なしのとき）'), ('型', '文字列に／数値に／整数に'),
                              ('型', '日付に（タイムゾーン）／丸める'), ('そのほか', '空なら値なし'), ('確かめる', '長さ／必須'), ('確かめる', '（満たさない行は判定不可）')], ('分類', '変換')),
    'unmatched': ('対応がない値', [('判定不可', 'その行は判定できない（既定）'), ('空として比べる', '値なしとして移行先と比べる'), ('そのまま比べる', '変換しないで比べる')], ('対応がない値', '比べ方')),
}
NOTE_EN = {
    'kind': ('Kind', [('Row count', 'the rows meeting the conditions are counted on both sides'), ('Row comparison', 'for each row of the source its row of the target is found,'),
                      ('Row comparison', 'and their columns compared')], ('Kind', 'Meaning')),
    'identify': ('Rows found by (row comparison)', [('The same GUID', 'the row with the GUID of the source row (the default)'), ('The same values in columns', 'the row holding the same values in the columns chosen'),
                                                    ('The same values in columns', 'through steps where needed; several columns too')], ('Rows found by', 'Meaning')),
    'read': ('Rows compared (row comparison)', [('Every row', 'every row of the source (the default)'), ('Rows given', 'the ids of the rows, listed'), ('Rows given', '(made from the result of an execution before)'),
                                                ('Narrowed by conditions', 'conditions added on the source and on the target, each'), ('Narrowed by conditions', 'joined by AND, OR, NOT')],
             ('Rows compared', 'Meaning')),
    'group': ('Condition (group)', [('all of (AND)', 'the rows meeting every condition in it'), ('any of (OR)', 'the rows meeting one of them'), ('none of (NOT)', 'the rows meeting none of them'),
                                    ('nested', 'a group inside a group, as deep as needed')], ('Group', 'Meaning')),
    'op': ('Condition', [('is / is not', 'any type'), ('is more than / is at least', 'text, number, time (in the order of the type)'), ('is less than / is at most', 'text, number, time (in the order of the type)'),
                         ('contains / starts with / ends with', 'text'), ('is one of', 'any type (the values parted by ", ")'), ('is empty / is not empty', 'any type')], ('Condition', 'Types')),
    'compare': ('Compared', [('The same value', 'as the type means it (empty is empty, a time is a moment)'), ('Through steps', 'the value through steps (the target value too)'),
                             ('Through steps', 'no source column: held against a constant'), ('The same record', 'a lookup: the same id or name'), ('The same record', 'or the same columns of the records referred to'),
                             ('Option set', 'the same value or label'), ('Option set', 'or through a mapping'), ('Not compared (abandoned)', 'not compared (the reason kept)')], ('Compared', 'Meaning')),
    'step': ('Steps (from the top)', [('Text', 'trim spaces / collapse spaces'), ('Text', 'lower case / upper case'), ('Text', 'full-width to half-width / the reverse / NFKC'),
                                      ('Text', 'digits only / replace (a regular expression too)'), ('Text', 'the first n characters'), ('Text', 'UPN (DOMAIN\\user → user@domain)'),
                                      ('Make a value', 'format ({column}: that column, {value}: this value)'), ('Make a value', 'always a value / a value when empty'),
                                      ('Type', 'as text / as a number / as a whole number'), ('Type', 'date only (zone) / round'), ('Other', 'empty as nothing'),
                                      ('Refuse', 'a longer text / an empty value'), ('Refuse', '(a row refused cannot be judged)')], ('Group', 'Step')),
    'unmatched': ('A value without a pair', [('The row cannot be judged', 'that row cannot be judged (the default)'), ('Compared as empty', 'held against the target as nothing'),
                                             ('Compared as it is', 'compared without the mapping')], ('A value without a pair', 'Compared')),
}


def word_of_language(language: str) -> Callable[..., str]:
    """word(text, **param): the text in the language of the workbook, its {name} filled. A text is written in
    English in this module; Japanese has its wording in WORD_JA (the words of the design document)"""
    def word(text: str, **param) -> str:
        out = WORD_JA.get(text, text) if language == 'ja' else text
        for key, value in param.items():
            out = out.replace('{' + key + '}', str(value))
        return out
    return word


# ---------- small pieces

def value_text(value: Any, word: Callable[..., str]) -> str:
    """a value of a file as a cell says it: yes or no in words, a list its values in a row, nothing as nothing"""
    if value is None:
        return ''
    if isinstance(value, bool):
        return word('yes' if value else 'no')
    if isinstance(value, list):
        return word(', ').join(value_text(one, word) for one in value)
    return str(value)


def number_text(value: Any) -> str:
    return f'{value:,}' if isinstance(value, int) and not isinstance(value, bool) else str(value)


def type_text(kind: Optional[str], word: Callable[..., str]) -> str:
    """the type of a column in words; a type the tool has no word for, as Dataverse names it"""
    return word(TYPE_LABEL[kind]) if kind in TYPE_LABEL else str(kind or '')


def table_text(action: dict, side: str, word: Callable[..., str]) -> str:
    """a table of an action as a sheet names it: its display name, its logical name after it"""
    table = (action.get(side) or {}).get('table') or {}
    if not table:
        return word('(not chosen)')
    return name_logical_text(table.get('name') or '', table.get('logical') or '', word)


def name_logical_text(name: str, logical: str, word: Callable[..., str]) -> str:
    """a thing named twice as a cell says it: its display name, its logical name after it"""
    return word('{name} ({logical})', name=name, logical=logical) if name and name != logical else logical


def table_short(action: dict, side: str) -> str:
    table = (action.get(side) or {}).get('table') or {}
    return table.get('name') or table.get('logical') or ''


def column_text(action: dict, side: str, logical: Optional[str], word: Callable[..., str]) -> Tuple[str, str]:
    """a column as a sheet shows it: (display name（logical name）, its type); one its table does not
    list, its name as written and no type"""
    if not logical:
        return '', ''
    found = next((one for one in ((action.get(side) or {}).get('table') or {}).get('columnList') or [] if one['logical'] == logical), None)
    if not found:
        return logical, ''
    return name_logical_text(found.get('name') or '', logical, word), type_text(found.get('type'), word)


def step_text(step: dict, word: Callable[..., str]) -> str:
    """a step of a pipeline in words, with what it was given"""
    op = step.get('op')
    if op == 'trim':
        return word('Trim spaces')
    if op == 'collapse-space':
        return word('Collapse spaces')
    if op == 'lower':
        return word('Lower case')
    if op == 'upper':
        return word('Upper case')
    if op == 'half-width':
        return word('Full-width to half-width (katakana too)' if step.get('isKana') else 'Full-width to half-width')
    if op == 'full-width':
        return word('Half-width to full-width (letters and digits too)' if step.get('isAscii') else 'Half-width to full-width')
    if op == 'nfkc':
        return word('NFKC')
    if op == 'digits':
        return word('Digits only')
    if op == 'replace':
        return word('Replace (regular expression): "{pattern}" → "{to}"' if step.get('isRegex') else 'Replace: "{pattern}" → "{to}"', pattern=step.get('pattern', ''), to=value_text(step.get('with'), word))
    if op == 'truncate':
        return word('The first {length} characters', length=step.get('length', ''))
    if op == 'format':
        return word('Format: {template}', template=step.get('template', ''))
    if op == 'upn':
        domain = step.get('domain') or ''
        by_domain = word(', ').join(f'{key}={to}' for key, to in (step.get('domainMap') or {}).items())
        said = word(', ').join(one for one in (domain, by_domain) if one)
        return word('UPN (DOMAIN\\user → user@domain): {domain}', domain=said) if said else word('UPN (DOMAIN\\user → user@domain)')
    if op == 'round':
        return word('Round ({digits} decimal places)', digits=step['digits']) if step.get('digits') is not None else word('Round')
    if op == 'date-only':
        return word('Date only (zone {zone})', zone=step['zone']) if step.get('zone') else word('Date only')
    if op == 'string':
        return word('As text')
    if op == 'number':
        return word('As a number')
    if op == 'integer':
        return word('As a whole number')
    if op == 'null-if-empty':
        return word('Empty as nothing')
    if op == 'default':
        return word('A value when empty: {value}', value=value_text(step.get('value'), word))
    if op == 'const':
        return word('Always a value: {value}', value=value_text(step.get('value'), word))
    if op == 'check-length':
        return word('Refuse a longer text (at most {max} characters)', max=step.get('max', ''))
    if op == 'check-required':
        return word('Refuse an empty value')
    return str(op or '')


def filter_line_list(node: Optional[dict], action: dict, side: str, word: Callable[..., str]) -> List[List[str]]:
    """a filter as lines, a condition or a group a line, the items of a group under it drawn as a tree:
    [tree, column (with its logical name), its type, condition, value, note]"""
    out: List[List[str]] = []

    def walk(one: dict, branch: str, prefix: str) -> None:
        if one.get('op') in LOGIC_OP_LIST:
            out.append([branch + word(GROUP_LABEL[one['op']]), '', '', '', '', one.get('note') or ''])
            item_list = one.get('itemList') or []
            for index, child in enumerate(item_list):
                last = index == len(item_list) - 1
                walk(child, prefix + ('└ ' if last else '├ '), prefix + ('　 ' if last else '│ '))
            return
        label, kind = column_text(action, side, one.get('column'), word)
        out.append([branch + word('condition'), label, kind, word(FILTER_OP_LABEL.get(one.get('op'), str(one.get('op') or ''))), value_text(one.get('value'), word), one.get('note') or ''])
    if node:
        walk(node, '', '')
    return out


def match_text(node: Optional[dict], word: Callable[..., str], is_top: bool = True) -> str:
    """the pairs of columns of the records two lookups refer to, in words: a ＝ b and (c ＝ d or e ＝ f)"""
    if not node:
        return ''
    if node.get('op') in LOGIC_OP_LIST:
        part_list = [one for one in (match_text(item, word, False) for item in node.get('itemList') or []) if one]
        if node['op'] == 'not':
            return word('none of ({items})', items=word(', ').join(part_list)) if part_list else ''
        text = word(' and ' if node['op'] == 'and' else ' or ').join(part_list)
        return text if is_top or len(part_list) < 2 else f'（{text}）'
    source, target = node.get('source') or '?', node.get('target') or '?'
    return source if source == target else f'{source} ＝ {target}'


def option_text(value: Any, option_list: Optional[List[dict]], word: Callable[..., str]) -> str:
    """a value of an option set, its label after it when its option set gives one"""
    if value is None:
        return word('(empty)')
    label = next((one.get('label') for one in option_list or [] if one.get('value') == value), '')
    return word('{value}: {label}', value=value_text(value, word), label=label) if label else value_text(value, word)


# ---------- the names of the sheets

def sheet_name_safe(name: str, taken: Optional[List[str]] = None) -> str:
    """a name Excel takes for a sheet: none of the characters it refuses (their full-width forms neither),
    no apostrophe at its ends, at most 31 characters; one the workbook has not yet (taken: without case)"""
    text = SHEET_NAME_FORBIDDEN.sub('_', str(name or '')).strip().strip("'") or '_'
    text = text[:SHEET_NAME_MAX]
    lowered = {one.lower() for one in taken or []}
    out, count = text, 2
    while out.lower() in lowered:
        tail = f' ({count})'
        out, count = text[:SHEET_NAME_MAX - len(tail)] + tail, count + 1
    return out


def action_tab(number: int, action: dict, word: Callable[..., str]) -> str:
    """the name of the sheet of an action: アクション2_source→target, its two names cut to fit Excel's length
    (the longer one first, as the design document cuts them)"""
    source, target = SHEET_NAME_FORBIDDEN.sub('_', table_short(action, 'source')), SHEET_NAME_FORBIDDEN.sub('_', table_short(action, 'target'))
    if not source and not target:
        return word('Action {number}', number=number)
    tab = lambda: word('Action {number}_{pair}', number=number, pair=f'{source}→{target}')
    while len(tab()) > SHEET_NAME_MAX and (len(source) > 2 or len(target) > 2):
        if len(source) >= len(target):
            source = source[:-2].rstrip('…') + '…'
        else:
            target = target[:-2].rstrip('…') + '…'
    return tab()


# ---------- the sheets, as rows

def sheet_spec(name: str, column_count: int, row_list: list, note_list: Optional[list] = None, note_at: Optional[int] = None) -> dict:
    """a sheet as rows: ('title' | 'section' | 'text', words), ('head' | 'body', [cell | words | UP]), None (an
    empty row). note_list: the tables of values beside it, from the row note_at (of row_list; none: its first heading)"""
    return {'name': name, 'columnCount': column_count, 'rowList': row_list, 'noteList': list(note_list or []), 'noteAt': note_at}


def basics_sheet(plan: dict, name: str, scope_tab_of: Callable[[str], Optional[str]], resource_find, word: Callable[..., str], note_by: dict) -> dict:
    """基本情報: the name of the plan, its two databases, the options of its run, the scopes it names"""
    option = plan.get('option') or {}
    row_list: list = [('title', word('Migration check plan: basics')), ('text', word('The name of the plan, its two databases, the options of its run')), None,
                      ('head', [word('Item'), word('Value'), word('Meaning')]),
                      ('body', [word('Name of the plan'), plan.get('name') or '', word('What tells the plan apart')]),
                      ('body', [word('Description'), plan.get('description') or '', '']),
                      ('body', [word('Source'), (plan.get('source') or {}).get('name') or '', ' '.join(one for one in (word('The database rows are read from'), (plan.get('source') or {}).get('note') or '') if one)]),
                      ('body', [word('Target'), (plan.get('target') or {}).get('name') or '', ' '.join(one for one in (word('The database they are looked for in'), (plan.get('target') or {}).get('note') or '') if one)])]
    for key, label, meaning in OPTION_ROW_LIST:
        is_set = option.get(key) is not None
        row_list.append(('body', [word(label), number_text(option[key]) if is_set else word('(empty)'),
                                  word(meaning) if is_set else word('{meaning} ({more})', meaning=word(meaning), more=word('Empty: as the tool running it decides'))]))
    for side in SIDE_LIST:
        for scope_type, label, meaning in (('table', 'Table scope ({side})', 'The tables of concern: on its sheet'), ('choice', 'Option set scope ({side})', 'The option sets of concern: on its sheet')):
            ref = ((plan.get('scope') or {}).get(side) or {}).get(scope_type)
            if not ref:
                continue
            found = resource_find(KIND_SCOPE, ref['id'])
            tab = scope_tab_of(ref['id']) if found else None
            shown = (name_shown(found) or ref['id']) if found else f'{ref.get("name") or ref["id"]} {word("(not found)")}'
            row_list.append(('body', [word(label, side=word('Source' if side == 'source' else 'Target')), cell(shown, link=tab), word(meaning) if found else '']))
    row_list.append(('body', [word('Note'), plan.get('note') or '', '']))
    return sheet_spec(name, 3, row_list)


def action_list_sheet(plan: dict, name: str, action_tab_by_id: Dict[str, str], resource_find, word: Callable[..., str], note_by: dict) -> dict:
    """アクション: the actions of a plan in the order they run, each leading to its sheet"""
    row_list: list = [('title', word('Migration check plan: actions')), ('text', word('Run from the top. What an action says in full is on its sheet')), None,
                      ('head', [word('No'), word('Kind'), word('Source table'), word('Target table'), word('Rows found by'), word('Rows compared'), word('Sheet')])]
    for index, ref in enumerate(plan.get('actionList') or []):
        action = resource_find(KIND_ACTION, ref['id'])
        number = cell(str(index + 1), align='center')
        if not action or action.get('problem'):
            # an action the plan names and the workspace lacks: said in its row, with the name it had
            row_list.append(('body', [number, word('(not found)'), cell(ref.get('name') or ref['id'], span=4), '—']))
            continue
        is_compare = action.get('check') == CHECK_ROW_COMPARE
        row_list.append(('body', [number, word(CHECK_LABEL[action['check']]), table_text(action, 'source', word), table_text(action, 'target', word),
                                  identify_word(action, word) if is_compare else '—', rows_read_word(action, word) if is_compare else '—',
                                  cell(action_tab_by_id[ref['id']], link=action_tab_by_id[ref['id']])]))
    return sheet_spec(name, 7, row_list, [note_by['kind'], note_by['identify'], note_by['read']])


def identify_word(action: dict, word: Callable[..., str]) -> str:
    return word('The same values in columns' if (action.get('identify') or {}).get('by') == 'key' else 'The same GUID')


def rows_read_word(action: dict, word: Callable[..., str], is_counted: bool = False) -> str:
    """which rows of the source are compared: rows given by their ids, every row narrowed by conditions, or every row"""
    if action.get('rowSet'):
        return word('Rows given ({count})', count=number_text(len(action['rowSet'].get('idList') or []))) if is_counted else word('Rows given')
    return word('Narrowed by conditions' if action.get('filter') or action.get('targetFilter') else 'Every row')


def rule_setting_list(rule: dict, map_name_of: Callable[[dict], str], word: Callable[..., str]) -> List[Tuple[str, str]]:
    """what a rule's way of comparing was given, a line each: [(setting, its value)]"""
    compare = rule.get('compare')
    out: List[Tuple[str, str]] = []
    if compare == 'pipeline':
        out += [(word('Step {number}', number=index + 1), step_text(step, word)) for index, step in enumerate(rule.get('stepList') or [])]
        out += [(word('Target step {number}', number=index + 1), step_text(step, word)) for index, step in enumerate(rule.get('targetStepList') or [])]
    if compare == 'lookup':
        lookup = rule.get('lookup') or {}
        by = lookup.get('by') or 'id'
        out.append((word('Lookup'), word({'id': 'ID and name' if lookup.get('isNameChecked') else 'ID', 'name': 'Name', 'record': 'Columns of the records referred to'}[by])))
        if by == 'record':
            table = lookup.get('table') or {}
            if table:
                out.append((word('Tables referred to'), f'{table.get("source") or "—"} → {table.get("target") or "—"}'))
            out.append((word('Columns of the records referred to'), match_text(lookup.get('match'), word) or word('(none)')))
    if compare == 'choice':
        choice = rule.get('choice') or {}
        by = choice.get('by') or 'value'
        out.append((word('Option set'), word({'value': 'Value', 'label': 'Label', 'map': 'Mapping'}[by])))
        if by == 'map':
            ref = choice.get('map') or {}
            if ref.get('ref'):
                out.append((word('Mapping'), map_name_of(ref)))
            else:
                out.append((word('Mapping'), word('(a mapping of this column alone)')))
                out += [(word('  Pair {number}', number=index + 1), f'{value_text(pair.get("source"), word)} → {option_text(pair.get("target"), None, word)}') for index, pair in enumerate(ref.get('optionList') or [])]
                out.append((word('A value without a pair'), word(ON_MISSING_LABEL[ref.get('onMissing') or 'fail'])))
    return out or [('—', '')]


def action_sheet(action: dict, number: int, name: str, resource_find, word: Callable[..., str], note_by: dict) -> dict:
    """the sheet of one action: what it is, the conditions of the rows compared, its columns"""
    is_compare = action.get('check') == CHECK_ROW_COMPARE
    kind = word(CHECK_LABEL[action.get('check') or CHECK_ROW_COMPARE])
    source, target = table_text(action, 'source', word), table_text(action, 'target', word)
    row_list: list = [('title', word('Action {number}: {kind} ({source} → {target})', number=number, kind=kind, source=source, target=target)), None, ('section', word('■ The action')),
                      ('head', [cell(word('Item'), 2), cell(word('Value'), 4), cell(word('Meaning'), 3)])]
    info: List[Tuple[str, str, str]] = [
        (word('No'), str(number), word('The order of the actions (run from the top)')), (word('Kind'), kind, ''),
        (word('Name'), action.get('name') or word('(empty)'), word('Empty: "source table → target table"')), (word('Description'), action.get('description') or '', ''),
        (word('Source table'), source, word('A table of the database of the parameter "source"')), (word('Target table'), target, word('A table of the database of the parameter "target"'))]
    if is_compare:
        identify = action.get('identify') or {}
        is_key = identify.get('by') == 'key'
        info += [(word('Rows compared'), rows_read_word(action, word, True), word('Which rows of the source are compared (the conditions below)')),
                 (word('Rows found by'), identify_word(action, word), word('The row holding the same values in the columns chosen' if is_key else 'The row with the GUID of the source row'))]
        for index, key in enumerate(identify.get('columnList') or [] if is_key else []):
            step_list = key.get('stepList') or []
            (source_label, source_kind), (target_label, target_kind) = column_text(action, 'source', key.get('source'), word), column_text(action, 'target', key.get('target'), word)
            info.append((word('  Column of the key {number}', number=index + 1), f'{source_label} → {target_label}',
                         word('Types: {source} → {target}. ', source=source_kind or '—', target=target_kind or '—')
                         + word('The value of the source through steps (the rows below)' if step_list else 'The value of the source as it is')))
            info += [(word('    Step {number}', number=step_index + 1), step_text(step, word), '') for step_index, step in enumerate(step_list)]
        info.append((word('How columns are compared'), word('The columns of this sheet'), word('Written column by column (below)')))
        info.append((word('Batch size'), number_text(action['batchSize']) if action.get('batchSize') else word('(empty)'), word('Empty: the batch size of the plan')))
    info += [(word('Disabled'), word('Yes' if action.get('isDisabled') else 'No (it runs)'), word('Yes: passed over when the plan runs')), (word('Note'), action.get('note') or '', '')]
    row_list += [('body', [cell(item, 2), cell(value, 4), cell(meaning, 3)]) for item, value, meaning in info]
    # the rows given by their ids, when the action reads a set: every one, so the sheet says the action whole
    id_list = (action.get('rowSet') or {}).get('idList') or []
    if id_list:
        row_list += [None, ('section', word('■ The ids of the rows given')), ('head', [word('No'), cell(word('ID'), 8)])]
        row_list += [('body', [cell(str(index + 1), align='center'), cell(one, 8)]) for index, one in enumerate(id_list)]
    row_list += [None, ('section', word('■ The conditions of the rows compared (of the source and of the target, each)'))]
    note_at = len(row_list)
    row_list.append(('head', [word('Side'), cell(word('Condition (group)'), 2), word('Column'), word('Type'), word('Condition'), cell(word('Value'), 2), word('Note')]))
    for side_word, side, node in ((word('Source'), 'source', action.get('filter')), (word('Target'), 'target', action.get('targetFilter'))):
        line_list = filter_line_list(node, action, side, word) or [[word('(no condition: every row)'), '', '', '', '', '']]
        for index, (tree, column, column_kind, op, value, note) in enumerate(line_list):
            row_list.append(('body', [side_word if index == 0 else UP, cell(tree, 2), column, column_kind, op, cell(value, 2), note]))
    row_list.append(('text', word('※ A row the conditions of the source or of the target leave out is counted, not compared. A source row with no row in the target is missing, whatever the conditions'
                                  if is_compare else '※ The rows meeting the conditions are counted on each side, and the two counts compared')))
    row_list += [None, ('section', word('■ The columns'))]
    rule_list = action.get('columnList') or [] if is_compare else []
    if not is_compare:
        row_list.append(('text', word('※ A row count compares no column')))
    elif not rule_list:
        row_list.append(('text', word('※ No column is compared yet')))

    def map_name_of(ref: dict) -> str:
        found = resource_find(KIND_CHOICE_MAP, ref['ref'])
        return (name_shown(found) or ref['ref']) if found else f'{ref.get("name") or ref["ref"]} {word("(not found)")}'
    if rule_list:
        row_list.append(('head', [word('No'), word('Source column'), word('Type'), word('Target column'), word('Type'), word('Compared'), word('Setting'), word('Setting value'), word('Note')]))
        for index, rule in enumerate(rule_list):
            source_label, source_kind = column_text(action, 'source', rule.get('source'), word) if rule.get('source') else (word('(none)'), '')
            target_label, target_kind = column_text(action, 'target', rule.get('target'), word) if rule.get('target') else ('—', '')
            note = ' / '.join(one for one in (rule.get('reason'), rule.get('note')) if one)
            # a rule of several settings takes a row each: what is of the rule as a whole runs down them
            for at, (setting, value) in enumerate(rule_setting_list(rule, map_name_of, word)):
                first = [cell(str(index + 1), align='center'), source_label, source_kind, target_label, target_kind, word(COMPARE_LABEL[rule.get('compare') or 'same'])]
                row_list.append(('body', [*(first if at == 0 else [UP] * 6), setting, value, note if at == 0 else UP]))
    note_list = [note_by['group'], note_by['op']] + ([note_by['compare'], note_by['step']] if is_compare else [])
    return sheet_spec(name, ACTION_COLUMN_COUNT, row_list, note_list, note_at)


def choice_side_text(said: dict, word: Callable[..., str]) -> str:
    """a side of a mapping as its cell names it: its option set (display name（name）), and the column it is of when said"""
    name, display = said.get('choice') or '', said.get('displayName') or ''
    text = name_logical_text(display, name, word)
    column = '.'.join(one for one in (said.get('table'), said.get('column')) if one)
    return '\n'.join(one for one in (text, word('Column: {column}', column=column) if column else '') if one)


def choice_map_sheet(entry_list: List[Tuple[dict, Optional[dict]]], name: str, is_plan: bool, word: Callable[..., str], note_by: dict) -> dict:
    """選択肢の対応: for each mapping, the values of the source and what each is written as. entry_list:
    [(the reference { ref, name }, the mapping found or None)]"""
    row_list: list = [('title', word('Migration check plan: option set mappings' if is_plan else 'Option set mappings')),
                      ('text', word('For each mapping, the values of the source and the value of the target each is written as (a column rule of an action names it)')), None,
                      ('head', [word('No'), word('Mapping'), word('Source column (option set)'), word('Target column (option set)'), word('Source value'), word('Target value'), word('A value without a pair')])]
    if not entry_list:
        row_list.append(('text', word('(no mapping)')))
    for index, (ref, mapping) in enumerate(entry_list):
        number = cell(str(index + 1), align='center')
        if not mapping or mapping.get('problem'):
            row_list.append(('body', [number, f'{ref.get("name") or ref["ref"]} {word("(not found)")}', '—', '—', '—', '—', '—']))
            continue
        source, target = mapping.get('source') or {}, mapping.get('target') or {}
        pair_list = mapping.get('optionList') or []
        head = [number, name_shown(mapping) or mapping['id'], choice_side_text(source, word), choice_side_text(target, word)]
        missing = word(ON_MISSING_LABEL[mapping.get('onMissing') or 'fail'])
        if not pair_list:
            row_list.append(('body', [*head, cell(word('(no pair yet)'), 2), missing]))
        for at, pair in enumerate(pair_list):
            row_list.append(('body', [*(head if at == 0 else [UP] * 4), option_text(pair.get('source'), source.get('optionList'), word) if pair.get('source') is not None else word('(empty)'),
                                      option_text(pair.get('target'), target.get('optionList'), word), missing if at == 0 else UP]))
    return sheet_spec(name, 7, row_list, [note_by['unmatched']])


def scope_sheet(scope: dict, name: str, word: Callable[..., str]) -> dict:
    """a scope: what it is a set of, what it names (logical name, display name, the groups each is in), its groups"""
    is_table = scope.get('type') != 'choice'
    group_name = {one['id']: one['name'] for one in scope.get('groupList') or []}
    item_list = scope.get('itemList') or []
    row_list: list = [('title', word('Table scope: {name}' if is_table else 'Option set scope: {name}', name=name_shown(scope) or scope['id'])), None,
                      ('head', [cell(word('Item'), 2), cell(word('Value'), 2)]),
                      ('body', [cell(word('Name'), 2), cell(scope.get('name') or '', 2)]), ('body', [cell(word('Kind'), 2), cell(word('Tables' if is_table else 'Option sets'), 2)]),
                      ('body', [cell(word('Description'), 2), cell(scope.get('description') or '', 2)]), ('body', [cell(word('Items'), 2), cell(number_text(len(item_list)), 2)]),
                      ('body', [cell(word('Note'), 2), cell(scope.get('note') or '', 2)]),
                      None, ('section', word('■ What it names')), ('head', [word('No'), word('Logical name'), word('Display name'), word('Groups')])]
    if not item_list:
        row_list.append(('text', word('(nothing named yet)')))
    row_list += [('body', [cell(str(index + 1), align='center'), one.get('logical') or '', one.get('name') or '', word(', ').join(group_name.get(gid, gid) for gid in one.get('groupList') or [])])
                 for index, one in enumerate(item_list)]
    if scope.get('groupList'):
        row_list += [None, ('section', word('■ Groups')), ('head', [word('No'), word('Name'), word('Description'), word('Count')])]
        row_list += [('body', [cell(str(index + 1), align='center'), one['name'], one.get('description') or '', number_text(sum(1 for item in item_list if one['id'] in (item.get('groupList') or [])))])
                     for index, one in enumerate(scope['groupList'])]
    return sheet_spec(name, 4, row_list)


# ---------- a sheet written

def cell_place_list(spec: dict) -> List[dict]:
    """the cells of the tables of a sheet, each where it stands: { w, span, align, bold, link, row (of
    rowList), col (from 0), down (the rows it takes: the rows under it saying UP), kind }"""
    placed: List[dict] = []
    at: Dict[Tuple[int, int], dict] = {}
    for r, row in enumerate(spec['rowList']):
        if not row or row[0] not in ('head', 'body'):
            continue
        kind, cell_list = row
        col = 0
        for value in cell_list:
            if value is UP:
                above = at.get((r - 1, col))
                if above is None:
                    raise ValueError(f'row {r} of the sheet {spec["name"]} runs a cell down from nothing')
                above['down'] += 1
                at[(r, col)] = above
                col += above['span']
                continue
            one = dict(value) if isinstance(value, dict) else cell(value)
            one.update(row=r, col=col, down=1, kind=kind)
            placed.append(one)
            at[(r, col)] = one
            col += one['span']
        if col > spec['columnCount']:
            raise ValueError(f'row {r} of the sheet {spec["name"]} takes {col} columns of {spec["columnCount"]}')
    return placed


def note_group_list(item_list: List[Tuple[str, str]]) -> List[Tuple[int, int, str]]:
    """the rows of the first column of a table of values, a value written once over the rows repeating it: [(first row, rows, value)]"""
    out: List[Tuple[int, int, str]] = []
    for index, (value, _meaning) in enumerate(item_list):
        if out and (not value or value == out[-1][2]):
            out[-1] = (out[-1][0], out[-1][1] + 1, out[-1][2])
        else:
            out.append((index, 1, value))
    return out


def _edged(sheet, row_from: int, column_from: int, row_to: int, column_to: int) -> None:
    """every cell of a range edged: a merged cell draws its edge from each cell it covers"""
    from openpyxl.styles import Border, Side
    thin = Side(style='thin', color='000000')
    for row in range(row_from, row_to + 1):
        for column in range(column_from, column_to + 1):
            sheet.cell(row, column).border = Border(left=thin, right=thin, top=thin, bottom=thin)


def _table_cell(sheet, row: int, column: int, words: str, row_to: Optional[int] = None, column_to: Optional[int] = None, is_head: bool = False, fill: Optional[str] = None,
                align: Optional[str] = None, bold: bool = False, link: Optional[str] = None):
    """a cell of a table: its words as text, edged, merged over the rows and columns it takes"""
    from openpyxl.styles import Alignment, Font
    row_to, column_to = row_to or row, column_to or column
    written = cell_write(sheet, row, column, words, bold=bold or is_head, fill=fill, size=TEXT_PT)
    written.alignment = Alignment(horizontal='center' if is_head else align, vertical='center' if is_head or (row_to == row and '\n' not in words) else 'top', wrap_text=True)
    _edged(sheet, row, column, row_to, column_to)
    if row_to > row or column_to > column:
        sheet.merge_cells(start_row=row, start_column=column, end_row=row_to, end_column=column_to)
    if link:
        # a cell leading to a sheet of the workbook: a link to its first cell, looking like one
        from openpyxl.worksheet.hyperlink import Hyperlink
        written.hyperlink = Hyperlink(ref=written.coordinate, location="'" + link.replace("'", "''") + "'!A1", display=words)
        written.font = Font(name=written.font.name, size=TEXT_PT, bold=written.font.bold, color=LINK_COLOR, underline='single')
    return written


def sheet_write(sheet, spec: dict) -> None:
    """A sheet said as rows, written into a worksheet: its title large, its sections bold, its tables edged
    with their headings filled, the tables of values beside it; each column as wide as what it holds (a
    cell over several columns widening the last of them), a row whose words wrap as high as its lines"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    count = spec['columnCount']
    placed = cell_place_list(spec)
    # ----- the widths: a column as wide as its longest cell of one column, then the cells over several
    width = [WIDTH_MIN] * count
    # room for its longest line and a little more, in whole characters: what lines_wrap then takes as not wrapping
    need = lambda words, bold=False: math.ceil(max((text_width(line) for line in words.split('\n')), default=0) * (1.08 if bold else 1)) + 4
    for one in placed:
        if one['span'] == 1:
            width[one['col']] = max(width[one['col']], min(WIDTH_CAP, need(one['w'], one['bold'] or one['kind'] == 'head')))
    for one in placed:
        if one['span'] > 1:
            have = sum(width[one['col']:one['col'] + one['span']])
            lack = min(WIDTH_SPAN_CAP, need(one['w'], one['bold'] or one['kind'] == 'head')) - have
            if lack > 0:
                width[one['col'] + one['span'] - 1] += lack
    note_list = spec['noteList']
    note_column = count + NOTE_GAP_COLUMNS + 1
    note_width = [WIDTH_MIN, WIDTH_MIN]
    for title, item_list, head in note_list:
        note_width[0] = max(note_width[0], need(head[0], True), *(need(value) for value, _ in item_list))
        note_width[1] = max(note_width[1], need(head[1], True), need(title, True) - note_width[0], *(need(meaning) for _, meaning in item_list))
    for index, one in enumerate(width):
        sheet.column_dimensions[get_column_letter(index + 1)].width = math.ceil(one)
    if note_list:
        for index in range(NOTE_GAP_COLUMNS):
            sheet.column_dimensions[get_column_letter(count + 1 + index)].width = GAP_WIDTH
        for index, one in enumerate(note_width):
            sheet.column_dimensions[get_column_letter(note_column + index)].width = math.ceil(one)
    # ----- the rows
    line_count: Dict[int, int] = {}
    total = sum(width)
    for r, row in enumerate(spec['rowList']):
        if not row:
            continue
        kind, said = row
        excel_row = r + 1
        if kind == 'title':
            written = cell_write(sheet, excel_row, 1, said, bold=True, wrap=False, size=TITLE_PT)
            written.alignment = Alignment(vertical='center', wrap_text=False)
            sheet.row_dimensions[excel_row].height = TITLE_PT * 1.6
        elif kind == 'section':
            cell_write(sheet, excel_row, 1, said, bold=True, wrap=False, size=TEXT_PT).alignment = Alignment(vertical='center', wrap_text=False)
        elif kind == 'text':
            # words running on: over the columns of the sheet, wrapping at its right (never under the tables beside it)
            written = cell_write(sheet, excel_row, 1, said, size=TEXT_PT)
            written.alignment = Alignment(vertical='top', wrap_text=True)
            if count > 1:
                sheet.merge_cells(start_row=excel_row, start_column=1, end_row=excel_row, end_column=count)
            line_count[r] = len(lines_wrap(said, int(total)))
    for one in placed:
        row, column = one['row'] + 1, one['col'] + 1
        _table_cell(sheet, row, column, one['w'], row + one['down'] - 1, column + one['span'] - 1, is_head=one['kind'] == 'head', fill=HEAD_FILL if one['kind'] == 'head' else None,
                    align=one['align'], bold=one['bold'], link=one['link'])
        # the lines its words take in the columns it has, shared by the rows it runs down
        lines = len(lines_wrap(one['w'], max(4, int(sum(width[one['col']:one['col'] + one['span']])))))
        per_row = -(-lines // one['down'])
        for r in range(one['row'], one['row'] + one['down']):
            line_count[r] = max(line_count.get(r, 1), per_row)
    # ----- the tables of values beside it: its title a row across it, its heading, a row a value
    note_row = (spec['noteAt'] if spec['noteAt'] is not None else next((r for r, row in enumerate(spec['rowList']) if row and row[0] == 'head'), 0)) + 1
    for title, item_list, head in note_list:
        _table_cell(sheet, note_row, note_column, title, column_to=note_column + 1, fill=NOTE_TITLE_FILL, bold=True)
        _table_cell(sheet, note_row + 1, note_column, head[0], is_head=True, fill=HEAD_FILL)
        _table_cell(sheet, note_row + 1, note_column + 1, head[1], is_head=True, fill=HEAD_FILL)
        for first, rows, value in note_group_list(item_list):
            _table_cell(sheet, note_row + 2 + first, note_column, value, row_to=note_row + 2 + first + rows - 1)
        for index, (_value, meaning) in enumerate(item_list):
            _table_cell(sheet, note_row + 2 + index, note_column + 1, meaning)
        note_row += 2 + len(item_list) + 1
    # a row whose words wrap is as high as its lines: Excel fits no row to a merged cell by itself
    for r, lines in line_count.items():
        if lines > 1:
            sheet.row_dimensions[r + 1].height = lines * LINE_PT
    sheet.sheet_view.showGridLines = False


# ---------- the workbook

def mapping_entry_list(action_list: List[dict], resource_find) -> List[Tuple[dict, Optional[dict]]]:
    """the option set mappings the rules of these actions go through (kept as resources: named by ref), each
    once, in the order they are met: [(the reference, the mapping found or None)]"""
    seen: Dict[str, Tuple[dict, Optional[dict]]] = {}
    for action in action_list:
        for rule in action.get('columnList') or []:
            ref = (rule.get('choice') or {}).get('map') or {}
            if ref.get('ref') and ref['ref'] not in seen:
                seen[ref['ref']] = (ref, resource_find(KIND_CHOICE_MAP, ref['ref']))
    return list(seen.values())


def sheet_spec_list(resource: dict, resource_find, language: str = 'ja') -> List[dict]:
    """the sheets of the workbook of a resource, as rows, in their order"""
    word = word_of_language(language)
    note_by = NOTE_JA if language == 'ja' else NOTE_EN
    kind = resource.get('kind')
    taken: List[str] = []

    def tab(name: str) -> str:
        out = sheet_name_safe(name, taken)
        taken.append(out)
        return out
    if kind == KIND_PLAN:
        basics_tab, list_tab = tab(word('Basics')), tab(word('Actions'))
        found_list = [(index + 1, action) for index, action in ((index, resource_find(KIND_ACTION, ref['id'])) for index, ref in enumerate(resource.get('actionList') or []))
                      if action and not action.get('problem')]
        action_tab_by_id = {action['id']: tab(action_tab(number, action, word)) for number, action in found_list}
        mapping_tab = tab(word('Option set mappings'))
        scope_by_id: Dict[str, dict] = {}
        for side in SIDE_LIST:
            for ref in ((resource.get('scope') or {}).get(side) or {}).values():
                found = resource_find(KIND_SCOPE, ref['id'])
                if found and not found.get('problem') and ref['id'] not in scope_by_id:
                    scope_by_id[ref['id']] = found
        scope_tab_by_id = {rid: tab(word('Scope_{name}', name=name_shown(scope) or rid)) for rid, scope in scope_by_id.items()}
        out = [basics_sheet(resource, basics_tab, scope_tab_by_id.get, resource_find, word, note_by), action_list_sheet(resource, list_tab, action_tab_by_id, resource_find, word, note_by)]
        out += [action_sheet(action, number, action_tab_by_id[action['id']], resource_find, word, note_by) for number, action in found_list]
        out.append(choice_map_sheet(mapping_entry_list([action for _, action in found_list], resource_find), mapping_tab, True, word, note_by))
        out += [scope_sheet(scope, scope_tab_by_id[rid], word) for rid, scope in scope_by_id.items()]
        return out
    if kind == KIND_ACTION:
        out = [action_sheet(resource, 1, tab(action_tab(1, resource, word)), resource_find, word, note_by)]
        entry_list = mapping_entry_list([resource], resource_find)
        if entry_list:
            out.append(choice_map_sheet(entry_list, tab(word('Option set mappings')), False, word, note_by))
        return out
    if kind == KIND_SCOPE:
        return [scope_sheet(resource, tab(word('Scope_{name}', name=name_shown(resource) or resource['id'])), word)]
    if kind == KIND_CHOICE_MAP:
        return [choice_map_sheet([({'ref': resource['id'], 'name': resource.get('name') or ''}, resource)], tab(word('Option set mappings')), False, word, note_by)]
    raise invalid(f'a {kind} is not written as an Excel workbook')


def workbook_bytes_of(resource: dict, resource_find, language: str = 'ja') -> bytes:
    """the workbook of a resource, as bytes. resource_find(kind, id): another resource of the workspace, or
    None (what a plan names and is not found is said in its row)"""
    language = language_check(language)
    if resource.get('problem'):
        raise invalid(f'{resource["problem"]}: it is not written as a workbook')
    word = word_of_language(language)
    book = workbook_new(f'{word(FILE_WORD.get(resource.get("kind"), "Resource"))}: {name_shown(resource) or resource.get("id")} (Migration check input, {resource.get("format")})', language)
    spec_list = sheet_spec_list(resource, resource_find, language)
    for index, spec in enumerate(spec_list):
        sheet = book.active if index == 0 else book.create_sheet()
        sheet.title = spec['name']
        sheet_write(sheet, spec)
    return workbook_bytes(book)


def workbook_file_name(resource: dict, language: str = 'ja') -> str:
    """the name the file of a workbook gets when none is given: what the resource is, and its name (検証計画_{name}.xlsx)"""
    word = word_of_language(language_check(language))
    name = name_shown(resource) or (action_name_default(resource) if resource.get('kind') == KIND_ACTION else '') or str(resource.get('id') or '')
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', '-', f'{word(FILE_WORD.get(resource.get("kind"), "Resource"))}_{name}').strip(' .-')
    return f'{text[:120].rstrip(" .")}{EXTENSION}'
