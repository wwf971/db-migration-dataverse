// The demonstration as the page sees it (doc/chk_impl_exec_tool_demo.md#the-window): apart from the
// rest of the page, which knows nothing of it. The core sets the setup up (demo/start: an example plan,
// the connections of two databases simulated inside the tool) and answers it as setup/get would; from
// there the setup, the run and an output folder examined are those of any plan. What is shown is the
// demonstration when its plan is (isDemoShown): said by a line under the head.
import { createElement } from 'react';
import { observable, runInAction } from 'mobx';
import DeleteOutlineOutlined from '@mui/icons-material/DeleteOutlineOutlined';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import { call, confirmAsk } from './api.js';
import { t } from './i18n.js';
import { act, outDirCheck, store } from './store.js';

// what the core says of the demonstration (demo/state): the id of its plan, where its pack is written
// tempList: its folders in the temporary folder of the system now ({ path, isOwn }), this window's and others'
export const demo = observable({ planId: null, planPath: null, tempList: [], isOffered: false });

// asked once the page is up: whether the core has the demonstration (a build may not), and its plan's id
export async function demoRefresh() {
  try {
    const state = await call('demo/state');
    runInAction(() => Object.assign(demo, state, { isOffered: true }));
  } catch {
    runInAction(() => { demo.isOffered = false; });
  }
}

// what is shown is the demonstration: in the setup, when the plan chosen is the file the demonstration
// wrote (a folder of the tool may hold the same example plan as a file of its own: chosen there, it is a
// plan like any other); of a run or a folder examined, when its plan is the demonstration's
const pathSame = (a, b) => Boolean(a) && Boolean(b) && String(a).replace(/\\/g, '/') === String(b).replace(/\\/g, '/');

export const isDemoShown = () => {
  if (!demo.planId) return false;
  if (store.mode === 'setup') return store.setup?.plan?.chosen?.id === demo.planId && pathSame(store.setup?.plan?.file?.path, demo.planPath);
  return store.view?.plan?.id === demo.planId;
};

const demoTake = (answer) => runInAction(() => {
  store.setup = answer.setup;
  Object.assign(demo, answer.demo);
});

export async function demoStart() {
  // the connections set now give way: said first
  if ((store.setup?.connectionList?.length ?? 0) > 0) {
    const isSure = await confirmAsk(t('The demonstration takes the place of the connections set now. Go on?'),
      { title: t('Demonstration'), okLabel: t('Start the demonstration'), cancelLabel: t('Cancel') });
    if (!isSure) return;
  }
  await act('demo', async () => {
    demoTake(await call('demo/start'));
    await outDirCheck();
  });
}

// the demonstration left: its connections taken out, its plan closed, its pack removed
export const demoLeave = () => act('demo', async () => {
  demoTake(await call('demo/leave'));
  await outDirCheck();
});

// its temporary folders removed: every one but the one of a demonstration open now (which goes when it is
// left, or when the window closes)
export const demoClean = () => act('demo', async () => {
  const answer = await call('demo/clean');
  runInAction(() => Object.assign(demo, answer.demo));
  const kept = answer.keptList.filter((one) => !one.why.startsWith('in use'));
  store.noticeSet(kept.length ? 'warning' : 'success', kept.length
    ? t('{count} temporary folders removed; {kept} could not be: {why}', { count: answer.removedList.length, kept: kept.length, why: kept[0].why })
    : t('{count} temporary folders removed.', { count: answer.removedList.length }));
});

// what the demonstration puts in the menu of the head, in the setup: to try it, or to leave it, and to
// remove what it left in the temporary folder of the system
export function demoMenuItemList() {
  if (!demo.isOffered) return [];
  const icon = createElement(ScienceOutlined, { fontSize: 'small' });
  const removable = (demo.tempList ?? []).filter((one) => !(one.isOwn && isDemoShown()));
  const clean = {
    id: 'demo-clean', label: t('Remove the temporary files of the demonstration ({count})', { count: removable.length }), icon: createElement(DeleteOutlineOutlined, { fontSize: 'small' }), run: demoClean,
    disabled: removable.length === 0,
    disabledWhy: removable.length ? '' : t(isDemoShown() ? 'Only those of the demonstration open now are there: they are removed when it is left, or when the window closes.' : 'There are none: the demonstration has left nothing in the temporary folder.'),
  };
  return [isDemoShown() ? { id: 'demo-leave', label: 'Leave the demonstration', icon, run: demoLeave } : { id: 'demo-start', label: 'Try the demonstration', icon, run: demoStart }, clean];
}
