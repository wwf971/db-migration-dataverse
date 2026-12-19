// The ETL operators as the app knows them (doc/dmt_impl_etl_ops.md): read from the one declaration the
// backend runs by (backend/dmt/etl/etl_op.yaml), so an operator added there is in every editor here.
// Pure: the editors (EtlStepEditor.jsx, EtlFilterEditor.jsx), the diagrams (etl-diagram.js) and the
// tests use it alike.
//
//   ETL_OP_LIST            the operators of a value: { id, label, group, typeList?, paramList?, does, isOffered? }
//   ETL_FILTER_OP_LIST     the conditions of a row filter: { id, label, typeList?, isValued?, isList? }
//   typeClassOf(type)      the type class of a column type of Dataverse (text, number, time, boolean, choice, id)
//   stepText(step)         a step in a few words; stepListText(stepList): a pipeline
//   filterText(filter)     a row filter in words
import YAML from 'yaml';
import declareText from '../../../../backend/dmt/etl/etl_op.yaml?raw';
import { LOGIC_LABEL, LOGIC_NOT_SENTENCE, LOGIC_OP_LIST, logicEditEnd, logicEditStart, logicIsEmpty, logicIsGroup, logicLeafList, logicProblem, logicText } from '@wwf971/react-comp-misc/mui/logic-expr.js';

const DECLARE = YAML.parse(declareText);

export const ETL_OP_LIST = DECLARE.opList;
export const ETL_OP_BY = Object.fromEntries(ETL_OP_LIST.map((one) => [one.id, one]));
export const ETL_GROUP_LIST = DECLARE.groupList;
export const ETL_FILTER_OP_LIST = DECLARE.filterOpList;
export const ETL_FILTER_OP_BY = Object.fromEntries(ETL_FILTER_OP_LIST.map((one) => [one.id, one]));
export const ETL_TYPE_CLASS_LIST = DECLARE.typeClassList;
const TYPE_CLASS_BY_TYPE = Object.fromEntries(ETL_TYPE_CLASS_LIST.flatMap((one) => one.typeList.map((type) => [type, one.id])));
// the operator that carries nothing over (廃棄): a column not migrated, a column not compared
export const ETL_OP_ABANDON = 'abandon';
// a row filter is a logic expression whose leaves are conditions (components/logic-expr.js): its
// and / or / not are that module's
export const ETL_LOGIC_OP_LIST = LOGIC_OP_LIST;
export const ETL_LOGIC_LABEL = LOGIC_LABEL;

export const typeClassOf = (type) => TYPE_CLASS_BY_TYPE[type] ?? '';

// whether an operator (or a condition) is for a value of a type class: one saying nothing of types is for any
export const opIsFit = (declared, typeClass) => !declared?.typeList || !typeClass || declared.typeList.includes(typeClass);

// the operators a step editor offers, by group, each with whether it is for a value of the type class.
// isComparison: the steps of a comparison of a check, which reads the records and the option sets they need, too
export function etlOpGroupList(typeClass, { isComparison = false } = {}) {
  return ETL_GROUP_LIST.map((group) => ({ ...group, opList: ETL_OP_LIST.filter((one) => one.group === group.id && one.isOffered !== false && (isComparison || !one.isComparison)).map((one) => ({ ...one, isFit: opIsFit(one, typeClass) })) }))
    .filter((group) => group.opList.length > 0);
}

// the type class of a value once a step is through: what the next step works on (etl_op.py step_type_class_after)
export function typeClassAfter(step, typeClass) {
  if (['string', 'format', 'upn', 'digits', 'date-only', 'option-label'].includes(step.op) || step.isLabel) return 'text';
  if (['number', 'integer', 'round'].includes(step.op)) return 'number';
  if (['map', 'mapping', 'choice', 'const', 'default', 'lookup'].includes(step.op)) return '';
  return typeClass;
}

// the steps after which a value is still the value of its column (check_pipeline.py KEEP_OP_SET)
const KEEP_OP_LIST = ['null-if-empty', 'check-required', 'check-length'];

// What a value is before each step, and after the last: [{ typeClass, column, table? }], one more than the steps.
// column: the column whose value it still is (null: it became something else); table: the table a step reading a
// record went to. tableOf(logical): a table a lookup refers to, as whoever asks knows it ({ name, columnList }), or null
// typeClass: of the value at the start, when its column is not known
export function stepWalk(stepList, column, tableOf = () => null, typeClass = '') {
  const out = [{ typeClass: column ? typeClassOf(column.type) : typeClass, column: column ?? null }];
  for (const step of stepList ?? []) {
    const now = out[out.length - 1];
    if (step.op === 'lookup') {
      const logical = step.table || now.column?.targetList?.[0] || '';
      const table = logical ? tableOf(logical) : null;
      const found = (table?.columnList ?? []).find((one) => one.logical === step.column) ?? null;
      out.push({ typeClass: typeClassOf(found?.type), column: found ?? (step.columnName ? { logical: step.column, name: step.columnName } : null), table: { logical, name: table?.name || step.tableName || logical } });
    } else {
      out.push({ typeClass: typeClassAfter(step, now.typeClass), column: KEEP_OP_LIST.includes(step.op) ? now.column : null });
    }
  }
  return out;
}

// a value of a parameter as its field shows it, and back
export function stepParamText(param, value) {
  if (value === undefined || value === null) return '';
  if (param.type === 'map') return Object.entries(value || {}).map(([key, one]) => `${key}=${one}`).join(', ');
  return String(value);
}

export function stepParamValue(param, text) {
  if (param.type === 'boolean') return Boolean(text);
  if (param.type === 'number') return text === '' || text === null ? undefined : Number(text);
  if (param.type === 'map') {
    const out = {};
    for (const part of String(text || '').split(/[,\n]/)) {
      const [key, ...rest] = part.split('=');
      if (key.trim() && rest.length) out[key.trim()] = rest.join('=').trim();
    }
    return Object.keys(out).length ? out : undefined;
  }
  return text === '' ? undefined : text;
}

// what is wrong with a step as it is written: a parameter it needs and lacks (etl_op.py step_check)
export function stepProblem(step) {
  const declared = ETL_OP_BY[step.op];
  if (!declared) return `unknown operator ${step.op}`;
  if (step.op === 'upn' && !step.domain && !step.domainMap) return 'upn names no domain';
  const lacking = (declared.paramList ?? []).find((param) => param.isRequired && (param.type === 'value' ? !(param.key in step) : step[param.key] === undefined || step[param.key] === ''));
  return lacking ? `${step.op} names no ${lacking.key}` : '';
}

// a step in a few words: its name, else the label of its operator, and its parameters.
// word(text): the wording of a label in the language shown (the app passes t)
export function stepText(step, word = (text) => text) {
  const declared = ETL_OP_BY[step.op];
  const param = (declared?.paramList ?? []).map((one) => {
    const value = step[one.key];
    if (value === undefined || value === null || value === '' || value === false) return '';
    if (one.type === 'boolean') return word(one.label);
    if (one.type === 'map') return stepParamText(one, value);
    return String(value);
  }).filter(Boolean).join(', ');
  return `${step.name || word(declared?.label ?? step.op)}${param ? ` (${param})` : ''}`;
}

export const stepListText = (stepList, word) => (stepList ?? []).map((step) => stepText(step, word)).join(' → ');

export const stepListIsAbandoned = (stepList) => (stepList ?? []).some((step) => step.op === ETL_OP_ABANDON);

// ---------- row filters

export const filterIsGroup = logicIsGroup;
export const filterIsEmpty = (node) => !node || !node.op || logicIsEmpty(node);

// the columns a filter reads, each once
export function filterColumnList(node, out = []) {
  for (const leaf of logicLeafList(node)) if (leaf.column && !out.includes(leaf.column)) out.push(leaf.column);
  return out;
}

const valueText = (value) => (typeof value === 'string' ? `"${value}"` : typeof value === 'boolean' ? (value ? 'yes' : 'no') : String(value));

// a filter in words (etl_filter.py filter_text). option: { word(text): the wording of a label in the
// language shown, columnLabelOf(logical): what a column is called }
// The order of the words of a condition is a language's own (English: column, condition, value;
// Japanese: column, value, condition), so a sentence is a template the language words, filled here:
// a value holding braces is never read as a place
const FILTER_SENTENCE = { valued: '{column} {op} {value}', bare: '{column} {op}', not: LOGIC_NOT_SENTENCE };
const sentenceFill = (template, param) => template.replace(/\{(\w+)\}/g, (found, key) => (key in param ? String(param[key]) : found));

export function conditionText(node, option = {}) {
  const { word = (text) => text, columnLabelOf = (logical) => logical } = option;
  const declared = ETL_FILTER_OP_BY[node.op] ?? { label: node.op };
  const column = columnLabelOf(node.column);
  if (declared.isValued === false) return sentenceFill(word(FILTER_SENTENCE.bare), { column, op: word(declared.label) });
  const value = Array.isArray(node.value) ? node.value.map(valueText).join(', ') : valueText(node.value);
  return sentenceFill(word(FILTER_SENTENCE.valued), { column, op: word(declared.label), value });
}

export const filterText = (node, option = {}) => (filterIsEmpty(node) ? '' : logicText(node, (leaf) => conditionText(leaf, option), option));

// a filter as the editor holds it: always a group at the top; and back, nothing when it holds nothing
export const filterEditStart = logicEditStart;
export const filterEditEnd = logicEditEnd;

// what a condition lacks before it can be kept: its column, its value
export const filterProblem = (node) => (filterIsEmpty(node) ? '' : logicProblem(node, conditionProblem));
export function conditionProblem(node) {
  if (!node.column) return 'a condition names its column';
  const declared = ETL_FILTER_OP_BY[node.op];
  if (!declared) return `unknown condition ${node.op}`;
  if (declared.isValued === false) return '';
  if (declared.isList) return Array.isArray(node.value) && node.value.length ? '' : 'a condition of a list takes its values';
  return node.value === undefined || node.value === null || node.value === '' ? 'a condition takes a value' : '';
}

// a value typed in a field of a condition, as the type class of its column wants it
export function filterValueOf(text, typeClass) {
  if (text === '' || text === null || text === undefined) return undefined;
  if ((typeClass === 'number' || typeClass === 'choice') && !Number.isNaN(Number(text))) return Number(text);
  if (typeClass === 'boolean') return text === true || text === 'true';
  return text;
}
