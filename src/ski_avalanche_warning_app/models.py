"""Request and response schemas for the /ask endpoint.

These are shaped for the finished app (design doc §5): every answer carries
citations and the disclaimer. Later steps change what fills them, not their shape.
"""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    Field,
    HttpUrl,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)

DISCLAIMER = (
    "This is a learning project, not a safety service. Read the official "
    "Météo-France bulletin and get local advice before going off-piste."
)

# Compass directions a slope can face, in the order they are displayed.
Aspect = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
ASPECT_ORDER: tuple[Aspect, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

# English names of the European (EAWS) avalanche danger levels.
DANGER_LEVEL_NAMES: dict[int, str] = {
    1: "Low",
    2: "Moderate",
    3: "Considerable",
    4: "High",
    5: "Very high",
}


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


class DangerSummary(BaseModel):
    """The at-a-glance rating shown above an answer.

    Filled from the parsed bulletin's own data (step 3), never from the AI's text.
    """

    level: int = Field(ge=1, le=5)  # highest danger level in the bulletin
    valid_for: date  # the day the rating applies to
    riskiest_aspects: list[Aspect] = Field(default_factory=list)
    above_m: int | None = Field(default=None, gt=0)  # danger concentrated above this altitude
    below_m: int | None = Field(default=None, gt=0)  # danger concentrated below this altitude

    @field_validator("riskiest_aspects", mode="after")
    @classmethod
    def _compass_order(cls, value: list[Aspect]) -> list[Aspect]:
        present = set(value)
        return [aspect for aspect in ASPECT_ORDER if aspect in present]

    @model_validator(mode="after")
    def _one_altitude_at_most(self) -> Self:
        if self.above_m is not None and self.below_m is not None:
            raise ValueError("a summary has above_m or below_m, not both")
        return self

    @computed_field
    @property
    def level_name(self) -> str:
        return DANGER_LEVEL_NAMES[self.level]


class AskResponse(BaseModel):
    answer: str
    # None when there is nothing to rate: no bulletin yet, or the advisor declines.
    summary: DangerSummary | None = None
    citations: list[Citation]
    disclaimer: str
