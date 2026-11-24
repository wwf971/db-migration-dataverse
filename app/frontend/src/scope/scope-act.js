// What makes a scope at once (doc/dmt_core_scope.md#in-the-app): nothing is asked first. A scope is
// made empty under its holder, with a name of its own, and its page opened: tables or option sets
// are added there.
import { store } from '../store.js';

export const scopeNew = (holder, type) => store.run(`scope-create:${type}`, async () => {
  const out = await store.call('scope/create', { holder, type });
  await store.refresh();
  store.go(out.scope.path);
  return out;
});

// a scope copied beside itself, and shown
export const scopeDuplicate = (holder, id) => store.run('scope-duplicate', async () => {
  const out = await store.call('scope/duplicate', { holder, id });
  await store.refresh();
  store.go(out.scope.path);
  return out;
});
