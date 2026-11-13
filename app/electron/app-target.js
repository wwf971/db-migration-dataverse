// Which build target a process is (doc/dmt_impl_build.md#build-targets). Every target runs the same
// main script, so it is found when the process starts:
//
//   --target={id}, or DMT_TARGET     said outright: a run from the source
//   the name of the executable       a packaged app: Sql2FetchXml.exe is the target whose exeName is Sql2FetchXml
//   else                             the first target declared
function targetFind(targetList, { argv = [], env = {}, execPath = '', isPackaged = false } = {}) {
  const asked = (argv.find((one) => one.startsWith('--target=')) || '').slice('--target='.length) || env.DMT_TARGET;
  const byId = asked ? targetList.find((one) => one.id === asked) : null;
  if (byId) return byId;
  // the last part of the path, whichever system wrote it, without .exe
  const exeName = String(execPath).split(/[\\/]/).pop().replace(/\.exe$/i, '').toLowerCase();
  return (isPackaged && targetList.find((one) => String(one.exeName ?? '').toLowerCase() === exeName)) || targetList[0];
}

module.exports = { targetFind };
