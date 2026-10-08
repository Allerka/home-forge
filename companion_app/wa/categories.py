"""Keep local wa_category in step with how World Anvil files each article.

The category is the author's filing system on the site, changed there rather
than here, so this reads it and writes it into frontmatter. Nothing is pushed.

    python wa_categories.py            what the site says, and what is unsorted
    python wa_categories.py --sync     write it into frontmatter
    python wa_categories.py --fetch    re-read the site first

The fetch also rebuilds `schemas/_categories.json`, which is the file the
app's category picker reads. Run it after adding or removing a category on
World Anvil, or the picker will not know.
"""

from __future__ import annotations

import argparse
import collections
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
CACHE = HERE / "schemas" / "articles"
CATEGORIES = HERE / "schemas" / "_timelines.json"
# The categories as the app reads them: id -> title, parent, article count.
NESTED = HERE / "schemas" / "_categories.json"
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import entities  # noqa: E402
from wa import reading  # noqa: E402

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"

# World Anvil's default holding category. An article here has not been filed.
UNSORTED = "Staging Area"


def _wire() -> tuple[dict, dict, str]:
    """-> (read headers, write headers, base url)."""
    from wa.env import credentials

    key, token = credentials()
    headers = {"x-application-key": key, "x-auth-token": token,
               "Accept": "application/json",
               "User-Agent": "HomeForge (local, 0.1)"}
    return (headers, {**headers, "Content-type": "application/json"},
            "https://www.worldanvil.com/api/external/boromir")


def list_categories() -> list[dict]:
    """The world's categories as World Anvil lists them: id and title, no parent."""

    _, post, base = _wire()
    categories, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/categories", params={"id": WORLD},
                          json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        if r.json().get("success") is False:
            raise RuntimeError("listing the categories returned success=false")
        batch = r.json().get("entities", [])
        categories.extend(batch)
        if len(batch) < 50:
            return categories
        offset += 50


def parent_of(cat_id: str) -> str | None:
    """The id of the category this one is filed inside, None at the top level."""

    headers, _, base = _wire()
    r = reading.get(f"{base}/category", params={"id": cat_id, "granularity": 2},
                     headers=headers, timeout=25)
    r.raise_for_status()
    parent = r.json().get("parent")
    return parent.get("id") if isinstance(parent, dict) else None


def remember_category(cat_id: str, title: str, parent: str | None) -> None:
    """Add one category to the nested file the app reads, without re-reading all.

    Making a category used to re-read every category in the world to learn of
    it: a request each, twenty-seven of them, after every one made. Making a
    branch of fourteen was hundreds of requests, and World Anvil dropped the
    connection partway through one of those re-reads, after the category it
    followed had been made. The file never learned of it, so trying again
    would have made it a second time. What was made is already known here.
    """
    nested = json.loads(NESTED.read_text(encoding="utf-8")) if NESTED.is_file() else {}
    # Made private, as every category made here is.
    nested[cat_id] = {"title": title, "parent": parent, "articles": 0,
                      "redirect": None, "state": "private"}
    NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def forget_category(cat_id: str) -> None:
    """Take a deleted category out of the nested file the app reads."""
    if not NESTED.is_file():
        return
    nested = json.loads(NESTED.read_text(encoding="utf-8"))
    if nested.pop(cat_id, None) is not None:
        NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                          encoding="utf-8")


def remember_moved(cat_id: str, title: str, parent: str | None) -> None:
    """Record a category renamed or moved, keeping what else is known of it.

    Re-reading every category after one moved took over half a minute. The
    article count and redirect are the category's own and a move leaves them
    alone. Its descendants keep their parent ids, so their paths follow.
    """
    nested = json.loads(NESTED.read_text(encoding="utf-8")) if NESTED.is_file() else {}
    row = nested.get(cat_id, {"articles": 0, "redirect": None})
    nested[cat_id] = {**row, "title": title, "parent": parent}
    NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def redirect_of(detail: dict) -> dict | None:
    """The article a category opens in place of its own page, as id and title.

    `articleRedirect` on a category read at granularity 2. It was null on all
    forty of the world's categories when first read on 1 October 2026.
    """
    held = detail.get("articleRedirect")
    if isinstance(held, dict) and held.get("id"):
        return {"id": held["id"], "title": held.get("title") or ""}
    return None


def remember_redirect(cat_id: str, redirect: dict | None) -> None:
    """Record the article a category now opens, without re-reading them all."""
    if not NESTED.is_file():
        return
    nested = json.loads(NESTED.read_text(encoding="utf-8"))
    if cat_id not in nested:
        return
    nested[cat_id]["redirect"] = redirect
    NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def remember_state(cat_id: str, state: str) -> None:
    """Record a category made public or private, without re-reading them all."""
    if not NESTED.is_file():
        return
    nested = json.loads(NESTED.read_text(encoding="utf-8"))
    if cat_id not in nested:
        return
    nested[cat_id]["state"] = state
    NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def refetch_categories() -> int:
    """Re-read the categories alone. -> how many the world has.

    Apart from the article pass because making or renaming a category has to
    refresh what the picker offers, and re-reading 145 articles to learn about
    a category nothing is filed in yet is a minute spent on nothing.
    """

    headers, post, base = _wire()
    categories, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/categories", params={"id": WORLD},
                          json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        batch = r.json().get("entities", [])
        categories.extend(batch)
        if len(batch) < 50:
            break
        offset += 50

    meta = json.loads(CATEGORIES.read_text(encoding="utf-8")) if CATEGORIES.is_file() else {}
    meta["categories"] = categories
    CATEGORIES.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

    # The nested file is what the app reads: the listing gives no parent, and a
    # path is what identifies a category when two share a title. Nothing wrote
    # this before, so the drop-down went on offering categories that had been
    # deleted on the site and could not offer one newly made there.
    nested = {}
    for row in categories:
        r = reading.get(f"{base}/category", params={"id": row["id"], "granularity": 2},
                         headers=headers, timeout=25)
        if r.status_code == 404:
            continue
        r.raise_for_status()
        detail = r.json()
        parent = detail.get("parent")
        nested[row["id"]] = {
            "title": detail.get("title") or row.get("title") or "",
            "parent": parent.get("id") if isinstance(parent, dict) else None,
            "articles": len(detail.get("articles") or []),
            "redirect": redirect_of(detail),
            "state": detail.get("state") or row.get("state"),
        }
        time.sleep(0.4)
    NESTED.write_text(json.dumps(nested, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    return len(nested)


def refetch() -> int:
    """Re-read the categories and every article, so the cache is current."""

    headers, post, base = _wire()
    refetch_categories()

    stubs, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/articles", params={"id": WORLD},
                          json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        batch = r.json().get("entities", [])
        stubs.extend(batch)
        if len(batch) < 50:
            break
        offset += 50

    # Only articles whose updateDate has moved need a detail fetch.
    stale = []
    for stub in stubs:
        path = CACHE / f"{stub['id']}.json"
        if not path.is_file():
            stale.append(stub)
            continue
        had = (json.loads(path.read_text(encoding="utf-8")).get("updateDate") or {}).get("date")
        if had != (stub.get("updateDate") or {}).get("date"):
            stale.append(stub)

    for stub in stale:
        r = reading.get(f"{base}/article", params={"id": stub["id"], "granularity": 2},
                         headers=headers, timeout=30)
        r.raise_for_status()
        (CACHE / f"{stub['id']}.json").write_text(
            json.dumps(r.json(), indent=2, ensure_ascii=False), encoding="utf-8")
        time.sleep(0.4)
    return len(stale)


def live_category(wa_id: str) -> str | None:
    """The article's category as a full path.

    Two categories can share a title, so the path is what identifies one.
    """
    path = CACHE / f"{wa_id}.json"
    if not path.is_file():
        return None
    value = json.loads(path.read_text(encoding="utf-8")).get("category")
    if not isinstance(value, dict):
        return None
    by_id = {c["id"]: c for c in entities.categories()}
    found = by_id.get(value.get("id"))
    return found["path"] if found else value.get("title")


def report() -> dict:
    rows, unsorted_rows, uncategorised = [], [], []
    for entity in entities.listing():
        if not entity.wa_id:
            continue
        title = live_category(entity.wa_id)
        rows.append((entity.slug, title))
        if title == UNSORTED:
            unsorted_rows.append(entity.slug)
        elif not title:
            uncategorised.append(entity.slug)

    counts = collections.Counter(t for _, t in rows if t)
    names = collections.Counter()
    if CATEGORIES.is_file():
        for c in json.loads(CATEGORIES.read_text(encoding="utf-8")).get("categories", []):
            names[c.get("title") or ""] += 1
    return {
        "counts": counts,
        "unsorted": unsorted_rows,
        "uncategorised": uncategorised,
        "duplicate_names": {t: n for t, n in names.items() if n > 1},
    }


def sync() -> list[tuple[str, str, str]]:
    changed = []
    for entity in entities.listing():
        if not entity.wa_id:
            continue
        title = live_category(entity.wa_id)
        front = entities._frontmatter(entities.find(entity.slug).read_text(encoding="utf-8"))
        was = front.get("wa_category")
        if title and was != title:
            entities.set_frontmatter(entity.slug, {"wa_category": title})
            changed.append((entity.slug, was or "(none)", title))
        elif not title and was:
            entities.set_frontmatter(entity.slug, {"wa_category": ""})
            changed.append((entity.slug, was, "(none)"))
    return changed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="re-read the site first")
    parser.add_argument("--sync", action="store_true", help="write into frontmatter")
    args = parser.parse_args()

    if args.fetch:
        print("re-read %d article(s) that had changed" % refetch())

    state = report()
    print("\narticles per category:")
    for name, count in state["counts"].most_common():
        mark = "   <- World Anvil's holding pen" if name == UNSORTED else ""
        print("   %-28s %3d%s" % (name, count, mark))

    if state["duplicate_names"]:
        print("\ntwo categories share a name, which no title can tell apart:")
        for name, count in state["duplicate_names"].items():
            print("   %s (x%d)" % (name, count))

    if state["uncategorised"]:
        print("\n%d article(s) have no category at all: %s"
              % (len(state["uncategorised"]), ", ".join(state["uncategorised"][:8])))

    if args.sync:
        changed = sync()
        print("\n%d entity(ies) updated" % len(changed))
        for slug, was, now in changed[:10]:
            print("   %-20s %-22s -> %s" % (slug, was, now))
    else:
        print("\nRead only. Pass --sync to write these into frontmatter.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
