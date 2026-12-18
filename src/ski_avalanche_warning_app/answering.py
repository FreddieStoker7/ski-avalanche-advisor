"""Turning a question into an answer. Both /ask and the page call answer_question."""

from ski_avalanche_warning_app.models import DISCLAIMER, AskResponse, Citation

# Steps 1-2 (walking skeleton and page): a fixed answer. Step 6 replaces this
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


def answer_question(question: str) -> AskResponse:
    """Answer a skier's question about avalanche risk.

    For now this returns the placeholder with no danger summary, because there is
    no bulletin to rate. Step 6 replaces this body; when it does, `summary` must be
    filled from the parsed bulletin (step 3), never from the AI's wording, and stay
    None whenever the advisor declines to answer.
    """
    return AskResponse(
        answer=PLACEHOLDER_ANSWER,
        summary=None,
        citations=[BRA_DATASET],
        disclaimer=DISCLAIMER,
    )
