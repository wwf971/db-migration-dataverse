// The diagrams of the app (doc/dmt_impl_ui.md#the-diagrams): the card diagram framework of
// react-doc's package cloud-dev-vis, drawn outside a doc page. Its components ask the page for a
// few services (the registry of the page's components, the state kept across mounts, find in
// page); here there is no page, and the host answers that there are none, which every one of them
// takes: a diagram of the app is made of the kinds of its node registry alone.
//
//   DiagramHost        what a diagram is drawn inside: the services, the styles
//   DiagramStill       a diagram without a canvas (the side panel, the overview): as large as
//                      what it draws, or, with isFit, scaled down to the width it is given
//   DiagramScenes      many scenes in one viewport with their path bar (a canvas made by a scan); a
//                      button at the end of the bar opens them as large as the window (DiagramScenesWindow)
//   DiagramPan         the scenes of a provider on one canvas with no path bar: a page that is a
//                      diagram to pan and zoom, whose own controls switch its views (the overview)
//   DiagramEdit        one diagram in the visual editor of the framework (a canvas of a person)
//   DiagramScenesDoc   a document of scenes drawn as a block of a doc page draws it (its path bar, its
//                      pictures, the scenes it mounts)
//   DiagramScenesEdit  a document of scenes in the visual editor of the framework (the scenes tab, one
//                      scene at a time on the canvas)
//   diagramRegistry    the kinds a diagram of the app may draw: the base series, Dataverse, scenes
//
// This module is shared with other apps (zatelier-drawboard, beside the
// repository: @react-doc-apps/AGENTS.md). What differs between the apps is given, never
// imported: a registry (registry, default the one of this app), and the services a page would give
// (services: { assetStore } for the items a document of scenes mounts)
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import Dialog from '@mui/material/Dialog';
import IconButton from '@mui/material/IconButton';
import MenuItem from '@mui/material/MenuItem';
import MenuList from '@mui/material/MenuList';
import Popover from '@mui/material/Popover';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import CloseFullscreenOutlined from '@mui/icons-material/CloseFullscreenOutlined';
import OpenInFullOutlined from '@mui/icons-material/OpenInFullOutlined';
import { t } from '../i18n.js';
import { DRAG, HEADER_HEIGHT, NO_DRAG, PAD_LEFT, PAD_RIGHT } from '../view/window-chrome.js';
import { StoreContext } from '@react-doc/main/frontend/src/store/context.js';
import { DocEventRouter } from '@react-doc/main/frontend/src/lib/doc-event.js';
import { DocCellStore } from '@react-doc/main/frontend/src/store/DocCellStore.ts';
import { DocSlashStore } from '@react-doc/main/frontend/src/store/DocSlashStore.ts';
import PropEditor from '@react-comp-misc/mobx/app/prop-editor/PropEditor.jsx';
import ColorPicker from '@react-comp-misc/mobx/app/color-picker/ColorPicker.jsx';
import { createColorPickerStore } from '@react-comp-misc/mobx/app/color-picker/colorPickerStore.js';
import PathBar from '@react-comp-misc/mobx/component/path/PathBar.jsx';
import NumValue from '@react-comp-misc/mobx/component/button/NumValue.jsx';
import { DocEditBlockFloatContext } from '@react-doc/main/comp-doc/edit/DocEditDocContext.js';
import { DocPanelStandalone } from '@react-doc/main/comp-doc/popup/DocPanelStandalone.jsx';
import { DiagramERView } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardDiagram.jsx';
import { DiagramVisualEdit } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramVisualEdit.jsx';
import { DiagramStatic } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramStatic.jsx';
import { SwitchViewport, cardDiagramSwitchCompCreate, useSwitchStore } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/CardDiagramSwitch.jsx';
import { SwitchCanvas } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchCanvas.jsx';
import { switchRegistryBuild } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/SwitchNodeKinds.jsx';
import { powerPlatformNodeRegistry } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/power-platform-node-registry.js';
import '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramER.css';
import '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/PowerPlatformCard.css';
import '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/OperatorStyle.css';
import '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/migration/Migration.css';
import './diagram.css';

export const diagramRegistry = switchRegistryBuild(powerPlatformNodeRegistry);
let scopeCount = 0;

// the registry of a viewport of scenes made from the registry of a diagram (the kinds of scenes added),
// once per registry, so a viewport keeps it across renders
const switchRegistryByRegistry = new WeakMap([[powerPlatformNodeRegistry, diagramRegistry]]);
export function diagramSwitchRegistryOf(registry) {
  if (!switchRegistryByRegistry.has(registry)) switchRegistryByRegistry.set(registry, switchRegistryBuild(registry));
  return switchRegistryByRegistry.get(registry);
}

// The menu a diagram of the framework, or a component in one, opens through its host
// (componentConfig.Menu: the menu of the views of a scene, the action menus of a card, the menu of a
// component's own: the + of a Zoom card, a right click on a value, react-doc's DocMenu): a doc page
// gives it the Menu of react-comp-misc; the app gives this one, of Material UI, to the same contract,
// all of it (a part left out does nothing, silently: a menu at a point never opened here once).
//   data.items  [{ id, comp, compProps, isContainer?, isDisabled? }]: an entry, a container drawn as
//               it is (a separator, a picker), an entry greyed out
//   config      { isOpen, className, minWidth, anchor: { getTargetEl } | posOpen: { x, y } }: under an
//               element, or at a point of the window (a right click, a button giving its corner)
//   onEvent     itemClick { itemId }, closeRequest
// The focus is not given back to what had it when the menu closes: what was chosen may open a field
// and take it (a value added to a card)
function HostMenu({ data, config, onEvent }) {
  const anchorEl = config?.anchor?.getTargetEl?.() ?? null;
  const point = !anchorEl && config?.posOpen && Number.isFinite(config.posOpen.x) && Number.isFinite(config.posOpen.y) ? config.posOpen : null;
  const placement = anchorEl
    ? { anchorEl, anchorOrigin: { vertical: 'bottom', horizontal: 'left' } }
    : { anchorReference: 'anchorPosition', anchorPosition: point ? { top: point.y, left: point.x } : undefined };
  return (
    <Popover open={Boolean(config?.isOpen && (anchorEl || point))} {...placement} onClose={() => onEvent?.('closeRequest', {})}
      transformOrigin={{ vertical: 'top', horizontal: 'left' }} disableRestoreFocus
      slotProps={{ paper: { className: config?.className, sx: { minWidth: config?.minWidth ?? 170, mt: anchorEl ? 0.25 : 0 } } }}>
      <MenuList dense autoFocusItem>
        {(data?.items ?? []).map((item) => {
          const Comp = item.comp;
          return item.isContainer ? <Box key={item.id} sx={{ p: 0.5 }}><Comp {...item.compProps} /></Box>
            : <MenuItem key={item.id} disabled={item.isDisabled === true} onClick={() => onEvent?.('itemClick', { itemId: item.id })} sx={{ fontSize: 13 }}><Comp {...item.compProps} /></MenuItem>;
        })}
      </MenuList>
    </Popover>
  );
}

// The components a doc page gives the diagrams (componentConfig), given here as a doc page gives them,
// from react-comp-misc (@react-comp-misc: script-build/app-config.js reactCompMiscLocate), so the canvas
// looks and behaves in the app as on a page: the edit card drawn with the property editor (its numbers
// dragged sideways, typed or stepped), a color of one's own with the color picker, the path of the edit
// card with the path bar, a number on its own with the number value. The menu stays the app's (HostMenu, above). Not given: the editable value of
// react-comp-misc (it imports the whole package; the cells of a card use the framework's own text
// control to the same contract), and what a page has and the canvas never asks for (the settings
// panel, the scroller of the document toolbar, the segmented control of the language selector).
const HOST_COMPONENT_CONFIG = { Menu: HostMenu, PropEditor, ColorPicker, colorPickerStoreCreate: createColorPickerStore, PathBar, NumValue };

// The cells of the diagrams are typed with the slash mode, as on a page: a "/" lists what a cell
// may hold (an icon among the words of a label: /icon), with no action of a page beside them
const HOST_SLASH_STORE = new DocSlashStore({ slashActionById: {} });

// no page: no registered components, no state layer, no find scope, no block popup, no asset store;
// the dialog of a component (PanelPopup: the canvas of a diagram held by a card) is the page's
// standalone panel, drawn over the window; the menu of the host (above). What the boundary of a registered component asks of a
// page (a component held by a card of a diagram: @react-doc/package/cloud-dev-vis/doc/card-diagram-impl.md#a-component-in-a-card)
// is answered: its events go to the place that drew it (an event router of react-doc), its cells are
// typed (a cell store of react-doc, with the slash mode), and the config (a component's keys, a package's preferences,
// a value of a document's config such as the view of a code block: each component takes its defaults), the environment and the files it asks for are none. There is
// no document (docStore null: the framework reads it as no page; a card gives the component its
// sourcePath). services: what an app answers itself among them:
//   assetStore     refLoad(ref), refQuery(ref) as a doc page's asset store answers them, for the items
//                  a document of scenes mounts
//   compById, compRegistry   the components a card may hold: their definitions by id, and the tag
//                  names authors write for them ({ MeetingZoomInstance: 'oa/MeetingZoomInstance' })
const HOST_SOURCE_STORE = { configDoc: {}, fileUrlGet: () => null, sourceService: undefined };
const HOST_STORES = {
  compById: {}, sourceStore: HOST_SOURCE_STORE, docStore: null,
  componentConfig: HOST_COMPONENT_CONFIG, compStateStore: null, findStore: null, compConfigHost: { panelComponent: DocPanelStandalone }, blockPopupStore: null, assetStore: null,
  eventRouter: new DocEventRouter(), cellStore: new DocCellStore({ stores: { slashStore: HOST_SLASH_STORE, sourceStore: HOST_SOURCE_STORE } }), configStore: { compConfigGet: () => ({}), packageConfigGet: () => ({}), valueDocGet: () => undefined },
  envStore: { envService: Object.freeze({ kindGet: () => 'app', isCapable: () => false, reasonGet: () => 'outside a doc page' }) },
};
const resolveNone = () => undefined;

// the source store answering the tag names of a compRegistry: one per compRegistry, never one per host.
// The framework remembers the camera of a canvas under its source store (diagramViewStateGet of
// cloud-dev-vis, keyed by viewKey): a reading canvas and the editor taking its place are two hosts,
// and they find the same camera only when they are given the same source store.
// So, while the framework keeps the camera this way, building the source store inside DiagramHost
// (`sourceStore: { ...HOST_SOURCE_STORE, configDoc }` in its useMemo) breaks "entering the editor moves
// nothing" in both apps without any error: every editor opens fitted. It happened once
// (zatelier-drawboard, the components a card may hold). This note follows the mechanism, not a rule
// of the host: a host or a framework keeping the camera otherwise has no need of it
const sourceStoreByCompRegistry = new WeakMap();
function hostSourceStoreOf(compRegistry) {
  if (!sourceStoreByCompRegistry.has(compRegistry)) sourceStoreByCompRegistry.set(compRegistry, { ...HOST_SOURCE_STORE, configDoc: { compRegistry } });
  return sourceStoreByCompRegistry.get(compRegistry);
}

export function DiagramHost({ children, className = '', services, ...rest }) {
  const value = useMemo(() => {
    if (!services) return HOST_STORES;
    // the value may be new per host, its sourceStore may not (hostSourceStoreOf, above), as long as
    // the camera of the reading canvas and of the editor is remembered under that object
    const { compRegistry, ...own } = services;
    return { ...HOST_STORES, ...own, ...(compRegistry ? { sourceStore: hostSourceStoreOf(compRegistry) } : {}) };
  }, [services]);
  return (
    <StoreContext.Provider value={value}>
      <div className={`dmt-diagram${className ? ` ${className}` : ''}`} {...rest}>{children}</div>
    </StoreContext.Provider>
  );
}

// diagram: { nodes, connections, defaults? }. onNodeClick(node): what a click on a card does.
// isFit: never wider than its place, scaled down when what it draws is; heightMax (px): never higher
// either (a picture of a drawing in a box of its own). onOrigin({ x, y }): where
// the point (0, 0) of the diagram is drawn, for what a caller lays over it (unscaled).
// frame: { x, y }, the top left corner of the drawing, fixed: given by a caller whose cards change
// size in place (the mark of the one shown in a tree), so nothing moves when they do
// (@react-doc/package/cloud-dev-vis/doc/card-diagram-impl.md#a-diagram-without-a-canvas)
export function DiagramStill({ diagram, onNodeClick, onOrigin, padding = 0, frame = null, isFit = false, heightMax = 0, registry = powerPlatformNodeRegistry, services }) {
  const hostRef = useRef(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [widthAvailable, setWidthAvailable] = useState(0);
  const onOriginRef = useRef(onOrigin);
  onOriginRef.current = onOrigin;
  const onSize = useCallback((next) => {
    setSize((old) => (['width', 'height', 'xOrigin', 'yOrigin'].every((key) => old[key] === next[key]) ? old : next));
  }, []);
  useLayoutEffect(() => {
    const world = hostRef.current?.querySelector('.doc-diagram-static-world');
    if (!world) return;
    // Older react-doc checkouts report only size; the rendered transform is their origin.
    const transform = new DOMMatrixReadOnly(getComputedStyle(world).transform);
    onOriginRef.current?.({
      x: Number.isFinite(size.xOrigin) ? size.xOrigin : world.offsetLeft + transform.e,
      y: Number.isFinite(size.yOrigin) ? size.yOrigin : world.offsetTop + transform.f,
    });
  }, [diagram, size]);
  useEffect(() => {
    if (!isFit) return undefined;
    const observer = new ResizeObserver(() => setWidthAvailable(hostRef.current?.clientWidth ?? 0));
    observer.observe(hostRef.current);
    return () => observer.disconnect();
  }, [isFit]);
  const scale = isFit && size.width > 0 && widthAvailable > 0 ? Math.min(1, widthAvailable / size.width, heightMax > 0 && size.height > 0 ? heightMax / size.height : 1) : 1;
  return (
    <DiagramHost ref={hostRef} services={services} style={isFit ? { width: '100%', height: size.height * scale, overflow: 'hidden' } : undefined}>
      <div style={scale !== 1 ? { transform: `scale(${scale})`, transformOrigin: 'top left', width: size.width } : undefined}>
        <DiagramStatic diagram={diagram} registry={diagramSwitchRegistryOf(registry)} resolve={resolveNone} padding={padding} frame={frame} onNodeClick={onNodeClick} onSize={onSize} />
      </div>
    </DiagramHost>
  );
}


// a button of the bar of a viewport of scenes: the look of its own buttons (card-diagram-switch)
const BarButton = ({ title, onClick, children }) => (
  <button type="button" className="doc-button-icon is-panel doc-switch-bar-button" title={title} aria-label={title} onClick={onClick}>{children}</button>
);

// provider: whatever has scenes (card-diagram-flexible-switch.md#the-concepts). The store of the
// viewport is given to onStore once, so the page around it can follow the scene shown. title: what
// the scenes are of, said over them when they are opened as large as the window. isWindowOffered:
// the button at the end of the bar opening them so (DiagramScenesWindow)
export const DiagramScenes = observer(function DiagramScenes({ provider, pathInitial, height = 620, barTrailing, onStore, title = '', isWindowOffered = true, registry = powerPlatformNodeRegistry }) {
  const [store, setStore] = useState(null);
  const [windowPath, setWindowPath] = useState('');
  const storeSet = useCallback((one) => { setStore(one); onStore?.(one); }, [onStore]);
  const barEnd = isWindowOffered ? (
    <BarButton title={t('Open as large as the window')} onClick={() => setWindowPath(store?.pathCurrent || pathInitial || provider.root)}><OpenInFullOutlined sx={{ fontSize: 16 }} /></BarButton>
  ) : null;
  return (
    <>
      <DiagramHost className="is-fill">
        <DiagramScenesBody provider={provider} pathInitial={pathInitial} height={height} barTrailing={barTrailing} barEnd={barEnd} onStore={storeSet} registry={registry} />
      </DiagramHost>
      {windowPath && (
        <DiagramScenesWindow provider={provider} pathInitial={windowPath} title={title} registry={registry} barTrailing={typeof barTrailing === 'function' ? barTrailing : undefined}
          onClose={(pathLast) => { setWindowPath(''); if (pathLast && store && pathLast !== store.pathCurrent) void store.pathSet(pathLast); }} />
      )}
    </>
  );
});

const DiagramScenesBody = observer(function DiagramScenesBody({ provider, pathInitial, height, barTrailing, barEnd, onStore, registry = powerPlatformNodeRegistry }) {
  const scope = useMemo(() => { scopeCount += 1; return `.doc-switch-dmt${scopeCount}`; }, []);
  const rootRef = useRef(null);
  const registrySwitch = diagramSwitchRegistryOf(registry);
  const store = useSwitchStore({ provider, registry: registrySwitch, pathInitial, scope, config: {} });
  useEffect(() => { onStore?.(store); }, [onStore, store]);
  // barTrailing given as a function: what the bar holds is of the scene its own viewport shows
  return <SwitchViewport store={store} config={{}} registry={registrySwitch} height={height} isInPopup={false} rootRef={rootRef} barTrailing={typeof barTrailing === 'function' ? barTrailing(store) : barTrailing} barEnd={barEnd} />;
});

// The scenes of a viewport as large as the window (doc/dmt_impl_ui.md#the-diagrams): the same provider
// in a viewport of its own, at the scene the page showed; a line at the top as the header line is (it
// drags the window and leaves the room of its buttons), saying what the scenes are of, with the
// button back. Escape closes it too; the page's viewport then shows the scene left here
const DiagramScenesWindow = observer(function DiagramScenesWindow({ provider, pathInitial, title, onClose, registry, barTrailing }) {
  const [store, setStore] = useState(null);
  const close = () => onClose(store?.pathCurrent ?? '');
  return (
    <Dialog open fullScreen onClose={close} slotProps={{ paper: { sx: { bgcolor: 'background.default', backgroundImage: 'none' } } }}>
      <Box sx={(theme) => ({ ...DRAG, flex: 'none', height: HEADER_HEIGHT, display: 'flex', alignItems: 'center', gap: 1, pl: PAD_LEFT, pr: PAD_RIGHT, borderBottom: 1, borderColor: 'divider', bgcolor: '#ebebeb', userSelect: 'none', ...theme.applyStyles('dark', { bgcolor: '#0d0d0d' }) })}>
        <Typography noWrap sx={{ fontSize: 13, fontWeight: 600, minWidth: 0, flex: 1, pl: 0.5 }}>{title}</Typography>
        <Tooltip title={t('Back into the page (Escape)')} disableInteractive>
          <IconButton size="small" onClick={close} sx={{ ...NO_DRAG, borderRadius: 1.5 }}><CloseFullscreenOutlined sx={{ fontSize: 18 }} /></IconButton>
        </Tooltip>
      </Box>
      <Box sx={{ flex: 1, minHeight: 0, p: 1.5 }}>
        <DiagramHost className="is-fill">
          <DiagramScenesBody provider={provider} pathInitial={pathInitial} height={800} onStore={setStore} registry={registry} barTrailing={barTrailing}
            barEnd={<BarButton title={t('Back into the page (Escape)')} onClick={close}><CloseFullscreenOutlined sx={{ fontSize: 16 }} /></BarButton>} />
        </DiagramHost>
      </Box>
    </Dialog>
  );
});

// The scenes of a provider on a canvas that fills its place, without the path bar: the page around
// it has the controls (which view, the camera back to where it started), through the store
export const DiagramPan = observer(function DiagramPan({ provider, pathInitial, onStore }) {
  return (
    <DiagramHost className="is-fill is-pan">
      <DiagramPanBody provider={provider} pathInitial={pathInitial} onStore={onStore} />
    </DiagramHost>
  );
});

const DiagramPanBody = observer(function DiagramPanBody({ provider, pathInitial, onStore }) {
  const scope = useMemo(() => { scopeCount += 1; return `.doc-switch-dmt${scopeCount}`; }, []);
  const store = useSwitchStore({ provider, registry: diagramRegistry, pathInitial, scope, config: {} });
  useEffect(() => { onStore?.(store); }, [onStore, store]);
  return (
    <figure className={`doc-switch doc-switch-${scope.replace(/^\.doc-switch-/, '')}`}>
      <SwitchCanvas store={store} config={{}} registry={diagramRegistry} />
    </figure>
  );
});

// the height a diagram filling its place is drawn as (DiagramEdit always fills): one for the reading
// canvas and the editor, so they share the camera remembered under a viewKey.
// The framework reuses a camera only for a viewport of the same size (its signature, CardDiagram.jsx):
// while it does, a DiagramView and a DiagramEdit of one viewKey given different heights open the
// editor fitted
const FILL_HEIGHT = 620;

// One diagram on a canvas a reader pans and zooms, changing nothing: what a person drew, where it
// is only looked at. source: the diagram as text; viewKey: what its camera is remembered under
// isFill: as high as its place, not a height of its own
// isFill: as high as its place, not a height of its own; it then takes the height of the editor
// (FILL_HEIGHT), so the camera it remembers under viewKey is the editor's too and the editor opens
// where the reader was (a camera is remembered for a viewport of the same size: CardDiagram.jsx)
// assetHome (optional, as for DiagramEdit): where the items of its cards lie, so a card tells an item of
// the drawing's own from a link to one kept elsewhere
export function DiagramView({ source, viewKey, height = 520, isFill = false, registry = powerPlatformNodeRegistry, services, assetHome }) {
  const heightOwn = isFill ? FILL_HEIGHT : height;
  const config = useMemo(() => ({ sourcePath: viewKey, blockIndex: 0, height: heightOwn, ...(assetHome ? { assetHome } : {}) }), [viewKey, heightOwn, assetHome]);
  return (
    <DiagramHost className={isFill ? 'is-fill is-canvas' : 'is-view'} services={services}>
      <DiagramERView data={{ source, height: heightOwn }} config={config} registry={registry} isInPopup={isFill} />
    </DiagramHost>
  );
}

// One diagram a person changes: the visual editor of the framework (card-diagram-impl.md#card-editing),
// as a block of a doc page has it in its edit mode, with the app in the place of the page.
//   source            the diagram as text (yaml, or json); read once per mount: give a new key to
//                     show another
//   viewKey           what the camera is remembered under across mounts (a save mounts it again)
//   barElement        where the bar of the editor goes (unsaved or not, undo, redo, add, arrange,
//                     save, cancel): an element of the page around it
//   createSourceList  what the panel of a double click offers beside the kinds of the registry
//   createActionList  the actions of that panel: entries that do something, some by putting the
//                     panel into a state asking for what they need (DiagramCreatePanel.jsx)
//   createRequest     { actionId, key }: the panel opened in the state of an action (a new key asks again)
//   featureList       ids of the feature layers of the registry offered in this editor, beside those the
//                     diagram names itself (viewport.featureList): `parametric-canvas` brings its tool
//                     bar over the canvas and the panel under it (the tab Structure). A list kept the
//                     same across renders. None by default: a canvas made from data is not drawn on
//   status, message   of the save in progress: editing | submitting | error
//   onDraft(report), onSave(report), onCancel()   report: { raw, isDirty }
// assetHome: where the items of the cards of the drawing lie, for an app keeping its drawings itself
// (@react-doc/package/cloud-dev-vis/doc/card-diagram-impl.md#cards-in-asset-items); without it the cards
// hold their data in the drawing
export function DiagramEdit({ source, viewKey, barElement, createSourceList, createActionList, createRequest, featureList, status = 'editing', message = '', height = FILL_HEIGHT, onDraft, onSave, onCancel, registry = powerPlatformNodeRegistry, services, assetHome }) {
  const config = useMemo(() => ({ isEdit: true, edit: { modeId: 'visual', session: { status, message } }, createSourceList, createActionList, createRequest, featureList, sourcePath: viewKey, blockIndex: 0, instanceId: viewKey, height, ...(assetHome ? { assetHome } : {}) }),
    [status, message, createSourceList, createActionList, createRequest, featureList, viewKey, height, assetHome]);
  const onEvent = useCallback(async (name, payload) => {
    if (name === 'editDraftChange') onDraft?.(payload);
    else if (name === 'editSubmitRequest') await onSave?.(payload);
    else if (name === 'editCancelRequest') onCancel?.();
    return { code: 0 };
  }, [onDraft, onSave, onCancel]);
  return (
    <DiagramHost className="is-fill is-canvas" services={services}>
      <DocEditBlockFloatContext.Provider value={barElement ?? null}>
        <DiagramVisualEdit data={{ source }} config={config} onEvent={onEvent} kind="diagram" registry={registry} isInPopup
          renderContent={(props) => <DiagramERView {...props} config={config} onEvent={onEvent} registry={registry} isInPopup />} />
      </DocEditBlockFloatContext.Provider>
    </DiagramHost>
  );
}

// the component drawing a document of scenes with the kinds of a registry, once per registry
const switchCompByRegistry = new WeakMap();
function switchCompOf(registry) {
  if (!switchCompByRegistry.has(registry)) switchCompByRegistry.set(registry, cardDiagramSwitchCompCreate(registry, 'DiagramScenesDoc'));
  return switchCompByRegistry.get(registry);
}

// A document of scenes (@react-doc/package/cloud-dev-vis/doc/card-diagram-usage-flexible-switch.md#the-document)
// drawn as a block of a doc page draws it: its path bar, its pictures, the scenes it mounts from asset
// items (read through services.assetStore; without one, each mount says it cannot be read).
//   source     the document as text; viewKey: what the viewport is remembered under
//   onEvent    what the block asks of its page (dataReplaceRequest: a bounding box adjusted); refused when absent
//   at         { path, camera }: where it opens, the scene and its camera (where its editor left the reader)
//   onStore    the store of its viewport, once: where the reader is (pathCurrent, viewportApi.viewportGet())
//   commandListGet   (path, target) -> what a reader can do with a thing of a scene, offered at a right-click
//              (@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#commands): the app's
//   linkOpen   (link) -> true when the app took a link of a card that names no scene (a card the app wrote
//              with a link of its own: a row of a table of the page chosen; card-diagram-flexible-switch.md#links-that-leave-the-viewport)
export function DiagramScenesDoc({ source, viewKey, registry = powerPlatformNodeRegistry, services, height = 620, onEvent, at, onStore, assetHome, commandListGet, linkOpen }) {
  const Comp = switchCompOf(registry);
  const config = useMemo(() => ({ sourcePath: viewKey, blockIndex: 0, instanceId: viewKey, height, at, onSwitchStore: onStore, ...(assetHome ? { assetHome } : {}), ...(commandListGet ? { commandListGet } : {}), ...(linkOpen ? { linkOpen } : {}) }), [viewKey, height, at, onStore, assetHome, commandListGet, linkOpen]);
  const onEventBlock = useCallback(async (name, payload) => (onEvent ? onEvent(name, payload) : { code: -1, message: t('This drawing is changed in its editor.') }), [onEvent]);
  return (
    <DiagramHost className="is-fill is-scenes-doc" services={services}>
      <Comp data={{ source, height }} config={config} onEvent={onEventBlock} />
    </DiagramHost>
  );
}

// A document of scenes in the visual editor of the framework, as a block of scenes has it in its edit
// mode (@react-doc/package/cloud-dev-vis/doc/card-diagram-flexible-switch.md#editing-a-block-of-scenes):
// the scene edited on the canvas, the tab Scenes under it. The props are those of DiagramEdit; the
// report is of the whole document.
//   at       { path, camera }: where the reader was in the viewport it replaces: the session opens on
//            that scene at that camera, so entering moves nothing
//   onAt     ({ path, camera }): where the reader is in the session, for the viewport drawn after it
//   featureList   as for DiagramEdit: offered for every scene edited, beside those the document names
//            (its own `featureList`); the tab Scenes of the panel is there in any case
//   createSourceList, createActionList   as for DiagramEdit: what the panel of a double click offers in
//            every scene edited, beside the kinds of the registry (lists kept the same across renders)
export function DiagramScenesEdit({ source, viewKey, barElement, registry = powerPlatformNodeRegistry, services, featureList, createSourceList, createActionList, status = 'editing', message = '', height = FILL_HEIGHT, onDraft, onSave, onCancel, at, onAt, assetHome }) {
  const Comp = switchCompOf(registry);
  const config = useMemo(() => ({ isEdit: true, edit: { modeId: 'visual', session: { status, message }, at, onAt }, featureList, createSourceList, createActionList, sourcePath: viewKey, blockIndex: 0, instanceId: viewKey, height, ...(assetHome ? { assetHome } : {}) }),
    [status, message, viewKey, height, at, onAt, featureList, createSourceList, createActionList, assetHome]);
  const onEvent = useCallback(async (name, payload) => {
    if (name === 'editDraftChange') onDraft?.(payload);
    else if (name === 'editSubmitRequest') await onSave?.(payload);
    else if (name === 'editCancelRequest') onCancel?.();
    return { code: 0 };
  }, [onDraft, onSave, onCancel]);
  return (
    <DiagramHost className="is-fill is-canvas is-scenes-edit" services={services}>
      <DocEditBlockFloatContext.Provider value={barElement ?? null}>
        <Comp data={{ source }} config={config} onEvent={onEvent} />
      </DocEditBlockFloatContext.Provider>
    </DiagramHost>
  );
}
