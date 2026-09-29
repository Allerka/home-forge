"""The dates, which the markdown owns and the sidecars only record.

`World_Chronology.md` is authoritative for every date in the corpus,
so an edit here has to come back out byte for byte. A script that wrote to the
wrong sidecar once renamed a real entry, which is why the sidecars are
compared as well as the file.
"""

from __future__ import annotations

import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from .report import check  # noqa: E402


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
    check("every key in the chronology is unique", len(set(live)) == len(live))
    check("and every entry already pushed still answers to its key",
          set(chronology._state()) <= set(live),
          ", ".join(sorted(set(chronology._state()) - set(live))[:3]))

    keys = [e["key"] for e in rows]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    check("every entry has its own date", not dupes, ", ".join(dupes[:4]))

    order = [(e["year"], e["day_of_year"]) for e in rows]
    check("entries run in date order", order == sorted(order))

    # Titles, significance and live ids are keyed by date. A key naming no entry
    # means the file moved under them, which is what position keys did before.
    known = set(keys)
    overlay = chronology._overlay()
    orphans = sorted(
        (set(overlay.get("titles", {})) | set(overlay.get("significance", {}))
         | set(chronology._state())) - known)
    check("nothing is keyed to an entry that is gone", not orphans,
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

    held = chronology.SOURCE.read_text(encoding="utf-8")
    preamble, rows = chronology.blocks()
    check(f"the file splits into its {len(rows)} entries", len(rows) > 100)
    check("and renders back byte for byte",
          chronology.render(preamble, rows) == held,
          f"{len(chronology.render(preamble, rows))} against {len(held)}")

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

        moved = chronology.set_date(made["key"], 1016, "Primo", 3)
        check("moving it to another date renames it",
              moved["key"] == "1016-Primo-3", moved["key"])
        check("and carries the article it already has to the new name",
              chronology._state().get("1016-Primo-3") == "wa-id-here"
              and "1016-Decimo-14" not in chronology._state(),
              str(chronology._state()))

        after = {e["key"]: e["body"] for e in chronology.parse()
                 if e["key"] != moved["key"]}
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
        nudged = routes.chronology_edit(
            ranged["key"], routes.ChronologyEdit(day_start=9))
        check("moving an entry that spans days keeps the range",
              nudged["heading"] == "9-10 Tertio, CE 277", nudged["heading"])
        wider = routes.chronology_edit(
            nudged["key"], routes.ChronologyEdit(day_end=14))
        check("the last day can be changed on its own",
              wider["heading"] == "9-14 Tertio, CE 277", wider["heading"])
        flat = routes.chronology_edit(
            wider["key"], routes.ChronologyEdit(day_end=None))
        check("and cleared on purpose, which is what null means",
              flat["heading"] == "9 Tertio, CE 277", flat["heading"])
        named = routes.chronology_edit(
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
    check("every entry has a title a person chose",
          all(e["titled"] for e in rows),
          ", ".join(e["key"] for e in rows if not e["titled"]))

    sent = ad.payload_for(rows[-1], "timeline-id")
    check("an entry is sent with its year and nothing finer",
          sent["year"] == rows[-1]["year"] and "month" not in sent and "day" not in sent)
    check("and to the timeline it was given",
          sent["timelines"] == [{"id": "timeline-id"}] and sent["state"] == "public")
    check("an update leaves out what a PATCH refuses or should not change",
          set(ad.update_payload(rows[-1])) == {"title", "content", "significance", "year"})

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
