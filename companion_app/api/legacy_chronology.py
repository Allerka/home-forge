"""The Legacy of Meridia chronology, dated in AD, and its own timeline.

`starverse/_world/Legacy_of_Meridia_chronology.md` holds the pre-Fall
events. Its entries open `**YYYY AD:**` with no day or month, since none were
recorded, and an `## Undated` section below them holds events the export gave
no year for. Those stay in the file: a timeline entry needs a year.

It behaves exactly as the Common Era chronology does, through the same
`api/chronicle.py`. What differs is which entries it lists and how a date is
written. A historical entry on World Anvil carries no calendar of its own; the
timeline it sits on does, and every entry on it is read in that calendar. So
the AD entries go to a timeline of their own, linked to the AD calendar there.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import chronicle  # noqa: E402
from api.chronicle import SIGNIFICANCE_DEFAULT, WORLD  # noqa: E402,F401

SOURCE = REPO / "starverse" / "_world" / "Legacy_of_Meridia_chronology.md"
OVERLAY = APP / "state" / "legacy-chronology-overlay.json"
STATE = APP / "state" / "legacy-chronology-state.json"

# The timeline the entries go to, by title, and its id, already known. It was
# made on World Anvil by hand and linked to the AD calendar there.
TIMELINE_TITLE = "Legacy of Meridia"
TIMELINE = "f886b417-e865-4356-8ec3-0968187220ae"

CALENDAR = chronicle.YearCalendar()
HEADING = CALENDAR.heading

BOOK = chronicle.Chronicle(sys.modules[__name__], CALENDAR,
                           moves="legacy-chronology-moves.json",
                           timeline_title=TIMELINE_TITLE, timeline=TIMELINE)

chronicle.expose(BOOK, globals())
