"""
Relay mode - a public link that works on EVERY device, including IPv4-only ones.

Why this exists
---------------
`share` mode gives you a link built from your own IPv6 address. That costs
nothing and involves nobody else, but it only opens for visitors whose network
has IPv6. An IPv4-only phone or office network cannot reach it at all, and no
amount of code can change that: without an IPv4 port forward on your router
there is no inbound path to your machine.

Relay mode borrows a public machine that has both IPv4 and IPv6. Your computer
dials *out* to it over SSH, it accepts visitors on your behalf and forwards them
down that connection. Result: an `https://...` link that works everywhere, with
no router changes, no account and no cost.

Privacy, stated plainly
-----------------------
Your traffic passes through that third-party relay, so the relay operator can
see it, and your ISP can see that you connected out. There is no account, so
nothing ties the link to your name, and the hostname is fresh every session -
but this is *not* anonymity. For that you need a Tor onion service (see
PRIVACY.md), which is a different tool. The QR code below is generated locally,
so the URL is never sent to an online QR service.

Resilience
----------
Free relays drop connections and occasionally go down. So this keeps the link
alive on its own: if the connection fails it reconnects, and if a whole provider
is unreachable it falls back to another one. A dropped link means a new URL, so
each fresh URL is re-announced (and re-drawn as a QR).

Requires the `ssh` command, which Windows 10/11, Linux and macOS all ship.
"""

import asyncio
import re
import shutil

from . import brand, qr

# Public SSH relays that need no account. Each entry knows how to be invoked and
# how to recognise the URL it prints back.
# Forward to 127.0.0.1, never to the name "localhost".
#
# On Windows "localhost" resolves to ::1 *before* 127.0.0.1, so ssh offers the
# IPv6 address first - but Flask, Django, Node and friends bind IPv4 only (either
# 127.0.0.1 or 0.0.0.0, neither of which answers on ::1). ssh then hands the
# visitor a connection that closes immediately, and the public link appears to
# exist while serving nothing. Pinning the literal address removes the name
# resolution, and with it the whole failure mode.
LOCAL_TARGET = "127.0.0.1"

PROVIDERS = {
    "localhost.run": {
        "host": "nokey@localhost.run",
        "remote": "80:" + LOCAL_TARGET + ":{port}",
        # Since late 2026 the links look like https://<id>.app.lhr.life (they were
        # https://<id>.lhr.life before); accept both.
        "pattern": re.compile(r"https://[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.lhr\.life"),
        "note": "free, no account, HTTPS included",
    },
    "serveo": {
        "host": "serveo.net",
        "remote": "80:" + LOCAL_TARGET + ":{port}",
        "pattern": re.compile(r"https?://[a-z0-9\-]+\.serveo\.net"),
        "note": "free, no account",
    },
}

DEFAULT_PROVIDER = "localhost.run"

# Ceiling for the reconnect back-off, in seconds.
_MAX_BACKOFF = 30


def ssh_available() -> bool:
    return shutil.which("ssh") is not None


def build_command(port: int, provider: str = DEFAULT_PROVIDER, subdomain=None):
    """The exact ssh command used, so it can be shown to the user or run."""
    config = PROVIDERS[provider]
    remote = config["remote"].format(port=port)
    if subdomain and provider == "serveo":
        remote = f"{subdomain}:80:{LOCAL_TARGET}:{port}"
    return [
        "ssh",
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "ServerAliveInterval=30",
        "-o", "ExitOnForwardFailure=yes",
        "-R", remote,
        config["host"],
    ]


def find_url(text: str, provider: str = DEFAULT_PROVIDER):
    match = PROVIDERS[provider]["pattern"].search(text)
    return match.group(0) if match else None


def verify(url: str, timeout: float = 20.0):
    """
    Fetch the public URL and report whether it actually serves your app.

    Seeing a URL in the relay's output only proves the relay accepted the SSH
    connection - it does NOT prove the link works. Free relays hand out a
    hostname and then drop the HTTP requests (rate limiting, a stale
    registration from a previous session, their own outages). Announcing such a
    link as "live" sends people to a dead page, so every URL is proven by
    actually loading it before it is called working.

    Returns (ok, detail).
    """
    import urllib.error
    import urllib.request

    request = urllib.request.Request(
        url, headers={"User-Agent": f"{brand.PRODUCT_NAME}/{brand.VERSION} (link check)"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response.read(2048)          # touch the body: proves data flows through
            return True, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        # The relay reached your app and it answered - a 404 or 401 still proves
        # the tunnel itself carries traffic.
        return True, f"HTTP {exc.code} from your app"
    except Exception as exc:
        return False, type(exc).__name__


def _print_qr(url: str, printer) -> None:
    """Draw the URL as a QR code so a phone can open it without typing."""
    lines = qr.render(url)
    if not lines:
        return
    printer("  Scan to open on a phone (same code, no app needed):")
    printer("")
    for line in lines:
        printer("    " + line)
    printer("")


async def _verify_and_report(url, printer, on_status, show_qr):
    """Prove the link works, then say so (or warn loudly that it does not)."""
    loop = asyncio.get_event_loop()
    ok, detail = await loop.run_in_executor(None, verify, url)
    if ok:
        printer(f"  VERIFIED: loaded your page through the link ({detail}).")
        printer("")
        if show_qr:
            _print_qr(url, printer)
    else:
        printer(f"  WARNING: the relay gave this link but it does not respond ({detail}).")
        printer("  Do not share it yet. The free relay is most likely rate-limiting")
        printer("  you or still holding a previous session; it usually clears in a")
        printer("  minute. Retry, or use:  --provider serveo")
        printer("")
    if on_status is not None:
        on_status({"url": url, "ok": ok, "detail": detail})
    return ok


async def _attempt(local_port, provider, subdomain, printer, on_url, show_qr,
                   do_verify=True, on_status=None):
    """
    Run one ssh session. Return (saw_url, exit_code).

    Streams ssh output, announces the URL the first time it appears, and returns
    when the session ends (normally or by being cancelled from the caller).
    """
    command = build_command(local_port, provider, subdomain)
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            stdin=asyncio.subprocess.DEVNULL,
        )
    except OSError as exc:
        printer(f"  Could not start ssh: {exc}")
        return False, None

    saw_url = False
    checks = []
    try:
        while True:
            raw = await process.stdout.readline()
            if not raw:
                break
            line = raw.decode("utf-8", "replace").rstrip()
            if not saw_url:
                found = find_url(line, provider)
                if found:
                    saw_url = True
                    printer("")
                    printer(f"  PUBLIC LINK (works on every device): {found}")
                    printer("     HTTPS, reachable over IPv4 and IPv6.")
                    printer("")
                    if on_url is not None:
                        on_url(found)
                    if do_verify:
                        # Check in the background so the relay keeps streaming;
                        # the QR is drawn only once the link is proven.
                        printer("  Checking the link really works ...")
                        checks.append(
                            asyncio.ensure_future(
                                _verify_and_report(found, printer, on_status, show_qr)
                            )
                        )
                    elif show_qr:
                        _print_qr(found, printer)
                    continue
            lowered = line.lower()
            if any(word in lowered for word in ("error", "denied", "refused", "fail", "warning")):
                printer(f"    {line}")
        code = await process.wait()
        # Let an in-flight check finish and report. A short session (the relay
        # dropped us straight away) must still tell the user the link is dead,
        # rather than silently cancelling the very check that would say so.
        if checks:
            await asyncio.wait(checks, timeout=25)
        return saw_url, code
    except asyncio.CancelledError:
        process.terminate()
        raise
    finally:
        for check in checks:
            check.cancel()
        if process.returncode is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass


async def run_relay(
    local_port: int = 8000,
    provider: str = DEFAULT_PROVIDER,
    subdomain=None,
    printer=print,
    on_url=None,
    reconnect: bool = True,
    fallback: bool = True,
    show_qr: bool = True,
    do_verify: bool = True,
    on_status=None,
):
    """
    Open the relay and keep the public link alive until cancelled.

    Reconnects automatically when the link drops, and falls back to another free
    provider if one becomes unreachable. Returns the last URL seen (or None if a
    link was never established and reconnect is off).
    """
    if provider not in PROVIDERS:
        printer(f"  Unknown relay '{provider}'. Choose from: {', '.join(PROVIDERS)}")
        return None

    if not ssh_available():
        printer("  The 'ssh' command was not found, so relay mode cannot run.")
        printer("  Windows 10/11: Settings > System > Optional features > OpenSSH Client")
        printer("  Linux: sudo apt install openssh-client")
        return None

    # Try the requested provider first, then the rest, so one relay being down
    # does not take the whole link down with it.
    order = [provider] + [p for p in PROVIDERS if p != provider] if fallback else [provider]

    printer(f"  Relay      : {provider} ({PROVIDERS[provider]['note']})")
    printer(f"  Forwarding : localhost:{local_port}")
    printer("")
    printer("  Your traffic passes through a third-party relay (see PRIVACY.md).")
    printer("  Stop it with Ctrl+C.")
    printer("  Connecting ...")

    last_url = None
    index = 0
    backoff = 2

    try:
        while True:
            current = order[min(index, len(order) - 1)]
            saw_url, code = await _attempt(
                local_port, current, subdomain, printer, on_url, show_qr,
                do_verify, on_status,
            )

            if saw_url:
                last_url = last_url or True   # a link was established at least once
                backoff = 2                   # healthy session resets the back-off
                index = 0                     # prefer the primary provider next time
                if not reconnect:
                    return last_url
                printer("")
                printer(f"  Link dropped (ssh exit {code}). Reconnecting for a fresh URL ...")
                await asyncio.sleep(backoff)
                continue

            # Never got a URL from this provider.
            if fallback and index < len(order) - 1:
                index += 1
                printer(f"  {current} gave no link; trying {order[index]} ...")
                await asyncio.sleep(1)
                continue

            if not reconnect:
                other = next((p for p in PROVIDERS if p != current), None)
                printer(f"  {current} closed without giving a URL (ssh exit {code}).")
                printer("  Check your internet connection"
                        + (f", or try --provider {other}." if other else "."))
                return None

            printer(f"  No link yet (ssh exit {code}). Retrying in {backoff}s ...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, _MAX_BACKOFF)
            index = 0
    except asyncio.CancelledError:
        raise

    return last_url


def describe_manual(local_port: int, provider: str = DEFAULT_PROVIDER) -> str:
    """The command to run by hand, for users who prefer to do it themselves."""
    return " ".join(build_command(local_port, provider))
