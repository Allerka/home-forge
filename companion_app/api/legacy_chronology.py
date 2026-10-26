"""The Legacy of Meridia chronology, dated in AD, and its own timeline.

`starverse/_world/Legacy_of_Meridia_chronology.md` holds the pre-Fall
events. Its entries open `**YYYY AD:**` with no day or month, since none were
recorded, and an `## Undated` section below them holds events the export gave
no year for. Those stay in the file: a timeline entry needs a year.

It is kept apart from `api/chronology.py` because the two are dated in
different calendars. A historical entry on World Anvil carries no calendar of
its own; the timeline it sits on does, and every entry on it is read in that
calendar. So the AD entries go to a timeline of their own, linked to the AD
calendar, and are found there by its title.

The shape follows the Common Era chronology: the markdown owns the dates and
the prose, and an overlay holds what belongs to the timeline alone, the title
and the significance.
"""

from __future__ import annotations

import collections
import json
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402

SOURCE = REPO / "starverse" / "_world" / "Legacy_of_Meridia_chronology.md"
OVERLAY = APP / "state" / "legacy-chronology-overlay.json"
STATE = APP / "state" / "legacy-chronology-state.json"

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"
# The timeline is made on World Anvil by hand and linked to the AD calendar
# there, and found by this title. The Common Era calendar is named so a
# timeline linked to it by mistake is refused.
TIMELINE_TITLE = "Legacy of Meridia"
CE_CALENDAR = 100517

SIGNIFICANCE_DEFAULT = 2

HEADING = re.compile(r"^\*\*(?P<year>\d+) AD:\*\*\s*", re.MULTILINE)
# Where the dated entries end. The undated ones sit below this.
SECTION = re.compile(r"^## ", re.MULTILINE)


def parse() -> list[dict]:
    """Every dated entry in the markdown, in file order.

    Keyed by year, with `#2` and on for a second entry in the same year, the
    way the Common Era chronology keys a second entry on one date.
    """
    text = SOURCE.read_text(encoding="utf-8")
    marks = list(HEADING.finditer(text))
    entries = []
    in_year: collections.Counter[int] = collections.Counter()
    for i, m in enumerate(marks):
        stop = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        section = SECTION.search(text, m.end(), stop)
        body = text[m.end(): section.start() if section else stop].strip()
        year = int(m.group("year"))
        in_year[year] += 1
        entries.append({
            "key": str(year) if in_year[year] == 1 else f"{year}#{in_year[year]}",
            "year": year,
            "heading": f"{year} AD",
            "body": body,
            "words": len(body.split()),
        })
    return entries


def undated() -> int:
    """How many entries the `## Undated` section holds."""
    text = SOURCE.read_text(encoding="utf-8")
    at = re.search(r"^## Undated\s*$", text, re.MULTILINE)
    if not at:
        return 0
    return len(re.findall(r"^\*\*[^*\n]+:\*\*", text[at.end():], re.MULTILINE))


def _load(path: pathlib.Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _title_from(body: str) -> str:
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]
    return re.sub(r"\s+", " ", first).strip().rstrip(".")[:90]


def entries() -> list[dict]:
    """The parsed entries with titles, significance and what is live applied."""
    overlay = _load(OVERLAY)
    titles = overlay.get("titles", {})
    levels = overlay.get("significance", {})
    state = _load(STATE).get("entries", {})
    return [{
        **entry,
        "title": titles.get(entry["key"]) or _title_from(entry["body"]),
        "significance": levels.get(entry["key"], SIGNIFICANCE_DEFAULT),
        "wa_id": state.get(entry["key"]),
        "titled": entry["key"] in titles,
    } for entry in parse()]


def survey() -> dict:
    rows = entries()
    live = [e for e in rows if e["wa_id"]]
    return {
        "counts": {
            "entries": len(rows),
            "live": len(live),
            "unpushed": len(rows) - len(live),
            "undated": undated(),
            "years": (f"{min(e['year'] for e in rows)}–{max(e['year'] for e in rows)} AD"
                      if rows else ""),
        },
        "source": str(SOURCE.relative_to(REPO)).replace("\\", "/"),
        "timeline": TIMELINE_TITLE,
        "timelineId": timeline(),
        "entries": rows,
    }


def timeline() -> str | None:
    """The id of the AD timeline, once it has been found on World Anvil."""
    return _load(STATE).get("timeline")


def remember_timeline(timeline_id: str) -> None:
    state = _load(STATE)
    state["timeline"] = timeline_id
    _save_state(state)


def remember(key: str, wa_id: str) -> None:
    state = _load(STATE)
    held = state.setdefault("entries", {})
    held[key] = wa_id
    state["entries"] = dict(sorted(held.items()))
    _save_state(state)


def _save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")


def set_overlay(key: str, title: str | None = None,
                significance: int | None = None) -> dict:
    """Record a title or a significance for one entry. Local only."""
    if key not in {e["key"] for e in parse()}:
        raise KeyError(key)
    overlay = _load(OVERLAY) or {"titles": {}, "significance": {}}
    overlay.setdefault("titles", {})
    overlay.setdefault("significance", {})
    if title is not None:
        if not title.strip():
            raise ValueError("a title cannot be empty")
        overlay["titles"][key] = title.strip()
    if significance is not None:
        if not 0 <= significance <= 5:
            raise ValueError("significance runs 0 to 5")
        overlay["significance"][key] = significance
    overlay["titles"] = dict(sorted(overlay["titles"].items()))
    overlay["significance"] = dict(sorted(overlay["significance"].items()))
    OVERLAY.write_text(json.dumps(overlay, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
    return next(e for e in entries() if e["key"] == key)


def set_text(key: str, body: str) -> dict:
    """Rewrite one entry's prose in the markdown. -> the entry as it now reads."""
    body = " ".join(body.split()) if "\n" not in body.strip() else body.strip()
    if not body:
        raise ValueError("an entry with no text is not an entry")
    text = SOURCE.read_text(encoding="utf-8")
    marks = list(HEADING.finditer(text))
    keys = [e["key"] for e in parse()]
    if key not in keys:
        raise KeyError(key)
    i = keys.index(key)
    m = marks[i]
    stop = marks[i + 1].start() if i + 1 < len(marks) else len(text)
    section = SECTION.search(text, m.end(), stop)
    end = section.start() if section else stop
    tail = "\n\n" if end < len(text) else "\n"
    SOURCE.write_text(text[:m.end()] + body + tail + text[end:], encoding="utf-8")
    return next(e for e in entries() if e["key"] == key)


def payload_for(entry: dict, timeline_id: str, state: str = "public") -> dict:
    """The historical entry World Anvil wants. A year and nothing finer."""
    return {
        "title": entry["title"],
        "content": W.md_to_bb(entry["body"]),
        "type": "historical",
        "significance": entry.get("significance", SIGNIFICANCE_DEFAULT),
        "year": entry["year"],
        "world": {"id": WORLD},
        "timelines": [{"id": timeline_id}],
        "state": state,
    }


# The same fields the Common Era chronology leaves out of an update, for the
# same reasons: `type` is refused on a PATCH, the world and timeline are
# already set, and publishing is the author's decision.
NOT_RESENT = ("type", "world", "timelines", "state")


def update_payload(entry: dict) -> dict:
    return {k: v for k, v in payload_for(entry, "").items() if k not in NOT_RESENT}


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
