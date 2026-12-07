// The Japanese of the plugin Query (doc/dmt_impl_plugin_query.md#in-the-app), keyed by the English text.
export const JA_PLUGIN_QUERY = {
  // the plugin, its kinds
  'Ask a database directly, in SQL or in FetchXML, and read its rows. Queries are kept to ask again; what one answered can be kept with it and written as an Excel workbook.':
    'SQL または FetchXML でデータベースに直接問い合わせ、行を確認します。クエリは保存して再利用でき、実行結果はクエリとともに保存して Excel ブックに出力できます。',
  'Ask a database directly, in SQL or in FetchXML, and read its rows. A query is kept to ask again; what one answered can be kept with the query as it was, to look at later and to hand on as an Excel workbook.':
    'SQL または FetchXML でデータベースに直接問い合わせ、行を確認します。クエリは保存して再利用できます。実行結果はその時点のクエリとともに保存でき、後から確認したり Excel ブックとして渡したりできます。',
  'A database asked directly, in SQL or in FetchXML.': 'SQL または FetchXML でデータベースに直接問い合わせます。',
  'A query kept, with the database it is asked of.': '保存したクエリと、その問い合わせ先データベース。',
  'What a query answered, kept with the query as it was.': 'クエリの実行結果。実行時点のクエリとともに保存されます。',
  // how a query is joined to its database in the side panel
  asks: '問い合わせ先',
  Queries: 'クエリ',
  Result: '結果',
  'Results kept': '保存した結果',
  // the lists
  'New query': '新しいクエリ',
  'No query yet. New query makes one and opens it.': 'クエリはまだありません。「新しいクエリ」で作成して開きます。',
  'Written in': '記述言語',
  'Last run': '前回の実行',
  'Run at': '実行日時',
  'What a query answered, kept with the query as it was: each stays until it is removed, whatever becomes of its query.':
    'クエリの実行結果を、実行時点のクエリとともに保存したものです。元のクエリがどうなっても、削除するまで残ります。',
  'No result kept yet. Under a query that was run, Keep this result… keeps what it answered.': '保存した結果はまだありません。クエリを実行し、「この結果を保存…」で結果を保存できます。',
  'Everything of this plugin lies in a folder of its own: its queries as files, its results with their rows.': 'このプラグインのデータはすべて専用フォルダーにあります：クエリはファイルとして、結果は行とともに保存されます。',
  // a query
  Run: '実行',
  Discard: '破棄',
  'Not saved': '未保存',
  'Nothing was changed since it was saved.': '保存後に変更はありません。',
  'Database asked': '問い合わせ先データベース',
  'Choose a database': 'データベースを選択',
  'Rows a run reads at most': '1 回の実行で読む最大行数',
  'A SELECT statement. It is written as a FetchXML query when it runs: what FetchXML cannot say is said before anything is sent.':
    'SELECT 文です。実行時に FetchXML クエリへ変換されます。FetchXML で表現できないものは送信前に指摘されます。',
  'A FetchXML query, sent as it is written.': 'FetchXML クエリです。記述したまま送信されます。',
  'The FetchXML sent…': '送信する FetchXML…',
  'The FetchXML sent': '送信する FetchXML',
  'The text is not a FetchXML query yet: see what is said under it.': 'まだ FetchXML クエリになっていません。下の指摘を確認してください。',
  'The query is empty.': 'クエリが空です。',
  'Choose the database the query is asked of.': '問い合わせ先のデータベースを選択してください。',
  'Its database is not here any more: choose another.': 'データベースが存在しません。別のデータベースを選択してください。',
  'The text cannot be run as it is: see what is said under it.': 'このままでは実行できません。下の指摘を確認してください。',
  'The database this query was asked of ({name}) is not here any more. The query is as it was: choose another database to run it.':
    'このクエリの問い合わせ先データベース（{name}）は存在しません。クエリはそのまま残っています。実行するには別のデータベースを選択してください。',
  'This tool has no database yet: import a database or a connection first (the landing page of the tool).': 'このツールにはまだデータベースがありません。先にデータベースまたは接続をインポートしてください（ツールのトップページ）。',
  'Ctrl/⌘+Enter runs what is written; Ctrl/⌘+S saves it. Run never saves.': 'Ctrl/⌘+Enter で記述内容を実行、Ctrl/⌘+S で保存します。実行しても保存はされません。',
  'Line {line}, column {column}: {text}': '{line} 行 {column} 列：{text}',
  'What it answered': '実行結果',
  'The rows of the last run. The next run replaces them, unless the result is kept.': '前回の実行で得られた行です。結果を保存しない限り、次の実行で置き換えられます。',
  'Results kept of this query': 'このクエリの保存した結果',
  'This query is not here any more.': 'このクエリは存在しません。',
  'Its file is taken away for good, with what its last run answered.': 'ファイルと前回の実行結果が完全に削除されます。',
  'Its {count} results kept stay: each holds the query as it was.': '保存した結果 {count} 件は残ります。それぞれ実行時点のクエリを保持しています。',
  'Kept as {name}': '「{name}」として保存しました',
  // a result
  'Not run yet. Run shows its rows here.': 'まだ実行していません。「実行」すると、ここに行が表示されます。',
  'This result is not here any more.': 'この結果は存在しません。',
  'It is still running: a moment.': '実行中です。少々お待ちください。',
  'It holds no row.': '行がありません。',
  'A run that failed holds nothing to keep.': '失敗した実行には保存するものがありません。',
  'Keep this result…': 'この結果を保存…',
  'Keep this result': 'この結果を保存',
  Keep: '保存',
  'Give it a name.': '名前を入力してください。',
  'It is kept with the query as it was when it ran, and its rows: looked at later, and written as Excel, whatever becomes of the query. The next run does not replace it.':
    '実行時点のクエリと行をそのまま保存します。元のクエリがどうなっても、後から確認したり Excel に出力したりできます。次の実行で置き換えられることはありません。',
  'Excel…': 'Excel…',
  'A workbook of this result: what was asked (the query as written, the FetchXML sent), then its {count} rows as the database shows them, and as it holds them.':
    'この結果の Excel ブックを作成します：実行内容（記述したクエリ、送信した FetchXML）、続いて {count} 行をデータベースの表示どおりの値と保持値で出力します。',
  'Its rows and the query it kept are taken away for good.': '行と、保持していたクエリが完全に削除されます。',
  'The query answered no row.': 'クエリの結果は 0 行でした。',
  'A click on a row shows it whole.': '行をクリックすると、その行の全体を表示します。',
  'Rows of the result': '結果の行',
  'No row on this page.': 'このページに行はありません。',
  'run {time}': '実行 {time}',
  'The database refused the query: {why}': 'データベースがクエリを拒否しました：{why}',
  'The run was cut short (the app was closed while it ran): the rows read until then are here.': '実行が中断されました（実行中にアプリが閉じられました）。それまでに読み取った行が表示されています。',
  'Stopped: the rows read until then are here.': '停止しました。それまでに読み取った行が表示されています。',
  'Row {number}': '行 {number}',
  'As the database holds it': 'データベースの保持値',
  '{rows} · {columns} · more rows follow: a run reads {max} at most': '{rows} · {columns} · 続きあり（1 回の実行で読むのは最大 {max} 行）',
  '{rows} · {columns}': '{rows} · {columns}',
  'Starting the run…': '実行を開始しています…',
  '{done} of at most {total} rows read': '最大 {total} 行のうち {done} 行を読み取り済み',
  '{done} rows read': '{done} 行を読み取り済み',
  'What the query {query} answered, kept with the query as it was then. Read only: nothing here follows the query any more.':
    'クエリ「{query}」の実行結果を、その時点のクエリとともに保存したものです。読み取り専用で、元のクエリの変更には追従しません。',
  'Its rows': '行',
  'The query as it was': '実行時点のクエリ',
  Running: '実行中',
  Interrupted: '中断',
  Stopped: '停止',
};

// texts of the backend holding a number: [pattern, its Japanese]
export const JA_PLUGIN_QUERY_PATTERN_LIST = [
  [/^(\d+) results? kept$/, '保存した結果 $1 件'],
  [/^(\d+) results?$/, '結果 $1 件'],
  [/^(\d+) rows?$/, '$1 行'],
];
