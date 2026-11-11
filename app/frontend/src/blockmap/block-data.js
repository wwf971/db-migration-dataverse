// What the block maps of the app show (doc/dmt_impl_ui.md#block-maps): the layer that reads the
// answers of the backend and says which blocks there are and in which state. BlockMap draws them
// and knows none of this.
//
//   executionBlockMap      the tasks of an execution, a block each (a batch of a load, a range of an
//                          extract), grouped by step under their phase
//   verificationBlockMap   the tasks of a verification, grouped by step
//   poolBlockMap           the connections of a pool, a block each, as its last test found them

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
      { label: 'Rows', value: task.rowCount ?? task.checked }, { label: 'Written', value: task.success }, { label: 'Matched', value: task.matched },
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
