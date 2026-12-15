// The Japanese of the plugin Migration order planning, keyed by the English text. The words of an order itself
// (levels, cycles, lookups deferred: its page, its drawing) are those of i18n-ja-scope.js.
//   migration order 移行順序 · table scan result テーブルのスキャン結果 · planned 計画
export const JA_PLUGIN_MIG_ORDER = {
  'Migration order planning': '移行順序の計画',
  'The order the tables of a database can be migrated in, told from their lookups: levels, cycles, the lookups deferred. Planned from table scan results, kept here, written as an Excel workbook.':
    'データベースのテーブルを移行できる順序を、ルックアップから求めます（レベル、循環、後回しにするルックアップ）。テーブルのスキャン結果から計画し、ここに保持して、Excel ブックとして書き出せます。',
  'The order tables can be migrated in, told from their lookups.': 'テーブルを移行できる順序を、ルックアップから求めます。',
  'Tables in the order they can be migrated in, told from their lookups.': 'ルックアップから求めた、移行できる順に並べたテーブル。',
  'In which order tables can be migrated: a table after every table its columns look up. An order is planned from table scan results, those a database of the workspace holds or one loaded from a file, of every table or of those of a table scope, and kept here. Nothing is read from a database.':
    'テーブルをどの順序で移行できるか：テーブルは、その列が参照するすべてのテーブルの後に来ます。移行順序は、ワークスペースのデータベースが保持するテーブルのスキャン結果、またはファイルから読み込んだスキャン結果から計画します（すべてのテーブル、またはテーブルスコープのテーブル）。計画した順序はここに保持されます。データベースからは何も読み取りません。',
  'Each says what it was planned from. One is written as an Excel workbook, or saved as a file to be loaded in another workspace, from its page.':
    'それぞれ、何から計画したかを示します。各順序のページから、Excel ブックとして書き出すか、別のワークスペースで読み込むためのファイルとして保存できます。',
  'Scan results loaded from files': 'ファイルから読み込んだスキャン結果',
  'A table scan result saved as a file elsewhere and loaded here, to plan from as from one a database holds. Removed whenever you like: an order planned from it stays.':
    '別の場所でファイルとして保存し、ここに読み込んだテーブルのスキャン結果です。データベースが保持するスキャン結果と同じように、計画のもとにできます。いつでも削除でき、それから計画した順序は残ります。',
  'No scan result loaded.': '読み込んだスキャン結果はありません。',
  'Each run of Plan the order, with the scan results and the scope it took and the order it gave. What it took is named, never copied: one removed since is said gone.':
    '「移行順序を計画」の各実行と、その入力（スキャン結果とスコープ）および出力（移行順序）です。入力はコピーせず名前で参照するため、その後削除されたものは「存在しません」と表示されます。',
  'The Excel workbooks written of orders: when, of which order, under which name. A workbook is for people and is never kept here: it is where you put it.':
    '移行順序から書き出した Excel ブックの記録です（日時、対象の順序、ファイル名）。ブックは人が読むためのもので、ここには保持されません。保存した場所にあります。',
  'Planned from': '計画元',
  'Planned from: table scan results': '計画元：テーブルのスキャン結果',
  '{count} planned': '{count} 件を計画済み',
  'Choose at least one table scan result.': 'テーブルのスキャン結果を 1 つ以上選択してください。',
  'Nothing is read from a database: the order is told from the lookups of the tables as they were read. A table comes after every table it looks up; tables looking each other up are a cycle, written together with some lookups deferred.':
    'データベースからは何も読み取りません。順序は、読み取った時点のテーブルのルックアップから求めます。テーブルは、参照するすべてのテーブルの後に来ます。互いに参照し合うテーブルは循環となり、一部のルックアップを後回しにしてまとめて書き込みます。',
  'No table scan result yet: run a scan of tables on the page of a database, or load one from a file.': 'テーブルのスキャン結果がまだありません。データベースのページでテーブルのスキャンを実行するか、ファイルから読み込んでください。',
  'Several scan results are joined: a table more than one read is taken as it was read last.': '複数のスキャン結果は結合されます。複数の結果に含まれるテーブルは、最後に読み取った内容を使います。',
  'Only this result goes: it is planned again at any time from what was read.': 'この結果だけが削除されます。読み取った内容から、いつでも計画し直せます。',
  'A workbook is for people: it is written where you say and never loaded again. To take the order to another workspace, save it as a file.':
    'ブックは人が読むためのものです。指定した場所に書き出され、再び読み込むことはありません。順序を別のワークスペースに持っていくには、ファイルとして保存してください。',
  'The Excel workbook was written.': 'Excel ブックを書き出しました。',
  'In which order the tables can be migrated: a table after every table its columns look up. Planned from the scan results of this database, of every table or of those of a table scope; the tables looking each other up are found as cycles, with the lookups to write in a second pass.':
    'テーブルをどの順序で移行できるか：テーブルは、その列が参照するすべてのテーブルの後に来ます。このデータベースのスキャン結果から計画します（すべてのテーブル、またはテーブルスコープのテーブル）。互いに参照し合うテーブルは循環として検出され、2 回目に書き込むルックアップが示されます。',
  'Save as a file, to load again…': 'ファイルとして保存（再読み込み用）…',
};
// texts of the backend holding a number: [pattern, the Japanese of what it found]
export const JA_PLUGIN_MIG_ORDER_PATTERN_LIST = [
  [/^(\d+) migration orders?$/, '移行順序 $1 件'],
];
