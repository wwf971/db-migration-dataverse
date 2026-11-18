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
export const ETL_LOGIC_OP_LIST = ['and', 'or', 'not'];
export const ETL_LOGIC_LABEL = { and: 'All of', or: 'Any of', not: 'None of' };

export const typeClassOf = (type) => TYPE_CLASS_BY_TYPE[type] ?? '';

// whether an operator (or a condition) is for a value of a type class: one saying nothing of types is for any
export const opIsFit = (declared, typeClass) => !declared?.typeList || !typeClass || declared.typeList.includes(typeClass);

// the operators a step editor offers, by group, each with whether it is for a value of the type class
export function etlOpGroupList(typeClass) {
  return ETL_GROUP_LIST.map((group) => ({ ...group, opList: ETL_OP_LIST.filter((one) => one.group === group.id && one.isOffered !== false).map((one) => ({ ...one, isFit: opIsFit(one, typeClass) })) }))
    .filter((group) => group.opList.length > 0);
}

// the type class of a value once a step is through: what the next step works on (etl_op.py step_type_class_after)
export function typeClassAfter(step, typeClass) {
  if (['string', 'format', 'upn', 'digits', 'date-only'].includes(step.op)) return 'text';
  if (['number', 'integer', 'round'].includes(step.op)) return 'number';
  if (['map', 'mapping', 'choice', 'const', 'default'].includes(step.op)) return '';
  return typeClass;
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

export const filterIsGroup = (node) => ETL_LOGIC_OP_LIST.includes(node?.op);
export const filterIsEmpty = (node) => !node || !node.op || (filterIsGroup(node) && !(node.itemList ?? []).length);

// the columns a filter reads, each once
export function filterColumnList(node, out = []) {
  if (filterIsEmpty(node)) return out;
  if (filterIsGroup(node)) for (const item of node.itemList ?? []) filterColumnList(item, out);
  else if (node.column && !out.includes(node.column)) out.push(node.column);
  return out;
}

const valueText = (value) => (typeof value === 'string' ? `"${value}"` : typeof value === 'boolean' ? (value ? 'yes' : 'no') : String(value));

// a filter in words (etl_filter.py filter_text). option: { word(text): the wording of a label in the
// language shown, columnLabelOf(logical): what a column is called }
// The order of the words of a condition is a language's own (English: column, condition, value;
// Japanese: column, value, condition), so a sentence is a template the language words, filled here:
// a value holding braces is never read as a place
const FILTER_SENTENCE = { valued: '{column} {op} {value}', bare: '{column} {op}', not: 'not ({text})' };
const sentenceFill = (template, param) => template.replace(/\{(\w+)\}/g, (found, key) => (key in param ? String(param[key]) : found));

export function filterText(node, option = {}, isTop = true) {
  const { word = (text) => text, columnLabelOf = (logical) => logical } = option;
  if (filterIsEmpty(node)) return '';
  if (filterIsGroup(node)) {
    const partList = (node.itemList ?? []).map((item) => filterText(item, option, false)).filter(Boolean);
    if (!partList.length) return '';
    if (node.op === 'not') return sentenceFill(word(FILTER_SENTENCE.not), { text: partList.length === 1 ? partList[0] : partList.join(` ${word('or')} `) });
    if (partList.length === 1) return partList[0];
    const joined = partList.join(` ${word(node.op)} `);
    return isTop ? joined : `(${joined})`;
  }
  const declared = ETL_FILTER_OP_BY[node.op] ?? { label: node.op };
  const column = columnLabelOf(node.column);
  if (declared.isValued === false) return sentenceFill(word(FILTER_SENTENCE.bare), { column, op: word(declared.label) });
  const value = Array.isArray(node.value) ? node.value.map(valueText).join(', ') : valueText(node.value);
  return sentenceFill(word(FILTER_SENTENCE.valued), { column, op: word(declared.label), value });
}

// a filter as the editor holds it: always a group at the top; and back, nothing when it holds nothing
export const filterEditStart = (node) => (filterIsEmpty(node) ? { op: 'and', itemList: [] } : filterIsGroup(node) ? node : { op: 'and', itemList: [node] });
export function filterEditEnd(node) {
  if (filterIsEmpty(node)) return null;
  if (!filterIsGroup(node)) return node;
  const itemList = (node.itemList ?? []).map(filterEditEnd).filter(Boolean);
  if (!itemList.length) return null;
  return node.op !== 'not' && itemList.length === 1 ? itemList[0] : { ...node, itemList };
}

// what a condition lacks before it can be kept: its column, its value
export function filterProblem(node) {
  if (filterIsEmpty(node)) return '';
  if (filterIsGroup(node)) return (node.itemList ?? []).map(filterProblem).find(Boolean) ?? '';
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
