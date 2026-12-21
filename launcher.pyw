"""
AI Test Case Migrator - launcher.  Double-click this file to start.

1. Starts the AI engine (Ollama) hidden in the background
2. Starts the web app hidden in the background
3. Opens the app in its own window (Microsoft Edge app mode)
4. When you close that window (or press Exit in the app), it stops the app,
   unloads the AI model and closes Ollama completely, so the GPU is free again.

Log file: runs/launcher.log
"""
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from migrator import config, system  # noqa: E402

PORT = int(os.environ.get("MIGRATOR_PORT", "8501"))
URL = f"http://127.0.0.1:{PORT}"
LOG = config.RUNS_DIR / "launcher.log"
PROFILE = ROOT / ".app-window"          # separate browser profile = separate window process
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if system.IS_WIN else "bin/python")


def log(msg):
    config.RUNS_DIR.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")


def app_running():
    try:
        system.http_json(f"{URL}/api/ping", timeout=2)
        return True
    except Exception:
        return False


def page_life():
    try:
        return system.http_json(f"{URL}/api/life", timeout=2)
    except Exception:
        return {}


def main():
    # only ONE copy of the app may run
    lock = system.acquire_single_instance()
    if lock is None:
        other = system.query_instance()
        if other == "running":                       # double-check: maybe its window was closed a moment ago
            time.sleep(1.5)
            other = system.query_instance()
        if other == "stopping" or other is None:     # the open copy is closing: wait, then start normally
            for _ in range(40):
                time.sleep(0.5)
                lock = system.acquire_single_instance()
                if lock is not None:
                    break
        if lock is None:
            log(f"Second launch blocked - the app is already {other or 'running'}")
            if other == "starting":
                system.message_box("AI Test Case Migrator is already starting.\n\n"
                                   "Please wait a few seconds - the window will open by itself.", error=False)
            else:
                system.focus_app_window()
                system.message_box("AI Test Case Migrator is already running.\n\n"
                                   "Only one copy can run at a time.\n"
                                   "The open window has been brought to the front.", error=False)
            return 0
    state = {"s": "starting"}
    system.serve_instance_state(lock, state)

    log("=" * 50)
    log("Launcher started")
    python = VENV_PY if VENV_PY.exists() else None
    if python is None:
        system.message_box("Setup is not finished.\n\nRun setup.bat first (or the setup commands from the README).")
        return 1

    # leftovers from an earlier session (no launcher owns them any more): stop them and start fresh
    try:
        leftover = system.http_json(f"{URL}/api/ping", timeout=2).get("managed")
    except Exception:
        leftover = False
    if leftover:
        log("Found leftovers from an earlier session - stopping them first")
        try:
            system.http_json(f"{URL}/api/shutdown", {}, timeout=5)
        except Exception:
            pass
        system.wait_until(lambda: not app_running(), 15)
        system.stop_all_ollama()
        time.sleep(1)

    # app started another way (run.bat)? bring it to the front or open one window for it
    if app_running():
        log("App already running (started with run.bat) - showing it")
        if not system.focus_app_window():
            system.open_app_window(URL + "/?launch=1", PROFILE) or __import__("webbrowser").open(URL)
        return 0

    # 1. AI engine
    own_ollama = None
    if system.ollama_running():
        log("Ollama already running")
    else:
        own_ollama = system.start_ollama(config.RUNS_DIR / "ollama.log")
        if own_ollama is None:
            system.message_box("Ollama is not installed.\n\nInstall it from https://ollama.com/download and try again.")
            return 1
        log("Starting Ollama...")
        if not system.wait_until(system.ollama_running, 40):
            log("Ollama did not start")
            system.message_box("The AI engine (Ollama) did not start.\n\nRestart the laptop and try again.")
            system.stop_all_ollama(own_ollama)
            return 1
        log("Ollama started")

    # 2. web app (hidden)
    env = dict(os.environ, MIGRATOR_MANAGED="1", MIGRATOR_PORT=str(PORT), MIGRATOR_LAUNCHER_PID=str(os.getpid()))
    app_log = open(config.RUNS_DIR / "app.log", "a", encoding="utf-8")
    web = subprocess.Popen([str(python), str(ROOT / "app.py"), "--no-browser"], cwd=str(ROOT), env=env,
                           stdout=app_log, stderr=subprocess.STDOUT, creationflags=system.NO_WINDOW)
    if not system.wait_until(lambda: app_running() or web.poll() is not None, 40) or web.poll() is not None:
        log("Web app did not start - see runs/app.log")
        system.message_box("The app did not start.\n\nSee the file runs\\app.log for details.")
        system.stop_all_ollama(own_ollama)
        return 1
    log("Web app started")

    # 3. app window
    window = system.open_app_window(URL + "/?launch=1", PROFILE)
    opened = time.time()
    state["s"] = "running"
    if window is None:
        log("No Edge/Chrome found - using the default browser; use the Exit button in the app to stop")
        __import__("webbrowser").open(URL + "/?launch=1")

    # 4. wait until the window is closed or Exit is pressed in the app
    #    The page sends "open" signals every 2 s and a "bye" signal when it closes (see /api/life).
    managed_window = window is not None
    window_gone_at = None
    while True:
        time.sleep(1)
        if web.poll() is not None:           # Exit pressed in the app (or app crashed)
            log("Web app stopped")
            break
        life = page_life()
        hb, bye = life.get("hb_age"), life.get("bye_age")
        # the page said goodbye and has not come back (not a page refresh): the window was closed,
        # even if the browser process itself keeps running in the background
        if bye is not None and bye >= 3 and (hb is None or hb >= bye):
            log("App window closed")
            break
        if managed_window:
            if window.poll() is None:
                continue                     # our window is still open
            if window_gone_at is None:
                window_gone_at = time.time()
            since = time.time() - window_gone_at
            if bye is not None and bye <= since + 5:
                log("App window closed")
                break
            if hb is not None and hb < since - 0.5:
                log("Window was handed to another browser process - following its open/close signals")
                managed_window = False       # the page is alive in another process
                continue
            if since > 10 or (hb is not None and hb > 6):
                log("App window closed")
                break
        else:                                # no own window process: rely on the page signals only
            closed = bye is not None and bye >= 4 and (hb is None or hb >= bye)
            if closed or (hb is not None and hb > 180):
                log("App page closed")
                break

    # 5. shut everything down
    state["s"] = "stopping"
    log("Shutting down...")
    if window is not None and window.poll() is None:
        window.terminate()                   # also ends a browser process left running in the background
        if system.IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(window.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=system.NO_WINDOW)
    if web.poll() is None:
        try:
            system.http_json(f"{URL}/api/shutdown", {}, timeout=5)
        except Exception:
            pass
        try:
            web.wait(8)
        except Exception:
            web.kill()
    system.stop_all_ollama(own_ollama)
    log("Everything stopped. GPU is free.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never fail silently
        log(f"ERROR: {e!r}")
        system.message_box(f"Unexpected error:\n{e}\n\nSee runs\\launcher.log")
        sys.exit(1)
