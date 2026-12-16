// Where the groups of PairedTables stand, and where the lines joining their rows go (PairedTables.jsx):
// pure, so it is tested alone (app/frontend/tests/paired-tables.test.mjs).
//
//   pairedLayout(groupList, { rowHeight, groupGap })   { groupList: [{ id, top, rowCount, height }], height,
//                                                        linkList: [{ id, kind, tone, from, toList, label?,
//                                                        lineWidth?, isDashed? }] }
//
// A group is as many rows high as its longer side: its rows of the left, its rows of the right, and on the
// right one row more for what stands in place of rows (rightEmpty: none there) or after them (rightMore: more
// than are shown). A link leaves the middle of the first row of the left: pair, to the first row of the right;
// fork, to every row of the right; none, nowhere (a group whose right is empty is drawn to its empty row,
// dashed: kind empty). Its y are measured from the top of the first group.

export function groupRowCount(group) {
  const right = (group.rightList ?? []).length + (group.rightEmpty && !(group.rightList ?? []).length ? 1 : 0) + (group.rightMore ? 1 : 0);
  return Math.max(1, (group.leftList ?? []).length, right);
}

export function pairedLayout(groupList, { rowHeight = 40, groupGap = 10 } = {}) {
  const out = [];
  const linkList = [];
  let top = 0;
  for (const group of groupList ?? []) {
    const rowCount = groupRowCount(group);
    const height = rowCount * rowHeight;
    out.push({ id: group.id, top, rowCount, height });
    const middle = (index) => top + index * rowHeight + rowHeight / 2;
    const rightCount = (group.rightList ?? []).length;
    const from = middle(0);
    // how its line is drawn, said by the group alone where it says it
    const look = { ...(group.lineWidth !== undefined ? { lineWidth: group.lineWidth } : {}), ...(group.isDashed ? { isDashed: true } : {}) };
    if ((group.leftList ?? []).length) {
      if (group.link === 'pair' && rightCount) linkList.push({ id: group.id, kind: 'pair', tone: group.tone, from, toList: [middle(0)], label: group.label, ...look });
      else if (group.link === 'fork' && rightCount) linkList.push({ id: group.id, kind: 'fork', tone: group.tone, from, toList: (group.rightList ?? []).map((_, index) => middle(index)), label: group.label, ...look });
      else if (!rightCount && group.rightEmpty) linkList.push({ id: group.id, kind: 'empty', tone: group.tone, from, toList: [middle(0)], label: group.label, ...look });
      else linkList.push({ id: group.id, kind: 'none', tone: group.tone, from, toList: [], label: group.label, ...look });
    }
    top += height + groupGap;
  }
  return { groupList: out, height: Math.max(0, top - groupGap), linkList };
}

// the path of a link across a gutter of width w: level from the left, a bend in the gutter, level into the
// right (right angles with a small round, as the lines of a card diagram). For a fork, one trunk and a
// branch a row of the right, all from the same bend
export function linkPathList(link, w, bendAt = 0.42, round = 6) {
  const x = Math.round(w * bendAt);
  const path = (from, to) => {
    if (Math.abs(to - from) < 0.5) return `M 0 ${from} H ${w}`;
    const down = to > from ? 1 : -1;
    const r = Math.min(round, Math.abs(to - from) / 2);
    return `M 0 ${from} H ${x - r} Q ${x} ${from} ${x} ${from + down * r} V ${to - down * r} Q ${x} ${to} ${x + r} ${to} H ${w}`;
  };
  if (link.kind === 'empty') return [path(link.from, link.toList[0])];
  return (link.toList ?? []).map((to) => path(link.from, to));
}
