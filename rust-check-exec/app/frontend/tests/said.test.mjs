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

test('what the core refuses in the mode of a config folder is said in Japanese', () => {
  assert.equal(patternSay('the check plan is fixed by the config folder D:\\tools\\config: the tool runs the plan it names, and no other'),
    '検証計画は設定フォルダー D:\\tools\\config で固定されています。指定された計画だけを実行します');
  assert.match(patternSay('the config folder D:\\tools\\config is wrong, so nothing is run: the folder holds no config.yaml'), /^設定フォルダー D:\\tools\\config に誤りがあるため、実行できません：/);
});
