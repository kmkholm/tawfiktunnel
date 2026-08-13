"""
End-to-end tests for TawfikTunnel.

Spins up a real tunnel server, a real local HTTP service, and a real client in
one process, then drives traffic through the public port and asserts on what
comes out the other side. No third-party packages required.

    python -m tests.test_e2e          (from the `python/` directory)
"""

import asyncio
import contextlib
import socket
import sys

from tawfiktunnel.client import ClientOptions, TunnelClient, TunnelError
from tawfiktunnel.server import TunnelServer, subdomain_from_host

PASS, FAIL = [], []


def check(name: str, ok: bool, detail: str = ""):
    (PASS if ok else FAIL).append(name)
    mark = "PASS" if ok else "FAIL"
    line = f"  [{mark}] {name}"
    if detail and not ok:
        line += f"\n         {detail}"
    print(line)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --- a tiny local service to expose ------------------------------------
async def start_local_service(port: int, body: bytes = b"hello from local"):
    """Minimal HTTP/1.1 server that answers every request."""

    async def handle(reader, writer):
        try:
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = await reader.read(4096)
                if not chunk:
                    return
                data += chunk
            path = data.split(b" ")[1] if b" " in data else b"/"
            payload = body if path != b"/big" else b"x" * 200_000
            writer.write(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: text/plain\r\n"
                b"Content-Length: " + str(len(payload)).encode() + b"\r\n"
                b"Connection: close\r\n\r\n" + payload
            )
            await writer.drain()
        except (ConnectionResetError, OSError):
            pass
        finally:
            with contextlib.suppress(Exception):
                writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", port)


# --- helpers ------------------------------------------------------------
async def http_get(port: int, path: str, host_header: str, timeout=10.0):
    """Raw HTTP GET against the public port, returning (status_line, body)."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        writer.write(
            f"GET {path} HTTP/1.1\r\nHost: {host_header}\r\n"
            f"User-Agent: tawfiktunnel-test\r\nConnection: close\r\n\r\n".encode()
        )
        await writer.drain()
        data = b""
        deadline = asyncio.get_event_loop().time() + timeout
        while True:
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                break
            try:
                chunk = await asyncio.wait_for(reader.read(65536), timeout=remaining)
            except asyncio.TimeoutError:
                break
            if not chunk:
                break
            data += chunk
    finally:
        with contextlib.suppress(Exception):
            writer.close()

    head, _, body = data.partition(b"\r\n\r\n")
    status = head.split(b"\r\n")[0].decode("latin-1") if head else ""
    return status, body


async def wait_connected(client: TunnelClient, timeout=10.0):
    """Wait until the client reports a public URL."""
    for _ in range(int(timeout * 20)):
        if client.public_url:
            return client.public_url
        await asyncio.sleep(0.05)
    return None


# --- the test suite ------------------------------------------------------
async def main():
    print("\nTawfikTunnel end-to-end tests\n" + "-" * 40)

    control_port, http_port, local_port = free_port(), free_port(), free_port()

    # Unit-ish check on host routing before any I/O.
    check(
        "routes sub-domain from Host header",
        subdomain_from_host("myapp.localhost:8080", "localhost") == "myapp"
        and subdomain_from_host("a.tunnel.example.com", "tunnel.example.com") == "a"
        and subdomain_from_host("localhost:8080", "localhost") is None,
    )

    # A port that is already taken must fail loudly at startup. This used to be
    # swallowed by a fire-and-forget task, so the user got a URL for a port the
    # server never actually held.
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    taken = blocker.getsockname()[1]
    clash = TunnelServer(control_port=free_port(), http_port=taken, bind="127.0.0.1")
    raised = None
    try:
        await clash.start()
    except OSError as exc:
        raised = exc
    blocker.close()
    check(
        "refuses to start when the public port is taken",
        raised is not None and "public port" in str(raised),
        f"raised={raised!r}",
    )

    # Relay mode: verify the command it builds and the URL it recognises,
    # without opening a connection to anybody else's server.
    from tawfiktunnel import relay

    command = relay.build_command(8000, "localhost.run")
    check(
        "relay builds the right ssh command",
        command[0] == "ssh"
        and "-R" in command
        and "80:127.0.0.1:8000" in command
        and command[-1] == "nokey@localhost.run",
        f"command={command}",
    )
    # Forwarding to the NAME "localhost" silently breaks the tunnel on Windows:
    # it resolves to ::1 first, dev servers bind IPv4 only, and the visitor gets
    # a connection that closes at once while the link still looks alive.
    check(
        "relay never forwards to the name 'localhost'",
        all(
            "localhost:" not in part
            for provider in relay.PROVIDERS
            for part in relay.build_command(8000, provider)[:-1]
        ),
        f"commands={[relay.build_command(8000, p) for p in relay.PROVIDERS]}",
    )
    check(
        "relay finds the public URL in provider output",
        relay.find_url(
            "2b9f1c4a7e.lhr.life tunneled with tls termination, https://2b9f1c4a7e.lhr.life",
            "localhost.run",
        )
        == "https://2b9f1c4a7e.lhr.life"
        and relay.find_url("Forwarding HTTP traffic from https://x1.serveo.net", "serveo")
        == "https://x1.serveo.net",
    )
    check(
        "relay does not mistake an error for a URL",
        relay.find_url("Permission denied (publickey).", "localhost.run") is None,
    )

    # The QR encoder is generated locally (no online QR service), so its output
    # is worth guarding. These are structural invariants of a real QR symbol; the
    # actual data bits were verified once against the reference `qrcode` library.
    from tawfiktunnel import qr

    sample = "https://2b9f1c4a7e.lhr.life"
    m = qr.matrix(sample)
    size = len(m) if m else 0
    check("qr encodes a tunnel URL", m is not None and size == 25, f"size={size}")

    def is_finder(mat, r, c):
        want = [
            [1, 1, 1, 1, 1, 1, 1],
            [1, 0, 0, 0, 0, 0, 1],
            [1, 0, 1, 1, 1, 0, 1],
            [1, 0, 1, 1, 1, 0, 1],
            [1, 0, 1, 1, 1, 0, 1],
            [1, 0, 0, 0, 0, 0, 1],
            [1, 1, 1, 1, 1, 1, 1],
        ]
        return all(mat[r + i][c + j] == want[i][j] for i in range(7) for j in range(7))

    check(
        "qr has all three finder patterns",
        m is not None
        and is_finder(m, 0, 0)
        and is_finder(m, 0, size - 7)
        and is_finder(m, size - 7, 0),
    )
    check(
        "qr timing patterns alternate",
        m is not None and all(m[6][i] == (1 if i % 2 == 0 else 0) for i in range(8, size - 8)),
    )
    check("qr refuses data that is too long", qr.matrix("x" * 200) is None)

    # The Start/Stop button once got pushed off the bottom of the window when the
    # QR panel opened, leaving a live tunnel with no visible way to stop it. It
    # is now pinned above the footer; this checks it stays on screen in the worst
    # case (QR open, list full, window at its minimum size).
    try:
        import tkinter as _tk

        from tawfiktunnel.gui import TunnelApp

        _root = _tk.Tk()
        # The window has to stay mapped or Tk never lays the widgets out and
        # every position reads back as 1px. Make it invisible instead of hiding
        # it, so the check sees real geometry without flashing on screen.
        try:
            _root.attributes("-alpha", 0.0)
        except _tk.TclError:
            pass
        _app = TunnelApp(_root)
        _app.relay_mode.set(True)
        _app._on_mode_change()
        _app._show_url("https://2b9f1c4a7e.lhr.life", "Reaches localhost:8000")
        _app._toggle_qr()
        for i in range(25):
            _app._add_visitor({"visitor": f"2001:db8::{i}", "method": "GET", "path": "/"})
        _app.error_label.configure(text="x" * 180)     # worst case: wrapped error
        _root.geometry(f"560x{_root.minsize()[1]}")    # and the smallest allowed
        _root.update_idletasks()
        _root.update()

        _height = _root.winfo_height()
        _clipped = []
        for _name, _widget in (
            ("start/stop button", _app.toggle),
            ("visitor list", _app.visitors),
            ("block buttons", _app.visitor_actions),
            ("footer", _app.counter),
        ):
            _top = _widget.winfo_rooty() - _root.winfo_rooty()
            _bottom = _top + _widget.winfo_height()
            if not (_widget.winfo_ismapped() and _top >= 0 and _bottom <= _height):
                _clipped.append(_name)
        check(
            "every control stays on screen at the minimum window size",
            not _clipped,
            f"clipped: {_clipped} (window {_height}px)",
        )
        _root.destroy()
    except Exception as exc:            # no display (headless CI), or no Tkinter
        print(f"  [SKIP] GUI layout check ({type(exc).__name__})")

    # The whole selling point is "no pip install". A stray third-party import
    # would break that silently for anyone running from a clean Python.
    import pathlib
    import sys as _sys

    stdlib = set(_sys.stdlib_module_names)
    package_dir = pathlib.Path(__file__).resolve().parent.parent / "tawfiktunnel"
    outside = set()
    for source in package_dir.glob("*.py"):
        for line in source.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            root = ""
            if line.startswith("import "):
                root = line[7:].split()[0].split(".")[0].split(",")[0]
            elif line.startswith("from ") and " import " in line:
                root = line[5:].split(" import ")[0].strip().split(".")[0]
            if root and not line.startswith("from .") and root not in stdlib:
                outside.add(root)
    check(
        "the package imports nothing outside the standard library",
        not outside,
        f"third-party imports found: {sorted(outside)}",
    )

    # A relay printing a URL only proves the SSH connection was accepted, NOT
    # that the link serves anything: localhost.run happily hands out a hostname
    # while rate-limiting you, and the GUI then showed a confident green "Live"
    # for a link that returned nothing. Every URL must be loaded before it is
    # called working.
    service_port = free_port()
    probe_service = await start_local_service(service_port, b"live")
    loop = asyncio.get_event_loop()
    ok_live, detail_live = await loop.run_in_executor(
        None, relay.verify, f"http://127.0.0.1:{service_port}/"
    )
    check("link check confirms a link that really serves", ok_live, detail_live)

    dead_port = free_port()
    ok_dead, _ = await loop.run_in_executor(
        None, relay.verify, f"http://127.0.0.1:{dead_port}/"
    )
    check("link check catches a link that serves nothing", ok_dead is False)
    probe_service.close()
    await probe_service.wait_closed()
    lines = qr.render(sample)
    check(
        "qr renders scannable text with a quiet zone",
        lines is not None and lines[0].strip() == "" and any("█" in ln or "▀" in ln for ln in lines),
    )

    # Probing for a free port must never disturb a listener that is already
    # serving. A bind-based probe once hijacked a live tunnel's IPv6 socket on
    # Windows and took a working public link offline.
    from tawfiktunnel.share import pick_public_port, port_in_use

    guard_port = free_port()
    guard = await start_local_service(guard_port, body=b"still alive")
    check("detects a port that is in use", port_in_use(guard_port) is True)
    check("reports a free port as free", port_in_use(free_port()) is False)
    check(
        "skips a busy port when choosing one",
        pick_public_port(guard_port) != guard_port,
    )
    status, body = await http_get(guard_port, "/", "localhost")
    check(
        "probing leaves the existing listener untouched",
        status.startswith("HTTP/1.1 200") and body == b"still alive",
        f"status={status!r} body={body[:40]!r}",
    )
    guard.close()

    local = await start_local_service(local_port)
    connections = []
    server = TunnelServer(
        control_port=control_port,
        http_port=http_port,
        bind="127.0.0.1",
        domain="localhost",
        auth_key="secret-key",
        on_connection=connections.append,
    )
    server_task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.4)

    # 1. Wrong key must be refused, and it must be fatal (no retry storm).
    bad = TunnelClient(
        ClientOptions(
            local_port=local_port, server_host="127.0.0.1",
            control_port=control_port, key="wrong", reconnect=False,
        )
    )
    errors = []
    bad.on_event = lambda n, i: errors.append((n, i))
    await bad.run()
    check(
        "rejects a bad auth key",
        any(n == "error" and i.get("fatal") for n, i in errors),
        f"events={errors}",
    )

    # 2. Correct key connects and serves traffic.
    client = TunnelClient(
        ClientOptions(
            local_port=local_port, server_host="127.0.0.1",
            control_port=control_port, key="secret-key",
            subdomain="myapp", reconnect=False,
        )
    )
    task = asyncio.create_task(client.run())
    url = await wait_connected(client)
    check("connects with the right key", url is not None, "never connected")
    check(
        "public URL uses the requested sub-domain",
        url == f"http://myapp.localhost:{http_port}",
        f"got {url}",
    )

    if url:
        status, body = await http_get(http_port, "/", f"myapp.localhost:{http_port}")
        check("relays a request to the local service", status.startswith("HTTP/1.1 200"), status)
        check("body arrives intact", body == b"hello from local", f"got {body[:60]!r}")

        # 3. A large body must survive chunking across frames.
        status, body = await http_get(http_port, "/big", f"myapp.localhost:{http_port}")
        check(
            "relays a 200 KB response without corruption",
            body == b"x" * 200_000,
            f"got {len(body)} bytes",
        )

        # 4. Concurrent requests must not cross streams.
        results = await asyncio.gather(
            *[http_get(http_port, "/", f"myapp.localhost:{http_port}") for _ in range(8)]
        )
        check(
            "handles 8 concurrent requests",
            all(s.startswith("HTTP/1.1 200") and b == b"hello from local" for s, b in results),
            f"got {[(s, len(b)) for s, b in results]}",
        )

        # 5. Unknown sub-domain must get a clean 404, not a hang.
        status, body = await http_get(http_port, "/", f"nope.localhost:{http_port}")
        check("returns 404 for an unknown sub-domain", "404" in status, status)

        # 6. A second client cannot steal a live sub-domain.
        dup = TunnelClient(
            ClientOptions(
                local_port=local_port, server_host="127.0.0.1",
                control_port=control_port, key="secret-key",
                subdomain="myapp", reconnect=False,
            )
        )
        dup_errors = []
        dup.on_event = lambda n, i: dup_errors.append((n, i))
        await dup.run()
        check(
            "refuses a sub-domain already in use",
            any(n == "error" and "in use" in i.get("message", "") for n, i in dup_errors),
            f"events={dup_errors}",
        )

        # 7. Connections must be reported with the visitor's address.
        check(
            "reports each incoming connection",
            any(
                e.get("action") == "request" and e.get("visitor") and e.get("method") == "GET"
                for e in connections
            ),
            f"events={connections[:3]}",
        )

        # 8. Blocking must refuse the visitor, and unblocking must restore them.
        server.block("127.0.0.1")
        status, _ = await http_get(http_port, "/", f"myapp.localhost:{http_port}")
        check("blocks a visitor address", "403" in status, status)
        check(
            "records the blocked attempt",
            any(e.get("action") == "blocked" for e in connections),
            f"events={connections[-2:]}",
        )
        server.unblock("127.0.0.1")
        status, body = await http_get(http_port, "/", f"myapp.localhost:{http_port}")
        check("unblocking restores access", status.startswith("HTTP/1.1 200"), status)

    # 9. Stopping the client tears the tunnel down.
    client.stop()
    with contextlib.suppress(asyncio.TimeoutError):
        await asyncio.wait_for(task, timeout=5)
    await asyncio.sleep(0.3)
    status, _ = await http_get(http_port, "/", f"myapp.localhost:{http_port}")
    check("tunnel is gone after the client stops", "404" in status, status)

    # teardown
    server_task.cancel()
    local.close()
    with contextlib.suppress(Exception):
        await local.wait_closed()

    print("-" * 40)
    print(f"  {len(PASS)} passed, {len(FAIL)} failed")
    if FAIL:
        print("  failed: " + ", ".join(FAIL))
    print()
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
