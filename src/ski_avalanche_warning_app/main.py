"""FastAPI app for the ski and avalanche advisor."""

from fastapi import FastAPI

from ski_avalanche_warning_app.models import (
    DISCLAIMER,
    AskRequest,
    AskResponse,
    Citation,
)

app = FastAPI(
    title="Ski and avalanche advisor",
    description=(
        "Plain-English answers about avalanche risk at Les Deux Alpes (Oisans), "
        "based on Météo-France's avalanche bulletin. " + DISCLAIMER
    ),
    version="0.1.0",
)

# Step 1 (walking skeleton): /ask returns this fixed answer. Step 6 replaces it
# with retrieval from the bulletin index and a grounded answer.
PLACEHOLDER_ANSWER = (
    "Placeholder: the advisor is not yet connected to the Météo-France avalanche "
    "bulletin, so it can't tell you anything about current conditions. "
    "Read the official bulletin for the Oisans massif instead."
)

BRA_DATASET = Citation(
    title="Météo-France avalanche bulletins (BRA) on data.gouv.fr",
    url="https://www.data.gouv.fr/en/datasets/bulletin-destimation-du-risque-davalanche",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask(request: AskRequest) -> AskResponse:
    return AskResponse(
        answer=PLACEHOLDER_ANSWER,
        citations=[BRA_DATASET],
        disclaimer=DISCLAIMER,
    )
