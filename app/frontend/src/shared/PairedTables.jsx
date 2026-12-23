// Two tables side by side, their rows in groups joined across a gutter: a piece of db-migration-tool's own,
// shared by the pages of this repository alone (the app, and the Migration check execution tool through its
// alias @dmt-shared; not the kit's: the user, 2026-12-16), built of the kit (SidewaysScroll). Rows of one
// table held against rows of another: a row of the left beside the row of the right it is paired with (a
// line between), beside several (a line forking to each), beside none (a place said empty); the columns of
// both in one order, so a row is read across; a cell marked in a tone where something is to be seen. What
// the rows are, which belong together and what is marked is the caller's; every word too (the rows of a check
// side by side: view/check-sides.js of the app, view/sides.js of the execution tool).
//
//   <PairedTables leftTitle rightTitle headTitle columnList groupList rowHeight? groupGap? gutterWidth?
//                 headWidth? stickyHeader? chosenId? onGroupClick? />
//   leftTitle, rightTitle   the head of each table (a node: its name, a mark)
//   headTitle               { left, right }: the head of the first column of each side, the row's own (its id)
//   columnList   [{ id, left: { title, tag?, sub? }, right: { title, tag?, sub? }, width? }]: the columns, in one
//                order on both sides (each its words of each side: a column of the left and its counterpart on
//                the right); tag: a word about the column as a whole, a small mark beside its title
//   groupList    [{ id, link: pair | fork | none, tone?, lineWidth?, isDashed?, label?, title?, leftList,
//                   rightList, rightEmpty?, rightMore? }]
//                  link        pair: the first row of the left to the first of the right; fork: to every row of
//                              the right; none: no line (a right that is empty is joined to its place, dashed)
//                  tone        the color of the line and of the label: a color of the theme (error, warning.main),
//                              muted, or a color
//                  lineWidth   how thick its line is (1.5; a group that matters more than the others, thicker);
//                              isDashed: its line dashed (what it joins is not known for sure)
//                  label       a few words on the line (in the gutter); title: said under the pointer
//                  leftList, rightList   rows: [{ id, head, headTag?, headSub?, tone?, isDim?, cellBy: { [column id]:
//                              { text, sub?, tone?, isDim?, title? } } }]   headTag: a mark beside the head
//                  rightEmpty  words standing in the place of the rows of the right, when it has none
//                  rightMore   words after the rows of the right (more than are shown)
//   rowHeight    a row's height (each row has room for its words and a smaller line under them)
//   chosenId     the group chosen, marked on both sides; onGroupClick(group) a group pressed
//   stickyHeader the tables scroll in a box of their own (both ways: its holder gives it a height, as a flex
//                column), the title and the heads of the columns of each side staying at its top
//
// Every row has one height, so the groups and the lines between them are placed by arithmetic, never
// measured (paired-tables-data.js); a text longer than its cell is cut, whole under the pointer. Wider than
// its place, it scrolls sideways (SidewaysScroll; with stickyHeader, in its own box).
import { useMemo, useState } from 'react';
import Box from '@mui/material/Box';
import Tooltip from '@mui/material/Tooltip';
import { alpha, useTheme } from '@mui/material/styles';
import { SidewaysScroll } from '@wwf971/react-comp-misc/mui/SidewaysScroll.jsx';
import { linkPathList, pairedLayout } from './paired-tables-data.js';

const TITLE_H = 34;
const COLUMN_H = 40;
const HEAD_H = TITLE_H + COLUMN_H;

// a tone as a color: a color of the theme by its name (warning, or warning.main), muted, or a color itself
function toneColor(theme, tone) {
  if (!tone) return null;
  if (tone === 'muted') return theme.palette.text.disabled;
  const [head, tail = 'main'] = String(tone).split('.');
  const found = theme.palette[head]?.[tail];
  return typeof found === 'string' ? found : tone;
}

// a cell: its words cut to its width, a smaller line under them; a tone as its ground (no edge of its own: the user, 2026-12-16)
// isHead: a cell of the row's own (its id) or a head of a column: its words a little heavier, no edge of a tone
function Cell({ cell, theme, isHead = false, weight = 400, columnScale = 1 }) {
  if (!cell) return <Box sx={{ borderRight: 1, borderColor: 'divider' }} />;
  const color = toneColor(theme, cell.tone);
  const compact = columnScale < 0.8;
  const inner = (
    <Box sx={{
      minWidth: 0, height: '100%', px: compact ? 0.5 : 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', borderRight: 1, borderColor: 'divider',
      bgcolor: color ? alpha(color, theme.palette.mode === 'dark' ? 0.22 : 0.1) : undefined,
    }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, minWidth: 0 }}>
        <Box sx={{ fontSize: columnScale < 0.75 ? 12 : 13, lineHeight: '18px', whiteSpace: 'pre', overflow: 'hidden', textOverflow: 'ellipsis', color: cell.isDim ? 'text.disabled' : 'text.primary', fontWeight: weight, minWidth: 0 }}>
          {cell.text}
        </Box>
        {cell.tag && (
          <Box component="span" sx={{
            flex: 'none', px: 0.6, py: '1px', borderRadius: 0.75, fontSize: 10.5, fontWeight: 600, lineHeight: '14px',
            color: 'info.main', bgcolor: alpha(theme.palette.info.main, theme.palette.mode === 'dark' ? 0.22 : 0.12),
            border: 1, borderColor: alpha(theme.palette.info.main, 0.35),
          }}>
            {cell.tag}
          </Box>
        )}
      </Box>
      {cell.sub && (
        <Box sx={{ fontSize: 11, lineHeight: '15px', whiteSpace: 'pre', overflow: 'hidden', textOverflow: 'ellipsis', color: color && !cell.isDim ? color : 'text.secondary' }}>{cell.sub}</Box>
      )}
    </Box>
  );
  const title = cell.title ?? (typeof cell.text === 'string' ? [cell.text, typeof cell.sub === 'string' ? cell.sub : ''].filter(Boolean).join('\n') : undefined);
  return title ? <Tooltip title={<Box sx={{ whiteSpace: 'pre-wrap' }}>{title}</Box>} enterDelay={400} disableInteractive placement="top-start">{inner}</Tooltip> : inner;
}

// one of the two tables: its title, the heads of its columns, then its rows group by group
function Side({ side, title, headTitle, columnList, groupList, layout, rowHeight, groupGap, headWidth, columnScale = 1, stickyHeader = false, theme, chosenId, hoverId, onHover, onGroupClick }) {
  const scaledHead = Math.max(48, Math.round(headWidth * columnScale));
  const colWidth = (column) => Math.max(48, Math.round((column.width ?? 160) * columnScale));
  const template = `${scaledHead}px ${columnList.map((column) => `${colWidth(column)}px`).join(' ')}`;
  const width = scaledHead + columnList.reduce((sum, column) => sum + colWidth(column), 0);
  const ground = side === 'left' ? theme.palette.info.main : theme.palette.warning.main;
  return (
    <Box sx={{ width, flex: 'none' }} aria-label={typeof title === 'string' ? title : undefined}>
      {/* the heads stay while the rows scroll under them: on a ground of their own, so their tints hide the rows */}
      <Box sx={stickyHeader ? { position: 'sticky', top: 0, zIndex: 2, bgcolor: 'background.paper' } : undefined}>
        <Box sx={{ height: TITLE_H, display: 'flex', alignItems: 'center', gap: 1, px: 1.25, fontSize: 13.5, fontWeight: 600, border: 1, borderColor: 'divider', borderBottom: 0, borderRadius: '6px 6px 0 0', bgcolor: alpha(ground, 0.1), whiteSpace: 'nowrap', overflow: 'hidden' }}>
          {title}
        </Box>
        <Box sx={{ height: COLUMN_H, display: 'grid', gridTemplateColumns: template, border: 1, borderColor: 'divider', bgcolor: 'action.hover' }}>
          <Cell cell={{ text: headTitle }} theme={theme} isHead weight={500} columnScale={columnScale} />
          {columnList.map((column) => <Cell key={column.id} cell={{ text: column[side]?.title, tag: column[side]?.tag, sub: column[side]?.sub }} theme={theme} isHead weight={500} columnScale={columnScale} />)}
        </Box>
      </Box>
      {groupList.map((group, index) => {
        const place = layout.groupList[index];
        const rowList = side === 'left' ? group.leftList ?? [] : group.rightList ?? [];
        const isChosen = chosenId === group.id;
        const isHover = hoverId === group.id;
        return (
          <Box key={group.id} onMouseEnter={() => onHover(group.id)} onMouseLeave={() => onHover(null)} onClick={onGroupClick ? () => onGroupClick(group) : undefined}
            sx={{
              mt: `${index ? groupGap : 0}px`, height: place.height, display: 'grid', gridTemplateColumns: template, gridAutoRows: `${rowHeight}px`, border: 1, borderColor: isChosen ? 'primary.main' : 'divider',
              // groups one under the other with no gap (the user, 2026-12-16): the edge between two is the one under the
              // first, a little darker than the lines between the rows of a group
              borderTop: index && groupGap ? 1 : 0, borderTopColor: isChosen ? 'primary.main' : 'divider', borderBottomColor: isChosen ? 'primary.main' : 'grey.400', bgcolor: isChosen ? 'action.selected' : isHover ? 'action.hover' : 'background.paper', cursor: onGroupClick ? 'pointer' : undefined,
            }}>
            {rowList.map((row, rowIndex) => (
              <Box key={row.id ?? rowIndex} sx={{ display: 'contents', '& > *': { borderBottom: rowIndex < place.rowCount - 1 ? 1 : 0, borderBottomColor: 'divider', opacity: row.isDim ? 0.6 : 1 } }}>
                <Cell cell={{ text: row.head, tag: row.headTag, sub: row.headSub, tone: row.tone, title: row.title }} theme={theme} isHead weight={500} columnScale={columnScale} />
                {columnList.map((column) => <Cell key={column.id} cell={row.cellBy?.[column.id]} theme={theme} columnScale={columnScale} />)}
              </Box>
            ))}
            {side === 'right' && !rowList.length && group.rightEmpty && (
              <Box sx={{ gridColumn: '1 / -1', m: '5px', border: 1, borderStyle: 'dashed', borderColor: toneColor(theme, group.tone) ?? 'divider', borderRadius: 1, display: 'flex', alignItems: 'center', px: 1.25, fontSize: 12.5, color: 'text.secondary', whiteSpace: 'nowrap', overflow: 'hidden' }}>
                {group.rightEmpty}
              </Box>
            )}
            {side === 'right' && group.rightMore && (
              <Box sx={{ gridColumn: '1 / -1', display: 'flex', alignItems: 'center', px: 1.25, fontSize: 12, color: 'text.secondary', whiteSpace: 'nowrap', overflow: 'hidden' }}>{group.rightMore}</Box>
            )}
          </Box>
        );
      })}
    </Box>
  );
}

export function PairedTables({ leftTitle, rightTitle, headTitle = {}, columnList = [], groupList = [], rowHeight = 40, groupGap = 0, gutterWidth = 120, headWidth = 140, columnScale = 1, stickyHeader = false, chosenId, onGroupClick }) {
  const theme = useTheme();
  const [hoverId, setHoverId] = useState(null);
  const layout = useMemo(() => pairedLayout(groupList, { rowHeight, groupGap }), [groupList, rowHeight, groupGap]);
  const common = { columnList, groupList, layout, rowHeight, groupGap, headWidth, columnScale, stickyHeader, theme, chosenId, hoverId, onHover: setHoverId, onGroupClick };
  const content = (
    <Box sx={{ display: 'flex', alignItems: 'flex-start', width: 'max-content', pb: 0.5 }}>
      <Side side="left" title={leftTitle} headTitle={headTitle.left} {...common} />
      <Box sx={{ width: gutterWidth, flex: 'none', position: 'relative', height: HEAD_H + layout.height }}>
        {/* between the heads that stay, the lines and their labels pass under a ground of the same height */}
        {stickyHeader && <Box sx={{ position: 'sticky', top: 0, height: HEAD_H, zIndex: 2, bgcolor: 'background.paper' }} />}
        <svg width={gutterWidth} height={layout.height} style={{ position: 'absolute', top: HEAD_H, left: 0, overflow: 'visible' }} aria-hidden="true">
          {layout.linkList.map((link) => {
            const color = toneColor(theme, link.tone) ?? theme.palette.text.secondary;
            const isLit = hoverId === link.id || chosenId === link.id;
            const width = link.lineWidth ?? 1.5;
            return linkPathList(link, gutterWidth).map((d, index) => (
              <path key={`${link.id}-${index}`} d={d} fill="none" stroke={color} strokeWidth={isLit ? width + 1 : width} strokeDasharray={link.kind === 'empty' || link.isDashed ? '5 4' : undefined} />
            ));
          })}
        </svg>
        {layout.linkList.filter((link) => link.label).map((link) => {
          const color = toneColor(theme, link.tone) ?? theme.palette.text.secondary;
          const group = groupList.find((one) => one.id === link.id);
          const chip = (
            <Box sx={{ position: 'absolute', top: HEAD_H + link.from - 10, left: 6, right: 6, display: 'flex', justifyContent: 'center', pointerEvents: group?.title ? 'auto' : 'none' }}>
              <Box sx={{ maxWidth: '100%', height: 20, px: 0.75, borderRadius: 10, border: 1, borderColor: color, bgcolor: 'background.paper', color, fontSize: 11.5, fontWeight: 600, lineHeight: '18px', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {link.label}
              </Box>
            </Box>
          );
          return group?.title ? <Tooltip key={link.id} title={group.title} disableInteractive>{chip}</Tooltip> : <Box key={link.id} sx={{ display: 'contents' }}>{chip}</Box>;
        })}
      </Box>
      <Side side="right" title={rightTitle} headTitle={headTitle.right} {...common} />
    </Box>
  );
  if (stickyHeader) {
    return <Box sx={{ flex: 1, minHeight: 0, overflow: 'auto' }}>{content}</Box>;
  }
  return <SidewaysScroll>{content}</SidewaysScroll>;
}
