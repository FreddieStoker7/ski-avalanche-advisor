"""Request and response schemas for the /ask endpoint.

These are shaped for the finished app (design doc §5): every answer carries
citations and the disclaimer. Later steps change what fills them, not their shape.
"""

from datetime import date
from typing import Annotated

from pydantic import BaseModel, HttpUrl, StringConstraints

DISCLAIMER = (
    "This is a learning project, not a safety service. Read the official "
    "Météo-France bulletin and get local advice before going off-piste."
)


class AskRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]


class Citation(BaseModel):
    title: str
    url: HttpUrl
    # The bulletin's publication date. Optional only while the placeholder answer
    # cites a dataset page rather than a dated bulletin; tighten in step 6.
    published: date | None = None


class AskResponse(BaseModel):
    answer: str
    citations: list[Citation]
    disclaimer: str
