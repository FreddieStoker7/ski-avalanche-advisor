"""Prove the Météo-France API key works: fetch, read and describe the live Oisans bulletin.

Run:  uv run python scripts/fetch_live.py [--save PATH]

The key comes from METEOFRANCE_API_KEY, normally in a local .env file (copy
.env.example to .env and paste the key after the = sign). It is never printed.
Nothing here is part of the app.
"""

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError

from ski_avalanche_warning_app.bulletin import Bulletin, parse_bulletin
from ski_avalanche_warning_app.meteofrance import (
    LiveFetchError,
    MeteoFranceSettings,
    fetch_live_bulletin,
)
from ski_avalanche_warning_app.web import describe_slopes, format_day

MISSING_KEY = (
    "METEOFRANCE_API_KEY is missing or empty: copy .env.example to .env "
    "and paste your key after the = sign."
)


def describe(bulletin: Bulletin) -> str:
    """One line, e.g. 'Oisans bulletin issued Wed 16 Dec 2026 16:04, for Thu 17 Dec 2026: …'."""
    summary = bulletin.danger_summary()
    line = (
        f"Oisans bulletin issued {format_day(bulletin.issued_at)} {bulletin.issued_at:%H:%M}, "
        f"for {format_day(summary.valid_for)}: "
        f"danger level {summary.level} ({summary.level_name})."
    )
    if slopes := describe_slopes(summary):
        line += f" Riskiest slopes: {slopes}."
    if bulletin.amended:
        line += " Corrected bulletin."
    return line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", type=Path, help="also write the raw XML to this file")
    args = parser.parse_args(argv)

    try:
        settings = MeteoFranceSettings()
    except ValidationError:
        # A fixed message: never print the settings error itself.
        print(MISSING_KEY, file=sys.stderr)
        return 1
    try:
        xml = fetch_live_bulletin(settings)
    except LiveFetchError as err:
        print(err, file=sys.stderr)
        return 1
    if args.save:
        # Saved before reading, so a bulletin that fails to parse can be looked at.
        args.save.write_bytes(xml)
        print(f"saved the raw bulletin to {args.save}")
    try:
        bulletin = parse_bulletin(xml)
    except ValueError as err:
        print(f"The bulletin could not be read: {err}", file=sys.stderr)
        return 1
    print(describe(bulletin))
    return 0


if __name__ == "__main__":
    sys.exit(main())
