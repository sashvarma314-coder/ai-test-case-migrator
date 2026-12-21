"""
Start / stop helpers for the AI engine (Ollama) and the app window.
Used by launcher.pyw and by the app's Exit button. Only the Python standard library is used.
"""
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

from . import config

IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0          # CREATE_NO_WINDOW: start without a black console window
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never use a proxy for localhost


def http_json(url, body=None, timeout=5):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    with _opener.open(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw) if raw.strip() else {}


# ------------------------------------------------------------------ Ollama (AI engine)
def find_ollama():
    exe = shutil.which("ollama")
    if exe:
        return exe
    if IS_WIN:
        p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        if p.exists():
            return str(p)
    return None


def ollama_running():
    try:
        http_json(f"{config.OLLAMA_URL}/api/version", timeout=2)
        return True
    except Exception:
        return False


def start_ollama(log_file=None):
    """Start 'ollama serve' hidden in the background. Returns the process (or None if not installed)."""
    exe = find_ollama()
    if not exe:
        return None
    env = dict(os.environ)
    env.setdefault("OLLAMA_NUM_PARALLEL", str(config.WORKERS))
    out = open(log_file, "a", encoding="utf-8") if log_file else subprocess.DEVNULL
    return subprocess.Popen([exe, "serve"], env=env, stdout=out, stderr=subprocess.STDOUT,
                            creationflags=NO_WINDOW)


def wait_until(check, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.5)
    return False


def unload_model():
    """Remove the AI model from the graphics card memory immediately."""
    try:
        http_json(f"{config.OLLAMA_URL}/api/generate", {"model": config.MODEL, "keep_alive": 0}, timeout=10)
    except Exception:
        pass


def stop_all_ollama(own_process=None):
    """Stop every Ollama process (engine and tray app) so the GPU is completely free."""
    unload_model()
    if own_process is not None and own_process.poll() is None:
        own_process.terminate()
    if IS_WIN:
        for name in ("ollama app.exe", "ollama.exe"):
            subprocess.run(["taskkill", "/F", "/T", "/IM", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    else:
        if own_process is not None:
            try:
                own_process.wait(5)
            except Exception:
                own_process.kill()
        subprocess.run(["pkill", "-f", "ollama serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def pid_alive(pid):
    """True if the process with this id is still running (safe on Windows - never kills anything)."""
    if not pid:
        return False
    if IS_WIN:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return code.value == 259                           # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


# ------------------------------------------------------------------ app window
def find_app_browser():
    """Microsoft Edge (always on Windows 10/11) or Chrome - used in 'app mode' (no tabs, no address bar)."""
    cands = []
    if IS_WIN:
        for base in (os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
                     os.environ.get("PROGRAMFILES", r"C:\Program Files"),
                     os.environ.get("LOCALAPPDATA", "")):
            cands += [Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                      Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"]
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        w = shutil.which(name)
        if w:
            cands.append(Path(w))
    extra = os.environ.get("MIGRATOR_BROWSER")
    if extra:
        cands.insert(0, Path(extra))
    for c in cands:
        if c and c.exists():
            return str(c)
    return None


def open_app_window(url, profile_dir):
    """Open the app in its own window. Returns the process, or None if no suitable browser was found."""
    exe = find_app_browser()
    if not exe:
        return None
    args = [exe, f"--app={url}", f"--user-data-dir={profile_dir}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--window-size=1440,900", "--start-maximized",
            "--disable-background-mode",                  # Edge must really exit when the window closes
            "--disable-features=msEdgeStartupBoost"]
    args += os.environ.get("MIGRATOR_BROWSER_ARGS", "").split()   # optional extra browser options
    return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)


# ------------------------------------------------------------------ single instance
APP_TITLE = "AI Test Case Migrator"
LOCK_PORT = 8599   # a local port that only one launcher can hold at a time


def acquire_single_instance():
    """Return a lock object if this is the only launcher running, otherwise None."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if IS_WIN:
        s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", 0xFFFFFFFB), 1)
    else:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # still only one listener allowed
    try:
        s.bind(("127.0.0.1", LOCK_PORT))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def serve_instance_state(lock, state):
    """Answer other launchers: tell them if this copy is 'starting', 'running' or 'stopping'."""
    import threading

    def loop():
        while True:
            try:
                conn, _ = lock.accept()
            except OSError:
                return
            try:
                conn.sendall(state["s"].encode())
                conn.settimeout(2)
                conn.recv(1)          # wait until the other launcher closes first, so this port is freed at once
            except OSError:
                pass
            finally:
                conn.close()
    threading.Thread(target=loop, daemon=True).start()


def query_instance():
    """Ask the running copy for its state. Returns 'starting' / 'running' / 'stopping' or None."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=2) as c:
            return c.recv(32).decode() or None
    except OSError:
        return None


def focus_app_window():
    """Bring the open app window to the front (Windows). Returns True if it was found."""
    if not IS_WIN:
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, cls, 64)
        if cls.value != "Chrome_WidgetWin_1":          # Edge / Chrome windows only
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.startswith(APP_TITLE):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(callback, 0)
    if not found:
        return False
    hwnd = found[0]
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)        # SW_RESTORE (un-minimise)
    user32.ShowWindow(hwnd, 5)            # SW_SHOW
    user32.SetForegroundWindow(hwnd)
    return True


def message_box(text, title="AI Test Case Migrator", error=True):
    """Show a Windows message box (no extra packages needed)."""
    if IS_WIN:
        import ctypes
        # MB_TOPMOST | MB_SETFOREGROUND so the message is never hidden behind other windows
        ctypes.windll.user32.MessageBoxW(0, text, title, (0x10 if error else 0x40) | 0x40000 | 0x10000)
    else:
        try:
            print(f"[{title}] {text}")
        except OSError:
            pass
