// Builds the Rust version of the app into what is delivered (doc/dmt_impl_build.md#the-rust-version):
//
//   node rust-app/script-build/run-build.js win [--target id,...] [--clear-build-dir]
//        rust-app/build/win/      {exeName}.exe of every build target (app/app-target.yaml), and resources/
//   node rust-app/script-build/run-build.js mac
//        rust-app/build/mac/      the same for this machine (DbMigrationTool, a check before a delivery)
//
// What it holds, beside the builds of the Electron app on the test machine (rust/ beside multi/ and single/,
// the one data folder beside them all):
//
//   {exeName}.exe        the window (rust-app/src-tauri: Tauri, the pages of app/frontend built into it, the
//                        Rust backend in it). The first target's executable is built; every other is that
//                        one copied under the target's name, with its icon and its names written into it
//                        (executableDeriveIn of app/script-build/run-build.js): started, an executable finds
//                        its target by its own name, as Electron's does
//   resources/backend/dmt               the python backend, which the Rust one passes what it does not
//                                       answer yet (doc/dmt_impl_rust.md#passing-on)
//   resources/backend/dmt_example       its example data (example-data/python/dmt_example, example-data/data)
//   resources/backend/type_system       the type system (types/python/type_system)
//   resources/plugins/                  the plugins, a folder each (plugins/)
//   resources/react-doc-package/        what python reads beside itself, as in the Electron app's
//   resources/viewer/                   resources/ (DMT_VIEWER_DIR, DMT_YAML_RUNNER: the YAML runner runs
//   resources/yaml-runner/              when a Node runtime is on the machine)
//
// The pages are built first (vite, in app/), then the window (cargo; for Windows cross-compiled to
// x86_64-pc-windows-msvc by cargo-xwin with LLVM's tools: brew install llvm lld, as the Migration check
// execution tool is). A file made again with the same bytes keeps the one already in the output, with its
// time (placeKeepingUnchanged), so a delivery sends only what changed.
const { execFileSync, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const RUST_APP_DIR = path.join(__dirname, '..');
const REPOSITORY_DIR = path.join(RUST_APP_DIR, '..');
const APP_DIR = path.join(REPOSITORY_DIR, 'app');
// the build of every Rust program of the repository: the Cargo workspace at its root
const TARGET_DIR = path.join(REPOSITORY_DIR, 'target');
const WIN_TARGET = 'x86_64-pc-windows-msvc';
// the name cargo gives the window's executable (rust-app/src-tauri/Cargo.toml [[bin]])
const BIN_NAME = 'DbMigrationTool';

// the helpers of the Electron app's build, used where they are
const { appTargetListRead, appTargetListChoose } = require(path.join(APP_DIR, 'script-build', 'app-target.js'));
const { placeKeepingUnchanged, executableDeriveIn, pluginStagedCheck } = require(path.join(APP_DIR, 'script-build', 'run-build.js'));
const { yamlRunnerBuild } = require(path.join(APP_DIR, 'script-build', 'yaml-runner-build.js'));

// where the tools of the build are, beside what the shell already knows: cargo (rustup puts it in
// ~/.cargo/bin, which may not be on the PATH), LLVM and lld of Homebrew
function buildEnv() {
  const extra = [path.join(os.homedir(), '.cargo', 'bin')];
  for (const formula of ['llvm', 'lld']) {
    const found = spawnSync('brew', ['--prefix', formula], { encoding: 'utf8' });
    if (found.status === 0 && fs.existsSync(path.join(found.stdout.trim(), 'bin'))) extra.push(path.join(found.stdout.trim(), 'bin'));
  }
  // electron-builder and the yaml runner's esbuild must not take electron for node
  const env = { ...process.env, PATH: [...extra, process.env.PATH].join(path.delimiter) };
  delete env.ELECTRON_RUN_AS_NODE;
  return env;
}

function run(command, argList, { cwd = REPOSITORY_DIR, env } = {}) {
  console.log(`  = ${command} ${argList.join(' ')}`);
  execFileSync(command, argList, { cwd, stdio: 'inherit', env });
}

function toolCheck(env, command, why) {
  const found = spawnSync('which', [command], { encoding: 'utf8', env });
  if (found.status !== 0) throw new Error(`${command} is not found: ${why}`);
}

// a folder copied whole into the staging folder, without what python leaves beside its modules
function folderCopy(from, to) {
  fs.cpSync(from, to, { recursive: true, filter: (one) => !/(^|[\\/])__pycache__([\\/]|$)/.test(one) && !one.endsWith('.pyc') && path.basename(one) !== '.DS_Store' });
}

// the pages, the viewer and the YAML runner, built in app/ as the Electron app's build makes them
function pageBuild(env) {
  run(path.join(APP_DIR, 'node_modules', '.bin', 'vite'), ['build', '--config', 'frontend/vite.config.mjs'], { cwd: APP_DIR, env });
  run(path.join(APP_DIR, 'node_modules', '.bin', 'vite'), ['build', '--config', 'frontend/vite.viewer.config.mjs'], { cwd: APP_DIR, env });
  yamlRunnerBuild();
}

// what the executable reads beside itself, staged then put into the output keeping what did not change
function resourcePlace(outputDir) {
  const stage = path.join(RUST_APP_DIR, 'build', '.stage-resources');
  fs.rmSync(stage, { recursive: true, force: true });
  folderCopy(path.join(REPOSITORY_DIR, 'backend', 'dmt'), path.join(stage, 'backend', 'dmt'));
  // the example data, apart from the backend in the repository (example/): its python package beside dmt, its tables in it
  folderCopy(path.join(REPOSITORY_DIR, 'example-data', 'python', 'dmt_example'), path.join(stage, 'backend', 'dmt_example'));
  folderCopy(path.join(REPOSITORY_DIR, 'example-data', 'data'), path.join(stage, 'backend', 'dmt_example', 'data'));
  // the type system, general, apart from the backend in the repository (types/): its python package beside dmt; the
  // plugins, each a folder of its own (plugins/): beside the backend, where it looks for them
  folderCopy(path.join(REPOSITORY_DIR, 'types', 'python', 'type_system'), path.join(stage, 'backend', 'type_system'));
  folderCopy(path.join(REPOSITORY_DIR, 'plugins'), path.join(stage, 'plugins'));
  folderCopy(path.join(REPOSITORY_DIR, 'react-doc-package'), path.join(stage, 'react-doc-package'));
  folderCopy(path.join(APP_DIR, 'frontend', 'dist', 'viewer'), path.join(stage, 'viewer'));
  fs.mkdirSync(path.join(stage, 'yaml-runner'), { recursive: true });
  fs.copyFileSync(path.join(APP_DIR, 'build', 'yaml-runner', 'yaml-runner.cjs'), path.join(stage, 'yaml-runner', 'yaml-runner.cjs'));
  placeKeepingUnchanged(stage, path.join(outputDir, 'resources'));
  // a build whose plugins are not all there fails, never delivered showing none
  pluginStagedCheck(path.join(outputDir, 'resources'));
}

// the executable of the first target asked for, then every other derived from it; an executable of a
// target left out, made by an earlier build, goes
function executablePlace(builtFile, outputDir, targetList, targetListAll, extension) {
  const [host, ...guestList] = targetList;
  const staged = path.join(outputDir, `.${host.exeName}${extension}.new`);
  fs.copyFileSync(builtFile, staged);
  placeKeepingUnchanged(staged, path.join(outputDir, `${host.exeName}${extension}`));
  for (const guest of guestList) {
    if (extension === '.exe') {
      executableDeriveIn(outputDir, host, guest);
    } else {
      // macOS: the executable under the name of the target (its icon is the system's matter there)
      const file = path.join(outputDir, guest.exeName);
      const staged = `${file}.new`;
      fs.copyFileSync(builtFile, staged);
      placeKeepingUnchanged(staged, file);
    }
  }
  for (const target of targetListAll) {
    if (!targetList.includes(target)) fs.rmSync(path.join(outputDir, `${target.exeName}${extension}`), { force: true });
  }
}

function buildWin(env, targetList, targetListAll) {
  toolCheck(env, 'cargo', 'install Rust (https://rustup.rs)');
  toolCheck(env, 'cargo-xwin', 'cargo install cargo-xwin --locked');
  toolCheck(env, 'clang-cl', 'brew install llvm');
  toolCheck(env, 'lld-link', 'brew install lld');
  const installed = spawnSync('rustup', ['target', 'list', '--installed'], { encoding: 'utf8', env }).stdout ?? '';
  if (!installed.split('\n').includes(WIN_TARGET)) throw new Error(`the Rust target ${WIN_TARGET} is not installed: rustup target add ${WIN_TARGET}`);
  // tauri/custom-protocol: the pages are served from inside the executable, not from the dev server
  run('cargo', ['xwin', 'build', '--release', '-p', 'dmt-app', '--features', 'tauri/custom-protocol', '--target', WIN_TARGET], { env });
  const outputDir = path.join(RUST_APP_DIR, 'build', 'win');
  fs.mkdirSync(outputDir, { recursive: true });
  executablePlace(path.join(TARGET_DIR, WIN_TARGET, 'release', `${BIN_NAME}.exe`), outputDir, targetList, targetListAll, '.exe');
  resourcePlace(outputDir);
  return outputDir;
}

function buildMac(env, targetList, targetListAll) {
  toolCheck(env, 'cargo', 'install Rust (https://rustup.rs)');
  run('cargo', ['build', '--release', '-p', 'dmt-app', '--features', 'tauri/custom-protocol'], { env });
  const outputDir = path.join(RUST_APP_DIR, 'build', 'mac');
  fs.mkdirSync(outputDir, { recursive: true });
  executablePlace(path.join(TARGET_DIR, 'release', BIN_NAME), outputDir, targetList, targetListAll, '');
  resourcePlace(outputDir);
  return outputDir;
}

function argumentRead(argList) {
  const out = { packageList: [], targetIdList: [], isBuildDirCleared: false };
  for (let index = 0; index < argList.length; index += 1) {
    const one = argList[index];
    if (one === '--clear-build-dir') out.isBuildDirCleared = true;
    else if (one === '--target') out.targetIdList.push(...String(argList[(index += 1)] ?? '').split(',').filter(Boolean));
    else if (one.startsWith('--target=')) out.targetIdList.push(...one.slice('--target='.length).split(',').filter(Boolean));
    else if (one.startsWith('--')) throw new Error(`unknown option: ${one}`);
    else out.packageList.push(one);
  }
  if (!out.packageList.length || out.packageList.some((one) => !['win', 'mac'].includes(one))) throw new Error('usage: node rust-app/script-build/run-build.js <win | mac>... [--target id,...] [--clear-build-dir]');
  return out;
}

function main() {
  const { packageList, targetIdList, isBuildDirCleared } = argumentRead(process.argv.slice(2));
  const targetListAll = appTargetListRead();
  const targetList = appTargetListChoose(targetListAll, targetIdList);
  if (isBuildDirCleared) fs.rmSync(path.join(RUST_APP_DIR, 'build'), { recursive: true, force: true });
  const env = buildEnv();
  console.log('build: the pages');
  pageBuild(env);
  for (const one of packageList) {
    console.log(`build: ${one}`);
    const outputDir = one === 'win' ? buildWin(env, targetList, targetListAll) : buildMac(env, targetList, targetListAll);
    console.log(`\n${one}: ${targetList.map((target) => target.exeName).join(', ')} and resources/ in ${path.relative(REPOSITORY_DIR, outputDir)}/`);
  }
}

try {
  main();
} catch (error) {
  console.error(`the build failed: ${error.message}`);
  process.exit(1);
}
