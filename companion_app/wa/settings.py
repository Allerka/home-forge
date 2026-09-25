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
#   key     World Anvil's, never reworded
#   label   this tool's
#   kind    how the page shows it, and what it accepts:
#             line      short text
#             text      prose, in a box
#             number    a whole number, `least` or zero and up
#             switch    a boolean
#             choice    one of `choices`
#             month     a place in the calendar, offered by name
#             calendar  one of the world's calendars
#             read      shown and not editable, for a stated reason
#   note    why it is here, or what World Anvil does with it
#   loose   true when the field comes back live but is in no published
#           schema, so sending it is a guess this tool makes visible
#
# An emptied box sends null. Every editable field here is nullable in the
# live reading or in the published schema for PATCH /world.
GROUPS: dict[str, tuple[str, str, tuple[dict[str, Any], ...]]] = {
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
    "identity": (
        "What the world is called",
        "The name, the blurb, and what search engines are told.",
        (
            {"key": "title", "label": "Title", "kind": "line", "note": ""},
            {"key": "subtitle", "label": "Subtitle", "kind": "line",
             "note": "Shown under the title on the world's front page."},
            {"key": "description", "label": "Description", "kind": "text",
             "note": "The world's own blurb. BBCode, as the site stores it."},
            {"key": "excerpt", "label": "Excerpt", "kind": "text",
             "note": "The short form, where a list of worlds shows one."},
            {"key": "tags", "label": "Tags", "kind": "line",
             "note": "Comma separated, in one string."},
            {"key": "goalWords", "label": "Word goal", "kind": "number",
             "least": 0, "note": "What the progress figures count towards."},
            {"key": "copyright", "label": "Copyright", "kind": "line",
             "note": ""},
            {"key": "worldCreditsOverride", "label": "Credits", "kind": "text",
             "note": "Replaces the credits World Anvil would write itself."},
            {"key": "metaTitle", "label": "Search title", "kind": "line",
             "note": "What a search engine is given. Empty means the title."},
            {"key": "metaDescription", "label": "Search description",
             "kind": "text", "note": ""},
        ),
    ),
    "display": (
        "What a reader is shown",
        "Which parts of an article and of the world appear to somebody "
        "reading it.",
        (
            {"key": "displayToC", "label": "Table of contents",
             "kind": "switch", "loose": True, "note": ""},
            {"key": "placementToc", "label": "…placed", "kind": "choice",
             "choices": ("left", "center", "right"), "note": ""},
            {"key": "displayMaps", "label": "Maps", "kind": "switch",
             "loose": True, "note": ""},
            {"key": "placementMaps", "label": "…placed", "kind": "choice",
             "choices": ("left", "center", "right"), "note": ""},
            {"key": "displayTimelines", "label": "Timelines", "kind": "switch",
             "loose": True, "note": ""},
            {"key": "placementTimelines", "label": "…placed", "kind": "choice",
             "choices": ("left", "center", "right"), "note": ""},
            {"key": "displayRecentArticles", "label": "Recent articles",
             "kind": "switch", "note": ""},
            {"key": "displayOtherArticles", "label": "Other articles",
             "kind": "switch", "note": ""},
            {"key": "displayArticleTooltips", "label": "Tooltips on links",
             "kind": "switch",
             "note": "A mention shows the target's excerpt on hover."},
            {"key": "displayBlockHeaders", "label": "Block headers",
             "kind": "switch", "note": ""},
            {"key": "displaySharingButtons", "label": "Sharing buttons",
             "kind": "switch", "note": ""},
            {"key": "displaySocials", "label": "Social links",
             "kind": "switch", "loose": True,
             "note": "The five handles below."},
            {"key": "displayFollowers", "label": "Followers",
             "kind": "switch", "loose": True, "note": ""},
            {"key": "displayDiscussionBoards", "label": "Discussion boards",
             "kind": "switch", "loose": True, "note": ""},
            {"key": "displayCommunityFeatures", "label": "Community features",
             "kind": "switch", "note": ""},
            {"key": "displayCampaigns", "label": "Campaigns", "kind": "switch",
             "note": ""},
            {"key": "displayHeroes", "label": "Heroes", "kind": "switch",
             "note": ""},
            {"key": "displayWorldMeta", "label": "World meta",
             "kind": "switch",
             "note": "Whether the prose below this page is public."},
            {"key": "displaySecureLinks", "label": "Secure links",
             "kind": "switch", "note": ""},
            {"key": "displayDefaultTheme", "label": "Default theme",
             "kind": "switch", "note": ""},
            {"key": "displayBootstrapVersion", "label": "Layout version",
             "kind": "choice", "choices": ("bs3", "bs5"),
             "note": "Which of World Anvil's two page layouts this world "
                     "uses."},
        ),
    ),
    "access": (
        "Who reaches it",
        "What is private by default, and what a follower is called.",
        (
            {"key": "articlesPrivateOnCreation",
             "label": "New articles start private", "kind": "switch",
             "note": ""},
            {"key": "openSecrets", "label": "Secrets are open",
             "kind": "switch", "note": ""},
            {"key": "activateVisibilityToggle", "label": "Visibility toggle",
             "kind": "switch",
             "note": "Gives a reader a switch for private content they can "
                     "already see."},
            {"key": "activationDescription", "label": "Activation text",
             "kind": "text",
             "note": "Shown to somebody arriving with the access code."},
            {"key": "followersNominal", "label": "A follower is called",
             "kind": "line", "note": "Empty means World Anvil's own word."},
            {"key": "followersPlural", "label": "…and several are",
             "kind": "line", "note": ""},
            {"key": "lockSlug", "label": "Lock the address",
             "kind": "switch",
             "note": "Stops the world's URL changing when its title does."},
            {"key": "markCompleteWorldMeta", "label": "World meta is finished",
             "kind": "switch",
             "note": "World Anvil's own checklist, not this tool's."},
        ),
    ),
    "elsewhere": (
        "Where else the world is",
        "Handles and hooks. Each is the account name, as World Anvil asks "
        "for it.",
        (
            {"key": "twitter", "label": "Twitter", "kind": "line", "note": ""},
            {"key": "facebook", "label": "Facebook", "kind": "line",
             "note": ""},
            {"key": "patreon", "label": "Patreon", "kind": "line", "note": ""},
            {"key": "twitch", "label": "Twitch", "kind": "line", "note": ""},
            {"key": "discord", "label": "Discord", "kind": "line", "note": ""},
            {"key": "webhookGlobal", "label": "Webhook", "kind": "line",
             "note": "Where World Anvil announces changes to this world."},
            {"key": "gatrackingcode", "label": "Analytics code",
             "kind": "line", "note": ""},
        ),
    ),
    "fixed": (
        "What the site says, and this tool will not change",
        "Read here, changed on World Anvil. Each of these either costs "
        "something to get wrong or is not a setting at all.",
        (
            {"key": "state", "label": "Visibility", "kind": "read",
             "note": "The switch that makes the whole world readable by "
                     "anyone. It belongs on the site, where what it does is "
                     "spelled out."},
            {"key": "slug", "label": "Address", "kind": "read",
             "note": "Every link to this world is built on it."},
            {"key": "url", "label": "Its URL", "kind": "read", "note": ""},
            {"key": "accessCode", "label": "Access code", "kind": "read",
             "note": "What lets somebody into a private world."},
            {"key": "editor", "label": "Editor", "kind": "read",
             "note": "Which article editor this world opens in."},
            {"key": "genres", "label": "Genres", "kind": "read",
             "note": "Chosen from World Anvil's own list."},
            {"key": "rpgsystems", "label": "Game systems", "kind": "read",
             "note": ""},
            {"key": "owner", "label": "Owner", "kind": "read", "note": ""},
            {"key": "countArticles", "label": "Articles", "kind": "read",
             "note": ""},
            {"key": "countMaps", "label": "Maps", "kind": "read", "note": ""},
            {"key": "countTimelines", "label": "Timelines", "kind": "read",
             "note": ""},
            {"key": "countFollowers", "label": "Followers", "kind": "read",
             "note": ""},
            {"key": "views", "label": "Views", "kind": "read", "note": ""},
            {"key": "creationDate", "label": "Made", "kind": "read",
             "note": ""},
            {"key": "updateDate", "label": "Last touched", "kind": "read",
             "note": "Moves whenever anything in the world changes, which is "
                     "why a change here is checked field by field."},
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
    named = _text(live.get("defaultCalendar"))
    if named:
        for calendar in calendars:
            if str(calendar.get("id")) == named:
                return calendar
        return None
    return calendars[0] if len(calendars) == 1 else None


def _plain(value: Any) -> str:
    """A World Anvil value as a line of text.

    The read-only group holds whatever the API sends, which is sometimes a
    list of tagged objects and sometimes a date wrapped in a timezone. Both
    have a title or a date inside them and nothing else worth showing.
    """
    if isinstance(value, dict):
        if value.get("title"):
            return str(value["title"]).strip()
        # A date arrives with six digits of microsecond nobody is reading.
        return str(value.get("date") or "").strip()[:19]
    if isinstance(value, list):
        return ", ".join(part for part in (_plain(one) for one in value) if part)
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


def _shown(field: dict, value: Any, months: list[dict],
           calendars: list[dict]) -> str:
    """The value as a person reads it: a month by name, a calendar by title."""
    if not _text(value) and field["kind"] != "read":
        return ""
    if value is None or value == "":
        return ""
    if field["kind"] == "month":
        for month in months:
            if str(month["place"]) == str(value):
                return f"{value} — {month['name']}"
        return str(value)
    if field["kind"] == "calendar":
        # The live value is the whole calendar record; `_text` takes its id,
        # which is what the page offers and what a write sends.
        for calendar in calendars:
            if str(calendar.get("id")) == _text(value):
                return str(calendar.get("title") or _text(value))
        return _text(value)
    return _plain(value)


def read(live: dict, calendars: list[dict]) -> list[dict]:
    """Every group, with each field's live value and how to offer it."""
    using = calendar_in_use(live, calendars)
    months = _months(using) if using else []
    out = []
    for group, (title, blurb, fields) in GROUPS.items():
        rows = []
        for field in fields:
            value = live.get(field["key"])
            # Everything crosses to the page as text, `_text` being the one
            # form values are compared in on the way back. The read-only group
            # is the exception: it is shown and never returned, so it can be
            # rendered for a person instead.
            plain = _plain(value) if field["kind"] == "read" else _text(value)
            rows.append({
                "note": "", "loose": False, "choices": (), **field,
                "value": plain,
                "shown": _shown(field, value, months, calendars),
                # What the page shows in the box, so a field naming a thing
                # counts as set once that thing is named.
                "empty": not plain,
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
    if field["kind"] == "read":
        raise ValueError(f"{field['label']} is read here and changed on "
                         "World Anvil")
    text = (text or "").strip()
    if not text:
        return None

    if field["kind"] in ("line", "text"):
        return text

    if field["kind"] == "switch":
        if text not in ("true", "false"):
            raise ValueError(f"{field['label']} is on or off, not {text!r}")
        return text == "true"

    if field["kind"] == "choice":
        if text not in field["choices"]:
            raise ValueError(f"{field['label']} is one of "
                             + ", ".join(field["choices"]))
        return text

    if field["kind"] == "calendar":
        known = {str(c.get("id")) for c in calendars}
        if text not in known:
            raise ValueError(f"{text!r} is not one of this world's calendars")
        # A reference, not the id on its own. World Anvil's published schema
        # calls this a string and answers 200 with success true to a string,
        # to an integer and to this — and keeps only this. Two of the three
        # are discarded without a word, which is why every write here is read
        # back before it is called sent.
        return {"id": int(text)}

    least = field.get("least", 1)
    try:
        number = int(text)
    except ValueError:
        raise ValueError(f"{field['label']} wants a whole number") from None
    if number < least:
        raise ValueError(f"{field['label']} counts from {least}")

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


def _text(value: Any) -> str:
    """One value in the one form everything here is compared in.

    Everything crosses to the page as text, so the comparison happens there
    too. A month is an integer on the site and a string in the box; a switch
    is a boolean on the site and "true" in the box; null and an empty box are
    the same absence.

    A field naming another thing is three shapes at once: the id in the box,
    the `{"id": n}` a write sends, and the whole record a read gives back. All
    three are that id.
    """
    if value is None:
        return ""
    if isinstance(value, dict):
        return "" if value.get("id") is None else str(value["id"])
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _same(one: Any, two: Any) -> bool:
    """Whether two values say the same thing, across the JSON round trip."""
    return _text(one) == _text(two)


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
