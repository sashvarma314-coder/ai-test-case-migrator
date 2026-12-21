"""Web API smoke test with Flask's test client (no browser, no server)."""
import pytest

from migrator import accounts


@pytest.fixture()
def client():
    for f in (accounts.USERS_FILE, accounts.ACTIVITY_FILE):
        if f.exists():
            f.unlink()
    import app as webapp
    webapp.app.config["TESTING"] = True
    return webapp.app.test_client()


def test_status_reports_mock_backend(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    assert r.get_json()["backend"] == "mock"


def test_register_then_me(client):
    r = client.post("/api/auth/register", json={"username": "alex", "full_name": "Alex Tan", "staff_id": "EMP1024",
                                                "role": "IT Intern", "password": "demo1234", "confirm": "demo1234"})
    assert r.status_code == 200
    me = client.get("/api/auth/me").get_json()
    assert me["user"]["username"] == "alex" and me["user"]["admin"]


def test_web_page_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"Test Case Migrator" in r.data
