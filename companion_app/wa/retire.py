"""Move aside saved copies of articles World Anvil no longer has.

Every machine keeps a copy of each article as the site last returned it, under
`schemas/articles/`, outside git. A copy outlives its article: the six deleted
on 19 September 2026 (four originals replaced by new articles, two write-check
articles) were moved aside then, came back on the server from a set of copies
seeded before that, and from there reached the Surface on every deploy. Two
saved people called Sophie Brennock meant a row naming her could no longer be
resolved to a link.

So wherever the app reads the world's complete article list, a copy the list
does not name is moved to `schemas/deleted/`, the folder those six went to by
hand. Moved, not deleted: it is the only copy of what the site last held.

A copy a corpus file claims by `wa_id` is never moved. That article was
deleted on the site while its file still names it, which is the author's to
decide about, so it is reported instead.
"""

from __future__ import annotations

import json
import pathlib
import time

HERE = pathlib.Path(__file__).resolve().parent.parent
CACHE = HERE / "schemas" / "articles"
DELETED = HERE / "schemas" / "deleted"

# A list naming far fewer articles than the copies held is more likely a
# short answer from the site than a mass deletion, so nothing is moved then.
MOST_AT_ONCE = 10


def retire_unlisted(listed: set[str], claimed: set[str],
                    cache: pathlib.Path = CACHE,
                    deleted: pathlib.Path = DELETED) -> dict:
    """Move the copies `listed` does not name and `claimed` does not hold.

    -> {"moved": [titles], "claimed": [titles], "held": reason or ""}.
    `claimed` lists the copies a corpus file holds whose article the site no
    longer lists; they stay where they are.
    """
    unlisted = []
    for path in sorted(cache.glob("*.json")):
        if path.stem in listed:
            continue
        try:
            title = json.loads(path.read_text(encoding="utf-8")).get("title") or path.stem
        except (OSError, ValueError):
            title = path.stem
        unlisted.append((path, title))

    held_by_files = [title for path, title in unlisted if path.stem in claimed]
    loose = [(path, title) for path, title in unlisted if path.stem not in claimed]
    if not listed or len(loose) > MOST_AT_ONCE:
        return {"moved": [], "claimed": held_by_files,
                "held": (f"World Anvil's list left out {len(loose)} saved articles, "
                         "more than looks like a deletion, so none was moved")
                if loose else ""}

    stamp = time.strftime("%Y%m%d-%H%M%S")
    moved = []
    if loose:
        deleted.mkdir(parents=True, exist_ok=True)
    for path, title in loose:
        path.replace(deleted / f"{path.stem}-{stamp}.json")
        moved.append(title)
    return {"moved": moved, "claimed": held_by_files, "held": ""}
