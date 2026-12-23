// What the page shows of the demonstration (doc/chk_impl_exec_tool_demo.md#the-window), apart from the
// rest of it: the line saying that what is shown is the demonstration (under the head, on each face, so
// that a run of simulated databases is never taken for a run of real ones). Where it is offered is an
// entry of the menu of the head (demo.js demoMenuItemList).
import { useEffect } from 'react';
import { observer } from 'mobx-react-lite';
import ScienceOutlined from '@mui/icons-material/ScienceOutlined';
import { ActionButton } from '@wwf971/react-comp-misc/mui';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { demo, demoLeave, demoRefresh, isDemoShown } from '../demo.js';
import { HeadLine } from './HeadLine.jsx';

// under the head, while what is shown is the demonstration
export const DemoBanner = observer(function DemoBanner() {
  useEffect(() => { if (!demo.isOffered) demoRefresh(); }, []);
  if (!isDemoShown()) return null;
  const said = store.mode === 'examine'
    ? t('This output folder holds a run of the demonstration: its databases were simulated inside the tool.')
    : store.mode === 'run'
      ? t('Demonstration: the two databases are simulated inside this tool. What is found here is of no real database.')
      : store.outputField !== 'shown' || store.outDir
        // its output folder is the config file's, or chosen already
        ? t('Demonstration: an example plan, run against two databases simulated inside this tool. No real database is reached. Press Start.')
        : t('Demonstration: an example plan, run against two databases simulated inside this tool. No real database is reached. Choose an output folder and press Start.');
  return (
    <HeadLine tone="info" icon={<ScienceOutlined />}
      action={store.mode === 'setup' && (
        <ActionButton variant="text" isCompact busyKey="demo" onClick={demoLeave} sx={{ color: 'inherit' }}>Leave the demonstration</ActionButton>
      )}>
      {said}
    </HeadLine>
  );
});
