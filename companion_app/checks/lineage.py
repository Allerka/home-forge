"""Parents, and the children and co-parents worked out from them.

World Anvil stores exactly one relation, the parent link on the child.
Everything else the family panel shows is derived from one reading of the
whole corpus, so these check the derivation rather than the reading.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import entities  # noqa: E402

from wa import templates as wa_templates  # noqa: E402

from .report import _raises, check, put_back, warn  # noqa: E402


def the_parents_are_read_from_the_article() -> None:
    """The parent links World Anvil returns, turned into something to show.

    These are not template fields and are not on the editor's field list, so
    nothing here knew they existed until an article showed a spouse the app
    could not account for. They are set in the character relationships panel,
    which also holds spouses, siblings and children — and none of those three
    is in the API response at any granularity, so parents are the whole of what
    can be read.

    Fabricated articles rather than live ones: this suite has no credentials.
    """
    print("\nthe parents an article carries")
    from api import publish

    known = [e for e in entities.listing() if e.wa_id][:2]
    link = lambda wid, title: {"id": wid, "title": title, "slug": None}  # noqa: E731

    found = publish.relatives({
        "parentBiological1": link(known[0].wa_id, known[0].title),
        "parentBiological2": link("not-an-entity-here", "Someone Else"),
    })
    check("both parents are read", len(found) == 2, str(found)[:90])
    check("one that is an entity here is given its slug",
          found[0]["slug"] == known[0].slug, str(found[0]))
    check("and one that is not has none, rather than a wrong one",
          found[1]["slug"] is None and found[1]["title"] == "Someone Else",
          str(found[1]))

    check("an article with no parents carries none", publish.relatives({}) == [])
    check("every kind of parent the article can hold is read",
          len(publish.relatives({k: link(known[0].wa_id, "X")
                                 for k in publish.PARENT_FIELDS})) == 5)

    # World Anvil sends null for a parent that is not set, and has sent an
    # empty object where a link was cleared. Neither is a parent.
    for empty in ({"parentBiological1": None}, {"parentBiological1": {}},
                  {"parentBiological1": {"title": "No id"}},
                  {"parentBiological1": "a string"}):
        if publish.relatives(empty):
            check(f"an unset parent is not a parent: {empty}", False, "it was read")
            break
    else:
        check("an unset parent is not a parent, in any of its four shapes", True)

    # The adoptive and surrogate fields are labelled apart, because a reader
    # seeing four names under one word would take them all for the same thing.
    labels = {v for v in publish.PARENT_FIELDS.values()}
    check("adoptive and surrogate parents are labelled apart",
          labels == {"Parent", "Adoptive parent", "Surrogate parent"}, str(labels))

    # Setting one is refused on every count that can be settled without asking
    # World Anvil, so a bad request never becomes a write.
    person = next(e for e in entities.listing() if e.wa_id)
    refusals = {
        "a field that is not a parent":
            {"parentOfSomething": person.slug},
        "an entity that does not exist":
            {"parentBiological1": "no-such-entity-here"},
        "an article as its own parent":
            {"parentBiological1": person.slug},
    }
    missed = []
    for what, wanted in refusals.items():
        try:
            publish.set_parents(person.slug, wanted)
            missed.append(what)
        except publish.PublishError:
            pass
        except Exception as exc:                           # noqa: BLE001
            missed.append(f"{what} ({type(exc).__name__})")
    check("a parent that cannot be set is refused before anything is sent",
          not missed, "went through: " + ", ".join(missed))

    # Naming nothing is refused too, and refused without a request: answering
    # it would mean reading the article to report what the caller already had.
    # This suite has no credentials and must not need any.
    try:
        publish.set_parents(person.slug, {})
        check("naming no parent at all is refused", False, "it went through")
    except publish.PublishError as exc:
        check("naming no parent at all is refused", "no parent was named" in str(exc),
              str(exc)[:60])


def the_lineage_is_derived_from_one_reading() -> None:
    """Children and co-parents, worked out rather than fetched.

    World Anvil stores one relation: the parent link, on the child's article.
    Children are that same fact from the other end and co-parents are the pair
    who share one, and the API returns neither at any granularity. Both fall
    out of a reading of everybody's parents, which is what makes the cache
    worth keeping.

    Fabricated people here, not the corpus: the shapes matter more than the
    figures, and this suite has no credentials to read the real ones with.
    """
    print("\nthe lineage, worked out from the parents")
    from wa import lineage as wa_lineage

    made = {
        "read": "2026-09-21 21:42:55",
        "people": {
            "mother": {"title": "Mother", "wa_id": "m", "parents": {}},
            "father": {"title": "Father", "wa_id": "f", "parents": {}},
            "other": {"title": "Other", "wa_id": "o", "parents": {}},
            "eldest": {"title": "Eldest", "wa_id": "1", "parents": {
                "parentBiological1": {"wa_id": "m", "title": "Mother", "slug": "mother"},
                "parentBiological2": {"wa_id": "f", "title": "Father", "slug": "father"},
            }},
            "second": {"title": "Second", "wa_id": "2", "parents": {
                "parentBiological1": {"wa_id": "m", "title": "Mother", "slug": "mother"},
                "parentBiological2": {"wa_id": "f", "title": "Father", "slug": "father"},
            }},
            "half": {"title": "Half", "wa_id": "3", "parents": {
                "parentBiological1": {"wa_id": "m", "title": "Mother", "slug": "mother"},
                "parentBiological2": {"wa_id": "o", "title": "Other", "slug": "other"},
            }},
            "adopted": {"title": "Adopted", "wa_id": "4", "parents": {
                "parentAdopting1": {"wa_id": "o", "title": "Other", "slug": "other"},
            }},
            "stranger": {"title": "Stranger", "wa_id": "5", "parents": {
                "parentBiological1": {"wa_id": "zz", "title": "Not Here", "slug": None},
            }},
        },
    }
    out = wa_lineage.survey(made)

    check("children are the parent links read backwards",
          out["children"]["mother"] == ["Eldest", "Half", "Second"]
          or sorted(out["children"]["mother"]) == ["eldest", "half", "second"],
          str(out["children"].get("mother")))
    check("an adoptive parent counts as a parent for children",
          out["children"].get("other") == ["adopted", "half"],
          str(out["children"].get("other")))

    couples = {tuple(sorted((slug, p["slug"]))) for slug, ps in out["coParents"].items()
               for p in ps}
    check("two people who share a child are a couple",
          couples == {("father", "mother"), ("mother", "other")}, str(sorted(couples)))
    shared = next(p for p in out["coParents"]["mother"] if p["slug"] == "father")
    check("and the children they share are counted",
          shared["children"] == ["eldest", "second"], str(shared))

    # Somebody with children by two people gets two partnerships, each holding
    # only its own children. Miranda II is the corpus's case: two husbands and
    # three children between them.
    both = {p["slug"]: p["children"] for p in out["coParents"]["mother"]}
    check("children by two people make two partnerships, not one",
          both == {"father": ["eldest", "second"], "other": ["half"]}, str(both))

    # An adoption alone is not a marriage. Only the two biological slots pair
    # people up, or every adopted child would invent a couple.
    adoptive = {p["slug"] for p in out["coParents"].get("other", [])}
    check("an adoptive parent is not made somebody's partner by it",
          "father" not in adoptive, str(adoptive))

    check("a parent outside the corpus is left out rather than guessed at",
          "stranger" not in out["children"] and
          not any("Not Here" in str(p) for p in out["coParents"].values()))
    check("the counts describe the reading",
          out["counts"] == {"people": 8, "withParents": 5,
                            "withChildren": 3, "couples": 2},
          str(out["counts"]))

    one = wa_lineage.about("mother", made)
    check("one person's view carries titles, not just slugs",
          [c["title"] for c in one["children"]] == ["Eldest", "Half", "Second"],
          str(one["children"]))
    check("and says when the reading was taken", one["read"] == made["read"])

    check("a corpus nobody has read yet is empty rather than broken",
          wa_lineage.survey({"read": None, "people": {}})["counts"]["people"] == 0)


def a_marriage_is_kept_in_the_corpus() -> None:
    """Spouses, which World Anvil will not give back.

    The editor's relationships panel sets them and the API returns none at any
    granularity — 205 distinct keys on a Person article and the only relational
    ones are the five parent slots. Children are the parent links read
    backwards and siblings are a shared parent, so both survive the round trip.
    A spouse is neither derivable nor sent, which is why a couple with no
    children between them is invisible to anything reading the API.

    So the corpus holds it, in frontmatter, and these check the reading of it.
    Written against a scratch entity and put back, like everything else here
    that touches a file.
    """
    print("\na marriage")
    from wa import spouses as wa_spouses

    check("a list is written the way the corpus already writes one",
          wa_spouses.render(["malla-i", "adrian-ii"]) == "[malla-i, adrian-ii]",
          wa_spouses.render(["malla-i", "adrian-ii"]))
    check("and an empty one removes the key rather than leaving a blank",
          wa_spouses.render([]) == "" and wa_spouses.render([" "]) == "")
    check("a name given twice is held once",
          wa_spouses.render(["a", "a", "b"]) == "[a, b]")
    check("what is written reads back as what went in",
          wa_spouses._named(wa_spouses.render(["malla-i", "adrian-ii"]))
          == ["malla-i", "adrian-ii"])
    check("an empty key names nobody",
          wa_spouses._named("") == [] and wa_spouses._named("[]") == [])

    # The corpus as it stands, before anything here writes to it.
    was = wa_spouses.survey()
    warn("every spouse named is an entity that exists",
          not was["unknown"], str(was["unknown"])[:90])

    # Two people with no marriage recorded on either side, whoever they are
    # today. Adrian II and Malla I were named, and recording either one's
    # real marriage would have failed every check below.
    single = [e for e in entities.listing()
              if e.template == "person" and e.slug not in was["of"]
              and e.slug not in was["declared"]]
    if len(single) < 2:
        warn("two people with no marriage recorded", False,
             "the corpus has fewer than two, so this was skipped")
        return
    husband, wife = single[0], single[1]
    probe = entities.find(husband.slug)
    before = probe.read_bytes()
    try:
        base = wa_spouses.survey()

        wa_spouses.set_for(husband.slug, [wife.slug])
        now = wa_spouses.survey()
        check("a marriage named on one article is read from both ends",
              [s["slug"] for s in now["of"].get(husband.slug, [])] == [wife.slug]
              and [s["slug"] for s in now["of"].get(wife.slug, [])] == [husband.slug],
              str(now["of"].get(wife.slug)))
        check("and only the article named holds the key",
              wife.slug not in now["declared"], str(now["declared"])[:90])
        check("the other side carries a title, not just a slug",
              (now["of"][wife.slug][0]["title"] or "") == husband.title,
              str(now["of"][wife.slug]))
        check("the couple is counted once, not twice",
              now["couples"] == base["couples"] + 1,
              f'{base["couples"]} -> {now["couples"]}')

        check("nobody can be married to themselves",
              _raises(lambda: wa_spouses.set_for(husband.slug, [husband.slug]),
                      "married to themselves"))
        check("and a name that is not an entity is refused before it is written",
              _raises(lambda: wa_spouses.set_for(husband.slug, ["no-such-person"]),
                      "no entity named"))

        wa_spouses.set_for(husband.slug, [])
        check("clearing it takes the key out again",
              husband.slug not in wa_spouses.survey()["declared"])
    finally:
        put_back(probe, before)
    check("and the file is as it was found", probe.read_bytes() == before)

    # It must never reach World Anvil. There is nowhere for it to go, and a
    # payload carrying a key no template declares is taken with a 200 and
    # dropped without a word, so a push that tried would look like it worked.
    keys = {f.key for f in wa_templates.registry()["person"]}
    check("no template declares it, so no payload can carry it",
          "spouses" not in keys and "spouse" not in keys)


def queued_parent_links_go_out_once() -> None:
    """A lineage's parent links, queued until both articles reach the site.

    Built on a scratch queue and a pretend site: this suite has no credentials,
    and the real queue belongs to the author. A link already in place leaves the
    queue unsent, one naming somebody else stays and is reported, and an empty
    slot is written and then leaves.
    """
    print("\nparent links queued for the site")
    import json
    import tempfile
    from api import publish

    people = [e for e in entities.listing() if e.wa_id and e.template.lower() == "person"][:4]
    if len(people) < 4:
        warn("the queue has four people on World Anvil to try it with", False)
        return
    parent, held, other, empty = people
    queue = {held.slug: {"parentBiological1": parent.slug},
             other.slug: {"parentBiological1": parent.slug},
             empty.slug: {"parentBiological1": parent.slug},
             "no-such-entity-here": {"parentBiological1": parent.slug}}
    live = {held.wa_id: {"parentBiological1": {"id": parent.wa_id}},
            other.wa_id: {"parentBiological1": {"id": "somebody-else"}},
            empty.wa_id: {}}

    class _Site:
        THROTTLE = 0

    sent = []
    saved = (publish.PENDING_PARENTS, publish._push_module, publish._cache,
             publish.set_parents, publish.commit_paths)
    with tempfile.TemporaryDirectory() as scratch:
        publish.PENDING_PARENTS = pathlib.Path(scratch) / "pending-parents.json"
        publish.PENDING_PARENTS.write_text(json.dumps(queue), encoding="utf-8")
        publish._push_module = lambda: _Site()
        publish._cache = lambda _m, wa_id: live[wa_id]
        publish.set_parents = lambda slug, wanted: sent.append((slug, wanted)) or {"verified": True}
        publish.commit_paths = lambda *a, **k: {"committed": False, "reason": "scratch"}
        try:
            survey = publish.pending_parents()
            result = publish.apply_pending_parents()
            left = json.loads(publish.PENDING_PARENTS.read_text(encoding="utf-8"))
        finally:
            (publish.PENDING_PARENTS, publish._push_module, publish._cache,
             publish.set_parents, publish.commit_paths) = saved

    check("a link to an article the corpus lacks is counted missing",
          survey["missing"] == 1 and survey["ready"] == 3, str({k: survey[k] for k in ("ready", "missing")}))
    check("only the empty slot is written",
          sent == [(empty.slug, {"parentBiological1": parent.slug})], str(sent))
    check("a parent already in place is taken off unsent",
          [r["slug"] for r in result["already"]] == [held.slug])
    check("a slot naming somebody else is left alone and reported",
          [r["slug"] for r in result["conflicts"]] == [other.slug])
    check("the queue keeps only what has not landed",
          set(left) == {other.slug, "no-such-entity-here"}, str(sorted(left)))
