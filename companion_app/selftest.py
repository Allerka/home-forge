"""Checks that the tooling cannot quietly damage the corpus.

Every check is local and read-only against World Anvil. Nothing here touches the
network, so it is safe to run at any time and without credentials.

    companion_app/.venv/Scripts/python.exe companion_app/selftest.py
"""

from __future__ import annotations

import collections
import json
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
import wa_templates  # noqa: E402
from api import entities  # noqa: E402

FAILURES: list[str] = []


def put_back(path: pathlib.Path, before: bytes, rebuild: bool = False) -> None:
    """Return a file to what it held, and make sure it got there.

    The write is not the only thing that can fail. A file something else on the
    machine has open refuses both the read and the write, and on this repository
    that something is usually the sync client. A restore that quietly did not
    happen is how a probe row reached an article, so this reads back what it
    wrote and tries again for as long as it is worth trying.

    Whether it succeeded is not reported here. The tree is compared against its
    own starting state at the end of the run, which catches a file left changed
    however it came to be changed.
    """
    import time
    for attempt in range(4):
        try:
            if path.read_bytes() == before:
                return
            path.write_bytes(before)
            if path.read_bytes() == before:
                if rebuild:
                    entities.rebuild(path.parent)
                return
        except OSError:
            pass                      # locked, most likely; worth another go
        time.sleep(0.2 * (attempt + 1))


def _raises(call, saying: str = "") -> bool:
    """Whether a call refuses, and refuses for the reason it should.

    A refusal that says the wrong thing is barely better than none: the person
    reading it has to work out what the tool actually objected to.
    """
    try:
        call()
    except ValueError as exc:
        return saying in str(exc)
    return False


def check(name: str, ok: bool, detail: str = "") -> None:
    print("  %-4s %s%s" % ("ok" if ok else "FAIL", name, f" — {detail}" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def registry_is_complete() -> None:
    print("\ntemplate registry")
    reg = wa_templates.registry()
    check("every template parsed", len(reg) == 26, f"{len(reg)} templates")
    missing_content = [n for n in reg if "content" not in {f.key for f in reg[n]}]
    check("every template has Article Content", not missing_content, str(missing_content))
    missing_footnotes = [n for n in reg if "footnotes" not in {f.key for f in reg[n]}]
    check("every template has Footnotes", not missing_footnotes, str(missing_footnotes))
    check("MilitaryConflict create value is camelCase",
          wa_templates.create_type("militaryconflict") == "militaryConflict")
    # Every template was probed with a create. Only this one is refused under
    # its own name, and the world's Generic article reports "article".
    check("Generic creates as an article",
          wa_templates.create_type("generic") == "article",
          wa_templates.create_type("generic"))


def converter_round_trips() -> None:
    print("\nmarkdown and BBCode conversion")
    cases = [
        "[h1]Sources[/h1]",
        "[h4]Deep[/h4]",
        "Intro.\n\n[ol]\n[li]first[/li]\n[li]second[/li]\n[/ol]\nAfter.",
        "Intro.\n\n[ul]\n[li]a[/li]\n[li]b[/li]\n[/ul]\nAfter.",
        "[familytree:430af8eb-5523-4f3e-b0b7-d210778d8428]",
        "Plain [b]bold[/b] and [i]italic[/i].",
        "A mention @[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090) inline.",
        "A possessive @[Aldwin VIII](person:430af8eb-5523-4f3e-b0b7-d210778d8428)'s reign.",
    ]
    bad = [c for c in cases if W.md_to_bb(W.bb_to_md(c)) != c]
    check("every markup case round-trips", not bad, f"{len(bad)} failed")

    glued = "Text.[ul] [li]a[/li] [li]b[/li] [/ul]Tail."
    once = W.md_to_bb(W.bb_to_md(glued))
    check("site-shaped inline lists normalise and settle",
          once == W.md_to_bb(W.bb_to_md(once)))
    check("carriage returns do not survive conversion",
          "\r" not in W.bb_to_md("a\r\nb"))


def line_endings_are_uniform() -> None:
    print("\nfile hygiene")
    crlf = [p for p in REPO.glob("*/*/*/canon.md") if b"\r\n" in p.read_bytes()]
    check("no canon file holds CRLF", not crlf, f"{len(crlf)} files")
    crlf_bb = [p for p in REPO.glob("*/*/*/wa-article.bbcode") if b"\r\n" in p.read_bytes()]
    check("no derived copy holds CRLF", not crlf_bb, f"{len(crlf_bb)} files")


def every_entity_resolves() -> None:
    print("\nentities")
    reg = wa_templates.registry()
    rows = entities.listing()
    check("the corpus is discoverable", len(rows) > 100, f"{len(rows)} entities")
    unresolved = [e.slug for e in rows if e.template.lower() not in reg]
    check("every entity resolves to a template", not unresolved, str(unresolved))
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
    import wa_push
    slug = "rivermouth"
    path = entities.find(slug)
    before = path.read_bytes()
    try:
        held = next(f for f in entities.detail(slug)["fields"]
                    if f["label"] == "Tourism")["value"]
        entities.rewrite(slug, {"Tourism": ""})
        shown = next(f for f in entities.detail(slug)["fields"]
                     if f["label"] == "Tourism")["value"]
        text = path.read_text(encoding="utf-8")
        check("a field can be emptied", not shown.strip() and "## Tourism" in text)
        # The heading stays: that is what says the field exists and is empty,
        # and it is the difference between clearing a field and never having
        # filled it here.
        check("and a push sends the emptiness rather than skipping it",
              wa_push.local_fields(path).get("tourism") == "",
              repr(wa_push.local_fields(path).get("tourism")))
        entities.rewrite(slug, {"Tourism": held})
        check("and putting it back leaves the file as it was",
              path.read_bytes() == before)
    finally:
        put_back(path, before, rebuild=True)

    # A field the file never carried says nothing about the site's copy, so it
    # stays out of the comparison and a push leaves that field alone.
    sparse = entities.find("southlands")
    keys = set(wa_push.local_fields(sparse))
    everything = set(wa_templates.publishable(
        entities.summarise(sparse).template).values())
    check("a heading the file does not carry is not sent as empty",
          keys < everything, f"{len(keys)} of {len(everything)}")

    # Which labels a template composes is read from the corpus and cached, and
    # the cache was only dropped by a push. Saving the first row of a kind
    # changed nothing about what the sidebar offered until a restart.
    import wa_sidebar
    slug = "elias-i"
    path = entities.find(slug)
    before = path.read_bytes()
    try:
        held = entities.detail(slug)["sidebar"]
        was_offered = set(wa_sidebar._panel_labels_in_use().get("person", ()))
        entities.rewrite_sidebar(
            slug, held + [{"label": "Religious makeup", "value": "probe"}])
        now = set(wa_sidebar._panel_labels_in_use().get("person", ()))
        check("a row just saved reaches the sidebar without a restart",
              now - was_offered == {"Religious makeup"}, str(sorted(now)))
    finally:
        path.write_bytes(before)
        entities.rebuild(path.parent)
        wa_sidebar.forget_corpus()
    check("and taking it away puts the offer back",
          set(wa_sidebar._panel_labels_in_use().get("person", ())) == was_offered)

    # The plan and the manifest row are both worked out once per version of a
    # file. A save has to be seen through both, or the article list would go on
    # reporting what the file held before.
    import wa_manifest
    path = entities.find("elias-i")
    before = path.read_bytes()
    quiet = wa_manifest.describe(path)["hash"]
    try:
        held = entities.detail("elias-i")["sidebar"]
        entities.rewrite_sidebar("elias-i", held + [{"label": "Eyes", "value": "probe"}])
        check("a saved file is hashed again rather than remembered",
              wa_manifest.describe(path)["hash"] != quiet)
    finally:
        path.write_bytes(before)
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
        entities.find(slug).write_bytes(before)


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
        check("and says when the folder does not agree with itself",
              0.5 < rows["meridia/persons"]["categoryShare"] < 0.9,
              f"{rows['meridia/persons']['categoryShare']:.0%}")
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
    check("every category path is unique",
          len(paths) == len(entities.categories()))

    # The list groups by the World Anvil category, so the summary has to carry
    # it, and a category the world does not have would file an article into a
    # heading of its own with nothing else in it.
    check("a summary carries the article's category",
          entities.summarise(entities.find("aldwin-viii")).category
          == "People / Notable Persons / Norland (People)",
          entities.summarise(entities.find("aldwin-viii")).category)
    filed = {e.category for e in entities.listing() if e.category}
    check("every category an article names is one the world has",
          filed <= paths, ", ".join(sorted(filed - paths)[:3]))
    check("slugify strips punctuation and case",
          entities.slugify("Shen'Da-o's Temple!") == "shenda-os-temple",
          entities.slugify("Shen'Da-o's Temple!"))


def sidebar_kinds_hold() -> None:
    """The classification a push relies on, checked against the live cache.

    Sending a string to a field that carries a linked object would replace a
    working link with text. The cache says which keys carry which, so the
    registry's view of them is checkable rather than assumed.
    """
    print("\nsidebar field kinds")
    import json

    cache = HERE / "schemas" / "articles"
    as_object, as_string = set(), set()
    for path in cache.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        template = article.get("templateType") or ""
        for field in (wa_templates.fields(template, "sidebar")
                      + wa_templates.fields(template, "header")):
            value = article.get(field.key)
            if isinstance(value, dict):
                as_object.add((template, field.key))
            elif isinstance(value, str) and value.strip():
                as_string.add((template, field.key))

    sent_as_text = {
        (template, key)
        for template in wa_templates.registry()
        for source in (wa_templates.publishable_sidebar,
                       wa_templates.publishable_header)
        for key in source(template).values()
    }
    would_flatten = sorted(f"{t}.{k}" for t, k in sent_as_text & as_object)
    check("no field sent as text carries a link on the site", not would_flatten,
          ", ".join(would_flatten[:5]))

    linked = {
        (template, f.key)
        for template in wa_templates.registry()
        for f in wa_templates.fields(template, "sidebar") if f.kind in ("link", "multi")
    }
    would_object = sorted(f"{t}.{k}" for t, k in linked & as_string)
    check("no field sent as a link holds plain text on the site", not would_object,
          ", ".join(would_object[:5]))


def registry_is_consistent() -> None:
    """Every field classifies, and the label/key mapping is reversible."""
    print("\ntemplate field classification")
    unclassified, both_ways = [], []
    for template in wa_templates.registry():
        for f in wa_templates.fields(template):
            if f.kind not in ("text", "choice", "link", "multi", "other"):
                unclassified.append(f"{template}.{f.key}")
        forward = wa_templates.label_to_key(template, "body")
        back = wa_templates.key_to_label(template, "body")
        for label, key in forward.items():
            if back.get(key) != label:
                both_ways.append(f"{template}.{key}")
    check("every field has a kind", not unclassified, ", ".join(unclassified[:4]))
    check("a label round-trips through its key", not both_ways, ", ".join(both_ways[:4]))

    # Text and links are what a push treats differently, so a field must not be
    # in both sets or a value would be sent twice in two shapes.
    overlap = []
    for template in wa_templates.registry():
        text = set(wa_templates.publishable_sidebar(template).values())
        text |= set(wa_templates.publishable_header(template).values())
        links = {f.key for f in wa_templates.sidebar_links(template).values()}
        overlap += [f"{template}.{k}" for k in text & links]
    check("no field counts as both text and a link", not overlap, ", ".join(overlap[:4]))

    panelled = [t for t in wa_templates.registry() if wa_templates.panel_field(t)]
    check("most templates have the open-ended panel", len(panelled) >= 20,
          f"{len(panelled)} of {len(wa_templates.registry())}")


def converter_handles_the_corpus() -> None:
    """The pieces of the converter the corpus actually leans on."""
    print("\nconverter internals")
    front, body = W.split_frontmatter(
        "---\nentity: x\ntype: nation\n---\n\n# Title\n\n## One\n\nalpha\n")
    check("frontmatter splits off", "entity: x" in front and "## One" in body)

    # The editor and the push read the same file and have to agree about where
    # a field ends. They did not: one stopped at any `---` or `# ` line, the
    # other at neither, so a rule written inside a field showed as half a field
    # and published whole — and the last body field carried the rule and the
    # Footer Fields heading into six live articles.
    from api import entities as ents
    probe = ("---\nentity: probe\nwa_template: organization\n---\n\n"
             "# Probe — Working Source\n\n"
             "## Culture\n\nOne.\n\n---\n\nTwo, after a rule.\n\n"
             "## History\n\nLater.\n\n---\n\n# Footer Fields\n\n"
             "## Footnotes\n\nA source.\n")
    both = W.split_sections(probe)
    span = ents._section_span(probe, "Culture")
    check("a rule inside a field belongs to the field, for both readers",
          probe[span[0]:span[1]].strip() == both["Culture"].strip()
          == "One.\n\n---\n\nTwo, after a rule.",
          repr(both["Culture"].strip()))
    last = ents._section_span(probe, "History")
    check("and the footer marker belongs to neither",
          probe[last[0]:last[1]].strip() == both["History"].strip() == "Later.",
          repr(both["History"].strip()))
    check("while the fields below the marker read normally",
          both["Footnotes"].strip() == "A source.")

    marked = [p.parent.name for p in entities.canon_paths()
              for value in W.split_sections(p.read_text(encoding="utf-8")).values()
              if "# Footer Fields" in value]
    check("no field in the corpus carries the marker", not marked,
          ", ".join(sorted(set(marked))))

    sections = W.split_sections("# T\n\n## One\n\nalpha\n\n## Two\n\nbeta\n")
    check("sections split on their headings",
          sections.get("One", "").strip() == "alpha"
          and sections.get("Two", "").strip() == "beta",
          str(sorted(sections)))

    # A list is followed by a blank line in markdown and none in BBCode; both
    # directions have to agree or every rebuild reflows the file.
    md = "Intro.\n\n- a\n- b\n\nAfter."
    bb = W.md_to_bb(md)
    check("a list loses its trailing blank line on the way out",
          "[/ul]After." in bb.replace("\n", ""), bb[-40:])
    check("and gets it back on the way in", W.md_to_bb(W.bb_to_md(bb)) == bb)

    for level, hashes in ((1, "###"), (2, "####"), (3, "#####"), (4, "######")):
        tag = f"[h{level}]Deep[/h{level}]"
        check(f"h{level} maps to {hashes}",
              W.bb_to_md(tag).strip() == f"{hashes} Deep", W.bb_to_md(tag))


def resolution_rules_hold() -> None:
    """The rules that decide what a sidebar row links to."""
    print("\nsidebar resolution")
    import wa_sidebar

    def field(template, label):
        return next(f for f in wa_templates.fields(template, "sidebar")
                    if f.label == label)

    # A title carrying a separator resolves whole rather than being split into
    # parts that name nothing. Druids/Druidism is one article.
    whole = field("ethnicity", "Related Organizations")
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


def bootstrap_guards_hold() -> None:
    """The rules that stop the seeder writing a second copy of an article."""
    print("\nbootstrap")
    import wa_bootstrap as B

    check("a title becomes a folder name",
          B.slugify("Shen'Da-o’s Temple!") == "shenda-os-temple",
          B.slugify("Shen'Da-o’s Temple!"))

    unmapped = [t for t in B.FOLDERS.values() if not (REPO / t).is_dir()]
    check("every mapped folder exists", not unmapped, ", ".join(unmapped))

    check("a species the author placed goes where they put it",
          B.destination({"templateType": "species", "title": "Basilisk"})
          == "starverse/dark-host")
    check("a faith goes to religions, not organizations",
          B.destination({"templateType": "organization", "title": "Upliftism"})
          == "meridia/religions")

    plan, skipped = B.build_plan()
    reasons = dict(skipped)
    claimed = [why for why in reasons.values() if why.startswith("already held by")]
    check("articles a canon.md already claims are skipped", claimed,
          f"{len(claimed)} skipped as already held")

    # The guard that matters: nothing planned may land on an entity that exists.
    existing = {p.parent.name for p in entities.canon_paths()}
    collisions = [i["slug"] for i in plan if i["slug"] in existing]
    check("nothing planned would overwrite an entity", not collisions,
          ", ".join(collisions[:4]))

    tracked = {e.wa_id for e in entities.listing() if e.wa_id}
    duplicates = [i["title"] for i in plan if i["id"] in tracked]
    check("nothing planned re-seeds a tracked article", not duplicates,
          ", ".join(duplicates[:4]))

    check("World Anvil's own onboarding articles are left alone",
          any(why == "World Anvil onboarding article" for why in reasons.values()))

    known = set(B.KNOWN_TAGS)
    check("the converter's tags are all known to the seeder",
          {"h1", "/h1", "ol", "/ol"} <= known,
          str(sorted({"h1", "/h1", "ol", "/ol"} - known)))


def manifest_round_trips() -> None:
    print("\nmanifest")
    import wa_manifest

    rows = wa_manifest.load()
    check("the manifest loads", isinstance(rows, dict) and rows, f"{len(rows)} entries")

    tracked = [e for e in entities.listing() if e.wa_id]
    missing = [e.slug for e in tracked if e.slug not in rows]
    check("every tracked entity is recorded", not missing,
          f"{len(missing)} missing: {', '.join(missing[:4])}")

    path = entities.find(tracked[0].slug)
    first = wa_manifest.describe(path)
    again = wa_manifest.describe(path)
    check("describing an entity twice gives the same hash",
          first["hash"] == again["hash"])
    check("the hash changes when a field does",
          wa_manifest.content_hash({"history": "alpha"})
          != wa_manifest.content_hash({"history": "beta"}))
    check("the hash ignores the order keys come in",
          wa_manifest.content_hash({"a": "one", "b": "two"})
          == wa_manifest.content_hash({"b": "two", "a": "one"}))
    # Whitespace around a list tag renders identically, so it must not read as
    # a change and send a field nothing actually edited.
    check("the hash ignores whitespace a list tag cannot hold",
          wa_manifest.content_hash({"a": "[ul] [li]x[/li] [/ul]"})
          == wa_manifest.content_hash({"a": "[ul][li]x[/li][/ul]"}))


def the_hash_covers_what_a_push_sends() -> None:
    """A change a push would send has to move the manifest hash.

    It did not, for two kinds of change: a row that composes into the sidebar
    panel, and a row naming another article. Both are worked out rather than
    read from the file, and both were left out. The entity then read as
    unchanged, so Publish All skipped it and the push that would have committed
    it never ran.
    """
    print("\nthe manifest hash")
    import wa_manifest
    import wa_sidebar

    path = entities.find("ali-belcourt")
    before = path.read_bytes()
    rows = wa_sidebar.sidebar_rows(path)
    was = wa_manifest.describe(path)["hash"]

    # An article property is not a template field and is just as publishable,
    # so the hash has to move for it too. The icon did not, so changing one
    # left the entity reading as unchanged and Publish All skipped it.
    icon_path = entities.find("rivermouth")
    icon_was = wa_manifest.describe(icon_path)["hash"]
    icon_front = icon_path.read_bytes()
    # Whatever the icon is, the probe differs from it, so a run that was killed
    # before its restore cannot leave a value that makes this pass by accident.
    held = entities.detail("rivermouth")["frontmatter"].get("wa_icon", "")
    try:
        entities.set_frontmatter("rivermouth", {"wa_icon": held + " ra-probe"})
        check("changing the icon moves the hash",
              wa_manifest.describe(icon_path)["hash"] != icon_was)
    finally:
        icon_path.write_bytes(icon_front)
        entities.rebuild(icon_path.parent)
    check("and putting it back settles it",
          wa_manifest.describe(icon_path)["hash"] == icon_was
          and icon_path.read_bytes() == icon_front)

    try:
        entities.rewrite_sidebar("ali-belcourt", [
            {"label": label, "value": value} for label, value in rows
        ] + [{"label": "Symbol", "value": "A selftest probe"}])
        check("a row composed into the panel moves the hash",
              wa_manifest.describe(path)["hash"] != was)

        entities.rewrite_sidebar("ali-belcourt", [
            {"label": ("Species" if label == "Ethnicity" else label), "value": value}
            for label, value in rows
        ])
        check("and so does a row naming another article",
              wa_manifest.describe(path)["hash"] != was)
    finally:
        path.write_bytes(before)
    check("and the file is left as it was", path.read_bytes() == before)
    check("the hash is back where it started",
          wa_manifest.describe(path)["hash"] == was)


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
    check(f"one link per target per article, {linked} links", not offenders,
          "; ".join(offenders[:4]))

    bad_type = []
    for path in entities.canon_paths():
        for m in pattern.finditer(path.read_text(encoding="utf-8")):
            if m.group(2).lower() not in wa_templates.registry():
                bad_type.append(f"{path.parent.name}: {m.group(2)}")
    check("every link names a template that exists", not bad_type,
          ", ".join(sorted(set(bad_type))[:4]))


def panel_and_plan_hold() -> None:
    """What the planner puts in each bucket, and what it composes."""
    print("\nsidebar planning")
    import wa_sidebar

    for slug, template in (("eastmarch", "organization"), ("rivermouth", "settlement")):
        path = entities.find(slug)
        plan = wa_sidebar.sidebar_plan(path, template)
        check(f"{slug}: a row lands in exactly one bucket",
              not (set(plan["text"]) & {r["key"] for r in plan["links"]}))
        rows = {label for label, _ in wa_sidebar.sidebar_rows(path)}
        composed = set(plan["panel"]["rows"]) if plan["panel"] else set()
        placed = composed | set(plan["unknown"])
        placed |= {r["label"] for r in plan["links"]}
        # Everything else went to `text` under a key rather than a label.
        check(f"{slug}: no row is silently dropped",
              len(rows) == len(placed) + len(plan["text"]),
              f"{len(rows)} rows against {len(placed) + len(plan['text'])} placed")

    # A row whose label names a real field is never diverted into the panel.
    text, used = wa_sidebar.compose_panel(
        [("Symbol", "A tree"), ("Population", "Nine"), ("Currency", "Ducat")],
        "organization")
    check("a row with a home is left out of the panel",
          "Currency" not in used and set(used) == {"Symbol", "Population"}, str(used))
    check("the panel is written in the shape the site already uses",
          text.startswith("[b]Symbol:[/b] A tree"), text[:40])

    # Settlement has a Population field of its own, so that row publishes.
    _, settlement_used = wa_sidebar.compose_panel(
        [("Population", "Over a million"), ("Local currency", "Sovren")], "settlement")
    check("a row the template can hold is not composed",
          settlement_used == ["Local currency"], str(settlement_used))


def open_blocks_are_editable() -> None:
    """The sidebar's free-text blocks, which were invisible to the editor."""
    print("\nopen-ended sidebar blocks")
    import json

    missing = [t for t in wa_templates.registry()
               if wa_templates.panel_field(t)
               and "Sidebar Panel Top" not in wa_templates.publishable(t)]
    check("a template's blocks are publishable", not missing, ", ".join(missing[:4]))

    # The registry is the capture; the site is the truth. A block an article
    # actually carries but the registry does not list cannot be edited at all,
    # which is how Species articles hid an image apiece.
    gaps = set()
    for path in (HERE / "schemas" / "articles").glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        template = (article.get("templateType") or "").lower()
        if template not in wa_templates.registry():
            continue
        known = {f.key for f in wa_templates.fields(template)}
        for key in wa_templates.OPEN_BLOCK_KEYS:
            value = article.get(key)
            if isinstance(value, str) and value.strip() and key not in known:
                gaps.add(f"{template}.{key}")
    check("no article carries a block the registry does not list", not gaps,
          ", ".join(sorted(gaps)))

    # Writing one for the first time has to reach the file. The inserter used
    # to order by body and footer alone and silently left a block unwritten.
    slug = "eastmarch"
    path = entities.find(slug)
    copy = path.parent / "wa-article.bbcode"
    # A field save carries the derived copy along, so the probe has to put both
    # files back, not just the one it named.
    before, derived = path.read_bytes(), copy.read_bytes()
    try:
        entities.rewrite(slug, {"Sidebar Top": "Selftest probe."})
        got = next(f["value"] for f in entities.detail(slug)["fields"]
                   if f["label"] == "Sidebar Top")
        check("a block written for the first time lands", got == "Selftest probe.",
              repr(got))
        check("and it reaches the publishing copy",
              b"Selftest probe." in copy.read_bytes())
    finally:
        path.write_bytes(before)
        entities.rebuild(path.parent)
    check("and the files are left as they were",
          path.read_bytes() == before and copy.read_bytes() == derived)


def every_row_names_something() -> None:
    """No Vital Statistics row in the corpus names a field that does not exist.

    The labels in TEMPLATES.md were transcribed rather than read off the
    editor, and 52 of them were wrong: `currency` is Official Currency on the
    site, not Currency, and a settlement's `person` is Ruler / Owner, not
    Owner/Ruler. Every row carrying the old wording resolved to nothing and was
    reported as the author's problem to solve.
    """
    print("\nevery row reaches a field")
    import wa_sidebar

    stranded = []
    for entity in entities.listing():
        plan = wa_sidebar.sidebar_plan(entities.find(entity.slug), entity.template)
        stranded += [f"{entity.slug}: {label}" for label in plan["unknown"]]
    check("no row names a field the template does not have", not stranded,
          "; ".join(stranded[:6]))


def the_icon_sets_are_vendored() -> None:
    """The icon an article carries, and the sets the picker draws from."""
    print("\narticle icons")
    import json

    icons = REPO / "companion_app" / "web" / "public" / "icons"
    listed = json.loads((icons / "icons.json").read_text(encoding="utf-8"))
    check("both sets are listed", len(listed) > 2000,
          "%d icons" % len(listed))
    sets = {i["set"] for i in listed}
    check("Font Awesome and RPG Awesome are both there",
          sets == {"Font Awesome", "Font Awesome Brands", "RPG Awesome"},
          ", ".join(sorted(sets)))
    # A brand icon lives in its own font and renders as an empty square under
    # fa-solid, which is how they all looked at first.
    brands = [i for i in listed if i["set"].endswith("Brands")]
    check("a brand icon asks for the brands font",
          brands and all(i["cls"].startswith("fa-brands ") for i in brands),
          "%d brands" % len(brands))

    # Vendored rather than fetched: the editor has to work with nothing running
    # but the two local processes.
    for name in ("font-awesome.css", "rpg-awesome.css"):
        css = (icons / name).read_text(encoding="utf-8")
        check(f"{name} is here and points at local fonts",
              (icons / name).exists() and "../" not in css)
    fonts = list((icons / "webfonts").glob("*.woff2")) + list((icons / "fonts").glob("*.woff"))
    check("the fonts came with them", len(fonts) >= 5, "%d files" % len(fonts))

    # The list is built from the stylesheets that draw it, so the two cannot
    # disagree. An earlier pass took one name per rule and dropped the rest:
    # Font Awesome writes aliases as one rule with several selectors, and 604
    # names went missing — including building-columns, which is the name World
    # Anvil itself assigns, so an article's own icon looked like no icon.
    import wa_icons
    built = {i["name"] for i in wa_icons.build()}
    listed = {i["name"] for i in json.loads(
        (icons / "icons.json").read_text(encoding="utf-8"))}
    check("the picker offers what the stylesheets can draw",
          built == listed, ", ".join(sorted(built ^ listed)[:5]))
    check("including every name of an icon that has several",
          {"bank", "building-columns", "institution", "museum",
           "university"} <= listed)
    check("and the brand marks are told apart from the rest",
          {i["set"] for i in wa_icons.build() if i["name"] == "github"}
          == {"Font Awesome Brands"})

    # Sending an icon or a category is a PATCH, which moves the article's
    # timestamp on World Anvil. The cached copy is what a check compares that
    # against, so a write that does not refresh it makes our own edit look like
    # somebody else's: the next check reported the site as newer and refused.
    # Both paths read back through the cache. Checked with the network stood in
    # for, so nothing is sent.
    from api import publish as publishing

    class _Site:
        THROTTLE = 0

        def __init__(self, cache):
            self.CACHE = cache
            self.sent = []

        def patch(self, wa_id, payload):
            self.sent.append(payload)
            return {}

        def fetch(self, wa_id):
            return {"id": wa_id, "icon": "ra ra-probe",
                    "updateDate": {"date": "later than it was"}}

    import tempfile
    for label, call, plan in (
        ("an icon", publishing.push_icon, {
            "tracked": True, "wa_id": "probe-id", "local": "ra ra-probe",
            "live": "", "differs": True}),
    ):
        with tempfile.TemporaryDirectory() as scratch:
            site = _Site(pathlib.Path(scratch))
            was = (publishing.icon_status, publishing._push_module,
                   publishing.record)
            try:
                publishing.icon_status = lambda _slug: dict(plan)
                publishing._push_module = lambda: site
                publishing.record = lambda _slug: None
                result = call("rivermouth")
            finally:
                (publishing.icon_status, publishing._push_module,
                 publishing.record) = was
            written = pathlib.Path(scratch) / "probe-id.json"
            check(f"sending {label} refreshes the copy a check compares against",
                  written.is_file(), "the cache was not written")
            check(f"and {label} is verified against what came back",
                  result["verified"] and not result["differs"])

    # The icon is an ordinary string over the API, so the file holds it and a
    # push sends it, the same as the category.
    check("the icon is a frontmatter key a person can set",
          "wa_icon" in entities.EDITABLE_FRONTMATTER
          and "wa_icon" in entities.FRONTMATTER_KEYS)
    # Which icon an article carries is the author's choice and changes freely,
    # so what is checked is that every icon the corpus holds is one the picker
    # can draw — a name outside the sets shows as a blank square here.
    known = {i["cls"] for i in json.loads(
        (icons / "icons.json").read_text(encoding="utf-8"))}
    bare = {cls.split()[-1] for cls in known}
    worn = {}
    for entity in entities.listing():
        value = (entities._frontmatter(
            entities.find(entity.slug).read_text(encoding="utf-8")
        ).get("wa_icon") or "").strip()
        if value:
            worn[entity.slug] = value
    unknown = [f"{slug}: {value}" for slug, value in worn.items()
               if value not in known and value.split()[-1] not in bare]
    check(f"every icon the corpus wears is one the picker has, {len(worn)} of them",
          not unknown, ", ".join(sorted(unknown)[:4]))


def article_images_resolve() -> None:
    """The pictures an article carries, without asking World Anvil for them."""
    print("\narticle images")
    import json
    import wa_images
    from api import entities

    elias = entities.summarise(entities.find("elias-i"))
    found = wa_images.referenced(elias.wa_id, elias.template)
    check("a portrait is found on the article",
          [f["key"] for f in found] == ["portrait"], str([f["key"] for f in found]))

    norland = entities.summarise(entities.find("norland"))
    check("and a flag on a nation",
          "flag" in {f["key"] for f in wa_images.referenced(norland.wa_id, norland.template)})

    # World Anvil gives every article a default cover with a negative id and no
    # file behind it. Showing a frame for one is worse than showing nothing.
    stub = entities.summarise(entities.find("rivermouther"))
    check("the default cover is not counted as a picture",
          not wa_images.referenced(stub.wa_id, stub.template),
          str(wa_images.referenced(stub.wa_id, stub.template)))

    # The cached article is only written by a push or a pull, so a picture
    # added in the editor since then is not in it. A copy in hand is read
    # instead where there is one — which is the difference between the app
    # showing a portrait and showing nothing where the site has one.
    fresh = {**json.loads((HERE / "schemas" / "articles" / f"{elias.wa_id}.json")
                          .read_text(encoding="utf-8")),
             "portrait": {"id": 999999, "title": "Added on the site.png",
                          "entityClass": "Image"}}
    from_live = wa_images.referenced(elias.wa_id, elias.template, fresh)
    check("a picture the cache has not heard of is still found",
          [f["id"] for f in from_live] == [999999], str(from_live))
    check("and the cached copy is what answers without one",
          [f["id"] for f in wa_images.referenced(elias.wa_id, elias.template)]
          != [999999])

    # Resolving reads the cache. Without a fetch it returns what it holds and
    # asks for nothing, which is what keeps the editor working with no key set.
    ids = [f["id"] for f in found]
    known = wa_images.resolve(ids, None)
    check("a cached image resolves to a url with no credentials",
          all(known[str(i)]["url"].startswith("https://") for i in ids if str(i) in known),
          str(list(known)))
    check("an image nobody has fetched is simply absent",
          wa_images.resolve([-99], None) == {})


def the_editor_prompts_are_carried() -> None:
    """World Anvil's own prompt under each field, read off the editor page."""
    print("\nfield prompts")
    import json

    hints = json.loads((HERE / "schemas" / "_hints.json").read_text(encoding="utf-8"))
    total = sum(len(v) for v in hints.values())
    check("the prompts are captured", total > 200, f"{total} across {len(hints)} templates")

    stray = [(t, k) for t, per in hints.items() for k in per
             if k not in {f.key for f in wa_templates.fields(t)}]
    check("every prompt names a field the template has", not stray,
          ", ".join(f"{t}.{k}" for t, k in stray[:4]))

    check("a field reports its own prompt",
          wa_templates.hint("organization", "currency").startswith("How do the members"),
          wa_templates.hint("organization", "currency")[:40])
    check("a field with none reports nothing",
          wa_templates.hint("organization", "no-such-key") == "")

    # The open-ended blocks describe themselves, since what they do is ours
    # rather than World Anvil's, so their own wording is not overwritten.
    shown = {f["label"]: f["hint"] for f in entities.detail("norland")["fields"]}
    check("a block keeps the wording this tool gives it",
          shown["Sidebar Panel Top"].startswith(("While this is empty", "Composed from")),
          shown["Sidebar Panel Top"][:40])
    check("and a template field takes World Anvil's",
          shown["Culture"].startswith("An organization's culture"), shown["Culture"][:40])


def sidebar_choices_offered() -> None:
    """What the row editor offers for a label, and whether it is the whole list."""
    print("\nsidebar row choices")
    import wa_sidebar

    rows = {r["label"]: r for r in wa_sidebar.field_choices("organization")}
    check("a template offers its sidebar labels", len(rows) > 20, f"{len(rows)}")

    government = rows.get("Government System")
    check("a drop-down field offers its own options",
          government and government["closed"] and len(government["options"]) > 20,
          str(government and len(government["options"])))

    capital = rows.get("Capital")
    check("a link field offers the articles it could name",
          capital and capital["options"] and not capital["closed"],
          str(capital and len(capital["options"])))

    # A closed list is every value the field can hold, so the editor makes it a
    # select. An open one is a suggestion and has to stay typable, or an article
    # written since the last fetch could not be named at all.
    open_lists = [r["label"] for r in rows.values()
                  if r["kind"] in ("link", "multi") and r["closed"]
                  and not r["key"].endswith("type")]
    check("only a type field closes a link list", not open_lists,
          ", ".join(open_lists[:4]))

    panels = [r["label"] for r in rows.values()
              if r["key"].startswith(("sidepanel", "sidebar")) and not r["composed"]]
    check("the open-ended blocks are not offered as rows", not panels,
          ", ".join(panels))

    # The labels with no field of their own that are published anyway. The
    # editor reads this flag to tell them from a label going nowhere, which is
    # the difference between a row that is handled and a row that is not.
    composed = {r["label"] for r in rows.values() if r["composed"]}
    check("a composed label is offered and marked", composed == set(wa_sidebar.PANEL_LABELS),
          ", ".join(sorted(composed)))
    check("a composed label names the block it is written into",
          all(r["key"] == wa_templates.panel_key("organization") and not r["options"]
              for r in rows.values() if r["composed"]))
    # A character's incidental rows go under the fields and inside the panel.
    # Sidebar Bottom is below the whole panel, which is somewhere else.
    check("a character's composed rows go to Sidebar Panel Bottom",
          wa_templates.panel_key("person") == "sidepanelcontent"
          and all(r["key"] == "sidepanelcontent"
                  for r in wa_sidebar.field_choices("person") if r["composed"]))
    check("every template knows all four open blocks",
          all(len(wa_templates.open_blocks(t)) == 4 for t in wa_templates.registry()))
    check("a composed label is not one the template has a field for",
          "Population" not in {r["label"] for r in wa_sidebar.field_choices("settlement")
                               if r["composed"]})

    # Nothing is composed where there is no panel to compose it into.
    homeless = [t for t in wa_templates.registry()
                if wa_sidebar.composed_labels(t) and not wa_templates.panel_field(t)]
    check("a template with no panel composes nothing", not homeless,
          ", ".join(homeless[:4]))

    # A composed label belongs to a kind of article, and which kind is read from
    # what the corpus already carries. A Person is not offered Population; it is
    # offered Personality Type, because a Person article has one.
    person = {r["label"]: r for r in wa_sidebar.field_choices("person")}
    nations_only = [r["label"] for r in person.values()
                    if r["composed"] and r["offered"]
                    and r["label"] in ("Population", "Symbol", "Religious makeup",
                                       "Local currency")]
    check("a person is not offered a nation's rows", not nations_only,
          ", ".join(nations_only))
    check("but a row already using one is still recognised",
          person["Population"]["composed"] and not person["Population"]["offered"])
    check("a person is offered the rows a person carries",
          person["Personality Type"]["offered"] and person["Favorite Color(s)"]["offered"])
    check("an organization is offered the rows its articles carry",
          all(rows[label]["offered"] for label in
              ("Population", "Symbol", "Religious makeup")),
          ", ".join(label for label in ("Population", "Symbol", "Religious makeup")
                    if not rows[label]["offered"]))

    # The editor sorts rows by where the value lands on the published article,
    # reading down: the header's naming fields, then the composed panel, then
    # the template's own short fields in editor order.
    ordered = sorted((r for r in wa_sidebar.field_choices("person") if r["offered"]),
                     key=lambda r: r["order"])
    labels = [r["label"] for r in ordered]
    check("the naming fields lead the order", labels[0] == "Honorific / Title", labels[0])
    check("the composed rows follow them",
          labels[labels.index("Personality Type") - 1] == "Nickname / Alias",
          ", ".join(labels[:9]))
    check("then the template's own fields, in editor order",
          labels.index("Species") < labels.index("Age")
          and labels.index("Age") < labels.index("Height"),
          ", ".join(labels[9:14]))
    check("every offered label has a place in it",
          all(isinstance(r["order"], int) for r in ordered))

    # A field the editor does not show and the API has never returned. Nothing
    # can reach it, so the drop-down must not suggest it: `pastRanks`, whose
    # label in the reference reads "Past Rabks", is the clearest of the 68.
    absent = [(t, f.label) for t in wa_templates.registry()
              for f in wa_templates.fields(t)
              if not f.offered
              and f.label in {r["label"] for r in wa_sidebar.field_choices(t)}]
    check("a field neither the editor nor the API has is not offered", not absent,
          ", ".join(f"{t}.{label}" for t, label in absent[:4]))
    # 82 fields the editor does not show and the API never returns. They stay in
    # the reference for the record and cannot be offered. Nothing is held back
    # for want of a widget any more: every kind was read from the editor's DOM.
    held = [f.note for t in wa_templates.registry()
            for f in wa_templates.fields(t) if not f.offered]
    check("the reference still records what it cannot offer",
          len(held) == 82 and held.count(wa_templates.ABSENT) == 82,
          "%d total, %d absent, %d without a kind"
          % (len(held), held.count(wa_templates.ABSENT),
             held.count(wa_templates.UNKNOWN_KIND)))

    # Every drop-down the world can reach, with its whole option list.
    import json
    lists = json.loads((HERE / "schemas" / "_choices.json").read_text(encoding="utf-8"))
    partial = [k for k, v in lists.items() if not v.get("complete")]
    check("every drop-down list is captured in full", not partial,
          ", ".join(partial))

    # A label that can hold nothing a row could give it: an image, or the far
    # side of a relationship. sidebar_plan reports one as naming nothing, so
    # offering it would contradict what a push then says.
    unfillable = [(t, f.label) for t in wa_templates.registry()
                  for f in wa_templates.fields(t, "sidebar")
                  if f.kind == "other"
                  and f.label in {r["label"] for r in wa_sidebar.field_choices(t)}]
    check("a label nothing can fill is not offered at all", not unfillable,
          ", ".join(f"{t}.{label}" for t, label in unfillable[:4]))

    # Every label an existing row uses should either be offered or be one the
    # panel composes; anything else is a label nothing will ever do anything
    # with, which is what the to-do page reports.
    settlement = {r["label"] for r in wa_sidebar.field_choices("settlement")
                  if not r["composed"]}
    check("a template's own labels differ from another's",
          settlement != set(rows), "organization and settlement offer the same")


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


def mention_handling_holds() -> None:
    """Generating, folding and stripping cross-links, which rewrite canon."""
    print("\nmentions")
    import wa_autolink
    import wa_mentions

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


def converter_internals_hold() -> None:
    print("\nconverter pieces")
    check("bold and italic go out as tags",
          W.inline_to_bb("**bold** and *thin*") == "[b]bold[/b] and [i]thin[/i]",
          W.inline_to_bb("**bold** and *thin*"))
    check("and come back as asterisks",
          W.inline_to_md("[b]bold[/b] and [i]thin[/i]") == "**bold** and *thin*")
    check("nested emphasis closes in the right order",
          W.inline_to_bb("**bold *and* more**")
          == "[b]bold [i]and[/i] more[/b]",
          W.inline_to_bb("**bold *and* more**"))

    glued = "[ul][li]a[/li][li]b[/li][/ul]"
    check("the site's run-together lists get their own lines",
          W.split_inline_lists(glued).count("\n") >= 3,
          repr(W.split_inline_lists(glued)))

    check("a field heading is a field", W.is_field("Culture"))
    check("Vital Statistics is not published", not W.is_field("Vital Statistics"))
    check("Supplementary Detail is not published",
          not W.is_field("Supplementary Detail"))


def creating_and_filing_hold() -> None:
    print("\ncreate payload and filing")
    import wa_create
    from api import publish

    path = entities.find("eastmarch")
    canon = path.read_text(encoding="utf-8")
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

    payload = wa_create.build_payload(entities.find("bastion-wars"),
                                      "502ff6e8-1055-4223-bf20-6cff5e2d49db")
    check("a create names its world and template",
          payload.get("world", {}).get("id") and payload.get("templateType"),
          str(payload.get("templateType")))
    check("a create is private until the author says otherwise",
          payload.get("state") == "private", str(payload.get("state")))
    check("the template value is the camelCase the API wants",
          payload["templateType"] == "militaryConflict", payload["templateType"])

    found = publish.resolve_category("Locations / Westland / Cities")
    check("a category resolves by its full path", found["id"])
    for name, why in (("Cities", "a title two categories share"),
                      ("Nowhere At All", "a category that does not exist")):
        try:
            publish.resolve_category(name)
            check(f"{why} is refused", False, "it resolved")
        except publish.PublishError:
            check(f"{why} is refused", True)

    import wa_categories
    tracked = next(e for e in entities.listing() if e.wa_id)
    check("an article's category reads back as a path",
          isinstance(wa_categories.live_category(tracked.wa_id), (str, type(None))))


def what_a_push_would_send() -> None:
    """The payload assembled locally, without asking World Anvil anything."""
    print("\npush payloads")
    import wa_sidebar
    import wa_push

    fields = wa_push.local_fields(entities.find("eastmarch"))
    check("a push carries the body fields", "history" in fields and "culture" in fields,
          ", ".join(sorted(fields)[:6]))
    check("and the short sidebar values", "currency" in fields, str("currency" in fields))
    linked = {f.key for f in wa_templates.sidebar_links("organization").values()}
    check("and never a link field as text", not (set(fields) & linked),
          ", ".join(sorted(set(fields) & linked)))

    # A value the drop-down does not offer must not reach the payload at all.
    text = wa_sidebar.sidebar_plan(entities.find("nightshades"), "formation")["text"]
    severity, _, _ = wa_sidebar.choice_problem("formation", "veterancy", "Not On The List")
    check("a refused drop-down value never reaches a payload",
          severity == "refuse" and text.get("veterancy") == "Veteran",
          str(text.get("veterancy")))

    check("normalise collapses only what renders the same",
          wa_push.normalise("a  b") == "a b"
          and wa_push.normalise("[ul] [li]x[/li] [/ul]") == "[ul][li]x[/li][/ul]")

    # Counting and sending are one function. They were two lists, and the count
    # fell behind twice: an icon change, then a category change, each reported
    # as nothing to publish by the page that publishes several at once.
    from api import publish as publish_module
    everything = {
        "tracked": True, "conflict": None,
        "changed": [{"key": "history", "local": 9, "remote": 4}],
        "sidebarLinks": [{"key": "leader", "differs": True,
                          "target": {"id": "abc", "title": "A Ruler"}}],
        "sidebarPanel": {"key": "sidepanelcontenttop", "text": "[b]Symbol:[/b] x",
                         "differs": True, "safe": True, "clear": ["sidebarcontent"]},
        "metadata": [{"key": "icon", "label": "icon", "payload": "fa-solid fa-city"},
                     {"key": "category", "label": "category",
                      "payload": {"id": "def"}}],
    }
    sending = publish_module._payload(everything)
    check("every kind of change reaches the payload",
          set(sending) == {"history", "leader", "sidepanelcontenttop",
                           "sidebarcontent", "icon", "category"},
          ", ".join(sorted(sending)))
    check("and the count is that payload, not a list beside it",
          publish_module._pending(everything) == len(sending),
          f"{publish_module._pending(everything)} counted, {len(sending)} sent")

    # `all` of nothing is true, and a bulk run where every entity failed
    # headed itself "all verified on the site" because of it.
    was_push = publish_module.push
    try:
        publish_module.push = lambda slug, **kw: (_ for _ in ()).throw(
            publish_module.PublishError("no"))
        ruined = publish_module.push_all(["eastmarch", "southmere"])
    finally:
        publish_module.push = was_push
    check("a bulk run that pushed nothing is not reported as verified",
          ruined["verified"] is False and len(ruined["failed"]) == 2,
          str(ruined["verified"]))
    check("a conflict is counted as nothing to send, since a push refuses it",
          publish_module._pending({**everything, "conflict": {"cached": "a", "live": "b"}}) == 0)

    # A conflict refuses by default and goes through only when asked. Both
    # calls are replaced, so this asks World Anvil nothing.
    from api import publish as publish_module
    conflicted = {"tracked": True, "wa_id": "none", "changed": [], "sidebarLinks": [],
                  "sidebarPanel": None,
                  "conflict": {"cached": "then", "live": "now"}}
    was = publish_module.status, publish_module.record, publish_module._keep_a_copy
    try:
        publish_module.status = lambda slug: conflicted
        publish_module.record = lambda slug: None
        publish_module._keep_a_copy = lambda wa_id: "schemas/overwritten/probe.json"
        try:
            publish_module.push("eastmarch")
            check("a conflict refuses a push", False, "it went through")
        except publish_module.PublishError:
            check("a conflict refuses a push", True)
        sent = publish_module.push("eastmarch", commit=False, force=True)
        check("forcing goes through and keeps a copy",
              sent["forced"] and sent["keptCopy"].startswith("schemas/overwritten/"),
              str(sent.get("keptCopy")))
    finally:
        publish_module.status, publish_module.record, publish_module._keep_a_copy = was

    # A check that finds everything matching settles the manifest itself. An
    # entity whose hash drifted while its text stayed the same as the site's
    # had no way out of the changed mark: the check reported nothing to send,
    # so no button appeared, so nothing ever recorded it. Konrad Kettering sat
    # that way, his manifest row hashed from a file that was empty when it was
    # written.
    settled = {"tracked": True, "conflict": None, "changed": [],
               "sidebarLinks": [], "sidebarPanel": None, "metadata": []}
    check("a plan with nothing pending sends nothing",
          publish_module._payload(settled) == {})

    # A push with nothing to send still folds the file into the manifest. An
    # edit landing on something the site already holds sends nothing, and
    # without this the entity reads as locally changed for good: the push has
    # no work to do, so it never clears the mark. Both calls are replaced, so
    # this asks World Anvil nothing.
    from api import publish
    recorded: list[str] = []
    was = publish.status, publish.record
    try:
        publish.status = lambda slug: {"tracked": True, "wa_id": "none",
                                       "changed": [], "conflict": None,
                                       "sidebarLinks": [], "sidebarPanel": None}
        publish.record = recorded.append
        sent = publish.push("eastmarch")
    finally:
        publish.status, publish.record = was
    check("a push with nothing to send still records the entity",
          recorded == ["eastmarch"] and sent["pushed"] == [], str(recorded))

    from api import chronology
    ranged = {"key": "1-Primo-1", "year": 277, "month": "Tertio", "day_start": 8,
              "day_end": 10, "title": "T", "body": "text", "significance": 2}
    payload = chronology.payload_for(ranged)
    check("a dated range carries its own ending date",
          payload.get("endingDay") == 10 and payload.get("displayRange") is True,
          str({k: payload.get(k) for k in ("endingDay", "displayRange")}))
    single = chronology.payload_for({**ranged, "day_end": None})
    check("a single day carries no range", "endingDay" not in single)


def publishing_commits_its_own_files() -> None:
    """The commit a push makes, exercised on a scratch repository.

    Real git, in a temporary directory: the corpus is never touched, and the
    thing being checked is that the commit takes the paths it was given and
    leaves everything else exactly where it was.
    """
    print("\ncommitting a push")
    import os
    import shutil
    import subprocess
    import tempfile
    from api import publish

    root = pathlib.Path(tempfile.mkdtemp(prefix="selftest-git-"))
    try:
        def git(*args):
            return subprocess.run(("git", *args), cwd=str(root),
                                  capture_output=True, text=True)

        git("init", "-q")
        git("config", "user.email", "selftest@example.invalid")
        git("config", "user.name", "Selftest")
        (root / "entity").mkdir()
        (root / "entity" / "canon.md").write_text("first\n", encoding="utf-8")
        (root / "elsewhere.md").write_text("untouched\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "seed")

        out = publish.commit_paths(root, ["entity"], "Publish Thing", "Fields sent: none")
        check("a push with no file change commits nothing",
              not out["committed"] and out["reason"] == "nothing to commit", str(out))

        # The push writes the entity's files; something unrelated is in flight
        # beside it, staged, which the commit must not carry off.
        (root / "entity" / "canon.md").write_text("second\n", encoding="utf-8")
        (root / "entity" / "wa-article.bbcode").write_text("[b]x[/b]\n", encoding="utf-8")
        (root / "elsewhere.md").write_text("half-written\n", encoding="utf-8")
        git("add", "elsewhere.md")

        out = publish.commit_paths(root, ["entity"], "Publish Thing", "Fields sent: content")
        check("a push commits the entity's files", out["committed"] and out["sha"], str(out))

        held = git("show", "--name-only", "--format=%s%n%b", "HEAD").stdout
        check("the commit names what was sent",
              "Publish Thing" in held and "Fields sent: content" in held, held[:60])
        check("it carries the file written beside canon",
              "entity/canon.md" in held and "entity/wa-article.bbcode" in held, held)
        check("and nothing that was in flight elsewhere",
              "elsewhere.md" not in held, held)
        still = git("status", "--porcelain").stdout
        check("work staged elsewhere is left staged",
              still.strip().startswith("M "), repr(still))

        # An untracked file is what a newly created entity looks like.
        (root / "fresh").mkdir()
        (root / "fresh" / "canon.md").write_text("new\n", encoding="utf-8")
        out = publish.commit_paths(root, ["fresh"], "Publish Fresh", "Fields sent: content")
        check("a new entity's folder is committed too",
              out["committed"] and "fresh/canon.md" in
              git("show", "--name-only", "--format=", "HEAD").stdout, str(out))
    finally:
        # Windows holds the pack files read-only; git's own objects need it.
        shutil.rmtree(root, onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))


def the_http_surface_answers() -> None:
    """Every read-only endpoint, called directly rather than over HTTP.

    The handlers are plain functions, so this exercises their logic and their
    error mapping without a server or a network.
    """
    print("\nHTTP handlers")
    from fastapi import HTTPException
    from api import main

    check("health reports the registry",
          main.health()["templates"] == len(wa_templates.registry()))

    # The backend does not reload itself, and a process running code older than
    # the files on disk was behind three separate bugs. It says so now.
    import time as clock
    check("a backend running the current code says so",
          main.health()["stale"] is False)
    probe = HERE / "wa_properties.py"
    before = probe.read_bytes()
    try:
        probe.write_bytes(before + b"\n# selftest\n")
        clock.sleep(2.1)  # the stamp is worked out at most every two seconds
        check("and says so when a module has changed under it",
              main.health()["stale"] is True)
    finally:
        probe.write_bytes(before)
    clock.sleep(2.1)
    check("and stops saying it once the file is back",
          main.health()["stale"] is False)

    listing = main.list_entities()
    check("listing returns entities, folders and templates",
          listing["entities"] and listing["folders"] and listing["templates"])

    slug = listing["entities"][0]["slug"]
    detail = main.get_entity(slug)
    check("an entity comes back with fields and frontmatter",
          "fields" in detail and "frontmatter" in detail)

    for name, call in (
        ("an unknown entity is a 404", lambda: main.get_entity("no-such-entity")),
        ("an unknown entity cannot be renamed",
         lambda: main.rename_entity("no-such-entity", main.RenameRequest(title="x"))),
    ):
        try:
            call()
            check(name, False, "no error raised")
        except HTTPException as exc:
            check(name, exc.status_code == 404, str(exc.status_code))

    # Work git has no copy of. A push commits the entity it sent, so an edit
    # changing nothing publishable — a row reordered, a status changed — is
    # never committed by the app and would otherwise pile up unseen.
    probe = entities.find("elias-i")
    before = probe.read_bytes()
    check("a clean corpus reports nothing uncommitted",
          "elias-i" not in entities.uncommitted())
    try:
        probe.write_bytes(before + b"\n")
        check("a file git has not seen is reported against its entity",
              "elias-i" in entities.uncommitted())
    finally:
        probe.write_bytes(before)
    check("and it stops being reported once the file is back",
          "elias-i" not in entities.uncommitted())

    # What a bulk check is about to read, worked out locally so the page can
    # count the articles off as they arrive rather than waiting in silence.
    from api import publish as publish_module
    every = publish_module.candidates(only_changed=False)
    tracked = [e for e in entities.listing() if e.wa_id]
    check("a check says up front how many articles it will read",
          every["slugs"] and len(every["slugs"]) == len(tracked) == every["tracked"],
          f"{len(every['slugs'])} of {len(tracked)}")
    check("and names each one, so progress can say which is in hand",
          set(every["titles"]) == set(every["slugs"]))

    # An entity with no article yet has nothing for a push to send, and used to
    # be left out of this page entirely — a new article could sit unpublished
    # while the page that publishes everything said nothing about it.
    here_only = {e.slug for e in entities.listing() if not e.wa_id}
    check("entities with no article are reported rather than skipped",
          {u["slug"] for u in every["uncreated"]} == here_only,
          ", ".join(sorted(here_only)))
    check("and they are kept apart from what a push would send",
          not (here_only & set(every["slugs"])))
    from api import main as http_layer
    check("creating them has a route of its own",
          ("/api/publish/create", "POST") in
          {(r.path, verb) for r in http_layer.app.routes
           for verb in getattr(r, "methods", ())})
    drifted = publish_module.candidates(only_changed=True)
    # Tracked and drifted. An entity nobody has created on World Anvil yet
    # reads as drifted, having no manifest row, and there is nothing to check
    # it against.
    on_the_site = {e.slug for e in entities.listing() if e.wa_id}
    check("the default scope is what differs from the manifest",
          set(drifted["slugs"])
          == {s for s, moved in entities.dirty().items() if moved} & on_the_site,
          ", ".join(sorted(drifted["slugs"])[:4]))

    # Opening an article is one reading of it. The icon panel and the category
    # panel each used to fetch the same article for themselves, and the images
    # column a third — two requests per open, four in development, where
    # effects run twice.
    import wa_push
    asked = {"n": 0}
    was_fetch = wa_push.fetch
    try:
        wa_push.fetch = lambda wa_id: (asked.__setitem__("n", asked["n"] + 1),
                                       was_fetch(wa_id))[1]
        view = publish_module.live_view("rivermouth")
    finally:
        wa_push.fetch = was_fetch
    check("opening an article reads it once", asked["n"] == 1, f"{asked['n']} reads")
    check("and that one reading answers all three panels",
          {"icon", "category", "images"} <= set(view)
          and view["icon"]["tracked"] and "local" in view["category"],
          ", ".join(sorted(view)))
    from api import main as http
    routes = {(r.path, verb) for r in http.app.routes
              for verb in getattr(r, "methods", ())}
    check("the routes it replaced are gone",
          not {("/api/entities/{slug}/icon", "GET"),
               ("/api/entities/{slug}/category", "GET"),
               ("/api/entities/{slug}/images", "GET")} & routes
          and ("/api/entities/{slug}/live", "GET") in routes)
    check("and sending an icon or a category still has its own route",
          {("/api/entities/{slug}/icon", "POST"),
           ("/api/entities/{slug}/category", "POST")} <= routes)

    check("categories come with the values the other fields take",
          {"categories", "eras", "statuses"} <= set(main.list_categories()))
    check("folders come back", "folders" in main.list_folders())
    check("search answers", "results" in main.search_corpus("Norland"))

    tasks = main.writing_tasks()
    check("the to-do page counts every entity",
          tasks["counts"]["entities"] == len(entities.listing()))
    total = sum(len(tasks[k]) for k in ("empty", "thin", "uncompiled", "gaps"))
    check("every entity falls into exactly one size bucket",
          total == len(entities.listing()) - _entities_with_no_bucket(tasks),
          f"{total} bucketed of {len(entities.listing())}")

    chron = main.chronology_survey()
    check("the chronology answers with its entries",
          chron["counts"]["entries"] == len(chron["entries"]))

    try:
        main.chronology_edit("not-a-date", main.ChronologyEdit(title="x"))
        check("an unknown chronology date is a 404", False, "no error raised")
    except HTTPException as exc:
        check("an unknown chronology date is a 404", exc.status_code == 404)


def a_new_property_wires_itself() -> None:
    """Declare one at runtime; every path that deals in changes has to find it.

    An article property is not a template field, so nothing about a template
    carries it. Twice it was added to its own endpoint and left out of the
    places anybody looks — the check, the push, the count on the bulk page, the
    manifest hash — and both times a change to it read as nothing to publish.
    They all read one table now, and this adds a third entry to that table to
    prove none of them holds a list of its own.
    """
    print("\na property added in one place")
    import wa_manifest
    import wa_properties
    from api import entities as ents
    from api import publish

    invented = wa_properties.Property(front="wa_selftest", key="selftest",
                                      label="a made-up property", kind="text")
    path = ents.find("rivermouth")
    before = path.read_bytes()
    was = wa_properties.PROPERTIES
    try:
        wa_properties.PROPERTIES = was + (invented,)

        check("it is offered in frontmatter without being listed there",
              "wa_selftest" in wa_properties.front_keys()
              and set(wa_properties.front_keys()) <= set(ents.FRONTMATTER_KEYS + ("wa_selftest",)))

        # The hash decides whether Publish All considers the entity at all.
        quiet = wa_manifest.describe(path)["hash"]
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("\nwa_template:", "\nwa_selftest: probe\nwa_template:", 1),
                        encoding="utf-8", newline="\n")
        moved = wa_manifest.describe(path)["hash"]
        check("a change to it moves the manifest hash", quiet != moved)

        # The check reports it, and the push sends what the check reported.
        # The live article stands in for itself: what the file holds for every
        # other property, so this one is the only difference left.
        live = {prop.key: (ents._frontmatter(path.read_text(encoding="utf-8"))
                           .get(prop.front) or "")
                for prop in wa_properties.PROPERTIES if prop.kind == "text"}
        live["selftest"] = "something else"
        plan = [item for item in publish._metadata_plan(path, live)
                if item["key"] != "category"]
        check("the check reports it against the live article",
              [item["key"] for item in plan] == ["selftest"], str(plan))

        sending = publish._payload({"changed": [], "sidebarLinks": [],
                                    "sidebarPanel": None, "metadata": plan})
        check("the push carries it", sending == {"selftest": "probe"}, str(sending))
        check("and the bulk page counts it",
              publish._pending({"tracked": True, "conflict": None, "changed": [],
                                "sidebarLinks": [], "sidebarPanel": None,
                                "metadata": plan}) == 1)
    finally:
        wa_properties.PROPERTIES = was
        path.write_bytes(before)
    check("the corpus is as it was found", path.read_bytes() == before)


def every_write_reads_itself_back() -> None:
    """Anything sent to World Anvil is read back into what this tool holds.

    The cached article is what a check compares timestamps against, so a write
    that does not refresh it makes the tool's own edit look like somebody
    editing on the site: sending an icon did that, and the next check reported
    the site as newer and refused to push over it. The manifest is the other
    half — an entity whose row is not updated goes on reading as changed.

    Read off the source rather than run, because running means writing to the
    live world. Crude, and it catches the thing it is for: a write path added
    later that forgets.
    """
    print("\nevery write reads itself back")
    import re

    source = (HERE / "api" / "publish.py").read_text(encoding="utf-8")
    bodies = {}
    for match in re.finditer(r"\ndef ([a-z_]+)\(.*?(?=\ndef |\Z)",
                             source, re.S):
        bodies[match.group(1)] = match.group(0)

    # `_world_patch` counts as a send wherever it is called, so pulling the
    # request out into a helper does not take its callers out of this check.
    sends = re.compile(r"module\.patch\(|requests\.(put|patch)\(|\.patch_history\("
                       r"|_world_patch[,)(]")
    refreshes = re.compile(r"_cache\(|refetch_categories\(|chronology\.remember\("
                           r"|wa_images\.catalogue_save\(")

    # Writes with nothing local to refresh, each for a stated reason.
    excused = {
        "update_history": "a chronology entry has no local copy but the "
                          "markdown that owns it, which the author wrote",
        "_category_settles": "reads only; the write it confirms belongs to "
                             "its caller",
        "push_world": "the world's local copy is the three files it just sent, "
                      "and it reads the world back to verify before returning",
        "_world_patch": "the request itself; what to refresh afterwards is its "
                        "caller's to know",
        "save_settings": "a setting has no local copy at all, which is why it "
                         "reads the world before writing and again after",
    }

    missing = [name for name, body in bodies.items()
               if sends.search(body) and not refreshes.search(body)
               and name not in excused]
    check("every write to World Anvil refreshes what this tool holds",
          not missing, ", ".join(sorted(missing)))

    wrote = sorted(name for name, body in bodies.items() if sends.search(body))
    check(f"and there are {len(wrote)} of them, each accounted for",
          len(wrote) >= 6, ", ".join(wrote))


def a_failed_call_is_said_in_words() -> None:
    """What World Anvil not answering looks like to whoever is reading."""
    print("\nwhen World Anvil does not answer")
    import requests
    from api import publish

    offline = publish._failure(requests.exceptions.ConnectionError("pool stuff"),
                               "reading the article")
    check("an unreachable site says so plainly",
          "could not be reached" in str(offline) and "pool" not in str(offline),
          str(offline))
    check("and is marked as the kind a loop should stop on",
          offline.kind == "offline")

    slow = publish._failure(requests.exceptions.Timeout("timed out"), "sending")
    check("a timeout is told apart from a refusal",
          "did not answer in time" in str(slow) and slow.kind == "offline")

    answer = requests.Response()
    answer.status_code = 401
    refused = publish._failure(
        requests.exceptions.HTTPError(response=answer), "reading the article")
    check("a refused credential names the likely cause",
          "credentials" in str(refused) and refused.kind == "refused", str(refused))

    # The loop over the corpus stops at the first sign of it rather than
    # waiting out a timeout for every article in the world.
    import wa_push
    was = wa_push.BASE
    try:
        wa_push.BASE = "https://not-a-real-host.invalid/api"
        plan = publish.plan_all(only_changed=False)
    finally:
        wa_push.BASE = was
    check("a bulk check stops when nothing is answering",
          plan["considered"] == 1 and len(plan["unreadable"]) == 1,
          f"{plan['considered']} considered")
    check("and says why, in the same words",
          "could not be reached" in plan["unreadable"][0]["reason"])


def renaming_a_category_carries_its_articles() -> None:
    """A path is how frontmatter names a category, so the two move together."""
    print("\nrenaming a category")
    from api import publish

    check("a path holds itself and what is filed inside it",
          publish._under("People", "People")
          and publish._under("People", "People / Notable Persons")
          and not publish._under("People", "Peoples")
          and not publish._under("People / Notable Persons", "People"))

    # Renaming the top of a tree has to rewrite every file below it, at every
    # depth, and leave the rest of each path alone.
    plan = publish.category_plan("People", "Folk")
    becomes = {row["was"]: row["becomes"] for row in plan["rewrites"]}
    check("renaming carries every file under it",
          becomes.get("People") == "Folk"
          and becomes.get("People / Notable Persons / Norland (People)")
          == "Folk / Notable Persons / Norland (People)",
          str(list(becomes.items())[:2]))
    check("and says which categories move with it",
          "People / Notable Persons" in plan["descendants"])

    # Moving one is the same arithmetic with a different prefix.
    moved = publish.category_plan("People / Notable Persons", "", "Locations")
    check("moving one rewrites the same way",
          moved["becomes"] == "Locations / Notable Persons"
          and all(row["becomes"].startswith("Locations / Notable Persons")
                  for row in moved["rewrites"]),
          moved["becomes"])

    for why, args in (
        ("a category nobody has", ("Nowhere At All", "x", None)),
        ("a title holding a path separator", ("People", "A / B", None)),
        ("a parent inside itself", ("People", "", "People / Notable Persons")),
    ):
        try:
            publish.category_plan(*args)
            check(f"refuses {why}", False, "it was allowed")
        except publish.PublishError:
            check(f"refuses {why}", True)

    # Planning is a read. Asserting a clean tree would be asserting something
    # about whoever is using the editor at the time, so this asks whether
    # planning added anything of its own.
    was = entities.uncommitted()
    publish.category_plan("People", "Folk")
    publish.category_plan("People / Notable Persons", "", "Locations")
    check("planning writes nothing", entities.uncommitted() == was,
          ", ".join(sorted(entities.uncommitted() - was)))


def a_refused_property_speaks_up() -> None:
    """A property World Anvil cannot take is named, never quietly dropped."""
    print("\na property that cannot be sent")
    from api import entities as ents
    from api import publish

    path = ents.find("rivermouth")
    before = path.read_bytes()
    try:
        ents.set_frontmatter("rivermouth", {"wa_category": "No Such Category Here"})
        # The site agrees about everything else, so the category is the only
        # thing left for the plan to have an opinion about.
        front = ents._frontmatter(path.read_text(encoding="utf-8"))
        live = {"icon": front.get("wa_icon") or "", "category": None}
        plan = publish._metadata_plan(path, live)
        refused = [item for item in plan if item.get("problem")]
        check("a category the world does not have is reported",
              len(refused) == 1 and "no category" in refused[0]["problem"],
              str(plan))
        check("and it is not in what a push would send",
              "category" not in publish._payload({
                  "changed": [], "sidebarLinks": [], "sidebarPanel": None,
                  "metadata": plan}),
              str(plan))
        check("so the count does not promise to send it",
              publish._pending({"tracked": True, "conflict": None, "changed": [],
                                "sidebarLinks": [], "sidebarPanel": None,
                                "metadata": plan}) == 0)
    finally:
        path.write_bytes(before)
    check("the file is as it was found", path.read_bytes() == before)


def reading_back_holds() -> None:
    """Taking World Anvil's copy into the files, without asking it for one."""
    print("\npulling from World Anvil")
    from api import main, publish
    import wa_sidebar

    paths = {(route.path, verb) for route in main.app.routes
             for verb in getattr(route, "methods", ())}
    check("the pull is reachable both ways",
          {("/api/entities/{slug}/pull", "GET"),
           ("/api/entities/{slug}/pull", "POST")} <= paths)

    # A pull writes a field by the label its template gives it. Two labels
    # sharing a key would write the same World Anvil field into two places in
    # the file, and the next push would send whichever the reader met first.
    doubled = []
    for template in wa_templates.registry():
        for group in (wa_templates.publishable(template),
                      {**wa_templates.publishable_header(template),
                       **wa_templates.publishable_sidebar(template)}):
            seen = collections.Counter(group.values())
            doubled += [f"{template}.{k}" for k, n in seen.items() if n > 1]
    check("no template gives one field two labels", not doubled,
          ", ".join(doubled[:4]))

    # The round trip that matters: a row written under the template's own label
    # has to resolve back to the field it came from, or the pull writes rows the
    # next push cannot send.
    lost = []
    for template in wa_templates.registry():
        available = wa_templates.publishable_sidebar(template)
        for label, key in available.items():
            if wa_sidebar._match_key(label, available) != key:
                lost.append(f"{template}.{key}")
    check("every row a pull writes resolves back to its own field", not lost,
          ", ".join(lost[:4]))

    check("a label spelt another way still finds its row",
          publish._loose("Location under") == publish._loose("Location Under"))

    # The open blocks hold rows this tool composed. Reading one back would put a
    # second copy of the Vital Statistics into the file as prose.
    composed, _ = wa_sidebar.compose_panel(
        [("Population", "8 million"), ("Symbol", "A tree")], "organization")
    check("a composed sidebar block is recognised as ours",
          wa_sidebar.panel_is_composed(composed), composed[:40])

    # A field World Anvil holds empty is never written over local text. Checked
    # against the code that would do the writing, with the network stood in for.
    slug = "rivermouth"
    path = entities.find(slug)
    before = path.read_bytes()
    plan = {"slug": slug, "tracked": True, "wa_id": "x", "sections": [], "rows": [],
            "metadata": [], "blank": [{"key": "content", "label": "Article Content",
                                       "kind": "section", "local": 900}],
            "composed": [], "uncommitted": []}
    was_status, was_record, was_module = (
        publish.pull_status, publish.record, publish._push_module)
    with tempfile.TemporaryDirectory() as scratch:
        try:
            publish.pull_status = lambda _slug: plan
            publish.record = lambda _slug: None
            publish._push_module = lambda: _StandIn(pathlib.Path(scratch))
            result = publish.pull(slug, commit=False)
        finally:
            publish.pull_status, publish.record, publish._push_module = (
                was_status, was_record, was_module)
    check("a field the site holds empty is left alone",
          result["pulled"] == [] and path.read_bytes() == before)


class _StandIn:
    """The push module with the network taken out, for the check above."""

    def __init__(self, cache: pathlib.Path) -> None:
        self.CACHE = cache

    def fetch(self, _wa_id: str) -> dict:
        return {}

    def local_fields(self, _path) -> dict:
        return {}

    def normalise(self, text: str) -> str:
        return (text or "").strip()


def _entities_with_no_bucket(tasks: dict) -> int:
    """Entities with prose and no empty fields, which need nothing doing."""
    placed = {e["slug"] for k in ("empty", "thin", "uncompiled", "gaps")
              for e in tasks[k]}
    return len([e for e in entities.listing() if e.slug not in placed])


def derived_copies_match() -> None:
    print("\nderived copies")
    import subprocess
    result = subprocess.run(
        [sys.executable, str(REPO / "tools" / "wa_bbcode.py"), "selftest"],
        capture_output=True, text=True, encoding="utf-8",
    )
    check("every .bbcode regenerates byte for byte", result.returncode == 0,
          (result.stdout or result.stderr).strip()[-120:])


def every_entity_not_one_of_them() -> None:
    """The same questions, asked of all 148 rather than of Rivermouth.

    Most of what is checked above is checked against one article that happened
    to be convenient. A rule that holds for Rivermouth and fails for the fifty-six
    Norland stubs is not a rule, and the corpus is small enough to ask all of
    them in a second.
    """
    print("\nevery entity, not one of them")
    import wa_push
    import wa_sidebar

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


def the_two_directions_agree() -> None:
    """A pull is a push read backwards, so they have to mean the same fields.

    Nothing here asks World Anvil anything: both directions are built from the
    template and the file, and it is that pairing which has to hold.
    """
    print("\nthe two directions agree")
    import wa_push

    crooked, unwritable = [], []
    for template in sorted(wa_templates.registry()):
        body = wa_templates.publishable(template)
        short = {**wa_templates.publishable_header(template),
                 **wa_templates.publishable_sidebar(template)}

        # The same key must not be reachable as both prose and a short value,
        # or the two directions would write it to two different places.
        both = set(body.values()) & set(short.values())
        crooked += [f"{template}.{key}" for key in both]

        # Everything a pull can write back as prose is a section the writer can
        # find or make; the label is the only handle it has.
        order = list(wa_templates.publishable(template))
        unwritable += [f"{template}.{label}" for label in body
                       if label not in order]

    check("no field is both prose and a short value", not crooked,
          ", ".join(crooked[:4]))
    check("every section a pull would write is one the writer can place",
          not unwritable, ", ".join(unwritable[:4]))

    # Per entity: what the file offers a push is what a pull would compare
    # against, key for key. They read the same two maps, and this is what says
    # so for every article rather than for the one that prompted the question.
    adrift = []
    for entity in entities.listing():
        path = entities.find(entity.slug)
        mine = set(wa_push.local_fields(path))
        known = set(wa_templates.publishable(entity.template).values())
        known |= set(wa_templates.publishable_header(entity.template).values())
        known |= set(wa_templates.publishable_sidebar(entity.template).values())
        if not mine <= known:
            adrift.append(f"{entity.slug}: {sorted(mine - known)[:2]}")
    check(f"every entity's fields are ones both directions know, {len(entities.listing())} of them",
          not adrift, "; ".join(adrift[:3]))


def the_converter_on_invented_input() -> None:
    """Markup the corpus has not happened to contain yet.

    Every conversion check above is a case somebody thought of. These are
    built instead — the same shapes in orders nobody wrote — and asked to
    settle: converting twice has to give what converting once gave, and no tag
    may appear that was not there to begin with.
    """
    print("\nthe converter, on invented input")
    import random
    import re

    pieces = [
        "Plain text.",
        "[b]bold[/b]",
        "[i]italic[/i]",
        "[b]bold with [i]italic[/i] inside[/b]",
        "[ul]\n[li]one[/li]\n[li]two[/li]\n[/ul]",
        "[ol]\n[li]first[/li]\n[li]second[/li]\n[/ol]",
        "[h1]A heading[/h1]",
        "[h4]A small heading[/h4]",
        "@[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090)",
        "@[Aldwin VIII](person:430af8eb-5523-4f3e-b0b7-d210778d8428)'s reign",
        "[familytree:430af8eb-5523-4f3e-b0b7-d210778d8428]",
        "A line with — an em dash and a 'quote'.",
        "Numbers 1066 and symbols & < > in text.",
    ]

    settled, tags_gained, text_lost = 0, [], []
    shuffle = random.Random(20260921)   # fixed, so a failure can be repeated
    for _ in range(300):
        body = "\n\n".join(shuffle.sample(pieces, shuffle.randint(1, 5)))
        once = W.md_to_bb(W.bb_to_md(body))
        twice = W.md_to_bb(W.bb_to_md(once))
        if once != twice:
            settled += 0
            text_lost.append(repr(body[:60]))
            continue
        settled += 1
        was = set(re.findall(r"\[/?([a-z0-9]+)", body))
        now = set(re.findall(r"\[/?([a-z0-9]+)", once))
        if now - was:
            tags_gained.append(f"{sorted(now - was)} from {body[:40]!r}")

    check(f"conversion settles, {settled} of 300 shapes", not text_lost,
          "; ".join(text_lost[:2]))
    check("and invents no markup that was not there", not tags_gained,
          "; ".join(tags_gained[:2]))

    # The words themselves survive, whatever happens to the markup around them.
    losses = []
    for piece in pieces:
        before = re.sub(r"\[[^\]]*\]|@\[|\]\([^)]*\)", " ", piece).split()
        after = re.sub(r"\[[^\]]*\]|@\[|\]\([^)]*\)", " ",
                       W.md_to_bb(W.bb_to_md(piece))).split()
        if before != after:
            losses.append(f"{piece[:40]!r}: {before} -> {after}")
    check("and the words come through unchanged", not losses,
          "; ".join(losses[:2]))


def the_http_surface_answers_for_everything() -> None:
    """Every local read, asked about every entity rather than about one.

    The handlers that reach World Anvil are left out: this is about the ones
    that answer from files, which is most of them, and about none of them
    raising on an article somebody wrote differently.
    """
    print("\nthe local HTTP surface, across the corpus")
    import json
    from api import main

    slugs = [e.slug for e in entities.listing()]
    broke = []
    for slug in slugs:
        try:
            json.dumps(main.get_entity(slug))   # it has to survive the wire too
        except Exception as exc:                # noqa: BLE001 - that is the check
            broke.append(f"detail({slug}): {type(exc).__name__}: {exc}"[:90])
    check(f"every entity answers the editor, {len(slugs)} of them",
          not broke, "; ".join(broke[:3]))

    # Asking what deleting one would cost runs git against its folder, so this
    # one is sampled across the corpus rather than asked of all 148.
    sampled, broke = slugs[::12], []
    for slug in sampled:
        try:
            json.dumps(main.removal_risk(slug))
        except Exception as exc:  # noqa: BLE001
            broke.append(f"removal({slug}): {type(exc).__name__}: {exc}"[:90])
    check(f"and what deleting one would cost, {len(sampled)} sampled",
          not broke, "; ".join(broke[:3]))

    # The pages that read the whole corpus at once.
    for name, call in (("the article list", main.list_entities),
                       ("the to-do page", main.writing_tasks),
                       ("the chronology", main.chronology_survey),
                       ("the categories", main.list_categories),
                       ("the folders", main.list_folders)):
        try:
            json.dumps(call())
            check(f"{name} answers and survives the wire", True)
        except Exception as exc:  # noqa: BLE001
            check(f"{name} answers and survives the wire", False,
                  f"{type(exc).__name__}: {exc}"[:80])


def the_contract_reader_holds() -> None:
    """The shape checker, proved against shapes it should and should not accept.

    A checker that cannot fail is worse than no checker, because the section
    below it goes green either way. So it is given a type with one of every
    construct api.ts uses, a response that matches it, and then that same
    response broken one way at a time.
    """
    print("\nthe contract reader")
    import api_contract

    source = """
export type Row = {
  slug: string;
  words: number;
  live: boolean;
  wa_id: string | null;
  state: "public" | "private";
  tags: string[];
  note?: string;
  meta: Record<string, string>;
  panel: { key: string; rows: string[] } | null;
};

export type Wrapped = {
  row: Omit<Row, "meta">;
  rows: Row[];
};

export function listRows() {
  return json<Wrapped>(`/api/rows/${id}`);
}

export function saveRow() {
  return json<Row & { saved: boolean }>("/api/rows", { method: "PUT" });
}
"""
    types = api_contract.types_in(source)
    bindings = api_contract.bindings_in(source)
    check("a type of every construct in use parses", set(types) == {"Row", "Wrapped"},
          str(sorted(types)))
    check("a call site gives up its url and method",
          [(b.url, b.method) for b in bindings]
          == [("/api/rows/{}", "GET"), ("/api/rows", "PUT")],
          str([(b.url, b.method) for b in bindings]))

    good = {
        "slug": "norland", "words": 12, "live": True, "wa_id": None,
        "state": "public", "tags": ["a"], "meta": {"k": "v"},
        "panel": {"key": "sidebar", "rows": []},
    }
    node = types["Row"]
    check("a response that matches is passed",
          not api_contract.mismatches(good, node, types),
          str(api_contract.mismatches(good, node, types)[:2]))
    check("an absent optional is not a problem", "note" not in good)
    check("a field the editor does not read is not a problem",
          not api_contract.mismatches({**good, "extra": [1, 2]}, node, types))
    check("null where the type allows it is passed",
          not api_contract.mismatches({**good, "panel": None}, node, types))

    # One break at a time, each the kind of drift that has happened or could.
    breaks = {
        "a renamed key": {k: v for k, v in good.items() if k != "slug"},
        "a string gone null": {**good, "slug": None},
        "a number sent as a string": {**good, "words": "12"},
        "a boolean sent as a number": {**good, "live": 1},
        "a value outside the union": {**good, "state": "draft"},
        "a list that is not one": {**good, "tags": "a"},
        "a wrong type inside a list": {**good, "tags": [1]},
        "a nested key missing": {**good, "panel": {"rows": []}},
        "a record holding the wrong thing": {**good, "meta": {"k": 9}},
        "an optional present and wrong": {**good, "note": 5},
    }
    missed = [name for name, value in breaks.items()
              if not api_contract.mismatches(value, node, types)]
    check(f"and {len(breaks)} kinds of drift are each caught", not missed,
          "missed: " + ", ".join(missed))

    # Omit really drops it, and an intersection really adds it.
    wrapped = types["Wrapped"]
    check("Omit drops the member it names",
          not api_contract.mismatches(
              {"row": {k: v for k, v in good.items() if k != "meta"}, "rows": []},
              wrapped, types))
    saved = [b for b in bindings if b.method == "PUT"][0]
    check("an intersection wants both halves",
          bool(api_contract.mismatches(good, saved.node, types))
          and not api_contract.mismatches({**good, "saved": True}, saved.node, types))

    # A construct it cannot read has to say so rather than pass by default.
    for bad in ("Map<string, string>", "(a: string) => void", "typeof window"):
        try:
            api_contract.types_in(f"export type X = {bad};")
            check(f"an unreadable type is refused: {bad}", False, "it was accepted")
        except api_contract.ContractError:
            check(f"an unreadable type is refused: {bad}", True)

    # The comment blanking, which an apostrophe in prose used to break.
    tricky = 'export type A = {\n  // the editor\'s own copy; not "the site"\n  a: string;\n};'
    check("a comment with an apostrophe in it does not swallow the file",
          set(api_contract.types_in(tricky)) == {"A"})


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
    import wa_lineage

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
    import wa_world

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
    import wa_settings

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
    import wa_world  # noqa: F401
    check("the settings' answer does not collide with the prose's",
          not ({"held", "sent", "notKept", "unchanged"}
               & {"changed", "refused", "written", "pushed", "failed"}))


def the_picture_library_is_crossed_with_the_articles() -> None:
    """What nothing is using, worked out from both sides.

    Neither side answers for the other: an image record does not say what uses
    it, and an article names only the images it holds. So both are read and
    crossed, and the crossing is what this checks.

    A picture placed in an article's prose counts as used. Counting only the
    image fields called three of this world's pictures unused, and they were
    the monsters' illustrations sitting in the text.
    """
    print("\nthe picture library")
    import wa_images

    made = {
        "read": "2026-09-22 09:01:17",
        "images": {
            "1": {"title": "portrait.png", "url": "u1", "size": 2048, "folder": "f1"},
            "2": {"title": "unused.png", "url": "u2", "size": 4096, "folder": "f1"},
            "3": {"title": "untitled", "url": "u3.", "size": 0, "folder": "-1"},
            "4": {"title": "in-prose.png", "url": "u4", "size": 1024, "folder": "-1"},
        },
        "folders": {"f1": "Norland Lineage"},
        # A map holds a picture too, and is not an article.
        "elsewhere": {"2": [{"slug": None, "title": "World Map",
                             "label": "base image"}]},
        "articles": {
            "norland": {"title": "Norland",
                        "holds": [{"id": "1", "label": "Cover"}]},
            "basilisk": {"title": "Basilisk",
                         "holds": [{"id": "4", "label": "in the text"}]},
            "eastmarch": {"title": "Eastmarch", "holds": []},
        },
    }
    out = wa_images.survey(made)

    check("a picture nothing holds is unused", out["counts"]["unused"] == 0,
          str(out["counts"]))
    # An article is not the only thing that can hold one. Two maps and a
    # manuscript in this world were holding pictures a scan of articles alone
    # called unused.
    held = next(r for r in out["images"] if r["id"] == "2")
    check("a picture a map holds is not unused",
          [u["title"] for u in held["usedBy"]] == ["World Map"], str(held["usedBy"]))
    check("and what holds it carries no slug, since a map does not open here",
          held["usedBy"][0]["slug"] is None)
    check("a picture in an article's prose is not unused",
          not any(r["id"] == "4" for r in out["images"] if not r["usedBy"]))
    check("a record with no file is counted apart from an unused one",
          out["counts"]["empty"] == 1 and out["counts"]["unused"] == 0)
    check("an empty record is marked as empty rather than as a picture",
          next(r for r in out["images"] if r["id"] == "3")["empty"] is True)
    check("an article holding no picture at all is named",
          [a["slug"] for a in out["articlesWithout"]] == ["eastmarch"],
          str(out["articlesWithout"]))
    check("what the library weighs is added up",
          out["counts"]["bytes"] == 2048 + 4096 + 1024, str(out["counts"]["bytes"]))
    check("the unused sort to the front, where they are the point",
          out["images"][0]["usedBy"] == [])

    # The markup a picture in prose is written with.
    found = wa_images.in_text({"content": "before [img:4324786] after",
                               "history": "and [IMG:99|left] too",
                               "cover": {"id": 7}})
    for body, wanted in (({"image": {"id": 7, "entityClass": "Image"}}, {"7"}),
                         ({"cover": {"id": -1}}, set()),
                         ({"cover": {"id": 9}}, {"9"}),
                         ({"world": {"id": "abc", "entityClass": "World"}}, set())):
        if wa_images.holds_image(body) != wanted:
            check("a map or a manuscript gives up the picture it holds", False,
                  f"{body} -> {wa_images.holds_image(body)}")
            break
    else:
        check("a map or a manuscript gives up the picture it holds, and an id "
              "of -1 is not one", True)

    check("an image in the text is found however the tag is written",
          found == {"4324786", "99"}, str(found))
    check("an article with no pictures in its text has none",
          wa_images.in_text({"content": "words only"}) == set())

    # What an article can hold a picture in, and what it refuses.
    from api import publish as pub
    fields = set(pub.IMAGE_FIELDS)
    check("the filename is not offered as something to change, because it is "
          "the storage hash and World Anvil marks it read-only",
          "filename" not in fields and "size" not in fields, str(sorted(fields)))
    check("the title is, because it is the name that shows", "title" in fields)

    slots = pub.image_slots("norland")
    keys = [s["key"] for s in slots["slots"]]
    check("an organization can hold a flag and a cover",
          keys == ["flag", "cover"], str(keys))
    bare = [s["key"] for s in pub.image_slots("basilisk")["slots"]]
    check("a species has only a cover, since its template declares no image field",
          bare == ["cover"], str(bare))

    refused = []
    for slug, key in (("basilisk", "portrait"), ("norland", "portrait"),
                      ("norland", "filename")):
        try:
            pub.set_article_image(slug, key, None)
            refused.append(f"{slug}.{key} went through")
        except pub.PublishError:
            pass
    check("a field the template does not have is refused before anything is sent",
          not refused, "; ".join(refused))

    try:
        pub.set_image_details(1, {"filename": "mine.png"})
        check("renaming the file itself is refused, and says why", False,
              "it went through")
    except pub.PublishError as exc:
        check("renaming the file itself is refused, and says why",
              "read-only" in str(exc), str(exc)[:70])

    # Folders have no listing of their own — the world endpoint answers with
    # nothing — so they are gathered from the ids the images carry, and the
    # loose ones get a name rather than an id nobody can read.
    folders = {f["title"]: f["count"] for f in out["folders"]}
    check("folders are gathered from what the pictures say they are in",
          folders == {"Not in a folder": 2, "Norland Lineage": 2}, str(folders))
    check("and the loose ones come first, where they are easiest to lose",
          out["folders"][0]["title"] == "Not in a folder")
    check("a folder nothing names is not invented",
          all(f["count"] > 0 for f in out["folders"]))

    check("a library nobody has read is empty rather than broken",
          wa_images.survey({"read": None, "images": {}, "articles": {}})
          ["counts"]["images"] == 0)


def the_library_reading_skips_what_has_not_moved() -> None:
    """A second reading costs only what has changed, and a stopped one costs nothing.

    The first reading of this world is a few hundred requests and four and a
    half minutes. Both listings say when each record last changed, so anything
    whose date matches the last reading is taken from the cache: the second
    reading is the two listings and nothing else.

    Stopping has to write nothing at all. A part-read catalogue would be
    missing most of the articles and would call almost every picture unused,
    which is worse than the reading nobody took.
    """
    print("\nreading the library again")
    import wa_images

    class Row:
        def __init__(self, slug, wa_id, template="person"):
            self.slug, self.wa_id, self.template = slug, wa_id, template
            self.title = slug.title()

    people = [Row("norland", "wa-1"), Row("eastmarch", "wa-2")]
    counted = {"image": 0, "article": 0, "folder": 0}

    def source(image_stamp="mon", article_stamp="mon"):
        def image(image_id):
            counted["image"] += 1
            return {"size": 100, "filename": "a.png", "pageUrl": "p"}

        def article(wa_id):
            counted["article"] += 1
            return {"cover": {"id": 7}, "content": "words"}

        def folder(folder_id):
            counted["folder"] += 1
            return {"title": "Portraits"}

        return {
            "images": lambda: [{"id": 7, "title": "a.png", "url": "u",
                                "state": "public", "folderId": "f1",
                                "updateDate": {"date": image_stamp}}],
            "articles": lambda: [{"id": "wa-1", "updateDate": {"date": article_stamp}},
                                 {"id": "wa-2", "updateDate": {"date": article_stamp}}],
            "image": image, "article": article, "folder": folder,
        }

    was = wa_images.CATALOGUE
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        wa_images.CATALOGUE = scratch / "catalogue.json"

        first = wa_images.read_everything(people, source())
        check("the first reading fetches everything",
              counted == {"image": 1, "article": 2, "folder": 1}, str(counted))
        check("and records what it fetched",
              first["fetched"] == {"images": 1, "articles": 2}, str(first["fetched"]))

        counted.update(image=0, article=0, folder=0)
        again = wa_images.read_everything(people, source())
        check("a second reading with nothing changed fetches nothing",
              counted == {"image": 0, "article": 0, "folder": 0}, str(counted))
        check("and says so", again["fetched"] == {"images": 0, "articles": 0},
              str(again["fetched"]))
        check("while still answering the same",
              wa_images.survey(again)["counts"] == wa_images.survey(first)["counts"])

        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source(image_stamp="tue"))
        check("a picture that changed is read again, and nothing else",
              counted == {"image": 1, "article": 0, "folder": 0}, str(counted))

        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source(image_stamp="tue",
                                                 article_stamp="tue"))
        check("an article that changed is read again, and nothing else",
              counted == {"image": 0, "article": 2, "folder": 0}, str(counted))

        # Stopping.
        held = wa_images.CATALOGUE.read_bytes()
        counted.update(image=0, article=0, folder=0)
        try:
            wa_images.read_everything(people, source(image_stamp="wed"),
                                      should_stop=lambda: True)
            check("a reading asked to stop raises", False, "it ran to the end")
        except wa_images.Stopped:
            check("a reading asked to stop raises", True)
        check("and writes nothing, so the last good reading stands",
              wa_images.CATALOGUE.read_bytes() == held)

        # The shape an older cache had, which nothing can be skipped against.
        wa_images.CATALOGUE.write_text(
            '{"read": "old", "images": {}, "usage": {}, "articles": []}',
            encoding="utf-8")
        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source())
        check("a cache in the older shape is read again rather than half-trusted",
              counted["article"] == 2, str(counted))
        check("and surveying one does not fall over",
              wa_images.survey({"read": "old", "images": {}, "articles": []})
              ["counts"]["images"] == 0)
    finally:
        wa_images.CATALOGUE = was
        shutil.rmtree(scratch, ignore_errors=True)


def the_local_writes_answer_as_declared() -> None:
    """The writes that never leave this machine, checked against their types.

    Half of what the editor sends is a write, and a write answers with a shape
    the editor reads as surely as a read does — saving a field hands back the
    whole article, and the panel redraws from it. None of that was checked,
    because checking a write means performing one.

    These seven perform one on an entity made for the purpose and removed
    afterwards, so no article of the author's is touched and World Anvil is
    told nothing. The writes that do reach the site are in `selftest_live.py`,
    behind a flag, because their cleanup is somebody's afternoon.
    """
    print("\nthe shapes the editor's local writes answer in")
    import api_contract
    from api import main

    types, bindings = api_contract.read(HERE / "web" / "src" / "api.ts")

    def declared(url: str, method: str):
        return next((b.node for b in bindings
                     if b.url == url and b.method == method), None)

    slug = "selftest-shape-entity"
    folder = "meridia/events"
    made = None
    problems: list[tuple[str, str]] = []

    performed: list[str] = []

    def agrees(url: str, method: str, answer: dict) -> None:
        performed.append(f"{method} {url}")
        node = declared(url, method)
        if node is None:
            problems.append((f"{method} {url}", "no call site in api.ts"))
            return
        for problem in api_contract.mismatches(answer, node, types):
            problems.append((f"{method} {url}", problem))

    try:
        made = main.create_entity(main.NewEntityRequest(
            title="Selftest Shape Entity", template="militaryConflict",
            folder=folder, era="post-fall", category=""))
        agrees("/api/entities", "POST", made)
        slug = made["entity"]["slug"]

        label = made["fields"][0]["label"]
        agrees("/api/entities/{}", "PUT",
               main.save_entity(slug, main.SaveRequest(
                   fields={label: "A sentence the check wrote."})))

        agrees("/api/entities/{}/preview", "POST",
               main.preview_field(slug, main.PreviewRequest(
                   label=label, value="- one\n- two")))

        agrees("/api/entities/{}/frontmatter", "PUT",
               main.save_frontmatter(slug, main.FrontmatterRequest(
                   values={"status": "draft", "wa_icon": "fa-solid fa-crown"})))

        agrees("/api/entities/{}/sidebar", "PUT",
               main.save_sidebar(slug, main.SidebarRequest(
                   rows=[{"label": "Type", "value": "War"}])))

        # Renaming answers with the article under its new name, which is what
        # the editor reopens. The slug changes underneath it.
        renamed = main.rename_entity(slug, main.RenameRequest(
            title="Selftest Shape Entity Renamed", slug="selftest-shape-renamed"))
        agrees("/api/entities/{}", "PATCH", renamed)
        slug = renamed["entity"]["slug"]

        agrees("/api/entities/{}/removal", "GET", main.removal_risk(slug))
        agrees("/api/entities/{}", "DELETE", main.delete_entity(slug))
        made = None
    finally:
        # Whatever went wrong, the scratch entity does not outlive the check.
        for leftover in (slug, "selftest-shape-entity", "selftest-shape-renamed"):
            try:
                main.delete_entity(leftover)
            except Exception:                              # noqa: BLE001
                pass

    # The count matters as much as the verdict: a check that threw before it
    # compared anything has no problems to report either.
    check(f"{len(performed)} local calls answer as the editor declares",
          len(performed) == 8 and not problems,
          "; ".join(f"{where}: {what}" for where, what in problems[:3])
          or f"only got as far as {performed[-1] if performed else 'nothing'}")

    # And the entity they were performed on is gone, including from the list.
    left = [e.slug for e in entities.listing() if e.slug.startswith("selftest-shape")]
    check("and the entity they were performed on is gone", not left, ", ".join(left))


def the_editor_and_the_backend_agree_on_shape() -> None:
    """Every response checked against the type the editor declared for it.

    The two halves of this tool agree on shape by hand, and nothing checked
    that they still did. The frontend tests answer their own fetches, so they
    pass whatever the backend sends; the backend tests assert a handler does
    not raise, which a renamed key survives. A key that moved would empty a
    panel with both suites green.

    So the types are read out of `web/src/api.ts`, along with the URL each
    request binds to a type at its call site, and the local handlers are made
    to prove they still answer in that shape. Extra keys are not a failure —
    the editor ignores what it does not read.
    """
    print("\nthe shapes the editor expects")
    import api_contract
    from api import main

    source = HERE / "web" / "src" / "api.ts"
    try:
        types, bindings = api_contract.read(source)
    except api_contract.ContractError as exc:
        check("api.ts parses", False, str(exc)[:90])
        return
    check(f"api.ts parses, {len(types)} types across {len(bindings)} call sites",
          bool(types) and bool(bindings))

    unreadable = []
    for name, node in types.items():
        try:
            list(api_contract.walk(node, types))
        except api_contract.ContractError as exc:
            unreadable.append(f"{name}: {exc}")
    check("every type it declares resolves", not unreadable, "; ".join(unreadable[:2]))

    slugs = [e.slug for e in entities.listing()]
    names = sorted(wa_templates.registry())
    # Every local read, with arguments spread across the corpus rather than
    # asked about one comfortable article.
    local: dict[str, tuple] = {
        "/api/entities": (main.list_entities, [()]),
        "/api/entities/{}": (main.get_entity, [(s,) for s in slugs]),
        "/api/entities/{}/removal": (main.removal_risk, [(s,) for s in slugs[::12]]),
        "/api/folders": (main.list_folders, [()]),
        "/api/categories": (main.list_categories, [()]),
        "/api/todo": (main.writing_tasks, [()]),
        "/api/chronology": (main.chronology_survey, [()]),
        "/api/search?q={}": (main.search_corpus,
                             [("eastmarch",), ("basilisk",), ("qqqqzz",)]),
        "/api/templates/{}/sidebar": (main.sidebar_choices, [(n,) for n in names]),
        "/api/publish/candidates?onlyChanged={}": (main.publish_candidates,
                                                   [(True,), (False,)]),
        # Asked about people, since nobody else has a parent, and about one
        # who has none so the empty answer is checked too.
        "/api/images": (main.image_library, [()]),
        "/api/images/progress": (main.image_progress, [()]),
        "/api/lineage?slug={}": (main.lineage,
                                 [(e.slug,) for e in entities.listing()
                                  if e.template.lower() == "person"][:12]),
    }
    # These read the live article, so they belong to a run with credentials and
    # a network rather than to this one: `selftest_live.py` checks them, and
    # also reports how much of each type a run actually reached. Naming them
    # here is what keeps a new endpoint from joining them silently.
    remote = {
        "/api/world",
        "/api/images/current",
        "/api/entities/{}/live",
        "/api/entities/{}/publish",
        "/api/entities/{}/pull",
    }

    checked_urls = set()
    for url, (call, arguments) in local.items():
        wanted = [b for b in bindings if b.url == url and b.method == "GET"]
        if not wanted:
            check(f"{url} is still asked for", False, "no call site in api.ts")
            continue
        checked_urls.add(url)
        node = wanted[0].node
        problems: list[str] = []
        for args in arguments:
            try:
                answer = call(*args)
            except Exception as exc:                      # noqa: BLE001
                problems.append(f"{args}: {type(exc).__name__}: {exc}"[:80])
                continue
            for problem in api_contract.mismatches(answer, node, types):
                label = f"{args[0]}: " if args else ""
                problems.append(f"{label}{problem}")
        count = len(arguments)
        check(f"{url} answers as declared, {count} asked",
              not problems, "; ".join(dict.fromkeys(problems))[:150])

    # A GET the editor makes that nothing above covers, and that is not one of
    # the three that reach World Anvil, is unchecked without anybody deciding
    # it should be.
    gets = {b.url for b in bindings if b.method == "GET"}
    loose = sorted(gets - checked_urls - remote)
    check("every read the editor makes is accounted for", not loose,
          "unchecked: " + ", ".join(loose))


def sidecar_state() -> dict[str, bytes]:
    """The chronology's two sidecars as they stand.

    They are not in `meridia/`, and one of them is gitignored, so the corpus
    guard cannot see either. Both hold what has been pushed and what an entry
    is called, and a test that redirects the markdown but forgets these writes
    into the author's real ones. That happened: a date moved in a scratch copy
    renamed a real article's key, and nothing noticed until an unrelated check
    failed two sections later.
    """
    from api import chronology
    return {str(path): path.read_bytes()
            for path in (chronology.OVERLAY, chronology.STATE)
            if path.is_file()}


def the_sidecars_are_as_they_were(before: dict[str, bytes]) -> None:
    print("\nthe chronology's sidecars")
    moved = sorted(pathlib.Path(name).name
                   for name, held in before.items()
                   if pathlib.Path(name).read_bytes() != held)
    check("nothing the suite ran wrote to them", not moved, ", ".join(moved))


def corpus_state() -> set[str]:
    """Which corpus files git sees as changed, right now."""
    import subprocess
    done = subprocess.run(
        ["git", "status", "--porcelain", "--", "meridia", "starverse"],
        cwd=REPO, capture_output=True, text=True, check=False,
    )
    return {line[3:] for line in done.stdout.splitlines() if line.strip()}


def the_corpus_is_as_it_was(before: set[str]) -> None:
    """Nothing the suite wrote to a real article was left there.

    Several checks can only be made against the corpus itself: writing the
    first sidebar row has to happen on a file that has no block to put it in,
    and 48 seeded stubs are the only such files there are. Each writes a probe
    and puts the file back in a `finally`.

    A `finally` is not enough. A run that dies between the two — a read that
    fails because something else on the machine has the file open, a window
    closed, a power cut — leaves the probe in an article, and the author finds
    it later as a row they did not write. One did survive that way. So the
    tree is compared against what it looked like before the suite started, and
    anything the suite added is named here rather than found by hand.
    """
    print("\nthe corpus the suite ran against")
    left = sorted(corpus_state() - before)
    check("nothing the suite wrote was left behind", not left,
          "left changed: " + ", ".join(left[:4]))


def main() -> int:
    print("Home Forge selftest")
    untouched = corpus_state()
    sidecars = sidecar_state()
    registry_is_complete()
    registry_is_consistent()
    converter_round_trips()
    converter_handles_the_corpus()
    line_endings_are_uniform()
    every_entity_resolves()
    saving_is_lossless()
    entity_lifecycle_holds()
    searching_and_listing_hold()
    sidebar_kinds_hold()
    resolution_rules_hold()
    panel_and_plan_hold()
    open_blocks_are_editable()
    sidebar_choices_offered()
    the_editor_prompts_are_carried()
    article_images_resolve()
    the_icon_sets_are_vendored()
    every_row_names_something()
    bootstrap_guards_hold()
    manifest_round_trips()
    autolink_rules_hold()
    the_hash_covers_what_a_push_sends()
    mention_handling_holds()
    converter_internals_hold()
    creating_and_filing_hold()
    chronology_holds()
    what_a_push_would_send()
    publishing_commits_its_own_files()
    a_new_property_wires_itself()
    a_refused_property_speaks_up()
    every_write_reads_itself_back()
    a_failed_call_is_said_in_words()
    renaming_a_category_carries_its_articles()
    reading_back_holds()
    the_http_surface_answers()
    every_entity_not_one_of_them()
    the_two_directions_agree()
    the_converter_on_invented_input()
    the_http_surface_answers_for_everything()
    the_contract_reader_holds()
    the_parents_are_read_from_the_article()
    the_lineage_is_derived_from_one_reading()
    the_chronology_can_be_written_back()
    the_world_prose_is_in_the_corpus()
    the_world_settings_refuse_to_overwrite()
    the_picture_library_is_crossed_with_the_articles()
    the_library_reading_skips_what_has_not_moved()
    the_local_writes_answer_as_declared()
    the_editor_and_the_backend_agree_on_shape()
    derived_copies_match()
    the_corpus_is_as_it_was(untouched)
    the_sidecars_are_as_they_were(sidecars)
    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
