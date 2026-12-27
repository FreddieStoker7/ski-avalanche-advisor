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
        "below_m": None,
        "level_name": "Considerable",
    }


def test_below_altitude_kept() -> None:
    assert summary(below_m=2200).below_m == 2200


def test_above_and_below_together_refused() -> None:
    with pytest.raises(ValidationError, match="not both"):
        summary(above_m=2200, below_m=2200)


def test_below_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        summary(below_m=0)
