"""Step 2: search the PDFs in the 'docs' folder and keep their page numbers."""
import hashlib
from pathlib import Path

from langchain_core.tools import tool
from langchain_core.vectorstores import InMemoryVectorStore
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
DOCS = HERE / "docs"
EMBEDDING_MODEL = "gemini-embedding-001"
_store = None


def load_chunks():
    """Read every PDF and cut each page into small pieces."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    texts, metadatas = [], []
    for pdf in sorted(DOCS.glob("*.pdf")):
        for number, page in enumerate(PdfReader(pdf).pages, start=1):
            for piece in splitter.split_text(page.extract_text() or ""):
                texts.append(piece)
                metadatas.append({"file": pdf.name, "page": number})
    return texts, metadatas


def get_store(embeddings=None):
    """Build the search index once, then reuse it from disk."""
    global _store
    if _store is None:
        texts, metadatas = load_chunks()
        if not texts:
            return None
        embeddings = embeddings or GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
        # A changed PDF gives a new fingerprint, so the index is rebuilt.
        fingerprint = hashlib.sha256(repr((texts, metadatas)).encode()).hexdigest()[:12]
        index = HERE / f"docs_index_{fingerprint}.json"
        if index.exists():
            _store = InMemoryVectorStore.load(str(index), embeddings)
        else:
            print(f"\nReading your PDFs ({len(texts)} pieces)...")
            store = InMemoryVectorStore(embeddings)
            store.add_texts(texts, metadatas)
            store.dump(str(index))
            _store = store
    return _store


@tool
def search_docs(query: str) -> str:
    """Search the user's PDF documents. Returns passages with file and page number."""
    try:
        store = get_store()
        if store is None:
            return "No readable PDF found in the docs folder. Scanned images cannot be read."
        results = store.similarity_search(query, k=4)
    except Exception as error:
        return f"Error while searching documents: {error}"
    return "\n\n".join(f"[{d.metadata['file']}, page {d.metadata['page']}]\n{d.page_content}"
                       for d in results)
