"""FastAPI app for the ski and avalanche advisor."""

from fastapi import FastAPI

from ski_avalanche_warning_app import web
from ski_avalanche_warning_app.answering import answer_question
from ski_avalanche_warning_app.models import DISCLAIMER, AskRequest, AskResponse

app = FastAPI(
    title="Ski and avalanche advisor",
    description=(
        "Plain-English answers about avalanche risk at Les Deux Alpes (Oisans), "
        "based on Météo-France's avalanche bulletin. " + DISCLAIMER
    ),
    version="0.1.0",
)
app.include_router(web.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask(request: AskRequest) -> AskResponse:
    return answer_question(request.question)
