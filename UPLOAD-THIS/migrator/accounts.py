"""
User accounts and activity log for the demo.

Two plain text files in the project folder:
  users.txt          one line per account (maximum config.MAX_USERS accounts)
  activity_log.txt   who did what and when (sign in, conversions, fixes, edits ...)

Passwords are never stored. users.txt keeps only a salted PBKDF2-SHA256 hash, the same
method many real systems use. Nobody, including the admin, can read a password back
from the file. Only Python's standard library is used.

In production this would be replaced by the company login (SSO).
"""
import hashlib
import hmac
import re
import secrets
import threading
import time
from datetime import datetime

from . import config

USERS_FILE = config.ROOT / "users.txt"
ACTIVITY_FILE = config.ROOT / "activity_log.txt"
MAX_USERS = config.MAX_USERS
ROLES = ["IT Intern", "IT Engineer", "Test Engineer", "Test Technician", "Supervisor", "Manager", "Other"]
ITERATIONS = 200_000
HEADER = (
    "# AI Test Case Migrator - user accounts (maximum {max} accounts)\n"
    "# Passwords are NOT stored here. Only a salted PBKDF2-SHA256 hash is kept.\n"
    "# Do not edit by hand while the app is running.\n"
    "# username | full name | staff ID | role | created | password hash\n"
)
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,20}$")
_lock = threading.Lock()
_failures = {}          # username -> [count, first_failure_time]


# ------------------------------------------------------------------ password hashing
def _hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), ITERATIONS).hex()
    return f"pbkdf2_sha256${ITERATIONS}${salt}${h}"


def _check(password, stored):
    try:
        _, it, salt, h = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), int(it)).hex()
        return hmac.compare_digest(test, h)
    except Exception:
        return False


# ------------------------------------------------------------------ users.txt
def load_users():
    users = []
    if not USERS_FILE.exists():
        return users
    for line in USERS_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 6:
            continue
        users.append({"username": parts[0], "full_name": parts[1], "staff_id": parts[2],
                      "role": parts[3], "created": parts[4], "hash": parts[5]})
    return users


def _save_users(users):
    lines = [HEADER.format(max=MAX_USERS)]
    for u in users:
        lines.append(" | ".join([u["username"], u["full_name"], u["staff_id"], u["role"], u["created"], u["hash"]]) + "\n")
    tmp = USERS_FILE.with_suffix(".tmp")
    tmp.write_text("".join(lines), encoding="utf-8")
    tmp.replace(USERS_FILE)


def public(u):
    """User details that are safe to show (never the hash)."""
    return {k: u[k] for k in ("username", "full_name", "staff_id", "role", "created")}


def find(username):
    return next((u for u in load_users() if u["username"].lower() == (username or "").strip().lower()), None)


def is_admin(user):
    """The first account in users.txt is the admin (can remove other accounts)."""
    users = load_users()
    return bool(user and users and users[0]["username"].lower() == user["username"].lower())


def _clean(s):
    return " ".join(str(s or "").replace("|", " ").split())


def register(username, full_name, staff_id, role, password, confirm):
    username, full_name, staff_id, role = _clean(username), _clean(full_name), _clean(staff_id).upper(), _clean(role)
    if not USERNAME_RE.match(username):
        return None, "Username must be 3-20 characters: letters, numbers, dot, dash or underscore."
    if len(full_name) < 3:
        return None, "Please enter your full name."
    if not re.match(r"^[A-Z0-9-]{3,15}$", staff_id):
        return None, "Staff ID must be 3-15 letters or numbers."
    if role not in ROLES:
        return None, "Please choose your role."
    if len(password) < 6:
        return None, "Password must have at least 6 characters."
    if password != confirm:
        return None, "The two passwords are not the same."
    with _lock:
        users = load_users()
        if len(users) >= MAX_USERS:
            return None, f"This demo allows only {MAX_USERS} accounts and all are used. Ask the admin to remove one."
        if any(u["username"].lower() == username.lower() for u in users):
            return None, "This username is already taken."
        if any(u["staff_id"] == staff_id for u in users):
            return None, "An account with this staff ID already exists."
        u = {"username": username, "full_name": full_name, "staff_id": staff_id, "role": role,
             "created": datetime.now().strftime("%Y-%m-%d %H:%M"), "hash": _hash(password)}
        users.append(u)
        _save_users(users)
    log(u, "Account created", f"{full_name} ({staff_id}, {role})")
    return public(u), None


def login(username, password):
    key = (username or "").strip().lower()
    f = _failures.get(key)
    if f and f[0] >= 5 and time.time() - f[1] < 60:
        return None, "Too many wrong passwords. Please wait 1 minute and try again."
    u = find(username)
    if not u or not _check(password or "", u["hash"]):
        if not f or time.time() - f[1] >= 60:
            f = [0, time.time()]
        f[0] += 1
        _failures[key] = f
        if u:
            log(u, "Sign-in failed", "wrong password")
        return None, "Wrong username or password."
    _failures.pop(key, None)
    log(u, "Signed in")
    return public(u), None


def delete(username, by):
    with _lock:
        users = load_users()
        keep = [u for u in users if u["username"].lower() != username.lower()]
        if len(keep) == len(users):
            return False
        _save_users(keep)
    log(by, "Account removed", username)
    return True


# ------------------------------------------------------------------ activity_log.txt
def log(user, action, detail=""):
    who = f"{user['full_name']} ({user['staff_id']}, {user['role']})" if user else "-"
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | {who} | {action}" + (f" | {detail}" if detail else "") + "\n"
    with _lock:
        new = not ACTIVITY_FILE.exists()
        with open(ACTIVITY_FILE, "a", encoding="utf-8") as fh:
            if new:
                fh.write("# AI Test Case Migrator - activity log\n# time | person (staff ID, role) | action | detail\n")
            fh.write(line)


def read_log(limit=200):
    if not ACTIVITY_FILE.exists():
        return []
    out = []
    for line in ACTIVITY_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        p = [x.strip() for x in line.split(" | ", 3)]
        out.append({"time": p[0], "who": p[1] if len(p) > 1 else "", "action": p[2] if len(p) > 2 else "",
                    "detail": p[3] if len(p) > 3 else ""})
    return out[-limit:][::-1]


def last_sign_in():
    seen = {}
    for e in reversed(read_log(5000)):
        if e["action"] == "Signed in":
            seen[e["who"]] = e["time"]
    return seen
