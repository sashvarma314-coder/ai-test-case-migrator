"""
Reset a forgotten password (used by recovery.bat, option 4).

Usage:  python tools/reset_password.py            (asks which account)
The app must be closed. Only the password changes - name, staff ID, role and history stay.
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from migrator import accounts  # noqa: E402


def main():
    users = accounts.load_users()
    if not users:
        print("  No accounts yet. Open the app and click 'Create account'.")
        return 1
    print("  Accounts:")
    for i, u in enumerate(users, 1):
        admin = "  (admin)" if i == 1 else ""
        print(f"   {i}. {u['username']:<20} {u['full_name']} - {u['staff_id']} - {u['role']}{admin}")
    choice = input("\n  Type the number of the account (or press Enter to cancel): ").strip()
    if not choice.isdigit() or not 1 <= int(choice) <= len(users):
        print("  Cancelled. Nothing was changed.")
        return 1
    u = users[int(choice) - 1]
    print(f"\n  New password for {u['full_name']} (@{u['username']}). Typing is hidden.")
    for _ in range(3):
        p1 = getpass.getpass("  New password (at least 6 characters): ")
        if len(p1) < 6:
            print("  Too short. Try again.")
            continue
        p2 = getpass.getpass("  Type it again: ")
        if p1 != p2:
            print("  The two passwords are not the same. Try again.")
            continue
        with accounts._lock:
            fresh = accounts.load_users()
            for x in fresh:
                if x["username"] == u["username"]:
                    x["hash"] = accounts._hash(p1)
            accounts._save_users(fresh)
        accounts._failures.pop(u["username"].lower(), None)
        accounts.log(u, "Password reset", "with recovery.bat on this laptop")
        print(f"\n  [OK] Password changed for @{u['username']}. You can sign in with the new password.")
        return 0
    print("  Cancelled. Nothing was changed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
