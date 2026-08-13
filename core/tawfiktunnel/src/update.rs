//! Update check.
//!
//! TawfikTunnel does not phone home. If you publish releases for your fork,
//! point `UPDATE_URL` at your own GitHub repository's `releases/latest` API and
//! restore the network check below.

#[allow(dead_code)]
const CURRENT_VERSION: &str = env!("CARGO_PKG_VERSION");

/// No-op update check. Kept so the CLI entrypoint stays unchanged.
pub async fn check() {
    log::debug!(
        "{} version {} (automatic update check disabled)",
        crate::brand::PRODUCT_NAME,
        CURRENT_VERSION
    );
}
