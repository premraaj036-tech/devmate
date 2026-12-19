"""Reply language chosen in Settings, and the developer's contact address for the Help panel."""
import pytest
from fastapi.testclient import TestClient

import webapp
from conftest import FakeChat, FakeEmbeddings, Person


@pytest.fixture
def seen():
    return FakeChat()


@pytest.fixture
def client(make_app, seen):
    return TestClient(make_app(seen))


def chat_with(client, **extra):
    me = Person(client)
    import json
    reply = client.post("/chat", json={"session": me.session, "message": "hello", **extra}, headers=me.headers)
    assert reply.status_code == 200, reply.text
    return reply


@pytest.mark.parametrize("lang,sentence", [("english", "Reply in English."),
                                            ("hindi", "Reply in Hindi, written in Devanagari script."),
                                            ("hinglish", "Reply in Hinglish: Hindi written in English letters.")])
def test_chosen_language_reaches_the_model(client, seen, lang, sentence):
    chat_with(client, lang=lang)
    prompt = seen.seen[0][0]
    assert sentence in prompt and "overrides the rule about the language of their message" in prompt


@pytest.mark.parametrize("lang", ["auto", "", "klingon", "english!", "ENGLISH"])
def test_auto_and_unknown_words_add_nothing(client, seen, lang):
    chat_with(client, lang=lang)
    assert "chose a reply language" not in seen.seen[0][0]


def test_a_free_text_language_cannot_carry_instructions(client):
    me = Person(client)
    reply = client.post("/chat", json={"session": me.session, "message": "hi", "lang": "x" * 21}, headers=me.headers)
    assert reply.status_code == 422  # only short names are accepted


def test_without_a_choice_nothing_is_added(client, seen):
    chat_with(client)
    assert "chose a reply language" not in seen.seen[0][0]


def test_config_shows_the_contact_address_only_when_set(make_app, tmp_path):
    assert TestClient(make_app()).get("/config").json()["contact"] == ""
    web = TestClient(webapp.create_app(FakeChat(), tmp_path / "c.db", "invite1", contact="help@example.com",
                                       embeddings=FakeEmbeddings()))
    assert web.get("/config").json()["contact"] == "help@example.com"


def test_every_language_in_the_settings_list_is_known_to_the_server():
    import re
    page = open("static/index.html", encoding="utf-8").read()
    values = re.findall(r'<option value="([a-z]+)"', page[page.index('id="langpick"'):page.index('id="fxpick"')])
    assert len(values) > 40 and values[0] == "auto"
    from webapp import LANGS
    assert [v for v in values if v != "auto" and v not in LANGS] == []


@pytest.mark.parametrize("lang,sentence", [("spanish", "Reply in Spanish."), ("japanese", "Reply in Japanese."),
                                            ("swahili", "Reply in Swahili."), ("chinesetrad", "Reply in Chinese (Traditional).")])
def test_world_languages_reach_the_model(client, seen, lang, sentence):
    chat_with(client, lang=lang)
    assert sentence in seen.seen[0][0]
