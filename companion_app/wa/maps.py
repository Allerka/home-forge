"""Link the pins on the world's maps to the articles they name.

Pins were placed on the maps before most of the places had articles, so most
link to nothing. A pin carries one link field per kind of target, as read from
a live marker on 8 October 2026: `targetLocation`, `targetOrganization`,
`targetArticle`, `targetCategory`, `targetHistoricalEntry` and `targetMap`.
Norland City's pin holds its settlement in `targetLocation`.

This works out, for every pin linking to nothing, which article its title
names, and which field that article goes in. The author confirms each one on
the Maps page before anything is written.

Which field an article goes in follows its class. A place goes in
`targetLocation`, as Norland City's does; settlements and landmarks are places
the way a Location field already takes them in a sidebar. An organization goes
in `targetOrganization`, and everything else in `targetArticle`. Only the
first is confirmed from a live pin, so every write is read back, and a pairing
World Anvil does not keep is reported.

Chronicle maps are out of reach: the API answers 404 for anything inside a
chronicle, so their pins cannot be read or linked from here.
"""

from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent.parent
CACHE = HERE / "schemas" / "articles"

TARGETS = ("targetLocation", "targetOrganization", "targetArticle",
           "targetCategory", "targetHistoricalEntry", "targetMap")

PLACES = ("Location", "Settlement", "Landmark")


TYPES = HERE / "schemas" / "_markertypes.json"

# A pin type's picture, by its `identifier`: red_city, flat_black_alchemist.
# Found by trying addresses on 8 October 2026; the type records carry no
# picture address of their own. The picture sizes match the records' icon
# sizes, 35 by 60 for a classic pin and 40 by 40 for a flat one.
PICTURE = "https://www.worldanvil.com/images/markers/{}.png"


def picture(identifier: str) -> str:
    return PICTURE.format(identifier) if identifier else ""


def saved_types() -> list[dict]:
    """The pin types as last read: {id, title, identifier, tags, picture}."""
    try:
        held = json.loads(TYPES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return held if isinstance(held, list) else []


def save_types(types: list[dict]) -> None:
    TYPES.write_text(json.dumps(types, indent=1, ensure_ascii=False) + "\n",
                     encoding="utf-8", newline="\n")


def field_for(entity_class: str) -> str:
    """The pin field an article of this class is linked through."""
    if entity_class in PLACES:
        return "targetLocation"
    if entity_class == "Organization":
        return "targetOrganization"
    return "targetArticle"


def link_of(marker: dict) -> dict | None:
    """What a pin links to now, as {field, id, title}, or None."""
    for field in TARGETS:
        held = marker.get(field)
        if isinstance(held, dict) and held.get("id"):
            return {"field": field, "id": str(held["id"]),
                    "title": held.get("title") or ""}
    return None


def articles(cache: pathlib.Path = CACHE) -> list[dict]:
    """Every article the world holds, as {id, title, class}, by title."""
    out = []
    for path in cache.glob("*.json"):
        try:
            art = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        title = (art.get("title") or "").strip()
        if title and art.get("id") and art.get("entityClass"):
            out.append({"id": art["id"], "title": title, "class": art["entityClass"]})
    return sorted(out, key=lambda a: a["title"].casefold())


def propose(title: str, every: list[dict]) -> dict:
    """The article a pin's title names. -> {article, problem}."""
    want = title.strip().casefold()
    if not want or want == "untitled":
        return {"article": None, "problem": "the pin has no title to go by"}
    found = [a for a in every if a["title"].casefold() == want]
    if len(found) == 1:
        return {"article": found[0], "problem": ""}
    if found:
        return {"article": None,
                "problem": f"{len(found)} articles are titled {title.strip()!r}"}
    return {"article": None, "problem": f"no article is titled {title.strip()!r}"}


def plan(maps: list[dict], every: list[dict]) -> list[dict]:
    """One row per pin, saying what it links to and what it would be linked to.

    `maps` is [{id, title, markers: [marker as read at granularity 2]}].
    """
    rows = []
    for m in maps:
        for marker in m.get("markers") or []:
            title = (marker.get("title") or marker.get("labelTitle") or "").strip()
            now = link_of(marker)
            row = {"map": m["title"], "mapId": m["id"], "id": marker["id"],
                   "title": title, "linked": now, "article": None, "problem": ""}
            if not now:
                row.update(propose(title, every))
            rows.append(row)
    return sorted(rows, key=lambda r: (r["map"].casefold(), r["title"].casefold()))
