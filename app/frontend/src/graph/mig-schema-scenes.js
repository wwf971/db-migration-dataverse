// The scenes of a migration schema (doc/dmt_core_mig_schema.md#in-the-app): its frozen tables of both
// sides and its maps, written as the data items of the migration model of react-doc's package
// cloud-dev-vis (schema-table, schema-choice, mapping-table, mapping-column, mapping-choice:
// power-platform-migration.md#data-items), so the scenes that package generates draw them: the two
// ER diagrams with a line per table map, a pair of tables with a line per column, one column through
// its steps, the option set mappings value to value. The app builds the data; the framework draws it.
//
//   /maps                      the schema mapping: both sides, a line per table map
//   /maps/{pair}               a pair of tables: a line per column, the columns not migrated to their card
//   /maps/{pair}/{column}      one column through its steps
//   /maps/source, /maps/target the ER diagram of one side, as frozen; /maps/{side}/{table} …
//   /maps/choice[/{pair}]      the option set mappings, value to value
//
// A view of a schema may be narrowed by a table scope of each side (migSchemaScoped,
// doc/dmt_core_scope.md#narrowing-a-view): only the tables of the scope are drawn on that side, and
// the table maps between what is drawn; a map whose other table is out of the scope of the other
// side is said on the card of the table it leaves (never dropped without a word).
//
// The provider of cloud-dev-vis keeps its scenes under /overview (with the reports of a migration
// project, which a schema has not): the provider here is that one with its paths moved under /maps,
// and the links inside its diagrams with them.
import { migrationModelBuild, migrationPairBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationData.js';
import { migrationProviderBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/MigrationScenes.js';

export const MIG_SCHEMA_SCENE_ROOT = '/maps';
const INNER_ROOT = '/overview';
const INNER_MAPPING = '/overview/mapping';
const SIDE_LIST = ['source', 'target'];
// the segments of /maps that are not a pair of tables (a pair always holds "--")
const SEGMENT_OWN = new Set(['source', 'target', 'choice']);
// the keys of a diagram (and of a scene) holding a path of a scene
const PATH_KEY_SET = new Set(['path', 'link', 'scene', 'focusPath']);

// the words of the neutral form's column types as the cards say them (dmt/schema/snapshot_format.py)
const TYPE_LABEL = {
  Uniqueidentifier: 'Unique identifier', String: 'Text', Memo: 'Multiline text', Integer: 'Whole number', BigInt: 'Big integer', Decimal: 'Decimal number',
  Double: 'Float', Money: 'Currency', Boolean: 'Yes/No', DateTime: 'DateTime', Picklist: 'Choice', MultiSelectPicklist: 'Choices', State: 'Status',
  Status: 'Status reason', Lookup: 'Lookup', Customer: 'Customer', Owner: 'Owner', EntityName: 'Entity name', Virtual: 'Virtual',
};
const LOOKUP_TYPE_SET = new Set(['Lookup', 'Customer', 'Owner']);

export const typeLabelOf = (type) => TYPE_LABEL[type] ?? type ?? '';

const tableKeyOf = (side, logical) => `${side}.table.${logical}`;
const choiceKeyOf = (side, name) => `${side}.choice.${name}`;

// a step of a column as the scenes draw it: its name, and its parameters as its description
function stepDrawn(step, opLabelOf) {
  const param = Object.entries(step).filter(([key]) => !['op', 'name', 'description'].includes(key))
    .map(([key, value]) => `${key}: ${typeof value === 'object' ? JSON.stringify(value) : value}`).join(', ');
  return { op: 'text', name: step.name || opLabelOf(step.op), description: [step.description, param].filter(Boolean).join(' · ') };
}

// the items of the migration model for a schema as mig-schema/get answers it.
//   word(id, english)   the words of the scenes and of the states, in the language of the app
export function migSchemaItemListBuild(schema, { word = (id, text) => text } = {}) {
  const itemList = [];
  const frozen = schema.frozen ?? {};
  const tableMapBySource = new Map((schema.tableMapList ?? []).map((one) => [one.source ?? one.key, one]));
  // the columns of the source a person has not decided yet, and the tables not migrated: marked on their cards
  const undecidedBy = new Map();
  for (const one of schema.tableMapList ?? []) {
    for (const entry of one.columnList ?? []) {
      if (entry.source && (entry.process ?? 'undecided') === 'undecided') undecidedBy.set(`${one.source}.${entry.source}`, true);
    }
  }
  const reasonBy = new Map();
  for (const one of schema.tableMapList ?? []) {
    for (const entry of one.columnList ?? []) if (entry.source && entry.process === 'skip') reasonBy.set(`${one.source}.${entry.source}`, entry.reason ?? '');
  }
  for (const side of SIDE_LIST) {
    const tableList = frozen[side]?.tableList ?? [];
    const choiceList = frozen[side]?.choiceList ?? [];
    const tableSet = new Set(tableList.map((table) => table.logical));
    const choiceSet = new Set(choiceList.map((choice) => choice.name));
    for (const table of tableList) {
      const map = side === 'source' ? tableMapBySource.get(table.logical) : null;
      const columnList = (table.columnList ?? []).map((column) => {
        const one = { id: column.logical, name: column.name || column.logical, logical: column.logical, type: typeLabelOf(column.type) };
        if (column.logical === table.primaryId) one.key = 'PK';
        else if (LOOKUP_TYPE_SET.has(column.type)) {
          one.key = 'FK';
          const refer = (column.targetList ?? [])[0];
          if (refer && tableSet.has(refer)) one.lookup = tableKeyOf(side, refer);
          else if (refer) one.lookupTable = refer;
        }
        if (column.isRequired && column.logical !== table.primaryId) one.isRequired = true;
        if (column.choice && choiceSet.has(column.choice)) one.choice = choiceKeyOf(side, column.choice);
        if (side === 'source' && undecidedBy.has(`${table.logical}.${column.logical}`)) {
          one.tone = 'amber';
          one.description = word('undecidedColumn', 'Undecided: not migrated until a process is chosen');
        } else if (side === 'source' && reasonBy.has(`${table.logical}.${column.logical}`)) {
          one.description = `${word('skipColumn', 'Not migrated')}: ${reasonBy.get(`${table.logical}.${column.logical}`)}`;
        }
        return one;
      });
      const data = { db: side, logical: table.logical, name: table.name || table.logical, columnList };
      // narrowed by a scope: a map leaving what is drawn, said on its table
      const outside = schema.scopeOutside?.[side]?.get(table.logical);
      if (outside) Object.assign(data, { badge: side === 'source' ? word('targetOutside', '→ {table}: outside the scope').replace('{table}', outside) : word('sourceOutside', '← {table}: outside the scope').replace('{table}', outside) });
      else if (side === 'source' && map?.isSkipped) Object.assign(data, { tone: 'slate', badge: word('skipTable', 'Not migrated') });
      else if (side === 'source' && map && !map.target) Object.assign(data, { tone: 'amber', badge: word('targetMissing', 'No target yet') });
      else if (table.role === 'reference') Object.assign(data, { badge: word('reference', 'Looked up') });
      itemList.push({ key: tableKeyOf(side, table.logical), kind: 'schema-table', path: `/schema/${side}/table/${table.logical}`, data });
    }
    for (const choice of choiceList) {
      itemList.push({ key: choiceKeyOf(side, choice.name), kind: 'schema-choice', path: `/schema/${side}/choice/${choice.name}`,
        data: { db: side, logical: choice.name, name: choice.displayName || choice.name, optionList: (choice.optionList ?? []).map((option) => ({ value: option.value, label: option.label })),
          ...(choice.isGlobal === false ? { isGlobal: false } : {}) } });
    }
  }
  const sourceTableSet = new Set((frozen.source?.tableList ?? []).map((table) => table.logical));
  const targetTableSet = new Set((frozen.target?.tableList ?? []).map((table) => table.logical));
  const sourceChoiceSet = new Set((frozen.source?.choiceList ?? []).map((choice) => choice.name));
  const targetChoiceSet = new Set((frozen.target?.choiceList ?? []).map((choice) => choice.name));
  for (const map of schema.choiceMapList ?? []) {
    const source = map.source?.choice;
    const target = map.target?.choice;
    if (!sourceChoiceSet.has(source) || !targetChoiceSet.has(target)) continue;
    itemList.push({ key: `choice.${map.key}`, kind: 'mapping-choice', path: `/mapping/choice/${migrationPairBuild(source, target)}`,
      data: { source: choiceKeyOf('source', source), target: choiceKeyOf('target', target), label: map.name || map.key, optionList: (map.optionList ?? []).map((pair) => ({ from: pair.source, to: pair.target ?? null })) } });
  }
  const columnOf = (side, logical, column) => (frozen[side]?.tableList ?? []).find((table) => table.logical === logical)?.columnList?.find((one) => one.logical === column);
  const opLabelOf = (op) => word(`op:${op}`, op);
  for (const map of schema.tableMapList ?? []) {
    const source = map.source ?? map.key;
    if (map.isSkipped || !map.target || !sourceTableSet.has(source) || !targetTableSet.has(map.target)) continue;
    const columnKeyList = [];
    (map.columnList ?? []).forEach((entry, index) => {
      const process = entry.process ?? 'undecided';
      // undecided: no line (its column is marked on the card); not migrated: a line to that card
      if (process === 'undecided' && entry.source) return;
      const key = `column.${source}.${index}`;
      const data = { table: `map.${source}`, id: `c${index}`, source: entry.source ?? null, target: process === 'skip' ? null : entry.target ?? null, kind: process,
        name: entry.source || entry.target, label: '', stepList: [] };
      if (process === 'copy') {
        data.stepList = (entry.stepList ?? []).map((step) => stepDrawn(step, opLabelOf));
        data.label = data.stepList.map((step) => step.name).join(' → ');
      } else if (process === 'choice') {
        if (entry.choiceMap) {
          data.stepList = [{ op: 'choice', mapping: `choice.${entry.choiceMap}` }];
          data.label = (schema.choiceMapList ?? []).find((one) => one.key === entry.choiceMap)?.name ?? entry.choiceMap;
        } else if (entry.choiceMapInline) {
          const sourceChoice = columnOf('source', source, entry.source)?.choice;
          const targetChoice = columnOf('target', map.target, entry.target)?.choice;
          const inlineKey = `inline.${source}.${index}`;
          if (sourceChoiceSet.has(sourceChoice) && targetChoiceSet.has(targetChoice)) {
            itemList.push({ key: inlineKey, kind: 'mapping-choice', path: `/mapping/choice/${migrationPairBuild(sourceChoice, targetChoice)}`,
              data: { source: choiceKeyOf('source', sourceChoice), target: choiceKeyOf('target', targetChoice), label: `${source}.${entry.source}`,
                optionList: (entry.choiceMapInline.optionList ?? []).map((pair) => ({ from: pair.source, to: pair.target ?? null })) } });
            data.stepList = [{ op: 'choice', mapping: inlineKey }];
          } else {
            data.stepList = [{ op: 'mapping', name: word('choiceOwn', 'Its own option set mapping'), rows: (entry.choiceMapInline.optionList ?? []).map((pair) => ({ key: pair.source, value: pair.target ?? '—' })) }];
          }
          data.label = word('choiceOwn', 'Its own option set mapping');
        }
      } else if (process === 'const') {
        data.label = String(entry.value ?? '');
      } else if (process === 'skip') {
        data.label = '';
      }
      columnKeyList.push(key);
      itemList.push({ key, kind: 'mapping-column', path: `/mapping/column/${migrationPairBuild(source, map.target)}/c${index}`, data });
    });
    const count = columnKeyList.length;
    const matchWord = map.match === 'key' ? word('matchKey', 'found by key') : map.match === 'pair' ? word('matchPair', 'N:N associations') : '';
    itemList.push({ key: `map.${source}`, kind: 'mapping-table', path: `/mapping/table/${migrationPairBuild(source, map.target)}`,
      data: { source: tableKeyOf('source', source), target: tableKeyOf('target', map.target), columnKeyList,
        label: [`${count} ${word('columnUnit', 'columns')}`, matchWord].filter(Boolean).join(' · ') } });
  }
  return itemList;
}

// A schema narrowed by a table scope of each side (doc/dmt_core_scope.md#narrowing-a-view). selected:
// { source, target }, each a Set of the logical names a scope selects of that side's database, or
// null (no scope on that side). Answers { schema, count: { source, target: { shown, total } } }:
//   - a side with a scope draws the tables of the scope; a side without draws the tables the maps
//     kept name there (none chosen at all: the schema as it is)
//   - a table map is kept when its source table is drawn and, with a scope of the target, its target
//     table is of that scope; one whose other table is not drawn is said on the card of its table
//     (scopeOutside), so nothing is left out without a word
//   - the option sets drawn are those the columns of the tables drawn use; the option set maps follow
//   - a lookup to a table not drawn is drawn as the table it reaches, as for a table the schema lacks
export function migSchemaScoped(schema, selected = {}) {
  const frozen = schema.frozen ?? {};
  const total = { source: (frozen.source?.tableList ?? []).length, target: (frozen.target?.tableList ?? []).length };
  const sourceSet = selected.source ?? null;
  const targetSet = selected.target ?? null;
  if (!sourceSet && !targetSet) return { schema, count: { source: { shown: total.source, total: total.source }, target: { shown: total.target, total: total.target } } };
  const mapList = (schema.tableMapList ?? []).map((map) => ({ ...map, source: map.source ?? map.key }));
  const isSourceIn = (logical) => !sourceSet || sourceSet.has(logical);
  const isTargetIn = (logical) => !targetSet || (Boolean(logical) && targetSet.has(logical));
  const keptList = mapList.filter((map) => isSourceIn(map.source) && (!targetSet || isTargetIn(map.target)));
  const drawn = {
    source: sourceSet ? new Set([...sourceSet]) : new Set(keptList.map((map) => map.source)),
    target: targetSet ? new Set([...targetSet]) : new Set(keptList.filter((map) => map.target && !map.isSkipped).map((map) => map.target)),
  };
  const tableListOf = (side) => (frozen[side]?.tableList ?? []).filter((table) => drawn[side].has(table.logical));
  const choiceListOf = (side, tableList) => {
    const used = new Set(tableList.flatMap((table) => (table.columnList ?? []).map((column) => column.choice).filter(Boolean)));
    return (frozen[side]?.choiceList ?? []).filter((choice) => used.has(choice.name));
  };
  const sourceTableList = tableListOf('source');
  const targetTableList = tableListOf('target');
  const sourceDrawn = new Set(sourceTableList.map((table) => table.logical));
  const targetDrawn = new Set(targetTableList.map((table) => table.logical));
  // a map leaving what is drawn: said on the card of the table drawn
  const scopeOutside = { source: new Map(), target: new Map() };
  for (const map of mapList) {
    if (map.isSkipped || !map.target) continue;
    if (sourceDrawn.has(map.source) && !targetDrawn.has(map.target)) scopeOutside.source.set(map.source, map.target);
    if (targetDrawn.has(map.target) && !sourceDrawn.has(map.source)) scopeOutside.target.set(map.target, map.source);
  }
  const choiceSource = choiceListOf('source', sourceTableList);
  const choiceTarget = choiceListOf('target', targetTableList);
  return {
    schema: {
      ...schema,
      frozen: { ...frozen, source: { ...frozen.source, tableList: sourceTableList, choiceList: choiceSource }, target: { ...frozen.target, tableList: targetTableList, choiceList: choiceTarget } },
      tableMapList: mapList.filter((map) => sourceDrawn.has(map.source)),
      scopeOutside,
    },
    count: { source: { shown: sourceTableList.length, total: total.source }, target: { shown: targetTableList.length, total: total.target } },
  };
}

// the model of the migration of cloud-dev-vis for a schema: the two sides as databases source and target
export function migSchemaModelBuild(schema, { word = (id, text) => text, labels = {} } = {}) {
  const itemList = migSchemaItemListBuild(schema, { word });
  itemList.push({ key: 'system', kind: 'system', path: '/system', data: {
    title: schema.name ?? '',
    source: { id: 'source', name: schema.source?.name ?? schema.source?.database ?? 'source' },
    target: { id: 'target', name: schema.target?.name ?? schema.target?.database ?? 'target' },
    labels,
  } });
  return migrationModelBuild('schema', itemList);
}

// ---------- the paths: those of cloud-dev-vis under /overview, moved under /maps

export function migSchemaPathInner(path) {
  const rest = String(path ?? '').slice(MIG_SCHEMA_SCENE_ROOT.length);
  if (!String(path ?? '').startsWith(MIG_SCHEMA_SCENE_ROOT) || (rest && !rest.startsWith('/'))) return null;
  const segmentList = rest.split('/').filter(Boolean);
  if (segmentList.length === 0) return INNER_MAPPING;
  return SEGMENT_OWN.has(segmentList[0]) ? `${INNER_ROOT}/${segmentList.join('/')}` : `${INNER_MAPPING}/${segmentList.join('/')}`;
}

export function migSchemaPathOuter(path) {
  const value = String(path ?? '');
  if (value === INNER_ROOT || value === INNER_MAPPING) return MIG_SCHEMA_SCENE_ROOT;
  if (value.startsWith(`${INNER_MAPPING}/`)) return `${MIG_SCHEMA_SCENE_ROOT}/${value.slice(INNER_MAPPING.length + 1)}`;
  if (value.startsWith(`${INNER_ROOT}/`)) return `${MIG_SCHEMA_SCENE_ROOT}/${value.slice(INNER_ROOT.length + 1)}`;
  return value;
}

// a scene of the provider with every path in it moved: its own, the links of its nodes and lines,
// the scenes its cards embed
function pathMove(value, key) {
  if (typeof value === 'string') return PATH_KEY_SET.has(key) && value.startsWith(INNER_ROOT) ? migSchemaPathOuter(value) : value;
  if (Array.isArray(value)) return value.map((one) => pathMove(one, key));
  if (value && typeof value === 'object' && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([name, one]) => [name, pathMove(one, name)]));
  }
  return value;
}

// the provider of the flexible switch for the scenes of a schema.
//   word(id, english)   the words of the scenes, in the language of the app; signature: what the
//   scenes are made of (a provider built again with the same one is the same)
export function migSchemaProviderBuild(schema, { word = (id, text) => text, labels = {}, signature } = {}) {
  const model = migSchemaModelBuild(schema, { word, labels });
  const inner = migrationProviderBuild(model, { signature });
  const childOf = (path) => {
    const innerPath = migSchemaPathInner(path);
    if (!innerPath) return [];
    let list = inner.childListGet(innerPath);
    // the root: the pairs of tables, then each side and the option set mappings (the reports of a project are not a schema's)
    if (innerPath === INNER_MAPPING) {
      list = [...list, ...inner.childListGet(INNER_ROOT).filter((one) => [`${INNER_ROOT}/source`, `${INNER_ROOT}/target`].includes(one.path)
        || (one.path === `${INNER_ROOT}/choice` && model.mappingChoiceByKey.size > 0))];
    }
    return list.map((one) => ({ ...pathMove(one, ''), path: migSchemaPathOuter(one.path) }));
  };
  return {
    signature,
    root: MIG_SCHEMA_SCENE_ROOT,
    title: model.system.title ?? '',
    model,
    labelGet: (path) => {
      const innerPath = migSchemaPathInner(path);
      return innerPath ? inner.labelGet(innerPath) : path;
    },
    childListGet: childOf,
    sceneGet: (path) => {
      const innerPath = migSchemaPathInner(path);
      if (!innerPath) return null;
      const scene = inner.sceneGet(innerPath);
      return scene ? { ...pathMove(scene, ''), path } : null;
    },
  };
}
