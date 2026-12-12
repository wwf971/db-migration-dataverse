//! The two simulated databases of the demonstration (doc/chk_impl_exec_tool_demo.md#the-databases),
//! made the same each time from one seed: a legacy system (移行元) and the cloud it was migrated to
//! (移行先), and in the cloud the slips a migration leaves, placed on purpose and counted, so that
//! what each action of the example plan should find is known before it runs (`Expect`).
//!
//! ```text
//! legacy (移行元)                    cloud (移行先)
//!   account   取引先        600        account       597   3 missing, 4 names, 2 sales differ
//!   contact   取引先担当者  1500       contact      1498   2 missing, 5 mail addresses, 3 companies differ,
//!                                                            1 telephone the check cannot take (判定不可)
//!   new_lease 賃貸契約      400        new_contract  400   its own ids, found by the contract number:
//!                                                            2 missing, 2 numbers held twice, 3 rents differ
//! ```
//!
//! Nothing here knows the engine: it is data, and what the data was made to hold.
use serde_json::{Map, Value, json};
use std::collections::HashMap;
use std::sync::OnceLock;

use crate::guid::guid_sort_key;

/// a column as the database describes it (its attribute type as Dataverse names it)
pub struct Column {
    pub logical: &'static str,
    pub name: &'static str,
    pub kind: &'static str,
    /// of an option set: its name
    pub choice: Option<&'static str>,
    /// of a lookup: the table it refers to
    pub refers: Option<&'static str>,
}

pub struct Choice {
    pub name: &'static str,
    pub display: &'static str,
    pub option_list: Vec<(i64, &'static str)>,
}

pub struct Table {
    pub logical: &'static str,
    pub name: &'static str,
    pub entity_set: &'static str,
    pub primary_id: &'static str,
    pub primary_name: &'static str,
    /// every column but the primary id
    pub column_list: Vec<Column>,
    /// the rows, in the order the database keeps ids (that of SQL Server)
    pub row_list: Vec<Map<String, Value>>,
    /// the order key of each row's id, as row_list
    pub key_list: Vec<String>,
    /// the place of a row by its id (lowercase)
    pub by_id: HashMap<String, usize>,
}

impl Table {
    pub fn column(&self, logical: &str) -> Option<&Column> {
        self.column_list.iter().find(|column| column.logical == logical)
    }
}

pub struct Database {
    /// its place in the url of the simulated Web API: legacy | cloud
    pub key: &'static str,
    pub name: &'static str,
    pub table_list: Vec<Table>,
    pub choice_list: Vec<Choice>,
    pub user_id: String,
}

impl Database {
    pub fn table(&self, logical: &str) -> &Table {
        self.table_list.iter().find(|table| table.logical == logical).expect("a table of the demonstration")
    }
    pub fn table_by_set(&self, entity_set: &str) -> Option<&Table> {
        self.table_list.iter().find(|table| table.entity_set == entity_set)
    }
    pub fn choice(&self, name: &str) -> Option<&Choice> {
        self.choice_list.iter().find(|choice| choice.name == name)
    }
}

/// what an action of the example plan should find: of a row count the rows of each table, of a
/// comparison its counts (held against what a run finds by the test of the demonstration)
#[cfg_attr(not(test), allow(dead_code))]
pub struct Expect {
    pub id: &'static str,
    pub count_of_tables: Option<(u64, u64)>,
    /// read, same, different, missing, ambiguous, failed
    pub count: Option<[u64; 6]>,
}

pub struct World {
    pub legacy: Database,
    pub cloud: Database,
    #[cfg_attr(not(test), allow(dead_code))]
    pub expect_list: Vec<Expect>,
}

/// the world of the demonstration: made once, the same every time
pub fn world() -> &'static World {
    static WORLD: OnceLock<World> = OnceLock::new();
    WORLD.get_or_init(world_make)
}

// ---------- making it

/// splitmix64: the same numbers from the same seed, on every machine
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn below(&mut self, count: u64) -> u64 {
        self.next() % count.max(1)
    }
    fn pick<'a, T>(&mut self, list: &'a [T]) -> &'a T {
        &list[self.below(list.len() as u64) as usize]
    }
    fn guid(&mut self) -> String {
        let (a, b) = (self.next(), self.next());
        format!("{:08x}-{:04x}-4{:03x}-{:04x}-{:012x}", a >> 32, (a >> 16) & 0xffff, a & 0xfff, ((b >> 48) & 0x3fff) | 0x8000, b & 0xffff_ffff_ffff)
    }
    /// 0..count in an order of its own
    fn shuffle(&mut self, count: usize) -> Vec<usize> {
        let mut list: Vec<usize> = (0..count).collect();
        for index in (1..count).rev() {
            list.swap(index, self.below(index as u64 + 1) as usize);
        }
        list
    }
}

const LAST: [(&str, &str); 20] = [
    ("佐藤", "sato"), ("鈴木", "suzuki"), ("高橋", "takahashi"), ("田中", "tanaka"), ("伊藤", "ito"), ("渡辺", "watanabe"), ("山本", "yamamoto"),
    ("中村", "nakamura"), ("小林", "kobayashi"), ("加藤", "kato"), ("吉田", "yoshida"), ("山田", "yamada"), ("佐々木", "sasaki"), ("山口", "yamaguchi"),
    ("松本", "matsumoto"), ("井上", "inoue"), ("木村", "kimura"), ("林", "hayashi"), ("清水", "shimizu"), ("森", "mori"),
];
const FIRST: [(&str, &str); 16] = [
    ("翔", "sho"), ("陽菜", "hina"), ("蓮", "ren"), ("結衣", "yui"), ("大翔", "hiroto"), ("美咲", "misaki"), ("悠真", "yuma"), ("さくら", "sakura"),
    ("湊", "minato"), ("葵", "aoi"), ("健太", "kenta"), ("彩", "aya"), ("拓也", "takuya"), ("真由美", "mayumi"), ("亮", "ryo"), ("由紀", "yuki"),
];
const CITY: [(&str, &str); 10] = [("東京", "03"), ("大阪", "06"), ("横浜", "045"), ("名古屋", "052"), ("札幌", "011"), ("福岡", "092"), ("神戸", "078"), ("京都", "075"), ("仙台", "022"), ("広島", "082")];
const TRADE: [&str; 12] = ["商事", "物産", "不動産", "建設", "管理", "興業", "工業", "電機", "食品", "運輸", "設備", "企画"];
const DOMAIN: [&str; 3] = ["example.com", "example.net", "example.org"];
const RANK: [(i64, &str); 3] = [(1, "Aランク"), (2, "Bランク"), (3, "Cランク")];
/// the value of a rank in the cloud: its option set was made anew there
const RANK_CLOUD_BASE: i64 = 100_000_000;

const ACCOUNT_COUNT: usize = 600;
const CONTACT_COUNT: usize = 1500;
const LEASE_COUNT: usize = 400;

/// a telephone number as the legacy system kept some of them: digits and hyphens of full width
fn full_width(text: &str) -> String {
    text.chars()
        .map(|one| match one {
            '0'..='9' => char::from_u32(one as u32 - '0' as u32 + 0xFF10).unwrap_or(one),
            '-' => '－',
            other => other,
        })
        .collect()
}

fn telephone(rng: &mut Rng, area: &str) -> String {
    if area.len() == 2 { format!("{area}-{:04}-{:04}", rng.below(10000), rng.below(10000)) } else { format!("{area}-{:03}-{:04}", rng.below(1000), rng.below(10000)) }
}

fn date(rng: &mut Rng, year_from: u64, year_count: u64) -> String {
    format!("{}-{:02}-{:02}", year_from + rng.below(year_count), 1 + rng.below(12), 1 + rng.below(28))
}

fn column(logical: &'static str, name: &'static str, kind: &'static str) -> Column {
    Column { logical, name, kind, choice: None, refers: None }
}

fn table_make(logical: &'static str, name: &'static str, entity_set: &'static str, primary_id: &'static str, primary_name: &'static str, column_list: Vec<Column>, mut row_list: Vec<Map<String, Value>>) -> Table {
    row_list.sort_by_cached_key(|row| guid_sort_key(row[primary_id].as_str().unwrap_or("")));
    let key_list: Vec<String> = row_list.iter().map(|row| guid_sort_key(row[primary_id].as_str().unwrap_or(""))).collect();
    let by_id = row_list.iter().enumerate().map(|(index, row)| (row[primary_id].as_str().unwrap_or("").to_lowercase(), index)).collect();
    Table { logical, name, entity_set, primary_id, primary_name, column_list, row_list, key_list, by_id }
}

fn row(pair_list: Vec<(&str, Value)>) -> Map<String, Value> {
    pair_list.into_iter().map(|(key, value)| (key.to_string(), value)).collect()
}

fn account_columns() -> Vec<Column> {
    vec![
        column("name", "取引先名", "String"),
        column("accountnumber", "取引先番号", "String"),
        column("telephone1", "電話番号", "String"),
        Column { choice: Some("new_rank"), ..column("new_rank", "ランク", "Picklist") },
        column("revenue", "年間売上", "Money"),
        column("createdon", "作成日時", "DateTime"),
    ]
}

fn contact_columns() -> Vec<Column> {
    vec![
        column("fullname", "氏名", "String"),
        column("lastname", "姓", "String"),
        column("firstname", "名", "String"),
        column("emailaddress1", "メールアドレス", "String"),
        column("telephone1", "電話番号", "String"),
        Column { refers: Some("account"), ..column("parentcustomerid", "取引先", "Lookup") },
        column("birthdate", "生年月日", "DateTime"),
    ]
}

fn world_make() -> World {
    let mut rng = Rng(0x2026_1211_C4EC_E8EC);
    let legacy_name = "デモ用の移行元（模擬）";
    let cloud_name = "デモ用の移行先（模擬）";

    // ----- accounts
    let mut account_legacy = Vec::new();
    let mut account_cloud = Vec::new();
    for index in 0..ACCOUNT_COUNT {
        let (city, area) = *rng.pick(&CITY);
        let trade = *rng.pick(&TRADE);
        let name = if rng.below(3) == 0 { format!("{city}{trade}株式会社") } else { format!("株式会社{city}{trade}") };
        let phone = telephone(&mut rng, area);
        let rank = if rng.below(10) == 0 { None } else { Some(RANK[rng.below(3) as usize].0) };
        let revenue = (1 + rng.below(500)) * 1_000_000;
        let created = format!("{}T0{}:{:02}:00Z", date(&mut rng, 2010, 11), rng.below(9), rng.below(60));
        let id = rng.guid();
        account_legacy.push(row(vec![
            ("accountid", json!(id)), ("name", json!(name)), ("accountnumber", json!(format!("A-{:05}", index + 1))),
            ("telephone1", json!(if index % 2 == 0 { full_width(&phone) } else { phone.clone() })),
            ("new_rank", json!(rank)), ("revenue", json!(revenue)), ("createdon", json!(created)),
        ]));
        account_cloud.push(row(vec![
            ("accountid", json!(id)), ("name", json!(name)), ("accountnumber", json!(format!("A-{:05}", index + 1))), ("telephone1", json!(phone)),
            ("new_rank", json!(rank.map(|value| RANK_CLOUD_BASE + value - 1))), ("revenue", json!(revenue)),
            // set again when the row was written to the cloud: the plan does not compare it
            ("createdon", json!("2026-11-30T15:00:00Z")),
        ]));
    }
    let account_id_list: Vec<String> = account_legacy.iter().map(|one| one["accountid"].as_str().unwrap_or("").to_string()).collect();
    // the slips of the migration, each on rows of its own
    let order = rng.shuffle(ACCOUNT_COUNT);
    let (missing, rest) = order.split_at(3);
    let (name_changed, rest) = rest.split_at(4);
    let (revenue_changed, _) = rest.split_at(2);
    for &index in name_changed {
        let name = account_cloud[index]["name"].as_str().unwrap_or("").replace("株式会社", "（株）");
        account_cloud[index].insert("name".into(), json!(name));
    }
    for &index in revenue_changed {
        let revenue = account_cloud[index]["revenue"].as_u64().unwrap_or(0) + 1000;
        account_cloud[index].insert("revenue".into(), json!(revenue));
    }
    let mut missing_sorted = missing.to_vec();
    missing_sorted.sort_unstable_by(|a, b| b.cmp(a));
    for index in missing_sorted {
        account_cloud.remove(index);
    }

    // ----- contacts
    let mut contact_legacy = Vec::new();
    let mut contact_cloud = Vec::new();
    for index in 0..CONTACT_COUNT {
        let (last, last_roman) = *rng.pick(&LAST);
        let (first, first_roman) = *rng.pick(&FIRST);
        let domain = *rng.pick(&DOMAIN);
        let mail = format!("{first_roman}.{last_roman}{}@{domain}", index + 1);
        // the legacy system kept what was typed: capitals in some addresses
        let mail_legacy = if index % 3 == 0 {
            let mut out = String::new();
            for (position, one) in mail.chars().enumerate() {
                out.push(if position == 0 { one.to_ascii_uppercase() } else { one });
            }
            out
        } else {
            mail.clone()
        };
        let phone = format!("0{}0-{:04}-{:04}", 7 + rng.below(3), rng.below(10000), rng.below(10000));
        let parent = rng.pick(&account_id_list).clone();
        let birth = date(&mut rng, 1955, 45);
        let id = rng.guid();
        let fullname = format!("{last} {first}");
        contact_legacy.push(row(vec![
            ("contactid", json!(id)), ("fullname", json!(fullname)), ("lastname", json!(last)), ("firstname", json!(first)), ("emailaddress1", json!(mail_legacy)),
            ("telephone1", json!(if index % 2 == 0 { full_width(&phone) } else { phone.clone() })), ("parentcustomerid", json!(parent)), ("birthdate", json!(birth)),
        ]));
        contact_cloud.push(row(vec![
            ("contactid", json!(id)), ("fullname", json!(fullname)), ("lastname", json!(last)), ("firstname", json!(first)), ("emailaddress1", json!(mail)),
            ("telephone1", json!(phone)), ("parentcustomerid", json!(parent)), ("birthdate", json!(birth)),
        ]));
    }
    let order = rng.shuffle(CONTACT_COUNT);
    let (missing, rest) = order.split_at(2);
    let (mail_changed, rest) = rest.split_at(5);
    let (parent_changed, rest) = rest.split_at(3);
    let (phone_long, _) = rest.split_at(1);
    for &index in mail_changed {
        let mail = contact_cloud[index]["emailaddress1"].as_str().unwrap_or("").replace('@', ".old@");
        contact_cloud[index].insert("emailaddress1".into(), json!(mail));
    }
    for &index in parent_changed {
        let now = contact_cloud[index]["parentcustomerid"].as_str().unwrap_or("").to_string();
        let other = account_id_list.iter().find(|id| **id != now).cloned().unwrap_or_default();
        contact_cloud[index].insert("parentcustomerid".into(), json!(other));
    }
    // an extension typed after the number: longer than the cloud's column takes, so the check cannot judge the row
    for &index in phone_long {
        let phone = contact_cloud[index]["telephone1"].as_str().unwrap_or("").to_string();
        contact_legacy[index].insert("telephone1".into(), json!(format!("{} 内線１２", full_width(&phone))));
    }
    let mut missing_sorted = missing.to_vec();
    missing_sorted.sort_unstable_by(|a, b| b.cmp(a));
    for index in missing_sorted {
        contact_cloud.remove(index);
    }

    // ----- leases (legacy) and contracts (cloud): new ids in the cloud, the contract number kept
    let mut lease_legacy = Vec::new();
    let mut contract_cloud = Vec::new();
    for index in 0..LEASE_COUNT {
        let year = 2015 + rng.below(10);
        let number = format!("K{year}-{:04}", index + 1);
        let account = rng.pick(&account_id_list).clone();
        let rent = (5 + rng.below(40)) * 5000;
        let start = format!("{year}-{:02}-01T00:00:00Z", 1 + rng.below(12));
        lease_legacy.push(row(vec![
            ("new_leaseid", json!(rng.guid())), ("new_name", json!(number)), ("new_accountid", json!(account)), ("new_rent", json!(rent)), ("new_startdate", json!(start)),
        ]));
        contract_cloud.push(row(vec![
            ("new_contractid", json!(rng.guid())), ("new_contractnumber", json!(number)), ("new_accountid", json!(account)), ("new_monthlyrent", json!(rent)), ("new_startdate", json!(start)),
        ]));
    }
    let order = rng.shuffle(LEASE_COUNT);
    let (missing, rest) = order.split_at(2);
    let (held_twice, rest) = rest.split_at(2);
    let (rent_changed, _) = rest.split_at(3);
    for &index in rent_changed {
        // taken over with the consumption tax added
        let rent = contract_cloud[index]["new_monthlyrent"].as_u64().unwrap_or(0) * 11 / 10;
        contract_cloud[index].insert("new_monthlyrent".into(), json!(rent));
    }
    for &index in held_twice {
        let mut twice = contract_cloud[index].clone();
        twice.insert("new_contractid".into(), json!(rng.guid()));
        contract_cloud.push(twice);
    }
    let mut missing_sorted = missing.to_vec();
    missing_sorted.sort_unstable_by(|a, b| b.cmp(a));
    for index in missing_sorted {
        contract_cloud.remove(index);
    }

    let rank = |base: i64| Choice { name: "new_rank", display: "ランク", option_list: RANK.iter().map(|(value, label)| (base + value - 1, *label)).collect() };
    let lease_columns = || {
        vec![
            column("new_name", "契約番号", "String"),
            Column { refers: Some("account"), ..column("new_accountid", "契約者", "Lookup") },
            column("new_rent", "月額賃料", "Money"),
            column("new_startdate", "契約開始日", "DateTime"),
        ]
    };
    let contract_columns = || {
        vec![
            column("new_contractnumber", "契約番号", "String"),
            Column { refers: Some("account"), ..column("new_accountid", "契約者", "Lookup") },
            column("new_monthlyrent", "月額賃料", "Money"),
            column("new_startdate", "契約開始日", "DateTime"),
        ]
    };
    let legacy = Database {
        key: "legacy",
        name: legacy_name,
        table_list: vec![
            table_make("account", "取引先", "accounts", "accountid", "name", account_columns(), account_legacy),
            table_make("contact", "取引先担当者", "contacts", "contactid", "fullname", contact_columns(), contact_legacy),
            table_make("new_lease", "賃貸契約", "new_leases", "new_leaseid", "new_name", lease_columns(), lease_legacy),
        ],
        choice_list: vec![rank(1)],
        user_id: rng.guid(),
    };
    let cloud = Database {
        key: "cloud",
        name: cloud_name,
        table_list: vec![
            table_make("account", "取引先", "accounts", "accountid", "name", account_columns(), account_cloud),
            table_make("contact", "取引先担当者", "contacts", "contactid", "fullname", contact_columns(), contact_cloud),
            table_make("new_contract", "契約", "new_contracts", "new_contractid", "new_contractnumber", contract_columns(), contract_cloud),
        ],
        choice_list: vec![rank(RANK_CLOUD_BASE)],
        user_id: rng.guid(),
    };
    let expect_list = vec![
        Expect { id: "demo-account-count", count_of_tables: Some((ACCOUNT_COUNT as u64, ACCOUNT_COUNT as u64 - 3)), count: None },
        Expect { id: "demo-account", count_of_tables: None, count: Some([ACCOUNT_COUNT as u64, ACCOUNT_COUNT as u64 - 3 - 4 - 2, 6, 3, 0, 0]) },
        Expect { id: "demo-contact", count_of_tables: None, count: Some([CONTACT_COUNT as u64, CONTACT_COUNT as u64 - 2 - 5 - 3 - 1, 8, 2, 0, 1]) },
        Expect { id: "demo-lease", count_of_tables: None, count: Some([LEASE_COUNT as u64, LEASE_COUNT as u64 - 2 - 2 - 3, 3, 2, 2, 0]) },
        Expect { id: "demo-contact-count", count_of_tables: Some((CONTACT_COUNT as u64, CONTACT_COUNT as u64 - 2)), count: None },
    ];
    World { legacy, cloud, expect_list }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_world_is_the_same_every_time() {
        let (one, two) = (world_make(), world_make());
        assert_eq!(one.legacy.table("contact").row_list, two.legacy.table("contact").row_list);
        assert_eq!(one.cloud.table("new_contract").row_list.len(), LEASE_COUNT);
        assert_eq!(one.cloud.table("account").row_list.len(), ACCOUNT_COUNT - 3);
        // ids are its own and in the order the database keeps them
        let table = one.legacy.table("account");
        assert_eq!(table.by_id.len(), ACCOUNT_COUNT);
        assert!(table.key_list.windows(2).all(|pair| pair[0] < pair[1]));
        assert_eq!(full_width("03-12"), "０３－１２");
    }
}
