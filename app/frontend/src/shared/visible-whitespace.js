// A value as it is shown beside another (PairedTables, the lines of what differs): the white space a reader
// would not see is drawn, so "331" and "331  " read as two values. Pure; shared with the Migration check execution
// tool (@dmt-shared).
//
//   a space at either end   ␣      a tab   ⇥      a new line   ↵      a carriage return   ⏎
export function visibleWhitespace(text) {
  return String(text).replace(/\r/g, '⏎').replace(/\n/g, '↵').replace(/\t/g, '⇥').replace(/^ +| +$/g, (run) => '␣'.repeat(run.length));
}
