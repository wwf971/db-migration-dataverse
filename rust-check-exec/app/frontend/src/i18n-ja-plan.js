// 日本語: the words of the plan read (view/PlanDialog.jsx, plan-read/PlanRead.jsx), by their English wording,
// merged into the dictionary of the page (i18n.js). The words of the views of the Migration check drawn there
// are that tool's own (app/frontend/src/i18n-ja*.js, joined when those views are loaded: plan-read/app-host.js).
export const JA_PLAN = {
  Document: 'ドキュメント',
  Scenes: 'シーン',
  'What runs': '実行内容',
  'How the plan is shown': '計画の表示方法',
  'The plan as a document: its parameters, its check items one after another, its mappings': '計画を文書として表示：パラメーター、順に並んだ検証項目、選択肢セットの対応',
  'The plan as its scenes, read only': '計画をシーンとして表示（読み取り専用）',
  'What the tool runs of it: its check items in their order, those left out and why, what the plan was told': 'このツールが実行する内容：実行順の検証項目、除外される検証項目とその理由、計画についての指摘',
  'Reading the plan…': '計画を読み込み中…',
  'The plan could not be read this way.': 'この表示方法では計画を読み込めませんでした。',
  'The plan could not be drawn this way.': 'この表示方法では計画を表示できませんでした。',
  'What runs still shows the plan, as the tool compiled it.': '「実行内容」では、このツールが解釈した計画を引き続き確認できます。',
  'The plan cannot run as it is: what it was told is under What runs.': 'この計画はこのままでは実行できません。指摘の内容は「実行内容」で確認できます。',
  '{count} of its check items are left out of the run: which, and why, is under What runs.': '検証項目のうち {count} 件は実行から除外されます。対象と理由は「実行内容」で確認できます。',
  'Read only': '読み取り専用',
  'Check action': '検証項目',
};
