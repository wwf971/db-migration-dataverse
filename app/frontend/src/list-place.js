// Where a thing dragged in a list now stands, for a backend keeping the order as ranks
// (doc/dmt_core.md#the-order-of-a-list): the list shown is told the row moved and where it went
// (ReorderTable, ItemGallery: onReorder(next, { row | item, from, to })), the backend the neighbour
// it was put beside. Pure: no React, no store.

// the neighbour of next[to] among its own siblings (isSibling: of its data folder, its group, its type):
// { before: id } of the one right after it, else { after: id } of the one right before it; null when
// neither neighbour is a sibling (dropped among other things: nothing moves)
export function besideOf(next, to, isSibling = () => true, idOf = (one) => one.id) {
  const after = next[to + 1];
  if (after !== undefined && isSibling(after)) return { before: idOf(after) };
  const before = next[to - 1];
  if (before !== undefined && isSibling(before)) return { after: idOf(before) };
  return null;
}

// a list with the thing of id put right before or right after another ({ before } | { after }), the rest
// as it was: the list kept in full (examples hidden from the list shown included) shown at once in the
// order the backend will answer
export function listPlace(list, id, beside, idOf = (one) => one.id) {
  const moved = list.find((one) => idOf(one) === id);
  const near = beside?.before ?? beside?.after;
  if (!moved || near === undefined || near === id) return list;
  const rest = list.filter((one) => one !== moved);
  const at = rest.findIndex((one) => idOf(one) === near);
  if (at < 0) return list;
  const index = beside.before !== undefined ? at : at + 1;
  return [...rest.slice(0, index), moved, ...rest.slice(index)];
}

// A row of a tree read top to bottom as a flat list (the queries of a conversion, the T-SQL texts: each
// { id, group }, the groups opened where they stand) dropped at next[to]: its place in the tree, among
// its own siblings ({ parent, before | after }: keys kind:{id}, group:{id}). A row in a group stays in it:
// beside another of its group. A row in no group stands among the groups too: dropped at the edge of a
// group's rows, it goes right before or right after that group. null: dropped among the rows of another
// group (put into another group in the tree instead)
export function treeBesideOf(next, to, kind) {
  const row = next[to];
  const group = row.group ?? null;
  const groupOf = (one) => (one ? one.group ?? null : undefined);
  const keyOf = (one) => `${kind}:${one.id}`;
  const parent = group ? `group:${group}` : null;
  const after = next[to + 1];
  const before = next[to - 1];
  if (after && groupOf(after) === group) return { parent, before: keyOf(after) };
  if (before && groupOf(before) === group) return { parent, after: keyOf(before) };
  if (!group) {
    if (after && groupOf(before) !== groupOf(after)) return { parent, before: `group:${groupOf(after)}` };
    if (before && groupOf(after) !== groupOf(before)) return { parent, after: `group:${groupOf(before)}` };
  }
  return null;
}
