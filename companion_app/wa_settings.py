"""The world's own settings: the values behind World Anvil's configuration pages.

The World Meta prose is in this corpus because it is prose that had one copy
and no history. These are not that. They are single short values — the name of
an era, a day number, a switch — and a markdown file holding one word each
would be a worse record than the site's own. So they are read and written where
they live, with no file behind them.

What this adds is the part the site does not: the value next to what it means,
the whole set on one page, and a refusal to overwrite a value that moved while
the page was open. Each change carries what the page was shown; if the site no
longer says that, the change is reported and dropped rather than sent.

**The keys are World Anvil's**, read from a live granularity-2 world and
checked against the published schema for `PATCH /world`. The labels, the notes
and the grouping are this tool's and can be reworded freely.

The month and day are offered as the calendar's own months rather than as bare
numbers, because a month index means nothing without the calendar that gives it
a name. The calendar is read alongside the world for that reason.
"""

from __future__ import annotations

import json
from typing import Any, Callable

# group -> (title, blurb, fields). A field is:
#   key    World Anvil's, never reworded
#   label  this tool's
#   kind   how the page shows it: line | number | month | calendar
#   note   why it is here, or what World Anvil does with it
#
# Every one of these is nullable in the live reading or in the published
# schema, so an emptied box sends null and says so first.
GROUPS: dict[str, tuple[str, str, tuple[dict[str, str], ...]]] = {
    "era": (
        "Era and calendar",
        "How World Anvil names and dates this world's years.",
        (
            {"key": "timePos", "label": "Era after the epoch", "kind": "line",
             "note": "Meridia counts from the Fall."},
            {"key": "timePosAbbr", "label": "Its abbreviation", "kind": "line",
             "note": "The CE in CE 1016."},
            {"key": "timeNeg", "label": "Era before the epoch", "kind": "line",
             "note": ""},
            {"key": "timeNegAbbr", "label": "Its abbreviation", "kind": "line",
             "note": ""},
            {"key": "timeCurrentYear", "label": "Current year", "kind": "line",
             "note": "A year is text here, so it can carry a numeral system "
                     "of its own."},
            {"key": "timeCurrentMonth", "label": "Current month",
             "kind": "month",
             "note": "The month's place in the calendar, counting from one."},
            {"key": "timeCurrentDay", "label": "Current day", "kind": "number",
             "note": "The day within that month, not the day of the year."},
            {"key": "timeCurrentDescription", "label": "Current date in words",
             "kind": "line",
             "note": "Shown as written. World Anvil does not build it from "
                     "the three above."},
            {"key": "defaultCalendar", "label": "Calendar", "kind": "calendar",
             "note": "Which of the world's calendars dates are read against."},
            {"key": "worldDateFormat", "label": "Date format", "kind": "line",
             "note": "Empty here and undocumented, so nothing in this tool "
                     "knows what it accepts."},
        ),
    ),
}

FIELDS: dict[str, dict[str, str]] = {field["key"]: field
                                     for _, _, fields in GROUPS.values()
                                     for field in fields}


def _months(calendar: dict) -> list[dict[str, Any]]:
    """A calendar's months, with their lengths where it gives them.

    The names come back as a plain list. The lengths are inside the editor's
    own metadata blob, which is read for them and ignored when it does not
    parse — a day is still checked against the year when that happens, just
    not against the month.
    """
    names = [str(name) for name in (calendar.get("months") or [])]
    lengths: dict[int, int] = {}
    try:
        meta = json.loads(calendar.get("systemMetadata") or "{}")
        for place, month in enumerate(meta.get("months") or [], start=1):
            length = int(month.get("length"))
            if length > 0:
                lengths[place] = length
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
        lengths = {}
    return [{"place": place, "name": name, "days": lengths.get(place)}
            for place, name in enumerate(names, start=1)]


def calendar_in_use(live: dict, calendars: list[dict]) -> dict | None:
    """The calendar this world's dates are read against, if that is knowable.

    The world names one in `defaultCalendar`. When it names none and the world
    holds exactly one calendar, that is the one — there is nothing else it
    could mean, and a month number is worth naming rather than leaving bare.
    """
    named = live.get("defaultCalendar")
    if named is not None:
        for calendar in calendars:
            if str(calendar.get("id")) == str(named):
                return calendar
        return None
    return calendars[0] if len(calendars) == 1 else None


def _shown(field: dict, value: Any, months: list[dict],
           calendars: list[dict]) -> str:
    """The value as a person reads it: a month by name, a calendar by title."""
    if value is None or value == "":
        return ""
    if field["kind"] == "month":
        for month in months:
            if str(month["place"]) == str(value):
                return f"{value} — {month['name']}"
        return str(value)
    if field["kind"] == "calendar":
        for calendar in calendars:
            if str(calendar.get("id")) == str(value):
                return str(calendar.get("title") or value)
        return str(value)
    return str(value)


def read(live: dict, calendars: list[dict]) -> list[dict]:
    """Every group, with each field's live value and how to offer it."""
    using = calendar_in_use(live, calendars)
    months = _months(using) if using else []
    out = []
    for group, (title, blurb, fields) in GROUPS.items():
        rows = []
        for field in fields:
            value = live.get(field["key"])
            rows.append({
                **field,
                "value": "" if value is None else str(value),
                "shown": _shown(field, value, months, calendars),
                "empty": value is None or value == "",
            })
        out.append({
            "group": group, "title": title, "blurb": blurb, "fields": rows,
            "months": months,
            "calendars": [{"id": str(c.get("id")), "title": c.get("title")}
                          for c in calendars],
        })
    return out


def coerce(key: str, text: str, live: dict, calendars: list[dict]) -> Any:
    """What to send for what was typed, or a ValueError saying why not.

    An empty box sends null. Every field here is nullable, and emptying one is
    a change somebody can mean.
    """
    field = FIELDS.get(key)
    if field is None:
        raise ValueError(f"no setting called {key!r}")
    text = (text or "").strip()
    if not text:
        return None

    if field["kind"] == "line":
        return text

    if field["kind"] == "calendar":
        known = {str(c.get("id")) for c in calendars}
        if text not in known:
            raise ValueError(f"{text!r} is not one of this world's calendars")
        return text

    try:
        number = int(text)
    except ValueError:
        raise ValueError(f"{field['label']} wants a whole number") from None
    if number < 1:
        raise ValueError(f"{field['label']} counts from one")

    using = calendar_in_use(live, calendars)
    months = _months(using) if using else []
    if field["kind"] == "month":
        if months and number > len(months):
            raise ValueError(
                f"{using.get('title')} has {len(months)} months")
        return number

    # A day, which the month it falls in is the judge of.
    place = live.get("timeCurrentMonth")
    for month in months:
        if str(month["place"]) == str(place) and month["days"]:
            if number > month["days"]:
                raise ValueError(
                    f"{month['name']} is {month['days']} days long")
    return number


def _same(one: Any, two: Any) -> bool:
    """Whether two values say the same thing, across the JSON round trip.

    A month comes back from the page as text and from World Anvil as an
    integer, and null and the empty box are the same absence.
    """
    return ("" if one is None else str(one)) == ("" if two is None else str(two))


def plan(live: dict, changes: dict[str, dict], calendars: list[dict]) -> dict:
    """What each requested change would do, before anything is sent.

    `changes` is `{key: {"was": what the page was shown, "now": what was
    typed}}`. A field whose live value no longer matches `was` is refused: the
    site moved under the page, and overwriting it is not this tool's call.
    """
    sending: dict[str, Any] = {}
    held, unchanged = [], []
    for key, change in changes.items():
        field = FIELDS.get(key)
        label = field["label"] if field else key
        try:
            value = coerce(key, str(change.get("now") or ""), live, calendars)
        except ValueError as exc:
            held.append({"key": key, "label": label, "why": str(exc)})
            continue
        current = live.get(key)
        if _same(value, current):
            unchanged.append({"key": key, "label": label})
            continue
        if not _same(change.get("was"), current):
            held.append({
                "key": key, "label": label,
                "why": "it changed on World Anvil since this page read it, "
                       f"and now says {current!r}",
            })
            continue
        sending[key] = value
    return {"sending": sending, "held": held, "unchanged": unchanged}


def push(live: dict, changes: dict[str, dict], calendars: list[dict],
         patch: Callable[[dict], None],
         refetch: Callable[[], dict]) -> dict:
    """Send what survives the plan, then read the world back to confirm it.

    The names here are the settings page's own — `sent`, `held`, `notKept` —
    because the answer is merged with the world's file status on the way out
    and `refused` and `failed` already mean something else there.
    """
    decided = plan(live, changes, calendars)
    sending = decided["sending"]
    answer = {"held": decided["held"], "unchanged": decided["unchanged"]}
    if not sending:
        return {**answer, "sent": [], "notKept": [], "verified": True}

    patch(sending)
    after = refetch()
    lost = [key for key, value in sending.items()
            if not _same(after.get(key), value)]
    named = [{"key": key, "label": FIELDS[key]["label"]} for key in sending
             if key not in lost]
    return {**answer, "sent": named,
            "notKept": [{"key": key, "label": FIELDS[key]["label"]}
                        for key in lost],
            "verified": not lost}
