# TawfikTunnel

**Expose your local web server to the internet with a public URL.**
An ngrok-style tunneling tool where *you* own both halves — client **and**
server — so there are no limits, no sign-up, and no third party in your traffic.

Developed by **Dr. Mohammed Tawfik**.

<p align="center">
  <img src="gui/src-tauri/icons/128x128.png" width="88" alt="TawfikTunnel logo">
</p>

- Pure **Python 3**, standard library only — no pip packages needed to run it
- **Cross-platform**: Windows, Ubuntu/Linux, macOS
- Comes in **two versions**: a desktop app and a terminal tool (same engine)
- **Zero cost**: no account, no VPS, no domain, no port forwarding
- **QR code** for the link, generated on your own machine
- Every link is **loaded and proved** before it is called working
- MIT licensed

---

## Requirements — what you need to install

**No Python libraries.** TawfikTunnel imports nothing outside the standard
library, so there is no `pip install` step and no `requirements.txt` to worry
about. `pip install .` declares `dependencies = []`.

What you *do* need:

| | Needed for | Windows | Ubuntu / Debian | macOS |
|---|---|---|---|---|
| **Python 3.9+** | everything | [python.org](https://www.python.org/downloads/) — tick *"Add python.exe to PATH"* | usually preinstalled, else `sudo apt install python3` | preinstalled, or `brew install python` |
| **Tkinter** | the desktop app only | included with Python | **`sudo apt install python3-tk`** | included with Python |
| **OpenSSH client** | `relay` mode only | built in (Windows 10/11) — if missing: *Settings → System → Optional features → OpenSSH Client* | `sudo apt install openssh-client` | built in |

> **Linux users:** Tkinter is the one that catches people out. Debian and Ubuntu
> ship `python3` **without** it, so the desktop app fails with
> `ModuleNotFoundError: No module named 'tkinter'` until you install
> `python3-tk`. The terminal version needs nothing extra.
>
> On Fedora/RHEL the package is `python3-tkinter`; on Arch it is `tk`.

Nothing else. The `examples/flask-demo/` folder is the only part that needs a
third-party package (`pip install flask`), and it is optional — it just gives you
something local to tunnel to.

### Installing (optional)

You can run it straight from the folder with no installation at all. If you'd
rather have it on your PATH:

```bash
cd python
pip install .            # gives you `tawfiktunnel` and `tawfiktunnel-gui`
```

---

## Quick start (one click)

Double-click **`TawfikTunnel-Free.bat`** (Windows) or run
**`./tawfiktunnel-free.sh 8000`** (Linux/macOS). Type the port your app runs on
and you get a public HTTPS link plus a QR code to scan with your phone:

<p align="center">
  <img src="screenshots/terminal-relay.png" width="700" alt="TawfikTunnel giving a verified public HTTPS link and a scannable QR code">
</p>

Nothing to install beyond Python and the `ssh` command that Windows 10/11, Linux
and macOS already ship.

---

## Two versions — pick whichever you prefer

| | Desktop version | Terminal version |
|---|---|---|
| **Start it** | `TawfikTunnel-GUI.bat` (double-click)<br>`./tawfiktunnel-gui.sh` | `TawfikTunnel-CLI.bat` (double-click)<br>`./tawfiktunnel-cli.sh` |
| **Or run** | `python -m tawfiktunnel gui` | `python -m tawfiktunnel share --port 8000` |
| **Best for** | clicking, watching visitors, blocking with a button | servers, SSH sessions, scripting, automation |

Both give the same free public link and the same visitor list. Installing with
`pip install .` also creates two commands: **`tawfiktunnel`** (terminal) and
**`tawfiktunnel-gui`** (desktop).

### Desktop version

<p align="center">
  <img src="screenshots/gui-idle.png" width="420" alt="TawfikTunnel desktop app, ready to start">
  <img src="screenshots/gui-sharing.png" width="420" alt="TawfikTunnel desktop app sharing a link, listing incoming connections">
</p>

Left: ready to go. Right: link confirmed reachable from the internet, with live
incoming connections listed and **Block this visitor** available.

<p align="center">
  <img src="screenshots/gui-qr.png" width="420" alt="TawfikTunnel desktop app with a live verified link">
  <img src="screenshots/gui-qr-popup.png" width="230" alt="The QR code window, scannable with a phone camera">
</p>

Press **QR** and the link opens as a scannable code in its own window, so the
main window stays compact and you can park the code next to the phone you are
scanning with. It is drawn locally — the URL is never sent to an online QR
service.

### Terminal version

<p align="center">
  <img src="screenshots/terminal.png" width="860" alt="TawfikTunnel terminal version showing links and live visitors">
</p>

Every candidate link with who it opens for, then visitors streaming in live. Note
the last line: a non-HTTP probe from an internet scanner, labelled as such.

## Get a free public link in one command

No domain. No VPS. No port forwarding. No account. Nothing to pay.

```bash
cd python
python -m tawfiktunnel share --port 8000
```

```
  SHARE THIS LINK:   http://mysite.2001-db8-1234-5678-9abc-def0-1234-5678.sslip.io:8080
    reaches          localhost:8000
    via              IPv6 direct (no NAT, no port forwarding)

  Checking from outside your network ...
  CONFIRMED: a server on the public internet loaded your page.
             The link works for anyone.
```

Send that link to anyone. **Verified working** — an external browser loaded the
local demo through it.

### How that's possible

Two facts remove the need for a rented server:

1. **IPv6 has no NAT.** The only reason tunnels normally need a middle-man is
   that IPv4 ran out of addresses, so your PC hides behind your router. With
   IPv6 your PC has its own globally routable address — the internet can reach
   it directly.
2. **`sslip.io` is free wildcard DNS.** It resolves any hostname containing an
   IP straight back to that IP, with no signup:
   `mysite.2001-db8-…-5678.sslip.io` → your IPv6. That gives the sub-domain
   routing this tool needs, for free.

`share` runs the server and client together, exposes only the public HTTP port,
and keeps the control channel on `127.0.0.1`.

**The one catch:** your *visitor* also needs IPv6 (most phones on mobile data
have it; some older networks don't). If you need to reach literally everyone, or
you want HTTPS, see [DEPLOY.md](DEPLOY.md) for the VPS route — or use the
one-click relay below, which reaches every device for free.

---

## One click → a link that works everywhere (+ QR for your phone)

Want a link that opens on **every** device — IPv4-only office Wi-Fi, old
phones, anything — with HTTPS, no router setup and no account? Double-click:

```
TawfikTunnel-Free.bat        (Windows)
./tawfiktunnel-free.sh 8000  (Linux / macOS)
```

It asks which local port to share and gives you a public `https://…` link plus
a **QR code you can scan from your phone**:

```
  PUBLIC LINK (works on every device): https://2b9f1c4a7e.lhr.life
     HTTPS, reachable over IPv4 and IPv6.

  Scan to open on a phone (same code, no app needed):

    █▀▀▀▀▀█ █ ▄█▄▀▄   █▀▀▀▀▀█
    █ ███ █ ▀▀▀▀▄█▄██ █ ███ █
    █ ▀▀▀ █ ▀ ▄▀▄██ █ █ ▀▀▀ █
    ▀▀▀▀▀▀▀ ▀ █▄▀▄█ █ ▀▀▀▀▀▀▀
    … (scannable QR)
```

The QR is generated **locally on your machine** — the URL is never sent to an
online QR service.

Under the hood this is `python -m tawfiktunnel relay`: your PC dials *out* over
SSH to a free public relay (`localhost.run`, falling back to `serveo`), which
accepts visitors on your behalf. It **auto-reconnects** if the link drops and
**falls back** to another relay if one is down, so the link stays alive on its
own. Requires the `ssh` command (built into Windows 10/11, Linux and macOS).

> **Privacy — read before sharing anything sensitive.** Relay mode routes your
> traffic through a third-party server, so it is **not anonymous**. There is no
> account (nothing ties the link to you) and each session gets a fresh URL, but
> the relay operator can see the traffic and your ISP can see you connected out.
> For genuine anonymity you need a Tor onion service — see
> [PRIVACY.md](PRIVACY.md), which spells out exactly who can see what.

**Every link is proved before it is announced.** A relay printing a URL only
means it accepted the SSH connection — free relays hand out a hostname and then
drop the traffic. So the link is loaded first, and you get either

```
  VERIFIED: loaded your page through the link (HTTP 200).
```

or a warning telling you *not* to share it. The desktop app shows the same thing:
amber "Checking the link really works…", then green **Live – verified** or red
**Link is not responding – do not share it**.

**Relay options**: `--port/-p`, `--provider {localhost.run,serveo}`,
`--no-qr`, `--no-reconnect`, `--no-fallback`, `--no-verify`.

---

## See who is connecting, and block them

Every incoming connection is reported with the visitor's IP address, method and
path — in the terminal and in the GUI.

**In the terminal**, connections stream as they arrive and you can type commands
while it runs:

```
  > 2001:db8:1234:5678:1::42   GET /  (new visitor)
  > 2001:db8:1234:5678:1::42   GET /health
  > 198.51.100.23                  GET /admin  (new visitor)

block 198.51.100.23
  blocked 198.51.100.23
    x blocked request from 198.51.100.23
```

Commands: `block <ip>`, `unblock <ip>`, `list`, `help`.

**In the GUI**, the *Incoming connections* table shows time, visitor, and
request. Select a row and press **Block this visitor** — blocked addresses turn
red and get an HTTP 403 from then on. **Unblock** reverses it.

You can also start with addresses already blocked:

```python
run_share(local_port=8000, blocked={"198.51.100.23"})
```

Blocking is per-session and matches on the visitor's address. It is a quick way
to shut out a nuisance, not a substitute for authentication in your app.

---

## Manual mode (your own server, 3 terminals)

Requires only Python 3.9+.

```bash
# 1. something to expose — the included Flask demo (needs: pip install flask)
cd examples/flask-demo && python app.py            # http://localhost:8000

# 2. the tunnel server
cd python && python -m tawfiktunnel serve --http-port 8080 --control-port 9000

# 3. the tunnel client
cd python && python -m tawfiktunnel --port 8000 --subdomain myapp
```

Open **http://myapp.localhost:8080** — you're going through the tunnel.

### The desktop app

```bash
cd python && python -m tawfiktunnel gui
```

Set the local port, optionally a sub-domain, fill in your server's host/port,
and press **Start tunnel**. The public URL appears with Copy/Open buttons.

---

## Commands

```bash
python -m tawfiktunnel relay --port 8000            # FREE link for EVERY device + QR
python -m tawfiktunnel share --port 8000            # FREE IPv6 link, no third party
python -m tawfiktunnel --port 8000                  # open a tunnel to a server
python -m tawfiktunnel gui                          # desktop app
python -m tawfiktunnel serve                        # run a server
python -m tawfiktunnel set-auth --key KEY           # save a key for next time
python -m tawfiktunnel --help
```

Or just double-click **`TawfikTunnel-Free.bat`** (Windows) / run
**`./tawfiktunnel-free.sh`** (Linux/macOS) for the relay link with a QR, no
typing.

**`relay` options**: `--port/-p`, `--provider {localhost.run,serveo}`,
`--subdomain/-s` (serveo only), `--no-qr`, `--no-reconnect`, `--no-fallback`.
See [PRIVACY.md](PRIVACY.md) — relay traffic passes through a third party.

**`share` options**: `--port/-p`, `--host`, `--subdomain/-s`, `--http-port`,
`--control-port`, `--no-check` (skip the external reachability check, which
discloses your URL to a public reader service)

**Client options**: `--port/-p`, `--host`, `--subdomain/-s`, `--key/-k`,
`--server`, `--control-port`, `--tls`, `--insecure`, `--no-reconnect`,
`--verbose/-v`

**Server options**: `--http-port`, `--control-port`, `--bind`, `--domain`,
`--auth-key`, `--public-scheme`, `--fallback`

`--fallback` routes requests with no matching sub-domain to the only open
tunnel — use it to serve from a bare IP with no domain name.

---

## How it works

```
   visitor                     YOUR SERVER (public IP)              YOUR PC
  ────────                    ──────────────────────              ─────────
  browser  ──HTTP :80──▶  public listener                                  
                              │  routes by Host: myapp.<domain>            
                              ▼                                            
                          control channel  ◀──── one TCP conn ────  client  
                          (length-prefixed frames,                    │     
                           one stream per request)                    ▼     
                                                              localhost:8000
```

- Every public connection becomes a **stream** multiplexed over one client↔server
  TCP connection, so the client needs **no inbound ports** — it only dials out.
- Requests are routed by the `Host` header's sub-domain.
- The client reconnects automatically with backoff.
- The wire protocol is in [`python/tawfiktunnel/protocol.py`](python/tawfiktunnel/protocol.py).

### Rename / rebrand

All product naming and default servers live in one file:
[`python/tawfiktunnel/brand.py`](python/tawfiktunnel/brand.py).

---

## Tests

```bash
cd python && python -m tests.test_e2e
```

Spins up a real server, a real local service and a real client, then asserts on
traffic driven through the public port:

```
  [PASS] routes sub-domain from Host header
  [PASS] refuses to start when the public port is taken
  [PASS] relay builds the right ssh command
  [PASS] relay never forwards to the name 'localhost'
  [PASS] qr encodes a tunnel URL
  [PASS] qr has all three finder patterns
  [PASS] link check confirms a link that really serves
  [PASS] link check catches a link that serves nothing
  [PASS] rejects a bad auth key
  [PASS] relays a request to the local service
  [PASS] relays a 200 KB response without corruption
  [PASS] handles 8 concurrent requests
  [PASS] blocks a visitor address
  [PASS] tunnel is gone after the client stops
  ...
  31 passed, 0 failed
```

Two of those guard bugs that were painful to find, and are easy to reintroduce:
forwarding to the **name** `localhost` breaks the tunnel on Windows (it resolves
to `::1` first, while dev servers bind IPv4 only), and a relay handing out a URL
does **not** mean the link actually serves anything.

---

## Layout

```
TawfikTunnel/
├── DEPLOY.md                    ← how to make it publicly reachable
├── PRIVACY.md                   ← who can see what, in each mode
├── python/                      ← the implementation (stdlib only)
│   ├── tawfiktunnel/
│   │   ├── brand.py             ← all naming/defaults in one file
│   │   ├── protocol.py          ← wire format
│   │   ├── client.py            ← tunnel client
│   │   ├── server.py            ← tunnel server
│   │   ├── share.py             ← free IPv6 link mode
│   │   ├── relay.py             ← free relay link + verification
│   │   ├── qr.py                ← local QR encoder (no online service)
│   │   ├── cli.py               ← command line
│   │   └── gui.py               ← Tkinter desktop app
│   └── tests/test_e2e.py
├── deploy/                      ← systemd unit + Caddyfile (HTTPS)
├── examples/flask-demo/         ← Flask app to test with
└── core/, gui/                  ← earlier Rust + Tauri implementation (optional)
```

The `core/` (Rust client) and `gui/` (Tauri) directories are an earlier
implementation of the same idea, kept for reference. **The Python version is the
one to use** — it needs no compiler and includes the server.

---

## Security

Opening a tunnel makes a local service **reachable from the internet**.

- Always set `--auth-key` on a public server.
- Never tunnel an unauthenticated admin panel, database UI, or private data.
- Prefer HTTPS (see [DEPLOY.md](DEPLOY.md) — Caddy config included).
- Stop tunnels when you're finished.

## Privacy

`relay` mode routes your traffic through a free third-party server, so the relay
operator can see it — convenient, but **not anonymous**. `share` mode has no
middle-man at all, and your own server (see [DEPLOY.md](DEPLOY.md)) puts you in
control of the whole path. [PRIVACY.md](PRIVACY.md) sets out exactly what each
mode exposes, and what to use if you need real anonymity.

---

## Author

**Dr. Mohammed Tawfik**
📧 [kmkhol01@gmail.com](mailto:kmkhol01@gmail.com)

Designed, written and maintained by Dr. Mohammed Tawfik.

---

## Contributing

Issues and pull requests are welcome.

1. Fork the repository and create a branch for your change.
2. Keep the Python side **standard library only** — no runtime dependencies.
3. Add or update a test in `python/tests/test_e2e.py` and make sure the suite
   passes:

   ```bash
   cd python && python -m tests.test_e2e
   ```

4. Match the existing style: clear names, and comments that explain *why*
   something is done rather than restating the code.
5. Open a pull request describing the problem your change solves.

Please do not add runtime dependencies or third-party services without
discussing it first — staying dependency-free and self-hosted is the point of
this project.

---

## License

MIT — see [`LICENSE`](LICENSE). Copyright © Dr. Mohammed Tawfik.
The Rust `core/` directory derives from
[`tunnelto`](https://github.com/agrinman/tunnelto); attribution in [`NOTICE`](NOTICE).
