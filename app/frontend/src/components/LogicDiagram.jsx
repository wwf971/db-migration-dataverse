// A logic expression as a drawing (components/logic-expr.js logicDiagramBuild): its leaves at the left,
// one under another, a card of AND, OR or NOT joining the items of each group, and the card of what
// holding means at the right. Cards of react-doc's card diagram framework, drawn still by the diagram
// host, fitted to its place while it is not much wider, scrolled when it is.
//
//   <LogicDiagram value leafCardOf result? emptyText? />
//     value       the expression (a group at the top, or a leaf, or nothing)
//     leafCardOf  (leaf) => { title, text?, tone? }
//     result      { title, text?, tone? }: the card it ends on
import { useMemo } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { SidewaysScroll } from './SidewaysScroll.jsx';
import { t } from '../i18n.js';
import { logicDiagramBuild, logicIsEmpty } from './logic-expr.js';

const FIT_WIDTH_MAX = 1100;

export function LogicDiagram({ value, leafCardOf, result = null, emptyText = '' }) {
  // drawn again when the language changes: the words of its operators are part of what it is
  const key = JSON.stringify([value, result, t('AND')]);
  const diagram = useMemo(() => logicDiagramBuild(value, { leafCardOf, result, word: t }), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const widthNatural = diagram.nodes.reduce((right, node) => Math.max(right, node.position.x + (node.size?.width ?? 90)), 0);
  const isFit = widthNatural <= FIT_WIDTH_MAX;
  return (
    // a wide one scrolls sideways, its scrollbar in sight wherever the page around it is scrolled
    <SidewaysScroll isOff={isFit} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default' }} scrollSx={{ px: 1.5, py: 1.25, minHeight: 64 }}>
      {logicIsEmpty(value)
        ? <Typography variant="body2" color="text.secondary">{t(emptyText)}</Typography>
        : <DiagramStill key={key} diagram={diagram} padding={2} isFit={isFit} heightMax={360} />}
    </SidewaysScroll>
  );
}
