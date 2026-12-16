"""Password reset by email, downloading your data, deleting your account, the privacy page."""
import sqlite3
import uuid

import pytest
from fastapi.testclient import TestClient

import webapp
from conftest import FakeChat, FakeEmbeddings, Person, make_pdf

LINK = "https://devmate.example"


class FakeMailer:
    """Keeps the emails in a list instead of sending them."""
    def __init__(self):
        self.sent = []

    def send(self, to, subject, text):
        self.sent.append({"to": to, "subject": subject, "text": text})

    def token(self):
        text = self.sent[-1]["text"]
        return text.split("#reset=")[1].split()[0]


@pytest.fixture
def site(tmp_path):
    """The app with email switched on, and its database file so tests can look inside."""
    path = tmp_path / "site.db"
    mailer = FakeMailer()
    app = webapp.create_app(FakeChat(), path, "invite1", embeddings=FakeEmbeddings(), mailer=mailer,
                            public_url=LINK, contact="help@example.com")
    return TestClient(app), mailer, path


def count(path, sql, *values):
    with sqlite3.connect(path) as db:
        return db.execute(sql, values).fetchone()[0]


def signup(client, name, email="", password="password1"):
    reply = client.post("/signup", json={"username": name, "password": password,
                                         "invite": "invite1", "email": email})
    return reply


def test_email_is_optional_checked_and_hidden(site):
    client, _, _ = site
    assert signup(client, "mina1", "not an email").status_code == 400
    assert signup(client, "mina2", "a b@x.com").status_code == 400
    ok = signup(client, "mina3", "Mina.K@Example.com")
    assert ok.status_code == 200
    me = client.post("/me", headers={"Authorization": "Bearer " + ok.json()["token"]}).json()
    assert me["email"] == "m***@example.com" and me["password_account"] is True  # never the whole address
    no_email = signup(client, "mina4")
    assert client.post("/me", headers={"Authorization": "Bearer " + no_email.json()["token"]}).json()["email"] == ""


def test_reset_is_off_without_a_mail_service(client):
    assert client.get("/config").json()["reset_enabled"] is False
    assert client.post("/forgot", json={"username": "x"}).status_code == 404


def test_forgot_looks_the_same_for_everyone_and_mails_only_real_accounts(site):
    client, mailer, _ = site
    signup(client, "rita1", "rita@example.com")
    signup(client, "noemail1")
    replies = [client.post("/forgot", json={"username": n}) for n in ("rita1", "noemail1", "nobody1")]
    assert [r.status_code for r in replies] == [200, 200, 200]
    assert replies[0].json() == replies[1].json() == replies[2].json()
    assert [m["to"] for m in mailer.sent] == ["rita@example.com"]


def test_reset_link_uses_the_site_address_not_the_request(site):
    client, mailer, _ = site
    signup(client, "rita2", "rita@example.com")
    client.post("/forgot", json={"username": "RITA2"}, headers={"Host": "evil.example", "Origin": "https://evil.example"})
    text = mailer.sent[0]["text"]
    assert f"{LINK}/#reset=" in text and "evil.example" not in text  # a #, so it stays out of server logs


def test_reset_changes_the_password_once_and_logs_everyone_out(site):
    client, mailer, _ = site
    old = signup(client, "rita3", "rita@example.com").json()["token"]
    client.post("/forgot", json={"username": "rita3"})
    token = mailer.token()
    done = client.post("/reset", json={"token": token, "password": "brandnew99"})
    assert done.status_code == 200
    assert client.post("/login", json={"username": "rita3", "password": "password1"}).status_code == 403
    assert client.post("/login", json={"username": "rita3", "password": "brandnew99"}).status_code == 200
    assert client.post("/me", headers={"Authorization": "Bearer " + old}).status_code == 401  # old devices out
    again = client.post("/reset", json={"token": token, "password": "another123"})
    assert again.status_code == 400  # one use only


def test_bad_short_and_expired_tokens_do_not_work(site):
    client, mailer, path = site
    signup(client, "rita4", "rita@example.com")
    client.post("/forgot", json={"username": "rita4"})
    token = mailer.token()
    assert client.post("/reset", json={"token": "x" * 43, "password": "brandnew99"}).status_code == 400
    assert client.post("/reset", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/reset", json={"token": "bad token!", "password": "brandnew99"}).status_code == 422
    with sqlite3.connect(path) as db:
        db.execute("UPDATE dm_resets SET expires = 1")
    assert client.post("/reset", json={"token": token, "password": "brandnew99"}).status_code == 400
    assert client.post("/login", json={"username": "rita4", "password": "password1"}).status_code == 200


def test_a_new_link_cancels_the_old_one_and_tokens_are_stored_hashed(site):
    client, mailer, path = site
    signup(client, "rita5", "rita@example.com")
    client.post("/forgot", json={"username": "rita5"})
    first = mailer.token()
    client.post("/forgot", json={"username": "rita5"})
    second = mailer.token()
    assert first != second
    with sqlite3.connect(path) as db:
        stored = [r[0] for r in db.execute("SELECT token FROM dm_resets")]
    assert first not in stored and second not in stored and len(stored) == 1
    assert client.post("/reset", json={"token": first, "password": "brandnew99"}).status_code == 400
    assert client.post("/reset", json={"token": second, "password": "brandnew99"}).status_code == 200


def test_reset_requests_are_limited(site):
    client, mailer, _ = site
    signup(client, "rita6", "rita@example.com")
    codes = [client.post("/forgot", json={"username": "rita6"}).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429] and len(mailer.sent) == 3


def test_google_accounts_get_no_reset(site):
    client, mailer, path = site
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO dm_users (id, name, pwhash, email) VALUES ('g:1', 'g1', NULL, 'g@example.com')")
    client.post("/forgot", json={"username": "g:1"})
    assert mailer.sent == []


def test_changing_the_email_needs_the_password(site):
    client, mailer, _ = site
    token = signup(client, "dev1").json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert client.post("/email", json={"email": "d@example.com", "password": "wrong"}, headers=headers).status_code == 403
    assert client.post("/email", json={"email": "bad", "password": "password1"}, headers=headers).status_code == 400
    ok = client.post("/email", json={"email": "d@example.com", "password": "password1"}, headers=headers)
    assert ok.json() == {"email": "d***@example.com"}
    client.post("/forgot", json={"username": "dev1"})
    assert [m["to"] for m in mailer.sent] == ["d@example.com"]
    cleared = client.post("/email", json={"email": "", "password": "password1"}, headers=headers)
    assert cleared.json() == {"email": ""}


def test_export_has_my_data_only(site):
    client, _, _ = site
    me, other = Person(client), Person(client)
    me.chat("my secret question about mangoes")
    other.chat("someone else's question about trains")
    pdf = make_pdf(["Mangoes are sweet fruit."])
    client.post("/upload", files={"file": ("fruit.pdf", pdf, "application/pdf")}, headers=me.headers)
    me.post("/feedback", session=me.session, rating="down", question="q1", answer="a1", comment="wrong")
    other.post("/feedback", session=other.session, rating="down", question="q2", answer="a2", comment="theirs-only")
    reply = me.post("/account/export", format="json")
    assert reply.status_code == 200
    assert "attachment" in reply.headers["content-disposition"] and ".json" in reply.headers["content-disposition"]
    text = reply.text
    data = reply.json()
    assert data["account"]["login"] == "password" and data["account"]["name"] == me.name
    assert "mangoes" in text and "trains" not in text and "theirs-only" not in text
    assert data["files"][0]["name"] == "fruit.pdf" and "sweet fruit" in text
    assert data["feedback"][0]["comment"] == "wrong"
    assert "pwhash" not in text and "vector" not in text and "$" not in data["account"]["name"]


def pdf_text(reply):
    import io

    from pypdf import PdfReader
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(reply.content)).pages)


def test_download_is_a_pdf_by_default_with_my_data_only(site):
    client, _, _ = site
    me, other = Person(client), Person(client)
    me.chat("my secret question about mangoes")
    other.chat("someone else's question about trains")
    client.post("/upload", files={"file": ("fruit.pdf", make_pdf(["Mangoes are sweet fruit."]), "application/pdf")},
                headers=me.headers)
    me.post("/feedback", session=me.session, rating="down", question="q1", answer="a1", comment="too-short")
    other.post("/feedback", session=other.session, rating="down", question="q2", answer="a2", comment="theirs-only")
    reply = me.post("/account/export")  # no format given
    assert reply.status_code == 200 and reply.headers["content-type"] == "application/pdf"
    assert reply.content.startswith(b"%PDF") and ".pdf" in reply.headers["content-disposition"]
    text = pdf_text(reply)
    assert me.name in text and "mangoes" in text and "fruit.pdf" in text and "too-short" in text
    assert "trains" not in text and "theirs-only" not in text
    assert "pwhash" not in text and "$" not in text.split("Account")[1].split("Chats")[0]
    assert me.post("/account/export", format="word").status_code == 422


def test_pdf_copes_with_hindi_emoji_huge_words_and_many_chats(site):
    client, _, _ = site
    me = Person(client)
    me.chat("मुझे आम पसंद हैं 😀 " + "x" * 5000)  # Hindi, an emoji, and one word of 5000 letters
    me.chat("normal question", session="b" * 32)
    reply = me.post("/account/export")
    assert reply.status_code == 200 and reply.content.startswith(b"%PDF")
    assert "normal question" in pdf_text(reply)


def test_delete_needs_the_right_password(site):
    client, _, _ = site
    me = Person(client)
    assert me.post("/account/delete", password="wrong").status_code == 403
    assert me.post("/account/delete").status_code == 403
    assert me.post("/me").status_code == 200  # still there


def test_delete_removes_everything_of_mine_and_nothing_of_others(site):
    client, _, path = site
    me, other = Person(client), Person(client)
    for person in (me, other):
        person.chat("hello there")
        person.post("/feedback", session=person.session, rating="up", question="q", answer="a", comment="")
        client.post("/upload", files={"file": ("n.pdf", make_pdf(["some notes here"]), "application/pdf")},
                    headers=person.headers)
    mine = "p:" + me.name
    assert me.post("/account/delete", password="password1").status_code == 200
    assert me.post("/me").status_code == 401  # logged out
    for table in ("dm_users", "dm_logins", "dm_chats", "dm_feedback", "dm_usage", "dm_docs", "dm_pieces"):
        column = "id" if table == "dm_users" else "user_id"
        assert count(path, f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", mine) == 0, table
    assert count(path, "SELECT COUNT(*) FROM checkpoints WHERE thread_id LIKE ?", f"web-{mine}-%") == 0
    assert count(path, "SELECT COUNT(*) FROM writes WHERE thread_id LIKE ?", f"web-{mine}-%") == 0
    # the other person is untouched
    assert other.post("/me").status_code == 200
    assert len(other.post("/chats").json()) == 1 and len(other.post("/docs").json()) == 1
    assert len(other.post("/history", session=other.session).json()) == 2
    assert count(path, "SELECT COUNT(*) FROM dm_feedback") == 1
    # the name can be used again, as a brand new empty account
    again = signup(client, me.name)
    assert again.status_code == 200
    fresh = {"Authorization": "Bearer " + again.json()["token"]}
    assert client.post("/chats", headers=fresh).json() == []


def test_delete_removes_every_chat_even_past_the_hundred_shown(site):
    client, _, path = site
    me = Person(client)
    me.chat("hello")
    with sqlite3.connect(path) as db:  # the page lists 100 chats, but a user can have more
        db.executemany("INSERT INTO dm_chats (user_id, session, title, updated) VALUES (?, ?, 'x', 1)",
                       [(f"p:{me.name}", uuid.uuid4().hex) for _ in range(103)])
    assert len(me.post("/chats").json()) == 100
    assert me.post("/account/delete", password="password1").status_code == 200
    assert count(path, "SELECT COUNT(*) FROM dm_chats WHERE user_id = ?", f"p:{me.name}") == 0


def test_google_account_deletes_by_typing_delete(make_app):
    def check(credential, client_id):
        return {"sub": "42", "name": "Gita"}
    client = TestClient(make_app(google_client_id="cid", google_check=check))
    token = client.post("/google", json={"credential": "x", "invite": "invite1"}).json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert client.post("/me", headers=headers).json()["password_account"] is False
    assert client.post("/account/delete", json={"confirm": "nope"}, headers=headers).status_code == 400
    assert client.post("/account/delete", json={"confirm": "DELETE"}, headers=headers).status_code == 200
    assert client.post("/me", headers=headers).status_code == 401


def test_privacy_page_names_everyone_who_gets_data_and_escapes_the_contact(site, make_app, tmp_path):
    client, _, _ = site
    page = client.get("/privacy")
    assert page.status_code == 200 and "{{" not in page.text
    for name in ("Google", "Tavily", "Open-Meteo", "Neon", "Render", "Brevo", "help@example.com"):
        assert name in page.text
    tricky = TestClient(webapp.create_app(FakeChat(), tmp_path / "tricky.db", "", contact="<script>alert(1)</script>",
                                          embeddings=FakeEmbeddings()))
    assert "<script>alert(1)</script>" not in tricky.get("/privacy").text
    default = TestClient(make_app(access_code=""))
    assert "github.com/premraaj036-tech/devmate/issues" in default.get("/privacy").text
