//! Ids in the order a Dataverse database keeps them: the order SQL Server gives a uniqueidentifier
//! (the last group of the text first, then the fourth, then the bytes of the first three groups,
//! each read as stored). A keyset scan and batches cut by ranges of ids hold only in this order
//! (backend/dmt/util/ids.py guid_sort_key).

pub fn guid_sort_key(guid: &str) -> String {
    let text = guid.to_lowercase().replace(['{', '}'], "");
    let part: Vec<&str> = text.split('-').collect();
    if part.len() != 5 {
        return text;
    }
    let reverse = |hex: &str| -> String {
        let byte_list: Vec<&str> = (0..hex.len()).step_by(2).filter_map(|start| hex.get(start..(start + 2).min(hex.len()))).collect();
        byte_list.into_iter().rev().collect()
    };
    format!("{}{}{}{}{}", part[4], part[3], reverse(part[2]), reverse(part[1]), reverse(part[0]))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_ordered_as_the_database_orders_them() {
        assert_eq!(guid_sort_key("01020304-0506-0708-090A-0B0C0D0E0F10"), "0b0c0d0e0f10090a0807060504030201");
        let mut id_list = vec!["ffffffff-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002", "00000000-0000-0000-0001-000000000001"];
        id_list.sort_by_key(|id| guid_sort_key(id));
        assert_eq!(id_list, vec!["ffffffff-0000-0000-0000-000000000001", "00000000-0000-0000-0001-000000000001", "00000000-0000-0000-0000-000000000002"]);
    }
}
