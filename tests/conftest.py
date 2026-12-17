"""Shared test tools. Every test uses fake models, so nothing calls Google and no key is needed."""
import hashlib
import io
import os
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("GOOGLE_API_KEY", "not-a-real-key")
os.environ.pop("TAVILY_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage, AIMessageChunk  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult  # noqa: E402

import webapp  # noqa: E402


class FakeChat(BaseChatModel):
    """Streams the words of `reply` one by one. Special words in the question change what it does:
    'weather' calls the weather tool, 'boom' raises an error, 'quota' raises a quota error,
    and 'CALL name {args}' calls the tool with that name."""
    reply: str = "one two three four five six seven eight"
    seen: list = []
    photos: list = []  # the picture types in each human message that reached the model

    @property
    def _llm_type(self):
        return "fake"

    def bind_tools(self, *args, **kwargs):
        return self

    def pieces(self, messages):
        last = messages[-1]
        text = last.text if last.type == "human" else ""
        self.seen.append([m.text for m in messages if m.type == "system"][:1])
        if last.type == "human":
            self.photos.append([b["mime_type"] for b in last.content
                                if isinstance(last.content, list) and isinstance(b, dict) and b.get("type") == "image"])
        if "boom" in text:
            raise RuntimeError("model down")
        if "quota" in text:
            raise RuntimeError("429 RESOURCE_EXHAUSTED quota exceeded")
        if last.type == "human" and text.startswith("CALL "):  # CALL tool_name {"json": "arguments"}
            name, _, args = text[5:].partition(" ")
            return [AIMessageChunk(content="", tool_call_chunks=[
                {"name": name, "args": args or "{}", "id": "c1", "index": 0}])]
        if last.type == "human" and "weather" in text:
            return [AIMessageChunk(content="", tool_call_chunks=[
                {"name": "current_weather", "args": '{"city": "Patna"}', "id": "w1", "index": 0}])]
        return [AIMessageChunk(content=w + " ") for w in self.reply.split()]

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        for piece in self.pieces(messages):
            chunk = ChatGenerationChunk(message=piece)
            if run_manager:
                run_manager.on_llm_new_token(piece.text, chunk=chunk)
            yield chunk

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        total = None
        for chunk in self._stream(messages, run_manager=run_manager):
            total = chunk if total is None else total + chunk
        return ChatResult(generations=[ChatGeneration(message=total.message)])


class FakeEmbeddings:
    """Turns words into numbers in a fixed way, so similar words give similar vectors."""
    def vector(self, text):
        v = np.zeros(64)
        for word in text.lower().split():
            v[int(hashlib.md5(word.strip(".,").encode()).hexdigest(), 16) % 64] += 1
        return v.tolist()

    def embed_documents(self, texts, **kwargs):
        assert kwargs["output_dimensionality"] == 768
        return [self.vector(t) for t in texts]

    def embed_query(self, text, **kwargs):
        return self.vector(text)


class FakeOCR:
    """Stands in for Gemini reading scans and pictures. Records what it was sent."""
    def __init__(self):
        self.sent = []
        self.fail = False

    def invoke(self, messages):
        if self.fail:
            raise RuntimeError("quota")
        import base64
        from pypdf import PdfReader
        blocks = messages[0].content
        self.sent.append([b["type"] for b in blocks])
        if blocks[1]["type"] == "image":
            return AIMessage(content="Receipt total 450 rupees")
        pages = len(PdfReader(io.BytesIO(base64.b64decode(blocks[1]["base64"]))).pages)
        return AIMessage(content="\n".join(
            f"[[PAGE {i + 1}]]\nscanned words page {i + 1} of batch" for i in range(pages)))


@pytest.fixture
def make_app(tmp_path):
    def build(model=None, **options):
        options.setdefault("embeddings", FakeEmbeddings())
        return webapp.create_app(model or FakeChat(), tmp_path / f"{uuid.uuid4().hex}.db",
                                 options.pop("access_code", "invite1"), **options)
    return build


@pytest.fixture
def client(make_app):
    return TestClient(make_app())


class Person:
    """A logged-in test user."""
    def __init__(self, client, name=None, password="password1"):
        self.client = client
        self.name = name or "user" + uuid.uuid4().hex[:8]
        reply = client.post("/signup", json={"username": self.name, "password": password,
                                             "invite": "invite1"})
        assert reply.status_code == 200, reply.text
        self.token = reply.json()["token"]
        self.headers = {"Authorization": "Bearer " + self.token}
        self.session = uuid.uuid4().hex

    def post(self, path, **body):
        return self.client.post(path, json=body, headers=self.headers)

    def chat(self, message, session=None):
        import json
        reply = self.client.post("/chat", json={"session": session or self.session, "message": message},
                                 headers=self.headers)
        assert reply.status_code == 200, reply.text
        return [json.loads(line) for line in reply.text.splitlines()]


@pytest.fixture
def person(client):
    return lambda name=None: Person(client, name)


def make_pdf(pages):
    from reportlab.pdfgen import canvas
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    for text in pages:
        if text:
            pdf.drawString(72, 720, text)
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()
