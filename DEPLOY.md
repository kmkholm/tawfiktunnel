# How to let real people reach your site

## Want a link that works on EVERY device? Use relay mode

```bash
cd python
python -m tawfiktunnel relay --port 8000
```

It prints something like `https://2b9f1c4a7e.lhr.life` — **HTTPS, reachable over
IPv4 and IPv6, so it opens on any phone or computer.** No router setup, no
account, nothing to install (Windows/Linux/macOS all ship `ssh`).

The trade-off: your traffic passes through a free third-party relay
(localhost.run), and the hostname changes each session. Everything else in this
file keeps the traffic on your own machine.

### Why not just wrap the IPv6 link in a proxy site?

Tempting, and it half-works, but measured against a real IPv6-only tunnel:

| Proxy | Result |
|---|---|
| `r.jina.ai` | HTTP 200, but `text/plain` — CSS/JS/images stripped, serves a cached snapshot |
| `api.codetabs.com` | 522 — cannot reach the site |
| `api.allorigins.win` | 520 — cannot reach the site |
| `corsproxy.io` | 403 |
| `thingproxy` | no response |
| `whateverorigin.org` | 301 |

Only one of six could connect at all, and it returns plain text rather than your
page. The reason is not blocking, so **switching to a different proxy site does
not help**: nearly all of them are IPv4-only and therefore physically cannot
reach an IPv6-only origin. They are also read-only (no POST) and rate limited.

Relay mode is the working version of that same idea: a machine with IPv4 in the
middle, but a real HTTP proxy that passes your page through untouched.

---


## The free way — no domain, no VPS, no payment, no port forwarding

```bash
cd python
python -m tawfiktunnel share --port 8000
```

That's it. It prints a link like:

```
  SHARE THIS LINK:   http://mysite.2001-db8-1234-5678-9abc-def0-1234-5678.sslip.io:8080
    reaches          localhost:8000
    via              IPv6 direct (no NAT, no port forwarding)

  Checking from outside your network ...
  CONFIRMED: a server on the public internet loaded your page.
             The link works for anyone.
```

Send that link to anyone. **This was tested and verified working** — an external
browser on another continent loaded the local Flask demo through it.

### Why this works (the trick)

Everyone assumes you need to rent a server, because that is how ngrok works. Two
facts make it unnecessary:

1. **IPv6 has no NAT.** The whole reason you normally need a middle-man server
   is that IPv4 ran out of addresses, so your PC hides behind your router and
   cannot accept incoming connections. IPv6 has so many addresses that **your PC
   gets its own real, globally routable address.** No forwarding, no relay — the
   internet can talk to your machine directly. Your PC already has one:
   `2001:db8:1234:5678:9abc:def0:1234:5678`.

2. **`sslip.io` is free wildcard DNS.** People need a *name*, not an IP, and this
   tool routes by sub-domain. sslip.io resolves any hostname containing an IP
   straight back to that IP — no signup, no cost, no configuration:

   ```
   mysite.2001-db8-1234-5678-9abc-def0-1234-5678.sslip.io  ->  that IPv6
   ```

   Colons become dashes. Any sub-domain prefix you like still resolves, which is
   exactly what the tunnel needs.

Put them together and **you are your own ngrok**, with no third party involved.

`share` runs the server and client together in one process, binds the public
port to all interfaces, and keeps the **control channel on `127.0.0.1`** so
nobody on the internet can open tunnels through your machine.

### The one real limitation — read this

**Your visitor also needs IPv6.** Roughly half of internet users have it (most
mobile networks do; some older home and corporate networks do not). If a visitor
is on an IPv4-only network they get:

```
This site can't be reached
... took too long to respond.
```

That message does **not** mean your setup is broken. It means that particular
device has no IPv6 route. Confirm by opening <https://test-ipv6.com> on it — if
it reports no IPv6, that's the cause.

`share` tells you this up front: it tests every link from outside and labels each
one `[CONFIRMED WORKING]` or `[not reachable]`, with a note on who can open it.

### Making it work for EVERY visitor — still free

Add one port-forward rule to your router. You have a real public IPv4 and are
not behind carrier NAT, so this works:

1. Open your router's admin page — usually `http://192.168.1.1`
2. Find **Port Forwarding** (may be under NAT, Virtual Server, or Advanced)
3. Add: external **TCP 8080** → your PC's LAN IP, port **8080**
4. Save and re-run `share`

Now the IPv4 link it prints (`http://<name>.203-0-113-42.sslip.io:8080`) opens
for **everyone**, IPv6 or not. `share` re-tests and will mark it
`[CONFIRMED WORKING]`.

Your router has UPnP and NAT-PMP disabled, so this rule cannot be added
automatically — it's a one-time manual step.

### If you can't touch the router at all

Windows ships OpenSSH, so a free, no-signup, no-download relay works for
everyone (IPv4 + HTTPS), at the cost of using someone else's server:

```bash
ssh -R 80:localhost:8000 nokey@localhost.run
```

It prints a public `https://...lhr.life` URL. This is not your own
infrastructure — it's a third-party free service — but it needs nothing
installed and no account.

### Other caveats

| Issue | What to do |
|---|---|
| Link stops working after a router reboot | Your ISP may rotate the IPv6 prefix. Just re-run `share` for a fresh link. |
| Firewall blocks it | Allow inbound TCP on the public port (default 8080) for Python. `share` tells you if it is blocked. |
| It's `http://`, not `https://` | Fine for demos. Browsers warn on password fields. For HTTPS see Option 2, or look at `traefik.me`, which offers free wildcard DNS *with* valid certificates. |
| The URL contains your IP address | It reveals your home IP (every website you visit already sees it). If your address is EUI-64 based it also encodes your network card's MAC. |
| Anyone with the link can reach your service | Stop sharing when done. Never expose an unauthenticated admin panel. |

### Useful flags

```bash
python -m tawfiktunnel share --port 3000 --subdomain myapp   # pick the name
python -m tawfiktunnel share --port 8000 --http-port 9999    # different public port
python -m tawfiktunnel share --port 8000 --no-check          # skip the external
                                                             # check (it sends your
                                                             # URL to a public
                                                             # reader service)
```

---

## Option 2 — A VPS (when you need *everyone* to reach it, plus HTTPS)

Only worth it if you need IPv4 visitors, a pretty domain, or HTTPS. ~$4–6/month,
or a free tier (Oracle Cloud Always Free).

### 1. Point a domain at it

```
Type   Name                  Value
A      tunnel.example.com    <YOUR_VPS_IP>
A      *.tunnel.example.com  <YOUR_VPS_IP>     <-- wildcard matters
```

### 2. Run the server on the VPS

```bash
sudo apt update && sudo apt install -y python3 git
git clone <your-repo> tawfiktunnel && cd tawfiktunnel/python

python3 -m tawfiktunnel serve \
    --domain tunnel.example.com --http-port 80 --control-port 9000 \
    --auth-key "a-long-random-secret"

sudo ufw allow 80/tcp && sudo ufw allow 9000/tcp
```

Keep it alive with the included unit file:

```bash
sudo cp deploy/tawfiktunnel.service /etc/systemd/system/
sudo nano /etc/systemd/system/tawfiktunnel.service    # set domain + key
sudo systemctl daemon-reload && sudo systemctl enable --now tawfiktunnel
```

Binding port 80 as a non-root user:
`sudo setcap 'cap_net_bind_service=+ep' /usr/bin/python3`

### 3. Connect from your PC

```bash
python -m tawfiktunnel --port 8000 \
    --server tunnel.example.com --control-port 9000 \
    --key "a-long-random-secret" --subdomain myapp
```

Share `http://myapp.tunnel.example.com`.

### 4. HTTPS

[Caddy](https://caddyserver.com) gets certificates automatically — config in
[`deploy/Caddyfile`](deploy/Caddyfile):

```bash
sudo apt install -y caddy
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile   # edit domain + email
sudo systemctl restart caddy
```

Then run the server on 8080 with `--public-scheme https`. Wildcard certificates
need a DNS-01 challenge (a Caddy build with your DNS provider's plugin); a fixed
set of sub-domains works without that.

### No domain, only a VPS IP?

```bash
python3 -m tawfiktunnel serve --http-port 80 --fallback --auth-key SECRET
```

`--fallback` sends any unmatched request to the only open tunnel, so
`http://<VPS_IP>` just works — one tunnel at a time, no HTTPS.

---

## Option 3 — IPv4 port forwarding on your own router

Only if you need IPv4 visitors but don't want a VPS.

Your public IPv4 is `203.0.113.42` and it is **not** behind carrier NAT, so this
can work:

1. Forward external TCP `8080` → your PC's LAN IP (`192.168.1.12`) port `8080`.
2. Share the IPv4 link `share` already prints for you:
   `http://mysite.203-0-113-42.sslip.io:8080`
3. Home IPs change; free dynamic DNS (DuckDNS, No-IP) gives a stable name.

Caveats: many ISPs block inbound port 80/443 on home lines; if your ISP ever
moves you behind **CGNAT** (address in `100.64.0.0/10`) this stops working
entirely — `share` detects and warns about that. UPnP is disabled on your router,
so the forward must be added by hand.

---

## Which should you pick?

| Situation | Do this |
|---|---|
| Share with friends/colleagues right now, spend nothing | **Option 1 — `share`** |
| Every visitor must be able to open it, or you need HTTPS | Option 2 (VPS) |
| Need IPv4 visitors, no VPS, willing to touch the router | Option 3 |

---

## Security before you expose anything

- A tunnel makes a local service **publicly reachable**. Don't tunnel an
  unauthenticated admin panel, a database UI, or anything with private data.
- `share` keeps the control channel on loopback. If you run `serve` on a public
  machine, **always** set `--auth-key`.
- Prefer HTTPS for anything with logins.
- Stop sharing when you're finished.
