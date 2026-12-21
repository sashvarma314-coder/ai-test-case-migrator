"""Demo sign-in: password hashing, validation and the 10-account limit."""
import pytest

from migrator import accounts


@pytest.fixture(autouse=True)
def fresh_accounts():
    for f in (accounts.USERS_FILE, accounts.ACTIVITY_FILE):
        if f.exists():
            f.unlink()
    accounts._failures.clear()
    yield


def make(i, **kw):
    args = dict(username=f"user{i}", full_name=f"Test User {i}", staff_id=f"EMP{1000 + i}",
                role="Test Engineer", password="secret1", confirm="secret1")
    args.update(kw)
    return accounts.register(**args)


def test_password_is_never_stored_in_plain_text():
    make(1, password="MyPassw0rd", confirm="MyPassw0rd")
    text = accounts.USERS_FILE.read_text(encoding="utf-8")
    assert "MyPassw0rd" not in text
    assert "pbkdf2_sha256$" in text


def test_login_right_and_wrong_password():
    make(1)
    user, err = accounts.login("user1", "secret1")
    assert user and not err
    user, err = accounts.login("user1", "wrong-password")
    assert user is None and err


def test_first_account_is_admin():
    first, _ = make(1)
    second, _ = make(2)
    assert accounts.is_admin(first)
    assert not accounts.is_admin(second)


@pytest.mark.parametrize("kw", [
    {"username": "x"},                          # too short
    {"password": "123", "confirm": "123"},      # password too short
    {"confirm": "different"},                   # passwords differ
    {"role": "Astronaut"},                      # unknown role
])
def test_invalid_registration_is_refused(kw):
    user, err = make(1, **kw)
    assert user is None and err


def test_duplicate_username_is_refused():
    make(1)
    user, err = make(2, username="USER1")
    assert user is None and "taken" in err


def test_account_limit():
    for i in range(accounts.MAX_USERS):
        assert make(i)[0]
    user, err = make(99)
    assert user is None and str(accounts.MAX_USERS) in err


def test_actions_are_logged_with_the_person():
    user, _ = make(1)
    accounts.log(user, "Accepted AI fix", "ORN-1001 step 4")
    entries = accounts.read_log()
    assert any("Accepted AI fix" in str(e) and "EMP1001" in str(e) for e in entries)
