#!/usr/bin/env python3
"""TripGrid process desk — a tiny stdlib-only status + restart app.

Serves http://localhost:5180. One page, no dependencies.

What it watches (all read live from the machine on every request):
  - Dev server: Vite :5173 + API :8000, plus the :5173 -> :8000 proxy.
    The proxy is the check that matters most: :5173/api/health must
    return the API's JSON ({"ok": true, "name": "TripGrid API"}). If it
    returns the app's index.html instead, the proxy is DEAD and the page
    shows dashes forever even though :8000 itself is healthy.
  - Verify server: the ephemeral :8001 instance.
  - Itself: its own PID and uptime, in the footer.

Buttons (each needs a second click to confirm, inline):
  - Restart dev server: kills the :5173 and :8000 listeners by port,
    stops the minimized dev powershell window, starts it again minimized,
    and waits until :5173/api/health returns real JSON.
  - Stop verify server: kills the :8001 listener only.

Nothing else is touched. PIDs are always found by port (ss -ltnp),
never hardcoded. Binds 127.0.0.1 only.
"""

import json
import os
import re
import signal
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
PORT = 5180
STARTED = time.time()

DEV_LAUNCHER_WIN = r"C:\Users\bhavya\AppData\Local\Temp\start_dev_min.ps1"
TEMP_PS1_WIN = r"C:\Users\bhavya\AppData\Local\Temp\procman_stop_dev.ps1"
TEMP_PS1_WSL = "/mnt/c/Users/bhavya/AppData/Local/Temp/procman_stop_dev.ps1"

# Finds the minimized powershell window running run_dev.sh and stops it.
# It matches on 'run_dev' in the command line, so it never matches this
# app's own window (which runs procman.py) or the stop script itself.
STOP_DEV_PS1 = (
    "Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" |\n"
    "  Where-Object { $_.CommandLine -match 'run_dev' } |\n"
    "  ForEach-Object {\n"
    "    Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue\n"
    "    \"stopped window $($_.ProcessId)\"\n"
    "  }\n"
)


def run(cmd, timeout=10):
    """Run a command, return (rc, stdout, stderr). Never raises."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    except FileNotFoundError as e:
        return None, "", str(e)
    except OSError as e:
        return None, "", str(e)


def port_pids(port):
    """PIDs listening on a TCP port, found live via ss. Empty list = down."""
    rc, out, _ = run(["ss", "-ltnp"], timeout=10)
    pids = []
    if rc == 0:
        for line in out.splitlines():
            if re.search(r":%d\s" % port, line):
                pids += [int(p) for p in re.findall(r"pid=(\d+)", line)]
    return sorted(set(pids))


def proc_info(pid):
    """Uptime + command for a PID, via ps. Empty strings when gone."""
    rc, out, _ = run(["ps", "-o", "etime=,args=", "-p", str(pid)], timeout=10)
    if rc != 0 or not out.strip():
        return {"uptime": "", "cmd": ""}
    parts = out.strip().split(None, 1)
    return {
        "uptime": parts[0],
        "cmd": parts[1][:80] if len(parts) > 1 else "",
    }


def http_body(url, timeout=3):
    """GET a URL, return (status, body). (None, error) on failure."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001 — any failure means "not answering"
        return None, str(e)


def port_status(port):
    pids = port_pids(port)
    if not pids:
        return {"up": False, "pid": None, "pids": [], "uptime": "", "cmd": ""}
    info = proc_info(pids[0])
    return {
        "up": True,
        "pid": pids[0],
        "pids": pids,
        "uptime": info["uptime"],
        "cmd": info["cmd"],
    }


def proxy_status(vite_up):
    """OK = :5173/api/health returns the API's JSON.
    DEAD = Vite answers but /api/* comes back as HTML (or anything else).
    DOWN = Vite itself is not listening."""
    if not vite_up:
        return "DOWN"
    status, body = http_body("http://localhost:5173/api/health", timeout=3)
    if status != 200:
        return "DEAD"
    try:
        data = json.loads(body)
    except ValueError:
        return "DEAD"
    if isinstance(data, dict) and data.get("name") == "TripGrid API":
        return "OK"
    return "DEAD"


def collect_status():
    vite = port_status(5173)
    api = port_status(8000)
    verify = port_status(8001)
    proxy = proxy_status(vite["up"])
    if vite["up"] and api["up"] and proxy == "OK":
        dev_state = "UP"
    elif not vite["up"] and not api["up"]:
        dev_state = "DOWN"
    else:
        dev_state = "DEGRADED"
    self_info = proc_info(os.getpid())
    return {
        "now": time.strftime("%H:%M:%S"),
        "dev": {"state": dev_state, "vite": vite, "api": api, "proxy": proxy},
        "verify": verify,
        "self": {"pid": os.getpid(), "uptime": self_info["uptime"], "port": PORT},
    }


# --- actions ---------------------------------------------------------------

TASK = {"running": False, "kind": None, "ok": None, "message": "Idle."}
TASK_LOCK = threading.Lock()


def set_task(**kw):
    with TASK_LOCK:
        TASK.update(kw)


def kill_port(port):
    """Kill the listener(s) on a port, wait until it is free.
    Returns (freed, message). Already-free counts as success."""
    pids = port_pids(port)
    if not pids:
        return True, ":%d already free" % port
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            return False, "no permission to kill pid %d on :%d" % (pid, port)
    for _ in range(10):
        if not port_pids(port):
            return True, "killed %s on :%d" % (",".join(map(str, pids)), port)
        time.sleep(0.5)
    return False, ":%d still busy after kill" % port


def stop_dev_window():
    """Stop the minimized powershell window running run_dev.sh."""
    with open(TEMP_PS1_WSL, "w") as f:
        f.write(STOP_DEV_PS1)
    rc, out, err = run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", TEMP_PS1_WIN],
        timeout=60,
    )
    if rc != 0:
        return False, "stop-window failed (rc=%s): %s" % (
            rc, (err or out or "").strip()[:200])
    lines = [l for l in (out or "").splitlines() if l.strip()]
    return True, "; ".join(lines) if lines else "no dev window found (already gone)"


def start_dev():
    """Start the dev server minimized via the standing launcher."""
    rc, out, err = run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
         "-File", DEV_LAUNCHER_WIN],
        timeout=60,
    )
    if rc != 0:
        return False, "launcher failed (rc=%s): %s" % (
            rc, (err or out or "").strip()[:200])
    m = re.search(r"STARTED (\d+)", out or "")
    if m:
        return True, "dev window started (pid %s)" % m.group(1)
    return True, "dev window started"


def wait_for_proxy(timeout_s=90):
    """Wait until :5173/api/health returns the API's JSON."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        status, body = http_body("http://localhost:5173/api/health", timeout=5)
        if status == 200:
            try:
                if json.loads(body).get("name") == "TripGrid API":
                    return True, "proxy answers real JSON"
            except ValueError:
                pass
        time.sleep(2)
    return False, "proxy did not come back within %ds" % timeout_s


def do_dev_restart():
    set_task(running=True, kind="dev-restart", ok=None,
             message="Killing :5173 / :8000 listeners…")
    ok1, msg1 = kill_port(5173)
    ok2, msg2 = kill_port(8000)
    if not (ok1 and ok2):
        set_task(running=False, ok=False,
                 message="Could not free ports: %s; %s" % (msg1, msg2))
        return
    set_task(message="Stopping the old dev window…")
    _, msg3 = stop_dev_window()
    set_task(message="Starting the dev server (minimized)…")
    ok4, msg4 = start_dev()
    if not ok4:
        set_task(running=False, ok=False, message=msg4)
        return
    set_task(message="Waiting for the proxy to answer real JSON…")
    ok5, msg5 = wait_for_proxy()
    if ok5:
        set_task(running=False, ok=True,
                 message="Dev server back — proxy OK. (%s; %s; %s)"
                         % (msg3, msg4, msg5))
    else:
        set_task(running=False, ok=False,
                 message="Dev server started but %s. (%s; %s)"
                         % (msg5, msg3, msg4))


# --- HTTP ------------------------------------------------------------------

HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TripGrid — Process Desk</title>
<style>
  :root { --ground:#121110; --bone:#E9E3D6; --dim:#A89F8D; --amber:#FFB224;
          --red:#D0533F; --line:#3A352F; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--ground); color:var(--bone);
         font-family:ui-monospace,"IBM Plex Mono",Menlo,Consolas,monospace; }
  header { padding:20px 24px; border-bottom:1px solid var(--line); }
  h1 { font-size:20px; margin:0; letter-spacing:.14em; }
  h1 span { color:var(--amber); }
  .sub { color:var(--dim); font-size:12px; margin-top:6px; letter-spacing:.08em; }
  main { padding:24px; display:grid; grid-template-columns:1fr 1fr; gap:16px;
         max-width:1100px; }
  .card { border:1px solid var(--line); padding:18px; }
  .card h2 { font-size:13px; letter-spacing:.14em; margin:0 0 10px; }
  .badge { display:inline-block; padding:2px 8px; font-size:12px;
           letter-spacing:.12em; border:1px solid var(--line); }
  .badge.up { color:#121110; background:var(--amber); border-color:var(--amber); }
  .badge.down { color:#fff; background:var(--red); border-color:var(--red); }
  .badge.degraded { color:var(--amber); border-color:var(--amber); }
  .row { display:flex; justify-content:space-between; gap:12px; padding:8px 0;
         border-top:1px solid var(--line); font-size:13px; }
  .row .k { color:var(--dim); flex:none; }
  .row .v { text-align:right; overflow:hidden; text-overflow:ellipsis;
            white-space:nowrap; }
  .proxy { font-size:30px; letter-spacing:.1em; margin:12px 0 2px; }
  .proxy.ok { color:var(--amber); }
  .proxy.dead { color:var(--red); }
  .proxy.down { color:var(--dim); }
  .note { color:var(--dim); font-size:12px; margin-top:4px; }
  button { margin-top:16px; width:100%; padding:12px; background:var(--amber);
           color:#121110; border:0; font:inherit; font-size:13px;
           letter-spacing:.1em; cursor:pointer; }
  button.armed { background:var(--red); color:#fff; }
  button:disabled { opacity:.35; cursor:default; }
  #task { grid-column:1/-1; border:1px solid var(--line); padding:12px 18px;
          font-size:13px; min-height:46px; }
  #task.ok { color:var(--amber); }
  #task.bad { color:var(--red); }
  footer { padding:0 24px 24px; color:var(--dim); font-size:12px; }
  @media (max-width:760px) { main { grid-template-columns:1fr; } }
</style>
</head>
<body>
<header>
  <h1>TRIPGRID <span>— PROCESS DESK</span></h1>
  <div class="sub">DEV :5173 + API :8000 &middot; VERIFY :8001 &middot; THIS APP :5180
    &middot; REFRESHES EVERY 5s</div>
</header>
<main>
  <section class="card" id="devCard"></section>
  <section class="card" id="verifyCard"></section>
  <div id="task">Idle.</div>
</main>
<footer id="selfLine"></footer>
<script>
var armed = null, armTimer = null;

function badge(state) {
  if (state === "UP") return '<span class="badge up">UP</span>';
  if (state === "DOWN") return '<span class="badge down">DOWN</span>';
  return '<span class="badge degraded">DEGRADED</span>';
}
function updown(up) {
  return up ? '<span class="badge up">UP</span>'
            : '<span class="badge down">DOWN</span>';
}
function row(k, v) {
  return '<div class="row"><span class="k">' + k + '</span>' +
         '<span class="v">' + (v === "" || v == null ? "&mdash;" : v) + '</span></div>';
}
function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
}

function render(s) {
  var d = s.dev, v = s.verify;
  var proxyCls = d.proxy === "OK" ? "ok" : (d.proxy === "DEAD" ? "dead" : "down");
  var proxyNote = d.proxy === "OK" ? ":5173/api/health returns the API&rsquo;s JSON"
    : d.proxy === "DEAD" ? ":5173 answers but /api/* comes back as HTML — the page would show dashes"
    : ":5173 is not listening";
  document.getElementById("devCard").innerHTML =
    "<h2>DEV SERVER " + badge(d.state) + "</h2>" +
    row("Vite :5173", updown(d.vite.up) + " &nbsp;pid " + (d.vite.pid || "&mdash;") +
        " &nbsp;" + esc(d.vite.uptime)) +
    row("API :8000", updown(d.api.up) + " &nbsp;pid " + (d.api.pid || "&mdash;") +
        " &nbsp;" + esc(d.api.uptime)) +
    '<div class="proxy ' + proxyCls + '">PROXY ' + d.proxy + "</div>" +
    '<div class="note">' + proxyNote + "</div>" +
    '<button id="devRestart" type="button">RESTART DEV SERVER</button>';
  document.getElementById("verifyCard").innerHTML =
    "<h2>VERIFY SERVER " + updown(v.up) + "</h2>" +
    row("Port", ":8001") +
    row("PID", v.pid || "&mdash;") +
    row("Uptime", esc(v.uptime)) +
    row("Command", esc(v.cmd)) +
    '<button id="verifyStop" type="button">STOP VERIFY SERVER</button>';
  document.getElementById("selfLine").textContent =
    "This app: pid " + s.self.pid + " · up " + (s.self.uptime || "—") +
    " · :5180 · last checked " + s.now;
  wireButtons();
}

function renderTask(t) {
  var el = document.getElementById("task");
  el.textContent = (t.running ? "Working — " : "") + t.message;
  el.className = t.ok === true ? "ok" : (t.ok === false ? "bad" : "");
  var dis = !!t.running;
  ["devRestart", "verifyStop"].forEach(function (id) {
    var b = document.getElementById(id);
    if (b) b.disabled = dis;
  });
  if (!t.running && armed) disarm();
}

function disarm() {
  if (armTimer) { clearTimeout(armTimer); armTimer = null; }
  var b = armed ? document.getElementById(armed) : null;
  if (b) { b.classList.remove("armed"); b.textContent = b.dataset.label; }
  armed = null;
}

function wireButtons() {
  var dev = document.getElementById("devRestart");
  var ver = document.getElementById("verifyStop");
  if (dev && !dev.dataset.wired) {
    dev.dataset.wired = "1"; dev.dataset.label = dev.textContent;
    dev.onclick = function () { armOrFire("devRestart", "/api/dev/restart",
      "CLICK AGAIN TO CONFIRM — RESTARTS THE DEV SERVER"); };
  }
  if (ver && !ver.dataset.wired) {
    ver.dataset.wired = "1"; ver.dataset.label = ver.textContent;
    ver.onclick = function () { armOrFire("verifyStop", "/api/verify/stop",
      "CLICK AGAIN TO CONFIRM — STOPS :8001"); };
  }
}

function armOrFire(id, url, armLabel) {
  if (armed && armed !== id) disarm();
  if (armed === id) {
    disarm();
    fetch(url, { method: "POST" }).then(function (r) { return r.json(); })
      .then(function (j) {
        var el = document.getElementById("task");
        el.textContent = j.message || "Done.";
        el.className = j.ok ? "ok" : "bad";
        refresh();
      })
      .catch(function () {
        document.getElementById("task").textContent = "Request failed.";
      });
    return;
  }
  armed = id;
  var b = document.getElementById(id);
  b.classList.add("armed");
  b.textContent = armLabel;
  armTimer = setTimeout(disarm, 10000);
}

async function refresh() {
  try {
    var s = await (await fetch("/api/status")).json();
    render(s);
    var t = await (await fetch("/api/task")).json();
    renderTask(t);
  } catch (e) {
    document.getElementById("task").textContent =
      "Procman unreachable — is it running on :5180?";
  }
}
setInterval(refresh, 5000);
refresh();
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # keep the console quiet

    def _send(self, status, body, ctype):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, HTML, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._send(200, json.dumps(collect_status()), "application/json")
        elif self.path == "/api/task":
            with TASK_LOCK:
                self._send(200, json.dumps(dict(TASK)), "application/json")
        else:
            self._send(404, "not found", "text/plain")

    def do_POST(self):
        if self.path == "/api/dev/restart":
            with TASK_LOCK:
                if TASK["running"]:
                    self._send(409, json.dumps(
                        {"ok": False, "message": "a task is already running"}),
                        "application/json")
                    return
            threading.Thread(target=do_dev_restart, daemon=True).start()
            self._send(202, json.dumps(
                {"ok": True, "message": "Dev restart started…"}),
                "application/json")
        elif self.path == "/api/verify/stop":
            with TASK_LOCK:
                if TASK["running"]:
                    self._send(409, json.dumps(
                        {"ok": False, "message": "a task is already running"}),
                        "application/json")
                    return
            ok, msg = kill_port(8001)
            self._send(200, json.dumps({"ok": ok, "message": msg}),
                       "application/json")
        else:
            self._send(404, "not found", "text/plain")


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print("procman listening on http://%s:%d (pid %d)"
          % (HOST, PORT, os.getpid()), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        print("procman could not bind :%d — %s (already running?)"
              % (PORT, e), flush=True)
        raise SystemExit(1)
