// Builds the app (doc/dmt_impl_build.md): the renderer with vite, then the executables of the build
// targets asked for (app-target.yaml), packaged as asked. copy_to_dest.py / copy_to_dest-single.py,
// beside the repository, then send a build to the test machine.
//
// usage:
//   node script-build/run-build.js <package>... [--target <id>[,<id>...]] [--clear-build-dir]
//   node script-build/run-build.js --list
//
//   package   win          build/win/: a folder holding one executable per target, sharing everything else
//             win-single   build/win-single/{exeName}.exe: one portable file per target
//             mac          build/mac/{exeName}.app: one app per target
//   --target  the build targets to make, by id; all of them when it is left out (or --target all)
//   --list    the build targets declared, and nothing built
//
//   node script-build/run-build.js win                              every target, in one folder
//   node script-build/run-build.js win --target sql2fetchxml        that one alone
//   node script-build/run-build.js win win-single --target db-migration-tool,sql2fetchxml --clear-build-dir
const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const { appTargetListRead, appTargetListChoose } = require('./app-target.js');
const { yamlRunnerBuild } = require('./yaml-runner-build.js');

const APP_DIR = path.join(__dirname, '..');
const packageMap = {
  win: { outputDir: 'build/win', platformArgs: ['--win'], config: 'script-build/electron-builder-dir-win.json', unpackedList: ['win-unpacked'], isShared: true },
  'win-single': { outputDir: 'build/win-single', platformArgs: ['--win'], config: 'script-build/electron-builder-single-win.json' },
  mac: { outputDir: 'build/mac', platformArgs: ['--mac'], config: 'script-build/electron-builder-dir-mac.json', unpackedList: ['mac-arm64', 'mac'] },
};

// ---------- the build: the part to read first

function main() {
  const { packageNameList, targetIdList, isBuildDirCleared, isListed } = argumentRead(process.argv.slice(2));
  const targetListAll = appTargetListRead();
  if (isListed) {
    for (const target of targetListAll) console.log(`${target.id.padEnd(22)} ${`${target.exeName}.exe`.padEnd(24)} ${target.name} (${target.toolList.join(', ')})`);
    return;
  }
  if (packageNameList.length === 0) usageExit();
  for (const name of packageNameList) if (!packageMap[name]) usageExit(`unknown package: ${name}`);
  const targetList = appTargetListChoose(targetListAll, targetIdList);

  run(bin('vite'), ['build', '--config', 'frontend/vite.config.mjs']);
  // the diagram viewer, which an exported HTML file holds (doc/dmt_impl_plugin_er_diagram_html.md#the-viewer):
  // after the renderer, whose build empties dist/; it lies in dist/viewer/, so the packages carry it
  run(bin('vite'), ['build', '--config', 'frontend/vite.viewer.config.mjs']);
  // the runner of react-doc's yaml utilities, which keeps a person's comments in a yaml file the backend
  // writes (doc/dmt_impl_yaml_text.md): bundled into build/yaml-runner/, the packages carry it
  yamlRunnerBuild();
  for (const name of packageNameList) {
    const pack = packageMap[name];
    if (isBuildDirCleared) fs.rmSync(path.join(APP_DIR, pack.outputDir), { recursive: true, force: true });
    if (pack.isShared) {
      // one folder for every target: electron-builder makes the first, the others are its executable
      // under their own name and icon, beside it, using its files
      const [host, ...guestList] = targetList;
      builderRun(name, pack, host);
      for (const guest of guestList) executableDerive(pack, host, guest);
      executableStaleRemove(pack, targetListAll, targetList);
    } else {
      for (const target of targetList) builderRun(name, pack, target);
    }
    console.log(`\n${name}: ${targetList.map((target) => target.exeName).join(', ')} in ${pack.outputDir}/`);
  }
}

// ---------- the steps

// electron-builder with the config of the package, made the target's: its name, identity and icon
function builderRun(name, pack, target) {
  const config = JSON.parse(fs.readFileSync(path.join(APP_DIR, pack.config), 'utf8'));
  config.appId = target.appId;
  config.productName = target.exeName;
  // a path of an icon is read from the folder of build resources (build/), a splash image from the app's
  if (config.win) config.win.icon = `../icon/${target.icon}/icon.ico`;
  if (config.mac) config.mac.icon = `../icon/${target.icon}/icon.icns`;
  if (config.win?.target?.some((one) => one.target === 'portable')) config.portable = { ...config.portable, artifactName: `${target.exeName}.exe`, splashImage: `icon/${target.icon}/splash.bmp` };
  const configDir = path.join(APP_DIR, 'build', '.builder-config');
  fs.mkdirSync(configDir, { recursive: true });
  const configFile = path.join(configDir, `${name}--${target.id}.json`);
  fs.writeFileSync(configFile, JSON.stringify(config, null, 2));
  // a portable file is written where the last one stands: that one steps aside, to be compared with
  const portableFile = config.portable ? path.join(APP_DIR, pack.outputDir, config.portable.artifactName) : null;
  if (portableFile && fs.existsSync(portableFile)) fs.renameSync(portableFile, `${portableFile}.previous`);
  run(bin('electron-builder'), [...pack.platformArgs, '--config', path.relative(APP_DIR, configFile)]);
  if (portableFile && fs.existsSync(`${portableFile}.previous`)) {
    if (fileIsSame(portableFile, `${portableFile}.previous`)) { fs.rmSync(portableFile); fs.renameSync(`${portableFile}.previous`, portableFile); }
    else fs.rmSync(`${portableFile}.previous`);
  }
  // the folder electron-builder makes inside the output moves up: the build is build/win/{exeName}.exe;
  // checkout builds share repository-root data
  for (const unpacked of pack.unpackedList ?? []) {
    const from = path.join(APP_DIR, pack.outputDir, unpacked);
    if (!fs.existsSync(from)) continue;
    for (const file of fs.readdirSync(from)) placeKeepingUnchanged(path.join(from, file), path.join(APP_DIR, pack.outputDir, file));
    fs.rmdirSync(from);
  }
  pluginStagedCheck(resourceDirOf(pack, target));
  // what electron-builder leaves beside the build and nobody runs
  for (const file of fs.readdirSync(path.join(APP_DIR, pack.outputDir))) {
    if (/^builder-(debug|effective-config)\.ya?ml$/.test(file)) fs.rmSync(path.join(APP_DIR, pack.outputDir, file));
  }
}

// **A build without the plugins looks whole and shows none** (Plugins 0): every plugin of the repository, its
// plugin.yaml with it, must lie in resources/plugins/ of what was built, or the build fails. resourceDir: the
// resources/ of a build (the Rust version's build checks its own with it: rust-app/script-build/run-build.js)
function pluginStagedCheck(resourceDir) {
  const from = path.join(APP_DIR, '..', 'plugins');
  const idList = fs.readdirSync(from).filter((id) => fs.existsSync(path.join(from, id, 'plugin.yaml')));
  if (!idList.length) throw new Error(`no plugin in ${from}: a folder each, with its plugin.yaml`);
  const missingList = idList.filter((id) => !fs.existsSync(path.join(resourceDir, 'plugins', id, 'plugin.yaml')));
  if (missingList.length) throw new Error(`the build lacks plugins: ${missingList.join(', ')} not in ${path.join(resourceDir, 'plugins')}`);
  console.log(`  • plugins in ${path.relative(path.join(APP_DIR, '..'), resourceDir)}: ${idList.join(', ')}`);
}

// the resources/ electron-builder filled for a target: of the folder build, what it leaves unpacked beside a
// portable file, or inside an app of macOS
function resourceDirOf(pack, target) {
  const outputDir = path.join(APP_DIR, pack.outputDir);
  if (pack.platformArgs.includes('--mac')) return path.join(outputDir, `${target.exeName}.app`, 'Contents', 'Resources');
  return path.join(outputDir, ...(pack.isShared ? [] : ['win-unpacked']), 'resources');
}

// The executable of another target in the folder of the host: the host's executable (it is Electron
// itself; what the app is lies in resources/, which both read), copied under the name of the target
// with its icon and its names written into it. Started, it finds its target by its own name (electron/main.js)
function executableDerive(pack, host, guest) {
  executableDeriveIn(path.join(APP_DIR, pack.outputDir), host, guest);
}

// the same in any folder holding {host.exeName}.exe: the Rust window's build too (rust-app/script-build/run-build.js),
// whose executable finds its target by its name as Electron's does
function executableDeriveIn(dir, host, guest) {
  const ResEdit = require('resedit');
  const executable = ResEdit.NtExecutable.from(fs.readFileSync(path.join(dir, `${host.exeName}.exe`)), { ignoreCert: true });
  const resource = ResEdit.NtExecutableResource.from(executable);
  const iconFile = ResEdit.Data.IconFile.from(fs.readFileSync(path.join(guest.iconDir, 'icon.ico')));
  for (const group of ResEdit.Resource.IconGroupEntry.fromEntries(resource.entries)) {
    ResEdit.Resource.IconGroupEntry.replaceIconsForResource(resource.entries, group.id, group.lang, iconFile.icons.map((icon) => icon.data));
  }
  for (const version of ResEdit.Resource.VersionInfo.fromEntries(resource.entries)) {
    for (const language of version.getAllLanguagesForStringValues()) {
      version.setStringValues(language, { ProductName: guest.name, FileDescription: guest.name, InternalName: guest.exeName, OriginalFilename: `${guest.exeName}.exe` });
    }
    version.outputToResourceEntries(resource.entries);
  }
  resource.outputResource(executable);
  const file = path.join(dir, `${guest.exeName}.exe`);
  const data = Buffer.from(executable.generate());
  // made again with the same bytes, the one already there stays, with its time
  if (!fs.existsSync(file) || !fs.readFileSync(file).equals(data)) fs.writeFileSync(file, data);
  console.log(`  • derived ${guest.exeName}.exe from ${host.exeName}.exe (${guest.name})`);
}

// **The time a file of a build was modified says when its content last changed.** electron-builder
// writes every file anew at each build, Electron's own too, which never change: placed as they come,
// all of them would look new, and the copy to the test machine, which goes by that time
// (copy_to_dest.py), would send the whole build again each time. So a file made again with the same
// bytes gives way to the one already there. from: what the build just made; to: its place in the output
function placeKeepingUnchanged(from, to) {
  const made = fs.lstatSync(from);
  const there = fs.existsSync(to) ? fs.lstatSync(to) : null;
  if (made.isDirectory() && !made.isSymbolicLink()) {
    if (there && !there.isDirectory()) fs.rmSync(to, { recursive: true, force: true });
    fs.mkdirSync(to, { recursive: true });
    const nameList = fs.readdirSync(from);
    // what the build no longer has leaves the folder
    for (const name of fs.readdirSync(to)) if (!nameList.includes(name)) fs.rmSync(path.join(to, name), { recursive: true, force: true });
    for (const name of nameList) placeKeepingUnchanged(path.join(from, name), path.join(to, name));
    fs.rmdirSync(from);
    return;
  }
  if (made.isFile() && there?.isFile() && fileIsSame(from, to)) {
    fs.rmSync(from);
    return;
  }
  fs.rmSync(to, { recursive: true, force: true });
  fs.renameSync(from, to);
}

// two files of the same bytes, read side by side a piece at a time
function fileIsSame(one, two) {
  if (fs.statSync(one).size !== fs.statSync(two).size) return false;
  const size = 1 << 20;
  const [bufferOne, bufferTwo] = [Buffer.allocUnsafe(size), Buffer.allocUnsafe(size)];
  const [handleOne, handleTwo] = [fs.openSync(one, 'r'), fs.openSync(two, 'r')];
  try {
    for (;;) {
      const count = fs.readSync(handleOne, bufferOne, 0, size, null);
      if (fs.readSync(handleTwo, bufferTwo, 0, size, null) !== count) return false;
      if (count === 0) return true;
      if (!bufferOne.subarray(0, count).equals(bufferTwo.subarray(0, count))) return false;
    }
  } finally {
    fs.closeSync(handleOne);
    fs.closeSync(handleTwo);
  }
}

// the folder holds the targets asked for and no other: an executable of a target left out, made by an earlier build, goes
function executableStaleRemove(pack, targetListAll, targetList) {
  for (const target of targetListAll) {
    if (!targetList.includes(target)) fs.rmSync(path.join(APP_DIR, pack.outputDir, `${target.exeName}.exe`), { force: true });
  }
}

// ---------- the command line

function argumentRead(args) {
  const out = { packageNameList: [], targetIdList: [], isBuildDirCleared: false, isListed: false };
  const list = args.filter((item) => item !== '--');
  for (let index = 0; index < list.length; index += 1) {
    const item = list[index];
    if (item === '--clear-build-dir') out.isBuildDirCleared = true;
    else if (item === '--list') out.isListed = true;
    else if (item === '--target') { index += 1; if (!list[index] || list[index].startsWith('--')) usageExit('--target is followed by the id of a build target'); out.targetIdList.push(...list[index].split(',').filter(Boolean)); }
    else if (item.startsWith('--target=')) out.targetIdList.push(...item.slice('--target='.length).split(',').filter(Boolean));
    else if (item.startsWith('--')) usageExit(`unknown option: ${item}`);
    else out.packageNameList.push(item);
  }
  return out;
}

function usageExit(problem) {
  if (problem) console.error(problem);
  console.error('usage: node script-build/run-build.js <win|win-single|mac>... [--target <id>[,<id>...]] [--clear-build-dir]\n       node script-build/run-build.js --list');
  process.exit(1);
}

function run(command, commandArgs) {
  const result = spawnSync(command, commandArgs, { cwd: APP_DIR, stdio: 'inherit', shell: process.platform === 'win32' });
  if (result.status !== 0) process.exit(result.status ?? 1);
}

function bin(name) {
  return path.join(APP_DIR, 'node_modules', '.bin', process.platform === 'win32' ? `${name}.cmd` : name);
}

if (require.main === module) {
  try {
    main();
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
}

module.exports = { argumentRead, placeKeepingUnchanged, fileIsSame, executableDeriveIn, pluginStagedCheck };
