"""
TawfikTunnel — Flask demo server.

A tiny local web app used to test tunneling. Run it, then expose it with
TawfikTunnel (GUI or CLI) and open the public URL from any device.

    pip install -r requirements.txt
    python app.py               # serves on http://localhost:8000

Then, in another terminal:

    tawfiktunnel --port 8000
"""
import datetime
import os
import socket

from flask import Flask, jsonify, request

app = Flask(__name__)
STARTED = datetime.datetime.now()

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>TawfikTunnel — Flask demo</title>
  <style>
    :root {{ color-scheme: light dark; }}
    body {{ font-family: -apple-system, Segoe UI, Roboto, sans-serif;
           display: grid; place-items: center; min-height: 100vh; margin: 0;
           background: linear-gradient(150deg, #14b8a6, #6366f1); color: #fff; }}
    .card {{ background: rgba(0,0,0,.22); padding: 34px 40px; border-radius: 18px;
            text-align: center; backdrop-filter: blur(6px); max-width: 460px; }}
    .logo {{ width: 64px; height: 64px; border-radius: 16px; background: #fff;
            color: #4f46e5; font-weight: 800; font-size: 38px; display: grid;
            place-items: center; margin: 0 auto 16px; }}
    h1 {{ margin: 0 0 6px; font-size: 24px; }}
    p {{ margin: 6px 0; opacity: .92; }}
    code {{ background: rgba(255,255,255,.18); padding: 2px 7px; border-radius: 6px; }}
    .meta {{ font-size: 13px; opacity: .85; margin-top: 18px; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="logo">T</div>
    <h1>It works! 🎉</h1>
    <p>This page is served by a local Flask app and reached you through
       <strong>TawfikTunnel</strong>.</p>
    <p>You are connected as <code>{host}</code></p>
    <div class="meta">
      Served by host <code>{server}</code><br>
      Uptime: {uptime}s &middot; Path: <code>{path}</code>
    </div>
  </div>
</body>
</html>"""


@app.route("/")
def index():
    uptime = int((datetime.datetime.now() - STARTED).total_seconds())
    return PAGE.format(
        host=request.headers.get("X-Forwarded-Host", request.host),
        server=socket.gethostname(),
        uptime=uptime,
        path=request.path,
    )


@app.route("/health")
def health():
    return jsonify(status="ok", service="tawfiktunnel-flask-demo")


@app.route("/api/echo", methods=["GET", "POST"])
def echo():
    return jsonify(
        method=request.method,
        args=request.args.to_dict(),
        json=request.get_json(silent=True),
        headers={k: v for k, v in request.headers.items()},
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f" * TawfikTunnel Flask demo on http://localhost:{port}")
    # threaded=True so parallel browser connections (page + favicon + keep-alive)
    # don't queue behind each other.
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
