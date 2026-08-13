use human_panic::setup_panic;
use tawfiktunnel::{brand, update, Config};
use tokio::sync::oneshot;

#[tokio::main]
async fn main() {
    let config = match Config::get() {
        Ok(config) => config,
        Err(_) => return,
    };

    setup_panic!(Metadata {
        name: brand::PRODUCT_NAME.into(),
        version: env!("CARGO_PKG_VERSION").into(),
        authors: brand::AUTHOR.into(),
        homepage: brand::HOMEPAGE.into(),
    });

    update::check().await;

    let (_txx, rx) = oneshot::channel();
    tawfiktunnel::run(config, None, rx).await
}
