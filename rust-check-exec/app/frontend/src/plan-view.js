// The plan read (doc/chk_impl_exec_tool.md#the-window): the plan chosen on the first page, the plan of the
// run open, or the plan of the folder examined, as the core describes it (plan/view: what the views of the
// Migration check draw of a plan), kept for as long as its dialog is open; and how it is shown, kept for as
// long as the window is. The page adds nothing to what the core answered.
import { makeAutoObservable, runInAction } from 'mobx';
import { call } from './api.js';
import { store } from './store.js';

// how the plan is shown: as a document, as its scenes, or as what the tool runs of it
export const PLAN_MODE_LIST = ['document', 'scenes', 'run'];

export const planView = makeAutoObservable({
  // the mode chosen last (document, to start with)
  mode: 'document',
  // none | reading | read | failed
  state: 'none',
  // plan/view: { from, source, plan, actionList: [{ id, runId, order }], noteList }
  data: null,
  // why it could not be read, as the core said it
  error: '',

  modeSet(next) {
    if (PLAN_MODE_LIST.includes(next)) this.mode = next;
  },
  // the action of the plan described that runs at a place of the run (its id there); null: none
  actionIdOf(order) {
    return this.data?.actionList.find((one) => one.order === order)?.id ?? null;
  },
});

// which plan the page reads now: the one the run or the folder shown holds, else the one chosen
export const planViewFrom = () => (store.mode === 'examine' ? 'examine' : store.mode === 'run' ? 'run' : 'setup');

let asked = 0;

// the plan read again from the core (when its dialog opens): what was read before is dropped first
export async function planViewRead() {
  asked += 1;
  const mine = asked;
  runInAction(() => { planView.state = 'reading'; planView.data = null; planView.error = ''; });
  try {
    const data = await call('plan/view', { from: planViewFrom() });
    if (mine === asked) runInAction(() => { planView.data = data; planView.state = 'read'; });
  } catch (error) {
    if (mine === asked) runInAction(() => { planView.error = error?.message ?? String(error); planView.state = 'failed'; });
  }
}

// its dialog closed: nothing of the plan is kept
export function planViewDrop() {
  asked += 1;
  runInAction(() => { planView.state = 'none'; planView.data = null; planView.error = ''; });
}
