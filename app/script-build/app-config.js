// The app-wide configuration (doc/dmt_impl_config.md) as the build of the app reads it. The build
// runs before any backend, so it reads config.yaml of the data folder itself, checked against the
// settings the backend declares (backend/dmt/core/config_setting.yaml): one declaration, two readers.
//
//   appConfigRead({ dataDir? })     every setting: what the file says, else its default; a wrong
//                                   file is an error, as in the backend
//   reactDocLocate({ env?, dataDir?, repositoryRoot?, marker? })
//                                   the folder of react-doc's checkout: DMT_REACT_DOC, then
//                                   reactDoc.pathCandidateList, the first holding `marker`
//   reactCompMiscLocate({ env?, reactDoc? })
//                                   the folder of react-comp-misc, the components a doc page gives
//                                   the diagrams (its property editor, color picker, path bar):
//                                   DMT_REACT_COMP_MISC, else the copy react-doc itself uses (the
//                                   link of its frontend's dependency @wwf971/react-comp-misc)
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const YAML = require('yaml');
const { dataDirResolve } = require('../electron/data-dir.js');

const REPOSITORY_ROOT = path.resolve(__dirname, '..', '..');
const SETTING_FILE = path.join(REPOSITORY_ROOT, 'backend', 'dmt', 'core', 'config_setting.yaml');

// a type of setting (as TYPE_CHECK of dmt/core/config.py): whether a value is one, and what a wrong one is told
const TYPE_CHECK = {
  boolean: [(value) => typeof value === 'boolean', 'must be a boolean (true or false)'],
  text: [(value) => typeof value === 'string', 'must be a text'],
  'path-list': [(value) => Array.isArray(value) && value.every((one) => typeof one === 'string' && one.trim() !== ''), 'must be a list of folder paths'],
  'source-list': [(value) => Array.isArray(value) && value.every((one) => typeof one === 'string' && one.trim() !== ''), 'must be a list of places: urls, folder or file paths'],
};

const isMapping = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);

function settingLoad() {
  return YAML.parse(fs.readFileSync(SETTING_FILE, 'utf8'));
}

function configCheck(data, settingBySection, file) {
  if (!isMapping(data)) throw new Error(`${file}: config must be a mapping`);
  for (const [section, part] of Object.entries(data)) {
    if (!settingBySection[section]) throw new Error(`${file}: unknown config key: ${section}`);
    if (!isMapping(part)) throw new Error(`${file}: config.${section} must be a mapping`);
    for (const [key, value] of Object.entries(part)) {
      const setting = settingBySection[section][key];
      if (!setting) throw new Error(`${file}: unknown config key: ${section}.${key}`);
      const [isOk, problem] = TYPE_CHECK[setting.type];
      if (!isOk(value)) throw new Error(`${file}: config.${section}.${key} ${problem}`);
    }
  }
}

// the data folder of a run from this checkout (electron/data-dir.js): DMT_DATA_DIR, else {repository}/data
function dataDirOf(env = process.env) {
  return dataDirResolve({ isPackaged: false, sourceRoot: REPOSITORY_ROOT, override: env.DMT_DATA_DIR });
}

function appConfigRead({ dataDir = dataDirOf() } = {}) {
  const file = path.join(dataDir, 'config.yaml');
  const settingBySection = settingLoad();
  let data = {};
  if (fs.existsSync(file)) {
    try {
      data = YAML.parse(fs.readFileSync(file, 'utf8')) ?? {};
    } catch (error) {
      throw new Error(`${file}: invalid YAML: ${error.message}`);
    }
  }
  configCheck(data, settingBySection, file);
  const out = {};
  for (const [section, settingByKey] of Object.entries(settingBySection)) {
    out[section] = {};
    for (const [key, setting] of Object.entries(settingByKey)) out[section][key] = structuredClone(data[section]?.[key] ?? setting.default);
  }
  return out;
}

// a configured folder: absolute as it is, `~/` from the home folder, else from the repository
function folderOf(one, repositoryRoot) {
  if (one === '~' || one.startsWith('~/')) return path.join(os.homedir(), one.slice(1));
  return path.resolve(repositoryRoot, one);
}

function reactDocLocate({ env = process.env, dataDir = dataDirOf(env), repositoryRoot = REPOSITORY_ROOT, marker = path.join('package', 'cloud-dev-vis') } = {}) {
  const candidateList = appConfigRead({ dataDir }).reactDoc.pathCandidateList.map((one) => folderOf(one, repositoryRoot));
  if (env.DMT_REACT_DOC) candidateList.unshift(path.resolve(env.DMT_REACT_DOC));
  const found = candidateList.find((dir) => fs.existsSync(path.join(dir, marker)));
  if (found) return found;
  throw new Error(`react-doc is not found (the diagrams of the app are built from it). Tried, in order:\n${candidateList.map((dir) => `  ${dir}`).join('\n')}\n`
    + `Set DMT_REACT_DOC, or reactDoc.pathCandidateList in ${path.join(dataDir, 'config.yaml')} (doc/dmt_impl_config.md).`);
}

function reactCompMiscLocate({ env = process.env, reactDoc = null } = {}) {
  const marker = path.join('mui', 'index.jsx');
  const candidateList = [
    ...(env.DMT_REACT_COMP_MISC ? [path.resolve(env.DMT_REACT_COMP_MISC)] : []),
    path.join(reactDoc ?? reactDocLocate({ env }), 'main', 'frontend', 'node_modules', '@wwf971', 'react-comp-misc'),
  ];
  const found = candidateList.find((dir) => fs.existsSync(path.join(dir, marker)));
  if (found) return fs.realpathSync(found);
  throw new Error(`react-comp-misc is not found (the diagrams of the app take their property editor from it). Tried, in order:\n${candidateList.map((dir) => `  ${dir}`).join('\n')}\n`
    + 'Set DMT_REACT_COMP_MISC, or install the dependencies of react-doc\'s frontend (doc/dmt_impl_ui.md#the-diagrams).');
}

module.exports = { appConfigRead, reactDocLocate, reactCompMiscLocate, REPOSITORY_ROOT, SETTING_FILE };
