# TripGrid — Process Desk

A tiny one-page app that shows whether the TripGrid servers are alive and
restarts them when they are not. Python standard library only, no
dependencies, no build step.

## Start it

From PowerShell on the PC:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:\codes\tripgrid\tools\proc-manager\start_procman_min.ps1
```

Then open **http://localhost:5180**. It runs in a minimized window, like
the dev server. Close that window to stop it.

## What it shows

- **Dev server** — Vite `:5173` and API `:8000`, each with UP/DOWN, PID and
  uptime, plus the **proxy** state. The proxy is the check that matters:
  `:5173/api/health` must return the API's JSON. If it returns the app's
  `index.html` instead, the proxy is **DEAD** — the page loads but every
  data request fails, so the stats sit on dashes and the preset list says
  "Loading preset index…" forever, even though `:8000` itself is healthy.
- **Verify server** — the ephemeral `:8001` instance (UP/DOWN, PID, uptime).
- Itself — its own PID and uptime, in the footer.

Status is read live from the machine (`ss`, `ps`, `curl`) on every
refresh, never cached. The page refreshes every 5 seconds.

## Buttons

Every button needs a second click to confirm (click once to arm, again
within 10 seconds to fire). Nothing happens on a single click.

- **Restart dev server** — kills the `:5173` and `:8000` listeners by port,
  stops the minimized dev powershell window, starts it again minimized,
  and waits until `:5173/api/health` returns real JSON. Reports
  success/failure on the page.
- **Stop verify server** — kills the `:8001` listener only. If `:8001`
  is already down it just says so.

That is all it does. PIDs are always found by port, never hardcoded.
