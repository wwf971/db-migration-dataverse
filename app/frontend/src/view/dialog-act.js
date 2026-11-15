// What the action of a form does (view/Dialog.jsx, and the forms of the pages of each kind): it
// does it, reads everything again, closes, and goes to what was made. A module of its own, so a page
// writing forms of its own needs nothing of Dialog.jsx, which gathers them
import { store } from '../store.js';

export const act = (key, fn, { success, go } = {}) => store.run(key, async () => {
  const out = await fn();
  await store.refresh();
  store.dialogClose();
  const target = typeof go === 'function' ? go(out) : go;
  if (target) store.go(target);
  return out;
}, success);
