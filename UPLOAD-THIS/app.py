"""
AI Test Case Migrator - web application.

Start:  python app.py      then open  http://localhost:8501
Runs fully offline on the laptop.
"""
import json
import os
import sys
import time
import webbrowser
from pathlib import Path
from threading import Timer

from flask import Flask, abort, jsonify, request, send_file, send_from_directory, session
from werkzeug.utils import secure_filename

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrator import __version__, accounts, config, pipeline  # noqa: E402
from migrator.evaluate import load_truth  # noqa: E402
from migrator.llm import get_client  # noqa: E402
from migrator.quality import ISSUE_LABELS  # noqa: E402

app = Flask(__name__, static_folder="web", static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
app.secret_key = os.urandom(32)        # new key every start: everyone signs in again after a restart
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Strict")
PORT = int(os.environ.get("MIGRATOR_PORT", "8501"))
LAYOUT_NAMES = {"A": "Xray export (standard)", "B": "Legacy template", "C": "Numbered list", "D": "Single-cell steps"}


# ------------------------------------------------------------------ sign-in
# These work without signing in: the start-up screen, the window open/close signals, and the login itself.
PUBLIC_API = {"/api/status", "/api/ping", "/api/heartbeat", "/api/bye", "/api/life", "/api/active",
              "/api/warmup", "/api/pull", "/api/shutdown"}


def current_user():
    u = session.get("user")
    if u and accounts.find(u["username"]):      # account removed -> signed out
        return u
    session.pop("user", None)
    return None


@app.before_request
def require_login():
    p = request.path
    if p.startswith("/api/") and p not in PUBLIC_API and not p.startswith("/api/auth/") and not current_user():
        return jsonify({"error": "Please sign in first.", "auth": True}), 401


@app.route("/api/auth/me")
def auth_me():
    u = current_user()
    return jsonify({"user": dict(u, admin=accounts.is_admin(u)) if u else None, "accounts_used": len(accounts.load_users()),
                    "max_accounts": accounts.MAX_USERS, "roles": accounts.ROLES})


@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    b = request.get_json(force=True)
    u, err = accounts.register(b.get("username"), b.get("full_name"), b.get("staff_id"), b.get("role"),
                               b.get("password", ""), b.get("confirm", ""))
    if err:
        return jsonify({"error": err}), 400
    session["user"] = u
    accounts.log(u, "Signed in", "first sign-in after creating the account")
    return jsonify({"user": u})


@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    b = request.get_json(force=True)
    u, err = accounts.login(b.get("username"), b.get("password"))
    if err:
        return jsonify({"error": err}), 401
    session["user"] = u
    return jsonify({"user": u})


@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    u = current_user()
    if u:
        accounts.log(u, "Signed out")
    session.pop("user", None)
    return jsonify({"ok": True})


@app.route("/api/team")
def team():
    last = accounts.last_sign_in()
    users = []
    for u in accounts.load_users():
        pu = accounts.public(u)
        pu["admin"] = accounts.is_admin(u)
        pu["last_sign_in"] = last.get(f"{u['full_name']} ({u['staff_id']}, {u['role']})", "")
        users.append(pu)
    return jsonify({"users": users, "max_accounts": accounts.MAX_USERS, "activity": accounts.read_log(300),
                    "users_file": str(accounts.USERS_FILE), "activity_file": str(accounts.ACTIVITY_FILE)})


@app.route("/api/team/<username>", methods=["DELETE"])
def team_delete(username):
    me = current_user()
    if not accounts.is_admin(me):
        return jsonify({"error": "Only the admin (the first account created) can remove accounts."}), 403
    if username.lower() == me["username"].lower():
        return jsonify({"error": "You cannot remove your own account while signed in."}), 400
    if not accounts.delete(username, me):
        abort(404)
    return jsonify({"ok": True})


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/status")
def status():
    llm = get_client()
    health = llm.health()
    samples = []
    try:
        truth = load_truth()
        counts, layouts = {}, {}
        for t in truth:
            counts[t["document"]] = counts.get(t["document"], 0) + 1
            layouts[t["document"]] = t["layout"]
    except FileNotFoundError:
        counts, layouts = {}, {}
    for f in sorted(config.SAMPLE_DOCS.glob("*.docx")):
        lay = layouts.get(f.name, "")
        samples.append({"name": f.name, "test_cases": counts.get(f.name), "layout": lay,
                        "layout_name": LAYOUT_NAMES.get(lay, "")})
    return jsonify({"version": __version__, "ai": health, "backend": config.BACKEND, "workers": config.WORKERS,
                    "managed": os.environ.get("MIGRATOR_MANAGED") == "1",
                    "samples": samples, "runs": pipeline.list_runs() if current_user() else [],
                    "issue_labels": ISSUE_LABELS,
                    "reference": {"manual_minutes": config.REFERENCE_MANUAL_MINUTES,
                               "rule_tool_minutes": config.REFERENCE_RULE_TOOL_MINUTES,
                               "review_minutes_per_case": config.REVIEW_MINUTES_PER_FLAGGED_CASE}})


@app.route("/api/upload", methods=["POST"])
def upload():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No files received"}), 400
    folder = config.UPLOAD_DIR / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    saved = []
    for f in files:
        name = secure_filename(f.filename or "")
        if not name.lower().endswith(".docx"):
            continue
        f.save(folder / name)
        saved.append(str(folder / name))
    if not saved:
        return jsonify({"error": "Only .docx Word files are supported"}), 400
    return jsonify({"files": saved})


@app.route("/api/run", methods=["POST"])
def run():
    body = request.get_json(force=True)
    mode = body.get("mode", "ai")
    if mode not in ("ai", "baseline"):
        abort(400)
    if body.get("source") == "upload":
        files = [Path(p) for p in body.get("files", [])]
        files = [p for p in files if p.exists() and config.UPLOAD_DIR in p.resolve().parents]
    else:
        names = set(body.get("files") or [])
        files = [f for f in sorted(config.SAMPLE_DOCS.glob("*.docx")) if not names or f.name in names]
    if not files:
        return jsonify({"error": "No documents selected"}), 400
    user = current_user()
    job = pipeline.start_job(files, mode, workers=body.get("workers"), user=user)
    accounts.log(user, "Started conversion", f"{'AI converter' if mode == 'ai' else 'Rule-based tool'}, {len(files)} document(s)")
    return jsonify(job.to_dict())


@app.route("/api/job/<job_id>")
def job_status(job_id):
    job = pipeline.JOBS.get(job_id)
    if not job:
        abort(404)
    return jsonify(job.to_dict())


@app.route("/api/runs")
def runs():
    return jsonify(pipeline.list_runs())


@app.route("/api/runs/<run_id>")
def run_detail(run_id):
    _check_run(run_id)
    summary, cases, ev = pipeline.load_run(run_id)
    return jsonify({"summary": summary, "cases": cases, "evaluation": ev})


@app.route("/api/compare")
def compare():
    """AI run vs rule-based run, both scored on the documents of the AI run."""
    ai_id, base_id = request.args.get("ai", ""), request.args.get("base", "")
    _check_run(ai_id)
    a_sum, a_cases, a_ev = pipeline.load_run(ai_id)
    out = {"ai": {"summary": a_sum, "evaluation": a_ev}, "base": None, "covers": False}
    if base_id:
        _check_run(base_id)
        b_sum, b_cases, _ = pipeline.load_run(base_id)
        docs = a_sum.get("file_names", [])
        covers = all(d in b_sum.get("file_names", []) for d in docs)
        out["covers"] = covers
        if covers:
            sub = [c for c in b_cases if c["source_document"] in docs]
            b_ev = None
            if a_ev:
                from migrator.evaluate import evaluate
                b_ev = evaluate(sub, load_truth(), documents=docs)
            share = len(docs) / max(1, len(b_sum.get("file_names", [])))
            out["base"] = {"summary": {**b_sum, "test_cases": len(sub),
                                       "duration_seconds": round(b_sum["duration_seconds"] * share, 2)},
                           "evaluation": b_ev}
    return jsonify(out)


@app.route("/api/runs/<run_id>/case/<int:index>/suggest", methods=["POST"])
def suggest(run_id, index):
    """AI Fix Assistant: suggest a better version of one flagged step (nothing is changed yet)."""
    _check_run(run_id)
    from migrator.fixer import suggest_fix
    body = request.get_json(force=True)
    _, cases, _ = pipeline.load_run(run_id)
    if not 0 <= index < len(cases):
        abort(404)
    try:
        return jsonify(suggest_fix(cases[index], int(body.get("step", 0)), body.get("problem", "")))
    except Exception as e:
        return jsonify({"error": f"AI could not suggest a fix: {e}"}), 500


@app.route("/api/runs/<run_id>/case/<int:index>", methods=["POST"])
def save_case(run_id, index):
    _check_run(run_id)
    body = request.get_json(force=True)
    user = current_user()
    case, summary = pipeline.update_case(run_id, index, body, user=user)
    key = case.get("source_key") or case.get("name", "")[:40]
    by = body.get("fix_by") or ("ai" if body.get("ai_fix") else None)
    if by == "ai":
        accounts.log(user, "Accepted AI fix", f"{key} step {body.get('fix_step')} ({body.get('problem', '')}) - run {run_id}")
    elif by == "human":
        accounts.log(user, "Manual fix", f"{key} step {body.get('fix_step')} ({body.get('problem', '')}) - run {run_id}")
    else:
        accounts.log(user, "Edited test case", f"{key} - run {run_id}")
    return jsonify({"case": case, "summary": summary})


@app.route("/api/runs/<run_id>/download/<name>")
def download(run_id, name):
    _check_run(run_id)
    if name not in ("zephyr_import.csv", "review.xlsx", "results.json", "evaluation.json"):
        abort(404)
    p = config.RUNS_DIR / run_id / name
    if not p.exists():
        abort(404)
    accounts.log(current_user(), "Downloaded", f"{name} - run {run_id}")
    return send_file(p, as_attachment=True, download_name=f"{run_id}_{name}")


@app.route("/api/runs/<run_id>", methods=["DELETE"])
def delete_run(run_id):
    _check_run(run_id)
    import shutil
    shutil.rmtree(config.RUNS_DIR / run_id)
    accounts.log(current_user(), "Deleted run", run_id)
    return jsonify({"ok": True})


# ------------------------------------------------------------------ app lifecycle (launcher support)
import threading  # noqa: E402

from migrator import system  # noqa: E402

ENGINE = {"warmup": "idle", "warmup_seconds": None, "pull": "idle", "pull_percent": 0, "pull_message": ""}


@app.route("/api/ping")
def ping():
    return jsonify({"ok": True, "managed": os.environ.get("MIGRATOR_MANAGED") == "1"})


LIFE = {"hb": None, "bye": None}   # last "page is open" signal / last "page closed" signal


@app.route("/api/heartbeat", methods=["POST"])
def heartbeat():
    LIFE["hb"] = time.time()
    return ("", 204)


@app.route("/api/bye", methods=["POST"])
def bye():
    LIFE["bye"] = time.time()
    return ("", 204)


@app.route("/api/life")
def life():
    now = time.time()
    age = lambda t: None if t is None else round(now - t, 2)  # noqa: E731
    return jsonify({"hb_age": age(LIFE["hb"]), "bye_age": age(LIFE["bye"])})


@app.route("/api/active")
def active_jobs():
    running = [j.to_dict() for j in pipeline.JOBS.values() if j.status in ("queued", "running")]
    return jsonify({"running": len(running), "jobs": running})


@app.route("/api/warmup", methods=["GET", "POST"])
def warmup():
    """POST: load the AI model onto the GPU in the background. GET: state."""
    if request.method == "POST" and ENGINE["warmup"] in ("idle", "error"):
        def work():
            ENGINE["warmup"] = "loading"
            t0 = time.time()
            try:
                llm = get_client()
                if hasattr(llm, "warm_up"):
                    llm.warm_up()
                ENGINE["warmup"], ENGINE["warmup_seconds"] = "ready", round(time.time() - t0, 1)
            except Exception:
                ENGINE["warmup"] = "error"
        threading.Thread(target=work, daemon=True).start()
    return jsonify(ENGINE)


@app.route("/api/pull", methods=["GET", "POST"])
def pull_model():
    """POST: download the AI model through Ollama (one time). GET: progress."""
    if request.method == "POST" and ENGINE["pull"] in ("idle", "error"):
        def work():
            import requests
            ENGINE.update(pull="running", pull_percent=0, pull_message="Starting download...")
            try:
                s = requests.Session()
                s.trust_env = False
                with s.post(f"{config.OLLAMA_URL}/api/pull", json={"model": config.MODEL, "stream": True},
                            stream=True, timeout=(10, 600)) as r:
                    r.raise_for_status()
                    for line in r.iter_lines():
                        if not line:
                            continue
                        d = json.loads(line)
                        if d.get("error"):
                            raise RuntimeError(d["error"])
                        if d.get("total"):
                            ENGINE["pull_percent"] = round(100 * d.get("completed", 0) / d["total"], 1)
                        ENGINE["pull_message"] = d.get("status", "")
                ENGINE.update(pull="done", pull_percent=100, pull_message="Download complete")
            except Exception as e:
                ENGINE.update(pull="error", pull_message=str(e))
        threading.Thread(target=work, daemon=True).start()
    return jsonify(ENGINE)


@app.route("/api/shutdown", methods=["POST"])
def shutdown():
    """Exit button: stop the AI engine completely (frees the GPU) and stop this app."""
    def stop():
        time.sleep(0.6)
        system.stop_all_ollama()
        os._exit(0)
    threading.Thread(target=stop, daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/sample/<name>")
def sample_file(name):
    p = config.SAMPLE_DOCS / secure_filename(name)
    if not p.exists():
        abort(404)
    return send_file(p, as_attachment=True)


def _check_run(run_id):
    if "/" in run_id or "\\" in run_id or ".." in run_id or not (config.RUNS_DIR / run_id).is_dir():
        abort(404)


def start_watchdog():
    """
    Safety net when started by the launcher: if the launcher has gone (crashed / killed), or the
    app window is closed and silent, stop Ollama and this app so nothing keeps running in the background.
    """
    launcher_pid = int(os.environ.get("MIGRATOR_LAUNCHER_PID", "0") or 0)

    def watch():
        while True:
            time.sleep(3)
            reason = None
            if launcher_pid and not system.pid_alive(launcher_pid):
                reason = "launcher is gone"
            else:
                now = time.time()
                bye, hb = LIFE["bye"], LIFE["hb"]
                if bye and now - bye > 15 and (hb is None or hb <= bye):
                    reason = "app window closed"
            if reason:
                with open(config.RUNS_DIR / "launcher.log", "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  Safety net: {reason} - stopping everything\n")
                system.stop_all_ollama()
                os._exit(0)
    threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    config.RUNS_DIR.mkdir(exist_ok=True)
    if os.environ.get("MIGRATOR_MANAGED") == "1":
        start_watchdog()
    url = f"http://localhost:{PORT}"
    print("=" * 60)
    print(" AI Test Case Migrator  -  Xray (Word) to Zephyr Scale")
    print(f" Open in your browser:  {url}")
    print(" Press Ctrl+C to stop")
    print("=" * 60)
    if "--no-browser" not in sys.argv:
        Timer(1.5, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=PORT, debug=False, threaded=True)
