"""Writes a user's own data as a PDF they can read (Account > Download my data).

Fonts are bundled in fonts/ so it works on any server. Letters that none of the fonts has
(for example emoji) are shown as ?. Hindi in Devanagari script is shaped correctly.
"""
import time
from pathlib import Path

from fontTools.ttLib import TTFont
from fpdf import FPDF

FONTS = Path(__file__).resolve().parent / "fonts"
FONT_FILES = (("Sans", "", "DejaVuSans.ttf"), ("Sans", "B", "DejaVuSans-Bold.ttf"),
              ("Deva", "", "NotoSansDevanagari-Regular.ttf"))
MAX_PAGES = 300  # a huge history would use too much memory; the JSON copy always has everything
KEEP = {"\n", "‌", "‍"}  # line break and the invisible joiners Hindi needs
_known = {}


def known_letters():
    if not _known:
        for name, file in (("Sans", "DejaVuSans.ttf"), ("Deva", "NotoSansDevanagari-Regular.ttf")):
            _known[name] = set(TTFont(FONTS / file).getBestCmap())
    return _known["Sans"] | _known["Deva"]


def clean(text):
    """Text the fonts can draw: tabs become spaces, unknown characters become ?."""
    letters = known_letters()
    out = []
    for ch in str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    "):
        out.append(ch if ch in KEEP or ord(ch) in letters else "?")
    return "".join(out)


class Pdf(FPDF):
    label = "DevMate data"

    def footer(self):
        self.set_y(-12)
        self.set_font("Sans", size=8)
        self.set_text_color(120)
        self.cell(0, 8, f"{self.label}   |   page {self.page_no()}", align="C")


def new_pdf(title, label="DevMate data"):
    """An empty A4 document with the bundled fonts, Hindi shaping and a footer, first page added."""
    pdf = Pdf(format="A4")
    pdf.label = clean(label)
    pdf.set_margins(16, 16, 16)
    pdf.set_auto_page_break(True, margin=16)
    for family, style, file in FONT_FILES:
        pdf.add_font(family, style, str(FONTS / file))
    pdf.set_fallback_fonts(["Deva"], exact_match=False)  # Hindi in bold headings uses the regular font
    try:
        pdf.set_text_shaping(True)  # joins Hindi letters correctly; needs the uharfbuzz package
    except Exception:
        pass  # without it the PDF still works, only Hindi joining looks plainer
    pdf.set_title(clean(title))
    pdf.add_page()
    return pdf


def short(text, size):
    text = str(text)
    return text if len(text) <= size else text[:size] + "..."


def build_pdf(data):
    """data: the dictionary the export endpoint builds (account, chats, files, feedback...)."""
    pdf = new_pdf("My DevMate data")

    def heading(text, size=14):
        pdf.ln(4)
        pdf.set_font("Sans", "B", size=size)
        pdf.set_text_color(40, 30, 130)
        pdf.multi_cell(0, size * 0.5, clean(text), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(0)

    def paragraph(text, size=10, bold=False):
        pdf.set_font("Sans", "B" if bold else "", size=size)
        pdf.multi_cell(0, size * 0.5, clean(text) or " ", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Sans", "B", size=22)
    pdf.cell(0, 12, "My DevMate data", new_x="LMARGIN", new_y="NEXT")
    paragraph(f"Created {time.strftime('%d %B %Y, %H:%M', time.gmtime())} UTC. Passwords are not included; "
              "they are stored only as scrambled hashes.", 9)

    account = data["account"]
    heading("Account")
    paragraph(f"Name: {account['name']}\nEmail: {account['email'] or '(none saved)'}\n"
              f"Login: {'username and password' if account['login'] == 'password' else 'Google'}")

    chats = data["chats"]
    heading(f"Chats ({len(chats)})")
    if not chats:
        paragraph("No chats.")
    cut = False
    for chat in chats:
        if pdf.page_no() >= MAX_PAGES:
            cut = True
            break
        heading(chat["title"] or "(untitled chat)", 12)
        for message in chat["messages"]:
            if pdf.page_no() >= MAX_PAGES:
                cut = True
                break
            pdf.ln(1)
            paragraph("You" if message["from"] == "you" else "DevMate", 9, bold=True)
            paragraph(message["text"])
    if cut:
        heading("The rest is not shown here")
        paragraph("This PDF stops after 300 pages. Choose the JSON copy to get everything.")

    files = data["files"]
    heading(f"Your files ({len(files)})")
    if not files:
        paragraph("No files.")
    for file in files:
        paragraph(f"{file['name']}  ({len(file['parts'])} parts of text kept)")
    if files:
        paragraph("The full text of your files is in the JSON copy.", 9)

    feedback = data["feedback"]
    heading(f"Ratings you gave ({len(feedback)})")
    if not feedback:
        paragraph("No ratings.")
    for rating in feedback:
        pdf.ln(1)
        paragraph(f"{rating['rating'].title()} answer, {rating['time']}", 9, bold=True)
        paragraph(f"Question: {short(rating['question'], 500)}\nAnswer: {short(rating['answer'], 500)}"
                  + (f"\nYour comment: {rating['comment']}" if rating["comment"] else ""))

    review = data.get("review")
    heading("Your review of DevMate")
    paragraph(f"{review['stars']} of 5 stars" + (f"\n{review['comment']}" if review["comment"] else "") if review
              else "No review.")

    days = data["messages_per_day"]
    heading("Messages sent per day")
    paragraph("\n".join(f"{day}: {used}" for day, used in days.items()) or "None yet.")
    return bytes(pdf.output())
