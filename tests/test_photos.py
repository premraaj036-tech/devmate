"""Photos added to a message: checked on the server, passed to the model, shown as a count in history."""
import base64
import io
import json
import uuid

import pytest
from PIL import Image

from conftest import FakeChat, Person


def picture(kind="PNG", size=(40, 30)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "red").save(buffer, kind)
    return base64.b64encode(buffer.getvalue()).decode()


def send(person, photos, message="what is this?", session=None):
    return person.client.post("/chat", json={"session": session or person.session, "message": message,
                                             "photos": photos}, headers=person.headers)


@pytest.fixture
def model():
    FakeChat.photos = []
    return FakeChat()


@pytest.fixture
def me(make_app, model):
    from fastapi.testclient import TestClient
    return Person(TestClient(make_app(model)))


def test_the_model_gets_the_photos_with_the_right_types(me, model):
    reply = send(me, [picture("PNG"), picture("JPEG"), picture("WEBP")])
    assert reply.status_code == 200 and json.loads(reply.text.splitlines()[-1])["type"] == "done"
    assert model.photos[0] == ["image/png", "image/jpeg", "image/webp"]


def test_a_message_without_photos_is_unchanged(me, model):
    me.chat("hello")
    assert model.photos[0] == []


def test_the_type_comes_from_the_bytes_not_from_the_browser(me, model):
    # a JPEG is a JPEG, whatever the page called it
    send(me, [picture("JPEG")])
    assert model.photos[0] == ["image/jpeg"]


def test_history_gives_the_photos_back_to_their_owner_only(make_app, model):
    from fastapi.testclient import TestClient
    client = TestClient(make_app(model))
    ann, ben = Person(client), Person(client)
    send(ann, [picture("PNG"), picture("JPEG")], message="two")
    mine = ann.post("/history", session=ann.session).json()
    assert [p.split(",")[0] for p in mine[0]["pictures"]] == ["data:image/png;base64", "data:image/jpeg;base64"]
    assert base64.b64decode(mine[0]["pictures"][0].split(",")[1]).startswith(b"\x89PNG")
    assert "pictures" not in mine[1]                       # the answer has none
    assert ben.post("/history", session=ann.session).json() == []
    assert "data:image" not in json.dumps(ann.post("/account/export", format="json").json())


def test_history_shows_how_many_photos_were_sent(me):
    send(me, [picture(), picture()], message="two pictures")
    history = me.post("/history", session=me.session).json()
    assert history[0]["text"] == "two pictures" and history[0]["photos"] == 2
    assert history[1]["photos"] == 0


@pytest.mark.parametrize("bad", [
    base64.b64encode(b"just some text").decode(),               # not a picture
    base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>").decode(),
    base64.b64encode(b"GIF89a" + b"0" * 50).decode(),            # gif is not accepted by the server
    base64.b64encode(b"RIFF\x00\x00\x00\x00WAVEfmt ").decode(),  # RIFF but a sound file
    "not base64 at all!!",
    "",
])
def test_things_that_are_not_photos_are_refused(me, model, bad):
    reply = send(me, [bad])
    assert reply.status_code == 400
    assert model.photos == []  # nothing reached the model


def test_too_many_and_too_large_photos_are_refused(me, model):
    assert send(me, [picture()] * 4).status_code == 422
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 2_600_000).decode()
    assert send(me, [big]).status_code == 400
    assert send(me, ["A" * 4_000_000]).status_code == 400
    assert model.photos == []


def test_a_huge_request_is_refused_before_it_is_read(me):
    reply = me.client.post("/chat", content=b"x" * 13_000_000, headers={**me.headers, "Content-Type": "application/json"})
    assert reply.status_code == 413


def test_photos_stay_in_their_own_chat(make_app, model):
    from fastapi.testclient import TestClient
    client = TestClient(make_app(model))
    ann, ben = Person(client), Person(client)
    send(ann, [picture()], message="private picture")
    assert ben.post("/history", session=ann.session).json() == []  # another user, same chat id: nothing
    assert [m["photos"] for m in ann.post("/history", session=ann.session).json()][0] == 1


def test_my_data_download_mentions_photos_without_the_pictures(me):
    send(me, [picture()], message="look at this")
    data = me.post("/account/export", format="json").json()
    text = json.dumps(data)
    assert "[1 photo] look at this" in text and picture() not in text and "base64" not in text
