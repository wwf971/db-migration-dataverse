// The Japanese of the plugin Option set listing, keyed by the English text. The words of the workbook form it
// kept from before (its rows, its columns, the Yes/No sets) are in i18n-ja.js.
//   option set 選択肢セット · option set scan result 選択肢セットのスキャン結果 · workbook ブック
export const JA_PLUGIN_OPTION_SET = {
  'Option set listing': '選択肢セットの一覧',
  'Option set scan result': '選択肢セットのスキャン結果',
  'The option sets a scan read of a database, listed for a person to read, filter and hand on: written as an Excel workbook.': 'スキャンで読み取ったデータベースの選択肢セットを、人が読み、絞り込み、渡せる一覧にして、Excel ブックとして書き出します。',
  'The option sets a scan read, listed for people.': 'スキャンで読み取った選択肢セットの、人が読むための一覧。',
  'The Excel workbooks written: when, of which scan result, under which name. A workbook is for people and is never kept here: it is where you put it.':
    '書き出した Excel ブックの記録です（日時、対象のスキャン結果、ファイル名）。ブックは人が読むためのもので、ここには保持されません。保存した場所にあります。',
  'The option sets a scan read, a row each: its names, global or local, its values with their labels, the columns using it. Nothing is read from a database: to read the option sets again, scan them on the page of the database.':
    'スキャンで読み取った選択肢セットを 1 セット 1 行で書き出します（名前、グローバルかローカルか、値とラベル、使用している列）。データベースからは何も読み取りません。選択肢セットを読み直すには、データベースのページでスキャンしてください。',
  'Choose an option set scan result first.': '先に選択肢セットのスキャン結果を選択してください。',
  'This scan result cannot fill “Used in”: choose another, or leave the column out.': 'このスキャン結果では「使用箇所」を出力できません。別のものを選ぶか、その列を外してください。',
  'What a scan of option sets read: of a database of the workspace, or loaded from a file. Each version of it is a choice, with what it was scanned with.':
    '選択肢セットのスキャンで読み取った内容です。ワークスペースのデータベースのもの、またはファイルから読み込んだものを選べます。各バージョンを、スキャン時の条件とともに個別に選べます。',
  'This scan result was read without table columns, so it cannot fill “Used in”. Choose one read with table columns, scan the option sets again with their columns, or leave out “Used in”.':
    'このスキャン結果はテーブルの列なしで読み取ったため、「使用箇所」を出力できません。テーブルの列ありで読み取ったものを選ぶか、列ありで選択肢セットをスキャンし直すか、「使用箇所」を外してください。',
  '“Used in” needs a scan result read with table columns.': '「使用箇所」には、テーブルの列ありで読み取ったスキャン結果が必要です。',
  'Every option set of the scan result': 'スキャン結果のすべての選択肢セット',
  'The option sets a scan read of a database, listed for a person to read, filter and hand on: an Excel workbook, a row a set. It is written of an option set scan result a database of the workspace holds, or of one loaded here from a file or copied here. Nothing is read from a database.':
    'スキャンで読み取ったデータベースの選択肢セットを、人が読み、絞り込み、渡せる一覧にします（Excel ブック、1 セット 1 行）。ワークスペースのデータベースが保持する選択肢セットのスキャン結果、ファイルから読み込んだもの、またはここにコピーしたものから書き出します。データベースからは何も読み取りません。',
  'What a workbook is written of: those the databases of the workspace hold, used where they are, and those loaded here from a file or copied here, which stay when the original is removed. A workbook is written of one from its menu.':
    'ブックの書き出しのもとです。ワークスペースのデータベースが保持するものはその場所のまま使い、ファイルから読み込んだものやここにコピーしたものは、元が削除されても残ります。メニューから、それをもとにブックを書き出せます。',
};
