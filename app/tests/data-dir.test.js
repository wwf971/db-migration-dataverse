const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const { dataDirResolve } = require('../electron/data-dir.js');

test('source, multi and portable builds in a checkout share repository data', () => {
  const root = path.resolve(__dirname, '..', '..');
  const option = { sourceRoot: root, userDataDir: path.join(os.tmpdir(), 'dmt-user'), platform: process.platform };
  const expected = path.join(root, 'data');
  assert.equal(dataDirResolve({ ...option, isPackaged: false }), expected);
  for (const target of ['win', 'win-single', path.join('mac', 'DbMigrationTool.app', 'Contents', 'MacOS')]) {
    assert.equal(dataDirResolve({ ...option, isPackaged: true, executableDir: path.join(root, 'app', 'build', target) }), expected);
  }
  const override = path.join(os.tmpdir(), 'dmt-explicit-data');
  assert.equal(dataDirResolve({ ...option, isPackaged: true, override }), override);
  assert.equal(dataDirResolve({ ...option, isPackaged: false, override }), override);
});

test('a distributed build outside a checkout keeps its standalone data location', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dmt-standalone-'));
  try {
    const option = { isPackaged: true, executableDir: path.join(root, 'multi'), userDataDir: path.join(root, 'user') };
    assert.equal(dataDirResolve({ ...option, platform: 'win32' }), path.join(root, 'data'));
    assert.equal(dataDirResolve({ ...option, platform: 'darwin' }), path.join(root, 'user', 'data'));
  } finally {
    fs.rmdirSync(root);
  }
});
