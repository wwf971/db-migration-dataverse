//! The tables of the medium example (`example-data/python/dmt_example/migration_medium.py`, its first half): written once in a compact form, Legacy's
//! built from it and Cloud's from it with what Cloud does otherwise (two tables and some columns renamed, a column it
//! requires, a shorter text, option values of its own, two tables it lacks).

use serde_json::{Map, Value, json};

const SCHEMA_FORMAT: &str = "dmt.schema/1";
pub const URL_MAX_TARGET: i64 = 100;

fn col(logical: &str, name: &str, kind: &str, is_required: bool, max_length: Option<i64>, more: &[(&str, Value)]) -> Value {
    let mut out = Map::new();
    out.insert("logical".into(), json!(logical));
    out.insert("name".into(), json!(name));
    out.insert("type".into(), json!(kind));
    out.insert("isRequired".into(), json!(is_required));
    if kind == "String" || kind == "Memo" {
        out.insert("maxLength".into(), json!(max_length.unwrap_or(if kind == "String" { 100 } else { 2000 })));
    }
    for (key, value) in more {
        out.insert(key.to_string(), value.clone());
    }
    Value::Object(out)
}

fn s(logical: &str, name: &str, max_length: i64, is_required: bool) -> Value {
    col(logical, name, "String", is_required, Some(max_length), &[])
}

fn s100(logical: &str, name: &str) -> Value {
    s(logical, name, 100, false)
}

fn m(logical: &str, name: &str) -> Value {
    col(logical, name, "Memo", false, None, &[])
}

fn plain(logical: &str, name: &str, kind: &str) -> Value {
    col(logical, name, kind, false, None, &[])
}

fn p(logical: &str, name: &str, choice: &str) -> Value {
    p_of(logical, name, choice, "Picklist")
}

fn p_of(logical: &str, name: &str, choice: &str, kind: &str) -> Value {
    col(logical, name, kind, false, None, &[("choice", json!(choice))])
}

fn l(logical: &str, name: &str, target: &str, is_required: bool) -> Value {
    l_of(logical, name, target, is_required, "Lookup")
}

fn l_of(logical: &str, name: &str, target: &str, is_required: bool, kind: &str) -> Value {
    col(logical, name, kind, is_required, None, &[("targetList", json!([target])), ("navigation", json!(logical))])
}

fn with(mut column: Value, more: &[(&str, Value)]) -> Value {
    for (key, value) in more {
        column[*key] = value.clone();
    }
    column
}

/// statecode and statuscode of a table, with their option sets
fn state(table: &str) -> Vec<Value> {
    vec![
        with(p_of("statecode", "状態", &format!("{table}_statecode"), "State"), &[("isValidForCreate", json!(false))]),
        p_of("statuscode", "ステータス理由", &format!("{table}_statuscode"), "Status"),
    ]
}

/// what the platform writes on every table: the time and the user of its making and of its last change
fn audit() -> Vec<Value> {
    let fixed = [("isValidForCreate", json!(false)), ("isValidForUpdate", json!(false))];
    vec![
        with(plain("createdon", "Created On", "DateTime"), &fixed),
        with(plain("modifiedon", "Modified On", "DateTime"), &fixed),
        with(plain("overriddencreatedon", "Record Created On", "DateTime"), &[("isValidForUpdate", json!(false))]),
        with(l("createdby", "Created By", "systemuser", false), &fixed),
        with(l("modifiedby", "Modified By", "systemuser", false), &fixed),
    ]
}

/// a table of Legacy: logical, name, primaryName, isCustom, its columns
pub struct TableSpec {
    pub logical: &'static str,
    pub name: &'static str,
    pub primary_name: Option<&'static str>,
    pub is_custom: bool,
    pub column_list: Vec<Value>,
}

fn spec(logical: &'static str, name: &'static str, column_list: Vec<Value>) -> TableSpec {
    TableSpec { logical, name, primary_name: None, is_custom: true, column_list }
}

fn system(logical: &'static str, name: &'static str, primary_name: &'static str, column_list: Vec<Value>) -> TableSpec {
    TableSpec { logical, name, primary_name: Some(primary_name), is_custom: false, column_list }
}

fn chain(list: Vec<Vec<Value>>) -> Vec<Value> {
    list.into_iter().flatten().collect()
}

pub fn table_list() -> Vec<TableSpec> {
    vec![
        system("businessunit", "部署", "name", vec![s("name", "部署名", 160, true)]),
        system(
            "systemuser",
            "ユーザー",
            "fullname",
            vec![s("domainname", "ユーザー名", 100, true), s100("fullname", "氏名"), s100("internalemailaddress", "メール"), l("businessunitid", "部署", "businessunit", false), s("new_employeeno", "社員番号", 20, false)],
        ),
        system("team", "チーム", "name", vec![s("name", "チーム名", 160, true), l("businessunitid", "部署", "businessunit", false), p("teamtype", "チームの種類", "team_teamtype")]),
        system("transactioncurrency", "通貨", "currencyname", vec![s100("currencyname", "通貨名"), s("isocurrencycode", "通貨コード", 5, true), plain("exchangerate", "為替レート", "Decimal")]),
        system(
            "account",
            "取引先企業",
            "name",
            vec![
                s("name", "取引先企業名", 160, true),
                s("accountnumber", "取引先番号", 20, false),
                l("parentaccountid", "親取引先企業", "account", false),
                l("primarycontactid", "取引先担当者（主）", "contact", false),
                p("industrycode", "業種", "account_industrycode"),
                s("telephone1", "電話番号", 50, false),
                s("address1_city", "市区町村", 80, false),
                plain("revenue", "年間売上", "Money"),
                l("transactioncurrencyid", "通貨", "transactioncurrency", false),
                l_of("ownerid", "所有者", "systemuser", false, "Owner"),
                plain("new_isvendor", "協力会社", "Boolean"),
            ],
        ),
        system(
            "contact",
            "取引先担当者",
            "fullname",
            vec![
                s("lastname", "姓", 50, true),
                s("firstname", "名", 50, false),
                s("fullname", "氏名", 160, false),
                s100("emailaddress1", "メール"),
                s("mobilephone", "携帯電話", 50, false),
                l_of("parentcustomerid", "所属企業", "account", false, "Customer"),
                plain("birthdate", "生年月日", "DateTime"),
                p("gendercode", "性別", "contact_gendercode"),
                p("preferredcontactmethodcode", "連絡方法", "contact_preferredcontactmethodcode"),
                l_of("ownerid", "所有者", "systemuser", false, "Owner"),
            ],
        ),
        spec("new_region", "地域", vec![s("new_name", "地域名", 100, true), s("new_code", "地域コード", 10, false), l("new_parentregionid", "上位地域", "new_region", false)]),
        spec("new_area", "エリア", vec![s("new_name", "エリア名", 100, true), s("new_code", "エリアコード", 10, false), l("new_regionid", "地域", "new_region", true)]),
        spec(
            "new_site",
            "拠点",
            vec![
                s("new_name", "拠点名", 100, true),
                l("new_areaid", "エリア", "new_area", true),
                l("new_managerid", "管理者", "systemuser", false),
                l("new_teamid", "担当チーム", "team", false),
                s("new_address", "所在地", 200, false),
                plain("new_opendate", "開設日", "DateTime"),
            ],
        ),
        spec(
            "new_building",
            "建物",
            vec![s("new_name", "建物名", 100, true), l("new_siteid", "拠点", "new_site", true), plain("new_floorcount", "階数", "Integer"), plain("new_builtyear", "竣工年", "Integer"), p("new_structure", "構造", "new_structure")],
        ),
        spec("new_floor", "フロア", vec![s("new_name", "フロア名", 100, true), l("new_buildingid", "建物", "new_building", true), plain("new_level", "階", "Integer")]),
        spec(
            "new_unit",
            "区画",
            chain(vec![
                vec![
                    s("new_name", "区画名", 100, true),
                    l("new_floorid", "フロア", "new_floor", true),
                    plain("new_areasize", "面積（㎡）", "Decimal"),
                    p("new_unittype", "区画の種類", "new_unit_new_unittype"),
                    plain("new_rent", "賃料", "Money"),
                    plain("new_isvacant", "空室", "Boolean"),
                ],
                state("new_unit"),
            ]),
        ),
        spec("new_facility", "設備", vec![s("new_name", "設備名", 100, true), s("new_code", "設備コード", 10, true), p("new_category", "設備分類", "new_facilitycategory")]),
        spec("new_tag", "タグ", vec![s("new_name", "タグ名", 100, true), s("new_color", "色", 20, false)]),
        spec("new_chargetype", "費目", vec![s("new_name", "費目名", 100, true), s("new_code", "費目コード", 10, true), plain("new_taxrate", "税率", "Decimal")]),
        spec(
            "new_lease",
            "賃貸契約",
            chain(vec![
                vec![
                    s("new_name", "契約番号", 100, true),
                    l("new_unitid", "区画", "new_unit", true),
                    l("new_tenantid", "契約企業", "account", true),
                    l("new_primarycontactid", "契約担当者", "contact", false),
                    l("new_guarantorid", "保証人", "contact", false),
                    plain("new_startdate", "開始日", "DateTime"),
                    plain("new_enddate", "終了日", "DateTime"),
                    plain("new_monthlyrent", "月額賃料", "Money"),
                    plain("new_deposit", "敷金", "Money"),
                    l("transactioncurrencyid", "通貨", "transactioncurrency", false),
                    p("new_leasetype", "契約種別", "new_leasetype"),
                ],
                state("new_lease"),
                vec![l_of("ownerid", "所有者", "systemuser", false, "Owner")],
            ]),
        ),
        spec(
            "new_leaseline",
            "契約明細",
            vec![s("new_name", "明細名", 100, true), l("new_leaseid", "賃貸契約", "new_lease", true), l("new_chargetypeid", "費目", "new_chargetype", false), plain("new_amount", "金額", "Money")],
        ),
        spec(
            "new_invoice",
            "請求",
            vec![
                s("new_name", "請求番号", 100, true),
                l("new_leaseid", "賃貸契約", "new_lease", true),
                l("new_accountid", "請求先", "account", false),
                plain("new_invoicedate", "請求日", "DateTime"),
                plain("new_duedate", "支払期日", "DateTime"),
                plain("new_total", "請求額", "Money"),
                l("transactioncurrencyid", "通貨", "transactioncurrency", false),
                p("new_invoicestatus", "請求状況", "new_invoice_new_invoicestatus"),
            ],
        ),
        spec(
            "new_invoiceline",
            "請求明細",
            vec![s100("new_name", "明細名"), l("new_invoiceid", "請求", "new_invoice", true), l("new_chargetypeid", "費目", "new_chargetype", false), plain("new_amount", "金額", "Money"), plain("new_quantity", "数量", "Integer")],
        ),
        spec(
            "new_payment",
            "入金",
            vec![s100("new_name", "入金番号"), l("new_invoiceid", "請求", "new_invoice", true), plain("new_paydate", "入金日", "DateTime"), plain("new_amount", "入金額", "Money"), p("new_method", "入金方法", "new_paymentmethod")],
        ),
        spec(
            "new_workorder",
            "作業依頼",
            chain(vec![
                vec![
                    s100("new_name", "件名"),
                    l("new_unitid", "区画", "new_unit", false),
                    l("new_requestedbyid", "依頼者", "contact", false),
                    l("new_assignedtoid", "担当者", "systemuser", false),
                    l("new_vendorid", "協力会社", "account", false),
                    p("new_priority", "優先度", "new_priority"),
                    m("new_description", "内容"),
                    plain("new_reporteddate", "受付日", "DateTime"),
                ],
                state("new_workorder"),
            ]),
        ),
        spec(
            "new_workordertask",
            "作業タスク",
            vec![
                s("new_name", "タスク名", 100, true),
                l("new_workorderid", "作業依頼", "new_workorder", true),
                l("new_dependsonid", "先行タスク", "new_workordertask", false),
                plain("new_hours", "作業時間", "Decimal"),
                plain("new_isdone", "完了", "Boolean"),
            ],
        ),
        spec("new_checklistitem", "点検項目", vec![s("new_name", "点検項目名", 100, true), s("new_code", "項目コード", 10, true)]),
        spec(
            "new_inspection",
            "点検",
            vec![
                s("new_name", "点検名", 100, true),
                l("new_buildingid", "建物", "new_building", true),
                l("new_inspectorid", "点検者", "systemuser", false),
                plain("new_inspectiondate", "点検日", "DateTime"),
                p("new_result", "結果", "new_inspection_new_result"),
            ],
        ),
        spec(
            "new_inspectionitem",
            "点検結果",
            vec![
                s100("new_name", "名前"),
                l("new_inspectionid", "点検", "new_inspection", true),
                l("new_checklistitemid", "点検項目", "new_checklistitem", false),
                plain("new_ispassed", "合格", "Boolean"),
                s("new_comment", "コメント", 200, false),
            ],
        ),
        spec("new_meter", "メーター", vec![s("new_name", "メーター番号", 100, true), l("new_unitid", "区画", "new_unit", true), p("new_metertype", "種類", "new_meter_new_metertype")]),
        spec("new_meterreading", "検針", vec![s100("new_name", "名前"), l("new_meterid", "メーター", "new_meter", true), plain("new_readingdate", "検針日", "DateTime"), plain("new_value", "指示数", "Decimal")]),
        spec(
            "new_document",
            "文書",
            vec![s("new_name", "ファイル名", 100, true), l("new_leaseid", "賃貸契約", "new_lease", false), plain("new_filesize", "サイズ", "Integer"), s("new_url", "保存先", 200, false)],
        ),
        spec("new_note", "メモ", vec![s100("new_name", "件名"), l("new_workorderid", "作業依頼", "new_workorder", true), m("new_text", "本文")]),
        spec("new_campaign", "キャンペーン", vec![s("new_name", "キャンペーン名", 100, true), plain("new_startdate", "開始日", "DateTime"), plain("new_budget", "予算", "Money")]),
        spec("new_legacycode", "旧コード", vec![s100("new_name", "名前"), s("new_code", "コード", 20, false), s("new_value", "値", 200, false)]),
        spec("new_auditlog", "操作履歴", vec![s100("new_name", "名前"), l("new_userid", "ユーザー", "systemuser", false), s("new_operation", "操作", 50, false), m("new_detail", "詳細")]),
    ]
}

/// (intersect, name, table1, column1, table2, column2): the N:N relationships
pub const INTERSECT_LIST: [(&str, &str, &str, &str, &str, &str); 4] = [
    ("new_unit_new_facility", "区画の設備（中間テーブル）", "new_unit", "new_unitid", "new_facility", "new_facilityid"),
    ("new_contact_new_tag", "担当者のタグ（中間テーブル）", "contact", "contactid", "new_tag", "new_tagid"),
    ("new_systemuser_new_area", "担当エリア（中間テーブル）", "systemuser", "systemuserid", "new_area", "new_areaid"),
    ("new_account_new_site", "協力会社の担当拠点（中間テーブル）", "account", "accountid", "new_site", "new_siteid"),
];

const STATE_OPTION: [(i64, &str); 2] = [(0, "有効"), (1, "無効")];
const STATUS_OPTION: [(i64, &str); 4] = [(1, "有効"), (2, "保留"), (3, "終了"), (4, "取消")];

/// the option sets: name, isGlobal, its options
fn choice_list() -> Vec<(String, bool, Vec<(i64, &'static str)>)> {
    let mut out: Vec<(String, bool, Vec<(i64, &'static str)>)> = vec![
        ("team_teamtype".into(), false, vec![(0, "所有者"), (1, "アクセス")]),
        ("account_industrycode".into(), false, vec![(1, "不動産"), (2, "建設"), (3, "製造"), (4, "小売"), (5, "サービス")]),
        ("contact_gendercode".into(), false, vec![(1, "男性"), (2, "女性"), (3, "回答しない")]),
        ("contact_preferredcontactmethodcode".into(), false, vec![(1, "指定なし"), (2, "メール"), (3, "電話"), (4, "郵送")]),
        ("new_structure".into(), true, vec![(1, "木造"), (2, "鉄骨造"), (3, "鉄筋コンクリート造"), (4, "鉄骨鉄筋コンクリート造")]),
        ("new_unit_new_unittype".into(), false, vec![(1, "1K"), (2, "1LDK"), (3, "2LDK"), (4, "事務所"), (5, "倉庫")]),
        ("new_facilitycategory".into(), true, vec![(1, "空調"), (2, "水回り"), (3, "電気"), (4, "防犯"), (5, "通信")]),
        ("new_leasetype".into(), true, vec![(1, "普通借家"), (2, "定期借家"), (3, "事業用")]),
        ("new_invoice_new_invoicestatus".into(), false, vec![(1, "下書き"), (2, "発行済み"), (3, "入金済み"), (4, "取消")]),
        ("new_paymentmethod".into(), true, vec![(1, "振込"), (2, "口座振替"), (3, "カード"), (4, "現金")]),
        ("new_priority".into(), true, vec![(1, "低"), (2, "中"), (3, "高")]),
        ("new_inspection_new_result".into(), false, vec![(1, "良好"), (2, "要観察"), (3, "要修繕")]),
        ("new_meter_new_metertype".into(), false, vec![(1, "電気"), (2, "水道"), (3, "ガス")]),
    ];
    for table in ["new_unit", "new_lease", "new_workorder"] {
        out.push((format!("{table}_statecode"), false, STATE_OPTION.to_vec()));
    }
    for table in ["new_unit", "new_lease", "new_workorder"] {
        out.push((format!("{table}_statuscode"), false, STATUS_OPTION.to_vec()));
    }
    out
}

/// what Cloud does otherwise: tables it renames (with the lookups naming them), columns it renames
pub const TARGET_TABLE_RENAME: [(&str, &str, &str); 2] = [("new_lease", "new_contract", "契約"), ("new_meterreading", "new_reading", "検針値")];
pub const TARGET_COLUMN_RENAME: [((&str, &str), &str); 6] = [
    (("new_lease", "new_monthlyrent"), "new_rentamount"),
    (("new_meterreading", "new_value"), "new_readingvalue"),
    (("new_site", "new_address"), "new_location"),
    (("new_leaseline", "new_leaseid"), "new_contractid"),
    (("new_invoice", "new_leaseid"), "new_contractid"),
    (("new_document", "new_leaseid"), "new_contractid"),
];
const TARGET_TABLE_LACKED: [&str; 2] = ["new_legacycode", "new_auditlog"];

pub fn table_renamed(logical: &str) -> Option<(&'static str, &'static str)> {
    TARGET_TABLE_RENAME.iter().find(|one| one.0 == logical).map(|one| (one.1, one.2))
}

pub fn column_renamed(table: &str, column: &str) -> Option<&'static str> {
    TARGET_COLUMN_RENAME.iter().find(|one| one.0 == (table, column)).map(|one| one.1)
}

fn table_of(spec: &TableSpec, is_target: bool) -> Value {
    let (out_logical, name) = match table_renamed(spec.logical).filter(|_| is_target) {
        Some((logical, name)) => (logical.to_string(), name.to_string()),
        None => (spec.logical.to_string(), spec.name.to_string()),
    };
    let mut column_list = vec![with(col(&format!("{out_logical}id"), &name, "Uniqueidentifier", false, None, &[]), &[("isPrimaryId", json!(true))])];
    for column in &spec.column_list {
        let mut column = column.clone();
        if is_target {
            let logical = dmt_base::value::text_at(&column, "logical").to_string();
            let renamed = column_renamed(spec.logical, &logical).map(str::to_string).unwrap_or(logical);
            column["logical"] = json!(renamed);
            if let Some(target_list) = column.get("targetList").and_then(Value::as_array).filter(|list| !list.is_empty()).cloned() {
                column["targetList"] = Value::Array(
                    target_list.iter().map(|one| { let one = dmt_base::value::text_of(one); json!(table_renamed(&one).map(|found| found.0.to_string()).unwrap_or(one)) }).collect(),
                );
                column["navigation"] = column["logical"].clone();
            }
            if spec.logical == "new_workorder" && column["logical"] == "new_name" {
                // Cloud requires a subject
                column["isRequired"] = json!(true);
            }
            if spec.logical == "new_document" && column["logical"] == "new_url" {
                column["maxLength"] = json!(URL_MAX_TARGET);
            }
        }
        column_list.push(column);
    }
    if is_target && spec.logical == "new_lease" {
        column_list.push(s("new_source", "移行元", 50, true));
    }
    column_list.extend(audit());
    json!({
        "logical": out_logical, "name": name, "entitySet": format!("{out_logical}s"), "primaryId": format!("{out_logical}id"), "primaryName": spec.primary_name.unwrap_or("new_name"),
        "isIntersect": false, "isCustom": spec.is_custom, "columnList": column_list, "keyList": [],
    })
}

fn intersect_of(intersect: &str, name: &str, table1: &str, column1: &str, table2: &str, column2: &str) -> Value {
    json!({
        "logical": intersect, "name": name, "entitySet": format!("{intersect}s"), "primaryId": format!("{intersect}id"), "primaryName": null, "isIntersect": true, "isCustom": true,
        "columnList": [
            with(col(column1, table1, "Uniqueidentifier", false, None, &[]), &[("isRequired", json!(true))]),
            with(col(column2, table2, "Uniqueidentifier", false, None, &[]), &[("isRequired", json!(true))]),
            with(col(&format!("{intersect}id"), "テーブル ID", "Uniqueidentifier", false, None, &[]), &[("isPrimaryId", json!(true))]),
        ],
        "keyList": [],
    })
}

/// the tables of Legacy (legacy) or of Cloud (cloud), in the neutral form
pub fn medium_schema(db: &str) -> Value {
    let is_target = db == "cloud";
    let mut table_list: Vec<Value> = table_list().iter().filter(|spec| !(is_target && TARGET_TABLE_LACKED.contains(&spec.logical))).map(|spec| table_of(spec, is_target)).collect();
    table_list.extend(INTERSECT_LIST.iter().map(|one| intersect_of(one.0, one.1, one.2, one.3, one.4, one.5)));
    let mut choice = choice_list();
    if is_target {
        for (name, is_global, option_list) in [
            // no 倉庫
            ("new_unit_new_unittype", false, vec![(1, "1K"), (2, "1LDK"), (3, "2LDK"), (4, "事務所"), (6, "店舗")]),
            // its own values: mapped by label
            ("new_priority", true, vec![(100000000, "低"), (100000001, "中"), (100000002, "高")]),
        ] {
            if let Some(found) = choice.iter_mut().find(|one| one.0 == name) {
                *found = (name.to_string(), is_global, option_list);
            }
        }
    }
    let choice_list: Vec<Value> = choice
        .iter()
        .map(|(name, is_global, option_list)| json!({ "name": name, "isGlobal": is_global, "optionList": option_list.iter().map(|(value, label)| json!({ "value": value, "label": label })).collect::<Vec<_>>() }))
        .collect();
    let relation_list: Vec<Value> = INTERSECT_LIST
        .iter()
        .map(|(intersect, _, table1, column1, table2, column2)| {
            json!({ "schema": intersect, "intersect": intersect, "table1": table1, "column1": column1, "navigation1": intersect, "table2": table2, "column2": column2, "navigation2": intersect })
        })
        .collect();
    json!({ "format": SCHEMA_FORMAT, "tableList": table_list, "choiceList": choice_list, "relationshipManyToManyList": relation_list })
}
