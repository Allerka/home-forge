"""The Common Era chronology, read out of the markdown that owns it.

`meridia/_world/World_Chronology.md` is authoritative for dates, so it
is the source here and `chronology.json` is a parse of it rather than a second
copy to keep in step. That file had drifted: it held 104 entries against the
markdown's 106, missing the two the v2 revision pass added, which is why the
live timeline is short by the same two.

Everything a chronology does is in `api/chronicle.py`, shared with the AD one
for Legacy of Meridia; this module names the files, the calendar and the
timeline, and keeps the names the rest of the app reads it by. The Types an
entry can be given are the world's, and are kept here for both.
"""

from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import chronicle  # noqa: E402
from api.chronicle import (  # noqa: E402,F401 - read from here by the rest of the app
    NOT_RESENT, OFFERED, RELATED, RELATED_MANY, RELATED_ONE, SIGNIFICANCE_DEFAULT,
    WORLD, _link, related_landed, related_payload,
)

SOURCE = REPO / "meridia" / "_world" / "World_Chronology.md"
OVERLAY = APP / "state" / "chronology-overlay.json"
STATE = APP / "state" / "chronology-state.json"

TIMELINE = "3a19d4c2-d5ba-48ed-b60d-6e0a07414949"   # History (Timeline View)

CALENDAR = chronicle.WorldCalendar()
MONTHS = CALENDAR.months
MONTH_NUMBER = {name: i + 1 for i, name in enumerate(MONTHS)}
HEADING = CALENDAR.heading

BOOK = chronicle.Chronicle(sys.modules[__name__], CALENDAR,
                           moves="chronology-moves.json", timeline=TIMELINE)

parse = BOOK.parse
entries = BOOK.entries
survey = BOOK.survey
set_overlay = BOOK.set_overlay
set_related = BOOK.set_related
set_text = BOOK.set_text
set_date = BOOK.set_date
add = BOOK.add
blocks = BOOK.blocks
render = BOOK.render
bbcode = BOOK.bbcode
payload_for = BOOK.payload_for
update_payload = BOOK.update_payload
remember = BOOK.remember
record_move = BOOK.record_move
_state = BOOK.state
_overlay = BOOK.overlay
_save_overlay = BOOK.save_overlay
_move_sidecars = BOOK._move_sidecars
_title_from = chronicle._title_from


# The editor's Type list. No endpoint lists it, and the entries listing does not
# carry an entry's type, so it is gathered: whatever was read off the editor
# page, every type a read of a live entry has returned, and every type set on
# either timeline. Kept in `state/`, which is tracked, so the server has it.
TYPES = APP / "state" / "history-types.json"


def types() -> list[dict]:
    """The Types an entry can be given, as far as they are known. By title."""
    from api import legacy_chronology
    found: dict[str, dict] = {}
    if TYPES.is_file():
        for row in json.loads(TYPES.read_text(encoding="utf-8")):
            found[row["id"]] = {"id": row["id"], "title": row["title"]}
    for book in (BOOK, legacy_chronology.BOOK):
        for held in book.overlay().get("related", {}).values():
            if held.get("type"):
                found.setdefault(held["type"]["id"], held["type"])
    return sorted(found.values(), key=lambda t: t["title"].lower())


def remember_type(category: dict | None) -> None:
    """Keep a Type a live entry carried, so it can be offered for others."""
    if not isinstance(category, dict) or not category.get("id"):
        return
    held = json.loads(TYPES.read_text(encoding="utf-8")) if TYPES.is_file() else []
    if any(row["id"] == category["id"] for row in held):
        return
    held.append({"id": category["id"], "title": category.get("title") or ""})
    TYPES.write_text(json.dumps(held, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")
