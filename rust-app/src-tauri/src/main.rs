//! The window of the Rust version of db-migration-tool (doc/dmt_impl_rust.md#the-window): the pages of
//! `app/frontend`, the very pages of the Electron app, unchanged, over the backend of rust-backend run in
//! this process (`dmt serve`, which passes what Rust does not answer yet to the python backend it starts).
//! It does what the main process of the Electron app does for them (`app/electron/main.js`), and adds no
//! logic of the tool:
//!
//! ```text
//! the build target     which executable this is (target.rs): its name, its icon, its tools; one exe
//!                      copied under the name of each target (rust-app/script-build/run-build.js)
//! the data folder      found as the Electron app finds it, shared with it (target.rs)
//! the backend          started at once, beside the windows; what its start does said to the pages
//! the small window     frontend/splash.html, alone until the landing page is ready
//! the main window      no title bar of the system: the header line of the page is the title bar, the
//!                      buttons of the window drawn over its right end as Electron draws them
//!                      (page-script.js); its size and place kept in ui-state.json, written by the page
//! window.dmtApp        what the preload of the Electron app gives the pages, over the commands below
//! ```

// no console beside the window of a build that is delivered
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod target;

use serde::Serialize;
use serde_json::{Value, json};
use std::path::PathBuf;
use std::sync::{Arc, Condvar, Mutex};
use std::time::Duration;
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, LogicalPosition, LogicalSize, Manager, RunEvent, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_dialog::DialogExt;

use dmt_backend::serve::{Serve, ServeOption, serve_start};
use target::{Target, data_dir_resolve, target_find, target_list};

include!(concat!(env!("OUT_DIR"), "/target_icon.rs"));

const PAGE_SCRIPT: &str = include_str!("page-script.js");
const LABEL_MAIN: &str = "main";
const LABEL_SPLASH: &str = "splash";
/// the size of a window nothing was kept of (app/electron/main.js WINDOW_DEFAULT)
const WINDOW_DEFAULT: (f64, f64) = (1440.0, 920.0);
const PLATFORM: &str = if cfg!(windows) { "win32" } else if cfg!(target_os = "macos") { "darwin" } else { "linux" };

// ---------- what the app keeps while it runs

enum BackendState {
    Starting,
    /// { url, token, python, dataDir }
    Ready(Value),
    Failed(String),
}

/// the size and place of the main window when it is not maximized, in the units of the page (as Electron
/// says them: getNormalBounds)
#[derive(Debug, Clone, Copy, Serialize)]
struct Bounds {
    x: f64,
    y: f64,
    width: f64,
    height: f64,
}

#[derive(Default)]
struct WindowKept {
    bounds_normal: Option<Bounds>,
    /// a change of the bounds told a moment after the last one: the count of changes
    bounds_change: u64,
    is_revealed: bool,
    is_maximize_pending: bool,
    /// the page wrote what it had not written: the window may close
    is_flushed: bool,
}

struct AppState {
    target: Target,
    data_dir: PathBuf,
    /// { step, text }: what the start is doing
    status: Mutex<Value>,
    backend: Mutex<BackendState>,
    backend_changed: Condvar,
    serve: Mutex<Option<Serve>>,
    window: Mutex<WindowKept>,
}

fn lock<T>(mutex: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|poison| poison.into_inner())
}

/// every answer to the page is { code, message, data }, as the Electron app answers it (ipcAnswer)
fn answer_ok(data: Value) -> Value {
    json!({ "code": 0, "message": "", "data": data })
}

fn answer_error(message: impl ToString) -> Value {
    json!({ "code": -1, "message": message.to_string(), "data": null })
}

/// something told to the page without being asked (page-script.js window.__dmtAppEvent)
fn page_tell(window: &WebviewWindow, name: &str, value: &Value) {
    let _ = window.eval(format!("window.__dmtAppEvent && window.__dmtAppEvent({}, {})", json!(name), value));
}

// ---------- the backend

fn status_set(app: &AppHandle, step: &str, text: &str) {
    let status = json!({ "step": step, "text": text });
    *lock(&app.state::<AppState>().status) = status.clone();
    for window in app.webview_windows().values() {
        page_tell(window, "status", &status);
    }
}

/// the backend started beside the windows: the python it passes to found and started, then the apis served
fn backend_start(app: &AppHandle) {
    let app = app.clone();
    std::thread::spawn(move || {
        let state = app.state::<AppState>();
        let status_app = app.clone();
        let option = ServeOption {
            token: Some(dmt_backend::python::token_new()),
            data_dir: Some(state.data_dir.clone()),
            status: Some(Arc::new(move |step: &str, text: &str| status_set(&status_app, step, text))),
            ..Default::default()
        };
        let next = match serve_start(Arc::new(dmt_backend::registry()), option) {
            Ok(serve) => {
                let info = json!({ "url": serve.url, "token": serve.token, "python": serve.python, "dataDir": serve.data_dir });
                *lock(&state.serve) = Some(serve);
                status_set(&app, "ready", "Ready");
                BackendState::Ready(info)
            }
            Err(error) => {
                eprintln!("the backend did not start: {error}");
                status_set(&app, "error", &error);
                BackendState::Failed(error)
            }
        };
        *lock(&state.backend) = next;
        state.backend_changed.notify_all();
    });
}

/// data { url, token, python, dataDir } once the backend is ready; a failure of its start is the message,
/// and asking again starts it again (the page asks again: api.js backendGet(true))
#[tauri::command]
async fn dmt_backend(app: AppHandle) -> Value {
    {
        let state = app.state::<AppState>();
        let mut backend = lock(&state.backend);
        if matches!(*backend, BackendState::Failed(_)) {
            *backend = BackendState::Starting;
            drop(backend);
            backend_start(&app);
        }
    }
    let waited = tauri::async_runtime::spawn_blocking(move || {
        let state = app.state::<AppState>();
        let backend = state.backend_changed.wait_while(lock(&state.backend), |backend| matches!(backend, BackendState::Starting)).unwrap_or_else(|poison| poison.into_inner());
        match &*backend {
            BackendState::Ready(info) => answer_ok(info.clone()),
            BackendState::Failed(error) => answer_error(error),
            BackendState::Starting => answer_error("the backend is starting"),
        }
    })
    .await;
    waited.unwrap_or_else(answer_error)
}

/// data { step, text }: what the start is doing
#[tauri::command]
fn dmt_status(app: AppHandle) -> Value {
    answer_ok(lock(&app.state::<AppState>().status).clone())
}

// ---------- the windows

/// the landing page is ready: the main window is shown, the small window of the start goes
#[tauri::command]
fn dmt_ready(app: AppHandle) {
    window_reveal(&app);
}

fn window_reveal(app: &AppHandle) {
    let state = app.state::<AppState>();
    let is_maximized = {
        let mut kept = lock(&state.window);
        if kept.is_revealed {
            return;
        }
        kept.is_revealed = true;
        std::mem::take(&mut kept.is_maximize_pending)
    };
    if let Some(main) = app.get_webview_window(LABEL_MAIN) {
        if is_maximized {
            let _ = main.maximize();
        }
        let _ = main.show();
        let _ = main.set_focus();
    }
    if let Some(splash) = app.get_webview_window(LABEL_SPLASH) {
        let _ = splash.destroy();
    }
}

/// what the window gives the pages before their scripts (page-script.js), told which window it is in
fn page_script(target: &Target, label: &str) -> String {
    format!("window.DMT_WINDOW_INIT = {};\n{PAGE_SCRIPT}", json!({ "platform": PLATFORM, "target": target.id, "window": label }))
}

/// a page asking for a window of its own (window.open): a window the page draws into itself (a C# program:
/// Tsql2CsharpWindow.jsx) and a page of this machine (the tutorial opened on its own) open as windows of the
/// app; any other link in the browser of the system (the sign-in of Microsoft among them)
fn window_open_answer(url: &tauri::Url) -> NewWindowResponse<Wry> {
    let is_here = matches!(url.host_str(), Some("localhost" | "127.0.0.1"));
    match url.scheme() {
        "about" | "blob" => NewWindowResponse::Allow,
        "http" if is_here => NewWindowResponse::Allow,
        "http" | "https" | "mailto" => {
            let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
            NewWindowResponse::Deny
        }
        _ => NewWindowResponse::Deny,
    }
}

/// the small window of the start (frontend/splash.html): the icon, the name, what the start is doing
fn splash_create(app: &AppHandle, target: &Target) -> tauri::Result<()> {
    let splash = WebviewWindowBuilder::new(app, LABEL_SPLASH, WebviewUrl::App("splash.html".into()))
        .title(&target.name)
        .inner_size(380.0, 250.0)
        .decorations(false)
        .resizable(false)
        .maximizable(false)
        .center()
        .visible(false)
        .initialization_script(page_script(target, LABEL_SPLASH))
        // shown once drawn, so nothing white flashes
        .on_page_load(|window, payload| {
            if matches!(payload.event(), tauri::webview::PageLoadEvent::Finished) && !lock(&window.app_handle().state::<AppState>().window).is_revealed {
                let _ = window.show();
            }
        })
        .build()?;
    icon_set(&splash, target);
    Ok(())
}

/// the window shows the icon of its build target, whichever executable it was copied as
fn icon_set(window: &WebviewWindow, target: &Target) {
    if cfg!(target_os = "macos") {
        return;
    }
    if let Some((_, bytes)) = TARGET_ICON.iter().find(|(id, _)| *id == target.id) {
        if let Ok(icon) = tauri::image::Image::from_bytes(bytes) {
            let _ = window.set_icon(icon);
        }
    }
}

/// the size and place the page kept (ui-state.json of the data folder: targetById.{target}.window), when a
/// good part of its title line is on a screen (a screen unplugged since takes the default)
fn bounds_kept(app: &AppHandle, state: &AppState) -> Option<(Bounds, bool)> {
    let text = std::fs::read_to_string(state.data_dir.join("ui-state.json")).ok()?;
    let value: Value = serde_json::from_str(&text).ok()?;
    let kept = value.get("targetById")?.get(&state.target.id)?.get("window")?;
    let number = |key: &str| kept.get(key).and_then(Value::as_f64).filter(|value| value.is_finite());
    let bounds = Bounds { x: number("x")?, y: number("y")?, width: number("width")?, height: number("height")? };
    let is_seen = app.available_monitors().ok()?.iter().any(|monitor| {
        let scale = monitor.scale_factor();
        let area = monitor.work_area();
        let (x, y) = (area.position.x as f64 / scale, area.position.y as f64 / scale);
        let (width, height) = (area.size.width as f64 / scale, area.size.height as f64 / scale);
        bounds.x + bounds.width - 120.0 > x && bounds.x + 120.0 < x + width && bounds.y >= y - 8.0 && bounds.y + 40.0 < y + height
    });
    is_seen.then(|| (bounds, kept.get("isMaximized").and_then(Value::as_bool).unwrap_or(false)))
}

/// the main window, made behind the small window of the start and shown when its page says it is ready
/// (dmt_ready), or after a while whatever happened, so the app never stays hidden
fn main_create(app: &AppHandle, target: &Target) -> tauri::Result<()> {
    let state = app.state::<AppState>();
    let kept = bounds_kept(app, &state);
    let mut builder = WebviewWindowBuilder::new(app, LABEL_MAIN, WebviewUrl::App("index.html".into()))
        .title(&target.name)
        .visible(false)
        .initialization_script(page_script(target, LABEL_MAIN))
        // a file dropped on the window reaches the page (file-act.js fileDropped)
        .disable_drag_drop_handler()
        .on_new_window(|url, _features| window_open_answer(&url));
    builder = match kept {
        Some((bounds, _)) => builder.position(bounds.x, bounds.y).inner_size(bounds.width, bounds.height),
        None => builder.inner_size(WINDOW_DEFAULT.0, WINDOW_DEFAULT.1).center(),
    };
    // no title bar of the system: the header line of the page is the title bar (doc/dmt_impl_ui.md#the-header-line).
    // The buttons of the window are the system's on macOS (at its left end, the room view/window-chrome.js
    // leaves there), drawn by page-script.js at its right end elsewhere
    #[cfg(target_os = "macos")]
    {
        builder = builder.title_bar_style(tauri::TitleBarStyle::Overlay).hidden_title(true).traffic_light_position(LogicalPosition::new(14.0, 20.0));
    }
    #[cfg(not(target_os = "macos"))]
    {
        builder = builder.decorations(false);
    }
    let main = builder.build()?;
    icon_set(&main, target);
    {
        let mut window = lock(&state.window);
        window.bounds_normal = Some(kept.map(|(bounds, _)| bounds).unwrap_or(Bounds { x: 0.0, y: 0.0, width: WINDOW_DEFAULT.0, height: WINDOW_DEFAULT.1 }));
        window.is_maximize_pending = kept.is_some_and(|(_, is_maximized)| is_maximized);
    }
    let app_reveal = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_secs(30));
        window_reveal(&app_reveal);
    });
    let window = main.clone();
    main.on_window_event(move |event| match event {
        WindowEvent::Moved(_) | WindowEvent::Resized(_) => {
            bounds_note(&window);
            page_tell(&window, "window-state", &window_state(&window));
        }
        WindowEvent::Focused(_) => page_tell(&window, "window-state", &window_state(&window)),
        WindowEvent::CloseRequested { api, .. } => {
            let state = window.app_handle().state::<AppState>();
            if !lock(&state.window).is_flushed {
                api.prevent_close();
                flush_ask(&window);
            }
        }
        WindowEvent::Destroyed => window.app_handle().exit(0),
        _ => {}
    });
    Ok(())
}

/// { isMaximized, isFocused }: what the buttons of the window draw
fn window_state(window: &WebviewWindow) -> Value {
    json!({ "isMaximized": window.is_maximized().unwrap_or(false), "isFocused": window.is_focused().unwrap_or(true) })
}

/// the bounds of the window as they are now, when it is neither maximized nor minimized; told to the page
/// a moment after the last change (it writes them with the rest of the shape: ui-state.js)
fn bounds_note(window: &WebviewWindow) {
    let state = window.app_handle().state::<AppState>();
    let is_normal = !window.is_maximized().unwrap_or(false) && !window.is_minimized().unwrap_or(false) && !window.is_fullscreen().unwrap_or(false);
    let change = {
        let mut kept = lock(&state.window);
        if is_normal {
            if let (Ok(position), Ok(size), Ok(scale)) = (window.outer_position(), window.inner_size(), window.scale_factor()) {
                let position: LogicalPosition<f64> = position.to_logical(scale);
                let size: LogicalSize<f64> = size.to_logical(scale);
                kept.bounds_normal = Some(Bounds { x: position.x.round(), y: position.y.round(), width: size.width.round(), height: size.height.round() });
            }
        }
        kept.bounds_change += 1;
        kept.bounds_change
    };
    let window = window.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(300));
        let state = window.app_handle().state::<AppState>();
        let bounds = {
            let kept = lock(&state.window);
            if kept.bounds_change != change || window.is_minimized().unwrap_or(false) {
                return;
            }
            kept.bounds_normal
        };
        if let Some(bounds) = bounds {
            let mut value = serde_json::to_value(bounds).unwrap_or_default();
            value["isMaximized"] = json!(window.is_maximized().unwrap_or(false));
            page_tell(&window, "window-bounds", &value);
        }
    });
}

/// Closing: the page writes what it has not written yet (the last size of the window among it), then the
/// window closes. A page that does not answer in a moment does not keep it open
fn flush_ask(window: &WebviewWindow) {
    let state = window.app_handle().state::<AppState>();
    let mut last = serde_json::to_value(lock(&state.window).bounds_normal).unwrap_or_default();
    if last.is_object() {
        last["isMaximized"] = json!(window.is_maximized().unwrap_or(false));
    }
    page_tell(window, "flush", &json!({ "window": last }));
    let window = window.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(1500));
        window_close_now(&window);
    });
}

fn window_close_now(window: &WebviewWindow) {
    let state = window.app_handle().state::<AppState>();
    {
        let mut kept = lock(&state.window);
        if kept.is_flushed {
            return;
        }
        kept.is_flushed = true;
    }
    let _ = window.destroy();
}

/// the page wrote what it had not: the window closes
#[tauri::command]
fn dmt_flushed(app: AppHandle) {
    if let Some(main) = app.get_webview_window(LABEL_MAIN) {
        window_close_now(&main);
    }
}

/// what the header line asks of its window: minimize, maximize-toggle, close, drag (moved by the pointer
/// pressed now), state ({ isMaximized, isFocused })
#[tauri::command]
fn dmt_window(window: WebviewWindow, action: String) -> Value {
    let _ = match action.as_str() {
        "minimize" => window.minimize(),
        "maximize-toggle" => {
            if window.is_maximized().unwrap_or(false) {
                window.unmaximize()
            } else {
                window.maximize()
            }
        }
        "close" => window.close(),
        "drag" => window.start_dragging(),
        _ => Ok(()),
    };
    window_state(&window)
}

// ---------- what a browser cannot do

/// { title, defaultPath, filterList: [{ name, extensions }] } of a dialog of the system
struct PickOption {
    title: Option<String>,
    default_path: Option<String>,
    filter_list: Vec<(String, Vec<String>)>,
}

fn pick_option_of(option: &Value) -> PickOption {
    let text = |key: &str| option.get(key).and_then(Value::as_str).filter(|text| !text.is_empty()).map(str::to_string);
    let filter_list = option
        .get("filterList")
        .and_then(Value::as_array)
        .map(|list| {
            list.iter()
                .filter_map(|one| {
                    let name = one.get("name")?.as_str()?.to_string();
                    let extension_list: Vec<String> = one.get("extensions")?.as_array()?.iter().filter_map(|extension| extension.as_str().map(str::to_string)).collect();
                    (!name.is_empty()).then_some((name, extension_list))
                })
                .collect()
        })
        .unwrap_or_default();
    PickOption { title: text("title"), default_path: text("defaultPath"), filter_list }
}

/// a dialog of the system choosing a folder, a file to open, or where to save: data { path }, null when it
/// was cancelled
fn path_pick(window: WebviewWindow, option: Value, kind: &'static str) -> Value {
    let option = pick_option_of(&option);
    let mut dialog = window.dialog().file().set_parent(&window);
    let title = option.title.unwrap_or_else(|| match kind {
        "folder" => "Choose a folder".to_string(),
        "open" => "Choose a file".to_string(),
        _ => "Save as".to_string(),
    });
    dialog = dialog.set_title(title);
    if let Some(default_path) = option.default_path {
        let path = PathBuf::from(&default_path);
        if path.is_dir() {
            dialog = dialog.set_directory(&path);
        } else {
            if let Some(parent) = path.parent().filter(|parent| parent.is_dir() && !parent.as_os_str().is_empty()) {
                dialog = dialog.set_directory(parent);
            }
            if kind == "save" {
                if let Some(name) = path.file_name() {
                    dialog = dialog.set_file_name(name.to_string_lossy());
                }
            }
        }
    }
    for (name, extension_list) in &option.filter_list {
        let list: Vec<&str> = extension_list.iter().map(String::as_str).collect();
        dialog = dialog.add_filter(name, &list);
    }
    let picked = match kind {
        "folder" => dialog.set_can_create_directories(true).blocking_pick_folder(),
        "open" => dialog.blocking_pick_file(),
        _ => dialog.blocking_save_file(),
    };
    let path = picked.and_then(|path| path.into_path().ok()).map(|path| path.to_string_lossy().into_owned());
    answer_ok(json!({ "path": path }))
}

#[tauri::command]
async fn dmt_folder_pick(window: WebviewWindow, option: Value) -> Value {
    tauri::async_runtime::spawn_blocking(move || path_pick(window, option, "folder")).await.unwrap_or_else(answer_error)
}

#[tauri::command]
async fn dmt_file_open_pick(window: WebviewWindow, option: Value) -> Value {
    tauri::async_runtime::spawn_blocking(move || path_pick(window, option, "open")).await.unwrap_or_else(answer_error)
}

#[tauri::command]
async fn dmt_file_save_pick(window: WebviewWindow, option: Value) -> Value {
    tauri::async_runtime::spawn_blocking(move || path_pick(window, option, "save")).await.unwrap_or_else(answer_error)
}

/// a folder or a file opened by the system: what the system says when it cannot is the message
#[tauri::command]
fn dmt_path_open(target: String) -> Value {
    match tauri_plugin_opener::open_path(&target, None::<&str>) {
        Ok(()) => answer_ok(Value::Null),
        Err(error) => answer_error(error),
    }
}

// ---------- the start

fn main() {
    // started to run an execution in a process of its own (a detached run): no window
    if let Some(code) = dmt_backend::run_command(&std::env::args().skip(1).collect::<Vec<_>>()) {
        std::process::exit(code);
    }
    let target_list = target_list();
    let arg_list: Vec<String> = std::env::args().collect();
    let exe = std::env::current_exe().unwrap_or_default();
    let target = target_find(&target_list, &arg_list, std::env::var("DMT_TARGET").ok(), &exe);
    let exe_dir = exe.parent().map(PathBuf::from).unwrap_or_default();
    let data_dir = data_dir_resolve(&exe_dir, &target_list[0]);
    let state = AppState {
        target: target.clone(),
        data_dir: data_dir.clone(),
        status: Mutex::new(json!({ "step": "start", "text": "Starting…" })),
        backend: Mutex::new(BackendState::Starting),
        backend_changed: Condvar::new(),
        serve: Mutex::new(None),
        window: Mutex::new(WindowKept::default()),
    };
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(state)
        .invoke_handler(tauri::generate_handler![dmt_backend, dmt_status, dmt_ready, dmt_flushed, dmt_window, dmt_folder_pick, dmt_file_open_pick, dmt_file_save_pick, dmt_path_open])
        .setup(move |app| {
            let handle = app.handle().clone();
            // the data folder written to, or said and nothing started (app/electron/main.js dataDirGet)
            let checked = std::fs::create_dir_all(&data_dir).and_then(|()| {
                let probe = data_dir.join(".dmt-write-check");
                std::fs::write(&probe, b"")?;
                std::fs::remove_file(&probe)
            });
            if let Err(error) = checked {
                let exit = handle.clone();
                handle
                    .dialog()
                    .message(format!("{}\n\n{error}\n\nCheck its permissions or set DMT_DATA_DIR.", data_dir.display()))
                    .title("Cannot open the data folder")
                    .kind(tauri_plugin_dialog::MessageDialogKind::Error)
                    .show(move |_| exit.exit(1));
                return Ok(());
            }
            // the backend starts while the windows are made: it needs nothing of them
            backend_start(&handle);
            splash_create(&handle, &target)?;
            main_create(&handle, &target)?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the window of db-migration-tool could not be made");
    app.run(|app, event| {
        match event {
            // the backend goes with the app (python with it); an execution it started is a process of its own and goes on
            RunEvent::Exit => {
                if let Some(serve) = lock(&app.state::<AppState>().serve).take() {
                    serve.stop();
                }
            }
            // the small window of the start closed before the app was shown gives the start up
            RunEvent::WindowEvent { label, event: WindowEvent::Destroyed, .. } if label == LABEL_SPLASH => {
                if !lock(&app.state::<AppState>().window).is_revealed {
                    app.exit(0);
                }
            }
            _ => {}
        }
    });
}
