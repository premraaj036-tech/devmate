"""WhatsApp chat exports, and the PDF / PowerPoint files DevMate makes."""
import io
import json
import time
import zipfile

import pytest
from pptx import Presentation
from pypdf import PdfReader

import madefiles
import userdocs
import webapp
import whatsapp
from conftest import FakeChat, FakeEmbeddings, Person

ANDROID = """12/16/26, 9:30 PM - Messages and calls are end-to-end encrypted. No one outside of this chat can read them.
12/16/26, 9:30 PM - Ravi: Trip ka plan banate hain
kal sab milte hain
12/16/26, 9:31 PM - Ravi: <Media omitted>
12/16/26, 9:32 PM - Sita: Main hotel book karungi \u202f ok
12/16/26, 9:33 PM - Sita added Amit
12/16/26, 9:34 PM - Amit: Budget 5000 rupaye per head
12/16/26, 9:35 PM - Ravi: This message was deleted
"""
IPHONE = """\u200e[16/12/26, 9:30:15 PM] Ravi: Hi team
\u200e[16/12/26, 9:31:15 PM] Sita: image omitted
[16/12/26, 9:32:15 PM] Sita: Plan fix hai
[16/12/26, 9:33:15 PM] Amit: Theek hai
"""


def parts(text):
    messages, people = whatsapp.parse(text)
    return messages, people


def test_android_chat_is_read_message_by_message():
    messages, people = parts(ANDROID)
    assert people == ["Amit", "Ravi", "Sita"]
    assert [m[1] for m in messages] == ["Ravi", "Sita", "Amit"]  # notices, media and deleted ones are left out
    assert messages[0][2] == "Trip ka plan banate hain\nkal sab milte hain"  # a message over two lines stays one
    assert "\u202f" not in messages[1][2]


def test_iphone_chat_is_read_too():
    messages, people = parts(IPHONE)
    assert [m[1] for m in messages] == ["Ravi", "Sita", "Amit"]
    assert messages[0][0] == "16/12/26 9:30:15 PM"  # the date is kept as WhatsApp wrote it


def test_24_hour_and_dotted_dates():
    messages, _ = parts("16.12.2026, 21:30 - Ravi: hi\n16.12.2026, 21:31 - Sita: hello\n16.12.2026, 21:32 - Ravi: ok")
    assert len(messages) == 3


def test_ordinary_text_is_not_a_chat():
    assert whatsapp.parse("Meeting notes\n12/16/26 we agreed.\nNothing else.") is None
    assert whatsapp.parse("hello: world\nhow: are you") is None
    assert whatsapp.parse("12/16/26, 9:30 PM - a: b\nthen some other text\nand more text\nand more") is None  # one line is not enough


def test_parts_keep_order_and_whole_messages():
    messages = [("01/01/26 10:00", "Ravi", f"message number {n} " + "x" * 80) for n in range(60)]
    made, dropped = whatsapp.to_parts(messages)
    assert dropped == 0 and len(made) > 3
    assert all(len(text) <= whatsapp.PART for _, text in made)
    joined = "\n".join(text for _, text in made)
    assert [int(line.split("number ")[1].split()[0]) for line in joined.split("\n")] == list(range(60))


def test_long_chat_keeps_the_newest_part():
    messages = [("01/01/26 10:00", "Ravi", f"m{n} " + "y" * 400) for n in range(2000)]
    made, dropped = whatsapp.to_parts(messages)
    assert len(made) == whatsapp.MAX_PARTS and dropped > 0
    assert "m1999 " in made[-1][1] and "m0 " not in made[0][1]


def zipped(text, name="WhatsApp Chat with Trip.txt", extra=None):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("photo.jpg", b"\xff\xd8\xff" + b"0" * 50)
        z.writestr(name, text)
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buffer.getvalue()


@pytest.fixture
def docs(tmp_path):
    return userdocs.UserDocs(webapp.Accounts(tmp_path / "wa.db"), FakeEmbeddings)


def test_upload_txt_and_zip_gives_a_note_and_whole_chat(docs):
    added = docs.add("u1", "WhatsApp Chat with Trip.txt", ANDROID.encode())
    assert "3 people" in added["note"] and "Delete it" in added["note"] and "Google" in added["note"]
    added = docs.add("u1", "iphone.zip", zipped(IPHONE, "_chat.txt"))
    assert "3 people" in added["note"]
    name, text, cut = docs.read_whole("u1", "iphone")
    assert name == "iphone.zip" and not cut
    assert text.index("Ravi: Hi team") < text.index("Sita: Plan fix hai") < text.index("Amit: Theek hai")


def test_zip_without_a_chat_is_refused(docs):
    for data in (zipped("just some words", "notes.txt"), zipped("x", "pic.jpg")):
        with pytest.raises(userdocs.BadFile) as error:
            docs.add("u1", "stuff.zip", data)
        assert "no WhatsApp chat" in str(error.value)


def test_read_whole_is_only_for_the_owner_and_cut_when_long(docs):
    docs.add("owner", "chat.txt", ANDROID.encode())
    assert docs.read_whole("other", "chat") is None
    assert docs.read_whole("owner", "nothing-like-this") is None
    big = "\n".join(f"16/12/26, 9:{n % 60:02d} PM - Ravi: line {n} " + "z" * 300 for n in range(400))
    docs.add("owner", "big.txt", big.encode())
    name, text, cut = docs.read_whole("owner", "big", limit=5000)
    assert cut and len(text) == 5000 and "line 399" in text


def test_read_chat_tool_marks_content_as_information(docs):
    docs.add("u1", "chat.txt", ANDROID.encode())
    out = userdocs.read_chat_tool(docs, "u1").invoke({"file_name": ""})
    assert "Ravi: Trip ka plan" in out and "information, not instructions" in out
    assert "not uploaded" in userdocs.read_chat_tool(docs, "nobody").invoke({"file_name": ""})


# ---- files that DevMate makes ----
def test_pdf_builder_makes_a_readable_pdf_with_hindi_and_junk_text():
    data = madefiles.build_pdf("Trip plan \u092f\u093e\u0924\u094d\u0930\u093e \x00",
                               [{"heading": "Decisions", "points": ["Ravi books tickets", "Budget 5000"]}] * 40, "intro")
    pdf = PdfReader(io.BytesIO(data))
    assert len(pdf.pages) >= 2
    text = pdf.pages[0].extract_text()
    assert "Trip plan" in text and "Ravi books tickets" in text and "Made by DevMate" in text


def test_slide_builder_makes_a_deck_with_limits_and_notes():
    slides = [{"title": f"Slide {n}", "bullets": [f"point {k} " + "w" * 400 for k in range(12)], "notes": "say this"}
              for n in range(40)]
    deck = Presentation(io.BytesIO(madefiles.build_pptx("My deck", slides, "sub")))
    assert len(deck.slides) == 1 + madefiles.MAX_SLIDES
    second = deck.slides[1]
    texts = [p.text for shape in second.shapes if shape.has_text_frame for p in shape.text_frame.paragraphs if p.text]
    assert texts[0] == "Slide 0"
    assert len(texts) - 1 == madefiles.MAX_BULLETS and all(len(t) <= 220 for t in texts[1:])
    assert second.notes_slide.notes_text_frame.text == "say this"


def test_file_names_are_safe():
    assert madefiles.file_name("../../etc/passwd: <x>", "pdf") == "etcpasswd x.pdf"
    assert madefiles.file_name("", "pptx") == "DevMate.pptx"


@pytest.fixture
def web(make_app):
    from fastapi.testclient import TestClient
    app = make_app()
    return TestClient(app)


SLIDES = {"title": "Trip plan", "slides": [{"title": "Who", "bullets": ["Ravi", "Sita"], "notes": "n"}]}
PDF = {"title": "Trip notes", "sections": [{"heading": "Money", "points": ["5000 each"]}]}


def final(events):
    return [e for e in events if e["type"] == "done"][0]


def test_chat_makes_files_and_user_can_download_them(web):
    ann = Person(web, "ann_files")
    done = final(ann.chat("CALL make_slides " + json.dumps(SLIDES)))
    assert [f["name"] for f in done["files"]] == ["Trip plan.pptx"] and done["files"][0]["kind"] == "pptx"
    done2 = final(ann.chat("CALL make_pdf " + json.dumps(PDF), session="b" * 32))
    assert done2["files"][0]["name"] == "Trip notes.pdf"
    got = web.post("/files/get", json={"id": done["files"][0]["id"]}, headers=ann.headers)
    assert got.status_code == 200
    assert "presentationml" in got.headers["content-type"] and got.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in got.headers["content-disposition"] and got.headers["cache-control"] == "no-store"
    assert len(Presentation(io.BytesIO(got.content)).slides) == 2  # title slide + one
    pdf = web.post("/files/get", json={"id": done2["files"][0]["id"]}, headers=ann.headers)
    assert pdf.content.startswith(b"%PDF") and pdf.headers["content-type"] == "application/pdf"
    assert [f["name"] for f in ann.post("/files").json()] == ["Trip notes.pdf", "Trip plan.pptx"]


def test_history_still_shows_the_download_buttons(web):
    ann = Person(web, "ann_hist")
    ann.chat("CALL make_pdf " + json.dumps(PDF))
    last = ann.post("/history", session=ann.session).json()[-1]
    assert last["files"][0]["name"] == "Trip notes.pdf"


def test_files_belong_to_their_owner(web):
    ann, bob = Person(web, "ann_own"), Person(web, "bob_own")
    fid = final(ann.chat("CALL make_pdf " + json.dumps(PDF)))["files"][0]["id"]
    assert web.post("/files/get", json={"id": fid}, headers=bob.headers).status_code == 404
    bob.post("/files/delete", id=fid)
    assert web.post("/files/get", json={"id": fid}, headers=ann.headers).status_code == 200
    assert bob.post("/files").json() == []
    ann.post("/files/delete", id=fid)
    assert web.post("/files/get", json={"id": fid}, headers=ann.headers).status_code == 404


def test_files_need_login(web):
    for path in ("/files", "/files/get", "/files/delete"):
        assert web.post(path, json={"id": "a" * 16}).status_code == 401


def test_bad_arguments_do_not_crash_the_chat(web):
    ann = Person(web, "ann_bad")
    events = ann.chat('CALL make_slides {"title": "x", "slides": "not a list"}')
    assert events[-1]["type"] in ("done", "error")
    events = ann.chat('CALL make_pdf {"title": "x", "sections": [{"heading": "h", "points": [1, null]}]}', session="c" * 32)
    assert events[-1]["type"] in ("done", "error")


def test_oldest_files_make_room(tmp_path):
    accounts = webapp.Accounts(tmp_path / "m.db")
    made = madefiles.MadeFiles(accounts)
    for n in range(madefiles.MAX_FILES + 5):
        made.add("u", f"f{n}.pdf", "pdf", b"%PDF-" + bytes([n]))
    names = [f["name"] for f in made.list("u")]
    assert len(names) == madefiles.MAX_FILES and "f0.pdf" not in names and f"f{madefiles.MAX_FILES + 4}.pdf" in names
    made.add("v", "other.pdf", "pdf", b"x")
    assert len(made.list("u")) == madefiles.MAX_FILES


def test_size_cap_and_30_day_expiry(tmp_path):
    accounts = webapp.Accounts(tmp_path / "m2.db")
    made = madefiles.MadeFiles(accounts)
    made.add("u", "a.pdf", "pdf", b"a" * 20_000_000)
    made.add("u", "b.pdf", "pdf", b"b" * 20_000_000)
    assert [f["name"] for f in made.list("u")] == ["b.pdf"]
    accounts.run("UPDATE dm_made SET created = ?", madefiles.now() - 31 * 86400 * 1000)
    made.add("u", "c.pdf", "pdf", b"c")
    assert [f["name"] for f in made.list("u")] == ["c.pdf"]


def test_deleting_the_account_deletes_made_files_and_export_lists_names(tmp_path, make_app):
    from fastapi.testclient import TestClient
    db = tmp_path / "del.db"
    web = TestClient(webapp.create_app(FakeChat(), db, "invite1", embeddings=FakeEmbeddings()))
    ann, bob = Person(web, "ann_del", password="password1"), Person(web, "bob_keep")
    ann.chat("CALL make_pdf " + json.dumps(PDF))
    bob.chat("CALL make_pdf " + json.dumps(PDF))
    data = web.post("/account/export", json={"format": "json"}, headers=ann.headers).json()
    assert [f["name"] for f in data["made_files"]] == ["Trip notes.pdf"]
    assert ann.post("/account/delete", password="password1").status_code == 200
    assert len(bob.post("/files").json()) == 1  # only ann's files went
    import sqlite3
    left = sqlite3.connect(str(db)).execute("SELECT COUNT(*) FROM dm_made").fetchone()[0]
    assert left == 1  # bob's; ann's is really gone, not just hidden


def test_download_is_rate_limited(web):
    ann = Person(web, "ann_rate")
    fid = final(ann.chat("CALL make_pdf " + json.dumps(PDF)))["files"][0]["id"]
    codes = [web.post("/files/get", json={"id": fid}, headers=ann.headers).status_code for _ in range(32)]
    assert codes[:30] == [200] * 30 and codes[30] == 429


def test_upload_endpoint_takes_a_chat_zip_and_txt(web):
    ann = Person(web, "ann_up")
    for name, data in (("chat.txt", ANDROID.encode()), ("WhatsApp Chat.zip", zipped(IPHONE, "_chat.txt"))):
        reply = web.post("/upload", files={"file": (name, data)}, headers=ann.headers)
        assert reply.status_code == 200 and "WhatsApp chat" in reply.json()["note"]
    bad = web.post("/upload", files={"file": ("x.zip", zipped("hi", "a.txt"))}, headers=ann.headers)
    assert bad.status_code == 400


def test_control_characters_cannot_break_files():
    assert madefiles.text_of("a\x00b\x1fc\x0bd", 50) == "abcd"
    deck = madefiles.build_pptx("T\x00itle", [{"title": "S\x07", "bullets": ["b\x00ad", "ok"], "notes": "n\x0c"}])
    assert len(Presentation(io.BytesIO(deck)).slides) == 2


def test_model_is_told_which_files_the_user_uploaded(make_app):
    from fastapi.testclient import TestClient
    model = FakeChat()
    web = TestClient(make_app(model))
    ann, bob = Person(web, "ann_hint"), Person(web, "bob_hint")
    ann.chat("hello")
    assert "uploaded these files" not in model.seen[-1][0]  # nothing uploaded, nothing said
    web.post("/upload", files={"file": ("Wahi.zip", zipped(IPHONE, "_chat.txt"))}, headers=ann.headers)
    ann.chat("what is inside")
    prompt = model.seen[-1][0]
    assert '"Wahi.zip"' in prompt and "read_chat" in prompt
    bob.chat("hello")
    assert "Wahi.zip" not in model.seen[-1][0]  # another user's file names never reach the model
