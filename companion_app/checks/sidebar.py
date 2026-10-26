"""The sidebar: label and value pairs, and the panel composed from them.

This is where a template's short fields are filled, so it is where a row can
reach the wrong field or a drop-down can carry a value the editor would never
offer. A panel written by hand is never composed over, which is the check that
keeps somebody's own markup safe.
"""

from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check, pick, put_back, stand_in, warn  # noqa: E402

# The articles these checks name, or others of the same kind once the
# author has renamed or removed one. See `stand_in`.
EASTMARCH = stand_in("eastmarch", "organization")
RIVERMOUTH = stand_in("rivermouth", "settlement")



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


def sidebar_choices_offered() -> None:
    """What the row editor offers for a label, and whether it is the whole list."""
    print("\nsidebar row choices")
    from wa import sidebar as wa_sidebar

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
    check("every template with a sidebar knows all four open blocks",
          all(len(wa_templates.open_blocks(t)) == (0 if t in wa_templates.BARE else 4)
              for t in wa_templates.registry()))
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
    check("the header's common fields lead the order, then the naming fields",
          labels[:4] == ["Pronunciation", "Subheading", "Credits", "Honorific / Title"],
          ", ".join(labels[:4]))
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
    # 81 fields the editor does not show and the API never returns, and 3 the
    # API returns that World Anvil fills in from other articles. They stay in
    # the reference for the record and cannot be offered. Nothing is held back
    # for want of a widget any more: every kind was read from the editor's DOM.
    def source(template: str, key: str) -> str:
        field = next(f for f in wa_templates.fields(template) if f.key == key)
        return wa_sidebar.filled_from(field, template)
    check("a field filled from elsewhere names where, for its own template",
          source("species", "children") == "each species' Parent species"
          and source("location", "children") == "each location's Location Under",
          source("species", "children"))
    held = [f.note for t in wa_templates.registry()
            for f in wa_templates.fields(t) if not f.offered]
    check("the reference still records what it cannot offer",
          len(held) == 84 and held.count(wa_templates.ABSENT) == 81
          and held.count(wa_templates.MIRRORED) == 3,
          "%d total, %d absent, %d mirrored, %d without a kind"
          % (len(held), held.count(wa_templates.ABSENT),
             held.count(wa_templates.MIRRORED),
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


def panel_and_plan_hold() -> None:
    """What the planner puts in each bucket, and what it composes."""
    print("\nsidebar planning")
    from wa import sidebar as wa_sidebar

    for slug, template in ((EASTMARCH, "organization"), (RIVERMOUTH, "settlement")):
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
    warn("no article carries a block the registry does not list", not gaps,
          ", ".join(sorted(gaps)))

    # Writing one for the first time has to reach the file. The inserter used
    # to order by body and footer alone and silently left a block unwritten.
    # On a nation whose Sidebar Top is still empty, which Eastmarch's was until
    # the author fills it.
    def top_empty(e) -> bool:  # noqa: ANN001
        if not (entities.find(e.slug).parent / "wa-article.bbcode").is_file():
            return False
        return not next((f["value"] for f in entities.detail(e.slug)["fields"]
                         if f["label"] == "Sidebar Top"), "x").strip()

    blank = pick("write a Sidebar Top for the first time on", top_empty,
                 template="organization")
    if blank is None:
        return
    slug = blank.slug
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
              f"{slug}: {got!r}")
        check("and it reaches the publishing copy",
              b"Selftest probe." in copy.read_bytes())
    finally:
        put_back(path, before)
        entities.rebuild(path.parent)
    check("and the files are left as they were",
          path.read_bytes() == before and copy.read_bytes() == derived)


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
    from wa import manifest as wa_manifest
    from wa import properties as wa_properties
    from api import entities as ents
    from api import publish

    invented = wa_properties.Property(front="wa_selftest", key="selftest",
                                      label="a made-up property", kind="text")
    path = ents.find(RIVERMOUTH)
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
        put_back(path, before)
    check("the corpus is as it was found", path.read_bytes() == before)


def a_refused_property_speaks_up() -> None:
    """A property World Anvil cannot take is named, never quietly dropped."""
    print("\na property that cannot be sent")
    from api import entities as ents
    from api import publish

    path = ents.find(RIVERMOUTH)
    before = path.read_bytes()
    try:
        ents.set_frontmatter(RIVERMOUTH, {"wa_category": "No Such Category Here"})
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
        put_back(path, before)
    check("the file is as it was found", path.read_bytes() == before)


def several_articles_in_one_row() -> None:
    """A row naming several articles, including one whose title has a slash.

    "Druids/Druidism" is one article. Beside another it is written with ";",
    and resolving split on "/" first and gave up before ";" was tried. The
    article lookup is stood in for, so only the splitting is checked.
    """
    print("\nseveral articles in one row")
    from wa import sidebar as wa_sidebar
    from wa import templates as wa_templates

    titles = {"Druids/Druidism": "d", "Star League": "s", "Order of Dawn": "o"}

    def looked_up(field, value, template=""):  # noqa: ANN001, ANN202, ARG001
        if value.strip() in titles:
            return {"id": titles[value.strip()], "title": value.strip()}
        raise wa_sidebar.Unresolved(f"no article titled {value.strip()!r}")

    field = next(f for f in wa_templates.fields("location", "sidebar")
                 if f.key == "contenders")
    was = wa_sidebar.resolve
    try:
        wa_sidebar.resolve = looked_up
        ids = lambda value: [r["id"] for r in wa_sidebar.resolve_many(field, value, "location")]  # noqa: E731
        check("a title holding a slash resolves whole", ids("Druids/Druidism") == ["d"])
        check("the corpus's own slash splits two titles",
              ids("Star League/Order of Dawn") == ["s", "o"])
        check("a slashed title beside another is found through ';'",
              ids("Druids/Druidism; Star League") == ["d", "s"])
        try:
            wa_sidebar.resolve_many(field, "Star League / Nowhere", "location")
            check("a part naming nothing is reported", False, "it resolved")
        except wa_sidebar.Unresolved as exc:
            check("a part naming nothing is reported, by name", "Nowhere" in str(exc),
                  str(exc))
    finally:
        wa_sidebar.resolve = was

    # Included Organizations is filled from each organization's HQ field, and
    # pushing Earth's was refused, which stopped the whole push.
    included = next(f for f in wa_templates.fields("location", "sidebar")
                    if f.key == "includedOrganizations")
    try:
        wa_sidebar.resolve_many(included, "Star League", "location")
        check("Included Organizations is not sent from the location", False, "it resolved")
    except wa_sidebar.Unresolved as exc:
        check("Included Organizations is not sent from the location, and says where it is set",
              "Geographic Location" in str(exc), str(exc))
    offered = {row["label"]: row for row in wa_sidebar.field_choices("location")}
    row = offered.get("Included Organizations") or {}
    check("and the editor is told, and does not suggest it",
          bool(row.get("inverse")) and row.get("offered") is False, str(row)[:120])


def an_emptied_row_clears_its_field() -> None:
    """A row left empty clears the field on World Anvil; a row taken out does not.

    Taking rows out of Tai Tzu-Lan's sidebar changed nothing on the article,
    and nothing could. Built from a scratch file, so no article is named.
    """
    print("\nan emptied sidebar row")
    import tempfile

    from api import publish
    from wa import manifest as wa_manifest
    from wa import push as wa_push
    from wa import sidebar as wa_sidebar

    text_label = next(label for label, key in
                      wa_templates.publishable_header("person").items())
    links = wa_templates.sidebar_links("person")
    single = next((label for label, f in links.items()
                   if not f.is_multi and not wa_sidebar.filled_from(f, "person")), None)
    multi = next((label for label, f in links.items()
                  if f.is_multi and not wa_sidebar.filled_from(f, "person")), None)
    rows = [text_label] + [label for label in (single, multi) if label]
    body = ("---\nentity: scratch\ntype: person\nwa_template: person\n---\n\n"
            "# Scratch\n\n## Vital Statistics\n\n"
            + "\n".join(f"- **{label}:**" for label in rows) + "\n")
    with tempfile.TemporaryDirectory() as folder:
        canon = pathlib.Path(folder) / "scratch" / "canon.md"
        canon.parent.mkdir()
        canon.write_text(body, encoding="utf-8")
        check("the empty rows are read as cleared",
              wa_sidebar.cleared_rows(canon) == rows, str(wa_sidebar.cleared_rows(canon)))
        plan = wa_sidebar.sidebar_plan(canon, "person")
        key = wa_templates.publishable_header("person")[text_label]
        check("an empty text row is sent as empty", plan["text"].get(key) == "",
              str(plan["text"]))
        check("and so reaches what a push compares", wa_push.local_fields(canon).get(key) == "")
        cleared = [row for row in plan["links"] if row.get("clear")]
        check("an empty link row clears its link", len(cleared) == len(rows) - 1,
              str(plan["links"]))
        hashed = wa_manifest._publishable(canon, "person")
        check("and the hash sees it", all(hashed.get(r["key"]) == "" for r in cleared))
        canon.write_text(body + "- **Not A Field:**\n", encoding="utf-8")
        check("the rows a push takes out once cleared are the ones it sent, and no other",
              wa_sidebar.sent_clears(canon, "person") == rows,
              str(wa_sidebar.sent_clears(canon, "person")))

        canon.write_text(body.split("## Vital Statistics")[0], encoding="utf-8")
        check("a row taken out clears nothing",
              not wa_sidebar.cleared_rows(canon)
              and key not in wa_push.local_fields(canon))

    # Once a push has the site empty there, the row is taken out and the rest
    # of the block is left as it was.
    entity = pick("a Person with sidebar rows",
                  lambda e: e.template == "person" and bool(entities.detail(e.slug)["sidebar"]))
    if entity:
        path = entities.find(entity.slug)
        before = path.read_bytes()
        try:
            rows = entities.detail(entity.slug)["sidebar"]
            kept = [r for r in rows if r["label"] != text_label]
            entities.rewrite_sidebar(entity.slug, [*kept, {"label": text_label, "value": ""}])
            tidied = publish._tidy_clears(entity.slug)
            check("a cleared row is taken out once the push is done with it",
                  tidied == [text_label]
                  and entities.detail(entity.slug)["sidebar"] == kept,
                  str(tidied))

            # A row the save leaves out is kept, emptied, so the push still
            # clears it. Aldwin I lost Given Name and Family Name that way:
            # the rows went, and the site kept both.
            entities.rewrite_sidebar(entity.slug, [*kept, {"label": text_label, "value": "x"}])
            entities.rewrite_sidebar(entity.slug, kept)
            check("a sent row left out of a save comes back empty, where it stood",
                  entities.detail(entity.slug)["sidebar"]
                  == [*kept, {"label": text_label, "value": ""}],
                  str(entities.detail(entity.slug)["sidebar"])[-120:])
            entities.rewrite_sidebar(entity.slug, kept, keep_cleared=False)
            check("unless the caller means it gone",
                  entities.detail(entity.slug)["sidebar"] == kept)
        finally:
            put_back(path, before)

    payload = publish._payload({
        "changed": [], "sidebarPanel": None, "metadata": [],
        "sidebarLinks": [
            {"key": "one", "clear": True, "multi": False, "differs": True},
            {"key": "many", "clear": True, "multi": True, "differs": True},
            {"key": "gone", "clear": True, "multi": False, "differs": False}]})
    check("a cleared link goes as null, several as an empty list, and an empty one not at all",
          payload == {"one": None, "many": []}, str(payload))

    # A number goes empty as null: an empty string for Age or a year was
    # refused whole, with a 422 naming the database update.
    person = pick("a Person article", lambda e: e.template == "person")
    if person:
        payload = publish._payload(
            {"slug": person.slug, "changed": [{"key": "age"}, {"key": "dod"}, {"key": "firstname"}],
             "sidebarLinks": [], "sidebarPanel": None, "metadata": []},
            {"age": "", "dod": "", "firstname": ""})
        check("Age and the years clear with null, and a name with an empty string",
              payload == {"age": None, "dod": None, "firstname": ""}, str(payload))
