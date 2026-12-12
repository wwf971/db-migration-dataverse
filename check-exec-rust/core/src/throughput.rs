//! How much a run asks of each database at once (doc/chk_impl_exec_tool.md#workers, the reason:
//! doc/dmt_core_connection.md#requests-at-once): two settings of each connection, and the workers of a
//! run that follow from them.
//!
//! ```text
//! workerPerConnection   auto | 1…64     the batches going at once as this account
//!                                       auto: what the database recommends (Dataverse online answers it,
//!                                       x-ms-dop-hint, for the environment: shared by the connections of a
//!                                       side reaching the same url), else 4
//! rowsPerRequest        auto | 1…5000   the rows one request reads with their columns
//!                                       auto: the plan's pageSize, else a batch: one request a side a batch
//! ```
//!
//! A connection file may say both (`option` of its data, as the connections of the other tools say
//! `retryMax`); the window changes them for as long as it is open. The workers of a run are as many as
//! the side that carries fewer allows (and the plan's maxConcurrency, when it says one): worker n works as
//! the account of each side its place in the order below gives it, the accounts taking turns.
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::sync::Arc;

use crate::driver::auth::Connection;
use crate::error::{Result, invalid};

pub const WORKER_MAX: usize = 64;
pub const ROWS_PER_REQUEST_MAX: usize = 5000;
/// the workers of a side when nothing says better: about what one account keeps busy on Dataverse
/// online without being throttled (20 minutes of server time within 5 minutes, for each user)
pub const WORKER_AUTO_DEFAULT: usize = 4;

/// the two settings of a connection: None is auto
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Throughput {
    pub worker_per_connection: Option<usize>,
    pub rows_per_request: Option<usize>,
}

fn setting_read(said: Option<&Value>, key: &str, max: usize) -> Result<Option<usize>> {
    match said {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(text)) if text.trim().eq_ignore_ascii_case("auto") || text.trim().is_empty() => Ok(None),
        Some(value) => {
            let number = value.as_u64().or_else(|| value.as_str().and_then(|text| text.trim().parse::<u64>().ok()));
            match number {
                Some(number) if number >= 1 && number as usize <= max => Ok(Some(number as usize)),
                _ => Err(invalid(format!("{key} is auto, or a whole number from 1 to {max}"))),
            }
        }
    }
}

impl Throughput {
    /// as a connection file says it (data.option); what it says wrongly is auto
    pub fn of_option(option: &Value) -> Throughput {
        Throughput {
            worker_per_connection: setting_read(option.get("workerPerConnection"), "workerPerConnection", WORKER_MAX).unwrap_or(None),
            rows_per_request: setting_read(option.get("rowsPerRequest"), "rowsPerRequest", ROWS_PER_REQUEST_MAX).unwrap_or(None),
        }
    }

    /// changed as a person says it (connection/option/set): a key not said is kept
    pub fn with(self, param: &Value) -> Result<Throughput> {
        Ok(Throughput {
            worker_per_connection: if param.get("workerPerConnection").is_some() { setting_read(param.get("workerPerConnection"), "workerPerConnection", WORKER_MAX)? } else { self.worker_per_connection },
            rows_per_request: if param.get("rowsPerRequest").is_some() { setting_read(param.get("rowsPerRequest"), "rowsPerRequest", ROWS_PER_REQUEST_MAX)? } else { self.rows_per_request },
        })
    }

    pub fn view(&self) -> Value {
        let said = |value: Option<usize>| value.map(|number| json!(number)).unwrap_or_else(|| json!("auto"));
        json!({ "workerPerConnection": said(self.worker_per_connection), "rowsPerRequest": said(self.rows_per_request) })
    }
}

/// the rows one request of this connection reads: what it says, else the plan's pageSize, else a batch
pub fn rows_per_request(connection: &Connection, plan_page_size: Option<usize>, batch_size: usize) -> usize {
    connection.throughput().rows_per_request.or(plan_page_size).unwrap_or(batch_size).clamp(1, ROWS_PER_REQUEST_MAX)
}

/// the workers a connection carries, and whence: said | hint (the database recommends) | default
#[derive(Debug, Clone, PartialEq)]
pub struct Share {
    pub count: usize,
    pub from: &'static str,
}

/// the workers of each connection of a side: what each says; the connections left to auto share,
/// a url among them, what the database recommends (else WORKER_AUTO_DEFAULT), at least one each
pub fn share_list(connection_list: &[Arc<Connection>]) -> Vec<Share> {
    let mut out: Vec<Option<Share>> = connection_list.iter().map(|connection| connection.throughput().worker_per_connection.map(|count| Share { count, from: "said" })).collect();
    let mut auto_by_url: BTreeMap<String, Vec<usize>> = BTreeMap::new();
    for (position, connection) in connection_list.iter().enumerate() {
        if out[position].is_none() {
            auto_by_url.entry(connection.config.url.trim().trim_end_matches('/').to_lowercase()).or_default().push(position);
        }
    }
    for position_list in auto_by_url.values() {
        let hint = position_list.iter().filter_map(|position| connection_list[*position].dop_hint()).max();
        let (total, from) = match hint {
            Some(hint) => (hint.clamp(1, WORKER_MAX * position_list.len()), "hint"),
            None => (WORKER_AUTO_DEFAULT, "default"),
        };
        let (each, extra) = (total / position_list.len(), total % position_list.len());
        for (rank, position) in position_list.iter().enumerate() {
            out[*position] = Some(Share { count: (each + usize::from(rank < extra)).clamp(1, WORKER_MAX), from });
        }
    }
    out.into_iter().map(|one| one.unwrap_or(Share { count: 1, from: "default" })).collect()
}

/// the accounts of a side in the order workers take them: each in turn, as long as it carries more
fn slot_list_of(share_list: &[Share]) -> Vec<usize> {
    let mut left: Vec<usize> = share_list.iter().map(|share| share.count).collect();
    let mut out = Vec::new();
    while left.iter().any(|count| *count > 0) {
        for (position, count) in left.iter_mut().enumerate() {
            if *count > 0 {
                out.push(position);
                *count -= 1;
            }
        }
    }
    out
}

/// the workers of a run: how many, which account of each side each one works as, and what holds
/// their number down
#[derive(Debug, Clone)]
pub struct WorkerPlan {
    pub count: usize,
    pub source: Vec<Share>,
    pub target: Vec<Share>,
    /// worker n (from 1) works as source[source_slot[n - 1]] and target[target_slot[n - 1]]
    pub source_slot: Vec<usize>,
    pub target_slot: Vec<usize>,
    /// source | target | plan (its maxConcurrency) | asked (the command line)
    pub limit_by: &'static str,
}

impl WorkerPlan {
    pub fn of(source: &[Arc<Connection>], target: &[Arc<Connection>], plan_cap: Option<usize>, asked_cap: Option<usize>) -> WorkerPlan {
        let (source_share, target_share) = (share_list(source), share_list(target));
        let source_slot = slot_list_of(&source_share);
        let target_slot = slot_list_of(&target_share);
        let mut count = source_slot.len().min(target_slot.len());
        let mut limit_by = if source_slot.len() <= target_slot.len() { "source" } else { "target" };
        for (cap, by) in [(plan_cap, "plan"), (asked_cap, "asked")] {
            if let Some(cap) = cap.filter(|cap| *cap < count) {
                count = cap;
                limit_by = by;
            }
        }
        WorkerPlan { count: count.clamp(1, WORKER_MAX), source: source_share, target: target_share, source_slot, target_slot, limit_by }
    }

    /// the account of a side worker n (from 1) works as
    pub fn connection_of<'a>(&self, list: &'a [Arc<Connection>], side: &str, worker: usize) -> &'a Arc<Connection> {
        let slot = if side == "source" { &self.source_slot } else { &self.target_slot };
        let position = slot.get(worker.saturating_sub(1)).copied().unwrap_or((worker.saturating_sub(1)) % list.len().max(1));
        &list[position.min(list.len().saturating_sub(1))]
    }

    pub fn view(&self) -> Value {
        let side = |list: &[Share], slot: &[usize]| -> Value {
            json!(list.iter().enumerate().map(|(position, share)| json!({ "workerCount": share.count, "from": share.from, "used": slot.iter().take(self.count).filter(|one| **one == position).count() })).collect::<Vec<_>>())
        };
        json!({ "count": self.count, "limitBy": self.limit_by, "source": side(&self.source, &self.source_slot), "target": side(&self.target, &self.target_slot) })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::driver::connection::ConnectionConfig;

    fn connection(url: &str, option: Value, hint: Option<usize>) -> Arc<Connection> {
        let config = ConnectionConfig {
            name: url.into(), key: String::new(), method: "webapi".into(), url: url.into(), api_version: "9.2".into(), auth: json!({ "kind": "none" }), option, path: String::new(), text: String::new(),
        };
        let one = Connection::new(config, Default::default());
        one.dop_hint_set(hint);
        Arc::new(one)
    }

    #[test]
    fn a_setting_is_auto_or_a_number_in_its_range() {
        assert_eq!(Throughput::of_option(&json!({})), Throughput::default());
        assert_eq!(Throughput::of_option(&json!({ "workerPerConnection": 8, "rowsPerRequest": "2000" })), Throughput { worker_per_connection: Some(8), rows_per_request: Some(2000) });
        assert_eq!(Throughput::of_option(&json!({ "workerPerConnection": 0, "rowsPerRequest": "auto" })), Throughput::default());
        assert!(Throughput::default().with(&json!({ "rowsPerRequest": 6000 })).is_err());
        assert_eq!(Throughput::default().with(&json!({ "workerPerConnection": 2 })).unwrap().worker_per_connection, Some(2));
    }

    #[test]
    fn the_workers_follow_the_side_that_carries_fewer() {
        // one account each side, nothing said: the database's hint where it gives one, else 4
        let source = vec![connection("http://legacy", json!({}), None)];
        let target = vec![connection("https://cloud", json!({}), Some(8))];
        let plan = WorkerPlan::of(&source, &target, None, None);
        assert_eq!((plan.count, plan.limit_by), (4, "source"));
        assert_eq!(plan.target[0], Share { count: 8, from: "hint" });
        // two accounts of one environment share its hint; a third says its own
        let target = vec![connection("https://cloud", json!({}), Some(8)), connection("https://cloud/", json!({}), Some(8)), connection("https://other", json!({ "workerPerConnection": 3 }), None)];
        assert_eq!(share_list(&target).iter().map(|one| one.count).collect::<Vec<_>>(), vec![4, 4, 3]);
        // the accounts take turns: worker 1 the first, worker 2 the second, …
        let plan = WorkerPlan::of(&[connection("http://legacy", json!({ "workerPerConnection": 16 }), None)], &target, Some(6), None);
        assert_eq!((plan.count, plan.limit_by), (6, "plan"));
        assert_eq!(plan.target_slot[..6], [0, 1, 2, 0, 1, 2]);
    }

    #[test]
    fn rows_per_request_is_said_or_a_batch() {
        let said = connection("http://a", json!({ "rowsPerRequest": 300 }), None);
        let auto = connection("http://a", json!({}), None);
        assert_eq!(rows_per_request(&said, Some(200), 1000), 300);
        assert_eq!(rows_per_request(&auto, Some(200), 1000), 200);
        assert_eq!(rows_per_request(&auto, None, 1000), 1000);
        assert_eq!(rows_per_request(&auto, None, 20000), ROWS_PER_REQUEST_MAX);
    }
}
