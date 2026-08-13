"""
Central branding for TawfikTunnel.

Everything user-facing (product name, author, default server) lives here, so the
product can be renamed or re-pointed at a different server by editing one file.
"""

PRODUCT_NAME = "TawfikTunnel"
PRODUCT_SLUG = "tawfiktunnel"
VERSION = "1.0.0"

AUTHOR = "Dr. Mohammed Tawfik"
AUTHOR_EMAIL = "kmkhol01@gmail.com"
HOMEPAGE = "https://github.com/mohammed-tawfik/tawfiktunnel"

TAGLINE = "Expose your local server with a public URL"

# --- Default server the client connects to -------------------------------
# Point these at your own machine/VPS running `tawfiktunnel serve`.
DEFAULT_SERVER_HOST = "localhost"
DEFAULT_CONTROL_PORT = 9000  # control channel (client <-> server)
DEFAULT_HTTP_PORT = 8080  # public HTTP port visitors hit

# Base domain the server serves tunnels under. Public URLs look like
# http://<subdomain>.<BASE_DOMAIN>:<http port>
BASE_DOMAIN = "localhost"

# Where the auth key / settings are stored.
SETTINGS_DIR = ".tawfiktunnel"
