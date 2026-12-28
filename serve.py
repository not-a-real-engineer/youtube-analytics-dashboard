#!/usr/bin/env python3
"""Zero-terminal mode: one local page that runs the whole pipeline.

  python3 serve.py        # -> opens http://localhost:8765

The page asks for the YouTube Data API key ONCE (stored locally in .yt_api_key,
gitignored, never leaves the machine), then on each open re-pulls public stats
(yt_stats.py) + your private analytics (yt_analytics.py, cached OAuth token),
rebuilds the dashboard (build_dashboard.py) and shows it. Standard library only.

The OAuth flow in yt_analytics.py uses an ephemeral loopback port, so there is no
fixed port to avoid here.
"""
import argparse
import csv
import json
import os
import sys
import threading
import subprocess
import webbrowser
import urllib.parse
import urllib.request
import urllib.error
import http.server
import socketserver

PORT = 8765
HERE = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = ".yt_api_key"
TITLE = "YouTube Analytics"
ACCENT = "#3B82F6"

STATE = {"running": False, "last_result": None, "log": []}
LOCK = threading.Lock()


# ---------- key handling ----------

def stored_key():
    if os.path.exists(KEY_FILE):
        k = open(KEY_FILE, encoding="utf-8").read().strip()
        if k:
            return k, "file"
    k = os.environ.get("YT_API_KEY", "").strip()
    return (k, "env") if k else (None, None)


def validate_key(key):
    """Cheap key check via i18nLanguages.list (needs only the key, no channel id)."""
    q = urllib.parse.urlencode({"part": "snippet", "hl": "en", "key": key})
    try:
        with urllib.request.urlopen(
                f"https://www.googleapis.com/youtube/v3/i18nLanguages?{q}", timeout=15) as r:
            json.load(r)
        return True, "Key OK."
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        return False, f"Google rejected the key (HTTP {e.code}). {detail}"
    except Exception as e:
        return False, f"Could not reach Google to validate: {e}"


# ---------- data freshness ----------

def history_date():
    if not os.path.exists("history.csv"):
        return None
    dates = [row["date"] for row in csv.DictReader(open("history.csv", encoding="utf-8"))]
    return max(dates) if dates else None


def analytics_date():
    if not os.path.exists("analytics_latest.json"):
        return None
    try:
        return json.load(open("analytics_latest.json", encoding="utf-8")).get("generated")
    except Exception:
        return None


# ---------- refresh pipeline ----------

def log(line):
    with LOCK:
        STATE["log"].append(line)
        STATE["log"] = STATE["log"][-200:]


def run_step(name, argv, env):
    log(f"▶ {name} …")
    try:
        p = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=300)
        for ln in (p.stdout + p.stderr).splitlines():
            if ln.strip():
                log(f"  {ln}")
        log(f"{'✓' if p.returncode == 0 else '✗'} {name} "
            f"{'done' if p.returncode == 0 else f'failed (exit {p.returncode})'}")
        return p.returncode == 0
    except subprocess.TimeoutExpired:
        log(f"✗ {name} timed out after 5 min")
        return False


def refresh_worker():
    py = sys.executable or "python3"
    env = dict(os.environ)
    key, _ = stored_key()
    ok_all = True

    if key:
        env["YT_API_KEY"] = key
        ok_all &= run_step("Public stats (yt_stats.py)", [py, "yt_stats.py"], env)
    else:
        log("– No API key stored: skipping public pull.")

    if any(f.startswith("client_secret") and f.endswith(".json") for f in os.listdir(".")):
        ok = run_step("Your analytics (yt_analytics.py)", [py, "yt_analytics.py"], env)
        if not ok:
            log("  (If this was an auth error: delete token.json and refresh again — "
                "a Google consent tab will open.)")
        ok_all &= ok
    else:
        log("– No client_secret*.json: skipping private analytics.")

    ok_all &= run_step("Build dashboard (build_dashboard.py)", [py, "build_dashboard.py"], env)
    with LOCK:
        STATE["running"] = False
        STATE["last_result"] = "ok" if ok_all else "error"
    log("Refresh finished." if ok_all else "Refresh finished with errors — see log above.")


def start_refresh():
    with LOCK:
        if STATE["running"]:
            return False
        STATE["running"] = True
        STATE["last_result"] = None
        STATE["log"] = []
    threading.Thread(target=refresh_worker, daemon=True).start()
    return True


# ---------- control page ----------

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>__TITLE__ — control</title>
<style>
  :root { color-scheme: dark; }
  body { margin:0; background:#0f172a; color:#e2e8f0;
         font:14px/1.45 -apple-system, "Helvetica Neue", sans-serif; }
  header { display:flex; align-items:center; gap:14px; padding:10px 18px;
           background:#1e293b; border-bottom:1px solid #334155; flex-wrap:wrap; }
  header b { font-size:15px; letter-spacing:.4px; }
  .pill { padding:2px 10px; border-radius:999px; font-size:12px; background:#334155; }
  .ok { color:#8fd3c7; } .warn { color:#e8b04b; } .err { color:#e87c6c; }
  button { background:__ACCENT__; color:#fff; border:0; border-radius:7px;
           padding:7px 16px; font-size:13px; cursor:pointer; }
  button:disabled { opacity:.45; cursor:default; }
  input[type=password] { background:#0f172a; color:#e2e8f0; border:1px solid #334155;
           border-radius:7px; padding:7px 10px; width:340px; font-size:13px; }
  #keyrow { display:none; gap:8px; align-items:center; }
  #log { display:none; max-height:180px; overflow:auto; white-space:pre-wrap;
         font:12px/1.5 ui-monospace, Menlo, monospace; color:rgba(226,232,240,.75);
         background:#0f172a; padding:10px 18px; border-bottom:1px solid #334155; }
  iframe { border:0; width:100%; height:calc(100vh - 54px); display:block; background:#0f172a; }
  a { color:#8fd3c7; }
</style></head><body>
<header>
  <b>__TITLE__</b>
  <span class="pill" id="keystate">…</span>
  <span class="pill" id="datastate">…</span>
  <span id="keyrow">
    <input type="password" id="key" placeholder="paste YouTube Data API key">
    <button onclick="saveKey()">Save key</button>
  </span>
  <button id="btn" onclick="refresh()">Refresh data</button>
  <span id="msg"></span>
</header>
<div id="log"></div>
<iframe id="dash" src="/dashboard"></iframe>
<script>
const $ = id => document.getElementById(id);
let autoDone = false, polling = null;
async function status() { return (await fetch('/status')).json(); }
function render(s) {
  $('keystate').innerHTML = s.has_key ? '<span class="ok">key ✓</span>'
    : '<span class="warn">no API key</span>';
  $('keyrow').style.display = s.has_key ? 'none' : 'inline-flex';
  const today = new Date().toISOString().slice(0, 10);
  const fresh = s.history_date === today;
  $('datastate').innerHTML = 'data: ' +
    (s.history_date ? (fresh ? '<span class="ok">' : '<span class="warn">') + s.history_date + '</span>'
      : '<span class="warn">none yet</span>');
  $('btn').disabled = s.running;
  $('btn').textContent = s.running ? 'Refreshing…' : 'Refresh data';
  $('log').style.display = (s.running || s.last_result === 'error') ? 'block' : 'none';
  $('log').textContent = s.log.join('\\n');
  $('log').scrollTop = $('log').scrollHeight;
  return s;
}
async function tick() {
  const s = render(await status());
  if (!s.running && polling) { clearInterval(polling); polling = null;
    $('dash').src = '/dashboard?' + Date.now(); }
}
async function refresh() {
  await fetch('/refresh', {method: 'POST'});
  if (!polling) polling = setInterval(tick, 1500);
  tick();
}
async function saveKey() {
  const key = $('key').value.trim();
  if (!key) return;
  $('msg').textContent = 'validating…';
  const r = await (await fetch('/key', {method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({key})})).json();
  $('msg').textContent = r.message;
  if (r.ok) { $('msg').className = 'ok'; render(await status()); refresh(); }
  else $('msg').className = 'err';
}
(async () => {
  const s = render(await status());
  const today = new Date().toISOString().slice(0, 10);
  if (s.has_key && !s.running && s.history_date !== today && !autoDone) {
    autoDone = true; refresh();
  } else if (s.running && !polling) { polling = setInterval(tick, 1500); }
})();
</script></body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _is_local(self):
        """Only answer our own page. The Host check stops DNS rebinding (another site
        pointing its name at this machine); the Origin check stops cross-site POSTs."""
        port = self.server.server_address[1]
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (
                origin is None or origin in {f"http://{h}" for h in hosts}):
            return True
        self._send(403, "forbidden", "text/plain")
        return False

    def do_GET(self):
        if not self._is_local():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE.replace("__TITLE__", TITLE).replace("__ACCENT__", ACCENT))
        elif path == "/dashboard":
            if os.path.exists("dashboard.html"):
                self._send(200, open("dashboard.html", "rb").read())
            else:
                self._send(200, "<body style='background:#0f172a;color:#e2e8f0;"
                                "font-family:sans-serif;padding:40px'>No dashboard yet — "
                                "paste your API key above and it will build itself.</body>")
        elif path == "/status":
            key, src = stored_key()
            with LOCK:
                body = json.dumps({
                    "has_key": bool(key), "key_source": src,
                    "history_date": history_date(), "analytics_date": analytics_date(),
                    "running": STATE["running"], "last_result": STATE["last_result"],
                    "log": STATE["log"][-60:],
                })
            self._send(200, body, "application/json")
        else:
            self._send(404, "not found")

    def do_POST(self):
        if not self._is_local():
            return
        path = urllib.parse.urlparse(self.path).path
        if path == "/refresh":
            self._send(200, json.dumps({"started": start_refresh()}), "application/json")
        elif path == "/key":
            n = int(self.headers.get("Content-Length", 0))
            try:
                key = json.loads(self.rfile.read(n)).get("key", "").strip()
            except Exception:
                key = ""
            if not key:
                self._send(400, json.dumps({"ok": False, "message": "Empty key."}), "application/json")
                return
            ok, msg = validate_key(key)
            if ok:
                with open(KEY_FILE, "w", encoding="utf-8") as f:
                    f.write(key + "\n")
                os.chmod(KEY_FILE, 0o600)
                msg = "Key saved locally (.yt_api_key). Pulling data…"
            self._send(200 if ok else 400,
                       json.dumps({"ok": ok, "message": msg}), "application/json")
        else:
            self._send(404, "not found")

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description="Local control page for the dashboard.")
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args()
    os.chdir(HERE)      # data files live next to the scripts
    try:
        srv = socketserver.ThreadingTCPServer(("localhost", args.port), Handler)
    except OSError:
        webbrowser.open(f"http://localhost:{args.port}")
        print(f"Server already running — opened http://localhost:{args.port}")
        return
    srv.daemon_threads = True
    threading.Timer(0.4, lambda: webbrowser.open(f"http://localhost:{args.port}")).start()
    print(f"Dashboard control → http://localhost:{args.port}   (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
