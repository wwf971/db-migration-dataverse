// The build targets of the app (doc/dmt_impl_build.md#build-targets) as app-target.yaml declares
// them: read by the build (run-build.js), by the renderer's build (vite.config.mjs, which hands
// them to the pages and writes them beside the built renderer as app-target.json) and by the main
// process when it runs from the source.
//
//   appTargetListRead()                 every target, checked: [{ id, name, exeName, appId, icon, iconDir, toolList }]
//   appTargetListChoose(list, idList)   the targets a build was asked for, in the order declared
//   appTargetListPack(list)             what a packaged app is given of them (app-target.json): everything its main
//                                       process reads, and no path of the machine that built it
const fs = require('node:fs');
const path = require('node:path');
const YAML = require('yaml');

const APP_DIR = path.join(__dirname, '..');
const TARGET_FILE = path.join(APP_DIR, 'app-target.yaml');
// the tools a target may hold: frontend/src/tool.js draws them
const TOOL_ID_LIST = ['migration', 'check', 'sql2fetchxml', 'check-input'];

function appTargetListRead(file = TARGET_FILE) {
  const data = YAML.parse(fs.readFileSync(file, 'utf8'));
  const targetList = data?.targetList;
  if (!Array.isArray(targetList) || targetList.length === 0) throw new Error(`${file}: targetList must list at least one build target`);
  const seen = { id: new Set(), exeName: new Set(), appId: new Set() };
  return targetList.map((target, index) => {
    const where = `${file}: targetList[${index}]`;
    for (const key of ['id', 'name', 'exeName', 'appId', 'icon']) {
      if (typeof target?.[key] !== 'string' || target[key].trim() === '') throw new Error(`${where}.${key} must be a text`);
    }
    if (!/^[a-z0-9][a-z0-9-]*$/.test(target.id)) throw new Error(`${where}.id must be lowercase letters, digits and "-": ${target.id}`);
    if (!/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(target.exeName)) throw new Error(`${where}.exeName must be ASCII letters, digits, "_" and "-", with no extension: ${target.exeName}`);
    for (const key of Object.keys(seen)) {
      const value = target[key].toLowerCase();
      if (seen[key].has(value)) throw new Error(`${where}.${key} is taken by another target: ${target[key]}`);
      seen[key].add(value);
    }
    if (!Array.isArray(target.toolList) || target.toolList.length === 0) throw new Error(`${where}.toolList must list at least one tool`);
    for (const tool of target.toolList) if (!TOOL_ID_LIST.includes(tool)) throw new Error(`${where}.toolList: unknown tool ${tool} (the tools are ${TOOL_ID_LIST.join(', ')})`);
    const iconDir = path.join(APP_DIR, 'icon', target.icon);
    if (!fs.existsSync(path.join(iconDir, 'icon.svg'))) throw new Error(`${where}.icon: ${iconDir} has no icon.svg`);
    return { id: target.id, name: target.name, exeName: target.exeName, appId: target.appId, icon: target.icon, iconDir, toolList: [...target.toolList] };
  });
}

function appTargetListChoose(targetList, idList) {
  if (!idList || idList.length === 0 || idList.includes('all')) return targetList;
  for (const id of idList) if (!targetList.some((target) => target.id === id)) throw new Error(`unknown build target: ${id} (the targets are ${targetList.map((target) => target.id).join(', ')})`);
  return targetList.filter((target) => idList.includes(target.id));
}

// a packaged app has no yaml to read: its main process finds its target in this list by the name of
// its executable, and takes its name and its identity from it (electron/main.js, electron/app-target.js)
function appTargetListPack(targetList) {
  return targetList.map(({ id, name, exeName, appId, toolList }) => ({ id, name, exeName, appId, toolList }));
}

module.exports = { appTargetListRead, appTargetListChoose, appTargetListPack, TARGET_FILE };
