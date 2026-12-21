# Parse the Bulletin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn any current-format Oisans avalanche bulletin into a checked `Bulletin` model, whether it comes from the archive or the live API. The bulletin also gives the danger summary for the badge. A live fetch proves the API key works, and 20 real bulletins serve as tests.

**Architecture:**
- `bulletin.py` reads the XML with defusedxml into plain dicts of strings (`read_bulletin_xml`).
- Pydantic models (`Bulletin`, `Danger` and the section models) convert and check every value, finding each one by its XML name.
- `parse_bulletin` joins the two steps.
- `meteofrance.py` holds the settings, with the key kept as a `SecretStr`, and `fetch_live_bulletin`, which uses httpx.
- Two scripts sit outside the app: one downloads archive files, the other proves the live key works.

**Tech Stack:** Python 3.15, Pydantic 2.14, pydantic-settings 2.16, httpx 0.29, defusedxml 0.7.1, tzdata, pytest 9.

**Spec:** [docs/superpowers/specs/2026-12-18-parse-bulletin-design.md](../specs/2026-12-18-parse-bulletin-design.md), milestone 3 of [docs/design_doc.md](../../design_doc.md).

## Global Constraints

- Work on branch `step-3-parse-bulletin`. Never push. Merging is Freddie's decision.
- **Tasks 4, 10 and 12 are Freddie's.** Tasks 4 and 10 are his "Your turn" coding tasks.
  - The executor never writes their code and never sends a subagent to do them.
  - On reaching one, stop. Tell Freddie it's his turn and which task to open, then wait.
  - When he says he's done: run the task's check, read his code, and tell him in a few plain sentences whether it is right and clear. Suggest changes in words; don't rewrite his code.
  - He commits his own work. Then carry on.
- **Freddie's tests (`test_your_turn_*`) fail on purpose** until he writes their code. The test command that must pass for each task is:
  - Task 3: `uv run pytest -q -k "not your_turn"`
  - Task 9: `uv run pytest -q -k "not your_turn_3 and not your_turn_4"`
  - every other task: `uv run pytest -q`
- **Commits:** mine end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Freddie's have no trailer.
- **Dependencies:**
  - New runtime dependencies: `defusedxml` and `tzdata` only. `tzdata` is my call: it guarantees Europe/Paris on slim containers.
  - Also list `httpx` and `pydantic-settings` as direct dependencies. Both are already locked.
- **Only the current format is accepted:** root `BULLETINS_NEIGE_AVALANCHE`, massif ID 15.
  - Anything unrecognised fails with `BulletinError` (a problem with the file) or `pydantic.ValidationError` (a problem with a field). The field is named by its XML name.
  - No danger value is ever defaulted or guessed.
- **Required or optional:** every attribute and element in the field tables must be present unless marked "may be missing". "Blank → None" means a value that is present but empty becomes None.
- **Text:** strip surrounding whitespace, and turn `\r\n` and `\r` into `\n`. Keep the French exactly as written.
- **Times:** `DATEDIFFUSION` and `DATEVALIDITE` are French local time. They become timezone-aware datetimes in `ZoneInfo("Europe/Paris")`.
- **Avalanche problem names, exactly:**
  1. "New snow"
  2. "Wind-drifted snow"
  3. "Persistent weak layers"
  4. "Wet snow"
  5. "Gliding snow"
  6. "No distinct avalanche problem"
- **The API key:**
  - It lives only in `.env`, which git and Docker both ignore.
  - It never appears in code, tests, logs, error messages, commit messages or chat.
  - Tests use `FAKE_KEY = "test-key-not-real-123"`. They never read `.env` and never touch the network.
- **`/ask` and the live page don't change.** The placeholder keeps `summary=None`.
- **Test bulletins are committed exactly as downloaded.**
- **Names:** the spec leaves names to the builder. Use exactly the names in each task's Interfaces block.

## Review Focus

1. **Input that isn't a bulletin** gives a `BulletinError` with a clear message, never a crash or half a bulletin. That covers an empty body, a JSON or HTML error page, and the 2020 format. Tested in Task 2.
2. **French summer and winter time:** `issued_at` is +02:00 on 30 Apr 2025 and +01:00 on 16 Dec 2026, not a fixed offset. Tested in Task 7.
3. **A blank new-snow value in a real file** reads as no value, never as 0. The example is the max on 3 Nov 2024. Tested in Task 7.
4. **A level-1 bulletin with no slopes marked** (30 Jan 2024) gives a summary with no aspects, so the page shows no slopes line. Freddie's test, written in Task 9.
5. **"Below" with all eight aspects** reads "all aspects below 2,200 m". Tested in Task 8.

---

### Task 1: Download script and the 20 test bulletins

**Files:**
- Create: `scripts/download_bulletins.py`
- Create: `tests/fixtures/bulletins/*.xml` (20 files) and `tests/fixtures/bulletins/README.md`

**Interfaces:**
- Produces: `tests/fixtures/bulletins/<name>.xml` for the 20 names in Step 2. Later tasks read them by name.

The script has no unit tests. It is a dev tool, not part of the app, and it only talks to the network. Running it is the check.

- [ ] **Step 1: Write `scripts/download_bulletins.py`**

  - **Usage:** `uv run python scripts/download_bulletins.py [--dest DIR] ITEM...`. `--dest` defaults to `tests/fixtures/bulletins`.
  - **Each `ITEM` is one of:**
    - a day, `YYYY-MM-DD`: download every Oisans file in that day's folder;
    - an archive file name such as `Oisans_20250310082800`, with or without `.xml`. Match it with `(?i)^oisans_(\d{8})\d{6}(\.xml)?$`. The 8 digits name the folder.

    Anything else gets an error message and counts as a failure.
  - **Folder address:** `https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA/YYYY/MM/DD/xml/`. The folder page is an HTML index. Find the Oisans names in it with `(?i)oisans_\d{14}\.xml`, without repeats and in order.
  - **Requests:** use httpx with `follow_redirects=True`, because every file redirects (302) to OVH storage. Timeout 30 s.
  - **Missing day:** if a day folder is missing (404) or has no Oisans file, say so and skip it. This is not a failure.
  - **Existing file:** if the file is already in `--dest`, print `already have NAME, not overwriting` and skip it.
  - **Saving:** save a file only if its body starts with `<?xml`; otherwise report it as a failure. Write the bytes unchanged.
  - **Exit status:** 1 if anything failed, otherwise 0.

- [ ] **Step 2: Download the 20 test bulletins**

```bash
uv run python scripts/download_bulletins.py \
  Oisans_20231116154057 Oisans_20231210150813 Oisans_20240118154046 Oisans_20240130152130 \
  Oisans_20240215154149 Oisans_20240327163431 Oisans_20240505160634 Oisans_20241107151309 \
  Oisans_20241216161000 Oisans_20241222154900 Oisans_20241228151900 Oisans_20250109154200 \
  Oisans_20250309155500 Oisans_20250310082800 Oisans_20250430155300 Oisans_20251201154800 \
  Oisans_20260211155700 Oisans_20261210162900 Oisans_20261210165900 Oisans_20261216160400
ls tests/fixtures/bulletins/*.xml | wc -l; grep -L 'ID="15"' tests/fixtures/bulletins/*.xml
```
Expected: `20`, and the grep prints nothing.

- [ ] **Step 3: Check the other modes, saving into a scratch folder**

```bash
D=$(mktemp -d); uv run python scripts/download_bulletins.py --dest "$D" \
  2024-05-05 2025-04-03 Oisans_20261216160400 Oisans_20261216160400 nonsense; echo "exit $?"; ls "$D"
```
Expected:
- 5 May 2024 gives both of that day's versions: `Oisans_20240505154406.xml` and `Oisans_20240505160634.xml`.
- 2025-04-03 is reported as skipped.
- The second request for 16 Dec says `already have …`.
- `nonsense` is reported.
- The output ends with `exit 1`.

- [ ] **Step 4: Write `tests/fixtures/bulletins/README.md`**

It says:
- these are real, unchanged Oisans bulletins (BRA) from Météo-France;
- where they come from: the archive at `https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA/` and the dataset page `https://www.data.gouv.fr/en/datasets/bulletin-destimation-du-risque-davalanche`;
- they are reused under [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/);
- they can be downloaded again with `scripts/download_bulletins.py`.

It ends with the spec's "File | Why it's included" table, copied unchanged.

- [ ] **Step 5: Commit**

```bash
git add scripts/download_bulletins.py tests/fixtures/bulletins
git commit -m "Add archive download script and 20 real Oisans bulletins"
```

---

### Task 2: Dependencies, the XML reader and field types

**Files:**
- Modify: `pyproject.toml`, `uv.lock`
- Create: `src/ski_avalanche_warning_app/bulletin.py`
- Test: `tests/test_bulletin.py` (new)

**Interfaces:**
- Produces, in `bulletin.py`:
  - `OISANS_MASSIF_ID = 15`, `MAX_BULLETIN_BYTES = 1_000_000`, `PARIS = ZoneInfo("Europe/Paris")`
  - `class BulletinError(ValueError)`
  - `read_bulletin_xml(xml: bytes) -> dict[str, Any]`
  - Field types, as `Annotated` aliases, used by later tasks:

    | Type | What it accepts |
    |---|---|
    | `CleanText` | text cleaned as in Global Constraints, at least 1 character |
    | `OptionalText` | blank after cleaning → None, otherwise the cleaned text |
    | `XmlBool` | only `"true"` → True and `"false"` → False; anything else is an error (Pydantic's own bool would accept "yes") |
    | `ParisDateTime` | a datetime; a naive one gets `PARIS` attached, an aware one is converted to it |
    | `DangerLevel` | an int from 1 to 5 |
    | `OptionalLevel` | blank → None, otherwise a `DangerLevel` |
    | `OptionalPositiveInt`, `OptionalNonNegativeInt` | blank → None, otherwise the number |

**Reader rules:**
- **Size:** input over `MAX_BULLETIN_BYTES` raises `BulletinError("bulletin too large …")` before parsing.
- **Parsing:** `defusedxml.ElementTree.fromstring(xml, forbid_dtd=True)`. Its exceptions (`defusedxml.DefusedXmlException` and `defusedxml.ElementTree.ParseError`) become `BulletinError`, chained to the original. Never parse with the standard library's XML module directly.
- **Root:** the root tag must be `BULLETINS_NEIGE_AVALANCHE`. Otherwise raise `BulletinError("not a current-format bulletin …")`.
- **Result:** the root's attributes, plus each of these direct children that is present: `CARTOUCHERISQUE`, `STABILITE`, `QUALITE`, `ENNEIGEMENT`, `NEIGEFRAICHE` and `METEO`.
  - Only direct children count: `BSH` has its own `METEO` and `ENNEIGEMENT` elements.
  - Everything else, such as `BSH`, `TexteMeta` and `DateValidite`, is skipped.
- **Converting an element:** the result is a dict of the element's attributes, plus one entry per child:
  - a child with attributes or children of its own becomes a dict, by the same rule;
  - any other child becomes its text, or `""` when empty;
  - children named `NIVEAU`, `NEIGE24H` or `ECHEANCE` always go in a list, even when there is only one;
  - any other name that appears twice under one parent (the root included) raises `BulletinError` naming it.
- **No changes to values:** strings stay exactly as written.

- [ ] **Step 1: Add the dependencies**

Run: `uv add defusedxml tzdata httpx pydantic-settings`, then `uv run python -c "import defusedxml.ElementTree, tzdata, httpx, pydantic_settings"`.
Expected: the import prints nothing. `pyproject.toml` lists the four packages, and `uv.lock` has changed.

- [ ] **Step 2: Write the failing tests in `tests/test_bulletin.py`**

```python
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from ski_avalanche_warning_app.bulletin import (
    MAX_BULLETIN_BYTES, PARIS, BulletinError, CleanText, OptionalLevel, OptionalText,
    ParisDateTime, XmlBool, read_bulletin_xml,
)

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
```

- [ ] **Step 3: Run the tests to check they fail**

Run: `uv run pytest tests/test_bulletin.py -q`
Expected: an ImportError for `ski_avalanche_warning_app.bulletin`, because the module doesn't exist yet.

- [ ] **Step 4: Write `bulletin.py` with the constants, `BulletinError`, the field types and `read_bulletin_xml`**, following the reader rules and the Interfaces block. Its module docstring credits Météo-France.

- [ ] **Step 5: Run the tests to check they pass**

Run: `uv run pytest -q`
Expected: all tests pass, including the 41 from step 2.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/ski_avalanche_warning_app/bulletin.py tests/test_bulletin.py
git commit -m "Add the bulletin XML reader and field types"
```

---

### Task 3: The danger model, ready for Your turn 1 and 2

**Files:**
- Modify: `src/ski_avalanche_warning_app/bulletin.py`
- Test: `tests/test_bulletin.py`

**Interfaces:**
- Produces:
  - `class Location(BaseModel)`, with `side: Literal["below", "above", "E", "S", "O", "N"]` and `altitude_m: PositiveInt | None = None`.
  - `class Danger(BaseModel)`. It reads the attributes of `<RISQUE>`, each through `Field(validation_alias=…)`. Every attribute is required.

    | Field | Type | XML |
    |---|---|---|
    | `level1` | `DangerLevel` | `RISQUE1` |
    | `later_level1` | `OptionalLevel` | `EVOLURISQUE1` |
    | `location1` | `Location \| None` | `LOC1` |
    | `altitude_m` | `OptionalPositiveInt` | `ALTITUDE` |
    | `level2` | `OptionalLevel` | `RISQUE2` |
    | `later_level2` | `OptionalLevel` | `EVOLURISQUE2` |
    | `location2` | `Location \| None` | `LOC2` |
    | `max_level` | `DangerLevel` | `RISQUEMAXI` |
    | `wording` | `CleanText` | `COMMENTAIRE` |
    | `next_day_max_level` | `DangerLevel` | `RISQUEMAXIJ2` |
    | `next_day_date` | `date` | `DATE_RISQUE_J2` |

  - `Danger.read_location`: Freddie's piece 1. It is declared as `@field_validator("location1", "location2", mode="before")` with `@classmethod`, signature `(cls, value: str) -> Location | dict | None`. Its body is `raise NotImplementedError("Your turn 1: see the plan, Task 4")`.
  - `Danger.check_levels_agree`: Freddie's piece 2. It is declared as `@model_validator(mode="after")`, signature `(self) -> Self`. Its body is `return self`, with the comment `# Your turn 2: see the plan, Task 4`.

  Each of the two gets a docstring of one line saying what it must do.

- [ ] **Step 1: Write the setup and Freddie's tests**

Add these to `tests/test_bulletin.py`; later tasks reuse the three setups. From here on, every test step also extends the file's imports as it needs: `date`, `datetime`, `timedelta`, `re`, `httpx` and the new names.

```python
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
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_bulletin.py -q -k your_turn`
Expected: ImportError, because `Danger` doesn't exist yet.

- [ ] **Step 3: Add `Location`, `Danger` and the two stubs** as given in the Interfaces block.

- [ ] **Step 4: Run the tests again**

Run: `uv run pytest -q -k your_turn` and then `uv run pytest -q -k "not your_turn"`
Expected:
- All 19 `your_turn` tests fail with `NotImplementedError: Your turn 1`. The level checks can't run until a `Danger` can be built.
- Everything else passes.

- [ ] **Step 5: Commit**

```bash
git add src/ski_avalanche_warning_app/bulletin.py tests/test_bulletin.py
git commit -m "Add the danger model, ready for Freddie's first two pieces"
```

---

### Task 4: Your turn 1 and 2 (Freddie)

> **Executor:** stop here. Tell Freddie: "Your turn: open the plan at Task 4." Wait until he says he's done.

**Before you start.** Open `src/ski_avalanche_warning_app/bulletin.py` and find `class Danger`. Each field reads one attribute of the bulletin's `<RISQUE>` line. On 16 Dec 2026 that line was:

```xml
<RISQUE RISQUE1="1" LOC1="&lt;2200" ALTITUDE="2200" RISQUE2="2" LOC2="&gt;2200" RISQUEMAXI="2" …/>
```

- `&lt;` and `&gt;` are how XML writes `<` and `>`. Your code sees `<2200` and `>2200`.
- That line means: level 1 below 2,200 m, level 2 above, so the highest level is 2.

#### Your turn 1: read a location

**What:** `read_location` gets the raw text of `LOC1` or `LOC2` and turns it into a `Location`:

| Text | Result |
|---|---|
| `""` | `None`: there is no split |
| `"<2200"` | `Location(side="below", altitude_m=2200)` |
| `">2200"` | `Location(side="above", altitude_m=2200)` |
| `"E"`, `"S"`, `"O"` or `"N"` | `Location(side="E")` and so on: a split by area. `O` is *Ouest*, west. |
| anything else | `raise ValueError(...)` with a message saying what was wrong |

**The idea: a field validator.** This is a function Pydantic calls for a single field.
- With `mode="before"` it gets the raw input, before Pydantic converts it.
- Pydantic then checks whatever you return against the field's type.
- If you raise `ValueError`, Pydantic turns it into a `ValidationError` that names the field.

Here is an example that has nothing to do with bulletins:

```python
class Run(BaseModel):
    length_m: int | None

    @field_validator("length_m", mode="before")
    @classmethod
    def read_length(cls, value: str) -> int | None:
        if value == "":
            return None
        if not value.endswith("m"):
            raise ValueError(f"expected a length like '850m', got {value!r}")
        return value[:-1]  # "850": Pydantic turns it into the int 850

Run(length_m="850m").length_m  # 850
Run(length_m="far")            # ValidationError naming length_m
```

Docs: [field validators](https://docs.pydantic.dev/latest/concepts/validators/#field-validators).

**Where:** `Danger.read_location`. Replace the `raise NotImplementedError` line.

**Check:** `uv run pytest -k your_turn_1`. All 12 tests should pass.

<details><summary>Hint 1</summary>

Deal with `""` first. Then the first character tells you which kind of location it is: `value.startswith("<")`.
</details>
<details><summary>Hint 2</summary>

`value[1:]` is the altitude as text. You don't need `int()`. As in the example, return a dict such as `{"side": "below", "altitude_m": value[1:]}`, and Pydantic builds the `Location` itself. It also refuses `"<abc"` and `"<0"` on its own.
</details>
<details><summary>Hint 3 (nearly the answer)</summary>

```python
if value == "":
    return None
if value.startswith("<"):
    return {"side": "below", "altitude_m": value[1:]}
# the same for ">", then the four area letters
raise ValueError(f"unknown location {value!r}")
```
</details>

#### Your turn 2: the danger levels must agree

**What:** `max_level` (`RISQUEMAXI`) is the bulletin's own statement of its highest level. Check it against the levels it is made from: `level1`, `later_level1`, `level2` and `later_level2`. Any of the last three may be `None`.

If `max_level` isn't the highest of them, refuse the bulletin with a `ValueError` whose message contains `RISQUEMAXI`.

This matters because the badge shows `max_level`. If the file ever contradicts itself, refusing it is safer than showing either number.

**The idea: a model validator.** With `mode="after"`, it runs once every field has been converted, so it can compare fields with each other. It gets `self` and must return `self`.

```python
class LiftPass(BaseModel):
    starts: date
    ends: date

    @model_validator(mode="after")
    def ends_after_start(self) -> Self:
        if self.ends < self.starts:
            raise ValueError("pass ends before it starts")
        return self
```

Docs: [model validators](https://docs.pydantic.dev/latest/concepts/validators/#model-validators).

**Where:** `Danger.check_levels_agree`. For now it just returns `self`.

**Check:** `uv run pytest -k your_turn_2`. All 7 tests should pass. The 3 "accepts" tests already pass after Your turn 1: they check that good bulletins aren't refused.

<details><summary>Hint 1</summary>

Put the four levels in a list and leave out the ones that are `None`.
</details>
<details><summary>Hint 2</summary>

`max()` of that list is the true highest level. Compare it with `self.max_level`.
</details>
<details><summary>Hint 3 (nearly the answer)</summary>

```python
levels = [level for level in (self.level1, ...) if level is not None]
if self.max_level != max(levels):
    raise ValueError(f"RISQUEMAXI is {self.max_level} but the bands reach {max(levels)}")
return self
```
</details>

#### When both pass

1. Run `uv run pytest`. Everything should pass.
2. Commit your work:
   ```bash
   git add src/ski_avalanche_warning_app/bulletin.py
   git commit -m "Read danger band locations and check the levels agree"
   ```
3. Tell Claude "done".

**Executor, after "done":**
- Run `uv run pytest -q`. Expected: everything passes.
- Check that `git status` is clean.
- Read both bodies and check that:
  - every refusal raises `ValueError` with a message naming the bad value;
  - there is no fallback that returns a default, such as a final `return None`;
  - nothing outside the two bodies changed.
- Tell Freddie what you found.

---

### Task 5: Danger field checks, the split check and band helpers

**Files:**
- Modify: `src/ski_avalanche_warning_app/bulletin.py`
- Test: `tests/test_bulletin.py`

**Interfaces:**
- Consumes: `Danger` (with Freddie's pieces), and `SPLIT`, `NO_SPLIT` and `AREA` from the tests.
- Produces, on `Danger`:
  - `split: Literal["none", "altitude", "area"]`, a `@computed_field` property:
    - `location1` None gives `"none"`;
    - side `below` or `above` gives `"altitude"`;
    - otherwise `"area"`.
  - `band1_highest -> int`: `level1`, or `later_level1` if that is higher. A plain property.
  - `band2_highest -> int | None`: the same for band 2, None without a second band. A plain property.
  - `_check_split`: a model validator. Every message contains the word "split".
    - **None:** `level2`, `later_level2`, `location2` and `altitude_m` are all None.
    - **Altitude:** `altitude_m` is set, `location1 == Location(side="below", altitude_m=altitude_m)`, `location2 == Location(side="above", altitude_m=altitude_m)`, and `level2` is set.
    - **Area:** `location1.side` is `E` or `S`, `location2.side` is `O` or `N`, `altitude_m` is None, and `level2` is set.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_bulletin.py -q -k danger`
Expected:
- The field tests fail on the missing `split` and `band1_highest`.
- The 9 bad-split cases fail with "DID NOT RAISE".
- The level and missing-attribute tests already pass. They pin the field types from Task 3.

- [ ] **Step 3: Add `split`, `band1_highest`, `band2_highest` and `_check_split`** as given in the Interfaces block.

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -q`
Expected: everything passes.

- [ ] **Step 5: Commit**

```bash
git add src/ski_avalanche_warning_app/bulletin.py tests/test_bulletin.py
git commit -m "Check the danger split and add band helpers"
```

---

### Task 6: Section models: slopes, problems and snow

**Files:**
- Modify: `src/ski_avalanche_warning_app/bulletin.py`
- Test: `tests/test_bulletin.py`

**Interfaces:**
- Consumes: `Aspect` and `ASPECT_ORDER` from `models.py`, and the Task 2 field types.
- Produces (aliases are `validation_alias`):
  - **`class Slopes(BaseModel)`**, from `PENTE`:
    - fields `n`, `ne`, `e`, `se`, `s`, `sw`, `w`, `nw`, each an `XmlBool`, aliased `"N"` to `"NW"`;
    - `comment: OptionalText`, aliased `"COMMENTAIRE"`;
    - `riskiest_aspects: list[Aspect]`, a `@computed_field`: the aspects that are true, in `ASPECT_ORDER`.
  - **Avalanche problems:**
    - `AvalancheProblem`: a `Literal` of the six names in Global Constraints.
    - `AVALANCHE_PROBLEMS: dict[str, AvalancheProblem]`, keyed by the codes `"1"` to `"6"`.
    - `AvalancheProblems = Annotated[list[AvalancheProblem], BeforeValidator(...), Field(min_length=1, max_length=2)]`.
    - The validator reads the `SitAvalTyp` dict. `SAT1` must be a known code. `SAT2` is blank, missing or a known code. Anything else raises `ValueError` naming `SAT1` or `SAT2`.
  - **`class SnowDepthRow(BaseModel)`:** `altitude_m: PositiveInt` (`ALTI`), `north_cm: NonNegativeInt` (`N`), `south_cm: NonNegativeInt` (`S`).
  - **`class SnowDepths(BaseModel)`**, from `ENNEIGEMENT`:
    - `measured_on: date` (`DATE`);
    - `snow_line_south_m: NonNegativeInt` (`LimiteSud`);
    - `snow_line_north_m: NonNegativeInt` (`LimiteNord`);
    - `rows: list[SnowDepthRow]` (`NIVEAU`), at least 1 row.
  - **`class NewSnowDay(BaseModel)`:**
    - `day: date` (`DATE`);
    - `min_cm` and `max_cm`, both `OptionalNonNegativeInt` (`SS24Min` and `SS24Max`);
    - `forecast: bool = False`;
    - a model validator: when both are present, min must not exceed max. Its message names `SS24Min`.
  - **`class NewSnow(BaseModel)`**, from `NEIGEFRAICHE`:
    - `altitude_m: PositiveInt` (`ALTITUDESS`);
    - `days: list[NewSnowDay]` (`NEIGE24H`), exactly 6;
    - a model validator sets `forecast=True` on the last two days ("4 analyses + 2 prévisions"). Requiring exactly 6 days is my ruling: the forecast rule is only defined for six.

  Never name a field `date`: it would hide the `date` type in the class.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_bulletin.py -q`
Expected: an ImportError for `Slopes`.

- [ ] **Step 3: Add the section models** as given in the Interfaces block.

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -q`
Expected: everything passes.

- [ ] **Step 5: Commit**

```bash
git add src/ski_avalanche_warning_app/bulletin.py tests/test_bulletin.py
git commit -m "Add slopes, avalanche problems and snow models"
```

---

### Task 7: The bulletin model and `parse_bulletin`

**Files:**
- Modify: `src/ski_avalanche_warning_app/bulletin.py`
- Test: `tests/test_bulletin.py`

**Interfaces:**
- Consumes: everything from Tasks 2–6.
- Produces:
  - **`class Bulletin(BaseModel)`.** In the XML column, a dotted path means `validation_alias=AliasPath(...)`. "May be missing" means the default is None.

    | Field | Type | XML |
    |---|---|---|
    | `massif_id` | int, must be 15, else `ValueError("massif ID … is not Oisans (15)")` | `ID` |
    | `massif_name` | `CleanText` | `MASSIF` |
    | `issued_at` | `ParisDateTime` | `DATEDIFFUSION` |
    | `valid_until` | `ParisDateTime` | `DATEVALIDITE` |
    | `amended` | `XmlBool` | `AMENDEMENT` |
    | `danger` | `Danger` | `CARTOUCHERISQUE.RISQUE` |
    | `slopes` | `Slopes` | `CARTOUCHERISQUE.PENTE` |
    | `summary_text` | `CleanText` | `CARTOUCHERISQUE.RESUME` |
    | `skier_triggered_text` | `OptionalText`, may be missing | `CARTOUCHERISQUE.ACCIDENTEL` |
    | `natural_text` | `OptionalText`, may be missing | `CARTOUCHERISQUE.NATUREL` |
    | `next_day_label` | `CleanText` | `CARTOUCHERISQUE.RisqueJ2` |
    | `next_day_text` | `CleanText` | `CARTOUCHERISQUE.CommentaireRisqueJ2` |
    | `high_risk_notice` | `OptionalText` | `CARTOUCHERISQUE.AVIS` |
    | `vigilance` | `OptionalText` | `CARTOUCHERISQUE.VIGILANCE` |
    | `avalanche_problems` | `AvalancheProblems` | `STABILITE.SitAvalTyp` |
    | `stability_title` | `OptionalText`, may be missing | `STABILITE.TITRE` |
    | `stability_text` | `CleanText` | `STABILITE.TEXTE` |
    | `snow_quality_text` | `CleanText` | `QUALITE.TEXTE` |
    | `weather_text` | `OptionalText` | `METEO.COMMENTAIRE` |
    | `snow_depths` | `SnowDepths` | `ENNEIGEMENT` |
    | `new_snow` | `NewSnow` | `NEIGEFRAICHE` |

  - `valid_for: date`, a `@computed_field`: `valid_until.date()`.
  - `_check_dates`, a model validator: `valid_until` must be after `issued_at`, else `ValueError("DATEVALIDITE must be after DATEDIFFUSION")`.
  - `parse_bulletin(xml: bytes) -> Bulletin`: `Bulletin.model_validate(read_bulletin_xml(xml))`. Its docstring says it raises `BulletinError` for the file and `ValidationError` for a field, and that both are `ValueError`s.

- [ ] **Step 1: Write the failing tests**

```python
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
    (b'RISQUEMAXI="2"', b'RISQUEMAXI="3"', "RISQUEMAXI"),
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
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_bulletin.py -q`
Expected: an ImportError for `Bulletin`.

- [ ] **Step 3: Add `Bulletin` and `parse_bulletin`** as given in the Interfaces block.

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -q`
Expected: everything passes.

- [ ] **Step 5: Commit**

```bash
git add src/ski_avalanche_warning_app/bulletin.py tests/test_bulletin.py
git commit -m "Add the Bulletin model and parse_bulletin"
```

---

### Task 8: "Below an altitude" in the danger summary and on the page

**Files:**
- Modify: `src/ski_avalanche_warning_app/models.py` (`DangerSummary`), `src/ski_avalanche_warning_app/web.py` (`describe_slopes`)
- Test: `tests/test_models.py`, `tests/test_page.py`

**Interfaces:**
- Produces:
  - **`DangerSummary.below_m: int | None = Field(default=None, gt=0)`**, placed after `above_m`.
    - A model validator refuses a summary with both altitudes: `ValueError("a summary has above_m or below_m, not both")`.
    - Comment: "danger concentrated below this altitude".
  - **`describe_slopes`:** prints `below {format_altitude(...)}` exactly as it prints "above".

- [ ] **Step 1: Write the failing tests**

In `tests/test_models.py`, add `"below_m": None,` after `"above_m": 2200,` in `test_json_includes_level_name_and_iso_date`, and add:

```python
def test_below_altitude_kept() -> None:
    assert summary(below_m=2200).below_m == 2200


def test_above_and_below_together_refused() -> None:
    with pytest.raises(ValidationError, match="not both"):
        summary(above_m=2200, below_m=2200)


def test_below_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        summary(below_m=0)
```

In `tests/test_page.py`:

```python
@pytest.mark.parametrize(("aspects", "expected"), [
    (["N", "NE", "E"], "N, NE, E below 2,200 m"),
    (list(ASPECT_ORDER), "all aspects below 2,200 m"),
    ([], "below 2,200 m"),
])
def test_slopes_below_an_altitude(aspects: list[str], expected: str) -> None:
    below = DangerSummary(level=3, valid_for=date(2026, 12, 18), riskiest_aspects=aspects, below_m=2200)
    assert describe_slopes(below) == expected


def test_summary_shows_slopes_below(monkeypatch: pytest.MonkeyPatch) -> None:
    serve(monkeypatch, summary=DangerSummary(
        level=3, valid_for=date(2026, 12, 18), riskiest_aspects=["N", "NE", "E"], below_m=2200))
    assert "Riskiest slopes: N, NE, E below 2,200 m" in client.get("/", params={"q": "q"}).text
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_models.py tests/test_page.py -q`
Expected: the new tests and the updated JSON test fail, because there is no `below_m` field yet.

- [ ] **Step 3: Add `below_m` and its check, and update `describe_slopes`.**

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -q`
Expected: everything passes.

- [ ] **Step 5: Commit**

```bash
git add src/ski_avalanche_warning_app/models.py src/ski_avalanche_warning_app/web.py tests/test_models.py tests/test_page.py
git commit -m "Let the danger summary say below an altitude"
```

---

### Task 9: Ready for Your turn 3 and 4

**Files:**
- Modify: `src/ski_avalanche_warning_app/bulletin.py`, `.gitignore`, `.dockerignore`
- Create: `src/ski_avalanche_warning_app/meteofrance.py`, `.env.example`
- Test: `tests/test_bulletin.py`, `tests/test_meteofrance.py` (new)

**Interfaces:**
- Produces:
  - **`Bulletin.danger_summary(self) -> DangerSummary`**: Freddie's piece 3. Its body is `raise NotImplementedError("Your turn 3: see the plan, Task 10")`.
  - **`class MeteoFranceSettings(BaseSettings)`** in `meteofrance.py`: Freddie's piece 4. Its body is only this docstring: `"""Your turn 4 (see the plan, Task 10): read METEOFRANCE_API_KEY from the environment or .env, and keep it hidden."""`
    - After Task 10 it has `api_key: SecretStr`.
    - It can be built as `MeteoFranceSettings(api_key=..., _env_file=None)`.
    - The module docstring explains that the key is only ever read from the environment or `.env`.
  - **`.gitignore`:** add `.env`. **`.dockerignore`:** add `.env`.
  - **`.env.example`**, committed:
    ```
    # Copy this file to .env (git ignores it) and paste your Météo-France API key after the = sign.
    METEOFRANCE_API_KEY=
    ```

- [ ] **Step 1: Write Freddie's piece 3 tests in `tests/test_bulletin.py`**

```python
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
```

- [ ] **Step 2: Write Freddie's piece 4 tests in `tests/test_meteofrance.py`**

```python
import pytest
from pydantic import ValidationError

from ski_avalanche_warning_app.meteofrance import MeteoFranceSettings

FAKE_KEY = "test-key-not-real-123"


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test sees a key from the shell. Every test passes _env_file, so .env is never read."""
    monkeypatch.delenv("METEOFRANCE_API_KEY", raising=False)


def test_your_turn_4_key_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("METEOFRANCE_API_KEY", FAKE_KEY)
    assert MeteoFranceSettings(_env_file=None).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_from_an_env_file(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"METEOFRANCE_API_KEY={FAKE_KEY}\nSOMETHING_ELSE=1\n")
    assert MeteoFranceSettings(_env_file=env).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_given_directly() -> None:
    assert MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None).api_key.get_secret_value() == FAKE_KEY


def test_your_turn_4_key_hidden_when_printed() -> None:
    settings = MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None)
    for shown in (repr(settings), str(settings), settings.model_dump_json()):
        assert FAKE_KEY not in shown


@pytest.mark.parametrize("contents", ["", "METEOFRANCE_API_KEY=\n"])
def test_your_turn_4_missing_or_empty_key_refused(tmp_path, contents: str) -> None:
    env = tmp_path / ".env"
    env.write_text(contents)
    with pytest.raises(ValidationError):
        MeteoFranceSettings(_env_file=env)
```

- [ ] **Step 3: Run them to check they fail**

Run: `uv run pytest -q -k "your_turn_3 or your_turn_4"`
Expected: an AttributeError or ImportError for `danger_summary` and `meteofrance`.

- [ ] **Step 4: Add the two stubs, `.env.example`, and the `.env` lines** as given in the Interfaces block.

- [ ] **Step 5: Check the failures are the expected ones**

Run: `uv run pytest -q -k "your_turn_3 or your_turn_4"`, then `uv run pytest -q -k "not your_turn_3 and not your_turn_4"`, then `git check-ignore .env; git check-ignore .env.example; echo $?`.
Expected:
- The 25 `your_turn_3` tests fail with `NotImplementedError`.
- The 6 `your_turn_4` tests fail: there is no `api_key` yet, and the empty-key cases don't raise.
- Everything else passes.
- The `git check-ignore` lines print `.env`, then `1` (so `.env.example` is not ignored).

- [ ] **Step 6: Commit**

```bash
git add src/ski_avalanche_warning_app/bulletin.py src/ski_avalanche_warning_app/meteofrance.py \
  .gitignore .dockerignore .env.example tests/test_bulletin.py tests/test_meteofrance.py
git commit -m "Prepare Freddie's danger summary and settings pieces"
```

---

### Task 10: Your turn 3 and 4 (Freddie)

> **Executor:** stop here. Tell Freddie: "Your turn: open the plan at Task 10." Wait until he says he's done.

#### Your turn 3: the danger summary

**What:** `Bulletin.danger_summary()` builds the `DangerSummary` (in `models.py`) that the page's badge shows:
- `level` is `self.danger.max_level`.
- `valid_for` is `self.valid_for`.
- `riskiest_aspects` is `self.slopes.riskiest_aspects`.
- **The altitude** applies only when the bands are split by altitude (`self.danger.split == "altitude"`).
  - Compare `self.danger.band1_highest`, below the altitude, with `self.danger.band2_highest`, above it. Each one already counts any change during the day.
  - If above is higher, set `above_m=self.danger.altitude_m`.
  - If below is higher, set `below_m=self.danger.altitude_m`.
  - If they are equal, set neither.
- For any other split, set neither.

**The idea: building one model from another.** A model can have ordinary methods. Creating the new model runs all of its checks, so a summary that breaks `DangerSummary`'s rules can't be built. For example, a summary can't have both `above_m` and `below_m`.

```python
class Booking(BaseModel):
    guests: int
    nights: int

    def receipt(self) -> Receipt:
        return Receipt(total_eur=self.guests * self.nights * 40)
```

Docs: [models](https://docs.pydantic.dev/latest/concepts/models/).

**Where:** `Bulletin.danger_summary` in `bulletin.py`.

**Check:** `uv run pytest -k your_turn_3`. All 25 tests should pass. One of the 20 real bulletins, 11 Feb 2026, has level 4 in both bands, but the upper band rises to 5 during the day. That's why the band helpers count the rise.

<details><summary>Hint 1</summary>

Start with the three easy parts and `return DangerSummary(level=..., valid_for=..., riskiest_aspects=...)`. Several of the fixture tests pass already.
</details>
<details><summary>Hint 2</summary>

Start with `above_m = None` and `below_m = None`. Set one of them only inside `if self.danger.split == "altitude":`, then pass both to `DangerSummary`.
</details>
<details><summary>Hint 3 (nearly the answer)</summary>

```python
above_m = below_m = None
if self.danger.split == "altitude":
    below, above = self.danger.band1_highest, self.danger.band2_highest
    if above > below:
        above_m = self.danger.altitude_m
    elif ...:
        ...
return DangerSummary(level=..., valid_for=..., riskiest_aspects=..., above_m=above_m, below_m=below_m)
```
</details>

#### Your turn 4: settings that keep the key hidden

**What:** `MeteoFranceSettings` in `meteofrance.py` reads the API key. It must:
- read it from the environment variable `METEOFRANCE_API_KEY`, or from a `.env` file in the current folder;
- store it in a field named `api_key`, so code can write `settings.api_key`;
- hold it as a `SecretStr`. Printing the settings then shows `**********`, and the real value only comes out with `settings.api_key.get_secret_value()`;
- refuse a missing or empty key. `.env.example` has an empty one, and a clear error now beats a confusing 401 later;
- ignore any other lines in `.env`.

**The idea: `BaseSettings` and `SecretStr`.** A `BaseSettings` class is a Pydantic model that fills its fields from environment variables and `.env` files, not from your code. `model_config = SettingsConfigDict(...)` says where to look:
- `env_prefix` goes in front of each field name to make the variable's name;
- `env_file` names the file;
- `extra="ignore"` leaves unrelated lines alone.

```python
class ShopSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SHOP_", env_file=".env", extra="ignore")

    opening_hour: int = 9   # read from SHOP_OPENING_HOUR, 9 if it isn't set
    card_token: SecretStr   # read from SHOP_CARD_TOKEN, printed as **********
```

Docs: [settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) and [SecretStr](https://docs.pydantic.dev/latest/api/types/#pydantic.types.SecretStr).

**Where:** the `MeteoFranceSettings` class. Replace the docstring-only body, but keep a docstring.

**Check:** `uv run pytest -k your_turn_4`. All 6 tests should pass.

<details><summary>Hint 1</summary>

With `env_prefix="METEOFRANCE_"`, a field called `api_key` is read from `METEOFRANCE_API_KEY`.
</details>
<details><summary>Hint 2</summary>

The empty key is the twist: `Field(min_length=1)` works on a `SecretStr` too.
</details>
<details><summary>Hint 3 (nearly the answer)</summary>

```python
model_config = SettingsConfigDict(env_prefix=..., env_file=..., extra=...)
api_key: SecretStr = Field(min_length=1)
```
</details>

#### When both pass

1. Run `uv run pytest`. Everything should pass.
2. Commit your work:
   ```bash
   git add src/ski_avalanche_warning_app/bulletin.py src/ski_avalanche_warning_app/meteofrance.py
   git commit -m "Build the danger summary and read the API key"
   ```
3. Tell Claude "done".

**Executor, after "done":**
- Run `uv run pytest -q`. Expected: everything passes.
- Check that `git status` is clean.
- Read both pieces and check that:
  - `danger_summary` uses the band helpers rather than recomputing levels, and sets an altitude only for an altitude split;
  - the settings give `api_key` no default, keep it as a `SecretStr`, and ignore extra lines.
- Tell Freddie what you found.

---

### Task 11: Live fetch, the fetch script and the README

**Files:**
- Modify: `src/ski_avalanche_warning_app/meteofrance.py`, `README.md`
- Create: `scripts/fetch_live.py`
- Test: `tests/test_meteofrance.py`

**Interfaces:**
- Consumes: `MeteoFranceSettings` (Freddie's piece 4), `parse_bulletin`, `Bulletin.danger_summary` (Freddie's piece 3), and `format_day`, `format_altitude` and `describe_slopes` from `web.py`.
- Produces, in `meteofrance.py`:
  - `LIVE_BULLETIN_URL = "https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA"`, `TIMEOUT_S = 30`
  - `class LiveFetchError(Exception)`
  - `fetch_live_bulletin(settings: MeteoFranceSettings, *, transport: httpx.BaseTransport | None = None) -> bytes`
    - It sends a GET with params `{"id-massif": str(OISANS_MASSIF_ID), "format": "xml"}`, the header `apikey: <key>` and a 30 s timeout, using `httpx.Client(transport=transport, timeout=TIMEOUT_S)`.
    - It returns the body on 200. It never includes the key or the response body in a message.
    - Its errors, each a `LiveFetchError` chained to the httpx error where there is one:

      | Cause | Message |
      |---|---|
      | 401 or 403 | `"Météo-France refused the API key (HTTP {status}): key missing, wrong or expired."` |
      | 404 | `"Météo-France has no Oisans bulletin currently in force (HTTP 404)."` |
      | any other status | `"Météo-France API returned HTTP {status}."` |
      | `httpx.TimeoutException` | `"Météo-France API timed out after 30 s."` |
      | other `httpx.HTTPError` | `"Could not reach the Météo-France API ({type(err).__name__})."` |

- [ ] **Step 1: Write the failing tests in `tests/test_meteofrance.py`**

```python
XML = b'<?xml version="1.0"?><BULLETINS_NEIGE_AVALANCHE ID="15"/>'


def fetch_with(handler) -> bytes:
    settings = MeteoFranceSettings(api_key=FAKE_KEY, _env_file=None)
    return fetch_live_bulletin(settings, transport=httpx.MockTransport(handler))


def test_fetch_returns_the_bulletin_bytes() -> None:
    assert fetch_with(lambda request: httpx.Response(200, content=XML)) == XML


def test_fetch_asks_for_oisans_with_the_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=XML)

    fetch_with(handler)
    (request,) = seen
    assert (request.method, request.url.host, request.url.path) == (
        "GET", "public-api.meteofrance.fr", "/public/DPBRA/v1/massif/BRA")
    assert dict(request.url.params) == {"id-massif": "15", "format": "xml"}
    assert request.headers["apikey"] == FAKE_KEY
    assert request.extensions["timeout"]["read"] == 30


@pytest.mark.parametrize("status", [401, 403])
def test_fetch_refused_key_explained_without_showing_it(status: int) -> None:
    with pytest.raises(LiveFetchError, match="key missing, wrong or expired") as excinfo:
        fetch_with(lambda request: httpx.Response(status, text=f"Invalid key {FAKE_KEY}"))
    assert FAKE_KEY not in str(excinfo.value)


def test_fetch_no_bulletin_in_force() -> None:
    with pytest.raises(LiveFetchError, match="no Oisans bulletin currently in force"):
        fetch_with(lambda request: httpx.Response(404))


def test_fetch_other_status_named() -> None:
    with pytest.raises(LiveFetchError, match="HTTP 503"):
        fetch_with(lambda request: httpx.Response(503))


def test_fetch_timeout_passed_on() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(LiveFetchError, match="timed out after 30 s"):
        fetch_with(handler)


def test_fetch_network_error_passed_on() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LiveFetchError, match="Could not reach"):
        fetch_with(handler)
```

- [ ] **Step 2: Run them to check they fail**

Run: `uv run pytest tests/test_meteofrance.py -q`
Expected: an ImportError for `fetch_live_bulletin`.

- [ ] **Step 3: Write `fetch_live_bulletin` and `LiveFetchError`** as given in the Interfaces block.

- [ ] **Step 4: Run the full suite**

Run: `uv run pytest -q`
Expected: everything passes.

- [ ] **Step 5: Write `scripts/fetch_live.py`**

  - **Usage:** `uv run python scripts/fetch_live.py [--save PATH]`. The docstring says how to run it and that the key comes from `.env`.
  - **What it does:** loads the settings, fetches, writes the raw bytes to `--save` if given (before parsing, so a bad bulletin can be looked at), parses, and prints one line. For example:

    `Oisans bulletin issued Wed 16 Dec 2026 16:04, for Thu 17 Dec 2026: danger level 2 (Moderate). Riskiest slopes: N, NE, E, SE, SW, W, NW above 2,200 m.`

    Add ` Corrected bulletin.` when `amended`. Leave out the slopes sentence when `describe_slopes` gives None.
  - **Errors:** print one line to stderr and exit 1.
    - A settings `ValidationError` gets a fixed message, never the error itself: `"METEOFRANCE_API_KEY is missing or empty: copy .env.example to .env and paste your key after the = sign."`
    - A `LiveFetchError` prints its message.
    - A parse failure (`ValueError`) prints `"The bulletin could not be read: {err}"`.

- [ ] **Step 6: Check the script without a key**

Run: `METEOFRANCE_API_KEY= uv run python scripts/fetch_live.py; echo "exit $?"`
Expected: the "missing or empty" line, then `exit 1`. No traceback.

- [ ] **Step 7: Add a "Bulletin data" section to `README.md`, after "Run locally"**

It covers four points, in a few lines each:
- **Test bulletins:** the tests use 20 real bulletins in `tests/fixtures/bulletins/`. Download more with `uv run python scripts/download_bulletins.py 2026-12-16`.
- **The live bulletin needs a free Météo-France API key:**
  1. On portail-api.meteofrance.fr, subscribe to DonneesPubliquesBRA.
  2. Generate an API key valid for 31536000 seconds (one year).
  3. Run `cp .env.example .env` and paste the key after `=`.
  4. Run `uv run python scripts/fetch_live.py`.
- **Keeping it secret:** the key lives only in `.env`, which git and Docker ignore. Never commit or share it.
- **Renewal:** the key expires after a year; generate a new one then.

- [ ] **Step 8: Commit**

```bash
git add src/ski_avalanche_warning_app/meteofrance.py tests/test_meteofrance.py scripts/fetch_live.py README.md
git commit -m "Fetch the live bulletin from the Météo-France API"
```

---

### Task 12: Prove the key works (Freddie)

> **Executor:** stop here. Tell Freddie: "Last step: open the plan at Task 12."

1. Log in to portail-api.meteofrance.fr, or create an account.
2. Find the **DonneesPubliquesBRA** API and subscribe to it.
3. Generate an **API key**, not a token, valid for **31536000** seconds (one year).
4. In the terminal, run `cp .env.example .env`. Open `.env` in VS Code, paste the key straight after `METEOFRANCE_API_KEY=`, and save. **Don't paste the key into the chat.**
5. Run `uv run python scripts/fetch_live.py`.
6. Expected: one line describing today's Oisans bulletin. Copy that line to Claude; it doesn't contain the key.
   - "refused the API key": check you copied the whole key with no spaces, or generate a new one.
   - "no Oisans bulletin currently in force": rare in season. Try again after 17:00.

**Executor, after Freddie reports:**
- Run `git status --short`. Expected: `.env` is not listed, because it's ignored.
- Offer a calendar reminder to renew the key about a week before it expires, in Dec 2027.
- Then do the whole-branch review and finish as the execution skill says.
