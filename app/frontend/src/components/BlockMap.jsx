// A block map (doc/dmt_impl_ui.md#block-maps): many small things of one kind, each a block whose
// look says its state, read at a glance as a disk scan is: where the work is, what is done, what
// failed. It knows nothing of what a block stands for; whoever uses it says the states there are
// and hands it the blocks.
//
//   <BlockMap stateList sectionList onBlockClick? />
//   <BlockMapGroup sectionListList> … maps … </BlockMapGroup>
//
//   stateList     [{ id, label, tone, look }]: the states a block may be in, in the order of the legend
//                   tone   slate | blue | green | teal | amber | red | violet
//                   look   outline (not there yet) | soft (there, quiet) | fill | stripe (partly)
//                          | pulse (at work now)
//   sectionList   [{ id, label?, groupList: [{ id, label, note?, blockList }] }]: groups of blocks,
//                 under a heading where there are several sections
//   a block       { id, state, title?, fieldList?: [{ label, value }] }: what is said of it when the
//                 pointer is on it
//   onBlockClick  (block, group): a block that can be opened shows a pointer
//
// **A block has one size wherever it is drawn**, never chosen by whoever draws a map: the side follows
// how many blocks there are (blockSideOf of block-map-data.js: 14 px, 11 past 700, 8 past 2400), so every map of the app
// looks alike. Maps shown together (the workers and the batches of an execution) stand in a
// BlockMapGroup, given the sections of each: they take one side, that of the largest of them, so their
// blocks stay the same size however many each holds.
//
// One listener and one tooltip serve every block, so a map of thousands stays light.
import { createContext, useContext, useMemo, useRef, useState } from 'react';
import Box from '@mui/material/Box';
import Popper from '@mui/material/Popper';
import Stack from '@mui/material/Stack';
import Typography from '@mui/material/Typography';
import { t } from '../i18n.js';
import { blockCountOf, blockSideOf } from './block-map-data.js';

const TONE = { slate: '#64748b', blue: '#2563eb', green: '#16a34a', teal: '#0d9488', amber: '#d97706', red: '#dc2626', violet: '#7c3aed' };

const lookStyle = (tone, look) => {
  const color = TONE[tone] ?? TONE.slate;
  if (look === 'outline') return { border: `1px solid color-mix(in srgb, ${color} 38%, transparent)`, background: 'transparent' };
  if (look === 'soft') return { border: `1px solid color-mix(in srgb, ${color} 45%, transparent)`, background: `color-mix(in srgb, ${color} 20%, transparent)` };
  if (look === 'stripe') return { border: `1px solid ${color}`, background: `repeating-linear-gradient(135deg, ${color} 0 2.5px, color-mix(in srgb, ${color} 22%, transparent) 2.5px 5px)` };
  if (look === 'pulse') return { border: `1px solid ${color}`, background: color, animation: 'dmt-block-pulse 1.1s ease-in-out infinite' };
  return { border: `1px solid ${color}`, background: color };
};

const BlockSideContext = createContext(null);

// maps shown together, one side for all: sectionListList, the sections of each map of the group
export function BlockMapGroup({ sectionListList, children }) {
  const side = blockSideOf(Math.max(0, ...(sectionListList ?? []).map(blockCountOf)));
  return <BlockSideContext.Provider value={side}>{children}</BlockSideContext.Provider>;
}

export function BlockMap({ stateList, sectionList, onBlockClick }) {
  const groupSide = useContext(BlockSideContext);
  const [hover, setHover] = useState(null);
  const rootRef = useRef(null);
  const blockByKey = useMemo(() => {
    const map = new Map();
    for (const section of sectionList) for (const group of section.groupList) for (const block of group.blockList) map.set(`${group.id}\t${block.id}`, { block, group });
    return map;
  }, [sectionList]);
  const countByState = useMemo(() => {
    const count = {};
    for (const { block } of blockByKey.values()) count[block.state] = (count[block.state] ?? 0) + 1;
    return count;
  }, [blockByKey]);
  const side = groupSide ?? blockSideOf(blockByKey.size);
  const stateSx = useMemo(() => Object.fromEntries(stateList.map((state) => [`& [data-state="${state.id}"]`, lookStyle(state.tone, state.look)])), [stateList]);
  const found = (event) => {
    const element = event.target.closest?.('[data-block]');
    return element ? { element, ...blockByKey.get(element.dataset.block) } : null;
  };
  const stateOf = (id) => stateList.find((state) => state.id === id);
  return (
    <Box ref={rootRef}
      onMouseOver={(event) => { const hit = found(event); setHover(hit?.block ? hit : null); }}
      onMouseLeave={() => setHover(null)}
      onClick={onBlockClick ? (event) => { const hit = found(event); if (hit?.block) onBlockClick(hit.block, hit.group); } : undefined}
      sx={{ '@keyframes dmt-block-pulse': { '0%, 100%': { opacity: 1 }, '50%': { opacity: 0.35 } }, '@media (prefers-reduced-motion: reduce)': { '& [data-block]': { animation: 'none !important' } },
        '& [data-block]': { width: side, height: side, borderRadius: side > 9 ? '3px' : '2px', boxSizing: 'border-box', flex: 'none', cursor: onBlockClick ? 'pointer' : 'default' },
        '& [data-block]:hover': { outline: '2px solid', outlineColor: 'text.primary', outlineOffset: 1 }, ...stateSx }}>
      <Stack direction="row" sx={{ flexWrap: 'wrap', columnGap: 2, rowGap: 0.5, mb: 1.5 }}>
        {stateList.filter((state) => countByState[state.id]).map((state) => (
          <Stack key={state.id} direction="row" spacing={0.75} sx={{ alignItems: 'center' }}>
            <Box data-block="" data-state={state.id} sx={{ width: '12px !important', height: '12px !important', cursor: 'default !important', outline: 'none !important' }} />
            <Typography variant="caption" color="text.secondary">{t(state.label)}</Typography>
            <Typography variant="caption" sx={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{countByState[state.id]}</Typography>
          </Stack>
        ))}
      </Stack>
      <Stack spacing={1.75}>
        {sectionList.map((section) => (
          <Box key={section.id}>
            {section.label && sectionList.length > 1 && <Typography variant="caption" color="text.secondary" component="div" sx={{ fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.04em', mb: 0.5 }}>{t(section.label)}</Typography>}
            <Box sx={{ display: 'grid', gridTemplateColumns: 'minmax(120px, 260px) minmax(0, 1fr)', columnGap: 2, rowGap: 0.6, alignItems: 'start' }}>
              {section.groupList.map((group) => (
                <Box key={group.id} sx={{ display: 'contents' }}>
                  <Box sx={{ minWidth: 0, lineHeight: `${Math.max(side, 16)}px` }}>
                    <Typography noWrap title={group.label} sx={{ fontSize: 12.5, lineHeight: 'inherit' }}>{group.label}</Typography>
                    {group.note && <Typography noWrap variant="caption" color="text.secondary" component="div" sx={{ lineHeight: 1.3 }}>{group.note}</Typography>}
                  </Box>
                  <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: side > 9 ? '3px' : '2px', alignContent: 'flex-start', minHeight: side, pt: `${Math.max(0, (16 - side) / 2)}px` }}>
                    {group.blockList.map((block) => <div key={block.id} data-block={`${group.id}\t${block.id}`} data-state={block.state} />)}
                    {group.blockList.length === 0 && <Typography variant="caption" color="text.disabled" sx={{ lineHeight: `${side}px` }}>{t(group.emptyText ?? 'not started')}</Typography>}
                  </Box>
                </Box>
              ))}
            </Box>
          </Box>
        ))}
      </Stack>
      <Popper open={Boolean(hover)} anchorEl={hover?.element} placement="top" sx={{ zIndex: 1400, pointerEvents: 'none' }} modifiers={[{ name: 'offset', options: { offset: [0, 8] } }]}>
        {hover && (
          <Box sx={{ px: 1.25, py: 0.9, borderRadius: 1.5, border: 1, borderColor: 'divider', bgcolor: 'background.paper', boxShadow: '0 6px 20px rgba(0, 0, 0, 0.14)', maxWidth: 360 }}>
            <Stack direction="row" spacing={0.75} sx={{ alignItems: 'center', mb: hover.block.fieldList?.length ? 0.5 : 0 }}>
              <Box data-block="" data-state={hover.block.state} sx={{ width: '10px !important', height: '10px !important', ...lookStyle(stateOf(hover.block.state)?.tone, stateOf(hover.block.state)?.look), animation: 'none' }} />
              <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{hover.block.title ?? hover.block.id}</Typography>
              <Typography variant="caption" color="text.secondary">{t(stateOf(hover.block.state)?.label ?? hover.block.state)}</Typography>
            </Stack>
            {(hover.block.fieldList ?? []).filter((one) => one.value !== undefined && one.value !== null && one.value !== '').map((one) => (
              <Stack key={one.label} direction="row" spacing={1.5} sx={{ justifyContent: 'space-between' }}>
                <Typography variant="caption" color="text.secondary">{t(one.label)}</Typography>
                <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums', wordBreak: 'break-word', textAlign: 'right' }}>{String(one.value)}</Typography>
              </Stack>
            ))}
          </Box>
        )}
      </Popper>
    </Box>
  );
}
