"""PDF and PowerPoint files that DevMate makes for a user (from a chat, a WhatsApp export, any topic).

The AI only fills in titles and text. The layout is fixed here, so a file can never contain
anything but text: no links that run, no macros, no pictures from the web.
The files are kept for the owner only, so they can be downloaded again, and are deleted after 30 days.
"""
import base64
import io
import re
import secrets
import time

from langchain_core.tools import tool
from pydantic import BaseModel, Field
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from pdfexport import clean, new_pdf

MAX_FILES = 20
MAX_TOTAL_BYTES = 30_000_000
KEEP_DAYS = 30
MAX_SLIDES, MAX_BULLETS, MAX_SECTIONS, MAX_POINTS = 20, 7, 30, 15
TABLES = (
    "CREATE TABLE IF NOT EXISTS dm_made (user_id TEXT NOT NULL, file_id TEXT NOT NULL,"
    " name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER NOT NULL, data TEXT NOT NULL,"
    " created BIGINT NOT NULL, PRIMARY KEY (user_id, file_id))",
)
KINDS = {"pdf": "application/pdf",
         "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
PURPLE, DARK, LIGHT = RGBColor(0x4B, 0x2E, 0xA8), RGBColor(0x1B, 0x14, 0x3A), RGBColor(0xF4, 0xF1, 0xFF)
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def now():
    """Milliseconds, so two files made in the same second still have an order."""
    return time.time_ns() // 1_000_000


def text_of(value, size):
    """Text only: control characters removed, cut to size."""
    value = CONTROL.sub("", str(value or "")).strip()
    return value if len(value) <= size else value[:size - 1].rstrip() + "…"


def file_name(title, kind):
    words = re.sub(r"[^\w\- ]", "", str(title), flags=re.UNICODE).strip()[:50].strip() or "DevMate"
    return f"{words}.{kind}"


def build_pdf(title, sections, intro=""):
    pdf = new_pdf(title, "Made by DevMate")
    pdf.set_font("Sans", "B", size=22)
    pdf.set_text_color(40, 30, 130)
    pdf.multi_cell(0, 11, clean(text_of(title, 120)), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(120)
    pdf.set_font("Sans", size=9)
    pdf.cell(0, 6, time.strftime("%d %B %Y", time.gmtime()), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(0)
    if intro.strip():
        pdf.ln(3)
        pdf.set_font("Sans", size=11)
        pdf.multi_cell(0, 6, clean(text_of(intro, 1500)), new_x="LMARGIN", new_y="NEXT")
    for section in sections[:MAX_SECTIONS]:
        pdf.ln(5)
        pdf.set_font("Sans", "B", size=14)
        pdf.set_text_color(40, 30, 130)
        pdf.multi_cell(0, 7, clean(text_of(section.get("heading"), 120)), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)
        pdf.set_font("Sans", size=11)
        for point in section.get("points", [])[:MAX_POINTS]:
            pdf.set_x(pdf.l_margin + 4)
            pdf.multi_cell(0, 6, "•  " + clean(text_of(point, 700)), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def bullets_into(frame, items, size):
    frame.word_wrap = True
    for n, item in enumerate(items):
        p = frame.paragraphs[0] if n == 0 else frame.add_paragraph()
        p.text = item
        p.font.size = Pt(size)
        p.font.color.rgb = DARK
        p.space_after = Pt(10)
        properties = p._p.get_or_add_pPr()  # a real bullet with the wrapped lines lined up under the text
        properties.set("marL", "342900")
        properties.set("indent", "-342900")
        bullet = properties.makeelement("{http://schemas.openxmlformats.org/drawingml/2006/main}buChar", {"char": "•"})
        properties.append(bullet)


def build_pptx(title, slides, subtitle=""):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]

    def background(slide, colour):
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = colour

    def words(slide, left, top, width, height, text, size, colour, bold=False):
        box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
        box.text_frame.word_wrap = True
        p = box.text_frame.paragraphs[0]
        p.text, p.font.size, p.font.bold, p.font.color.rgb = text, Pt(size), bold, colour
        return box

    first = deck.slides.add_slide(blank)
    background(first, PURPLE)
    words(first, 0.9, 2.3, 11.5, 2.0, text_of(title, 100), 44, RGBColor(255, 255, 255), True)
    if subtitle.strip():
        words(first, 0.9, 4.6, 11.5, 1.2, text_of(subtitle, 160), 22, RGBColor(0xDD, 0xD6, 0xFF))
    words(first, 0.9, 6.7, 6, 0.5, "Made by DevMate", 12, RGBColor(0xDD, 0xD6, 0xFF))
    for item in slides[:MAX_SLIDES]:
        slide = deck.slides.add_slide(blank)
        background(slide, RGBColor(255, 255, 255))
        bar = slide.shapes.add_shape(1, 0, 0, deck.slide_width, Inches(1.4))
        bar.fill.solid()
        bar.fill.fore_color.rgb = PURPLE
        bar.line.fill.background()
        words(slide, 0.7, 0.3, 12, 0.9, text_of(item.get("title"), 80), 32, RGBColor(255, 255, 255), True)
        items = [text_of(b, 220) for b in item.get("bullets", [])[:MAX_BULLETS] if str(b).strip()]
        total = sum(len(b) for b in items)
        size = 26 if total < 260 and len(items) <= 5 else 22 if total < 480 else 18
        box = slide.shapes.add_textbox(Inches(0.9), Inches(1.9), Inches(11.5), Inches(5.0))
        bullets_into(box.text_frame, items or [" "], size)
        notes = text_of(item.get("notes"), 1500)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    out = io.BytesIO()
    deck.save(out)
    return out.getvalue()


class Section(BaseModel):
    heading: str = Field(description="Section heading")
    points: list[str] = Field(default_factory=list, description="Short lines of text for this section")


class Slide(BaseModel):
    title: str = Field(description="Slide title")
    bullets: list[str] = Field(default_factory=list, description="3 to 6 short bullet points")
    notes: str = Field(default="", description="What the speaker says on this slide")


def plain(items):
    """The model's list as plain dictionaries (the tool may hand over models or dictionaries)."""
    return [i if isinstance(i, dict) else i.model_dump() for i in items if isinstance(i, (dict, BaseModel))]


class MadeFiles:
    def __init__(self, accounts):
        self.db = accounts
        for table in TABLES:
            accounts.run(table)

    def add(self, user_id, name, kind, data):
        self.db.run("DELETE FROM dm_made WHERE user_id = ? AND created < ?", user_id,
                    now() - KEEP_DAYS * 86400 * 1000)
        rows = self.db.run("SELECT file_id, size FROM dm_made WHERE user_id = ? ORDER BY created", user_id)
        # make room: the oldest go first
        while rows and (len(rows) >= MAX_FILES or sum(s for _, s in rows) + len(data) > MAX_TOTAL_BYTES):
            self.delete(user_id, rows.pop(0)[0])
        file_id = secrets.token_hex(8)
        self.db.run("INSERT INTO dm_made (user_id, file_id, name, kind, size, data, created)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)", user_id, file_id, name, kind, len(data),
                    base64.b64encode(data).decode(), now())
        return {"id": file_id, "name": name, "kind": kind, "size": len(data)}

    def list(self, user_id):
        rows = self.db.run("SELECT file_id, name, kind, size FROM dm_made WHERE user_id = ?"
                           " ORDER BY created DESC", user_id)
        return [{"id": i, "name": n, "kind": k, "size": s} for i, n, k, s in rows]

    def get(self, user_id, file_id):
        rows = self.db.run("SELECT name, kind, data FROM dm_made WHERE user_id = ? AND file_id = ?",
                           user_id, file_id)
        return (rows[0][0], rows[0][1], base64.b64decode(rows[0][2])) if rows else None

    def delete(self, user_id, file_id):
        self.db.run("DELETE FROM dm_made WHERE user_id = ? AND file_id = ?", user_id, file_id)

    def delete_all(self, user_id):
        self.db.run("DELETE FROM dm_made WHERE user_id = ?", user_id)


def maker_tools(made, user_id):
    """Tools tied to one user: the files they make are saved for that user only."""
    def done(name, kind, data):
        saved = made.add(user_id, name, kind, data)
        return f"Made {name}. The user can download it under your answer.", {"file": saved}

    @tool(response_format="content_and_artifact")
    def make_pdf(title: str, sections: list[Section], intro: str = ""):
        """Make a PDF file for the user. sections is a list of sections, each with a heading and points
        (at most 30 sections of 15 points). intro is an optional short paragraph. Use only facts you
        have read (a chat, a file, a search) or well-known facts; never invent quotes, numbers or names."""
        try:
            sections = plain(sections)
            return done(file_name(title, "pdf"), "pdf", build_pdf(title, sections, intro))
        except Exception as error:
            return f"Could not make the PDF: {type(error).__name__}", None

    @tool(response_format="content_and_artifact")
    def make_slides(title: str, slides: list[Slide], subtitle: str = ""):
        """Make a PowerPoint (.pptx) for the user. slides is a list of slides, each with a title,
        bullets and notes (5 to 12 slides, 3 to 6 short bullets each;
        notes are what the speaker says). A title slide is added for you. Use only facts you have read
        (a chat, a file, a search) or well-known facts; never invent quotes, numbers or names."""
        try:
            slides = plain(slides)
            return done(file_name(title, "pptx"), "pptx", build_pptx(title, slides, subtitle))
        except Exception as error:
            return f"Could not make the slides: {type(error).__name__}", None
    return [make_pdf, make_slides]
