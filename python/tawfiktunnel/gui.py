"""
TawfikTunnel desktop GUI (Tkinter).

Cross-platform (Windows / Ubuntu / macOS) and dependency-free - Tkinter ships
with Python. The tunnel client runs on an asyncio loop in a background thread;
events are marshalled back onto the Tk main thread with `after()`.

    python -m tawfiktunnel gui
"""

import asyncio
import queue
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from . import brand
from .cli import load_key, save_key
from .client import ClientOptions, TunnelClient

# --- palette -------------------------------------------------------------
BG = "#f4f5f7"
CARD = "#ffffff"
TEXT = "#1b1f27"
MUTED = "#6b7280"
BORDER = "#e2e5ea"
ACCENT = "#4f46e5"
ACCENT_DARK = "#4338ca"
TEAL = "#14b8a6"
INDIGO = "#6366f1"
OK = "#16a34a"
WARN = "#d97706"
DANGER = "#dc2626"

FONT = "Segoe UI"


def _blend(c1: str, c2: str, t: float) -> str:
    """Linear blend of two #rrggbb colours."""
    a = tuple(int(c1[i : i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i : i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class TunnelApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.client = None
        self.loop = None
        self.thread = None
        self.running = False
        self.public_url = ""
        self.server = None            # set once share mode creates it
        self.blocked_ips = set()
        self.request_total = 0

        root.title(brand.PRODUCT_NAME)
        root.configure(bg=BG)
        # 720 is the measured height at which every control still fits in the
        # worst case (relay note showing, a long error message wrapped over two
        # lines); below it the packer starts dropping the visitor list. The
        # Start/Stop button survives any size - it is packed against the bottom
        # edge before the body - but the rest should not have to.
        root.geometry("620x780")
        root.minsize(560, 720)

        # Order matters. The footer and the Start/Stop button are packed against
        # the bottom edge *before* the form, so the packer reserves their space
        # first and the form only gets what is left. Packed the other way round,
        # anything that grows the middle of the window (opening the QR panel)
        # pushed the button off the bottom and left no way to stop the tunnel.
        self._build_styles()
        self._build_header()
        self._build_status()
        self._build_footer()
        self._build_actions()
        self._build_form()

        self._on_mode_change()   # free mode is the default, so hide server fields
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(80, self._drain_events)

    # --- chrome -----------------------------------------------------------
    def _build_styles(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="flat")
        style.configure("TLabel", background=BG, foreground=TEXT, font=(FONT, 10))
        style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=(FONT, 10))
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 17, "bold"))
        style.configure("Field.TLabel", background=BG, foreground=TEXT, font=(FONT, 9, "bold"))
        style.configure("Status.TLabel", background=CARD, foreground=TEXT, font=(FONT, 11, "bold"))
        style.configure(
            "URL.TLabel", background=CARD, foreground=ACCENT, font=("Consolas", 10)
        )
        style.configure("TEntry", fieldbackground="white", bordercolor=BORDER, font=(FONT, 10))
        style.configure(
            "TCheckbutton", background=BG, foreground=TEXT, font=(FONT, 9)
        )
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure(
            "Ghost.TButton", font=(FONT, 9, "bold"), padding=(10, 4), background=CARD
        )

    def _build_header(self):
        head = ttk.Frame(self.root, style="TFrame")
        head.pack(fill="x", padx=22, pady=(20, 14))

        # gradient logo tile with a "T"
        logo = tk.Canvas(head, width=52, height=52, bg=BG, highlightthickness=0)
        logo.pack(side="left")
        for i in range(52):
            logo.create_line(0, i, 52, i, fill=_blend(TEAL, INDIGO, i / 51))
        # mask the corners to fake a rounded tile
        for corner in ((0, 0), (52, 0), (0, 52), (52, 52)):
            logo.create_oval(
                corner[0] - 13, corner[1] - 13, corner[0] + 13, corner[1] + 13,
                fill=BG, outline=BG,
            )
        logo.create_text(26, 26, text="T", fill="white", font=(FONT, 24, "bold"))

        text = ttk.Frame(head, style="TFrame")
        text.pack(side="left", padx=(14, 0), anchor="w")
        ttk.Label(text, text=brand.PRODUCT_NAME, style="Title.TLabel").pack(anchor="w")
        ttk.Label(text, text=brand.TAGLINE, style="Muted.TLabel").pack(anchor="w")

    def _build_status(self):
        wrap = tk.Frame(self.root, bg=BORDER)
        wrap.pack(fill="x", padx=22)
        card = tk.Frame(wrap, bg=CARD)
        card.pack(fill="both", padx=1, pady=1)
        self.card = card

        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", padx=16, pady=(14, 4))
        self.dot = tk.Canvas(row, width=12, height=12, bg=CARD, highlightthickness=0)
        self.dot.pack(side="left")
        self._dot_id = self.dot.create_oval(2, 2, 11, 11, fill=MUTED, outline="")
        self.status_label = ttk.Label(row, text="Not running", style="Status.TLabel")
        self.status_label.pack(side="left", padx=(9, 0))

        self.url_row = tk.Frame(card, bg=CARD)
        # Pack the buttons before the label so a long hostname (an IPv6-derived
        # one is ~64 characters) can never squeeze them out of the row.
        btns = tk.Frame(self.url_row, bg=CARD)
        btns.pack(side="right", anchor="n")
        self.copy_btn = ttk.Button(btns, text="Copy", style="Ghost.TButton", command=self._copy_url)
        self.copy_btn.pack(side="left", padx=3)
        self.qr_btn = ttk.Button(btns, text="QR", style="Ghost.TButton", command=self._toggle_qr)
        self.qr_btn.pack(side="left", padx=(0, 3))
        ttk.Button(btns, text="Open", style="Ghost.TButton", command=self._open_url).pack(side="left")
        self.url_label = ttk.Label(
            self.url_row, text="", style="URL.TLabel", cursor="hand2", wraplength=330
        )
        self.url_label.pack(side="left", fill="x", expand=True)
        self.url_label.bind("<Button-1>", lambda _e: self._open_url())

        # The QR opens in its own window (see _toggle_qr), so the main window
        # stays short. Drawn locally - the URL never reaches an online service.
        self.qr_canvas = None
        self.qr_window = None
        self.qr_visible = False

        self.detail_label = ttk.Label(card, text="", style="CardMuted.TLabel")
        self.detail_label.pack(anchor="w", padx=16, pady=(0, 14))

    def _build_form(self):
        form = ttk.Frame(self.root, style="TFrame")
        form.pack(fill="both", expand=True, padx=22, pady=(16, 0))

        self.port = tk.StringVar(value="8000")
        self.local_host = tk.StringVar(value="localhost")
        self.subdomain = tk.StringVar(value="")
        self.key = tk.StringVar(value=load_key() or "")
        self.server_host = tk.StringVar(value=brand.DEFAULT_SERVER_HOST)
        self.control_port = tk.StringVar(value=str(brand.DEFAULT_CONTROL_PORT))
        self.use_tls = tk.BooleanVar(value=False)
        self.free_mode = tk.BooleanVar(value=True)
        self.public_port = tk.StringVar(value="8080")
        self.relay_mode = tk.BooleanVar(value=False)
        # Free mode runs its own server, so let the OS pick the internal control
        # port; a fixed one would clash with another tunnel already running.
        self.free_control_port = 0

        grid = ttk.Frame(form, style="TFrame")
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        self._field(grid, "Local port", self.port, 0, 0)
        self._field(grid, "Local host", self.local_host, 0, 1)
        self._field(grid, "Subdomain (optional)", self.subdomain, 1, 0)
        self._field(grid, "Auth key (optional)", self.key, 1, 1, show="•")

        keyrow = ttk.Frame(form, style="TFrame")
        keyrow.pack(fill="x", pady=(4, 0))
        ttk.Button(keyrow, text="Save key", style="Ghost.TButton", command=self._save_key).pack(side="right")

        sep = tk.Frame(form, bg=BORDER, height=1)
        sep.pack(fill="x", pady=14)

        # --- free mode: no server, no domain, no payment ------------------
        ttk.Checkbutton(
            form,
            text="Free public link  (uses your IPv6 - no server or domain needed)",
            variable=self.free_mode,
            command=self._on_mode_change,
        ).pack(anchor="w")
        ttk.Label(
            form,
            text="Visitors need IPv6 (most phones on mobile data do).",
            style="Muted.TLabel",
        ).pack(anchor="w", padx=(22, 0))

        ttk.Checkbutton(
            form,
            text="Works on EVERY device  (uses a free outside relay, gives HTTPS)",
            variable=self.relay_mode,
            command=self._on_mode_change,
        ).pack(anchor="w", pady=(6, 0))
        self.relay_note = ttk.Label(
            form,
            text="Your traffic passes through localhost.run. No router setup needed.",
            style="Muted.TLabel",
        )
        self.relay_note.pack(anchor="w", padx=(22, 0))

        self.free_box = ttk.Frame(form, style="TFrame")
        self.free_box.pack(fill="x", pady=(8, 0))
        port_row = ttk.Frame(self.free_box, style="TFrame")
        port_row.pack(anchor="w", padx=(22, 0))
        ttk.Label(port_row, text="Public port", style="Field.TLabel").pack(side="left")
        ttk.Entry(port_row, textvariable=self.public_port, width=8).pack(
            side="left", padx=(8, 0), ipady=2
        )
        ttk.Label(
            port_row,
            text="(the port in your link; a free one is picked if this is busy)",
            style="Muted.TLabel",
        ).pack(side="left", padx=(8, 0))

        self.server_box = ttk.Frame(form, style="TFrame")
        self.server_box.pack(fill="x", pady=(12, 0))
        ttk.Label(self.server_box, text="Tunnel server", style="Field.TLabel").pack(anchor="w")
        sgrid = ttk.Frame(self.server_box, style="TFrame")
        sgrid.pack(fill="x", pady=(6, 0))
        sgrid.columnconfigure(0, weight=1)
        sgrid.columnconfigure(1, weight=1)
        self._field(sgrid, "Server host", self.server_host, 0, 0)
        self._field(sgrid, "Control port", self.control_port, 0, 1)
        ttk.Checkbutton(
            self.server_box, text="Use TLS for the control channel", variable=self.use_tls
        ).pack(anchor="w", pady=(8, 0))

        self._build_visitors(form)

    def _build_visitors(self, form):
        """Live list of incoming connections, with block / unblock controls."""
        header = ttk.Frame(form, style="TFrame")
        header.pack(fill="x", pady=(16, 4))
        self.visitor_header = header
        ttk.Label(header, text="Incoming connections", style="Field.TLabel").pack(side="left")
        self.visitor_count = ttk.Label(
            header, text="everyone allowed by default", style="Muted.TLabel"
        )
        self.visitor_count.pack(side="left", padx=(8, 0))

        # Reserve the row of buttons against the bottom *before* packing the list
        # above it. Packed the other way round, the expanding list claimed the
        # space first and clipped Block/Unblock/Clear off the window.
        actions = ttk.Frame(form, style="TFrame")
        actions.pack(fill="x", side="bottom", pady=(6, 0))
        ttk.Button(actions, text="Block this visitor", style="Ghost.TButton",
                   command=self._block_selected).pack(side="left")
        ttk.Button(actions, text="Unblock", style="Ghost.TButton",
                   command=self._unblock_selected).pack(side="left", padx=6)
        ttk.Button(actions, text="Clear list", style="Ghost.TButton",
                   command=self._clear_visitors).pack(side="right")

        wrap = tk.Frame(form, bg=BORDER)
        wrap.pack(fill="both", expand=True)
        # A short default height keeps the whole window usable on a laptop
        # screen; the frame is set to expand, so the list grows into whatever
        # space is going spare and scrolls once it runs out.
        self.visitors = ttk.Treeview(
            wrap,
            columns=("time", "ip", "request", "state"),
            show="headings",
            height=4,
            selectmode="browse",
        )
        for column, title, width in (
            ("time", "Time", 62),
            ("ip", "Visitor", 250),   # IPv6 addresses are long
            ("request", "Request", 130),
            ("state", "", 58),
        ):
            self.visitors.heading(column, text=title)
            self.visitors.column(column, width=width, anchor="w", stretch=(column == "request"))
        scroll = ttk.Scrollbar(wrap, orient="vertical", command=self.visitors.yview)
        self.visitors.configure(yscrollcommand=scroll.set)
        self.visitors.pack(side="left", fill="both", expand=True, padx=1, pady=1)
        scroll.pack(side="right", fill="y")
        self.visitors.tag_configure("blocked", foreground=DANGER)
        self.visitor_actions = actions

    # --- visitor actions --------------------------------------------------
    def _selected_ip(self):
        selection = self.visitors.selection()
        if not selection:
            self.error_label.configure(
                text="Select a row in the connections list first.", foreground=WARN
            )
            return None
        return self.visitors.item(selection[0], "values")[1]

    def _apply_block(self, ip: str, block: bool):
        if self.server is None or self.loop is None:
            self.error_label.configure(
                text="Start sharing before blocking visitors.", foreground=WARN
            )
            return
        # Mutating the blocked set is atomic under the GIL, so call it directly;
        # deferring to the loop would leave the display briefly out of date.
        if block:
            self.server.block(ip)
        else:
            self.server.unblock(ip)
        if block:
            self.blocked_ips.add(ip)
        else:
            self.blocked_ips.discard(ip)
        self._refresh_visitor_states()
        self._update_counts()
        self.error_label.configure(
            text=f"{'Blocked' if block else 'Unblocked'} {ip}", foreground=MUTED
        )

    def _block_selected(self):
        ip = self._selected_ip()
        if ip:
            self._apply_block(ip, True)

    def _unblock_selected(self):
        ip = self._selected_ip()
        if ip:
            self._apply_block(ip, False)

    def _clear_visitors(self):
        for item in self.visitors.get_children():
            self.visitors.delete(item)
        self.visitor_count.configure(text="")

    def _refresh_visitor_states(self):
        for item in self.visitors.get_children():
            values = list(self.visitors.item(item, "values"))
            blocked = values[1] in self.blocked_ips
            values[3] = "blocked" if blocked else ""
            self.visitors.item(item, values=values, tags=("blocked",) if blocked else ())

    def _add_visitor(self, info: dict):
        ip = info.get("visitor", "?")
        method = info.get("method") or ""
        path = info.get("path") or ""
        request = f"{method} {path}".strip() or "(refused)"
        if info.get("action") == "blocked":
            # Record the refused attempt, but do not touch self.blocked_ips: that
            # set is the current policy, driven only by the buttons. Events are
            # drained on a timer, so a late one could otherwise re-mark an
            # address that had just been unblocked.
            request = "blocked request"
        blocked = ip in self.blocked_ips
        stamp = time.strftime("%H:%M:%S")
        item = self.visitors.insert(
            "", 0, values=(stamp, ip, request, "blocked" if blocked else ""),
            tags=("blocked",) if blocked else (),
        )
        # Keep the list bounded so a busy site cannot grow it without limit.
        children = self.visitors.get_children()
        if len(children) > 200:
            for extra in children[200:]:
                self.visitors.delete(extra)
        self.request_total += 1
        self._update_counts()
        return item

    def _update_counts(self):
        unique = len({self.visitors.item(i, "values")[1] for i in self.visitors.get_children()})
        blocked = len(self.blocked_ips)
        summary = f"{self.request_total} requests, {unique} addresses, "
        summary += "nobody blocked" if blocked == 0 else f"{blocked} blocked"
        self.visitor_count.configure(text=summary)

    def _field(self, parent, label, var, row, col, show=None):
        cell = ttk.Frame(parent, style="TFrame")
        cell.grid(row=row, column=col, sticky="ew", padx=(0, 8) if col == 0 else (8, 0), pady=(0, 10))
        ttk.Label(cell, text=label, style="Field.TLabel").pack(anchor="w")
        entry = ttk.Entry(cell, textvariable=var, show=show)
        entry.pack(fill="x", pady=(4, 0), ipady=3)
        return entry

    def _build_actions(self):
        """
        The Start/Stop button, pinned above the footer.

        It lives outside the scrolling body on purpose: whatever else the window
        is showing, the control that stops a live tunnel has to stay reachable.
        """
        bar = ttk.Frame(self.root, style="TFrame")
        bar.pack(fill="x", side="bottom", padx=22, pady=(0, 4))

        self.error_label = ttk.Label(
            bar, text="", style="Muted.TLabel", foreground=DANGER, wraplength=490
        )
        self.error_label.pack(anchor="w", side="bottom", pady=(6, 0))

        self.toggle = tk.Button(
            bar,
            text="Get free public link",
            command=self._toggle,
            bg=ACCENT,
            fg="white",
            activebackground=ACCENT_DARK,
            activeforeground="white",
            font=(FONT, 11, "bold"),
            relief="flat",
            cursor="hand2",
            pady=11,
        )
        self.toggle.pack(fill="x", side="bottom")

    def _build_footer(self):
        foot = ttk.Frame(self.root, style="TFrame")
        foot.pack(fill="x", side="bottom", padx=22, pady=12)
        tk.Frame(foot, bg=BORDER, height=1).pack(fill="x", pady=(0, 8))
        inner = ttk.Frame(foot, style="TFrame")
        inner.pack(fill="x")
        ttk.Label(inner, text=f"Developed by {brand.AUTHOR}", style="Muted.TLabel").pack(side="left")
        self.counter = ttk.Label(inner, text="", style="Muted.TLabel")
        self.counter.pack(side="right")

    # --- state helpers ----------------------------------------------------
    def _set_status(self, colour, text):
        self.dot.itemconfigure(self._dot_id, fill=colour)
        self.status_label.configure(text=text)

    def _show_url(self, url, detail):
        self.public_url = url or ""
        if url:
            self.url_label.configure(text=url)
            # `before=` keeps the URL row above the forwarding detail, whatever
            # order the widgets were created in.
            self.url_row.pack(fill="x", padx=16, pady=(8, 4), before=self.detail_label)
            self.detail_label.configure(text=detail)
            if self.qr_visible:
                # A reconnect hands out a fresh URL, so the open code is now
                # wrong - repaint it rather than leave a stale one on screen.
                self._draw_qr()
                self.qr_label.configure(text=url)
        else:
            self.url_row.pack_forget()
            self.detail_label.configure(text="")
            self._hide_qr()

    def _draw_qr(self):
        """
        Paint the current URL onto the QR canvas. Returns False if it won't encode.

        The code is drawn big here because it lives in its own window, where
        there is nothing to compete with - a larger code is easier for a phone
        to lock onto, especially on a glossy screen.
        """
        from . import qr as qrcode_local

        matrix = qrcode_local.matrix(self.public_url) if self.public_url else None
        if matrix is None:
            return False

        quiet = 3
        modules = len(matrix) + 2 * quiet
        scale = max(4, min(9, 300 // modules))
        side = modules * scale

        self.qr_canvas.delete("all")
        self.qr_canvas.configure(width=side, height=side)
        # Draw the quiet zone in white: scanners need that light border, and it
        # must not inherit the card's colour.
        self.qr_canvas.create_rectangle(0, 0, side, side, fill="#ffffff", outline="")
        for r, row in enumerate(matrix):
            for c, cell in enumerate(row):
                if cell:
                    x = (c + quiet) * scale
                    y = (r + quiet) * scale
                    self.qr_canvas.create_rectangle(
                        x, y, x + scale, y + scale, fill="#000000", outline=""
                    )
        return True

    def _toggle_qr(self):
        """
        Show the QR in its own small window.

        It used to be drawn inside the main card, which made the window tall
        enough to push the visitor list - and on a short screen the Start/Stop
        button - out of view. A separate window keeps the app compact, lets the
        code be drawn larger, and can be parked next to the phone being scanned.
        """
        if self.qr_visible:
            self._hide_qr()
            return
        if not self.public_url:
            self.error_label.configure(
                text="Start a tunnel first - there is no link to turn into a QR yet.",
                foreground=MUTED,
            )
            return

        window = tk.Toplevel(self.root)
        window.title("Scan to open on your phone")
        window.configure(bg=CARD)
        window.resizable(False, False)
        window.transient(self.root)

        self.qr_canvas = tk.Canvas(window, bg=CARD, highlightthickness=0)
        self.qr_canvas.pack(padx=18, pady=(18, 8))
        if not self._draw_qr():
            window.destroy()
            self.error_label.configure(
                text="That link is too long to encode as a QR code.", foreground=MUTED
            )
            return

        self.qr_label = ttk.Label(
            window, text=self.public_url, style="CardMuted.TLabel", wraplength=300
        )
        self.qr_label.pack(padx=18, pady=(0, 4))
        ttk.Label(
            window,
            text="Point your phone camera at the code.",
            style="CardMuted.TLabel",
        ).pack(padx=18, pady=(0, 14))

        self.qr_window = window
        self.qr_visible = True
        self.qr_btn.configure(text="Hide QR")
        window.protocol("WM_DELETE_WINDOW", self._hide_qr)

        # Sit just right of the main window, so both are readable at once.
        self.root.update_idletasks()
        window.update_idletasks()
        x = self.root.winfo_rootx() + self.root.winfo_width() + 12
        y = self.root.winfo_rooty() + 60
        if x + window.winfo_width() > window.winfo_screenwidth():
            x = max(0, self.root.winfo_rootx() - window.winfo_width() - 12)
        window.geometry(f"+{x}+{y}")

    def _hide_qr(self):
        window = getattr(self, "qr_window", None)
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass
            self.qr_window = None
        self.qr_visible = False
        self.qr_btn.configure(text="QR")

    def _copy_url(self):
        if not self.public_url:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self.public_url)
        self.copy_btn.configure(text="Copied")
        self.root.after(1200, lambda: self.copy_btn.configure(text="Copy"))

    def _open_url(self):
        if self.public_url:
            webbrowser.open(self.public_url)

    def _save_key(self):
        value = self.key.get().strip()
        if not value:
            self.error_label.configure(text="Enter a key first.")
            return
        path = save_key(value)
        self.error_label.configure(text=f"Key saved to {path}", foreground=MUTED)

    # --- start / stop -----------------------------------------------------
    def _toggle(self):
        if self.running:
            self._stop()
        else:
            self._start()

    def _on_mode_change(self):
        """Three modes: relay (works everywhere), free IPv6, or a remote server."""
        if self.relay_mode.get():
            self.server_box.pack_forget()
            self.free_box.pack_forget()
            # Anchor on the visitor header: it is always packed, unlike free_box.
            self.relay_note.pack(anchor="w", padx=(22, 0), before=self.visitor_header)
            self.toggle.configure(text="Get link that works everywhere")
        elif self.free_mode.get():
            self.server_box.pack_forget()
            self.free_box.pack(fill="x", pady=(8, 0), before=self.visitor_header)
            self.toggle.configure(text="Get free public link")
        else:
            self.free_box.pack_forget()
            self.server_box.pack(fill="x", pady=(12, 0), before=self.visitor_header)
            self.toggle.configure(text="Start tunnel")

    def _start(self):
        self.error_label.configure(text="", foreground=DANGER)
        try:
            port = int(self.port.get())
            if not 1 <= port <= 65535:
                raise ValueError
        except ValueError:
            self.error_label.configure(text="Local port must be a number between 1 and 65535.")
            return
        try:
            control_port = int(self.control_port.get())
        except ValueError:
            self.error_label.configure(text="Control port must be a number.")
            return

        if self.relay_mode.get():
            self._start_relay(port)
            return

        if self.free_mode.get():
            self._start_free(port, control_port)
            return

        options = ClientOptions(
            local_port=port,
            local_host=self.local_host.get().strip() or "localhost",
            subdomain=self.subdomain.get().strip() or None,
            key=self.key.get().strip() or None,
            server_host=self.server_host.get().strip() or brand.DEFAULT_SERVER_HOST,
            control_port=control_port,
            use_tls=self.use_tls.get(),
        )

        self.client = TunnelClient(options, self._on_event)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

        self.running = True
        self.toggle.configure(text="Stop tunnel", bg=DANGER, activebackground="#b91c1c")
        self._set_status(WARN, "Opening tunnel...")

    def _start_relay(self, port: int):
        """Relay mode: a link that works on every device, via a free relay."""
        from .relay import run_relay

        self.loop = asyncio.new_event_loop()
        self.server = None          # no local server in this mode, so no blocking

        def run_loop():
            asyncio.set_event_loop(self.loop)
            self.relay_task = self.loop.create_task(
                run_relay(
                    local_port=port,
                    printer=lambda line: self.events.put(("log", {"line": str(line)})),
                    on_url=lambda url: self.events.put(
                        ("relay_url", {"url": url, "port": port})
                    ),
                    # The window has its own QR button, so keep the ASCII QR out
                    # of the log pane.
                    show_qr=False,
                    on_status=lambda info: self.events.put(("relay_status", info)),
                )
            )
            try:
                self.loop.run_until_complete(self.relay_task)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                self.events.put(("error", {"message": str(exc), "fatal": True}))
            finally:
                try:
                    self.loop.close()
                except Exception:
                    pass
                self.events.put(("free_ended", {}))

        self.thread = threading.Thread(target=run_loop, daemon=True)
        self.thread.start()

        self.running = True
        self.toggle.configure(text="Stop", bg=DANGER, activebackground="#b91c1c")
        self._set_status(WARN, "Connecting to the relay...")
        self.error_label.configure(
            text="Visitors are counted by the relay, not here, so the list below "
            "stays empty in this mode.",
            foreground=MUTED,
        )

    def _start_free(self, port: int, control_port: int):
        """Free mode: run the server and client together on this machine."""
        from .share import run_share

        try:
            public_port = int(self.public_port.get())
            if not 1 <= public_port <= 65535:
                raise ValueError
        except ValueError:
            self.error_label.configure(
                text="Public port must be a number between 1 and 65535.",
                foreground=DANGER,
            )
            return

        async def driver():
            # run_share owns both halves; keep a handle so Stop can cancel it.
            await run_share(
                local_port=port,
                local_host=self.local_host.get().strip() or "localhost",
                subdomain=self.subdomain.get().strip() or None,
                http_port=public_port,
                control_port=self.free_control_port,
                check=True,
                printer=lambda line: self.events.put(("log", {"line": str(line)})),
                on_connection=lambda info: self.events.put(("visitor", info)),
                on_server=lambda srv: self.events.put(("server", {"server": srv})),
                on_status=lambda info: self.events.put(("status", info)),
                console=False,          # the GUI has buttons instead of stdin
                blocked=set(self.blocked_ips),
            )

        self.loop = asyncio.new_event_loop()

        def run_loop():
            asyncio.set_event_loop(self.loop)
            self.free_task = self.loop.create_task(driver())
            try:
                self.loop.run_until_complete(self.free_task)
            except (asyncio.CancelledError, Exception) as exc:
                if not isinstance(exc, asyncio.CancelledError):
                    self.events.put(("error", {"message": str(exc), "fatal": True}))
            finally:
                try:
                    self.loop.close()
                except Exception:
                    pass
                self.events.put(("free_ended", {}))

        self.thread = threading.Thread(target=run_loop, daemon=True)
        self.thread.start()

        self.running = True
        self.client = None
        self.toggle.configure(text="Stop sharing", bg=DANGER, activebackground="#b91c1c")
        self._set_status(WARN, "Finding your public address...")

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.client.run())
        except Exception as exc:  # surfaced through the event queue
            self.events.put(("error", {"message": str(exc), "fatal": True}))
        finally:
            try:
                self.loop.close()
            except Exception:
                pass

    def _stop(self):
        if self.client and self.loop:
            self.loop.call_soon_threadsafe(self.client.stop)
        for attribute in ("free_task", "relay_task"):
            task = getattr(self, attribute, None)
            if task is not None and self.loop is not None:
                self.loop.call_soon_threadsafe(task.cancel)
                setattr(self, attribute, None)
        self.running = False
        self.toggle.configure(
            text="Start tunnel" if not self.free_mode.get() else "Get free public link",
            bg=ACCENT,
            activebackground=ACCENT_DARK,
        )
        self._set_status(MUTED, "Stopped")
        self._show_url("", "")
        self.counter.configure(text="")

    # --- events (called from the asyncio thread) --------------------------
    def _on_event(self, name, info):
        self.events.put((name, info))

    def _drain_events(self):
        try:
            while True:
                name, info = self.events.get_nowait()
                self._handle_event(name, info)
        except queue.Empty:
            pass
        self.root.after(80, self._drain_events)

    def _handle_event(self, name, info):
        if name == "log":
            self._handle_share_line(info["line"])
        elif name == "visitor":
            self._add_visitor(info)
        elif name == "server":
            self.server = info["server"]
        elif name == "status":
            self._handle_share_status(info)
        elif name == "relay_url":
            # A URL from the relay only means the SSH connection was accepted -
            # not that the link serves anything. Stay amber until it is proven.
            self._set_status(WARN, "Checking the link really works ...")
            self._show_url(info["url"], f"Reaches localhost:{info['port']} (HTTPS via relay)")
            self.error_label.configure(text="")
        elif name == "relay_status":
            if info["ok"]:
                self._set_status(OK, "Live - verified, works on every device")
                self.error_label.configure(
                    text="Loaded your page through the link - safe to share.",
                    foreground=MUTED,
                )
            else:
                self._set_status(DANGER, "Link is not responding - do not share it")
                self.error_label.configure(
                    text=f"The relay gave a link but it does not answer ({info['detail']}). "
                    "It is usually rate-limiting you or holding a previous session; "
                    "wait a minute and press Stop then Start, or switch relay.",
                    foreground=DANGER,
                )
        elif name == "free_ended":
            if self.running:
                self.running = False
                self.toggle.configure(
                    text="Get free public link", bg=ACCENT, activebackground=ACCENT_DARK
                )
                self._set_status(WARN, "Sharing stopped")
        elif name == "connecting":
            self._set_status(WARN, "Connecting...")
        elif name == "connected":
            self._set_status(OK, "Tunnel is live")
            self._show_url(info.get("url", ""), f"Forwarding to {info.get('forward_to', '')}")
            self.error_label.configure(text="")
        elif name == "request":
            self.counter.configure(text=f"{info['count']} requests")
        elif name == "local_error":
            self.error_label.configure(text=info["message"], foreground=WARN)
        elif name == "error":
            self.error_label.configure(text=info["message"], foreground=DANGER)
            if info.get("fatal"):
                self.running = False
                self.toggle.configure(text="Start tunnel", bg=ACCENT, activebackground=ACCENT_DARK)
                self._set_status(DANGER, "Could not connect")
                self._show_url("", "")
        elif name == "reconnecting":
            self._set_status(WARN, f"Reconnecting in {info['seconds']}s...")
        elif name == "disconnected":
            if self.running and not info.get("requested"):
                self._set_status(WARN, "Disconnected")
                self._show_url("", "")

    def _handle_share_status(self, info: dict):
        """Apply the structured status report from share mode."""
        url = info.get("url", "")
        self._show_url(url, f"Reaches {info.get('forward_to', '')}")
        self.error_label.configure(text="")

        if info.get("confirmed") and info.get("universal"):
            self._set_status(OK, "Confirmed - works for every visitor")
        elif info.get("confirmed"):
            self._set_status(OK, "Confirmed reachable from the internet")
            self.error_label.configure(
                text="Opens for visitors that have IPv6. To reach everyone, forward "
                f"port {info.get('http_port', 8080)} on your router (see DEPLOY.md).",
                foreground=MUTED,
            )
        elif info.get("checked"):
            self._set_status(WARN, "Link created, but not confirmed from outside")
            self.error_label.configure(
                text=f"Could not verify from outside - allow inbound TCP "
                f"{info.get('http_port', 8080)} for Python in your firewall, or test "
                "from a phone on mobile data.",
                foreground=WARN,
            )
        else:
            self._set_status(OK, "Public link ready")

    def _handle_share_line(self, line: str):
        """Reflect share mode's progress messages that aren't covered by status."""
        text = line.strip()
        if text.startswith("Cannot be publicly reachable"):
            self._set_status(DANGER, "No free public route available")
            self.error_label.configure(
                text="This connection has no global IPv6, so a free public link "
                "isn't possible. See DEPLOY.md.",
                foreground=DANGER,
            )
        elif text.startswith("global IPv6"):
            self._set_status(WARN, "Found your public address...")
        elif text.startswith("Testing each link"):
            self._set_status(WARN, "Testing from outside your network...")

    def _on_close(self):
        if self.running:
            self._stop()
        self._hide_qr()      # a leftover QR window would keep the app alive
        self.root.after(120, self.root.destroy)


def main() -> int:
    root = tk.Tk()
    TunnelApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
