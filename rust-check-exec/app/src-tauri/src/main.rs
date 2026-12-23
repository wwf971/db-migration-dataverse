//! The window of the Migration check execution tool (doc/chk_impl_exec_tool.md#the-window): a page
//! (app/frontend) over the core. It adds no logic: the page calls the apis of the core by their
//! names through one command, `api_call`, and asks the system for a file or a folder by itself. At
//! launch it hands the core the config file beside the executable, if there is one.

// no console beside the window of a build that is delivered
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use chkexec::api::Api;
use std::sync::Arc;

/// an api of the core called by its name: `{ code, message, data }`. Run apart from the window, so
/// an api that asks a database never holds the page
#[tauri::command]
async fn api_call(api: tauri::State<'_, Arc<Api>>, name: String, param: Option<serde_json::Value>) -> Result<serde_json::Value, String> {
    let api = Arc::clone(&api);
    let param = param.unwrap_or(serde_json::Value::Null);
    tauri::async_runtime::spawn_blocking(move || {
        let answer = api.call(&name, &param);
        // for whoever develops the tool: each call said on stderr (CHK_API_LOG=1), its name and its code alone
        if std::env::var_os("CHK_API_LOG").is_some() {
            eprintln!("api {name} -> {}", answer["code"]);
        }
        answer
    })
    .await
    .map_err(|error| format!("the api could not be run: {error}"))
}

/// The one window, with one line at its top: **the head of the page is its title bar** (no title bar of
/// the system above it). The page drags the window by its head (`data-tauri-drag-region`); on Windows
/// it draws the buttons of the window at the right end of it (WindowButtons of the kit), on macOS the
/// system keeps its own over the left end, where the page leaves room
/// (doc/chk_impl_exec_tool.md#the-window). Made here, not in tauri.conf.json, as the two systems are
/// told different things
fn window_make(app: &tauri::App) -> tauri::Result<()> {
    let builder = tauri::WebviewWindowBuilder::new(app, "main", tauri::WebviewUrl::default())
        .title("Migration Check Execution")
        .inner_size(900.0, 680.0)
        .min_inner_size(760.0, 560.0)
        .resizable(true)
        .disable_drag_drop_handler();
    // the buttons of macOS over the page, in the middle of its head (44 high)
    #[cfg(target_os = "macos")]
    let builder = builder
        .title_bar_style(tauri::TitleBarStyle::Overlay)
        .hidden_title(true)
        .traffic_light_position(tauri::LogicalPosition::new(16.0, 15.0));
    // no frame: resized by its edges still, and its shadow kept (Tauri, undecorated)
    #[cfg(not(target_os = "macos"))]
    let builder = builder.decorations(false).shadow(true);
    builder.build()?;
    Ok(())
}

fn main() {
    let api = Arc::new(Api::new());
    // a config file beside the executable (or CHK_CONFIG) names the folders the tool works in, before the
    // page asks anything (doc/chk_impl_exec_tool.md#the-config-file): what is wrong with it is said by the page
    api.config_load(chkexec::config::launch_find(None));
    let api_at_exit = Arc::clone(&api);
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(api)
        .invoke_handler(tauri::generate_handler![api_call])
        .setup(|app| Ok(window_make(app)?))
        .build(tauri::generate_context!())
        .expect("the window of the Migration check execution tool could not be opened")
        // as it ends: what the tool put into the temporary folder of the system removed
        .run(move |_, event| {
            if let tauri::RunEvent::Exit = event {
                api_at_exit.exit();
            }
        });
}
