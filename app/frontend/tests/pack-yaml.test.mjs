import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { createServer } from 'vite';

// An export written as YAML files of their own instead of a pack (doc/dmt_impl_pack.md#yaml-files-instead-of-a-pack):
// what every tool's panel is given for it (file/pack-act.js YAML_PLAIN, through file/PackDialog.jsx), the names the
// files get, and the Japanese of its words and of what the backend refuses (dmt/pack/pack_yaml.py)
let server, act, i18n, plainFileList;
before(async () => {
  // a browser: no window of the app
  globalThis.window = { localStorage: { getItem: () => null, setItem: () => {} }, addEventListener: () => {}, location: { hash: '', search: '' } };
  globalThis.document = { documentElement: { lang: 'en' }, querySelector: () => null, createElement: () => ({ setAttribute() {}, appendChild() {}, style: {} }),
    head: { appendChild() {}, insertBefore() {}, childNodes: [] }, createTextNode: () => ({}) };
  server = await createServer({ configFile: 'frontend/vite.config.mjs', server: { middlewareMode: true, ws: false }, appType: 'custom' });
  i18n = await server.ssrLoadModule('/src/i18n.js');
  act = await server.ssrLoadModule('/src/file/pack-act.js');
  ({ plainFileList } = await server.ssrLoadModule('@wwf971/react-comp-misc/mui/pack-plain-data.js'));
});
after(async () => { await server?.close(); delete globalThis.window; delete globalThis.document; });

test('every tool is given the same way of writing YAML files: the main mode and Migration check input', async () => {
  const dialog = await server.ssrLoadModule('/src/file/PackDialog.jsx');
  const input = await server.ssrLoadModule('/src/view/check-input-act.js');
  assert.equal(typeof dialog.PackExport, 'function');
  assert.equal(act.MAIN_PACK.plain, undefined, 'given to both by what they have in common (PackDialog.jsx), never written twice');
  assert.equal(input.INPUT_PACK.plain, undefined);
  assert.equal(act.YAML_PLAIN.extension, '.yaml');
  // the boxes of a pack stay as they are; the box of this way alone is not ticked to start with
  assert.deepEqual(act.MAIN_PACK.optionList.map((one) => [one.key, one.isTicked]), [['includeSecret', true]]);
  assert.deepEqual(act.YAML_PLAIN.optionList.map((one) => [one.key, one.isTicked]), [['isOverwrite', false]]);
});

test('a browser has no folder to choose: the way is greyed there, saying why; the app has one', () => {
  assert.equal(act.YAML_PLAIN.why, 'A browser cannot write files into a folder: export a pack, or use the app.');
  globalThis.window.dmtApp = {};
  try {
    assert.equal(act.YAML_PLAIN.why, '');
  } finally {
    delete globalThis.window.dmtApp;
  }
});

test('a file is named after its thing, made safe as a file name, no two alike; a name no file has is said', () => {
  const itemById = new Map([['a', { id: 'a', name: 'Legacy: as read', kind: 'database', key: 'd1' }], ['b', { id: 'b', name: 'Legacy: as read', kind: 'database', key: 'd2' }],
    ['c', { id: 'c', name: 'CON', kind: 'connection', key: 'c1' }], ['d', { id: 'd', name: '', kind: 'query.query', key: 'q 1' }]]);
  const list = plainFileList([{ id: 'a' }, { id: 'b' }, { id: 'c' }, { id: 'd', name: '...' }], itemById, act.YAML_PLAIN);
  assert.deepEqual(list.map((one) => one.fileName), ['Legacy- as read.yaml', 'Legacy- as read (2).yaml', 'connection-c1.yaml', 'query.query-q-1.yaml']);
  assert.deepEqual(list.map((one) => one.problem), ['', '', '', '']);
  const typed = plainFileList([{ id: 'a' }, { id: 'b' }, { id: 'c' }], itemById, act.YAML_PLAIN, { a: 'a/b', b: 'nul', c: 'source-legacy' });
  assert.deepEqual(typed.map((one) => [one.fileName, one.problem]), [['a/b.yaml', 'A file name cannot contain < > : " / \\ | ? * or control characters.'], ['nul.yaml', 'This name is reserved by Windows.'],
    ['source-legacy.yaml', '']]);
});

test('every word of the way and every refusal of the backend has its Japanese', () => {
  i18n.language.set('ja');
  try {
    const wordList = [act.YAML_PLAIN.label, act.YAML_PLAIN.description, act.YAML_PLAIN.lead, act.YAML_PLAIN.packDescription, act.YAML_PLAIN.why, ...act.YAML_PLAIN.optionList.flatMap((one) => [one.label, one.title]),
      ...act.MAIN_PACK.optionList.flatMap((one) => [one.label, one.title]), 'Where should the YAML files be written?', 'A resource file on its own', 'Another file has this name.', 'Written as files', 'The files',
      'A file of one thing alone, not a pack: read as a pack of one.', 'A lock is of a pack (the hash of every file kept in it): files of their own are not locked.',
      // dmt/pack/pack_yaml.py, dmt/pack/pack_entry.py, dmt/check_input/input_pack.py, dmt/file/file_external.py
      '/out/yaml holds Legacy.yaml, a.yaml already: nothing was written. Give other file names, choose another folder, or say to write over them',
      'two things would be written as Same.yaml: give each file a name of its own',
      'the file name of Legacy cannot contain < > : " / \\ | ? * or control characters, end with a dot or space, be a reserved Windows name, or exceed 150 characters',
      'the file name of Legacy must be nonempty text',
      'YAML files are not locked: a lock is the hash of every file kept in a pack. Export a pack to lock it',
      'YAML files are written into a folder: say which (path). A browser has none: export a pack there',
      '/out/x is a file: YAML files are written into a folder',
      'a.yaml of /out is open here: close it first, or give other file names',
      'a.yaml, b.yaml of /out are folders: give other file names',
      'Run 1 carries the files of its run (3): a YAML file holds none. Export it in a pack, or export the report without the execution',
      'at least one thing is written: choose what',
      'x.yaml is a resource file on its own, not in a pack: read as a pack of one',
      'x.yaml is a resource file on its own, not a pack: save it as a pack (Save as…), and the resource follows the pack',
      'x.yaml is no pack (a zip holding pack.yaml), nor a resource file on its own: it holds no main item'];
    assert.deepEqual(wordList.filter((text) => i18n.t(text) === text), []);
    assert.equal(i18n.t('{count} YAML files written into {folder}', { count: 2, folder: '/out' }), 'YAML ファイル 2 個を /out に書き出しました');
  } finally {
    i18n.language.set('en');
  }
});
