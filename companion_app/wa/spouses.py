"""Who is married to whom, which World Anvil will not tell this tool.

The article editor's relationships panel sets spouses, and the API returns
none of it. A Person article gives back 205 distinct keys across every
granularity and the only relational ones are the five parent slots, so a
marriage reaches the site's family tree and comes back from nothing.

Children are the parent links read backwards and siblings are a shared
parent, so both survive the round trip. A spouse is neither derivable nor
sent, and a couple with no children between them — Malthus Galloway and Viana
Brackley, Aldwin V and Ysolde I — is invisible to anything reading the API.

So the corpus keeps it, in frontmatter, which is where this repository already
puts a relationship that does not belong in the directory path:

    spouses: [malla-i]

**Named on either side is enough.** A marriage is symmetric and a file that
had to be edited in pairs would go out of step, so this reads both directions
and makes the couple from one mention. Writing goes to the file named, and the
other article shows it without holding it.

Nothing here is ever pushed. `spouses` is not a template field and not an
article property, so no payload carries it and the manifest hash does not
cover it. It lives and dies in the corpus, under version control, which is the
only place it can live at all.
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

KEY = "spouses"


def _named(value: str) -> list[str]:
    """The slugs a frontmatter value names, written the way `nations` is."""
    inner = (value or "").strip()
    if inner.startswith("[") and inner.endswith("]"):
        inner = inner[1:-1]
    return [part.strip() for part in inner.split(",") if part.strip()]


def render(slugs: list[str]) -> str:
    """The frontmatter value for these slugs, or empty to remove the key."""
    kept = list(dict.fromkeys(s.strip() for s in slugs if s.strip()))
    return "[" + ", ".join(kept) + "]" if kept else ""


def declared() -> dict[str, list[str]]:
    """What each entity's own file says, before the other side is counted."""
    out: dict[str, list[str]] = {}
    for row in entities.listing():
        front = entities.detail(row.slug)["frontmatter"]
        named = _named(front.get(KEY, ""))
        if named:
            out[row.slug] = named
    return out


def survey() -> dict:
    """Every marriage the corpus holds, read from both ends.

    A slug naming an entity that is not here is reported rather than dropped,
    because a typo that quietly does nothing is worse than one that says so.
    """
    titles = {row.slug: row.title for row in entities.listing()}
    said = declared()

    couples: set[tuple[str, str]] = set()
    unknown: list[dict[str, str]] = []
    for slug, named in said.items():
        for other in named:
            if other not in titles:
                unknown.append({"slug": slug, "names": other})
                continue
            if other == slug:
                unknown.append({"slug": slug, "names": other})
                continue
            couples.add(tuple(sorted((slug, other))))

    of: dict[str, list[dict[str, str]]] = {}
    for one, two in sorted(couples):
        for slug, other in ((one, two), (two, one)):
            of.setdefault(slug, []).append({"slug": other,
                                            "title": titles.get(other, other)})
    for rows in of.values():
        rows.sort(key=lambda r: r["title"])

    return {"couples": len(couples), "unknown": unknown, "of": of,
            "declared": said}


def about(slug: str) -> list[dict[str, str]]:
    """One person's spouses, whichever file names the marriage."""
    return survey()["of"].get(slug, [])


def set_for(slug: str, slugs: list[str]) -> list[dict[str, str]]:
    """Write this entity's own `spouses` key. Local only.

    The other side is left alone: it does not need the key to show the
    marriage, and writing both would mean two files to keep in step.
    """
    entities.find(slug)                       # raises if there is no such one
    known = {row.slug for row in entities.listing()}
    for other in slugs:
        if other == slug:
            raise ValueError("somebody cannot be married to themselves")
        if other not in known:
            raise ValueError(f"no entity named {other!r}")
    entities.set_frontmatter(slug, {KEY: render(slugs)})
    return about(slug)
