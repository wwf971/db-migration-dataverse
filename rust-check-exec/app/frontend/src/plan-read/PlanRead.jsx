// The plan as a document and as its scenes (doc/chk_impl_exec_tool.md#the-window): **the views of the
// Migration check themselves**, drawing what the core describes of the plan (plan/view answers what
// check/plan/get of that tool answers), read only: the provider of the scenes is given nothing to do (no
// edit, no command, nothing made), and the document changes nothing by itself.
//
//   CheckPlanDocument, ActionPart   app/frontend/src/view/CheckPlanDocument.jsx (on the kit's DocumentSheet)
//   checkPlanProviderBuild          app/frontend/src/graph/check-plan-scenes.js: the scenes of a plan
//   DiagramScenes                   app/frontend/src/diagram/DiagramHost.jsx: the card diagram framework
//
// Loaded when the plan is first read so (view/PlanDialog.jsx): the card diagram framework is most of what
// the page is built of, and nothing of a run needs it. Those views are plain components: they are drawn
// anew when the language is switched (the key of what holds them).
import './app-host.js';
import { Fragment, useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Chip from '@mui/material/Chip';
import { ResourceIcon } from '@wwf971/react-comp-misc/mui';
import { DocumentSection, DocumentSheet } from '@wwf971/react-comp-misc/mui/DocumentSheet.jsx';
import { DiagramScenes } from '@dmt-app/diagram/DiagramHost.jsx';
import { actionNameOf, actionProviderOf, checkPlanProviderBuild } from '@dmt-app/graph/check-plan-scenes.js';
import { ActionPart, CheckPlanDocument } from '@dmt-app/view/CheckPlanDocument.jsx';
import { versionText } from '@dmt-app/view/check-data.js';
import { language, t } from '../i18n.js';

// The bar of the viewport offers, beside what moves the view (the path, the search, the range shown), a button
// drawing the frame of a scene to be dragged (the range it shows by default: of a scene someone keeps). Here
// nothing is kept and nothing is changed, so that button is not shown. It is found by the name the framework
// gives it (SwitchPathBar.jsx of cloud-dev-vis: no word of this page); under another name it would be shown again
const BOX_ADJUST_NAME = 'Adjust the bounding box';
const SCENES_READ_SX = { [`& .doc-switch-bar-button[aria-label="${BOX_ADJUST_NAME}"]`]: { display: 'none' } };

// one check item alone, as its part of the document: a sheet of its own, numbered as in the plan
const ActionDocument = observer(function ActionDocument({ plan, action }) {
  const number = plan.actionList.indexOf(action) + 1;
  return (
    <DocumentSheet title={actionNameOf(action)} mark={<ResourceIcon kind="check-plan" size={32} />} meta={[plan.name, versionText(plan.version, t)]} stamp={<Chip label={t('Read only')} />}>
      <DocumentSection title={t('Check action')}>
        <ActionPart plan={plan} action={action} number={String(number)} />
      </DocumentSection>
    </DocumentSheet>
  );
});

// plan: what plan/view describes; actionId: one of its actions shown alone (null: the whole plan)
const PlanRead = observer(function PlanRead({ mode, plan, actionId }) {
  const languageId = language.id;
  const action = actionId ? (plan.actionList ?? []).find((one) => one.id === actionId) ?? null : null;
  // its scenes, read only: given nothing to do, they change nothing and open nothing; one action alone: its scene
  // and those under it (a column compared, how its rows are found), nothing leading to another
  const provider = useMemo(() => {
    const whole = checkPlanProviderBuild(plan, { word: t, act: undefined, shown: null, signature: `read:${plan.id}:${plan.revision}:${languageId}` });
    return action ? actionProviderOf(whole, action.id) ?? whole : whole;
  }, [plan, action, languageId]);
  if (mode === 'scenes') {
    return (
      <Box key={languageId} sx={{ position: 'relative', flex: 1, minHeight: 320, display: 'flex', flexDirection: 'column', ...SCENES_READ_SX }}>
        <DiagramScenes provider={provider} title={plan.name} isWindowOffered={false} />
      </Box>
    );
  }
  return (
    <Box sx={{ flex: 1, minHeight: 0, overflowY: 'auto', overscrollBehaviorY: 'contain', bgcolor: 'action.hover', borderRadius: 1, py: 2 }}>
      <Fragment key={languageId}>
        {action ? <ActionDocument plan={plan} action={action} /> : <CheckPlanDocument plan={plan} />}
      </Fragment>
    </Box>
  );
});

export default PlanRead;
