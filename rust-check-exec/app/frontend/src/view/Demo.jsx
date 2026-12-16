// What the page shows of the demonstration (doc/chk_impl_exec_tool_demo.md#the-window), apart from the
// rest of it: the line saying that what is shown is the demonstration (under the head, on each face, so
// that a run of simulated databases is never taken for a run of real ones). Where it is offered is an
// entry of the menu of the head (demo.js demoMenuItemList). A config folder saying its databases are the
// demonstration's has it started as the page comes up (demo.js demoOfConfig).
import { useEffect } from 'react';
import { observer } from 'mobx-react-lite';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import { ActionButton } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { demo, demoLeave, demoOfConfig, demoRefresh, isDemoShown } from '../demo.js';
import { HeadLine } from './HeadLine.jsx';

// under the head, while what is shown is the demonstration
export const DemoBanner = observer(function DemoBanner() {
  useEffect(() => { if (!demo.isOffered) demoRefresh(); }, []);
  // the setup read at the start: a config folder of the demonstration has it started once
  const configState = store.config?.state;
  useEffect(() => { demoOfConfig(); }, [configState]);
  if (!isDemoShown()) return null;
  const said = store.mode === 'examine'
    ? t('This output folder holds a run of the demonstration: its databases were simulated inside the tool.')
    : store.mode === 'run'
      ? t('Demonstration: the two databases are simulated inside this tool. What is found here is of no real database.')
      : store.isFixed
        // set up by a config folder: its output folder is not chosen
        ? t('Demonstration: an example plan, run against two databases simulated inside this tool. No real database is reached. Press Start.')
        : t('Demonstration: an example plan, run against two databases simulated inside this tool. No real database is reached. Choose an output folder and press Start.');
  return (
    <HeadLine tone="info" icon={<ScienceOutlined />}
      action={store.mode === 'setup' && (
        <ActionButton variant="text" isCompact busyKey="demo" disabled={store.isFixed} disabledWhy={store.fixedWhy} onClick={demoLeave} sx={{ color: 'inherit' }}>Leave the demonstration</ActionButton>
      )}>
      {said}
    </HeadLine>
  );
});
