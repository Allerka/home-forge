"""The world's TODO list on World Anvil, read for the to-do page.

The site keeps a list of tasks in a panel of its own: each has a title, a
description, a status, a priority and the article it is about. One listing
carries all of that, so reading the list is a request per fifty items.

`isCompleted` is the status menu's position and `priority` runs either side of
zero; docs/DESIGN.md records which were seen in a reading and which follow from
the menu's order. A number neither table holds is shown as itself.
"""

from __future__ import annotations

from wa import categories as wa_categories
from wa import reading

STATUSES = {0: "Incomplete", 1: "In Progress", 2: "In Review", 3: "Complete"}
PRIORITIES = {2: "Critical", 1: "High", 0: "Normal", -1: "Low", -2: "Trivial"}


def listed() -> list[dict]:
    """Every item on the world's TODO list, as World Anvil lists them."""
    _, post, base = wa_categories._wire()
    items, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/todos", params={"id": wa_categories.WORLD},
                            json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        if r.json().get("success") is False:
            raise RuntimeError("listing the world's TODO list returned success=false")
        batch = r.json().get("entities", [])
        items.extend(batch)
        if len(batch) < 50:
            return items
        offset += 50


def _number(value) -> int | None:  # noqa: ANN001 - whatever the listing held
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def shaped(items: list[dict], slugs: dict[str, str]) -> list[dict]:
    """The items as the page shows them. `slugs` maps article ids to corpus
    folders, so a linked article can be opened in the editor."""
    out = []
    for item in items:
        status, priority = _number(item.get("isCompleted")), _number(item.get("priority"))
        article = item.get("article") if isinstance(item.get("article"), dict) else None
        out.append({
            "id": item.get("id") or "",
            "title": (item.get("title") or "").strip(),
            "description": (item.get("description") or "").strip(),
            "status": status,
            "statusName": STATUSES.get(status, "" if status is None else str(status)),
            "priority": priority,
            "priorityName": PRIORITIES.get(priority, "" if priority is None else str(priority)),
            "article": ({"id": article.get("id") or "", "title": article.get("title") or "",
                         "slug": slugs.get(article.get("id") or "")} if article else None),
        })
    # Unfinished first, then by priority, highest first.
    return sorted(out, key=lambda t: (t["status"] == 3, -(t["priority"] or 0),
                                      t["title"].casefold()))
