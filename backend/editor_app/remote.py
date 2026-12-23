"""Phone access, automatic start with the PC, automatic updates, keep the PC awake.

- Phone access: the engine listens on the whole home network instead of only on this PC. Everything that does not
  come from this PC itself needs a login (her password → a cookie). The password is stored only as a salted hash
  in daten/fernzugriff.json (never in the repo).
- Automatic start: a small script in the Windows "Startup" folder runs start.bat minimised when she signs in.
- Automatic updates: when nothing is running and nobody has changed anything for a while, the newest version is
  pulled and the engine restarts (start.bat restarts it on exit code 3).
- Keep awake: Windows does not go to sleep while the app runs (the screen may still switch off).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

from . import fsutil
from .config import ROOT
from .errors import UserError

FILE = Path(os.environ.get("EDITOR_REMOTE_FILE", ROOT / "daten" / "fernzugriff.json"))
COOKIE = "cve_login"
TOKEN_DAYS = 60
IDLE_FOR_UPDATE = 10 * 60          # seconds without a change before an automatic update may restart the app
_lock = threading.Lock()
_fails: dict[str, list[float]] = {}   # address → times of wrong passwords (slows guessing down)
last_change = time.time()          # last request that changed something (set by the middleware)


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    fsutil.write_text(FILE, json.dumps(d, indent=1))


def settings() -> dict:
    d = _load()
    return {"phone": bool(d.get("phone")) and bool(d.get("pw_hash")), "has_password": bool(d.get("pw_hash")),
            "auto_update": d.get("auto_update", True), "keep_awake": bool(d.get("keep_awake", False))}


def phone_enabled() -> bool:
    return settings()["phone"]


# ---------------------------------------------------------------- password + login

def _hash(pw: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, 200_000).hex()


def set_password(pw: str) -> None:
    pw = (pw or "").strip()
    if len(pw) < 8:
        raise UserError("Please choose a password with at least 8 characters.")
    salt = secrets.token_bytes(16)
    with _lock:
        d = _load()
        d.update(pw_salt=salt.hex(), pw_hash=_hash(pw, salt), tokens={})      # a new password signs every phone out
        _save(d)


def login(pw: str, who: str) -> str:
    """Check the password → a login token for the cookie. Five wrong tries → wait 5 minutes."""
    now = time.time()
    tries = [t for t in _fails.get(who, []) if now - t < 300]
    if len(tries) >= 5:
        raise UserError("Too many wrong tries. Please wait 5 minutes.")
    with _lock:
        d = _load()
        ok = bool(d.get("pw_hash")) and hmac.compare_digest(_hash(pw or "", bytes.fromhex(d.get("pw_salt", ""))), d["pw_hash"])
        if not ok:
            _fails[who] = tries + [now]
            raise UserError("This password is not right.")
        _fails.pop(who, None)
        token = secrets.token_urlsafe(32)
        tokens = {k: v for k, v in (d.get("tokens") or {}).items() if v > now}
        tokens[hashlib.sha256(token.encode()).hexdigest()] = now + TOKEN_DAYS * 86400
        d["tokens"] = tokens
        _save(d)
    return token


def valid(token: str | None) -> bool:
    if not token:
        return False
    exp = (_load().get("tokens") or {}).get(hashlib.sha256(token.encode()).hexdigest())
    return bool(exp and exp > time.time())


def is_local(host: str | None) -> bool:
    return host in ("127.0.0.1", "::1", "localhost", "testclient")


def update(phone: bool | None = None, auto_update: bool | None = None, keep_awake: bool | None = None) -> dict:
    with _lock:
        d = _load()
        if phone is not None:
            if phone and not d.get("pw_hash"):
                raise UserError("Please set a password first – without one, phone access stays off.")
            d["phone"] = bool(phone)
        if auto_update is not None:
            d["auto_update"] = bool(auto_update)
        if keep_awake is not None:
            d["keep_awake"] = bool(keep_awake)
        _save(d)
    if keep_awake is not None:
        apply_keep_awake()
    return settings()


# ---------------------------------------------------------------- addresses for the phone

def addresses(port: int) -> list[dict]:
    """Where the phone finds the app: the home network address and, if Tailscale runs, the one for everywhere."""
    ips: set[str] = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:                                # the address this PC uses towards the router (nothing is sent)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    out = []
    for ip in sorted(ips):
        p = [int(x) for x in ip.split(".")] if ip.count(".") == 3 and ip.replace(".", "").isdigit() else None
        if not p or p[0] in (127, 169):
            continue
        kind = "everywhere" if p[0] == 100 and 64 <= p[1] <= 127 else "home"      # 100.64/10 = Tailscale
        if kind == "home" and not (p[0] == 10 or (p[0] == 192 and p[1] == 168) or (p[0] == 172 and 16 <= p[1] <= 31)):
            continue
        out.append({"kind": kind, "url": f"http://{ip}:{port}"})
    return sorted(out, key=lambda a: a["kind"] != "home")


# ---------------------------------------------------------------- start with the PC (Windows)

def _startup_file() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if sys.platform != "win32" or not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Carina Video Editor.vbs"


def autostart() -> dict:
    f = _startup_file()
    return {"possible": f is not None, "on": bool(f and f.exists())}


def autostart_script(root: Path) -> str:
    bat = str(root / "start.bat").replace('"', '""')
    return ('\' Starts Carina\'s Video Editor minimised when you sign in to Windows (made by the app, safe to delete).\r\n'
            'Set sh = CreateObject("WScript.Shell")\r\n'
            'sh.Environment("PROCESS")("EDITOR_NO_BROWSER") = "1"\r\n'
            f'sh.Run "cmd /c """"{bat}""""", 7, False\r\n')


def set_autostart(on: bool) -> dict:
    f = _startup_file()
    if f is None:
        raise UserError("Starting with the PC can only be set up on Windows.")
    if on:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(autostart_script(ROOT), encoding="utf-16")
    elif f.exists():
        f.unlink()
    return autostart()


# ---------------------------------------------------------------- keep the PC awake (Windows)

_awake = threading.Event()
_awake_thread: threading.Thread | None = None


def _awake_loop() -> None:
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    state = None
    while True:                         # the setting belongs to this thread, so the thread lives as long as the app
        want = _awake.is_set()
        if want != state:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if want else 0))
            state = want
        time.sleep(5)


def apply_keep_awake() -> None:
    global _awake_thread
    (_awake.set if settings()["keep_awake"] else _awake.clear)()
    if sys.platform == "win32" and _awake_thread is None:
        _awake_thread = threading.Thread(target=_awake_loop, daemon=True, name="keep-awake")
        _awake_thread.start()


# ---------------------------------------------------------------- automatic updates

def start_auto_update(busy, every: float = 600.0) -> None:
    """Every 10 minutes: is there a new version, is nothing running, and has nobody changed anything for a while?
    Then pull and restart. `busy()` → True while any job runs."""
    from . import updater

    if "pytest" in sys.modules:         # never pull or restart in the middle of a test run
        return

    def loop() -> None:
        time.sleep(90)                  # not right at the start: start.bat has just pulled nothing, let her work
        while True:
            try:
                if settings()["auto_update"] and time.time() - last_change > IDLE_FOR_UPDATE and not busy():
                    st = updater.status(force=True)
                    if st.get("available") and st.get("can_update") and not busy():
                        print(f"\n  New version found – updating automatically ({st.get('behind')} change(s)) …\n", flush=True)
                        updater.update_and_restart(False)
            except Exception as exc:  # noqa: BLE001 – a failed check must never stop the app
                print(f"  (automatic update check failed: {str(exc)[:160]})", file=sys.stderr, flush=True)
            time.sleep(every)

    threading.Thread(target=loop, daemon=True, name="auto-update").start()


LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Carina's Video Editor</title>
<meta name="theme-color" content="#3a2a66"><link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icon-192.png">
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f4eee4;font-family:system-ui,sans-serif;color:#2c2440}
form{background:#fff;padding:28px 24px;border-radius:18px;box-shadow:0 8px 30px rgba(0,0,0,.12);width:min(340px,calc(100vw - 48px))}
h1{font-size:22px;margin:0 0 6px}p{margin:0 0 16px;color:#6b6480;font-size:15px}
input{width:100%;box-sizing:border-box;padding:13px 14px;font-size:17px;border:1px solid #cdbfe0;border-radius:12px}
button{width:100%;margin-top:12px;padding:13px;font-size:17px;font-weight:600;border:0;border-radius:999px;background:#5b4391;color:#fff}
.err{color:#a3392a;font-size:14px;min-height:20px;margin-top:10px}</style></head><body>
<form id="f"><h1>Carina's Video Editor</h1><p>Please type your password.</p>
<input id="pw" type="password" autocomplete="current-password" autofocus aria-label="Password">
<button>Open the app</button><div class="err" id="e" role="alert"></div></form>
<script>
document.getElementById("f").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const e = document.getElementById("e"); e.textContent = "";
  try {
    const r = await fetch("/api/remote/login", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({password: document.getElementById("pw").value})});
    if (r.ok) { location.href = "/"; return; }
    e.textContent = (await r.json()).fehler || "That did not work.";
  } catch { e.textContent = "No connection to your PC. Is it switched on?"; }
});
</script></body></html>"""
