"""Cross-links: the ones this tool writes, and the ones made on the site."""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check, warn  # noqa: E402


def autolink_rules_hold() -> None:
    """One link per target per article, and the first occurrence is the one."""
    print("\ncross-links")
    import re as _re

    pattern = _re.compile(r"@\[([^\]]+)\]\((\w+):([0-9a-f-]{36})\)")
    offenders, linked = [], 0
    for path in entities.canon_paths():
        text = path.read_text(encoding="utf-8")
        body = text.split("\n---\n\n# Footer Fields\n")[0]
        # The sidebar is excluded from the rule: World Anvil fills those itself.
        body = W.split_sections(body)
        prose = "\n".join(v for k, v in body.items() if k != "Vital Statistics")
        seen = [m.group(3) for m in pattern.finditer(prose)]
        linked += len(seen)
        for target in set(seen):
            if seen.count(target) > 1:
                offenders.append(f"{path.parent.name} links {target[:8]} {seen.count(target)}x")
    # A warning, not a failure. One link per target is the house rule, and the
    # editor offers every mention against it on purpose; a pull brought Solar
    # Alliance down with repeats World Anvil held, and the deploy that runs this
    # suite refused the code over it on 1 October 2026.
    warn(f"one link per target per article, {linked} links", not offenders,
         "; ".join(offenders[:4]))

    # A mention names the template as World Anvil does, which for Generic is
    # "article" (the value `create_type` gives), not the registry's name.
    known = set(wa_templates.registry()) | {
        wa_templates.create_type(t).lower() for t in wa_templates.registry()}
    bad_type = []
    for path in entities.canon_paths():
        for m in pattern.finditer(path.read_text(encoding="utf-8")):
            if m.group(2).lower() not in known:
                bad_type.append(f"{path.parent.name}: {m.group(2)}")
    warn("every link names a template that exists", not bad_type,
          ", ".join(sorted(set(bad_type))[:4]))


def other_names_are_offered_as_links() -> None:
    """An article named another way in the text is offered, and keeps that name.

    Southmere City is Harborough before 411, and "the line of Ashcombe" means
    Denia Ashcombe; neither was found while only titles were searched. Scratch
    files and a scratch manifest stand in for the corpus.
    """
    print("\nother names")
    import tempfile
    from wa import autolink
    from wa import manifest as wa_manifest

    def uid(n: int) -> str:
        return f"00000000-0000-0000-0000-{n:012d}"

    check("an alternative name loses its quotes and a leading The",
          autolink._other_names('- **Alternative Names:** "The Two-Crowned Nation"')
          == ["Two-Crowned Nation"])
    check("a nickname that is an epithet is left out",
          autolink._other_names("- **Nickname / Alias:** the Vicious") == []
          and autolink._other_names("- **Nickname / Alias:** Max") == ["Max"])

    files = {
        1: ("Harborough", "location", "- **Alternative Name(s):** Southmere City"),
        2: ("Denia Ashcombe", "person", "- **Sex:** Female"),
        3: ("Wei Chu", "person", "- **Ethnicity:** Hanyan"),
        4: ("Savior Pilot", "person", "- **Sex:** Male\n\nA pilot."),
        5: ("Edwin Galloway", "person", ""),
        7: ("Ariel I", "person", "- **Given Name:** Ariel\n- **Maiden Name:** Petrovna"),
        6: ("Malthus Galloway", "person", ""),
        8: ("Eliana I", "person", "- **Given Name:** Eliana\n- **Family Name:** Norland"),
        9: ("Aldwin I", "person", ""),
        10: ("Aldwin II", "person", ""),
        11: ("CPL Tiernan", "person", ""),
    }
    with tempfile.TemporaryDirectory() as scratch:
        rows = {}
        for n, (title, kind, body) in files.items():
            rel = f"a{n}/canon.md"
            (pathlib.Path(scratch) / f"a{n}").mkdir()
            (pathlib.Path(scratch) / rel).write_text(
                f"---\nwa_category: People\n---\n\n## Vital Statistics\n\n{body}\n",
                encoding="utf-8")
            rows[f"a{n}"] = {"wa_id": uid(n), "path": rel}
        found = {title.lower(): [{"title": title, "kind": kind,
                                  "target": f"{kind}:{uid(n)}"}]
                 for n, (title, kind, _) in files.items()}
        was = autolink.REPO, wa_manifest.load
        try:
            autolink.REPO = pathlib.Path(scratch)
            wa_manifest.load = lambda: rows
            aliases = autolink._aliases(found)
        finally:
            autolink.REPO, wa_manifest.load = was

    check("an earlier name is offered for its article",
          [c["title"] for c in aliases.get("southmere city", [])] == ["Harborough"])
    check("so is a surname only one person has",
          [c["title"] for c in aliases.get("ashcombe", [])] == ["Denia Ashcombe"])
    check("but not one two people share",
          "galloway" not in aliases, str(sorted(aliases)))
    check("nor the given name that ends a Hanyan title",
          "chu" not in aliases)
    check("nor a word the corpus uses as an ordinary one",
          "pilot" not in aliases)
    check("someone who married in is found by the name she was born with",
          [c["title"] for c in aliases.get("ariel petrovna", [])] == ["Ariel I"],
          str(sorted(aliases)))
    link = autolink.mention("Southmere City", aliases["southmere city"][0])
    check("and the link keeps the name the text uses",
          link == f"@[Southmere City](location:{uid(1)})", link)

    denia = aliases["ashcombe"][0]
    check("a surname is marked as one", denia.get("surname") is True
          and "surname" not in aliases["southmere city"][0])

    def kin(text: str) -> bool:
        start = text.index("Ashcombe")
        was = set(autolink._ORDINARY)
        try:
            autolink._ORDINARY.clear()
            autolink._ORDINARY.update({"lieutenant"})
            return autolink._kin(text, start, start + len("Ashcombe"), denia)
        finally:
            autolink._ORDINARY.clear()
            autolink._ORDINARY.update(was)

    check("a surname after somebody else's given name is a relative",
          kin("Its mayor is Connor Ashcombe."))
    check("and so is one followed by family, or alone in a list of names",
          kin("the Ashcombe family fled") and kin("- Ambrose\n- Ashcombe\n- Ashbury"))
    check("but one after a rank, her own name, or none is hers",
          not kin("Lieutenant Ashcombe led") and not kin("Denia Ashcombe led")
          and not kin("the line of Ashcombe ended"))

    check("a given name is offered for its article, marked with the family name",
          [(c["title"], c.get("given")) for c in aliases.get("eliana", [])]
          == [("Eliana I", "Norland")], str(aliases.get("eliana")))
    check("one several people share is offered with all of them",
          sorted(c["title"] for c in aliases.get("aldwin", [])) == ["Aldwin I", "Aldwin II"])
    check("but not a rank, a call sign, or the given name a Hanyan title ends on",
          not {"cpl", "savior", "wei", "chu"} & set(aliases), str(sorted(aliases)))

    eliana = aliases["eliana"]

    def named_on(text: str) -> bool:
        end = text.index("Eliana") + len("Eliana")
        return (autolink._named_on(text, end, eliana)
                or autolink._listed_alone(text, end - len("Eliana"), end))

    check("a given name going on into another surname is somebody else",
          named_on("Eliana Ithiel came") and named_on("Eliana III came"))
    check("and so is one alone in a list of names", named_on("- Elise\n- Eliana\n- Emma"))
    check("but one alone, or with her own family name, is hers",
          not named_on("a friend in Eliana, and") and not named_on("Eliana Norland came"))


def a_titles_the_stays_outside_its_link() -> None:
    """A title that opens with "The" is linked without it.

    "the Border War" in the prose came out as "@[The Border War](…)", which
    capitalised the prose's own "the" and pulled it into the link. A made-up
    catalogue stands in for the corpus.
    """
    print("\na title's The")
    from wa import autolink

    war = {"title": "The Border War", "kind": "militaryConflict",
           "target": "militaryConflict:00000000-0000-0000-0000-000000000005"}
    was = autolink._index
    try:
        autolink._index = lambda: {"catalogue": {"the border war": [war]}, "short": set()}
        found = autolink.propose({"History": "It fought in the Border War for decades."})
        cli, _ = autolink.link_field("It fought in the Border War.",
                                     {"the border war": (war["title"], war["target"])},
                                     {"the border war": 1}, set(), set())
    finally:
        autolink._index = was
    check("the finder proposes the name without the prose's the",
          [p["matched"] for p in found] == ["Border War"], str(found))
    linked = autolink.apply({"History": "It fought in the Border War for decades."}, found)
    check("and the link leaves it outside, in its own case",
          linked["History"] == f"It fought in the @[Border War]({war['target']}) for decades.",
          linked["History"])
    check("the command-line linker does the same",
          cli == f"It fought in the @[Border War]({war['target']}).", cli)


def links_typed_by_hand_can_go_anywhere() -> None:
    """Typing `@[` in the editor lists every article, other names included.

    The list is the catalogue the link finder searches, flattened: titles in
    order, then other names, each still saying which article it goes to.
    A made-up catalogue stands in for the corpus.
    """
    print("\nlinks typed by hand")
    from wa import autolink

    harborough = {"title": "Harborough", "kind": "location", "target": "location:3"}
    catalogue = {
        "lowbridge": [{"title": "Lowbridge", "kind": "location", "target": "location:1"}],
        "felicia": [{"title": "Felicia", "kind": "person", "target": "person:4", "detail": "205–298"},
                    {"title": "Felicia", "kind": "person", "target": "person:5", "detail": "561–599"}],
        "harborough": [harborough],
        "southmere city": [{**harborough, "alias": "Southmere City"}],
    }
    was = autolink._index
    try:
        autolink._index = lambda: {"catalogue": catalogue}
        listed = autolink.targets()
    finally:
        autolink._index = was
    check("every article is listed, titles in order and other names after",
          [(t.get("alias") or t["title"]) for t in listed]
          == ["Felicia", "Felicia", "Harborough", "Lowbridge", "Southmere City"],
          str(listed))
    check("an other name still goes to its article",
          listed[-1]["target"] == "location:3" and listed[-1]["title"] == "Harborough")
    check("and people of one title keep what tells them apart",
          [t.get("detail") for t in listed[:2]] == ["205–298", "561–599"])


def people_of_one_title_are_told_apart() -> None:
    """Two people of one title each carry a detail saying which is which.

    The link list showed both Felicias as "Felicia (person)". The detail is the
    first of years, parents, category and opening words that every one of them
    has and that differs between them. Scratch files stand in for the corpus.
    """
    print("\npeople of one title")
    import tempfile
    from wa import autolink
    from wa import lineage as wa_lineage
    from wa import manifest as wa_manifest

    def uid(n: int) -> str:
        return f"00000000-0000-0000-0000-{n:012d}"

    def person(n: int, rows: str, category: str = "People / Norland",
               opening: str = "A princess.") -> dict:
        return {"n": n, "text": f"---\nwa_category: {category}\n---\n\n## Vital Statistics\n\n"
                f"{rows}\n\n## Article Content\n\n{opening}\n"}

    def details(people: list[dict], lineage: dict | None = None) -> list:
        with tempfile.TemporaryDirectory() as scratch:
            rows = {}
            for p in people:
                rel = f"p{p['n']}/canon.md"
                (pathlib.Path(scratch) / f"p{p['n']}").mkdir()
                (pathlib.Path(scratch) / rel).write_text(p["text"], encoding="utf-8")
                rows[f"p{p['n']}"] = {"wa_id": uid(p["n"]), "path": rel}
            held = [{"title": "Mira", "kind": "person", "target": f"person:{uid(p['n'])}"}
                    for p in people]
            was = autolink.REPO, wa_manifest.load, wa_lineage.load
            try:
                autolink.REPO = pathlib.Path(scratch)
                wa_manifest.load = lambda: rows
                wa_lineage.load = lambda: {"people": lineage or {}}
                autolink._tell_apart(held)
            finally:
                autolink.REPO, wa_manifest.load, wa_lineage.load = was
        return [c.get("detail") for c in held]

    check("people with years are told apart by them",
          details([person(1, "- **Year of Birth:** 205\n- **Year of Death:** 298"),
                   person(2, "- **Year of Birth:** 561\n- **Year of Death:** 599")])
          == ["205–298", "561–599"])
    parents = {"p1": {"parents": {"a": {"title": "Ashlynn II"}, "b": {"title": "Corvel I"}}},
               "p2": {"parents": {"a": {"title": "Adrian I"}}}}
    check("with no years, by their parents",
          details([person(1, "- **Sex:** Female"), person(2, "- **Sex:** Male")], parents)
          == ["daughter of Ashlynn II and Corvel I", "son of Adrian I"])
    check("with neither, by their category",
          details([person(1, "- **Sex:** Female", "People / Southmere"),
                   person(2, "- **Sex:** Female", "Legacy of Meridia / Civilians")])
          == ["People / Southmere", "Legacy of Meridia / Civilians"])
    check("and failing that, by how their articles open",
          details([person(1, "- **Sex:** Female", opening="A princess of the old line."),
                   person(2, "- **Sex:** Female", opening="A smuggler.")])
          == ["A princess of the old line.", "A smuggler."])
    held = [{"title": "Norland", "kind": "organization", "target": f"organization:{uid(1)}"},
            {"title": "Norland", "kind": "person", "target": f"person:{uid(2)}"}]
    autolink._tell_apart(held)
    check("one of each template needs no detail", not any("detail" in c for c in held))


def the_editor_proposes_links() -> None:
    """Finding links across a whole article, for the author to accept.

    The catalogue is stood in for, so what is checked is the rule and not
    whatever the world holds today.
    """
    print("\nproposing links")
    from wa import autolink

    def uid(n: int) -> str:
        return f"00000000-0000-0000-0000-{n:012d}"

    def art(title: str, kind: str, n: int) -> dict:
        return {"title": title, "kind": kind, "target": f"{kind}:{uid(n)}"}

    stood_in = {
        "catalogue": {
            "norland": [art("Norland", "organization", 1), art("Norland", "person", 2)],
            "eastmarch": [art("Eastmarch", "organization", 3)],
            "wei li akira": [art("Wei Li Akira", "person", 4)],
            "akira": [art("Akira", "person", 5)],
            "human": [art("Human", "species", 6)],
        },
        "short": {"akira"},
    }
    fields = {
        "History": "Eastmarch rose. Eastmarch fell. Wei Li Akira ruled, and Akira after. "
                   "Norland grew, to extend human knowledge.",
        "Author's Notes": "Eastmarch again.",
    }
    was = autolink._index
    try:
        autolink._index = lambda: stood_in
        first = autolink.propose(fields)
        every = autolink.propose(fields, every=True)
        named = {p["matched"]: p for p in first}
        check("the first mention of each name is proposed, once",
              [p["matched"] for p in first] == ["Eastmarch", "Wei Li Akira", "Akira", "Norland"],
              str([p["matched"] for p in first]))
        check("a name inside a longer one, and a lower-case word, are not",
              sum(p["matched"] == "Akira" for p in first) == 1
              and "human" not in named, str(list(named)))
        check("Author Notes is not linked", all(p["field"] == "History" for p in first))
        check("a name two articles share comes with both, and no choice made",
              named["Akira"]["target"] is None
              and {c["title"] for c in named["Akira"]["choices"]} == {"Akira", "Wei Li Akira"})
        check("unless one reading is the preferred one, which can still be changed",
              named["Norland"]["target"]["kind"] == "organization"
              and len(named["Norland"]["choices"]) == 2)
        check("every mention, when asked, marks the ones after the first",
              [(p["matched"], p["repeat"]) for p in every if p["matched"] == "Eastmarch"]
              == [("Eastmarch", False), ("Eastmarch", True)], str(every)[:200])

        already = {"Intro": f"See @[Eastmarch](organization:{uid(3)}).", **fields}
        check("a name the article already links is not proposed again",
              "Eastmarch" not in [p["matched"] for p in autolink.propose(already)])
        check("nor does an article link to itself",
              "Eastmarch" not in [p["matched"] for p in autolink.propose(fields, own=uid(3))])

        eastmarch, akira = named["Eastmarch"], dict(named["Akira"])
        akira["target"] = art("Wei Li Akira", "person", 4)
        done = autolink.apply(fields, [eastmarch, akira])
        check("accepted links go in, and only the changed field comes back",
              list(done) == ["History"]
              and done["History"].startswith(f"@[Eastmarch](organization:{uid(3)}) rose."),
              str(done)[:120])
        check("a short form keeps the words the prose used",
              f"and @[Akira](person:{uid(4)}) after" in done["History"], done["History"])

        # The command-line pass, which once missed a camelCase kind and wrapped
        # each nation's link to The Bastion Wars inside a second one.
        held = f"Norland fought in @[The Bastion Wars](militaryConflict:{uid(7)})."
        lowered = "the bastion wars"
        again, linked = autolink.link_field(
            held, {lowered: ("The Bastion Wars", f"militaryConflict:{uid(7)}")},
            {lowered: 1}, set(), set())
        check("a run leaves an existing camelCase link alone",
              again == held and not linked, again)

        moved = {**fields, "History": "Edited since. " + fields["History"]}
        try:
            autolink.apply(moved, [eastmarch])
            check("text that moved since the links were found is refused", False)
        except ValueError:
            check("text that moved since the links were found is refused", True)
        try:
            autolink.apply(fields, [named["Akira"]])
            check("a link with no article chosen is refused", False)
        except ValueError:
            check("a link with no article chosen is refused", True)
    finally:
        autolink._index = was

    titles_follow_the_site()


def titles_follow_the_site() -> None:
    """A title changed on the site is found under its new name.

    The article cache holds the title an article had when it was last pushed or
    pulled, and a rename moves neither. The link search reads the world's own
    title list over it, so this builds both in a scratch folder.
    """
    import json
    import tempfile

    from wa import autolink
    from wa import titles as wa_titles

    ident = "00000000-0000-0000-0000-00000000aaaa"
    with tempfile.TemporaryDirectory() as scratch:
        folder = pathlib.Path(scratch) / "articles"
        folder.mkdir()
        (folder / f"{ident}.json").write_text(json.dumps(
            {"id": ident, "title": "Selftest Old Name", "templateType": "location"}),
            encoding="utf-8")
        was = (autolink.CACHE, wa_titles.PATH)
        try:
            autolink.CACHE = folder
            wa_titles.PATH = pathlib.Path(scratch) / "_titles.json"
            check("with no title list the cached title is used",
                  "selftest old name" in autolink._catalogue())
            wa_titles.save({ident: "Selftest New Name"})
            found = autolink._catalogue()
            check("a title the site lists now wins over the cached one",
                  "selftest new name" in found and "selftest old name" not in found,
                  ", ".join(found))
            check("the target is still the article",
                  found.get("selftest new name", [{}])[0].get("target") == f"location:{ident}")

            # A rename pushed from here lands in the saved copy first; the list,
            # read up to five minutes before, still has the old title. Wei Li
            # Zhen was offered as "Wei Li" that way after his rename was pushed.
            import os as _os
            import time as _t
            copy = folder / f"{ident}.json"
            copy.write_text(json.dumps({"id": ident, "title": "Selftest Pushed Name",
                                        "templateType": "location"}), encoding="utf-8")
            later = _t.time() + 60
            _os.utime(copy, (later, later))
            found = autolink._catalogue()
            check("a copy saved after the list was read wins over the list",
                  "selftest pushed name" in found and "selftest new name" not in found,
                  ", ".join(found))
            # Put the copy back as it was: older than the list, under its old title.
            copy.write_text(json.dumps({"id": ident, "title": "Selftest Old Name",
                                        "templateType": "location"}), encoding="utf-8")
            earlier = _t.time() - 120
            _os.utime(copy, (earlier, earlier))
            check("a list read a moment ago is fresh and one never read is not",
                  wa_titles.age() is not None and wa_titles.age() < 5)
            wa_titles.PATH = pathlib.Path(scratch) / "_none.json"
            check("a list never read has no age", wa_titles.age() is None)

            rows = [
                {"slug": "one", "title": "Shen-Dao", "wa_id": "a"},
                {"slug": "two", "title": "Same Name", "wa_id": "b"},
                {"slug": "three", "title": "Only Here", "wa_id": "c"},
                {"slug": "four", "title": "No  Id  Held", "wa_id": ""},
                {"slug": "five", "title": "Pvt Hampton", "wa_id": "e"},
            ]
            site = {"a": "Shen'Da-o", "b": "Same Name", "e": "PVT Hampton"}
            found = {d["slug"]: d for d in wa_titles.differing(rows, site)}
            check("a title that differs is listed with both versions",
                  found.get("one") == {"slug": "one", "wa_id": "a",
                                       "file": "Shen-Dao", "site": "Shen'Da-o"})
            check("a case-only difference is listed too", "five" in found)
            check("equal titles, and articles the site list does not name, are not",
                  "two" not in found and "three" not in found and "four" not in found)

            # A sidebar link is named and found by the same title. Norland's
            # Notable Members came back as "Haverly; Haverly" after one Haverly
            # was renamed, from titles saved inside Norland's own copy.
            import time as _time
            from wa import sidebar as wa_sidebar
            wa_titles.PATH = pathlib.Path(scratch) / "_titles.json"
            wa_titles.save({ident: "Selftest New Name"})
            check("the list's title wins over a copy saved before it was read",
                  wa_titles.newest(ident, "Selftest Old Name", 0.0) == "Selftest New Name")
            check("and a copy fetched after it, such as a push's, wins over the list",
                  wa_titles.newest(ident, "Pushed Name", _time.time() + 60) == "Pushed Name")
            sidebar_was = wa_sidebar.CACHE
            try:
                wa_sidebar.CACHE = folder
                wa_sidebar.forget()
                keys = {title for (_, title) in wa_sidebar._titles()}
                check("a sidebar row finds the article by its listed title",
                      "selftest new name" in keys and "selftest old name" not in keys,
                      ", ".join(sorted(keys)))
            finally:
                wa_sidebar.CACHE = sidebar_was
                wa_sidebar.forget()
        finally:
            autolink.CACHE, wa_titles.PATH = was


def mention_handling_holds() -> None:
    """Generating, folding and stripping cross-links, which rewrite canon."""
    print("\nmentions")
    from wa import autolink as wa_autolink
    from wa import mentions as wa_mentions

    index, counts = wa_autolink.build_index()
    check("the index knows the corpus", len(index) > 50, f"{len(index)} titles")
    ambiguous = [t for t, n in counts.items() if n > 1]
    check("a title two articles share is counted as such",
          all(counts[t] > 1 for t in ambiguous), str(ambiguous[:3]))

    check("a lower-case match is not a title",
          wa_autolink.capitalised("Norland") and not wa_autolink.capitalised("norland"))

    # A mention already in the text must never be linked again from inside.
    text = "See @[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090) there."
    spans = wa_autolink.protected_spans(text)
    inside = text.index("Norland", 3)
    check("text already inside a mention is protected",
          any(a <= inside < b for a, b in spans), str(spans))

    # Folding a mention back in only ever touches publishable fields, so the
    # labels it walks are exactly the ones a push would send.
    check("folding walks the publishable fields and no others",
          wa_mentions.labels_for("person") == wa_templates.publishable("person"))

    check("a possessive stays outside the link",
          wa_mentions.core("Aldwin's") == "Aldwin"
          and wa_mentions.core("Norland") == "Norland",
          wa_mentions.core("Aldwin's"))

    for word, expect in (("Norland's", ("", "Norland", "'s")),
                         ("(Eastmarch)", ("(", "Eastmarch", ")")),
                         ("Westerra", ("", "Westerra", ""))):
        check(f"punctuation splits off {word}",
              wa_mentions.split_edges(word) == expect,
              str(wa_mentions.split_edges(word)))

    linked = "A @[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090) here."
    check("stripping a mention leaves its words",
          wa_mentions.strip_mentions(linked) == "A Norland here.",
          wa_mentions.strip_mentions(linked))
    check("a mention is found with its id and type",
          [m[2:] for m in wa_mentions.site_mentions(linked)]
          == [("Norland", "organization", "69b90ae9-8c19-4ba3-b664-87ddde110090")],
          str(wa_mentions.site_mentions(linked)))
