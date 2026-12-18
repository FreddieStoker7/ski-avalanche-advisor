"""Write the answer page once for each danger level (1-5) so the badges can be
checked by eye before real bulletins exist. Nothing here is served by the app.

Run:  uv run python scripts/preview_page.py
then open the printed files in a browser.
"""

import tempfile
from datetime import date
from pathlib import Path

from ski_avalanche_warning_app.answering import BRA_DATASET
from ski_avalanche_warning_app.models import DISCLAIMER, AskResponse, DangerSummary
from ski_avalanche_warning_app.web import render_page

QUESTION = "Is it safe to ski off-piste at Les Deux Alpes tomorrow, and which slopes are riskiest?"
ANSWER = (
    "PREVIEW ONLY, NOT REAL DATA. This sample shows how a level-{level} answer looks.\n\n"
    "A real answer will explain the danger in plain English and cite the bulletin."
)


def main() -> None:
    out_dir = Path(tempfile.mkdtemp(prefix="ski-page-preview-"))
    for level in range(1, 6):
        response = AskResponse(
            answer=ANSWER.format(level=level),
            summary=DangerSummary(
                level=level,
                valid_for=date(2026, 12, 18),
                riskiest_aspects=["N", "NE", "E"],
                above_m=2200,
            ),
            citations=[BRA_DATASET],
            disclaimer=DISCLAIMER,
        )
        path = out_dir / f"level-{level}.html"
        path.write_text(render_page(question=QUESTION, response=response), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
