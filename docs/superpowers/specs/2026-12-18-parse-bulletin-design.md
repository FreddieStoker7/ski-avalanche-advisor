# Parse the bulletin: design (step 3)

Design for milestone 3 of [the design doc](../../design_doc.md): turn Météo-France's Oisans avalanche bulletin (BRA) into checked Python data, from the archive and from the live API.

## Intent

Everything after this step stands on the parsed bulletin:

- Step 4's 50 test questions are written from these bulletins.
- Step 5 chunks the bulletin by section.
- Step 6 takes the danger badge from it, never from the AI's text.
- Step 8 fetches it daily and declines when it is stale.

A wrong value here becomes a wrong danger rating on the page, so this step must be strict.

Freddie is doing the project to become an AI engineer, and wants Pydantic practice from it. So the design puts the converting and checking in Pydantic models rather than in the XML-reading code. That is the same skill step 6 needs to check the AI's structured answer. Freddie writes four key pieces himself (see "Who writes what").

Freddie chose to add the live fetch now, not in step 8, so the API key is proven to work before the deadline gets close.

## Goals

- **`parse_bulletin(xml: bytes) -> Bulletin`.** Works for any Oisans bulletin in the current format, whether it came from the archive or the live API.
- **A `Bulletin` model** holding:
  - the dates;
  - the danger rating: both bands, changes during the day, and the next-day outlook;
  - the riskiest slopes;
  - the avalanche problems;
  - the French text sections;
  - snow depths and new snow.
- **`Bulletin.danger_summary() -> DangerSummary`**, which fills step 2's badge. This includes a new "below an altitude" case.
- **A live fetch function, and a script Freddie runs** to prove the key works.
- **A script that downloads chosen days from the archive.**
- **20 real bulletins committed as test fixtures**, chosen to cover the cases listed under "Test fixtures" below.
- **A test suite that needs neither the network nor the key.**

## Non-goals

- Bulletins before November 2023. The older format is shaped differently (checked on a 2020 file).
- Other massifs.
- The bulletin's images and PDFs.
- The 7-day history (`BSH`), the numbers in the weather table (`METEO/ECHEANCE`), and the boilerplate (`TexteMeta`). The weather comment text *is* kept.
- Translating anything.
- Changing `/ask` or the live page. The badge stays hidden until step 6.
- Scheduling, storing bulletins, or putting the key in Azure (all step 8).
- Choosing which bulletin answers a question. That is step 6/8, but the fields it needs (`issued_at`, `valid_for`, `amended`) exist after this step.

## Anti-goals

These would be failures even if everything else works:

- **A guessed or defaulted danger value.** Anything the parser doesn't recognise fails loudly, with a validation error naming the field. It never falls back to a default.
- **The API key appearing anywhere it shouldn't:** in git, the Docker image, logs, error messages, CI output or a chat.
- **Tests that need the network or the key.**
- **An earlier bulletin beating its own correction** (see "Corrections" below).

## What the sources look like

These facts were checked on 18 Dec 2026.

### Live API

DonneesPubliquesBRA v1.

- **Request:** `GET https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA?id-massif=15&format=xml`
- **The key:** sent in an `apikey: <key>` header. Without one, the API answers `401` with "Missing Credentials".
- **What it returns:** the bulletin currently in force.
- **Rate limit:** 100 requests a minute.
- **Format:** the same as the archive. Météo-France's sample response (Belledonne) parses with the same structure.
- **Oisans massif ID:** 15.

### Archive

- **Address:** `https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA/YYYY/MM/DD/xml/Oisans_YYYYMMDDhhmmss.xml`.
- **Redirects:** each request redirects (302) to an OVH storage address, so the downloader must follow redirects.
- **Folders:** each folder is named for the day the bulletin was published, not the day it covers.
- **Timestamp:** the one in the file name is the issue time.
- **About a day late.** The 16 Dec bulletin appeared at about 16:00 on 17 Dec. The archive can never answer "tomorrow" in time.
- **Gaps.** Some days have no Oisans file: season start and end, and a few mid-season days such as 3 Apr 2025.
- **Several versions.** Some folders hold two Oisans files.

### Format guide

[Descriptif technique … BULLETIN AVALANCHE, Aug 2026 edition](https://static.data.gouv.fr/resources/archive-des-bulletins-avalanches/20260805-132029/donnees-expertisees-descriptif-bulletin-avalanche-format-xml-20260805.pdf).

### What 235 real Oisans bulletins show

The sample is every third day from Nov 2023 to Dec 2026 (234 files, which the counts below cover), plus the 9 Mar 2025 bulletin, checked separately. Every one has a danger rating. The format guide says `RISQUE1` is always filled in.

- **One layout throughout.** Every file has the same top-level sections.
- **The `STABILITE/TITRE` heading only appears from the 2024–25 winter** (first seen 4 Nov 2024). `TEXTE` is always present and contains the heading.
- **Danger split by altitude: 163 bulletins.** No split: 71.
  - With an altitude split, `LOC1` is always `<ALTITUDE` and `LOC2` is always `>ALTITUDE`.
  - The higher band was never the lower slopes, but the format allows it.
  - A split by area is also allowed but never seen: `LOC1` `E` or `S`, `LOC2` `O` or `N`.
- **The danger changes during the day in 39 bulletins.** This is shown by `EVOLURISQUE1` or `EVOLURISQUE2`, for example 4 rising to 5.
- **`RISQUEMAXI` is the highest number** among both bands and their changes, in all 234 checked.
- **Levels seen:** 1 (14 bulletins), 2 (114), 3 (94), 4 (11) and 5 (1).
- **`AVIS`** is empty, `FORT RISQUE D'AVALANCHE` (11) or `TRES FORT RISQUE D'AVALANCHE` (1).
- **`VIGILANCE`** is empty, except once: `ORANGE`. The format guide says it is always empty.
- **`PENTE`** values are only `true` or `false`. Seven bulletins mark no slope at all, all at level 1.
- **`SitAvalTyp`:** `SAT1` is always set (1–6). `SAT2` is empty or 1–6.
- **`METEO/COMMENTAIRE`** is empty in 28 bulletins.
- **The snow table always has 3 altitude rows** (1500, 2000 and 2500 m). New snow always has 6 days. No snow number is negative or `-1`.
- **Every other field in the model table below was present and filled in, in every file.** That covers the danger wording, `RISQUEMAXIJ2`, `DATE_RISQUE_J2`, `RisqueJ2`, `CommentaireRisqueJ2`, `MASSIF`, and the snow table's date, limits and depths. They are all required.
- **The one exception: new snow `SS24Min` / `SS24Max` is blank in a few rows** (4 and 5 of 1,416).
- **`DATE_RISQUE_J2` is always the day after `valid_for`.**
- **"Reduced information" bulletins have every field.** They only add a line saying so at the start of `STABILITE/TEXTE`.
- **`DATEVALIDITE`** is always 18:00, and `DATEECHEANCE` always equals it.
- **`DATEBULLETIN` is a rounded nominal time.** `DATEDIFFUSION` is the real issue time, and can be earlier, for example written "16:00", issued 15:44.

### Corrections

On 9 Mar 2025 the evening bulletin rated 10 Mar as level 2. At 08:28 on 10 Mar a correction (`AMENDEMENT="true"`, valid until 18:00 that day) raised it to level 3 and marked more slopes. On other days, the same bulletin was republished minutes later.

**Rule:** for a given day covered, the bulletin with the latest `DATEDIFFUSION` wins.

## Approaches

- **A: hand-written reader, with Pydantic doing the converting. Chosen by Freddie.** The XML reader only pulls out raw strings. Pydantic models turn them into numbers, dates and yes/no values, and check them. It means more lines of code, but every oddity in the file is handled in plain sight and tested. It also gives the most Pydantic practice, which is Freddie's reason.
- **B: the pydantic-xml library.** Less code, but it is a new library, the same oddities still need custom fixes inside its rules, and its errors are harder to read. It is rarely used in AI work, which runs on JSON.
- **C: xmltodict, then Pydantic.** A section with one entry comes back as a single item, but with two entries as a list, which causes bugs that only show up on some days.

## Decisions

Each decision was agreed with Freddie or is my call, as marked.

### Who writes what (agreed with Freddie)

Freddie writes four pieces, each teaching a different Pydantic idea. Everything else is built for him.

| # | Freddie's piece | Pydantic idea |
|---|---|---|
| 1 | Read one band's location (`LOC1` or `LOC2`): blank, `<2200`, `>2200`, or an area code `E`, `S`, `O` or `N`. Anything else is refused with an error naming the field. | A field validator |
| 2 | Refuse a bulletin whose `max_level` isn't the highest level among both bands and their changes during the day. | A model validator (compares fields) |
| 3 | The body of `Bulletin.danger_summary()`: the above, below or equal rule under "Danger summary". | Building one model from another |
| 4 | The settings class that reads `METEOFRANCE_API_KEY` and keeps it hidden. | `BaseSettings` and `SecretStr` |

Freddie is new to Pydantic, so each piece comes as a "Your turn" task in the plan (my call on the format):
- what it must do, in a sentence or two;
- the Pydantic idea in a few lines, with a small example that has nothing to do with bulletins, and a link to the Pydantic docs;
- the function or class already named and in place, with an empty body;
- its tests, already written and failing, and the command that runs them;
- two or three hints, from gentle to nearly the answer;
- once its tests pass, a review of his code: whether it is right and clear, not a rewrite.

The build stops when it reaches each piece and carries on once that piece's tests pass (my call). The plan decides the exact stopping points. The split-shape cross-checks, `DangerSummary.below_m` and its "never both" check, and `describe_slopes` are not Freddie's pieces.

### Reading the XML (my call)

- **Use `defusedxml`,** the one new dependency, with `forbid_dtd=True` so it really refuses DTDs. It also refuses entity tricks. Real bulletins contain neither.
- **Refuse inputs over 1 MB** before parsing. Bulletins are about 15 KB.
- **The reader turns elements into plain dicts of strings,** and nothing more. All conversion happens in the models.
- **Ignore unknown extra elements and attributes,** because Météo-France adds things over time, such as `TITRE` and `RR24`.
- **Missing required ones are an error.**

### The `Bulletin` model

Field names are a suggestion. Each conversion rule is a Pydantic validator or type (my call).

| XML | Model | Rule |
|---|---|---|
| root `ID` | `massif_id` | Must be 15. |
| root `MASSIF` | `massif_name` | Text. |
| root `DATEDIFFUSION` | `issued_at` | French local time, stored with the Europe/Paris timezone. Used to rank versions. |
| root `DATEVALIDITE` | `valid_until` | Same timezone. `valid_for` is computed as its date. |
| root `AMENDEMENT` | `amended` | Only `true` or `false`. |
| `RISQUE` | `danger` | See below. |
| `PENTE` N…NW | `riskiest_aspects` | The compass points that are `true`, in compass order. Only `true` or `false` allowed. |
| `PENTE COMMENTAIRE` | `aspects_comment` | An empty string becomes no value. |
| `RESUME` | `summary_text` | Required. The guide says it will replace the next two. |
| `ACCIDENTEL`, `NATUREL` | `skier_triggered_text`, `natural_text` | Optional. |
| `RisqueJ2`, `CommentaireRisqueJ2` | `next_day_label`, `next_day_text` | Text. |
| `AVIS` | `high_risk_notice` | Empty becomes no value. Otherwise the text as given. |
| `VIGILANCE` | `vigilance` | Empty becomes no value. Otherwise the text as given. |
| `SitAvalTyp SAT1`, `SAT2` | `avalanche_problems` | A list of 1–2 problems. Codes are below. |
| `STABILITE/TITRE` | `stability_title` | Optional. |
| `STABILITE/TEXTE` | `stability_text` | Required. |
| `QUALITE/TEXTE` | `snow_quality_text` | Required. |
| `METEO/COMMENTAIRE` | `weather_text` | Empty becomes no value. |
| `ENNEIGEMENT` | `snow_depths` | The date; continuous snow from `LimiteSud` and `LimiteNord` (m); 3 rows of altitude (m), north (cm) and south (cm). All whole numbers ≥ 0. |
| `NEIGEFRAICHE` | `new_snow` | Altitude (m); one row per day of date, min (cm) and max (cm). A blank min or max becomes no value; when both are present, min ≤ max. Each row is marked `forecast`: true for the last two of the six, because the format guide says "4 analyses + 2 prévisions" (my call). There is no check of row dates against the issue date: their labelling varies. |

**Text:** strip surrounding spaces, turn Windows line breaks into `\n`, and keep the French exactly as written.

**Danger (`danger`):**
- one or two bands, each with a `level` (1–5) and an optional `later_level` (1–5, from `EVOLURISQUE`);
- how the bands are split: none, altitude, or area;
- the altitude (m) or the area codes;
- `max_level` (`RISQUEMAXI`);
- the danger wording (`COMMENTAIRE`);
- `next_day_max_level` (`RISQUEMAXIJ2`) and its date (`DATE_RISQUE_J2`).

**Cross-checks** (a Pydantic model validator; any failure is an error):
- No split: `RISQUE2`, `EVOLURISQUE2`, `LOC1`, `LOC2` and `ALTITUDE` are all empty.
- Altitude split: `ALTITUDE` is a positive whole number, `LOC1` is `<ALTITUDE` and `LOC2` is `>ALTITUDE`.
- Area split: `LOC1` is `E` or `S`, `LOC2` is `O` or `N`, and `ALTITUDE` is empty.
- `max_level` equals the highest level among both bands and their later levels. This is Freddie's piece 2, a model validator of its own.
- `valid_until` is after `issued_at`.

Reading each `LOC` value is Freddie's piece 1.

**Avalanche problem codes:** these use the European (EAWS) English names. The order matches Météo-France's [Guide avalanche 2025](https://meteofrance.fr/sites/meteofrance.fr/files/files/editorial/guide-avalanche-2025-meteo-france.pdf) (p. 13), and the bulletins' own text agrees.

| Code | Problem |
|---|---|
| 1 | New snow |
| 2 | Wind-drifted snow |
| 3 | Persistent weak layers |
| 4 | Wet snow |
| 5 | Gliding snow |
| 6 | No distinct avalanche problem |

Code 6 must not read as "safe": the guide says so explicitly.

### Danger summary (my call, following step 2's note)

The rule is my call. Freddie writes the code (piece 3). `Bulletin.danger_summary()` returns a `DangerSummary`:
- `level` is `max_level`;
- `valid_for` is the date of `valid_until`;
- `riskiest_aspects` comes from `PENTE`.
- **Altitude:** this applies only for an altitude split. Compare the two bands, using each band's higher level (counting any change during the day):
  - upper band higher: `above_m` is the altitude;
  - lower band higher: `below_m` is the altitude;
  - equal: neither.
- **Area split or no split:** no altitude.

**Step 2 changes:**
- `DangerSummary` gains `below_m` (positive whole number, optional), and must never have both `above_m` and `below_m`.
- `describe_slopes` prints "below 2,200 m" the same way it prints "above".

### Live fetch (my call)

- **`fetch_live_bulletin(settings) -> bytes`:**
  - Requests the address above with `id-massif=15` and `format=xml`.
  - Sends the `apikey` header, with a 30-second timeout, using `httpx`. `httpx` is already installed with FastAPI; declare it as a direct dependency.
- **Errors** (the key never appears in any message):
  - **401 or 403:** "key missing, wrong or expired";
  - **404:** "no bulletin currently in force", for example out of season;
  - **other statuses:** the status code;
  - **timeouts and network errors:** passed on clearly.
- **The caller parses the result,** which also proves it is really Oisans.
- **The key:**
  - It is read from `METEOFRANCE_API_KEY` by a `pydantic-settings` `BaseSettings` class (already installed; declare it), holding it as `SecretStr` so it never prints. Freddie writes this class (piece 4).
  - Locally it lives in `.env`. Add `.env` to `.gitignore` and `.dockerignore`, and commit a `.env.example` with an empty value.
  - Nothing goes to Azure or GitHub in this step.
- **`scripts/fetch_live.py`:**
  - Fetches and parses the live bulletin, then prints one line, for example: issued, valid for, level, slopes.
  - Can save the XML to a given path.
  - This is how Freddie proves the key works.

### Archive download (my call)

- **`scripts/download_bulletins.py`** downloads given archive files, or every Oisans file in given day folders, into `tests/fixtures/bulletins/`.
- It follows redirects, matches `oisans` in any letter case, skips missing days with a message, and never overwrites a file without saying so.
- It is not part of the app.

### Test fixtures (my call)

These 20 real files cover every case found. Each is named by its archive file name.

| File | Why it's included |
|---|---|
| `Oisans_20231116154057` | 2023–24 layout (no `TITRE`), "reduced information" bulletin, wind-drifted snow alone |
| `Oisans_20231210150813` | No split; level 3 rising to 4; `FORT` notice |
| `Oisans_20240118154046` | New snow problem |
| `Oisans_20240130152130` | Level 1, no slope marked, gliding snow alone |
| `Oisans_20240215154149` | Wet snow plus gliding snow, mild spell |
| `Oisans_20240327163431` | Level 4 above 2200 m, 3 below |
| `Oisans_20240505160634` | Late season; both bands rising (1→2 below, 2→3 above); the later of two versions that day |
| `Oisans_20241107151309` | Level 1, code 6, slope comment "Rares, Nord ?" |
| `Oisans_20241216161000` | Empty weather comment |
| `Oisans_20241222154900` | Level 4, `ORANGE` vigilance, `FORT` notice |
| `Oisans_20241228151900` | Persistent weak layers alone |
| `Oisans_20250109154200` | Both bands rising (2→3 below, 3→4 above) |
| `Oisans_20250309155500` | Rates 10 Mar 2025 as level 2 … |
| `Oisans_20250310082800` | … and its correction to level 3 |
| `Oisans_20250430155300` | Spring wet snow alone; no split, rising 1→2 |
| `Oisans_20251201154800` | Persistent weak layers, start of 2025–26 |
| `Oisans_20260211155700` | Level 5 (4 rising to 5 above 2000 m), `TRES FORT` notice |
| `Oisans_20261210162900` | First version … |
| `Oisans_20261210165900` | … republished 30 minutes later |
| `Oisans_20261216160400` | Most recent; hand-checked values below |

**Credit:** a `README.md` in the fixtures folder credits Météo-France under Licence Ouverte 2.0 and gives the archive address.

**Cases no real Oisans bulletin shows:** the higher band below, an area split, and malformed input. These are tested with copies edited inside the tests, clearly marked as invented. They are never committed as if real.

**Hand-checked values for `Oisans_20261216160400`**, to use as exact assertions:
- **Dates:** issued 2026-12-16 16:04; valid until 2026-12-17 18:00 (valid for 17 Dec); not amended.
- **Danger:** level 1 below 2200 m and level 2 above, so max 2. Wording: "Au-dessus de 2200m indice de risque limité, plus bas indice faible."
- **Next day:** max 3 on 2026-12-18; label "Indice de risque marqué".
- **Slopes:** N, NE, E, SE, SW, W, NW (not S), with an empty slope comment.
- **Problem:** wind-drifted snow only.
- **Title:** "QUELQUES INSTABILITÉS EN NEIGE VENTÉE DANS LES VERSANTS FROIDS D'ALTITUDE."
- **Snow on 16 Dec:** continuous snow from 1600 m (south) and 1500 m (north). Depths:

  | Altitude | North | South |
  |---|---|---|
  | 1500 m | 5 cm | 0 cm |
  | 2000 m | 65 cm | 30 cm |
  | 2500 m | 120 cm | 80 cm |

- **New snow at 1800 m:** 6 days from 13 to 18 Dec; 14 Dec 0–1 cm; 18 Dec 0–2 cm.
- **Danger summary:** level 2, for 17 Dec, the seven slopes above, `above_m` 2200.

**The correction pair:**
- **The 9 Mar bulletin:** issued 2025-03-09 15:55, valid until 2025-03-10 18:00. Level 1 below 2000 m and 2 above. Slopes N, NE, NW.
- **The 10 Mar correction:** issued 2025-03-10 08:28, same valid-until, amended. Level 2 below 2000 m and 3 above. Slopes N, NE, E, W, NW.

### Tests (my call)

- **Every fixture parses,** and its danger summary builds.
- **Exact values** for `Oisans_20261216160400` and the correction pair, as above.
- **Rejected inputs**, each naming the field:
  - wrong massif;
  - unknown `LOC` value;
  - level 0 or 6;
  - `RISQUEMAXI` disagreeing with the bands;
  - `PENTE` value other than true or false;
  - missing `RESUME`;
  - broken XML;
  - XML with a DTD or entity;
  - input over 1 MB.
- **Danger summary rules:** above, below (edited copy), equal bands, area split (edited copy), no split.
- **Page:** "Riskiest slopes: … below 2,200 m".
- **Live fetch, using `httpx.MockTransport`** (no network):
  - success returns the bytes;
  - the request carries the header and parameters;
  - 401 gives the key message without the key;
  - 404 gives "no bulletin in force";
  - a timeout is passed on.
- **Settings:** the key reads from the environment and doesn't show up when printed.

### Where things go (my call)

- `src/ski_avalanche_warning_app/bulletin.py`: the models and `parse_bulletin`.
- `src/ski_avalanche_warning_app/meteofrance.py`: the settings and `fetch_live_bulletin`.
- `scripts/download_bulletins.py` and `scripts/fetch_live.py`.
- `tests/fixtures/bulletins/`: the 20 XML files and `README.md`.
- `tests/test_bulletin.py` and `tests/test_meteofrance.py`.
- `pyproject.toml`: add `httpx` and `pydantic-settings` (both already locked), and `defusedxml` (new).
- **Freddie's part:**
  - write the four pieces;
  - get the key and put it in `.env` (never in chat);
  - run `scripts/fetch_live.py` once.

### Time

This is about 6 hours against the plan's 5, because of the live fetch and the "below" case. About 1–2 hours of it is Freddie writing his four pieces.

## For later steps

- **Step 4:** write questions from the 20 fixtures. The correction pair is a ready-made "two bulletins disagree" trick question.
- **Step 5:** the sections to chunk are:
  - **danger summary:** danger wording, `summary_text`, slopes and comment, next day;
  - **avalanche problems:** problem names, `stability_text`;
  - **snowpack:** `snow_quality_text`;
  - **snow depths:** the table and new snow, written out as text.

  Tag each chunk with the section name, `issued_at` and `valid_for`.
- **Step 8:** the daily job calls `fetch_live_bulletin`. If a new bulletin fails to parse, the job keeps the last good one and reports the failure, and `/ask` declines once that one is too old. The strict parser never turns into a guess. The key goes in as a Container Apps secret. For each day covered, the latest `issued_at` wins. The archive is too late to be the daily source.

## Left to the builder

- Exact class and field names beyond those this document requires.
- How the reader walks the XML tree.
- Error message wording, as long as the key never appears.
- How the tests are split into files.
- The scripts' command-line details.
- Whether the container needs the `tzdata` package for Europe/Paris.
