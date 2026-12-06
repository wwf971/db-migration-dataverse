const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const { appTargetListRead, appTargetListChoose, appTargetListPack } = require('../script-build/app-target.js');
const { argumentRead, placeKeepingUnchanged } = require('../script-build/run-build.js');
const { targetFind } = require('../electron/app-target.js');

// a declaration written for a test: its icons are those of the app
function declared(text, fn) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dmt-app-target-'));
  try {
    const file = path.join(dir, 'app-target.yaml');
    fs.writeFileSync(file, text);
    return fn(file);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

const ICON = appTargetListRead()[0].icon;
const one = (id, exeName, more = '') => `  - { id: ${id}, name: ${id}, exeName: ${exeName}, appId: com.example.${id}, icon: ${ICON}, toolList: [migration]${more} }\n`;

test('the declared targets: the first holds every tool, each has its own executable, identity and icon', () => {
  const targetList = appTargetListRead();
  assert.deepEqual(targetList.map((target) => target.id), ['db-migration-tool', 'sql2fetchxml', 'migration-check', 'migrationcheck-input']);
  assert.deepEqual(targetList[0].toolList, ['migration', 'check', 'sql2fetchxml', 'check-input']);
  assert.deepEqual(targetList[1].toolList, ['sql2fetchxml']);
  // the migration check holds the input tool too (the input mode); the input tool alone is a target of its own
  assert.deepEqual(targetList[2].toolList, ['check', 'check-input']);
  assert.deepEqual(targetList[3].toolList, ['check-input']);
  assert.equal(targetList[3].exeName, 'MigrationCheckInput');
  assert.equal(new Set(targetList.map((target) => target.exeName.toLowerCase())).size, targetList.length);
  for (const target of targetList) {
    for (const file of ['icon.svg', 'icon.ico', 'icon.icns', 'splash.bmp']) assert.ok(fs.existsSync(path.join(target.iconDir, file)), `${target.id}: ${file}`);
  }
});

test('a declaration that two targets could not be told apart by is refused', () => {
  declared(`targetList:\n${one('a', 'Same')}${one('b', 'same')}`, (file) => assert.throws(() => appTargetListRead(file), /exeName is taken by another target/));
  declared(`targetList:\n${one('a', 'A')}${one('a', 'B')}`, (file) => assert.throws(() => appTargetListRead(file), /id is taken by another target/));
  declared(`targetList:\n${one('a', 'A.exe')}`, (file) => assert.throws(() => appTargetListRead(file), /exeName must be ASCII/));
  declared('targetList: []\n', (file) => assert.throws(() => appTargetListRead(file), /at least one build target/));
  declared(`targetList:\n  - { id: a, name: a, exeName: A, appId: com.example.a, icon: ${ICON}, toolList: [nothing] }\n`, (file) => assert.throws(() => appTargetListRead(file), /unknown tool nothing/));
});

test('a build makes the targets asked for, in the order declared; all of them when none is named', () => {
  const targetList = appTargetListRead();
  assert.deepEqual(appTargetListChoose(targetList, []), targetList);
  assert.deepEqual(appTargetListChoose(targetList, ['all']), targetList);
  assert.deepEqual(appTargetListChoose(targetList, ['sql2fetchxml', 'db-migration-tool']).map((target) => target.id), ['db-migration-tool', 'sql2fetchxml']);
  assert.deepEqual(appTargetListChoose(targetList, ['sql2fetchxml']).map((target) => target.id), ['sql2fetchxml']);
  assert.throws(() => appTargetListChoose(targetList, ['nope']), /unknown build target: nope/);
});

test('the command line of the build: packages, targets in one list or several, the build folder cleared', () => {
  assert.deepEqual(argumentRead(['win', 'win-single', '--target', 'a,b', '--target=c', '--clear-build-dir']),
    { packageNameList: ['win', 'win-single'], targetIdList: ['a', 'b', 'c'], isBuildDirCleared: true, isListed: false });
  assert.deepEqual(argumentRead(['--', 'mac']), { packageNameList: ['mac'], targetIdList: [], isBuildDirCleared: false, isListed: false });
});

test('a process finds its target: said outright, else by the name of its executable when packaged, else the first', () => {
  const targetList = appTargetListRead();
  const idOf = (option) => targetFind(targetList, option).id;
  assert.equal(idOf({ isPackaged: true, execPath: 'C:\\Tools\\multi\\Sql2FetchXml.exe' }), 'sql2fetchxml');
  assert.equal(idOf({ isPackaged: true, execPath: 'C:\\Tools\\multi\\sql2fetchxml.EXE' }), 'sql2fetchxml');
  assert.equal(idOf({ isPackaged: true, execPath: 'C:\\Tools\\multi\\DbMigrationTool.exe' }), 'db-migration-tool');
  assert.equal(idOf({ isPackaged: true, execPath: '/Applications/Sql2FetchXml.app/Contents/MacOS/Sql2FetchXml' }), 'sql2fetchxml');
  // an executable renamed to nothing declared, and a run from the source (Electron's own executable): the first
  assert.equal(idOf({ isPackaged: true, execPath: 'C:\\Tools\\Renamed.exe' }), 'db-migration-tool');
  assert.equal(idOf({ isPackaged: false, execPath: '/x/node_modules/electron/dist/Sql2FetchXml' }), 'db-migration-tool');
  assert.equal(idOf({ isPackaged: false, argv: ['electron', '.', '--target=sql2fetchxml'] }), 'sql2fetchxml');
  assert.equal(idOf({ isPackaged: true, execPath: 'C:\\Tools\\DbMigrationTool.exe', env: { DMT_TARGET: 'sql2fetchxml' } }), 'sql2fetchxml');
  assert.equal(idOf({ isPackaged: false, argv: ['--target=nope'] }), 'db-migration-tool');
});

// a packaged app reads the targets from app-target.json, not from the declaration: what is written
// there must hold all its main process reads (a build that left the executable names out could not start)
test('what a packaged app is given of the targets finds each by its executable and names it', () => {
  const packed = JSON.parse(JSON.stringify(appTargetListPack(appTargetListRead())));
  for (const target of packed) {
    assert.deepEqual(Object.keys(target).sort(), ['appId', 'exeName', 'id', 'name', 'toolList']);
    assert.equal(targetFind(packed, { isPackaged: true, execPath: `D:\\Tools\\multi\\${target.exeName}.exe` }).id, target.id);
    assert.ok(target.name && target.appId);
  }
  // nothing of the machine that built it
  assert.ok(!JSON.stringify(packed).includes(path.sep + 'icon'));
});

test('the built renderer carries the targets a packaged app reads, when it was built', (t) => {
  const file = path.join(__dirname, '..', 'frontend', 'dist', 'app-target.json');
  if (!fs.existsSync(file)) { t.skip('no built renderer'); return; }
  const built = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.deepEqual(built, appTargetListPack(appTargetListRead()));
});

test('a file a build made again with the same bytes keeps the one already there, with its time', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'dmt-build-place-'));
  try {
    const write = (file, text) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, text); };
    const old = new Date('2026-01-01T00:00:00Z');
    for (const [name, text] of [['same.dll', 'electron'], ['resources/app.asar', 'old code'], ['resources/gone.txt', 'x']]) {
      write(path.join(dir, 'out', name), text);
      fs.utimesSync(path.join(dir, 'out', name), old, old);
    }
    for (const [name, text] of [['same.dll', 'electron'], ['resources/app.asar', 'new code'], ['resources/new.txt', 'y']]) write(path.join(dir, 'made', name), text);
    for (const name of fs.readdirSync(path.join(dir, 'made'))) placeKeepingUnchanged(path.join(dir, 'made', name), path.join(dir, 'out', name));
    const time = (name) => fs.statSync(path.join(dir, 'out', name)).mtimeMs;
    assert.equal(time('same.dll'), old.getTime());
    assert.ok(time('resources/app.asar') > old.getTime());
    assert.equal(fs.readFileSync(path.join(dir, 'out', 'resources/app.asar'), 'utf8'), 'new code');
    assert.deepEqual(fs.readdirSync(path.join(dir, 'out', 'resources')).sort(), ['app.asar', 'new.txt']);
    assert.deepEqual(fs.readdirSync(path.join(dir, 'made')), []);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
