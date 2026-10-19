"""The world's TODO list on World Anvil, read for the to-do page.

The site keeps a list of tasks in a panel of its own: each has a title, a
description, a status, a priority and the article it is about. One listing
carries all of that, so reading the list is a request per fifty items.

`isCompleted` is the status menu's position and `priority` runs either side of
zero; docs/DESIGN.md records which were seen in a reading and which follow from
the menu's order. A number neither table holds is shown as itself.
"""

from __future__ import annotations

import requests

from wa import categories as wa_categories
from wa import reading

# Archive is the fifth status, not a field of its own: the site's Open and
# Archived tabs are the same list filtered on it.
STATUSES = {0: "Incomplete", 1: "In Progress", 2: "In Review", 3: "Complete",
            4: "Archived"}
ARCHIVED = 4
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
    return sorted(out, key=lambda t: (t["status"] in (3, ARCHIVED), -(t["priority"] or 0),
                                      t["title"].casefold()))


def read(todo_id: str) -> dict:
    """One item, whole."""
    get, _, base = wa_categories._wire()
    r = reading.get(f"{base}/todo", params={"id": todo_id, "granularity": 2},
                    headers=get, timeout=25)
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise RuntimeError(f"reading the TODO item returned success=false: {body}")
    return body


def _sent(body: dict) -> dict:
    if body.get("success") is False:
        raise RuntimeError(f"World Anvil refused it: {body}")
    return body


def _write(method: str, params: dict | None, payload: dict) -> dict:
    _, post, base = wa_categories._wire()
    r = requests.request(method, f"{base}/todo", params=params, json=payload,
                         headers=post, timeout=30)
    if r.status_code == 422:
        raise RuntimeError(f"422 rejected the payload: {r.text[:400]}")
    r.raise_for_status()
    return _sent(r.json())


def _check(payload: dict) -> None:
    """Refuse a value the site's menus do not offer, before anything is sent."""
    if "isCompleted" in payload and payload["isCompleted"] not in STATUSES:
        raise ValueError(f"no status numbered {payload['isCompleted']!r}")
    if "priority" in payload and payload["priority"] not in PRIORITIES:
        raise ValueError(f"no priority numbered {payload['priority']!r}")
    if "title" in payload and not str(payload["title"]).strip():
        raise ValueError("an item needs a title")


def _landed(todo_id: str, payload: dict) -> dict:
    """Read the item back and name any value that did not land. -> the item."""
    after = read(todo_id)
    missed = []
    for key, value in payload.items():
        held = after.get(key)
        if key == "article":
            held = (held or {}).get("id") if isinstance(held, dict) else None
            value = (value or {}).get("id")
        if key == "world":
            continue
        if (held if held is not None else "") != (value if value is not None else ""):
            missed.append(key)
    if missed:
        raise RuntimeError("World Anvil answered but did not keep: " + ", ".join(missed))
    return after


def create(title: str, description: str = "", priority: int = 0, status: int = 0,
           article_id: str = "") -> dict:
    """Make an item on the world's list, read it back, and return it."""
    payload: dict = {"title": title.strip(), "description": description.strip(),
                     "priority": priority, "isCompleted": status,
                     "world": {"id": wa_categories.WORLD}}
    if article_id:
        payload["article"] = {"id": article_id}
    _check(payload)
    made = _write("PUT", None, payload)
    return _landed(made["id"], payload)


def update(todo_id: str, changes: dict) -> dict:
    """Change an item's title, description, priority, status or article.

    -> the item as read back. `article` is an id, or "" to unlink.
    """
    allowed = {"title", "description", "priority", "isCompleted", "article"}
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError("an item has no " + ", ".join(sorted(unknown)))
    payload = dict(changes)
    if "article" in payload:
        payload["article"] = {"id": payload["article"]} if payload["article"] else None
    for key in ("title", "description"):
        if key in payload:
            payload[key] = str(payload[key]).strip()
    _check(payload)
    _write("PATCH", {"id": todo_id}, payload)
    return _landed(todo_id, payload)
