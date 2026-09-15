"""Reading and writing canon files, in the shape the editor wants them.

No FastAPI here. This is the layer between the corpus on disk and the HTTP
layer, so it stays testable without a server.
"""

from __future__ import annotations

import dataclasses
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
import wa_manifest  # noqa: E402
import wa_templates  # noqa: E402

# Fed to the sidebar rather than a template field, so it is edited as key/value
# pairs instead of a prose box.
SIDEBAR_SECTION = "Vital Statistics"

FRONTMATTER_KEYS = ("entity", "type", "era", "status", "wa_id", "wa_template",
                    "wa_state", "wa_category", "nations")


@dataclasses.dataclass
class Field:
    label: str
    key: str
    section: str
    value: str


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


def _title(text: str, slug: str) -> str:
    for line in text.split("\n"):
        if line.startswith("# ") and "—" in line:
            return line[2:].split("—")[0].strip()
        if line.startswith("# "):
            return line[2:].strip()
    return slug.replace("-", " ").title()


def canon_paths() -> list[pathlib.Path]:
    return sorted(REPO.glob("*/*/*/canon.md"))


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
        template=front.get("wa_template") or front.get("type") or "organization",
        status=front.get("status", "canon"),
        wa_id=front.get("wa_id"),
        wa_state=front.get("wa_state"),
        folder=path.parent.parent.relative_to(REPO).as_posix(),
        words=words,
    )


def find(slug: str) -> pathlib.Path:
    for path in canon_paths():
        if path.parent.name == slug:
            return path
    raise KeyError(slug)


def listing() -> list[Entity]:
    return [summarise(p) for p in canon_paths()]


def detail(slug: str) -> dict:
    path = find(slug)
    text = _read(path)
    entity = summarise(path)
    sections = W.split_sections(text)

    fields: list[Field] = []
    for spec in wa_templates.fields(entity.template):
        if spec.section not in ("body", "footer"):
            continue
        fields.append(Field(spec.label, spec.key, spec.section,
                            sections.get(spec.label, "").strip()))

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
        "frontmatter": {k: v for k, v in _frontmatter(text).items()
                        if k in FRONTMATTER_KEYS},
    }


def rewrite(slug: str, values: dict[str, str]) -> dict:
    """Replace the named sections in canon.md, leaving everything else alone.

    Only sections the caller sends are touched. A field left out keeps whatever
    the file already holds, so a partial save cannot blank the rest of an
    article.
    """
    path = find(slug)
    text = _read(path)
    sections = W.split_sections(text)
    updated = text

    for label, value in values.items():
        if label not in sections:
            continue
        old = sections[label]
        new = "\n" + value.strip() + "\n\n" if value.strip() else "\n\n"
        heading = "## " + label + "\n"
        start = updated.index(heading) + len(heading)
        end = start + len(old)
        updated = updated[:start] + new.lstrip("\n") + updated[end:]
        sections = W.split_sections(updated)

    if updated != text:
        path.write_text(updated, encoding="utf-8", newline="\n")
    return detail(slug)


def preview(slug: str, label: str, value: str) -> str:
    """What this field's text becomes on the way to World Anvil."""
    return W.md_to_bb(value.strip())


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
        out[slug] = current is not None and current["hash"] != known.get("hash")
    return out
