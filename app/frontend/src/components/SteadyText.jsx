// Words whose weight follows a state (chosen, current, the one shown) and keep one width whatever it is
// (doc/dmt_impl_ui.md#words-that-turn-bold): general purpose. The words are laid over a hidden copy of
// themselves at the weight they take when bold, in one cell of a grid, so the box is always as wide as
// the bold words: going bold, or back, moves nothing beside them or after them. Narrower than that, the
// words end in an ellipsis.
//
//   <SteadyText isBold weight? sx? title?>words</SteadyText>
//
//   isBold   drawn bold now
//   weight   the weight when bold (600); not bold, the weight of what holds it
//
// A weight that follows a state is written only here: frontend/tests/principle.test.mjs fails on a
// fontWeight chosen by a condition anywhere else.
import Box from '@mui/material/Box';

const CELL = { gridArea: '1 / 1', minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };

export function SteadyText({ children, isBold = false, weight = 600, sx, title }) {
  return (
    <Box component="span" title={title} sx={{ display: 'inline-grid', gridTemplateColumns: 'minmax(0, auto)', minWidth: 0, maxWidth: '100%', ...sx }}>
      <Box component="span" sx={{ ...CELL, fontWeight: isBold ? weight : 'inherit' }}>{children}</Box>
      <Box component="span" aria-hidden="true" sx={{ ...CELL, fontWeight: weight, visibility: 'hidden', userSelect: 'none', pointerEvents: 'none' }}>{children}</Box>
    </Box>
  );
}
