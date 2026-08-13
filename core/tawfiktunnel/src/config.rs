use std::net::{SocketAddr, ToSocketAddrs};

use super::*;
use structopt::StructOpt;

const HOST_ENV: &'static str = "CTRL_HOST";
const PORT_ENV: &'static str = "CTRL_PORT";
const TLS_OFF_ENV: &'static str = "CTRL_TLS_OFF";

// Product defaults (name, author, servers) live in `brand.rs` and are
// re-exported at the crate root, so they are available here unqualified.

const SECRET_KEY_FILE: &'static str = "key.token";

/// Command line arguments
#[derive(Debug, StructOpt)]
#[structopt(
    name = "tawfiktunnel",
    author = "Dr. Mohammed Tawfik <kmkhol01@gmail.com>",
    about = "TawfikTunnel: expose your local web server to the internet with a public url."
)]
struct Opts {
    /// A level of verbosity, and can be used multiple times
    #[structopt(short = "v", long = "verbose")]
    verbose: bool,

    #[structopt(subcommand)]
    command: Option<SubCommand>,

    /// Sets an API authentication key to use for this tunnel
    #[structopt(short = "k", long = "key")]
    key: Option<String>,

    /// Specify a sub-domain for this tunnel
    #[structopt(short = "s", long = "subdomain")]
    sub_domain: Option<String>,

    /// Sets the HOST (i.e. localhost) to forward incoming tunnel traffic to
    #[structopt(long = "host", default_value = "localhost")]
    local_host: String,

    /// Sets the protocol for local forwarding (i.e. https://localhost) to forward incoming tunnel traffic to
    #[structopt(long = "use-tls", short = "t")]
    use_tls: bool,

    /// Sets the port to forward incoming tunnel traffic to on the target host
    #[structopt(short = "p", long = "port", default_value = "8000")]
    port: u16,

    /// Sets the address of the local introspection dashboard
    #[structopt(long = "dashboard-port")]
    dashboard_port: Option<u16>,
}

#[derive(Debug, StructOpt)]
enum SubCommand {
    /// Store the API Authentication key
    SetAuth {
        /// Sets an API authentication key on disk for future use
        #[structopt(short = "k", long = "key")]
        key: String,
    },
}

/// Programmatic connection options, used by the GUI (and any embedder) to build
/// a [`Config`] without parsing command line arguments.
#[derive(Debug, Clone)]
pub struct ConnectOptions {
    /// Local host to forward traffic to (e.g. "localhost").
    pub local_host: String,
    /// Local port to forward traffic to.
    pub local_port: u16,
    /// Forward to the local service over TLS (https).
    pub use_tls: bool,
    /// Requested sub-domain (requires an auth key on most servers).
    pub sub_domain: Option<String>,
    /// Authentication key.
    pub secret_key: Option<String>,
    /// Override the control server host (defaults to the branded server).
    pub control_host: Option<String>,
    /// Override the control server port (defaults to 443).
    pub control_port: Option<String>,
    /// Override the public host shown in URLs (defaults to the branded host).
    pub public_host: Option<String>,
    /// Connect to the control server without TLS (ws:// instead of wss://).
    pub control_tls_off: bool,
    /// Local introspection dashboard port (0 = pick a free port).
    pub dashboard_port: u16,
    /// Verbose logging.
    pub verbose: bool,
}

impl Default for ConnectOptions {
    fn default() -> Self {
        ConnectOptions {
            local_host: "localhost".to_string(),
            local_port: 8000,
            use_tls: false,
            sub_domain: None,
            secret_key: None,
            control_host: None,
            control_port: None,
            public_host: None,
            control_tls_off: false,
            dashboard_port: 0,
            verbose: false,
        }
    }
}

/// Config
#[derive(Debug, Clone)]
pub struct Config {
    pub client_id: ClientId,
    pub control_url: String,
    pub use_tls: bool,
    pub host: String,
    pub local_host: String,
    pub local_port: u16,
    pub local_addr: SocketAddr,
    pub sub_domain: Option<String>,
    pub secret_key: Option<SecretKey>,
    pub control_tls_off: bool,
    pub first_run: bool,
    pub dashboard_port: u16,
    pub verbose: bool,
}

impl Config {
    /// Parse the URL to use to connect to the wormhole control server
    pub fn get() -> Result<Config, ()> {
        // parse the opts
        let opts: Opts = Opts::from_args();

        if opts.verbose {
            std::env::set_var("RUST_LOG", "tawfiktunnel=debug");
        }

        pretty_env_logger::init();

        let (secret_key, sub_domain) = match opts.command {
            Some(SubCommand::SetAuth { key }) => {
                let key = opts.key.unwrap_or(key);
                let settings_dir = match dirs::home_dir().map(|h| h.join(brand::SETTINGS_DIR)) {
                    Some(path) => path,
                    None => {
                        panic!("Could not find home directory to store token.")
                    }
                };
                std::fs::create_dir_all(&settings_dir)
                    .expect("Fail to create file in home directory");
                std::fs::write(settings_dir.join(SECRET_KEY_FILE), key)
                    .expect("Failed to save authentication key file.");

                eprintln!("Authentication key stored successfully!");
                std::process::exit(0);
            }
            None => {
                let key = opts.key;
                let sub_domain = opts.sub_domain;
                (
                    match key {
                        Some(key) => Some(key),
                        None => Config::stored_secret_key(),
                    },
                    sub_domain,
                )
            }
        };

        let local_addr = match Config::resolve_local_addr(opts.local_host.as_str(), opts.port) {
            Some(addr) => addr,
            None => {
                error!(
                    "An invalid local address was specified: {}:{}",
                    opts.local_host.as_str(),
                    opts.port
                );
                return Err(());
            }
        };

        // get the host url
        let tls_off = env::var(TLS_OFF_ENV).is_ok();
        let host = env::var(HOST_ENV).unwrap_or(format!("{}", brand::DEFAULT_HOST));

        let control_host =
            env::var(HOST_ENV).unwrap_or(format!("{}", brand::DEFAULT_CONTROL_HOST));

        let port = env::var(PORT_ENV).unwrap_or(format!("{}", brand::DEFAULT_CONTROL_PORT));

        let scheme = if tls_off { "ws" } else { "wss" };
        let control_url = format!("{}://{}:{}/wormhole", scheme, control_host, port);

        info!("Control Server URL: {}", &control_url);

        Ok(Config {
            client_id: ClientId::generate(),
            local_host: opts.local_host,
            use_tls: opts.use_tls,
            control_url,
            host,
            local_port: opts.port,
            local_addr,
            sub_domain,
            dashboard_port: opts.dashboard_port.unwrap_or(0),
            verbose: opts.verbose,
            secret_key: secret_key.map(|s| SecretKey(s)),
            control_tls_off: tls_off,
            first_run: true,
        })
    }

    /// Build a [`Config`] programmatically (used by the GUI). Does not read
    /// command line arguments. Returns a human readable error on invalid input.
    pub fn from_options(opts: ConnectOptions) -> Result<Config, String> {
        let local_addr = Config::resolve_local_addr(opts.local_host.as_str(), opts.local_port)
            .ok_or_else(|| {
                format!(
                    "Invalid local address: {}:{}",
                    opts.local_host, opts.local_port
                )
            })?;

        let control_host = opts
            .control_host
            .clone()
            .unwrap_or_else(|| brand::DEFAULT_CONTROL_HOST.to_string());
        let control_port = opts
            .control_port
            .clone()
            .unwrap_or_else(|| brand::DEFAULT_CONTROL_PORT.to_string());
        let host = opts
            .public_host
            .clone()
            .unwrap_or_else(|| brand::DEFAULT_HOST.to_string());

        let scheme = if opts.control_tls_off { "ws" } else { "wss" };
        let control_url = format!("{}://{}:{}/wormhole", scheme, control_host, control_port);

        // Fall back to a stored key on disk if none was supplied.
        let secret_key = opts.secret_key.clone().or_else(Config::stored_secret_key);

        Ok(Config {
            client_id: ClientId::generate(),
            local_host: opts.local_host,
            use_tls: opts.use_tls,
            control_url,
            host,
            local_port: opts.local_port,
            local_addr,
            sub_domain: opts.sub_domain,
            dashboard_port: opts.dashboard_port,
            verbose: opts.verbose,
            secret_key: secret_key.map(SecretKey),
            control_tls_off: opts.control_tls_off,
            first_run: true,
        })
    }

    /// Persist an authentication key to disk for future use.
    pub fn store_secret_key(key: &str) -> Result<(), String> {
        let settings_dir = dirs::home_dir()
            .map(|h| h.join(brand::SETTINGS_DIR))
            .ok_or_else(|| "Could not find home directory to store token.".to_string())?;
        std::fs::create_dir_all(&settings_dir).map_err(|e| e.to_string())?;
        std::fs::write(settings_dir.join(SECRET_KEY_FILE), key).map_err(|e| e.to_string())?;
        Ok(())
    }

    /// Read a previously stored authentication key from disk, if present.
    pub fn stored_secret_key() -> Option<String> {
        dirs::home_dir()
            .map(|h| h.join(brand::SETTINGS_DIR).join(SECRET_KEY_FILE))
            .and_then(|path| {
                if path.exists() {
                    std::fs::read_to_string(path).ok()
                } else {
                    None
                }
            })
    }

    fn resolve_local_addr(local_host: &str, port: u16) -> Option<SocketAddr> {
        (local_host, port)
            .to_socket_addrs()
            .unwrap_or(vec![].into_iter())
            .next()
    }

    pub fn activation_url(&self, full_hostname: &str) -> String {
        format!(
            "{}://{}",
            if self.control_tls_off {
                "http"
            } else {
                "https"
            },
            full_hostname
        )
    }

    pub fn forward_url(&self) -> String {
        let scheme = if self.use_tls { "https" } else { "http" };
        format!("{}://{}:{}", &scheme, &self.local_host, &self.local_port)
    }
    pub fn ws_forward_url(&self) -> String {
        let scheme = if self.use_tls { "wss" } else { "ws" };
        format!("{}://{}:{}", scheme, &self.local_host, &self.local_port)
    }
}
