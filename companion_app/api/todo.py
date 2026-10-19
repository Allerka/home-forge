"""What is left to write, derived from the corpus rather than kept by hand.

Reads files only. Nothing here touches World Anvil, so the page works without
credentials and without the network, and never goes stale against a list
somebody forgot to update.

The hand-written notes in `meridia/_working/todo.md` are surfaced alongside,
since some of what is left is a decision rather than something countable.
"""

from __future__ import annotations

import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import sidebar as wa_sidebar  # noqa: E402
from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

NOTES = REPO / "meridia" / "_working" / "todo.md"

# Below this a body is a line or two rather than an article.
THIN = 100


def _uncompiled(path: pathlib.Path) -> bool:
    """Prose with no `## Field` headings: written before the convention."""
    body = path.read_text(encoding="utf-8").split("---", 2)[-1]
    return len(body.strip()) > 400 and "\n## " not in body


def _empty_fields(path: pathlib.Path) -> list[str]:
    """Template fields carrying nothing, for an article that has some text.

    A field its kind of article sets aside is empty on purpose, so it is no gap.
    """
    detail = entities.detail_at(path)
    aside = set(detail["aside"])
    return [f["label"] for f in detail["fields"]
            if not f["value"].strip() and f["label"] not in aside]


def notes() -> list[dict]:
    """The `##` sections of the working notes file, as headings and a line."""
    if not NOTES.is_file():
        return []
    out, heading, body = [], None, []
    for line in NOTES.read_text(encoding="utf-8").split("\n"):
        if line.startswith("## "):
            if heading:
                out.append({"heading": heading, "gist": " ".join(body).strip()[:240]})
            heading, body = line[3:].strip(), []
        elif heading and line.strip() and not line.startswith(("|", "-", "*", "#")):
            body.append(line.strip())
    if heading:
        out.append({"heading": heading, "gist": " ".join(body).strip()[:240]})
    return out


def _sections() -> tuple[str, list[tuple[str, str]]]:
    """The notes file as its preamble and (heading, whole section text) pairs."""
    text = NOTES.read_text(encoding="utf-8") if NOTES.is_file() else ""
    parts = re.split(r"(?m)^(?=## )", text)
    head, rest = (parts[0], parts[1:]) if parts and not parts[0].startswith("## ") else ("", parts)
    return head, [(s.split("\n", 1)[0][3:].strip(), s) for s in rest]


def _write(head: str, sections: list[tuple[str, str]], done: str) -> None:
    from api import records

    body = "".join(s if s.endswith("\n") else s + "\n" for _, s in sections)
    if body and head and not head.endswith("\n\n"):
        head = head.rstrip("\n") + "\n\n"
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    entities.save_text(NOTES, (head + body).rstrip("\n") + "\n")
    records.touch(done, NOTES)


def add_note(heading: str, text: str = "") -> list[dict]:
    """Add an entry to the working notes, at the end. -> the notes as listed.

    One `##` section, the same shape as the entries written by hand, so the
    file stays readable on its own and a hand-written entry and one added here
    are the same thing.
    """
    heading = " ".join(heading.split())
    if not heading:
        raise ValueError("an entry needs a heading")
    head, sections = _sections()
    if any(h == heading for h, _ in sections):
        raise ValueError(f"there is already an entry called {heading!r}")
    if not NOTES.is_file():
        head = "# Open corpus work\n\n"
    section = f"## {heading}\n" + (f"\n{text.strip()}\n" if text.strip() else "")
    if sections:
        last_heading, last = sections[-1]
        sections[-1] = (last_heading, last.rstrip("\n") + "\n\n")
    _write(head, sections + [(heading, section)], f"Add {heading} to the working notes")
    return notes()


def remove_note(heading: str) -> list[dict]:
    """Take an entry out of the working notes once it is done. The history keeps it."""
    head, sections = _sections()
    kept = [(h, s) for h, s in sections if h != heading]
    if len(kept) == len(sections):
        raise KeyError(heading)
    if kept:
        last_heading, last = kept[-1]
        kept[-1] = (last_heading, last.rstrip("\n") + "\n")
    _write(head, kept, f"Mark {heading} done in the working notes")
    return notes()


def survey() -> dict:
    """Every writing task the corpus can be asked about, grouped by kind."""
    empty, thin, uncompiled, decisions, untracked = [], [], [], [], []
    missing: dict[str, list[str]] = {}
    gaps = []

    # The listing already carries the path and the template. Looking each one
    # up again walked the whole tree per entity, twice over, which was most of
    # what this page cost.
    rows = entities.listing()
    for row in rows:
        path = REPO / row.path
        template = row.template
        item = {"slug": row.slug, "title": row.title, "template": template,
                "folder": row.folder, "words": row.words}

        if _uncompiled(path):
            uncompiled.append(item)
        elif row.words == 0:
            empty.append(item)
        elif row.words < THIN:
            thin.append({**item, "empty": len(_empty_fields(path))})
        else:
            blank = _empty_fields(path)
            if blank:
                gaps.append({**item, "fields": blank})

        if not row.wa_id:
            untracked.append(item)

        plan = wa_sidebar.sidebar_plan(path, template)
        problems = []
        for link in plan["links"]:
            if not link.get("target") and not link.get("targets"):
                problems.append({"label": link["label"], "value": link["value"],
                                 "why": link.get("problem", "")})
                # A row naming an article nobody has written is a writing task
                # in its own right, listed once with everyone who wants it.
                if "holds no" in link.get("problem", ""):
                    missing.setdefault(link["value"], []).append(row.slug)
        for label in plan["unknown"]:
            problems.append({"label": label, "value": "", "why": "names no World Anvil field"})
        for warning in plan["warnings"]:
            if warning["severity"] == "refuse":
                problems.append({"label": warning["label"], "value": warning["value"],
                                 "why": warning["note"]})
        if problems:
            decisions.append({**item, "rows": problems})

    empty.sort(key=lambda e: (e["folder"], e["title"]))
    thin.sort(key=lambda e: e["words"])
    gaps.sort(key=lambda e: -len(e["fields"]))
    decisions.sort(key=lambda e: -len(e["rows"]))

    return {
        "counts": {
            "entities": len(rows),
            "empty": len(empty),
            "thin": len(thin),
            "uncompiled": len(uncompiled),
            "gaps": len(gaps),
            "decisions": sum(len(d["rows"]) for d in decisions),
            "missing": len(missing),
        },
        "uncompiled": uncompiled,
        "empty": empty,
        "thin": thin,
        "gaps": gaps,
        "decisions": decisions,
        "missing": [{"title": t, "wanted_by": w} for t, w in sorted(missing.items())],
        "untracked": untracked,
        "notes": notes(),
        "notesPath": str(NOTES.relative_to(REPO)).replace("\\", "/"),
    }
