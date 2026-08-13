//! TawfikTunnel desktop GUI backend.
//!
//! Wraps the `tawfiktunnel` core library: the UI sends connection options,
//! we build a [`Config`], run the tunnel on a background task, and stream
//! status back to the front-end as Tauri events.

use std::sync::Mutex;

use futures::channel::mpsc::unbounded;
use futures::StreamExt;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::sync::oneshot;

use tawfiktunnel::{brand, Config, ConnectOptions, ConnectedHost};

/// Holds the kill-switch for the currently running tunnel (if any).
#[derive(Default)]
struct TunnelState {
    kill: Mutex<Option<oneshot::Sender<()>>>,
}

/// Options sent from the UI form.
#[derive(Debug, Deserialize)]
struct StartArgs {
    #[serde(default = "default_local_host")]
    local_host: String,
    port: u16,
    #[serde(default)]
    use_tls: bool,
    #[serde(default)]
    sub_domain: Option<String>,
    #[serde(default)]
    key: Option<String>,
    #[serde(default)]
    control_host: Option<String>,
    #[serde(default)]
    control_port: Option<String>,
    #[serde(default)]
    public_host: Option<String>,
    #[serde(default)]
    control_tls_off: bool,
    #[serde(default)]
    verbose: bool,
}

fn default_local_host() -> String {
    "localhost".to_string()
}

/// Turn empty / whitespace-only strings from the form into `None`.
fn clean(opt: Option<String>) -> Option<String> {
    opt.map(|s| s.trim().to_string()).filter(|s| !s.is_empty())
}

#[derive(Clone, Serialize)]
struct ConnectedPayload {
    url: String,
    hostname: String,
    sub_domain: String,
}

#[derive(Clone, Serialize)]
struct StoppedPayload {
    // true if the user requested the stop, false if the tunnel ended on its own
    requested: bool,
}

#[derive(Serialize)]
struct Defaults {
    product: String,
    author: String,
    homepage: String,
    control_host: String,
    control_port: String,
    public_host: String,
    dashboard_url: String,
    has_stored_key: bool,
}

/// Static branding + stored-key info for the UI to prefill.
#[tauri::command]
fn get_defaults() -> Defaults {
    Defaults {
        product: brand::PRODUCT_NAME.to_string(),
        author: brand::AUTHOR.to_string(),
        homepage: brand::HOMEPAGE.to_string(),
        control_host: brand::DEFAULT_CONTROL_HOST.to_string(),
        control_port: brand::DEFAULT_CONTROL_PORT.to_string(),
        public_host: brand::DEFAULT_HOST.to_string(),
        dashboard_url: brand::DASHBOARD_URL.to_string(),
        has_stored_key: Config::stored_secret_key().is_some(),
    }
}

/// Persist an authentication key to disk.
#[tauri::command]
fn save_key(key: String) -> Result<(), String> {
    let key = key.trim();
    if key.is_empty() {
        return Err("Key is empty.".to_string());
    }
    Config::store_secret_key(key)
}

/// Whether a tunnel is currently running.
#[tauri::command]
fn is_running(state: State<'_, TunnelState>) -> bool {
    state.kill.lock().unwrap().is_some()
}

/// Start a tunnel. Returns immediately; connection status arrives via events.
#[tauri::command]
async fn start_tunnel(app: AppHandle, args: StartArgs) -> Result<(), String> {
    let tls_off = args.control_tls_off;

    let opts = ConnectOptions {
        local_host: {
            let h = args.local_host.trim().to_string();
            if h.is_empty() {
                "localhost".to_string()
            } else {
                h
            }
        },
        local_port: args.port,
        use_tls: args.use_tls,
        sub_domain: clean(args.sub_domain),
        secret_key: clean(args.key),
        control_host: clean(args.control_host),
        control_port: clean(args.control_port),
        public_host: clean(args.public_host),
        control_tls_off: args.control_tls_off,
        dashboard_port: 0,
        verbose: args.verbose,
    };

    let config = Config::from_options(opts)?;

    let (kill_tx, kill_rx) = oneshot::channel::<()>();
    let (conn_tx, mut conn_rx) = unbounded::<ConnectedHost>();

    // Register the kill switch, refusing if a tunnel is already running.
    {
        let state = app.state::<TunnelState>();
        let mut guard = state.kill.lock().unwrap();
        if guard.is_some() {
            return Err("A tunnel is already running.".to_string());
        }
        *guard = Some(kill_tx);
    }

    // Forward "connected" notifications to the UI.
    let app_conn = app.clone();
    tauri::async_runtime::spawn(async move {
        while let Some(host) = conn_rx.next().await {
            let scheme = if tls_off { "http" } else { "https" };
            let url = format!("{}://{}", scheme, host.hostname);
            let _ = app_conn.emit(
                "tunnel:connected",
                ConnectedPayload {
                    url,
                    hostname: host.hostname,
                    sub_domain: host.sub_domain,
                },
            );
        }
    });

    // Run the tunnel until it is killed or fails.
    let app_run = app.clone();
    tauri::async_runtime::spawn(async move {
        tawfiktunnel::run(config, Some(conn_tx), kill_rx).await;

        // Clear the kill switch; `requested` is true if stop_tunnel took it first.
        let requested = app_run
            .state::<TunnelState>()
            .kill
            .lock()
            .unwrap()
            .take()
            .is_none();
        let _ = app_run.emit("tunnel:stopped", StoppedPayload { requested });
    });

    Ok(())
}

/// Stop the running tunnel.
#[tauri::command]
fn stop_tunnel(state: State<'_, TunnelState>) -> Result<(), String> {
    let sender = state.kill.lock().unwrap().take();
    match sender {
        Some(tx) => {
            let _ = tx.send(());
            Ok(())
        }
        None => Err("No tunnel is running.".to_string()),
    }
}

/// Open a URL in the user's default browser.
#[tauri::command]
fn open_external(url: String) -> Result<(), String> {
    open::that(url).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(TunnelState::default())
        .invoke_handler(tauri::generate_handler![
            get_defaults,
            save_key,
            is_running,
            start_tunnel,
            stop_tunnel,
            open_external,
        ])
        .run(tauri::generate_context!())
        .expect("error while running TawfikTunnel");
}
