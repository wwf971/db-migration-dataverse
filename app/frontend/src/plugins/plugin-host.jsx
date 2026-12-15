// The plugins of a tool in the app (doc/dmt_core_plugin.md#in-the-app): small tools of their own a tool
// holds, each shown in a panel of its own under {root of the tool}/plugin/{instance}.
//
//   /check-input/plugin               the plugins the tool holds: a tile each
//   /check-input/plugin/{instance}    the panel of one; what stands after it in the path is the panel's own
//
// Which plugins a tool holds, and their instances, is the backend's to say (the graph of the tool has a
// node each: dmt/plugins/plugin_graph.py; the plugins of the workspace, shown by every tool working on
// databases: dmt/kind/kind_graph.py), so the path bar and the side panel draw them as any resource.
// What is here is what the app has for each plugin: its panel, by the id of the plugin (PLUGIN_PANEL).
// A plugin is a folder of its own, plugins/{plugin}/, exporting:
//
//   { id, label, what,                    its words (the backend's declaration says the same)
//     kindBy,                             the kinds of its nodes: plugin.{id}, plugin.{id}.{what} (resource.js KIND)
//     View({ ctx, partList }),            its panel; ctx: plugin-act.js pluginCtxOf, partList: the path after the instance
//     dialogs,                            the forms it opens (view/Dialog.jsx), by name
//     isRenamable(partList),              whether what stands at a path of its own is renamed by the pencil
//     actions, sectionList }              what it adds to the page of another resource: entries of a menu place,
//                                         sections (plugins/index.jsx)
//
// A tool holding one instance of each plugin (Migration check input) names no instance to a person: the
// instance is the plugin. The mechanism knows instances all the same: ctx carries the one shown.
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { Empty, Page, ResourceIcon, Section } from '@wwf971/react-comp-misc/mui';
import { kindRegister, renamableRegister } from '../resource.js';
import { store } from '../store.js';
import { t } from '../i18n.js';
import { pluginCtxOf, pluginRouteOf } from './plugin-act.js';
import { queryPlugin } from './query/index.jsx';
import { tableComparePlugin } from './table-compare/index.jsx';
import { migOrderPlanningPlugin } from './mig-order-planning/index.jsx';
import { erDiagramVisualizationPlugin } from './er-diagram-visualization/index.jsx';
import { optionSetListingPlugin } from './option-set-listing/index.jsx';

export const PLUGIN_PANEL = Object.fromEntries([queryPlugin, tableComparePlugin, migOrderPlanningPlugin, erDiagramVisualizationPlugin, optionSetListingPlugin].map((plugin) => [plugin.id, plugin]));
export const pluginPanelDialogs = Object.assign({}, ...Object.values(PLUGIN_PANEL).map((plugin) => plugin.dialogs ?? {}));

for (const plugin of Object.values(PLUGIN_PANEL)) kindRegister(plugin.kindBy ?? {});

// the node of the graph standing for an instance, and the panel of its plugin
const instanceNodeOf = (route) => store.graph.get(`${route.base}/${route.instance}`);
const panelOf = (route) => PLUGIN_PANEL[instanceNodeOf(route)?.plugin ?? route.instance];

// a thing of a plugin is renamed where its panel says so; an instance of a tool holding one of each is never named
renamableRegister((path) => {
  const route = pluginRouteOf(path);
  if (!route) return undefined;
  if (!route.instance || route.partList.length === 0) return false;
  return Boolean(panelOf(route)?.isRenamable?.(route.partList));
});

const PluginTile = observer(function PluginTile({ node }) {
  const panel = PLUGIN_PANEL[node.plugin];
  return (
    <ButtonBase onClick={() => store.go(node.path)} aria-label={t(node.label)}
      sx={{ display: 'flex', flexDirection: 'column', alignItems: 'stretch', textAlign: 'left', p: 2, gap: 0.75, minWidth: 0, border: 1, borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper',
        '&:hover': { bgcolor: 'action.hover' } }}>
      <Stack direction="row" spacing={1.25} sx={{ alignItems: 'center' }}>
        <ResourceIcon kind={node.kind} status={node.status} size={30} />
        <Typography sx={{ flex: 1, minWidth: 0, fontSize: 15.5, fontWeight: 600 }}>{t(node.label)}</Typography>
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{panel ? t(panel.what) : t('This build of the app has no panel for this plugin.')}</Typography>
      {/* a line there in every state, so the tiles keep one height */}
      <Typography variant="caption" color="text.secondary" sx={{ minHeight: 18, fontVariantNumeric: 'tabular-nums' }}>{node.text ? t(node.text) : ''}</Typography>
    </ButtonBase>
  );
});

const PluginListPage = observer(function PluginListPage({ route }) {
  const nodeList = store.graphToolShown.childListOf(route.base);
  return (
    <Page kind="plugin-list" title={t('Plugins')}
      lead={t('Small tools of their own this tool holds. Each keeps what it keeps in a folder of its own, apart from everything else here; what it asks of this tool (a database) it names, and goes on when that is gone.')}>
      <Section>
        {nodeList.length === 0 ? <Empty>{t('This tool holds no plugin.')}</Empty> : (
          <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))' }, gap: 1.5 }}>
            {nodeList.map((node) => <PluginTile key={node.path} node={node} />)}
          </Box>
        )}
      </Section>
    </Page>
  );
});

// the page of a path of a plugin (App.jsx asks pluginRouteOf first)
export const PluginView = observer(function PluginView() {
  const route = pluginRouteOf(store.path);
  if (!route) return null;
  if (!route.instance) return <PluginListPage route={route} />;
  const node = instanceNodeOf(route);
  const panel = panelOf(route);
  // a plugin of the workspace (doc/dmt_core_resource.md#a-plugin) is there whether a graph names it or not: its
  // instance is the plugin, and it has a panel here
  if (!node && !panel) return <Page kind="plugin" title={t('Plugins')}><Section><Empty>{t('No plugin here: it may have been removed.')}</Empty></Section></Page>;
  if (!panel) return <Page kind="plugin" title={t(node.label)}><Section><Empty>{t('This build of the app has no panel for this plugin.')}</Empty></Section></Page>;
  // a panel is drawn anew for another instance: nothing of one instance stays shown for another
  return <panel.View key={`${route.host}/${route.instance}`} ctx={pluginCtxOf(route.host, route.instance)} partList={route.partList} />;
});
