// The context of a conversion (doc/s2f_impl_ui.md#the-context-of-a-conversion): everything a
// developer needs to see what a reader saw, as one text. It is copied or saved from under the
// texts, and it is what a failed conversion leaves in the messages of the tool.
//
//   problemTextOf(problem)                     a problem as one line: [error] 126:1 (no rule yet) the reason
//   contextTextOf({ ... })                     the context, as Markdown
//   contextFileName(time)                      the name of the file it is saved as
import { store } from './store.js';

export const KIND_LABEL = { sql: 'SQL', fetchxml: 'not in FetchXML', convert: 'no rule yet' };
const LEVEL_WORD = { error: ['error', 'errors'], warning: ['warning', 'warnings'], note: ['note', 'notes'] };

export const problemTextOf = (problem) => `[${problem.level}] ${problem.line}:${problem.column}${KIND_LABEL[problem.kind] ? ` (${KIND_LABEL[problem.kind]})` : ''} ${problem.text}`;

// how many problems of each level: "1 error, 3 warnings, 5 notes"
export function problemCountText(problemList) {
  return ['error', 'warning', 'note'].map((level) => [level, problemList.filter((one) => one.level === level).length]).filter(([, count]) => count > 0)
    .map(([level, count]) => `${count} ${LEVEL_WORD[level][count === 1 ? 0 : 1]}`).join(', ');
}

// a text as a block of code: the fence is longer than any run of ` the text holds
function fenced(text, lang = '') {
  const run = Math.max(3, ...[...String(text).matchAll(/`+/g)].map((found) => found[0].length + 1));
  return `${'`'.repeat(run)}${lang}\n${String(text).replace(/\s+$/, '')}\n${'`'.repeat(run)}`;
}

const pad = (number) => String(number).padStart(2, '0');
const stampOf = (date) => `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}-${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
export const contextFileName = (time = Date.now()) => `sql2fetchxml-context-${stampOf(new Date(time))}.md`;

// what each conversion is called in the context
const CONVERSION_WORD = { fetchxml: 'SQL to FetchXML', csharp: 'T-SQL to C# (tsql2csharp)', javascript: 'T-SQL to JavaScript (tsql2javascript)' };

// draft: { sql, target, database, option, name, source }; translation: { result, error, time, sql };
// where: { path, name } of what the text is (a playground, a query)
export function contextTextOf({ draft, translation, where }) {
  const result = translation?.result ?? null;
  // a program, in C# or in JavaScript: a plan and its files
  const isCsharp = draft.target === 'csharp' || draft.target === 'javascript';
  const problemList = result?.problemList ?? [];
  const isDone = Boolean(result) && !translation.error && Boolean(isCsharp ? result.isConverted : result.isOk);
  const isStale = Boolean(translation) && translation.sql !== draft.sql;
  const outcome = translation?.error ? `failed: the backend answered ${translation.error}`
    : !result ? 'not converted yet'
      : `${isDone ? (isCsharp ? 'converted' : 'translated') : result.isSqlValid === false ? 'failed: the text is not SQL as it can be read' : 'failed: valid SQL that has no rule here'}${problemList.length ? ` (${problemCountText(problemList)})` : ''}`;
  const lineList = [
    '# sql2fetchxml: the context of a conversion',
    '',
    `- **When**: ${new Date(translation?.time ?? Date.now()).toISOString()}`,
    `- **Tool**: backend ${store.backend?.version ?? 'unknown'}`,
    `- **Conversion**: ${CONVERSION_WORD[draft.target] ?? draft.target}`,
    `- **Text**: ${where.name} (${where.path})${draft.source ? `, taken from version ${draft.source.number} of the T-SQL text ${draft.source.name} (frozen)` : ''}`,
    `- **Outcome**: ${outcome}${isStale ? '. The text was changed after it was converted: the outcome is of the text before' : ''}`,
    ...(draft.database ? [`- **Names from**: the database ${draft.database}`] : []),
    ...(isCsharp ? [`- **Options**: \`${JSON.stringify({ name: draft.name ?? '', ...(draft.option ?? {}) })}\``] : []),
    '',
    `## What the conversion says (${problemList.length})`,
    '',
    ...(problemList.length ? problemList.map((problem, index) => `${index + 1}. ${problemTextOf(problem)}`) : ['Nothing.']),
    '',
    `## The text as it was given (${draft.sql.split('\n').length} lines)`,
    '',
    fenced(draft.sql, 'sql'),
  ];
  if (isCsharp && result?.statement?.isBatch && result.statement.sql.trim()) lineList.push('', '## The statement the batch runs', '', fenced(result.statement.sql, 'sql'));
  if (!isCsharp && isDone) lineList.push('', '## The FetchXML', '', fenced(result.fetchXml, 'xml'));
  if (isCsharp && isDone) {
    lineList.push('', `## The steps of the program (${result.plan.stepList.length})`, '', ...result.plan.stepList.map((step) => `${step.index}. ${step.kind}: ${step.title}. ${step.text}`));
  }
  return `${lineList.join('\n')}\n`;
}

// a text saved as a file by the window: the app asks where, a browser puts it with its downloads
export function textFileSave(name, text, type = 'text/markdown') {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
