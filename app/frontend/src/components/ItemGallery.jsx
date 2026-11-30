// Many things of one kind, shown as icons or as a list (doc/dmt_impl_ui.md#icons-or-a-list): general
// purpose, as a file manager shows the files of a folder. The page says which, with the switch of
// viewModeListOf at its top right (PageModeSwitch), and remembers it (an entry of the remembered shape).
//
//   <ItemGallery mode itemList itemKey onOpen tileOf columnList tableId empty look />
//   mode        icon | list
//   tileOf      (item) => { title, isExample?, isExternal?, mark?, badge?, lineList?, foot? }: what its icon says. mark:
//               what stands at its top left (a ResourceIcon); badge: beside the title (a state); lineList:
//               a few lines of what it holds, dimmed; foot: at its bottom (when, who)
//   look        document: each icon a sheet of paper with a folded corner (a thing that is a document: a
//               check plan); card: a plain card
//   columnList, tableId   the list: a DataTable of these columns
// A click on an icon or a row opens the item; an icon is a button (Enter, Space).
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import GridViewOutlined from '@mui/icons-material/GridViewOutlined';
import ViewListOutlined from '@mui/icons-material/ViewListOutlined';
import { DataTable, Empty, ExampleMark, ExternalMark } from './index.jsx';
import { t } from '../i18n.js';

// the two ways of showing many things, for PageModeSwitch
export const viewModeListOf = (iconTip = 'Each as an icon', listTip = 'One a row, in columns') => [
  { value: 'icon', label: 'Icons', icon: GridViewOutlined, tip: iconTip },
  { value: 'list', label: 'List', icon: ViewListOutlined, tip: listTip },
];

const TILE_WIDTH = 228;
// the folded corner of a sheet
const FOLD = 22;

function Tile({ item, tile, look, onOpen }) {
  const isDocument = look === 'document';
  const open = () => onOpen?.(item);
  // the button: its shadow and its focus ring outside the sheet, which is cut at its corner
  return (
    <Box role="button" tabIndex={0} aria-label={tile.title} onClick={open}
      onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); open(); } }}
      sx={{
        display: 'flex', minWidth: 0, cursor: 'pointer', outline: 'none', borderRadius: '4px',
        filter: isDocument ? 'drop-shadow(0 1px 2px rgba(0,0,0,0.08))' : 'none', transition: 'filter 120ms',
        '&:hover': { filter: 'drop-shadow(0 3px 8px rgba(0,0,0,0.16))' },
        '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 3 },
        '&:hover .item-gallery-sheet, &:focus-visible .item-gallery-sheet': { borderColor: 'primary.main' },
      }}>
      <Box className="item-gallery-sheet" sx={{
        position: 'relative', flex: 1, display: 'flex', flexDirection: 'column', gap: 0.75, minWidth: 0, minHeight: isDocument ? 230 : 150, p: 2, pt: 1.75,
        bgcolor: 'background.paper', border: '1px solid', borderColor: 'divider', borderRadius: isDocument ? '4px' : 2, transition: 'border-color 120ms',
        ...(isDocument ? { clipPath: `polygon(0 0, calc(100% - ${FOLD}px) 0, 100% ${FOLD}px, 100% 100%, 0 100%)` } : {}),
      }}>
        {/* the corner folded over, as a sheet's */}
        {isDocument && (
          <Box aria-hidden sx={{ position: 'absolute', top: -1, right: -1, width: FOLD + 1, height: FOLD + 1, bgcolor: 'action.selected', borderLeft: '1px solid', borderBottom: '1px solid',
            borderColor: 'divider', borderBottomLeftRadius: '3px' }} />
        )}
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, minHeight: 28, pr: isDocument ? `${FOLD - 4}px` : 0 }}>
          {tile.mark}
          <Box sx={{ flex: 1 }} />
          {tile.badge}
        </Box>
        <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 0.75, flexWrap: 'wrap', minWidth: 0 }}>
          <Typography component="div" sx={{ fontSize: 15, fontWeight: 600, lineHeight: 1.35, overflowWrap: 'anywhere', minWidth: 0 }}>{tile.title}</Typography>
          {tile.isExample && <ExampleMark />}
          {/* opened as External: the tile says so, or the item does (its data folder: isExternal) */}
          {(tile.isExternal ?? item.isExternal) && <ExternalMark title={tile.externalTitle} />}
        </Box>
        {/* what it holds, as the lines of a page */}
        {isDocument && <Box aria-hidden sx={{ display: 'flex', flexDirection: 'column', gap: 0.5, my: 0.25 }}>
          {[100, 86, 64].map((width) => <Box key={width} sx={{ height: 3, width: `${width}%`, borderRadius: 2, bgcolor: 'action.selected' }} />)}
        </Box>}
        {(tile.lineList ?? []).filter(Boolean).map((line, index) => (
          <Typography key={index} component="div" variant="body2" color="text.secondary" sx={{ fontSize: 12.5, lineHeight: 1.45, overflowWrap: 'anywhere', fontVariantNumeric: 'tabular-nums' }}>{line}</Typography>
        ))}
        <Box sx={{ flex: 1 }} />
        {tile.foot && <Typography component="div" variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>{tile.foot}</Typography>}
      </Box>
    </Box>
  );
}

export function ItemGallery({ mode = 'icon', itemList, itemKey, onOpen, tileOf, columnList, tableId, empty = 'Nothing yet.', look = 'card' }) {
  if (mode === 'list') return <DataTable tableId={tableId} rowList={itemList} rowKey={itemKey} onRowClick={onOpen} empty={empty} columnList={columnList} />;
  if (!itemList?.length) return <Empty>{t(empty)}</Empty>;
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: `repeat(auto-fill, minmax(${TILE_WIDTH}px, 1fr))`, gap: 2, py: 0.5 }}>
      {itemList.map((item) => <Tile key={itemKey(item)} item={item} tile={tileOf(item)} look={look} onOpen={onOpen} />)}
    </Box>
  );
}
