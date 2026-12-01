// The pieces every view is made of (doc/dmt_impl_ui.md#pieces), all Material UI: a page that reads
// like a document, a section, a chip of a state, a table, a bar of progress, a field.
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { observer } from 'mobx-react-lite';
import Box from '@mui/material/Box';
import CircularProgress from '@mui/material/CircularProgress';
import Button from '@mui/material/Button';
import ButtonBase from '@mui/material/ButtonBase';
import Card from '@mui/material/Card';
import CardContent from '@mui/material/CardContent';
import Chip from '@mui/material/Chip';
import InputAdornment from '@mui/material/InputAdornment';
import LinearProgress from '@mui/material/LinearProgress';
import ListSubheader from '@mui/material/ListSubheader';
import MenuItem from '@mui/material/MenuItem';
import Menu from '@mui/material/Menu';
import ListItemIcon from '@mui/material/ListItemIcon';
import Paper from '@mui/material/Paper';
import Stack from '@mui/material/Stack';
import Table from '@mui/material/Table';
import TableBody from '@mui/material/TableBody';
import TableCell from '@mui/material/TableCell';
import TableContainer from '@mui/material/TableContainer';
import TableHead from '@mui/material/TableHead';
import TableRow from '@mui/material/TableRow';
import TextField from '@mui/material/TextField';
import Typography from '@mui/material/Typography';
import Dialog from '@mui/material/Dialog';
import IconButton from '@mui/material/IconButton';
import Tooltip from '@mui/material/Tooltip';
import EditOutlined from '@mui/icons-material/EditOutlined';
import ExpandMoreOutlined from '@mui/icons-material/ExpandMoreOutlined';
import CloseOutlined from '@mui/icons-material/CloseOutlined';
import SearchOutlined from '@mui/icons-material/SearchOutlined';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogTitle from '@mui/material/DialogTitle';
import { CARD_ICON_BY_NAME } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/CompactCard.jsx';
import { KIND, pathIsRenamable, statusToneOf } from '../resource.js';
import { t } from '../i18n.js';
import { store } from '../store.js';
import { uiState } from '../ui-state.js';
import { SELECT_SEARCH_FROM, optionShownList, wordListOf } from './name-match.js';
import { Highlight } from './NameTag.jsx';
import { SteadyText } from './SteadyText.jsx';
import { SIDEWAYS_SCROLL_SX, SidewaysBar } from './SidewaysScroll.jsx';

const TONE_COLOR = { blue: '#2563eb', teal: '#0d9488', green: '#16a34a', amber: '#d97706', red: '#dc2626', violet: '#7c3aed', slate: '#64748b' };

// the mark of a resource, as the icon nodes of the diagrams draw it: wherever a resource is named
// outside a diagram (a title, a menu, a list) it has the same face. isPlain: its icon alone in its tone,
// size high, without the circle, as a file tree draws the mark of a row (the side panel)
export function ResourceIcon({ kind, status, size = 26, isPlain = false }) {
  const info = KIND[kind] ?? KIND.home;
  const Icon = CARD_ICON_BY_NAME[info.icon];
  const color = TONE_COLOR[info.tone];
  const statusTone = statusToneOf(status);
  if (isPlain) {
    return (
      <Box component="span" sx={{ position: 'relative', flex: 'none', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: size, height: size, color }}>
        <Icon size={size} aria-hidden="true" />
        {statusTone && statusTone !== 'slate' && <Box component="i" sx={{ position: 'absolute', right: -2, bottom: -1, width: 6, height: 6, borderRadius: '50%', bgcolor: TONE_COLOR[statusTone], border: '1px solid', borderColor: 'background.default' }} />}
      </Box>
    );
  }
  return (
    <Box component="span" sx={{ position: 'relative', flex: 'none', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: size, height: size, borderRadius: '50%', color,
      border: `1.5px solid color-mix(in srgb, ${color} 62%, transparent)`, bgcolor: `color-mix(in srgb, ${color} 11%, transparent)` }}>
      <Icon size={Math.round(size * 0.54)} aria-hidden="true" />
      {statusTone && statusTone !== 'slate' && <Box component="i" sx={{ position: 'absolute', right: -2, bottom: -2, width: 8, height: 8, borderRadius: '50%', bgcolor: TONE_COLOR[statusTone], border: '1.5px solid', borderColor: 'background.default' }} />}
    </Box>
  );
}

// A form over the page: what it is for in a title and a sentence, its fields, what it does. The
// forms of the app are all here, one level under the pages, which show structure.
//
// **A dialog keeps its size while it is open** (doc/dmt_impl_ui.md#the-forms): what is done inside it
// (a row chosen, a field shown, a text loaded) never makes it jump.
//   - it stands at a fixed height from the top of the window, not in the middle: when it grows, it
//     grows downward, and what the reader looks at stays where it is
//   - a detail dialog (isDetail) has one height, whatever it shows: its content scrolls inside, and a
//     child with flex: 1 takes the room left
//   - a form grows when something is added to it and never shrinks while it is open: a field that
//     goes, or a line that empties, leaves its room
//   - the width is the one of its size (width: xs, sm, md, lg), whatever it holds
// Its action greyed out (isDisabled) says why under the pointer (actionWhy: what the form still lacks)
export const FormDialog = observer(function FormDialog({ title, titleAction, lead, children, actionLabel, actionIcon, busyKey, isDisabled, actionWhy, onAction, onClose, width = 'sm', actionColor, isDetail = false, isLarge = false, headerActions, isCloseDisabled = false }) {
  const titleId = useId();
  // the largest height the form had: it never gets smaller while it is open. Watched from the moment
  // its paper is there (the dialog mounts it in a portal, after this component)
  const observerRef = useRef(null);
  const paperRef = useCallback((paper) => {
    observerRef.current?.disconnect();
    observerRef.current = null;
    if (isDetail || !paper || typeof ResizeObserver === 'undefined') return;
    let heightMax = 0;
    // watched in the window the dialog opens in (it may be another than the main one)
    const Observer = paper.ownerDocument.defaultView?.ResizeObserver ?? ResizeObserver;
    observerRef.current = new Observer(() => {
      const height = paper.offsetHeight;
      if (height <= heightMax) return;
      heightMax = height;
      paper.style.minHeight = `min(${height}px, calc(100% - ${DIALOG_TOP * 2}px))`;
    });
    observerRef.current.observe(paper);
  }, [isDetail]);
  const primaryAction = onAction && <ActionButton variant="contained" color={actionColor} icon={actionIcon} busyKey={busyKey} disabled={isDisabled} disabledWhy={actionWhy} onClick={onAction}>{actionLabel}</ActionButton>;
  return (
    <Dialog open onClose={isCloseDisabled ? undefined : onClose} maxWidth={isLarge ? 'xl' : width} fullWidth aria-labelledby={titleId}
      sx={{ '& .MuiDialog-container': { alignItems: 'flex-start' } }}
      slotProps={{ paper: { ref: paperRef, sx: { mt: `${isLarge ? DIALOG_TOP_LARGE : DIALOG_TOP}px`, mb: `${isLarge ? DIALOG_TOP_LARGE : DIALOG_TOP}px`,
        maxHeight: `calc(100% - ${(isLarge ? DIALOG_TOP_LARGE : DIALOG_TOP) * 2}px)`, ...(isLarge ? { height: LARGE_HEIGHT } : isDetail ? { height: DETAIL_HEIGHT } : {}) } } }}>
      <DialogTitle id={`${titleId}-header`} component="div" sx={{ pb: lead ? 0.5 : 2, display: 'flex', alignItems: 'flex-start', gap: 1.5, flexWrap: 'wrap' }}>
        {titleAction
          // what is done to the thing the title names (rename it, remove it) stands right after its name
          ? (
            <Box sx={{ flex: '1 1 160px', minWidth: 0, display: 'flex', alignItems: 'center', gap: 0.5 }}>
              <Typography id={titleId} component="h2" variant="h6" sx={{ minWidth: 0, overflowWrap: 'anywhere' }}>{title}</Typography>
              <Stack direction="row" spacing={0.25} sx={{ flex: 'none', alignItems: 'center' }}>{titleAction}</Stack>
            </Box>
          )
          : <Typography id={titleId} component="h2" variant="h6" sx={{ flex: '1 1 160px', minWidth: 0, overflowWrap: 'anywhere' }}>{title}</Typography>}
        {isDetail && (
          <Stack direction="row" spacing={1} sx={{ ml: 'auto', alignItems: 'center', justifyContent: 'flex-end', flexWrap: 'wrap', rowGap: 1 }}>
            {headerActions}
            {primaryAction}
            <Tooltip title={t('Close')} disableInteractive>
              <IconButton size="small" aria-label={t('Close')} disabled={isCloseDisabled} onClick={onClose}><CloseOutlined /></IconButton>
            </Tooltip>
          </Stack>
        )}
      </DialogTitle>
      <DialogContent sx={isDetail ? { display: 'flex', flexDirection: 'column' } : undefined}>
        {lead && <Typography variant="body2" color="text.secondary" sx={{ mb: 2.5, flex: 'none' }}>{lead}</Typography>}
        <Stack spacing={1.75} sx={{ pt: lead ? 0 : 0.75, ...(isDetail ? { flex: 1, minHeight: 0 } : {}) }}>{children}</Stack>
      </DialogContent>
      {!isDetail && <DialogActions sx={{ px: 3, pb: 2 }}>
        <ActionButton variant="text" disabled={isCloseDisabled} disabledWhy={t('Wait until it is done.')} onClick={onClose}>{onAction ? 'Cancel' : 'Close'}</ActionButton>
        {primaryAction}
      </DialogActions>}
    </Dialog>
  );
});

// where a dialog stands from the top of the window, and the one height of a detail dialog; a large one
// (isLarge: a resource read whole, a document) nearly as large as the window
export const DIALOG_TOP = 56;
const DIALOG_TOP_LARGE = 32;
const DETAIL_HEIGHT = `min(860px, calc(100% - ${DIALOG_TOP * 2}px))`;
const LARGE_HEIGHT = `calc(100% - ${DIALOG_TOP_LARGE * 2}px)`;

// tables, option sets, versions, changes: a dialog that shows, with its actions at the top right and
// one height whatever it shows (FormDialog). isLarge: as wide and as high as the window leaves it, for
// what is read whole (a check plan read as a document)
export function DetailDialog(props) {
  return <FormDialog {...props} isDetail />;
}

// the one mark of an example resource (doc/dmt_impl_ui.md#example-resources), the same wherever a
// resource is named: small capitals in a dashed outline, as the badge of an icon node in a diagram
export function ExampleMark({ sx }) {
  return (
    <Box component="span" title={t('Made by the example: not a real resource')} sx={{ flex: 'none', display: 'inline-block', px: '5px', border: '1px dashed', borderColor: 'text.disabled', borderRadius: '3px', color: 'text.secondary',
      fontSize: 9.5, fontWeight: 650, letterSpacing: '0.06em', lineHeight: '15px', textTransform: 'uppercase', whiteSpace: 'nowrap', verticalAlign: 'middle', ...sx }}>
      {t('example')}
    </Box>
  );
}

// the mark of a resource worked on where its file is (opened as External, doc/dmt_impl_file.md): the
// file it is, said under the pointer (title: its name and where it is). Drawn as the example's is, with a
// line of its own (solid: it is real data), so the two never read as one
export function ExternalMark({ title, sx }) {
  return (
    <Box component="span" title={title || t('Opened as External: worked on where its file is, the file stays the truth')}
      sx={{ flex: 'none', display: 'inline-block', px: '5px', border: '1px solid', borderColor: 'info.main', borderRadius: '3px', color: 'info.main',
        fontSize: 9.5, fontWeight: 650, letterSpacing: '0.06em', lineHeight: '15px', textTransform: 'uppercase', whiteSpace: 'nowrap', verticalAlign: 'middle', ...sx }}>
      {t('external')}
    </Box>
  );
}

// a name with the mark of an example (or of a file opened as External) after it, for a cell of a list
export function NameCell({ name, isExample, isExternal, externalTitle }) {
  return <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, whiteSpace: 'nowrap' }}>{name}{isExample && <ExampleMark />}{isExternal && <ExternalMark title={externalTitle} />}</Box>;
}

// the button renaming a resource, beside its name wherever it is the title: every kind is renamed
// the same way, by its path (the form is a dialog, view/Dialog.jsx)
export function RenameButton({ path, name, size = 17 }) {
  return (
    <Tooltip title={t('Rename')} disableInteractive>
      <IconButton size="small" aria-label={t('Rename')} onClick={() => store.dialogOpen('rename', { path, name })} sx={{ color: 'text.disabled', borderRadius: 1.5, p: 0.5, '&:hover': { color: 'text.primary' } }}>
        <EditOutlined sx={{ fontSize: size }} />
      </IconButton>
    </Tooltip>
  );
}

const COLOR_BY_STATUS = {
  running: 'info', completed: 'success', done: 'success', paused: 'warning', scope: 'warning', breakpoint: 'warning',
  interrupted: 'error', failed: 'error', stopped: 'warning', error: 'error', warning: 'warning',
};

// a state in a word; color overrides the color of the status
export function StatusChip({ status, label, color }) {
  return <Chip label={t(label ?? status)} color={color ?? COLOR_BY_STATUS[status] ?? 'default'} sx={{ height: 22 }} />;
}

// Filters among a few kinds of a thing, several chosen at once (the outcomes of the rows of a check): a
// chip each, its word and how many there are, the number in the color of the kind when it is not zero;
// a click takes a kind in or out. None chosen is every kind: the first chip, All, chosen then (a click
// on it chooses none again). Small, in one line that wraps: a filter, never a figure.
//   itemList     [{ id, label, count?, color?, hint? }]   color: a color of the theme (warning.main)
//   chosenList   the ids chosen ([]: every kind)     onChange(chosenList)
//   allLabel, allCount, allHint   the chip of every kind
export function FilterChipSet({ itemList, chosenList, onChange, allLabel = 'All', allCount, allHint, label }) {
  const chosen = new Set(chosenList ?? []);
  const chipOf = (key, word, count, color, hint, isChosen, onClick) => (
    <Chip key={key} size="small" clickable onClick={onClick} aria-pressed={isChosen} title={hint || undefined} variant={isChosen ? 'filled' : 'outlined'}
      sx={{ height: 24, borderColor: isChosen ? 'text.primary' : 'divider', bgcolor: isChosen ? 'action.selected' : 'transparent', '& .MuiChip-label': { px: 1 } }}
      label={(
        <Box component="span" sx={{ display: 'inline-flex', alignItems: 'baseline', gap: 0.75 }}>
          <span>{t(word)}</span>
          {count !== undefined && <Box component="span" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums', color: count ? color ?? 'text.primary' : 'text.disabled' }}>{count}</Box>}
        </Box>
      )} />
  );
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75 }}>
      {label && <Typography variant="caption" color="text.secondary" sx={{ mr: 0.25 }}>{t(label)}</Typography>}
      {chipOf('*', allLabel, allCount, 'text.primary', allHint, chosen.size === 0, () => onChange([]))}
      {itemList.map((item) => chipOf(item.id, item.label, item.count, item.color, item.hint, chosen.has(item.id),
        () => onChange(itemList.map((one) => one.id).filter((id) => (id === item.id ? !chosen.has(id) : chosen.has(id))))))}
    </Box>
  );
}

// whether a head kept at the top of what scrolls (position sticky) has something under it now: true once
// the mark put just before it has left the view (scrolled out of the box that scrolls, or of the window).
// [isStuck, markRef]: the mark is an empty box of one pixel standing right before the head
export function useStuck() {
  const [isStuck, setIsStuck] = useState(false);
  const observerRef = useRef(null);
  const markRef = useCallback((mark) => {
    observerRef.current?.disconnect();
    observerRef.current = null;
    const Observer = mark?.ownerDocument?.defaultView?.IntersectionObserver;
    if (!mark || !Observer) return;
    // the box that scrolls clips what it holds: the mark is out of the view once it is scrolled out of it
    observerRef.current = new Observer(([entry]) => setIsStuck(!entry.isIntersecting && entry.boundingClientRect.top < (entry.rootBounds?.top ?? 0) + 1), { threshold: 0 });
    observerRef.current.observe(mark);
  }, []);
  return [isStuck, markRef];
}

// The head of a page or a pane that stays where it is while what is under it scrolls
// (doc/dmt_core_principle.md#the-app, *The head stays*): what it is and what is done to it are always
// in sight. A line under it once something has gone under it; its height never changes, so nothing
// moves when it is reached. gutter: the padding at its sides of the box it stands in, which it covers
// too (what scrolls under it never shows beside it). Its background is that of the page
export function StickyHead({ children, gutter = 0, top = 0, sx }) {
  const [isStuck, markRef] = useStuck();
  return (
    <>
      <Box ref={markRef} aria-hidden sx={{ height: '1px', mb: '-1px', flex: 'none' }} />
      <Box component="header" sx={[{ position: 'sticky', top, zIndex: 'appBar', flex: 'none', mx: gutter ? -gutter : 0, px: gutter, bgcolor: 'background.default',
        borderBottom: 1, borderColor: isStuck ? 'divider' : 'transparent', transition: 'border-color 120ms' }, ...(Array.isArray(sx) ? sx : [sx])]}>
        {children}
      </Box>
    </>
  );
}

// The title of a page or a pane with its icon: the icon a column of its own, as high as the first line of
// the title and centred on it; the title, its marks (example, rename) and its badge after it, wrapping
// as the width runs out, a wrapped line starting where the title starts, never under the icon. Spaced by
// gaps, so nothing of a wrapped line keeps the margin it had beside another. variant: the title's
export function TitleLine({ icon, variant = 'h4', children }) {
  return (
    <Box sx={{ display: 'flex', alignItems: 'flex-start', columnGap: 1.5, minWidth: 0 }}>
      {icon && <Box sx={{ typography: variant, height: '1lh', display: 'flex', alignItems: 'center', flex: 'none' }}>{icon}</Box>}
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', columnGap: 1.5, rowGap: 0.75, minWidth: 0 }}>{children}</Box>
    </Box>
  );
}

// The head of a page or a pane: what it is (its title line and what stands under it) and its actions.
// The actions stand at the right while the title keeps a room of its own beside them (titleRoom, px);
// when the width runs short they go to a line of their own under it, still at the right, rather than
// squeeze the title into a narrow column. actionPt: what lowers the actions to the middle of the first line
export function HeadLine({ action, titleRoom = 360, actionPt = 0, children }) {
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'flex-start', columnGap: 2, rowGap: 1 }}>
      <Box sx={{ flex: `1 1 ${titleRoom}px`, minWidth: 0 }}>{children}</Box>
      {action && <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'flex-end', alignItems: 'center', gap: 1, ml: 'auto', pt: actionPt }}>{action}</Box>}
    </Box>
  );
}

// a page: what it is in a title and a sentence, then what it holds. kind: the icon of its resource
// before the title. Where it stands among the others is the path bar's to say, not the page's
// path: the path of the resource the page is about; one a person names gets a button renaming it
// isExample: the resource was made by the example. isFill: what it holds fills the height of the page
// under its head (a canvas), the head standing where it stands on any page
// sub: what stands under the title, before the lead (the version of a document read and what saves it)
// **Its head stays while the page scrolls** (StickyHead): the title with its marks and badge, what
// stands under it (sub) and the actions; the lead scrolls with what the page holds
export const Page = observer(function Page({ kind, status, title, badge, sub, lead, action, children, isWide = false, path, isExample = false, isFill = false }) {
  return (
    <Box sx={{ maxWidth: isWide ? 1480 : 1120, mx: 'auto', px: 4.5, pt: 2, pb: isFill ? 3 : 8, ...(isFill ? { height: '100%', boxSizing: 'border-box', display: 'flex', flexDirection: 'column' } : {}) }}>
      <StickyHead gutter={4.5} sx={{ pt: 1.5, pb: 1 }}>
        <HeadLine action={action} actionPt={0.5}>
          <TitleLine icon={kind && <ResourceIcon kind={kind} status={status} size={34} />}>
            <Typography variant="h4" component="h1">{title}</Typography>
            {isExample && <ExampleMark sx={{ fontSize: 10.5, lineHeight: '17px' }} />}
            {path && pathIsRenamable(path) && <RenameButton path={path} name={title} />}
            {badge}
          </TitleLine>
          {sub}
        </HeadLine>
      </StickyHead>
      {lead && <Typography color="text.secondary" sx={{ maxWidth: 760, fontSize: 15, flex: 'none' }}>{lead}</Typography>}
      {isFill ? <Box sx={{ flex: 1, minHeight: 420, display: 'flex', flexDirection: 'column', mt: 3 }}>{children}</Box> : children}
    </Box>
  );
});

export function Section({ title, lead, action, titleAction, children }) {
  return (
    <Box component="section" sx={{ mt: 4 }}>
      {(title || titleAction || action) && (
        <Stack direction="row" spacing={2} sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1.25 }}>
          <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
            <Typography variant="h6" component="h2">{title}</Typography>
            {titleAction}
          </Stack>
          {action && <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>{action}</Stack>}
        </Stack>
      )}
      {lead && <Typography variant="body2" color="text.secondary" sx={{ mt: title ? -0.5 : 0, mb: 1.5, maxWidth: 760 }}>{lead}</Typography>}
      {children}
    </Box>
  );
}

// a text handed to one of these pieces is drawn in the language of the app (i18n.js): a column
// title, the label of a pair, the word of a state, what a button says
export function Empty({ children }) {
  return (
    <Paper variant="outlined" sx={{ p: 2.5, textAlign: 'center', borderStyle: 'dashed', bgcolor: 'transparent' }}>
      <Typography variant="body2" color="text.secondary" component="div">{children}</Typography>
    </Paper>
  );
}

// columnList: [{ key, title, render?, isNum?, isNoWrap?, widthSample? }]; isNoWrap: a short value never broken (a time, a name).
// A cell breaks between words only, never inside one (a word longer than its column alone is broken)
// a value of a row as a cell shows it
function cellFormat(value) {
  if (value === undefined || value === null) return '';
  if (Array.isArray(value)) return value.join(', ');
  if (typeof value === 'boolean') return t(value ? 'yes' : 'no');
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

// the widths a reader gave the columns of a table, kept by the id of the table (uiState table.width.{id}:
// a table keeping its widths is listed in backend/dmt/core/ui_state_entry.yaml)
const widthRead = (tableId) => uiState.get(`table.width.${tableId}`);
const widthWrite = (tableId, width) => uiState.set(`table.width.${tableId}`, width);

const COLUMN_WIDTH_MIN = 56;
// how far from a border a press still takes it, on either side
const COLUMN_EDGE_TOLERANCE = 5;

// rows in columns. columnList: [{ key, title, render?, isNum?, isNoWrap?, widthSample? }]. The columns are as wide as what
// they hold, and a column given a widthSample (a text as wide as the widest it holds: a time, a large
// count) is never narrower than that text, so it keeps one width while its cells change (a time
// replaced by a progress, `CellFill`, and back; a count not there yet), until a reader drags a border between two headers: from then on the widths are the
// reader's (kept under tableId when one is given), and a double click on a border gives them back
// to the table. Resizing goes as in the folder view of react-comp-misc (comp_folder.md#column-width-resize-behavior):
// - only the dragged border moves: the columns at its left keep their widths, those at its right
//   too, and the last column, which fills the table, gives or takes the difference. So a border
//   goes right only as far as the last column can shrink, and the table never grows past its box.
//   A table whose columns need more than its box already (it scrolls sideways) has nothing to fill:
//   there the dragged column alone changes, and the table with it, a column never wider than the box
// - while the mouse moves, only a line shows where the border will be (the rows are not drawn
//   again); the widths change when the mouse is released. The line stops where a column would be
//   narrower than it may be, and follows the mouse again once the mouse comes back
// - the place a border is taken is the border itself, a few pixels on either side of it
export function DataTable({ columnList, rowList, rowKey, onRowClick, chosenKey, empty = 'Nothing yet.', tableId }) {
  const [width, setWidth] = useState(() => (tableId ? widthRead(tableId) : null));
  // the box scrolled sideways: its scrollbar is a SidewaysBar, in sight wherever the table is scrolled up and down
  const scrollRef = useRef(null);
  const headRef = useRef(null);
  const lineRef = useRef(null);
  const dragRef = useRef(null);
  if (!rowList || rowList.length === 0) return <Empty>{t(empty)}</Empty>;
  const widthSet = (next) => { setWidth(next); if (tableId) widthWrite(tableId, next); };
  const lineShow = (x) => {
    const line = lineRef.current;
    if (!line) return;
    if (x === null) line.style.display = 'none';
    else { line.style.left = `${x - 1}px`; line.style.display = 'block'; }
  };
  const dragStart = (event, index) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    // the widths as drawn are where the drag starts from: the border at the right of each column
    const measured = [...headRef.current.children].map((cell) => cell.getBoundingClientRect().width);
    const edgeList = measured.reduce((list, one) => [...list, (list.at(-1) ?? 0) + one], []);
    const left = index > 0 ? edgeList[index - 1] : 0;
    const lastIndex = measured.length - 1;
    const box = headRef.current.closest('.MuiTableContainer-root').clientWidth;
    const isOverflow = edgeList[lastIndex] > box + 1;
    // the last column gives what the dragged one takes, down to its least width; in a table wider
    // than its box, the column alone grows, never past the width of the box
    const max = isOverflow ? left + box : edgeList[index] + Math.max(0, measured[lastIndex] - COLUMN_WIDTH_MIN);
    dragRef.current = { index, x: event.clientX, measured, edge: edgeList[index], min: left + COLUMN_WIDTH_MIN, max, isOverflow, edgeNew: edgeList[index] };
    event.currentTarget.setPointerCapture(event.pointerId);
    lineShow(edgeList[index]);
  };
  const dragMove = (event) => {
    const drag = dragRef.current;
    if (!drag) return;
    // a press on a border that moves nowhere is not a resize: the columns stay the table's own
    if (!drag.isMoved && Math.abs(event.clientX - drag.x) < 3) return;
    drag.isMoved = true;
    drag.edgeNew = Math.min(drag.max, Math.max(drag.min, drag.edge + event.clientX - drag.x));
    lineShow(drag.edgeNew);
  };
  const dragEnd = () => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    lineShow(null);
    if (!drag.isMoved || drag.edgeNew === drag.edge) return;
    const delta = drag.edgeNew - drag.edge;
    const next = [...drag.measured];
    next[drag.index] += delta;
    if (!drag.isOverflow) next[next.length - 1] -= delta;
    // rounded down, so the widths as drawn never add up to more than the table had. The last column
    // fills the table and keeps no width, but in a table wider than its box, where it has nothing to
    // fill, it keeps the one it had
    const isLastKept = drag.isOverflow;
    widthSet(Object.fromEntries(columnList.filter((col, index) => isLastKept || index < columnList.length - 1).map((col, index) => [col.key, Math.floor(next[index])])));
  };
  // the last column has no width of its own: it fills what the others leave of the table, and the
  // table is as wide as its box, or as the others and the last need when that is more (the least
  // width of the last, or the width it kept in a table wider than its box)
  const isFixed = Boolean(width) && columnList.slice(0, -1).every((col) => width[col.key]);
  const widthOthers = isFixed ? columnList.slice(0, -1).reduce((sum, col) => sum + width[col.key], 0) : 0;
  const widthLastLeast = isFixed ? Math.max(COLUMN_WIDTH_MIN, width[columnList.at(-1).key] ?? 0) : 0;
  return (
    // the frame; in it the box scrolled sideways, and under the box its scrollbar, sticking to the bottom of
    // whatever scrolls the table up and down (a page, a dialog, a box of a fixed height): a table taller than
    // its view never has its sideways scrollbar out of sight (doc/dmt_impl_ui.md#scrolling-sideways)
    <Paper variant="outlined" sx={{ position: 'relative' }}>
      <TableContainer ref={scrollRef} sx={{ position: 'relative', ...SIDEWAYS_SCROLL_SX, borderRadius: 'inherit' }}>
        <Table sx={isFixed ? { tableLayout: 'fixed', width: '100%', minWidth: widthOthers + widthLastLeast } : undefined}>
          {isFixed && <colgroup>{columnList.map((col, index) => <col key={col.key} style={index < columnList.length - 1 ? { width: width[col.key] } : undefined} />)}</colgroup>}
          <TableHead>
            <TableRow ref={headRef}>
              {columnList.map((col, index) => (
                <TableCell key={col.key} align={col.isNum ? 'right' : 'left'} sx={{ position: 'relative' }}>
                  <Box component="span" sx={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{t(col.title)}</Box>
                  {/* the least width of the column: its sample, set as a cell sets it (digits of one width,
                      as a cell holding numbers that change shows them), unseen and of no height */}
                  {col.widthSample && !isFixed && <Box component="span" aria-hidden sx={{ display: 'block', height: 0, overflow: 'hidden', visibility: 'hidden', whiteSpace: 'nowrap', fontWeight: 400, fontVariantNumeric: 'tabular-nums' }}>{col.widthSample}</Box>}
                  {index < columnList.length - 1 && (
                    <Box role="separator" aria-orientation="vertical" title={t('Drag to resize; double click to reset')} onPointerDown={(event) => dragStart(event, index)} onPointerMove={dragMove} onPointerUp={dragEnd} onPointerCancel={dragEnd}
                      onDoubleClick={() => widthSet(null)} onClick={(event) => event.stopPropagation()}
                      sx={{ position: 'absolute', zIndex: 1, top: 0, bottom: 0, right: -COLUMN_EDGE_TOLERANCE, width: COLUMN_EDGE_TOLERANCE * 2, cursor: 'col-resize', touchAction: 'none',
                        '&::after': { content: '""', position: 'absolute', top: '25%', bottom: '25%', left: COLUMN_EDGE_TOLERANCE, width: '1px', bgcolor: 'divider' },
                        '&:hover::after': { top: 0, bottom: 0, left: COLUMN_EDGE_TOLERANCE - 1, width: '2px', bgcolor: 'primary.main' } }} />
                  )}
                </TableCell>
              ))}
            </TableRow>
          </TableHead>
          <TableBody>
            {rowList.map((row, index) => {
              const key = rowKey ? rowKey(row) : index;
              return (
                <TableRow key={key} hover={Boolean(onRowClick)} selected={chosenKey !== undefined && chosenKey === key}
                  onClick={onRowClick ? () => onRowClick(row) : undefined} sx={{ cursor: onRowClick ? 'pointer' : undefined, '&:last-child td': { border: 0 } }}>
                  {columnList.map((col) => (
                    <TableCell key={col.key} align={col.isNum ? 'right' : 'left'} sx={{ verticalAlign: 'top', fontVariantNumeric: col.isNum ? 'tabular-nums' : undefined, ...(col.isNoWrap || col.isNum ? { whiteSpace: 'nowrap' } : { overflowWrap: 'break-word', wordBreak: 'normal' }),
                      // in the widths a reader gave, a cell never draws over its neighbour: what does not fit is cut, a line not broken ends in an ellipsis
                      ...(isFixed ? { overflow: 'hidden', textOverflow: col.isNoWrap || col.isNum ? 'ellipsis' : undefined } : {}) }}>
                      {col.render ? col.render(row) : cellFormat(row[col.key])}
                    </TableCell>
                  ))}
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
        {/* where the dragged border will be: moved by hand while the mouse moves, so nothing is drawn again */}
        <Box ref={lineRef} aria-hidden sx={{ display: 'none', position: 'absolute', top: 0, bottom: 0, width: '2px', bgcolor: 'primary.main', zIndex: 2, pointerEvents: 'none' }} />
      </TableContainer>
      <SidewaysBar scrollRef={scrollRef} />
    </Paper>
  );
}

// a resource named in a text, a table, a card: its mark and its name, opening it. path: its path
// in the graph of the resources; what the graph does not know is shown as the path says
export const ResourceLink = observer(function ResourceLink({ path, size = 20 }) {
  const node = store.graph.get(path);
  const kind = node?.kind ?? path.split('/')[1];
  return (
    <ButtonBase onClick={(event) => { event.stopPropagation(); store.go(path); }} title={path}
      sx={{ display: 'inline-flex', alignItems: 'center', gap: 0.75, maxWidth: '100%', pl: 0.25, pr: 0.75, py: 0.125, borderRadius: 5, verticalAlign: 'middle', font: 'inherit', textAlign: 'left', '&:hover': { bgcolor: 'action.hover' } }}>
      <ResourceIcon kind={kind} status={node?.status} size={size} />
      <Typography component="span" noWrap sx={{ fontSize: 'inherit', minWidth: 0 }}>{node ? t(node.label) : path.split('/').pop()}</Typography>
      {node?.isExample && <ExampleMark />}
    </ButtonBase>
  );
});

// several of them, wrapping
export function ResourceLinkList({ pathList }) {
  return <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 0.5, rowGap: 0.25, my: -0.25 }}>{pathList.map((path) => <ResourceLink key={path} path={path} />)}</Box>;
}

// a card saying one thing of a resource: its title, what can be done with it at the right, then what it holds
export function PartCard({ title, action, children }) {
  return (
    <Card>
      <CardContent>
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 0.75, minHeight: 32 }}>
          <Typography variant="subtitle2" noWrap sx={{ flex: 'none', mr: 1 }}>{t(title)}</Typography>
          {action}
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

export function TwoLine({ main, sub }) {
  return (
    <Box>
      <Box>{main}</Box>
      {sub && <Typography variant="caption" color="text.secondary" component="div">{sub}</Typography>}
    </Box>
  );
}

export function KeyValue({ item }) {
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: 'max-content minmax(0, 1fr)', columnGap: 2, rowGap: 0.5, fontSize: 13 }}>
      {item.filter(Boolean).map(([key, value]) => (
        <Box key={key} sx={{ display: 'contents' }}>
          <Typography variant="body2" color="text.secondary">{t(key)}</Typography>
          <Typography variant="body2" component="div" sx={{ wordBreak: 'break-word' }}>
            {value === undefined || value === null || value === '' ? <Typography component="span" variant="inherit" color="text.disabled">–</Typography> : t(value)}
          </Typography>
        </Box>
      ))}
    </Box>
  );
}

export function Bar({ value, total, color = 'primary' }) {
  const percent = total ? Math.min(100, Math.round((100 * value) / total)) : 0;
  return <LinearProgress variant="determinate" value={percent} color={color} sx={{ minWidth: 80, flex: 1 }} />;
}

// how far something is, as wide while it goes as when it is done: the count done takes the digits of
// the total (figure spaces before it, as wide as a digit), shown with digits of one width
// (fontVariantNumeric tabular-nums), so a text holding it never grows by a digit as it counts
const FIGURE_SPACE = '\u2007';
export const countPad = (done, total) => String(done ?? 0).padStart(String(total ?? 0).length, FIGURE_SPACE);

// a size of bytes in a few characters: 820 B, 12.4 KB, 3.2 MB
export const sizeText = (size) => {
  const value = Number(size ?? 0);
  if (value >= 1024 * 1024 * 1024) return `${(value / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  return value >= 1024 ? `${(value / 1024).toFixed(1)} KB` : `${value} B`;
};

// what a cell of a DataTable shows for a while (a progress) without changing the width of its column:
// as wide as the cell whatever it holds, its texts ending in an ellipsis (Typography noWrap). The
// column keeps the width its other cells, or its widthSample, give it
export function CellFill({ children }) {
  return <Box sx={{ width: 0, minWidth: '100%' }}>{children}</Box>;
}

// The buttons of a row of a table, each in a place of its own: every row keeps every place, empty
// where it lacks that button, so a button stands at the same place down the column (all the run
// buttons in one line) and the column keeps one width whatever a row holds or comes to hold.
// slotList: [{ key, node, width? }] in order, the main action last; width in px, an icon button by
// default. A click on a button stays in it; one on an empty place goes to the row
export const ROW_ACTION_WIDTH = 30;
export function RowActions({ slotList }) {
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: slotList.map((slot) => `${slot.width ?? ROW_ACTION_WIDTH}px`).join(' '), columnGap: '2px', justifyContent: 'end', alignItems: 'center', my: -0.5 }}>
      {slotList.map((slot) => (
        <Box key={slot.key} data-slot={slot.key} onClick={slot.node ? (event) => event.stopPropagation() : undefined}
          sx={{ display: 'flex', justifyContent: 'center', minWidth: 0 }}>{slot.node || null}</Box>
      ))}
    </Box>
  );
}

// a button doing an action of the store: its busy state by key
// A button running an action. **A button that cannot be used says why** (doc/dmt_core_principle.md):
// disabledWhy, a text (or lines) shown under the pointer and to a screen reader while it is disabled. A
// disabled button takes no pointer, so the reason is held by a box around it, which takes the focus too
export const ActionButton = observer(function ActionButton({ busyKey, icon, children, isCompact = false, sx, disabledWhy, ...rest }) {
  const isBusy = Boolean(busyKey && store.busy[busyKey]);
  const button = <Button startIcon={icon} loading={isBusy} loadingPosition={icon ? 'start' : undefined}
    sx={[isCompact && { height: 24, minHeight: 24, px: 1, py: 0, fontSize: 12 }, ...(Array.isArray(sx) ? sx : [sx])]} {...rest}>{t(children)}</Button>;
  if (!rest.disabled || !disabledWhy || isBusy) return button;
  return <WhyDisabled why={disabledWhy}>{button}</WhyDisabled>;
});

// A chip of the bar of a viewport, opening a menu or a panel (the version of a scan shown, the scope a
// view is narrowed by): the look of the bar's own buttons, with words. isActive: what it chooses
// narrows or changes what is drawn, so it stands out (a filled chip); disabledWhy: greyed out, why
export function BarChip({ icon, label, title, onClick, isBusy = false, isActive = false, disabled = false, disabledWhy, maxWidth = 240 }) {
  const chip = (
    <ButtonBase title={disabled ? undefined : title} aria-label={title} aria-haspopup="true" onClick={onClick} disabled={disabled}
      sx={{ flex: 'none', height: 26, px: 0.875, gap: 0.5, borderRadius: '6px', border: 1, fontSize: 12.5, whiteSpace: 'nowrap', maxWidth,
        borderColor: isActive ? 'primary.main' : 'divider', color: isActive ? 'primary.main' : 'text.secondary', bgcolor: isActive ? 'action.selected' : 'transparent',
        '&:hover': { bgcolor: 'action.hover', color: isActive ? 'primary.main' : 'text.primary' }, '&.Mui-disabled': { opacity: 0.5 } }}>
      {isBusy ? <CircularProgress size={12} thickness={5} /> : icon}
      {/* bold while it narrows what is drawn, as wide either way */}
      <SteadyText isBold={isActive}>{label}</SteadyText>
      <ExpandMoreOutlined sx={{ fontSize: 15, ml: -0.25 }} />
    </ButtonBase>
  );
  return disabled && disabledWhy ? <WhyDisabled why={disabledWhy}>{chip}</WhyDisabled> : chip;
}

// what keeps a control from being used, under the pointer, around the control (which takes no pointer
// while it is disabled): why, a text or a list of lines
// (describeChild: the reason describes the control, its name stays its own; the box takes the focus,
// so the reason is read from the keyboard too). sx: the box's own, where it must take the control's
// place (a field as wide as its form: { display: 'flex', flexDirection: 'column' })
export function WhyDisabled({ why, children, sx }) {
  const lineList = (Array.isArray(why) ? why : [why]).filter(Boolean);
  if (!lineList.length) return children;
  return (
    <Tooltip describeChild disableInteractive placement="bottom-end" title={<Box sx={{ whiteSpace: 'pre-line' }}>{lineList.map((line, index) => <Box key={index} sx={{ '& + &': { mt: 0.5 } }}>{line}</Box>)}</Box>}>
      <Box component="span" tabIndex={0} sx={[{ display: 'inline-flex', cursor: 'not-allowed', borderRadius: 1, '&:focus-visible': { outline: 2, outlineColor: 'primary.main' } }, ...(Array.isArray(sx) ? sx : [sx])]}>
        {children}
      </Box>
    </Tooltip>
  );
}

// several actions behind one icon. isNarrow: the menu of a button standing just before it (a caret
// beside a run button, the other ways to run it), as narrow as the caret, so the two read as one.
// isLabelShown: its words beside the icon, a small button among others saying what it holds.
// disabledWhy: greyed out, why (said under the pointer instead of its label)
export const ActionMenu = observer(function ActionMenu({ label, icon, itemList, onChoose, disabled, disabledWhy, isNarrow = false, isLabelShown = false }) {
  const [anchor, setAnchor] = useState(null);
  const id = useId();
  if (!itemList.length) return null;
  return (
    <>
      {isLabelShown
        ? <ActionButton id={`${id}-button`} size="small" icon={icon} aria-haspopup="menu" aria-expanded={Boolean(anchor)} aria-controls={anchor ? `${id}-menu` : undefined}
          disabled={disabled} disabledWhy={disabledWhy} onClick={(event) => setAnchor(event.currentTarget)}>{label}</ActionButton>
        : (
          <Tooltip title={disabled && disabledWhy ? `${t(label)}: ${disabledWhy}` : t(label)} disableInteractive>
            <span><IconButton id={`${id}-button`} size="small" aria-label={t(label)} aria-haspopup="menu"
              aria-expanded={Boolean(anchor)} aria-controls={anchor ? `${id}-menu` : undefined}
              sx={isNarrow ? { width: 18, height: 30, p: 0, borderRadius: '6px', '& svg': { flex: 'none' } } : undefined}
              disabled={disabled} onClick={(event) => setAnchor(event.currentTarget)}>{icon}</IconButton></span>
          </Tooltip>
        )}
      <Menu id={`${id}-menu`} anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}
        slotProps={{ list: { 'aria-labelledby': `${id}-button` } }}>
        {/* an entry greyed out says why under its words (item.disabledWhy): a disabled entry takes no pointer, so no tooltip would */}
        {itemList.map((item) => <MenuItem key={item.id} disabled={disabled || item.disabled}
          onClick={() => { setAnchor(null); onChoose(item); }} sx={item.disabled && item.disabledWhy ? { alignItems: 'flex-start' } : undefined}>
          {item.icon && <ListItemIcon sx={item.disabled && item.disabledWhy ? { mt: 0.25 } : undefined}>{item.icon}</ListItemIcon>}
          {item.disabled && item.disabledWhy ? (
            <Box sx={{ minWidth: 0 }}>
              <Box>{t(item.label)}</Box>
              <Typography variant="caption" component="div" sx={{ maxWidth: 320, whiteSpace: 'normal' }}>{item.disabledWhy}</Typography>
            </Box>
          ) : t(item.label)}
        </MenuItem>)}
      </Menu>
    </>
  );
});

// the height of a small button, for a field standing in a row of buttons
export const COMPACT_FIELD_SX = { '& .MuiInputBase-root': { fontSize: 13 } };

// the field a list is searched in: a magnifier, the words typed, a cross taking them away
// (doc/dmt_impl_ui.md#pieces). Escape empties it first, and only then goes on to what it stands in
export function SearchField({ value, onChange, placeholder, sx, onKeyDown, inputRef, autoFocus }) {
  return (
    <TextField value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} autoFocus={autoFocus} inputRef={inputRef} sx={{ ...COMPACT_FIELD_SX, ...sx }}
      onKeyDown={(event) => { if (event.key === 'Escape' && value) { event.stopPropagation(); onChange(''); return; } onKeyDown?.(event); }}
      slotProps={{ htmlInput: { 'aria-label': placeholder },
        input: { startAdornment: <InputAdornment position="start" sx={{ mr: 0.75 }}><SearchOutlined sx={{ fontSize: 17, color: 'text.secondary' }} /></InputAdornment>,
          endAdornment: value ? <InputAdornment position="end"><IconButton size="small" edge="end" aria-label={t('Clear')} onClick={() => onChange('')} sx={{ p: 0.25 }}><CloseOutlined sx={{ fontSize: 15 }} /></IconButton></InputAdornment> : null } }} />
  );
}

// a select over a list of { value, label, disabled?, searchText? }; isCompact: no floating label, the
// height of a button (a toolbar), the label shown while nothing is chosen.
//
// **A list of many things is searched where it opens** (doc/dmt_impl_ui.md#pieces): from
// SELECT_SEARCH_FROM options up (or with isSearchable), a field stands at the top of the dropdown,
// with the keyboard at once: typing leaves the options holding every word (in their label, or in
// searchText when the label is no text), the words typed marked; Enter takes the first left, the down
// arrow goes into the list, Escape closes. The field stays while the list scrolls under it.
export function SelectField({ label, value, onChange, optionList, emptyLabel, isCompact, isSearchable, sx, slotProps, ...rest }) {
  const [isOpen, setIsOpen] = useState(false);
  const [text, setText] = useState('');
  const isSearched = isSearchable ?? optionList.length >= SELECT_SEARCH_FROM;
  const wordList = isSearched ? wordListOf(text) : [];
  const shownList = isSearched ? optionShownList(optionList, text) : optionList;
  const shownSet = new Set(shownList);
  const close = () => { setIsOpen(false); setText(''); };
  const labelOf = (chosen) => optionList.find((one) => one.value === chosen)?.label ?? chosen;
  const searchKey = (event) => {
    if (event.key === 'Enter') {
      const first = shownList.find((one) => !one.disabled);
      event.preventDefault();
      if (first) { onChange(first.value); close(); }
      return;
    }
    // the arrows leave the field for the list, Escape and Tab close as ever; anything else is typed
    if (!['ArrowDown', 'ArrowUp', 'Escape', 'Tab'].includes(event.key)) event.stopPropagation();
  };
  const menuItemList = [
    ...(isSearched ? [(
      <ListSubheader key="select-search" sx={{ px: 1, pt: 0.75, pb: 0.75, lineHeight: 'normal', bgcolor: 'background.paper', zIndex: 2 }}>
        <SearchField autoFocus value={text} onChange={setText} onKeyDown={searchKey} placeholder={t('Find by name')} sx={{ width: '100%' }} />
      </ListSubheader>
    )] : []),
    ...(emptyLabel !== undefined && !isCompact ? [<MenuItem key="select-empty" value="" sx={wordList.length ? { display: 'none' } : undefined}><em>{emptyLabel}</em></MenuItem>] : []),
    // an option the search leaves out stays in the list unseen: the one chosen is still one of the select's
    ...optionList.map((one) => (
      <MenuItem key={one.value} value={one.value} disabled={one.disabled} sx={shownSet.has(one) ? undefined : { display: 'none' }}>
        {wordList.length && typeof one.label === 'string' ? <span><Highlight text={one.label} wordList={wordList} /></span> : one.label}
      </MenuItem>
    )),
    ...(isSearched && shownList.length === 0 ? [<MenuItem key="select-none" disabled value="select-none" sx={{ fontSize: 13 }}>{t('Nothing by these words.')}</MenuItem>] : []),
  ];
  const selectProps = {
    ...(isSearched ? { open: isOpen, onOpen: () => setIsOpen(true), onClose: close, MenuProps: { autoFocus: false, slotProps: { paper: { sx: { maxHeight: 400 } }, list: { sx: { pt: 0 } } } } } : {}),
  };
  if (isCompact) {
    return (
      <TextField select value={value ?? ''} onChange={(e) => onChange(e.target.value)} sx={{ ...COMPACT_FIELD_SX, ...sx }}
        slotProps={{ ...slotProps, select: { ...selectProps, displayEmpty: true, inputProps: { 'aria-label': label },
          renderValue: (chosen) => (chosen !== '' && chosen !== undefined && chosen !== null ? labelOf(chosen) : <Typography component="span" variant="inherit" color="text.secondary" sx={{ fontSize: 13 }}>{label}</Typography>), ...slotProps?.select } }} {...rest}>
        {menuItemList}
      </TextField>
    );
  }
  return (
    // with a word for nothing chosen, that word is shown in the field, not an empty field
    <TextField select label={label} value={value ?? ''} onChange={(e) => onChange(e.target.value)} sx={sx}
      slotProps={{ ...slotProps, ...(emptyLabel !== undefined ? { inputLabel: { shrink: true, ...slotProps?.inputLabel } } : {}),
        select: { ...selectProps,
          ...(emptyLabel !== undefined ? { displayEmpty: true, renderValue: (chosen) => (chosen === '' ? <Typography component="span" variant="inherit" color="text.secondary">{emptyLabel}</Typography> : labelOf(chosen)) }
            : isSearched ? { renderValue: (chosen) => labelOf(chosen) } : {}),
          ...slotProps?.select } }} {...rest}>
      {menuItemList}
    </TextField>
  );
}

// a column of fields, the width of a form
export function FormStack({ children }) {
  return <Stack spacing={1.75} sx={{ maxWidth: 640 }}>{children}</Stack>;
}

// calls fn every ms while isActive
export function useInterval(fn, ms, isActive = true) {
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    if (!isActive) return undefined;
    const timer = setInterval(() => ref.current(), ms);
    return () => clearInterval(timer);
  }, [ms, isActive]);
}

// a time as the app shows it, always with its zone (time-text.js)
export { timeShort } from './time-text.js';
