// What a block map (BlockMap.jsx) computes of its blocks, pure: the side of a block, one rule for every
// map of the app (doc/dmt_impl_ui.md#block-maps). No page chooses a size: maps shown together stand in
// one BlockMapGroup and take the side of the largest of them.
//
//   blockSideOf(count)          the side of a block in px, by how many blocks a map holds: 14, 11 past 700, 8 past 2400
//   blockCountOf(sectionList)   how many blocks sections hold

export const blockSideOf = (count) => (count > 2400 ? 8 : count > 700 ? 11 : 14);

export const blockCountOf = (sectionList) => (sectionList ?? []).reduce((sum, section) => sum + section.groupList.reduce((part, group) => part + group.blockList.length, 0), 0);
