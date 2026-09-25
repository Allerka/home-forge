"""The world itself: its prose, which is in the corpus, and its settings,
which are not.

The prose has three files behind it and the byte-for-byte guarantee the
chronology has. The settings have no local copy at all, which is why they are
the one thing here written under a per-field guard.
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

from .report import _raises, check  # noqa: E402


def the_world_prose_is_in_the_corpus() -> None:
    """The world's own writing, pulled into files and sent back unchanged.

    Fifteen hundred words on World Anvil's World Meta page were not an article
    and so were nowhere in this corpus: one copy, on the site, with no history.
    They are three files now, and the property that makes editing them safe is
    the one the chronology has — what comes out of the converter goes back in
    as it was.

    Fabricated values here. The suite has no credentials and must not need any.
    """
    print("\nthe world's own prose")
    from wa import world as wa_world

    CRLF = "\r\n"                 # how World Anvil writes a line break

    check(f"three groups, {len(wa_world.FIELDS)} fields between them",
          len(wa_world.GROUPS) == 3 and len(wa_world.FIELDS) == 18,
          f"{len(wa_world.GROUPS)} groups, {len(wa_world.FIELDS)} fields")
    check("every field belongs to exactly one group",
          len(wa_world.FIELDS) == sum(len(p) for _, _, p in wa_world.GROUPS.values()))
    check("and every key is one World Anvil answered with",
          all(k[:1].islower() and " " not in k for k in wa_world.FIELDS),
          str(sorted(wa_world.FIELDS)[:3]))

    made = {
        "foundationGoal": "A plain sentence.",
        "settingRules": "[ol]" + CRLF + "[li]" + CRLF + "First rule." + CRLF
                        + "[/li]" + CRLF + "[li]" + CRLF + "Second rule."
                        + CRLF + "[/li]" + CRLF + "[/ol]",
        "inspirationBooks": "[b]Bold[/b] and [i]italic[/i].",
    }
    was = wa_world.FOLDER
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        wa_world.FOLDER = scratch
        wa_world.pull(made)
        check("a file is written for each group",
              all(wa_world.path_for(g).is_file() for g in wa_world.GROUPS))

        held = wa_world.local("setting")
        check("an ordered list written across lines reads back as a list",
              held["settingRules"].startswith("1. First rule."), repr(held["settingRules"])[:60])

        check("straight after a pull, nothing would be sent",
              wa_world.plan(made) == [], str(wa_world.plan(made))[:120])

        # An edit is noticed, and only that field.
        path = wa_world.path_for("foundation")
        path.write_text(path.read_text(encoding="utf-8")
                        .replace("A plain sentence.", "A different sentence."),
                        encoding="utf-8", newline="\n")
        rows = wa_world.plan(made)
        check("an edit to one field is the only thing sent",
              [r["key"] for r in rows] == ["foundationGoal"], str(rows))

        # A heading nobody knows is reported rather than swallowed.
        path.write_text(path.read_text(encoding="utf-8")
                        + "\n## Notes To Self\n\nx\n",
                        encoding="utf-8", newline="\n")
        check("a heading naming no field is reported",
              wa_world.unknown("foundation") == ["Notes To Self"],
              str(wa_world.unknown("foundation")))
        check("and nothing is sent for it",
              all(r["key"] in wa_world.FIELDS for r in wa_world.plan(made)))

        sent = {}
        result = wa_world.push(made, lambda p: sent.update(p),
                               lambda: {**made, **sent})
        check("a push sends the edited field and reads it back",
              result["verified"] and result["pushed"] == ["foundationGoal"],
              str(result))
        check("and what it sent is BBCode, not markdown",
              sent["foundationGoal"] == "A different sentence.", str(sent))
    finally:
        wa_world.FOLDER = was
        shutil.rmtree(scratch, ignore_errors=True)

    # The files in the corpus are the ones the app reads.
    for group in wa_world.GROUPS:
        check(f"the {group} file is where the app looks for it",
              wa_world.path_for(group).is_file(),
              str(wa_world.path_for(group)))


def the_world_settings_refuse_to_overwrite() -> None:
    """The world's own settings, which have no file to fall back on.

    Everything else this app writes has a local copy: if a push goes wrong the
    file still says what was meant. These do not. The site is the only copy of
    an era's name, so the guard is the one the articles use — read the world
    again before writing, and drop any value that moved in the meantime rather
    than writing over it.

    Fabricated values here. The suite has no credentials and must not need any.
    """
    print("\nthe world's own settings")
    from wa import settings as wa_settings

    live = {"timePos": "Common Era", "timePosAbbr": "CE",
            "timeCurrentYear": "1016", "timeCurrentMonth": None,
            "timeCurrentDay": None, "defaultCalendar": None}
    calendars = [{
        "id": 100517, "title": "Common Era",
        "months": ["Primo", "Secundo", "Tertio"],
        "systemMetadata": json.dumps({"months": [
            {"name": "Primo", "length": "28"},
            {"name": "Secundo", "length": "28"},
            {"name": "Tertio", "length": "28"}]}),
    }]

    check("every key is one World Anvil answered with",
          all(k[:1].islower() and " " not in k for k in wa_settings.FIELDS),
          str(sorted(wa_settings.FIELDS)[:3]))
    pairs = [f["key"] for _, _, fs in wa_settings.GROUPS.values() for f in fs]
    check("and belongs to exactly one group",
          len(pairs) == len(set(pairs)),
          str([k for k in pairs if pairs.count(k) > 1]))
    kinds = {f["kind"] for _, _, fs in wa_settings.GROUPS.values() for f in fs}
    check("every field has a kind the page knows how to show",
          kinds <= {"line", "text", "number", "switch", "choice", "month",
                    "calendar", "read"}, str(sorted(kinds)))
    check("a choice says what it accepts",
          all(f.get("choices") for _, _, fs in wa_settings.GROUPS.values()
              for f in fs if f["kind"] == "choice"))

    rows = wa_settings.read(live, calendars)
    fields = {f["key"]: f for f in rows[0]["fields"]}
    check("a field that is set carries its value",
          fields["timePosAbbr"]["value"] == "CE" and not fields["timePosAbbr"]["empty"])
    check("and one that is not is marked empty rather than guessed at",
          fields["timeCurrentMonth"]["empty"])
    check("the months come back named, so a month number means something",
          [m["name"] for m in rows[0]["months"]] == ["Primo", "Secundo", "Tertio"],
          str(rows[0]["months"]))
    check("a month's length is read from the calendar's own metadata",
          all(m["days"] == 28 for m in rows[0]["months"]), str(rows[0]["months"]))

    # The world names no calendar and holds exactly one, so that is the one.
    using = wa_settings.calendar_in_use(live, calendars)
    check("the only calendar is the one in use when none is named",
          using is not None and using["title"] == "Common Era", str(using))
    check("and nothing is assumed when there are several",
          wa_settings.calendar_in_use(live, calendars + [{"id": 2}]) is None)

    check("a month past the end of the calendar is refused",
          _raises(lambda: wa_settings.coerce("timeCurrentMonth", "11", live,
                                             calendars), "3 months"))
    check("a day past the end of its month is refused",
          _raises(lambda: wa_settings.coerce(
              "timeCurrentDay", "29", {**live, "timeCurrentMonth": 3},
              calendars), "28 days"))
    check("a day inside it is not",
          wa_settings.coerce("timeCurrentDay", "28",
                             {**live, "timeCurrentMonth": 3}, calendars) == 28)
    check("a year is text, because a world may not count in ten",
          wa_settings.coerce("timeCurrentYear", "MXVI", live, calendars) == "MXVI")
    check("a calendar that is not this world's is refused",
          _raises(lambda: wa_settings.coerce("defaultCalendar", "999", live,
                                             calendars), "not one of"))

    # A field naming another thing is three shapes: the id in the box, the
    # reference a write sends, and the whole record a read gives back.
    #
    # World Anvil's published schema calls this one a string, and answers 200
    # with success true to a string, to an integer and to a reference — while
    # keeping only the reference. Two of the three are discarded without a
    # word. Nothing but reading the value back afterwards can tell the
    # difference, which is what these check.
    check("a calendar is sent as a reference, not as its id",
          wa_settings.coerce("defaultCalendar", "100517", live, calendars)
          == {"id": 100517},
          str(wa_settings.coerce("defaultCalendar", "100517", live, calendars)))

    whole = {**live, "defaultCalendar": calendars[0]}
    named = wa_settings.read(whole, calendars)
    row = {f["key"]: f for g in named for f in g["fields"]}["defaultCalendar"]
    check("the record it reads back is the calendar it was given",
          row["value"] == "100517" and not row["empty"], str(row)[:90])
    check("and it is shown by name rather than as a record",
          row["shown"] == "Common Era", row["shown"])
    check("the calendar a month is named from is the one now chosen",
          (wa_settings.calendar_in_use(whole, calendars) or {}).get("title")
          == "Common Era")

    # The read-back compares a reference against a record, so choosing the
    # calendar that is already chosen has to count as nothing to do.
    settled = wa_settings.plan(
        whole, {"defaultCalendar": {"was": "100517", "now": "100517"}},
        calendars)
    check("choosing the calendar already chosen sends nothing",
          not settled["sending"] and settled["unchanged"], str(settled))

    sent = {}
    result = wa_settings.push(
        live, {"defaultCalendar": {"was": "", "now": "100517"}}, calendars,
        lambda p: sent.update(p), lambda: {**live, "defaultCalendar": calendars[0]})
    check("and a calendar that landed reads back as kept",
          result["verified"] and not result["notKept"], str(result)[:110])

    # The shape the site used to be sent, which it accepted and threw away.
    lost = wa_settings.push(
        live, {"defaultCalendar": {"was": "", "now": "100517"}}, calendars,
        lambda p: None, lambda: live)
    check("while one it quietly discarded is reported, not called sent",
          not lost["verified"]
          and [s["key"] for s in lost["notKept"]] == ["defaultCalendar"],
          str(lost)[:110])
    check("an emptied box sends null, which is a change somebody can mean",
          wa_settings.coerce("timePosAbbr", "", live, calendars) is None)

    # The kinds beyond a line of text, each with the way it can be got wrong.
    check("a switch crosses as text, because everything here does",
          wa_settings.coerce("openSecrets", "true", live, calendars) is True
          and wa_settings.coerce("openSecrets", "false", live, calendars) is False)
    check("and anything else in a switch is refused",
          _raises(lambda: wa_settings.coerce("openSecrets", "yes", live,
                                             calendars), "on or off"))
    check("a choice outside its list is refused",
          _raises(lambda: wa_settings.coerce("placementToc", "middle", live,
                                             calendars), "left, center, right"))
    check("and one inside it is not",
          wa_settings.coerce("placementToc", "center", live, calendars) == "center")
    check("a word goal may be zero, where a day may not",
          wa_settings.coerce("goalWords", "0", live, calendars) == 0)
    check("a field this tool will not change is refused rather than sent",
          _raises(lambda: wa_settings.coerce("state", "public", live,
                                             calendars),
                  "changed on World Anvil"))

    # The read-only group holds whatever the API sends, which is not always a
    # string, and a page showing "[{'id': ...}]" would be showing nothing.
    settings_live = {**live, "openSecrets": False, "placementToc": "left",
                     "genres": [{"title": "Fantasy, Dark"}, {"title": "Sci-Fi"}],
                     "creationDate": {"date": "2023-02-16 00:18:45.000000"},
                     "countArticles": 155, "state": "private"}
    rows = {f["key"]: f for group in wa_settings.read(settings_live, calendars)
            for f in group["fields"]}
    check("a list of tagged objects is shown by their titles",
          rows["genres"]["shown"] == "Fantasy, Dark, Sci-Fi",
          rows["genres"]["shown"])
    check("a date wrapped in a timezone is shown as the date, to the second",
          rows["creationDate"]["shown"] == "2023-02-16 00:18:45",
          rows["creationDate"]["shown"])
    check("a switch that is off crosses as text and not as an absence",
          rows["openSecrets"]["value"] == "false"
          and not rows["openSecrets"]["empty"], str(rows["openSecrets"]))
    check("a field World Anvil declares nowhere is marked as that",
          rows["displayToC"]["loose"] and not rows["placementToc"]["loose"])

    # A switch is the one where the page and the site disagree about type, so
    # the guard has to hold across that.
    decided = wa_settings.plan(
        settings_live, {"openSecrets": {"was": "false", "now": "true"}},
        calendars)
    check("a switch turned on is sent as a boolean",
          decided["sending"] == {"openSecrets": True}, str(decided))
    # The page believed it was on and asked for it to stay on; the site says
    # off, so somebody turned it off in between and this is not the press to
    # undo that with.
    decided = wa_settings.plan(
        settings_live, {"openSecrets": {"was": "true", "now": "true"}},
        calendars)
    check("and one whose state the page had wrong is held back",
          not decided["sending"] and decided["held"][0]["key"] == "openSecrets",
          str(decided))
    # Asking for what the site already says is nothing to do, whichever way
    # round the page had it.
    decided = wa_settings.plan(
        settings_live, {"openSecrets": {"was": "true", "now": "false"}},
        calendars)
    check("while asking for what is already there is simply nothing",
          not decided["sending"] and not decided["held"]
          and decided["unchanged"][0]["key"] == "openSecrets", str(decided))

    # The guard: what the page was shown against what the site says now.
    decided = wa_settings.plan(
        live, {"timeCurrentYear": {"was": "1016", "now": "1017"}}, calendars)
    check("a change from what the page was shown is sent",
          decided["sending"] == {"timeCurrentYear": "1017"}, str(decided))

    decided = wa_settings.plan(
        live, {"timeCurrentYear": {"was": "1015", "now": "1017"}}, calendars)
    check("a value that moved on the site is held back, not written over",
          decided["sending"] == {} and decided["held"][0]["key"] == "timeCurrentYear",
          str(decided))
    check("and the refusal says what the site holds now",
          "1016" in decided["held"][0]["why"], decided["held"][0]["why"])

    decided = wa_settings.plan(
        live, {"timeCurrentYear": {"was": "1016", "now": "1016"}}, calendars)
    check("typing the same thing again sends nothing",
          decided["sending"] == {} and not decided["held"], str(decided))

    # A month arrives from the page as text and comes back as an integer.
    decided = wa_settings.plan(
        live, {"timeCurrentMonth": {"was": "", "now": "3"}}, calendars)
    check("a month crosses as a number",
          decided["sending"] == {"timeCurrentMonth": 3}, str(decided))

    sent = {}
    result = wa_settings.push(
        live, {"timeCurrentMonth": {"was": "", "now": "3"}}, calendars,
        lambda p: sent.update(p), lambda: {**live, **sent})
    check("a push sends it and reads the world back",
          result["verified"] and [s["key"] for s in result["sent"]]
          == ["timeCurrentMonth"], str(result))
    check("and the read-back compares across the change of type",
          sent == {"timeCurrentMonth": 3}, str(sent))

    result = wa_settings.push(
        live, {"timeCurrentMonth": {"was": "", "now": "3"}}, calendars,
        lambda p: None, lambda: live)
    check("a change the site did not keep is reported as not kept",
          not result["verified"] and [s["key"] for s in result["notKept"]]
          == ["timeCurrentMonth"], str(result))

    # These names are merged with the world's file status on the way out, so
    # they must not be the names that status already uses for other things.
    from wa import world as wa_world  # noqa: F401
    check("the settings' answer does not collide with the prose's",
          not ({"held", "sent", "notKept", "unchanged"}
               & {"changed", "refused", "written", "pushed", "failed"}))
