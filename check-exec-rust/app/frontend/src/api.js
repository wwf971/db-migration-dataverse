// The apis of the core, called by their names (doc/chk_impl_exec_tool.md#the-apis), and what the page
// asks of the window it is in: a file or a folder chosen through the system's dialogs, a folder shown in
// the file manager, a link opened in the browser.
//
// In the window (Tauri) an api goes through the one command of the window, api_call. In a browser (the
// page developed, or looked at by a test) it goes over http to `chkexec serve` (?backend=http://127.0.0.1:45410),
// and nothing of the system is asked: a path is typed.
const tauri = typeof window !== 'undefined' && window.__TAURI_INTERNALS__ ? window.__TAURI_INTERNALS__ : null;
export const isWindow = Boolean(tauri);
// the system of the window: its head is the title bar, and the buttons of the window are the page's on
// Windows, the system's on macOS (over the left end of the head); null in a browser
export const windowSystem = !tauri ? null : /Mac/.test(navigator.userAgent) ? 'mac' : 'win';
const backend = new URLSearchParams(typeof window !== 'undefined' ? window.location.search : '').get('backend') ?? 'http://127.0.0.1:45410';

// what an api refused: its message, and the code of the refusal (doc/dmt_impl_api.md#answers)
export class ApiError extends Error {
  constructor(message, code) {
    super(message);
    this.code = code;
  }
}

export async function call(name, param = {}) {
  let answer;
  if (tauri) {
    const { invoke } = await import('@tauri-apps/api/core');
    answer = await invoke('api_call', { name, param });
  } else {
    const response = await fetch(`${backend}/api`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name, param }) });
    answer = await response.json();
  }
  if (answer.code !== 0) throw new ApiError(answer.message || `the api ${name} refused`, answer.code);
  return answer.data;
}

// a path typed where the system has no dialog to choose it with (a browser: the page developed)
const pathTyped = (title) => {
  const typed = window.prompt(title, '');
  return typed && typed.trim() ? typed.trim() : null;
};

// a file chosen by the person: its whole path, or null (nothing chosen)
export async function filePick({ title, extensionList, name }) {
  if (!tauri) return pathTyped(title);
  const { open } = await import('@tauri-apps/plugin-dialog');
  const picked = await open({ title, multiple: false, directory: false, filters: [{ name, extensions: extensionList }] });
  return typeof picked === 'string' ? picked : null;
}

export async function folderPick({ title }) {
  if (!tauri) return pathTyped(title);
  const { open } = await import('@tauri-apps/plugin-dialog');
  const picked = await open({ title, multiple: false, directory: true, recursive: false, canCreateDirectories: true });
  return typeof picked === 'string' ? picked : null;
}

// where a file is written, chosen by the person: its whole path, or null
export async function savePick({ title, defaultPath, extensionList, name }) {
  if (!tauri) return null;
  const { save } = await import('@tauri-apps/plugin-dialog');
  return (await save({ title, defaultPath, filters: [{ name, extensions: extensionList }] })) ?? null;
}

// a yes or no asked by the system, over the window
export async function confirmAsk(message, { title, okLabel, cancelLabel } = {}) {
  if (!tauri) return window.confirm(message);
  const { ask } = await import('@tauri-apps/plugin-dialog');
  return ask(message, { title, kind: 'warning', okLabel, cancelLabel });
}

// a file or a folder shown where it lies, in the file manager
export async function pathReveal(path) {
  if (!tauri) return false;
  const { revealItemInDir } = await import('@tauri-apps/plugin-opener');
  await revealItemInDir(path);
  return true;
}

export async function urlOpen(url) {
  if (!tauri) {
    window.open(url, '_blank', 'noopener');
    return;
  }
  const { openUrl } = await import('@tauri-apps/plugin-opener');
  await openUrl(url);
}

// the window asked to close while something goes: isAllowed() says whether it may (it may ask the person)
// what the buttons of the window do (WindowButtons): close goes through closeGuard as the system's would
const windowCurrent = async () => (await import('@tauri-apps/api/window')).getCurrentWindow();
export const windowMinimize = async () => (await windowCurrent()).minimize();
export const windowMaximizeToggle = async () => (await windowCurrent()).toggleMaximize();
export const windowClose = async () => (await windowCurrent()).close();

// whether the window fills the screen, told now and whenever it is resized (maximized by a double click
// on the head, or dragged to the top of the screen); answers what stops the telling
export async function windowMaximizedWatch(tell) {
  if (!tauri) return () => {};
  const current = await windowCurrent();
  const told = async () => tell(await current.isMaximized());
  await told();
  return current.onResized(told);
}

export async function closeGuard(isAllowed) {
  if (!tauri) return;
  const { getCurrentWindow } = await import('@tauri-apps/api/window');
  const current = getCurrentWindow();
  await current.onCloseRequested(async (event) => {
    if (!(await isAllowed())) event.preventDefault();
  });
}
