// The canvas of a migration plan (doc/dmt_core_mig_plan.md#in-the-app): the scenes of graph/mig-plan-board.js
// with the scenes of its table maps (graph/mig-map-scenes.js) and of how it runs (graph/mig-plan-scenes.js)
// mounted under them, built once for whoever draws a plan: its page (editable: act given), a version of it
// read whole, the plan an execution froze, the plan the file of a report holds (read only: no act).
// Narrowed by a table scope of each side (scope: of useSideTableScope, MigPlan.jsx), every scene is: the
// tables of the board, the table maps, how it runs; the chips stand in the bar of the viewport.
//
//   useMigPlanProvider(plan, { act, execList, key, setBySide })   the provider of the scenes (null while there is no plan)
//   <MigPlanCanvas plan act? execList? height? scope? />            the scenes, filling their place
import { useMemo } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import { DiagramScenes, diagramRegistry } from '../diagram/DiagramHost.jsx';
import { MAPS, RUN, migPlanBoardScoped, migPlanProviderBuild } from '../graph/mig-plan-board.js';
import { MIG_MAP_SCENE_ROOT, migMapProviderBuild, migMapScoped, migPlanMapView } from '../graph/mig-map-scenes.js';
import { migPlanScoped, planScenesBuild } from '../graph/mig-plan-scenes.js';
import { language, t } from '../i18n.js';

const RUN_SOURCE = '/run';

// the words of the scenes of the table maps, in the language of the app (system.labels of the migration model)
export function sceneLabels() {
  return {
    mapping: t('Table maps'), columnMapping: t('Column mapping'), choice: t('Option set mappings'), abandon: t('Not migrated'), defaultValue: t('Constant'),
    sourceDatabase: t('Source database'), targetDatabase: t('Target database'), viewDiagram: t('ER diagram'), viewLookupMatrix: t('Lookup matrix'),
    lookupFrom: t('Looks up'), lookupTo: t('Is looked up'), columnUnit: t('columns'), tableUnit: t('tables'), choiceUnit: t('option sets'), columnValue: t('Value'), columnLabel: t('Label'),
  };
}

const SET_NONE = { source: null, target: null };
const setKeyOf = (setBySide) => JSON.stringify(['source', 'target'].map((side) => (setBySide[side] ? [...setBySide[side]].sort() : null)));

export function useMigPlanProvider(plan, { act, execList = [], key = '', setBySide = SET_NONE } = {}) {
  const execKey = execList.map((one) => `${one.id}=${one.state}`).join(',');
  const setKey = setKeyOf(setBySide);
  return useMemo(() => {
    if (!plan || plan.error) return null;
    const revision = plan.revision ?? plan.version?.id ?? plan.hash ?? '';
    const base = [key, plan.id ?? '', revision, plan.name, language.code, setKey];
    const board = migPlanBoardScoped(plan, setBySide);
    const mapsProvider = migMapProviderBuild(migMapScoped(migPlanMapView(plan), setBySide).view, { word: (id, text) => t(text), labels: sceneLabels(), signature: JSON.stringify([...base, 'maps']) });
    const compiled = migPlanScoped({ ...(plan.compiled ?? {}), source: plan.source, target: plan.target }, setBySide).plan;
    const runProvider = planScenesBuild({ ...compiled, name: plan.name, hash: revision }, { registry: diagramRegistry, root: RUN_SOURCE, title: t('How it runs'), signature: JSON.stringify([...base, 'run']) });
    const mountList = [
      { mount: { path: MAPS, sourcePath: MIG_MAP_SCENE_ROOT, label: t('Table maps') }, provider: mapsProvider },
      { mount: { path: RUN, sourcePath: RUN_SOURCE, label: t('How it runs') }, provider: runProvider },
    ];
    const provider = migPlanProviderBuild(board.plan, { word: t, act, signature: JSON.stringify([...base, execKey, Boolean(act)]), execList, mountList });
    return Object.assign(provider, { count: board.count });
  }, [plan, act, execKey, key, setKey]); // eslint-disable-line react-hooks/exhaustive-deps
}

// the scenes of a plan filling their place (height: of a page's section; none: as high as the box around it).
// scope: of useSideTableScope (MigPlan.jsx), the view narrowed and its chips in the bar
export const MigPlanCanvas = observer(function MigPlanCanvas({ plan, act, execList, height, title, scope = null }) {
  const provider = useMigPlanProvider(plan, { act, execList, setBySide: scope?.setBySide ?? SET_NONE });
  if (!provider) return null;
  const countText = (side) => `${provider.count[side].shown}/${provider.count[side].total}`;
  const chips = scope && !scope.isLoading ? scope.chipsOf({ source: countText('source'), target: countText('target') }) : null;
  return (
    <Box sx={height ? { height } : { position: 'relative', flex: 1, minHeight: 420, display: 'flex', flexDirection: 'column' }}>
      <DiagramScenes key={provider.signature} provider={provider} height={height} title={title ?? plan.name} barTrailing={chips ? () => chips : undefined} />
    </Box>
  );
});
