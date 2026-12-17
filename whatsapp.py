"""Reads a WhatsApp chat that the user exported themselves (WhatsApp > chat > More > Export chat).

Nothing here connects to WhatsApp. It only turns the exported text file (or the zip that an iPhone
makes) into numbered parts. Each part holds whole messages in the order they were sent, so the
chat can be read from start to end. Dates are kept exactly as WhatsApp wrote them, because
12/11 means different days in different countries.
"""
import io
import re
import zipfile

PART = 1000        # characters per part (the same size the search pieces use, so nothing is split)
MAX_PARTS = 900    # the most recent parts are kept when a chat is longer
MAX_LINE = 900
# Android: "12/16/26, 9:30 PM - Name: text"   iPhone: "[16/12/26, 9:30:15 PM] Name: text"
START = re.compile(
    r"^\[?(\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),?\s+(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s?[AaPp]\.?\s?[Mm]\.?)?)\]?\s*(?:[-\u2013]\s+)?(.*)$")
SKIP = re.compile(
    r"^(<media omitted>|<attachment:.*>|.*\b(image|video|audio|sticker|gif|document|contact card|voice call|video call) omitted"
    r"|this message was deleted|you deleted this message|null)$", re.I)
INVISIBLE = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\ufeff"), None)


def tidy(text):
    return text.translate(INVISIBLE).replace("\u202f", " ").replace("\u00a0", " ").replace("\r\n", "\n").replace("\r", "\n")


def parse(text):
    """Returns (messages, people) with messages = [(when, who, text)], or None if this is not a chat."""
    lines = tidy(text).split("\n")
    first = [l for l in lines if l.strip()][:15]
    hits = 0
    for l in first:
        m = START.match(l.strip())
        if m and ": " in m.group(3):
            hits += 1
    if hits < min(3, len(first)) or hits == 0:
        return None
    messages = []
    for line in lines:
        m = START.match(line.strip())
        if m:
            rest = m.group(3)
            if ": " in rest:  # "Name: text"; a line without it is a notice such as "X joined"
                who, body = rest.split(": ", 1)
                if len(who) <= 60:
                    messages.append([f"{m.group(1)} {m.group(2).strip()}", who.strip(), body])
                    continue
            messages.append(None)  # notice: ends the previous message
        elif messages and messages[-1] is not None and line.strip():
            messages[-1][2] += "\n" + line  # a message that goes over several lines
    kept = [tuple(m) for m in messages if m and m[2].strip() and not SKIP.match(m[2].strip())]
    if not kept:
        return None
    return kept, sorted({who for _, who, _ in kept})


def to_parts(messages):
    """[(part number, text)], whole messages only, newest MAX_PARTS parts kept. Also returns how many were dropped."""
    lines = []
    for when, who, body in messages:
        body = " / ".join(x.strip() for x in body.split("\n") if x.strip())
        line = f"{when} | {who}: {body}"
        lines.append(line if len(line) <= MAX_LINE else line[:MAX_LINE - 1] + "…")
    parts, current = [], ""
    for line in lines:
        if current and len(current) + len(line) + 1 > PART:
            parts.append(current)
            current = ""
        current += ("\n" if current else "") + line
    if current:
        parts.append(current)
    dropped = max(0, len(parts) - MAX_PARTS)
    parts = parts[dropped:]
    return [(n + 1, p) for n, p in enumerate(parts)], dropped


def chat_in_zip(data):
    """The text file inside an iPhone export zip (the pictures and voice notes in it are ignored)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [i for i in z.infolist() if i.filename.lower().endswith(".txt") and not i.is_dir()]
            names.sort(key=lambda i: ("chat" not in i.filename.lower(), i.file_size * -1))
            return z.read(names[0]) if names else None
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None


def summary(messages, people, dropped):
    note = (f"WhatsApp chat: {len(messages)} messages, {len(people)} people "
            f"({', '.join(people[:4])}{'...' if len(people) > 4 else ''}), "
            f"from {messages[0][0].split(' ')[0]} to {messages[-1][0].split(' ')[0]}.")
    if dropped:
        note += " It was long, so only the newest part was kept."
    return note + " It holds other people's messages and goes to Google to be read. Delete it under History when you are done."
