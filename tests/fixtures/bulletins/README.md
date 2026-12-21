# Test bulletins

Real Oisans avalanche bulletins (BRA, *bulletin d'estimation du risque d'avalanche*) from Météo-France, kept exactly as downloaded. The tests parse them; nothing in the app reads them.

- **Source:** Météo-France's archive at <https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA/>. The dataset page is [Bulletin d'estimation du risque d'avalanche](https://www.data.gouv.fr/en/datasets/bulletin-destimation-du-risque-davalanche) on data.gouv.fr.
- **Licence:** reused under the [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/). Data: Météo-France.
- **Downloading them again:** `uv run python scripts/download_bulletins.py Oisans_20261216160400`. Pass a file name, or a day such as `2026-12-16` for every Oisans file that day.

Each file is named by its archive file name. These 20 cover every case found in 235 real bulletins:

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
| `Oisans_20261216160400` | Most recent; its values are hand-checked in `tests/test_bulletin.py` |
