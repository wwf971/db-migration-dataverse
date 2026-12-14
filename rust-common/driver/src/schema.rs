//! What a database says of itself, read as python reads it (`backend/dmt/driver/webapi.py`, `base.py`,
//! `local.py`): the names of every table without their columns (one request), the global option sets, every
//! option set with the columns using it, tables with their columns, option sets, keys and N:N relationships, in
//! the neutral form of a schema (`dmt.schema/1`).
//!
//! The Web API is asked a table at a time by as many workers as the connection says (maxConcurrency), each with
//! an http connection of its own; what each found is put in the order the tables were listed, and said done in
//! that order (progress). A local database answers from its schema.json.

use serde_json::{Map, Value, json};
use std::sync::Mutex;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc;

use super::DriverError;
use super::webapi::Driver;
use dmt_base::value::{list_at, py_str, text_at, text_of, truthy};

pub const SCHEMA_FORMAT: &str = "dmt.schema/1";
const DEFINITION_SELECT: &str = "LogicalName,EntitySetName,PrimaryIdAttribute,PrimaryNameAttribute,IsIntersect,IsCustomEntity,DisplayName";
/// the names a $filter of EntityDefinitions carries at most: more of them are read by reading every definition
const FILTER_NAME_MAX: usize = 20;
const LOOKUP_TYPE_LIST: [&str; 3] = ["Lookup", "Customer", "Owner"];
const CHOICE_TYPE_LIST: [&str; 4] = ["Picklist", "State", "Status", "MultiSelectPicklist"];

/// the label a display name says: the user's, else the first one given
pub fn label_of(display: Option<&Value>) -> String {
    let Some(display) = display.filter(|one| one.is_object()) else { return String::new() };
    if let Some(label) = display.get("UserLocalizedLabel").filter(|one| one.is_object()).and_then(|one| one.get("Label")).filter(|one| truthy(Some(one))) {
        return py_str(label);
    }
    list_at(display, "LocalizedLabels").iter().find_map(|one| one.get("Label").filter(|label| truthy(Some(label))).map(py_str)).unwrap_or_default()
}

/// the labels of a display name by language
pub fn labels_of(display: Option<&Value>) -> Value {
    let Some(display) = display.filter(|one| one.is_object()) else { return json!({}) };
    let mut label_list: Vec<Value> = list_at(display, "LocalizedLabels").to_vec();
    if let Some(user) = display.get("UserLocalizedLabel").filter(|one| one.is_object()) {
        label_list.push(user.clone());
    }
    let mut out = Map::new();
    for one in label_list {
        let (Some(code), Some(label)) = (one.get("LanguageCode").filter(|value| !value.is_null()), one.get("Label").filter(|value| !value.is_null())) else { continue };
        out.insert(py_str(code), json!(py_str(label)));
    }
    Value::Object(out)
}

/// an option set as the metadata says it
pub fn choice_of(data: &Value, name: &str, display: Option<&Value>) -> Value {
    let option_list: Vec<Value> = match data.get("Options").filter(|one| !one.is_null()) {
        Some(options) => options.as_array().cloned().unwrap_or_default(),
        None => [data.get("FalseOption"), data.get("TrueOption")].into_iter().flatten().filter(|one| truthy(Some(one))).cloned().collect(),
    };
    let display = if !label_of(data.get("DisplayName")).is_empty() { data.get("DisplayName") } else { display };
    json!({
        "name": data.get("Name").filter(|one| truthy(Some(one))).cloned().unwrap_or_else(|| json!(name)),
        "displayName": label_of(display), "displayNameByLanguage": labels_of(display),
        "isGlobal": truthy(data.get("IsGlobal")), "isCustom": truthy(data.get("IsCustomOptionSet")),
        "optionList": option_list.iter().map(|one| json!({ "value": one.get("Value"), "label": label_of(one.get("Label")), "labelByLanguage": labels_of(one.get("Label")) })).collect::<Vec<_>>(),
    })
}

fn by_name(list: &mut [Value], key: &str) {
    list.sort_by(|one, two| text_at(one, key).cmp(text_at(two, key)));
}

/// a text as part of a url, as python's quote says it: everything but letters, digits and `-._~/` escaped
fn quote(text: &str) -> String {
    let mut out = String::new();
    for byte in text.bytes() {
        if byte.is_ascii_alphanumeric() || b"-._~/".contains(&byte) {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

impl Driver {
    fn definition_list(&self, table_filter: Option<&[String]>) -> Result<Vec<Value>, DriverError> {
        let mut path = format!("EntityDefinitions?$select={DEFINITION_SELECT}");
        if let Some(wanted) = table_filter.filter(|list| list.len() <= FILTER_NAME_MAX) {
            if wanted.is_empty() {
                return Ok(Vec::new());
            }
            let filter = wanted.iter().map(|name| format!("LogicalName eq '{name}'")).collect::<Vec<_>>().join(" or ");
            path.push_str(&format!("&$filter={}", quote(&filter)));
            return self.get_all(&path, &[]);
        }
        let definition_list = self.get_all(&path, &[])?;
        Ok(match table_filter {
            None => definition_list,
            Some(wanted) => definition_list.into_iter().filter(|one| wanted.iter().any(|name| name == text_at(one, "LogicalName"))).collect(),
        })
    }

    /// the names of every table, without their columns: [{ logical, name, entitySet, primaryId, isIntersect, isCustom }],
    /// by logical name. One request
    pub fn table_name_list(&self) -> Result<Vec<Value>, DriverError> {
        if let Some(store) = self.local() {
            self.stop().check()?;
            let mut out: Vec<Value> = list_at(&store.schema, "tableList")
                .iter()
                .map(|table| {
                    let mut one = Map::new();
                    for key in ["logical", "name", "entitySet", "primaryId", "isIntersect", "isCustom"] {
                        one.insert(key.into(), table.get(key).cloned().unwrap_or(Value::Null));
                    }
                    Value::Object(one)
                })
                .collect();
            by_name(&mut out, "logical");
            return Ok(out);
        }
        let mut out: Vec<Value> = self
            .definition_list(None)?
            .iter()
            .map(|one| {
                json!({ "logical": one.get("LogicalName"), "name": label_of(one.get("DisplayName")), "entitySet": one.get("EntitySetName"), "primaryId": one.get("PrimaryIdAttribute"),
                        "isIntersect": truthy(one.get("IsIntersect")), "isCustom": truthy(one.get("IsCustomEntity")) })
            })
            .collect();
        by_name(&mut out, "logical");
        Ok(out)
    }

    /// the global option sets with their options, by name; is_boolean_marked: a two-option set said so (what the
    /// complete scan of option sets says)
    pub fn choice_global_list(&self, is_boolean_marked: bool) -> Result<Vec<Value>, DriverError> {
        if let Some(store) = self.local() {
            self.stop().check()?;
            let mut out: Vec<Value> = list_at(&store.schema, "choiceList").iter().filter(|one| truthy(one.get("isGlobal"))).cloned().collect();
            by_name(&mut out, "name");
            return Ok(out);
        }
        let mut out = Vec::new();
        for one in self.get_all("GlobalOptionSetDefinitions", &[])? {
            if !truthy(one.get("Name")) {
                continue;
            }
            let mut choice = choice_of(&one, "", None);
            choice["isGlobal"] = json!(true);
            if is_boolean_marked {
                let is_boolean = text_at(&one, "OptionSetType") == "Boolean" || (one.get("Options").is_none() && (one.get("TrueOption").is_some() || one.get("FalseOption").is_some()));
                choice["isBoolean"] = json!(is_boolean);
            }
            out.push(choice);
        }
        by_name(&mut out, "name");
        Ok(out)
    }

    /// the option sets of the columns of a table: (column -> option set name, the option sets)
    fn choice_read(&self, logical: &str, include_boolean: bool, table_display: Option<&Value>) -> Result<(Map<String, Value>, Vec<Value>), DriverError> {
        let mut by_column = Map::new();
        let mut choice_list = Vec::new();
        let mut cast_list = vec!["PicklistAttributeMetadata", "StateAttributeMetadata", "StatusAttributeMetadata", "MultiSelectPicklistAttributeMetadata"];
        if include_boolean {
            cast_list.push("BooleanAttributeMetadata");
        }
        for cast in cast_list {
            let path = format!("EntityDefinitions(LogicalName='{logical}')/Attributes/Microsoft.Dynamics.CRM.{cast}?$select=LogicalName,DisplayName&$expand=OptionSet");
            for one in self.get_all(&path, &[])? {
                let column = text_of(one.get("LogicalName").unwrap_or(&Value::Null));
                let empty = json!({});
                let mut choice = choice_of(one.get("OptionSet").filter(|set| truthy(Some(set))).unwrap_or(&empty), &format!("{logical}_{column}"), one.get("DisplayName"));
                // only the complete scan says which sets are two-option ones and where each is used
                if include_boolean {
                    choice["isBoolean"] = json!(cast == "BooleanAttributeMetadata");
                    choice["usageList"] = json!([{
                        "table": logical, "tableDisplayName": label_of(table_display), "tableDisplayNameByLanguage": labels_of(table_display),
                        "column": column, "columnDisplayName": label_of(one.get("DisplayName")), "columnDisplayNameByLanguage": labels_of(one.get("DisplayName")),
                    }]);
                }
                by_column.insert(column, choice["name"].clone());
                choice_list.push(choice);
            }
        }
        Ok((by_column, choice_list))
    }

    /// Every option set, global and local, used or not, each with the columns using it (usageList)
    pub fn choice_all_list(&self, progress: &mut dyn FnMut(&str)) -> Result<Vec<Value>, DriverError> {
        if let Some(store) = self.local() {
            return Ok(choice_all_of_schema(&store.schema, self.choice_global_list(false)?));
        }
        let mut choice_list = self.choice_global_list(true)?;
        let definition_list = self.definition_list(None)?;
        let read_list = self.in_order(&definition_list, &|driver, one| driver.choice_read(text_at(one, "LogicalName"), true, one.get("DisplayName")), progress)?;
        let mut usage_by_global: Map<String, Value> = Map::new();
        for (_, (_, read)) in read_list {
            for one in read {
                if truthy(one.get("isGlobal")) {
                    let usage = usage_by_global.entry(text_of(&one["name"])).or_insert_with(|| json!([]));
                    if let (Value::Array(list), Some(more)) = (usage, one.get("usageList").and_then(Value::as_array)) {
                        list.extend(more.iter().cloned());
                    }
                } else {
                    choice_list.push(one);
                }
            }
        }
        for one in choice_list.iter_mut() {
            if truthy(one.get("isGlobal")) {
                let mut usage = usage_by_global.get(&text_of(&one["name"])).and_then(Value::as_array).cloned().unwrap_or_default();
                usage.sort_by(|a, b| (text_at(a, "table"), text_at(a, "column")).cmp(&(text_at(b, "table"), text_at(b, "column"))));
                one["usageList"] = json!(usage);
            }
        }
        Ok(choice_list_keyed(choice_list))
    }

    /// The tables named (none named: every one) with their columns, the option sets they use and the N:N
    /// relationships naming them: a schema in the neutral form. progress: said of each table read, in order
    pub fn schema_read(&self, table_filter: Option<&[String]>, progress: &mut dyn FnMut(&str)) -> Result<Value, DriverError> {
        if let Some(store) = self.local() {
            self.stop().check()?;
            let mut schema = store.schema.clone();
            if let Some(wanted) = table_filter.filter(|list| !list.is_empty()) {
                let table_list: Vec<Value> = list_at(&schema, "tableList").iter().filter(|table| wanted.iter().any(|name| name == text_at(table, "logical"))).cloned().collect();
                schema["tableList"] = json!(table_list);
            }
            return Ok(schema);
        }
        let definition_list = self.definition_list(table_filter.filter(|list| !list.is_empty()))?;
        let read_list = self.in_order(&definition_list, &|driver, one| driver.table_read(one), progress)?;
        let mut table_list = Vec::new();
        let mut choice_by: Map<String, Value> = Map::new();
        let mut many_by: Map<String, Value> = Map::new();
        for (_, (table, choice_list, many)) in read_list {
            table_list.push(table);
            for choice in choice_list {
                choice_by.entry(text_of(&choice["name"])).or_insert(choice);
            }
            for rel in many {
                many_by.entry(text_of(&rel["schema"])).or_insert(rel);
            }
        }
        by_name(&mut table_list, "logical");
        let mut choice_list: Vec<Value> = choice_by.into_iter().map(|(_, one)| one).collect();
        by_name(&mut choice_list, "name");
        let mut many_list: Vec<Value> = many_by.into_iter().map(|(_, one)| one).collect();
        by_name(&mut many_list, "schema");
        Ok(json!({ "format": SCHEMA_FORMAT, "tableList": table_list, "choiceList": choice_list, "relationshipManyToManyList": many_list }))
    }

    /// one table as the metadata says it: (the table, the option sets of its columns, its N:N relationships)
    fn table_read(&self, definition: &Value) -> Result<(Value, Vec<Value>, Vec<Value>), DriverError> {
        let logical = text_at(definition, "LogicalName").to_string();
        let root = format!("EntityDefinitions(LogicalName='{logical}')");
        let attribute_list = self.get_all(&format!("{root}/Attributes?$select=LogicalName,AttributeType,DisplayName,RequiredLevel,IsValidForCreate,IsValidForUpdate,IsValidForRead,AttributeOf,IsPrimaryId,IsPrimaryName"), &[])?;
        let mut max_by: Map<String, Value> = Map::new();
        for cast in ["StringAttributeMetadata", "MemoAttributeMetadata"] {
            for one in self.get_all(&format!("{root}/Attributes/Microsoft.Dynamics.CRM.{cast}?$select=LogicalName,MaxLength"), &[])? {
                max_by.insert(text_of(one.get("LogicalName").unwrap_or(&Value::Null)), one.get("MaxLength").cloned().unwrap_or(Value::Null));
            }
        }
        let target_by: Map<String, Value> = self
            .get_all(&format!("{root}/Attributes/Microsoft.Dynamics.CRM.LookupAttributeMetadata?$select=LogicalName,Targets"), &[])?
            .into_iter()
            .map(|one| (text_of(one.get("LogicalName").unwrap_or(&Value::Null)), one.get("Targets").filter(|targets| truthy(Some(targets))).cloned().unwrap_or(json!([]))))
            .collect();
        let (choice_by_column, choice_list) = self.choice_read(&logical, false, None)?;
        let mut navigation_by: Map<String, Value> = Map::new();
        for rel in self.get_all(&format!("{root}/ManyToOneRelationships?$select=ReferencingAttribute,ReferencedEntity,ReferencingEntityNavigationPropertyName,SchemaName"), &[])? {
            let by = navigation_by.entry(text_of(rel.get("ReferencingAttribute").unwrap_or(&Value::Null))).or_insert_with(|| json!({}));
            by[text_of(rel.get("ReferencedEntity").unwrap_or(&Value::Null))] = rel.get("ReferencingEntityNavigationPropertyName").cloned().unwrap_or(Value::Null);
        }
        let key_list: Vec<Value> = self
            .get_all(&format!("{root}/Keys?$select=LogicalName,KeyAttributes"), &[])?
            .iter()
            .map(|key| json!({ "logical": key.get("LogicalName"), "columnList": key.get("KeyAttributes").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!([])) }))
            .collect();
        let many: Vec<Value> = self
            .get_all(&format!("{root}/ManyToManyRelationships?$select=SchemaName,IntersectEntityName,Entity1LogicalName,Entity1IntersectAttribute,Entity1NavigationPropertyName,Entity2LogicalName,Entity2IntersectAttribute,Entity2NavigationPropertyName"), &[])?
            .iter()
            .map(|rel| {
                json!({ "schema": rel.get("SchemaName"), "intersect": rel.get("IntersectEntityName"),
                        "table1": rel.get("Entity1LogicalName"), "column1": rel.get("Entity1IntersectAttribute"), "navigation1": rel.get("Entity1NavigationPropertyName"),
                        "table2": rel.get("Entity2LogicalName"), "column2": rel.get("Entity2IntersectAttribute"), "navigation2": rel.get("Entity2NavigationPropertyName") })
            })
            .collect();
        let mut column_list = Vec::new();
        for attribute in &attribute_list {
            if truthy(attribute.get("AttributeOf")) || text_at(attribute, "AttributeType") == "Virtual" {
                continue;
            }
            let name = text_of(attribute.get("LogicalName").unwrap_or(&Value::Null));
            let level = attribute.get("RequiredLevel").and_then(|one| one.get("Value")).and_then(Value::as_str).unwrap_or("");
            let kind = attribute.get("AttributeType").cloned().unwrap_or(Value::Null);
            let mut column = Map::new();
            column.insert("logical".into(), json!(name));
            column.insert("name".into(), json!(label_of(attribute.get("DisplayName"))));
            column.insert("type".into(), kind.clone());
            column.insert("isRequired".into(), json!(level == "ApplicationRequired" || level == "SystemRequired"));
            column.insert("isValidForCreate".into(), json!(attribute.get("IsValidForCreate") != Some(&Value::Bool(false))));
            column.insert("isValidForUpdate".into(), json!(attribute.get("IsValidForUpdate") != Some(&Value::Bool(false))));
            // a column a row never answers stays in the reading, said so; only when false, as readings are large
            if attribute.get("IsValidForRead") == Some(&Value::Bool(false)) {
                column.insert("isValidForRead".into(), json!(false));
            }
            if truthy(attribute.get("IsPrimaryId")) {
                column.insert("isPrimaryId".into(), json!(true));
            }
            if truthy(attribute.get("IsPrimaryName")) {
                column.insert("isPrimaryName".into(), json!(true));
            }
            if let Some(max) = max_by.get(&name).filter(|one| truthy(Some(one))) {
                column.insert("maxLength".into(), max.clone());
            }
            let kind = kind.as_str().unwrap_or("");
            if LOOKUP_TYPE_LIST.contains(&kind) {
                let target_list = target_by.get(&name).cloned().unwrap_or(json!([]));
                column.insert("targetList".into(), target_list.clone());
                if let Some(Value::Object(navigation)) = navigation_by.get(&name).filter(|one| truthy(Some(one))) {
                    let chosen = match target_list.as_array().and_then(|list| list.first()) {
                        Some(first) => navigation.get(&text_of(first)).cloned().unwrap_or(Value::Null),
                        None => navigation.values().next().cloned().unwrap_or(Value::Null),
                    };
                    column.insert("navigation".into(), chosen);
                    if navigation.len() > 1 {
                        column.insert("navigationByTarget".into(), Value::Object(navigation.clone()));
                    }
                }
            }
            if CHOICE_TYPE_LIST.contains(&kind) {
                if let Some(choice) = choice_by_column.get(&name) {
                    column.insert("choice".into(), choice.clone());
                }
            }
            column_list.push(Value::Object(column));
        }
        column_list.sort_by(|one, two| (!truthy(one.get("isPrimaryId")), text_at(one, "logical")).cmp(&(!truthy(two.get("isPrimaryId")), text_at(two, "logical"))));
        let table = json!({
            "logical": logical, "name": label_of(definition.get("DisplayName")), "entitySet": definition.get("EntitySetName"),
            "primaryId": definition.get("PrimaryIdAttribute"), "primaryName": definition.get("PrimaryNameAttribute"),
            "isIntersect": truthy(definition.get("IsIntersect")), "isCustom": truthy(definition.get("IsCustomEntity")),
            "columnList": column_list, "keyList": key_list,
        });
        Ok((table, choice_list, many))
    }

    /// what read answers of each definition, by workers of their own (the connection's maxConcurrency), in the
    /// order of the definitions; each said done (progress) in that order. The first refusal, in that order, is
    /// answered
    fn in_order<R: Send>(&self, definition_list: &[Value], read: &(dyn Fn(&Driver, &Value) -> Result<R, DriverError> + Sync), progress: &mut dyn FnMut(&str)) -> Result<Vec<(String, R)>, DriverError> {
        let count = definition_list.len();
        let worker_count = (self.connection.config.option_f64("maxConcurrency", 8.0).max(1.0) as usize).min(count.max(1));
        let slot_list: Vec<Mutex<Option<Result<R, DriverError>>>> = (0..count).map(|_| Mutex::new(None)).collect();
        let next = AtomicUsize::new(0);
        let (done_send, done_receive) = mpsc::channel::<usize>();
        let mut out = Vec::new();
        let mut first_error: Option<DriverError> = None;
        std::thread::scope(|scope| {
            for _ in 0..worker_count {
                let done_send = done_send.clone();
                let (slot_list, next) = (&slot_list, &next);
                scope.spawn(move || {
                    let driver = match self.worker() {
                        Ok(driver) => driver,
                        Err(error) => {
                            // the first definition not taken yet carries why no worker could be made
                            let index = next.fetch_add(1, Ordering::SeqCst);
                            if index < count {
                                *slot_list[index].lock().unwrap_or_else(|poison| poison.into_inner()) = Some(Err(error));
                                let _ = done_send.send(index);
                            }
                            return;
                        }
                    };
                    loop {
                        let index = next.fetch_add(1, Ordering::SeqCst);
                        if index >= count {
                            break;
                        }
                        let found = read(&driver, &definition_list[index]);
                        let is_error = found.is_err();
                        *slot_list[index].lock().unwrap_or_else(|poison| poison.into_inner()) = Some(found);
                        let _ = done_send.send(index);
                        if is_error {
                            // the others stop taking more: what is taken is answered in order
                            next.store(count, Ordering::SeqCst);
                            break;
                        }
                    }
                });
            }
            drop(done_send);
            let mut said = 0;
            while said < count {
                let ready = slot_list[said].lock().unwrap_or_else(|poison| poison.into_inner()).take();
                match ready {
                    Some(Ok(found)) => {
                        let logical = text_at(&definition_list[said], "LogicalName").to_string();
                        progress(&logical);
                        out.push((logical, found));
                        said += 1;
                    }
                    Some(Err(error)) => {
                        first_error = Some(error);
                        next.store(count, Ordering::SeqCst);
                        break;
                    }
                    None => {
                        if done_receive.recv().is_err() {
                            // every worker is done and this one was never read: one of them stopped first
                            break;
                        }
                    }
                }
            }
        });
        if let Some(error) = first_error {
            return Err(error);
        }
        if out.len() < count {
            return Err(DriverError::new("the tables could not all be read", 0));
        }
        Ok(out)
    }
}

/// every option set of a schema, global and local, with the global ones listed besides, each with the columns
/// using it (python's Driver.choice_all_list)
fn choice_all_of_schema(schema: &Value, global_list: Vec<Value>) -> Vec<Value> {
    let mut choice_by: Vec<((bool, String), Value)> = Vec::new();
    let mut put = |key: (bool, String), one: Value| match choice_by.iter_mut().find(|(each, _)| *each == key) {
        Some((_, found)) => *found = one,
        None => choice_by.push((key, one)),
    };
    for one in list_at(schema, "choiceList") {
        put((truthy(one.get("isGlobal")), text_of(one.get("name").unwrap_or(&Value::Null))), one.clone());
    }
    for one in global_list {
        put((true, text_of(one.get("name").unwrap_or(&Value::Null))), one);
    }
    let mut usage_by: Map<String, Value> = Map::new();
    for table in list_at(schema, "tableList") {
        for column in list_at(table, "columnList") {
            if let Some(choice) = column.get("choice").filter(|one| truthy(Some(one))) {
                let usage = usage_by.entry(text_of(choice)).or_insert_with(|| json!([]));
                if let Value::Array(list) = usage {
                    list.push(json!({ "table": table.get("logical"), "tableDisplayName": table.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")),
                                      "column": column.get("logical"), "columnDisplayName": column.get("name").filter(|one| truthy(Some(one))).cloned().unwrap_or(json!("")) }));
                }
            }
        }
    }
    let out: Vec<Value> = choice_by
        .into_iter()
        .map(|(_, mut one)| {
            let mut usage = usage_by.get(&text_of(one.get("name").unwrap_or(&Value::Null))).and_then(Value::as_array).cloned().unwrap_or_default();
            usage.sort_by(|a, b| (text_at(a, "table"), text_at(a, "column")).cmp(&(text_at(b, "table"), text_at(b, "column"))));
            one["usageList"] = json!(usage);
            one
        })
        .collect();
    choice_list_keyed(out)
}

/// option sets one by (whether global, name), the last of a key kept in the place of the first, the global ones
/// first, by name
fn choice_list_keyed(list: Vec<Value>) -> Vec<Value> {
    let mut by: Vec<((bool, String), Value)> = Vec::new();
    for one in list {
        let key = (truthy(one.get("isGlobal")), text_of(one.get("name").unwrap_or(&Value::Null)));
        match by.iter_mut().find(|(each, _)| *each == key) {
            Some((_, found)) => *found = one,
            None => by.push((key, one)),
        }
    }
    let mut out: Vec<((bool, String), Value)> = by;
    out.sort_by(|(one, _), (two, _)| (!one.0, &one.1).cmp(&(!two.0, &two.1)));
    out.into_iter().map(|(_, one)| one).collect()
}
