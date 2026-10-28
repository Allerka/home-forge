"""The world's front page: a list of the articles most recently made or changed.

World Anvil's own Recent Articles section only shows articles picked by hand
in its editor, and the API offers no way to pick them, so it showed the four
starter articles and nothing else. The world's homepage content blocks
(`homepageContent1` to `4`) are writable, so the list is written into one of
those instead, and rewritten whenever something is published.

Only articles a reader can open go in: public, and not a Draft. Recency is the
article's `updateDate` as World Anvil lists it, which a new article also
carries, so made and changed are one ordering.

Only articles with something written in them go in, too: one holding fewer
than `WORDS` words of prose is a stub, and creating fifty stubs at once filled
the list with empty pages. A stub joins the list when it is written up.

The block is the tool's own. A block holding anything other than what this
writes was written by hand and is never overwritten, the same rule the
composed sidebar panel follows.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent.parent
CONFIG = HERE / "state" / "homepage.json"
# What each article held when it last went on the list, so a later edit can be
# measured against it. Written by the app and committed with the other state.
RECENT = HERE / "state" / "homepage-recent.json"

# What makes a change worth listing: the prose grew by this many words since it
# was last listed, or this many fields of prose changed in a single publish.
# One field touched, or a few words moved, is an edit and not a piece of
# writing. Sidebar rows are data and never count:
# Connor's Given Name and Family Name rows, two rows left empty to clear the
# site's, and a link added to his text made five, and put an article nobody
# had written in since the 19th at the top of the list.
WORDS = 50
FIELDS = 5

# The hash an empty field had in records kept before empty fields were left out.
EMPTY = hashlib.sha1(b"").hexdigest()[:10]

BLOCKS = ("homepageContent1", "homepageContent2", "homepageContent3",
          "homepageContent4")
DEFAULTS = {"enabled": True, "count": 10, "block": BLOCKS[0]}
MOST = 50

# The heading the block opens with, as a header the way the homepage's own
# sections are headed. With the shape below it, it is how a block this tool
# wrote is told apart from one written by hand.
# [h1], because [h2] came out a size smaller than the sections beside it.
HEADING = "[h1]Recently written[/h1]"

# Headings earlier versions wrote over article blocks. Still recognised as
# this tool's own, so a block holding one is replaced rather than refused.
EARLIER_HEADINGS = ("[h2]Recently written[/h2]",)

# What the first version wrote: a bold line and a list of links. Likewise.
OLD_HEADING = "[b]Recently written[/b]"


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


def recent(stubs: list[dict], count: int,
           when: dict[str, str] | None = None) -> list[dict]:
    """The `count` readable articles most recently made or changed, newest first.

    `when` maps an article id to the time it last changed in a way worth
    listing, or to "" for one too thin to list. An article it does not name is
    dated by the site's `updateDate`.
    """
    when = when or {}
    shown = [s for s in stubs if readable(s) and (s.get("title") or "").strip()
             and s.get("entityClass") and when.get(s.get("id"), "unread") != ""]
    return sorted(shown, key=lambda s: when.get(s.get("id")) or _when(s),
                  reverse=True)[:count]


def load_recent() -> dict[str, dict]:
    """id -> {seen, at, words, fields}, as last recorded. Empty when never kept."""
    try:
        held = json.loads(RECENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def save_recent(state: dict[str, dict]) -> None:
    RECENT.write_text(json.dumps(dict(sorted(state.items())), indent=1) + "\n",
                      encoding="utf-8", newline="\n")


def snapshot(fields: dict[str, str], prose: set[str]) -> dict:
    """What an article holds now: its prose in words, and a hash of each field
    of prose that holds anything.

    `fields` are the values a push would send, by key; `prose` names the keys
    that are text rather than sidebar values. Markup and the ids inside a
    mention are not words. `prose` is carried along for `substantive`, and
    left out of what is kept.
    """
    def words(text: str) -> int:
        text = re.sub(r"@\[([^\]]*)\]\([^)]*\)", r"\1", text)
        text = re.sub(r"\[/?[A-Za-z0-9]+[^\]]*\]", " ", text)
        return len(text.split())

    return {"words": sum(words(v) for k, v in fields.items() if k in prose),
            "fields": {k: hashlib.sha1(" ".join(v.split()).encode("utf-8")).hexdigest()[:10]
                       for k, v in fields.items() if k in prose and v.strip()},
            "prose": sorted(prose)}


def substantive(was: dict, now: dict) -> bool:
    """Whether the change from `was` to `now` is worth putting on the list."""
    if now["words"] - was.get("words", 0) >= WORDS:
        return True
    # A record kept before sidebar rows and empty fields were left out still
    # holds them, and they are not counted from either side.
    kinds = set(now.get("prose") or ())
    old = {k: v for k, v in was.get("fields", {}).items()
           if (not kinds or k in kinds) and v != EMPTY}
    new = now["fields"]
    changed = {k for k in new if new[k] != old.get(k)} | {k for k in old if k not in new}
    return len(changed) >= FIELDS


def stamp(stubs: list[dict], snapshots: dict[str, dict],
          state: dict[str, dict]) -> tuple[dict[str, str], dict[str, dict]]:
    """When each readable article last changed in a way worth listing.

    -> (id -> that time, the state to keep). An article met for the first time
    is dated by the site, so the list does not reshuffle when this begins. One
    whose site date has not moved since it was last looked at is not read again.
    A change that is not substantive leaves its time where it was. Its word
    count stays at what it was measured against, so words added in small edits
    add up. Its fields move on to what this publish left, so fields count one
    publish at a time: five changed in one go is a piece of work, and five
    touched over a week of small edits is not.

    An article holding fewer than `WORDS` words of prose is dated "", which
    keeps it off the list until it is written up.
    """
    kept = dict(state)
    when: dict[str, str] = {}
    for stub in stubs:
        ident = stub.get("id")
        if not ident or not readable(stub):
            continue
        site = _when(stub)
        held = kept.get(ident)
        if held is not None and held.get("seen") == site:
            when[ident] = held["at"] if _written(held) else ""
            continue
        snap = snapshots.get(ident)
        if snap is None:
            when[ident] = (held or {}).get("at") or site
            continue
        if held is None or substantive(held, snap):
            kept[ident] = {**_kept(snap), "seen": site, "at": site}
        else:
            # The word baseline stays where it was; what the article holds now
            # is kept beside it, for whether it counts as written. The fields
            # are measured against this publish next time.
            kept[ident] = {**held, "seen": site, "now": snap["words"],
                           "fields": snap["fields"]}
        when[ident] = kept[ident]["at"] if _written(snap) else ""
    return when, kept


def _kept(snap: dict) -> dict:
    return {k: v for k, v in snap.items() if k != "prose"}


def _written(snap: dict) -> bool:
    """Whether an article holds enough prose to count as written."""
    return snap.get("now", snap.get("words", WORDS)) >= WORDS


def render(articles: list[dict]) -> str:
    """The block's BBCode: the heading, then an article block for each.

    An article block is World Anvil's own card for an article: its cover
    picture, title, type, date and excerpt, linking to it. It is the same card
    the homepage's own sections use, which a list of links did not match.
    """
    if not articles:
        return ""
    cards = "\n".join(f"[articleblock:{a['id']}]" for a in articles)
    return f"{HEADING}\n{cards}"


# The whole of a block this tool wrote, however World Anvil spaced it out:
# the heading and article blocks, or the first version's heading and links.
_OURS = re.compile(
    "(?:" + "|".join(re.escape(h) for h in (HEADING, *EARLIER_HEADINGS)) + ")"
    + r"(?:\s*\[articleblock:[0-9a-f-]+\])*"
    + "|" + re.escape(OLD_HEADING)
    + r"\s*\[ul\]\s*(?:\[li\]@\[[^\]\n]+\]\([A-Za-z]+:[0-9a-f-]+\)\[/li\]\s*)*\[/ul\]")


def ours(text: str | None) -> bool:
    """Whether a live block is empty or holds only what this writes.

    World Anvil may store the line breaks as `[br]`, as it does in the sidebar
    panel, so those count as space.
    """
    text = (text or "").replace("[br]", "\n").strip()
    return not text or bool(_OURS.fullmatch(text))
