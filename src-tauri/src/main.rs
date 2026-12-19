// 发布版不显示命令行窗口
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;

use std::{
    path::{Path, PathBuf},
    time::Duration,
};

use anyhow::Context;
use backend::Backend;
use serde_json::Value;
use tauri::{Manager, RunEvent, State, WindowEvent};

/// 关窗后的最长退出时间，要大于后端收尾的 12 秒
const CLOSE_DEADLINE: Duration = Duration::from_secs(15);

#[tauri::command]
async fn rpc(backend: State<'_, Backend>, method: String, params: Value) -> Result<Value, String> {
    backend
        .call(&method, params)
        .await
        .map_err(|error| error.to_string())
}

fn start_backend(app: &tauri::App) -> anyhow::Result<Backend> {
    if cfg!(debug_assertions) {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../backend");
        let python = std::env::var_os("LISTER_PYTHON")
            .map_or_else(|| root.join(".venv/Scripts/python.exe"), PathBuf::from);
        return Backend::start(&python, &["-m", "lister"], &root)
            .with_context(|| format!("启动后端失败：{}", python.display()));
    }
    let root = app.path().resource_dir()?.join("backend");
    let program = root.join("lister-backend.exe");
    Backend::start(&program, &[], &root)
        .with_context(|| format!("启动后端失败：{}", program.display()))
}

/// 测试时出现过一次窗口已关、进程没退的情况，原因未查明。
/// 残留进程会占用数据库，所以到时间就强制退出；后端发现输入断开后会自己结束。
fn force_exit_after_deadline() {
    std::thread::spawn(|| {
        std::thread::sleep(CLOSE_DEADLINE);
        std::process::exit(1);
    });
}

fn main() -> anyhow::Result<()> {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .on_window_event(|_, event| {
            if matches!(event, WindowEvent::CloseRequested { .. }) {
                force_exit_after_deadline();
            }
        })
        .invoke_handler(tauri::generate_handler![rpc])
        .setup(|app| {
            let backend = start_backend(app)?;
            app.manage(backend);
            Ok(())
        })
        .build(tauri::generate_context!())?;
    app.run(|handle, event| {
        if matches!(event, RunEvent::Exit) {
            handle.state::<Backend>().stop();
        }
    });
    Ok(())
}
