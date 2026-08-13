// TawfikTunnel GUI front-end. Talks to the Rust backend through the global
// Tauri API (enabled via `withGlobalTauri` in tauri.conf.json).

const tauri = window.__TAURI__;
const invoke = tauri ? tauri.core.invoke : null;
const listen = tauri ? tauri.event.listen : null;

const el = (id) => document.getElementById(id);

const ui = {
  card: el("statusCard"),
  label: el("statusLabel"),
  urlBlock: el("urlBlock"),
  publicUrl: el("publicUrl"),
  forwarding: el("forwarding"),
  form: el("form"),
  toggle: el("toggleBtn"),
  error: el("error"),
  copyBtn: el("copyBtn"),
  openBtn: el("openBtn"),
  saveKeyBtn: el("saveKeyBtn"),
  keyHint: el("keyHint"),
  author: el("author"),
  homepage: el("homepage"),
};

let running = false;
let homepageUrl = "";

function setState(state, label) {
  ui.card.dataset.state = state;
  ui.label.textContent = label;
}

function setRunning(on) {
  running = on;
  ui.toggle.textContent = on ? "Stop tunnel" : "Start tunnel";
  ui.toggle.dataset.running = String(on);
}

function showError(msg) {
  if (!msg) {
    ui.error.hidden = true;
    ui.error.textContent = "";
  } else {
    ui.error.hidden = false;
    ui.error.textContent = msg;
  }
}

function openUrl(url) {
  if (!url) return;
  if (invoke) invoke("open_external", { url }).catch(() => {});
  else window.open(url, "_blank");
}

// ---- Event wiring -------------------------------------------------------
async function init() {
  if (!invoke) {
    // Opened outside the Tauri shell (e.g. plain browser preview).
    setState("idle", "Preview mode — launch the app to connect");
    return;
  }

  try {
    const d = await invoke("get_defaults");
    ui.author.textContent = (d.author || "").replace(/\s*<.*>$/, "");
    homepageUrl = d.homepage || "";
    el("controlHost").placeholder = d.control_host || "";
    el("controlPort").placeholder = d.control_port || "";
    el("publicHost").placeholder = d.public_host || "";
    ui.keyHint.textContent = d.has_stored_key
      ? "A saved key is on disk and will be used if this field is empty."
      : "";
  } catch (e) {
    /* non-fatal */
  }

  try {
    if (await invoke("is_running")) {
      setRunning(true);
      setState("connecting", "Reconnecting…");
    }
  } catch (e) {
    /* ignore */
  }

  await listen("tunnel:connected", (event) => {
    const p = event.payload || {};
    setState("connected", "Tunnel is live");
    ui.publicUrl.textContent = p.url;
    ui.publicUrl.href = p.url;
    ui.urlBlock.hidden = false;
    const port = el("port").value;
    const host = el("localHost").value || "localhost";
    const scheme = el("useTls").checked ? "https" : "http";
    ui.forwarding.textContent = `Forwarding to ${scheme}://${host}:${port}`;
    ui.forwarding.hidden = false;
    setRunning(true);
    showError("");
  });

  await listen("tunnel:stopped", (event) => {
    const requested = event.payload && event.payload.requested;
    setRunning(false);
    ui.urlBlock.hidden = true;
    ui.forwarding.hidden = true;
    if (requested) {
      setState("idle", "Stopped");
    } else {
      setState("error", "Tunnel ended — check your key/server and try again");
    }
  });
}

// ---- Form submit (start / stop) ----------------------------------------
ui.form.addEventListener("submit", async (e) => {
  e.preventDefault();
  showError("");
  if (!invoke) return;

  if (running) {
    try {
      await invoke("stop_tunnel");
    } catch (err) {
      showError(String(err));
    }
    return;
  }

  const args = {
    local_host: el("localHost").value.trim() || "localhost",
    port: parseInt(el("port").value, 10) || 8000,
    use_tls: el("useTls").checked,
    sub_domain: el("subDomain").value.trim() || null,
    key: el("key").value.trim() || null,
    control_host: el("controlHost").value.trim() || null,
    control_port: el("controlPort").value.trim() || null,
    public_host: el("publicHost").value.trim() || null,
    control_tls_off: el("controlTlsOff").checked,
    verbose: el("verbose").checked,
  };

  setState("connecting", "Opening tunnel…");
  setRunning(true);
  try {
    await invoke("start_tunnel", { args });
  } catch (err) {
    setRunning(false);
    setState("error", "Could not start");
    showError(String(err));
  }
});

// ---- Buttons ------------------------------------------------------------
ui.copyBtn.addEventListener("click", async () => {
  const url = ui.publicUrl.textContent;
  if (!url) return;
  try {
    await navigator.clipboard.writeText(url);
    ui.copyBtn.textContent = "Copied";
    setTimeout(() => (ui.copyBtn.textContent = "Copy"), 1200);
  } catch (e) {
    /* clipboard unavailable */
  }
});

ui.openBtn.addEventListener("click", () => openUrl(ui.publicUrl.textContent));
ui.publicUrl.addEventListener("click", (e) => {
  e.preventDefault();
  openUrl(ui.publicUrl.textContent);
});

ui.saveKeyBtn.addEventListener("click", async () => {
  if (!invoke) return;
  const key = el("key").value.trim();
  if (!key) {
    showError("Enter a key first.");
    return;
  }
  try {
    await invoke("save_key", { key });
    ui.keyHint.textContent = "Key saved to disk.";
    showError("");
  } catch (err) {
    showError(String(err));
  }
});

ui.homepage.addEventListener("click", (e) => {
  e.preventDefault();
  openUrl(homepageUrl);
});

init();
