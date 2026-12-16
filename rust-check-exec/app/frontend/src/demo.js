// The demonstration as the page sees it (doc/chk_impl_exec_tool_demo.md#the-window): apart from the
// rest of the page, which knows nothing of it. The core sets the setup up (demo/start: an example plan,
// the connections of two databases simulated inside the tool) and answers it as setup/get would; from
// there the setup, the run and an output folder examined are those of any plan. What is shown is the
// demonstration when its plan is (the id of the demonstration's plan): said by a line under the head.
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

// the plan of what is shown: of the setup, of the run, of the folder examined
const shownPlanId = () => (store.mode === 'setup' ? store.setup?.plan?.chosen?.id : store.view?.plan?.id);

export const isDemoShown = () => Boolean(demo.planId) && shownPlanId() === demo.planId;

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

// a config folder saying its databases are the demonstration's (doc/chk_impl_exec_tool.md#the-config-folder):
// the demonstration started as the page comes up, through its apis as ever; once, and only while none of
// its connections is set yet (the page read again over a setup made keeps it)
let isConfigStarted = false;
export async function demoOfConfig() {
  const config = store.config;
  if (isConfigStarted || config?.state !== 'fixed' || config.connection !== 'demonstration') return;
  if ((store.setup?.connectionList?.length ?? 0) > 0 || store.setup?.isRunOpen) return;
  isConfigStarted = true;
  await act('demo', async () => demoTake(await call('demo/start')));
}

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
  // the setup fixed by a config folder: the demonstration neither takes its place nor is left
  const fixed = store.isFixed ? { disabled: true, disabledWhy: store.fixedWhy } : {};
  const clean = {
    id: 'demo-clean', label: t('Remove the temporary files of the demonstration ({count})', { count: removable.length }), icon: createElement(DeleteOutlineOutlined, { fontSize: 'small' }), run: demoClean,
    disabled: removable.length === 0,
    disabledWhy: removable.length ? '' : t(isDemoShown() ? 'Only those of the demonstration open now are there: they are removed when it is left, or when the window closes.' : 'There are none: the demonstration has left nothing in the temporary folder.'),
  };
  return [isDemoShown() ? { id: 'demo-leave', label: 'Leave the demonstration', icon, run: demoLeave, ...fixed } : { id: 'demo-start', label: 'Try the demonstration', icon, run: demoStart, ...fixed }, clean];
}
