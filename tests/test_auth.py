import json
import uuid

import pytest
from fastapi.testclient import TestClient

import webapp
from conftest import FakeChat, Person


def google_check(credential, client_id):
    if not credential.startswith("good"):
        raise ValueError("bad")
    return {"sub": credential[4:], "name": "Gita " + credential[4:]}


@pytest.fixture
def app_client(make_app):
    return TestClient(make_app(google_client_id="cid", google_check=google_check, daily_limit=3))


def test_config(app_client):
    assert app_client.get("/config").json() == {"google_client_id": "cid", "invite_required": True,
                                                   "reset_enabled": False, "github_enabled": False,
                                                   "gmail_enabled": False, "contact": ""}


def test_every_private_endpoint_needs_login(app_client):
    for path in ["/chat", "/history", "/clear", "/me", "/chats", "/docs", "/feedback",
                 "/email", "/account/export", "/account/delete", "/github/connect",
                 "/github/disconnect", "/gmail/start", "/gmail/disconnect"]:
        reply = app_client.post(path, json={"session": "a" * 32, "message": "x"})
        assert reply.status_code == 401, path


def test_signup_rules(app_client):
    assert app_client.post("/signup", json={"username": "asha1", "password": "password1"}).status_code == 403
    assert app_client.post("/signup", json={"username": "asha1", "password": "short",
                                            "invite": "invite1"}).status_code == 422
    assert app_client.post("/signup", json={"username": "bad name!", "password": "password1",
                                            "invite": "invite1"}).status_code == 422
    Person(app_client, "Asha1")
    again = app_client.post("/signup", json={"username": "asha1", "password": "password2", "invite": "invite1"})
    assert again.status_code == 409  # names are not case sensitive


def test_login_and_logout(app_client):
    Person(app_client, "asha2")
    assert app_client.post("/login", json={"username": "asha2", "password": "nope"}).status_code == 403
    token = app_client.post("/login", json={"username": "ASHA2", "password": "password1"}).json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert app_client.post("/me", json={}, headers=headers).status_code == 200
    app_client.post("/logout", json={}, headers=headers)
    assert app_client.post("/me", json={}, headers=headers).status_code == 401


def test_five_wrong_passwords_lock_the_name(app_client):
    Person(app_client, "ravi1")
    for _ in range(5):
        app_client.post("/login", json={"username": "ravi1", "password": "bad"})
    assert app_client.post("/login", json={"username": "ravi1", "password": "password1"}).status_code == 429


def test_users_cannot_see_or_delete_each_others_chats(app_client):
    a, b = Person(app_client), Person(app_client)
    a.chat("secret plan")
    assert len(a.post("/history", session=a.session).json()) == 2
    assert b.post("/history", session=a.session).json() == []
    assert b.post("/chats").json() == []
    b.post("/clear", session=a.session)
    assert len(a.post("/history", session=a.session).json()) == 2
    assert a.post("/chats").json() == [{"id": a.session, "title": "secret plan"}]
    a.post("/clear", session=a.session)
    assert a.post("/chats").json() == [] and a.post("/history", session=a.session).json() == []


def test_daily_limit(app_client):
    a = Person(app_client)
    codes = [app_client.post("/chat", json={"session": a.session, "message": "hi"},
                             headers=a.headers).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_google_login(app_client):
    assert app_client.post("/google", json={"credential": "evil"}).status_code == 403
    assert app_client.post("/google", json={"credential": "good1"}).status_code == 403  # needs invite
    first = app_client.post("/google", json={"credential": "good1", "invite": "invite1"}).json()
    assert first["name"] == "Gita 1"
    assert app_client.post("/google", json={"credential": "good1"}).status_code == 200  # returning user
    # a Google account has no password, so it cannot be opened with the password form
    assert app_client.post("/login", json={"username": "Gita 1", "password": "x"}).status_code == 403


def test_secrets_are_not_stored_in_plain_text(make_app, tmp_path):
    path = tmp_path / "secret.db"
    client = TestClient(webapp.create_app(FakeChat(), path, "invite1"))
    person = Person(client, "keeper1")
    accounts = webapp.Accounts(path)
    stored = accounts.run("SELECT pwhash FROM dm_users WHERE id = ?", "p:keeper1")[0][0]
    assert "password1" not in stored and "$" in stored
    assert not accounts.run("SELECT 1 FROM dm_logins WHERE token = ?", person.token)


def test_login_survives_a_restart(tmp_path):
    path = tmp_path / "restart.db"
    first = TestClient(webapp.create_app(FakeChat(), path, "invite1"))
    person = Person(first, "stay1")
    second = TestClient(webapp.create_app(FakeChat(), path, "invite1"))
    assert second.post("/me", json={}, headers=person.headers).status_code == 200
