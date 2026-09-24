"""The whole lineage, read once and kept, so the app can show what it implies.

World Anvil stores exactly one relation: the parent link, held on the child's
article. Children are that same fact read from the other end, and the pair who
share a child are co-parents — which for this corpus is the spouse line for
every married couple in the royal lineages. None of the three comes back from
the API. Only the parent link does, one article at a time.

So the parents are read across the corpus in one pass and cached, and children
and co-parents are worked out from the cache. That turns 88 requests into one
reading that answers questions the API cannot answer at all.

The cache is derived and disposable. It is never pushed, never read as canon,
and nothing in a canon file depends on it: parents live on the site, and this
is a copy of what the site says, with the date it said it.
"""

from __future__ import annotations

import json
import pathlib
import time
from typing import Callable

HERE = pathlib.Path(__file__).resolve().parent.parent
CACHE = HERE / "schemas" / "_lineage.json"
THROTTLE = 0.35

# The parent fields a Person article carries. Kept here rather than imported
# from the API layer so this module stays free of it.
PARENT_FIELDS = (
    "parentBiological1", "parentBiological2",
    "parentAdopting1", "parentAdopting2", "parentSurrogate",
)


def load() -> dict:
    """The cached reading, or an empty one."""
    if not CACHE.is_file():
        return {"read": None, "people": {}}
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"read": None, "people": {}}


def save(data: dict) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")


def read_all(people: list, fetch: Callable[[str], dict],
             progress: Callable[[int, int], None] | None = None) -> dict:
    """Read every person's parents from World Anvil and cache the lot.

    `people` are entities carrying a wa_id; `fetch` reads one live article.
    Throttled: this is 88 requests in a row against somebody else's server.

    An article that cannot be read keeps whatever the cache already held for
    it, so one failure in the middle costs that one person rather than the
    whole reading.
    """
    held = load().get("people") or {}
    by_wa_id = {e.wa_id: e.slug for e in people}
    out: dict[str, dict] = {}
    failed: list[str] = []

    for i, entity in enumerate(people, 1):
        try:
            live = fetch(entity.wa_id)
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"{entity.slug}: {type(exc).__name__}")
            if entity.slug in held:
                out[entity.slug] = held[entity.slug]
            if progress:
                progress(i, len(people))
            continue

        parents = {}
        for key in PARENT_FIELDS:
            link = live.get(key)
            if isinstance(link, dict) and link.get("id"):
                parents[key] = {
                    "wa_id": link["id"],
                    "title": link.get("title") or "",
                    "slug": by_wa_id.get(link["id"]),
                }
        out[entity.slug] = {
            "title": entity.title,
            "wa_id": entity.wa_id,
            "parents": parents,
        }
        if progress:
            progress(i, len(people))
        time.sleep(THROTTLE)

    data = {
        "read": time.strftime("%Y-%m-%d %H:%M:%S"),
        "people": out,
        "failed": failed,
    }
    save(data)
    return data


def remember(slug: str, title: str, wa_id: str, live: dict,
             by_wa_id: dict[str, str]) -> None:
    """Record one person's parents from an article just read.

    A parent set in the app changes what the cache should say about children
    and co-parents everywhere, and the cache is only otherwise filled by a run
    over the whole corpus. Writing the one row keeps the derived view true
    without asking World Anvil for the other 87.
    """
    data = load()
    parents = {}
    for key in PARENT_FIELDS:
        link = live.get(key)
        if isinstance(link, dict) and link.get("id"):
            parents[key] = {
                "wa_id": link["id"],
                "title": link.get("title") or "",
                "slug": by_wa_id.get(link["id"]),
            }
    people = data.setdefault("people", {})
    people[slug] = {"title": title, "wa_id": wa_id, "parents": parents}
    save(data)


def survey(data: dict | None = None) -> dict:
    """Parents, children and co-parents, worked out from one reading.

    Children invert the parent links. Co-parents are the pairs who appear as
    the two parents of the same child — the nearest thing to the spouse line
    that can be derived, and the reason it only covers people who had children
    together. A married couple with no children recorded is not in it, which is
    exactly the case that first showed the spouse data was unreachable.
    """
    data = data or load()
    people = data.get("people") or {}

    children: dict[str, list[str]] = {}
    pairs: dict[tuple[str, str], list[str]] = {}

    for slug, row in people.items():
        named = []
        for key, link in (row.get("parents") or {}).items():
            parent = link.get("slug")
            if not parent:
                continue
            children.setdefault(parent, []).append(slug)
            if key in ("parentBiological1", "parentBiological2"):
                named.append(parent)
        if len(named) == 2:
            pairs.setdefault(tuple(sorted(named)), []).append(slug)

    for kids in children.values():
        kids.sort(key=lambda s: (people.get(s) or {}).get("title") or s)

    co: dict[str, list[dict]] = {}
    for (one, two), kids in pairs.items():
        for slug, other in ((one, two), (two, one)):
            co.setdefault(slug, []).append({
                "slug": other,
                "title": (people.get(other) or {}).get("title") or other,
                "children": sorted(kids, key=lambda s: (people.get(s) or {}).get("title") or s),
            })

    return {
        "read": data.get("read"),
        "failed": data.get("failed") or [],
        "counts": {
            "people": len(people),
            "withParents": sum(1 for r in people.values() if r.get("parents")),
            "withChildren": len(children),
            "couples": len(pairs),
        },
        "children": children,
        "coParents": co,
    }


def about(slug: str, data: dict | None = None) -> dict:
    """What the cache knows about one person, ready for a panel."""
    survey_all = survey(data)
    people = (data or load()).get("people") or {}
    return {
        "read": survey_all["read"],
        "children": [
            {"slug": s, "title": (people.get(s) or {}).get("title") or s}
            for s in survey_all["children"].get(slug, [])
        ],
        "coParents": survey_all["coParents"].get(slug, []),
    }
