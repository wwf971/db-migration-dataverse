import { diagramArrangeApply } from '@react-doc/package/cloud-dev-vis/comp-mdx/card-diagram/DiagramArrange.js';
import { erArrangerLanes } from '@react-doc/package/cloud-dev-vis/comp-mdx/power-platform/er-arrange/er-arranger-list.js';

// Route database lines after insertion without moving cards or replacing hand-drawn routes.
export function canvasArrangeAfterAdd(diagram, db) {
  const connectionIdList = diagram.connections.filter((line) => ['lookup', 'choice'].some((prefix) => line.id.startsWith(`${prefix}:${db}:`))).map((line) => line.id);
  return diagramArrangeApply(diagram, erArrangerLanes, { connectionIdList });
}
