// The words of what the kinds of the core hold, where another kind lists them (a plugin choosing an option set
// scan result says what each was scanned with, as the scan's own menu says it).
//
//   choiceScanLabel({ scope, columns })   what a scan of option sets was run with, in words; '' of none
const CHOICE_SCAN_LABEL = {
  'global:false': 'Global only, without table columns', 'global:true': 'Global only, with table columns',
  'all:false': 'Global and local, without table columns', 'all:true': 'Global and local, with table columns',
};
export const choiceScanLabel = (scan) => (scan ? CHOICE_SCAN_LABEL[`${scan.scope === 'all' ? 'all' : 'global'}:${Boolean(scan.columns)}`] : '');
