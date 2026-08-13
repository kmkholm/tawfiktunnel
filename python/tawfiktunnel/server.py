"""
TawfikTunnel server.

Runs two listeners:

  * a **control** listener that tunnel clients connect to and register on, and
  * a **public HTTP** listener that visitors hit.

A public request is routed to a client by the sub-domain in its `Host` header
(`myapp.example.com` -> client that registered `myapp`), then relayed over that
client's control connection as a multiplexed stream.

Run it on a machine reachable by your users:

    python -m tawfiktunnel serve --http-port 8080 --control-port 9000 \
        --domain tunnel.example.com
"""

import asyncio
import logging
import random
import string

from . import brand, protocol
from .protocol import DATA, END, HELLO, HELLO_ERR, HELLO_OK, PING, PONG

log = logging.getLogger("tawfiktunnel.server")

SUBDOMAIN_ALPHABET = string.ascii_lowercase + string.digits
HEADER_LIMIT = 64 * 1024


def random_subdomain(length: int = 8) -> str:
    return "".join(random.choice(SUBDOMAIN_ALPHABET) for _ in range(length))


def valid_subdomain(name: str) -> bool:
    if not name or len(name) > 63:
        return False
    if name[0] == "-" or name[-1] == "-":
        return False
    return all(c.isalnum() or c == "-" for c in name.lower())


def http_response(status: str, body: str) -> bytes:
    """Minimal HTML response used for server-generated errors."""
    payload = body.encode("utf-8")
    head = (
        f"HTTP/1.1 {status}\r\n"
        f"Content-Type: text/html; charset=utf-8\r\n"
        f"Content-Length: {len(payload)}\r\n"
        f"Server: {brand.PRODUCT_NAME}\r\n"
        f"Connection: close\r\n\r\n"
    )
    return head.encode("utf-8") + payload


def error_page(title: str, detail: str) -> bytes:
    return http_response(
        "404 Not Found",
        f"""<!doctype html><html><head><meta charset="utf-8">
<title>{brand.PRODUCT_NAME}</title><style>
body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;display:grid;
place-items:center;min-height:100vh;margin:0;background:#0f1117;color:#e6e8ee}}
.c{{text-align:center;max-width:460px;padding:30px}}
h1{{font-size:22px;margin:0 0 8px}}p{{color:#9aa1ad;line-height:1.5}}
code{{background:#1b1f2a;padding:2px 6px;border-radius:5px}}</style></head>
<body><div class="c"><h1>{title}</h1><p>{detail}</p>
<p style="font-size:12px;opacity:.6">{brand.PRODUCT_NAME} &middot; {brand.AUTHOR}</p>
</div></body></html>""",
    )


HTTP_METHODS = frozenset(
    ("GET", "POST", "PUT", "DELETE", "HEAD", "OPTIONS", "PATCH", "TRACE", "CONNECT")
)


def printable(text: str, limit: int) -> str:
    """Keep only printable ASCII, so binary data cannot garble a log or a UI."""
    return "".join(c if 32 <= ord(c) < 127 else "." for c in text)[:limit]


def parse_request_line(raw: bytes):
    """
    ('GET', '/path') from a raw HTTP request head.

    A publicly reachable port attracts scanners that speak TLS or other
    protocols at it. Those bytes are not an HTTP request line, so they are
    reported as such instead of being displayed as mojibake.
    """
    try:
        first = raw.split(b"\r\n", 1)[0].decode("latin-1")
    except Exception:
        return "?", "(unreadable request)"
    parts = first.split()
    if len(parts) >= 2 and parts[0].upper() in HTTP_METHODS:
        return parts[0].upper()[:12], printable(parts[1], 200)
    return "?", "(non-HTTP data - probe or scanner)"


def parse_host(raw: bytes):
    """Pull the Host header value out of a raw HTTP request head."""
    try:
        text = raw.decode("latin-1")
    except Exception:
        return None
    for line in text.split("\r\n")[1:]:
        if not line:
            break
        if line.lower().startswith("host:"):
            return line.split(":", 1)[1].strip()
    return None


def subdomain_from_host(host: str, base_domain: str):
    """`myapp.tunnel.example.com:8080` -> `myapp`."""
    if not host:
        return None
    host = host.split(":", 1)[0].lower().rstrip(".")
    base = (base_domain or "").lower().rstrip(".")
    if base and host.endswith("." + base):
        label = host[: -(len(base) + 1)]
    else:
        parts = host.split(".")
        if len(parts) < 2:
            return None
        label = ".".join(parts[:-1])
    label = label.split(".")[0]
    return label or None


class TunnelSession:
    """One connected tunnel client."""

    def __init__(self, subdomain: str, fw: protocol.FrameWriter):
        self.subdomain = subdomain
        self.fw = fw
        # stream id -> writer for the waiting public connection
        self.streams: dict[bytes, asyncio.StreamWriter] = {}

    async def send(self, frame: bytes) -> None:
        await self.fw.send(frame)

    def close_all_streams(self) -> None:
        for writer in list(self.streams.values()):
            try:
                writer.close()
            except Exception:
                pass
        self.streams.clear()


class TunnelServer:
    def __init__(
        self,
        control_port: int = brand.DEFAULT_CONTROL_PORT,
        http_port: int = brand.DEFAULT_HTTP_PORT,
        bind: str = "0.0.0.0",
        domain: str = brand.BASE_DOMAIN,
        auth_key: str | None = None,
        public_scheme: str = "http",
        allow_fallback: bool = False,
        control_bind: str | None = None,
        on_connection=None,
        blocked=None,
    ):
        # Called for every incoming public connection with a dict describing it,
        # so a GUI or CLI can show who is visiting.
        self.on_connection = on_connection
        # Visitor addresses that are refused. Managed with block()/unblock().
        self.blocked: set[str] = set(blocked or ())
        self.control_port = control_port
        self.http_port = http_port
        self.bind = bind
        # The control listener can bind somewhere narrower than the public one.
        # `share` mode uses 127.0.0.1 so the control channel is never exposed to
        # the internet even though the public port is.
        self.control_bind = control_bind if control_bind is not None else bind
        self.domain = domain
        self.auth_key = auth_key
        self.public_scheme = public_scheme
        # When there is no sub-domain to route by (someone browsing a bare IP,
        # for instance) send the request to the only open tunnel. Lets you run a
        # server on a plain VPS with no domain name.
        self.allow_fallback = allow_fallback
        self.sessions: dict[str, TunnelSession] = {}
        self._control = None
        self._public = None

    # --- access control ---------------------------------------------------
    def block(self, address: str) -> bool:
        """Refuse future connections from this visitor address."""
        address = (address or "").strip()
        if not address:
            return False
        self.blocked.add(address)
        log.info("blocked %s", address)
        return True

    def unblock(self, address: str) -> bool:
        """Allow a previously blocked address again."""
        address = (address or "").strip()
        if address in self.blocked:
            self.blocked.discard(address)
            log.info("unblocked %s", address)
            return True
        return False

    def is_blocked(self, address: str) -> bool:
        return address in self.blocked

    def _report(self, **info):
        if self.on_connection is None:
            return
        try:
            self.on_connection(info)
        except Exception:
            log.exception("connection callback failed")

    # --- public URL helper ------------------------------------------------
    def public_url(self, subdomain: str) -> str:
        default_port = 80 if self.public_scheme == "http" else 443
        port = "" if self.http_port == default_port else f":{self.http_port}"
        return f"{self.public_scheme}://{subdomain}.{self.domain}{port}"

    # --- control side -----------------------------------------------------
    async def handle_control(self, reader, writer):
        peer = writer.get_extra_info("peername")
        fw = protocol.FrameWriter(writer)
        session = None
        try:
            msg_type, payload = await protocol.read_frame(reader)
            if msg_type != HELLO:
                await fw.send(
                    protocol.encode_json(HELLO_ERR, {"error": "expected HELLO"})
                )
                return

            hello = protocol.decode_json(payload)

            if self.auth_key and hello.get("key") != self.auth_key:
                log.warning("auth failed from %s", peer)
                await fw.send(
                    protocol.encode_json(
                        HELLO_ERR, {"error": "authentication failed: bad key"}
                    )
                )
                return

            requested = (hello.get("subdomain") or "").strip().lower()
            if requested:
                if not valid_subdomain(requested):
                    await fw.send(
                        protocol.encode_json(
                            HELLO_ERR, {"error": f"invalid subdomain '{requested}'"}
                        )
                    )
                    return
                if requested in self.sessions:
                    await fw.send(
                        protocol.encode_json(
                            HELLO_ERR,
                            {"error": f"subdomain '{requested}' is already in use"},
                        )
                    )
                    return
                subdomain = requested
            else:
                subdomain = random_subdomain()
                while subdomain in self.sessions:
                    subdomain = random_subdomain()

            session = TunnelSession(subdomain, fw)
            self.sessions[subdomain] = session

            url = self.public_url(subdomain)
            await fw.send(
                protocol.encode_json(
                    HELLO_OK,
                    {
                        "subdomain": subdomain,
                        "hostname": f"{subdomain}.{self.domain}",
                        "url": url,
                        "server": brand.PRODUCT_NAME,
                        "version": protocol.PROTOCOL_VERSION,
                    },
                )
            )
            log.info("tunnel open: %s -> %s", url, peer)

            # Relay frames coming back from the client to public sockets.
            while True:
                msg_type, payload = await protocol.read_frame(reader)
                if msg_type == DATA:
                    sid, data = protocol.split_stream(payload)
                    target = session.streams.get(sid)
                    if target is not None and not target.is_closing():
                        target.write(data)
                        try:
                            await target.drain()
                        except Exception:
                            session.streams.pop(sid, None)
                elif msg_type == END:
                    sid, _ = protocol.split_stream(payload)
                    target = session.streams.pop(sid, None)
                    if target is not None:
                        try:
                            if target.can_write_eof():
                                target.write_eof()
                        except Exception:
                            pass
                        target.close()
                elif msg_type == PING:
                    await fw.send(protocol.encode(PONG))
                elif msg_type == PONG:
                    pass
                else:
                    log.debug("ignoring frame type %s from client", msg_type)

        except (asyncio.IncompleteReadError, ConnectionResetError):
            pass
        except protocol.ProtocolError as exc:
            log.warning("protocol error from %s: %s", peer, exc)
        except Exception:
            log.exception("control connection error")
        finally:
            if session is not None:
                self.sessions.pop(session.subdomain, None)
                session.close_all_streams()
                log.info("tunnel closed: %s", session.subdomain)
            fw.close()

    # --- public side ------------------------------------------------------
    async def handle_public(self, reader, writer):
        sid = protocol.new_stream_id()
        session = None
        peer = writer.get_extra_info("peername")
        visitor = peer[0] if peer else "unknown"
        try:
            # Refuse blocked visitors before doing any work for them.
            if self.is_blocked(visitor):
                self._report(visitor=visitor, action="blocked", method="", path="", host="")
                writer.write(
                    http_response(
                        "403 Forbidden",
                        f"<h1>Blocked</h1><p>{brand.PRODUCT_NAME} is not accepting "
                        "requests from your address.</p>",
                    )
                )
                await writer.drain()
                # Consume the request before closing. Closing a socket that still
                # has unread data makes Windows send RST, which would discard the
                # 403 we just wrote and show the visitor a connection error.
                try:
                    await asyncio.wait_for(reader.read(protocol.CHUNK), timeout=0.5)
                except (asyncio.TimeoutError, OSError):
                    pass
                return

            # Read just enough to see the Host header.
            head = b""
            while b"\r\n\r\n" not in head and len(head) < HEADER_LIMIT:
                chunk = await reader.read(protocol.CHUNK)
                if not chunk:
                    break
                head += chunk
            if not head:
                return

            method, path = parse_request_line(head)
            host = parse_host(head)
            self._report(
                visitor=visitor, action="request", method=method, path=path, host=host or ""
            )
            subdomain = subdomain_from_host(host or "", self.domain)
            session = self.sessions.get(subdomain) if subdomain else None

            if session is None and self.allow_fallback and len(self.sessions) == 1:
                session = next(iter(self.sessions.values()))
                log.debug("host %r routed to the only tunnel (%s)", host, session.subdomain)

            if session is None:
                log.info("no tunnel for host %r", host)
                writer.write(
                    error_page(
                        "Tunnel not found",
                        f"No tunnel is registered for <code>{host or 'this host'}</code>. "
                        "Start a client with this sub-domain and try again.",
                    )
                )
                await writer.drain()
                return

            session.streams[sid] = writer
            await session.send(protocol.encode_stream(DATA, sid, head))

            # Pump the rest of the public request (uploads, websockets, ...).
            while True:
                chunk = await reader.read(protocol.CHUNK)
                if not chunk:
                    break
                await session.send(protocol.encode_stream(DATA, sid, chunk))

        except (ConnectionResetError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("public connection error")
        finally:
            if session is not None:
                try:
                    await session.send(protocol.encode_stream(END, sid))
                except Exception:
                    pass
                # Give the client a moment to flush its response, then clean up.
                await asyncio.sleep(0.05)
                session.streams.pop(sid, None)
            try:
                writer.close()
            except Exception:
                pass

    # --- lifecycle --------------------------------------------------------
    async def start(self):
        """
        Bind both listeners, or raise.

        Callers must await this before telling anyone a URL works. Binding used
        to happen inside a fire-and-forget serve_forever() task, so a failure to
        claim the public port (e.g. it was still closing from a previous run)
        was swallowed and the user was handed a dead link.
        """
        # An empty bind (or "*"/"all") means every interface of every family, so
        # the server is reachable over IPv4 *and* IPv6. "0.0.0.0" is IPv4 only.
        def resolve(bind):
            return None if bind in ("", "*", "all", "::") else bind

        try:
            self._control = await asyncio.start_server(
                self.handle_control, resolve(self.control_bind), self.control_port
            )
        except OSError as exc:
            raise OSError(
                f"cannot listen on control port {self.control_port}: {exc}"
            ) from exc

        # control_port=0 means "any free port". The number is an internal detail
        # (the channel is loopback-only), so read back what the OS assigned and
        # let callers point the client at it.
        if self.control_port == 0:
            self.control_port = self._control.sockets[0].getsockname()[1]

        try:
            self._public = await asyncio.start_server(
                self.handle_public, resolve(self.bind), self.http_port
            )
        except OSError as exc:
            self._control.close()
            raise OSError(
                f"cannot listen on public port {self.http_port}: {exc}"
            ) from exc

        log.info("%s server v%s", brand.PRODUCT_NAME, brand.VERSION)
        log.info("  control : %s:%s", self.control_bind, self.control_port)
        log.info("  public  : %s:%s  (domain *.%s)", self.bind, self.http_port, self.domain)
        if self.auth_key:
            log.info("  auth    : key required")
        return self

    async def serve_forever(self):
        if self._control is None or self._public is None:
            await self.start()
        async with self._control, self._public:
            await asyncio.gather(
                self._control.serve_forever(), self._public.serve_forever()
            )


async def run_server(**kwargs):
    await TunnelServer(**kwargs).serve_forever()
