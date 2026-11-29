// The layout of an icon tree (components/IconTree.jsx, doc/dmt_impl_ui.md#icon-trees): general
// purpose and without React, so it is tested without a browser. It knows nothing of what its items
// are; the caller says how an item is drawn (nodeOf) and may add to the diagram what is not of the
// tree (diagramFinish).
//
//   ◯ Root                   straight branches (isSlant false, the default)
//   ⊟──◯ A                   the fold of an item stands on its fork: where its branch leaves the
//   │  ├──◯ A1               line coming down from its parent
//   │  └──◯ A2
//   ⊞──◯ B                   folded: what it holds is not drawn, and B stands in for it
//   •──◯ C                   foldable, holding nothing: a dot, never a box (nothing to fold)
//   ⊟──🗀 Things  🔍 ＋       a slot: a box the caller fills (another tree), joined by a branch at
//        🗋 one               its anchor (the mark of its head), folded like any item
//
// itemList: [{ id, parentId, isFoldable?, isDescendantFoldable?, isCompact?, slot? }], every item in
//   the order it stands among those of its parent (parentId null: a root). Anything else an item holds
//   is the caller's and comes back with it.
//   isCompact: a row of a list (the icon node's isCompact: a smaller mark, its words on one line):
//   lower (option.compact.row), its mark's middle nearer its left (option.compact.markMiddle), and not
//   moved when shown (its mark keeps its size). What hangs under it stands as far from its mark as
//   under any other: a step is measured from the middle of the parent's mark
//   slot: { mark: { x, y, radius } }  the item is a box the caller fills, as high as the caller
//   measured it (slotHeightById), as wide as a node (rightRoom kept clear at its right too). mark: the
//   middle of its mark inside the box (put where the mark of a node would be), and how far from that
//   middle its branch stops (the mark has no ground of its own to hide the line under).
//   slot.isBranchless: no branch comes to it (what fills it has no head for one to enter: rows of a file
//   tree straight under their parent), so it has no fork and no fold either; it is placed as any slot,
//   its rows where the marks of its siblings would be, and folded with its parent.
//
// Whether an item has a fold, by priority (the first that says something decides):
//   1. its own isFoldable: true or false. Only this one acts on an item holding nothing (a leaf):
//      true there draws a dot on its fork, which says it could hold something
//   2. isDescendantFoldable of its nearest ancestor saying it: for every item under that one
//   3. isFoldable of the tree (default true)
// 2 and 3 act only on items holding something (a slot always does). A root has no fork, so no fold.
const LINE = { stroke: '#94a3b8', strokeWidth: 1.25 };

export const ICON_TREE_OPTION = {
  isSlant: false,        // a branch enters its child on a slant of 45° instead of horizontally
  isFoldable: true,      // the tree's own say on folds (3. above)
  row: 36,               // the height of a row
  rowGap: 2,
  indent: 20,            // the step of a level whose items have no fold
  foldIndent: 30,        // the step of a level where some item has a fold or a dot: the branch is seen past it
  rootGap: null,         // room under a root before what it holds; null: 20 with slants (the slant of the first
                         // child must clear the root's mark), else 0
  markMiddle: 13,        // the middle of the mark of a node, from its left
  focusShift: 3,         // the mark of the one shown is larger: its node moves left by this, so its middle stays
  rightRoom: 0,          // room kept right of every node and slot (a lane for lines the caller draws there)
  slotGap: 6,            // room under a slot
  // an item isCompact: its row, the middle of its mark (CARD_ICON_MARK_SIZE_COMPACT / 2), its shift when shown
  compact: { row: 26, markMiddle: 9, focusShift: 0 },
  lineStyle: LINE,
};

// the measures of one item: those of the tree, or of a compact row
const measureOf = (option, item) => (item?.isCompact ? { ...ICON_TREE_OPTION.compact, ...option.compact } : { row: option.row, markMiddle: option.markMiddle, focusShift: option.focusShift });

// The top left corner of the drawing of a tree, whichever item is shown: a root stands at x 0, and the
// node of the one shown moves left by focusShift (its mark is larger, its middle stays). A drawing
// starting at what is drawn farthest left would move the whole tree when the root is shown; this
// corner depends on the option alone
export const iconTreeFrameOf = (option = ICON_TREE_OPTION) => ({ x: -Math.max(0, option.focusShift ?? ICON_TREE_OPTION.focusShift), y: 0 });

// the fold of every item: 'fold', 'dot' (foldable, holding nothing) or null. Depends on the items only
export function iconTreeFoldOf(itemList, isFoldableTree = true) {
  const itemById = new Map(itemList.map((item) => [item.id, item]));
  const childCount = new Map();
  for (const item of itemList) if (item.parentId != null) childCount.set(item.parentId, (childCount.get(item.parentId) ?? 0) + 1);
  const foldById = new Map();
  for (const item of itemList) {
    const isHolding = Boolean(item.slot) || (childCount.get(item.id) ?? 0) > 0;
    let isFoldable = null;
    // a root, and a slot no branch comes to, have no fork: no fold
    if (item.parentId == null || item.slot?.isBranchless) isFoldable = false;
    else if (typeof item.isFoldable === 'boolean') isFoldable = item.isFoldable;
    else if (isHolding) {
      for (let up = itemById.get(item.parentId); up; up = itemById.get(up.parentId)) {
        if (typeof up.isDescendantFoldable === 'boolean') { isFoldable = up.isDescendantFoldable; break; }
      }
      if (isFoldable === null) isFoldable = isFoldableTree;
    }
    foldById.set(item.id, isFoldable ? (isHolding ? 'fold' : 'dot') : null);
  }
  return foldById;
}

// option: ICON_TREE_OPTION and { width, foldedIdSet, focusId, slotHeightById, anchorById }.
// Answers { rowList, slotList, branchList, foldList, shownIdOf, focusShownId, height, anchorById }:
//   rowList    [{ item, level, x, y, middle, height, focusShift, isFocus }]: the items drawn as nodes, x the
//              left of the mark, height its row (a compact one is lower), focusShift how far it moves shown
//   slotList   [{ item, level, x, y, width, height, isFolded, isFocus }]: width up to rightRoom from the right
//   branchList [{ id, from, fork, to }]: down from the middle of the parent's mark to the fork, then into
//              the middle of the child's mark (to the edge of the mark of a slot)
//   foldList   [{ id, x, y, isFolded, isDot }]: on the fork of each item that has one
//   shownIdOf(id)   the item drawn for an item: itself, or the folded item it is inside
//   anchorById      the places inside the slots a line can end at, as the tree measured them (IconTree.jsx)
export function iconTreeLayout(itemList, optionGiven = {}) {
  const option = { ...ICON_TREE_OPTION, ...optionGiven };
  const { isSlant, rowGap, indent, foldIndent, markMiddle, slotGap, rightRoom = 0, width = 0, foldedIdSet = new Set(), focusId = null, slotHeightById = {} } = option;
  const rootGap = option.rootGap ?? (isSlant ? 20 : 0);
  const foldById = iconTreeFoldOf(itemList, option.isFoldable);
  const childListById = new Map();
  const rootList = [];
  for (const item of itemList) {
    if (item.parentId == null) { rootList.push(item); continue; }
    if (!childListById.has(item.parentId)) childListById.set(item.parentId, []);
    childListById.get(item.parentId).push(item);
  }
  const isFoldedOf = (item) => foldById.get(item.id) === 'fold' && foldedIdSet.has(item.id);
  // the item drawn for each: itself, or the folded one it is inside
  const shownById = new Map();
  const shownMark = (item, shownId) => {
    shownById.set(item.id, shownId);
    for (const child of childListById.get(item.id) ?? []) shownMark(child, shownId === item.id && !isFoldedOf(item) ? child.id : shownId);
  };
  for (const root of rootList) shownMark(root, root.id);
  const shownIdOf = (id) => shownById.get(id) ?? null;
  const focusShownId = focusId == null ? null : shownIdOf(focusId);

  const rowList = [];
  const slotList = [];
  const branchList = [];
  const foldList = [];
  const placeById = new Map();
  let y = 0;
  const fork = (parentPlace, to) => {
    const xDown = parentPlace.x + parentPlace.markMiddle;
    return { x: xDown, y: isSlant ? to.y - (to.x - xDown) : to.y };
  };
  const place = (item, level, x, parentPlace) => {
    const measure = measureOf(option, item);
    let to;
    if (item.slot) {
      const mark = { x: measure.markMiddle, y: measure.row / 2, radius: 0, ...item.slot.mark };
      const left = x + measure.markMiddle - mark.x;
      const height = Math.max(0, slotHeightById[item.id] ?? 0);
      const isFolded = isFoldedOf(item);
      // as wide as a node: the lane at the right (rightRoom) is the caller's lines', never a row's
      slotList.push({ item, level, x: left, y, width: Math.max(0, width - rightRoom - left), height, isFolded, isFocus: focusShownId === item.id });
      to = { x: x + measure.markMiddle, y: y + mark.y, radius: mark.radius };
      placeById.set(item.id, { x, y, middle: to.y, markMiddle: measure.markMiddle });
      y += height + (height > 0 ? slotGap : 0);
    } else {
      const middle = y + measure.row / 2;
      rowList.push({ item, level, x, y, middle, height: measure.row, focusShift: measure.focusShift, isFocus: focusShownId === item.id });
      to = { x: x + measure.markMiddle, y: middle };
      placeById.set(item.id, { x, y, middle, markMiddle: measure.markMiddle });
      y += measure.row + rowGap;
    }
    if (parentPlace && !item.slot?.isBranchless) {
      const at = fork(parentPlace, to);
      // stopped short of the middle by the radius of the mark, along the last stretch
      const length = Math.hypot(to.x - at.x, to.y - at.y);
      const cut = to.radius && length > to.radius ? to.radius / length : 0;
      const end = { x: to.x - (to.x - at.x) * cut, y: to.y - (to.y - at.y) * cut };
      branchList.push({ id: item.id, from: { x: parentPlace.x + parentPlace.markMiddle, y: parentPlace.middle }, fork: at, to: end });
      const fold = foldById.get(item.id);
      if (fold) foldList.push({ id: item.id, ...at, isFolded: isFoldedOf(item), isDot: fold === 'dot' });
    }
    if (item.slot || isFoldedOf(item)) return;
    const childList = childListById.get(item.id) ?? [];
    if (childList.length === 0) return;
    if (level === 0) y += rootGap;
    // siblings stand under each other: one step for all, wider when one of them has a fold or a dot. The
    // step is the tree's from the middle of a mark of its own size, so under a compact mark (nearer its
    // left) the children stand as far from the line coming down as under any other
    const self = placeById.get(item.id);
    const step = (childList.some((child) => foldById.get(child.id)) ? foldIndent : indent) - markMiddle + self.markMiddle;
    for (const child of childList) place(child, level + 1, x + step, self);
  };
  for (const root of rootList) place(root, 0, 0, null);
  return { rowList, slotList, branchList, foldList, shownIdOf, focusShownId, height: Math.max(0, y - rowGap), option, anchorById: option.anchorById ?? {} };
}

// The diagram of an icon tree, for DiagramStill: a node per row (nodeOf(item, { isFocus }) answers a
// card of the framework; its place and size are the tree's), a polyline per branch.
// diagramFinish(diagram, layout), given: adds what is not of the tree (lines between nodes, say);
// layout.rowList then holds the node of each row (row.node).
export function iconTreeBuild(itemList, { nodeOf, diagramFinish, defaults, ...option } = {}) {
  const layout = iconTreeLayout(itemList, option);
  const { rightRoom, lineStyle } = layout.option;
  const xRight = Math.max(0, (option.width ?? 0) - rightRoom);
  const nodes = layout.rowList.map((row) => {
    const shift = row.isFocus ? row.focusShift : 0;
    const node = { ...nodeOf(row.item, { isFocus: row.isFocus }), id: row.item.id, position: { x: row.x - shift, y: row.y }, size: { width: Math.max(0, xRight - row.x + shift), height: row.height } };
    row.node = node;
    return node;
  });
  // a branch ends at the middle of the mark, under it, whoever is shown: its larger mark changes no line
  const connections = layout.branchList.map((branch) => ({ id: `branch:${branch.id}`, source: { position: branch.from }, target: { position: branch.to }, style: lineStyle,
    renderer: { type: 'polyline' }, route: { waypoints: [branch.fork] }, markerEnd: 'none' }));
  const diagram = { ...(defaults ? { defaults } : {}), nodes, connections };
  diagramFinish?.(diagram, layout);
  return { diagram, layout };
}
