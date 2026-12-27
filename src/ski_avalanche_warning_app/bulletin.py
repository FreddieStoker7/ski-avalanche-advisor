"""Read Météo-France's avalanche bulletin (BRA) for the Oisans massif.

Bulletin data: Météo-France, reused under Licence Ouverte 2.0.

Reading happens in two steps:
- read_bulletin_xml turns the XML into plain dicts of strings, and nothing more;
- Pydantic models convert and check every value, finding each by its XML name.

Anything unexpected is refused rather than guessed: a wrong danger rating on the
page is worse than none.
"""

from datetime import date, datetime
from typing import Annotated, Any, Literal, Self
from xml.etree.ElementTree import Element

import defusedxml.ElementTree as SafeET
from pydantic import (
    AfterValidator,
    AliasPath,
    BaseModel,
    BeforeValidator,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    computed_field,
    field_validator,
    model_validator,
)
from zoneinfo import ZoneInfo

from ski_avalanche_warning_app.models import ASPECT_ORDER, Aspect, DangerSummary

OISANS_MASSIF_ID = 15
MAX_BULLETIN_BYTES = 1_000_000  # real bulletins are about 15 KB
PARIS = ZoneInfo("Europe/Paris")

ROOT_TAG = "BULLETINS_NEIGE_AVALANCHE"  # the format used since November 2023
# The root's children that the models read. Everything else (the 7-day history
# BSH, the boilerplate TexteMeta, …) is skipped.
SECTIONS = ("CARTOUCHERISQUE", "STABILITE", "QUALITE", "ENNEIGEMENT", "NEIGEFRAICHE", "METEO")
# Rows that repeat. They are always lists, even when a section has only one.
REPEATED_TAGS = frozenset({"NIVEAU", "NEIGE24H", "ECHEANCE"})
# Kept sections nest about 2 levels deep; anything far deeper is not a bulletin.
MAX_DEPTH = 10


class BulletinError(ValueError):
    """The input is not a bulletin this app can read."""


def read_bulletin_xml(xml: bytes) -> dict[str, Any]:
    """Turn bulletin XML into plain dicts of strings: the root's attributes plus its kept sections.

    Values are returned exactly as written; the models do all converting and checking.
    """
    if len(xml) > MAX_BULLETIN_BYTES:
        raise BulletinError(
            f"bulletin too large: {len(xml):,} bytes, the limit is {MAX_BULLETIN_BYTES:,}"
        )
    try:
        # forbid_dtd: real bulletins have no DTD, and refusing one blocks entity tricks.
        root = SafeET.fromstring(xml, forbid_dtd=True)
    except (SafeET.ParseError, ValueError, LookupError) as err:
        # ValueError covers defusedxml's refusals and unsupported encodings;
        # LookupError an encoding name Python doesn't know.
        raise BulletinError(f"not readable XML: {err}") from err
    if root.tag != ROOT_TAG:
        raise BulletinError(
            f"not a current-format bulletin: the root element is <{root.tag}>, not <{ROOT_TAG}>"
        )
    data: dict[str, Any] = dict(root.attrib)
    for tag in SECTIONS:
        found = root.findall(tag)  # direct children only: BSH holds its own METEO
        if len(found) > 1:
            raise BulletinError(f"<{tag}> appears {len(found)} times in the bulletin")
        if found:
            data[tag] = _element_to_dict(found[0])
    return data


def _element_to_dict(element: Element, depth: int = 0) -> dict[str, Any]:
    if depth > MAX_DEPTH:
        raise BulletinError(f"<{element.tag}> is nested too deeply for a bulletin")
    grouped: dict[str, list[Any]] = {}
    for child in element:
        value = (
            _element_to_dict(child, depth + 1) if child.attrib or len(child) else (child.text or "")
        )
        grouped.setdefault(child.tag, []).append(value)
    result: dict[str, Any] = dict(element.attrib)
    for tag, values in grouped.items():
        if tag in result:  # also an attribute: keep both, so neither passes as the one value
            values = [result[tag], *values]
        # Any name given more than once becomes a list. A list is never valid text or a
        # section, so a repeated field the models read is refused, while a repeated element
        # Météo-France adds one day is simply ignored.
        result[tag] = values if tag in REPEATED_TAGS or len(values) > 1 else values[0]
    return result


# Field types. Each turns the XML's strings into checked values.


def _clean_text(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\r\n", "\n").replace("\r", "\n").strip()
    return value


def _clean_optional_text(value: Any) -> Any:
    value = _clean_text(value)
    return None if value == "" else value


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None
    return value


def _xml_bool(value: Any) -> bool:
    # Stricter than Pydantic's own bool, which would also accept "yes", "1" or "on".
    if value == "true":
        return True
    if value == "false":
        return False
    raise ValueError(f"expected 'true' or 'false', got {value!r}")


def _day_part(value: Any) -> Any:
    # Day fields are written as datetimes, usually at midnight but sometimes at 06:00
    # (the snow table on 10 Dec 2023). The time doesn't change which day is meant.
    if isinstance(value, str) and "T" in value:
        return datetime.fromisoformat(value).date()
    return value


def _in_paris(value: datetime) -> datetime:
    # The bulletin writes French local time without an offset.
    if value.tzinfo is None:
        return value.replace(tzinfo=PARIS)
    return value.astimezone(PARIS)


# Text kept exactly as written, apart from surrounding spaces and line-break style.
CleanText = Annotated[str, StringConstraints(min_length=1), BeforeValidator(_clean_text)]
# The same, but blank text means "nothing given".
OptionalText = Annotated[str | None, BeforeValidator(_clean_optional_text)]
XmlBool = Annotated[bool, BeforeValidator(_xml_bool)]
ParisDateTime = Annotated[datetime, AfterValidator(_in_paris)]
# A day, from a date or a datetime at any time of that day.
XmlDay = Annotated[date, BeforeValidator(_day_part)]
# The European avalanche danger scale: 1 Low … 5 Very high.
DangerLevel = Annotated[int, Field(ge=1, le=5)]
OptionalLevel = Annotated[DangerLevel | None, BeforeValidator(_blank_to_none)]
OptionalPositiveInt = Annotated[PositiveInt | None, BeforeValidator(_blank_to_none)]
OptionalNonNegativeInt = Annotated[NonNegativeInt | None, BeforeValidator(_blank_to_none)]


# The danger rating (<RISQUE>)


class Location(BaseModel):
    """Where a danger band applies: below or above an altitude, or one side of the massif."""

    # below / above an altitude; or an area: E (east), S (south), O (ouest, west), N (north)
    side: Literal["below", "above", "E", "S", "O", "N"]
    altitude_m: PositiveInt | None = None


class Danger(BaseModel):
    """The danger rating: one band, or two bands split by altitude or by area.

    Band 1 is the lower slopes (or E/S side), band 2 the upper slopes (or O/N side).
    """

    level1: DangerLevel = Field(validation_alias="RISQUE1")
    later_level1: OptionalLevel = Field(validation_alias="EVOLURISQUE1")  # change during the day
    location1: Location | None = Field(validation_alias="LOC1")
    altitude_m: OptionalPositiveInt = Field(validation_alias="ALTITUDE")
    level2: OptionalLevel = Field(validation_alias="RISQUE2")
    later_level2: OptionalLevel = Field(validation_alias="EVOLURISQUE2")
    location2: Location | None = Field(validation_alias="LOC2")
    max_level: DangerLevel = Field(validation_alias="RISQUEMAXI")
    wording: CleanText = Field(validation_alias="COMMENTAIRE")
    next_day_max_level: DangerLevel = Field(validation_alias="RISQUEMAXIJ2")
    next_day_date: XmlDay = Field(validation_alias="DATE_RISQUE_J2")

    @field_validator("location1", "location2", mode="before")
    @classmethod
    def read_location(cls, value: str) -> Location | dict | None:
        """Read LOC1 or LOC2: "" (no split), "<2200", ">2200", or an area letter E, S, O or N."""
        if not isinstance(value, str):
            raise ValueError("expected the location as text")
        if value == "":
            return None  # a single band: no split
        if value.startswith("<"):
            return {"side": "below", "altitude_m": value[1:]}
        if value.startswith(">"):
            return {"side": "above", "altitude_m": value[1:]}
        if value in ("E", "S", "O", "N"):
            return {"side": value}
        raise ValueError(f"unknown location {value!r}")

    @model_validator(mode="after")
    def check_levels_agree(self) -> Self:
        """Refuse a bulletin whose RISQUEMAXI is not the highest level among its bands."""
        levels = [
            level
            for level in (self.level1, self.later_level1, self.level2, self.later_level2)
            if level is not None
        ]
        if self.max_level != max(levels):
            raise ValueError(f"RISQUEMAXI is {self.max_level} but the bands reach {max(levels)}")
        return self

    @computed_field
    @property
    def split(self) -> Literal["none", "altitude", "area"]:
        """How the massif is divided between the two bands."""
        if self.location1 is None:
            return "none"
        if self.location1.side in ("below", "above"):
            return "altitude"
        return "area"

    @property
    def band1_highest(self) -> int:
        """Band 1's level, or its later level if the danger rises during the day."""
        return max(self.level1, self.later_level1 or self.level1)

    @property
    def band2_highest(self) -> int | None:
        """The same for band 2; None when there is only one band."""
        if self.level2 is None:
            return None
        return max(self.level2, self.later_level2 or self.level2)

    @model_validator(mode="after")
    def _check_split(self) -> Self:
        """The bands, locations and altitude must form one of the three shapes the format allows."""
        if self.split == "none":
            extras = {
                "RISQUE2": self.level2, "EVOLURISQUE2": self.later_level2,
                "LOC2": self.location2, "ALTITUDE": self.altitude_m,
            }
            given = [name for name, value in extras.items() if value is not None]
            if given:
                raise ValueError(f"no split (LOC1 is empty), so {', '.join(given)} must be empty too")
        elif self.split == "altitude":
            altitude = self.altitude_m
            if (
                altitude is None
                or self.level2 is None
                or self.location1 != Location(side="below", altitude_m=altitude)
                or self.location2 != Location(side="above", altitude_m=altitude)
            ):
                raise ValueError(
                    "an altitude split needs ALTITUDE, LOC1 '<ALTITUDE', LOC2 '>ALTITUDE' and RISQUE2"
                )
        elif (
            self.altitude_m is not None
            or self.level2 is None
            or self.location1.side not in ("E", "S")
            or self.location2 is None
            or self.location2.side not in ("O", "N")
        ):
            raise ValueError("an area split needs LOC1 'E' or 'S', LOC2 'O' or 'N', RISQUE2 and an empty ALTITUDE")
        return self


# The riskiest slopes (<PENTE>)


class Slopes(BaseModel):
    """Which compass-facing slopes the bulletin marks as riskiest."""

    n: XmlBool = Field(validation_alias="N")
    ne: XmlBool = Field(validation_alias="NE")
    e: XmlBool = Field(validation_alias="E")
    se: XmlBool = Field(validation_alias="SE")
    s: XmlBool = Field(validation_alias="S")
    sw: XmlBool = Field(validation_alias="SW")
    w: XmlBool = Field(validation_alias="W")
    nw: XmlBool = Field(validation_alias="NW")
    comment: OptionalText = Field(validation_alias="COMMENTAIRE")

    @computed_field
    @property
    def riskiest_aspects(self) -> list[Aspect]:
        return [aspect for aspect in ASPECT_ORDER if getattr(self, aspect.lower())]


# The avalanche problems (<SitAvalTyp>), with their European (EAWS) English names.
# Code order from Météo-France's Guide avalanche 2025, p. 13.

AvalancheProblem = Literal[
    "New snow",
    "Wind-drifted snow",
    "Persistent weak layers",
    "Wet snow",
    "Gliding snow",
    "No distinct avalanche problem",  # not the same as "safe"
]
AVALANCHE_PROBLEMS: dict[str, AvalancheProblem] = {
    "1": "New snow",
    "2": "Wind-drifted snow",
    "3": "Persistent weak layers",
    "4": "Wet snow",
    "5": "Gliding snow",
    "6": "No distinct avalanche problem",
}


def _problems_from_codes(value: Any) -> list[str]:
    if not isinstance(value, dict):
        raise ValueError("expected the SitAvalTyp attributes SAT1 and SAT2")
    first, second = value.get("SAT1", ""), value.get("SAT2", "")
    if not isinstance(first, str) or not isinstance(second, str):
        raise ValueError("expected SAT1 and SAT2 as text")
    if first not in AVALANCHE_PROBLEMS:
        raise ValueError(f"SAT1 must be an avalanche problem code 1-6, got {first!r}")
    if second and second not in AVALANCHE_PROBLEMS:
        raise ValueError(f"SAT2 must be empty or an avalanche problem code 1-6, got {second!r}")
    return [AVALANCHE_PROBLEMS[code] for code in (first, second) if code]


AvalancheProblems = Annotated[
    list[AvalancheProblem],
    BeforeValidator(_problems_from_codes),
    Field(min_length=1, max_length=2),
]


# Snow depths (<ENNEIGEMENT>) and new snow (<NEIGEFRAICHE>)


class SnowDepthRow(BaseModel):
    altitude_m: PositiveInt = Field(validation_alias="ALTI")
    north_cm: NonNegativeInt = Field(validation_alias="N")
    south_cm: NonNegativeInt = Field(validation_alias="S")


class SnowDepths(BaseModel):
    """Snow on the ground, measured the day the bulletin was written."""

    measured_on: XmlDay = Field(validation_alias="DATE")
    # The altitude from which the snow cover is continuous, on south and north slopes.
    snow_line_south_m: NonNegativeInt = Field(validation_alias="LimiteSud")
    snow_line_north_m: NonNegativeInt = Field(validation_alias="LimiteNord")
    rows: list[SnowDepthRow] = Field(validation_alias="NIVEAU", min_length=1)


class NewSnowDay(BaseModel):
    """New snow over 24 hours. A blank min or max means Météo-France gave no figure."""

    day: XmlDay = Field(validation_alias="DATE")
    min_cm: OptionalNonNegativeInt = Field(validation_alias="SS24Min")
    max_cm: OptionalNonNegativeInt = Field(validation_alias="SS24Max")
    forecast: bool = False  # set by NewSnow: true for a forecast, false for a measurement

    @model_validator(mode="after")
    def _min_not_above_max(self) -> Self:
        if self.min_cm is not None and self.max_cm is not None and self.min_cm > self.max_cm:
            raise ValueError(f"SS24Min {self.min_cm} is more than SS24Max {self.max_cm}")
        return self


class NewSnow(BaseModel):
    """Six days of new snow at one altitude: 4 measured, then 2 forecast."""

    altitude_m: PositiveInt = Field(validation_alias="ALTITUDESS")
    days: list[NewSnowDay] = Field(validation_alias="NEIGE24H", min_length=6, max_length=6)

    @model_validator(mode="after")
    def _mark_forecasts(self) -> Self:
        # The format guide: "4 analyses + 2 prévisions".
        for day in self.days[-2:]:
            day.forecast = True
        return self


# The whole bulletin


def _must_be_oisans(value: int) -> int:
    if value != OISANS_MASSIF_ID:
        raise ValueError(f"massif ID {value} is not Oisans ({OISANS_MASSIF_ID})")
    return value


def _in(*path: str) -> AliasPath:
    return AliasPath(*path)


class Bulletin(BaseModel):
    """One Oisans avalanche bulletin, checked. French text is kept as Météo-France wrote it."""

    massif_id: Annotated[int, AfterValidator(_must_be_oisans)] = Field(validation_alias="ID")
    massif_name: CleanText = Field(validation_alias="MASSIF")
    issued_at: ParisDateTime = Field(validation_alias="DATEDIFFUSION")  # the real issue time
    valid_until: ParisDateTime = Field(validation_alias="DATEVALIDITE")
    amended: XmlBool = Field(validation_alias="AMENDEMENT")  # a correction of an earlier bulletin

    danger: Danger = Field(validation_alias=_in("CARTOUCHERISQUE", "RISQUE"))
    slopes: Slopes = Field(validation_alias=_in("CARTOUCHERISQUE", "PENTE"))
    summary_text: CleanText = Field(validation_alias=_in("CARTOUCHERISQUE", "RESUME"))
    # The format guide says RESUME will replace these two, so they may disappear.
    skier_triggered_text: OptionalText = Field(
        default=None, validation_alias=_in("CARTOUCHERISQUE", "ACCIDENTEL")
    )
    natural_text: OptionalText = Field(default=None, validation_alias=_in("CARTOUCHERISQUE", "NATUREL"))
    next_day_label: CleanText = Field(validation_alias=_in("CARTOUCHERISQUE", "RisqueJ2"))
    next_day_text: CleanText = Field(validation_alias=_in("CARTOUCHERISQUE", "CommentaireRisqueJ2"))
    high_risk_notice: OptionalText = Field(validation_alias=_in("CARTOUCHERISQUE", "AVIS"))
    vigilance: OptionalText = Field(validation_alias=_in("CARTOUCHERISQUE", "VIGILANCE"))

    avalanche_problems: AvalancheProblems = Field(validation_alias=_in("STABILITE", "SitAvalTyp"))
    # A heading, only given since the 2024-25 winter. TEXTE starts with it when present.
    stability_title: OptionalText = Field(default=None, validation_alias=_in("STABILITE", "TITRE"))
    stability_text: CleanText = Field(validation_alias=_in("STABILITE", "TEXTE"))
    snow_quality_text: CleanText = Field(validation_alias=_in("QUALITE", "TEXTE"))
    weather_text: OptionalText = Field(validation_alias=_in("METEO", "COMMENTAIRE"))
    snow_depths: SnowDepths = Field(validation_alias="ENNEIGEMENT")
    new_snow: NewSnow = Field(validation_alias="NEIGEFRAICHE")

    @computed_field
    @property
    def valid_for(self) -> date:
        """The day the rating applies to."""
        return self.valid_until.date()

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        if self.valid_until <= self.issued_at:
            raise ValueError("DATEVALIDITE must be after DATEDIFFUSION")
        return self

    def danger_summary(self) -> DangerSummary:
        """The at-a-glance rating for the page's badge, taken from this bulletin's own data."""
        above_m = below_m = None
        if self.danger.split == "altitude":
            # An altitude split always has two bands (checked when the bulletin was read).
            below, above = self.danger.band1_highest, self.danger.band2_highest
            if above > below:
                above_m = self.danger.altitude_m
            elif below > above:
                below_m = self.danger.altitude_m
        return DangerSummary(
            level=self.danger.max_level,
            valid_for=self.valid_for,
            riskiest_aspects=self.slopes.riskiest_aspects,
            above_m=above_m,
            below_m=below_m,
        )


def parse_bulletin(xml: bytes) -> Bulletin:
    """Read and check one bulletin, from the archive or the live API.

    Raises BulletinError when the input is not a readable current-format bulletin, and
    pydantic.ValidationError when a field is missing or wrong. Both are ValueErrors.
    """
    return Bulletin.model_validate(read_bulletin_xml(xml))
