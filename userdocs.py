"""PDFs uploaded by each user. Only the owner can search or delete them.

A PDF is cut into pieces, each piece gets an embedding (a list of numbers that captures its
meaning), and both are stored in the same database as the chats.
"""
import base64
import io
import secrets
import time

import numpy as np
from langchain_core.tools import tool
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

MAX_BYTES = 5_000_000
MAX_PAGES = 100
MAX_PIECES = 300       # per PDF
MAX_FILES = 5          # per user
DIMENSIONS = 768
TABLES = (
    "CREATE TABLE IF NOT EXISTS dm_docs (user_id TEXT NOT NULL, doc_id TEXT NOT NULL,"
    " name TEXT NOT NULL, pages INTEGER NOT NULL, created BIGINT NOT NULL,"
    " PRIMARY KEY (user_id, doc_id))",
    "CREATE TABLE IF NOT EXISTS dm_pieces (user_id TEXT NOT NULL, doc_id TEXT NOT NULL,"
    " page INTEGER NOT NULL, body TEXT NOT NULL, vector TEXT NOT NULL)",
    "CREATE INDEX IF NOT EXISTS dm_pieces_owner ON dm_pieces (user_id, doc_id)",
)


class BadPdf(Exception):
    """A problem the user can fix. The message is safe to show."""


def pack(vector):
    return base64.b64encode(np.asarray(vector, dtype=np.float16).tobytes()).decode()


def unpack(text):
    return np.frombuffer(base64.b64decode(text), dtype=np.float16).astype(np.float32)


def read_pdf(data):
    """Return a list of (page number, text). Raises BadPdf with a clear reason."""
    if len(data) > MAX_BYTES:
        raise BadPdf(f"That file is too big. The limit is {MAX_BYTES // 1_000_000} MB.")
    if not data.startswith(b"%PDF-"):
        raise BadPdf("That does not look like a PDF file.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise BadPdf("That PDF is password protected.")
        if len(reader.pages) > MAX_PAGES:
            raise BadPdf(f"That PDF has too many pages. The limit is {MAX_PAGES}.")
        pages = [(n, page.extract_text() or "") for n, page in enumerate(reader.pages, 1)]
    except BadPdf:
        raise
    except Exception:
        raise BadPdf("That PDF could not be read.")
    if not any(text.strip() for _, text in pages):
        raise BadPdf("No text found. Scanned pictures cannot be read yet.")
    return pages


class UserDocs:
    def __init__(self, accounts, embeddings_factory):
        """accounts: the Accounts object (shares its database).
        embeddings_factory: a function that returns the embedding model when first needed."""
        self.db = accounts
        self.embeddings_factory = embeddings_factory
        self.embeddings = None
        for table in TABLES:
            accounts.run(table)

    def model(self):
        if self.embeddings is None:
            self.embeddings = self.embeddings_factory()
        return self.embeddings

    def list(self, user_id):
        rows = self.db.run("SELECT doc_id, name, pages FROM dm_docs WHERE user_id = ?"
                           " ORDER BY created DESC", user_id)
        return [{"id": d, "name": n, "pages": p} for d, n, p in rows]

    def add(self, user_id, name, data):
        if len(self.list(user_id)) >= MAX_FILES:
            raise BadPdf(f"You can keep {MAX_FILES} PDFs. Delete one first.")
        pages = read_pdf(data)
        splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
        pieces = [(n, piece) for n, text in pages for piece in splitter.split_text(text)]
        if len(pieces) > MAX_PIECES:
            raise BadPdf("That PDF has too much text. Try a shorter one.")
        vectors = self.model().embed_documents([p for _, p in pieces],
                                               output_dimensionality=DIMENSIONS)
        doc_id = secrets.token_hex(8)
        self.db.run_many("INSERT INTO dm_pieces (user_id, doc_id, page, body, vector)"
                         " VALUES (?, ?, ?, ?, ?)",
                         [(user_id, doc_id, n, piece, pack(v))
                          for (n, piece), v in zip(pieces, vectors)])
        self.db.run("INSERT INTO dm_docs (user_id, doc_id, name, pages, created)"
                    " VALUES (?, ?, ?, ?, ?)", user_id, doc_id, name, len(pages), int(time.time()))
        return {"id": doc_id, "name": name, "pages": len(pages)}

    def delete(self, user_id, doc_id):
        self.db.run("DELETE FROM dm_pieces WHERE user_id = ? AND doc_id = ?", user_id, doc_id)
        self.db.run("DELETE FROM dm_docs WHERE user_id = ? AND doc_id = ?", user_id, doc_id)

    def search(self, user_id, query, count=4):
        rows = self.db.run(
            "SELECT d.name, p.page, p.body, p.vector FROM dm_pieces p JOIN dm_docs d"
            " ON d.user_id = p.user_id AND d.doc_id = p.doc_id WHERE p.user_id = ?", user_id)
        if not rows:
            return None
        matrix = np.stack([unpack(r[3]) for r in rows])
        question = np.asarray(self.model().embed_query(query, output_dimensionality=DIMENSIONS),
                              dtype=np.float32)
        scores = (matrix @ question) / (np.linalg.norm(matrix, axis=1) * np.linalg.norm(question) + 1e-9)
        best = np.argsort(-scores)[:count]
        return [(rows[i][0], rows[i][1], rows[i][2]) for i in best]


def search_tool(docs, user_id):
    """A search tool tied to one user, so it can only ever see that user's PDFs."""
    @tool
    def search_docs(query: str) -> str:
        """Search the PDFs this user uploaded. Returns passages with file name and page number."""
        try:
            found = docs.search(user_id, query)
        except Exception as error:
            return f"Error while searching documents: {type(error).__name__}"
        if found is None:
            return "The user has not uploaded any PDF. Tell them to tap the PDF button."
        return "\n\n".join(f"[{name}, page {page}]\n{body}" for name, page, body in found)
    return search_docs
