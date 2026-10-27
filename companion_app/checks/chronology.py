"""The dates, which the markdown owns and the sidecars only record.

`World_Chronology.md` is authoritative for every date in the corpus,
so an edit here has to come back out byte for byte. A script that wrote to the
wrong sidecar once renamed a real entry, which is why the sidecars are
compared as well as the file.
"""

from __future__ import annotations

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


def chronology_holds() -> None:
    """The chronology parses, and nothing recorded about it has come adrift."""
    print("\nchronology")
    from api import chronology

    rows = chronology.entries()
    check("the markdown parses", len(rows) > 100, f"{len(rows)} entries")

    # Two things can happen on one day. They used to share a key, which meant
    # the second could never be created — the first's article id answered for
    # it — and an update wrote the second's text over the first's entry.
    import tempfile
    was_source = chronology.SOURCE
    twice = ("**5 Quarto, CE 421:** A storehouse is found.\n\n"
             "**5 Quarto, CE 421:** The Union begins to reform.\n\n"
             "**6 Quarto, CE 421:** Word reaches the capital.\n")
    with tempfile.TemporaryDirectory() as scratch:
        fake = pathlib.Path(scratch) / "chronology.md"
        fake.write_text(twice, encoding="utf-8")
        try:
            chronology.SOURCE = fake
            keys = [e["key"] for e in chronology.parse()]
        finally:
            chronology.SOURCE = was_source
    check("two entries on one day keep separate keys",
          len(set(keys)) == 3 and keys[1].endswith("#2"), ", ".join(keys))
    check("and the first keeps the key it always had",
          keys[0] == "421-Quarto-5", keys[0])

    # An update reads the entry back, and used to compare the title and the
    # significance alone: the prose could fail to land and the entry still
    # reported itself verified. Checked with the network stood in for.
    from api import publish as publish_module

    class _Site:
        THROTTLE = 0
        sent: dict = {}

        @staticmethod
        def normalise(text):
            return " ".join((text or "").split())

        def patch_history(self, _id, payload):
            _Site.sent = payload
            return {}

        def fetch_history(self, _id):
            # The site kept everything but the text.
            return {**_Site.sent, "content": "something else entirely"}

    was = publish_module._push_module
    try:
        publish_module._push_module = lambda: _Site()
        result = publish_module.update_history(rows[0]["key"])
    finally:
        publish_module._push_module = was
    check("an update that failed to land its text says so",
          result["verified"] is False and result["failed"] == ["content"],
          str(result["failed"]))

    live = [e["key"] for e in rows]
    warn("every key in the chronology is unique", len(set(live)) == len(live))
    check("and every entry already pushed still answers to its key",
          set(chronology._state()) <= set(live),
          ", ".join(sorted(set(chronology._state()) - set(live))[:3]))

    keys = [e["key"] for e in rows]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    warn("every entry has its own date", not dupes, ", ".join(dupes[:4]))

    order = [(e["year"], e["day_of_year"]) for e in rows]
    check("entries run in date order", order == sorted(order))

    # Titles, significance and live ids are keyed by date. A key naming no entry
    # means the file moved under them, which is what position keys did before.
    known = set(keys)
    overlay = chronology._overlay()
    orphans = sorted(
        (set(overlay.get("titles", {})) | set(overlay.get("significance", {}))
         | set(overlay.get("related", {})) | set(chronology._state())) - known)
    warn("nothing is keyed to an entry that is gone", not orphans,
          ", ".join(orphans[:4]))

    # Months count from one, checked against the calendar's own order.
    sample = next(e for e in rows if e["month"] == "Octavo")
    check("months count from one", chronology.payload_for(sample)["month"] == 8,
          str(chronology.payload_for(sample)["month"]))
    update = chronology.update_payload(sample)
    check("an update never resends `type`, which World Anvil answers with a 500",
          "type" not in update and "type" in chronology.NOT_RESENT)
    check("an update still carries the title, date and text",
          {"title", "year", "month", "day", "content"} <= set(update),
          ", ".join(sorted({"title", "year", "month", "day", "content"} - set(update))))


def the_chronology_can_be_written_back() -> None:
    """Editing the file that owns the dates, without disturbing the rest of it.

    `World_Chronology.md` is authoritative for dates and prose, so
    editing an entry means rewriting the file. The property that makes that
    safe is that splitting and re-rendering reproduces it byte for byte when
    nothing changed — asserted here against the real file, and then every
    write is performed on a copy.

    A key is made of the date, so moving an entry renames it, and the title,
    significance and article id have to move with it. Leaving them behind
    would lose the timeline article an entry already has and quietly offer to
    create a second one.
    """
    print("\nwriting back into the chronology")
    import shutil
    from api import chronology

    # Both files, through the same reading: the AD one keeps its undated
    # entries below the dated ones, and they have to come back as they were.
    from api import legacy_chronology
    for name, book in (("Common Era", chronology), ("AD", legacy_chronology)):
        text = book.SOURCE.read_text(encoding="utf-8")
        preamble, rows, tail = book.blocks()
        check(f"the {name} file splits into its {len(rows)} entries", len(rows) > 0)
        check("and renders back byte for byte",
              book.render(preamble, rows, tail) == text,
              f"{len(book.render(preamble, rows, tail))} against {len(text)}")
    held = chronology.SOURCE.read_text(encoding="utf-8")

    was_source, was_overlay, was_state = (
        chronology.SOURCE, chronology.OVERLAY, chronology.STATE)
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        chronology.SOURCE = scratch / "chronology.md"
        chronology.SOURCE.write_text(held, encoding="utf-8", newline="\n")
        chronology.OVERLAY = scratch / "overlay.json"
        chronology.STATE = scratch / "state.json"
        chronology.STATE.write_text('{"1016-Decimo-14": "wa-id-here"}',
                                    encoding="utf-8")
        before = {e["key"]: e["body"] for e in chronology.parse()}

        made = chronology.add(1016, "Decimo", 14, "A sentence the check wrote.")
        check("a new entry lands under the date it was given",
              made["key"] == "1016-Decimo-14" and made["heading"] == "14 Decimo, CE 1016",
              str(made["heading"]))
        rows = chronology.parse()
        at = [i for i, e in enumerate(rows) if e["key"] == made["key"]][0]
        check("and in the file's order, not at the end of it",
              all(rows[i]["year"] <= rows[i + 1]["year"] for i in range(len(rows) - 1)),
              f"placed at {at} of {len(rows)}")

        chronology.set_text(made["key"], "Rewritten by the check.")
        check("its prose can be rewritten",
              next(e for e in chronology.parse()
                   if e["key"] == made["key"])["body"] == "Rewritten by the check.")

        chronology.set_overlay(made["key"], "A title the check gave", 4)
        chronology.set_related(made["key"], {"characters": [{"id": "p1", "title": "P"}]})
        moved = chronology.set_date(made["key"], 1016, "Primo", 3)
        check("moving it to another date renames it",
              moved["key"] == "1016-Primo-3", moved["key"])
        check("and carries the article it already has to the new name",
              chronology._state().get("1016-Primo-3") == "wa-id-here"
              and "1016-Decimo-14" not in chronology._state(),
              str(chronology._state()))
        # The overlay is keyed by part and then by entry, and the move looked
        # for the entry at the top, so titles and significance stayed behind.
        carried = next(e for e in chronology.entries() if e["key"] == "1016-Primo-3")
        check("and its title, significance and links with it",
              carried["title"] == "A title the check gave" and carried["significance"] == 4
              and carried["related"] == {"characters": [{"id": "p1", "title": "P"}]}
              and all("1016-Decimo-14" not in part
                      for part in chronology._overlay().values()),
              str({k: carried[k] for k in ("title", "significance", "related")}))

        # A date moved on another machine: git brings the recorded move, and
        # this machine's own state, which git never carries, still holds the
        # article under the old key.
        far = chronology.add(1016, "Tertio", 5, "Moved on another machine.")
        held_state = json.loads(chronology.STATE.read_text(encoding="utf-8"))
        held_state["1016-Tertio-1"] = "far-id"
        chronology.STATE.write_text(json.dumps(held_state), encoding="utf-8")
        chronology.record_move("1016-Tertio-1", far["key"])
        check("a date moved elsewhere carries its article to the new key here",
              chronology._state().get(far["key"]) == "far-id"
              and "1016-Tertio-1" not in chronology._state(),
              str({k: v for k, v in chronology._state().items() if "Tertio" in k}))
        back = chronology.add(1016, "Tertio", 1, "Took the old date back.")
        check("but not once a new entry takes the old date back",
              chronology._state().get(back["key"]) == "far-id"
              and far["key"] not in chronology._state(),
              str({k: v for k, v in chronology._state().items() if "Tertio" in k}))

        after = {e["key"]: e["body"] for e in chronology.parse()
                 if e["key"] not in (moved["key"], far["key"], back["key"])}
        check("and every other entry is exactly as it was", after == before,
              f"{len(after)} against {len(before)}")

        # An entry can span days — three in the file do — and the range has to
        # be written the right way round and inside the month.
        spanning = chronology.add(1016, "Decimo", 14, "Over three days.", 16)
        check("an entry can span days, and reads back as a range",
              spanning["heading"] == "14-16 Decimo, CE 1016"
              and spanning["day_end"] == 16, str(spanning["heading"]))

        refused = 0
        for bad in (lambda: chronology.add(1016, "Octember", 3, "x"),
                    lambda: chronology.add(1016, "Tertio", 44, "x"),
                    lambda: chronology.add(1016, "Tertio", 3, "   "),
                    lambda: chronology.add(1016, "Tertio", 14, "x", 9),
                    lambda: chronology.add(1016, "Tertio", 14, "x", 99),
                    lambda: chronology.set_text(moved["key"], "")):
            try:
                bad()
            except (ValueError, KeyError):
                refused += 1
        check("a date the calendar does not have is refused, and so is a range "
              "written backwards or off the end of the month",
              refused == 6, f"{refused} of 6")

        try:
            chronology.set_text("1016-Nonesuch-9", "x")
            check("an entry that does not exist is refused", False, "it went through")
        except KeyError:
            check("an entry that does not exist is refused", True)

        # Absent and null are different for the last day. A caller that says
        # nothing about it keeps the range; one that sends null clears it.
        # Without that, moving 8-10 Tertio by a day flattened it to 9 Tertio.
        from api import main as routes
        ranged = chronology.add(277, "Tertio", 8, "Over three days.", 10)
        nudged = routes.chronology_edit("ce", 
            ranged["key"], routes.ChronologyEdit(day_start=9))
        check("moving an entry that spans days keeps the range",
              nudged["heading"] == "9-10 Tertio, CE 277", nudged["heading"])
        wider = routes.chronology_edit("ce", 
            nudged["key"], routes.ChronologyEdit(day_end=14))
        check("the last day can be changed on its own",
              wider["heading"] == "9-14 Tertio, CE 277", wider["heading"])
        flat = routes.chronology_edit("ce", 
            wider["key"], routes.ChronologyEdit(day_end=None))
        check("and cleared on purpose, which is what null means",
              flat["heading"] == "9 Tertio, CE 277", flat["heading"])
        named = routes.chronology_edit("ce", 
            flat["key"], routes.ChronologyEdit(title="Named"))
        check("while an edit that mentions no date moves nothing",
              named["heading"] == "9 Tertio, CE 277" and named["title"] == "Named",
              str(named["heading"]))
    finally:
        chronology.SOURCE, chronology.OVERLAY, chronology.STATE = (
            was_source, was_overlay, was_state)
        shutil.rmtree(scratch, ignore_errors=True)

    check("the real chronology was never opened for writing",
          chronology.SOURCE.read_text(encoding="utf-8") == held)


def the_legacy_chronology_holds() -> None:
    """The AD chronology, read from its markdown and sent to its own timeline.

    A historical entry carries no calendar; its timeline does. So the AD
    entries go to a timeline of their own, found by title, and one linked to
    no calendar or to the Common Era one is refused before anything is sent.
    """
    print("\nthe legacy chronology")
    from api import legacy_chronology as ad

    rows = ad.entries()
    check("every dated entry is read, and none of the undated ones",
          len(rows) >= 1 and all(e["key"].split("#")[0].isdigit() for e in rows)
          and ad.undated() >= 1, f"{len(rows)} dated, {ad.undated()} undated")
    check("keys are unique, a second entry in a year carrying #2",
          len({e["key"] for e in rows}) == len(rows))
    check("no entry runs on into the undated section",
          not any("## " in e["body"] or "Undated" in e["body"] for e in rows))
    warn("every entry has a title a person chose",
          all(e["titled"] for e in rows),
          ", ".join(e["key"] for e in rows if not e["titled"]))

    sent = ad.payload_for(rows[-1], "timeline-id")
    check("an entry is sent with its year and nothing finer",
          sent["year"] == rows[-1]["year"] and "month" not in sent and "day" not in sent)
    check("and to the timeline it was given",
          sent["timelines"] == [{"id": "timeline-id"}] and sent["state"] == "public")
    # What the entry links to rides along on its own terms; the check is that
    # the text and date go, and nothing a PATCH refuses does, whatever the
    # entry happens to be linked to.
    from api import chronicle
    update = set(ad.update_payload(rows[-1]))
    linking = {"category", *chronicle.RELATED_ONE, *chronicle.RELATED_MANY}
    check("an update leaves out what a PATCH refuses or should not change",
          {"title", "content", "significance", "year"} <= update
          and not update & set(chronicle.NOT_RESENT)
          and update - {"title", "content", "significance", "year"} <= linking,
          str(sorted(update)))

    def refused(call) -> bool:  # noqa: ANN001
        try:
            call()
        except ValueError:
            return True
        return False

    others = [{"id": "a", "title": "History (Timeline View)"}]
    check("a world with no timeline by that title is refused",
          refused(lambda: ad.pick_timeline(others)))
    check("so is one with two",
          refused(lambda: ad.pick_timeline(others + [
              {"id": "b", "title": ad.TIMELINE_TITLE},
              {"id": "c", "title": ad.TIMELINE_TITLE}])))
    check("one is found by its title",
          ad.pick_timeline(others + [{"id": "b", "title": ad.TIMELINE_TITLE}])["id"] == "b")
    check("a timeline with no calendar linked is refused",
          refused(lambda: ad.check_calendar({"calendar": None})))
    check("so is one linked to the Common Era calendar",
          refused(lambda: ad.check_calendar({"calendar": {"id": ad.CE_CALENDAR}})))
    check("one linked to another calendar is taken",
          not refused(lambda: ad.check_calendar({"calendar": {"id": 100999}})))

    # Prose is rewritten in a scratch copy of the markdown, never the corpus's.
    was = ad.SOURCE
    scratch = pathlib.Path(tempfile.mkdtemp()) / "chronology.md"
    scratch.write_text(
        "---\nentity: x\n---\n\n**4100 AD:** First.\n\n**4100 AD:** Second.\n\n"
        "**4200 AD:** Last dated.\n\n## Undated\n\n**Loose:** No year.\n",
        encoding="utf-8")
    ad.SOURCE = scratch
    try:
        now = ad.set_text("4100#2", "Second,\nrewritten.")
        check("an entry's prose is rewritten in the markdown",
              now["body"] == "Second,\nrewritten." and now["key"] == "4100#2", now["body"])
        ad.set_text("4200", "Last, rewritten.")
        held = scratch.read_text(encoding="utf-8")
        check("its neighbours and the undated section are left as they were",
              "**4100 AD:** First.\n\n**4100 AD:** Second,\nrewritten.\n\n" in held
              and "**4200 AD:** Last, rewritten.\n\n## Undated\n\n**Loose:** No year.\n"
              in held, held)
        check("an empty text is refused", refused(lambda: ad.set_text("4100", "  ")))
        try:
            ad.set_text("3999", "x")
            missing = False
        except KeyError:
            missing = True
        check("so is a year the file has no entry for", missing)
    finally:
        ad.SOURCE = was


def an_entry_carries_its_type_and_links() -> None:
    """The Type and the related articles, as World Anvil names them.

    Read from Sample Event, made in the editor with every field filled: Type
    is `category`, one of each of `article`, `location` and `species`, and
    lists of `characters` and `organizations`. A link goes by id, and comes
    back as the whole article, so what landed is compared by id.
    """
    print("\nan entry's type and links")
    from api import chronology

    was = chronology.OVERLAY, chronology.SOURCE, chronology.STATE
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        chronology.SOURCE = scratch / "chronology.md"
        chronology.SOURCE.write_text(was[1].read_text(encoding="utf-8"),
                                     encoding="utf-8", newline="\n")
        chronology.OVERLAY = scratch / "overlay.json"
        chronology.STATE = scratch / "state.json"
        key = chronology.parse()[0]["key"]

        entry = chronology.set_related(key, {
            "type": {"id": "t1", "title": "Disaster / Destruction"},
            "location": {"id": "l1", "title": "Varkun"},
            "characters": [{"id": "p1", "title": "Adrian"}, {"id": "p1", "title": "Adrian"},
                           {"id": "p2", "title": "Bella"}],
        })
        check("a type and links are kept against the entry",
              entry["related"]["type"] == {"id": "t1", "title": "Disaster / Destruction"}
              and [c["id"] for c in entry["related"]["characters"]] == ["p1", "p2"],
              str(entry["related"]))

        chronology.set_related(key, {"organizations": [{"id": "o1", "title": "Norland"}]})
        entry = next(e for e in chronology.entries() if e["key"] == key)
        check("and setting one leaves the others as they were",
              set(entry["related"]) == {"type", "location", "characters", "organizations"},
              str(sorted(entry["related"])))

        sent = chronology.update_payload(entry)
        check("an update sends the Type as `category`, each link by id alone",
              sent["category"] == {"id": "t1"} and sent["location"] == {"id": "l1"}
              and sent["characters"] == [{"id": "p1"}, {"id": "p2"}]
              and "type" not in sent and "article" not in sent, str(sent)[:200])

        chronology.set_related(key, {"location": None, "characters": []})
        entry = next(e for e in chronology.entries() if e["key"] == key)
        sent = chronology.update_payload(entry)
        check("a link taken off is sent empty, so it comes off the site",
              sent["location"] is None and sent["characters"] == [], str(sent)[:200])
        made = chronology.payload_for(entry)
        check("while a new entry leaves out the links it does not have",
              "location" not in made and "characters" not in made
              and made["category"] == {"id": "t1"} and made["type"] == "historical",
              str(made)[:200])

        # The update itself, with the site stood in for: it answers with whole
        # articles where ids were sent, and this one kept only one character.
        from api import publish
        chronology.STATE.write_text(json.dumps({key: "w1"}), encoding="utf-8")
        chronology.set_overlay(key, "A title the check gave")
        chronology.set_related(key, {"characters": [{"id": "p1", "title": "Adrian"},
                                                    {"id": "p2", "title": "Bella"}]})

        class _Site:
            THROTTLE = 0
            sent: dict = {}

            @staticmethod
            def normalise(text):  # noqa: ANN001, ANN205
                return " ".join((text or "").split())

            def patch_history(self, _id, payload):  # noqa: ANN001, ANN201
                _Site.sent = payload
                return {}

            def fetch_history(self, _id):  # noqa: ANN001, ANN201
                live = dict(_Site.sent)
                live["category"] = {"id": "t1", "title": "Disaster / Destruction",
                                    "entityClass": "HistoricalEntryCategory"}
                live["characters"] = [{"id": "p1", "title": "Adrian", "entityClass": "Person"}]
                return live

        was_site, was_types = publish._push_module, chronology.TYPES
        try:
            publish._push_module = lambda: _Site()
            chronology.TYPES = scratch / "types.json"
            result = publish.update_history(key)
        finally:
            publish._push_module, chronology.TYPES = was_site, was_types
        check("an update names the link that did not land, and only that one",
              result["failed"] == ["characters"] and result["verified"] is False,
              str(result["failed"]))

        for why, given in (("a field entries do not carry", {"report": None}),
                           ("a link with no id", {"article": {"title": "x"}})):
            try:
                chronology.set_related(key, given)
                check(f"refuses {why}", False, "it was allowed")
            except ValueError:
                check(f"refuses {why}", True)
    finally:
        chronology.OVERLAY, chronology.SOURCE, chronology.STATE = was
        shutil.rmtree(scratch, ignore_errors=True)

    live = {"id": "p1", "title": "Adrian", "entityClass": "Person"}
    check("a link that landed reads back by id",
          chronology.related_landed({"id": "p1"}, live)
          and not chronology.related_landed({"id": "p2"}, live))
    check("a list reads back as the same ids in any order",
          chronology.related_landed([{"id": "a"}, {"id": "b"}], [{"id": "b"}, {"id": "a"}])
          and not chronology.related_landed([{"id": "a"}], [{"id": "a"}, {"id": "b"}]))
    check("and a link taken off reads back as nothing",
          chronology.related_landed(None, None) and chronology.related_landed([], [])
          and not chronology.related_landed(None, live))


def pushing_every_entry_holds() -> None:
    """Push all creates each titled entry not yet live, and stops when offline.

    World Anvil is stood in for; what is checked is which entries are sent,
    that an untitled one is named and left out, and that a failure saying the
    site cannot be reached ends the run where the next would wait it out too.
    """
    print("\npushing every entry")
    from api import publish

    rows = [
        {"key": "1", "heading": "1 AD", "titled": True, "wa_id": "live"},
        {"key": "2", "heading": "2 AD", "titled": True, "wa_id": None},
        {"key": "3", "heading": "3 AD", "titled": False, "wa_id": None},
        {"key": "4", "heading": "4 AD", "titled": True, "wa_id": None},
        {"key": "5", "heading": "5 AD", "titled": True, "wa_id": None},
    ]
    source = type("Book", (), {"entries": staticmethod(lambda: rows)})
    sent: list[str] = []
    outcome: dict[str, Exception] = {}

    def create(key, book="ce"):  # noqa: ANN001, ANN202
        sent.append(key)
        if key in outcome:
            raise outcome[key]
        return {"key": key}

    was = (publish._chronicle, publish.create_history, publish._push_module)
    try:
        publish._chronicle = lambda book: source
        publish.create_history = create
        publish._push_module = lambda: type("Site", (), {"THROTTLE": 0})
        done = publish.create_histories("ad")
        check("every titled entry not yet live is created, the live one left alone",
              sent == ["2", "4", "5"] and done["created"] == ["2", "4", "5"], str(sent))
        check("an untitled entry is named and not sent",
              done["untitled"] == ["3 AD"] and "3" not in sent)

        sent.clear()
        outcome.update({"2": publish.PublishError("refused", "refused"),
                        "4": publish.PublishError("unreachable", "offline")})
        done = publish.create_histories("ad")
        check("a refusal is reported and the run carries on",
              done["failed"][0]["key"] == "2" and "4" in sent)
        # One entry unanswered is the site being slow, and the next may well
        # be answered. It is not sent again: it may have been made anyway.
        check("one entry going unanswered does not stop the run, and is not sent twice",
              sent == ["2", "4", "5"] and [f["key"] for f in done["failed"]] == ["2", "4"],
              str(sent))

        sent.clear()
        outcome.clear()
        rows[:] = [{"key": str(n), "heading": f"{n} AD", "titled": True, "wa_id": None}
                   for n in range(1, 7)]
        outcome.update({key: publish.PublishError("unreachable", "offline")
                        for key in ("1", "2", "3", "4", "5", "6")})
        done = publish.create_histories("ad")
        check("several in a row unanswered stops the run",
              sent == ["1", "2", "3"], str(sent))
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


def an_ad_entry_carries_its_links() -> None:
    """An AD entry takes a Type and articles the way an Common Era one does."""
    print("\nan AD entry's links")
    from api import legacy_chronology as ad
    rows = ad.parse()
    if not rows:
        warn("an AD entry to link", False, "the AD chronology has no dated entries")
        return
    key = rows[0]["key"]
    with tempfile.TemporaryDirectory() as folder:
        overlay = pathlib.Path(folder) / "overlay.json"
        if ad.OVERLAY.is_file():
            shutil.copy(ad.OVERLAY, overlay)
        was = ad.OVERLAY
        try:
            ad.OVERLAY = overlay
            held = ad.set_related(key, {"location": {"id": "loc-1", "title": "Somewhere"},
                                        "characters": [{"id": "p-1", "title": "Someone"},
                                                       {"id": "p-1", "title": "Someone"}]})
            check("the links are kept for the entry, a repeat once",
                  held["related"]["location"]["id"] == "loc-1"
                  and len(held["related"]["characters"]) == 1, str(held["related"]))
            sent = ad.update_payload(held)
            check("and an update sends them by id",
                  sent.get("location") == {"id": "loc-1"}
                  and sent.get("characters") == [{"id": "p-1"}], str(sent)[:200])
            cleared = ad.set_related(key, {"location": None})
            check("a link taken off goes as nothing, and comes off",
                  "location" in ad.update_payload(cleared)
                  and ad.update_payload(cleared)["location"] is None)
            try:
                ad.set_related(key, {"report": None})
                check("a field no entry carries is refused", False)
            except ValueError:
                check("a field no entry carries is refused", True)
        finally:
            ad.OVERLAY = was


def the_ad_chronology_can_be_written_back() -> None:
    """The AD chronology is written the way the Common Era one is.

    An entry added where its year puts it, its prose rewritten and its year
    moved, its title and article id going with it, and the undated entries
    below the dated ones left exactly as they were. A scratch copy throughout.
    """
    print("\nwriting back into the AD chronology")
    from api import legacy_chronology as ad

    real = ad.SOURCE.read_text(encoding="utf-8")
    was = (ad.SOURCE, ad.OVERLAY, ad.STATE)
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        ad.SOURCE = scratch / "legacy.md"
        ad.SOURCE.write_text(real, encoding="utf-8", newline="\n")
        ad.OVERLAY = scratch / "overlay.json"
        ad.STATE = scratch / "state.json"
        ad.STATE.write_text('{"timeline": "tl", "entries": {}}', encoding="utf-8")
        _, _, tail = ad.blocks()

        made = ad.add(4300, None, None, "A sentence the check wrote.")
        check("a new AD entry lands under its year",
              made["key"] == "4300" and made["heading"] == "4300 AD", str(made["heading"]))
        years = [e["year"] for e in ad.parse()]
        check("and in the file's order", years == sorted(years))
        try:
            ad.add(4300, "Tertio", 3, "Too fine.")
            check("a month or a day is refused on an AD entry", False, "it was written")
        except ValueError:
            check("a month or a day is refused on an AD entry", True)

        ad.set_overlay(made["key"], title="Checked")
        ad.remember(made["key"], "ad-id")
        ad.set_text(made["key"], "Rewritten by the check.")
        moved = ad.set_date(made["key"], 4301)
        check("its year can be moved, and its title and id go with it",
              moved["key"] == "4301" and moved["title"] == "Checked"
              and moved["wa_id"] == "ad-id" and moved["body"] == "Rewritten by the check.",
              str({k: moved[k] for k in ("key", "title", "wa_id")}))
        check("the id is kept beside the timeline's, as the file holds it",
              json.loads(ad.STATE.read_text(encoding="utf-8")) ==
              {"timeline": "tl", "entries": {"4301": "ad-id"}})
        check("and the undated entries are left as they were",
              ad.blocks()[2] == tail and ad.undated() > 0)
    finally:
        ad.SOURCE, ad.OVERLAY, ad.STATE = was
        shutil.rmtree(scratch, ignore_errors=True)
    check("the real AD chronology was never opened for writing",
          ad.SOURCE.read_text(encoding="utf-8") == real)
