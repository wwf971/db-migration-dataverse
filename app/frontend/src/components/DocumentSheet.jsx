// A resource read as a document (doc/dmt_impl_ui.md#a-resource-read-as-a-document): general purpose. A
// sheet of paper on the page or in a dialog: a title, a line saying what it is (its version, where it
// came from), what it says first, then its sections, each numbered, as the chapters of a document; a
// part of a section numbered under it (2.3). Nothing on it is changed: a document is read. A check plan
// is drawn on it when it is read (a version of it, the plan an execution froze).
//
//   <DocumentSheet title mark meta lead stamp>
//     <DocumentSection number title lead action>
//       <DocumentPart number title sub tone badge>…</DocumentPart>
//     </DocumentSection>
//   </DocumentSheet>
//   mark    what stands before the title (a ResourceIcon); stamp: what stands at the top right of the
//           sheet, as a stamp on a page (Frozen, Version 3)
//   meta    the line under the title: what it is, said in a few words, each a part of an array
//   tone    a part's mark at its left edge: what it says of the part (warning, error, disabled)
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';

const TONE_COLOR = { warning: 'warning.main', error: 'error.main', disabled: 'text.disabled', info: 'info.main' };

export function DocumentSheet({ title, mark, meta = [], lead, stamp, children, maxWidth = 1040 }) {
  return (
    <Box sx={{ py: 1, px: { xs: 0, sm: 1 } }}>
      <Box component="article" sx={{ position: 'relative', maxWidth, mx: 'auto', bgcolor: 'background.paper', border: '1px solid', borderColor: 'divider', borderRadius: '4px',
        boxShadow: '0 1px 3px rgba(0,0,0,0.06), 0 6px 24px rgba(0,0,0,0.05)', px: { xs: 3, sm: 6 }, pt: 5, pb: 6 }}>
        {stamp && <Box sx={{ position: 'absolute', top: 20, right: 24 }}>{stamp}</Box>}
        <Box component="header" sx={{ pb: 2.5, mb: 1, borderBottom: '1px solid', borderColor: 'divider', pr: stamp ? 16 : 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, minWidth: 0 }}>
            {mark}
            <Typography component="h1" sx={{ fontSize: 26, fontWeight: 650, lineHeight: 1.3, overflowWrap: 'anywhere', minWidth: 0 }}>{title}</Typography>
          </Box>
          {meta.filter(Boolean).length > 0 && (
            <Box sx={{ mt: 1, display: 'flex', flexWrap: 'wrap', columnGap: 1, rowGap: 0.25, color: 'text.secondary', fontSize: 13, fontVariantNumeric: 'tabular-nums' }}>
              {meta.filter(Boolean).map((one, index) => (
                <Box key={index} component="span" sx={{ display: 'inline-flex', alignItems: 'center', gap: 1 }}>
                  {index > 0 && <Box component="span" aria-hidden sx={{ color: 'text.disabled' }}>·</Box>}
                  {one}
                </Box>
              ))}
            </Box>
          )}
          {lead && <Typography sx={{ mt: 1.75, fontSize: 15, lineHeight: 1.65, maxWidth: 760 }}>{lead}</Typography>}
        </Box>
        {children}
      </Box>
    </Box>
  );
}

export function DocumentSection({ number, title, lead, action, children }) {
  return (
    <Box component="section" sx={{ mt: 4 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.5, mb: lead ? 0.5 : 1.5 }}>
        {number !== undefined && <Typography component="span" sx={{ fontSize: 18, fontWeight: 650, color: 'text.secondary', fontVariantNumeric: 'tabular-nums', minWidth: 22 }}>{number}</Typography>}
        <Typography component="h2" sx={{ fontSize: 18, fontWeight: 650, flex: 1, minWidth: 0 }}>{title}</Typography>
        {action}
      </Box>
      {lead && <Typography variant="body2" color="text.secondary" sx={{ mb: 1.75, pl: number !== undefined ? 4.25 : 0, maxWidth: 760, lineHeight: 1.6 }}>{lead}</Typography>}
      <Box sx={{ pl: number !== undefined ? 4.25 : 0 }}>{children}</Box>
    </Box>
  );
}

export function DocumentPart({ number, title, sub, tone, badge, children }) {
  return (
    <Box sx={{ position: 'relative', py: 1.75, borderTop: '1px solid', borderColor: 'divider', '&:first-of-type': { borderTop: 'none', pt: 0.5 } }}>
      {tone && <Box aria-hidden sx={{ position: 'absolute', left: -14, top: 16, bottom: 14, width: 3, borderRadius: 2, bgcolor: TONE_COLOR[tone] ?? tone }} />}
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 1.25, flexWrap: 'wrap' }}>
        {number !== undefined && <Typography component="span" sx={{ fontSize: 14.5, fontWeight: 600, color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}>{number}</Typography>}
        <Typography component="h3" sx={{ fontSize: 15, fontWeight: 600, overflowWrap: 'anywhere', minWidth: 0 }}>{title}</Typography>
        {badge}
      </Box>
      {sub && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25, fontSize: 12.5 }}>{sub}</Typography>}
      {children && <Box sx={{ mt: 1.25 }}>{children}</Box>}
    </Box>
  );
}
