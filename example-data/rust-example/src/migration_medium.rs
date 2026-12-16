//! The medium example (`example-data/python/dmt_example/migration_medium.py`, doc/dmt_impl_example.md#the-medium-example): thirty-six tables of a
//! facility and lease business and several thousand rows, so a migration and a check meet what a real database has.
//! Its tables: `migration_medium_table.rs`. The rows are seeded as python seeds them (dmt-base `py_random.rs`): every python
//! call drawing a number is drawn here in the same order, so the rows are the same.
//!
//! ```text
//! medium_rows            Legacy whole, and what Cloud has already
//! medium_plan_decide     what a person decided in the migration plan beyond what the names told
//! medium_after_migration what both sides went through after the migration, before it is checked
//! medium_check_create    the check of every migrated table, in versions, its second run
//! medium_check_revise    what a person changed in it after that run: two versions more
//! medium_scope_create    a scope of the lease business with its groups
//! build                  an instance
//! ```

use serde_json::{Map, Value, json};

use dmt_base::error::{Error, Result};
use dmt_base::py_random::{PyRandom, py_round};
use dmt_base::value::{list_at, text_at, text_of};

use crate::instance::ExampleBuild;
use crate::migration_medium_table::{INTERSECT_LIST, TARGET_TABLE_RENAME, URL_MAX_TARGET, column_renamed, medium_schema, table_list};
use crate::migration_small::{TableRows, guid, row_count_of};

const MEDIUM_SEED: u128 = 11;
const SURNAME: [&str; 20] = ["佐藤", "鈴木", "高橋", "田中", "伊藤", "渡辺", "山本", "中村", "小林", "加藤", "吉田", "山田", "佐々木", "山口", "松本", "井上", "木村", "林", "清水", "森"];
const GIVEN: [&str; 16] = ["太郎", "花子", "一郎", "由紀", "健", "舞", "翔", "美咲", "大輔", "彩", "拓也", "恵", "誠", "真由美", "亮", "香織"];
const WORD_A: [&str; 15] = ["青葉", "白樺", "浜風", "中央", "北斗", "南星", "光陽", "山手", "新栄", "霞", "若葉", "藤見", "春日", "桜井", "緑"];
const WORD_B: [&str; 10] = ["商事", "建設", "物産", "工業", "サービス", "不動産", "設備", "電機", "産業", "開発"];
const TOWN: [&str; 12] = ["中央", "本町", "栄", "緑ヶ丘", "桜台", "新町", "東山", "西原", "南が丘", "北野", "港", "旭町"];
const REGION: [(&str, Option<usize>); 7] = [("東日本", None), ("西日本", None), ("北部", Some(0)), ("関東", Some(0)), ("中部", Some(1)), ("近畿", Some(1)), ("九州", Some(1))];
const FACILITY: [&str; 12] = ["エアコン", "床暖房", "浴室乾燥機", "温水洗浄便座", "宅配ボックス", "オートロック", "防犯カメラ", "インターネット", "光回線", "IH コンロ", "食洗機", "太陽光発電"];
const CHARGE: [(&str, f64); 10] =
    [("賃料", 0.1), ("共益費", 0.1), ("駐車場", 0.1), ("水道光熱費", 0.1), ("更新料", 0.1), ("礼金", 0.1), ("仲介手数料", 0.1), ("清掃費", 0.1), ("鍵交換", 0.1), ("違約金", 0.0)];
const CHECK_ITEM: [&str; 20] = [
    "外壁", "屋上防水", "給水設備", "排水設備", "消防設備", "非常照明", "昇降機", "駐輪場", "共用廊下", "集合ポスト", "受水槽", "電気設備", "外構", "植栽", "駐車場", "エントランス", "防犯設備", "掲示板", "ゴミ置場", "避難経路",
];
const TAG: [(&str, &str); 15] = [
    ("重要", "red"), ("新規", "green"), ("長期", "blue"), ("法人", "gray"), ("個人", "gray"), ("紹介", "orange"), ("要フォロー", "red"), ("VIP", "gold"), ("外国籍", "purple"), ("学生", "teal"), ("高齢", "brown"),
    ("ペット可", "green"), ("保証会社", "blue"), ("退去予定", "gray"), ("更新予定", "orange"),
];
const CAMPAIGN: [(&str, i64); 6] = [("春の入居キャンペーン", 2000000), ("法人向け紹介", 1500000), ("学生向け", 800000), ("更新特典", 500000), ("秋の内覧会", 1200000), ("年末特別", 900000)];

// how many rows of each table: about seven thousand in all
const ACCOUNT: usize = 120;
const CONTACT: usize = 300;
const SITE: usize = 30;
const BUILDING: usize = 60;
const FLOOR_PER_BUILDING: i64 = 4;
const UNIT_PER_FLOOR: i64 = 2;
const LEASE: usize = 400;
const LEASELINE_PER_LEASE: usize = 1;
const INVOICE: usize = 500;
const INVOICELINE_PER_INVOICE: usize = 1;
const PAYMENT: usize = 400;
const WORKORDER: usize = 300;
const TASK_PER_WORKORDER: usize = 1;
const INSPECTION: usize = 150;
const ITEM_PER_INSPECTION: usize = 2;
const METER: usize = 240;
const READING_PER_METER: usize = 2;
const DOCUMENT: usize = 250;
const NOTE: usize = 200;
const UNIT_FACILITY: usize = 400;
const CONTACT_TAG: usize = 400;
const ACCOUNT_SITE: usize = 80;
const LEGACYCODE: usize = 40;
const AUDITLOG: usize = 200;
/// Cloud has the accounts of these indexes already, with the same ids: the last two changed since (conflicts)
const ACCOUNT_IN_TARGET: std::ops::Range<usize> = 0..10;
const ACCOUNT_CHANGED: [usize; 2] = [8, 9];

type Row = Map<String, Value>;

fn row(pair_list: Vec<(&str, Value)>) -> Row {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

fn id_of(one: &Row, key: &str) -> Value {
    one.get(key).cloned().unwrap_or(Value::Null)
}

fn stamp(random: &mut PyRandom, year_from: i64, year_to: i64) -> String {
    let year = random.randint(year_from, year_to);
    let month = random.randint(1, 12);
    let day = random.randint(1, 28);
    let hour = random.randint(8, 19);
    let minute = *random.choice(&[0, 15, 30, 45]);
    format!("{year}-{month:02}-{day:02}T{hour:02}:{minute:02}:00+09:00")
}

/// the rows drawn: its own numbers drawn first (python builds the row before it is given to audit), then the user and
/// the time of its making
struct Draw {
    random: PyRandom,
    user_kept: Vec<Row>,
}

impl Draw {
    fn audit(&mut self, mut row: Row) -> Row {
        let user = id_of(self.random.choice(&self.user_kept), "systemuserid");
        row.insert("createdon".into(), json!(stamp(&mut self.random, 2018, 2025)));
        row.insert("createdby".into(), user.clone());
        row.insert("modifiedby".into(), user);
        row
    }

    fn guid(&mut self) -> Value {
        json!(guid(&mut self.random))
    }

    fn pick<'a>(&mut self, list: &'a [Row], key: &str) -> Value {
        id_of(self.random.choice(list), key)
    }
}

/// { legacy, cloud }: Legacy whole, and what Cloud has already
pub fn medium_rows() -> (TableRows, TableRows) {
    let mut random = PyRandom::new(MEDIUM_SEED);
    let mut legacy: TableRows = Vec::new();
    let mut cloud: TableRows = Vec::new();
    let bu: Vec<Row> = ["本社", "東日本支社", "西日本支社"].iter().map(|name| row(vec![("businessunitid", json!(guid(&mut random))), ("name", json!(name))])).collect();
    legacy.push(("businessunit".into(), bu.clone()));
    let cloud_bu: Vec<Row> = bu.iter().map(|one| row(vec![("businessunitid", json!(guid(&mut random))), ("name", id_of(one, "name"))])).collect();
    cloud.push(("businessunit".into(), cloud_bu.clone()));
    let mut user: Vec<Row> = Vec::new();
    for index in 0..24usize {
        let (surname, given) = (SURNAME[index % SURNAME.len()], GIVEN[index % GIVEN.len()]);
        let login = format!("user{:02}", index + 1);
        user.push(row(vec![
            ("systemuserid", json!(guid(&mut random))),
            ("domainname", json!(format!("CORP\\{login}"))),
            ("fullname", json!(format!("{surname} {given}"))),
            ("internalemailaddress", json!(format!("{login}@corp.local"))),
            ("businessunitid", id_of(&bu[index % 3], "businessunitid")),
            ("new_employeeno", json!(format!("E{}", 1000 + index))),
        ]));
    }
    legacy.push(("systemuser".into(), user.clone()));
    // Cloud has every user but the last, with ids of its own and their sign-in names as UPNs
    let user_kept: Vec<Row> = user[..user.len() - 1].to_vec();
    let user_lacked = user[user.len() - 1].clone();
    let cloud_user: Vec<Row> = user_kept
        .iter()
        .enumerate()
        .map(|(index, one)| {
            let login = text_at(&Value::Object(one.clone()), "domainname").split('\\').nth(1).unwrap_or("").to_string();
            row(vec![
                ("systemuserid", json!(guid(&mut random))),
                ("domainname", json!(format!("{login}@example.com"))),
                ("fullname", id_of(one, "fullname")),
                ("internalemailaddress", json!(format!("{login}@example.com"))),
                ("businessunitid", id_of(&cloud_bu[index % 3], "businessunitid")),
            ])
        })
        .collect();
    cloud.push(("systemuser".into(), cloud_user.clone()));
    let team: Vec<Row> = ["管理一課", "管理二課", "営業一課", "営業二課", "保守", "経理"]
        .iter()
        .enumerate()
        .map(|(index, name)| row(vec![("teamid", json!(guid(&mut random))), ("name", json!(name)), ("businessunitid", id_of(&bu[index % 3], "businessunitid")), ("teamtype", json!(0))]))
        .collect();
    legacy.push(("team".into(), team.clone()));
    let cloud_team: Vec<Row> = team
        .iter()
        .enumerate()
        .map(|(index, one)| row(vec![("teamid", json!(guid(&mut random))), ("name", id_of(one, "name")), ("businessunitid", id_of(&cloud_bu[index % 3], "businessunitid")), ("teamtype", json!(0))]))
        .collect();
    cloud.push(("team".into(), cloud_team));
    let currency: Vec<Row> = [("日本円", "JPY", 1.0), ("米ドル", "USD", 0.0067), ("ユーロ", "EUR", 0.0062)]
        .iter()
        .map(|(name, code, rate)| row(vec![("transactioncurrencyid", json!(guid(&mut random))), ("currencyname", json!(name)), ("isocurrencycode", json!(code)), ("exchangerate", json!(rate))]))
        .collect();
    legacy.push(("transactioncurrency".into(), currency.clone()));
    let cloud_currency: Vec<Row> = currency
        .iter()
        .map(|one| {
            let mut out = one.clone();
            out.insert("transactioncurrencyid".into(), json!(guid(&mut random)));
            out
        })
        .collect();
    cloud.push(("transactioncurrency".into(), cloud_currency.clone()));
    let cloud_user_of = |id: &Value| user_kept.iter().position(|one| one["systemuserid"] == *id).map(|index| cloud_user[index]["systemuserid"].clone()).unwrap_or(Value::Null);
    let cloud_currency_of = |id: &Value| currency.iter().position(|one| one["transactioncurrencyid"] == *id).map(|index| cloud_currency[index]["transactioncurrencyid"].clone()).unwrap_or(Value::Null);
    let mut draw = Draw { random, user_kept: user_kept.clone() };
    let currency_first = id_of(&currency[0], "transactioncurrencyid");

    // accounts and contacts: a hierarchy of accounts, and the cycle (an account's main contact works for it)
    let mut account: Vec<Row> = Vec::new();
    for index in 0..ACCOUNT {
        let name = format!("{}{} 株式会社", WORD_A[index % WORD_A.len()], WORD_B[(index / WORD_A.len()) % WORD_B.len()]);
        let id = draw.guid();
        let industry = draw.random.randint(1, 5);
        let telephone = format!("03-{:04}-{}", 1000 + index, draw.random.randint(1000, 9999));
        let city = *draw.random.choice(&TOWN);
        let revenue = (draw.random.randrange(10, 900) * 1_000_000) as f64;
        let owner = draw.pick(&user_kept, "systemuserid");
        let mut one = draw.audit(row(vec![
            ("accountid", id),
            ("name", json!(name)),
            ("accountnumber", json!(format!("A{}", 10000 + index))),
            ("industrycode", json!(industry)),
            ("telephone1", json!(telephone)),
            ("address1_city", json!(city)),
            ("revenue", json!(revenue)),
            ("transactioncurrencyid", currency_first.clone()),
            ("ownerid", owner),
            ("new_isvendor", json!(index % 6 == 0)),
        ]));
        if index >= 20 && index % 4 == 0 {
            let parent = draw.random.randrange(10, 20) as usize;
            one.insert("parentaccountid".into(), id_of(&account[parent], "accountid"));
        }
        account.push(one);
    }
    let mut contact: Vec<Row> = Vec::new();
    for index in 0..CONTACT {
        let surname = *draw.random.choice(&SURNAME);
        let given = *draw.random.choice(&GIVEN);
        let id = draw.guid();
        let mobile = format!("090-{}-{}", draw.random.randint(1000, 9999), draw.random.randint(1000, 9999));
        let birth = stamp(&mut draw.random, 1955, 2000);
        let gender = draw.random.randint(1, 3);
        let method = draw.random.randint(1, 4);
        let owner = draw.pick(&user_kept, "systemuserid");
        let one = draw.audit(row(vec![
            ("contactid", id),
            ("lastname", json!(surname)),
            ("firstname", json!(given)),
            ("fullname", json!(format!("{surname} {given}"))),
            ("emailaddress1", json!(format!("person{:03}@example.com", index + 1))),
            ("mobilephone", json!(mobile)),
            ("parentcustomerid", id_of(&account[index % ACCOUNT], "accountid")),
            ("birthdate", json!(birth)),
            ("gendercode", json!(gender)),
            ("preferredcontactmethodcode", json!(method)),
            ("ownerid", owner),
        ]));
        contact.push(one);
    }
    for (index, one) in account.iter_mut().enumerate() {
        if !ACCOUNT_IN_TARGET.contains(&index) && index % 3 != 0 {
            one.insert("primarycontactid".into(), id_of(&contact[index], "contactid"));
        }
    }
    legacy.push(("account".into(), account.clone()));
    legacy.push(("contact".into(), contact.clone()));
    // the accounts Cloud has already: as the migration would write them (its users and currencies), two changed since
    let mut cloud_account = Vec::new();
    for index in ACCOUNT_IN_TARGET {
        let mut one: Row = account[index].iter().filter(|(key, _)| !["createdby", "modifiedby", "parentaccountid", "primarycontactid"].contains(&key.as_str())).map(|(key, value)| (key.clone(), value.clone())).collect();
        let owner = cloud_user_of(&one["ownerid"]);
        one.insert("ownerid".into(), owner);
        let currency_cloud = cloud_currency_of(&one["transactioncurrencyid"]);
        one.insert("transactioncurrencyid".into(), currency_cloud);
        if ACCOUNT_CHANGED.contains(&index) {
            one.insert("telephone1".into(), json!("03-0000-0000"));
        }
        cloud_account.push(one);
    }
    cloud.push(("account".into(), cloud_account));

    // the places: regions in regions, areas, sites, buildings, floors, units
    let mut region: Vec<Row> = Vec::new();
    for (name, parent) in REGION {
        let mut one = row(vec![("new_regionid", draw.guid()), ("new_name", json!(name)), ("new_code", json!(format!("R{:02}", region.len() + 1)))]);
        if let Some(parent) = parent {
            one.insert("new_parentregionid".into(), id_of(&region[parent], "new_regionid"));
        }
        region.push(draw.audit(one));
    }
    legacy.push(("new_region".into(), region.clone()));
    let area: Vec<Row> = (0..20)
        .map(|index| {
            let one = row(vec![
                ("new_areaid", draw.guid()),
                ("new_name", json!(format!("{}エリア{}", TOWN[index % TOWN.len()], index / TOWN.len() + 1))),
                ("new_code", json!(format!("AR{:03}", index + 1))),
                ("new_regionid", id_of(&region[2 + index % 5], "new_regionid")),
            ]);
            draw.audit(one)
        })
        .collect();
    legacy.push(("new_area".into(), area.clone()));
    let site: Vec<Row> = (0..SITE)
        .map(|index| {
            let id = draw.guid();
            let manager = draw.pick(&user_kept, "systemuserid");
            let address = format!("{}{}-{}", draw.random.choice(&TOWN), index % 9 + 1, index % 20 + 1);
            let open = stamp(&mut draw.random, 2005, 2020);
            let one = row(vec![
                ("new_siteid", id),
                ("new_name", json!(format!("{} 拠点{}", text_of(&area[index % 20]["new_name"]), index + 1))),
                ("new_areaid", id_of(&area[index % 20], "new_areaid")),
                ("new_managerid", manager),
                ("new_teamid", id_of(&team[index % 4], "teamid")),
                ("new_address", json!(address)),
                ("new_opendate", json!(open)),
            ]);
            draw.audit(one)
        })
        .collect();
    legacy.push(("new_site".into(), site.clone()));
    let building: Vec<Row> = (0..BUILDING)
        .map(|index| {
            let id = draw.guid();
            let built = draw.random.randint(1975, 2022);
            let structure = draw.random.randint(1, 4);
            let one = row(vec![
                ("new_buildingid", id),
                ("new_name", json!(format!("{}ビル{}", WORD_A[index % WORD_A.len()], index + 1))),
                ("new_siteid", id_of(&site[index % SITE], "new_siteid")),
                ("new_floorcount", json!(FLOOR_PER_BUILDING)),
                ("new_builtyear", json!(built)),
                ("new_structure", json!(structure)),
            ]);
            draw.audit(one)
        })
        .collect();
    legacy.push(("new_building".into(), building.clone()));
    let mut floor: Vec<Row> = Vec::new();
    for one in &building {
        for level in 1..=FLOOR_PER_BUILDING {
            let made = row(vec![
                ("new_floorid", draw.guid()),
                ("new_name", json!(format!("{} {level}F", text_of(&one["new_name"])))),
                ("new_buildingid", id_of(one, "new_buildingid")),
                ("new_level", json!(level)),
            ]);
            floor.push(draw.audit(made));
        }
    }
    legacy.push(("new_floor".into(), floor.clone()));
    let mut unit: Vec<Row> = Vec::new();
    for one in &floor {
        for number in 1..=UNIT_PER_FLOOR {
            let kind = *draw.random.choice(&[1, 1, 2, 2, 3, 4]);
            let vacant = draw.random.random() < 0.2;
            let id = draw.guid();
            let size = py_round(draw.random.uniform(18.0, 120.0), 2);
            let rent = (draw.random.randrange(50, 400) * 1000) as f64;
            let made = row(vec![
                ("new_unitid", id),
                ("new_name", json!(format!("{}-{number:02}", text_of(&one["new_name"])))),
                ("new_floorid", id_of(one, "new_floorid")),
                ("new_areasize", json!(size)),
                ("new_unittype", json!(kind)),
                ("new_rent", json!(rent)),
                ("new_isvacant", json!(vacant)),
                ("statecode", json!(0)),
                ("statuscode", json!(if vacant { 2 } else { 1 })),
            ]);
            unit.push(draw.audit(made));
        }
    }
    // the last three units are warehouses, a type Cloud lacks: they fail, and nothing names them
    let unit_count = unit.len();
    for one in unit[unit_count - 3..].iter_mut() {
        one.insert("new_unittype".into(), json!(5));
    }
    legacy.push(("new_unit".into(), unit.clone()));
    let unit_used: Vec<Row> = unit[..unit_count - 3].to_vec();

    // masters found by code: Cloud has every facility and check item, six of the ten charge types, with ids of its own
    let facility: Vec<Row> = FACILITY
        .iter()
        .enumerate()
        .map(|(index, name)| {
            let made = row(vec![("new_facilityid", draw.guid()), ("new_name", json!(name)), ("new_code", json!(format!("F{:02}", index + 1))), ("new_category", json!(1 + index % 5))]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_facility".into(), facility.clone()));
    let take = |draw: &mut Draw, id_key: &str, one: &Row, key_list: &[&str]| -> Row {
        let mut out = row(vec![(id_key, draw.guid())]);
        for key in key_list {
            out.insert(key.to_string(), id_of(one, key));
        }
        out
    };
    // what Cloud has of a master is as Legacy has it (the time it was made too): found by code, the same
    let cloud_facility: Vec<Row> = facility.iter().map(|one| take(&mut draw, "new_facilityid", one, &["new_name", "new_code", "new_category", "createdon"])).collect();
    cloud.push(("new_facility".into(), cloud_facility));
    let charge: Vec<Row> = CHARGE
        .iter()
        .enumerate()
        .map(|(index, (name, rate))| {
            let made = row(vec![("new_chargetypeid", draw.guid()), ("new_name", json!(name)), ("new_code", json!(format!("C{:02}", index + 1))), ("new_taxrate", json!(rate))]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_chargetype".into(), charge.clone()));
    let cloud_charge: Vec<Row> = charge[..6].iter().map(|one| take(&mut draw, "new_chargetypeid", one, &["new_name", "new_code", "new_taxrate", "createdon"])).collect();
    cloud.push(("new_chargetype".into(), cloud_charge));
    let check_item: Vec<Row> = CHECK_ITEM
        .iter()
        .enumerate()
        .map(|(index, name)| {
            let made = row(vec![("new_checklistitemid", draw.guid()), ("new_name", json!(name)), ("new_code", json!(format!("K{:02}", index + 1)))]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_checklistitem".into(), check_item.clone()));
    let cloud_check: Vec<Row> = check_item.iter().map(|one| take(&mut draw, "new_checklistitemid", one, &["new_name", "new_code", "createdon"])).collect();
    cloud.push(("new_checklistitem".into(), cloud_check));
    let tag: Vec<Row> = TAG
        .iter()
        .map(|(name, color)| {
            let made = row(vec![("new_tagid", draw.guid()), ("new_name", json!(name)), ("new_color", json!(color))]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_tag".into(), tag.clone()));

    // leases and what follows them: lines, invoices and their lines, payments, documents
    let mut lease: Vec<Row> = Vec::new();
    for index in 0..LEASE {
        let tenant = id_of(draw.random.choice(&account), "accountid");
        let start = stamp(&mut draw.random, 2016, 2023);
        let id = draw.guid();
        let primary = draw.pick(&contact, "contactid");
        let guarantor = if index % 3 == 0 { Some(draw.pick(&contact, "contactid")) } else { None };
        let end = format!("{}{}", start[..4].parse::<i64>().unwrap_or(0) + 2, &start[4..]);
        let rent = (draw.random.randrange(50, 400) * 1000) as f64;
        let deposit = (draw.random.randrange(1, 4) * 100000) as f64;
        let kind = draw.random.randint(1, 3);
        let owner = draw.pick(&user_kept, "systemuserid");
        let mut made = row(vec![
            ("new_leaseid", id),
            ("new_name", json!(format!("L-{}", 20000 + index))),
            ("new_unitid", id_of(&unit_used[index % unit_used.len()], "new_unitid")),
            ("new_tenantid", tenant),
            ("new_primarycontactid", primary),
        ]);
        if let Some(guarantor) = guarantor {
            made.insert("new_guarantorid".into(), guarantor);
        }
        for (key, value) in [
            ("new_startdate", json!(start)),
            ("new_enddate", json!(end)),
            ("new_monthlyrent", json!(rent)),
            ("new_deposit", json!(deposit)),
            ("transactioncurrencyid", currency_first.clone()),
            ("new_leasetype", json!(kind)),
            ("statecode", json!(if index % 7 != 0 { 0 } else { 1 })),
            ("statuscode", json!(if index % 7 != 0 { 1 } else { 3 })),
            ("ownerid", owner),
        ] {
            made.insert(key.into(), value);
        }
        lease.push(draw.audit(made));
    }
    legacy.push(("new_lease".into(), lease.clone()));
    let mut lease_line = Vec::new();
    for one in &lease {
        for line in 0..LEASELINE_PER_LEASE {
            let made = row(vec![
                ("new_leaselineid", draw.guid()),
                ("new_name", json!(format!("{} 明細{}", text_of(&one["new_name"]), line + 1))),
                ("new_leaseid", id_of(one, "new_leaseid")),
                ("new_chargetypeid", id_of(&charge[line % charge.len()], "new_chargetypeid")),
                ("new_amount", id_of(one, "new_monthlyrent")),
            ]);
            lease_line.push(draw.audit(made));
        }
    }
    legacy.push(("new_leaseline".into(), lease_line));
    let mut invoice: Vec<Row> = Vec::new();
    for index in 0..INVOICE {
        let one = &lease[index % lease.len()];
        let date = stamp(&mut draw.random, 2022, 2025);
        let id = draw.guid();
        let status = *draw.random.choice(&[2, 2, 3, 3, 3, 4]);
        let made = row(vec![
            ("new_invoiceid", id),
            ("new_name", json!(format!("INV-{}", 30000 + index))),
            ("new_leaseid", id_of(one, "new_leaseid")),
            ("new_accountid", id_of(one, "new_tenantid")),
            ("new_invoicedate", json!(date)),
            ("new_duedate", json!(date)),
            ("new_total", json!(one["new_monthlyrent"].as_f64().unwrap_or(0.0) * 1.1)),
            ("transactioncurrencyid", currency_first.clone()),
            ("new_invoicestatus", json!(status)),
        ]);
        invoice.push(draw.audit(made));
    }
    legacy.push(("new_invoice".into(), invoice.clone()));
    let mut invoice_line = Vec::new();
    for one in &invoice {
        for line in 0..INVOICELINE_PER_INVOICE {
            let made = row(vec![
                ("new_invoicelineid", draw.guid()),
                ("new_name", json!(format!("{}-{}", text_of(&one["new_name"]), line + 1))),
                ("new_invoiceid", id_of(one, "new_invoiceid")),
                ("new_chargetypeid", id_of(&charge[(line + 1) % charge.len()], "new_chargetypeid")),
                ("new_amount", id_of(one, "new_total")),
                ("new_quantity", json!(1)),
            ]);
            invoice_line.push(draw.audit(made));
        }
    }
    legacy.push(("new_invoiceline".into(), invoice_line));
    let payment: Vec<Row> = (0..PAYMENT)
        .map(|index| {
            let id = draw.guid();
            let date = stamp(&mut draw.random, 2022, 2025);
            let method = draw.random.randint(1, 4);
            let one = &invoice[index % invoice.len()];
            let made = row(vec![
                ("new_paymentid", id),
                ("new_name", json!(format!("PAY-{}", 40000 + index))),
                ("new_invoiceid", id_of(one, "new_invoiceid")),
                ("new_paydate", json!(date)),
                ("new_amount", id_of(one, "new_total")),
                ("new_method", json!(method)),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_payment".into(), payment));
    let mut document = Vec::new();
    for index in 0..DOCUMENT {
        let mut url = format!("https://files.example.com/lease/{index:05}.pdf");
        if [17, 61, 140, 222].contains(&index) {
            // longer than Cloud keeps: fails
            url = format!("https://files.example.com/archive/{}{index:05}.pdf", "scanned-original/".repeat(6));
        }
        let id = draw.guid();
        let size = draw.random.randint(20000, 3000000);
        let made = row(vec![
            ("new_documentid", id),
            ("new_name", json!(format!("契約書_{index:05}.pdf"))),
            ("new_leaseid", id_of(&lease[index % lease.len()], "new_leaseid")),
            ("new_filesize", json!(size)),
            ("new_url", json!(url)),
        ]);
        document.push(draw.audit(made));
    }
    legacy.push(("new_document".into(), document));

    // maintenance: work orders with their tasks (a task waiting for another) and notes, inspections
    let mut workorder: Vec<Row> = Vec::new();
    for index in 0..WORKORDER {
        let id = draw.guid();
        let name = format!("{}の不具合 {}", draw.random.choice(&FACILITY), index + 1);
        let unit_id = draw.pick(&unit_used, "new_unitid");
        let requested = draw.pick(&contact, "contactid");
        let assigned = draw.pick(&user_kept, "systemuserid");
        let mut made = row(vec![("new_workorderid", id), ("new_name", json!(name)), ("new_unitid", unit_id), ("new_requestedbyid", requested), ("new_assignedtoid", assigned)]);
        if index % 2 != 0 {
            made.insert("new_vendorid".into(), id_of(&account[(index * 6) % ACCOUNT], "accountid"));
        }
        let priority = draw.random.randint(1, 3);
        let description = format!("{}の入居者より連絡。現地を確認のうえ対応。", draw.random.choice(&TOWN));
        let reported = stamp(&mut draw.random, 2022, 2025);
        for (key, value) in [
            ("new_priority", json!(priority)),
            ("new_description", json!(description)),
            ("new_reporteddate", json!(reported)),
            ("statecode", json!(if index % 5 != 0 { 0 } else { 1 })),
            ("statuscode", json!(if index % 5 != 0 { 1 } else { 3 })),
        ] {
            made.insert(key.into(), value);
        }
        workorder.push(draw.audit(made));
    }
    // the last ones fail and nothing names them: two without the subject Cloud requires, one assigned to the user
    // Cloud lacks
    let count = workorder.len();
    workorder[count - 1].insert("new_name".into(), json!(""));
    workorder[count - 2].insert("new_name".into(), json!(""));
    workorder[count - 3].insert("new_assignedtoid".into(), id_of(&user_lacked, "systemuserid"));
    legacy.push(("new_workorder".into(), workorder.clone()));
    let workorder_used: Vec<Row> = workorder[..count - 3].to_vec();
    let mut task: Vec<Row> = Vec::new();
    for one in &workorder_used {
        for number in 0..TASK_PER_WORKORDER {
            let mut made = row(vec![
                ("new_workordertaskid", draw.guid()),
                ("new_name", json!(format!("{} 作業{}", text_of(&one["new_name"]), number + 1))),
                ("new_workorderid", id_of(one, "new_workorderid")),
            ]);
            if !task.is_empty() && task.len() % 3 != 0 {
                made.insert("new_dependsonid".into(), id_of(&task[task.len() - 1], "new_workordertaskid"));
            }
            let hours = py_round(draw.random.uniform(0.5, 8.0), 1);
            let done = draw.random.random() < 0.7;
            made.insert("new_hours".into(), json!(hours));
            made.insert("new_isdone".into(), json!(done));
            task.push(draw.audit(made));
        }
    }
    legacy.push(("new_workordertask".into(), task));
    let note: Vec<Row> = (0..NOTE)
        .map(|index| {
            let made = row(vec![
                ("new_noteid", draw.guid()),
                ("new_name", json!(format!("連絡メモ {}", index + 1))),
                ("new_workorderid", id_of(&workorder_used[index % workorder_used.len()], "new_workorderid")),
                ("new_text", json!("入居者と日程を調整済み。")),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_note".into(), note));
    let inspection: Vec<Row> = (0..INSPECTION)
        .map(|index| {
            let id = draw.guid();
            let inspector = draw.pick(&user_kept, "systemuserid");
            let date = stamp(&mut draw.random, 2021, 2025);
            let result = draw.random.randint(1, 3);
            let made = row(vec![
                ("new_inspectionid", id),
                ("new_name", json!(format!("定期点検 {}", index + 1))),
                ("new_buildingid", id_of(&building[index % BUILDING], "new_buildingid")),
                ("new_inspectorid", inspector),
                ("new_inspectiondate", json!(date)),
                ("new_result", json!(result)),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_inspection".into(), inspection.clone()));
    let mut inspection_item = Vec::new();
    for (index, one) in inspection.iter().enumerate() {
        for number in 0..ITEM_PER_INSPECTION {
            let id = draw.guid();
            let passed = draw.random.random() < 0.85;
            let comment = if draw.random.random() < 0.8 { "異常なし" } else { "経過観察" };
            let made = row(vec![
                ("new_inspectionitemid", id),
                ("new_name", json!(format!("{}-{}", text_of(&one["new_name"]), number + 1))),
                ("new_inspectionid", id_of(one, "new_inspectionid")),
                ("new_checklistitemid", id_of(&check_item[(index + number) % check_item.len()], "new_checklistitemid")),
                ("new_ispassed", json!(passed)),
                ("new_comment", json!(comment)),
            ]);
            inspection_item.push(draw.audit(made));
        }
    }
    legacy.push(("new_inspectionitem".into(), inspection_item));
    let meter: Vec<Row> = (0..METER)
        .map(|index| {
            let made = row(vec![
                ("new_meterid", draw.guid()),
                ("new_name", json!(format!("M-{}", 50000 + index))),
                ("new_unitid", id_of(&unit_used[index], "new_unitid")),
                ("new_metertype", json!(1 + index % 3)),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_meter".into(), meter.clone()));
    let mut reading = Vec::new();
    for one in &meter {
        for month in 0..READING_PER_METER {
            let id = draw.guid();
            let value = py_round(draw.random.uniform(100.0, 9000.0), 1);
            let made = row(vec![
                ("new_meterreadingid", id),
                ("new_name", json!(format!("{} {}月", text_of(&one["new_name"]), month + 1))),
                ("new_meterid", id_of(one, "new_meterid")),
                ("new_readingdate", json!(format!("2025-{:02}-25T10:00:00+09:00", month + 1))),
                ("new_value", json!(value)),
            ]);
            reading.push(draw.audit(made));
        }
    }
    legacy.push(("new_meterreading".into(), reading));
    let campaign: Vec<Row> = CAMPAIGN
        .iter()
        .map(|(name, budget)| {
            let id = draw.guid();
            let start = stamp(&mut draw.random, 2023, 2025);
            let made = row(vec![("new_campaignid", id), ("new_name", json!(name)), ("new_startdate", json!(start)), ("new_budget", json!(*budget as f64))]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_campaign".into(), campaign));
    let legacy_code: Vec<Row> = (0..LEGACYCODE)
        .map(|index| {
            let id = draw.guid();
            let value = draw.random.randint(0, 999);
            let made = row(vec![
                ("new_legacycodeid", id),
                ("new_name", json!(format!("旧コード {}", index + 1))),
                ("new_code", json!(format!("OLD-{index:04}"))),
                ("new_value", json!(format!("{value}"))),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_legacycode".into(), legacy_code));
    let audit_log: Vec<Row> = (0..AUDITLOG)
        .map(|index| {
            let id = draw.guid();
            let user_id = draw.pick(&user, "systemuserid");
            let operation = *draw.random.choice(&["作成", "更新", "削除", "出力"]);
            let made = row(vec![
                ("new_auditlogid", id),
                ("new_name", json!(format!("操作 {}", index + 1))),
                ("new_userid", user_id),
                ("new_operation", json!(operation)),
                ("new_detail", json!("旧システムの操作履歴")),
            ]);
            draw.audit(made)
        })
        .collect();
    legacy.push(("new_auditlog".into(), audit_log));

    // the N:N relationships: each pair once, none naming what fails
    let mut pairs = |left: &[Row], left_id: &str, right: &[Row], right_id: &str, count: usize, column: (&str, &str), intersect: &str| -> Vec<Row> {
        let mut seen: std::collections::HashSet<(String, String)> = std::collections::HashSet::new();
        let mut out = Vec::new();
        while out.len() < count {
            let a = draw.pick(left, left_id);
            let b = draw.pick(right, right_id);
            if !seen.insert((text_of(&a), text_of(&b))) {
                continue;
            }
            let id_key = format!("{intersect}id");
            out.push(row(vec![(id_key.as_str(), draw.guid()), (column.0, a), (column.1, b)]));
        }
        out
    };
    let unit_facility = pairs(&unit_used, "new_unitid", &facility, "new_facilityid", UNIT_FACILITY, ("new_unitid", "new_facilityid"), "new_unit_new_facility");
    let contact_tag = pairs(&contact, "contactid", &tag, "new_tagid", CONTACT_TAG, ("contactid", "new_tagid"), "new_contact_new_tag");
    let user_area = pairs(&user_kept, "systemuserid", &area, "new_areaid", 60, ("systemuserid", "new_areaid"), "new_systemuser_new_area");
    let vendor: Vec<Row> = account.iter().filter(|one| one.get("new_isvendor") == Some(&Value::Bool(true))).cloned().collect();
    let account_site = pairs(&vendor, "accountid", &site, "new_siteid", ACCOUNT_SITE, ("accountid", "new_siteid"), "new_account_new_site");
    legacy.push(("new_unit_new_facility".into(), unit_facility));
    legacy.push(("new_contact_new_tag".into(), contact_tag));
    legacy.push(("new_systemuser_new_area".into(), user_area));
    legacy.push(("new_account_new_site".into(), account_site));
    (legacy, cloud)
}

// ---------- what a person decided in the migration plan, beyond what the names told

fn key_table() -> Vec<(&'static str, Value, &'static str)> {
    vec![
        (
            "systemuser",
            json!([{ "source": "domainname", "target": "domainname", "stepList": [{ "op": "upn", "name": "UPN", "domainMap": { "CORP": "example.com" } }] }]),
            "the users exist in Cloud: found by their sign-in name",
        ),
        ("businessunit", json!([{ "source": "name", "target": "name" }]), "the business units exist in Cloud: found by name"),
        ("team", json!([{ "source": "name", "target": "name" }]), "the teams exist in Cloud: found by name"),
        ("transactioncurrency", json!([{ "source": "isocurrencycode", "target": "isocurrencycode" }]), "the currencies exist in Cloud: found by their ISO code"),
    ]
}

const MASTER_TABLE: [(&str, &str); 3] = [
    ("new_facility", "Cloud has every facility, with ids of its own: found by code"),
    ("new_chargetype", "Cloud has six of the ten charge types: found by code, the others created"),
    ("new_checklistitem", "Cloud has every check item: found by code"),
];
const LEFT_TABLE: [(&str, &str); 2] = [("new_legacycode", "移管対象外: codes of the old system, kept by no one"), ("new_auditlog", "移管対象外: the history of the old system stays with it")];

/// the decisions of a person: tables found by key, masters found by code, renamed tables mapped, the columns Cloud
/// names otherwise, the constant Cloud requires, a length checked, tables left behind
pub fn medium_plan_decide(b: &ExampleBuild, pid: &str) -> Result<()> {
    use dmt_migration::plan_map::{plan_map_get, plan_map_propose, plan_map_set};
    let skip_created = json!({ "source": "overriddencreatedon", "process": "skip", "reason": "createdon is written into it" });
    let entry_list_of = |source: &str, data: &Value| -> Vec<Value> {
        list_at(data, "columnList")
            .iter()
            .map(|entry| {
                let mut entry = entry.clone();
                if let Some(rename) = column_renamed(source, text_at(&entry, "source")) {
                    if text_at(&entry, "process") == "undecided" {
                        entry["target"] = json!(rename);
                        entry["process"] = json!("copy");
                    }
                }
                if text_at(&entry, "source") == "overriddencreatedon" {
                    entry = skip_created.clone();
                }
                entry
            })
            .collect()
    };
    for (source, match_list, note) in key_table() {
        let mut one = plan_map_get(&b.store()?, pid, source)?["map"].clone();
        let column_list: Vec<Value> = list_at(&one, "columnList").iter().map(|entry| json!({ "source": entry["source"], "process": "skip", "reason": "found, not migrated" })).collect();
        for (key, value) in [
            ("target", json!({ "param": "target", "table": source })),
            ("match", json!("key")),
            ("write", json!("none")),
            ("note", json!(note)),
            ("matchColumnList", match_list),
            ("columnList", Value::Array(column_list)),
        ] {
            one[key] = value;
        }
        plan_map_set(&mut b.store()?, pid, source, &one)?;
    }
    for (source, target, _) in TARGET_TABLE_RENAME {
        // a table Cloud names otherwise: taken into the plan, the columns proposed against it
        plan_map_set(&mut b.store()?, pid, source, &json!({ "target": { "param": "target", "table": target }, "columnList": [] }))?;
        plan_map_propose(&mut b.store()?, pid, source)?;
    }
    let map_list = list_at(&dmt_migration::plan::plan_open(&b.store()?, pid, "")?.data, "tableMapList").to_vec();
    for one in map_list {
        let source = text_at(&one, "id").to_string();
        let match_said = Some(text_at(&one, "match")).filter(|said| !said.is_empty()).unwrap_or("guid");
        if key_table().iter().any(|(name, ..)| *name == source) || match_said == "pair" {
            continue;
        }
        let mut data = one.clone();
        data["columnList"] = Value::Array(entry_list_of(&source, &one));
        if let Some((_, note)) = MASTER_TABLE.iter().find(|(name, _)| *name == source) {
            data["match"] = json!("key");
            data["write"] = json!("create");
            data["note"] = json!(note);
            data["matchColumnList"] = json!([{ "source": "new_code", "target": "new_code" }]);
        }
        if source == "new_lease" {
            if let Some(list) = data["columnList"].as_array_mut() {
                list.push(json!({ "target": "new_source", "process": "const", "value": "Legacy" }));
            }
            data["note"] = json!("Cloud names the leases contracts, and says where each came from");
        }
        if source == "new_unit" {
            // 倉庫 has nothing in Cloud: a person lets those units fail, to be handled by hand, rather than lose their type
            let column_list: Vec<Value> = list_at(&data, "columnList")
                .iter()
                .map(|entry| {
                    if text_at(entry, "source") == "new_unittype" && entry.get("choiceMapInline").is_some_and(|said| dmt_base::value::truthy(Some(said))) {
                        let mut entry = entry.clone();
                        let option_list: Vec<Value> = list_at(&entry["choiceMapInline"], "optionList").iter().filter(|one| one.get("target").is_some_and(|said| !said.is_null())).cloned().collect();
                        entry["choiceMapInline"]["onMissing"] = json!("fail");
                        entry["choiceMapInline"]["optionList"] = Value::Array(option_list);
                        entry
                    } else {
                        entry.clone()
                    }
                })
                .collect();
            data["columnList"] = Value::Array(column_list);
        }
        if source == "new_document" {
            let column_list: Vec<Value> = list_at(&data, "columnList")
                .iter()
                .map(|entry| {
                    if text_at(entry, "source") == "new_url" {
                        let mut entry = entry.clone();
                        entry["stepList"] = json!([{ "op": "check-length", "max": URL_MAX_TARGET, "name": "桁数の確認" }]);
                        entry
                    } else {
                        entry.clone()
                    }
                })
                .collect();
            data["columnList"] = Value::Array(column_list);
        }
        if let Some((_, note)) = LEFT_TABLE.iter().find(|(name, _)| *name == source) {
            data["isSkipped"] = json!(true);
            data["note"] = json!(note);
        }
        let left: Vec<Value> = list_at(&data, "columnList").iter().filter(|entry| text_at(entry, "process") == "undecided").map(|entry| entry.get("source").cloned().unwrap_or(Value::Null)).collect();
        if !left.is_empty() && !dmt_base::value::truthy(data.get("isSkipped")) {
            return Err(Error::new(-1, format!("the medium example left columns of {source} undecided: {}", dmt_base::value::py_repr(&Value::Array(left)))));
        }
        if let Some(map) = data.as_object_mut() {
            map.shift_remove("id");
            map.shift_remove("expect");
        }
        plan_map_set(&mut b.store()?, pid, &source, &data)?;
    }
    Ok(())
}

// ---------- what both sides went through after the migration, before it is checked

/// what both sides went through after the migration, written as the people using them would: a count of each kind of
/// change (python's AFTER_*)
fn medium_after_migration(b: &ExampleBuild, legacy: &TableRows) -> Result<Value> {
    let failed = |error: dmt_driver::DriverError| Error::new(-1, error.message);
    let open = |side: &str| dmt_driver::local::local_store_open(&b.dir(&["local-db", side])).map_err(failed);
    let (source, target) = (open("source")?, open("target")?);
    let id_at = |table: &str, primary: &str, index: usize| -> String {
        legacy.iter().find(|(name, _)| name == table).map(|(_, list)| text_of(&list[index][primary])).unwrap_or_default()
    };
    let values = |pair_list: Vec<(&str, Value)>| -> Map<String, Value> { row(pair_list) };
    let mut count = Map::new();
    let mut changed = 0;
    // changed in Cloud by the people using it: different
    for (table, primary, into, change_list) in [
        (
            "contact",
            "contactid",
            "contact",
            vec![
                (4, values(vec![("mobilephone", json!("080-1111-2222"))])),
                (37, values(vec![("mobilephone", json!("080-3333-4444"))])),
                (88, values(vec![("mobilephone", json!("080-5555-6666"))])),
                (151, values(vec![("mobilephone", json!("080-7777-8888"))])),
                (260, values(vec![("mobilephone", json!("080-9999-0000"))])),
            ],
        ),
        (
            "new_lease",
            "new_leaseid",
            "new_contract",
            vec![(12, values(vec![("new_rentamount", json!(98000.0))])), (140, values(vec![("new_rentamount", json!(123000.0))])), (333, values(vec![("new_rentamount", json!(76000.0))]))],
        ),
        ("new_building", "new_buildingid", "new_building", vec![(7, values(vec![("new_name", json!("本館（旧名称）"))]))]),
    ] {
        for (index, said) in change_list {
            target.upsert(into, Some(&id_at(table, primary, index)), &said, "update").map_err(failed)?;
            changed += 1;
        }
    }
    // removed in Cloud: missing
    let mut removed = 0;
    for (table, primary, into, index_list) in
        [("new_note", "new_noteid", "new_note", vec![3, 71, 150]), ("new_payment", "new_paymentid", "new_payment", vec![20, 305]), ("new_meterreading", "new_meterreadingid", "new_reading", vec![10, 11])]
    {
        for index in index_list {
            target.delete(into, &id_at(table, primary, index)).map_err(failed)?;
            removed += 1;
        }
    }
    // registered again in Cloud under a code it has: the masters found by code meet two rows (ambiguous)
    let mut twice = 0;
    for (table, said) in [
        ("new_facility", values(vec![("new_name", json!("駐輪場（重複登録）")), ("new_code", json!("F03")), ("new_category", json!(3))])),
        ("new_chargetype", values(vec![("new_name", json!("共益費（重複登録）")), ("new_code", json!("C02")), ("new_taxrate", json!(0.1))])),
    ] {
        target.upsert(table, None, &said, "create").map_err(failed)?;
        twice += 1;
    }
    // changed in Legacy, still in use until the cutover
    let mut legacy_changed = 0;
    let long_url = |index: usize| format!("https://files.example.com/archive/{}{index:05}.pdf", "moved-by-hand/".repeat(8));
    for (table, primary, change_list) in [
        ("account", "accountid", vec![(25, values(vec![("telephone1", json!("03-4321-0001"))])), (77, values(vec![("telephone1", json!("03-4321-0002"))]))]),
        ("systemuser", "systemuserid", vec![(4, values(vec![("domainname", json!("BRANCH\\user05"))])), (13, values(vec![("domainname", json!("BRANCH\\user14"))]))]),
        ("new_document", "new_documentid", [5, 90, 181].iter().map(|index| (*index, values(vec![("new_url", json!(long_url(*index)))]))).collect()),
    ] {
        for (index, said) in change_list {
            source.upsert(table, Some(&id_at(table, primary, index)), &said, "update").map_err(failed)?;
            legacy_changed += 1;
        }
    }
    count.insert("changed".into(), json!(changed));
    count.insert("removed".into(), json!(removed));
    count.insert("twice".into(), json!(twice));
    count.insert("legacyChanged".into(), json!(legacy_changed));
    Ok(Value::Object(count))
}

// ---------- the check

const MEDIUM_CHECK_DESCRIPTION: &str = "Whether the rows of Legacy are in Cloud, and the same: every table the migration plan migrates, by its rules";
/// what it says of itself after its first run (version 3, two lines), then with an empty line between them (version 4)
const MEDIUM_CHECK_DESCRIPTION_AFTER: &str = "Whether the rows of Legacy are in Cloud, and the same, some days after the migration: every table the migration plan migrates, by its rules.\nOnly the users of the head office are checked; the mobile phones of the contacts are left to Cloud.";

/// the migration check plan of the medium example (python's medium_check_create): an action for every table the migration
/// plan migrates (version 1, as derived); batches of 200 and the meter readings counted as well (version 2, reviewed);
/// one execution of version 2, run; then what a person changed after that run, two versions more (medium_check_revise)
fn medium_check_create(b: &ExampleBuild, mig_plan_id: &str) -> Result<(String, String)> {
    use dmt_check_tool::plan::{plan_create, plan_save, plan_update, plan_version_alias_set};
    let plan = plan_create(&mut b.store()?, &b.name("check"), MEDIUM_CHECK_DESCRIPTION, mig_plan_id, None)?;
    let pid = text_of(&plan["id"]);
    plan_update(&mut b.store()?, &pid, &json!({ "option": { "batchSize": 200 } }))?;
    dmt_check_tool::action::plan_action_add(
        &mut b.store()?,
        &pid,
        &json!({ "action": { "kind": "row-count", "source": { "param": "source", "table": "new_meterreading" }, "target": { "param": "target", "table": "new_reading" } } }),
    )?;
    plan_save(&mut b.store()?, &pid, true, "batches of 200, the meter readings counted as well")?;
    plan_version_alias_set(&mut b.store()?, &pid, "v1", "as derived")?;
    plan_version_alias_set(&mut b.store()?, &pid, "v2", "reviewed")?;
    let execution = dmt_check_tool::exec::exec_create(&b.project()?, &pid, &b.name("check execution"))?;
    let eid = text_of(&execution["id"]);
    dmt_check_tool::exec::CheckExec::open(b.store()?, &eid)?.run(None)?;
    medium_check_revise(b, &pid)?;
    Ok((pid, eid))
}

/// What a person changed in the medium check plan after its first run (python's medium_check_revise): version 3, "after
/// the first run" (the rules of the contacts written into the action and two of them changed, a filter added, an action
/// taken out, two counts added, one of them of the tables of an action taken out, the counts moved first, the
/// description and the batches changed), and version 4, the latest, a change of spacing alone
fn medium_check_revise(b: &ExampleBuild, pid: &str) -> Result<()> {
    use crate::migration_small::{check_action_by, check_action_of, check_note_spaced};
    use dmt_check_tool::action::{plan_action_add, plan_action_get, plan_action_inline, plan_action_remove, plan_action_set};
    use dmt_check_tool::plan::{plan_get, plan_save, plan_update, plan_version_alias_set};
    let action_by = check_action_by(&plan_get(&b.store()?, pid, "")?);
    let contact_id = check_action_of(&action_by, "contact");
    let mut contact = plan_action_inline(&mut b.store()?, pid, &contact_id)?["action"].clone();
    if let Some(list) = contact.get_mut("column").and_then(|one| one.get_mut("columnList")).and_then(Value::as_array_mut) {
        for rule in list.iter_mut() {
            match rule.get("source").and_then(Value::as_str) {
                Some("mobilephone") => {
                    *rule = json!({ "source": "mobilephone", "compare": "ignore", "reason": "kept up to date in Cloud by the people using it" });
                }
                Some("emailaddress1") => {
                    rule["compare"] = json!("pipeline");
                    rule["stepList"] = json!([{ "op": "lower" }]);
                    rule["targetStepList"] = json!([{ "op": "lower" }]);
                    rule["note"] = json!("the same address whatever its case");
                }
                _ => {}
            }
        }
    }
    plan_action_set(&mut b.store()?, pid, &contact_id, &contact)?;
    let user_id = check_action_of(&action_by, "systemuser");
    let mut user = plan_action_get(&b.store()?, pid, &user_id)?["action"].clone();
    user["filter"] = json!({ "op": "and", "itemList": [{ "column": "domainname", "op": "starts-with", "value": "CORP\\" }] });
    user["note"] = json!("the users of the head office: those moved to another domain are checked by hand");
    plan_action_set(&mut b.store()?, pid, &user_id, &user)?;
    plan_action_remove(&mut b.store()?, pid, &check_action_of(&action_by, "transactioncurrency"))?;
    plan_action_remove(&mut b.store()?, pid, &check_action_of(&action_by, "new_note"))?;
    let count_add = |table: &str| -> Result<Value> {
        let added = plan_action_add(&mut b.store()?, pid, &json!({ "action": { "kind": "row-count", "source": { "param": "source", "table": table }, "target": { "param": "target", "table": table } } }))?;
        Ok(added["addedList"][0].clone())
    };
    let note_count = count_add("new_note")?;
    let payment_count = count_add("new_payment")?;
    plan_update(
        &mut b.store()?,
        pid,
        &json!({ "description": MEDIUM_CHECK_DESCRIPTION_AFTER, "option": { "batchSize": 500 }, "actionIdList": [check_action_of(&action_by, "new_meterreading#count"), payment_count, note_count] }),
    )?;
    plan_save(
        &mut b.store()?,
        pid,
        true,
        "after the first run: the mobile phones of the contacts left to Cloud and their mail compared whatever its case, the users of the head office only, the notes counted instead of compared, the payments counted, the currencies taken out, the counts first, batches of 500",
    )?;
    plan_version_alias_set(&mut b.store()?, pid, "v3", "after the first run")?;
    check_note_spaced(b, pid, &user_id)?;
    plan_update(&mut b.store()?, pid, &json!({ "description": MEDIUM_CHECK_DESCRIPTION_AFTER.replacen('\n', "\n\n", 1) }))?;
    plan_save(&mut b.store()?, pid, true, "spacing alone")?;
    Ok(())
}

// ---------- an instance

/// what is of concern of Legacy, as a person would sort it: the places from a region down to a unit, and a lease with
/// what follows it
const SCOPE_GROUP_LIST: [(&str, &str, &[&str]); 2] = [
    ("Places", "From a region down to a unit: where everything else stands", &["new_region", "new_area", "new_site", "new_building", "new_floor", "new_unit"]),
    ("Leases", "A lease and what follows it: its lines, invoices, payments, documents", &["new_unit", "new_lease", "new_leaseline", "new_invoice", "new_payment", "new_document"]),
];

/// A table scope of the source database with two groups and the option sets its tables use derived from it. (A
/// migration order is planned by a person, in Migration order planning: what a plugin keeps is the workspace's, and no
/// part of an example instance)
fn medium_scope_create(b: &mut ExampleBuild, database_id: &str) -> Result<()> {
    use dmt_core::scope::{scope_create, scope_derive, scope_group_create};
    let name_of = |logical: &str| table_list().iter().find(|one| one.logical == logical).map(|one| one.name).unwrap_or("");
    let scope = scope_create(
        &mut b.store()?,
        database_id,
        Some(&json!("table")),
        &b.name("lease business"),
        None,
        "The places and the leases: what a check or a migration of the lease business is about",
        &[],
    )?;
    let sid = text_of(&scope["id"]);
    for (name, description, logical_list) in SCOPE_GROUP_LIST {
        let item_list: Vec<Value> = logical_list.iter().map(|logical| json!({ "logical": logical, "name": name_of(logical) })).collect();
        scope_group_create(&mut b.store()?, database_id, &sid, name, description, Some(&Value::Array(item_list)))?;
    }
    let derived = scope_derive(&mut b.store()?, database_id, &sid, Some(&json!("both")), "", &b.name("lease business: option sets"), "", None)?;
    b.out.insert("scope".into(), json!(sid));
    let table_count: usize = SCOPE_GROUP_LIST.iter().map(|one| one.2.len()).sum::<usize>() - 1;
    let said = format!("{sid}: {table_count} tables of concern in {} groups, {} option sets derived", SCOPE_GROUP_LIST.len(), text_of(&derived["itemCount"]));
    b.step("scope", &said);
    Ok(())
}

/// an instance of the medium example
pub fn build(b: &mut ExampleBuild) -> Result<()> {
    let (legacy, cloud) = medium_rows();
    b.local_database("source", &medium_schema("legacy"), &legacy)?;
    b.local_database("target", &medium_schema("cloud"), &cloud)?;
    let said = format!(
        "{} ({} tables, {} rows), {} ({} rows already)",
        b.rel(&["local-db", "source"]),
        legacy.len(),
        row_count_of(&legacy),
        b.rel(&["local-db", "target"]),
        row_count_of(&cloud)
    );
    b.step("databases", &said);
    let database = crate::migration_small::database_make(b, "A local database of the medium example: what it migrates")?;
    let target = text_of(&database["target"]);
    let pool = crate::migration_small::pool_make(b, &target, "Four connections to the target, as four accounts would be: bound to an execution, they work side by side")?;
    let said = format!("{}: {} connections to the target", text_of(&pool["id"]), list_at(&pool, "connectionList").len());
    b.step("pool", &said);
    b.out.insert("database".into(), Value::Object(database.clone()));
    b.out.insert("pool".into(), pool["id"].clone());
    if b.is_webapi {
        let (source_port, target_port) = b.port()?;
        let said = format!(
            "serve the two databases (dmt local serve {} --port {source_port}, and the target on {target_port}), scan them, then make a migration plan of them",
            &b.rel(&["local-db", "source"])[2..]
        );
        b.step("next", &said);
        return Ok(());
    }
    for (side, label) in [("source", "Legacy"), ("target", "Cloud")] {
        let mut store = b.store()?;
        let known = dmt_migration::reading::Known::open(&store, &text_of(&database[side]))?;
        let scanned = known.scan_run(&mut store, "scan-all", None)?;
        let mut store = b.store()?;
        known.scan_run(&mut store, "scan-choice-list", Some(&json!({ "scope": "all", "columns": true })))?;
        let said = format!("{label}: {} tables read, option sets with their columns", text_of(&scanned["count"]));
        b.step("scan", &said);
    }
    let source = text_of(&database["source"]);
    let mut store = b.store()?;
    dmt_migration::reading::Known::open(&store, &source)?.canvas_create(
        &mut store,
        &b.name("leases"),
        "A lease and what follows it: its lines, invoices, payments, documents.",
        &["new_lease", "new_leaseline", "new_invoice", "new_payment", "new_document"].map(str::to_string),
    )?;
    medium_scope_create(b, &source)?;
    let mut source_table: Vec<Value> = table_list().iter().map(|one| json!(one.logical)).collect();
    source_table.extend(INTERSECT_LIST.iter().map(|one| json!(one.0)));
    let made = dmt_migration::plan::plan_create(
        &mut b.store()?,
        &source,
        &target,
        &b.name("migration"),
        "Legacy into Cloud: places, accounts and contacts, leases and what follows them, maintenance; users, teams and masters found by key",
        Some(&Value::Array(source_table.clone())),
        None,
        true,
    )?;
    let pid = text_of(&made["id"]);
    medium_plan_decide(b, &pid)?;
    dmt_migration::plan::plan_update(&mut b.store()?, &pid, &json!({ "option": { "rangeCount": 4, "pageSize": 100, "maxConcurrency": 6 } }))?;
    dmt_migration::plan::plan_save(&mut b.store()?, &pid, true, "users, teams and masters found by key, renamed tables mapped, tables left behind")?;
    let plan = dmt_migration::plan::plan_get(&b.store()?, &pid, "")?;
    let is_runnable = plan.get("isRunnable") == Some(&Value::Bool(true));
    let said = format!(
        "{pid}: {} tables of Legacy, {} of them left behind; {} actions in {} groups, runnable: {}",
        source_table.len(),
        LEFT_TABLE.len(),
        list_at(&plan["compiled"], "actionList").len(),
        list_at(&plan["compiled"], "groupList").len(),
        if is_runnable { "True" } else { "False" }
    );
    b.step("plan", &said);
    b.out.insert("plan".into(), json!(pid));
    if !is_runnable {
        return Ok(());
    }
    // the migration run, so the check meets what a check meets in practice: Cloud after a migration
    let execution = dmt_migration::exec::exec_create(&mut b.store()?, &pid, &b.name("execution"), Some(&json!({ "target": { "pool": pool["id"] } })), None)?;
    let eid = text_of(&execution["id"]);
    b.out.insert("exec".into(), json!(eid));
    let migration = dmt_migration::exec::MigExec::open(b.store()?, &eid)?;
    for step in migration.step_list()? {
        if text_at(&step, "kind") == "manual" {
            migration.manual_done(text_at(&step, "id"), "", "")?;
        }
    }
    let ran = migration.run(json!({}), None)?;
    let count = dmt_migration::exec::MigExec::open(b.store()?, &eid)?.describe(false)["count"].clone();
    let said = format!(
        "{eid}: the target worked through the pool, run ({}): {} created, {} the same, {} in conflict, {} failed",
        text_of(&ran["reason"]),
        text_of(&count["created"]),
        text_of(&count["same"]),
        text_of(&count["conflict"]),
        text_of(&count["failed"])
    );
    b.step("execution", &said);
    let after = medium_after_migration(b, &legacy)?;
    let said = format!(
        "since the migration: {} rows changed and {} removed in Cloud, {} masters registered twice there; {} rows changed in Legacy",
        text_of(&after["changed"]),
        text_of(&after["removed"]),
        text_of(&after["twice"]),
        text_of(&after["legacyChanged"])
    );
    b.step("after", &said);
    let (check_plan, check_exec) = medium_check_create(b, &pid)?;
    b.out.insert("checkPlan".into(), json!(check_plan));
    b.out.insert("checkExec".into(), json!(check_exec));
    let said = format!("{check_plan}: every migrated table looked for in Cloud, in 4 versions; its execution {check_exec} run from version 2 after the migration");
    b.step("check", &said);
    Ok(())
}
