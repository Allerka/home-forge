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


def _state() -> dict:
    if not STATE.is_file():
        return {}
    return json.loads(STATE.read_text(encoding="utf-8"))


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


def payload_for(entry: dict, state: str = "private") -> dict:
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
    overlay["titles"] = dict(sorted(overlay["titles"].items()))
    overlay["significance"] = dict(sorted(overlay["significance"].items()))
    OVERLAY.write_text(json.dumps(overlay, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
    return next(e for e in entries() if e["key"] == key)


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
    return {k: v for k, v in payload_for(entry).items() if k not in NOT_RESENT}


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
    for path, load in ((OVERLAY, _overlay), (STATE, _state)):
        held = load()
        if was in held:
            held[now] = held.pop(was)
            path.write_text(json.dumps(dict(sorted(held.items())), indent=2,
                                       ensure_ascii=False) + "\n", encoding="utf-8")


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
