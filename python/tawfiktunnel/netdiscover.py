"""
Network discovery for TawfikTunnel's zero-cost "share" mode.

The idea that makes a free public URL possible:

  1. **IPv6 has no NAT.** If your ISP gives you IPv6 (most do now), your PC
     already holds a globally routable address. Nothing to forward, no VPS.
  2. **sslip.io / nip.io are free wildcard DNS services.** They resolve any
     hostname that *contains* an IP address back to that IP - no registration,
     no cost, no configuration. `myapp.2001-db8--1.sslip.io` -> that IPv6.

Put those together and you get a public, sub-domain-routable hostname for your
own machine without buying a domain or renting a server.

Everything here is standard library only.
"""

import ipaddress
import json
import os
import platform
import socket
import struct
import subprocess
import urllib.error
import urllib.request

# Free wildcard DNS services that encode an IP into the hostname.
SSLIP = "sslip.io"
NIP = "nip.io"

# Public STUN servers, used only to learn our own public IPv4.
STUN_SERVERS = [
    ("stun.l.google.com", 19302),
    ("stun1.l.google.com", 19302),
    ("stun.cloudflare.com", 3478),
]

STUN_MAGIC = 0x2112A442


# --- public IPv4 via STUN -------------------------------------------------
def stun_public_ipv4(timeout: float = 4.0):
    """Ask a public STUN server what our IPv4 looks like from outside."""
    for host, port in STUN_SERVERS:
        tid = os.urandom(12)
        request = struct.pack(">HHI12s", 0x0001, 0, STUN_MAGIC, tid)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(timeout)
        try:
            sock.sendto(request, (host, port))
            data, _ = sock.recvfrom(2048)
        except (OSError, socket.timeout):
            continue
        finally:
            sock.close()

        if len(data) < 20:
            continue
        _, length, _, _ = struct.unpack(">HHI12s", data[:20])
        offset, end = 20, min(20 + length, len(data))
        while offset + 4 <= end:
            attr_type, attr_len = struct.unpack(">HH", data[offset : offset + 4])
            value = data[offset + 4 : offset + 4 + attr_len]
            if attr_type == 0x0020 and len(value) >= 8 and value[1] == 0x01:
                masked = bytes(
                    b ^ c for b, c in zip(value[4:8], struct.pack(">I", STUN_MAGIC))
                )
                return socket.inet_ntoa(masked)
            offset += 4 + attr_len + ((4 - attr_len % 4) % 4)
    return None


def is_cgnat(ipv4: str) -> bool:
    """True if the address is in 100.64.0.0/10 - carrier NAT, unforwardable."""
    try:
        parts = [int(p) for p in ipv4.split(".")]
    except (ValueError, AttributeError):
        return False
    return len(parts) == 4 and parts[0] == 100 and 64 <= parts[1] <= 127


def is_private_v4(ipv4: str) -> bool:
    try:
        p = [int(x) for x in ipv4.split(".")]
    except (ValueError, AttributeError):
        return False
    return (
        p[0] == 10
        or (p[0] == 172 and 16 <= p[1] <= 31)
        or (p[0] == 192 and p[1] == 168)
        or p[0] == 127
    )


def default_gateway():
    """The router's LAN address, so we can tell the user where to configure it."""
    system = platform.system()
    try:
        if system == "Windows":
            out = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
                    "Sort-Object RouteMetric | Select-Object -First 1).NextHop",
                ],
                capture_output=True, text=True, timeout=15,
            )
        else:
            out = subprocess.run(
                ["sh", "-c", "ip route | awk '/default/ {print $3; exit}'"],
                capture_output=True, text=True, timeout=10,
            )
        gateway = out.stdout.strip()
        return gateway or None
    except (OSError, subprocess.SubprocessError):
        return None


def lan_ipv4():
    """The LAN address this machine would use to reach the internet."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


# --- global IPv6 ---------------------------------------------------------
def _is_global_v6(addr: str) -> bool:
    """Global unicast (2000::/3), excluding Teredo (2001:0::/32) and scoped."""
    if "%" in addr or ":" not in addr:
        return False
    lowered = addr.lower()
    if not lowered.startswith(("2", "3")):
        return False
    if lowered.startswith("2001:0:"):  # Teredo - tunnelled, unreliable
        return False
    if lowered.startswith("2002:"):  # 6to4
        return False
    return True


def looks_eui64(addr: str) -> bool:
    """
    True if the interface identifier was derived from the MAC (EUI-64).

    Such addresses survive reboots, so a URL built from one keeps working, while
    RFC 4941 privacy addresses rotate. EUI-64 identifiers always carry ff:fe in
    the middle of the last 64 bits, which makes them detectable without asking
    the operating system anything - handy when the OS query fails.
    """
    try:
        packed = ipaddress.IPv6Address(addr).packed
    except ValueError:
        return False
    return packed[11] == 0xFF and packed[12] == 0xFE


def _netsh_v6_candidates():
    """
    (address, stable) pairs from `netsh interface ipv6 show addresses`.

    Preferred over the PowerShell/CIM query because it returns in ~1.5s where
    Get-NetIPAddress can take 25s or more on a machine with many adapters (and a
    timeout there silently loses the stability information).

    'Temporary' marks an RFC 4941 privacy address, which rotates; 'Public' is
    the stable one. Those words are localised on non-English Windows, so an
    unrecognised label is skipped and the caller falls back to PowerShell, whose
    numeric SuffixOrigin is language independent.
    """
    try:
        out = subprocess.run(
            ["netsh", "interface", "ipv6", "show", "addresses"],
            capture_output=True, text=True, timeout=15,
        )
        if out.returncode != 0:
            return []
    except (OSError, subprocess.SubprocessError):
        return []

    stable_labels = {"public", "manual", "dhcp"}
    results = []
    for line in out.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        addr = parts[-1].split("%")[0]
        if not _is_global_v6(addr):
            continue
        label = parts[0].lower()
        if label == "temporary":
            results.append((addr, False))
        elif label in stable_labels:
            results.append((addr, True))
    return results


def _windows_v6_candidates():
    """
    (address, stable) pairs from Get-NetIPAddress.

    SuffixOrigin 'Link' means the interface identifier came from the MAC
    (EUI-64) and therefore survives reboots. 'Random' is usually a rotating
    privacy address, which would make a shared URL expire.
    """
    try:
        out = subprocess.run(
            [
                "powershell", "-NoProfile", "-Command",
                "Get-NetIPAddress -AddressFamily IPv6 | "
                "Select-Object IPAddress,SuffixOrigin,PreferredLifetime | ConvertTo-Json -Compress",
            ],
            capture_output=True, text=True, timeout=20,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return []
        data = json.loads(out.stdout)
        if isinstance(data, dict):
            data = [data]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []

    results = []
    for entry in data:
        addr = (entry.get("IPAddress") or "").split("%")[0]
        if not _is_global_v6(addr):
            continue
        # SuffixOrigin: 1=Manual 2=WellKnown 3=Dhcp 4=Link 5=Random
        origin = entry.get("SuffixOrigin")
        stable = origin in (4, "Link", 1, "Manual")
        results.append((addr, stable))
    return results


def _linux_v6_candidates():
    """(address, stable) pairs from `ip -6 addr`; 'temporary' means rotating."""
    try:
        out = subprocess.run(
            ["ip", "-6", "addr", "show", "scope", "global"],
            capture_output=True, text=True, timeout=10,
        )
        if out.returncode != 0:
            return []
    except (OSError, subprocess.SubprocessError):
        return []

    results = []
    for line in out.stdout.splitlines():
        line = line.strip()
        if not line.startswith("inet6 "):
            continue
        addr = line.split()[1].split("/")[0]
        if not _is_global_v6(addr):
            continue
        results.append((addr, "temporary" not in line and "deprecated" not in line))
    return results


def outbound_ipv6():
    """The source address the OS picks for outbound IPv6 (proves reachability)."""
    sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
    try:
        sock.connect(("2001:4860:4860::8888", 80))  # Google public DNS
        addr = sock.getsockname()[0].split("%")[0]
        return addr if _is_global_v6(addr) else None
    except OSError:
        return None
    finally:
        sock.close()


def best_global_ipv6():
    """
    Pick the best global IPv6 for a shareable URL.

    Returns (address, stable, note) or (None, False, reason).
    Prefers an address that will not rotate, so the URL keeps working.
    """
    system = platform.system()
    if system == "Windows":
        # netsh first (fast); PowerShell as the language-independent fallback.
        candidates = _netsh_v6_candidates() or _windows_v6_candidates()
    elif system in ("Linux", "Darwin"):
        candidates = _linux_v6_candidates()
    else:
        candidates = []

    if not candidates:
        # The OS query failed (or this is an unknown platform). Fall back to
        # enumerating addresses and judging stability from the address itself.
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6):
                addr = info[4][0].split("%")[0]
                if _is_global_v6(addr):
                    candidates.append((addr, looks_eui64(addr)))
        except socket.gaierror:
            pass

    outbound = outbound_ipv6()
    if outbound and not any(addr == outbound for addr, _ in candidates):
        candidates.append((outbound, looks_eui64(outbound)))

    if not candidates:
        if outbound:
            return outbound, looks_eui64(outbound), ""
        return None, False, "no global IPv6 address on this machine"

    stable = [a for a, ok in candidates if ok]
    if stable:
        # Prefer a stable address that also matches the outbound prefix.
        if outbound:
            prefix = ":".join(outbound.split(":")[:4])
            same = [a for a in stable if a.startswith(prefix)]
            if same:
                return same[0], True, ""
        return stable[0], True, ""

    if outbound:
        return outbound, False, "only rotating (privacy) addresses found - the URL may change"
    addr = candidates[0][0]
    return addr, False, "only rotating (privacy) addresses found - the URL may change"


# --- free hostnames ------------------------------------------------------
def free_host(addr: str, service: str = SSLIP) -> str:
    """
    Encode an IP into a free wildcard-DNS hostname.

    IPv4: 203.0.113.42            -> 203-0-113-42.sslip.io
    IPv6: 2001:db8:...:5678       -> 2001-db8-...-5678.sslip.io
    """
    if ":" in addr:
        return addr.replace(":", "-").strip("-") + "." + service
    return addr.replace(".", "-") + "." + service


def resolves_to(hostname: str, expected: str) -> bool:
    """Confirm the free DNS service really points the hostname at our address."""
    family = socket.AF_INET6 if ":" in expected else socket.AF_INET
    try:
        got = {info[4][0].split("%")[0] for info in socket.getaddrinfo(hostname, None, family)}
    except socket.gaierror:
        return False
    return expected in got


# --- external reachability self-check -----------------------------------
READER_SERVICE = "https://r.jina.ai/"


def check_reachable_externally(url: str, timeout: float = 25.0):
    """
    Verify the URL is reachable from *outside* this network.

    Fetching it locally proves nothing, so we ask a public reader service to
    fetch it for us. Returns (ok, detail).

    Note: this necessarily discloses the URL (which contains your IP) to that
    third-party service. Skip it with --no-check if you would rather not.
    """
    request = urllib.request.Request(
        READER_SERVICE + url,
        headers={"User-Agent": "TawfikTunnel-selfcheck", "Accept": "text/plain"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(4000).decode("utf-8", "replace")
            return True, body.strip()[:400]
    except urllib.error.HTTPError as exc:
        return False, f"checker returned HTTP {exc.code} (could not reach your server)"
    except urllib.error.URLError as exc:
        return False, f"checker unreachable: {exc.reason}"
    except (OSError, socket.timeout) as exc:
        return False, f"{type(exc).__name__}: {exc}"


# --- summary -------------------------------------------------------------
def survey():
    """Collect everything needed to decide how to expose a local port."""
    v6, v6_stable, v6_note = best_global_ipv6()
    public_v4 = stun_public_ipv4()
    return {
        "ipv6": v6,
        "ipv6_stable": v6_stable,
        "ipv6_note": v6_note,
        "public_ipv4": public_v4,
        "lan_ipv4": lan_ipv4(),
        "gateway": default_gateway(),
        "cgnat": bool(public_v4 and is_cgnat(public_v4)),
        "double_nat": bool(public_v4 and is_private_v4(public_v4)),
    }
