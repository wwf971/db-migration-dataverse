// A pipeline as a drawing (etl-diagram.js): the two columns and the operator cards between them, as
// large as it is and scrolled sideways when it is longer than its place. It is drawn while it is
// edited, so what a step editor holds is seen as what it means.
//
//   <EtlPipelineDiagram source target stepList targetStepList? isJudged? isAbandoned? />
import { useMemo } from 'react';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
import { SidewaysScroll } from '@wwf971/react-comp-misc/mui/SidewaysScroll.jsx';
import { language, t } from '../i18n.js';
import { etlPipelineDiagramBuild } from './etl-diagram.js';

// the widest pipeline still drawn whole: beyond it the cards would be too small to read
const FIT_WIDTH_MAX = 1300;

export function EtlPipelineDiagram({ source, target, stepList, targetStepList, isJudged = false, isAbandoned = false, abandonLabel, judgeLabel }) {
  const key = JSON.stringify([source, target, stepList, targetStepList, isJudged, isAbandoned, abandonLabel, judgeLabel, language.code]);
  const diagram = useMemo(() => etlPipelineDiagramBuild({ source, target, stepList, targetStepList, isJudged, isAbandoned, abandonLabel, judgeLabel, word: t }), [key]); // eslint-disable-line react-hooks/exhaustive-deps
  // a pipeline of a few steps is drawn in its place, scaled down when it is a little wider; a long one keeps its size and is scrolled
  const widthNatural = diagram.nodes.reduce((right, node) => Math.max(right, node.position.x + node.size.width), 0);
  const isFit = widthNatural <= FIT_WIDTH_MAX;
  return (
    // a long one scrolls sideways, its scrollbar in sight wherever the page around it is scrolled
    <SidewaysScroll isOff={isFit} sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default' }} scrollSx={{ px: 1.5, py: 1.25, minHeight: 92 }}>
      <DiagramStill key={key} diagram={diagram} padding={2} isFit={isFit} />
    </SidewaysScroll>
  );
}
