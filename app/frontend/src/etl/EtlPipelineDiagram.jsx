// A pipeline as a drawing (etl-diagram.js): the two columns and the operator cards between them, as
// large as it is and scrolled sideways when it is longer than its place. It is drawn while it is
// edited, so what a step editor holds is seen as what it means.
//
//   <EtlPipelineDiagram source target stepList targetStepList? isJudged? isAbandoned? />
import { useMemo } from 'react';
import Box from '@mui/material/Box';
import { DiagramStill } from '../diagram/DiagramHost.jsx';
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
    <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1.5, bgcolor: 'background.default', px: 1.5, py: 1.25, overflowX: isFit ? 'hidden' : 'auto', minHeight: 92 }}>
      <DiagramStill key={key} diagram={diagram} padding={2} isFit={isFit} />
    </Box>
  );
}
