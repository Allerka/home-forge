"""The one place that says which fields a World Anvil template has.

Parsed from `docs/TEMPLATES.md`, which was captured from the article editor and has
been confirmed against live granularity-2 responses.

`TEMPLATES.md` lists most fields in tables, but describes the wrapper fields in
prose: "Article Content (`content`), then five groups, then Footnotes
(`footnotes`)". Ten of the twenty-six templates say it that way, so a parser that
reads only tables loses `content` and `footnotes` on Person, Species, Ethnicity
and seven others. Those fields are common to every template, so they are added
here rather than relied on being written out.

Sections are normalised to: "body", "header", "sidebar", "footer".
"""

from __future__ import annotations

import functools
import json
import pathlib
import re
from dataclasses import dataclass

TEMPLATES_MD = (pathlib.Path(__file__).resolve().parent.parent
                / "docs" / "TEMPLATES.md")
HINTS_JSON = pathlib.Path(__file__).resolve().parent.parent / "schemas" / "_hints.json"


@functools.lru_cache(maxsize=1)
def _hints() -> dict[str, dict[str, str]]:
    """The prompt World Anvil prints under each field, read off the editor.

    It is the site's own wording, not ours: what the field is for, and often an
    example. Worth having locally, since the whole point of the app is writing
    without the editor open.
    """
    if not HINTS_JSON.is_file():
        return {}
    try:
        return json.loads(HINTS_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def hint(template: str, key: str) -> str:
    """World Anvil's own prompt for a field, or the reference's line where
    that was never captured."""
    held = _hints().get(template.lower(), {}).get(key, "")
    if held:
        return held
    return next((f.prompt for f in registry().get(template.lower(), [])
                 if f.key == key), "")


# Every template carries these. Article Content opens the body and Footnotes
# closes it, except on Military Formation where Footnotes sits in the footer.
BODY_FIRST = ("Article Content", "content")
BODY_LAST = ("Footnotes", "footnotes")
FOOTNOTES_IN_FOOTER = {"formation"}

# Templates whose editor has neither Article Content nor a sidebar. Prose's
# body is Prose, Commentary and Footnotes alone. The API still returns
# `content` and the four sidebar block keys on a Prose article (Sample Story,
# 12 October 2026), empty, so the keys exist; the editor offers no place to
# fill them and a story page shows nothing there.
BARE = {"prose"}

# The footer is the same on every template. Type links to a Block article.
FOOTER = (
    ("Full Width Footer", "fullfooter"),
    ("Author's Notes", "authornotes"),
)

SECTION_ALIASES = {
    "body": "body",
    "header": "header",
    "footer": "footer",
    "sidebar top": "sidebar",
    "sidebar panel": "sidebar",
    "sidebar bottom": "sidebar",
    "sidebar": "sidebar",
}


# Input kinds that hold text a person types. Everything else on a sidebar is a
# link field wanting an article id, an image, or a drop-down whose accepted
# values have not been captured, and none of those can take prose.
TEXT_INPUTS = frozenset({"input", "textarea", "number", "date", ""})

# A drop-down in the editor, but the API carries the chosen option as a plain
# string: economicsystem holds "Mixed economy", veterancy holds "Veteran".
# Confirmed against every choicesList key the world uses.
CHOICE_INPUTS = frozenset({"choiceslist"})

# An on/off switch in the editor, carried by the API as a JSON boolean: every
# Species article returns `isExtinct` as true, false or null. A Vital
# Statistics row holds it as Yes or No. Locally it is compared as text, "Yes"
# for on and empty for off, so the string comparisons every check and pull
# already make need nothing of their own; `_payload` turns it back into a
# boolean on the way out.
SWITCH_INPUTS = frozenset({"switch"})
SWITCH_ON, SWITCH_OFF = "Yes", "No"


def as_text(value: object) -> str:
    """A live field's value as the text the file would hold for it.

    A switch reads as "Yes" when on and empty when off or unset, so a row
    saying No and a site holding false or null agree.
    """
    if value is True:
        return SWITCH_ON
    if value is None or value is False:
        return ""
    return value if isinstance(value, str) else str(value)


def switch_text(value: str) -> str | None:
    """A row's Yes or No as comparison text, or None when it is neither."""
    word = value.strip().lower()
    if word in ("yes", "true", "on"):
        return SWITCH_ON
    if word in ("no", "false", "off", ""):
        return ""
    return None

# `search → Location` names the class of article the field points at. The API
# carries one as a linked object, `{"id": ...}`, and several as a list of them.
LINK_PREFIX = "search →"
MULTI_MARK = "(multi)"


# A field carrying this note is in the reference for the record and nothing
# else. The editor does not show it and no article has ever returned the key,
# checked across every article in the world rather than one sample, since an
# empty link field is left out of a response entirely. Two kinds sit here: the
# far side of a relationship another article owns, which World Anvil fills in
# itself, and fields that appear to be gone — `pastRanks`, whose label in this
# file reads "Past Rabks".
ABSENT = "not on the editor page, never returned by the API"

# A field World Anvil fills in itself from other articles pointing at this one.
# The API returns it and the editor does not show it, so it is read and never
# written: Norlish's Related Organizations is Norland's Related Ethnicities
# seen from the other end.
MIRRORED = "not on the editor page, filled in from other articles"

# Read off the editor page of a probe article, which gave the label and the key
# and not the widget. Nothing can be offered for one until a real article of
# that template shows what it takes.
UNKNOWN_KIND = "from the editor; input kind not captured"


@dataclass(frozen=True)
class Field:
    label: str
    key: str
    section: str
    input: str = ""
    note: str = ""
    # The editor's heading over a run of fields — The Conflict, Historical
    # Significance — written in TEMPLATES.md as a bold line ending "— group".
    group: str = ""
    # What the field is for, in a line, where the reference's table carries
    # one. Shorter than World Anvil's own prompt, and used where that was
    # never captured.
    prompt: str = ""

    @property
    def offered(self) -> bool:
        """Whether a person can be asked to fill this field."""
        return self.note not in (ABSENT, UNKNOWN_KIND, MIRRORED)

    @property
    def mirrored(self) -> bool:
        """Filled in by World Anvil from the other end of a relationship."""
        return self.note == MIRRORED

    @property
    def holds_text(self) -> bool:
        return self.input.lower() in TEXT_INPUTS

    @property
    def is_choice(self) -> bool:
        return self.input.lower() in CHOICE_INPUTS

    @property
    def is_switch(self) -> bool:
        return self.input.lower() in SWITCH_INPUTS

    @property
    def link_class(self) -> str:
        """The class of article this field points at, empty if it points at none.

        `typeSearch` is the template's own Type field, which points at a World
        Anvil taxonomy rather than at an article.
        """
        if self.input.lower() == "typesearch":
            return "Type"
        if not self.input.startswith(LINK_PREFIX):
            return ""
        return self.input[len(LINK_PREFIX):].replace(MULTI_MARK, "").strip()

    @property
    def is_multi(self) -> bool:
        return MULTI_MARK in self.input

    @property
    def kind(self) -> str:
        """How a value for this field has to be sent: text, choice, switch,
        link, multi.

        Anything else is `other` — an image, a placeholder, a divider — and is
        not something a Vital Statistics row can fill.
        """
        if self.holds_text:
            return "text"
        if self.is_choice:
            return "choice"
        if self.is_switch:
            return "switch"
        if self.link_class:
            return "multi" if self.is_multi else "link"
        return "other"


def _normalise(section: str) -> str:
    """A table with no `###` above it belongs to the body.

    Several templates put their body table straight under the `## Template`
    heading with no sub-heading, so an empty section means body.
    """
    return SECTION_ALIASES.get(section.strip().lower(), "body")


# Templates whose reference says they carry a Portrait Image, filled by
# `_parse`. Every one of them returns a `portrait` key on a live read, the same
# key Person's table gives.
WITH_PORTRAIT: set[str] = set()
PORTRAIT = ("Portrait Image", "portrait", "image")


def _parse() -> dict[str, list[Field]]:
    text = TEMPLATES_MD.read_text(encoding="utf-8")
    out: dict[str, list[Field]] = {}
    current: str | None = None
    headers: dict[str, bool] = {}
    section = group = ""
    for line in text.split("\n"):
        heading = re.match(r"^## (\w+) — ", line)
        if heading:
            current = heading.group(1).lower()
            out.setdefault(current, [])
            section = group = ""
            continue
        sub = re.match(r"^### (.+)$", line)
        if sub:
            section = sub.group(1).strip()
            group = ""
            continue
        # Most templates name their portrait in a sentence, not a table:
        # "Sidebar Top as common (with Portrait Image)". "No Portrait Image on
        # this template" says the opposite.
        if (current and not line.startswith("|") and "Portrait Image" in line
                and not re.search(r"\bNo Portrait Image\b", line)):
            WITH_PORTRAIT.add(current)
        named = re.match(r"^\*\*(.+?)\*\* — group\s*$", line)
        if named:
            group = named.group(1).strip()
            continue
        if not current or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        label, key = cells[0], cells[1]
        if label.lower() == "field":
            # The third column is the input kind on some tables and the editor's
            # own prompt text on others. Only the former is worth keeping.
            has_input = len(cells) > 2 and cells[2].lower() == "input"
            headers[current] = has_input
            continue
        if not key.startswith("`"):
            continue
        kind = cells[2] if headers.get(current) and len(cells) > 2 else ""
        note = cells[3] if len(cells) > 3 else ""
        prompt = cells[2] if not headers.get(current) and len(cells) > 2 else ""
        out[current].append(Field(label, key.strip("`"), _normalise(section), kind, note,
                                  group, prompt))
    return out


# Every template has all four open-ended sidebar blocks. The editor shows them
# together under Sidebar Sections, and every article in the world returns all
# four keys whatever its template. The capture caught them unevenly — Sidebar
# Top is in two templates of twenty-six and Sidebar Bottom in two — so they are
# completed here rather than trusted to the tables.
ALL_OPEN_BLOCKS = (
    ("Sidebar Top", "sidebarcontent"),
    ("Sidebar Panel Top", "sidepanelcontenttop"),
    ("Sidebar Panel Bottom", "sidepanelcontent"),
    ("Sidebar Bottom", "sidebarcontentbottom"),
)

MISSING_FROM_CAPTURE: dict[str, list[Field]] = {}

# The header is the same on every template, and the reference describes it once
# under "Sections common to every template" rather than in each table, so only
# Generic's table lists it. Without this completion a Vital Statistics row could
# publish Pronunciation, Subheading or Credits on a Generic article and nowhere
# else, and the sidebar's label list never offered them.
COMMON_HEADER = (
    ("Icon", "icon", "iconPicker"),
    ("Title", "title", "inputHeader"),
    ("Pronunciation", "pronunciation", "inputSideheader"),
    ("Subheading", "subheading", "inputSubheader"),
    ("Credits", "credits", "textarea"),
    ("Storyteller Seeds", "seeded", "textarea"),
)


def _complete(template: str, fields: list[Field]) -> list[Field]:
    """Add the wrapper fields the reference describes in prose."""
    keys = {f.key for f in fields}
    fields = [Field(label, key, "header", kind)
              for label, key, kind in COMMON_HEADER if key not in keys] + fields
    keys = {f.key for f in fields}
    fields = fields + [f for f in MISSING_FROM_CAPTURE.get(template, [])
                       if f.key not in keys]
    keys = {f.key for f in fields}
    if template not in BARE:
        fields = fields + [Field(label, key, "sidebar", "textarea")
                           for label, key in ALL_OPEN_BLOCKS if key not in keys]
    keys = {f.key for f in fields}
    if template in WITH_PORTRAIT and PORTRAIT[1] not in keys:
        # First in the sidebar, above Sidebar Top, where the editor has it.
        label, key, kind = PORTRAIT
        at = next((i for i, f in enumerate(fields) if f.section == "sidebar"), len(fields))
        fields = fields[:at] + [Field(label, key, "sidebar", kind)] + fields[at:]
    keys = {f.key for f in fields}
    body = [f for f in fields if f.section == "body"]
    rest = [f for f in fields if f.section != "body"]

    if BODY_FIRST[1] not in keys and template not in BARE:
        body.insert(0, Field(*BODY_FIRST, "body"))
    if BODY_LAST[1] not in keys:
        target = "footer" if template in FOOTNOTES_IN_FOOTER else "body"
        if target == "body":
            body.append(Field(*BODY_LAST, "body"))
        else:
            rest.append(Field(*BODY_LAST, "footer"))
    for label, key in FOOTER:
        if key not in keys:
            rest.append(Field(label, key, "footer"))
    return body + rest


_REGISTRY: dict[str, list[Field]] | None = None


def registry() -> dict[str, list[Field]]:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = {t: _complete(t, f) for t, f in _parse().items()}
    return _REGISTRY


def fields(template: str, section: str | None = None) -> list[Field]:
    found = registry().get(template.lower(), [])
    return [f for f in found if section is None or f.section == section]


def label_to_key(template: str, section: str | None = None) -> dict[str, str]:
    return {f.label: f.key for f in fields(template, section)}


def key_to_label(template: str, section: str | None = None) -> dict[str, str]:
    return {f.key: f.label for f in fields(template, section)}


# The editor's template name, as TEMPLATES.md spells it, keyed by the lower-case
# registry name. Needed because the create value is case-sensitive.
def _editor_names() -> dict[str, str]:
    text = TEMPLATES_MD.read_text(encoding="utf-8")
    return {m.group(1).lower(): m.group(1)
            for m in re.finditer(r"^## (\w+) — ", text, re.M)}


# The one template whose create value is not its own name. `PUT /article` with
# templateType "generic" is refused — "Invalid templateType given, 'generic'" —
# and the world's own Generic article reports templateType "article".
CREATE_TYPE = {"generic": "article"}


def create_type(template: str) -> str:
    """The value `PUT /article` wants in templateType.

    It is the entityClass with its first character lowered. MilitaryConflict ->
    militaryConflict is the only one where the distinction shows: every other
    template is a single word and the two spellings coincide.

    Confirmed by a create on all twenty-five templates that accept one, against
    a probe article per template. Only `generic` is refused, and it is mapped
    above.
    """
    name = template.lower()
    if name in CREATE_TYPE:
        return CREATE_TYPE[name]
    name = _editor_names().get(name, template)
    return name[0].lower() + name[1:]


def _own_field(f: Field) -> bool:
    """False for the panel and layout slots, which hold no short value."""
    return not f.key.startswith(("sidepanel", "sidebar"))


def publishable_sidebar(template: str) -> dict[str, str]:
    """Label to key for the sidebar fields whose value goes over as a string.

    Typed text and drop-downs both qualify: the editor picks a drop-down from
    a list, but the API carries the chosen option as a plain string. Link
    fields are left out, because those want an article id and a title string
    would replace a working link with text that only looks like one. A switch
    is in, compared as text and sent as a boolean (`SWITCH_INPUTS`).
    """
    return {f.label: f.key for f in fields(template, "sidebar")
            if f.kind in ("text", "choice", "switch") and _own_field(f)}


def switch_keys(template: str) -> set[str]:
    """The keys of this template's on/off switches."""
    return {f.key for f in fields(template) if f.is_switch}


def sidebar_links(template: str) -> dict[str, Field]:
    """Label to field for the sidebar fields that point at another article."""
    return {f.label: f for f in fields(template, "sidebar")
            if f.kind in ("link", "multi") and _own_field(f)}


# Header fields this tool will not write, whatever a row says. `title` is the
# article's name and belongs to renaming, `icon` is a picker rather than text,
# and `seeded` is Storyteller Seeds, which is author-only.
HEADER_NOT_PUBLISHED = frozenset({"title", "icon", "seeded"})

# The open-ended block a composed panel is written into. Sidebar Panel Top is
# on 24 of the 26 templates, Settlement included, and is where the author
# already put Eastmarch's and Southmere's Symbol by hand.
PANEL_KEY = "sidepanelcontenttop"

# Where a template's composed rows go, where it is not the panel at the top.
# A character's are incidental — a personality type, a favourite colour — and
# belong under the fields, inside the panel rather than below the whole of it.
PANEL_KEY_BY_TEMPLATE = {"person": "sidepanelcontent"}


def panel_key(template: str) -> str:
    return PANEL_KEY_BY_TEMPLATE.get(template.lower(), PANEL_KEY)


def panel_field(template: str) -> Field | None:
    """The open-ended sidebar block this template's composed rows go into."""
    key = panel_key(template)
    return next((f for f in fields(template, "sidebar") if f.key == key), None)


def publishable_header(template: str) -> dict[str, str]:
    """Label to key for the short header values a Vital Statistics row can fill.

    The Character naming widgets live here rather than in the body — Honorific,
    Given Name, Family Name, Maiden Name and the rest — along with
    Pronunciation, Subheading and Credits. All are carried as plain strings,
    checked against every article the world holds.
    """
    return {f.label: f.key for f in fields(template, "header")
            if f.key not in HEADER_NOT_PUBLISHED}


# The sidebar's open-ended blocks. These sit in the sidebar section but hold
# prose and markup rather than a short value, so they are written as their own
# `## Label` section like a body field instead of as a Vital Statistics row.
# Sidebar Panel Top is on 24 of the 26 templates; Sidebar Top and Sidebar Bottom
# are on a few.
OPEN_BLOCK_KEYS = ("sidebarcontent", "sidepanelcontenttop",
                   "sidepanelcontent", "sidebarcontentbottom")


def open_blocks(template: str) -> dict[str, str]:
    """Label to key for the sidebar blocks that take free text."""
    return {f.label: f.key for f in fields(template, "sidebar")
            if f.key in OPEN_BLOCK_KEYS}


def publishable(template: str) -> dict[str, str]:
    """Label to key for everything that gets pasted or pushed.

    The body and footer, and the sidebar's open-ended blocks. The rest of the
    sidebar holds short values and comes from the canon file's Vital Statistics
    block instead. The blocks come first, because Sidebar Top is what a reader
    meets before anything else on the page.
    """
    out = open_blocks(template)
    out.update(label_to_key(template, "body"))
    out.update(label_to_key(template, "footer"))
    return out


if __name__ == "__main__":
    reg = registry()
    print("%-18s %5s %5s %5s %5s" % ("template", "all", "body", "side", "foot"))
    for name in sorted(reg):
        print("  %-16s %5d %5d %5d %5d" % (
            name, len(reg[name]),
            len(fields(name, "body")), len(fields(name, "sidebar")),
            len(fields(name, "footer")),
        ))
    missing = [n for n in reg if "content" not in {f.key for f in reg[n]}]
    print("\ntemplates missing content:", missing or "none")
    missing = [n for n in reg if "footnotes" not in {f.key for f in reg[n]}]
    print("templates missing footnotes:", missing or "none")
    print("\ncreate values (templateType for PUT /article):")
    for name in sorted(reg):
        value = create_type(name)
        note = "  <- differs from the registry name" if value != name else ""
        print("  %-18s %s%s" % (name, value, note))
