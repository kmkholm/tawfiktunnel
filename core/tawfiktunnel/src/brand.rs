//! Central branding for TawfikTunnel.
//!
//! Everything user-facing (product name, author, default servers, dashboard
//! links) lives here so the product can be renamed or re-pointed at a
//! self-hosted server by editing a single file.

/// Human readable product name.
pub const PRODUCT_NAME: &str = "TawfikTunnel";

/// Short lowercase identifier used for the binary and the settings directory.
pub const PRODUCT_SLUG: &str = "tawfiktunnel";

/// Developer / author credit.
pub const AUTHOR: &str = "Dr. Mohammed Tawfik <kmkhol01@gmail.com>";

/// Project homepage (change to your own site or repository).
pub const HOMEPAGE: &str = "https://github.com/mohammed-tawfik/tawfiktunnel";

/// Default public host that serves your tunnels (the domain your server runs on).
/// Override at runtime with the `CTRL_HOST` environment variable, or via the GUI.
pub const DEFAULT_HOST: &str = "tunnelto.dev";

/// Default control/WebSocket host the client connects to.
pub const DEFAULT_CONTROL_HOST: &str = "wormhole.tunnelto.dev";

/// Default control port.
pub const DEFAULT_CONTROL_PORT: &str = "443";

/// Where users obtain an authentication key for your service.
/// Point this at your own dashboard once you self-host a server.
pub const DASHBOARD_URL: &str = "https://dashboard.tunnelto.dev";

/// Directory (under the user's home) where the auth key is stored.
pub const SETTINGS_DIR: &str = ".tawfiktunnel";
