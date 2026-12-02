// What the components of the Material UI kit (react-comp-misc mui/, @react-comp-misc/mui/README.md#the-host)
// take from this app: its words, its store, what it remembers, its kinds and their icons, its diagrams,
// and a folder chosen in its window. Imported first by main.jsx, before anything is drawn.
import { hostSet } from '@wwf971/react-comp-misc/mui/host.js';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';
import { DiagramStill } from './diagram/DiagramHost.jsx';
import { isApp } from './api.js';
import { t } from './i18n.js';
import { KIND, pathIsRenamable, statusToneOf } from './resource.js';
import { store } from './store.js';
import { uiState } from './ui-state.js';

hostSet({
  t,
  store,
  // a state of this app's own given its color in a StatusChip (the kit knows the states of a run)
  resource: { KIND, statusToneOf, pathIsRenamable, statusColorOf: (status) => (status === 'scope' ? 'warning' : undefined) },
  uiState,
  iconByName: CARD_ICON_BY_NAME,
  DiagramStill,
  folderPick: isApp() ? async () => (await window.dmtApp.folderPick()).data?.path ?? null : null,
});
