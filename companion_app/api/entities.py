"""Reading and writing canon files, in the shape the editor wants them.

No FastAPI here. This is the layer between the corpus on disk and the HTTP
layer, so it stays testable without a server.
"""

from __future__ import annotations

import dataclasses
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
from wa import manifest as wa_manifest  # noqa: E402
from api import records  # noqa: E402
from wa import properties as wa_properties  # noqa: E402
from wa import templates as wa_templates  # noqa: E402
from wa import fieldsets as wa_fieldsets  # noqa: E402

# Fed to the sidebar rather than a template field, so it is edited as key/value
# pairs instead of a prose box.
SIDEBAR_SECTION = "Vital Statistics"

# The article's own properties sit among these, and come from the table that
# declares them rather than being spelt out again here.
FRONTMATTER_KEYS = ("entity", "type", "era", "status", "wa_id", "wa_template",
                    "wa_state", "wa_draft", *wa_properties.front_keys(), "nations",
                    "spouses")

# The corpus's own entity kind, where it differs from the World Anvil template.
# Country, Military and Religion are all variant presets on Organization, and a
# variant changes nothing about which fields exist.
TYPE_TO_TEMPLATE = {
    "nation": "organization",
    "country": "organization",
    "religion": "organization",
    "military": "organization",
    "city": "settlement",
    "deity": "person",
    "character": "person",
    "conflict": "militaryConflict",
}


@dataclasses.dataclass
class Field:
    label: str
    key: str
    section: str
    value: str
    # Shown under the label in the editor. Only the open-ended blocks carry
    # one, because only they behave differently from a plain prose field.
    hint: str = ""
    # The editor's heading over the run of fields this one belongs to.
    group: str = ""


@dataclasses.dataclass
class Entity:
    slug: str
    path: str
    title: str
    template: str
    status: str
    wa_id: str | None
    wa_state: str | None
    folder: str
    words: int
    # Where World Anvil files it, as a path: "People / Notable Persons". The
    # folder says what kind of thing it is; this says where a reader finds it.
    category: str
    # Its icon on World Anvil, as the class World Anvil holds ("fa-solid
    # fa-flag", "ra ra-monster-skull"). Empty when it has none.
    icon: str = ""


def _frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out = {}
    for line in text[3:end].split("\n"):
        if ":" in line:
            key, _, value = line.partition(":")
            out[key.strip()] = value.strip()
    return out


def _template_of(front: dict[str, str]) -> str:
    """The World Anvil template for this entity.

    wa_template is authoritative where present. Otherwise the corpus's own
    `type` is mapped, since a file written before wa_template existed still
    names what it is.
    """
    explicit = front.get("wa_template")
    if explicit:
        return explicit
    kind = (front.get("type") or "").lower()
    return TYPE_TO_TEMPLATE.get(kind, kind or "organization")


def _title(text: str, slug: str) -> str:
    for line in text.split("\n"):
        if line.startswith("# ") and "—" in line:
            return line[2:].split("—")[0].strip()
        if line.startswith("# "):
            return line[2:].strip()
    return slug.replace("-", " ").title()


def canon_paths() -> list[pathlib.Path]:
    return sorted(REPO.glob("*/*/*/canon.md"))


# The corpus roots. companion_app holds the tool's own documentation, which is
# not worldbuilding and would only clutter a search of it.
CORPUS_ROOTS = ("meridia", "starverse")


def corpus_paths() -> list[pathlib.Path]:
    """Every markdown file in the corpus, entity or not.

    Searching only canon.md would miss the chronology, the Star League and
    technology references, and every frozen origin draft — together a good half
    of what is written.
    """
    found: list[pathlib.Path] = []
    for root in CORPUS_ROOTS:
        found.extend((REPO / root).rglob("*.md"))
    return sorted(found)


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def summarise(path: pathlib.Path) -> Entity:
    text = _read(path)
    front = _frontmatter(text)
    sections = W.split_sections(text)
    words = sum(len(v.split()) for k, v in sections.items() if k != SIDEBAR_SECTION)
    return Entity(
        slug=path.parent.name,
        path=path.relative_to(REPO).as_posix(),
        title=_title(text, path.parent.name),
        template=_template_of(front),
        status=front.get("status", "canon"),
        wa_id=front.get("wa_id"),
        wa_state=front.get("wa_state"),
        folder=path.parent.parent.relative_to(REPO).as_posix(),
        words=words,
        category=front.get("wa_category", ""),
        icon=front.get("wa_icon", ""),
    )


# Where each slug was last found. Walking the repository for every lookup was
# nine tenths of the time a save took once the corpus passed 500 entities. A
# remembered path is used only while its file is still there, so a move or a
# rename sends the next lookup back to the walk.
_FOUND: dict[str, pathlib.Path] = {}


def find(slug: str) -> pathlib.Path:
    known = _FOUND.get(slug)
    if known is not None and known.is_file():
        return known
    _FOUND.clear()
    for path in canon_paths():
        _FOUND.setdefault(path.parent.name, path)
    if slug in _FOUND:
        return _FOUND[slug]
    raise KeyError(slug)


def listing() -> list[Entity]:
    return [summarise(p) for p in canon_paths()]


def detail(slug: str) -> dict:
    return detail_at(find(slug))


def detail_at(path: pathlib.Path) -> dict:
    """The editor's view of one entity, from its path.

    Taking the path rather than the slug saves a caller that already has one
    from a lookup that walks the whole tree. The to-do page did that twice per
    entity and spent most of its time in it.
    """
    text = _read(path)
    entity = summarise(path)
    sections = W.split_sections(text)

    # The sidebar's open-ended blocks are edited here rather than as Vital
    # Statistics rows: they hold prose and markup, not a short value. Sidebar
    # Top leads, since it is what a reader meets before the article itself.
    blocks = wa_templates.open_blocks(entity.template)
    order = {key: i for i, key in enumerate(wa_templates.OPEN_BLOCK_KEYS)}
    ordered = (sorted((s for s in wa_templates.fields(entity.template)
                       if s.label in blocks), key=lambda s: order[s.key])
               + [s for s in wa_templates.fields(entity.template)
                  if s.section in ("body", "footer")])

    fields: list[Field] = []
    for spec in ordered:
        if spec.label not in blocks and spec.section not in ("body", "footer"):
            continue
        # Read through the same boundary the writer uses. A plain section split
        # runs the last body field through the `---` rule and the Footer Fields
        # heading, so the editor would be handed that marker as part of the
        # field's text and saving would write a second copy of it.
        span = _section_span(text, spec.label)
        value = text[span[0]:span[1]].strip() if span else ""
        hint = (_block_hint(spec, value, entity.template, path) if spec.label in blocks
                else wa_templates.hint(entity.template, spec.key))
        fields.append(Field(spec.label, spec.key, spec.section, value, hint, spec.group))

    sidebar = []
    for line in sections.get(SIDEBAR_SECTION, "").split("\n"):
        line = line.strip()
        if line.startswith("- **") and ":**" in line:
            label, _, value = line[4:].partition(":**")
            sidebar.append({"label": label.strip(), "value": value.strip()})

    return {
        "entity": dataclasses.asdict(entity),
        "fields": [dataclasses.asdict(f) for f in fields],
        "sidebar": sidebar,
        "mirrored": mirrored(entity.wa_id, entity.template),
        # Fields this kind of article leaves empty on purpose. The editor keeps
        # them out of the way until they hold text or are asked for.
        "aside": wa_fieldsets.aside(entity.folder, entity.template),
        "frontmatter": {k: v for k, v in _frontmatter(text).items()
                        if k in FRONTMATTER_KEYS},
    }


def mirrored(wa_id: str | None, template: str) -> list[dict]:
    """Sidebar values World Anvil fills in from other articles, as last read.

    Read and never written: the editor does not show these fields, and the
    value belongs to the article at the other end. Shown so they are not
    invisible here when they are visible on the site. Taken from the cached
    article, so they are as current as the last check, push or pull.
    """
    import json
    from wa import sidebar as wa_sidebar

    if not wa_id:
        return []
    cached = APP / "schemas" / "articles" / f"{wa_id}.json"
    try:
        article = json.loads(cached.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for field in wa_templates.fields(template, "sidebar"):
        source = wa_sidebar.filled_from(field, template)
        held = article.get(field.key)
        if not source or not held:
            continue
        held = held if isinstance(held, list) else [held]
        titles = [h.get("title") or "" for h in held if isinstance(h, dict)]
        if titles:
            out.append({"label": field.label, "key": field.key,
                        "titles": titles, "from": source})
    return out


def _block_hint(spec, value: str, template: str, path: pathlib.Path) -> str:
    """What this open-ended block is for, and what else writes to it.

    Sidebar Panel Top is shared ground: rows whose label names no World Anvil
    field are composed into it while it is empty. Saying which rows, by name,
    beats describing the mechanism.
    """
    from wa import sidebar as wa_sidebar

    if spec.key != wa_templates.panel_key(template):
        where = ("above" if spec.key in ("sidebarcontent", "sidepanelcontenttop")
                 else "below")
        return (f"Free text {where} the sidebar's own fields. "
                "Images, a quote, a block — whatever suits.")

    _, composable = wa_sidebar.compose_panel(wa_sidebar.sidebar_rows(path), template)
    if value.strip():
        if composable:
            return ("Yours, so nothing is composed here. "
                    + ", ".join(composable)
                    + " name no World Anvil field and are reported as unplaced "
                      "until you clear this or give them a home.")
        return "Yours. Nothing else writes here."
    if composable:
        return ("While this is empty it is built from the rows that name no "
                "World Anvil field: " + ", ".join(composable)
                + ". Write here and it becomes yours instead.")
    return ("Built from any Vital Statistics row that names no World Anvil "
            "field. There are none, so it is yours.")


def _section_span(text: str, label: str) -> tuple[int, int] | None:
    """Character range of the body under `## label`, excluding the heading line.

    The body ends at the next `## ` heading, and the last body field also ends
    at the rule and the `# Footer Fields` heading that close the article:
    scanning only for `## ` runs it through that marker, and saving the field
    would then swallow it.

    Only that exact marker. Ending at any `---` or any `# ` line meant a rule or
    a heading written inside a field cut the field short, so the editor showed
    half of it while a push sent the whole thing.
    """
    heading = "\n## " + label + "\n"
    at = text.find(heading)
    if at == -1:
        return None
    start = at + len(heading)
    ends = [text.find(marker, start) for marker in ("\n## ", FOOTER_MARKER)]
    found = [i for i in ends if i != -1]
    return start, (min(found) + 1 if found else len(text))


FOOTER_MARKER = "\n---\n\n# Footer Fields\n"


def _insert_section(text: str, label: str, template: str) -> str:
    """Add an empty `## label` in the position the template gives it.

    Most canon files carry headings only for the fields that have text, so a
    field being written for the first time has nowhere to go. Appending would
    put it out of template order, which is the order a person pastes in, so it
    goes where the template says it belongs.
    """
    # The same order the editor lists and a push sends: the sidebar's
    # open-ended blocks, then the body, then the footer. Built from body and
    # footer alone, this silently returned the text unchanged for a block,
    # so writing one for the first time did nothing at all.
    order = list(wa_templates.publishable(template))
    if label not in order:
        return text
    position = order.index(label)
    is_footer = any(f.label == label and f.section == "footer"
                    for f in wa_templates.fields(template))

    marker = text.find(FOOTER_MARKER)
    # A footer field goes under the rule and the Footer Fields heading, so an
    # article without them is given them first, at the end. Without this
    # Author's Notes landed in the body, where a reader of the file takes it
    # for prose.
    if is_footer and marker == -1:
        text = text.rstrip("\n") + "\n" + FOOTER_MARKER
        marker = text.find(FOOTER_MARKER)
    # The body ends where the rule's own line starts, after the newline that
    # closes the blank line above it.
    body_limit = marker + 1 if marker != -1 else len(text)

    at = None
    for later in order[position + 1:]:
        span = _section_span(text, later)
        if span:
            at = text.rfind("\n## " + later + "\n", 0, span[0]) + 1
            break
    if at is None:
        for earlier in reversed(order[:position]):
            span = _section_span(text, earlier)
            if span:
                at = span[1]
                break
    if at is None:
        at = body_limit

    # A body field must land above the footer rule, a footer field below it.
    if not is_footer:
        at = min(at, body_limit)
    elif marker != -1:
        at = max(at, marker + len(FOOTER_MARKER))

    # Exactly one blank line above the heading, whatever the text before it
    # ended with. The sidebar ends its block in a single newline at the end of
    # a file, and inserting there put the heading hard against the last row.
    before = text[:at].rstrip("\n")
    before += "\n\n" if before else ""
    after = text[at:].lstrip("\n")
    # One newline closes the heading line and one separates it from the text.
    # Two more leave the blank line above whatever follows; at the end of the
    # file one is enough, so it ends in a single newline as the corpus does.
    return before + "## " + label + ("\n\n\n\n" if after else "\n\n\n") + after


def rewrite(slug: str, values: dict[str, str]) -> dict:
    """Replace the named sections in canon.md, leaving everything else alone.

    Only sections the caller sends are touched. A field left out keeps whatever
    the file already holds, so a partial save cannot blank the rest of an
    article. Saving a field back unchanged leaves the file byte for byte as it
    was, so opening an entity and pressing save cannot quietly reflow it.
    """
    path = find(slug)
    text = _read(path)
    updated = text

    template = _template_of(_frontmatter(text))
    for label, value in values.items():
        span = _section_span(updated, label)
        if span is None:
            if not value.strip():
                continue
            updated = _insert_section(updated, label, template)
            span = _section_span(updated, label)
            if span is None:
                # Nothing in the corpus reaches this, and a save that quietly
                # drops what it was given is the shape of bug that costs an
                # afternoon's writing. Say so instead.
                raise ValueError(
                    f"{label!r} names no field on the {template} template, "
                    "so there is nowhere to write it")
        start, end = span
        body = updated[start:end]
        # Emptying a field is a thing a person can mean. The heading stays, so
        # the file goes on saying the field exists and is empty, which is what
        # lets a push clear it on World Anvil; deleting the heading would only
        # say the field was never filled here.
        # One newline is the shape an empty section already has in the corpus:
        # the heading, a blank line, then whatever follows.
        if not value.strip():
            if body.strip():
                updated = updated[:start] + "\n" + updated[end:]
            continue
        # Reproduce the blank lines this section already has on each side. They
        # are not uniform across the corpus: Norland puts one after the heading
        # and one before the next, Rivermouth puts none after and two before.
        # Substituting a house style here would reflow every file it touched.
        if body.strip():
            lead = body[: len(body) - len(body.lstrip("\n"))]
            trail = body[len(body.rstrip("\n")):]
        else:
            lead = body[:1] if body else "\n"
            trail = body[1:] if len(body) > 1 else "\n\n"
        updated = updated[:start] + lead + value.strip() + trail + updated[end:]

    if updated != text:
        save_text(path, updated)
        _wrote(path)
        rebuild(path.parent)
    return detail(slug)


def add_empty_sections(slug: str, labels: list[str]) -> None:
    """Give the file an empty `## label` for each field it has no heading for.

    `rewrite` leaves a missing heading missing when it is given nothing, since
    a file without the heading says nothing about the field. An empty heading
    says the field is empty, which is what a push sends as a clear, so this is
    how the file comes to say that on purpose.
    """
    path = find(slug)
    text = _read(path)
    template = _template_of(_frontmatter(text))
    updated = text
    for label in labels:
        if _section_span(updated, label) is None:
            updated = _insert_section(updated, label, template)
    if updated != text:
        save_text(path, updated)
        _wrote(path)
        rebuild(path.parent)


def heal_label_case(paths: list[pathlib.Path] | None = None) -> list[pathlib.Path]:
    """Rewrite a heading or sidebar row whose label differs from its field's
    only in case, and -> the files rewritten.

    A label is matched exactly everywhere a file is read, so one written as
    `## engagement` while the reference said so, and read after it said
    `Engagement`, was a field the file did not have: the editor showed it
    empty and a push left it out. The First Barbarian Wars' Engagement was
    saved on the server under the old label minutes before the new one was
    deployed, 29 October 2026. Run at start-up, which a deploy always is.
    """
    healed = []
    for path in paths if paths is not None else canon_paths():
        text = _read(path)
        template = _template_of(_frontmatter(text))
        labels = {f.label.lower(): f.label for f in wa_templates.fields(template)}

        def fix(m: re.Match) -> str:
            said = m.group(2)
            right = labels.get(said.lower())
            return m.group(1) + (right if right and right != said else said) + m.group(3)

        updated = re.sub(r"^(## )(.+?)()$", fix, text, flags=re.M)
        # Rows only inside Vital Statistics: a bold list item in the prose is
        # the author's text, whatever it happens to say.
        span = _section_span(updated, SIDEBAR_SECTION)
        if span:
            rows = re.sub(r"^(- \*\*)(.+?)(:\*\*)", fix, updated[span[0]:span[1]], flags=re.M)
            updated = updated[:span[0]] + rows + updated[span[1]:]
        if updated != text:
            save_text(path, updated)
            _wrote(path)
            rebuild(path.parent)
            healed.append(path)
    return healed


def save_text(path: pathlib.Path, text: str) -> None:
    """Write a corpus file, trying again while the sync client has it.

    The repository sits in a synced folder, which now and then refuses a write it is
    in the middle of syncing, with errno 22 or a permission error. A save in
    the editor that met one failed outright, and on 28 September three suite
    runs in a row met one each.
    """
    import time
    for attempt in range(6):
        try:
            path.write_text(text, encoding="utf-8", newline="\n")
            return
        except OSError:
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


def _wrote(path: pathlib.Path) -> None:
    """Called after every write to a canon file.

    The sidebar reads the corpus to decide which labels a template composes,
    and cached that for the life of the process. Adding the first Symbol row to
    an article changed nothing about what the sidebar offered until the backend
    was restarted, or until a push happened to clear it.
    """
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget_corpus()


def rebuild(folder: pathlib.Path) -> str | None:
    """Regenerate the entity's publishing copy from canon. -> what changed.

    The .bbcode is derived, so an edit that lands in canon.md and stops there
    leaves it stale. `wa_bbcode check` then reports drift on an entity whose
    live article is already correct, which reads as a push that did not take.

    A folder with no .bbcode is left without one. The first build is explicit
    by design, since it has to invent a preamble recording editor state that
    has no canon equivalent.
    """
    if not (folder / "wa-article.bbcode").exists():
        return None
    fresh, current = W.regenerate(folder)
    if current == fresh:
        return None
    W.write(folder / "wa-article.bbcode", fresh)
    return ", ".join(W.changed_fields(current, fresh)) or "the preamble"


def folder_options() -> dict:
    """Folders a new entity can go in, with the template and category each holds.

    Taken from what is already filed there, so a suggestion follows the corpus
    rather than a list that would drift away from it.

    The category is a suggestion and no more than that. Most folders agree with
    themselves — everything in `meridia/nations` is filed under Locations /
    Nations — but `meridia/persons` splits three ways, and its largest share is
    the royal lineage, which is the wrong answer for most new characters. So it
    is offered where it can be seen and changed rather than written in quietly.
    """
    import collections
    seen: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    filed: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for entity in listing():
        seen[entity.folder][entity.template] += 1
        if entity.category:
            filed[entity.folder][entity.category] += 1
    # The corpus roots only. A bare two-level glob also finds .git internals and
    # the app's own directories.
    folders = []
    for root in ("meridia", "starverse"):
        for path in sorted((REPO / root).glob("*")):
            if not path.is_dir() or path.name.startswith((".", "_")):
                continue
            name = path.relative_to(REPO).as_posix()
            common = seen.get(name)
            here = filed.get(name)
            folders.append({
                "folder": name,
                "count": sum(common.values()) if common else 0,
                "template": common.most_common(1)[0][0] if common else None,
                "category": here.most_common(1)[0][0] if here else "",
                # What share of the folder agrees, so the interface can say
                # whether that is the whole story or a bare majority.
                "categoryShare": (here.most_common(1)[0][1] / sum(here.values())
                                  if here else 0.0),
            })
    return {
        "folders": folders,
        "templates": sorted(wa_templates.registry()),
    }


def slugify(title: str) -> str:
    import unicodedata
    plain = unicodedata.normalize("NFKD", title)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    plain = re.sub(r"['’]", "", plain).lower()
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def create_entity(title: str, template: str, folder: str,
                  era: str = "post-fall", category: str = "",
                  state: str = "private", draft: bool = True) -> dict:
    """Write a new canon.md and return it in the shape the editor wants.

    The file starts with frontmatter and a header and nothing else. Vital
    Statistics and the template fields are added as they are first written, so
    a new Person does not open as forty-seven empty boxes.
    """
    title = title.strip()
    if not title:
        raise ValueError("an entity needs a title")
    if template.lower() not in wa_templates.registry():
        raise ValueError(f"no template named {template!r}")
    if state not in WA_STATES:
        raise ValueError(f"an article goes on World Anvil {' or '.join(WA_STATES)}")

    # An entity folder sits exactly two levels down — `meridia/persons/<slug>`
    # — because that is where `canon_paths` looks for one. Anywhere else and
    # the file would be written and then invisible to everything that reads the
    # corpus. A path climbing out of the repository is refused for the obvious
    # reason: `is_dir` was the only check, and `../..` passes it.
    target = (REPO / folder).resolve()
    if not target.is_dir():
        raise ValueError(f"no folder named {folder!r}")
    try:
        inside = target.relative_to(REPO.resolve())
    except ValueError:
        raise ValueError(f"{folder!r} is outside the repository") from None
    if len(inside.parts) != 2:
        raise ValueError(
            f"{folder!r} is not an entity folder. One sits two levels down, "
            "like meridia/persons, and a file written anywhere else is not "
            "found again.")

    slug = slugify(title)
    if not slug:
        raise ValueError(f"{title!r} does not reduce to a usable folder name")
    taken = {p.parent.name for p in canon_paths()}
    if slug in taken:
        raise ValueError(f"an entity named {slug!r} already exists")

    canon = target / slug / "canon.md"
    canon.parent.mkdir(parents=True)
    canon.write_text(
        "---\n"
        f"entity: {slug}\n"
        f"type: {template}\n"
        f"era: {era}\n"
        "status: draft\n"
        f"wa_template: {template}\n"
        # How it goes onto World Anvil when it is created there. Every article
        # used to go as a private Draft with no say in it.
        f"wa_state: {state}\n"
        f"wa_draft: {'true' if draft else 'false'}\n"
        + (f"wa_category: {category.strip()}\n" if category.strip() else "")
        + "---\n"
        "\n"
        f"# {title} — Working Source\n"
        "\n"
        "Authoritative source for this entity. Edits land here; the World Anvil\n"
        "copy is regenerated from it and should not be hand-edited.\n",
        # No Vital Statistics heading. `rewrite_sidebar` opens the block when
        # the first row is written; written here, an article that never had a
        # row kept an empty heading for the life of the file.
        encoding="utf-8", newline="\n",
    )
    _wrote(canon)
    return detail(slug)


def change_template(slug: str, template: str) -> dict:
    """Make an entity another template, before it is on World Anvil.

    A template is chosen when an entity is made and the file is written for
    it: its fields, the folder it sits in. Choosing the wrong one left nothing
    to do but delete it and start again — `type` in the frontmatter is a label
    and moves nothing, and `wa_template` is not a field a person edits.

    Local only. An article World Anvil already holds has its template there,
    and nothing here has been checked to change one over the API, so that is
    refused and said. So is a change that would strand writing: a section
    whose heading is a field of the old template and not of the new one.

    -> the entity, as the editor wants it, and where it went.
    """
    import shutil

    path = find(slug)
    text = _read(path)
    front = _frontmatter(text)
    template = template.strip()
    if template.lower() not in wa_templates.registry():
        raise ValueError(f"no template named {template!r}")
    template = next(t for t in wa_templates.registry() if t.lower() == template.lower())
    was = _template_of(front)
    if front.get("wa_id"):
        raise ValueError(
            f"{slug} is on World Anvil as a {was}, and its template is changed "
            "there, in the article's settings. Nothing here has been checked to "
            "change one over the API. Once it is changed on the site, set "
            "wa_template in the file to match.")
    if template == was:
        return {**detail(slug), "moved": None}

    fields_before = {f.label for f in wa_templates.fields(was)}
    fields_after = {f.label for f in wa_templates.fields(template)}
    headings = re.findall(r"^## (.+?)\s*$", text, re.M)
    stranded = [h for h in headings if h in fields_before and h not in fields_after]
    if stranded:
        raise ValueError(
            f"{template} has no field for {', '.join(stranded)}, so the writing "
            "under those headings would be left where nothing publishes it. Move "
            "it into a field the new template has, or empty them, first.")

    close = text.find("\n---", 3)
    block, rest = text[:close], text[close:]

    def put(block: str, key: str, value: str) -> str:
        if re.search(rf"^{key}:", block, re.M):
            return re.sub(rf"^{key}:.*$", f"{key}: {value}", block, count=1, flags=re.M)
        return block + f"\n{key}: {value}"

    block = put(block, "wa_template", template)
    # `type` follows when it named the old template, which is what creating
    # writes. A label somebody chose — city, ritual — is theirs.
    kind = (front.get("type") or "").lower()
    if not kind or TYPE_TO_TEMPLATE.get(kind, kind) == was:
        block = put(block, "type", template)
    save_text(path, block + rest)

    # The folder follows too, when the corpus has one that holds this
    # template: a person filed under cities is found there by nobody.
    here = path.parent.parent.relative_to(REPO).as_posix()
    homes = sorted((f for f in folder_options()["folders"] if f["template"] == template),
                   key=lambda f: -f["count"])
    moved = None
    if homes and homes[0]["folder"] != here:
        target = REPO / homes[0]["folder"] / path.parent.name
        if target.exists():
            raise ValueError(f"{homes[0]['folder']} already holds a {path.parent.name}")
        shutil.move(str(path.parent), str(target))
        moved = {"from": here, "to": homes[0]["folder"]}
        records.touch(f"Move {path.parent.name} to {homes[0]['folder']}",
                      path.parent, target)
        path = target / "canon.md"
    _wrote(path)
    # A publishing copy follows the template's field order, so it is
    # regenerated rather than left in the old one's.
    if (path.parent / "wa-article.bbcode").is_file():
        rebuild(path.parent)
    return {**detail(slug), "moved": moved}


# Frontmatter a person edits. The rest is machine-managed: entity follows the
# folder name and rename moves it, wa_id and wa_template are set on adoption or
# creation, wa_state reports what World Anvil holds.
EDITABLE_FRONTMATTER = ("type", "era", "status", *wa_properties.front_keys(),
                        "nations", "spouses", "wa_state", "wa_draft")

# How an article goes onto World Anvil, chosen before it does. Once it is there
# these record what the site holds, and the switch changes them.
WA_STATES = ("private", "public")
WA_DRAFT = ("true", "false")

ERAS = ("pre-fall", "post-fall", "both")
STATUSES = ("canon", "derived", "frozen", "draft", "stub")


def categories() -> list[dict]:
    """The world's article categories, as full paths.

    World Anvil categories nest, and two can share a title: `Cities` sits under
    both Westland and Eastland. A bare title cannot tell those apart, so each is
    given its path — `Locations / Westland / Cities` — which is unique whatever
    the author names them.
    """
    import json
    detailed = APP / "schemas" / "_categories.json"
    if detailed.is_file():
        rows = json.loads(detailed.read_text(encoding="utf-8"))

        def path_of(cid: str, seen: tuple[str, ...] = ()) -> str:
            row = rows.get(cid)
            if row is None or cid in seen:
                return ""
            parent = row.get("parent")
            above = path_of(parent, seen + (cid,)) if parent else ""
            return f"{above} / {row['title']}" if above else row["title"]

        return sorted(
            ({"id": cid, "title": row["title"], "path": path_of(cid),
              "articles": row.get("articles", 0),
              # The article the category opens in place of its own page.
              "redirect": row.get("redirect"),
              # public or private; absent until the categories are read again.
              "state": row.get("state")} for cid, row in rows.items()),
            key=lambda c: c["path"].lower(),
        )

    flat = APP / "schemas" / "_timelines.json"
    if not flat.is_file():
        return []
    data = json.loads(flat.read_text(encoding="utf-8"))
    return sorted(
        ({"id": c["id"], "title": c.get("title") or "",
          "path": c.get("title") or "", "articles": 0, "redirect": None,
          "state": c.get("state")}
         for c in data.get("categories", [])),
        key=lambda c: c["path"].lower(),
    )


def set_frontmatter(slug: str, values: dict[str, str]) -> dict:
    """Change the frontmatter keys a person owns, leaving the rest alone.

    A key set to an empty string is removed, so a value can be cleared rather
    than left as a blank that reads like a deliberate setting.

    Before an entity is on World Anvil, a `type` naming a template makes it
    that template. `type` is where a person reaches to say what a thing is,
    and it was a label that moved nothing: Marlene was retyped several times
    and kept a Settlement's fields throughout. The template changes first, so
    a change it refuses leaves the file as it was.
    """
    path = find(slug)
    front = _frontmatter(_read(path))
    # Once on World Anvil the template is the site's, and `type` is read only
    # where a file has no wa_template, which a published one always has. An
    # edit there changed nothing, so it is not offered, and not taken.
    if ("type" in values and front.get("wa_id")
            and values["type"].strip() != (front.get("type") or "")):
        raise ValueError(
            f"{slug} is on World Anvil, so its type is fixed here; the "
            "template is changed in the article's settings there.")
    # Chosen here before the article is created; after that they say what the
    # site holds, and the public/private switch is what changes them.
    for key in ("wa_state", "wa_draft"):
        if (key in values and front.get("wa_id")
                and values[key].strip() != (front.get(key) or "")):
            raise ValueError(
                f"{slug} is on World Anvil, so {key} records what the site "
                "holds; the public/private switch changes it there.")
    if values.get("wa_state", "").strip() not in ("", *WA_STATES):
        raise ValueError(f"wa_state is one of {', '.join(WA_STATES)}")
    if values.get("wa_draft", "").strip() not in ("", *WA_DRAFT):
        raise ValueError(f"wa_draft is one of {', '.join(WA_DRAFT)}")
    retemplated = None
    wanted = (values.get("type") or "").strip().lower()
    wanted = TYPE_TO_TEMPLATE.get(wanted, wanted).lower()
    if (wanted and not front.get("wa_id") and wanted in wa_templates.registry()
            and wanted != _template_of(front).lower()):
        was = _template_of(front)
        moved = change_template(slug, wanted)["moved"]
        retemplated = {"from": was, "to": wanted, "moved": moved}
        path = find(slug)

    text = _read(path)
    if not text.startswith("---"):
        raise ValueError(f"{slug} has no frontmatter block")
    close = text.find("\n---", 3)
    if close == -1:
        raise ValueError(f"{slug} has an unterminated frontmatter block")

    lines = text[4:close].split("\n")
    for key, value in values.items():
        if key not in EDITABLE_FRONTMATTER:
            raise ValueError(f"{key!r} is not a field this tool edits")
        value = value.strip()
        if key == "era" and value and value not in ERAS:
            raise ValueError(f"era must be one of {', '.join(ERAS)}")
        if key == "status" and value and value not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")

        at = next((i for i, l in enumerate(lines)
                   if l.split(":", 1)[0].strip() == key), None)
        if value and at is not None:
            lines[at] = f"{key}: {value}"
        elif value:
            lines.append(f"{key}: {value}")
        elif at is not None:
            lines.pop(at)

    updated = "---\n" + "\n".join(lines) + text[close:]
    if updated != text:
        save_text(path, updated)
        _wrote(path)
        # The publishing copy carries the frontmatter in its header. Saving
        # the frontmatter without regenerating it left SAS Rampart's copy
        # filed under a category its canon had already left.
        if (path.parent / "wa-article.bbcode").is_file():
            rebuild(path.parent)
    return {**detail(slug), "retemplated": retemplated}


def changed_paths(repo: pathlib.Path, *paths: str) -> list[str] | None:
    """Files under `paths` whose working copy differs from the last commit, or
    that git has never seen. -> None when git could not be asked.

    Compared with HEAD and never with the index. The index lives in `.git`,
    which is in a synced folder with the rest of the repository, and the sync client has put
    an older copy of it back from another computer: yesterday's staged
    versions of a file and the manifest, over a commit made that morning.
    `git status` read that as work waiting, the publish page offered the file
    to commit, the push had nothing new to commit, and the next check offered
    it again.
    """
    import subprocess
    quiet = ["git", "-c", "core.quotepath=false"]
    try:
        tracked = subprocess.run(
            [*quiet, "diff", "HEAD", "--name-only", "--", *paths],
            cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=15)
        new = subprocess.run(
            [*quiet, "ls-files", "--others", "--exclude-standard", "--", *paths],
            cwd=repo, capture_output=True, text=True, encoding="utf-8", timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    if tracked.returncode != 0 or new.returncode != 0:
        return None
    return sorted({line.strip() for line in (tracked.stdout + "\n" + new.stdout).split("\n")
                   if line.strip()})


def _uncommitted(folder: pathlib.Path) -> list[str]:
    """Files under `folder` git has never seen, or holds changes for.

    Deleting something git has a copy of is undoable. Deleting work that was
    never committed is not, and that is the difference worth warning about.
    """
    found = changed_paths(REPO, folder.relative_to(REPO).as_posix())
    if found is None:
        return ["git could not be consulted; treat this as unrecoverable"]
    return found


def uncommitted() -> set[str]:
    """-> the slugs of entities holding work git has not recorded.

    One call for the whole corpus rather than one per entity: 145 of those
    would cost more than everything else the listing does. A push commits the
    entity it sent, so anything that does not change what gets published — a
    Vital Statistics row reordered, a status changed, a label that composes
    nowhere — is never committed by the app at all and would otherwise pile up
    unnoticed.

    Measured against the last commit, through `changed_paths`, and not
    against git's index, which the sync client has been seen to replace.
    """
    changed = changed_paths(REPO, *CORPUS_ROOTS)
    if changed is None:
        return set()

    known = {p.parent.relative_to(REPO).as_posix(): p.parent.name
             for p in canon_paths()}
    found = set()
    for path in changed:
        folder = path.rsplit("/", 1)[0] if "/" in path else path
        while folder:
            if folder in known:
                found.add(known[folder])
                break
            folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
    return found


def removal_risk(slug: str) -> dict:
    """What deleting this entity would cost, without deleting it."""
    path = find(slug)
    entity = summarise(path)
    folder = path.parent
    files = sorted(p.name for p in folder.iterdir() if p.is_file())
    return {
        "slug": slug,
        "title": entity.title,
        "folder": folder.relative_to(REPO).as_posix(),
        "files": files,
        "words": entity.words,
        "wa_id": entity.wa_id,
        "uncommitted": _uncommitted(folder),
    }


def remove(slug: str) -> dict:
    """Delete the entity's folder and its manifest row.

    Local only. The World Anvil article is left exactly as it is: this tool
    never issues DELETE against the API, so an entity that was published stays
    published and simply stops being tracked here.
    """
    risk = removal_risk(slug)
    import shutil
    shutil.rmtree(REPO / risk["folder"])
    _wrote(REPO / risk["folder"])

    rows = wa_manifest.load()
    if rows.pop(slug, None) is not None:
        wa_manifest.save(rows)
    records.touch(f"Remove {risk['title']}", risk["folder"], wa_manifest.MANIFEST)
    return {**risk, "removed": True}


def rename(slug: str, title: str | None = None,
           new_slug: str | None = None) -> dict:
    """Change an entity's title, its folder name, or both.

    Local only. A published article keeps the title it has on World Anvil;
    `title` there is a header field this tool does not push.
    """
    path = find(slug)
    text = _read(path)
    entity = summarise(path)
    target_slug = (new_slug or slug).strip()

    if new_slug and target_slug != slug:
        if target_slug != slugify(target_slug):
            raise ValueError(f"{target_slug!r} is not a usable folder name")
        if target_slug in {p.parent.name for p in canon_paths()}:
            raise ValueError(f"an entity named {target_slug!r} already exists")

    if title and title.strip() and title.strip() != entity.title:
        heading = f"# {entity.title} — Working Source"
        if heading in text:
            text = text.replace(heading, f"# {title.strip()} — Working Source", 1)
        else:
            text = re.sub(r"^# .+$", f"# {title.strip()}", text, count=1, flags=re.M)

    if target_slug != slug:
        text = re.sub(r"^entity: .+$", f"entity: {target_slug}", text,
                      count=1, flags=re.M)
    save_text(path, text)
    _wrote(path)

    # A new title is sent with the next push, and only because it was renamed
    # here: the manifest keeps the title the site had. The file's heading and
    # the site's title differ on plenty of articles for no reason anyone chose
    # — "Meridia" against "Meridia Moon" — and sending every heading would
    # rename those too.
    if title and title.strip() != entity.title and entity.wa_id:
        rows = wa_manifest.load()
        if slug in rows:
            rows[slug].setdefault("titleWas", entity.title)
            wa_manifest.save(rows)

    if target_slug != slug:
        path.parent.rename(path.parent.parent / target_slug)
        rows = wa_manifest.load()
        row = rows.pop(slug, None)
        if row is not None:
            row["path"] = f"{entity.folder}/{target_slug}/canon.md"
            rows[target_slug] = row
            wa_manifest.save(rows)
        # The old folder goes out of the history only through a commit; a
        # publish commits the new one alone.
        records.touch(f"Rename {slug} to {target_slug}", path.parent,
                      path.parent.parent / target_slug, wa_manifest.MANIFEST)

    return detail(target_slug)


def _keep_removed(path: pathlib.Path, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """These rows, with any sent field the file held and they leave out put back empty.

    Each goes back where it stood, so the block keeps its order.
    """
    from wa import sidebar as wa_sidebar
    template = summarise(path).template
    sends = {r["label"].lower() for r in wa_sidebar.field_choices(template)
             if not r.get("composed") and not r.get("inverse")}
    given = {r.get("label", "").strip().lower() for r in rows}
    out = list(rows)
    for at, row in enumerate(detail_at(path)["sidebar"]):
        label = row["label"].strip()
        if label.lower() in sends and label.lower() not in given:
            out.insert(min(at, len(out)), {"label": label, "value": ""})
            given.add(label.lower())
    return out


def rewrite_sidebar(slug: str, rows: list[dict[str, str]],
                    keep_cleared: bool = True) -> dict:
    """Replace the Vital Statistics block with these label/value pairs.

    The block feeds World Anvil's sidebar, whose fields are short values rather
    than prose, so it is written as a bullet list and edited as a table. Rows
    with an empty label are dropped; a row with an empty value is kept, and a
    push clears that field on World Anvil (`sidebar.cleared_rows`).

    A row the save leaves out is kept, emptied, when its field is one a push
    sends and the article is on World Anvil: taking a row out means the value
    should go, and a row that simply vanished told the push nothing. The editor
    empties such a row itself, but a value deleted first and the row removed
    after, or a second press, still dropped it, and Given Name and Family Name
    went on showing on Aldwin I. The push takes the emptied row out once the
    site is clear (`publish._tidy_clears`, which passes `keep_cleared=False`).
    """
    path = find(slug)
    if keep_cleared and summarise(path).wa_id:
        rows = _keep_removed(path, rows)
    text = _read(path)
    span = _section_span(text, SIDEBAR_SECTION)
    # An emptied row ends at its colon, with no space after it to show in a
    # diff or trip a comparison.
    lines = [("- **%s:** %s" % (r.get("label", "").strip(), r.get("value", "").strip())).rstrip()
             for r in rows if r.get("label", "").strip()]
    block = "\n".join(lines)

    if span is None:
        if not block:
            return detail(slug)
        # No block yet: open one directly above the first template field, or at
        # the end of the file where there are no field sections to sit above.
        # A seeded stub is the second case — frontmatter and a header and
        # nothing else — and it used to drop the rows and report success.
        # Above the footer rule too, when that comes first: an article with
        # only Author's Notes would otherwise get its sidebar under the rule.
        insert = "\n## %s\n\n%s\n" % (SIDEBAR_SECTION, block)
        found = [i for i in (text.find("\n## "), text.find(FOOTER_MARKER)) if i != -1]
        first = min(found) if found else -1
        updated = (text[:first] + insert + text[first:] if first != -1
                   else text.rstrip("\n") + "\n" + insert)
    else:
        start, end = span
        body = text[start:end]
        lead = body[: len(body) - len(body.lstrip("\n"))]
        trail = body[len(body.rstrip("\n")):] or "\n\n"
        updated = text[:start] + lead + block + trail + text[end:]

    if updated != text:
        save_text(path, updated)
        _wrote(path)
    return detail(slug)


def preview(slug: str, label: str, value: str) -> str:
    """What this field's text becomes on the way to World Anvil."""
    return W.md_to_bb(value.strip())


MENTION = re.compile(r"@\[([^\]]*)\]\([A-Za-z]+:[0-9a-f-]{36}\)")


def search(query: str, limit: int = 60) -> dict:
    """Every entity whose text holds `query`, with the field and a snippet.

    Read on each call. The whole corpus is well under a megabyte and scans in
    milliseconds, so there is no index to build, and no way for a result to be
    stale against a file that was just saved.

    Mention markup is reduced to its display text before matching, so searching
    for a name finds it whether or not it happens to be linked there.
    """
    needle = query.strip().lower()
    if len(needle) < 2:
        return {"query": query, "results": [], "truncated": False}

    def hits(text: str) -> list[dict]:
        found = []
        for label, body in W.split_sections(text).items():
            plain = MENTION.sub(r"\1", body)
            lowered = plain.lower()
            at = lowered.find(needle)
            if at == -1:
                continue
            start = max(0, at - 60)
            snippet = re.sub(r"\s+", " ", plain[start:at + len(needle) + 90]).strip()
            found.append({
                "field": label,
                "snippet": ("…" if start else "") + snippet + "…",
                "count": lowered.count(needle),
            })
        return found

    results = []
    for path in corpus_paths():
        text = _read(path)
        editable = path.name == "canon.md"
        matches = hits(text)
        if not matches:
            # A file with no `## ` headings still has text worth finding: the
            # chronology, the Star League material, a frozen origin draft.
            # Frontmatter is skipped, or the first hit on an entity's own name
            # is the `entity:` line rather than anything anyone wrote.
            body = text
            if body.startswith("---"):
                close = body.find("\n---", 3)
                if close != -1:
                    body = body[close + 4:]
            plain = MENTION.sub(r"\1", body)
            lowered = plain.lower()
            at = lowered.find(needle)
            if at == -1:
                continue
            start = max(0, at - 60)
            snippet = re.sub(r"\s+", " ", plain[start:at + len(needle) + 90]).strip()
            matches = [{"field": "", "count": lowered.count(needle),
                        "snippet": ("…" if start else "") + snippet + "…"}]

        total = sum(m["count"] for m in matches)
        if editable:
            entity = summarise(path)
            results.append({
                "slug": entity.slug, "title": entity.title, "folder": entity.folder,
                "template": entity.template, "kind": "entity", "matches": matches,
                "total": total,
            })
        elif path.name == "origin.md":
            # A superseded seed draft. Worth finding, because it often holds
            # material that never reached canon, and worth flagging, because
            # canon wins wherever the two disagree.
            sibling = path.parent / "canon.md"
            name = _title(_read(sibling), path.parent.name) if sibling.is_file() \
                else path.parent.name.replace("-", " ").title()
            results.append({
                "slug": path.parent.name if sibling.is_file() else None,
                "title": name, "folder": path.parent.relative_to(REPO).as_posix(),
                "template": "superseded draft", "kind": "origin",
                "compiled": sibling.is_file(), "matches": matches, "total": total,
            })
        else:
            results.append({
                "slug": None, "title": path.stem.replace("_", " "),
                "folder": path.parent.relative_to(REPO).as_posix(),
                "template": path.name, "kind": "reference", "matches": matches,
                "total": total,
            })

    results.sort(key=lambda r: (-r["total"], r["title"].lower()))
    return {
        "query": query,
        "results": results[:limit],
        "truncated": len(results) > limit,
        "entities": len(results),
    }


def dirty() -> dict[str, bool]:
    """-> {slug: whether the publishable text differs from the manifest}."""
    rows = wa_manifest.load()
    out = {}
    for path in canon_paths():
        slug = path.parent.name
        known = rows.get(slug)
        if known is None:
            out[slug] = True
            continue
        current = wa_manifest.describe(path)
        out[slug] = current is not None and (current["hash"] != known.get("hash")
                                             or "titleWas" in known
                                             or "categoryOwed" in known)
    return out
