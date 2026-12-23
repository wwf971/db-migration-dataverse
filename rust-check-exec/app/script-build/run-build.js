// Builds the Migration check execution tool into what is delivered (doc/chk_impl_exec_tool.md#building-and-delivering):
//
//   node script-build/run-build.js mac     build/mac/MigrationCheckExec.app   (tauri build: the app of this machine)
//   node script-build/run-build.js win     build/win/MigrationCheckExec.exe   one file, built on macOS for Windows,
//                                          and build/folder-sample/, the sample of a folder for the tool
//   node script-build/run-build.js folder-sample                              that sample alone
//
// The sample (doc/chk_impl_exec_tool.md#a-folder-prepared) is written by the command line of the core
// (chkexec folder-sample, run on this machine): a folder as the tool works in one (its config.yaml, its
// folders of connections, of plans and of results) with examples in it, into which the delivery puts a
// copy of the exe.
//
// The page is built first (vite), then the window with the page inside it (tauri build). For Windows
// the Rust side is cross-compiled: the target x86_64-pc-windows-msvc, linked by cargo-xwin against the
// Windows SDK and CRT it fetches, with LLVM's tools (clang-cl, lld-link, llvm-rc: brew install llvm lld).
// No installer is made (--no-bundle): the executable is the whole of the tool.
//
// A file made again with the same bytes gives way to the one already in the output and keeps its time,
// so a delivery sends it only when it changed (as the builds of the other apps do: placeKeepingUnchanged).
const { execFileSync, spawnSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const APP_DIR = path.join(__dirname, '..');
const TOOL_DIR = path.join(APP_DIR, '..');
// the build of every Rust program of the repository: the Cargo workspace at its root (Cargo.toml there)
const TARGET_DIR = path.join(TOOL_DIR, '..', 'target');
const EXE_NAME = 'MigrationCheckExec';
const WIN_TARGET = 'x86_64-pc-windows-msvc';

// where the tools of the build are, beside what the shell already knows: cargo (rustup puts it in
// ~/.cargo/bin and may not be on the PATH of the shell that starts this), LLVM and lld of Homebrew
function buildEnv() {
  const extra = [path.join(os.homedir(), '.cargo', 'bin')];
  for (const formula of ['llvm', 'lld']) {
    const found = spawnSync('brew', ['--prefix', formula], { encoding: 'utf8' });
    if (found.status === 0 && fs.existsSync(path.join(found.stdout.trim(), 'bin'))) extra.push(path.join(found.stdout.trim(), 'bin'));
  }
  return { ...process.env, PATH: [...extra, process.env.PATH].join(path.delimiter) };
}

function run(command, argList, env) {
  console.log(`  = ${command} ${argList.join(' ')}`);
  execFileSync(command, argList, { cwd: APP_DIR, stdio: 'inherit', env });
}

function toolCheck(env, command, why) {
  const found = spawnSync('which', [command], { encoding: 'utf8', env });
  if (found.status !== 0) throw new Error(`${command} is not found: ${why}`);
}

// a file of the build put into the output: left as it is there (with its time) when its bytes are the same
function placeKeepingUnchanged(from, to) {
  fs.mkdirSync(path.dirname(to), { recursive: true });
  if (fs.existsSync(to) && fs.statSync(to).size === fs.statSync(from).size && fs.readFileSync(to).equals(fs.readFileSync(from))) {
    console.log(`  unchanged: ${path.relative(APP_DIR, to)}`);
    return;
  }
  fs.copyFileSync(from, to);
  console.log(`  written: ${path.relative(APP_DIR, to)} (${(fs.statSync(to).size / 1024 / 1024).toFixed(1)} MB)`);
}

function buildWin(env) {
  toolCheck(env, 'cargo', 'install Rust (https://rustup.rs)');
  toolCheck(env, 'cargo-xwin', 'cargo install cargo-xwin --locked');
  toolCheck(env, 'clang-cl', 'brew install llvm');
  toolCheck(env, 'lld-link', 'brew install lld');
  const targetList = spawnSync('rustup', ['target', 'list', '--installed'], { encoding: 'utf8', env }).stdout ?? '';
  if (!targetList.split('\n').includes(WIN_TARGET)) throw new Error(`the Rust target ${WIN_TARGET} is not installed: rustup target add ${WIN_TARGET}`);
  run('npx', ['tauri', 'build', '--runner', 'cargo-xwin', '--target', WIN_TARGET, '--no-bundle'], env);
  placeKeepingUnchanged(path.join(TARGET_DIR, WIN_TARGET, 'release', `${EXE_NAME}.exe`), path.join(APP_DIR, 'build', 'win', `${EXE_NAME}.exe`));
}

// every file under a folder, by its path inside it
function fileListOf(dir, prefix = '') {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory()
    ? fileListOf(path.join(dir, entry.name), path.join(prefix, entry.name))
    : [path.join(prefix, entry.name)]));
}

// every folder under a folder, by its path inside it
function dirListOf(dir, prefix = '') {
  return fs.readdirSync(dir, { withFileTypes: true }).filter((entry) => entry.isDirectory())
    .flatMap((entry) => [path.join(prefix, entry.name), ...dirListOf(path.join(dir, entry.name), path.join(prefix, entry.name))]);
}

function buildFolderSample(env) {
  toolCheck(env, 'cargo', 'install Rust (https://rustup.rs)');
  const staging = fs.mkdtempSync(path.join(os.tmpdir(), 'chkexec-folder-sample-'));
  try {
    const from = path.join(staging, 'sample');
    run('cargo', ['run', '--quiet', '-p', 'chkexec', '--bin', 'chkexec', '--', 'folder-sample', from], env);
    const to = path.join(APP_DIR, 'build', 'folder-sample');
    const fileList = fileListOf(from);
    const dirList = dirListOf(from);
    for (const file of fileList) placeKeepingUnchanged(path.join(from, file), path.join(to, file));
    // its folders, the empty one of the results too
    for (const dir of dirList) fs.mkdirSync(path.join(to, dir), { recursive: true });
    // what the sample no longer has goes (a run written into it here, an older file): the folder is the sample's alone
    for (const file of fileListOf(to)) {
      if (!fileList.includes(file)) fs.rmSync(path.join(to, file), { force: true });
    }
    for (const dir of dirListOf(to).reverse()) {
      if (!dirList.includes(dir)) fs.rmSync(path.join(to, dir), { recursive: true, force: true });
    }
    console.log(`  written: ${path.relative(APP_DIR, to)}`);
  } finally {
    fs.rmSync(staging, { recursive: true, force: true });
  }
}

function buildMac(env) {
  toolCheck(env, 'cargo', 'install Rust (https://rustup.rs)');
  run('npx', ['tauri', 'build', '--bundles', 'app'], env);
  const from = path.join(TARGET_DIR, 'release', 'bundle', 'macos', `${EXE_NAME}.app`);
  const to = path.join(APP_DIR, 'build', 'mac', `${EXE_NAME}.app`);
  fs.rmSync(to, { recursive: true, force: true });
  fs.mkdirSync(path.dirname(to), { recursive: true });
  fs.cpSync(from, to, { recursive: true, verbatimSymlinks: true });
  console.log(`  written: ${path.relative(APP_DIR, to)}`);
}

function main() {
  const packageList = process.argv.slice(2).filter((arg) => !arg.startsWith('--'));
  if (!packageList.length || packageList.some((one) => !['mac', 'win', 'folder-sample'].includes(one))) {
    console.error('node script-build/run-build.js <mac | win | folder-sample>...');
    process.exit(2);
  }
  if (process.argv.includes('--clear-build-dir')) fs.rmSync(path.join(APP_DIR, 'build'), { recursive: true, force: true });
  const env = buildEnv();
  if (!fs.existsSync(path.join(APP_DIR, 'node_modules'))) run('npm', ['install', '--no-audit', '--no-fund'], env);
  for (const one of packageList) {
    console.log(`build: ${one}`);
    if (one === 'win') {
      buildWin(env);
      buildFolderSample(env);
    } else if (one === 'folder-sample') buildFolderSample(env);
    else buildMac(env);
  }
}

try {
  main();
} catch (error) {
  console.error(`the build failed: ${error.message}`);
  process.exit(1);
}
