// Where the general components the page is drawn with are (doc/chk_impl_exec_tool.md#the-window),
// found before anything is built: react-comp-misc, whose Material UI kit every app of this folder draws
// its UI with (@react-doc-apps/AGENTS.md).
//
//   react-comp-misc   CHK_REACT_COMP_MISC, else the checkout beside the year folders
//                     ({workspace}/2025/react-comp-misc), else the copy react-doc itself uses (the link of
//                     its frontend's dependency @wwf971/react-comp-misc)
const fs = require('node:fs');
const path = require('node:path');

const APP_DIR = path.join(__dirname, '..');
// db-migration/check-exec-rust/app -> the folder holding the repositories of the apps -> the year -> the workspace
const WORKSPACE_DIR = path.join(APP_DIR, '..', '..', '..', '..', '..');

function reactCompMiscLocate(env = process.env) {
  const candidateList = [
    ...(env.CHK_REACT_COMP_MISC ? [path.resolve(env.CHK_REACT_COMP_MISC)] : []),
    path.join(WORKSPACE_DIR, '2025', 'react-comp-misc'),
    path.join(WORKSPACE_DIR, '2026', 'react-doc', 'main', 'frontend', 'node_modules', '@wwf971', 'react-comp-misc'),
  ];
  const found = candidateList.find((dir) => fs.existsSync(path.join(dir, 'mui', 'index.jsx')));
  if (found) return fs.realpathSync(found);
  throw new Error(`react-comp-misc is not found (the page is drawn with its Material UI kit). Tried, in order:\n${candidateList.map((dir) => `  ${dir}`).join('\n')}\nSet CHK_REACT_COMP_MISC to its folder.`);
}

module.exports = { APP_DIR, reactCompMiscLocate };
