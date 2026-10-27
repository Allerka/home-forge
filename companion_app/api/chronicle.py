"""A chronology: dated entries in a markdown file, and the timeline they go to.

There are two, the Common Era one and the AD one for Legacy of Meridia, and
they behave the same way. What differs is which entries each lists and how a
date is written: the Common Era calendar has ten months of 28 days, and the AD
entries carry a year and nothing finer, since none were recorded. A calendar
says that much (`WorldCalendar`, `YearCalendar`); everything else is the
one `Chronicle` below.

The markdown owns the dates and the prose. An overlay holds what belongs to
the timeline alone: the title, the significance, and the Type and articles an
entry links to. A state file, kept per machine, holds each live entry's World
Anvil id. Entries are keyed by date, so adding one in the middle renumbers
nothing; a second entry on one date carries `#2`, and so on. Moving an entry's
date moves its key, and its overlay and id go with it.

The file's own paths are read from the module that owns them each time they
are wanted, so the suite can point a chronology at scratch files.
"""

from __future__ import annotations

import collections
import json
import pathlib
import re
import sys
import types

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"
SIGNIFICANCE_DEFAULT = 2

# Where the dated entries end. Anything from the first section heading after
# them on is kept as it stands: the AD file's undated entries sit there.
SECTION = re.compile(r"^## ", re.MULTILINE)


# ---------------------------------------------------------------------------
# How each chronology writes a date
# ---------------------------------------------------------------------------

class WorldCalendar:
    """The Common Era calendar: ten months of 28 days, a day or a span of days."""

    era = "CE"
    # "14 Secundo, CE 180": the era goes before the year.
    era_first = True
    # The world's Common Era calendar, as World Anvil numbers it.
    wa_calendar = 100517
    months = ["Primo", "Secundo", "Tertio", "Quarto", "Quinto",
              "Sexto", "Septimo", "Octavo", "Nono", "Decimo"]
    days = 28
    # **DD Month, CE YYY:** or **DD-DD Month, CE YYY:**
    heading = re.compile(
        r"^\*\*(?P<start>\d+)(?:-(?P<end>\d+))?\s+(?P<month>[A-Za-z]+),\s*CE\s*(?P<year>\d+):\*\*\s*",
        re.MULTILINE)

    def number(self, month: str) -> int | None:
        return self.months.index(month) + 1 if month in self.months else None

    def day_of_year(self, month: str, day: int) -> int:
        return (self.months.index(month) * self.days if month in self.months else 0) + day

    def read(self, m: re.Match) -> dict:
        day = int(m.group("start"))
        return {"year": int(m.group("year")), "month": m.group("month"),
                "day_start": day,
                "day_end": int(m.group("end")) if m.group("end") else None,
                "day_of_year": self.day_of_year(m.group("month"), day)}

    def write(self, d: dict) -> str:
        days = f"{d['day_start']}-{d['day_end']}" if d.get("day_end") else str(d["day_start"])
        return f"**{days} {d['month']}, CE {d['year']}:**"

    def date_key(self, d: dict) -> str:
        return f"{d['year']}-{d['month']}-{d['day_start']}"

    def order(self, d: dict) -> tuple:
        return (d["year"], self.day_of_year(d["month"], d["day_start"]))

    def check(self, year: int, month: str | None, day_start: int | None,
              day_end: int | None) -> None:
        if year < 1:
            raise ValueError("an Common Era year starts at 1")
        if month not in self.months:
            raise ValueError(f"no month named {month!r}")
        if day_start is None or not 1 <= day_start <= self.days:
            raise ValueError(f"a month is {self.days} days")
        # Without this a span could be written backwards, or off the end of the
        # month, straight into canon.
        if day_end is not None and not day_start <= day_end <= self.days:
            raise ValueError("the end of a range falls before its start")

    def payload(self, d: dict) -> dict:
        """The date as a historical entry takes it. Months count from one, and a
        span carries its own ending date with displayRange set."""
        body: dict = {}
        month = self.number(d.get("month") or "")
        if month:
            body["month"] = month
        if d.get("day_start"):
            body["day"] = d["day_start"]
        if d.get("day_end"):
            body["endingYear"] = d["year"]
            if month:
                body["endingMonth"] = month
            body["endingDay"] = d["day_end"]
            body["displayRange"] = True
        return body

    def span(self, low: int, high: int) -> str:
        return f"CE {low}–{high}"

    def describe(self) -> dict:
        return {"era": self.era, "eraFirst": self.era_first,
                "months": self.months, "days": self.days}


class YearCalendar:
    """The AD calendar as the Legacy of Meridia entries use it: a year alone."""

    era = "AD"
    # "4279 AD": the era follows the year.
    era_first = False
    # Made on the site by hand; its id is not recorded here, so its timeline is
    # held to any calendar but another chronology's.
    wa_calendar = None
    months = None
    days = None
    heading = re.compile(r"^\*\*(?P<year>\d+) AD:\*\*\s*", re.MULTILINE)

    def number(self, month: str) -> None:
        return None

    def read(self, m: re.Match) -> dict:
        return {"year": int(m.group("year")), "month": None, "day_start": None,
                "day_end": None, "day_of_year": None}

    def write(self, d: dict) -> str:
        return f"**{d['year']} AD:**"

    def date_key(self, d: dict) -> str:
        return str(d["year"])

    def order(self, d: dict) -> tuple:
        return (d["year"],)

    def check(self, year: int, month: str | None, day_start: int | None,
              day_end: int | None) -> None:
        if year < 1:
            raise ValueError("a year is a positive number")
        if month or day_start or day_end:
            raise ValueError("these entries carry a year and nothing finer")

    def payload(self, d: dict) -> dict:
        return {}

    def span(self, low: int, high: int) -> str:
        return f"{low}–{high} AD"

    def describe(self) -> dict:
        return {"era": self.era, "eraFirst": self.era_first,
                "months": None, "days": None}


# Every calendar a chronology uses, so a timeline can be held to its own.
CALENDARS = (WorldCalendar, YearCalendar)


# ---------------------------------------------------------------------------
# The Type and the links an entry carries on its timeline
# ---------------------------------------------------------------------------

# As World Anvil names them, read from a live entry at granularity 2: Sample
# Event, which the author made in the editor on 29 September 2026 with every
# field filled. The editor's Type is `category`, a HistoricalEntryCategory
# object; `type` is the entry's kind, always "historical", and is refused on
# an update. `article`, `location` and `species` hold one article each;
# `characters` and `organizations` hold a list, and appear from granularity 2
# only. `report` and `militaryConflict` came back empty with everything filled,
# so the editor does not offer them and neither does this.
RELATED_ONE = ("article", "location", "species")
RELATED_MANY = ("characters", "organizations")
RELATED = ("type", *RELATED_ONE, *RELATED_MANY)

# Which of the corpus's templates each link is offered from. Each names its
# target's World Anvil class: the sample's location was a Location and its
# species a Species. A settlement or a landmark is a class of its own, so it
# goes under the related article.
OFFERED = {
    "article": None,                 # any article at all
    "location": ("location",),
    "species": ("species",),
    "characters": ("person",),
    "organizations": ("organization",),
}

# Fields never resent when updating a live entry. `type` returns 500 on a PATCH
# where every other field returns 200; the world and timeline the entry already
# belongs to do not need resending; and `state` is the author's decision about
# whether the entry is published, not this tool's.
NOT_RESENT = ("type", "world", "timelines", "state")


def _link(value, field: str):  # noqa: ANN001, ANN202 - one link, or none
    if value is None:
        return None
    if (not isinstance(value, dict) or not isinstance(value.get("id"), str)
            or not value["id"].strip()):
        raise ValueError(f"{field} needs an id")
    return {"id": value["id"].strip(), "title": str(value.get("title") or "").strip()}


def related_payload(related: dict) -> dict:
    """What World Anvil is sent for an entry's type and links.

    A link goes by id alone, the way an article's sidebar links do. The title
    is kept locally only so the page can say what is linked.
    """
    body: dict = {}
    if "type" in related:
        body["category"] = {"id": related["type"]["id"]} if related["type"] else None
    for field in RELATED_ONE:
        if field in related:
            body[field] = {"id": related[field]["id"]} if related[field] else None
    for field in RELATED_MANY:
        if field in related:
            body[field] = [{"id": item["id"]} for item in related[field]]
    return body


def related_landed(sent, got) -> bool:  # noqa: ANN001 - payload and live values
    """Whether one type or link field reads back as it was sent."""
    if isinstance(sent, list):
        return sorted(i["id"] for i in sent) == sorted(
            i.get("id") for i in (got or []) if isinstance(i, dict))
    if sent is None:
        return not got
    return isinstance(got, dict) and got.get("id") == sent["id"]


def _title_from(body: str) -> str:
    """A title cut from the opening sentence, where the overlay gives none."""
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]
    first = re.sub(r"\s+", " ", first).strip().rstrip(".")
    return first[:90]


def _load(path: pathlib.Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: pathlib.Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# One chronology
# ---------------------------------------------------------------------------

class Chronicle:
    """A chronology file and its timeline, read and written the one way.

    `home` is the module holding SOURCE, OVERLAY and STATE, read each time.
    `moves` names the file beside the overlay where moved dates are kept.
    `timeline_title` is the World Anvil timeline the entries go to, found by
    that title the first time and remembered; `timeline` is its id where it is
    already known, so it need not be looked for.

    The state file holds the entries' ids under "entries", with the timeline's
    id beside them. The Common Era file once held its ids at the top level,
    and is still read that way until it is next written.
    """

    def __init__(self, home: types.ModuleType, calendar, moves: str,  # noqa: ANN001
                 timeline_title: str, timeline: str | None = None) -> None:
        self.home = home
        self.calendar = calendar
        self.moves_name = moves
        self.timeline_title = timeline_title
        self.timeline_id = timeline

    # The files, read from the owning module so a check can repoint them.
    @property
    def source(self) -> pathlib.Path:
        return self.home.SOURCE

    @property
    def overlay_path(self) -> pathlib.Path:
        return self.home.OVERLAY

    @property
    def state_path(self) -> pathlib.Path:
        return self.home.STATE

    # -- reading ------------------------------------------------------------

    def _split(self) -> tuple[str, list[tuple[re.Match, str]], str]:
        """The text above the entries, each entry's heading and body, and what
        follows them from the first section heading on."""
        text = self.source.read_text(encoding="utf-8")
        marks = list(self.calendar.heading.finditer(text))
        if not marks:
            return text, [], ""
        tail_at = SECTION.search(text, marks[-1].end())
        end = tail_at.start() if tail_at else len(text)
        out = []
        for i, m in enumerate(marks):
            stop = marks[i + 1].start() if i + 1 < len(marks) else end
            out.append((m, text[m.end():stop].strip()))
        return text[:marks[0].start()], out, text[end:]

    def parse(self) -> list[dict]:
        """Every dated entry, in file order."""
        _, marks, _ = self._split()
        entries = []
        on_date: collections.Counter[str] = collections.Counter()
        for m, body in marks:
            date = self.calendar.read(m)
            key = self.calendar.date_key(date)
            on_date[key] += 1
            entries.append({
                "key": key if on_date[key] == 1 else f"{key}#{on_date[key]}",
                "nth_on_date": on_date[key],
                **date,
                "heading": m.group(0).strip().strip("*").rstrip(":"),
                "body": body,
                "words": len(body.split()),
            })
        return entries

    def undated(self) -> int:
        """How many entries sit below the dated ones with no date to place them."""
        _, _, tail = self._split()
        return len(re.findall(r"^\*\*[^*\n]+:\*\*", tail, re.MULTILINE))

    def overlay(self) -> dict:
        return _load(self.overlay_path)

    def save_overlay(self, overlay: dict) -> None:
        """Write the overlay with each part sorted by entry, so a diff reads."""
        _dump(self.overlay_path,
              {name: dict(sorted(part.items())) if isinstance(part, dict) else part
               for name, part in overlay.items()})

    def _raw_state(self) -> dict:
        return _load(self.state_path)

    def _ids(self, raw: dict) -> dict:
        if "entries" in raw:
            return dict(raw["entries"])
        # The older flat shape: every key an entry's, but for the timeline's.
        return {k: v for k, v in raw.items() if k != "timeline"}

    def _save_ids(self, ids: dict) -> None:
        raw = self._raw_state()
        held = {"timeline": raw["timeline"]} if raw.get("timeline") else {}
        _dump(self.state_path, {**held, "entries": dict(sorted(ids.items()))})

    def _moves_file(self) -> pathlib.Path:
        """Where moved dates are recorded: beside the overlay, and tracked with it."""
        return self.overlay_path.with_name(self.moves_name)

    def moves(self) -> dict:
        return _load(self._moves_file())

    def record_move(self, was: str, now: str) -> None:
        """Note that the entry keyed `was` is keyed `now`.

        The article ids live in the state file, which each machine keeps for
        itself and git does not carry. A date moved on one machine moved the id
        there and nowhere else, so the server went on holding the old key for an
        entry the file no longer had. The move is recorded here, where git
        carries it, and every machine reads its own state through it."""
        moves = self.moves()
        for old, new in list(moves.items()):
            if new == was:
                moves[old] = now
        moves[was] = now
        _dump(self._moves_file(), dict(sorted(moves.items())))

    def state(self) -> dict:
        """Each live entry's article id, by key, with recorded moves applied.

        A move applies while its old key names no entry in the file. If a later
        entry takes that date back, the id under the old key is that entry's
        own, and moving it would hand one entry's article to another."""
        ids = self._ids(self._raw_state())
        moves = self.moves()
        if moves:
            live = {e["key"] for e in self.parse()}
            for old, new in moves.items():
                if old in ids and old not in live and new not in ids:
                    ids[new] = ids.pop(old)
        return ids

    def remember(self, key: str, wa_id: str) -> None:
        ids = self.state()
        ids[key] = wa_id
        self._save_ids(ids)

    def timeline(self) -> str | None:
        """This chronology's timeline id: remembered, or already known."""
        return self._raw_state().get("timeline") or self.timeline_id

    def remember_timeline(self, timeline_id: str) -> None:
        raw = self._raw_state()
        _dump(self.state_path, {"timeline": timeline_id,
                                "entries": self._ids(raw)})

    def pick_timeline(self, timelines: list[dict]) -> dict:
        """This chronology's timeline among the world's, by title.
        Raises ValueError for none, or for more than one."""
        named = [t for t in timelines
                 if (t.get("title") or "").strip() == self.timeline_title]
        if not named:
            raise ValueError(
                f"World Anvil has no timeline titled {self.timeline_title!r}. Make "
                f"one there, link it to the {self.calendar.era} calendar, then push again.")
        if len(named) > 1:
            raise ValueError(
                f"{len(named)} timelines are titled {self.timeline_title!r}. Rename "
                f"all but the {self.calendar.era} one on World Anvil, then push again.")
        return named[0]

    def check_calendar(self, detail: dict) -> None:
        """Refuse a timeline with no calendar, or with the wrong one.

        A linked timeline carries `calendar: {"id": ...}`; an entry on one with
        none would be read in no calendar at all. Where this chronology's own
        calendar is known it must be that one, and it is never another
        chronology's: an AD year read as Common Era is a date nobody meant.
        """
        calendar = detail.get("calendar")
        calendar_id = calendar.get("id") if isinstance(calendar, dict) else None
        era = self.calendar.era
        if calendar_id is None:
            raise ValueError(
                f"The {self.timeline_title!r} timeline has no calendar linked. Link it "
                f"to the {era} calendar on World Anvil, then push again.")
        own = self.calendar.wa_calendar
        others = {c.wa_calendar for c in CALENDARS if c is not type(self.calendar)} - {None}
        if (own is not None and str(calendar_id) != str(own)) or \
                str(calendar_id) in {str(o) for o in others}:
            raise ValueError(
                f"The {self.timeline_title!r} timeline is linked to another calendar. "
                f"Link it to the {era} calendar on World Anvil, then push again.")

    def entries(self) -> list[dict]:
        """The parsed entries with titles, significance, links and ids applied."""
        overlay = self.overlay()
        titles = overlay.get("titles", {})
        levels = overlay.get("significance", {})
        related = overlay.get("related", {})
        ids = self.state()
        return [{
            **entry,
            "title": titles.get(entry["key"]) or _title_from(entry["body"]),
            "significance": levels.get(entry["key"], SIGNIFICANCE_DEFAULT),
            "wa_id": ids.get(entry["key"]),
            # One nothing has titled yet: the title shown is cut from its first
            # sentence and wants correcting.
            "titled": entry["key"] in titles,
            "related": related.get(entry["key"], {}),
        } for entry in self.parse()]

    def entry(self, key: str) -> dict:
        found = next((e for e in self.entries() if e["key"] == key), None)
        if found is None:
            raise KeyError(key)
        return found

    def survey(self) -> dict:
        rows = self.entries()
        live = [e for e in rows if e["wa_id"]]
        return {
            "counts": {
                "entries": len(rows),
                "live": len(live),
                "unpushed": len(rows) - len(live),
                "undated": self.undated(),
                "years": (self.calendar.span(min(e["year"] for e in rows),
                                             max(e["year"] for e in rows))
                          if rows else ""),
            },
            "source": str(self.source.relative_to(REPO)).replace("\\", "/")
            if self.source.is_relative_to(REPO) else str(self.source),
            "calendar": self.calendar.describe(),
            "timeline": self.timeline_title,
            "timelineId": self.timeline(),
            "entries": rows,
        }

    # -- what the timeline holds --------------------------------------------

    def set_overlay(self, key: str, title: str | None = None,
                    significance: int | None = None) -> dict:
        """Record a title or a significance for one entry. Local only."""
        if key not in {e["key"] for e in self.parse()}:
            raise KeyError(key)
        overlay = self.overlay() or {"titles": {}, "significance": {}}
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
        self.save_overlay(overlay)
        return self.entry(key)

    def set_related(self, key: str, related: dict) -> dict:
        """Record an entry's Type and links. Local only; the site is told on update.

        Only the fields given change. A field set to nothing is kept as nothing,
        which an update sends, so a link taken off here comes off the site too;
        a field never touched is not sent at all, so a link made in World
        Anvil's editor stays until it is set here.
        """
        if key not in {e["key"] for e in self.parse()}:
            raise KeyError(key)
        unknown = set(related) - set(RELATED)
        if unknown:
            raise ValueError(f"not a link an entry carries: {', '.join(sorted(unknown))}")
        overlay = self.overlay() or {"titles": {}, "significance": {}}
        held = dict(overlay.setdefault("related", {}).get(key, {}))
        for field, value in related.items():
            if field in RELATED_MANY:
                # Once each: the same person twice is one link.
                seen: dict[str, dict] = {}
                for item in (_link(v, field) for v in (value or [])):
                    seen.setdefault(item["id"], item)
                held[field] = list(seen.values())
            else:
                held[field] = _link(value, field)
        overlay["related"][key] = held
        self.save_overlay(overlay)
        return self.entry(key)

    # -- writing back into the markdown that owns the dates ----------------

    def blocks(self) -> tuple[str, list[dict], str]:
        """The text above the first entry, every entry as its parts, and what
        follows them. Rendering these back reproduces the file exactly when
        nothing changed, which `selftest.py` asserts against both files."""
        preamble, marks, tail = self._split()
        return preamble, [{**self.calendar.read(m), "body": body}
                          for m, body in marks], tail

    def render(self, preamble: str, rows: list[dict], tail: str = "") -> str:
        """The whole file, from its parts."""
        body = "\n\n".join(f"{self.calendar.write(b)} {b['body']}" for b in rows)
        return preamble + body + ("\n\n" + tail if tail else "\n")

    def _sorted(self, rows: list[dict]) -> list[dict]:
        """File order: by date, keeping the order of entries on one date."""
        return sorted(rows, key=self.calendar.order)

    def _key_of(self, rows: list[dict], index: int) -> str:
        """The key an entry has once the file is in this order."""
        date = self.calendar.date_key(rows[index])
        nth = sum(1 for b in rows[:index + 1] if self.calendar.date_key(b) == date)
        return date if nth == 1 else f"{date}#{nth}"

    def _write(self, preamble: str, rows: list[dict], tail: str) -> None:
        from api import entities
        entities.save_text(self.source, self.render(preamble, rows, tail))

    def _move_sidecars(self, was: str, now: str) -> None:
        """Carry an entry's title, significance, links and article id to its new key.

        A key is made of the date, so changing the date changes the key. Leaving
        the sidecars behind would lose the timeline article the entry already
        has and silently offer to create a second one.
        """
        if was == now:
            return
        self.record_move(was, now)
        # The ids as saved, before any move is applied: read through the moves
        # just recorded, the old key is already gone, and the id stayed saved
        # under it, found only by way of the moves file.
        ids = self._ids(self._raw_state())
        if was in ids:
            ids[now] = ids.pop(was)
            self._save_ids(ids)
        # The overlay is keyed by what it holds first — titles, significance,
        # links — and by entry inside each.
        overlay = self.overlay()
        moved = False
        for part in overlay.values():
            if isinstance(part, dict) and was in part:
                part[now] = part.pop(was)
                moved = True
        if moved:
            self.save_overlay(overlay)

    def set_text(self, key: str, body: str) -> dict:
        """Rewrite one entry's prose. -> the entry as it now reads."""
        body = " ".join(body.split()) if "\n" not in body.strip() else body.strip()
        if not body:
            raise ValueError("an entry with no text is not an entry")
        preamble, rows, tail = self.blocks()
        rows = self._sorted(rows)
        for i in range(len(rows)):
            if self._key_of(rows, i) == key:
                rows[i]["body"] = body
                self._write(preamble, rows, tail)
                return self.entry(key)
        raise KeyError(key)

    def set_date(self, key: str, year: int, month: str | None = None,
                 day_start: int | None = None, day_end: int | None = None) -> dict:
        """Move an entry to another date, and the file's order with it."""
        self.calendar.check(year, month, day_start, day_end)
        preamble, rows, tail = self.blocks()
        rows = self._sorted(rows)
        for i in range(len(rows)):
            if self._key_of(rows, i) == key:
                moved = dict(rows[i], year=year, month=month,
                             day_start=day_start, day_end=day_end)
                rest = self._sorted(rows[:i] + rows[i + 1:] + [moved])
                now = next(self._key_of(rest, j) for j in range(len(rest))
                           if rest[j] is moved)
                self._write(preamble, rest, tail)
                self._move_sidecars(key, now)
                return self.entry(now)
        raise KeyError(key)

    def add(self, year: int, month: str | None, day_start: int | None, body: str,
            day_end: int | None = None) -> dict:
        """Write a new entry into the file, where its date puts it."""
        self.calendar.check(year, month, day_start, day_end)
        if not body.strip():
            raise ValueError("an entry with no text is not an entry")
        preamble, rows, tail = self.blocks()
        fresh = {"year": int(year), "month": month, "day_start": day_start,
                 "day_end": day_end, "body": " ".join(body.split())}
        rows = self._sorted(rows + [fresh])
        index = next(i for i in range(len(rows)) if rows[i] is fresh)
        key = self._key_of(rows, index)
        self._write(preamble, rows, tail)
        return self.entry(key)

    # -- what World Anvil is sent -------------------------------------------

    def bbcode(self, entry: dict) -> str:
        """The entry body as World Anvil stores it."""
        return W.md_to_bb(entry["body"])

    def payload_for(self, entry: dict, timeline_id: str | None = None,
                    state: str = "public") -> dict:
        """The historical entry World Anvil wants, from a parsed entry. A new
        entry goes with the links it has and nothing for the ones it has not."""
        body: dict = {
            "title": entry["title"],
            "content": self.bbcode(entry),
            "type": "historical",
            "significance": entry.get("significance", SIGNIFICANCE_DEFAULT),
            "year": entry["year"],
            "world": {"id": WORLD},
            "timelines": [{"id": timeline_id or self.timeline() or ""}],
            "state": state,
        }
        body.update(self.calendar.payload(entry))
        body.update({k: v for k, v in related_payload(entry.get("related") or {}).items()
                     if v})
        return body

    def update_payload(self, entry: dict) -> dict:
        """What an update sends: a link taken off goes as nothing, and comes off."""
        body = {k: v for k, v in self.payload_for(entry).items() if k not in NOT_RESENT}
        body.update(related_payload(entry.get("related") or {}))
        return body


# The names each chronology's module offers, the same for both, so the rest of
# the app reads either one the same way.
SURFACE = ("parse", "undated", "entries", "survey", "set_overlay", "set_related",
           "set_text", "set_date", "add", "blocks", "render", "bbcode", "payload_for",
           "update_payload", "remember", "record_move", "timeline", "remember_timeline",
           "pick_timeline", "check_calendar")


def expose(book: Chronicle, names: dict) -> None:
    """Put a chronology's functions into its module's namespace."""
    for name in SURFACE:
        names[name] = getattr(book, name)
    names.update(_state=book.state, _overlay=book.overlay,
                 _save_overlay=book.save_overlay, _move_sidecars=book._move_sidecars,
                 _title_from=_title_from)
