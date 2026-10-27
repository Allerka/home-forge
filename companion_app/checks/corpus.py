"""The files themselves: what resolves, what saves, and what stays put.

Saving is the operation run most often and the one with least room to be
wrong, because it writes over the author's own words. The check that matters
here is that saving a field back unchanged leaves the file exactly as it was.
"""

from __future__ import annotations

import collections
import json
import pathlib
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check, pick, put_back, warn  # noqa: E402


def every_entity_resolves() -> None:
    print("\nentities")
    reg = wa_templates.registry()
    rows = entities.listing()
    check("the corpus is discoverable", len(rows) > 100, f"{len(rows)} entities")
    unresolved = [e.slug for e in rows if e.template.lower() not in reg]
    warn("every entity resolves to a template", not unresolved, str(unresolved))
    seen: dict[str, str] = {}
    clashes = []
    for e in rows:
        if e.wa_id:
            if e.wa_id in seen:
                clashes.append(f"{e.slug} and {seen[e.wa_id]}")
            seen[e.wa_id] = e.slug
    check("no two entities claim one World Anvil article", not clashes, str(clashes))

    # Prose sitting outside any `## Field` heading belongs to no World Anvil
    # field, so the editor shows the article as empty and a push sends none of
    # it. A stub carries a title and a seeded note and no prose, which is why
    # the threshold is 400 characters rather than any text at all.
    uncompiled = []
    for path in entities.canon_paths():
        text = path.read_text(encoding="utf-8")
        body = text.split("---", 2)[-1]
        if len(body.strip()) > 400 and "\n## " not in body:
            uncompiled.append(path.parent.name)
    # Text with no better home goes under Article Content, which publishes.
    # This reported rather than failed while there was a backlog nobody could
    # clear in one sitting; there is none now, so it is enforced.
    check("no prose sits outside a field", not uncompiled, ", ".join(uncompiled))


def resolution_rules_hold() -> None:
    """The rules that decide what a sidebar row links to."""
    print("\nsidebar resolution")
    from wa import sidebar as wa_sidebar

    def field(template, label):
        return next(f for f in wa_templates.fields(template, "sidebar")
                    if f.label == label)

    # A title carrying a separator resolves whole rather than being split into
    # parts that name nothing. Druids/Druidism is one article.
    whole = field("person", "Affiliated Organizations, Extended")
    try:
        found = wa_sidebar.resolve_many(whole, "Druids/Druidism")
        check("a slash inside a title does not split it",
              len(found) == 1 and found[0]["title"] == "Druids/Druidism")
    except wa_sidebar.Unresolved as exc:
        check("a slash inside a title does not split it", False, str(exc)[:90])

    # A Location field takes a Settlement, which is how Eastmarch's capital holds
    # Ironhold, and refuses something of the wrong class.
    capital = field("organization", "Capital")
    try:
        wa_sidebar.resolve(capital, "Ironhold", "organization")
        check("a Location field accepts a Settlement article", True)
    except wa_sidebar.Unresolved as exc:
        check("a Location field accepts a Settlement article", False, str(exc)[:90])

    refused = 0
    for template, label, value in (
        ("settlement", "Type", "Abbey"),            # a landmark type
        ("organization", "Type", "City"),           # a location type
        ("settlement", "Type", "Nothing By This Name"),
    ):
        try:
            wa_sidebar.resolve(field(template, label), value, template)
        except wa_sidebar.Unresolved:
            refused += 1
    check("a type off this template's own list is refused", refused == 3,
          f"{3 - refused} got through")

    # A drop-down value outside a complete list never reaches a payload.
    severity, _, _ = wa_sidebar.choice_problem("formation", "veterancy", "Green")
    check("a value off a complete drop-down is refused", severity == "refuse", severity)
    _, _, sent = wa_sidebar.choice_problem("formation", "veterancy", "veteran")
    check("a drop-down value is sent in the editor's own spelling",
          sent == "Veteran", repr(sent))

    composed = "[b]Symbol:[/b] An owl[br][b]Population:[/b] 10m"
    check("a composed panel is safe to rewrite", wa_sidebar.panel_is_composed(composed))
    hand_written = [
        "[img:6049015]",
        "Some prose the author wrote.",
        "[articleblock:5cf03242-625f-4b92-9f08-9b40d1f7ef20]",
        composed + "[br][img:6049015]",
    ]
    check("a panel holding anything else is left alone",
          not any(wa_sidebar.panel_is_composed(v) for v in hand_written))


def every_entity_not_one_of_them() -> None:
    """The same questions, asked of all 148 rather than of Rivermouth.

    Most of what is checked above is checked against one article that happened
    to be convenient. A rule that holds for Rivermouth and fails for the fifty-six
    Norland stubs is not a rule, and the corpus is small enough to ask all of
    them in a second.
    """
    print("\nevery entity, not one of them")
    from wa import push as wa_push
    from wa import sidebar as wa_sidebar

    opened, no_template, stray_label, invented, unsafe_panel = 0, [], [], [], []
    for entity in entities.listing():
        path = entities.find(entity.slug)
        template = entity.template
        try:
            detail = entities.detail_at(path)
        except Exception as exc:  # noqa: BLE001 - the point is that none do
            no_template.append(f"{entity.slug}: {type(exc).__name__}")
            continue
        opened += 1

        # Every field the editor offers belongs to the template it claims.
        keys = {f.key for f in wa_templates.fields(template)}
        stray_label += [f"{entity.slug}.{f['label']}" for f in detail["fields"]
                        if f["key"] not in keys]

        # Hard rule: a push never sends a key the template does not have.
        # A wrong key the API accepts is worse than an error.
        invented += [f"{entity.slug}.{key}" for key in wa_push.local_fields(path)
                     if key not in keys]

        # A block holding anything this tool did not compose is the author's,
        # and a plan that offers to overwrite one would be a plan to lose it.
        plan = wa_sidebar.sidebar_plan(path, template)
        if plan["panel"] and plan["panel"]["text"]:
            if not wa_sidebar.panel_is_composed(plan["panel"]["text"]):
                unsafe_panel.append(entity.slug)

    check(f"every entity opens in the editor, {opened} of them",
          not no_template, ", ".join(no_template[:3]))
    check("every field it offers belongs to that entity's template",
          not stray_label, ", ".join(stray_label[:3]))
    check("and a push would send no key the template does not have",
          not invented, ", ".join(invented[:3]))
    check("every composed panel is something this tool could compose again",
          not unsafe_panel, ", ".join(unsafe_panel[:3]))


def searching_and_listing_hold() -> None:
    print("\nsearch and listing")
    found = entities.search("Norland")
    check("search finds a word the corpus certainly holds",
          found["results"], f"{len(found['results'])} hits")
    kinds = {hit["kind"] for hit in found["results"]}
    check("every hit is one of the three kinds",
          kinds <= {"entity", "origin", "reference"}, str(kinds))
    check("an entity hit can be opened",
          all(h["slug"] for h in found["results"] if h["kind"] == "entity"))

    nothing = entities.search("qwertyuiopasdfgh")
    check("a word nothing holds returns nothing", not nothing["results"])

    options = entities.folder_options()
    check("every folder offered exists",
          all((REPO / row["folder"]).is_dir() for row in options["folders"]),
          str([r["folder"] for r in options["folders"]
               if not (REPO / r["folder"]).is_dir()][:3]))

    paths = {c["path"] for c in entities.categories()}
    warn("every category path is unique",
          len(paths) == len(entities.categories()))

    # The list groups by the World Anvil category, so the summary has to carry
    # it, and a category the world does not have would file an article into a
    # heading of its own with nothing else in it.
    # Compared with the file itself: the category tree is the author's, and
    # naming a path here broke the check each time they refiled somebody.
    filed = pick("read a category from", lambda e: bool(e.category))
    if filed:
        path = entities.find(filed.slug)
        written = next(line.split(":", 1)[1].strip()
                       for line in path.read_text(encoding="utf-8").splitlines()
                       if line.startswith("wa_category:"))
        check("a summary carries the article's category",
              entities.summarise(path).category == written,
              f"{entities.summarise(path).category} against {written}")
    # A file can name a category before World Anvil has it: one the publish
    # page has not been asked to make yet, or one made on another machine
    # since this one last read the world's categories. Either way it is the
    # author's filing, not the code, so it warns and never fails a deploy.
    unknown: dict[str, list[str]] = {}
    for e in entities.listing():
        if e.category and e.category not in paths:
            unknown.setdefault(e.category, []).append(e.title)
    warn("every category an article is filed under is on this machine's list "
         "of World Anvil categories", not unknown,
         "; ".join(f"{cat} ({', '.join(sorted(titles)[:4])}"
                   f"{', …' if len(titles) > 4 else ''})"
                   for cat, titles in sorted(unknown.items()))
         + ". Either not made yet (the publish page offers to make it) or made "
           "on another machine since this one read the categories")
    check("slugify strips punctuation and case",
          entities.slugify("Shen'Da-o's Temple!") == "shenda-os-temple",
          entities.slugify("Shen'Da-o's Temple!"))


def saving_is_lossless() -> None:
    print("\nsaving a field leaves the file as it found it")
    body_fails, sidebar_fails, checked_body, checked_sidebar = [], [], 0, 0

    # Every probe writes to a file someone wrote by hand, so the restore sits in
    # a finally. A read that failed part way through once left "Probe." in an
    # article, which is the corpus damage this whole file exists to prevent.
    for path in entities.canon_paths():
        slug = path.parent.name
        before = path.read_bytes()
        detail = entities.detail(slug)
        values = {f["label"]: f["value"] for f in detail["fields"]}

        try:
            if any(v.strip() for v in values.values()):
                checked_body += 1
                entities.rewrite(slug, values)
                if path.read_bytes() != before:
                    body_fails.append(slug)
                else:
                    label = next(k for k, v in values.items() if v.strip())
                    entities.rewrite(slug, {label: values[label] + "\n\nProbe."})
                    got = next(f for f in entities.detail(slug)["fields"]
                               if f["label"] == label)["value"]
                    entities.rewrite(slug, {label: values[label]})
                    if not got.endswith("Probe.") or path.read_bytes() != before:
                        body_fails.append(slug)

            if detail["sidebar"]:
                checked_sidebar += 1
                entities.rewrite_sidebar(slug, detail["sidebar"])
                if path.read_bytes() != before:
                    sidebar_fails.append(slug)
        finally:
            put_back(path, before, rebuild=True)

    check(f"body fields, {checked_body} entities", not body_fails,
          ", ".join(body_fails[:5]))
    check(f"sidebar rows, {checked_sidebar} entities", not sidebar_fails,
          ", ".join(sidebar_fails[:5]))

    # The loop above only reaches an entity that already has rows. Writing the
    # first one opens the block, and on a file with no field sections to open
    # it above — a seeded stub, 48 of them — that used to find nowhere to put
    # it and return as though it had saved.
    probe = [{"label": "Selftest", "value": "probe"}]
    opened, lost = 0, []
    for path in entities.canon_paths():
        slug = path.parent.name
        if entities.detail(slug)["sidebar"]:
            continue
        before = path.read_bytes()
        opened += 1
        try:
            entities.rewrite_sidebar(slug, probe)
            if entities.detail(slug)["sidebar"] != probe:
                lost.append(slug)
        finally:
            put_back(path, before)
    check(f"the first row on an entity with no block, {opened} entities",
          not lost, ", ".join(lost[:5]))

    # Emptying a field is something a person can mean, and for a long time it
    # was the one edit the tool threw away: the save returned as though it had
    # worked, the box refilled itself, and a push went on reporting that every
    # field matched while the site kept the text.
    from wa import push as wa_push

    def a_body_field(slug: str) -> dict:
        return next(f for f in entities.detail(slug)["fields"]
                    if f["section"] == "body" and f["value"].strip())

    full = pick("empty a field of", lambda e: bool(a_body_field(e.slug)))
    if full:
        slug, path = full.slug, entities.find(full.slug)
        field = a_body_field(slug)
        label, key, held = field["label"], field["key"], field["value"]
        before = path.read_bytes()
        try:
            entities.rewrite(slug, {label: ""})
            shown = next(f for f in entities.detail(slug)["fields"]
                         if f["label"] == label)["value"]
            text = path.read_text(encoding="utf-8")
            check("a field can be emptied", not shown.strip() and f"## {label}" in text,
                  f"{slug}: {label}")
            # The heading stays: that is what says the field exists and is
            # empty, and it is the difference between clearing a field and
            # never having filled it here.
            check("and a push sends the emptiness rather than skipping it",
                  wa_push.local_fields(path).get(key) == "",
                  repr(wa_push.local_fields(path).get(key)))
            entities.rewrite(slug, {label: held})
            check("and putting it back leaves the file as it was",
                  path.read_bytes() == before, f"{slug}: {label}")
        finally:
            put_back(path, before, rebuild=True)

    # A field the file never carried says nothing about the site's copy, so it
    # stays out of the comparison and a push leaves that field alone.
    def publishable_keys(e) -> set[str]:  # noqa: ANN001
        return set(wa_templates.publishable(e.template).values())

    sparse = pick("leave a field out of", lambda e: set(wa_push.local_fields(
        entities.find(e.slug))) < publishable_keys(e))
    if sparse:
        keys = set(wa_push.local_fields(entities.find(sparse.slug)))
        check("a heading the file does not carry is not sent as empty",
              keys < publishable_keys(sparse),
              f"{sparse.slug}: {len(keys)} of {len(publishable_keys(sparse))}")

    # Which labels a template composes is read from the corpus and cached, and
    # the cache was only dropped by a push. Saving the first row of a kind
    # changed nothing about what the sidebar offered until a restart. The row
    # is one no person carries yet, whichever that is today: Religious makeup
    # was named here, and would have failed the day a person was given one.
    from wa import sidebar as wa_sidebar
    was_offered = set(wa_sidebar._panel_labels_in_use().get("person", ()))
    unused = sorted(set(wa_sidebar.PANEL_LABELS) - was_offered)
    person = pick("save a sidebar row on", template="person")
    if person and not unused:
        warn("a panel label no person carries yet", False,
             "every one is in use, so this was skipped")
    elif person:
        slug, path = person.slug, entities.find(person.slug)
        before = path.read_bytes()
        try:
            held = entities.detail(slug)["sidebar"]
            entities.rewrite_sidebar(slug, held + [{"label": unused[0], "value": "probe"}])
            now = set(wa_sidebar._panel_labels_in_use().get("person", ()))
            check("a row just saved reaches the sidebar without a restart",
                  now - was_offered == {unused[0]}, str(sorted(now)))
        finally:
            put_back(path, before)
            entities.rebuild(path.parent)
            wa_sidebar.forget_corpus()
        check("and taking it away puts the offer back",
              set(wa_sidebar._panel_labels_in_use().get("person", ())) == was_offered)

    # The plan and the manifest row are both worked out once per version of a
    # file. A save has to be seen through both, or the article list would go on
    # reporting what the file held before.
    from wa import manifest as wa_manifest
    if person:
        slug, path = person.slug, entities.find(person.slug)
        before = path.read_bytes()
        quiet = wa_manifest.describe(path)["hash"]
        try:
            held = entities.detail(slug)["sidebar"]
            entities.rewrite_sidebar(slug, held + [{"label": "Eyes", "value": "probe"}])
            check("a saved file is hashed again rather than remembered",
                  wa_manifest.describe(path)["hash"] != quiet)
        finally:
            put_back(path, before)
            entities.rebuild(path.parent)
            wa_sidebar.forget_corpus()
        check("and undoing the save brings the hash back",
              wa_manifest.describe(path)["hash"] == quiet)

    # A body field with nowhere to go is refused rather than dropped.
    slug = entities.canon_paths()[0].parent.name
    before = entities.find(slug).read_bytes()
    try:
        entities.rewrite(slug, {"Not A Field On Any Template": "text"})
        check("a field the template does not have is refused", False, "it was allowed")
    except ValueError:
        check("a field the template does not have is refused", True)
    finally:
        put_back(entities.find(slug), before)


def entity_lifecycle_holds() -> None:
    """Create, rename and delete, on a scratch entity cleaned up after.

    These write to the corpus, so the check ends by asserting the folder is
    gone. A failure part way through leaves it behind, which is loud rather
    than silent.
    """
    print("\ncreating, renaming and deleting")
    slug = "selftest-scratch-entity"
    folder = "meridia/events"
    made = None
    try:
        made = entities.create_entity("Selftest Scratch Entity", "militaryConflict",
                                      folder, "post-fall")
        path = entities.find(made["entity"]["slug"])
        check("a new entity lands where it was asked to",
              path.parent.name == slug and folder in str(path.parent).replace("\\", "/"),
              str(path))
        check("it carries no wa_id until it is created on the site",
              not made["entity"]["wa_id"])
        check("its fields come from the template",
              len(made["fields"]) > 3, f"{len(made['fields'])} fields")

        # A second entity of the same name must not quietly land on the first.
        try:
            entities.create_entity("Selftest Scratch Entity", "militaryConflict",
                                   folder, "post-fall")
            check("a duplicate name is refused", False, "it was allowed")
        except ValueError:
            check("a duplicate name is refused", True)

        # A new entity is filed where the rest of its folder is filed, which is
        # what a person means by choosing a folder. It is a suggestion the
        # dialog shows rather than something written in quietly: `persons`
        # splits three ways and its largest share is the royal lineage.
        rows = {row["folder"]: row for row in entities.folder_options()["folders"]}
        check("a folder suggests the category its entities use",
              rows["starverse/dark-host"]["category"] == "The Dark Host"
              and rows["starverse/dark-host"]["categoryShare"] == 1.0,
              str(rows["starverse/dark-host"].get("category")))
        shares = [row["categoryShare"] for row in rows.values() if row["count"]]
        check("and reports how far the folder agrees with itself",
              bool(shares) and all(0 < share <= 1 for share in shares),
              str(sorted(shares)[:3]))
        mixed = [name for name, row in rows.items() if row["count"] and row["categoryShare"] < 1]
        warn("some folder splits across categories, to show a share below 100%",
             bool(mixed), "every folder agrees with itself")
        check("a folder holding nothing suggests nothing",
              all(row["category"] == "" for row in rows.values() if row["count"] == 0))

        filed = entities.create_entity("Selftest Filed Entity", "militaryConflict",
                                       folder, "post-fall", "Events")
        check("a new entity carries the category it was given",
              filed["frontmatter"].get("wa_category") == "Events",
              str(filed["frontmatter"].get("wa_category")))
        entities.remove(filed["entity"]["slug"])
        bare = entities.create_entity("Selftest Unfiled Entity", "militaryConflict",
                                      folder, "post-fall")
        check("and none where none was given",
              "wa_category" not in bare["frontmatter"])
        entities.remove(bare["entity"]["slug"])

        # An entity folder sits two levels down, which is where the corpus is
        # read from. `is_dir` was the whole check, and it passes for `..`.
        for bad in ("..", "../..", "meridia", "meridia/events/bastion-wars"):
            try:
                entities.create_entity("Selftest Elsewhere", "militaryConflict",
                                       bad, "post-fall")
                check(f"a file cannot be written to {bad!r}", False, "it was allowed")
            except ValueError:
                check(f"a file cannot be written to {bad!r}", True)

        risk = entities.removal_risk(slug)
        check("removal reports what it would cost",
              risk["files"] and risk["folder"].endswith(slug), str(risk.get("folder")))

        renamed = entities.rename(slug, "Selftest Renamed", "selftest-renamed")
        check("renaming moves the folder and the title",
              renamed["entity"]["slug"] == "selftest-renamed"
              and renamed["entity"]["title"] == "Selftest Renamed")
        slug = "selftest-renamed"

        for bad, why in (({"era": "sideways"}, "an era off the list"),
                         ({"status": "invented"}, "a status off the list")):
            try:
                entities.set_frontmatter(slug, bad)
                check(f"{why} is refused", False, "it was allowed")
            except ValueError:
                check(f"{why} is refused", True)

        entities.set_frontmatter(slug, {"wa_category": "Events"})
        front = entities.detail(slug)["frontmatter"]
        check("frontmatter takes a value", front.get("wa_category") == "Events",
              str(front.get("wa_category")))
        entities.set_frontmatter(slug, {"wa_category": ""})
        front = entities.detail(slug)["frontmatter"]
        check("an empty value removes the key", "wa_category" not in front,
              str(front.get("wa_category")))

        # The .bbcode is derived from canon, so a field save has to carry it
        # along. Left behind, `wa_bbcode check` reports drift on an entity
        # whose live article is already correct, which reads as a push that
        # did not take.
        entities.rewrite(slug, {"Article Content": "Scratch body."})
        copy = REPO / folder / slug / "wa-article.bbcode"
        check("an entity with no publishing copy is not given one",
              not copy.exists(), str(copy))

        entities.W.write(copy, entities.W.regenerate(REPO / folder / slug)[0])
        entities.rewrite(slug, {"Article Content": "Scratch body, revised."})
        check("a field save regenerates the publishing copy",
              "Scratch body, revised." in copy.read_text(encoding="utf-8"))

        entities.remove(slug)
        check("deleting takes the folder with it",
              not (REPO / folder / slug).exists())
        slug = None
    finally:
        for leftover in ("selftest-scratch-entity", "selftest-renamed"):
            stray = REPO / folder / leftover
            if stray.exists():
                import shutil
                shutil.rmtree(stray)
                check(f"scratch folder {leftover} was left behind", False, str(stray))


def creating_and_filing_hold() -> None:
    print("\ncreate payload and filing")
    from wa import create as wa_create
    from api import publish

    # Written here rather than read from Eastmarch: the check is of the reading,
    # and the author's frontmatter is theirs to change.
    canon = "---\nentity: x\ntype: nation\nwa_template: organization\n---\n\n# X\n"
    check("a frontmatter value is read back",
          wa_create.frontmatter_value(canon, "type") == "nation",
          str(wa_create.frontmatter_value(canon, "type")))
    check("a key that is absent reads as nothing",
          wa_create.frontmatter_value(canon, "not_a_key") is None)

    # The id of a newly created article is the one thing that cannot be worked
    # out again: without it in the file, the next press makes a second article
    # on the site. It used to be written by replacing whichever of two keys came
    # first, and a file carrying neither lost the id with no error.
    shapes = {
        "the usual frontmatter": "---\nentity: x\nstatus: draft\nwa_template: organization\n---\n\n# X\n",
        "no wa_template line": "---\nentity: x\nstatus: draft\n---\n\n# X\n",
        "neither key": "---\nentity: x\nera: post-fall\n---\n\n# X\n",
        "an id already there": "---\nentity: x\nwa_id: old\nwa_template: organization\n---\n\n# X\n",
    }
    missed = [name for name, text in shapes.items()
              if entities._frontmatter(publish._with_wa_id(text, "NEW")).get("wa_id") != "NEW"]
    check("a new article's id reaches the frontmatter whatever shape it is in",
          not missed, ", ".join(missed))
    check("and it goes above wa_template, where the corpus keeps it",
          publish._with_wa_id(shapes["the usual frontmatter"], "NEW").index("wa_id:")
          < publish._with_wa_id(shapes["the usual frontmatter"], "NEW").index("wa_template:"))

    # A create names its template in a case-sensitive string the API rejects if
    # it is wrong. Every article on the site reports the value it was made with,
    # so the mapping is checkable for each template in use without creating one.
    import json
    reported = {}
    for cached in (HERE / "schemas" / "articles").glob("*.json"):
        try:
            value = json.loads(cached.read_text(encoding="utf-8")).get("templateType")
        except (OSError, json.JSONDecodeError):
            continue
        if value:
            reported.setdefault(value.lower(), value)
    wrong = [f"{name}: sends {wa_templates.create_type(name)!r}, site says {reported[name.lower()]!r}"
             for name in wa_templates.registry()
             if name.lower() in reported
             and wa_templates.create_type(name) != reported[name.lower()]]
    check(f"the create value matches the site for {len(reported)} templates",
          not wrong, "; ".join(wrong[:3]))

    # A file made for it, saying nothing about how it goes out. Bastion Wars was
    # used, and would have failed the day the public/private switch wrote its
    # state into it; the point is what happens when the file says nothing.
    import tempfile
    with tempfile.TemporaryDirectory() as scratch:
        made = pathlib.Path(scratch) / "selftest-conflict" / "canon.md"
        made.parent.mkdir()
        made.write_text("---\nentity: selftest-conflict\nwa_template: militaryConflict\n"
                        "---\n\n# Selftest Conflict\n", encoding="utf-8")
        payload = wa_create.build_payload(made, "502ff6e8-1055-4223-bf20-6cff5e2d49db")
    check("a create names its world and template",
          payload.get("world", {}).get("id") and payload.get("templateType"),
          str(payload.get("templateType")))
    check("a create is private until the author says otherwise",
          payload.get("state") == "private", str(payload.get("state")))
    check("the template value is the camelCase the API wants",
          payload["templateType"] == "militaryConflict", payload["templateType"])

    # Taken from the tree as it stands, which is the author's filing and
    # moves: a title two categories share, such as Norland under Eastland and
    # under People.
    known = publish._category_by_path()
    shared = collections.Counter(c["title"] for c in known.values())
    twice = sorted(t for t, n in shared.items() if n > 1)
    deep = max(sorted(known), key=lambda p: p.count(" / "))
    found = publish.resolve_category(deep)
    check("a category resolves by its full path", found["id"], deep)
    refused = [("Nowhere At All", "a category that does not exist")]
    if twice:
        refused.insert(0, (twice[0], "a title two categories share"))
    for name, why in refused:
        try:
            publish.resolve_category(name)
            check(f"{why} is refused", False, "it resolved")
        except publish.PublishError:
            check(f"{why} is refused", True)

    from wa import categories as wa_categories
    tracked = next(e for e in entities.listing() if e.wa_id)
    check("an article's category reads back as a path",
          isinstance(wa_categories.live_category(tracked.wa_id), (str, type(None))))


def every_row_names_something() -> None:
    """No Vital Statistics row in the corpus names a field that does not exist.

    The labels in docs/TEMPLATES.md were transcribed rather than read off the
    editor, and 52 of them were wrong: `currency` is Official Currency on the
    site, not Currency, and a settlement's `person` is Ruler / Owner, not
    Owner/Ruler. Every row carrying the old wording resolved to nothing and was
    reported as the author's problem to solve.
    """
    print("\nevery row reaches a field")
    from wa import sidebar as wa_sidebar

    stranded = []
    for entity in entities.listing():
        plan = wa_sidebar.sidebar_plan(entities.find(entity.slug), entity.template)
        stranded += [f"{entity.slug}: {label}" for label in plan["unknown"]]
    check("no row names a field the template does not have", not stranded,
          "; ".join(stranded[:6]))


def a_template_can_be_changed_before_publishing() -> None:
    """The wrong template, chosen at creation, put right without starting over.

    Marlene was made a Settlement and meant to be a Person. `type` in the
    frontmatter is a label and moved nothing, and `wa_template` was not
    editable, so the only way out was deleting her. Run on scratch entities,
    removed afterwards.
    """
    print("\nchanging a template")
    made: list[str] = []
    try:
        entities.create_entity("Selftest Template Probe", "settlement", "meridia/cities")
        made.append("selftest-template-probe")
        # Through `type`, the way the panel saves it: a type naming a
        # template makes it that template.
        done = entities.set_frontmatter("selftest-template-probe", {"type": "person"})
        front = done["frontmatter"]
        check("a type naming a template makes an unpublished entity that template",
              front.get("wa_template") == "person" and front.get("type") == "person"
              and done["entity"]["template"] == "person"
              and any(f["label"] == "Body Features" for f in done["fields"])
              and not any(f["label"] == "Demographics" for f in done["fields"]),
              str(front))
        check("and it moves to the folder that template's articles are in",
              (done["retemplated"] or {}).get("moved")
              == {"from": "meridia/cities", "to": "meridia/persons"}
              and done["entity"]["path"].startswith("meridia/persons/"),
              str(done["retemplated"]))
        again = entities.set_frontmatter("selftest-template-probe", {"type": "character"})
        check("a type that maps to the template it already has changes nothing else",
              again["retemplated"] is None and again["frontmatter"]["type"] == "character"
              and again["entity"]["template"] == "person", str(again["retemplated"]))

        # Writing under a heading the new template has no field for would be
        # stranded where nothing publishes it.
        entities.create_entity("Selftest Template Stranded", "settlement", "meridia/cities")
        made.append("selftest-template-stranded")
        entities.rewrite("selftest-template-stranded", {"Demographics": "Some writing."})
        try:
            entities.set_frontmatter("selftest-template-stranded", {"type": "person"})
            check("writing the new template has no field for is not stranded", False,
                  "it was changed")
        except ValueError as exc:
            check("writing the new template has no field for is not stranded",
                  "Demographics" in str(exc), str(exc))
        left = entities.detail("selftest-template-stranded")
        check("and the refused one is left as it was, type included",
              left["entity"]["template"] == "settlement"
              and left["frontmatter"].get("type") == "settlement",
              str(left["frontmatter"]))
    finally:
        for slug in made:
            try:
                entities.remove(slug)
            except Exception:  # noqa: BLE001 - cleanup of a scratch entity
                pass

    # On World Anvil the template is the site's, and nothing here has been
    # checked to change it there. `type` stays a label, which is checked
    # without writing: the refusal below is what saving it would reach.
    published = next(e for e in entities.listing() if e.wa_id)
    try:
        entities.change_template(published.slug, "species" if published.template != "species"
                                 else "person")
        check("one already on World Anvil is refused", False, "it was changed")
    except ValueError as exc:
        check("one already on World Anvil is refused, and says where it changes",
              "World Anvil" in str(exc), str(exc))
    # And its type is fixed: the refusal comes before anything is written.
    before = entities.find(published.slug).read_bytes()
    try:
        entities.set_frontmatter(published.slug, {"type": "something else"})
        check("a published entity's type is not taken", False, "it was saved")
    except ValueError as exc:
        check("a published entity's type is not taken, and says why",
              "World Anvil" in str(exc)
              and entities.find(published.slug).read_bytes() == before, str(exc))
    left = [e.slug for e in entities.listing() if e.slug.startswith("selftest-template")]
    check("and the scratch entities are gone", not left, ", ".join(left))


def a_frontmatter_save_regenerates_the_copy() -> None:
    """The publishing copy carries the frontmatter in its header, so saving
    the frontmatter regenerates it. It did not, and SAS Rampart's copy stayed
    filed under a category its canon had left. Run on a real entity with a
    copy, and put back."""
    print("\na frontmatter save and the publishing copy")
    held = next(e for e in entities.listing()
                if (entities.find(e.slug).parent / "wa-article.bbcode").is_file()
                and e.category)
    canon = entities.find(held.slug)
    copy = canon.parent / "wa-article.bbcode"
    before_canon, before_copy = canon.read_bytes(), copy.read_bytes()
    try:
        entities.set_frontmatter(held.slug, {"wa_category": held.category + " / Selftest Probe"})
        check("saving the frontmatter carries it into the publishing copy",
              f"wa_category: {held.category} / Selftest Probe" in copy.read_text(encoding="utf-8"),
              held.slug)
    finally:
        put_back(canon, before_canon)
        put_back(copy, before_copy)
    check("and both are as they were", canon.read_bytes() == before_canon
          and copy.read_bytes() == before_copy)
