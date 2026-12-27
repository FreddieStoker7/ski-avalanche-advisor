from datetime import date
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from ski_avalanche_warning_app.bulletin import (
    MAX_BULLETIN_BYTES, PARIS, AvalancheProblems, BulletinError, CleanText, Danger, Location,
    NewSnow, OptionalLevel, OptionalText, ParisDateTime, Slopes, SnowDepths, XmlBool,
    read_bulletin_xml,
)
from ski_avalanche_warning_app.models import ASPECT_ORDER

FIXTURES = Path(__file__).parent / "fixtures" / "bulletins"
LATEST = "Oisans_20261216160400"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / f"{name}.xml").read_bytes()


def doc(body: str) -> bytes:
    return f'<BULLETINS_NEIGE_AVALANCHE ID="15">{body}</BULLETINS_NEIGE_AVALANCHE>'.encode()


def test_reader_gives_plain_strings_from_kept_sections() -> None:
    data = read_bulletin_xml(fixture_bytes(LATEST))
    assert (data["ID"], data["MASSIF"], data["DATEDIFFUSION"]) == ("15", "Oisans", "2026-12-16T16:04:00")
    assert data["CARTOUCHERISQUE"]["RISQUE"]["LOC1"] == "<2200"
    assert data["CARTOUCHERISQUE"]["AVIS"] == ""
    assert data["STABILITE"]["SitAvalTyp"] == {"SAT1": "2", "SAT2": ""}
    assert data["ENNEIGEMENT"]["NIVEAU"][0] == {"ALTI": "1500", "N": "5", "S": "0"}
    assert len(data["ENNEIGEMENT"]["NIVEAU"]) == 3 and len(data["NEIGEFRAICHE"]["NEIGE24H"]) == 6
    assert data["METEO"]["COMMENTAIRE"].startswith("Voile nuageux")
    assert "BSH" not in data and "TexteMeta" not in data


def test_reader_keeps_a_single_row_as_a_list() -> None:
    data = read_bulletin_xml(doc('<ENNEIGEMENT DATE="d"><NIVEAU ALTI="1500" N="1" S="0"/></ENNEIGEMENT>'))
    assert data["ENNEIGEMENT"]["NIVEAU"] == [{"ALTI": "1500", "N": "1", "S": "0"}]


@pytest.mark.parametrize("body", [
    '<CARTOUCHERISQUE><RISQUE RISQUE1="1"/><RISQUE RISQUE1="5"/></CARTOUCHERISQUE>',
    "<QUALITE><TEXTE>a</TEXTE></QUALITE><QUALITE><TEXTE>b</TEXTE></QUALITE>",
])
def test_reader_refuses_a_repeated_element(body: str) -> None:
    with pytest.raises(BulletinError, match="RISQUE|QUALITE"):
        read_bulletin_xml(doc(body))


@pytest.mark.parametrize("xml", [
    b'<?xml version="1.0"?><!DOCTYPE BULLETINS_NEIGE_AVALANCHE [<!ELEMENT BULLETINS_NEIGE_AVALANCHE ANY>]><BULLETINS_NEIGE_AVALANCHE/>',
    b'<?xml version="1.0"?><!DOCTYPE BULLETINS_NEIGE_AVALANCHE [<!ENTITY e "x">]><BULLETINS_NEIGE_AVALANCHE>&e;</BULLETINS_NEIGE_AVALANCHE>',
    b"<BULLETINS_NEIGE_AVALANCHE><QUALITE></BULLETINS_NEIGE_AVALANCHE>",
    b"",                                            # empty response body
    b'{"error": "unauthorized"}',                   # JSON error page
    b"<html><body>Maintenance</body></html>",        # HTML error page
    b"<Bulletins><BRA/></Bulletins>",                # the 2020 format
])
def test_reader_refuses_what_is_not_a_bulletin(xml: bytes) -> None:
    with pytest.raises(BulletinError):
        read_bulletin_xml(xml)


def test_reader_refuses_oversized_input() -> None:
    with pytest.raises(BulletinError, match="too large"):
        read_bulletin_xml(doc(" " * MAX_BULLETIN_BYTES))


def test_text_is_stripped_with_line_breaks_unified() -> None:
    assert TypeAdapter(CleanText).validate_python("  Départs\r\nspontanés \r") == "Départs\nspontanés"
    assert TypeAdapter(OptionalText).validate_python(" \r\n ") is None
    with pytest.raises(ValidationError):
        TypeAdapter(CleanText).validate_python("   ")


@pytest.mark.parametrize(("raw", "value"), [("true", True), ("false", False)])
def test_xml_bool_reads_true_and_false(raw: str, value: bool) -> None:
    assert TypeAdapter(XmlBool).validate_python(raw) is value


@pytest.mark.parametrize("raw", ["yes", "True", "1", ""])
def test_xml_bool_refuses_anything_else(raw: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(XmlBool).validate_python(raw)


def test_times_are_french_local_time() -> None:
    issued = TypeAdapter(ParisDateTime).validate_python("2026-12-16T16:04:00")
    assert issued.tzinfo == PARIS and issued.utcoffset().total_seconds() == 3600


def test_blank_level_is_no_value_and_out_of_scale_refused() -> None:
    assert TypeAdapter(OptionalLevel).validate_python("") is None
    for raw in ("0", "6", "x"):
        with pytest.raises(ValidationError):
            TypeAdapter(OptionalLevel).validate_python(raw)


SPLIT = {  # the RISQUE attributes of 16 Dec 2026
    "RISQUE1": "1", "EVOLURISQUE1": "", "LOC1": "<2200", "ALTITUDE": "2200",
    "RISQUE2": "2", "EVOLURISQUE2": "", "LOC2": ">2200", "RISQUEMAXI": "2",
    "COMMENTAIRE": "Au-dessus de 2200m indice de risque limité, plus bas indice faible.",
    "RISQUEMAXIJ2": "3", "DATE_RISQUE_J2": "2026-12-18T00:00:00",
}
NO_SPLIT = SPLIT | {  # one band, 3 rising to 4, like 10 Dec 2023
    "RISQUE1": "3", "EVOLURISQUE1": "4", "LOC1": "", "ALTITUDE": "", "RISQUE2": "", "LOC2": "", "RISQUEMAXI": "4",
}
AREA = SPLIT | {"LOC1": "E", "ALTITUDE": "", "LOC2": "O"}  # invented: no real Oisans bulletin splits by area


@pytest.mark.parametrize(("attrs", "loc1", "loc2"), [
    (NO_SPLIT, None, None),
    (SPLIT, Location(side="below", altitude_m=2200), Location(side="above", altitude_m=2200)),
    (AREA, Location(side="E"), Location(side="O")),
    (AREA | {"LOC1": "S", "LOC2": "N"}, Location(side="S"), Location(side="N")),
])
def test_your_turn_1_reads_locations(attrs: dict, loc1: Location | None, loc2: Location | None) -> None:
    danger = Danger.model_validate(attrs)
    assert (danger.location1, danger.location2) == (loc1, loc2)


@pytest.mark.parametrize("bad", ["W", "e", "<", "<abc", "<0", "=2200", "2200", "below"])
def test_your_turn_1_refuses_unknown_locations(bad: str) -> None:
    with pytest.raises(ValidationError, match="LOC1"):
        Danger.model_validate(SPLIT | {"LOC1": bad})


@pytest.mark.parametrize("attrs", [SPLIT, NO_SPLIT, SPLIT | {"EVOLURISQUE2": "3", "RISQUEMAXI": "3"}])
def test_your_turn_2_accepts_the_true_highest_level(attrs: dict) -> None:
    assert Danger.model_validate(attrs).max_level == int(attrs["RISQUEMAXI"])


@pytest.mark.parametrize("attrs", [
    SPLIT | {"RISQUEMAXI": "1"},     # below band 2's level
    SPLIT | {"RISQUEMAXI": "3"},     # above every band
    NO_SPLIT | {"RISQUEMAXI": "3"},  # misses the rise to 4 during the day
    SPLIT | {"EVOLURISQUE1": "3"},   # band 1 rises to 3, RISQUEMAXI still says 2
])
def test_your_turn_2_refuses_a_wrong_highest_level(attrs: dict) -> None:
    with pytest.raises(ValidationError, match="RISQUEMAXI"):
        Danger.model_validate(attrs)


def test_danger_fields_from_the_latest_bulletin() -> None:
    d = Danger.model_validate(SPLIT)
    assert (d.level1, d.later_level1, d.level2, d.later_level2) == (1, None, 2, None)
    assert (d.split, d.altitude_m, d.max_level) == ("altitude", 2200, 2)
    assert d.wording == "Au-dessus de 2200m indice de risque limité, plus bas indice faible."
    assert (d.next_day_max_level, d.next_day_date) == (3, date(2026, 12, 18))
    assert (d.band1_highest, d.band2_highest) == (1, 2)


def test_danger_without_a_split() -> None:
    d = Danger.model_validate(NO_SPLIT)
    assert (d.split, d.level2, d.altitude_m, d.band1_highest, d.band2_highest) == ("none", None, None, 4, None)


def test_danger_split_by_area() -> None:
    d = Danger.model_validate(AREA)
    assert (d.split, d.altitude_m) == ("area", None)


@pytest.mark.parametrize("attr", ["RISQUE1", "RISQUE2", "RISQUEMAXI", "RISQUEMAXIJ2"])
@pytest.mark.parametrize("value", ["0", "6", "x"])
def test_danger_level_outside_the_scale_refused(attr: str, value: str) -> None:
    with pytest.raises(ValidationError, match=attr):
        Danger.model_validate(SPLIT | {attr: value})


def test_danger_missing_attribute_refused() -> None:
    with pytest.raises(ValidationError, match="COMMENTAIRE"):
        Danger.model_validate({k: v for k, v in SPLIT.items() if k != "COMMENTAIRE"})


@pytest.mark.parametrize("attrs", [
    NO_SPLIT | {"RISQUE2": "2"},                   # a second band without a split
    NO_SPLIT | {"ALTITUDE": "2200"},
    NO_SPLIT | {"LOC2": ">2200"},
    SPLIT | {"LOC1": ">2200", "LOC2": "<2200"},    # bands the wrong way round
    SPLIT | {"ALTITUDE": "2000"},                  # altitude disagrees with LOC
    SPLIT | {"RISQUE2": "", "RISQUEMAXI": "1"},    # an altitude split with one band
    SPLIT | {"LOC2": "N"},                         # altitude mixed with area
    AREA | {"ALTITUDE": "2200"},
    AREA | {"LOC1": "O", "LOC2": "E"},             # area letters in the wrong places
])
def test_danger_bad_split_refused(attrs: dict) -> None:
    with pytest.raises(ValidationError, match="split"):
        Danger.model_validate(attrs)


ALL_TRUE = {aspect: "true" for aspect in ASPECT_ORDER} | {"COMMENTAIRE": ""}
problems = TypeAdapter(AvalancheProblems)


def test_slopes_true_aspects_in_compass_order() -> None:
    s = Slopes.model_validate(ALL_TRUE | {"S": "false", "NE": "false", "COMMENTAIRE": " en altitude "})
    assert (s.riskiest_aspects, s.comment) == (["N", "E", "SE", "SW", "W", "NW"], "en altitude")


def test_slopes_none_marked() -> None:
    s = Slopes.model_validate({aspect: "false" for aspect in ASPECT_ORDER} | {"COMMENTAIRE": ""})
    assert (s.riskiest_aspects, s.comment) == ([], None)


@pytest.mark.parametrize("value", ["yes", "True", "1", ""])
def test_slopes_only_true_or_false(value: str) -> None:
    with pytest.raises(ValidationError, match="SE"):
        Slopes.model_validate(ALL_TRUE | {"SE": value})


def test_slopes_missing_aspect_refused() -> None:
    with pytest.raises(ValidationError, match="NW"):
        Slopes.model_validate({k: v for k, v in ALL_TRUE.items() if k != "NW"})


@pytest.mark.parametrize(("sat", "names"), [
    ({"SAT1": "2", "SAT2": ""}, ["Wind-drifted snow"]),
    ({"SAT1": "4", "SAT2": "5"}, ["Wet snow", "Gliding snow"]),
    ({"SAT1": "1", "SAT2": "3"}, ["New snow", "Persistent weak layers"]),
    ({"SAT1": "6", "SAT2": ""}, ["No distinct avalanche problem"]),
])
def test_problem_codes_named(sat: dict, names: list[str]) -> None:
    assert problems.validate_python(sat) == names


@pytest.mark.parametrize("sat", [
    {"SAT1": "", "SAT2": ""}, {"SAT1": "7", "SAT2": ""}, {"SAT1": "2", "SAT2": "0"}, {"SAT2": "2"},
])
def test_unknown_problem_codes_refused(sat: dict) -> None:
    with pytest.raises(ValidationError, match="SAT"):
        problems.validate_python(sat)


DEPTHS = {"DATE": "2026-12-16T00:00:00", "LimiteSud": "1600", "LimiteNord": "1500",
          "NIVEAU": [{"ALTI": "1500", "N": "5", "S": "0"}, {"ALTI": "2000", "N": "65", "S": "30"}]}


def test_snow_depths_read() -> None:
    d = SnowDepths.model_validate(DEPTHS)
    assert (d.measured_on, d.snow_line_south_m, d.snow_line_north_m) == (date(2026, 12, 16), 1600, 1500)
    assert [(r.altitude_m, r.north_cm, r.south_cm) for r in d.rows] == [(1500, 5, 0), (2000, 65, 30)]


def test_negative_snow_depth_refused() -> None:
    with pytest.raises(ValidationError):
        SnowDepths.model_validate(DEPTHS | {"NIVEAU": [{"ALTI": "1500", "N": "-1", "S": "0"}]})


SIX_DAYS = [("0", "0"), ("0", "1"), ("0", "0"), ("0", "0"), ("0", "0"), ("0", "2")]


def new_snow(days: list[tuple[str, str]]) -> dict:
    return {"ALTITUDESS": "1800", "NEIGE24H": [
        {"DATE": f"2026-12-{13 + i}T00:00:00", "SS24Min": lo, "SS24Max": hi, "RR24": "0"}
        for i, (lo, hi) in enumerate(days)]}


def test_new_snow_read_and_last_two_days_are_forecasts() -> None:
    ns = NewSnow.model_validate(new_snow(SIX_DAYS))
    assert ns.altitude_m == 1800
    assert [(d.day.day, d.min_cm, d.max_cm, d.forecast) for d in ns.days] == [
        (13, 0, 0, False), (14, 0, 1, False), (15, 0, 0, False),
        (16, 0, 0, False), (17, 0, 0, True), (18, 0, 2, True)]


def test_new_snow_blank_is_no_value() -> None:
    first = NewSnow.model_validate(new_snow([("0", "")] + SIX_DAYS[1:])).days[0]
    assert (first.min_cm, first.max_cm) == (0, None)


def test_new_snow_min_above_max_refused() -> None:
    with pytest.raises(ValidationError, match="SS24Min"):
        NewSnow.model_validate(new_snow([("5", "2")] + SIX_DAYS[1:]))


@pytest.mark.parametrize("count", [5, 7])
def test_new_snow_needs_six_days(count: int) -> None:
    with pytest.raises(ValidationError, match="NEIGE24H"):
        NewSnow.model_validate(new_snow((SIX_DAYS * 2)[:count]))
