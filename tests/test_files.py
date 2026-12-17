import base64
import io
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient

import userdocs
import webapp
from conftest import FakeEmbeddings, FakeOCR, Person, make_pdf

openpyxl = pytest.importorskip("openpyxl")
docx = pytest.importorskip("docx")
PIL = pytest.importorskip("PIL")


@pytest.fixture
def ocr():
    return FakeOCR()


@pytest.fixture
def docs(tmp_path, ocr):
    return userdocs.UserDocs(webapp.Accounts(tmp_path / "docs.db"), FakeEmbeddings, ocr)


def search(docs, user, question):
    return userdocs.search_tool(docs, user).invoke({"query": question})


def refused(docs, name, data, message, user=None):
    with pytest.raises(userdocs.BadFile) as error:
        docs.add(user or "t" + uuid.uuid4().hex[:6], name, data)
    assert message in str(error.value)


def test_pdf_search_cites_file_and_page(docs):
    docs.add("u1", "notes.pdf", make_pdf(["Tuples are immutable sequences.", "Dictionaries map keys to values."]))
    first = search(docs, "u1", "what are tuples").split("\n\n")[0]
    assert first.startswith("[notes.pdf, page 1]")


def test_excel(docs):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Sales"
    sheet.append(["Region", "Total"])
    sheet.append(["North", 1200])
    book.create_sheet("Costs").append(["Rent", 500])
    buffer = io.BytesIO()
    book.save(buffer)
    assert docs.add("u1", "report.xlsx", buffer.getvalue())["pages"] == 2
    found = search(docs, "u1", "North 1200")
    assert "Sheet: Sales" in found and "North | 1200" in found and "[report.xlsx, page 1]" in found


def test_word_paragraphs_and_tables(docs):
    document = docx.Document()
    document.add_paragraph("The warranty lasts two years.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Part", "Gasket"
    buffer = io.BytesIO()
    document.save(buffer)
    docs.add("u1", "policy.docx", buffer.getvalue())
    assert "warranty lasts two years" in search(docs, "u1", "warranty years")
    assert "Part | Gasket" in search(docs, "u1", "Gasket Part")


def test_text_formats(docs):
    docs.add("u1", "people.csv", b"name,age\nAsha,31\nRavi,27\n")
    docs.add("u1", "hindi.txt", "Hindi text: नमस्ते दुनिया, mausam accha hai".encode())
    docs.add("u1", "old.txt", "caf\xe9 price 5".encode("cp1252"))
    docs.add("u1", "wide.txt", "utf16 hello world".encode("utf-16"))
    assert "Asha | 31" in search(docs, "u1", "Asha 31")
    assert "नमस्ते" in search(docs, "u1", "mausam accha")
    assert "café" in search(docs, "u1", "price")
    assert "utf16 hello" in search(docs, "u1", "utf16 hello")


def test_scanned_pdf_goes_through_gemini_in_batches(docs, ocr):
    result = docs.add("u1", "scan.pdf", make_pdf([""] * 7))
    assert len(ocr.sent) == 2 and ocr.sent[0] == ["text", "file"]
    assert result["pages"] == 7 and result["note"] == ""
    assert "scan.pdf" in search(docs, "u1", "scanned words")


def test_only_blank_pages_are_sent_to_gemini(docs, ocr):
    result = docs.add("u1", "mixed.pdf", make_pdf(["Typed page one text here", ""]))
    assert len(ocr.sent) == 1 and result["pages"] == 2


def test_scan_cap_tells_the_user(docs, ocr):
    result = docs.add("u1", "big.pdf", make_pdf([""] * 45))
    assert len(ocr.sent) == 6 and "15 scanned pages were skipped" in result["note"]


def test_pictures_are_read_by_gemini(docs, ocr):
    image = PIL.Image.new("RGB", (200, 80), "white")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    docs.add("u1", "receipt.png", buffer.getvalue())
    assert ocr.sent == [["text", "image"]] and "450 rupees" in search(docs, "u1", "total")
    refused(docs, "fake.txt", buffer.getvalue(), "not supported")  # a picture renamed to .txt


def test_clear_messages_when_things_go_wrong(docs, ocr):
    ocr.fail = True
    refused(docs, "s.pdf", make_pdf([""]), "try again in a minute")
    ocr.fail = False
    refused(docs, "a.exe", b"MZ\x90\x00junk", "not supported")
    refused(docs, "a.txt", b"\x00\x01\x02binary", "not supported")
    refused(docs, "a.txt", b"", "empty")
    refused(docs, "a.txt", b"a" * 15_000_001, "too big")
    refused(docs, "a.xlsx", b"PK\x03\x04notazip", "could not be read")
    refused(docs, "a.txt", b"   \n  ", "No text found")
    refused(docs, "a.txt", ("word " * 300000).encode(), "too much text")
    refused(docs, "a.txt", ("lorem ipsum dolor sit amet " * 37000).encode(), "too much text")
    refused(docs, "a.pdf", b"%PDF-1.4 garbage", "could not be read")
    refused(docs, "long.pdf", make_pdf(["p"] * 201), "too many pages")


def test_zip_bomb_is_refused_before_opening(docs):
    bomb = io.BytesIO()
    archive = zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED)
    archive.writestr("big.xml", b"0" * 120_000_000)
    archive.close()
    refused(docs, "a.xlsx", bomb.getvalue(), "too large once opened")


def test_encrypted_pdf(docs):
    from pypdf import PdfWriter
    writer, buffer = PdfWriter(), io.BytesIO()
    writer.add_blank_page(100, 100)
    writer.encrypt("pw")
    writer.write(buffer)
    refused(docs, "enc.pdf", buffer.getvalue(), "password")


def test_files_are_private_and_limited(docs):
    docs.add("a", "mine.txt", b"north region 1200")
    assert "not uploaded" in search(docs, "b", "north region")
    docs.delete("b", docs.list("a")[0]["id"])  # someone else's delete does nothing
    assert len(docs.list("a")) == 1
    for i in range(19):
        docs.add("a", f"f{i}.txt", f"file {i}".encode())
    refused(docs, "z.txt", b"z", "20 files", user="a")
    docs.add("b", "other.txt", b"fine")  # the limit is per user
    docs.delete("a", docs.list("a")[0]["id"])
    assert len(docs.list("a")) == 19
    assert not docs.db.run("SELECT 1 FROM dm_pieces WHERE user_id = ? AND body = ?", "zzz", "x")


def test_upload_endpoint(client, person):
    p = person()
    assert client.post("/upload", files={"file": ("a.pdf", make_pdf(["x"]), "application/pdf")}).status_code == 401
    reply = p.client.post("/upload", files={"file": ("../../etc/a.csv", b"x,y\n1,2\n", "text/csv")}, headers=p.headers)
    assert reply.status_code == 200 and reply.json()["name"] == "a.csv"
    bad = p.client.post("/upload", files={"file": ("a.exe", b"MZxx", "x/y")}, headers=p.headers)
    assert bad.status_code == 400 and "not supported" in bad.json()["detail"]
    assert [d["name"] for d in p.post("/docs").json()] == ["a.csv"]
    assert person().post("/docs").json() == []
    assert p.post("/docs/delete", id="x' OR 1=1").status_code == 422


def test_upload_rate_limit(client, person):
    p = person()
    codes = [p.client.post("/upload", files={"file": ("a.txt", b"nope", "text/plain")}, headers=p.headers).status_code
             for _ in range(26)]
    assert codes[-1] == 429 and 429 not in codes[:25]


def test_powerpoint_text_tables_and_notes_are_searchable(docs):
    from pptx import Presentation
    from pptx.util import Inches
    deck = Presentation()
    one = deck.slides.add_slide(deck.slide_layouts[5])
    one.shapes.title.text = "Quarterly revenue"
    table = one.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text, table.cell(1, 0).text, table.cell(1, 1).text = "North", "1200", "South", "800"
    two = deck.slides.add_slide(deck.slide_layouts[5])
    two.shapes.title.text = "Hiring plan"
    two.notes_slide.notes_text_frame.text = "Mention the zebra project"
    buffer = io.BytesIO()
    deck.save(buffer)
    added = docs.add("u1", "plan.pptx", buffer.getvalue())
    assert added["pages"] == 2
    name, text, _ = docs.read_whole("u1", "plan")
    assert "Quarterly revenue" in text and "North | 1200" in text and "Speaker notes: Mention the zebra" in text
    assert "page 2" in search(docs, "u1", "zebra project hiring")
    refused(docs, "old.ppt", b"\xd0\xcf\x11\xe0" + b"0" * 50, "save them as .docx or .pptx")
