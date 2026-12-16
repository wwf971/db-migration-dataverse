"""The medium example (doc/dmt_impl_example.md#the-medium-example): thirty-six tables of a facility and
lease business and several thousand rows, so a migration and a check meet what a real database has.
Names of no real system, no real person, no real company: Legacy is the source, Cloud the target.

    the tables      written once in a compact form (TABLE_LIST), Legacy's built from it and Cloud's from
                    it with what Cloud does otherwise (TARGET_CHANGE): two tables and some columns renamed,
                    a column it requires, a shorter text, option values of its own, two tables it lacks
    rows            seeded (random.Random(MEDIUM_SEED)), the same every time
    decide          what a person decided in the migration plan beyond what the names told
    build           an instance (example-data/python/dmt_example/build.py ExampleBuild)

What it holds, so each pattern of a real database is met once at least:

    hierarchies         a region in a region, an account in an account, a task waiting for a task (lookups
                        to their own table: written by the fixup)
    a cycle             account.primarycontactid -> contact, contact.parentcustomerid -> account
    a chain             region -> area -> site -> building -> floor -> unit -> lease -> invoice -> payment
    several lookups     a lease names its tenant (account), its contact and its guarantor (contacts); a
      to one table      work order its unit, the contact asking, the user assigned, the vendor (account)
    N:N                 unit-facility, contact-tag, user-area, account-site: their intersect tables
    found by key        users (their sign-in name, through upn), business units, teams, currencies (their
                        names, their ISO codes), and three masters (facilities, charge types, check items)
                        found by code and created when Cloud lacks them
    renamed             new_lease -> new_contract (and the lookups naming it), new_meterreading -> new_reading,
                        columns of their own (new_monthlyrent -> new_rentamount, new_address -> new_location)
    option sets         global and local; a global one Cloud numbers otherwise (priority: by label); a
                        local one Cloud lacks a value of (a unit type: those units fail); state and status
    left behind         new_legacycode, new_auditlog (移管対象外: Cloud has no such tables)
    met in Cloud        ten accounts with the same ids (eight the same, two changed since: conflicts)
    meant to fail       units of a type Cloud lacks, work orders without the name Cloud requires, one
                        assigned to the user Cloud lacks, documents whose address is longer than Cloud keeps;
                        none of them has anything depending on it, so nothing else fails with it
"""
from __future__ import annotations

import random
import uuid
from typing import Any, Dict, List, Optional, Tuple

from dmt.core.project import Project
from dmt.core.resource import PoolStore
from dmt.schema.database_object import DatabaseObject

MEDIUM_SEED = 11
SCHEMA_FORMAT = 'dmt.schema/1'


# ---------- the tables, in a compact form

def _col(logical: str, name: str, kind: str, **more) -> dict:
    out = {'logical': logical, 'name': name, 'type': kind, 'isRequired': bool(more.pop('isRequired', False))}
    if kind in ('String', 'Memo'):
        out['maxLength'] = more.pop('maxLength', 100 if kind == 'String' else 2000)
    out.update(more)
    return out


def S(logical, name, max_length=100, req=False):
    return _col(logical, name, 'String', maxLength=max_length, isRequired=req)


def M(logical, name):
    return _col(logical, name, 'Memo')


def I(logical, name):
    return _col(logical, name, 'Integer')


def D(logical, name):
    return _col(logical, name, 'Decimal')


def MO(logical, name):
    return _col(logical, name, 'Money')


def DT(logical, name):
    return _col(logical, name, 'DateTime')


def B(logical, name):
    return _col(logical, name, 'Boolean')


def P(logical, name, choice, kind='Picklist'):
    return _col(logical, name, kind, choice=choice)


def L(logical, name, target, req=False, kind='Lookup'):
    return _col(logical, name, kind, isRequired=req, targetList=[target], navigation=logical)


def STATE(table: str) -> List[dict]:
    """statecode and statuscode of a table, with their option sets (STATE_CHOICE)"""
    return [{**P('statecode', '状態', f'{table}_statecode', 'State'), 'isValidForCreate': False},
            P('statuscode', 'ステータス理由', f'{table}_statuscode', 'Status')]


STATE_OPTION = [(0, '有効'), (1, '無効')]
STATUS_OPTION = [(1, '有効'), (2, '保留'), (3, '終了'), (4, '取消')]


def AUDIT() -> List[dict]:
    """what the platform writes on every table: the time and the user of its making and of its last change"""
    return [{**DT('createdon', 'Created On'), 'isValidForCreate': False, 'isValidForUpdate': False},
            {**DT('modifiedon', 'Modified On'), 'isValidForCreate': False, 'isValidForUpdate': False},
            {**DT('overriddencreatedon', 'Record Created On'), 'isValidForUpdate': False},
            {**L('createdby', 'Created By', 'systemuser'), 'isValidForCreate': False, 'isValidForUpdate': False},
            {**L('modifiedby', 'Modified By', 'systemuser'), 'isValidForCreate': False, 'isValidForUpdate': False}]


# { logical, name, primaryName, isCustom, columnList }: the tables of Legacy. A lookup names one table; the
# intersect tables are INTERSECT_LIST
TABLE_LIST: List[dict] = [
    {'logical': 'businessunit', 'name': '部署', 'primaryName': 'name', 'isCustom': False, 'columnList': [S('name', '部署名', 160, True)]},
    {'logical': 'systemuser', 'name': 'ユーザー', 'primaryName': 'fullname', 'isCustom': False, 'columnList': [
        S('domainname', 'ユーザー名', 100, True), S('fullname', '氏名'), S('internalemailaddress', 'メール'), L('businessunitid', '部署', 'businessunit'),
        S('new_employeeno', '社員番号', 20)]},
    {'logical': 'team', 'name': 'チーム', 'primaryName': 'name', 'isCustom': False, 'columnList': [
        S('name', 'チーム名', 160, True), L('businessunitid', '部署', 'businessunit'), P('teamtype', 'チームの種類', 'team_teamtype')]},
    {'logical': 'transactioncurrency', 'name': '通貨', 'primaryName': 'currencyname', 'isCustom': False, 'columnList': [
        S('currencyname', '通貨名'), S('isocurrencycode', '通貨コード', 5, True), D('exchangerate', '為替レート')]},
    {'logical': 'account', 'name': '取引先企業', 'primaryName': 'name', 'isCustom': False, 'columnList': [
        S('name', '取引先企業名', 160, True), S('accountnumber', '取引先番号', 20), L('parentaccountid', '親取引先企業', 'account'),
        L('primarycontactid', '取引先担当者（主）', 'contact'), P('industrycode', '業種', 'account_industrycode'), S('telephone1', '電話番号', 50),
        S('address1_city', '市区町村', 80), MO('revenue', '年間売上'), L('transactioncurrencyid', '通貨', 'transactioncurrency'),
        L('ownerid', '所有者', 'systemuser', kind='Owner'), B('new_isvendor', '協力会社')]},
    {'logical': 'contact', 'name': '取引先担当者', 'primaryName': 'fullname', 'isCustom': False, 'columnList': [
        S('lastname', '姓', 50, True), S('firstname', '名', 50), S('fullname', '氏名', 160), S('emailaddress1', 'メール'), S('mobilephone', '携帯電話', 50),
        L('parentcustomerid', '所属企業', 'account', kind='Customer'), DT('birthdate', '生年月日'), P('gendercode', '性別', 'contact_gendercode'),
        P('preferredcontactmethodcode', '連絡方法', 'contact_preferredcontactmethodcode'), L('ownerid', '所有者', 'systemuser', kind='Owner')]},
    {'logical': 'new_region', 'name': '地域', 'columnList': [S('new_name', '地域名', 100, True), S('new_code', '地域コード', 10), L('new_parentregionid', '上位地域', 'new_region')]},
    {'logical': 'new_area', 'name': 'エリア', 'columnList': [S('new_name', 'エリア名', 100, True), S('new_code', 'エリアコード', 10), L('new_regionid', '地域', 'new_region', True)]},
    {'logical': 'new_site', 'name': '拠点', 'columnList': [
        S('new_name', '拠点名', 100, True), L('new_areaid', 'エリア', 'new_area', True), L('new_managerid', '管理者', 'systemuser'), L('new_teamid', '担当チーム', 'team'),
        S('new_address', '所在地', 200), DT('new_opendate', '開設日')]},
    {'logical': 'new_building', 'name': '建物', 'columnList': [
        S('new_name', '建物名', 100, True), L('new_siteid', '拠点', 'new_site', True), I('new_floorcount', '階数'), I('new_builtyear', '竣工年'),
        P('new_structure', '構造', 'new_structure')]},
    {'logical': 'new_floor', 'name': 'フロア', 'columnList': [S('new_name', 'フロア名', 100, True), L('new_buildingid', '建物', 'new_building', True), I('new_level', '階')]},
    {'logical': 'new_unit', 'name': '区画', 'columnList': [
        S('new_name', '区画名', 100, True), L('new_floorid', 'フロア', 'new_floor', True), D('new_areasize', '面積（㎡）'), P('new_unittype', '区画の種類', 'new_unit_new_unittype'),
        MO('new_rent', '賃料'), B('new_isvacant', '空室'), *STATE('new_unit')]},
    {'logical': 'new_facility', 'name': '設備', 'columnList': [S('new_name', '設備名', 100, True), S('new_code', '設備コード', 10, True), P('new_category', '設備分類', 'new_facilitycategory')]},
    {'logical': 'new_tag', 'name': 'タグ', 'columnList': [S('new_name', 'タグ名', 100, True), S('new_color', '色', 20)]},
    {'logical': 'new_chargetype', 'name': '費目', 'columnList': [S('new_name', '費目名', 100, True), S('new_code', '費目コード', 10, True), D('new_taxrate', '税率')]},
    {'logical': 'new_lease', 'name': '賃貸契約', 'columnList': [
        S('new_name', '契約番号', 100, True), L('new_unitid', '区画', 'new_unit', True), L('new_tenantid', '契約企業', 'account', True),
        L('new_primarycontactid', '契約担当者', 'contact'), L('new_guarantorid', '保証人', 'contact'), DT('new_startdate', '開始日'), DT('new_enddate', '終了日'),
        MO('new_monthlyrent', '月額賃料'), MO('new_deposit', '敷金'), L('transactioncurrencyid', '通貨', 'transactioncurrency'), P('new_leasetype', '契約種別', 'new_leasetype'),
        *STATE('new_lease'), L('ownerid', '所有者', 'systemuser', kind='Owner')]},
    {'logical': 'new_leaseline', 'name': '契約明細', 'columnList': [
        S('new_name', '明細名', 100, True), L('new_leaseid', '賃貸契約', 'new_lease', True), L('new_chargetypeid', '費目', 'new_chargetype'), MO('new_amount', '金額')]},
    {'logical': 'new_invoice', 'name': '請求', 'columnList': [
        S('new_name', '請求番号', 100, True), L('new_leaseid', '賃貸契約', 'new_lease', True), L('new_accountid', '請求先', 'account'), DT('new_invoicedate', '請求日'),
        DT('new_duedate', '支払期日'), MO('new_total', '請求額'), L('transactioncurrencyid', '通貨', 'transactioncurrency'), P('new_invoicestatus', '請求状況', 'new_invoice_new_invoicestatus')]},
    {'logical': 'new_invoiceline', 'name': '請求明細', 'columnList': [
        S('new_name', '明細名'), L('new_invoiceid', '請求', 'new_invoice', True), L('new_chargetypeid', '費目', 'new_chargetype'), MO('new_amount', '金額'), I('new_quantity', '数量')]},
    {'logical': 'new_payment', 'name': '入金', 'columnList': [
        S('new_name', '入金番号'), L('new_invoiceid', '請求', 'new_invoice', True), DT('new_paydate', '入金日'), MO('new_amount', '入金額'), P('new_method', '入金方法', 'new_paymentmethod')]},
    {'logical': 'new_workorder', 'name': '作業依頼', 'columnList': [
        S('new_name', '件名'), L('new_unitid', '区画', 'new_unit'), L('new_requestedbyid', '依頼者', 'contact'), L('new_assignedtoid', '担当者', 'systemuser'),
        L('new_vendorid', '協力会社', 'account'), P('new_priority', '優先度', 'new_priority'), M('new_description', '内容'), DT('new_reporteddate', '受付日'), *STATE('new_workorder')]},
    {'logical': 'new_workordertask', 'name': '作業タスク', 'columnList': [
        S('new_name', 'タスク名', 100, True), L('new_workorderid', '作業依頼', 'new_workorder', True), L('new_dependsonid', '先行タスク', 'new_workordertask'),
        D('new_hours', '作業時間'), B('new_isdone', '完了')]},
    {'logical': 'new_checklistitem', 'name': '点検項目', 'columnList': [S('new_name', '点検項目名', 100, True), S('new_code', '項目コード', 10, True)]},
    {'logical': 'new_inspection', 'name': '点検', 'columnList': [
        S('new_name', '点検名', 100, True), L('new_buildingid', '建物', 'new_building', True), L('new_inspectorid', '点検者', 'systemuser'), DT('new_inspectiondate', '点検日'),
        P('new_result', '結果', 'new_inspection_new_result')]},
    {'logical': 'new_inspectionitem', 'name': '点検結果', 'columnList': [
        S('new_name', '名前'), L('new_inspectionid', '点検', 'new_inspection', True), L('new_checklistitemid', '点検項目', 'new_checklistitem'), B('new_ispassed', '合格'),
        S('new_comment', 'コメント', 200)]},
    {'logical': 'new_meter', 'name': 'メーター', 'columnList': [S('new_name', 'メーター番号', 100, True), L('new_unitid', '区画', 'new_unit', True), P('new_metertype', '種類', 'new_meter_new_metertype')]},
    {'logical': 'new_meterreading', 'name': '検針', 'columnList': [S('new_name', '名前'), L('new_meterid', 'メーター', 'new_meter', True), DT('new_readingdate', '検針日'), D('new_value', '指示数')]},
    {'logical': 'new_document', 'name': '文書', 'columnList': [
        S('new_name', 'ファイル名', 100, True), L('new_leaseid', '賃貸契約', 'new_lease'), I('new_filesize', 'サイズ'), S('new_url', '保存先', 200)]},
    {'logical': 'new_note', 'name': 'メモ', 'columnList': [S('new_name', '件名'), L('new_workorderid', '作業依頼', 'new_workorder', True), M('new_text', '本文')]},
    {'logical': 'new_campaign', 'name': 'キャンペーン', 'columnList': [S('new_name', 'キャンペーン名', 100, True), DT('new_startdate', '開始日'), MO('new_budget', '予算')]},
    {'logical': 'new_legacycode', 'name': '旧コード', 'columnList': [S('new_name', '名前'), S('new_code', 'コード', 20), S('new_value', '値', 200)]},
    {'logical': 'new_auditlog', 'name': '操作履歴', 'columnList': [S('new_name', '名前'), L('new_userid', 'ユーザー', 'systemuser'), S('new_operation', '操作', 50), M('new_detail', '詳細')]},
]

# (intersect, name, table1, column1, table2, column2): the N:N relationships
INTERSECT_LIST = [
    ('new_unit_new_facility', '区画の設備（中間テーブル）', 'new_unit', 'new_unitid', 'new_facility', 'new_facilityid'),
    ('new_contact_new_tag', '担当者のタグ（中間テーブル）', 'contact', 'contactid', 'new_tag', 'new_tagid'),
    ('new_systemuser_new_area', '担当エリア（中間テーブル）', 'systemuser', 'systemuserid', 'new_area', 'new_areaid'),
    ('new_account_new_site', '協力会社の担当拠点（中間テーブル）', 'account', 'accountid', 'new_site', 'new_siteid'),
]

# the option sets: name -> (isGlobal, [(value, label)])
CHOICE = {
    'team_teamtype': (False, [(0, '所有者'), (1, 'アクセス')]),
    'account_industrycode': (False, [(1, '不動産'), (2, '建設'), (3, '製造'), (4, '小売'), (5, 'サービス')]),
    'contact_gendercode': (False, [(1, '男性'), (2, '女性'), (3, '回答しない')]),
    'contact_preferredcontactmethodcode': (False, [(1, '指定なし'), (2, 'メール'), (3, '電話'), (4, '郵送')]),
    'new_structure': (True, [(1, '木造'), (2, '鉄骨造'), (3, '鉄筋コンクリート造'), (4, '鉄骨鉄筋コンクリート造')]),
    'new_unit_new_unittype': (False, [(1, '1K'), (2, '1LDK'), (3, '2LDK'), (4, '事務所'), (5, '倉庫')]),
    'new_facilitycategory': (True, [(1, '空調'), (2, '水回り'), (3, '電気'), (4, '防犯'), (5, '通信')]),
    'new_leasetype': (True, [(1, '普通借家'), (2, '定期借家'), (3, '事業用')]),
    'new_invoice_new_invoicestatus': (False, [(1, '下書き'), (2, '発行済み'), (3, '入金済み'), (4, '取消')]),
    'new_paymentmethod': (True, [(1, '振込'), (2, '口座振替'), (3, 'カード'), (4, '現金')]),
    'new_priority': (True, [(1, '低'), (2, '中'), (3, '高')]),
    'new_inspection_new_result': (False, [(1, '良好'), (2, '要観察'), (3, '要修繕')]),
    'new_meter_new_metertype': (False, [(1, '電気'), (2, '水道'), (3, 'ガス')]),
    **{f'{table}_statecode': (False, STATE_OPTION) for table in ('new_unit', 'new_lease', 'new_workorder')},
    **{f'{table}_statuscode': (False, STATUS_OPTION) for table in ('new_unit', 'new_lease', 'new_workorder')},
}

# what Cloud does otherwise: tables it renames (with the lookups naming them), columns it renames, a column
# it requires, a shorter text, option values of its own, tables it lacks
TARGET_TABLE_RENAME = {'new_lease': ('new_contract', '契約'), 'new_meterreading': ('new_reading', '検針値')}
TARGET_COLUMN_RENAME = {('new_lease', 'new_monthlyrent'): 'new_rentamount', ('new_meterreading', 'new_value'): 'new_readingvalue',
                        ('new_site', 'new_address'): 'new_location', ('new_leaseline', 'new_leaseid'): 'new_contractid',
                        ('new_invoice', 'new_leaseid'): 'new_contractid', ('new_document', 'new_leaseid'): 'new_contractid'}
TARGET_TABLE_LACKED = {'new_legacycode', 'new_auditlog'}
TARGET_CHOICE = {
    'new_unit_new_unittype': (False, [(1, '1K'), (2, '1LDK'), (3, '2LDK'), (4, '事務所'), (6, '店舗')]),  # no 倉庫
    'new_priority': (True, [(100000000, '低'), (100000001, '中'), (100000002, '高')]),  # its own values: mapped by label
}
URL_MAX_TARGET = 100


def _table(spec: dict, is_target: bool) -> dict:
    logical = spec['logical']
    name = spec['name']
    out_logical = logical
    if is_target and logical in TARGET_TABLE_RENAME:
        out_logical, name = TARGET_TABLE_RENAME[logical]
    column_list = [{**_col(f'{out_logical}id', name, 'Uniqueidentifier'), 'isPrimaryId': True}]
    for column in spec['columnList']:
        column = dict(column)
        if is_target:
            column['logical'] = TARGET_COLUMN_RENAME.get((logical, column['logical']), column['logical'])
            if column.get('targetList'):
                column['targetList'] = [TARGET_TABLE_RENAME.get(one, (one,))[0] for one in column['targetList']]
                column['navigation'] = column['logical']
            if logical == 'new_workorder' and column['logical'] == 'new_name':
                column['isRequired'] = True  # Cloud requires a subject
            if logical == 'new_document' and column['logical'] == 'new_url':
                column['maxLength'] = URL_MAX_TARGET
        column_list.append(column)
    if is_target and logical == 'new_lease':
        column_list.append(S('new_source', '移行元', 50, True))
    column_list.extend(AUDIT())
    return {'logical': out_logical, 'name': name, 'entitySet': f'{out_logical}s', 'primaryId': f'{out_logical}id', 'primaryName': spec.get('primaryName', 'new_name'),
            'isIntersect': False, 'isCustom': spec.get('isCustom', True), 'columnList': column_list, 'keyList': []}


def _intersect(intersect: str, name: str, t1: str, c1: str, t2: str, c2: str) -> dict:
    return {'logical': intersect, 'name': name, 'entitySet': f'{intersect}s', 'primaryId': f'{intersect}id', 'primaryName': None, 'isIntersect': True, 'isCustom': True,
            'columnList': [{**_col(c1, t1, 'Uniqueidentifier'), 'isRequired': True}, {**_col(c2, t2, 'Uniqueidentifier'), 'isRequired': True},
                           {**_col(f'{intersect}id', 'テーブル ID', 'Uniqueidentifier'), 'isPrimaryId': True}], 'keyList': []}


def medium_schema(db: str) -> dict:
    """the tables of Legacy (db legacy) or of Cloud (cloud), in the neutral form"""
    is_target = db == 'cloud'
    table_list = [_table(spec, is_target) for spec in TABLE_LIST if not (is_target and spec['logical'] in TARGET_TABLE_LACKED)]
    table_list += [_intersect(*one) for one in INTERSECT_LIST]
    choice = {**CHOICE, **(TARGET_CHOICE if is_target else {})}
    return {'format': SCHEMA_FORMAT, 'tableList': table_list,
            'choiceList': [{'name': name, 'isGlobal': is_global, 'optionList': [{'value': value, 'label': label} for value, label in option_list]}
                           for name, (is_global, option_list) in choice.items()],
            'relationshipManyToManyList': [{'schema': intersect, 'intersect': intersect, 'table1': t1, 'column1': c1, 'navigation1': intersect,
                                            'table2': t2, 'column2': c2, 'navigation2': intersect} for intersect, _, t1, c1, t2, c2 in INTERSECT_LIST]}


# ---------- the rows

SURNAME = ['佐藤', '鈴木', '高橋', '田中', '伊藤', '渡辺', '山本', '中村', '小林', '加藤', '吉田', '山田', '佐々木', '山口', '松本', '井上', '木村', '林', '清水', '森']
GIVEN = ['太郎', '花子', '一郎', '由紀', '健', '舞', '翔', '美咲', '大輔', '彩', '拓也', '恵', '誠', '真由美', '亮', '香織']
WORD_A = ['青葉', '白樺', '浜風', '中央', '北斗', '南星', '光陽', '山手', '新栄', '霞', '若葉', '藤見', '春日', '桜井', '緑']
WORD_B = ['商事', '建設', '物産', '工業', 'サービス', '不動産', '設備', '電機', '産業', '開発']
TOWN = ['中央', '本町', '栄', '緑ヶ丘', '桜台', '新町', '東山', '西原', '南が丘', '北野', '港', '旭町']
REGION = [('東日本', None), ('西日本', None), ('北部', 0), ('関東', 0), ('中部', 1), ('近畿', 1), ('九州', 1)]
FACILITY = ['エアコン', '床暖房', '浴室乾燥機', '温水洗浄便座', '宅配ボックス', 'オートロック', '防犯カメラ', 'インターネット', '光回線', 'IH コンロ', '食洗機', '太陽光発電']
CHARGE = [('賃料', 0.1), ('共益費', 0.1), ('駐車場', 0.1), ('水道光熱費', 0.1), ('更新料', 0.1), ('礼金', 0.1), ('仲介手数料', 0.1), ('清掃費', 0.1), ('鍵交換', 0.1), ('違約金', 0.0)]
CHECK_ITEM = ['外壁', '屋上防水', '給水設備', '排水設備', '消防設備', '非常照明', '昇降機', '駐輪場', '共用廊下', '集合ポスト', '受水槽', '電気設備', '外構', '植栽',
              '駐車場', 'エントランス', '防犯設備', '掲示板', 'ゴミ置場', '避難経路']

# how many rows of each table: about seven thousand in all
SIZE = {'account': 120, 'contact': 300, 'site': 30, 'building': 60, 'floor_per_building': 4, 'unit_per_floor': 2, 'lease': 400, 'leaseline_per_lease': 1,
        'invoice': 500, 'invoiceline_per_invoice': 1, 'payment': 400, 'workorder': 300, 'task_per_workorder': 1, 'inspection': 150, 'item_per_inspection': 2,
        'meter': 240, 'reading_per_meter': 2, 'document': 250, 'note': 200, 'unit_facility': 400, 'contact_tag': 400, 'account_site': 80, 'legacycode': 40, 'auditlog': 200}
# Cloud has the accounts of these indexes already, with the same ids: the last two changed since (conflicts)
ACCOUNT_IN_TARGET = list(range(10))
ACCOUNT_CHANGED = {8, 9}


def _guid(rng: random.Random) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


def _stamp(rng: random.Random, year_from: int = 2018, year_to: int = 2025) -> str:
    return f'{rng.randint(year_from, year_to)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}T{rng.randint(8, 19):02d}:{rng.choice([0, 15, 30, 45]):02d}:00+09:00'


def medium_rows() -> Dict[str, Dict[str, List[dict]]]:
    """{ legacy: { table: rows }, cloud: { table: rows } }: Legacy whole, and what Cloud has already"""
    rng = random.Random(MEDIUM_SEED)
    legacy: Dict[str, List[dict]] = {}
    cloud: Dict[str, List[dict]] = {}

    def audit(row: dict) -> dict:
        user = rng.choice(user_kept)
        return {**row, 'createdon': _stamp(rng), 'createdby': user['systemuserid'], 'modifiedby': user['systemuserid']}

    bu = [{'businessunitid': _guid(rng), 'name': name} for name in ('本社', '東日本支社', '西日本支社')]
    legacy['businessunit'] = bu
    cloud['businessunit'] = [{'businessunitid': _guid(rng), 'name': one['name']} for one in bu]
    user = []
    for index in range(24):
        surname, given = SURNAME[index % len(SURNAME)], GIVEN[index % len(GIVEN)]
        login = f'user{index + 1:02d}'
        user.append({'systemuserid': _guid(rng), 'domainname': f'CORP\\{login}', 'fullname': f'{surname} {given}', 'internalemailaddress': f'{login}@corp.local',
                     'businessunitid': bu[index % 3]['businessunitid'], 'new_employeeno': f'E{1000 + index}'})
    legacy['systemuser'] = user
    # Cloud has every user but the last, with ids of its own and their sign-in names as UPNs
    user_kept, user_lacked = user[:-1], user[-1]
    cloud['systemuser'] = [{'systemuserid': _guid(rng), 'domainname': one['domainname'].split('\\')[1] + '@example.com', 'fullname': one['fullname'],
                            'internalemailaddress': one['domainname'].split('\\')[1] + '@example.com', 'businessunitid': cloud['businessunit'][index % 3]['businessunitid']}
                           for index, one in enumerate(user_kept)]
    team = [{'teamid': _guid(rng), 'name': name, 'businessunitid': bu[index % 3]['businessunitid'], 'teamtype': 0}
            for index, name in enumerate(('管理一課', '管理二課', '営業一課', '営業二課', '保守', '経理'))]
    legacy['team'] = team
    cloud['team'] = [{'teamid': _guid(rng), 'name': one['name'], 'businessunitid': cloud['businessunit'][index % 3]['businessunitid'], 'teamtype': 0} for index, one in enumerate(team)]
    currency = [{'transactioncurrencyid': _guid(rng), 'currencyname': name, 'isocurrencycode': code, 'exchangerate': rate}
                for name, code, rate in (('日本円', 'JPY', 1.0), ('米ドル', 'USD', 0.0067), ('ユーロ', 'EUR', 0.0062))]
    legacy['transactioncurrency'] = currency
    cloud['transactioncurrency'] = [{**one, 'transactioncurrencyid': _guid(rng)} for one in currency]
    cloud_user_of = {one['systemuserid']: cloud['systemuser'][index]['systemuserid'] for index, one in enumerate(user_kept)}
    cloud_currency_of = {one['transactioncurrencyid']: cloud['transactioncurrency'][index]['transactioncurrencyid'] for index, one in enumerate(currency)}

    # accounts and contacts: a hierarchy of accounts, and the cycle (an account's main contact works for it)
    account = []
    for index in range(SIZE['account']):
        name = f'{WORD_A[index % len(WORD_A)]}{WORD_B[(index // len(WORD_A)) % len(WORD_B)]} 株式会社'
        row = audit({'accountid': _guid(rng), 'name': name, 'accountnumber': f'A{10000 + index}', 'industrycode': rng.randint(1, 5),
                     'telephone1': f'03-{1000 + index:04d}-{rng.randint(1000, 9999)}', 'address1_city': rng.choice(TOWN), 'revenue': float(rng.randrange(10, 900) * 1000000),
                     'transactioncurrencyid': currency[0]['transactioncurrencyid'], 'ownerid': rng.choice(user_kept)['systemuserid'], 'new_isvendor': index % 6 == 0})
        if index >= 20 and index % 4 == 0:
            row['parentaccountid'] = account[rng.randrange(10, 20)]['accountid']
        account.append(row)
    contact = []
    for index in range(SIZE['contact']):
        surname, given = rng.choice(SURNAME), rng.choice(GIVEN)
        contact.append(audit({'contactid': _guid(rng), 'lastname': surname, 'firstname': given, 'fullname': f'{surname} {given}', 'emailaddress1': f'person{index + 1:03d}@example.com',
                              'mobilephone': f'090-{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}', 'parentcustomerid': account[index % SIZE['account']]['accountid'],
                              'birthdate': _stamp(rng, 1955, 2000), 'gendercode': rng.randint(1, 3), 'preferredcontactmethodcode': rng.randint(1, 4),
                              'ownerid': rng.choice(user_kept)['systemuserid']}))
    for index, row in enumerate(account):
        if index not in ACCOUNT_IN_TARGET and index % 3:
            row['primarycontactid'] = contact[index]['contactid']
    legacy['account'] = account
    legacy['contact'] = contact
    # the accounts Cloud has already: as the migration would write them (its users and currencies), two changed since
    cloud['account'] = []
    for index in ACCOUNT_IN_TARGET:
        row = {key: value for key, value in account[index].items() if key not in ('createdby', 'modifiedby', 'parentaccountid', 'primarycontactid')}
        row['ownerid'] = cloud_user_of[row['ownerid']]
        row['transactioncurrencyid'] = cloud_currency_of[row['transactioncurrencyid']]
        if index in ACCOUNT_CHANGED:
            row['telephone1'] = '03-0000-0000'
        cloud['account'].append(row)

    # the places: regions in regions, areas, sites, buildings, floors, units
    region = []
    for name, parent in REGION:
        region.append(audit({'new_regionid': _guid(rng), 'new_name': name, 'new_code': f'R{len(region) + 1:02d}',
                             **({'new_parentregionid': region[parent]['new_regionid']} if parent is not None else {})}))
    legacy['new_region'] = region
    area = [audit({'new_areaid': _guid(rng), 'new_name': f'{TOWN[index % len(TOWN)]}エリア{index // len(TOWN) + 1}', 'new_code': f'AR{index + 1:03d}',
                   'new_regionid': region[2 + index % 5]['new_regionid']}) for index in range(20)]
    legacy['new_area'] = area
    site = [audit({'new_siteid': _guid(rng), 'new_name': f'{area[index % 20]["new_name"]} 拠点{index + 1}', 'new_areaid': area[index % 20]['new_areaid'],
                   'new_managerid': rng.choice(user_kept)['systemuserid'], 'new_teamid': team[index % 4]['teamid'],
                   'new_address': f'{rng.choice(TOWN)}{index % 9 + 1}-{index % 20 + 1}', 'new_opendate': _stamp(rng, 2005, 2020)}) for index in range(SIZE['site'])]
    legacy['new_site'] = site
    building = [audit({'new_buildingid': _guid(rng), 'new_name': f'{WORD_A[index % len(WORD_A)]}ビル{index + 1}', 'new_siteid': site[index % SIZE['site']]['new_siteid'],
                       'new_floorcount': SIZE['floor_per_building'], 'new_builtyear': rng.randint(1975, 2022), 'new_structure': rng.randint(1, 4)}) for index in range(SIZE['building'])]
    legacy['new_building'] = building
    floor = []
    for one in building:
        for level in range(1, SIZE['floor_per_building'] + 1):
            floor.append(audit({'new_floorid': _guid(rng), 'new_name': f'{one["new_name"]} {level}F', 'new_buildingid': one['new_buildingid'], 'new_level': level}))
    legacy['new_floor'] = floor
    unit = []
    for one in floor:
        for number in range(1, SIZE['unit_per_floor'] + 1):
            kind = rng.choice([1, 1, 2, 2, 3, 4])
            vacant = rng.random() < 0.2
            unit.append(audit({'new_unitid': _guid(rng), 'new_name': f'{one["new_name"]}-{number:02d}', 'new_floorid': one['new_floorid'],
                               'new_areasize': round(rng.uniform(18, 120), 2), 'new_unittype': kind, 'new_rent': float(rng.randrange(50, 400) * 1000),
                               'new_isvacant': vacant, 'statecode': 0, 'statuscode': 2 if vacant else 1}))
    # the last three units are warehouses, a type Cloud lacks: they fail, and nothing names them
    for row in unit[-3:]:
        row['new_unittype'] = 5
    legacy['new_unit'] = unit
    unit_used = unit[:-3]

    # masters found by code: Cloud has every facility and check item, six of the ten charge types, with ids of its own
    facility = [audit({'new_facilityid': _guid(rng), 'new_name': name, 'new_code': f'F{index + 1:02d}', 'new_category': 1 + index % 5}) for index, name in enumerate(FACILITY)]
    legacy['new_facility'] = facility
    # what Cloud has of a master is as Legacy has it (the time it was made too): found by code, the same
    cloud['new_facility'] = [{'new_facilityid': _guid(rng), **{key: one[key] for key in ('new_name', 'new_code', 'new_category', 'createdon')}} for one in facility]
    charge = [audit({'new_chargetypeid': _guid(rng), 'new_name': name, 'new_code': f'C{index + 1:02d}', 'new_taxrate': rate}) for index, (name, rate) in enumerate(CHARGE)]
    legacy['new_chargetype'] = charge
    cloud['new_chargetype'] = [{'new_chargetypeid': _guid(rng), **{key: one[key] for key in ('new_name', 'new_code', 'new_taxrate', 'createdon')}} for one in charge[:6]]
    check_item = [audit({'new_checklistitemid': _guid(rng), 'new_name': name, 'new_code': f'K{index + 1:02d}'}) for index, name in enumerate(CHECK_ITEM)]
    legacy['new_checklistitem'] = check_item
    cloud['new_checklistitem'] = [{'new_checklistitemid': _guid(rng), **{key: one[key] for key in ('new_name', 'new_code', 'createdon')}} for one in check_item]
    legacy['new_tag'] = [audit({'new_tagid': _guid(rng), 'new_name': name, 'new_color': color})
                         for name, color in (('重要', 'red'), ('新規', 'green'), ('長期', 'blue'), ('法人', 'gray'), ('個人', 'gray'), ('紹介', 'orange'), ('要フォロー', 'red'),
                                             ('VIP', 'gold'), ('外国籍', 'purple'), ('学生', 'teal'), ('高齢', 'brown'), ('ペット可', 'green'), ('保証会社', 'blue'),
                                             ('退去予定', 'gray'), ('更新予定', 'orange'))]

    # leases and what follows them: lines, invoices and their lines, payments, documents
    lease = []
    for index in range(SIZE['lease']):
        tenant = rng.choice(account)
        start = _stamp(rng, 2016, 2023)
        lease.append(audit({'new_leaseid': _guid(rng), 'new_name': f'L-{20000 + index}', 'new_unitid': unit_used[index % len(unit_used)]['new_unitid'],
                            'new_tenantid': tenant['accountid'], 'new_primarycontactid': rng.choice(contact)['contactid'],
                            **({'new_guarantorid': rng.choice(contact)['contactid']} if index % 3 == 0 else {}),
                            'new_startdate': start, 'new_enddate': f'{int(start[:4]) + 2}{start[4:]}', 'new_monthlyrent': float(rng.randrange(50, 400) * 1000),
                            'new_deposit': float(rng.randrange(1, 4) * 100000), 'transactioncurrencyid': currency[0]['transactioncurrencyid'], 'new_leasetype': rng.randint(1, 3),
                            'statecode': 0 if index % 7 else 1, 'statuscode': 1 if index % 7 else 3, 'ownerid': rng.choice(user_kept)['systemuserid']}))
    legacy['new_lease'] = lease
    legacy['new_leaseline'] = [audit({'new_leaselineid': _guid(rng), 'new_name': f'{one["new_name"]} 明細{line + 1}', 'new_leaseid': one['new_leaseid'],
                                      'new_chargetypeid': charge[line % len(charge)]['new_chargetypeid'], 'new_amount': one['new_monthlyrent']})
                               for one in lease for line in range(SIZE['leaseline_per_lease'])]
    invoice = []
    for index in range(SIZE['invoice']):
        one = lease[index % len(lease)]
        date = _stamp(rng, 2022, 2025)
        invoice.append(audit({'new_invoiceid': _guid(rng), 'new_name': f'INV-{30000 + index}', 'new_leaseid': one['new_leaseid'], 'new_accountid': one['new_tenantid'],
                              'new_invoicedate': date, 'new_duedate': date, 'new_total': one['new_monthlyrent'] * 1.1, 'transactioncurrencyid': currency[0]['transactioncurrencyid'],
                              'new_invoicestatus': rng.choice([2, 2, 3, 3, 3, 4])}))
    legacy['new_invoice'] = invoice
    legacy['new_invoiceline'] = [audit({'new_invoicelineid': _guid(rng), 'new_name': f'{one["new_name"]}-{line + 1}', 'new_invoiceid': one['new_invoiceid'],
                                        'new_chargetypeid': charge[(line + 1) % len(charge)]['new_chargetypeid'], 'new_amount': one['new_total'], 'new_quantity': 1})
                                 for one in invoice for line in range(SIZE['invoiceline_per_invoice'])]
    legacy['new_payment'] = [audit({'new_paymentid': _guid(rng), 'new_name': f'PAY-{40000 + index}', 'new_invoiceid': invoice[index % len(invoice)]['new_invoiceid'],
                                    'new_paydate': _stamp(rng, 2022, 2025), 'new_amount': invoice[index % len(invoice)]['new_total'], 'new_method': rng.randint(1, 4)})
                             for index in range(SIZE['payment'])]
    document = []
    for index in range(SIZE['document']):
        url = f'https://files.example.com/lease/{index:05d}.pdf'
        if index in (17, 61, 140, 222):
            url = 'https://files.example.com/archive/' + 'scanned-original/' * 6 + f'{index:05d}.pdf'  # longer than Cloud keeps: fails
        document.append(audit({'new_documentid': _guid(rng), 'new_name': f'契約書_{index:05d}.pdf', 'new_leaseid': lease[index % len(lease)]['new_leaseid'],
                               'new_filesize': rng.randint(20000, 3000000), 'new_url': url}))
    legacy['new_document'] = document

    # maintenance: work orders with their tasks (a task waiting for another) and notes, inspections
    workorder = []
    for index in range(SIZE['workorder']):
        workorder.append(audit({'new_workorderid': _guid(rng), 'new_name': f'{rng.choice(FACILITY)}の不具合 {index + 1}', 'new_unitid': rng.choice(unit_used)['new_unitid'],
                                'new_requestedbyid': rng.choice(contact)['contactid'], 'new_assignedtoid': rng.choice(user_kept)['systemuserid'],
                                **({'new_vendorid': account[(index * 6) % SIZE['account']]['accountid']} if index % 2 else {}),
                                'new_priority': rng.randint(1, 3), 'new_description': f'{rng.choice(TOWN)}の入居者より連絡。現地を確認のうえ対応。',
                                'new_reporteddate': _stamp(rng, 2022, 2025), 'statecode': 0 if index % 5 else 1, 'statuscode': 1 if index % 5 else 3}))
    # the last ones fail and nothing names them: two without the subject Cloud requires, one assigned to the user Cloud lacks
    workorder[-1]['new_name'] = ''
    workorder[-2]['new_name'] = ''
    workorder[-3]['new_assignedtoid'] = user_lacked['systemuserid']
    legacy['new_workorder'] = workorder
    workorder_used = workorder[:-3]
    task = []
    for one in workorder_used:
        for number in range(SIZE['task_per_workorder']):
            task.append(audit({'new_workordertaskid': _guid(rng), 'new_name': f'{one["new_name"]} 作業{number + 1}', 'new_workorderid': one['new_workorderid'],
                               **({'new_dependsonid': task[-1]['new_workordertaskid']} if task and len(task) % 3 else {}),
                               'new_hours': round(rng.uniform(0.5, 8), 1), 'new_isdone': rng.random() < 0.7}))
    legacy['new_workordertask'] = task
    legacy['new_note'] = [audit({'new_noteid': _guid(rng), 'new_name': f'連絡メモ {index + 1}', 'new_workorderid': workorder_used[index % len(workorder_used)]['new_workorderid'],
                                 'new_text': '入居者と日程を調整済み。'}) for index in range(SIZE['note'])]
    inspection = [audit({'new_inspectionid': _guid(rng), 'new_name': f'定期点検 {index + 1}', 'new_buildingid': building[index % SIZE['building']]['new_buildingid'],
                         'new_inspectorid': rng.choice(user_kept)['systemuserid'], 'new_inspectiondate': _stamp(rng, 2021, 2025), 'new_result': rng.randint(1, 3)})
                  for index in range(SIZE['inspection'])]
    legacy['new_inspection'] = inspection
    legacy['new_inspectionitem'] = [audit({'new_inspectionitemid': _guid(rng), 'new_name': f'{one["new_name"]}-{number + 1}', 'new_inspectionid': one['new_inspectionid'],
                                           'new_checklistitemid': check_item[(index + number) % len(check_item)]['new_checklistitemid'], 'new_ispassed': rng.random() < 0.85,
                                           'new_comment': '異常なし' if rng.random() < 0.8 else '経過観察'})
                                    for index, one in enumerate(inspection) for number in range(SIZE['item_per_inspection'])]
    meter = [audit({'new_meterid': _guid(rng), 'new_name': f'M-{50000 + index}', 'new_unitid': unit_used[index]['new_unitid'], 'new_metertype': 1 + index % 3})
             for index in range(SIZE['meter'])]
    legacy['new_meter'] = meter
    legacy['new_meterreading'] = [audit({'new_meterreadingid': _guid(rng), 'new_name': f'{one["new_name"]} {month + 1}月', 'new_meterid': one['new_meterid'],
                                         'new_readingdate': f'2025-{month + 1:02d}-25T10:00:00+09:00', 'new_value': round(rng.uniform(100, 9000), 1)})
                                  for one in meter for month in range(SIZE['reading_per_meter'])]
    legacy['new_campaign'] = [audit({'new_campaignid': _guid(rng), 'new_name': name, 'new_startdate': _stamp(rng, 2023, 2025), 'new_budget': float(budget)})
                              for name, budget in (('春の入居キャンペーン', 2000000), ('法人向け紹介', 1500000), ('学生向け', 800000), ('更新特典', 500000), ('秋の内覧会', 1200000), ('年末特別', 900000))]
    legacy['new_legacycode'] = [audit({'new_legacycodeid': _guid(rng), 'new_name': f'旧コード {index + 1}', 'new_code': f'OLD-{index:04d}', 'new_value': f'{rng.randint(0, 999)}'})
                                for index in range(SIZE['legacycode'])]
    legacy['new_auditlog'] = [audit({'new_auditlogid': _guid(rng), 'new_name': f'操作 {index + 1}', 'new_userid': rng.choice(user)['systemuserid'],
                                     'new_operation': rng.choice(['作成', '更新', '削除', '出力']), 'new_detail': '旧システムの操作履歴'}) for index in range(SIZE['auditlog'])]

    # the N:N relationships: each pair once, none naming what fails
    def pairs(left: List[dict], left_id: str, right: List[dict], right_id: str, count: int, column: Tuple[str, str], intersect: str) -> List[dict]:
        seen, out = set(), []
        while len(out) < count:
            a, b = rng.choice(left)[left_id], rng.choice(right)[right_id]
            if (a, b) in seen:
                continue
            seen.add((a, b))
            out.append({f'{intersect}id': _guid(rng), column[0]: a, column[1]: b})
        return out
    legacy['new_unit_new_facility'] = pairs(unit_used, 'new_unitid', facility, 'new_facilityid', SIZE['unit_facility'], ('new_unitid', 'new_facilityid'), 'new_unit_new_facility')
    legacy['new_contact_new_tag'] = pairs(contact, 'contactid', legacy['new_tag'], 'new_tagid', SIZE['contact_tag'], ('contactid', 'new_tagid'), 'new_contact_new_tag')
    legacy['new_systemuser_new_area'] = pairs(user_kept, 'systemuserid', area, 'new_areaid', 60, ('systemuserid', 'new_areaid'), 'new_systemuser_new_area')
    legacy['new_account_new_site'] = pairs([one for one in account if one['new_isvendor']], 'accountid', site, 'new_siteid', SIZE['account_site'],
                                           ('accountid', 'new_siteid'), 'new_account_new_site')
    return {'legacy': legacy, 'cloud': cloud}


# ---------- what a person decided in the migration plan, beyond what the names told

KEY_TABLE = {
    'systemuser': ([{'source': 'domainname', 'target': 'domainname', 'stepList': [{'op': 'upn', 'name': 'UPN', 'domainMap': {'CORP': 'example.com'}}]}],
                   'the users exist in Cloud: found by their sign-in name'),
    'businessunit': ([{'source': 'name', 'target': 'name'}], 'the business units exist in Cloud: found by name'),
    'team': ([{'source': 'name', 'target': 'name'}], 'the teams exist in Cloud: found by name'),
    'transactioncurrency': ([{'source': 'isocurrencycode', 'target': 'isocurrencycode'}], 'the currencies exist in Cloud: found by their ISO code'),
}
MASTER_TABLE = {'new_facility': 'Cloud has every facility, with ids of its own: found by code',
                'new_chargetype': 'Cloud has six of the ten charge types: found by code, the others created',
                'new_checklistitem': 'Cloud has every check item: found by code'}
LEFT_TABLE = {'new_legacycode': '移管対象外: codes of the old system, kept by no one', 'new_auditlog': '移管対象外: the history of the old system stays with it'}


def medium_plan_decide(project: Project, pid: str) -> None:
    """the decisions of a person: tables found by key, masters found by code, renamed tables mapped,
    the columns Cloud names otherwise, the constant Cloud requires, a length checked, tables left behind
    (the table maps of the plan are keyed by their source tables)"""
    from dmt.mig.mig_plan import MigPlan, plan_map_get, plan_map_propose, plan_map_set
    skip_created = {'process': 'skip', 'reason': 'createdon is written into it'}

    def entry_list_of(source: str, data: dict) -> List[dict]:
        out = []
        for entry in data.get('columnList') or []:
            entry = dict(entry)
            rename = TARGET_COLUMN_RENAME.get((source, entry.get('source')))
            if rename and entry.get('process') == 'undecided':
                entry.update({'target': rename, 'process': 'copy'})
            if entry.get('source') == 'overriddencreatedon':
                entry = {'source': 'overriddencreatedon', **skip_created}
            out.append(entry)
        return out

    for source, (match_list, note) in KEY_TABLE.items():
        one = plan_map_get(project, pid, source)['map']
        plan_map_set(project, pid, source, {**one, 'target': {'param': 'target', 'table': source}, 'match': 'key', 'write': 'none', 'note': note, 'matchColumnList': match_list,
                                            'columnList': [{'source': entry['source'], 'process': 'skip', 'reason': 'found, not migrated'} for entry in one.get('columnList') or []]})
    for source, (target, _) in TARGET_TABLE_RENAME.items():
        # a table Cloud names otherwise: taken into the plan, the columns proposed against it
        plan_map_set(project, pid, source, {'target': {'param': 'target', 'table': target}, 'columnList': []})
        plan_map_propose(project, pid, source)
    for one in MigPlan(project, pid).map_list():
        source = one['id']
        if source in KEY_TABLE or (one.get('match') or 'guid') == 'pair':
            continue
        data = {**one, 'columnList': entry_list_of(source, one)}
        if source in MASTER_TABLE:
            data.update({'match': 'key', 'write': 'create', 'note': MASTER_TABLE[source], 'matchColumnList': [{'source': 'new_code', 'target': 'new_code'}]})
        if source == 'new_lease':
            data['columnList'].append({'target': 'new_source', 'process': 'const', 'value': 'Legacy'})
            data['note'] = 'Cloud names the leases contracts, and says where each came from'
        if source == 'new_unit':
            # 倉庫 has nothing in Cloud: a person lets those units fail, to be handled by hand, rather than lose their type
            data['columnList'] = [{**entry, 'choiceMapInline': {**entry['choiceMapInline'], 'onMissing': 'fail',
                                                                'optionList': [one for one in entry['choiceMapInline']['optionList'] if one.get('target') is not None]}}
                                  if entry.get('source') == 'new_unittype' and entry.get('choiceMapInline') else entry for entry in data['columnList']]
        if source == 'new_document':
            data['columnList'] = [{**entry, 'stepList': [{'op': 'check-length', 'max': URL_MAX_TARGET, 'name': '桁数の確認'}]} if entry.get('source') == 'new_url' else entry
                                  for entry in data['columnList']]
        if source in LEFT_TABLE:
            data.update({'isSkipped': True, 'note': LEFT_TABLE[source]})
        left = [entry.get('source') for entry in data['columnList'] if entry.get('process') == 'undecided']
        if left and not data.get('isSkipped'):
            raise RuntimeError(f'the medium example left columns of {source} undecided: {left}')
        plan_map_set(project, pid, source, {key: value for key, value in data.items() if key not in ('id', 'expect')})


# ---------- what both sides went through after the migration, before it is checked

# Cloud is used from the day of the migration, and Legacy until the cutover: a check run some days later
# finds rows changed on either side, rows removed, a master registered twice, values Legacy took that the
# rules refuse. Each as (index of the row in medium_rows(), what changed); a handful of each, so the rows
# of a problem are a few dozen out of thousands, as a check finds them in practice.
AFTER_CLOUD_CHANGE = [
    # changed in Cloud by the people using it: different
    ('contact', 'contactid', 'contact', [(4, {'mobilephone': '080-1111-2222'}), (37, {'mobilephone': '080-3333-4444'}), (88, {'mobilephone': '080-5555-6666'}),
                                         (151, {'mobilephone': '080-7777-8888'}), (260, {'mobilephone': '080-9999-0000'})]),
    ('new_lease', 'new_leaseid', 'new_contract', [(12, {'new_rentamount': 98000.0}), (140, {'new_rentamount': 123000.0}), (333, {'new_rentamount': 76000.0})]),
    ('new_building', 'new_buildingid', 'new_building', [(7, {'new_name': '本館（旧名称）'})]),
]
# removed in Cloud: missing (two of the readings: their count differs too)
AFTER_CLOUD_REMOVE = [('new_note', 'new_noteid', 'new_note', [3, 71, 150]), ('new_payment', 'new_paymentid', 'new_payment', [20, 305]),
                      ('new_meterreading', 'new_meterreadingid', 'new_reading', [10, 11])]
# registered again in Cloud under a code it has: the masters found by code meet two rows (ambiguous)
AFTER_CLOUD_TWICE = [('new_facility', {'new_name': '駐輪場（重複登録）', 'new_code': 'F03', 'new_category': 3}),
                     ('new_chargetype', {'new_name': '共益費（重複登録）', 'new_code': 'C02', 'new_taxrate': 0.1})]
# changed in Legacy, still in use until the cutover: different, or not judged when what it took cannot be
# made into what Cloud keeps (a user moved to a domain the plan maps to nothing, an address longer than
# Cloud keeps)
AFTER_LEGACY_CHANGE = [
    ('account', 'accountid', [(25, {'telephone1': '03-4321-0001'}), (77, {'telephone1': '03-4321-0002'})]),
    ('systemuser', 'systemuserid', [(4, {'domainname': 'BRANCH\\user05'}), (13, {'domainname': 'BRANCH\\user14'})]),
    ('new_document', 'new_documentid', [(index, {'new_url': 'https://files.example.com/archive/' + 'moved-by-hand/' * 8 + f'{index:05d}.pdf'}) for index in (5, 90, 181)]),
]


def medium_after_migration(b, row: Dict[str, Dict[str, List[dict]]]) -> dict:
    """what both sides went through after the migration (AFTER_*), written as the people using them would:
    a count of each kind of change"""
    from dmt.driver.local import local_store_open
    legacy, cloud = (local_store_open(b.dir('local-db', side)) for side in ('source', 'target'))
    count = {'changed': 0, 'removed': 0, 'twice': 0, 'legacyChanged': 0}
    for table, primary, target, change_list in AFTER_CLOUD_CHANGE:
        for index, values in change_list:
            cloud.upsert(target, row['legacy'][table][index][primary], values, mode='update')
            count['changed'] += 1
    for table, primary, target, index_list in AFTER_CLOUD_REMOVE:
        for index in index_list:
            cloud.delete(target, row['legacy'][table][index][primary])
            count['removed'] += 1
    for table, values in AFTER_CLOUD_TWICE:
        cloud.upsert(table, None, values, mode='create')
        count['twice'] += 1
    for table, primary, change_list in AFTER_LEGACY_CHANGE:
        for index, values in change_list:
            legacy.upsert(table, row['legacy'][table][index][primary], values, mode='update')
            count['legacyChanged'] += 1
    return count


# ---------- the check

MEDIUM_CHECK_DESCRIPTION = 'Whether the rows of Legacy are in Cloud, and the same: every table the migration plan migrates, by its rules'
# what it says of itself after its first run (version 3, two lines), then with an empty line between them (version 4)
MEDIUM_CHECK_DESCRIPTION_AFTER = ('Whether the rows of Legacy are in Cloud, and the same, some days after the migration: every table the migration plan '
                                  'migrates, by its rules.\nOnly the users of the head office are checked; the mobile phones of the contacts are left to Cloud.')


def medium_check_create(project: Project, mig_plan_id: str, name_of) -> dict:
    """the migration check plan of the medium example: an action for every table the migration plan migrates, its rules taken
    from the table map (version 1, as derived); batches of 200 and the meter readings counted as well (version 2,
    reviewed); and one execution of version 2, run after the migration and what both sides went through since
    (medium_after_migration): most rows the same, a few of every other outcome, as a check finds it in practice.
    Then what a person changed after that run: two versions more (medium_check_revise)"""
    from dmt.check.check_exec import CheckExec, exec_create
    from dmt.check.check_plan import CheckPlan, plan_action_add, plan_create, plan_save, plan_update
    plan = plan_create(project, name_of('check'), MEDIUM_CHECK_DESCRIPTION, mig_plan=mig_plan_id)
    pid = plan['id']
    plan_update(project, pid, {'option': {'batchSize': 200}})
    plan_action_add(project, pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_meterreading'}, 'target': {'param': 'target', 'table': 'new_reading'}}})
    plan_save(project, pid, is_new_version=True, note='batches of 200, the meter readings counted as well')
    CheckPlan(project, pid).version_alias_set('v1', 'as derived')
    CheckPlan(project, pid).version_alias_set('v2', 'reviewed')
    execution = exec_create(project, pid, name_of('check execution'))
    CheckExec(project, execution['id']).run()
    medium_check_revise(project, pid)
    return {'plan': pid, 'exec': execution['id']}


def medium_check_revise(project: Project, pid: str) -> None:
    """What a person changed in the medium check plan after its first run, as the apis a person uses change it, saved as
    two more versions, so a comparison of any two of its versions shows each way two versions differ
    (doc/dmt_core_plan.md#two-versions-compared):

        version 3   alias "after the first run": the rules of the contacts written into the action, their mobile
                    phone no longer compared and their mail compared whatever its case (rules changed); the users
                    of the head office only (a filter added); the currencies taken out; the payments counted
                    (added); the notes counted instead of compared (another action of the same two tables: matched
                    by them); the counts run first (moved); the description and the batches changed
        version 4   the latest, read now: a change of spacing alone (the note of the users one space wider, an
                    empty line in the description)

    Version 2, which the execution of the example was made from, stays as it was"""
    from dmt.check.check_plan import CheckPlan, plan_action_add, plan_action_get, plan_action_inline, plan_action_remove, plan_action_set, plan_get, plan_save, plan_update
    from dmt_example.migration_small import check_action_by, check_note_spaced
    action_by = check_action_by(plan_get(project, pid))
    contact = plan_action_inline(project, pid, action_by['contact'])['action']
    for rule in contact['column']['columnList']:
        if rule.get('source') == 'mobilephone':
            rule.clear()
            rule.update({'source': 'mobilephone', 'compare': 'ignore', 'reason': 'kept up to date in Cloud by the people using it'})
        elif rule.get('source') == 'emailaddress1':
            rule.update({'compare': 'pipeline', 'stepList': [{'op': 'lower'}], 'targetStepList': [{'op': 'lower'}], 'note': 'the same address whatever its case'})
    plan_action_set(project, pid, action_by['contact'], contact)
    user = plan_action_get(project, pid, action_by['systemuser'])['action']
    user['filter'] = {'op': 'and', 'itemList': [{'column': 'domainname', 'op': 'starts-with', 'value': 'CORP\\'}]}
    user['note'] = 'the users of the head office: those moved to another domain are checked by hand'
    plan_action_set(project, pid, action_by['systemuser'], user)
    plan_action_remove(project, pid, action_by['transactioncurrency'])
    plan_action_remove(project, pid, action_by['new_note'])
    note_count = plan_action_add(project, pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_note'}, 'target': {'param': 'target', 'table': 'new_note'}}})['addedList'][0]
    payment_count = plan_action_add(project, pid, {'action': {'kind': 'row-count', 'source': {'param': 'source', 'table': 'new_payment'},
                                                              'target': {'param': 'target', 'table': 'new_payment'}}})['addedList'][0]
    plan_update(project, pid, {'description': MEDIUM_CHECK_DESCRIPTION_AFTER, 'option': {'batchSize': 500},
                               'actionIdList': [action_by['new_meterreading#count'], payment_count, note_count]})
    plan_save(project, pid, is_new_version=True, note='after the first run: the mobile phones of the contacts left to Cloud and their mail compared whatever its case, '
                                                      'the users of the head office only, the notes counted instead of compared, the payments counted, '
                                                      'the currencies taken out, the counts first, batches of 500')
    CheckPlan(project, pid).version_alias_set('v3', 'after the first run')
    check_note_spaced(project, pid, action_by['systemuser'])
    plan_update(project, pid, {'description': MEDIUM_CHECK_DESCRIPTION_AFTER.replace('\n', '\n\n', 1)})
    plan_save(project, pid, is_new_version=True, note='spacing alone')


# ---------- an instance

# what is of concern of Legacy, as a person would sort it: the places from a region down to a unit, and a
# lease with what follows it (doc/dmt_core_scope.md)
SCOPE_GROUP_LIST = [
    ('Places', 'From a region down to a unit: where everything else stands', ['new_region', 'new_area', 'new_site', 'new_building', 'new_floor', 'new_unit']),
    ('Leases', 'A lease and what follows it: its lines, invoices, payments, documents', ['new_unit', 'new_lease', 'new_leaseline', 'new_invoice', 'new_payment', 'new_document']),
]


def medium_scope_create(project: Project, database_id: str, b) -> None:
    """A table scope of the source database with two groups (a table may be in both: the unit a lease is
    of) and the option sets its tables use derived from it: what a real database of thousands of tables is
    narrowed with. (A migration order is planned by a person, in Migration order planning: what a plugin
    keeps is the workspace's, and no part of an example instance)"""
    from dmt.scope.scope_store import scope_create, scope_derive, scope_group_create
    name_by = {one['logical']: one['name'] for one in TABLE_LIST}
    scope = scope_create(project, database_id, 'table', b.name('lease business'), description='The places and the leases: what a check or a migration of the lease business is about')
    for name, description, logical_list in SCOPE_GROUP_LIST:
        scope_group_create(project, database_id, scope['id'], name, description, [{'logical': logical, 'name': name_by[logical]} for logical in logical_list])
    derived = scope_derive(project, database_id, scope['id'], 'both', name=b.name('lease business: option sets'))
    b.out.update({'scope': scope['id']})
    b.step('scope', f'{scope["id"]}: {sum(len(one[2]) for one in SCOPE_GROUP_LIST) - 1} tables of concern in {len(SCOPE_GROUP_LIST)} groups, {derived["itemCount"]} option sets derived')


def build(b) -> None:
    """an instance of the medium example (b: example-data/python/dmt_example/build.py ExampleBuild)"""
    from dmt.mig.mig_exec import MigExec, exec_create
    from dmt.mig.mig_plan import plan_create, plan_get, plan_save, plan_update
    project = b.project
    row = medium_rows()
    side_db = {'source': 'legacy', 'target': 'cloud'}
    for side, db in side_db.items():
        b.local_database(side, medium_schema(db), row[db])
    b.step('databases', f'{b.rel("local-db", "source")} ({len(row["legacy"])} tables, {sum(len(v) for v in row["legacy"].values())} rows), '
                        f'{b.rel("local-db", "target")} ({sum(len(v) for v in row["cloud"].values())} rows already)')
    label = {'source': 'Legacy', 'target': 'Cloud'}
    via = 'mock Web API' if b.is_webapi else 'local'
    database = {}
    for side in side_db:
        connection = b.connection(side, b.name(f'{label[side]} ({via})'), **({'option': {'bypassPlugin': True}} if b.is_webapi and side == 'target' else {}))
        database[side] = b.database(b.name(label[side]), f'A local database of the medium example: what it migrates {"from" if side == "source" else "to"}', [connection])
    pool = PoolStore(project).create({'name': b.name('accounts'), 'database': database['target'],
                                      'description': 'Four connections to the target, as four accounts would be: bound to an execution, they work side by side',
                                      'connectionList': [b.connection('target', b.name(f'account {index}')) for index in range(1, 5)]})
    b.step('pool', f'{pool["id"]}: {len(pool["connectionList"])} connections to the target')
    b.out.update({'database': database, 'pool': pool['id']})
    if b.is_webapi:
        b.step('next', f'serve the two databases (dmt local serve {b.rel("local-db", "source")[2:]} --port {b.port["source"]}, and the target on {b.port["target"]}), '
                       'scan them, then make a migration plan of them')
        return
    for side in side_db:
        known = DatabaseObject(project, database[side])
        scanned = known.scan_run('scan-all')
        known.scan_run('scan-choice-list', param={'scope': 'all', 'columns': True})
        b.step('scan', f'{label[side]}: {scanned["count"]} tables read, option sets with their columns')
    DatabaseObject(project, database['source']).canvas_create(b.name('leases'), 'A lease and what follows it: its lines, invoices, payments, documents.',
                                                              ['new_lease', 'new_leaseline', 'new_invoice', 'new_payment', 'new_document'])
    medium_scope_create(project, database['source'], b)
    source_table = [one['logical'] for one in TABLE_LIST] + [one[0] for one in INTERSECT_LIST]
    made = plan_create(project, database['source'], database['target'], b.name('migration'),
                       'Legacy into Cloud: places, accounts and contacts, leases and what follows them, maintenance; users, teams and masters found by key',
                       table_list=source_table)
    pid = made['id']
    medium_plan_decide(project, pid)
    plan_update(project, pid, {'option': {'rangeCount': 4, 'pageSize': 100, 'maxConcurrency': 6}})
    plan_save(project, pid, is_new_version=True, note='users, teams and masters found by key, renamed tables mapped, tables left behind')
    plan = plan_get(project, pid)
    compiled = plan['compiled']
    b.step('plan', f'{pid}: {len(source_table)} tables of Legacy, {len(LEFT_TABLE)} of them left behind; {len(compiled["actionList"])} actions in {len(compiled["groupList"])} groups, '
                   f'runnable: {plan["isRunnable"]}')
    b.out.update({'plan': pid})
    if not plan.get('isRunnable'):
        return
    # the migration run, so the check meets what a check meets in practice: Cloud after a migration
    execution = exec_create(project, pid, b.name('execution'), binding={'target': {'pool': pool['id']}})
    b.out['exec'] = execution['id']
    migration = MigExec(project, execution['id'])
    for step in migration.step_list():
        if step['kind'] == 'manual':
            migration.manual_done(step['id'])
    ran = migration.run({})
    count = migration.describe()['count']
    b.step('execution', f'{execution["id"]}: the target worked through the pool, run ({ran["reason"]}): {count["created"]} created, {count["same"]} the same, '
                        f'{count["conflict"]} in conflict, {count["failed"]} failed')
    after = medium_after_migration(b, row)
    b.step('after', f'since the migration: {after["changed"]} rows changed and {after["removed"]} removed in Cloud, {after["twice"]} masters registered twice there; '
                    f'{after["legacyChanged"]} rows changed in Legacy')
    check = medium_check_create(project, pid, b.name)
    b.out.update({'checkPlan': check['plan'], 'checkExec': check['exec']})
    b.step('check', f'{check["plan"]}: every migrated table looked for in Cloud, in 4 versions; its execution {check["exec"]} run from version 2 after the migration')
