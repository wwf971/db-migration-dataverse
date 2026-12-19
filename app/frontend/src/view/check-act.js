// What is made at once in the tool Migration check (doc/chk_impl_ui.md): no form, a default name, its
// page shown. A module of its own, so the header line and the overview need nothing of the pages.
import { store } from '../store.js';

// a migration check plan: empty, or from a migration plan ({ migPlan }: its two databases and itself as
// parameters, an action per table map)
export const checkPlanNew = (param = {}) => store.run('check-plan-create', async () => {
  const out = await store.call('check/plan/create', param);
  await store.refresh();
  store.dialogClose();
  store.go(`/check/plan/${out.id}`);
  return out;
});

// an execution of a plan as it is now, made and run at once: its page shows the batches as they go
export const checkExecNew = (plan) => store.run('check-exec-create', async () => {
  const out = await store.call('check/exec/create', { plan });
  store.execStartingSet(out.id);
  await store.call('check/exec/run', { id: out.id });
  await store.refresh();
  store.go(`/check/exec/${out.id}`);
  return out;
});
