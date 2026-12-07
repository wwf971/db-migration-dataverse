// The plugin Query in the app (doc/dmt_impl_plugin_query.md#in-the-app): what plugins/plugin-host.jsx takes
// of it. Its pages: QueryPage.jsx; a result and its rows: QueryResult.jsx; its acts and its words:
// query-act.js, query-data.js; its Japanese: i18n-ja.js.
import { queryPageDialogs, QueryView } from './QueryPage.jsx';
import { queryResultDialogs } from './QueryResult.jsx';
import { QUERY_KIND } from './query-data.js';

export const queryPlugin = {
  id: 'query',
  label: 'Query',
  what: 'Ask a database directly, in SQL or in FetchXML, and read its rows. Queries are kept to ask again; what one answered can be kept with it and written as an Excel workbook.',
  kindBy: {
    [QUERY_KIND.plugin]: { icon: 'search', tone: 'blue', one: 'Query', what: 'A database asked directly, in SQL or in FetchXML.' },
    [QUERY_KIND.query]: { icon: 'file', tone: 'blue', one: 'Query', many: 'Queries', what: 'A query kept, with the database it is asked of.' },
    [QUERY_KIND.result]: { icon: 'table', tone: 'green', one: 'Result', many: 'Results kept', what: 'What a query answered, kept with the query as it was.' },
  },
  View: QueryView,
  dialogs: { ...queryPageDialogs, ...queryResultDialogs },
  // a query and a result kept are named by a person; the lists are not
  isRenamable: (partList) => partList.length === 2 && (partList[0] === 'query' || partList[0] === 'result'),
};
