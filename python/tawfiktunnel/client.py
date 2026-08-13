"""
TawfikTunnel client.

Connects out to a TawfikTunnel server, registers a sub-domain, and forwards the
traffic the server sends down to a local port. Each public connection arrives as
a stream; the client opens a matching TCP connection to the local service and
relays bytes both ways.
"""

import asyncio
import logging
import socket
import ssl as ssl_module
from dataclasses import dataclass, field
from socket import gaierror as socket_gaierror
from typing import Callable, Optional

from . import brand, protocol
from .protocol import DATA, END, HELLO, HELLO_ERR, HELLO_OK, PING, PONG

log = logging.getLogger("tawfiktunnel.client")

# Give up on a local connection that never establishes, so one bad stream
# cannot linger forever.
LOCAL_CONNECT_TIMEOUT = 10.0


class TunnelError(Exception):
    """The server refused the tunnel (auth failure, subdomain taken, ...)."""


@dataclass
class ClientOptions:
    """Everything needed to open a tunnel."""

    local_port: int = 8000
    local_host: str = "localhost"
    subdomain: Optional[str] = None
    key: Optional[str] = None
    server_host: str = brand.DEFAULT_SERVER_HOST
    control_port: int = brand.DEFAULT_CONTROL_PORT
    use_tls: bool = False  # TLS on the control channel
    insecure: bool = False  # skip certificate verification
    reconnect: bool = True
    verbose: bool = False
    extra: dict = field(default_factory=dict)


class LocalTarget:
    """
    The local service's address, resolved once and remembered.

    Resolving per stream is not just wasteful, it is slow in a specific and
    surprising way: on Windows `open_connection("localhost", 8000)` takes ~2
    seconds while `open_connection("127.0.0.1", 8000)` takes ~2 milliseconds.
    A dev server usually binds IPv4 only, so we try IPv4 candidates first and
    then stick to whichever address actually accepted a connection.
    """

    def __init__(self, host: str, port: int):
        self.host = host
        self.port = port
        self._candidates = None
        self._preferred = None
        self._lock = asyncio.Lock()

    async def _resolve(self):
        infos = await asyncio.get_event_loop().getaddrinfo(
            self.host, self.port, type=socket.SOCK_STREAM
        )
        # IPv4 first: local dev servers commonly listen on 0.0.0.0 only.
        infos.sort(key=lambda info: 0 if info[0] == socket.AF_INET else 1)
        seen, candidates = set(), []
        for family, _type, _proto, _canon, sockaddr in infos:
            key = (family, sockaddr[0], sockaddr[1])
            if key not in seen:
                seen.add(key)
                candidates.append((family, sockaddr[0], sockaddr[1]))
        return candidates

    async def connect(self, timeout: float):
        async with self._lock:
            if self._candidates is None:
                self._candidates = await self._resolve()

        order = list(self._candidates)
        if self._preferred in order:
            order.remove(self._preferred)
            order.insert(0, self._preferred)

        last_error = None
        for candidate in order:
            family, host, port = candidate
            try:
                pair = await asyncio.wait_for(
                    asyncio.open_connection(host, port, family=family), timeout=timeout
                )
                self._preferred = candidate
                return pair
            except (OSError, asyncio.TimeoutError) as exc:
                last_error = exc
        raise last_error or OSError(f"cannot resolve {self.host}:{self.port}")

    def describe(self) -> str:
        if self._preferred:
            return f"{self._preferred[1]}:{self._preferred[2]}"
        return f"{self.host}:{self.port}"


class LocalStream:
    """
    One public connection, mapped to one connection to the local service.

    The relay loop only ever calls the synchronous `feed`/`feed_eof`/`close`
    methods, so nothing it does can block the other streams. All the awaiting
    (connect, read, write) happens inside this object's own task.
    """

    def __init__(self, sid: bytes, options: "ClientOptions", fw, emit, target: "LocalTarget"):
        self.sid = sid
        self.options = options
        self.fw = fw
        self.emit = emit
        self.target = target
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.task: Optional[asyncio.Task] = None
        self._writer: Optional[asyncio.StreamWriter] = None

    # --- called from the relay loop (never blocks) -----------------------
    def feed(self, data: bytes) -> None:
        self.inbox.put_nowait(data)

    def feed_eof(self) -> None:
        self.inbox.put_nowait(None)

    def close(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass

    def start(self, on_done) -> None:
        self.task = asyncio.create_task(self._run())
        self.task.add_done_callback(lambda _t: on_done())

    # --- the stream's own task -------------------------------------------
    async def _run(self):
        opts = self.options
        try:
            try:
                reader, writer = await self.target.connect(LOCAL_CONNECT_TIMEOUT)
            except (OSError, asyncio.TimeoutError) as exc:
                log.warning(
                    "cannot reach local service %s:%s (%s)",
                    opts.local_host, opts.local_port, exc,
                )
                self.emit(
                    "local_error",
                    message=(
                        f"Cannot reach {opts.local_host}:{opts.local_port} - "
                        "is your local server running?"
                    ),
                )
                await self._safe_end()
                return

            self._writer = writer
            upstream = asyncio.create_task(self._pump_up(reader))
            try:
                await self._pump_down(writer)
            finally:
                await upstream
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("stream %s failed", protocol.sid_str(self.sid))
            await self._safe_end()
        finally:
            if self._writer is not None:
                try:
                    self._writer.close()
                except Exception:
                    pass

    async def _pump_down(self, writer: asyncio.StreamWriter):
        """Queued bytes from the tunnel -> the local service."""
        while True:
            item = await self.inbox.get()
            if item is None:  # public side finished sending
                try:
                    if writer.can_write_eof():
                        writer.write_eof()
                except Exception:
                    pass
                return
            try:
                writer.write(item)
                await writer.drain()
            except (ConnectionResetError, OSError):
                return

    async def _pump_up(self, reader: asyncio.StreamReader):
        """The local service's response -> back through the tunnel."""
        try:
            while True:
                chunk = await reader.read(protocol.CHUNK)
                if not chunk:
                    break
                await self.fw.send(protocol.encode_stream(DATA, self.sid, chunk))
        except (ConnectionResetError, OSError):
            pass
        finally:
            await self._safe_end()
            # Local service is done: stop waiting for more inbound data.
            self.inbox.put_nowait(None)

    async def _safe_end(self):
        try:
            await self.fw.send(protocol.encode_stream(END, self.sid))
        except Exception:
            pass


class TunnelClient:
    """
    Runs a tunnel until cancelled or stopped.

    `on_event(name, info)` is called with lifecycle updates so a GUI or CLI can
    display them: "connecting", "connected", "request", "disconnected", "error".
    """

    def __init__(
        self,
        options: ClientOptions,
        on_event: Optional[Callable[[str, dict], None]] = None,
    ):
        self.options = options
        self.on_event = on_event or (lambda name, info: None)
        self._streams: dict[bytes, LocalStream] = {}
        self._target = LocalTarget(options.local_host, options.local_port)
        self._stop = asyncio.Event()
        self.public_url: Optional[str] = None
        self.request_count = 0

    # --- helpers ----------------------------------------------------------
    def _emit(self, name: str, **info):
        try:
            self.on_event(name, info)
        except Exception:
            log.exception("event handler raised")

    def stop(self):
        """Ask the client to shut down."""
        self._stop.set()

    def _explain(self, exc: Exception) -> str:
        """Turn a connection failure into something a user can act on."""
        opts = self.options
        where = f"{opts.server_host}:{opts.control_port}"

        if isinstance(exc, ssl_module.SSLError):
            return (
                f"TLS handshake with {where} failed ({exc.__class__.__name__}). "
                "If the server is not using TLS, turn TLS off."
            )
        if isinstance(exc, ConnectionRefusedError):
            return f"Connection refused by {where} - is the tunnel server running?"
        if isinstance(exc, ConnectionResetError):
            hint = " The server may not be speaking TLS - try turning TLS off." if opts.use_tls else ""
            return f"Connection to {where} was reset.{hint}"
        if isinstance(exc, asyncio.IncompleteReadError):
            return f"{where} closed the connection unexpectedly."
        if isinstance(exc, socket_gaierror):
            return f"Cannot resolve host '{opts.server_host}'."
        return str(exc) or f"{exc.__class__.__name__} while talking to {where}"

    # --- main loop --------------------------------------------------------
    async def run(self):
        attempt = 0
        while not self._stop.is_set():
            attempt += 1
            try:
                await self._run_once()
                if not self.options.reconnect or self._stop.is_set():
                    return
                delay = 3
            except TunnelError as exc:
                # Server refused us: retrying will not help.
                self._emit("error", message=str(exc), fatal=True)
                return
            except asyncio.CancelledError:
                raise
            except (OSError, protocol.ProtocolError, asyncio.IncompleteReadError) as exc:
                self._emit("error", message=self._explain(exc), fatal=False)
                if not self.options.reconnect or self._stop.is_set():
                    return
                delay = min(2 ** min(attempt, 4), 15)
            self._emit("reconnecting", seconds=delay)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
                return  # stop was requested during the wait
            except asyncio.TimeoutError:
                pass

    async def _run_once(self):
        opts = self.options
        self._emit("connecting", host=opts.server_host, port=opts.control_port)

        ssl_ctx = None
        if opts.use_tls:
            ssl_ctx = ssl_module.create_default_context()
            if opts.insecure:
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl_module.CERT_NONE

        reader, writer = await asyncio.open_connection(
            opts.server_host, opts.control_port, ssl=ssl_ctx
        )
        fw = protocol.FrameWriter(writer)

        try:
            await fw.send(
                protocol.encode_json(
                    HELLO,
                    {
                        "subdomain": opts.subdomain or None,
                        "key": opts.key or None,
                        "version": protocol.PROTOCOL_VERSION,
                        "client": f"{brand.PRODUCT_NAME}/{brand.VERSION}",
                    },
                )
            )

            msg_type, payload = await protocol.read_frame(reader)
            if msg_type == HELLO_ERR:
                raise TunnelError(
                    protocol.decode_json(payload).get("error", "connection refused")
                )
            if msg_type != HELLO_OK:
                raise protocol.ProtocolError(
                    f"unexpected handshake frame {protocol.TYPE_NAMES.get(msg_type, msg_type)}"
                )

            info = protocol.decode_json(payload)
            self.public_url = info.get("url")
            self._emit(
                "connected",
                url=info.get("url"),
                subdomain=info.get("subdomain"),
                hostname=info.get("hostname"),
                forward_to=f"http://{opts.local_host}:{opts.local_port}",
            )
            log.info("tunnel live: %s -> %s:%s", info.get("url"), opts.local_host, opts.local_port)

            keepalive = asyncio.create_task(self._keepalive(fw))
            try:
                await self._relay(reader, fw)
            finally:
                keepalive.cancel()
        finally:
            for stream in list(self._streams.values()):
                stream.close()
            self._streams.clear()
            fw.close()
            self._emit("disconnected", requested=self._stop.is_set())

    async def _keepalive(self, fw: protocol.FrameWriter):
        try:
            while True:
                await asyncio.sleep(protocol.PING_INTERVAL)
                await fw.send(protocol.encode(PING))
        except (asyncio.CancelledError, OSError):
            pass

    async def _relay(self, reader, fw: protocol.FrameWriter):
        """Read frames from the server and drive local connections."""
        stopper = asyncio.create_task(self._stop.wait())
        try:
            while True:
                frame_task = asyncio.create_task(protocol.read_frame(reader))
                done, _ = await asyncio.wait(
                    {frame_task, stopper}, return_when=asyncio.FIRST_COMPLETED
                )
                if stopper in done:
                    frame_task.cancel()
                    return
                msg_type, payload = frame_task.result()

                if msg_type == DATA:
                    sid, data = protocol.split_stream(payload)
                    stream = self._streams.get(sid)
                    if stream is None:
                        # Hand the stream to its own task. Connecting to the
                        # local service must never happen inline here: a slow
                        # or hanging connect would stall every other stream.
                        stream = LocalStream(
                            sid, self.options, fw, self._emit, self._target
                        )
                        self._streams[sid] = stream
                        stream.start(on_done=lambda s=sid: self._streams.pop(s, None))
                        self.request_count += 1
                        self._emit("request", count=self.request_count)
                    if data:
                        stream.feed(data)

                elif msg_type == END:
                    sid, _ = protocol.split_stream(payload)
                    stream = self._streams.get(sid)
                    if stream is not None:
                        stream.feed_eof()

                elif msg_type == PING:
                    await fw.send(protocol.encode(PONG))
                elif msg_type == PONG:
                    pass
                else:
                    log.debug("ignoring frame %s", msg_type)
        finally:
            stopper.cancel()


async def run_client(options: ClientOptions, on_event=None):
    client = TunnelClient(options, on_event)
    await client.run()
    return client
