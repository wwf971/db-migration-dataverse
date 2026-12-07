// The plugin Table comparison in the app (doc/dmt_impl_plugin_table_compare.md#in-the-app): what
// plugins/plugin-host.jsx takes of it. Its pages: ComparePage.jsx; a result and its rows: CompareResult.jsx;
// its acts and its words: compare-act.js, compare-data.js; its Japanese: i18n-ja.js.
import { CompareView, comparePageDialogs } from './ComparePage.jsx';
import { compareResultDialogs } from './CompareResult.jsx';
import { COMPARE_KIND } from './compare-data.js';

export const tableComparePlugin = {
  id: 'table-compare',
  label: 'Table comparison',
  what: 'Compare two tables row by row: which rows are in one alone, which are the same, which differ. A comparison is kept to run again; what a run found can be kept with it and written as an Excel workbook.',
  kindBy: {
    [COMPARE_KIND.plugin]: { icon: 'arrow-right-left', tone: 'teal', one: 'Table comparison', what: 'Two tables held together row by row.' },
    [COMPARE_KIND.comparison]: { icon: 'table-properties', tone: 'teal', one: 'Table comparison', many: 'Comparisons', what: 'What is compared and how: two tables, the rows of each, how a row finds its row, the column rules.' },
    [COMPARE_KIND.result]: { icon: 'file-check', tone: 'green', one: 'Result', many: 'Results kept', what: 'What a run of a comparison found, kept with the comparison as it was.' },
  },
  View: CompareView,
  dialogs: { ...comparePageDialogs, ...compareResultDialogs },
  // a comparison and a result kept are named by a person; the lists are not
  isRenamable: (partList) => partList.length === 2 && (partList[0] === 'comparison' || partList[0] === 'result'),
};
