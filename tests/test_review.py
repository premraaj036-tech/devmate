"""Reviews: 1 to 5 stars and some words, one per person, read by the developer through a summary."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import webapp
from conftest import FakeChat, FakeEmbeddings, Person

ROOT = Path(webapp.__file__).parent


@pytest.fixture
def site(tmp_path):
    path = tmp_path / "site.db"
    return TestClient(webapp.create_app(FakeChat(), path, "invite1", embeddings=FakeEmbeddings())), path


def test_a_review_needs_login(site):
    client, _ = site
    assert client.post("/review", json={"stars": 5}).status_code == 401
    assert client.post("/review/mine", json={}).status_code == 401


def test_nothing_saved_yet_reads_as_empty(site):
    client, _ = site
    assert Person(client).post("/review/mine").json() == {"stars": 0, "comment": ""}


def test_save_and_read_back(site):
    client, _ = site
    me = Person(client)
    assert me.post("/review", stars=4, comment="Nice. Please add voice answers.").status_code == 200
    assert me.post("/review/mine").json() == {"stars": 4, "comment": "Nice. Please add voice answers."}


def test_the_comment_is_optional(site):
    client, _ = site
    me = Person(client)
    assert me.post("/review", stars=5).status_code == 200
    assert me.post("/review/mine").json() == {"stars": 5, "comment": ""}


def test_saving_again_replaces_it_and_only_one_row_is_kept(site):
    client, path = site
    me = Person(client)
    me.post("/review", stars=2, comment="slow")
    me.post("/review", stars=5, comment="now fast")
    assert me.post("/review/mine").json() == {"stars": 5, "comment": "now fast"}
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM dm_reviews").fetchone()[0] == 1


def test_reviews_are_private_to_each_person(site):
    client, _ = site
    me, other = Person(client), Person(client)
    me.post("/review", stars=1, comment="my secret thought")
    assert other.post("/review/mine").json() == {"stars": 0, "comment": ""}
    other.post("/review", stars=5, comment="great")
    assert me.post("/review/mine").json() == {"stars": 1, "comment": "my secret thought"}


@pytest.mark.parametrize("stars", [0, 6, -1, 2.5, "five", None])
def test_stars_must_be_a_whole_number_from_1_to_5(site, stars):
    client, _ = site
    assert Person(client).post("/review", stars=stars).status_code == 422


def test_the_comment_has_a_size_limit(site):
    client, _ = site
    me = Person(client)
    assert me.post("/review", stars=3, comment="x" * 1001).status_code == 422
    assert me.post("/review", stars=3, comment="x" * 1000).status_code == 200


def test_control_characters_are_removed_and_html_is_kept_as_plain_text(site):
    client, _ = site
    me = Person(client)
    me.post("/review", stars=3, comment="  hi\x00\x07 there\nsecond line <b>bold</b>  ")
    assert me.post("/review/mine").json()["comment"] == "hi there\nsecond line <b>bold</b>"


def test_changing_a_review_too_often_is_slowed_down(site):
    client, _ = site
    me = Person(client)
    codes = [me.post("/review", stars=3, comment=str(n)).status_code for n in range(8)]
    assert codes == [200] * 6 + [429, 429]
    assert Person(client).post("/review", stars=3).status_code == 200  # others are not affected


def test_my_downloaded_data_has_my_review(site):
    client, _ = site
    me = Person(client)
    reply = me.post("/account/export", format="json")
    assert reply.json()["review"] is None
    me.post("/review", stars=4, comment="good one")
    assert me.post("/account/export", format="json").json()["review"] == {"stars": 4, "comment": "good one"}
    pdf = me.post("/account/export", format="pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")


def test_deleting_my_account_deletes_my_review_only(site):
    client, path = site
    me, other = Person(client), Person(client)
    me.post("/review", stars=1, comment="bye")
    other.post("/review", stars=5, comment="stay")
    assert me.post("/account/delete", password="password1").status_code == 200
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT stars, comment FROM dm_reviews").fetchall() == [(5, "stay")]


def run_summary(path, cwd):
    result = subprocess.run([sys.executable, str(ROOT / "export_feedback.py")], cwd=cwd, capture_output=True, text=True,
                            env={"DATABASE_URL": str(path), "PATH": ""}, timeout=60)
    assert result.returncode == 0, result.stderr
    return (Path(cwd) / "feedback_cases.md").read_text(encoding="utf-8")


def test_the_developer_summary_shows_score_words_and_no_names(site, tmp_path):
    client, path = site
    people = [Person(client, name) for name in ("amit_secret", "bina_secret", "chetan_secret")]
    for person, (stars, words) in zip(people, [(5, "Love it"), (1, "Too slow,\nplease fix"), (4, "")]):
        person.post("/review", stars=stars, comment=words)
    text = run_summary(path, tmp_path)
    assert "3 reviews, average 3.3 out of 5" in text
    assert "5 star: 1, 4 star: 1, 3 star: 0, 2 star: 0, 1 star: 1" in text
    assert "Love it" in text and "Too slow, please fix" in text  # one line per review
    assert "secret" not in text.replace("my secret", "")  # no user names or ids
    assert "No reviews yet" not in text


def test_the_summary_works_with_no_reviews(site, tmp_path):
    _, path = site
    assert "No reviews yet." in run_summary(path, tmp_path)
