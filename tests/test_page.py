from datetime import date

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from ski_avalanche_warning_app.answering import BRA_DATASET, PLACEHOLDER_ANSWER
from ski_avalanche_warning_app.main import app
from ski_avalanche_warning_app.models import DISCLAIMER, AskResponse, Citation
from ski_avalanche_warning_app.web import QUESTION_ERROR

client = TestClient(app)


def serve(monkeypatch: pytest.MonkeyPatch, **fields) -> None:
    """Make the page show this response instead of the placeholder."""
    response = AskResponse(
        **({"answer": "Test answer.", "citations": [], "disclaimer": DISCLAIMER} | fields)
    )
    monkeypatch.setattr(
        "ski_avalanche_warning_app.web.answer_question", lambda question: response
    )


def test_home_page_shows_form_and_disclaimer() -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "<title>Ski and avalanche advisor · Les Deux Alpes</title>" in r.text
    assert 'name="q"' in r.text
    assert DISCLAIMER in r.text
    assert 'href="https://meteofrance.com/meteo-montagne"' in r.text
    assert "Avalanche data: Météo-France, reused under Licence Ouverte 2.0." in r.text
    assert 'class="answer-text"' not in r.text


def test_question_shows_placeholder_answer_and_source() -> None:
    r = client.get("/", params={"q": "Is it safe off-piste tomorrow?"})
    assert r.status_code == 200
    assert str(escape(PLACEHOLDER_ANSWER)) in r.text
    assert BRA_DATASET.title in r.text
    assert f'href="{BRA_DATASET.url}"' in r.text
    assert 'value="Is it safe off-piste tomorrow?"' in r.text
    assert "published" not in r.text
    assert 'class="danger-badge' not in r.text  # no made-up rating


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_invalid_question_shows_friendly_error(question: str) -> None:
    r = client.get("/", params={"q": question})
    assert r.status_code == 422
    assert QUESTION_ERROR in r.text
    assert 'class="answer-text"' not in r.text


@pytest.mark.parametrize("payload", ["<script>alert(1)</script>", '" onfocus="alert(1)'])
def test_question_html_is_shown_as_text(payload: str) -> None:
    r = client.get("/", params={"q": payload})
    assert payload not in r.text
    assert str(escape(payload)) in r.text


def test_answer_and_source_text_is_shown_as_text(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(
        monkeypatch,
        answer="<b>bold</b>",
        citations=[Citation(title="<i>BRA</i>", url="https://example.org/bra")],
    )
    r = client.get("/", params={"q": "q"})
    assert "<b>bold</b>" not in r.text and "&lt;b&gt;bold&lt;/b&gt;" in r.text
    assert "<i>BRA</i>" not in r.text and "&lt;i&gt;BRA&lt;/i&gt;" in r.text


def test_source_with_date_shows_published_day(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(
        monkeypatch,
        citations=[
            Citation(title="BRA Oisans", url="https://example.org/bra", published=date(2026, 12, 17))
        ],
    )
    r = client.get("/", params={"q": "q"})
    assert "published Thu 17 Dec 2026" in r.text


def test_answer_line_breaks_are_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, answer="First paragraph.\n\nSecond paragraph.")
    r = client.get("/", params={"q": "q"})
    assert 'class="answer-text"' in r.text
    assert "white-space: pre-line" in r.text
