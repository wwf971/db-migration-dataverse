// Builds the app for one or more targets (doc/dmt_impl_ui.md#packaging), as electron-template's
// build-script does: the renderer with vite, then electron-builder with the config of the target.
// copy_to_dest.py / copy_to_dest-single.py beside the app then send a build to the Windows machine.
//
// usage:
//   node build-script/run-build.js win            build/win/DbMigrationTool.exe and its folder (win-unpacked moved up)
//   node build-script/run-build.js win-single     build/win-single/DbMigrationTool.exe (one portable file)
//   node build-script/run-build.js mac            build/mac/DbMigrationTool.app
//   node build-script/run-build.js win win-single --clear-build-dir
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const APP_DIR = path.join(__dirname, '..');
const targetMap = {
  win: { outputDir: 'build/win', platformArgs: ['--win'], config: 'build-script/electron-builder-dir-win.json', unpackedList: ['win-unpacked'] },
  'win-single': { outputDir: 'build/win-single', platformArgs: ['--win'], config: 'build-script/electron-builder-single-win.json' },
  mac: { outputDir: 'build/mac', platformArgs: ['--mac'], config: 'build-script/electron-builder-dir-mac.json', unpackedList: ['mac-arm64', 'mac'] },
};

const args = process.argv.slice(2).filter((item) => item !== '--');
const isBuildDirCleared = args.includes('--clear-build-dir');
const targetNameList = args.filter((item) => !item.startsWith('--'));
if (targetNameList.length === 0) {
  console.error('usage: node build-script/run-build.js <win|win-single|mac>... [--clear-build-dir]');
  process.exit(1);
}

function run(command, commandArgs) {
  const result = spawnSync(command, commandArgs, { cwd: APP_DIR, stdio: 'inherit', shell: process.platform === 'win32' });
  if (result.status !== 0) process.exit(result.status ?? 1);
}

const bin = (name) => path.join(APP_DIR, 'node_modules', '.bin', process.platform === 'win32' ? `${name}.cmd` : name);

run(bin('vite'), ['build', '--config', 'frontend/vite.config.mjs']);
for (const name of targetNameList) {
  const target = targetMap[name];
  if (!target) {
    console.error(`unknown target: ${name}`);
    process.exit(1);
  }
  if (isBuildDirCleared) fs.rmSync(path.join(APP_DIR, target.outputDir), { recursive: true, force: true });
  run(bin('electron-builder'), [...target.platformArgs, '--config', target.config]);
  // the folder electron-builder makes inside the output moves up, as electron-template's does: the
  // build is build/win/DbMigrationTool.exe, and the data folder stands beside build/win
  for (const unpacked of target.unpackedList ?? []) {
    const from = path.join(APP_DIR, target.outputDir, unpacked);
    if (!fs.existsSync(from)) continue;
    for (const file of fs.readdirSync(from)) {
      const to = path.join(APP_DIR, target.outputDir, file);
      fs.rmSync(to, { recursive: true, force: true });
      fs.renameSync(path.join(from, file), to);
    }
    fs.rmdirSync(from);
  }
  // what electron-builder leaves beside the build and nobody runs
  for (const file of fs.existsSync(path.join(APP_DIR, target.outputDir)) ? fs.readdirSync(path.join(APP_DIR, target.outputDir)) : []) {
    if (/^builder-(debug|effective-config)\.ya?ml$/.test(file)) fs.rmSync(path.join(APP_DIR, target.outputDir, file));
  }
}
