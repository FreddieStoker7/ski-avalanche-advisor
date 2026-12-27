import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from ski_avalanche_warning_app.bulletin import (
    MAX_BULLETIN_BYTES, PARIS, AvalancheProblems, Bulletin, BulletinError, CleanText, Danger,
    Location, NewSnow, OptionalLevel, OptionalText, ParisDateTime, Slopes, SnowDepths, XmlBool,
    XmlDay,
    parse_bulletin, read_bulletin_xml,
)
from ski_avalanche_warning_app.models import ASPECT_ORDER, DangerSummary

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


def test_reader_refuses_a_repeated_section() -> None:
    with pytest.raises(BulletinError, match="QUALITE"):
        read_bulletin_xml(doc("<QUALITE><TEXTE>a</TEXTE></QUALITE><QUALITE><TEXTE>b</TEXTE></QUALITE>"))


def test_reader_keeps_every_copy_of_a_repeated_element() -> None:
    # A list is never valid text or a section, so a repeated field the models read is
    # refused, while a repeated element Météo-France adds one day is simply ignored.
    data = read_bulletin_xml(doc('<CARTOUCHERISQUE><Lien a="1"/><Lien a="2"/></CARTOUCHERISQUE>'))
    assert data["CARTOUCHERISQUE"]["Lien"] == [{"a": "1"}, {"a": "2"}]


@pytest.mark.parametrize("encoding", ["bogus", "EUC-JP", "utf-32"])
def test_reader_refuses_unusable_encodings(encoding: str) -> None:
    xml = f'<?xml version="1.0" encoding="{encoding}"?><BULLETINS_NEIGE_AVALANCHE ID="15"/>'
    with pytest.raises(BulletinError):
        read_bulletin_xml(xml.encode())


def test_reader_refuses_deep_nesting() -> None:
    body = "<QUALITE>" + "<a>" * 50_000 + "</a>" * 50_000 + "</QUALITE>"
    with pytest.raises(BulletinError, match="nested"):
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


@pytest.mark.parametrize("raw", ["2023-12-10T06:00:00", "2023-12-10T00:00:00", "2023-12-10"])
def test_day_keeps_the_date_whatever_the_time(raw: str) -> None:
    # The snow table's DATE is 06:00 in some real bulletins (10 Dec 2023, 5 May 2024).
    assert TypeAdapter(XmlDay).validate_python(raw) == date(2023, 12, 10)


def test_day_refuses_what_is_not_a_date() -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(XmlDay).validate_python("10 Dec 2023")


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


NEW, WIND, PWL = "New snow", "Wind-drifted snow", "Persistent weak layers"
WET, GLIDE, NO_DISTINCT = "Wet snow", "Gliding snow", "No distinct avalanche problem"
FORT, TRES_FORT = "FORT RISQUE D'AVALANCHE", "TRES FORT RISQUE D'AVALANCHE"


def parse_fixture(name: str) -> Bulletin:
    return parse_bulletin(fixture_bytes(name))


def edited(name: str, *swaps: tuple[bytes, bytes]) -> bytes:
    """A real bulletin with invented changes. Each old text must occur exactly once."""
    xml = fixture_bytes(name)
    for old, new in swaps:
        assert xml.count(old) == 1, old
        xml = xml.replace(old, new)
    return xml


def refusal(xml: bytes) -> str:
    """Parse, expecting a refusal; return the error text (field paths and messages)."""
    with pytest.raises(ValidationError) as excinfo:
        parse_bulletin(xml)
    return str(excinfo.value)


CASES = [  # (file, split, max level, problems, high-risk notice)
    ("Oisans_20231116154057", "altitude", 2, [WIND], None),
    ("Oisans_20231210150813", "none", 4, [WET, WIND], FORT),
    ("Oisans_20240118154046", "altitude", 3, [NEW, WIND], None),
    ("Oisans_20240130152130", "none", 1, [GLIDE], None),
    ("Oisans_20240215154149", "none", 2, [WET, GLIDE], None),
    ("Oisans_20240327163431", "altitude", 4, [WIND, NEW], FORT),
    ("Oisans_20240505160634", "altitude", 3, [WIND, WET], None),
    ("Oisans_20241107151309", "none", 1, [NO_DISTINCT], None),
    ("Oisans_20241216161000", "altitude", 3, [WIND, PWL], None),
    ("Oisans_20241222154900", "none", 4, [NEW, WIND], FORT),
    ("Oisans_20241228151900", "none", 2, [PWL], None),
    ("Oisans_20250109154200", "altitude", 4, [WIND, WET], FORT),
    ("Oisans_20250309155500", "altitude", 2, [NEW, WIND], None),
    ("Oisans_20250310082800", "altitude", 3, [NEW, WIND], None),
    ("Oisans_20250430155300", "none", 2, [WET], None),
    ("Oisans_20251201154800", "altitude", 2, [PWL, WIND], None),
    ("Oisans_20260211155700", "altitude", 5, [NEW, PWL], TRES_FORT),
    ("Oisans_20261210162900", "altitude", 3, [WIND, NEW], None),
    ("Oisans_20261210165900", "altitude", 3, [WIND, NEW], None),
    ("Oisans_20261216160400", "altitude", 2, [WIND], None),
]


def test_cases_cover_every_fixture() -> None:
    assert sorted(p.stem for p in FIXTURES.glob("*.xml")) == [case[0] for case in CASES]


@pytest.mark.parametrize(("name", "split", "max_level", "problems", "notice"), CASES)
def test_every_fixture_parses_as_expected(name, split, max_level, problems, notice) -> None:
    b = parse_fixture(name)
    assert (b.danger.split, b.danger.max_level, b.avalanche_problems, b.high_risk_notice) == (
        split, max_level, problems, notice)
    assert b.vigilance == ("ORANGE" if name == "Oisans_20241222154900" else None)
    assert (b.weather_text is None) == (name in {"Oisans_20241216161000", "Oisans_20250309155500"})
    assert (b.stability_title is None) == (name < "Oisans_20241101")  # TITRE began in 2024-25


def test_latest_bulletin_values() -> None:
    b = parse_fixture(LATEST)
    assert (b.massif_id, b.massif_name, b.amended) == (15, "Oisans", False)
    assert b.issued_at == datetime(2026, 12, 16, 16, 4, tzinfo=PARIS)
    assert b.valid_until == datetime(2026, 12, 17, 18, 0, tzinfo=PARIS)
    assert b.valid_for == date(2026, 12, 17)
    assert (b.danger.level1, b.danger.level2, b.danger.altitude_m) == (1, 2, 2200)
    assert b.danger.wording == "Au-dessus de 2200m indice de risque limité, plus bas indice faible."
    assert (b.danger.next_day_max_level, b.danger.next_day_date) == (3, date(2026, 12, 18))
    assert b.next_day_label == "Indice de risque marqué"
    assert (b.slopes.riskiest_aspects, b.slopes.comment) == (["N", "NE", "E", "SE", "SW", "W", "NW"], None)
    assert b.stability_title == "QUELQUES INSTABILITÉS EN NEIGE VENTÉE DANS LES VERSANTS FROIDS D'ALTITUDE."
    assert b.stability_text.startswith(b.stability_title)
    assert b.summary_text.startswith("Départs spontanés : Peu probables") and "\r" not in b.summary_text
    d = b.snow_depths
    assert (d.measured_on, d.snow_line_south_m, d.snow_line_north_m) == (date(2026, 12, 16), 1600, 1500)
    assert [(r.altitude_m, r.north_cm, r.south_cm) for r in d.rows] == [(1500, 5, 0), (2000, 65, 30), (2500, 120, 80)]
    ns = b.new_snow
    assert ns.altitude_m == 1800
    assert [day.day for day in ns.days] == [date(2026, 12, 13) + timedelta(days=i) for i in range(6)]
    assert [(ns.days[i].min_cm, ns.days[i].max_cm) for i in (1, 5)] == [(0, 1), (0, 2)]


def test_correction_pair() -> None:
    first, fix = parse_fixture("Oisans_20250309155500"), parse_fixture("Oisans_20250310082800")
    assert first.issued_at == datetime(2025, 3, 9, 15, 55, tzinfo=PARIS)
    assert fix.issued_at == datetime(2025, 3, 10, 8, 28, tzinfo=PARIS)
    assert first.valid_until == fix.valid_until == datetime(2025, 3, 10, 18, 0, tzinfo=PARIS)
    assert (first.amended, fix.amended) == (False, True)
    assert (first.danger.level1, first.danger.level2, first.danger.altitude_m) == (1, 2, 2000)
    assert (fix.danger.level1, fix.danger.level2, fix.danger.altitude_m) == (2, 3, 2000)
    assert first.slopes.riskiest_aspects == ["N", "NE", "NW"]
    assert fix.slopes.riskiest_aspects == ["N", "NE", "E", "W", "NW"]


def test_republished_pair_covers_the_same_day() -> None:
    first, again = parse_fixture("Oisans_20261210162900"), parse_fixture("Oisans_20261210165900")
    assert first.valid_for == again.valid_for == date(2026, 12, 11)
    assert first.issued_at < again.issued_at
    assert (first.danger.next_day_max_level, again.danger.next_day_max_level) == (2, 3)


def test_summer_and_winter_time() -> None:
    assert parse_fixture("Oisans_20250430155300").issued_at.utcoffset() == timedelta(hours=2)
    assert parse_fixture(LATEST).issued_at.utcoffset() == timedelta(hours=1)


def test_blank_new_snow_in_a_real_file_is_no_value() -> None:
    day = parse_fixture("Oisans_20241107151309").new_snow.days[0]  # 3 Nov 2024: max left blank
    assert (day.day, day.min_cm, day.max_cm) == (date(2024, 11, 3), 0, None)


def test_reduced_information_bulletin() -> None:
    b = parse_fixture("Oisans_20231116154057")
    assert b.stability_text.startswith("** bulletin élaboré à partir d'informations réduites**")


@pytest.mark.parametrize(("old", "new", "named"), [
    (b' ID="15"', b' ID="16"', "is not Oisans"),
    (b'LOC1="&lt;2200"', b'LOC1="W"', "LOC1"),
    (b'RISQUE1="1"', b'RISQUE1="0"', "RISQUE1"),
    (b'RISQUE2="2"', b'RISQUE2="6"', "RISQUE2"),
    # the 7-day history (BSH) also has RISQUEMAXI attributes, so include LOC2 to pick this one
    (b'LOC2="&gt;2200" RISQUEMAXI="2"', b'LOC2="&gt;2200" RISQUEMAXI="3"', "RISQUEMAXI"),
    (b'S="false"', b'S="maybe"', "PENTE"),
    (b'AMENDEMENT="false"', b'AMENDEMENT="yes"', "AMENDEMENT"),
    (b'DATEVALIDITE="2026-12-17T18:00:00"', b'DATEVALIDITE="2026-12-16T12:00:00"', "DATEVALIDITE"),
])
def test_bad_values_refused_naming_the_field(old: bytes, new: bytes, named: str) -> None:
    assert named in refusal(edited(LATEST, (old, new)))


def test_missing_resume_refused() -> None:
    xml = re.sub(rb"<RESUME>.*?</RESUME>", b"", fixture_bytes(LATEST), flags=re.S)
    assert "RESUME" in refusal(xml)


def test_parse_passes_on_file_errors() -> None:
    with pytest.raises(BulletinError):
        parse_bulletin(b"")


SUMMARIES = [  # (file, level, above_m). No real Oisans bulletin has its lower band higher.
    ("Oisans_20231116154057", 2, 3000), ("Oisans_20231210150813", 4, None),
    ("Oisans_20240118154046", 3, 2000), ("Oisans_20240130152130", 1, None),
    ("Oisans_20240215154149", 2, None), ("Oisans_20240327163431", 4, 2200),
    ("Oisans_20240505160634", 3, 2500), ("Oisans_20241107151309", 1, None),
    ("Oisans_20241216161000", 3, 1800), ("Oisans_20241222154900", 4, None),
    ("Oisans_20241228151900", 2, None), ("Oisans_20250109154200", 4, 2200),
    ("Oisans_20250309155500", 2, 2000), ("Oisans_20250310082800", 3, 2000),
    ("Oisans_20250430155300", 2, None), ("Oisans_20251201154800", 2, 2000),
    ("Oisans_20260211155700", 5, 2000),  # 4 below, 4 rising to 5 above: the rise decides it
    ("Oisans_20261210162900", 3, 1800), ("Oisans_20261210165900", 3, 1800),
    ("Oisans_20261216160400", 2, 2200),
]


def test_your_turn_3_latest_bulletin() -> None:
    assert parse_fixture(LATEST).danger_summary() == DangerSummary(
        level=2, valid_for=date(2026, 12, 17),
        riskiest_aspects=["N", "NE", "E", "SE", "SW", "W", "NW"], above_m=2200)


@pytest.mark.parametrize(("name", "level", "above_m"), SUMMARIES)
def test_your_turn_3_every_fixture(name: str, level: int, above_m: int | None) -> None:
    bulletin = parse_fixture(name)
    s = bulletin.danger_summary()
    assert (s.level, s.valid_for, s.above_m, s.below_m) == (level, bulletin.valid_for, above_m, None)


def test_your_turn_3_below_when_the_lower_band_is_worse() -> None:  # invented: bands swapped
    xml = edited(LATEST, (b'RISQUE1="1"', b'RISQUE1="2"'), (b'RISQUE2="2"', b'RISQUE2="1"'))
    s = parse_bulletin(xml).danger_summary()
    assert (s.level, s.above_m, s.below_m) == (2, None, 2200)


def test_your_turn_3_no_altitude_when_bands_are_equal() -> None:  # invented
    s = parse_bulletin(edited(LATEST, (b'RISQUE1="1"', b'RISQUE1="2"'))).danger_summary()
    assert (s.level, s.above_m, s.below_m) == (2, None, None)


def test_your_turn_3_no_altitude_for_an_area_split() -> None:  # invented
    xml = edited(LATEST, (b'LOC1="&lt;2200" ALTITUDE="2200"', b'LOC1="E" ALTITUDE=""'),
                 (b'LOC2="&gt;2200"', b'LOC2="O"'))
    s = parse_bulletin(xml).danger_summary()
    assert (s.level, s.above_m, s.below_m) == (2, None, None)


def test_your_turn_3_no_slopes_marked() -> None:
    assert parse_fixture("Oisans_20240130152130").danger_summary().riskiest_aspects == []


def test_unknown_repeated_elements_are_ignored() -> None:  # invented addition to the format
    b = parse_bulletin(edited(LATEST, (b"<AVIS/>", b'<AVIS/><Lien href="a"/><Lien href="b"/>')))
    assert b.danger.max_level == 2


def test_repeated_field_refused() -> None:  # invented
    assert "AVIS" in refusal(edited(LATEST, (b"<AVIS/>", b"<AVIS/><AVIS/>")))


def test_location_given_as_an_element_refused() -> None:  # an element where the format has an attribute
    with pytest.raises(ValidationError, match="LOC1"):
        Danger.model_validate(SPLIT | {"LOC1": {"x": "1"}})


@pytest.mark.parametrize("sat", [{"SAT1": {"x": "1"}, "SAT2": ""}, {"SAT1": "2", "SAT2": {"x": "1"}}])
def test_problem_code_given_as_an_element_refused(sat: dict) -> None:
    with pytest.raises(ValidationError, match="SAT"):
        problems.validate_python(sat)
