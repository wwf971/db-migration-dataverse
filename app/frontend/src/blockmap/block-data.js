// What the block maps of the app show (doc/dmt_impl_ui.md#block-maps): the layer that reads the
// answers of the backend and says which blocks there are and in which state. BlockMap draws them
// and knows none of this.
//
//   executionBlockMap      the tasks of an execution, a block each (a batch of a load, a range of an
//                          extract), grouped by step under their phase
//   verificationBlockMap   the tasks of a verification, grouped by step
//   poolBlockMap           the connections of a pool, a block each, as its last test found them
//   workerBlockMap         the workers of a run, a block each, grouped by the database parameter they
//                          work for: free, at work (on what), not answering (asked again when)
import { timeShort } from '@wwf971/react-comp-misc/mui/time-text.js';

// the states of a task of the engine
export const TASK_STATE_LIST = [
  { id: 'pending', label: 'waiting', tone: 'slate', look: 'outline' },
  { id: 'running', label: 'running', tone: 'blue', look: 'pulse' },
  { id: 'done', label: 'done', tone: 'green', look: 'fill' },
  { id: 'retried', label: 'done after a retry', tone: 'teal', look: 'fill' },
  { id: 'partial', label: 'done, with rows refused', tone: 'amber', look: 'stripe' },
  { id: 'failed', label: 'failed', tone: 'red', look: 'fill' },
];

function taskBlock(task) {
  const refused = Number(task.dlq || 0) + Number(task.exception || 0);
  const state = task.status === 'done' ? (refused > 0 ? 'partial' : task.attempt > 1 ? 'retried' : 'done') : task.status === 'failed' ? 'failed' : task.status === 'running' ? 'running' : 'pending';
  return {
    id: task.id, state, title: task.id,
    fieldList: [
      { label: 'Rows', value: task.rowCount ?? task.checked }, { label: 'Rows written', value: task.success }, { label: 'Matched', value: task.matched },
      { label: 'Refused', value: refused || undefined }, { label: 'Attempts', value: task.attempt > 1 ? task.attempt : undefined }, { label: 'Error', value: task.error },
    ],
  };
}

const stepGroup = (step, note) => ({ id: step.id, label: step.id, note, blockList: (step.taskList ?? []).map(taskBlock), emptyText: step.status === 'done' ? 'nothing to do' : 'not started' });

export function executionBlockMap(execution, noteOf) {
  return (execution.phaseList ?? []).map((phase) => ({ id: phase.id, label: phase.id, groupList: phase.stepList.map((step) => stepGroup(step, noteOf?.(step))) }));
}

export function verificationBlockMap(verification) {
  return [{ id: 'steps', groupList: (verification.stepList ?? []).map((step) => stepGroup(step)) }];
}

// the states of a connection of a pool
export const POOL_STATE_LIST = [
  { id: 'untested', label: 'not tested yet', tone: 'slate', look: 'outline' },
  { id: 'ok', label: 'answers', tone: 'green', look: 'fill' },
  { id: 'shared', label: 'answers as a user another also is', tone: 'amber', look: 'stripe' },
  { id: 'error', label: 'does not answer', tone: 'red', look: 'fill' },
];

// connectionList: the connections of the pool described; testRowList: the rows of its last test, if any
export function poolBlockMap(pool, connectionList, testRowList) {
  const rowById = new Map((testRowList ?? []).map((row) => [row.id, row]));
  const userCount = {};
  for (const row of testRowList ?? []) if (row.userId) userCount[row.userId] = (userCount[row.userId] ?? 0) + 1;
  return [{
    id: 'pool',
    groupList: [{
      id: pool.id, label: pool.name, emptyText: 'no connection yet',
      blockList: connectionList.map((connection) => {
        const row = rowById.get(connection.id);
        const state = !row ? 'untested' : row.status !== 'ok' ? 'error' : userCount[row.userId] > 1 ? 'shared' : 'ok';
        return { id: connection.id, state, title: connection.name, fieldList: [{ label: 'User', value: connection.auth?.user }, { label: 'User id', value: row?.userId }, { label: 'Answered in', value: row ? `${row.elapsedMs} ms` : undefined }, { label: 'Error', value: row?.error }] };
      }),
    }],
  }];
}

// a text with its values in their places, as t() does: the wording when no language is given
const wordPlain = (text, value) => (value ? text.replace(/\{(\w+)\}/g, (all, key) => (value[key] === undefined ? all : String(value[key]))) : text);

// the states of a worker of a run (doc/chk_impl.md#workers)
export const WORKER_STATE_LIST = [
  { id: 'untested', label: 'not asked yet', tone: 'slate', look: 'outline' },
  { id: 'idle', label: 'answers, free', tone: 'green', look: 'soft' },
  { id: 'working', label: 'at work', tone: 'blue', look: 'pulse' },
  { id: 'unhealthy', label: 'does not answer: asked again later', tone: 'red', look: 'fill' },
];

export function workerStateOf(worker) {
  if (worker.state === 'unhealthy') return 'unhealthy';
  if (worker.state !== 'healthy') return 'untested';
  return worker.doing ? 'working' : 'idle';
}

// what a worker works on, in words: a batch of an action, or the cutting of its batches
export function workerDoingText(doing, word = wordPlain) {
  if (!doing) return '';
  if (doing.kind === 'batch') return word('{action}: batch {index}', { action: doing.actionName, index: (doing.index ?? 0) + 1 });
  if (doing.kind === 'prepare') return word('{action}: cutting its batches', { action: doing.actionName });
  return doing.actionName ?? '';
}

// workerList: the workers of an execution (check/exec/get); paramList: its parameters (the name of the
// database of each). A group per parameter, its workers in the order the run made them
export function workerBlockMap(workerList, paramList, word = wordPlain) {
  const nameOf = new Map((paramList ?? []).map((one) => [one.id, one.name]));
  const byParam = new Map();
  for (const worker of workerList ?? []) {
    if (!byParam.has(worker.param)) byParam.set(worker.param, []);
    byParam.get(worker.param).push(worker);
  }
  return [{
    id: 'workers',
    groupList: [...byParam.entries()].map(([param, list]) => {
      const answering = list.filter((one) => one.state === 'healthy').length;
      return {
        id: param, label: nameOf.get(param) ? `${param}: ${nameOf.get(param)}` : param,
        note: word('{count} workers, {answering} answering', { count: list.length, answering }),
        blockList: list.map((worker) => ({
          id: worker.id, state: workerStateOf(worker), title: worker.label || worker.connectionName || worker.id, connection: worker.connection,
          fieldList: [
            { label: 'Account', value: worker.user || undefined }, { label: 'Connection', value: worker.connectionName },
            { label: 'Works on', value: workerDoingText(worker.doing, word) || undefined }, { label: 'Tasks done', value: worker.taskDone || undefined },
            { label: 'Batches given back', value: worker.requeueCount || undefined }, { label: 'Failures in a row', value: worker.failCount || undefined },
            { label: 'Asked', value: timeShort(worker.timeChecked) || undefined }, { label: 'Asked again', value: worker.state === 'unhealthy' ? timeShort(worker.timeNextCheck) || undefined : undefined },
            { label: 'Error', value: worker.error ? String(worker.error).slice(0, 200) : undefined },
          ],
        })),
      };
    }),
  }];
}

// the parameters none of whose workers answer, while a run waits on them: [{ param, timeNextCheck }]
export function workerWaitList(workerList) {
  const byParam = new Map();
  for (const worker of workerList ?? []) {
    const one = byParam.get(worker.param) ?? { param: worker.param, isAnswering: false, timeNextCheck: '' };
    if (worker.state === 'healthy') one.isAnswering = true;
    if (worker.state === 'unhealthy' && worker.timeNextCheck && (!one.timeNextCheck || worker.timeNextCheck < one.timeNextCheck)) one.timeNextCheck = worker.timeNextCheck;
    byParam.set(worker.param, one);
  }
  return [...byParam.values()].filter((one) => !one.isAnswering && one.timeNextCheck).map(({ param, timeNextCheck }) => ({ param, timeNextCheck }));
}
