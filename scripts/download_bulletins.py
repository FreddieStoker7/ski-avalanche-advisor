"""Download Oisans avalanche bulletins (BRA) from Météo-France's archive on data.gouv.fr.

A dev tool for collecting test bulletins; nothing here is part of the app.

Run:  uv run python scripts/download_bulletins.py [--dest DIR] ITEM...

Each ITEM is either a day, YYYY-MM-DD (every Oisans file in that day's folder),
or an archive file name such as Oisans_20250310082800 (".xml" optional).
Folders are named for the day a bulletin was published, and appear about a day late.
"""

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import httpx

ARCHIVE = "https://files.data.gouv.fr/meteofrance/data/BULLETIN/BRA"
DEFAULT_DEST = Path("tests/fixtures/bulletins")
FILE_NAME = re.compile(r"(?i)^oisans_(\d{8})\d{6}(\.xml)?$")
LISTED_NAME = re.compile(r"(?i)oisans_\d{14}\.xml")


def folder_url(day: date) -> str:
    return f"{ARCHIVE}/{day:%Y/%m/%d}/xml/"


def names_for_day(client: httpx.Client, day: date) -> list[str] | None:
    """The Oisans file names in a day's folder, or None if the folder is missing."""
    response = client.get(folder_url(day))
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return list(dict.fromkeys(LISTED_NAME.findall(response.text)))


def download(client: httpx.Client, name: str, dest: Path) -> bool:
    """Save one archive file into dest. False if it failed."""
    target = dest / name
    if target.exists():
        print(f"already have {name}, not overwriting")
        return True
    day = date(int(name[7:11]), int(name[11:13]), int(name[13:15]))
    url = folder_url(day) + name
    response = client.get(url)
    if response.status_code != 200:
        print(f"failed: {url} returned HTTP {response.status_code}", file=sys.stderr)
        return False
    if not response.content.startswith(b"<?xml"):
        print(f"failed: {url} did not return XML", file=sys.stderr)
        return False
    target.write_bytes(response.content)
    print(f"saved {target}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument("items", nargs="+", metavar="ITEM")
    args = parser.parse_args(argv)
    args.dest.mkdir(parents=True, exist_ok=True)

    failed = False
    with httpx.Client(follow_redirects=True, timeout=30) as client:
        for item in args.items:
            try:
                if match := FILE_NAME.match(item):
                    name = item if match.group(2) else f"{item}.xml"
                    failed |= not download(client, name, args.dest)
                    continue
                try:
                    day = date.fromisoformat(item)
                except ValueError:
                    print(f"failed: {item!r} is neither a day (YYYY-MM-DD) "
                          "nor an Oisans file name", file=sys.stderr)
                    failed = True
                    continue
                names = names_for_day(client, day)
                if not names:
                    print(f"no Oisans bulletin for {day}, skipped")
                    continue
                for name in names:
                    failed |= not download(client, name, args.dest)
            except httpx.HTTPError as err:
                print(f"failed: {item}: {type(err).__name__}: {err}", file=sys.stderr)
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
