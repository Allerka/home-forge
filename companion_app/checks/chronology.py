"""The dates, which the markdown owns and the sidecars only record.

There are two chronologies, Common Era and the AD one for Legacy of Meridia,
and they are one piece of code. Every check here runs against both, the same
way; what differs between them is the calendar, and where a check turns on it,
it asks the calendar (whether it has months, which World Anvil calendar is its
own) and never which chronology it is.

Each file is authoritative for its dates, so an edit has to come back out byte
for byte. A script that wrote to the wrong sidecar once renamed a real entry,
which is why the sidecars are compared as well as the file. Every write here
is made to a scratch copy, and each real file is compared afterwards.
"""

from __future__ import annotations

import contextlib
import json
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from .report import check, warn  # noqa: E402


def _books() -> list[tuple[str, str, object]]:
    """Each chronology: its name in a check, its route name, its module."""
    from api import chronology, legacy_chronology
    return [("Common Era", "ce", chronology), ("AD", "ad", legacy_chronology)]


@contextlib.contextmanager
def _scratch(book, state: dict | None = None):  # noqa: ANN001, ANN202
    """The chronology pointed at a copy of its file and empty sidecars.

    The real file is compared once it is put back, so a write that reached it
    fails the check whatever else happened."""
    real = book.SOURCE.read_text(encoding="utf-8")
    was = (book.SOURCE, book.OVERLAY, book.STATE)
    folder = pathlib.Path(tempfile.mkdtemp())
    try:
        book.SOURCE = folder / "chronology.md"
        book.SOURCE.write_text(real, encoding="utf-8", newline="\n")
        book.OVERLAY = folder / "overlay.json"
        book.STATE = folder / "state.json"
        book.STATE.write_text(json.dumps(state or {}), encoding="utf-8")
        yield folder
    finally:
        book.SOURCE, book.OVERLAY, book.STATE = was
        shutil.rmtree(folder, ignore_errors=True)
    check("and the real file was never opened for writing",
          book.SOURCE.read_text(encoding="utf-8") == real)


def _date(book, year: int, day: int = 1, end: int | None = None) -> tuple:  # noqa: ANN001
    """A date in this chronology's calendar: (year, month, first day, last day).
    A calendar with no months takes the year alone."""
    months = book.CALENDAR.months
    if not months:
        return (year, None, None, None)
    return (year, months[-1], day, end)


def _key(book, date: tuple) -> str:  # noqa: ANN001
    year, month, day, _ = date
    return book.CALENDAR.date_key({"year": year, "month": month, "day_start": day})


def _refused(call) -> bool:  # noqa: ANN001
    try:
        call()
    except (ValueError, KeyError):
        return True
    return False


class _Site:
    """World Anvil stood in for: it keeps what a PATCH sends, and `keep`
    decides what a read gives back."""

    THROTTLE = 0
    sent: dict = {}
    keep = staticmethod(lambda sent: sent)

    @staticmethod
    def normalise(text):  # noqa: ANN001, ANN205
        return " ".join((text or "").split())

    def patch_history(self, _id, payload):  # noqa: ANN001, ANN201
        _Site.sent = payload
        return {}

    def fetch_history(self, _id):  # noqa: ANN001, ANN201
        return _Site.keep(dict(_Site.sent))


def every_chronology_holds() -> None:
    """Each chronology parses, and nothing recorded about it has come adrift."""
    from api import chronicle, publish
    linking = {"category", *chronicle.RELATED_ONE, *chronicle.RELATED_MANY}

    for name, route, book in _books():
        print(f"\nthe {name} chronology")
        rows = book.entries()
        check("the markdown parses", len(rows) > 0, f"{len(rows)} entries")
        keys = [e["key"] for e in rows]
        warn("every key is unique", len(set(keys)) == len(keys))
        check("every entry already pushed still answers to its key",
              set(book._state()) <= set(keys),
              ", ".join(sorted(set(book._state()) - set(keys))[:3]))
        order = [book.CALENDAR.order(e) for e in rows]
        check("entries run in date order", order == sorted(order))

        # Titles, significance, links and live ids are keyed by date. A key
        # naming no entry means the file moved under them.
        overlay = book._overlay()
        orphans = sorted((set(overlay.get("titles", {})) | set(overlay.get("significance", {}))
                          | set(overlay.get("related", {})) | set(book._state())) - set(keys))
        warn("nothing is keyed to an entry that is gone", not orphans, ", ".join(orphans[:4]))

        # What goes out. A new entry carries its date as the calendar writes
        # one, and goes to the timeline it is given, public; an update carries
        # the text and the date, never what a PATCH refuses, and anything else
        # is a link.
        entry = rows[-1]
        made = book.payload_for(entry, "tl-given")
        check("a new entry goes to the timeline it is given, public",
              made["timelines"] == [{"id": "tl-given"}] and made["state"] == "public"
              and made["type"] == "historical")
        dated = book.CALENDAR.payload(entry)
        check("and carries its date as its calendar writes one",
              made["year"] == entry["year"] and all(made[k] == v for k, v in dated.items())
              and not {"month", "day"} - set(dated) & set(made), str(dated))
        update = set(book.update_payload(entry))
        base = {"title", "content", "significance", "year", *dated}
        check("an update carries the text and the date, and nothing a PATCH refuses",
              base <= update and not update & set(chronicle.NOT_RESENT)
              and update - base <= linking, str(sorted(update)))
        if book.CALENDAR.months:
            ninth = book.CALENDAR.months[8]
            check("months count from one",
                  book.CALENDAR.payload({"year": 1, "month": ninth, "day_start": 2})["month"] == 9)

        # Two things can happen on one date. They used to share a key, so the
        # second could never be created and an update wrote over the first.
        first, later = _date(book, 421, 5), _date(book, 422, 6)
        text = "".join(f"{book.CALENDAR.write(dict(zip(('year', 'month', 'day_start', 'day_end'), d)))} {body}\n\n"
                       for d, body in ((first, "One."), (first, "Two."), (later, "Three.")))
        with _scratch(book) as folder:
            book.SOURCE.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
            twice = [e["key"] for e in book.parse()]
        check("two entries on one date keep separate keys",
              len(set(twice)) == 3 and twice[1] == _key(book, first) + "#2", ", ".join(twice))
        check("and the first keeps the key it always had", twice[0] == _key(book, first))

        # An update reads the entry back, and used to compare the title and the
        # significance alone: the text could fail to land and still be verified.
        with _scratch(book, {"entries": {rows[0]["key"]: "w1"}}):
            book.set_overlay(rows[0]["key"], "Titled by the check")
            was = publish._push_module
            _Site.keep = staticmethod(lambda sent: {**sent, "content": "something else"})
            try:
                publish._push_module = lambda: _Site()
                result = publish.update_history(rows[0]["key"], route)
            finally:
                publish._push_module = was
                _Site.keep = staticmethod(lambda sent: sent)
        check("an update that failed to land its text says so",
              result["verified"] is False and result["failed"] == ["content"],
              str(result["failed"]))

        # The timeline: found by title, and held to its calendar, which is its
        # own where that is known and never another chronology's.
        others = [{"id": "a", "title": "Some other timeline"}]
        mine = {"id": "b", "title": book.TIMELINE_TITLE}
        check("a world with no timeline by its title is refused",
              _refused(lambda: book.pick_timeline(others)))
        check("so is one with two", _refused(lambda: book.pick_timeline(
            others + [mine, {"id": "c", "title": book.TIMELINE_TITLE}])))
        check("one is found by its title", book.pick_timeline(others + [mine])["id"] == "b")
        check("a timeline with no calendar linked is refused",
              _refused(lambda: book.check_calendar({"calendar": None})))
        own = book.CALENDAR.wa_calendar
        foreign = {c.wa_calendar for c in chronicle.CALENDARS
                   if c is not type(book.CALENDAR)} - {None}
        if own is not None:
            check("one linked to its own calendar is taken",
                  not _refused(lambda: book.check_calendar({"calendar": {"id": own}})))
            check("and one linked to any other is refused",
                  _refused(lambda: book.check_calendar({"calendar": {"id": 100999}})))
        else:
            check("one linked to a calendar no other chronology uses is taken",
                  not _refused(lambda: book.check_calendar({"calendar": {"id": 100999}})))
        for other in foreign:
            check("one linked to another chronology's calendar is refused",
                  _refused(lambda: book.check_calendar({"calendar": {"id": other}})))


def every_chronology_can_be_written_back() -> None:
    """Editing the file that owns the dates, without disturbing the rest of it.

    Splitting and re-rendering reproduces each file byte for byte when nothing
    changed, asserted against the real files; every write is then made to a
    copy. A key is made of the date, so moving an entry renames it, and its
    title, significance, links and article id move with it. Leaving them
    behind would lose the timeline article an entry already has.
    """
    from api import main as routes

    for name, route, book in _books():
        print(f"\nwriting back into the {name} chronology")
        real = book.SOURCE.read_text(encoding="utf-8")
        preamble, rows, tail = book.blocks()
        check(f"the file splits into its {len(rows)} entries", len(rows) > 0)
        check("and renders back byte for byte", book.render(preamble, rows, tail) == real,
              f"{len(book.render(preamble, rows, tail))} against {len(real)}")
        last = max(r["year"] for r in rows)

        with _scratch(book, {"entries": {}}):
            before = {e["key"]: e["body"] for e in book.parse()}
            year, month, day, end = _date(book, last + 10, 14)
            made = book.add(year, month, day, "A sentence the check wrote.")
            check("a new entry lands under the date it was given",
                  made["key"] == _key(book, (year, month, day, end)), made["key"])
            order = [book.CALENDAR.order(e) for e in book.parse()]
            check("and in the file's order", order == sorted(order))

            book.set_text(made["key"], "Rewritten by the check.")
            check("its prose can be rewritten",
                  next(e for e in book.parse() if e["key"] == made["key"])["body"]
                  == "Rewritten by the check.")

            book.remember(made["key"], "wa-id-here")
            book.set_overlay(made["key"], "A title the check gave", 4)
            book.set_related(made["key"], {"characters": [{"id": "p1", "title": "P"}]})
            target = _date(book, last + 11, 3)
            moved = book.set_date(made["key"], *target)
            check("moving it to another date renames it",
                  moved["key"] == _key(book, target), moved["key"])
            check("and carries the article it already has, saved under the new name",
                  json.loads(book.STATE.read_text(encoding="utf-8"))["entries"]
                  == {moved["key"]: "wa-id-here"}, book.STATE.read_text(encoding="utf-8"))
            check("and its title, significance and links with it",
                  moved["title"] == "A title the check gave" and moved["significance"] == 4
                  and moved["related"] == {"characters": [{"id": "p1", "title": "P"}]}
                  and all(made["key"] not in part for part in book._overlay().values()),
                  str({k: moved[k] for k in ("title", "significance", "related")}))

            # A date moved on another machine: git brings the recorded move,
            # and this machine's own state still holds the id under the old key.
            elsewhere = _date(book, last + 20, 1)
            far = book.add(*elsewhere[:3], "Moved on another machine.")
            gone = _key(book, _date(book, last + 19, 1))
            raw = json.loads(book.STATE.read_text(encoding="utf-8"))
            raw["entries"][gone] = "far-id"
            book.STATE.write_text(json.dumps(raw), encoding="utf-8")
            book.record_move(gone, far["key"])
            check("a date moved elsewhere carries its article to the new key here",
                  book._state().get(far["key"]) == "far-id" and gone not in book._state())
            back = book.add(*_date(book, last + 19, 1)[:3], "Took the old date back.")
            check("but not once a new entry takes the old date back",
                  book._state().get(back["key"]) == "far-id"
                  and far["key"] not in book._state())

            after = {e["key"]: e["body"] for e in book.parse()
                     if e["key"] not in (moved["key"], far["key"], back["key"])}
            check("every other entry is exactly as it was", after == before,
                  f"{len(after)} against {len(before)}")
            check("and whatever follows the entries is too", book.blocks()[2] == tail)

            # What the calendar does not have is refused, and so is an empty
            # entry or one that does not exist.
            bad: list = [lambda: book.set_text(moved["key"], ""),
                         lambda: book.set_text(_key(book, _date(book, 9999, 9)), "x"),
                         lambda: book.add(0, *_date(book, 1)[1:3], "x")]
            if book.CALENDAR.months:
                some = book.CALENDAR.months[2]
                bad += [lambda: book.add(last, "Octember", 3, "x"),
                        lambda: book.add(last, some, book.CALENDAR.days + 1, "x"),
                        lambda: book.add(last, some, 14, "x", 9),
                        lambda: book.add(last, some, 14, "x", book.CALENDAR.days + 1)]
            else:
                bad += [lambda: book.add(last, "Tertio", None, "x"),
                        lambda: book.add(last, None, 3, "x")]
            refused = sum(_refused(call) for call in bad)
            check("a date the calendar does not have, an empty entry and a missing one "
                  "are refused", refused == len(bad), f"{refused} of {len(bad)}")

            # Through the route the page uses: an edit that names no date moves
            # nothing. Absent and null differ for a last day: saying nothing
            # keeps a span, null clears it. Moving 8-10 Tertio by a day once
            # flattened it to 9 Tertio.
            named = routes.chronology_edit(route, moved["key"],
                                           routes.ChronologyEdit(title="Named"))
            check("an edit that mentions no date moves nothing",
                  named["key"] == moved["key"] and named["title"] == "Named")
            if book.CALENDAR.days:
                y, m, _, _ = _date(book, last + 30)
                ranged = book.add(y, m, 8, "Over three days.", 10)
                check("an entry can span days, and reads back as a range",
                      ranged["day_end"] == 10 and ranged["heading"].startswith("8-10 "),
                      ranged["heading"])
                nudged = routes.chronology_edit(route, ranged["key"],
                                                routes.ChronologyEdit(day_start=9))
                check("moving one that spans days keeps the range",
                      nudged["heading"].startswith("9-10 "), nudged["heading"])
                wider = routes.chronology_edit(route, nudged["key"],
                                               routes.ChronologyEdit(day_end=14))
                check("the last day can be changed on its own",
                      wider["heading"].startswith("9-14 "), wider["heading"])
                flat = routes.chronology_edit(route, wider["key"],
                                              routes.ChronologyEdit(day_end=None))
                check("and cleared on purpose, which is what null means",
                      flat["day_end"] is None and flat["heading"].startswith("9 "),
                      flat["heading"])


def every_entry_carries_its_type_and_links() -> None:
    """The Type and the related articles, as World Anvil names them.

    Read from Sample Event, made in the editor with every field filled: Type
    is `category`, one of each of `article`, `location` and `species`, and
    lists of `characters` and `organizations`. A link goes by id, and comes
    back as the whole article, so what landed is compared by id.
    """
    from api import chronicle, chronology, publish

    for name, route, book in _books():
        print(f"\nan entry's type and links, {name}")
        key = book.parse()[0]["key"]
        with _scratch(book) as folder:
            entry = book.set_related(key, {
                "type": {"id": "t1", "title": "Disaster / Destruction"},
                "location": {"id": "l1", "title": "Varkun"},
                "characters": [{"id": "p1", "title": "Adrian"}, {"id": "p1", "title": "Adrian"},
                               {"id": "p2", "title": "Bella"}],
            })
            check("a type and links are kept against the entry, a repeat once",
                  entry["related"]["type"] == {"id": "t1", "title": "Disaster / Destruction"}
                  and [c["id"] for c in entry["related"]["characters"]] == ["p1", "p2"],
                  str(entry["related"]))
            book.set_related(key, {"organizations": [{"id": "o1", "title": "Norland"}]})
            entry = next(e for e in book.entries() if e["key"] == key)
            check("and setting one leaves the others as they were",
                  set(entry["related"]) == {"type", "location", "characters", "organizations"})
            sent = book.update_payload(entry)
            check("an update sends the Type as `category`, each link by id alone",
                  sent["category"] == {"id": "t1"} and sent["location"] == {"id": "l1"}
                  and sent["characters"] == [{"id": "p1"}, {"id": "p2"}]
                  and "article" not in sent, str(sent)[:200])
            book.set_related(key, {"location": None, "characters": []})
            entry = next(e for e in book.entries() if e["key"] == key)
            sent = book.update_payload(entry)
            check("a link taken off is sent empty, so it comes off the site",
                  sent["location"] is None and sent["characters"] == [])
            made = book.payload_for(entry)
            check("while a new entry leaves out the links it does not have",
                  "location" not in made and "characters" not in made
                  and made["category"] == {"id": "t1"})

            # The update itself, with the site stood in for: it answers with
            # whole articles where ids were sent, and kept only one character.
            book.STATE.write_text(json.dumps({"entries": {key: "w1"}}), encoding="utf-8")
            book.set_overlay(key, "A title the check gave")
            book.set_related(key, {"characters": [{"id": "p1", "title": "Adrian"},
                                                  {"id": "p2", "title": "Bella"}]})
            _Site.keep = staticmethod(lambda live: {
                **live, "category": {"id": "t1", "title": "Disaster / Destruction"},
                "characters": [{"id": "p1", "title": "Adrian", "entityClass": "Person"}]})
            was_site, was_types = publish._push_module, chronology.TYPES
            try:
                publish._push_module = lambda: _Site()
                chronology.TYPES = folder / "types.json"
                result = publish.update_history(key, route)
            finally:
                publish._push_module, chronology.TYPES = was_site, was_types
                _Site.keep = staticmethod(lambda sent: sent)
            check("an update names the link that did not land, and only that one",
                  result["failed"] == ["characters"] and result["verified"] is False,
                  str(result["failed"]))
            for why, given in (("a field entries do not carry", {"report": None}),
                               ("a link with no id", {"article": {"title": "x"}})):
                check(f"refuses {why}", _refused(lambda g=given: book.set_related(key, g)))

    live = {"id": "p1", "title": "Adrian", "entityClass": "Person"}
    check("a link that landed reads back by id",
          chronicle.related_landed({"id": "p1"}, live)
          and not chronicle.related_landed({"id": "p2"}, live))
    check("a list reads back as the same ids in any order",
          chronicle.related_landed([{"id": "a"}, {"id": "b"}], [{"id": "b"}, {"id": "a"}])
          and not chronicle.related_landed([{"id": "a"}], [{"id": "a"}, {"id": "b"}]))
    check("and a link taken off reads back as nothing",
          chronicle.related_landed(None, None) and chronicle.related_landed([], [])
          and not chronicle.related_landed(None, live))


def pushing_every_entry_holds() -> None:
    """Push all creates each titled entry not yet live, and stops when offline.

    World Anvil and the entries are stood in for, for each chronology: what is
    checked is which entries are sent, that an untitled one is named and left
    out, and that several unanswered in a row end the run.
    """
    from api import publish

    for name, route, _ in _books():
        print(f"\npushing every entry, {name}")
        rows = [
            {"key": "1", "heading": "1", "titled": True, "wa_id": "live"},
            {"key": "2", "heading": "2", "titled": True, "wa_id": None},
            {"key": "3", "heading": "3", "titled": False, "wa_id": None},
            {"key": "4", "heading": "4", "titled": True, "wa_id": None},
            {"key": "5", "heading": "5", "titled": True, "wa_id": None},
        ]
        source = type("Book", (), {"entries": staticmethod(lambda: rows)})
        sent: list[str] = []
        asked: list[str] = []
        outcome: dict[str, Exception] = {}

        def create(key, book="ce"):  # noqa: ANN001, ANN202
            sent.append(key)
            asked.append(book)
            if key in outcome:
                raise outcome[key]
            return {"key": key}

        was = (publish._chronicle, publish.create_history, publish._push_module)
        try:
            publish._chronicle = lambda book: source
            publish.create_history = create
            publish._push_module = lambda: type("Site", (), {"THROTTLE": 0})
            done = publish.create_histories(route)
            check("every titled entry not yet live is created, the live one left alone",
                  sent == ["2", "4", "5"] and done["created"] == ["2", "4", "5"], str(sent))
            check("each on its own chronology", set(asked) == {route}, str(set(asked)))
            check("an untitled entry is named and not sent",
                  done["untitled"] == ["3"] and "3" not in sent)

            sent.clear()
            outcome.update({"2": publish.PublishError("refused", "refused"),
                            "4": publish.PublishError("unreachable", "offline")})
            done = publish.create_histories(route)
            check("a refusal is reported and the run carries on",
                  done["failed"][0]["key"] == "2" and "4" in sent)
            check("one entry going unanswered does not stop the run, and is not sent twice",
                  sent == ["2", "4", "5"] and [f["key"] for f in done["failed"]] == ["2", "4"],
                  str(sent))

            sent.clear()
            outcome.clear()
            rows[:] = [{"key": str(n), "heading": str(n), "titled": True, "wa_id": None}
                       for n in range(1, 7)]
            outcome.update({k: publish.PublishError("unreachable", "offline")
                            for k in ("1", "2", "3", "4", "5", "6")})
            done = publish.create_histories(route)
            check("several in a row unanswered stops the run", sent == ["1", "2", "3"],
                  str(sent))
        finally:
            publish._chronicle, publish.create_history, publish._push_module = was


def a_check_finds_the_timeline_entries_to_send() -> None:
    """Timeline entries go out from the publish page, both timelines at once.

    New titled entries are created; a live one is sent again only when its
    update differs from what it was last sent, and one with nothing recorded is
    read from the site once and recorded if it matches. Everything here is
    stood in for: the entries, the site and the record.
    """
    print("\ntimeline entries in a publish check")
    import types
    from api import publish

    def entry(key, wa_id, titled=True, body="Text."):  # noqa: ANN001, ANN202
        return {"key": key, "heading": key, "title": f"T {key}", "titled": titled,
                "wa_id": wa_id, "body": body}

    def payload(e):  # noqa: ANN001, ANN202
        return {"title": e["title"], "content": e["body"]}

    books = {
        "ce": [entry("new", None), entry("untitled", None, titled=False),
               entry("same", "w1"), entry("edited", "w2", body="Changed."),
               entry("unknown-same", "w3"), entry("unknown-edited", "w4", body="Mine.")],
        "ad": [entry("4279", None)],
    }
    fakes = {b: types.SimpleNamespace(entries=lambda b=b: books[b], update_payload=payload)
             for b in books}
    site = {"w3": {"title": "T unknown-same", "content": "Text."},
            "w4": {"title": "T unknown-edited", "content": "Theirs."}}
    read: list[str] = []

    def fetch(wa_id):  # noqa: ANN001, ANN202
        read.append(wa_id)
        return site[wa_id]

    fake_push = types.SimpleNamespace(fetch_history=fetch, THROTTLE=0,
                                      normalise=lambda t: " ".join(str(t).split()))
    with tempfile.TemporaryDirectory() as folder:
        record = pathlib.Path(folder) / "history-sent.json"
        record.write_text(json.dumps({
            "w1": {"title": "T same", "content": "Text."},
            "w2": {"title": "T edited", "content": "Text."}}), encoding="utf-8")
        was = (publish._chronicle, publish._push_module, publish.HISTORY_SENT)
        try:
            publish._chronicle = lambda book: fakes[book]
            publish._push_module = lambda: fake_push
            publish.HISTORY_SENT = record
            found = publish.pending_histories()
            again = publish.pending_histories()
        finally:
            publish._chronicle, publish._push_module, publish.HISTORY_SENT = was
        rows = {(r["book"], r["key"]): r for r in found["entries"]}
        check("new titled entries on both timelines are to be created",
              rows.get(("ce", "new"), {}).get("kind") == "new"
              and rows.get(("ad", "4279"), {}).get("kind") == "new", str(sorted(rows)))
        check("an untitled one is counted and not offered",
              ("ce", "untitled") not in rows and found["untitled"] == 1)
        check("a live entry unchanged since it was sent is left alone, unread",
              ("ce", "same") not in rows and "w1" not in read)
        check("an edited one is sent again, naming the field, unread",
              rows.get(("ce", "edited"), {}).get("fields") == ["content"] and "w2" not in read)
        check("one with nothing recorded is read once, and matching, recorded",
              ("ce", "unknown-same") not in rows
              and "w3" in json.loads(record.read_text(encoding="utf-8")))
        check("and differing, offered with what differs",
              rows.get(("ce", "unknown-edited"), {}).get("fields") == ["content"])
        check("a second check reads only what is still unrecorded",
              read.count("w3") == 1 and read.count("w4") == 2, str(read))
        check("and finds the same entries to send",
              {(r["book"], r["key"]) for r in again["entries"]} == set(rows))

    # Sending: a live entry is updated, a new one created, a failure said.
    calls: list[tuple[str, str, str]] = []

    def update(key, book="ce"):  # noqa: ANN001, ANN202
        calls.append(("update", book, key))
        return {"failed": ["content"] if key == "edited" else []}

    def create(key, book="ce"):  # noqa: ANN001, ANN202
        calls.append(("create", book, key))
        return {"failed": []}

    was = (publish._chronicle, publish._push_module, publish.update_history,
           publish.create_history)
    try:
        publish._chronicle = lambda book: fakes[book]
        publish._push_module = lambda: fake_push
        publish.update_history, publish.create_history = update, create
        sent = publish.push_histories([{"book": "ce", "key": "same"},
                                       {"book": "ce", "key": "edited"},
                                       {"book": "ad", "key": "4279"},
                                       {"book": "ce", "key": "gone"}])
    finally:
        (publish._chronicle, publish._push_module, publish.update_history,
         publish.create_history) = was
    check("a live entry is updated and a new one created, each on its own timeline",
          ("update", "ce", "same") in calls and ("create", "ad", "4279") in calls, str(calls))
    check("one that did not land, and one that does not exist, are said",
          {f["key"] for f in sent["failed"]} == {"edited", "gone"}
          and [s["key"] for s in sent["sent"]] == ["same", "4279"], str(sent))
