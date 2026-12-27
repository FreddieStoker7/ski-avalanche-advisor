from datetime import date

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape

from ski_avalanche_warning_app.answering import BRA_DATASET, PLACEHOLDER_ANSWER
from ski_avalanche_warning_app.main import app
from ski_avalanche_warning_app.models import (
    ASPECT_ORDER,
    DISCLAIMER,
    AskResponse,
    Citation,
    DangerSummary,
)
from ski_avalanche_warning_app.web import QUESTION_ERROR, describe_slopes, format_altitude

client = TestClient(app)

SAMPLE_SUMMARY = DangerSummary(
    level=3, valid_for=date(2026, 12, 18), riskiest_aspects=["N", "NE", "E"], above_m=2200
)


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


def test_summary_shows_level_date_and_slopes(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, summary=SAMPLE_SUMMARY)
    r = client.get("/", params={"q": "q"})
    assert 'class="danger-badge danger-3"' in r.text
    assert "Considerable" in r.text
    assert "Danger level 3 of 5 · for Fri 18 Dec 2026" in r.text
    assert "Riskiest slopes: N, NE, E above 2,200 m" in r.text


@pytest.mark.parametrize(
    ("level", "colour"),
    [(1, "#ccff66"), (2, "#ffff00"), (3, "#ff9900"), (4, "#ff0000"), (5, "#000000")],
)
def test_badge_class_and_colour_for_each_level(
    monkeypatch: pytest.MonkeyPatch, level: int, colour: str
) -> None:
    serve(monkeypatch, summary=SAMPLE_SUMMARY.model_copy(update={"level": level}))
    r = client.get("/", params={"q": "q"})
    assert f'class="danger-badge danger-{level}"' in r.text
    assert colour in r.text


@pytest.mark.parametrize(
    ("aspects", "above_m", "expected"),
    [
        (["N", "NE", "E"], 2200, "N, NE, E above 2,200 m"),
        (list(ASPECT_ORDER), 2200, "all aspects above 2,200 m"),
        (["S"], None, "S"),
        ([], 1800, "above 1,800 m"),
        ([], None, None),
    ],
)
def test_describe_slopes(aspects: list[str], above_m: int | None, expected: str | None) -> None:
    summary = DangerSummary(
        level=2, valid_for=date(2026, 12, 18), riskiest_aspects=aspects, above_m=above_m
    )
    assert describe_slopes(summary) == expected


def test_format_altitude() -> None:
    assert format_altitude(2200) == "2,200 m"
    assert format_altitude(800) == "800 m"


def test_slopes_line_left_out_when_nothing_to_say(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, summary=DangerSummary(level=1, valid_for=date(2026, 12, 18)))
    r = client.get("/", params={"q": "q"})
    assert 'class="danger-badge danger-1"' in r.text
    assert "Riskiest slopes" not in r.text


def test_page_has_loading_state_script() -> None:
    r = client.get("/")
    assert 'id="ask-button"' in r.text
    assert "Thinking…" in r.text
    assert "pageshow" in r.text


def test_page_fits_phone_screens() -> None:
    r = client.get("/")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in r.text


@pytest.mark.parametrize(("aspects", "expected"), [
    (["N", "NE", "E"], "N, NE, E below 2,200 m"),
    (list(ASPECT_ORDER), "all aspects below 2,200 m"),
    ([], "below 2,200 m"),
])
def test_slopes_below_an_altitude(aspects: list[str], expected: str) -> None:
    below = DangerSummary(level=3, valid_for=date(2026, 12, 18), riskiest_aspects=aspects, below_m=2200)
    assert describe_slopes(below) == expected


def test_summary_shows_slopes_below(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, summary=DangerSummary(
        level=3, valid_for=date(2026, 12, 18), riskiest_aspects=["N", "NE", "E"], below_m=2200))
    assert "Riskiest slopes: N, NE, E below 2,200 m" in client.get("/", params={"q": "q"}).text
