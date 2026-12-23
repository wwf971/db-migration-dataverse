// What the core says in English is said in Japanese by its form (src/i18n-ja.js JA_PATTERN_LIST): how a
// column is compared, the steps of a pipeline.
import assert from 'node:assert/strict';
import test from 'node:test';
import { patternSay } from '../src/i18n-ja.js';

test('the label of a compiled rule is said in Japanese', () => {
  assert.equal(patternSay('the same value'), '同じ値');
  assert.equal(patternSay('the same record (id and name)'), '同じ参照先（ID と主名）');
  assert.equal(patternSay('through the option set map new-structure'), '選択肢セットの対応「new-structure」');
  assert.equal(patternSay('not compared: the same value'), '比較しない：同じ値');
  assert.equal(patternSay('Trim spaces → Cut to a length (20) = Trim spaces of the target'), '前後の空白を除く → 長さで切る（20） = 移行先の値に 前後の空白を除く');
  assert.equal(patternSay('Full-width to half-width (Katakana too)'), '全角→半角（カタカナも）');
  // compared through steps by comparisons of columns
  assert.equal(patternSay('new_name (Trim spaces) contains new_unitid.new_name (Cut to a length (1))'), 'new_name (前後の空白を除く) が次を含む：new_unitid.new_name (長さで切る (1))');
  assert.equal(patternSay('a = b.c or (d = e and not (f is contained in g))'), 'a ＝ b.c または (d ＝ e かつ （f が次に含まれる：g）ではない)');
  // what has no form is left as the core said it
  assert.equal(patternSay('a sentence of no known form'), undefined);
});

test('a folder open in another window is refused in Japanese', () => {
  const refused = 'D:\\out\\run-1 is open in another window of the tool (or in a run of its command line), on this machine or another: a folder is written by one run at a time. Close it there first';
  assert.match(patternSay(refused), /^D:\\out\\run-1 は、このツールの別のウィンドウ/);
});

test('what the core says of a locked pack changed is said in Japanese', () => {
  assert.equal(patternSay('versioned-plan/p1.yaml was changed'), 'versioned-plan/p1.yaml が変更されています');
  assert.equal(patternSay('x.yaml was added'), 'x.yaml が追加されています');
  assert.equal(patternSay('resource/connection/c1.yaml was taken out'), 'resource/connection/c1.yaml が取り除かれています');
});

test('what the core refuses of the config file and of the folders is said in Japanese', () => {
  assert.equal(patternSay('the output folder is fixed by the config file D:\\tools\\config.yaml: the results are written under the folder it names, and no other'),
    '出力フォルダーは設定ファイル D:\\tools\\config.yaml で固定されています。結果は、そこで指定されたフォルダーの下にだけ書き込まれます');
  assert.equal(patternSay('the config file D:\\tools\\config.yaml is wrong, so nothing is run: connectionFolder is not said (and 1 more)'),
    '設定ファイル D:\\tools\\config.yaml に誤りがあるため、実行できません：connectionFolder is not said (and 1 more)');
  assert.equal(patternSay('the connections of the source do not reach one environment: A reaches http://a/x, B reaches http://b/y. Several connections of one side are accounts of the same database'),
    '移行元の接続が同じ環境を指していません（A：http://a/x、B：http://b/y）。同じ側に複数選ぶ接続は、同じデータベースのアカウントにしてください');
  assert.equal(patternSay('the action 2 (部屋 → 部屋) is not done: only what was run is exported'), '検証項目 2（部屋 → 部屋）はまだ完了していません。エクスポートできるのは実行済みの検証項目だけです');
  assert.equal(patternSay('the connection cannot be asked yet: its password is not given'), 'まだ接続を確認できません：パスワードが未入力です');
});
