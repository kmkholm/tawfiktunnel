"""
Zero-cost "share" mode - a public URL with no domain, no VPS, no payment.

Normally a tunnel needs a rendezvous server on a public IP (that is what you pay
ngrok for). Two facts remove that requirement:

  * **IPv6 has no NAT.** If your ISP hands out IPv6 - most do - your PC already
    has a globally routable address. Nothing to forward, nothing to rent.
  * **sslip.io is free wildcard DNS.** It resolves any hostname containing an IP
    back to that IP, with no registration. That supplies the sub-domain routing
    this tool needs, for free.

So `share` runs the server *and* the client on your machine, binds the public
listener to your real IPv6 address, and hands you a URL anyone can open. The
control channel stays on 127.0.0.1, so only the public HTTP port is exposed.
"""

import asyncio
import random
import socket
import string

from . import brand, netdiscover
from .client import ClientOptions, TunnelClient
from .server import TunnelServer


def random_label(length: int = 6) -> str:
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(length))


def _plan(survey: dict, http_port: int, subdomain: str):
    """
    Work out the best free way to be publicly reachable.

    Returns (list of candidate URLs, list of advisory notes).
    """
    urls, notes = [], []

    if survey["ipv6"]:
        base = netdiscover.free_host(survey["ipv6"])
        urls.append(
            {
                "url": f"http://{subdomain}.{base}:{http_port}",
                "how": "IPv6 direct (no NAT, no port forwarding)",
                "audience": "only visitors whose network has IPv6 (roughly half; "
                "most phones on mobile data do)",
                "family": 6,
                "primary": True,
                "address": survey["ipv6"],
            }
        )
        if not survey["ipv6_stable"]:
            notes.append(
                "Your IPv6 address may rotate"
                + (f" - {survey['ipv6_note']}" if survey["ipv6_note"] else "")
                + ". If the link stops working, re-run this command for a fresh one."
            )
    else:
        notes.append(
            "No global IPv6 on this machine. IPv6 is the only way to be reachable "
            "without port forwarding - check whether your router/ISP offers it."
        )

    if survey["cgnat"]:
        notes.append(
            f"Your IPv4 ({survey['public_ipv4']}) is carrier-grade NAT (100.64/10). "
            "IPv4 port forwarding is impossible on this connection."
        )
    elif survey["double_nat"]:
        notes.append(
            f"Your IPv4 ({survey['public_ipv4']}) looks private - you are behind a "
            "second router, so IPv4 forwarding would need both configured."
        )
    elif survey["public_ipv4"]:
        base = netdiscover.free_host(survey["public_ipv4"])
        urls.append(
            {
                "url": f"http://{subdomain}.{base}:{http_port}",
                "how": f"IPv4 - needs port {http_port} forwarded on your router",
                "audience": "EVERY visitor, including IPv4-only devices",
                "family": 4,
                "primary": False,
                "address": survey["public_ipv4"],
            }
        )

    if survey["lan_ipv4"]:
        urls.append(
            {
                "url": f"http://{subdomain}.{netdiscover.free_host(survey['lan_ipv4'])}:{http_port}",
                "how": "same Wi-Fi / LAN only",
                "audience": "devices on your own Wi-Fi",
                "family": 0,
                "primary": False,
                "address": survey["lan_ipv4"],
            }
        )

    return urls, notes


def port_in_use(port: int, timeout: float = 0.3) -> bool:
    """
    True if something is already listening on this port.

    Deliberately probes by *connecting*, never by binding. A bind probe is both
    unreliable and dangerous here: on Windows a dual-stack IPv6 bind to a port
    that another process is already serving can succeed and steal its incoming
    IPv6 connections, which knocks a running tunnel offline.
    """
    targets = [(socket.AF_INET, ("127.0.0.1", port))]
    if socket.has_ipv6:
        targets.append((socket.AF_INET6, ("::1", port)))
    for family, address in targets:
        probe = socket.socket(family)
        probe.settimeout(timeout)
        try:
            probe.connect(address)
            return True          # someone accepted, so the port is taken
        except OSError:
            pass
        finally:
            probe.close()
    return False


def pick_public_port(preferred: int, tries: int = 10):
    """
    Return the first apparently free public port at or after `preferred`.

    The port appears in the URL, so the caller tells the user when it moves off
    the one they asked for. If every candidate looks busy, return None.
    """
    for offset in range(tries):
        candidate = preferred + offset
        if not port_in_use(candidate):
            return candidate
    return None


def _print_ipv4_fix(printer, survey: dict, http_port: int):
    """
    Explain how to make the link work for *every* visitor.

    IPv6 covers roughly half of visitors. The free way to reach the other half is
    an IPv4 port forward on the router - the machine already has a real public
    IPv4 unless the ISP uses carrier NAT.
    """
    if survey["cgnat"]:
        printer("")
        printer("  Your ISP uses carrier NAT, so an IPv4 port forward is impossible.")
        printer("  To reach IPv4-only visitors you would need a VPS (see DEPLOY.md).")
        return

    gateway = survey.get("gateway") or "192.168.1.1"
    lan = survey.get("lan_ipv4") or "this PC"
    printer("")
    printer("  TO MAKE IT WORK FOR EVERYONE (free, one-time router setup):")
    printer(f"    1. Open your router: http://{gateway}")
    printer("    2. Find 'Port Forwarding' (sometimes under NAT, Virtual Server,")
    printer("       or Advanced).")
    printer(f"    3. Add a rule:  external TCP {http_port}  ->  {lan} port {http_port}")
    printer("    4. Save, then run this command again.")
    printer("       Your router has UPnP disabled, so this cannot be automated.")


def _start_console(server, printer, loop=None):
    """
    Read `block` / `unblock` / `list` commands from the terminal.

    stdin cannot be awaited portably on Windows, so it is read on a daemon
    thread. block()/unblock() only mutate a set, which is atomic under the GIL,
    so they are called directly rather than deferred to the event loop -
    deferring made a following `list` read stale state.
    """
    import threading

    def reader():
        while True:
            try:
                line = input()
            except (EOFError, KeyboardInterrupt, OSError):
                return
            parts = line.strip().split()
            if not parts:
                continue
            command = parts[0].lower()
            argument = parts[1] if len(parts) > 1 else ""

            if command in ("block", "b") and argument:
                server.block(argument)
                printer(f"  blocked {argument}")
            elif command in ("unblock", "u") and argument:
                if server.unblock(argument):
                    printer(f"  unblocked {argument}")
                else:
                    printer(f"  {argument} was not blocked")
            elif command in ("list", "l", "blocked"):
                blocked = sorted(server.blocked)
                printer("  blocked: " + (", ".join(blocked) if blocked else "(none)"))
            elif command in ("help", "h", "?"):
                printer("  commands: block <ip> | unblock <ip> | list | help")
            else:
                printer("  unknown command - try: block <ip> | unblock <ip> | list")

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    return thread


async def run_share(
    local_port: int = 8000,
    local_host: str = "localhost",
    subdomain: str | None = None,
    http_port: int = 8080,
    control_port: int = 0,   # 0 = let the OS pick, so instances never clash
    check: bool = True,
    printer=print,
    on_connection=None,
    on_server=None,
    on_status=None,
    console: bool = True,
    blocked=None,
):
    """Start server + client together and report a shareable URL."""
    subdomain = (subdomain or random_label()).lower()

    # Move to a free public port rather than refusing to start because another
    # tunnel already holds this one.
    chosen = pick_public_port(http_port)
    if chosen is None:
        printer(f"  Ports {http_port}-{http_port + 9} are all in use. Free one, or")
        printer("  pass a different --http-port.")
        return None
    if chosen != http_port:
        printer(f"  Port {http_port} is busy, using {chosen} instead.")
        http_port = chosen

    printer("  Looking at your network ...")
    survey = netdiscover.survey()

    if survey["ipv6"]:
        printer(f"    global IPv6   : {survey['ipv6']}"
                f"{'  (stable)' if survey['ipv6_stable'] else '  (may rotate)'}")
    else:
        printer("    global IPv6   : none found")
    printer(f"    public IPv4   : {survey['public_ipv4'] or 'unknown'}"
            f"{'  [CGNAT]' if survey['cgnat'] else ''}")

    urls, notes = _plan(survey, http_port, subdomain)
    primary = next((u for u in urls if u["primary"]), None)

    if primary is None:
        printer("")
        printer("  Cannot be publicly reachable for free on this connection:")
        for note in notes:
            printer(f"    - {note}")
        printer("")
        printer("  See DEPLOY.md for the paid/VPS options, or run `serve` yourself.")
        return None

    # Confirm the free DNS service really points at us before promising a URL.
    base_host = netdiscover.free_host(primary["address"])
    if not netdiscover.resolves_to(base_host, primary["address"]):
        printer(f"    ! {base_host} did not resolve to {primary['address']};"
                " the free DNS service may be down.")

    # Public listener on every interface, control channel on loopback only, so
    # nobody on the internet can open tunnels through this machine.
    # Report each visitor, both to the caller (GUI) and to the terminal.
    seen_visitors = {}

    def report(info):
        if on_connection is not None:
            on_connection(info)
        visitor = info.get("visitor", "?")
        if info.get("action") == "blocked":
            printer(f"    x blocked request from {visitor}")
            return
        count = seen_visitors.get(visitor, 0) + 1
        seen_visitors[visitor] = count
        method = info.get("method") or "?"
        path = info.get("path") or "/"
        first = "  (new visitor)" if count == 1 else ""
        printer(f"    > {visitor}  {method} {path}{first}")

    server = TunnelServer(
        control_port=control_port,
        http_port=http_port,
        bind="all",
        control_bind="127.0.0.1",
        domain=base_host,
        allow_fallback=True,
        on_connection=report,
        blocked=blocked,
    )
    if on_server is not None:
        on_server(server)   # lets a GUI call block()/unblock() on it

    # Bind first: never announce a URL for a port we do not actually hold.
    try:
        await server.start()
    except OSError as exc:
        printer("")
        printer(f"  Could not start: {exc}")
        if f"port {http_port}" in str(exc):
            printer(f"  Something else is already using port {http_port} (or it is")
            printer("  still closing from a previous run). Wait a few seconds and")
            printer(f"  retry, or choose another:  --http-port {http_port + 1}")
        return None

    server_task = asyncio.create_task(server.serve_forever())

    # Surface a late crash instead of letting the task die unnoticed.
    def _server_died(task):
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            printer(f"  Server stopped: {error}")

    server_task.add_done_callback(_server_died)
    await asyncio.sleep(0.2)

    connected = asyncio.Event()

    def on_event(name, info):
        if name == "connected":
            connected.set()
        elif name == "local_error":
            printer(f"    ! {info['message']}")
        elif name == "error":
            printer(f"    ! {info['message']}")

    client = TunnelClient(
        ClientOptions(
            local_port=local_port,
            local_host=local_host,
            subdomain=subdomain,
            server_host="127.0.0.1",
            # server.control_port is authoritative: with 0 the OS picked one.
            control_port=server.control_port,
        ),
        on_event,
    )
    client_task = asyncio.create_task(client.run())

    try:
        await asyncio.wait_for(connected.wait(), timeout=15)
    except asyncio.TimeoutError:
        printer("  Could not start the local tunnel.")
        server_task.cancel()
        client.stop()
        return None

    printer("")
    printer(f"  Forwarding {local_host}:{local_port} to the internet.")

    # Test every candidate from outside, so we can say who can actually open it
    # instead of leaving the user to discover a dead link on someone's phone.
    testable = [u for u in urls if u["family"] in (4, 6)]
    verdicts = {}
    if check and testable:
        printer("")
        printer("  Testing each link from outside your network ...")
        loop = asyncio.get_event_loop()
        results = await asyncio.gather(
            *[
                loop.run_in_executor(
                    None, netdiscover.check_reachable_externally, candidate["url"]
                )
                for candidate in testable
            ]
        )
        verdicts = {c["url"]: ok for c, (ok, _detail) in zip(testable, results)}

    printer("")
    for candidate in urls:
        mark = ""
        if candidate["url"] in verdicts:
            mark = "  [CONFIRMED WORKING]" if verdicts[candidate["url"]] else "  [not reachable]"
        printer(f"  {candidate['url']}{mark}")
        printer(f"      {candidate['how']}")
        printer(f"      opens for: {candidate['audience']}")
        printer("")

    working = [u for u in urls if verdicts.get(u["url"])]
    universal = next((u for u in working if u["family"] == 4), None)

    # Report structured status so callers (the GUI) never have to parse the text
    # above - that coupling breaks the moment the wording changes.
    if on_status is not None:
        chosen = universal or (working[0] if working else primary)
        on_status(
            {
                "url": chosen["url"],
                "confirmed": bool(verdicts.get(chosen["url"])),
                "checked": bool(verdicts),
                "universal": chosen is universal,
                "audience": chosen["audience"],
                "forward_to": f"{local_host}:{local_port}",
                "http_port": http_port,
            }
        )

    if universal:
        printer(f"  SHARE THIS ONE - it works for everyone: {universal['url']}")
    elif working:
        printer(f"  SHARE THIS: {working[0]['url']}")
        printer("  But note it only opens for visitors that have IPv6. If someone")
        printer("  gets 'took too long to respond', their network is IPv4-only.")
        _print_ipv4_fix(printer, survey, http_port)
    elif check:
        printer("  None of the links could be confirmed from outside.")
        printer(f"  Allow inbound TCP port {http_port} for Python in your firewall:")
        printer("    Windows Defender Firewall > Advanced settings > Inbound Rules >")
        printer("    New Rule > Port > TCP > " + str(http_port) + " > Allow")
        printer(f"    Linux: sudo ufw allow {http_port}/tcp")

    if notes:
        printer("")
        for note in notes:
            printer(f"  Note: {note}")

    printer("")
    already = sorted(server.blocked)
    if already:
        printer(f"  Access: blocking {len(already)} address(es): {', '.join(already)}")
    else:
        printer("  Access: everyone is allowed (nothing is blocked).")
    printer("  Incoming visitors will be listed below.")
    if console:
        printer("  Type  block <ip>  to refuse someone,  unblock <ip>,  list,  help")
        _start_console(server, printer, asyncio.get_event_loop())
    printer("  Press Ctrl+C to stop sharing.")
    printer("")

    try:
        await client_task
    finally:
        server_task.cancel()

    return primary["url"]
