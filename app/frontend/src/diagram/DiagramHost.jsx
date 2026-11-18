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
//   diagramRegistry    the kinds a diagram of the app may draw: the base series, Dataverse, scenes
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
import { DocEditBlockFloatContext } from '@react-doc/main/comp-doc/edit/DocEditDocContext.js';
import { DiagramERView } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CardDiagram.jsx';
import { DiagramVisualEdit } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramVisualEdit.jsx';
import { DiagramStatic } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramStatic.jsx';
import { SwitchViewport, useSwitchStore } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram-switch/CardDiagramSwitch.jsx';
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

// The menu a diagram of the framework opens through its host (componentConfig.Menu: the menu of the
// views of a scene, the action menus of a card): a doc page gives it the Menu of react-comp-misc; the
// app gives this one, of Material UI, to the same contract. data.items: [{ id, comp, compProps,
// isContainer? }]; config: { isOpen, className, minWidth, anchor: { getTargetEl } }; onEvent:
// itemClick { itemId }, closeRequest
function HostMenu({ data, config, onEvent }) {
  const anchorEl = config?.anchor?.getTargetEl?.() ?? null;
  return (
    <Popover open={Boolean(config?.isOpen && anchorEl)} anchorEl={anchorEl} onClose={() => onEvent?.('closeRequest', {})}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }} transformOrigin={{ vertical: 'top', horizontal: 'left' }}
      slotProps={{ paper: { className: config?.className, sx: { minWidth: config?.minWidth ?? 170, mt: 0.25 } } }}>
      <MenuList dense autoFocusItem>
        {(data?.items ?? []).map((item) => {
          const Comp = item.comp;
          return item.isContainer ? <Box key={item.id} sx={{ p: 0.5 }}><Comp {...item.compProps} /></Box>
            : <MenuItem key={item.id} onClick={() => onEvent?.('itemClick', { itemId: item.id })} sx={{ fontSize: 13 }}><Comp {...item.compProps} /></MenuItem>;
        })}
      </MenuList>
    </Popover>
  );
}

// no page: no registered components, no state layer, no find scope; the menu of the host (above)
const HOST_STORES = { compById: {}, sourceStore: { configDoc: {} }, docStore: null, componentConfig: { Menu: HostMenu }, compStateStore: null, findStore: null };
const resolveNone = () => undefined;

export function DiagramHost({ children, className = '', ...rest }) {
  return (
    <StoreContext.Provider value={HOST_STORES}>
      <div className={`dmt-diagram${className ? ` ${className}` : ''}`} {...rest}>{children}</div>
    </StoreContext.Provider>
  );
}

// diagram: { nodes, connections, defaults? }. onNodeClick(node): what a click on a card does.
// isFit: never wider than its place, scaled down when what it draws is. onOrigin({ x, y }): where
// the point (0, 0) of the diagram is drawn, for what a caller lays over it (unscaled).
// frame: { x, y }, the top left corner of the drawing, fixed: given by a caller whose cards change
// size in place (the mark of the one shown in a tree), so nothing moves when they do
// (@react-doc/package/cloud-dev-vis/doc/card-diagram-impl.md#a-diagram-without-a-canvas)
export function DiagramStill({ diagram, onNodeClick, onOrigin, padding = 0, frame = null, isFit = false }) {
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
  const scale = isFit && size.width > 0 && widthAvailable > 0 ? Math.min(1, widthAvailable / size.width) : 1;
  return (
    <DiagramHost ref={hostRef} style={isFit ? { width: '100%', height: size.height * scale, overflow: 'hidden' } : undefined}>
      <div style={scale !== 1 ? { transform: `scale(${scale})`, transformOrigin: 'top left', width: size.width } : undefined}>
        <DiagramStatic diagram={diagram} registry={diagramRegistry} resolve={resolveNone} padding={padding} frame={frame} onNodeClick={onNodeClick} onSize={onSize} />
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
export const DiagramScenes = observer(function DiagramScenes({ provider, pathInitial, height = 620, barTrailing, onStore, title = '', isWindowOffered = true }) {
  const [store, setStore] = useState(null);
  const [windowPath, setWindowPath] = useState('');
  const storeSet = useCallback((one) => { setStore(one); onStore?.(one); }, [onStore]);
  const barEnd = isWindowOffered ? (
    <BarButton title={t('Open as large as the window')} onClick={() => setWindowPath(store?.pathCurrent || pathInitial || provider.root)}><OpenInFullOutlined sx={{ fontSize: 16 }} /></BarButton>
  ) : null;
  return (
    <>
      <DiagramHost className="is-fill">
        <DiagramScenesBody provider={provider} pathInitial={pathInitial} height={height} barTrailing={barTrailing} barEnd={barEnd} onStore={storeSet} />
      </DiagramHost>
      {windowPath && (
        <DiagramScenesWindow provider={provider} pathInitial={windowPath} title={title}
          onClose={(pathLast) => { setWindowPath(''); if (pathLast && store && pathLast !== store.pathCurrent) void store.pathSet(pathLast); }} />
      )}
    </>
  );
});

const DiagramScenesBody = observer(function DiagramScenesBody({ provider, pathInitial, height, barTrailing, barEnd, onStore }) {
  const scope = useMemo(() => { scopeCount += 1; return `.doc-switch-dmt${scopeCount}`; }, []);
  const rootRef = useRef(null);
  const store = useSwitchStore({ provider, registry: diagramRegistry, pathInitial, scope, config: {} });
  useEffect(() => { onStore?.(store); }, [onStore, store]);
  return <SwitchViewport store={store} config={{}} registry={diagramRegistry} height={height} isInPopup={false} rootRef={rootRef} barTrailing={barTrailing} barEnd={barEnd} />;
});

// The scenes of a viewport as large as the window (doc/dmt_impl_ui.md#the-diagrams): the same provider
// in a viewport of its own, at the scene the page showed; a line at the top as the header line is (it
// drags the window and leaves the room of its buttons), saying what the scenes are of, with the
// button back. Escape closes it too; the page's viewport then shows the scene left here
const DiagramScenesWindow = observer(function DiagramScenesWindow({ provider, pathInitial, title, onClose }) {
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
          <DiagramScenesBody provider={provider} pathInitial={pathInitial} height={800} onStore={setStore}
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

// One diagram on a canvas a reader pans and zooms, changing nothing: what a person drew, where it
// is only looked at. source: the diagram as text; viewKey: what its camera is remembered under
// isFill: as high as its place, not a height of its own
export function DiagramView({ source, viewKey, height = 520, isFill = false }) {
  const config = useMemo(() => ({ sourcePath: viewKey, blockIndex: 0, height }), [viewKey, height]);
  return (
    <DiagramHost className={isFill ? 'is-fill is-canvas' : 'is-view'}>
      <DiagramERView data={{ source, height }} config={config} registry={powerPlatformNodeRegistry} isInPopup={isFill} />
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
//   status, message   of the save in progress: editing | submitting | error
//   onDraft(report), onSave(report), onCancel()   report: { raw, isDirty }
export function DiagramEdit({ source, viewKey, barElement, createSourceList, createActionList, createRequest, status = 'editing', message = '', height = 620, onDraft, onSave, onCancel }) {
  const config = useMemo(() => ({ isEdit: true, edit: { modeId: 'visual', session: { status, message } }, createSourceList, createActionList, createRequest, sourcePath: viewKey, blockIndex: 0, instanceId: viewKey, height }),
    [status, message, createSourceList, createActionList, createRequest, viewKey, height]);
  const onEvent = useCallback(async (name, payload) => {
    if (name === 'editDraftChange') onDraft?.(payload);
    else if (name === 'editSubmitRequest') await onSave?.(payload);
    else if (name === 'editCancelRequest') onCancel?.();
    return { code: 0 };
  }, [onDraft, onSave, onCancel]);
  return (
    <DiagramHost className="is-fill is-canvas">
      <DocEditBlockFloatContext.Provider value={barElement ?? null}>
        <DiagramVisualEdit data={{ source }} config={config} onEvent={onEvent} kind="diagram" registry={powerPlatformNodeRegistry} isInPopup
          renderContent={(props) => <DiagramERView {...props} config={config} onEvent={onEvent} registry={powerPlatformNodeRegistry} isInPopup />} />
      </DocEditBlockFloatContext.Provider>
    </DiagramHost>
  );
}
