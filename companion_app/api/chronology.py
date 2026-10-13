"""Read the chronology out of the markdown that owns it.

`meridia/_world/World_Chronology.md` is authoritative for dates, so it
is the source here and `chronology.json` is a parse of it rather than a second
copy to keep in step. That file had drifted: it held 104 entries against the
markdown's 106, missing the two the v2 revision pass added, which is why the
live timeline is short by the same two.

Entries are identified by date rather than by position, so adding one in the
middle does not renumber everything after it and lose the record of what has
already been pushed.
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

SOURCE = REPO / "meridia" / "_world" / "World_Chronology.md"
OVERLAY = APP / "state" / "chronology-overlay.json"
STATE = APP / "state" / "chronology-state.json"

MONTHS = ["Primo", "Secundo", "Tertio", "Quarto", "Quinto",
          "Sexto", "Septimo", "Octavo", "Nono", "Decimo"]
MONTH_NUMBER = {name: i + 1 for i, name in enumerate(MONTHS)}
DAYS_BEFORE = {name: i * 28 for i, name in enumerate(MONTHS)}

SIGNIFICANCE_DEFAULT = 2

# **DD Month, CE YYY:** or **DD-DD Month, CE YYY:**, which is how every entry
# in the file opens. The body runs to the next such heading.
HEADING = re.compile(
    r"^\*\*(?P<start>\d+)(?:-(?P<end>\d+))?\s+(?P<month>[A-Za-z]+),\s*CE\s*(?P<year>\d+):\*\*\s*",
    re.MULTILINE,
)


def _day_of_year(month: str, day: int) -> int:
    return DAYS_BEFORE.get(month, 0) + day


def parse() -> list[dict]:
    """Every entry in the markdown, in file order.

    Keyed by date, so adding an entry in the middle does not renumber the ones
    after it and lose the record of what has already been pushed. A date can
    hold more than one entry — a battle and the treaty that ended it can fall on
    one day — so the second and later ones on a date carry `#2`, `#3` and so on.
    Without that they shared a key: the second could never be created, since the
    first's article id answered for it, and an update wrote the second's text
    over the first's entry on the site.
    """
    text = SOURCE.read_text(encoding="utf-8")
    marks = list(HEADING.finditer(text))
    entries = []
    on_date: collections.Counter[str] = collections.Counter()
    for i, m in enumerate(marks):
        body = text[m.end(): marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        body = body.strip()
        month = m.group("month")
        day = int(m.group("start"))
        date = f"{m.group('year')}-{month}-{m.group('start')}"
        on_date[date] += 1
        entries.append({
            "key": date if on_date[date] == 1 else f"{date}#{on_date[date]}",
            "nth_on_date": on_date[date],
            "year": int(m.group("year")),
            "month": month,
            "day_start": day,
            "day_end": int(m.group("end")) if m.group("end") else None,
            "day_of_year": _day_of_year(month, day),
            "heading": m.group(0).strip().strip("*").rstrip(":"),
            "body": body,
            "words": len(body.split()),
        })
    return entries


def _overlay() -> dict:
    if not OVERLAY.is_file():
        return {}
    return json.loads(OVERLAY.read_text(encoding="utf-8"))


def _moves_file() -> pathlib.Path:
    """Where moved dates are recorded: beside the overlay, and tracked with it."""
    return OVERLAY.with_name("chronology-moves.json")


def _moves() -> dict:
    path = _moves_file()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def record_move(was: str, now: str) -> None:
    """Note that the entry keyed `was` is keyed `now`.

    The article ids live in the state file, which each machine keeps for itself
    and git does not carry. A date moved on one machine moved the id there and
    nowhere else, so the server went on holding the old key for an entry the
    file no longer had. The move is recorded here, where git carries it, and
    every machine reads its own state through it."""
    moves = _moves()
    for old, new in list(moves.items()):
        if new == was:
            moves[old] = now
    moves[was] = now
    path = _moves_file()
    path.write_text(json.dumps(dict(sorted(moves.items())), indent=2,
                               ensure_ascii=False) + "\n", encoding="utf-8")


def _state() -> dict:
    """Each live entry's article id, by key, with recorded moves applied.

    A move applies while its old key names no entry in the file. If a later
    entry takes that date back, the id under the old key is that entry's own,
    and moving it would hand one entry's article to another."""
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}
    moves = _moves()
    if moves:
        live = {e["key"] for e in parse()}
        for old, new in moves.items():
            if old in state and old not in live and new not in state:
                state[new] = state.pop(old)
    return state


def _title_from(body: str) -> str:
    """A title cut from the opening sentence, where the overlay gives none."""
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]
    first = re.sub(r"\s+", " ", first).strip().rstrip(".")
    return first[:90]


def entries() -> list[dict]:
    """The parsed entries with titles, significance and what is live applied."""
    overlay = _overlay()
    titles = overlay.get("titles", {})
    levels = overlay.get("significance", {})
    related = overlay.get("related", {})
    state = _state()

    out = []
    for entry in parse():
        key = entry["key"]
        out.append({
            **entry,
            "title": titles.get(key) or _title_from(entry["body"]),
            "significance": levels.get(key, SIGNIFICANCE_DEFAULT),
            "wa_id": state.get(key),
            # An entry the markdown has that nothing has titled yet: the title
            # shown is cut from its first sentence and wants correcting.
            "titled": key in titles,
            # Its type and links, as far as they have been set here.
            "related": related.get(key, {}),
        })
    return out


def survey() -> dict:
    rows = entries()
    live = [e for e in rows if e["wa_id"]]
    return {
        "counts": {
            "entries": len(rows),
            "live": len(live),
            "unpushed": len(rows) - len(live),
            "years": f"CE {min(e['year'] for e in rows)}–{max(e['year'] for e in rows)}"
            if rows else "",
        },
        "source": str(SOURCE.relative_to(REPO)).replace("\\", "/"),
        "entries": rows,
    }


def bbcode(entry: dict) -> str:
    """The entry body as World Anvil stores it."""
    return W.md_to_bb(entry["body"])


WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"
TIMELINE = "3a19d4c2-d5ba-48ed-b60d-6e0a07414949"   # History (Timeline View)


def payload_for(entry: dict, state: str = "public") -> dict:
    """The historical entry World Anvil wants, from a parsed entry.

    Months count from one, confirmed against the calendar, and a range carries
    its own ending date with displayRange set.
    """
    month = MONTH_NUMBER.get(entry.get("month") or "")
    body: dict = {
        "title": entry["title"],
        "content": bbcode(entry),
        "type": "historical",
        "significance": entry.get("significance", SIGNIFICANCE_DEFAULT),
        "year": entry["year"],
        "world": {"id": WORLD},
        "timelines": [{"id": TIMELINE}],
        "state": state,
    }
    if month:
        body["month"] = month
    if entry.get("day_start"):
        body["day"] = entry["day_start"]
    if entry.get("day_end"):
        body["endingYear"] = entry["year"]
        if month:
            body["endingMonth"] = month
        body["endingDay"] = entry["day_end"]
        body["displayRange"] = True
    # A new entry goes with the links it has and nothing for the ones it has
    # not; an update sends a link taken off as empty, which is how it comes off.
    body.update({k: v for k, v in related_payload(entry.get("related") or {}).items()
                 if v})
    return body


def set_overlay(key: str, title: str | None = None,
                significance: int | None = None) -> dict:
    """Record a title or a significance for one entry. Local only."""
    known = {e["key"] for e in parse()}
    if key not in known:
        raise KeyError(key)
    overlay = _overlay() or {"titles": {}, "significance": {}}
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
    _save_overlay(overlay)
    return next(e for e in entries() if e["key"] == key)


def _save_overlay(overlay: dict) -> None:
    """Write the overlay with each part sorted by entry, so a diff reads."""
    tidy = {name: dict(sorted(part.items())) if isinstance(part, dict) else part
            for name, part in overlay.items()}
    OVERLAY.write_text(json.dumps(tidy, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")


# ---------------------------------------------------------------------------
# The type and the links an entry carries on the timeline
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


# The editor's Type list. No endpoint lists it, and the entries listing does not
# carry an entry's type, so it is gathered: whatever was read off the editor
# page, every type a read of a live entry has returned, and every type set here.
# Kept in `state/`, which is tracked, so the server running the app has it.
TYPES = APP / "state" / "history-types.json"


def types() -> list[dict]:
    """The Types an entry can be given, as far as they are known. By title."""
    found: dict[str, dict] = {}
    if TYPES.is_file():
        for row in json.loads(TYPES.read_text(encoding="utf-8")):
            found[row["id"]] = {"id": row["id"], "title": row["title"]}
    for held in _overlay().get("related", {}).values():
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


def _link(value, field: str):  # noqa: ANN001, ANN202 - one link, or none
    if value is None:
        return None
    if (not isinstance(value, dict) or not isinstance(value.get("id"), str)
            or not value["id"].strip()):
        raise ValueError(f"{field} needs an id")
    return {"id": value["id"].strip(), "title": str(value.get("title") or "").strip()}


def set_related(key: str, related: dict) -> dict:
    """Record an entry's type and links. Local only; the site is told on update.

    Only the fields given change. A field set to nothing is kept as nothing,
    which an update sends, so a link taken off here comes off the site too; a
    field never touched is not sent at all, so a link made in World Anvil's
    editor stays until it is set here.
    """
    known = {e["key"] for e in parse()}
    if key not in known:
        raise KeyError(key)
    unknown = set(related) - set(RELATED)
    if unknown:
        raise ValueError(f"not a link an entry carries: {', '.join(sorted(unknown))}")
    overlay = _overlay() or {"titles": {}, "significance": {}}
    held = dict(overlay.setdefault("related", {}).get(key, {}))
    for field, value in related.items():
        if field in RELATED_MANY:
            items = [_link(v, field) for v in (value or [])]
            # Once each: the same person twice is one link.
            seen: dict[str, dict] = {}
            for item in items:
                seen.setdefault(item["id"], item)
            held[field] = list(seen.values())
        else:
            held[field] = _link(value, field)
    overlay["related"][key] = held
    _save_overlay(overlay)
    return next(e for e in entries() if e["key"] == key)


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


def remember(key: str, wa_id: str) -> None:
    state = _state()
    state[key] = wa_id
    STATE.write_text(json.dumps(dict(sorted(state.items())), indent=2,
                                ensure_ascii=False) + "\n", encoding="utf-8")


# Fields never resent when updating a live entry. `type` returns 500 on a PATCH
# where every other field returns 200; the world and timeline the entry already
# belongs to do not need resending; and `state` is the author's decision about
# whether the entry is published, not this tool's.
NOT_RESENT = ("type", "world", "timelines", "state")


def update_payload(entry: dict) -> dict:
    """What an update sends, as against what a create sends."""
    body = {k: v for k, v in payload_for(entry).items() if k not in NOT_RESENT}
    body.update(related_payload(entry.get("related") or {}))
    return body


# ---------------------------------------------------------------------------
# Writing back into the markdown that owns the dates
# ---------------------------------------------------------------------------

def blocks() -> tuple[str, list[dict]]:
    """The text above the first entry, and every entry as its parts.

    The file is the authority for dates and prose, so editing one means
    rewriting it. Splitting and re-rendering has to reproduce it exactly when
    nothing changed, which `selftest.py` asserts against the real file.
    """
    text = SOURCE.read_text(encoding="utf-8")
    marks = list(HEADING.finditer(text))
    if not marks:
        return text, []
    preamble = text[:marks[0].start()]
    out = []
    for i, m in enumerate(marks):
        stop = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        out.append({
            "day_start": int(m.group("start")),
            "day_end": int(m.group("end")) if m.group("end") else None,
            "month": m.group("month"),
            "year": int(m.group("year")),
            "body": text[m.end():stop].strip(),
        })
    return preamble, out


def heading_for(block: dict) -> str:
    """`**DD Month, CE YYY:**`, the one shape every entry opens with."""
    days = (f"{block['day_start']}-{block['day_end']}" if block.get("day_end")
            else str(block["day_start"]))
    return f"**{days} {block['month']}, CE {block['year']}:**"


def render(preamble: str, rows: list[dict]) -> str:
    """The whole file, from its parts."""
    return preamble + "\n\n".join(
        f"{heading_for(b)} {b['body']}" for b in rows) + "\n"


def _sorted(rows: list[dict]) -> list[dict]:
    """File order: by year, then by where the day falls in it."""
    return sorted(rows, key=lambda b: (b["year"],
                                       _day_of_year(b["month"], b["day_start"])))


def _key_of(rows: list[dict], index: int) -> str:
    """The key an entry has once the file is in this order."""
    row = rows[index]
    date = f"{row['year']}-{row['month']}-{row['day_start']}"
    nth = sum(1 for b in rows[:index + 1]
              if (b["year"], b["month"], b["day_start"])
              == (row["year"], row["month"], row["day_start"]))
    return date if nth == 1 else f"{date}#{nth}"


def _write(preamble: str, rows: list[dict]) -> None:
    from api import entities
    entities.save_text(SOURCE, render(preamble, rows))


def _move_sidecars(was: str, now: str) -> None:
    """Carry an entry's title, significance and article id to its new key.

    A key is made of the date, so changing the date changes the key. Leaving
    the sidecars behind would lose the timeline article the entry already has
    and silently offer to create a second one.
    """
    if was == now:
        return
    record_move(was, now)
    state = _state()
    if was in state:
        state[now] = state.pop(was)
        STATE.write_text(json.dumps(dict(sorted(state.items())), indent=2,
                                    ensure_ascii=False) + "\n", encoding="utf-8")
    # The overlay is keyed by what it holds first — titles, significance,
    # links — and by entry inside each. Looking for the entry's key at the top
    # found nothing, so a moved entry lost its title and significance while
    # the state above kept its article.
    overlay = _overlay()
    moved = False
    for part in overlay.values():
        if isinstance(part, dict) and was in part:
            part[now] = part.pop(was)
            moved = True
    if moved:
        _save_overlay(overlay)


def set_text(key: str, body: str) -> dict:
    """Rewrite one entry's prose. -> the entry as it now reads."""
    body = " ".join(body.split()) if "\n" not in body.strip() else body.strip()
    if not body:
        raise ValueError("an entry with no text is not an entry")
    preamble, rows = blocks()
    rows = _sorted(rows)
    for i in range(len(rows)):
        if _key_of(rows, i) == key:
            rows[i]["body"] = body
            _write(preamble, rows)
            return next(e for e in entries() if e["key"] == key)
    raise KeyError(key)


def set_date(key: str, year: int, month: str, day_start: int,
             day_end: int | None = None) -> dict:
    """Move an entry to another date, and the file's order with it."""
    if month not in MONTH_NUMBER:
        raise ValueError(f"no month named {month!r}")
    if not 1 <= day_start <= 28:
        raise ValueError("a month is 28 days")
    if day_end is not None and not day_start <= day_end <= 28:
        raise ValueError("the end of a range falls before its start")

    preamble, rows = blocks()
    rows = _sorted(rows)
    for i in range(len(rows)):
        if _key_of(rows, i) == key:
            moved = dict(rows[i], year=year, month=month,
                         day_start=day_start, day_end=day_end)
            rest = rows[:i] + rows[i + 1:]
            rest.append(moved)
            rest = _sorted(rest)
            now = next(_key_of(rest, j) for j in range(len(rest))
                       if rest[j] is moved)
            _write(preamble, rest)
            _move_sidecars(key, now)
            return next(e for e in entries() if e["key"] == now)
    raise KeyError(key)


def add(year: int, month: str, day_start: int, body: str,
        day_end: int | None = None) -> dict:
    """Write a new entry into the file, where its date puts it."""
    if month not in MONTH_NUMBER:
        raise ValueError(f"no month named {month!r}")
    if not 1 <= day_start <= 28:
        raise ValueError("a month is 28 days")
    # The same guard `set_date` has. Without it a range could be written
    # backwards, or off the end of the month, straight into canon.
    if day_end is not None and not day_start <= day_end <= 28:
        raise ValueError("the end of a range falls before its start")
    if not body.strip():
        raise ValueError("an entry with no text is not an entry")

    preamble, rows = blocks()
    fresh = {"year": int(year), "month": month, "day_start": int(day_start),
             "day_end": day_end, "body": " ".join(body.split())}
    rows = _sorted(rows + [fresh])
    index = next(i for i in range(len(rows)) if rows[i] is fresh)
    key = _key_of(rows, index)
    _write(preamble, rows)
    return next(e for e in entries() if e["key"] == key)
