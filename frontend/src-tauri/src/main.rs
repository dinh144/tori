#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod shop;

use shop::{Shop, ShopReply};
use tauri::{
    menu::{Menu, MenuItem}, tray::TrayIconBuilder, webview::NewWindowResponse, AppHandle, Manager,
    State, WebviewUrl, WebviewWindowBuilder,
};

#[tauri::command]
async fn counter_request(
    shop: State<'_, Shop>,
    path: String,
    method: String,
    body: Option<String>,
    sale_key: Option<String>,
) -> Result<ShopReply, &'static str> {
    shop.request(&path, &method, body.as_deref(), sale_key.as_deref()).await
}

fn show_counter(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("counter") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn main() {
    let origin = option_env!("TORI_COUNTER_ORIGIN").unwrap_or("https://tori.invalid");
    let shop = Shop::new(origin).expect("invalid counter shop configuration");
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, args, _| {
            if cfg!(not(target_os = "linux")) && option_env!("TORI_COUNTER_SMOKE_CA").is_some() {
                match args.get(1).map(String::as_str) {
                    Some("--smoke-close") => {
                        if let Some(window) = app.get_webview_window("counter") {
                            let _ = window.close();
                        }
                        return;
                    }
                    Some("--smoke-quit") => {
                        app.exit(0);
                        return;
                    }
                    _ => (),
                }
            }
            show_counter(app);
        }))
        .manage(shop)
        .invoke_handler(tauri::generate_handler![counter_request])
        .setup(|app| {
            let window = WebviewWindowBuilder::new(app, "counter", WebviewUrl::App("index.html".into()))
                .title("Tori Counter")
                .inner_size(1050.0, 760.0)
                .use_https_scheme(true)
                .on_navigation(|url| {
                    matches!((url.scheme(), url.host_str(), url.port()),
                        ("tauri", Some("localhost"), None) | ("https", Some("tauri.localhost"), None))
                        && matches!(url.path(), "/" | "/index.html")
                })
                .on_new_window(|_, _| NewWindowResponse::Deny)
                .build()?;
            #[cfg(target_os = "linux")]
            {
                let handle = app.handle().clone();
                window.on_window_event(move |event| {
                    if let tauri::WindowEvent::CloseRequested { .. } = event {
                        handle.exit(0);
                    }
                });
            }
            let show = MenuItem::with_id(app, "show", "Mở quầy / Open counter", true, None::<&str>)?;
            let quit = MenuItem::with_id(app, "quit", "Thoát / Quit", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show, &quit])?;
            let mut tray = TrayIconBuilder::with_id("counter")
                .tooltip("Tori Counter")
                .menu(&menu)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "show" => show_counter(app),
                    "quit" => app.exit(0),
                    _ => (),
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            match tray.build(app) {
                Ok(_) => {
                    #[cfg(not(target_os = "linux"))]
                    {
                        let counter = window.clone();
                        window.on_window_event(move |event| {
                            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                                if counter.hide().is_ok() {
                                    api.prevent_close();
                                    if option_env!("TORI_COUNTER_SMOKE_CA").is_some()
                                        && matches!(counter.is_visible(), Ok(false))
                                    {
                                        if let Some(temp) = std::env::var_os("RUNNER_TEMP") {
                                            let marker = std::path::PathBuf::from(temp)
                                                .join("counter-fixture")
                                                .join(format!("hidden-{}", std::process::id()));
                                            let _ = std::fs::write(marker, []);
                                        }
                                    }
                                }
                            }
                        });
                    }
                }
                Err(error) => eprintln!("Counter tray unavailable: {error}"),
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("could not build the counter app")
        .run(|_app, _event| {
            #[cfg(target_os = "macos")]
            if let tauri::RunEvent::Reopen { .. } = _event {
                show_counter(_app);
            }
        });
}
