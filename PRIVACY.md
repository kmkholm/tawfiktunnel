# Privacy — who can see what

TawfikTunnel needs no account and stores nothing about you. But "no account" is
not the same as "anonymous", and it would be dishonest to imply otherwise. This
page lays out exactly what each mode exposes, so you can choose the right one.

## The one rule of tunnels

A tunnel makes a machine behind a router reachable from the internet. Something
always has to sit at a publicly reachable address and pass traffic through. That
"something" — whoever runs it — is in a position to see the traffic. There is no
tunnel design that removes this; you only get to choose **who** the middle-man is
and **how much** they can see.

## Mode by mode

### `share` (free IPv6 link) — no middle-man

- **Path:** visitor → your PC directly, over your own IPv6 address.
- **Who can see the traffic:** nobody in the middle. It goes straight to your
  machine. (Your ISP and the visitor's ISP see that a connection happened, and
  its size/timing, as with any internet traffic. If your app is plain HTTP, that
  ISP-level observer can also read the contents — use HTTPS in your app, or a
  VPS with TLS, to prevent that.)
- **Ties to your identity:** the link literally contains your IPv6 address.
- **Best when:** you want the least exposure to third parties and your visitors
  have IPv6.

### `relay` (localhost.run / serveo) — a third-party middle-man

- **Path:** visitor → the relay's public server → (SSH tunnel) → your PC.
- **Who can see the traffic:** the **relay operator**. All requests and
  responses pass through their server. They terminate the HTTPS there, so
  "HTTPS" protects the visitor↔relay hop, **not** the relay itself — the
  operator sees your traffic in the clear.
- **Ties to your identity:** none by default — no signup, no email, and the
  hostname is random and changes every session. But your ISP sees you opened an
  outbound SSH connection to that relay, and the relay sees your IP.
- **Not anonymous.** Use it for convenience (a demo, a quick share), not for
  anything you need to keep private from the relay.
- **Best when:** you need a link that works on every device with zero setup and
  the content isn't sensitive.

### `serve` on your own VPS — you are the middle-man

- **Path:** visitor → your VPS → your PC.
- **Who can see the traffic:** only you (you run the server). See
  [DEPLOY.md](DEPLOY.md).
- **Ties to your identity:** the VPS is rented in your name and its IP is fixed.
- **Best when:** you want a stable custom domain and control the whole path.

## What TawfikTunnel itself records

Nothing that leaves your machine. Visitor IPs are shown live in the terminal and
GUI so you can block abuse; they are held in memory for the session and not
written anywhere or sent anywhere. The QR code is generated locally — your URL
is never handed to an online QR service. The optional external reachability
check in `share` mode is the one time a URL is disclosed to a third party (a
public "is this reachable" service); turn it off with `--no-check`.

## If you need genuine anonymity

None of the modes above hide you from *both* the middle-man and your ISP. For
that, the right tool is a **Tor onion service**, which is outside what this
project does but easy to run alongside it:

1. Install the Tor client (the Tor Project's `tor` package, or the Tor Browser
   bundle which ships it).
2. Add an onion service in your `torrc`, pointing at your local port:

   ```
   HiddenServiceDir /var/lib/tor/mysite/
   HiddenServicePort 80 127.0.0.1:8000
   ```

3. Restart Tor and read the generated `hostname` file — you get a
   `something.onion` address.

Why this is different: the connection is end-to-end encrypted and relayed
through several volunteer nodes, so no single party sees both who you are and
what you serve, and there is no company operating the middle-man. The trade-off
is that visitors must open the `.onion` link in the Tor Browser, and it is
slower. That is the honest price of real anonymity — a free HTTP relay cannot
provide it, no matter how it is configured.

---

*Rule of thumb: `share` exposes the least to others; `relay` is the convenient
default but the operator sees your traffic; your own `serve` VPS puts you in
control; Tor is the only path that is actually anonymous.*
