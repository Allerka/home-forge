"""The world's front page: a list of the articles most recently made or changed.

World Anvil's own Recent Articles section only shows articles picked by hand
in its editor, and the API offers no way to pick them, so it showed the four
starter articles and nothing else. The world's homepage content blocks
(`homepageContent1` to `4`) are writable, so the list is written into one of
those instead, and rewritten whenever something is published.

Only articles a reader can open go in: public, and not a Draft. Recency is the
article's `updateDate` as World Anvil lists it, which a new article also
carries, so made and changed are one ordering.

The block is the tool's own. A block holding anything other than what this
writes was written by hand and is never overwritten, the same rule the
composed sidebar panel follows.
"""

from __future__ import annotations

import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent.parent
CONFIG = HERE / "state" / "homepage.json"

BLOCKS = ("homepageContent1", "homepageContent2", "homepageContent3",
          "homepageContent4")
DEFAULTS = {"enabled": True, "count": 10, "block": BLOCKS[0]}
MOST = 50

# The line the block opens with. It is also how a block this tool wrote is
# told apart from one written by hand.
HEADING = "[b]Recently written[/b]"


def settings() -> dict:
    """How the list is kept: on or off, how long, and which block it goes in."""
    try:
        held = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = {}
    out = dict(DEFAULTS)
    if isinstance(held.get("enabled"), bool):
        out["enabled"] = held["enabled"]
    if isinstance(held.get("count"), int) and 1 <= held["count"] <= MOST:
        out["count"] = held["count"]
    if held.get("block") in BLOCKS:
        out["block"] = held["block"]
    return out


def save_settings(enabled: bool | None = None, count: int | None = None,
                  block: str | None = None) -> dict:
    """Change how the list is kept. Raises ValueError on a value it cannot take."""
    now = settings()
    if enabled is not None:
        now["enabled"] = bool(enabled)
    if count is not None:
        if not isinstance(count, int) or not 1 <= count <= MOST:
            raise ValueError(f"the list holds 1 to {MOST} articles, not {count!r}")
        now["count"] = count
    if block is not None:
        if block not in BLOCKS:
            raise ValueError(f"{block!r} is not one of the homepage blocks")
        now["block"] = block
    CONFIG.write_text(json.dumps(now, indent=2) + "\n", encoding="utf-8",
                      newline="\n")
    return now


def _when(stub: dict) -> str:
    held = stub.get("updateDate")
    return (held.get("date") if isinstance(held, dict) else held) or ""


def readable(stub: dict) -> bool:
    """Whether a reader can open this article: public and not a Draft."""
    return stub.get("state") == "public" and not stub.get("isDraft")


def recent(stubs: list[dict], count: int) -> list[dict]:
    """The `count` readable articles most recently made or changed, newest first."""
    shown = [s for s in stubs if readable(s) and (s.get("title") or "").strip()
             and s.get("entityClass")]
    return sorted(shown, key=_when, reverse=True)[:count]


def mention_type(entity_class: str) -> str:
    """The type a mention names: the class with its first letter lowered.

    MilitaryConflict is militaryConflict, the way every mention in the corpus
    writes it.
    """
    return entity_class[:1].lower() + entity_class[1:]


def render(articles: list[dict]) -> str:
    """The block's BBCode: the heading, then a list of links."""
    if not articles:
        return ""
    items = "\n".join(
        f"[li]@[{a['title'].strip()}]({mention_type(a['entityClass'])}:{a['id']})[/li]"
        for a in articles)
    return f"{HEADING}\n[ul]\n{items}\n[/ul]"


# The whole of a block this tool wrote, however World Anvil spaced it out.
_OURS = re.compile(
    re.escape(HEADING)
    + r"\s*\[ul\]\s*(?:\[li\]@\[[^\]\n]+\]\([A-Za-z]+:[0-9a-f-]+\)\[/li\]\s*)*\[/ul\]")


def ours(text: str | None) -> bool:
    """Whether a live block is empty or holds only what this writes.

    World Anvil may store the line breaks as `[br]`, as it does in the sidebar
    panel, so those count as space.
    """
    text = (text or "").replace("[br]", "\n").strip()
    return not text or bool(_OURS.fullmatch(text))
