const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const { appConfigRead, reactDocLocate } = require('../script-build/app-config.js');

// a repository at {root}/tool/main, a data folder, and react-doc checkouts made on demand
function scene(fn) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'dmt-app-config-'));
  try {
    const repositoryRoot = path.join(root, 'tool', 'main');
    const dataDir = path.join(root, 'data');
    fs.mkdirSync(repositoryRoot, { recursive: true });
    fs.mkdirSync(dataDir);
    const configWrite = (text) => fs.writeFileSync(path.join(dataDir, 'config.yaml'), text);
    const checkoutMake = (dir) => { fs.mkdirSync(path.join(dir, 'package', 'cloud-dev-vis'), { recursive: true }); return dir; };
    fn({ root, repositoryRoot, dataDir, configWrite, checkoutMake });
  } finally {
    fs.rmSync(root, { recursive: true, force: true });
  }
}

test('every declared setting has its default when the file says nothing', () => scene(({ dataDir }) => {
  assert.deepEqual(appConfigRead({ dataDir }), {
    network: { trustWindowsCertificates: false },
    reactDoc: { pathCandidateList: ['../react-doc', '../../react-doc'] },
    tutorial: { sourceList: ['http://localhost:45182', '../db-migration-doc-build'], portal: 'tutorial' },
    // the mode an executable holding both opens in (doc/dmt_impl_ui.md#modes)
    app: { modeDefault: 'main' },
  });
}));

test('react-doc is found beside the repository or beside the folder holding it, by default', () => scene(({ root, repositoryRoot, dataDir, checkoutMake }) => {
  const env = {};
  const outer = checkoutMake(path.join(root, 'react-doc'));
  assert.equal(reactDocLocate({ env, dataDir, repositoryRoot }), outer);
  // a checkout right beside the repository comes first
  const beside = checkoutMake(path.join(root, 'tool', 'react-doc'));
  assert.equal(reactDocLocate({ env, dataDir, repositoryRoot }), beside);
}));

test('configured candidates are tried in order, after DMT_REACT_DOC', () => scene(({ root, repositoryRoot, dataDir, configWrite, checkoutMake }) => {
  const absolute = checkoutMake(path.join(root, 'elsewhere', 'react-doc'));
  checkoutMake(path.join(root, 'react-doc'));
  configWrite(`reactDoc:\n  pathCandidateList:\n    - ../missing\n    - ${absolute}\n    - ../../react-doc\n`);
  assert.equal(reactDocLocate({ env: {}, dataDir, repositoryRoot }), absolute);
  const fromEnv = checkoutMake(path.join(root, 'from-env'));
  assert.equal(reactDocLocate({ env: { DMT_REACT_DOC: fromEnv }, dataDir, repositoryRoot }), fromEnv);
  // the configured list replaces the default one
  configWrite('reactDoc:\n  pathCandidateList: [../missing]\n');
  assert.throws(() => reactDocLocate({ env: {}, dataDir, repositoryRoot }), (error) => error.message.includes(path.join(root, 'tool', 'missing')) && !error.message.includes(path.join(root, 'react-doc\n')));
}));

test('a wrong file is an error, as in the backend', () => scene(({ dataDir, configWrite }) => {
  for (const [text, words] of [
    ['reactDoc:\n  pathCandidateList: ../react-doc\n', 'must be a list of folder paths'],
    ['reactDoc:\n  pathCandidateList: [""]\n', 'must be a list of folder paths'],
    ['reactDoc:\n  pathCandidates: []\n', 'unknown config key: reactDoc.pathCandidates'],
    ['network:\n  trustWindowsCertificates: "false"\n', 'must be a boolean'],
    ['other: {}\n', 'unknown config key: other'],
    ['network: [', 'invalid YAML'],
  ]) {
    configWrite(text);
    assert.throws(() => appConfigRead({ dataDir }), (error) => error.message.includes(words), text);
  }
}));
