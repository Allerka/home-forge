"""The world's article titles as World Anvil lists them now.

The link search matches prose against article titles, and read them from the
cache of each article. That cache is also the app's record of when it last saw
the article, which is how a change made on the site is noticed, so it moves
only when something is pushed or pulled. A title changed on the site changes no
field and moved nothing: Haddin Al Senna was renamed Haddin al-Senna and the
search went on looking for the old spelling until a check happened to refresh
the article.

So the titles have a copy of their own. One listing of the world gives every
title, and this keeps it, apart from the article cache, for the link search to
read. Nothing here touches the article cache.

Reading the site can fail or be refused, offline mode among them, and a link
search that cannot refresh its titles is still worth running on the ones it
has, so a failed read leaves the old list in place and says so by returning
False.
"""

from __future__ import annotations

import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
PATH = HERE / "schemas" / "_titles.json"

# How long a reading is trusted. A listing of the world is a dozen
# requests and several seconds, so it is not taken for every link search.
MAX_AGE = 300.0


def load() -> dict[str, str]:
    """id -> the title World Anvil last listed it under. Empty when never read."""
    try:
        held = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    titles = held.get("titles") if isinstance(held, dict) else None
    return dict(titles) if isinstance(titles, dict) else {}


def age() -> float | None:
    """Seconds since the list was read, or None if it never was."""
    try:
        return time.time() - float(json.loads(PATH.read_text(encoding="utf-8"))["read"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def read_at() -> float:
    """When the list was read, as a timestamp; 0 if it never was."""
    try:
        return float(json.loads(PATH.read_text(encoding="utf-8"))["read"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0


def newest(article_id: str, saved_title: str, saved_at: float) -> str:
    """An article's title: the list's, unless its saved copy is newer.

    A copy fetched after the list was read knows a rename the list does not,
    such as one this tool has just pushed. Older than the list, it may hold a
    title the site has since changed.
    """
    listed = load().get(article_id) if saved_at <= read_at() else None
    return (listed or saved_title or "").strip()


def save(titles: dict[str, str], read: float | None = None) -> None:
    """Keep the list. `read` keeps the time of an earlier reading, for a
    change to one title that is not a new reading of the whole world."""
    PATH.write_text(json.dumps({"read": time.time() if read is None else read,
                                "titles": titles},
                               indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _listed() -> dict[str, str]:
    """Every article in the world with its title, from the site."""
    from wa import categories as wa_categories
    from wa import reading

    _, post, base = wa_categories._wire()
    titles: dict[str, str] = {}
    offset = 0
    while True:
        answer = reading.listing(f"{base}/world/articles",
                                 params={"id": wa_categories.WORLD},
                                 json={"limit": 50, "offset": offset},
                                 headers=post, timeout=25)
        answer.raise_for_status()
        body = answer.json()
        if body.get("success") is False:
            raise ValueError("listing the world's articles returned success=false")
        batch = body.get("entities", [])
        for stub in batch:
            if stub.get("id") and (stub.get("title") or "").strip():
                titles[stub["id"]] = stub["title"].strip()
        if len(batch) < 50:
            return titles
        offset += 50


def refresh(max_age: float = MAX_AGE) -> bool:
    """Read the titles again when the last reading is older than `max_age`.

    -> whether the list is fresh, either because it was or because it now is.
    """
    held = age()
    if held is not None and held < max_age:
        return True
    try:
        listed = _listed()
    except Exception:  # noqa: BLE001 - offline, refused or down: keep what is held
        return False
    if not listed:
        return False
    save(listed)
    return True


def differing(rows: list[dict], listed: dict[str, str] | None = None) -> list[dict]:
    """The articles whose file heading and site title are not the same.

    `rows` are dicts with `slug`, `title` and `wa_id`. An article the list
    does not name is left out, since nothing is known about its site title.
    Nothing is decided here: the two titles are given side by side and the
    author chooses.
    """
    listed = load() if listed is None else listed
    out = []
    for row in rows:
        site = " ".join((listed.get(row.get("wa_id") or "") or "").split())
        file = " ".join((row.get("title") or "").split())
        if site and file and site != file:
            out.append({"slug": row["slug"], "wa_id": row["wa_id"],
                        "file": file, "site": site})
    return sorted(out, key=lambda r: r["file"].casefold())
