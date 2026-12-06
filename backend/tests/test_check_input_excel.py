"""A resource of Migration check input written as an Excel workbook (dmt/check_input/input_excel.py,
doc/chk_impl_input.md#a-resource-as-excel): the sheets of a plan and their order, what each says, a cell
leading to a sheet, a rule of several settings merged down its rows, a text never a formula, the font and
the words by language. No workspace is needed: the resources are built in the form of the format."""
from __future__ import annotations

import io
import unittest

from openpyxl import load_workbook

from dmt.check_input.input_excel import (EXTENSION, HEAD_FILL, UP, action_tab, cell_place_list, sheet_name_safe, sheet_spec_list, word_of_language, workbook_bytes_of,
                                         workbook_file_name)
from dmt.check_input.input_format import FORMAT, resource_check


def table(logical: str, name: str, more: list = ()) -> dict:
    return {'logical': logical, 'name': name, 'primaryId': f'{logical}id', 'primaryName': 'new_name', 'columnList': [
        {'logical': f'{logical}id', 'name': 'ID', 'type': 'Uniqueidentifier'}, {'logical': 'new_name', 'name': '名前', 'type': 'String'},
        {'logical': 'new_code', 'name': 'コード', 'type': 'String'}, {'logical': 'new_phone', 'name': '電話', 'type': 'String'},
        {'logical': 'new_kind', 'name': '種別', 'type': 'Picklist', 'choice': 'new_kind'}, {'logical': 'new_state', 'name': '状況', 'type': 'Picklist', 'choice': 'new_state'},
        {'logical': 'new_areaid', 'name': 'エリア', 'type': 'Lookup', 'targetList': ['new_area']}, {'logical': 'new_ownerid', 'name': '担当', 'type': 'Lookup', 'targetList': ['systemuser']},
        {'logical': 'statecode', 'name': '状態', 'type': 'State'}, {'logical': 'modifiedon', 'name': '修正日', 'type': 'DateTime'},
        {'logical': 'createdby', 'name': '作成者', 'type': 'Lookup'}, *more]}


def resource(kind: str, rid: str, name: str, **body) -> dict:
    return resource_check({'format': FORMAT, 'kind': kind, 'id': rid, 'name': name, 'timeCreated': '2026-12-06T10:00:00+09:00', **body})


MAPPING = resource('choice-map', 'm1', '種別の対応', source={'choice': 'new_kind', 'displayName': '種別', 'table': 'new_member', 'column': 'new_kind', 'optionList': [{'value': 1, 'label': '個人'}, {'value': 2, 'label': '法人'}]},
                   target={'choice': 'new_kind2', 'optionList': [{'value': 10, 'label': '個人'}, {'value': 20, 'label': '法人'}]},
                   optionList=[{'source': 1, 'target': 10}, {'source': 2, 'target': 20}, {'source': 3, 'target': None}], onMissing='null')
COUNT = resource('action', 'a1', '', check='row-count', source={'table': table('new_region', 'エリア')}, target={'table': table('new_region', 'エリア')},
                 filter={'column': 'statecode', 'op': 'eq', 'value': 0})
COMPARE = resource('action', 'a2', '=会員', check='row-compare', note='会員の確認', batchSize=2500,
                   source={'table': table('new_member', '会員基本情報')}, target={'table': table('new_member2', '会員情報')},
                   filter={'op': 'and', 'itemList': [{'column': 'statecode', 'op': 'eq', 'value': 0},
                                                      {'op': 'or', 'itemList': [{'column': 'new_name', 'op': 'contains', 'value': '=x'}, {'column': 'new_code', 'op': 'in', 'value': ['A', 'B']}]}]},
                   targetFilter={'op': 'not', 'itemList': [{'column': 'modifiedon', 'op': 'gt', 'value': '2026-11-01'}]},
                   identify={'by': 'key', 'columnList': [{'source': 'new_code', 'target': 'new_code', 'stepList': [{'op': 'trim'}, {'op': 'upper'}]}, {'source': 'new_name', 'target': 'new_name'}]},
                   columnList=[{'source': 'new_name', 'target': 'new_name', 'compare': 'same'},
                               {'source': 'new_phone', 'target': 'new_phone', 'compare': 'pipeline', 'stepList': [{'op': 'half-width', 'isKana': True}, {'op': 'digits'}], 'targetStepList': [{'op': 'digits'}], 'note': '電話は数字だけ'},
                               {'source': 'new_areaid', 'target': 'new_areaid', 'compare': 'lookup', 'lookup': {'by': 'record', 'table': {'source': 'new_area', 'target': 'new_area'},
                                                                                                             'match': {'op': 'and', 'itemList': [{'source': 'new_name', 'target': 'new_name'}, {'source': 'new_code', 'target': 'new_areacode'}]}}},
                               {'source': 'new_ownerid', 'target': 'new_ownerid', 'compare': 'lookup', 'lookup': {'by': 'id', 'isNameChecked': True}},
                               {'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': 'm1', 'name': '種別'}}},
                               {'source': 'new_state', 'target': 'new_state', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'optionList': [{'source': 1, 'target': 2}], 'onMissing': 'keep'}}},
                               {'target': 'new_code', 'compare': 'pipeline', 'stepList': [{'op': 'const', 'value': 'X'}]},
                               {'source': 'createdby', 'compare': 'ignore', 'reason': 'プラットフォームが書く'}])
SCOPE = resource('scope', 's1', '会員まわり', type='table', groupList=[{'id': 'g1', 'name': 'マスター'}],
                 itemList=[{'logical': 'new_member', 'name': '会員基本情報', 'groupList': ['g1']}, {'name': 'エリア'}])
PLAN = resource('plan', 'p1', 'Legacy against Cloud', description='本番前の確認', source={'name': 'Legacy'}, target={'name': 'Cloud'}, option={'batchSize': 1000, 'retryMax': 3},
                actionList=[{'id': 'a1', 'name': 'エリア'}, {'id': 'a2', 'name': '会員'}, {'id': 'gone', 'name': '消えたアクション'}], scope={'source': {'table': {'id': 's1', 'name': '会員まわり'}}})
BY = {('choice-map', 'm1'): MAPPING, ('action', 'a1'): COUNT, ('action', 'a2'): COMPARE, ('scope', 's1'): SCOPE, ('plan', 'p1'): PLAN}
find = lambda kind, rid: BY.get((kind, rid))


def book_of(resource_: dict, language: str = 'ja'):
    return load_workbook(io.BytesIO(workbook_bytes_of(resource_, find, language)))


def row_list_of(sheet) -> list:
    """the rows of a sheet as the texts of its cells, the empty ones after the last text cut"""
    out = []
    for row in sheet.iter_rows():
        value_list = ['' if one.value is None else one.value for one in row]
        while value_list and value_list[-1] == '':
            value_list.pop()
        out.append(value_list)
    return out


def row_find(sheet, first: str, column: int = 1) -> int:
    """the number of the first row whose cell of a column says a text"""
    for row in range(1, sheet.max_row + 1):
        if sheet.cell(row, column).value == first:
            return row
    raise AssertionError(f'no row of {sheet.title} starts with {first!r}')


class WorkbookCase(unittest.TestCase):
    def test_the_sheets_of_a_plan_in_their_order(self):
        book = book_of(PLAN)
        self.assertEqual(book.sheetnames, ['基本情報', 'アクション', 'アクション1_エリア→エリア', 'アクション2_会員基本情報→会員情報', '選択肢の対応', '範囲_会員まわり'])
        english = book_of(PLAN, 'en')
        self.assertEqual(english.sheetnames, ['Basics', 'Actions', 'Action 1_エリア→エリア', 'Action 2_会員基本情報→会員情報', 'Option set mappings', 'Scope_会員まわり'])
        self.assertEqual(english['Basics'].cell(4, 1).value, 'Item')
        self.assertEqual(english['Basics'].cell(1, 1).font.name, 'Calibri')

    def test_basics_say_the_plan(self):
        sheet = book_of(PLAN)['基本情報']
        rows = row_list_of(sheet)
        self.assertEqual(rows[0], ['検証計画：基本情報'])
        self.assertEqual(rows[3], ['項目', '値', '説明'])
        self.assertEqual(rows[4], ['計画の名前', 'Legacy against Cloud', '計画を見分ける名前'])
        self.assertEqual(rows[5][:2], ['説明', '本番前の確認'])
        self.assertEqual(rows[6][:2], ['移行元', 'Legacy'])
        self.assertEqual(rows[7][:2], ['移行先', 'Cloud'])
        self.assertEqual(rows[8], ['バッチサイズ', '1,000', '1 バッチで比べる移行元の行の数'])
        # an option not set says so, and what then decides
        self.assertEqual(rows[9][:2], ['一度に読む行数', '（空）'])
        self.assertIn('空なら実行するツールの既定値', rows[9][2])
        self.assertEqual(rows[12][:2], ['再試行回数', '3'])
        # the scope it names leads to its sheet
        scope_row = row_find(sheet, 'テーブルの範囲（移行元）')
        self.assertEqual(sheet.cell(scope_row, 2).value, '会員まわり')
        self.assertEqual(sheet.cell(scope_row, 2).hyperlink.location, "'範囲_会員まわり'!A1")
        # the look: the title large, the heading filled, the font of Japanese, every cell a text
        self.assertEqual((sheet.cell(1, 1).font.size, sheet.cell(1, 1).font.bold, sheet.cell(1, 1).font.name), (16, True, 'Yu Gothic UI'))
        self.assertEqual(sheet.cell(4, 1).fill.fgColor.rgb[-6:], HEAD_FILL)
        self.assertTrue(sheet.cell(4, 1).font.bold)
        self.assertEqual(sheet.cell(5, 2).font.size, 10)
        self.assertEqual(sheet.cell(5, 2).border.left.style, 'thin')
        self.assertEqual(sheet.cell(9, 2).data_type, 's')

    def test_the_actions_lead_to_their_sheets(self):
        sheet = book_of(PLAN)['アクション']
        rows = row_list_of(sheet)
        self.assertEqual(rows[3][:7], ['No', '種類', '移行元テーブル', '移行先テーブル', '行の特定方法', '比べる行', 'シート'])
        self.assertEqual(rows[4][:7], ['1', '件数比較', 'エリア（new_region）', 'エリア（new_region）', '—', '—', 'アクション1_エリア→エリア'])
        self.assertEqual(rows[5][:7], ['2', 'テーブル比較', '会員基本情報（new_member）', '会員情報（new_member2）', '同じ列の値', '条件で絞る', 'アクション2_会員基本情報→会員情報'])
        self.assertEqual(sheet.cell(6, 7).hyperlink.location, "'アクション2_会員基本情報→会員情報'!A1")
        # an action the plan names and nothing holds: said in its row, with the name it had
        self.assertEqual(rows[6][:3], ['3', '（見つからない）', '消えたアクション'])
        self.assertIn('C7:F7', [str(one) for one in sheet.merged_cells.ranges])
        # the tables of the values a cell may hold stand beside it, two columns to its right
        self.assertEqual(sheet.cell(4, 10).value, '種類')
        self.assertEqual((sheet.cell(5, 10).value, sheet.cell(5, 11).value), ('種類', '説明'))
        self.assertEqual(sheet.cell(6, 10).value, '件数比較')
        self.assertIn('J7:J8', [str(one) for one in sheet.merged_cells.ranges])
        self.assertIn('行の特定方法（テーブル比較）', [sheet.cell(row, 10).value for row in range(1, sheet.max_row + 1)])

    def test_an_action_says_its_rows_and_columns(self):
        sheet = book_of(PLAN)['アクション2_会員基本情報→会員情報']
        self.assertEqual(sheet.cell(1, 1).value, 'アクション 2：テーブル比較（会員基本情報（new_member） → 会員情報（new_member2））')
        merged = [str(one) for one in sheet.merged_cells.ranges]
        value_of = lambda item: sheet.cell(row_find(sheet, item), 3).value
        # a name starting with = is a text, never a formula
        name_cell = sheet.cell(row_find(sheet, '名前'), 3)
        self.assertEqual((name_cell.value, name_cell.data_type), ('=会員', 's'))
        self.assertEqual(value_of('比べる行'), '条件で絞る')
        self.assertEqual(value_of('行の特定方法'), '同じ列の値')
        key_row = row_find(sheet, '　特定に使う列 1')
        self.assertEqual(sheet.cell(key_row, 3).value, 'コード（new_code） → コード（new_code）')
        self.assertEqual(sheet.cell(key_row, 7).value, '型：テキスト → テキスト。移行元の値を変換して（下の行）')
        self.assertEqual([sheet.cell(key_row + 1, 1).value, sheet.cell(key_row + 1, 3).value], ['　　変換 1', '前後の空白を除く'])
        self.assertEqual(sheet.cell(key_row + 2, 3).value, '大文字に')
        self.assertEqual(sheet.cell(key_row + 3, 7).value, '型：テキスト → テキスト。移行元の値をそのまま')
        self.assertEqual(value_of('バッチサイズ'), '2,500')
        self.assertEqual(value_of('無効にする'), 'いいえ')
        self.assertEqual(value_of('備考'), '会員の確認')
        # the conditions: a group or a condition a line, the items of a group drawn under it
        head = row_find(sheet, '対象')
        tree = [(sheet.cell(row, 1).value, sheet.cell(row, 2).value, sheet.cell(row, 4).value, sheet.cell(row, 6).value, sheet.cell(row, 7).value) for row in range(head + 1, head + 8)]
        self.assertEqual(tree, [('移行元', 'すべてを満たす（AND）', None, None, None), (None, '├ 条件', '状態（statecode）', '等しい', '0'), (None, '└ いずれかを満たす（OR）', None, None, None),
                                (None, '　 ├ 条件', '名前（new_name）', 'を含む', '=x'), (None, '　 └ 条件', 'コード（new_code）', 'いずれか', 'A、B'),
                                ('移行先', 'いずれも満たさない（NOT）', None, None, None), (None, '└ 条件', '修正日（modifiedon）', 'より大きい', '2026-11-01')])
        self.assertEqual(sheet.cell(head + 4, 7).data_type, 's')
        self.assertIn(f'A{head + 1}:A{head + 5}', merged)
        self.assertEqual(sheet.cell(head + 2, 5).value, '状態')
        # the columns: a rule a row, one of several settings a row each, what is of the whole rule merged down them
        pair = row_find(sheet, '移行元の列', 2)
        self.assertEqual([sheet.cell(pair, column).value for column in range(1, 10)], ['No', '移行元の列', '型', '移行先の列', '型', '比べ方', '設定', '設定値', '備考'])
        rule = lambda row: [sheet.cell(row, column).value for column in range(1, 10)]
        self.assertEqual(rule(pair + 1), ['1', '名前（new_name）', 'テキスト', '名前（new_name）', 'テキスト', '同じ値', '—', None, None])
        self.assertEqual(rule(pair + 2), ['2', '電話（new_phone）', 'テキスト', '電話（new_phone）', 'テキスト', '変換して比べる', '変換 1', '全角→半角（カタカナも）', '電話は数字だけ'])
        self.assertEqual(rule(pair + 3)[6:8], ['変換 2', '数字だけ'])
        self.assertEqual(rule(pair + 4)[6:8], ['移行先の変換 1', '数字だけ'])
        for column in 'ABCDEFI':
            self.assertIn(f'{column}{pair + 2}:{column}{pair + 4}', merged)
        self.assertEqual(rule(pair + 5)[5:8], ['同じレコード', 'ルックアップ', '参照先の列'])
        self.assertEqual(rule(pair + 6)[6:8], ['参照先のテーブル', 'new_area → new_area'])
        self.assertEqual(rule(pair + 7)[6:8], ['参照先の列', 'new_name かつ new_code ＝ new_areacode'])
        self.assertEqual(rule(pair + 8)[5:8], ['同じレコード', 'ルックアップ', 'ID と名前'])
        self.assertEqual(rule(pair + 9)[4:8], ['選択肢', '選択肢', '選択肢', '対応表'])
        self.assertEqual(rule(pair + 10)[6:8], ['対応表', '種別の対応'])
        self.assertEqual(rule(pair + 12)[6:8], ['対応表', '（この列だけの対応）'])
        self.assertEqual(rule(pair + 13)[6:8], ['　対応 1', '1 → 2'])
        self.assertEqual(rule(pair + 14)[6:8], ['対応がない値', 'そのまま比べる'])
        # a column of the target held against a constant, and a column not compared with why
        self.assertEqual(rule(pair + 15), ['7', '（なし）', None, 'コード（new_code）', 'テキスト', '変換して比べる', '変換 1', '定数：X', None])
        self.assertEqual(rule(pair + 16), ['8', '作成者（createdby）', 'ルックアップ', '—', None, '比べない（廃棄）', '—', None, 'プラットフォームが書く'])
        # what may be written, beside the conditions
        self.assertEqual(sheet.cell(head, 12).value, '条件（グループ）')
        self.assertIn('変換（上から順に）', [sheet.cell(row, 12).value for row in range(1, sheet.max_row + 1)])

    def test_a_row_count_and_a_set_of_rows(self):
        sheet = book_of(PLAN)['アクション1_エリア→エリア']
        texts = [one[0] for one in row_list_of(sheet) if one]
        self.assertIn('※ 件数比較は列を比べない', texts)
        self.assertIn('※ 条件を満たす行の数を、両側で比べる', texts)
        self.assertNotIn('行の特定方法', texts)
        given = resource('action', 'a3', '', source={'table': table('new_member', '会員')}, target={'table': table('new_member', '会員')},
                         rowSet={'idList': ['00000000-0000-0000-0000-00000000000a', '00000000-0000-0000-0000-00000000000b']}, columnList=[])
        book = book_of(given)
        self.assertEqual(book.sheetnames, ['アクション1_会員→会員'])
        sheet = book.active
        self.assertEqual(sheet.cell(row_find(sheet, '比べる行'), 3).value, '指定した行（2 件）')
        section = row_find(sheet, '■ 指定した行の ID')
        self.assertEqual([sheet.cell(section + 2, 1).value, sheet.cell(section + 2, 2).value], ['1', '00000000-0000-0000-0000-00000000000a'])
        self.assertIn('※ 比べる列はまだない', [one[0] for one in row_list_of(sheet) if one])

    def test_the_mappings_and_a_scope(self):
        book = book_of(PLAN)
        sheet = book['選択肢の対応']
        rows = row_list_of(sheet)
        self.assertEqual(rows[0], ['検証計画：選択肢の対応'])
        self.assertEqual(rows[3][:7], ['No', '対応表', '移行元の列（選択肢）', '移行先の列（選択肢）', '移行元の値', '移行先の値', '対応がない値'])
        self.assertEqual(rows[4][:7], ['1', '種別の対応', '種別（new_kind）\n列：new_member.new_kind', 'new_kind2', '1：個人', '10：個人', '空として比べる'])
        self.assertEqual(rows[5][4:6], ['2：法人', '20：法人'])
        self.assertEqual(rows[6][4:6], ['3', '（空）'])
        self.assertIn('A5:A7', [str(one) for one in sheet.merged_cells.ranges])
        self.assertEqual(sheet.cell(4, 10).value, '対応がない値')
        scope = book['範囲_会員まわり']
        self.assertEqual(scope.cell(1, 1).value, 'テーブルの範囲：会員まわり')
        item = row_find(scope, '■ 対象')
        self.assertEqual([scope.cell(item + 2, column).value for column in range(1, 5)], ['1', 'new_member', '会員基本情報', 'マスター'])
        self.assertEqual([scope.cell(item + 3, column).value for column in range(1, 5)], ['2', None, 'エリア', None])
        group = row_find(scope, '■ グループ')
        self.assertEqual([scope.cell(group + 2, column).value for column in range(1, 5)], ['1', 'マスター', None, '1'])

    def test_each_kind_alone(self):
        # an action going through a mapping kept as a resource carries the mapping; a mapping and a scope stand alone
        self.assertEqual(book_of(COMPARE).sheetnames, ['アクション1_会員基本情報→会員情報', '選択肢の対応'])
        self.assertEqual(book_of(COUNT).sheetnames, ['アクション1_エリア→エリア'])
        alone = book_of(MAPPING)
        self.assertEqual(alone.sheetnames, ['選択肢の対応'])
        self.assertEqual(alone.active.cell(1, 1).value, '選択肢の対応')
        self.assertEqual(alone.active.cell(5, 2).value, '種別の対応')
        self.assertEqual(book_of(SCOPE, 'en').sheetnames, ['Scope_会員まわり'])
        # a mapping a rule names and nothing holds is said in its row
        lost = resource('action', 'a4', '', source={'table': table('t', 'T')}, target={'table': table('t', 'T')},
                        columnList=[{'source': 'new_kind', 'target': 'new_kind', 'compare': 'choice', 'choice': {'by': 'map', 'map': {'ref': 'nowhere', 'name': '昔の対応'}}}])
        book = book_of(lost)
        self.assertEqual(book['選択肢の対応'].cell(5, 2).value, '昔の対応 （見つからない）')
        # a plan with no action still has its sheets
        empty = resource('plan', 'p2', '空の計画')
        self.assertEqual(book_of(empty).sheetnames, ['基本情報', 'アクション', '選択肢の対応'])

    def test_no_merged_cell_lies_over_another(self):
        for one, language in ((PLAN, 'ja'), (PLAN, 'en'), (COMPARE, 'ja'), (MAPPING, 'ja'), (SCOPE, 'ja')):
            book = book_of(one, language)
            for sheet in book:
                seen = {}
                for merged in sheet.merged_cells.ranges:
                    for row in range(merged.min_row, merged.max_row + 1):
                        for column in range(merged.min_col, merged.max_col + 1):
                            self.assertNotIn((row, column), seen, f'{sheet.title}: {merged} lies over {seen.get((row, column))}')
                            seen[(row, column)] = str(merged)
                # every cell holding something is a text
                for row in sheet.iter_rows():
                    for one_cell in row:
                        if one_cell.value is not None:
                            self.assertEqual(one_cell.data_type, 's', f'{sheet.title} {one_cell.coordinate}')

    def test_the_rows_of_a_sheet_keep_to_its_columns(self):
        for spec in sheet_spec_list(PLAN, find, 'ja'):
            placed = cell_place_list(spec)
            for one in placed:
                self.assertLessEqual(one['col'] + one['span'], spec['columnCount'], spec['name'])
            # a head or body row fills the columns of its sheet, so its table has no ragged edge
            for index, row in enumerate(spec['rowList']):
                if row and row[0] in ('head', 'body'):
                    taken = sum(one['span'] for one in placed if one['row'] <= index < one['row'] + one['down'])
                    self.assertIn(taken, (spec['columnCount'], 3, 4, 7, 9), f'{spec["name"]} row {index}')
        self.assertEqual(repr(UP), 'UP')


class NameCase(unittest.TestCase):
    def test_a_sheet_name_excel_takes(self):
        self.assertEqual(sheet_name_safe('a:b/c?d*e[f]'), 'a_b_c_d_e_f_')
        self.assertEqual(sheet_name_safe('範囲：会員／物件'), '範囲_会員_物件')
        self.assertEqual(len(sheet_name_safe('x' * 80)), 31)
        self.assertEqual(sheet_name_safe('Actions', ['actions']), 'Actions (2)')
        self.assertEqual(sheet_name_safe(''), '_')
        word = word_of_language('ja')
        long = resource('action', 'a5', '', source={'table': table('new_a', 'とても長い名前の移行元のテーブルの表示名')}, target={'table': table('new_b', 'これも長い名前の移行先のテーブルの表示名')})
        tab = action_tab(12, long, word)
        self.assertLessEqual(len(tab), 31)
        self.assertTrue(tab.startswith('アクション12_とても長い'))
        self.assertIn('…→', tab)
        self.assertEqual(action_tab(3, resource('action', 'a6', ''), word), 'アクション3')
        # two actions of one pair of tables get sheets of their own
        twice = resource('plan', 'p3', 'twice', actionList=[{'id': 'a1', 'name': ''}, {'id': 'a1b', 'name': ''}])
        by = {**BY, ('action', 'a1b'): {**COUNT, 'id': 'a1b'}}
        names = [spec['name'] for spec in sheet_spec_list(twice, lambda kind, rid: by.get((kind, rid)), 'ja')]
        self.assertEqual(names[2:4], ['アクション1_エリア→エリア', 'アクション2_エリア→エリア'])

    def test_the_name_of_the_file(self):
        self.assertEqual(EXTENSION, '.xlsx')
        self.assertEqual(workbook_file_name(PLAN), '検証計画_Legacy against Cloud.xlsx')
        self.assertEqual(workbook_file_name(PLAN, 'en'), 'Migration check plan_Legacy against Cloud.xlsx')
        # an action without a name of its own is named by its two tables; what a file name cannot hold gives way
        self.assertEqual(workbook_file_name(COUNT), 'アクション_エリア → エリア.xlsx')
        self.assertEqual(workbook_file_name(resource('scope', 's2', 'a/b:c')), '範囲_a-b-c.xlsx')
        self.assertEqual(workbook_file_name(MAPPING), '選択肢の対応_種別の対応.xlsx')

    def test_a_language_the_tool_does_not_write(self):
        from dmt.core.error import DmtError
        with self.assertRaises(DmtError):
            workbook_bytes_of(PLAN, find, 'fr')


if __name__ == '__main__':
    unittest.main()
