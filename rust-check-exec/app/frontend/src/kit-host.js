// What the components of the Material UI kit (react-comp-misc mui/, @react-comp-misc/mui/README.md#the-host)
// take from this app: its words and its store. Imported first by main.jsx, before anything is drawn.
// The tool has no kinds of resources, no diagrams and remembers nothing: the rest keeps the kit's defaults.
import { hostSet } from '@wwf971/react-comp-misc/mui/host.js';
import { t } from './i18n.js';
import { store } from './store.js';

hostSet({
  t,
  store: { busy: store.busy, go: () => {}, graph: { get: () => null }, dialogOpen: () => {}, noticeSet: (tone, text) => store.noticeSet(tone, text) },
});
