# Question Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A page at `/` where a skier types a question and sees a danger-level summary (when there is one), the answer, its sources with dates, and the disclaimer.

**Architecture:** `/ask` gains an optional `summary` (a `DangerSummary`). Both `/ask` and the page call one shared `answer_question()`, which still returns the placeholder with `summary=None`. The page is filled in on the server from one Jinja2 template with its CSS included in the file. The form submits with `GET /?q=…`. A few lines of JavaScript add only the "Thinking…" state.

**Tech Stack:** Python 3.15, FastAPI, Pydantic v2, Jinja2 3.1.6 (already installed by `fastapi[standard]`), pytest with FastAPI's `TestClient`.

**Spec:** [docs/superpowers/specs/2026-12-18-question-page-design.md](../specs/2026-12-18-question-page-design.md). It implements milestone 2 of [docs/design_doc.md](../../design_doc.md).

## Global Constraints

- No new runtime dependencies, no JavaScript framework and no build step. The page must work with JavaScript turned off.
- Never show a made-up danger level. The placeholder answer has `summary=None`, so no badge appears on the live site.
- Disclaimer: reuse `models.DISCLAIMER` ("This is a learning project, not a safety service. Read the official Météo-France bulletin and get local advice before going off-piste."). Show it once on every page.
- Level names: 1 Low, 2 Moderate, 3 Considerable, 4 High, 5 Very high.
- Badge colours: 1 `#ccff66`, 2 `#ffff00` and 3 `#ff9900`, all with black text; 4 `#ff0000` with white text; 5 `#000000` with a 3px `#ff0000` border and white text.
- Questions are 1–500 characters after trimming. `AskRequest` already enforces this.
- Dates display as `Fri 18 Dec 2026` and altitudes as `2,200 m`.
- Page text, exactly:
  - title "Ski and avalanche advisor · Les Deux Alpes"
  - heading "Ski and avalanche advisor"
  - intro "Ask about avalanche risk at Les Deux Alpes (Oisans). Answers come from Météo-France's daily avalanche bulletin."
  - label "Your question"
  - text shown in the empty box "Is it safe to ski off-piste at Les Deux Alpes tomorrow, and which slopes are riskiest?"
  - button "Ask", changing to "Thinking…" while waiting
  - sources heading "Sources"
  - error "Please type a question of up to 500 characters."
  - footer link "Official Météo-France avalanche bulletins", pointing to `https://meteofrance.com/meteo-montagne`
  - attribution "Avalanche data: Météo-France, reused under Licence Ouverte 2.0."
- Put the CSS inside the template (no static-files folder), so the template is the only non-Python file. It's already confirmed to be packaged into the wheel by `uv_build`.

## Review Focus

1. **HTML or script in a question** (and, from step 6, in AI answers or source titles) must appear as text and never run. This includes quotes that could break out of the `value="…"` attribute. Tested in Task 2.
2. **A blank, all-spaces or 501-character question** gets the friendly error with status 422, not a raw error page. Tested in Task 2.
3. **The slow first request** after the app has been idle shows "Thinking…". Pressing Back afterwards must not leave the button stuck. Tested in Task 4, plus a manual check.
4. **The template must reach production.** Tests pass locally even if the Docker image somehow lacks `templates/`. Covered in Task 4 by a local container check and a CI smoke test of `/`.
5. **Unusual summary values:** levels 4–5 (readable on red or black), all eight aspects, and no aspects or altitude at all. Tested in Task 3.

---

### Task 1: Danger summary in the `/ask` response

**Files:**
- Modify: `src/ski_avalanche_warning_app/models.py`
- Create: `src/ski_avalanche_warning_app/answering.py`
- Modify: `src/ski_avalanche_warning_app/main.py`
- Test: `tests/test_models.py` (new), `tests/test_api.py`

**Interfaces:**
- Produces:
  - in `models.py`:
    - `Aspect = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]`
    - `ASPECT_ORDER: tuple[Aspect, ...]`, in the order above
    - `DANGER_LEVEL_NAMES: dict[int, str]`
    - `DangerSummary(level: int, valid_for: date, riskiest_aspects: list[Aspect]` (default empty), `above_m: int | None = None)`, with a computed `level_name: str`
    - `AskResponse.summary: DangerSummary | None = None`, placed between `answer` and `citations`
  - in `answering.py`:
    - `PLACEHOLDER_ANSWER: str` and `BRA_DATASET: Citation`, both moved unchanged from `main.py`
    - `answer_question(question: str) -> AskResponse`

- [ ] **Step 1: Write the failing tests in `tests/test_models.py`**

```python
from datetime import date

import pytest
from pydantic import ValidationError

from ski_avalanche_warning_app.models import DangerSummary


def summary(**overrides) -> DangerSummary:
    return DangerSummary(**({"level": 3, "valid_for": date(2026, 12, 18)} | overrides))


@pytest.mark.parametrize(
    ("level", "name"),
    [(1, "Low"), (2, "Moderate"), (3, "Considerable"), (4, "High"), (5, "Very high")],
)
def test_level_name(level: int, name: str) -> None:
    assert summary(level=level).level_name == name


@pytest.mark.parametrize("level", [0, 6])
def test_level_outside_scale_rejected(level: int) -> None:
    with pytest.raises(ValidationError):
        summary(level=level)


def test_aspects_put_in_compass_order_without_repeats() -> None:
    assert summary(riskiest_aspects=["E", "N", "NE", "N"]).riskiest_aspects == ["N", "NE", "E"]


def test_unknown_aspect_rejected() -> None:
    with pytest.raises(ValidationError):
        summary(riskiest_aspects=["NNE"])


def test_json_includes_level_name_and_iso_date() -> None:
    assert summary(above_m=2200).model_dump(mode="json") == {
        "level": 3,
        "valid_for": "2026-12-18",
        "riskiest_aspects": [],
        "above_m": 2200,
        "level_name": "Considerable",
    }
```

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/test_models.py -v`
Expected: the import of `DangerSummary` fails with an ImportError.

- [ ] **Step 3: Add `Aspect`, `ASPECT_ORDER`, `DANGER_LEVEL_NAMES` and `DangerSummary` to `models.py`**

- `level`: `Field(ge=1, le=5)`.
- `riskiest_aspects`: `Field(default_factory=list)`, plus `@field_validator("riskiest_aspects", mode="after")`. The validator returns `[a for a in ASPECT_ORDER if a in set(value)]`.
- `above_m`: `Field(default=None, gt=0)`.
- `level_name`: `@computed_field` + `@property`, returning `DANGER_LEVEL_NAMES[self.level]`.
- Add `summary: DangerSummary | None = None` to `AskResponse`, between `answer` and `citations`.

- [ ] **Step 4: Run them and check they pass**

Run: `uv run pytest tests/test_models.py -v`
Expected: 10 passed.

- [ ] **Step 5: Make the `/ask` test expect no summary**

In `tests/test_api.py::test_ask_returns_answer_with_citation_and_disclaimer`, add:

```python
    assert body["summary"] is None
```

Run: `uv run pytest tests/test_api.py -v`
Expected: that test fails with `KeyError: 'summary'`. The others pass.

- [ ] **Step 6: Create `answering.py` and point `/ask` at it**

1. Move `PLACEHOLDER_ANSWER` and `BRA_DATASET` from `main.py` to `answering.py` unchanged.
2. Add `answer_question(question: str) -> AskResponse`. It returns the placeholder with `summary=None`, `citations=[BRA_DATASET]` and `disclaimer=DISCLAIMER`. Its docstring says that step 6 replaces the body and that `summary` must come from the parsed bulletin.
3. Make `/ask` in `main.py` return `answer_question(request.question)`.

- [ ] **Step 7: Run the whole suite**

Run: `uv run pytest -v`
Expected: 16 passed.

- [ ] **Step 8: Commit**

```bash
git add src/ski_avalanche_warning_app/models.py src/ski_avalanche_warning_app/answering.py src/ski_avalanche_warning_app/main.py tests/test_models.py tests/test_api.py
git commit -m "Add optional danger summary to /ask response"
```

---

### Task 2: The question page

**Files:**
- Create: `src/ski_avalanche_warning_app/web.py`
- Create: `src/ski_avalanche_warning_app/templates/index.html`
- Modify: `src/ski_avalanche_warning_app/main.py` (add `app.include_router(web.router)`)
- Test: `tests/test_page.py` (new)

**Interfaces:**
- Consumes: from Task 1, `answer_question`, `AskRequest`, `AskResponse`, `Citation` and `DISCLAIMER`.
- Produces, in `web.py`:
  - `router: APIRouter`, serving `GET /` with the optional query parameter `q`
  - `render_page(question: str | None = None, response: AskResponse | None = None, error: str | None = None) -> str`
  - `format_day(d: date) -> str`, also registered as the Jinja filter `day`
  - `QUESTION_ERROR: str` and `OFFICIAL_BULLETINS_URL: str`

  `web.py` must import with `from ski_avalanche_warning_app.answering import answer_question`, because the tests patch `ski_avalanche_warning_app.web.answer_question`.
- The template receives `question`, `response`, `error`, `disclaimer` and `official_url`.

- [ ] **Step 1: Write the failing tests in `tests/test_page.py`**

```python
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
```

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/test_page.py -v`
Expected: the import of `ski_avalanche_warning_app.web` fails with a ModuleNotFoundError.

- [ ] **Step 3: Implement `web.py`**

- **Jinja environment:** `Environment(loader=PackageLoader("ski_avalanche_warning_app", "templates"), autoescape=select_autoescape())`. Register `format_day` as the filter `day`.
- **`format_day`:** returns `f"{d:%a} {d.day} {d:%b %Y}"`. This avoids `%-d`, which isn't portable.
- **`question_page(q: str | None = None) -> HTMLResponse`:**
  - When `q is None`, return the empty page with status 200.
  - Otherwise validate with `AskRequest(question=q)`. On a Pydantic `ValidationError`, return status 422 with `error=QUESTION_ERROR` and the question kept in the box.
  - Otherwise return status 200 with `render_page(question=request.question, response=answer_question(request.question))`. This echoes the trimmed question.
- Include the router in `main.py`.

- [ ] **Step 4: Write `templates/index.html`**

- `<html lang="en">`, `<meta charset="utf-8">`, and the title, heading and intro from Global Constraints.
- `<form id="ask-form" method="get" action="/">` containing:
  - `<label for="q">Your question</label>`
  - `<input id="q" name="q" type="text" maxlength="500" required value="{{ question or '' }}" placeholder="…">`, with the placeholder text from Global Constraints
  - `<button id="ask-button" type="submit">Ask</button>`
- When `error` is set: `<p class="error" role="alert">`.
- When `response` is set, a `<section id="result" aria-live="polite">` containing:
  - `<div class="answer-text">`, styled with `white-space: pre-line`
  - if there are citations, `<h2>Sources</h2>` and a list with one `<a href="{{ c.url }}">{{ c.title }}</a>` per source, followed by ` · published {{ c.published|day }}` when a date is present
- The disclaimer paragraph, always shown, directly below the result area.
- A footer with the official bulletins link and the attribution line.

- [ ] **Step 5: Run the tests and check they pass**

Run: `uv run pytest -v`
Expected: 26 passed.

- [ ] **Step 6: Look at it**

Run: `uv run fastapi dev src/ski_avalanche_warning_app/main.py`, then open http://localhost:8000/ and ask a question.
Expected: the placeholder answer, the data.gouv.fr source, the disclaimer and the footer appear, with no badge. Submitting a box of only spaces shows the error.

- [ ] **Step 7: Commit**

```bash
git add src/ski_avalanche_warning_app/web.py src/ski_avalanche_warning_app/templates/index.html src/ski_avalanche_warning_app/main.py tests/test_page.py
git commit -m "Add question page at /"
```

---

### Task 3: Danger summary block

**Files:**
- Modify: `src/ski_avalanche_warning_app/web.py`
- Modify: `src/ski_avalanche_warning_app/templates/index.html`
- Create: `scripts/preview_page.py`
- Test: `tests/test_page.py`

**Interfaces:**
- Consumes:
  - from Task 1: `DangerSummary` and `ASPECT_ORDER`
  - from Task 2: `render_page` and the `serve()` test helper
- Produces:
  - `format_altitude(metres: int) -> str`
  - `describe_slopes(summary: DangerSummary) -> str | None`
  - `render_page` passes `slopes` to the template: the result of `describe_slopes` when there is a summary, otherwise `None`.

- [ ] **Step 1: Add the failing tests to `tests/test_page.py`**

```python
from ski_avalanche_warning_app.models import ASPECT_ORDER, DangerSummary
from ski_avalanche_warning_app.web import describe_slopes, format_altitude

SAMPLE_SUMMARY = DangerSummary(
    level=3, valid_for=date(2026, 12, 18), riskiest_aspects=["N", "NE", "E"], above_m=2200
)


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
```

Move the new imports to the top of the file with the others.

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/test_page.py -v`
Expected: importing `describe_slopes` fails with an ImportError.

- [ ] **Step 3: Implement `format_altitude` and `describe_slopes` in `web.py`, and pass `slopes` from `render_page`**

- **`format_altitude`:** returns `f"{metres:,} m"`.
- **`describe_slopes`:**
  - The aspect text is "all aspects" when all eight are listed, otherwise the aspects joined with ", ".
  - Add " above " and the formatted altitude when `above_m` is set. With no aspects, it's "above …" alone.
  - Return `None` when there are neither aspects nor an altitude.

- [ ] **Step 4: Add the summary block and its CSS to the template**

The block sits inside `#result`, above `.answer-text`, only when `response.summary` is set:
- `<span class="danger-badge danger-{{ s.level }}">{{ s.level }}</span>`
- a line with `{{ s.level_name }}`
- "Danger level {{ s.level }} of 5 · for {{ s.valid_for|day }}"
- "Riskiest slopes: {{ slopes }}", only when `slopes` is set

CSS: one `.danger-N` rule per level with the colours from Global Constraints. Make the badge large and square (about 3rem).

- [ ] **Step 5: Run the tests and check they pass**

Run: `uv run pytest -v`
Expected: 39 passed.

- [ ] **Step 6: Write `scripts/preview_page.py` and check the colours by eye**

The script writes five HTML files to `tempfile.mkdtemp()`, one per level 1–5. Each uses `render_page(question=…, response=AskResponse(…, summary=DangerSummary(level=n, valid_for=date(2026, 12, 18), riskiest_aspects=["N", "NE", "E"], above_m=2200)))`, and the script prints each file's path. Nothing here is served by the app.

Run: `uv run python scripts/preview_page.py`, then open the five printed files.
Expected: each badge shows its colour and the number is easy to read, including the white number on red (4) and on black with a red border (5).

- [ ] **Step 7: Commit**

```bash
git add src/ski_avalanche_warning_app/web.py src/ski_avalanche_warning_app/templates/index.html scripts/preview_page.py tests/test_page.py
git commit -m "Show danger summary above the answer"
```

---

### Task 4: Loading state, phone layout and deploy check

**Files:**
- Modify: `src/ski_avalanche_warning_app/templates/index.html`
- Modify: `.github/workflows/deploy.yml` (the "Smoke test the public URL" step)
- Modify: `README.md`
- Test: `tests/test_page.py`

**Interfaces:**
- Consumes: the template's `#ask-form` and `#ask-button` from Task 2.

- [ ] **Step 1: Add the failing tests**

```python
def test_page_has_loading_state_script() -> None:
    r = client.get("/")
    assert 'id="ask-button"' in r.text
    assert "Thinking…" in r.text
    assert "pageshow" in r.text


def test_page_fits_phone_screens() -> None:
    r = client.get("/")
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in r.text
```

Run: `uv run pytest tests/test_page.py -v`
Expected: both new tests fail.

- [ ] **Step 2: Add the script and the phone-friendly CSS**

- **Script** (inline, at the end of `<body>`):
  - When `#ask-form` is submitted, disable `#ask-button` and set its text to "Thinking…".
  - On the window's `pageshow` event, re-enable the button and set its text back to "Ask". This stops it staying stuck after the Back button.
- **Viewport:** the meta tag from the test.
- **CSS:**
  - content column at most `40rem` wide;
  - `font-size: 1rem` on the input, so iPhones don't zoom into the box;
  - input and button full width below `30rem`.

Run: `uv run pytest -v`
Expected: 41 passed.

- [ ] **Step 3: Check the page from the container**

```bash
docker build -t ski-api:page .
docker run --rm -d -p 8000:8000 --name ski-api-page ski-api:page
sleep 3; curl -s "localhost:8000/?q=test" | grep -c 'class="answer-text"'
docker stop ski-api-page
```

Expected: `1`, which means the template made it into the image.

- [ ] **Step 4: Check it by hand in a browser** (`uv run fastapi dev src/ski_avalanche_warning_app/main.py`)

Expected:
- the button shows "Thinking…" after you click Ask;
- after the answer appears, pressing Back shows an enabled "Ask" button;
- at phone width (about 375px in the browser's developer tools) nothing overflows and the box is full width;
- with JavaScript turned off, asking still works.

- [ ] **Step 5: Smoke-test the page in CI**

In the "Smoke test the public URL" step of `deploy.yml`, after the `/ask` call, add:

```bash
          page=$(curl --fail --silent --show-error --max-time 30 "https://$fqdn/")
          grep -q 'name="q"' <<<"$page" || { echo "::error::Page at / has no question form"; exit 1; }
```

The page is captured into a variable instead of being piped into `grep -q`. With `pipefail` on, a pipe could fail when grep stops reading early.

Run: `uvx --from actionlint-py actionlint .github/workflows/deploy.yml`
Expected: no output.

- [ ] **Step 6: Update the README**

- **Status:** step 2 of 10. The page is live and the answers are still placeholders.
- **"Run locally":** add "then open http://localhost:8000/".
- **"Live":** say the URL now opens the page.

- [ ] **Step 7: Commit**

```bash
git add src/ski_avalanche_warning_app/templates/index.html tests/test_page.py .github/workflows/deploy.yml README.md
git commit -m "Add loading state, phone layout and page smoke test"
```

- [ ] **Step 8: Deploy (only with Freddie's go-ahead)**

Run `git push origin main` and wait for the "Test and deploy" run to go green.
Expected: the live URL shows the page. Asking a question shows the placeholder answer, its source and the disclaimer, with no badge.
