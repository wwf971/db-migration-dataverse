// The Japanese of the workers of a run (doc/chk_impl.md#workers): their blocks on the page of a check
// execution (view/CheckExec.jsx, blockmap/block-data.js workerBlockMap) and their settings in the forms
// of a check plan (view/CheckPlanDialog.jsx), by the English wording: a part of JA (i18n-ja.js).
//   worker ワーカー · answers 応答する · asked again 再確認 · given back 差し戻し
export const JA_WORKER = {
  // the states of a worker, what is said of one
  'not asked yet': '未確認',
  'answers, free': '応答あり・待機中',
  'at work': '作業中',
  'does not answer: asked again later': '応答なし（後で再確認）',
  Account: 'アカウント',
  'Works on': '作業中の対象',
  'Tasks done': '完了したタスク',
  'Batches given back': '差し戻したバッチ',
  'Failures in a row': '連続失敗回数',
  Asked: '確認日時',
  'Asked again': '次の再確認',
  '{action}: batch {index}': '{action}：バッチ {index}',
  '{action}: cutting its batches': '{action}：バッチに分割中',
  '{count} workers, {answering} answering': 'ワーカー {count} 件（応答あり {answering} 件）',
  // the page of an execution
  'The accounts the run works through, by database: a connection works for its database once at a time, or as many times as its parameter says; a pool with each of its connections. A batch starts once it has a worker of each database it reads.':
    '実行が使うアカウントをデータベースごとに示します。接続は通常は一度に 1 つずつ、パラメーターで指定すればその数だけ同時に動きます。プールは各接続がワーカーになります。バッチは、読み取る各データベースのワーカーを確保してから開始します。',
  'No worker of {param} answers: the run waits, and asks again at {time}.': '{param} のワーカーがどれも応答しません。実行は待機し、{time} に再確認します。',
  'Not run yet: its workers are made when a run starts.': 'まだ実行されていません。ワーカーは実行の開始時に用意されます。',
  '{size} rows per batch, at most {count} batches at once': 'バッチあたり {size} 行、同時に最大 {count} バッチ',
  'A run is going: each table is cut into batches as it is about to be checked, and a batch starts once it has a worker of each database it reads.':
    '実行中です。各テーブルは検証の直前にバッチに分割され、バッチは読み取る各データベースのワーカーを確保してから開始します。',
  'Paused: a batch failed as a whole after its attempts, or no worker of a database answered when the run started. Run goes on from where it was.':
    '一時停止中：バッチが試行回数を使い切って失敗したか、実行の開始時にデータベースのワーカーがどれも応答しませんでした。再実行すると続きから進みます。',
  // the forms of a plan
  'Batches at once, at most': '同時に実行するバッチの上限',
  'An upper bound: a batch starts once it has a worker of each database it reads, so with one connection on each side one batch goes at a time. More workers: a pool, or a connection working several times at once (a database parameter says it).':
    '上限です。バッチは読み取る各データベースのワーカーを確保してから開始するため、両側が 1 つの接続なら一度に 1 バッチずつ進みます。ワーカーを増やすには、プールを使うか、データベースのパラメーターで接続ごとの同時数を指定します。',
  'Longest wait to ask a worker again (seconds)': 'ワーカー再確認の最大待ち時間（秒）',
  'A worker that does not answer is asked again after 2 seconds, then twice as long each time it still does not, never longer than this. Its batch is checked by another worker meanwhile.':
    '応答しないワーカーは 2 秒後に再確認し、応答がないたびに待ち時間を倍にします（この値が上限）。その間、そのバッチは別のワーカーが検証します。',
  'Workers on each connection': '接続ごとのワーカー数',
  '{count} workers: {each} at once on each of its connections ({connections}). A batch reading this database starts once one of them is free.':
    'ワーカー {count} 件：{connections} 接続 × 同時 {each}。このデータベースを読むバッチは、いずれかが空いてから開始します。',
  'No connection reaches it yet: no worker.': 'まだ接続がないため、ワーカーはありません。',
  '{count} ({each} at once on each connection, {connections} in all)': '{count} 件（{connections} 接続 × 同時 {each}）',
};
