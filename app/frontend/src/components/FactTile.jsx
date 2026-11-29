// The few basic things of something, each a tile of the same size standing beside the others
// (doc/dmt_impl_ui.md#pieces): a small word saying what it is, its value, a line under it. They read
// as one group because they are alike: the same frame, the same height, the same places for the
// word, the value and the mark.
//
//   <FactTileGrid columnCount={2}>
//     <FactTile caption="Source table" icon={…} main="Member" sub="source.new_member" />
//     <FactTile caption="Rows checked" icon={…} main="every row" onClick={…} actionLabel="Change" />
//   </FactTileGrid>
//
// A tile with onClick is a button: the whole of it opens what changes its value, a pencil at its
// right says so (actionLabel: what the pencil is called, under the pointer and to a screen reader).
// tone: the color of its mark (a color of the theme, or any css color). isWide: the tile stands over
// the whole row of the grid (a thing that is of both columns: how a row of one finds its row in the other).
import Box from '@mui/material/Box';
import ButtonBase from '@mui/material/ButtonBase';
import Tooltip from '@mui/material/Tooltip';
import Typography from '@mui/material/Typography';
import EditOutlined from '@mui/icons-material/EditOutlined';

export function FactTileGrid({ columnCount = 2, children, sx }) {
  return <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: `repeat(${columnCount}, minmax(0, 1fr))` }, gap: 1, flex: 'none', ...sx }}>{children}</Box>;
}

// the value on two lines at most (the whole of it under the pointer): every tile keeps one height
const CLAMP = { display: '-webkit-box', WebkitBoxOrient: 'vertical', WebkitLineClamp: 2, overflow: 'hidden', overflowWrap: 'anywhere' };

export function FactTile({ caption, icon, tone = 'text.secondary', main, sub, title, onClick, actionLabel, isDisabled = false, isWide = false }) {
  const place = { minWidth: 0, ...(isWide ? { gridColumn: '1 / -1' } : {}) };
  const body = (
    <>
      <Box sx={{ flex: 'none', width: 30, height: 30, borderRadius: 1.25, display: 'grid', placeItems: 'center', color: tone, bgcolor: 'action.hover', '& svg': { fontSize: 18 } }}>{icon}</Box>
      <Box sx={{ flex: 1, minWidth: 0, textAlign: 'left' }}>
        <Typography component="div" color="text.secondary" sx={{ fontSize: 11.5, fontWeight: 600, letterSpacing: 0.2, lineHeight: 1.3 }}>{caption}</Typography>
        <Typography component="div" sx={{ fontSize: 13.5, fontWeight: 500, lineHeight: 1.35, ...CLAMP }}>{main}</Typography>
        {/* the line under it keeps its room when it has nothing to say */}
        <Typography component="div" color="text.secondary" noWrap sx={{ fontSize: 12, lineHeight: 1.35, minHeight: '1.35em' }}>{sub}</Typography>
      </Box>
      {onClick && <EditOutlined className="fact-tile-edit" sx={{ flex: 'none', fontSize: 17, color: 'text.disabled' }} />}
    </>
  );
  // as high as the highest tile of its row: tiles side by side read as one row
  const frame = { display: 'flex', alignItems: 'center', gap: 1.25, width: '100%', height: '100%', minHeight: 68, px: 1.25, py: 0.75, border: 1, borderColor: 'divider', borderRadius: 1.5, boxSizing: 'border-box' };
  const tile = onClick
    ? (
      <ButtonBase onClick={onClick} disabled={isDisabled} aria-label={`${caption}: ${actionLabel ?? ''}`}
        sx={{ ...frame, font: 'inherit', color: 'inherit', transition: 'border-color 120ms, background-color 120ms',
          '&:hover': { borderColor: 'primary.main', bgcolor: 'action.hover' }, '&:hover .fact-tile-edit': { color: 'primary.main' }, '&.Mui-focusVisible': { borderColor: 'primary.main', boxShadow: (theme) => `0 0 0 2px ${theme.palette.primary.main}33` } }}>
        {body}
      </ButtonBase>
    )
    : <Box sx={frame}>{body}</Box>;
  return title ? <Tooltip title={title} disableInteractive enterDelay={500} placement="bottom-start"><Box sx={place}>{tile}</Box></Tooltip> : <Box sx={place}>{tile}</Box>;
}
