"""
TawfikTunnel command line interface.

    python -m tawfiktunnel --port 8000              # open a tunnel
    python -m tawfiktunnel serve                    # run a tunnel server
    python -m tawfiktunnel gui                      # launch the desktop app
    python -m tawfiktunnel set-auth --key KEY       # save a key for later
"""

import argparse
import asyncio
import logging
import os
import sys

from . import brand
from .client import ClientOptions, TunnelClient

KEY_FILE = "key.token"


# --- stored key ----------------------------------------------------------
def settings_dir() -> str:
    return os.path.join(os.path.expanduser("~"), brand.SETTINGS_DIR)


def save_key(key: str) -> str:
    path = os.path.join(settings_dir(), KEY_FILE)
    os.makedirs(settings_dir(), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(key.strip())
    return path


def load_key():
    path = os.path.join(settings_dir(), KEY_FILE)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip() or None
        except OSError:
            return None
    return None


# --- pretty output -------------------------------------------------------
def enable_windows_ansi() -> bool:
    """
    Turn on ANSI escape handling for a Windows console.

    A console started by double-clicking a .bat (which is how most people launch
    this) does not interpret escape sequences unless the program asks it to, so
    the banner printed literal "[1mTawfikTunnel[0m" instead of bold text.
    Returns True if the console will now render colour.
    """
    if os.name != "nt":
        return True
    import ctypes

    ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
    STD_ERROR_HANDLE = -12
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(STD_ERROR_HANDLE)
        if handle in (0, -1):
            return False
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False        # not a real console (redirected to a file/pipe)
        if mode.value & ENABLE_VIRTUAL_TERMINAL_PROCESSING:
            return True
        return bool(
            kernel32.SetConsoleMode(
                handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING
            )
        )
    except Exception:
        return False


def supports_colour() -> bool:
    # sys.stderr is None under pythonw.exe (the windowed interpreter used to
    # launch the GUI), so every access here has to tolerate that.
    stream = sys.stderr
    if stream is None or not hasattr(stream, "isatty"):
        return False
    try:
        if not stream.isatty() or os.environ.get("NO_COLOR") is not None:
            return False
    except (ValueError, OSError):
        return False
    # A tty that cannot render escapes would print them as visible junk.
    return enable_windows_ansi()


def supports_unicode() -> bool:
    """Legacy Windows consoles (cp1252/cp437) cannot print box/arrow glyphs."""
    encoding = getattr(sys.stderr, "encoding", None) or "ascii"
    try:
        "●→✗".encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


# Glyphs, with ASCII fallbacks for legacy Windows consoles.
if supports_unicode():
    GLYPH = {"dot": "●", "arrow": "→", "cross": "✗", "bang": "!", "ellipsis": "..."}
else:
    GLYPH = {"dot": "*", "arrow": "->", "cross": "x", "bang": "!", "ellipsis": "..."}


def emit(text: str) -> None:
    """
    Write to stderr, tolerating a console that isn't there or can't encode.

    Under pythonw.exe there is no stderr at all, so this becomes a no-op rather
    than an AttributeError that would kill the GUI at startup.
    """
    stream = sys.stderr
    if stream is None:
        return
    try:
        print(text, file=stream)
    except UnicodeEncodeError:
        encoding = getattr(stream, "encoding", None) or "ascii"
        try:
            print(text.encode(encoding, "replace").decode(encoding), file=stream)
        except Exception:
            pass
    except (ValueError, OSError):
        pass


class Style:
    def __init__(self, enabled: bool):
        self.enabled = enabled

    def _wrap(self, code, text):
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, t):
        return self._wrap("1", t)

    def green(self, t):
        return self._wrap("32", t)

    def cyan(self, t):
        return self._wrap("36", t)

    def yellow(self, t):
        return self._wrap("33", t)

    def red(self, t):
        return self._wrap("31", t)

    def dim(self, t):
        return self._wrap("2", t)


def banner(style: Style) -> str:
    return (
        f"\n  {style.bold(brand.PRODUCT_NAME)} {style.dim('v' + brand.VERSION)}\n"
        f"  {style.dim(brand.TAGLINE)}\n"
        f"  {style.dim('by ' + brand.AUTHOR)}\n"
    )


def make_event_printer(style: Style):
    def printer(name: str, info: dict):
        if name == "connecting":
            emit(
                f"  {style.dim('connecting to')} {info['host']}:{info['port']} "
                f"{GLYPH['ellipsis']}"
            )
        elif name == "connected":
            emit(f"\n  {style.green(GLYPH['dot'] + ' Tunnel is live')}\n")
            emit(f"    {style.bold('Public URL')}   {style.cyan(info['url'])}")
            emit(f"    {style.bold('Forwarding')}   {info['forward_to']}")
            emit(f"\n  {style.dim('Press Ctrl+C to stop.')}\n")
        elif name == "request":
            emit(f"  {style.dim(GLYPH['arrow'] + ' request #' + str(info['count']))}")
        elif name == "local_error":
            emit(f"  {style.yellow(GLYPH['bang'] + ' ' + info['message'])}")
        elif name == "error":
            emit(f"  {style.red(GLYPH['cross'] + ' ' + info['message'])}")
        elif name == "reconnecting":
            emit(
                f"  {style.yellow('reconnecting in ' + str(info['seconds']) + 's ' + GLYPH['ellipsis'])}"
            )
        elif name == "disconnected" and not info.get("requested"):
            emit(f"  {style.dim('disconnected')}")

    return printer


# --- argument parsing ----------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=brand.PRODUCT_SLUG,
        description=f"{brand.PRODUCT_NAME} - {brand.TAGLINE}. By {brand.AUTHOR}.",
    )
    parser.add_argument("--version", action="version", version=f"{brand.PRODUCT_NAME} {brand.VERSION}")
    parser.add_argument("-v", "--verbose", action="store_true", help="verbose logging")

    # Client options (the default command).
    parser.add_argument("-p", "--port", type=int, default=8000, help="local port to expose (default: 8000)")
    parser.add_argument("--host", default="localhost", help="local host to forward to (default: localhost)")
    parser.add_argument("-s", "--subdomain", help="request a specific sub-domain")
    parser.add_argument("-k", "--key", help="authentication key")
    parser.add_argument("--server", default=brand.DEFAULT_SERVER_HOST, help="tunnel server host")
    parser.add_argument("--control-port", type=int, default=brand.DEFAULT_CONTROL_PORT, help="tunnel server control port")
    parser.add_argument("--tls", action="store_true", help="use TLS for the control channel")
    parser.add_argument("--insecure", action="store_true", help="skip TLS certificate verification")
    parser.add_argument("--no-reconnect", action="store_true", help="exit instead of reconnecting")

    sub = parser.add_subparsers(dest="command")

    share = sub.add_parser(
        "share",
        help="get a FREE public URL with no domain, no VPS and no port forwarding "
        "(uses your IPv6 address + free wildcard DNS)",
    )
    share.add_argument("-p", "--port", type=int, default=8000, help="local port to share")
    share.add_argument("--host", default="localhost", help="local host to forward to")
    share.add_argument("-s", "--subdomain", help="sub-domain label (default: random)")
    share.add_argument("--http-port", type=int, default=8080, help="public port to listen on")
    share.add_argument(
        "--control-port",
        type=int,
        default=0,
        help="internal control port (default: any free port, so several tunnels "
        "can run at once)",
    )
    share.add_argument(
        "--no-check",
        action="store_true",
        help="skip the external reachability check (it discloses the URL to a "
        "public reader service)",
    )
    share.add_argument("-v", "--verbose", action="store_true", help="verbose logging")

    relay = sub.add_parser(
        "relay",
        help="public link that works on EVERY device (IPv4 too), via a free "
        "third-party relay - no router setup needed",
    )
    relay.add_argument("-p", "--port", type=int, default=8000, help="local port to expose")
    relay.add_argument(
        "--provider",
        default="localhost.run",
        choices=["localhost.run", "serveo"],
        help="which free relay to use (default: localhost.run)",
    )
    relay.add_argument("-s", "--subdomain", help="preferred sub-domain (serveo only)")
    relay.add_argument("--no-qr", action="store_true", help="do not draw the QR code")
    relay.add_argument(
        "--no-verify",
        action="store_true",
        help="do not load the link to confirm it actually works before announcing it",
    )
    relay.add_argument(
        "--no-reconnect",
        action="store_true",
        help="exit when the link drops instead of reconnecting",
    )
    relay.add_argument(
        "--no-fallback",
        action="store_true",
        help="do not try other relays if the chosen one is unreachable",
    )
    relay.add_argument("-v", "--verbose", action="store_true", help="verbose logging")

    srv = sub.add_parser("serve", help="run a TawfikTunnel server")
    srv.add_argument("--http-port", type=int, default=brand.DEFAULT_HTTP_PORT, help="public HTTP port")
    srv.add_argument("--control-port", type=int, default=brand.DEFAULT_CONTROL_PORT, help="control port for clients")
    srv.add_argument("--bind", default="0.0.0.0", help="address to bind (default: 0.0.0.0)")
    srv.add_argument("--domain", default=brand.BASE_DOMAIN, help="base domain for tunnels")
    srv.add_argument("--auth-key", help="require this key from clients")
    srv.add_argument("--public-scheme", default="http", choices=["http", "https"], help="scheme used in public URLs")
    srv.add_argument(
        "--fallback",
        action="store_true",
        help="if a request has no matching sub-domain, send it to the only open "
        "tunnel (use this to serve from a bare IP with no domain name)",
    )
    srv.add_argument("-v", "--verbose", action="store_true", help="verbose logging")

    sub.add_parser("gui", help="launch the desktop app")

    auth = sub.add_parser("set-auth", help="save an authentication key")
    auth.add_argument("-k", "--key", required=True, help="the key to store")

    return parser


# --- entrypoint ----------------------------------------------------------
def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    level = logging.DEBUG if args.verbose else logging.INFO
    if sys.stderr is None:
        # Windowed interpreter (pythonw): nowhere to log to.
        logging.basicConfig(level=level, handlers=[logging.NullHandler()])
    else:
        logging.basicConfig(
            level=level, format="%(levelname)-7s %(name)s: %(message)s"
        )
    if not args.verbose:
        logging.getLogger("tawfiktunnel.client").setLevel(logging.WARNING)

    style = Style(supports_colour())

    if args.command == "set-auth":
        path = save_key(args.key)
        print(f"Authentication key saved to {path}")
        return 0

    if args.command == "gui":
        try:
            from .gui import main as gui_main
        except ImportError as exc:
            # Tkinter is part of the standard library but Debian/Ubuntu package
            # it separately, so `python3` alone cannot open the desktop app.
            # A bare ModuleNotFoundError traceback tells the user nothing.
            if "tkinter" not in str(exc).lower():
                raise
            emit("")
            emit("  The desktop app needs Tkinter, which your Python is missing.")
            emit("")
            emit("    Ubuntu / Debian : sudo apt install python3-tk")
            emit("    Fedora / RHEL   : sudo dnf install python3-tkinter")
            emit("    Arch            : sudo pacman -S tk")
            emit("    Windows / macOS : reinstall Python from python.org")
            emit("")
            emit("  The terminal version needs nothing extra, for example:")
            emit(f"    {brand.PRODUCT_SLUG} relay --port 8000")
            emit("")
            return 1

        return gui_main()

    if args.command == "relay":
        from .relay import run_relay

        emit(banner(style))
        try:
            asyncio.run(
                run_relay(
                    local_port=args.port,
                    provider=args.provider,
                    subdomain=args.subdomain,
                    printer=emit,
                    reconnect=not args.no_reconnect,
                    fallback=not args.no_fallback,
                    show_qr=not args.no_qr,
                    do_verify=not args.no_verify,
                )
            )
        except KeyboardInterrupt:
            emit(f"\n  {style.dim('relay closed.')}")
        return 0

    if args.command == "share":
        from .share import run_share

        emit(banner(style))
        try:
            asyncio.run(
                run_share(
                    local_port=args.port,
                    local_host=args.host,
                    subdomain=args.subdomain,
                    http_port=args.http_port,
                    control_port=args.control_port,
                    check=not args.no_check,
                    printer=emit,
                )
            )
        except KeyboardInterrupt:
            emit(f"\n  {style.dim('stopped sharing.')}")
        return 0

    if args.command == "serve":
        from .server import TunnelServer

        server = TunnelServer(
            control_port=args.control_port,
            http_port=args.http_port,
            bind=args.bind,
            domain=args.domain,
            auth_key=args.auth_key,
            public_scheme=args.public_scheme,
            allow_fallback=args.fallback,
        )
        emit(banner(style))
        try:
            asyncio.run(server.serve_forever())
        except KeyboardInterrupt:
            print("\n  server stopped.", file=sys.stderr)
        return 0

    # Default: run the client.
    options = ClientOptions(
        local_port=args.port,
        local_host=args.host,
        subdomain=args.subdomain,
        key=args.key or load_key(),
        server_host=args.server,
        control_port=args.control_port,
        use_tls=args.tls,
        insecure=args.insecure,
        reconnect=not args.no_reconnect,
        verbose=args.verbose,
    )

    emit(banner(style))
    client = TunnelClient(options, make_event_printer(style))

    async def runner():
        task = asyncio.create_task(client.run())
        try:
            await task
        except asyncio.CancelledError:
            pass

    try:
        asyncio.run(runner())
    except KeyboardInterrupt:
        print(f"\n  {style.dim('tunnel closed.')}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
