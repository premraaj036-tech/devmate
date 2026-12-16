import subprocess
import sys
from pathlib import Path

import webapp
from conftest import Person

ROOT = Path(__file__).resolve().parent.parent


def test_ratings_are_stored(client, person):
    p = person()
    assert p.post("/feedback", session=p.session, rating="down", question="q1", answer="a1",
                  comment="wrong city").status_code == 200
    assert p.post("/feedback", session=p.session, rating="up", question="q2", answer="a2").status_code == 200
    assert p.post("/feedback", session=p.session, rating="meh").status_code == 422
    assert p.post("/feedback", session="short", rating="up").status_code == 422
    assert client.post("/feedback", json={"session": p.session, "rating": "up"}).status_code == 401


def test_feedback_is_rate_limited(client, person):
    p = person()
    codes = [p.post("/feedback", session=p.session, rating="up").status_code for _ in range(31)]
    assert codes[-1] == 429 and codes[0] == 200


def test_export_lists_only_wrong_answers(tmp_path):
    import os

    from fastapi.testclient import TestClient
    from conftest import FakeChat

    client = TestClient(webapp.create_app(FakeChat(), tmp_path / "chat_history.db", "invite1"))
    p = Person(client)
    p.post("/feedback", session=p.session, rating="down", question="What is 2+2?", answer="5", comment="math")
    p.post("/feedback", session=p.session, rating="up", question="Capital of France?", answer="Paris")
    result = subprocess.run([sys.executable, str(ROOT / "export_feedback.py")], cwd=tmp_path,
                            env={**os.environ, "DATABASE_URL": "", "PYTHONPATH": str(ROOT)},
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    report = (tmp_path / "feedback_cases.md").read_text()
    assert "1 wrong answers out of 2 ratings" in result.stderr
    assert "What is 2+2?" in report and "math" in report and "Paris" not in report
