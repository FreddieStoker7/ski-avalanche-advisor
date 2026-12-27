"""The question page at /: a form, and the answer rendered on the server."""

from datetime import date

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from jinja2 import Environment, PackageLoader, select_autoescape
from pydantic import ValidationError

from ski_avalanche_warning_app.answering import answer_question
from ski_avalanche_warning_app.models import (
    ASPECT_ORDER,
    DISCLAIMER,
    AskRequest,
    AskResponse,
    DangerSummary,
)

QUESTION_ERROR = "Please type a question of up to 500 characters."
# Météo-France has no stable page for the Oisans bulletin alone; its resort
# pages link here for the avalanche bulletins.
OFFICIAL_BULLETINS_URL = "https://meteofrance.com/meteo-montagne"

router = APIRouter()


def format_day(d: date) -> str:
    """Format a date like 'Fri 18 Dec 2026'."""
    return f"{d:%a} {d.day} {d:%b %Y}"


def format_altitude(metres: int) -> str:
    """Format an altitude like '2,200 m'."""
    return f"{metres:,} m"


def describe_slopes(summary: DangerSummary) -> str | None:
    """Say which slopes are riskiest, e.g. 'N, NE, E above 2,200 m' or 'all aspects below 1,800 m'.

    None when the bulletin singles out neither directions nor an altitude.
    """
    if len(summary.riskiest_aspects) == len(ASPECT_ORDER):
        aspects = "all aspects"
    else:
        aspects = ", ".join(summary.riskiest_aspects)
    if summary.above_m:
        altitude = f"above {format_altitude(summary.above_m)}"
    elif summary.below_m:
        altitude = f"below {format_altitude(summary.below_m)}"
    else:
        altitude = ""
    return " ".join(part for part in (aspects, altitude) if part) or None


# autoescape: anything inserted into the page (questions, answers, source
# titles) is shown as text, never run as HTML.
_env = Environment(
    loader=PackageLoader("ski_avalanche_warning_app", "templates"),
    autoescape=select_autoescape(),
)
_env.filters["day"] = format_day


def render_page(
    question: str | None = None,
    response: AskResponse | None = None,
    error: str | None = None,
) -> str:
    return _env.get_template("index.html").render(
        question=question,
        response=response,
        error=error,
        disclaimer=DISCLAIMER,
        official_url=OFFICIAL_BULLETINS_URL,
        slopes=describe_slopes(response.summary) if response and response.summary else None,
    )


@router.get("/", response_class=HTMLResponse)
def question_page(q: str | None = None) -> HTMLResponse:
    if q is None:
        return HTMLResponse(render_page())
    try:
        request = AskRequest(question=q)
    except ValidationError:
        return HTMLResponse(render_page(question=q, error=QUESTION_ERROR), status_code=422)
    return HTMLResponse(
        render_page(question=request.question, response=answer_question(request.question))
    )
