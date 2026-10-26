"""The Legacy of Meridia chronology, dated in AD, and its own timeline.

`starverse/_world/Legacy_of_Meridia_chronology.md` holds the pre-Fall
events. Its entries open `**YYYY AD:**` with no day or month, since none were
recorded, and an `## Undated` section below them holds events the export gave
no year for. Those stay in the file: a timeline entry needs a year.

It behaves exactly as the Common Era chronology does, through the same
`api/chronicle.py`. What differs is which entries it lists, how a date is
written, and its timeline. A historical entry on World Anvil carries no
calendar of its own; the timeline it sits on does, and every entry on it is
read in that calendar. So the AD entries go to a timeline of their own, linked
to the AD calendar, and are found there by its title.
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

# The timeline is made on World Anvil by hand and linked to the AD calendar
# there, and found by this title. The Common Era calendar is named so a
# timeline linked to it by mistake is refused.
TIMELINE_TITLE = "Legacy of Meridia"
CE_CALENDAR = 100517

CALENDAR = chronicle.YearCalendar()
HEADING = CALENDAR.heading

BOOK = chronicle.Chronicle(sys.modules[__name__], CALENDAR,
                           moves="legacy-chronology-moves.json", nested=True,
                           timeline_title=TIMELINE_TITLE)

parse = BOOK.parse
undated = BOOK.undated
entries = BOOK.entries
survey = BOOK.survey
set_overlay = BOOK.set_overlay
set_related = BOOK.set_related
set_text = BOOK.set_text
set_date = BOOK.set_date
add = BOOK.add
blocks = BOOK.blocks
render = BOOK.render
payload_for = BOOK.payload_for
update_payload = BOOK.update_payload
remember = BOOK.remember
timeline = BOOK.timeline
remember_timeline = BOOK.remember_timeline


def pick_timeline(timelines: list[dict]) -> dict:
    """The AD timeline among the world's, by title. Raises ValueError otherwise."""
    named = [t for t in timelines if (t.get("title") or "").strip() == TIMELINE_TITLE]
    if not named:
        raise ValueError(
            f"World Anvil has no timeline titled {TIMELINE_TITLE!r}. Make one there, "
            "link it to the AD calendar, then push again.")
    if len(named) > 1:
        raise ValueError(
            f"{len(named)} timelines are titled {TIMELINE_TITLE!r}. Rename all but "
            "the AD one on World Anvil, then push again.")
    return named[0]


def check_calendar(detail: dict) -> None:
    """Refuse a timeline with no calendar, or with the Common Era one.

    A linked timeline carries `calendar: {"id": ...}`; an unlinked one carries
    none, and an AD year on it would be read in no calendar at all.
    """
    calendar = detail.get("calendar")
    calendar_id = calendar.get("id") if isinstance(calendar, dict) else None
    if calendar_id is None:
        raise ValueError(
            f"The {TIMELINE_TITLE!r} timeline has no calendar linked. Link it to the "
            "AD calendar on World Anvil, then push again.")
    if str(calendar_id) == str(CE_CALENDAR):
        raise ValueError(
            f"The {TIMELINE_TITLE!r} timeline is linked to the Common Era calendar. "
            "Link it to the AD calendar on World Anvil, then push again.")
