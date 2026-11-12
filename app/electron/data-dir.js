const fs = require('node:fs');
const path = require('node:path');

function repositoryRootFind(start) {
  let dir = path.resolve(start);
  for (;;) {
    if (fs.existsSync(path.join(dir, 'app', 'electron', 'main.js')) && fs.existsSync(path.join(dir, 'backend', 'dmt', '__init__.py'))) return dir;
    const parent = path.dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

function dataDirResolve({ isPackaged, sourceRoot, executableDir, userDataDir, platform, override }) {
  if (override) return path.resolve(override);
  const root = isPackaged ? repositoryRootFind(executableDir) : sourceRoot;
  if (root) return path.join(root, 'data');
  return platform === 'win32' ? path.resolve(executableDir, '..', 'data') : path.join(userDataDir, 'data');
}

module.exports = { dataDirResolve };
