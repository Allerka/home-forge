"""The template registry, which every other check reads through.

`docs/TEMPLATES.md` is both the reference a person reads and the file
`wa_templates` parses, so an edit to it reaches the tooling and the
documentation at once. These are the checks that it parsed into what it says
it did.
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

from .report import check, stand_in, warn  # noqa: E402

# The articles these checks name, or others of the same kind once the
# author has renamed or removed one. See `stand_in`.
NORLAND = stand_in("norland", "organization")



def registry_is_complete() -> None:
    print("\ntemplate registry")
    reg = wa_templates.registry()
    check("every template parsed", len(reg) == 26, f"{len(reg)} templates")
    missing_content = [n for n in reg if n not in wa_templates.BARE
                       and "content" not in {f.key for f in reg[n]}]
    check("every template but Prose has Article Content", not missing_content,
          str(missing_content))
    bare = {f.key for f in reg["prose"]}
    check("Prose has its story and no sidebar or Article Content",
          {"prose", "sidenotes", "footnotes"} <= bare and "content" not in bare
          and not any(f.section == "sidebar" for f in reg["prose"]),
          str(sorted(bare)))
    check("Prose creates as prose", wa_templates.create_type("prose") == "prose")
    missing_footnotes = [n for n in reg if "footnotes" not in {f.key for f in reg[n]}]
    check("every template has Footnotes", not missing_footnotes, str(missing_footnotes))
    check("MilitaryConflict create value is camelCase",
          wa_templates.create_type("militaryconflict") == "militaryConflict")
    # Every template was probed with a create. Only this one is refused under
    # its own name, and the world's Generic article reports "article".
    check("Generic creates as an article",
          wa_templates.create_type("generic") == "article",
          wa_templates.create_type("generic"))


def registry_is_consistent() -> None:
    """Every field classifies, and the label/key mapping is reversible."""
    print("\ntemplate field classification")
    unclassified, both_ways = [], []
    for template in wa_templates.registry():
        for f in wa_templates.fields(template):
            if f.kind not in ("text", "choice", "switch", "link", "multi", "other"):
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


def link_shapes_match_the_site() -> None:
    """A link field takes the shape the site gives it back.

    The reference says whether a link field holds one article or several, and a
    push sends `{"id": ...}` or a list of them on its word. Settlement's Related
    Ethnicities was written down as one, the site holds a list there, and
    World Anvil refused Norland City's push with a 422 about converting "3" to
    a uuid. The cached articles are the evidence, so this warns.
    """
    print("\nlink field shapes")
    wrong = set()
    for path in (HERE / "schemas" / "articles").glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        template = (article.get("templateType") or "").lower()
        if template not in wa_templates.registry():
            continue
        for f in wa_templates.fields(template):
            value = article.get(f.key)
            if not f.link_class or value in (None, [], {}):
                continue
            if isinstance(value, list) != f.is_multi:
                wrong.add(f"{template}.{f.key}")
    warn("every link field is declared one or several as the site holds it",
         not wrong, ", ".join(sorted(wrong)))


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
    # Document's prompts were never read off the editor, and the reference's
    # own line for each stands in until they are.
    check("a field with no captured prompt takes the reference's line",
          "document" not in hints
          and wa_templates.hint("document", "clauses") == "How content is divided and categorized.",
          wa_templates.hint("document", "clauses"))

    # The editor's headings over runs of fields, The Conflict and the rest.
    conflict = wa_templates.fields("militaryconflict", "body")
    groups = [f.group for f in conflict]
    check("a field carries the heading of the run it sits in",
          {f.label: f.group for f in conflict}.get("Prelude") == "The Conflict"
          and {f.label: f.group for f in conflict}.get("Legacy") == "Historical Significance",
          str(groups))
    check("and Article Content and Footnotes stand outside every run",
          conflict[0].group == "" and conflict[-1].group == "", f"{groups[0]!r}, {groups[-1]!r}")
    check("no label starts in lower case",
          not [f.label for t in wa_templates.registry() for f in wa_templates.fields(t)
               if f.label[:1].islower()])

    # The open-ended blocks describe themselves, since what they do is ours
    # rather than World Anvil's, so their own wording is not overwritten.
    shown = {f["label"]: f["hint"] for f in entities.detail(NORLAND)["fields"]}
    check("a block keeps the wording this tool gives it",
          shown["Sidebar Panel Top"].startswith(("While this is empty", "Composed from")),
          shown["Sidebar Panel Top"][:40])
    check("and a template field takes World Anvil's",
          shown["Culture"].startswith("An organization's culture"), shown["Culture"][:40])


def a_label_in_the_wrong_case_is_put_right() -> None:
    """A heading or row written under a label's old case is matched to its field.

    The First Barbarian Wars' Engagement was saved as `## engagement` minutes
    before the label became `Engagement`, and the editor then showed it empty.
    Built on a scratch file, so no article is touched.
    """
    print("\nlabels in the wrong case")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "probe" / "canon.md"
        path.parent.mkdir()
        path.write_text("\n".join([
            "---", "entity: probe", "wa_template: militaryconflict", "---", "",
            "# Probe", "", "## Vital Statistics", "", "- **result:** A draw", "",
            "## Prelude", "", "- **result:** stays, being prose", "",
            "## engagement", "", "The battle.", "", "## Not A Field", "", "Kept.", "",
        ]), encoding="utf-8", newline="\n")
        healed = entities.heal_label_case([path])
        text = path.read_text(encoding="utf-8")
        check("a heading in the wrong case takes its field's label",
              "## Engagement\n\nThe battle." in text and "## engagement" not in text,
              text[-80:])
        check("so does a sidebar row, and a list item in the prose does not",
              "- **Result:** A draw" in text and "- **result:** stays" in text)
        check("a heading naming no field is left alone", "## Not A Field" in text)
        check("and the file is reported, once", healed == [path], str(healed))
        check("a second pass finds nothing", entities.heal_label_case([path]) == [])


def a_switch_reads_and_sends_as_the_site_keeps_it() -> None:
    """Is it Extinct? is a Yes or No row here and a boolean on the site.

    Every Species article returns `isExtinct` as true, false or null. The row is
    compared as text, "Yes" or empty, and sent as the boolean. Built on scratch
    files, so no article is touched.
    """
    print("\nswitches")
    import tempfile

    from wa import sidebar as wa_sidebar

    check("Is it Extinct? is a Species switch",
          wa_templates.switch_keys("species") == {"isExtinct"},
          str(wa_templates.switch_keys("species")))
    check("and is offered as a sidebar value",
          wa_templates.publishable_sidebar("species").get("Is it Extinct?") == "isExtinct")
    offered = {r["label"]: r for r in wa_sidebar.field_choices("species")}
    row = offered.get("Is it Extinct?") or {}
    check("the editor offers it as a closed list of Yes and No",
          row.get("kind") == "choice" and row.get("closed")
          and row.get("options") == ["Yes", "No"], str(row))

    check("a live true reads as Yes", wa_templates.as_text(True) == "Yes")
    check("false and null read as nothing",
          wa_templates.as_text(False) == wa_templates.as_text(None) == "")

    def plan_for(value: str) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "probe" / "canon.md"
            path.parent.mkdir()
            path.write_text("\n".join([
                "---", "entity: probe", "wa_template: species", "---", "",
                "# Probe", "", "## Vital Statistics", "",
                f"- **Is it Extinct?:** {value}", "",
            ]), encoding="utf-8", newline="\n")
            return wa_sidebar.sidebar_plan(path, "species")

    yes, no, odd = plan_for("Yes"), plan_for("No"), plan_for("Mostly")
    check("a row saying Yes is held as Yes", yes["text"].get("isExtinct") == "Yes",
          str(yes["text"]))
    check("a row saying No is held as off", no["text"].get("isExtinct") == "",
          str(no["text"]))
    check("anything else is refused and not sent",
          "isExtinct" not in odd["text"]
          and any(w["key"] == "isExtinct" for w in odd["warnings"]), str(odd["warnings"]))

    from api import publish
    species = next((e for e in entities.listing() if e.template == "species"), None)
    if species is None:
        warn("a switch goes out as a boolean", False, "no Species article to stand in")
        return
    plan = {"slug": species.slug,
            "changed": [{"key": "isExtinct"}, {"key": "lifespan"}],
            "sidebarLinks": [], "sidebarPanel": None}
    on = publish._payload(plan, {"isExtinct": "Yes", "lifespan": "40 years"})
    off = publish._payload(plan, {"isExtinct": "", "lifespan": "40 years"})
    check("a switch goes out as true or false, and text stays text",
          on["isExtinct"] is True and off["isExtinct"] is False
          and on["lifespan"] == "40 years", f"{on}, {off}")


def a_rank_carries_its_comparative_weight() -> None:
    """Comparative Weight is a number box, and an emptied one goes out as null."""
    print("\ncomparative weight")
    from api import publish
    field = next((f for f in wa_templates.fields("rank") if f.key == "weight"), None)
    check("Rank has Comparative Weight as a number",
          field is not None and field.label == "Comparative Weight"
          and field.input == "number" and field.section == "sidebar", str(field))
    check("and it is offered as a sidebar value",
          wa_templates.publishable_sidebar("rank").get("Comparative Weight") == "weight")
    check("and is cleared with null", "weight" in publish._cleared_as_null("rank"))


def fields_set_aside_name_fields() -> None:
    """The fields each kind of article sets aside are fields its template has."""
    print("\nfields set aside")
    from wa import fieldsets

    stray = [f"{kind}: {label}" for kind, (template, _, labels) in fieldsets.ASIDE.items()
             for label in labels
             if label not in {f.label for f in wa_templates.fields(template)}]
    check("every label set aside names a field of its template", not stray,
          ", ".join(stray[:4]))
    check("both eras share a kind",
          fieldsets.aside("meridia/persons", "person")
          == fieldsets.aside("starverse/persons", "person") != [])
    check("a folder not named sets nothing aside",
          fieldsets.aside("meridia/cities", "settlement") == [])
    check("nor does an article of another template",
          fieldsets.aside("meridia/persons", "organization") == [])
    # The editor reads the list from the article's view.
    check("an article's view carries its kind's list",
          "Worship" in entities.detail(NORLAND)["aside"]
          if entities.find(NORLAND).parent.parent.name == "nations"
          else isinstance(entities.detail(NORLAND)["aside"], list))
    # And the to-do page does not count them among a short article's empty fields.
    from api import todo
    path = entities.find(NORLAND)
    aside = set(entities.detail(NORLAND)["aside"])
    check("a field set aside is not counted empty on the to-do page",
          not aside & set(todo._empty_fields(path)))
