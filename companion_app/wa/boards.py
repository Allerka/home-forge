"""The world's discussion boards on World Anvil: read, and posted to.

A board holds threads, a thread is a post that names its board, and a reply is
a post that names the post it answers as its `parent`. The world's listing of
posts carries only ids and titles, so every post is read whole to learn where
it belongs: a request per post.

Post bodies are BBCode, the markup the articles use, so a post is written in
markdown here and converted on the way out, as canon is.

A post made as a character cannot be read whole. World Anvil answers 422
"Entity does not exist" at granularity 2, failing inside its own code while it
builds a reference; granularity 1 reads the text and who posted it, but not
`board`, `parent` or `actor`. Such a post is shown without a place. Posting as
a character is refused for now: the field that names the character on create
has not been found.
docs/DESIGN.md records the readings this rests on.

Nothing here deletes a board or a post.
"""

from __future__ import annotations

import requests

from wa import categories as wa_categories
from wa import reading

# The actorType World Anvil gives a post made as a character. A Character
# article's template is called `person` too.
PERSON = "person"
USER = "user"


class BoardError(RuntimeError):
    """World Anvil refused or failed a board request; said in words."""


def _listed(path: str) -> list[dict]:
    """Every row of one of the world's listings, fifty at a time."""
    _, post, base = wa_categories._wire()
    rows, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/{path}", params={"id": wa_categories.WORLD},
                            json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        body = r.json()
        if body.get("success") is False:
            raise BoardError(f"listing the world's {path} returned success=false")
        batch = body.get("entities", [])
        rows.extend(batch)
        if len(batch) < 50:
            return rows
        offset += 50


def _read(kind: str, entity_id: str, granularity: int) -> requests.Response:
    get, _, base = wa_categories._wire()
    return reading.get(f"{base}/{kind}", params={"id": entity_id, "granularity": granularity},
                       headers=get, timeout=25)


def _whole(kind: str, entity_id: str) -> dict:
    r = _read(kind, entity_id, 2)
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise BoardError(f"reading the {kind} returned success=false: {body}")
    return body


def _unreadable_whole(r: requests.Response) -> bool:
    """The 422 a character's post gets at granularity 2."""
    if r.status_code != 422:
        return False
    try:
        summary = (r.json().get("error") or {}).get("summary") or ""
    except ValueError:
        return False
    return "Entity does not exist" in summary


def read_post(post_id: str) -> dict:
    """One post, as whole as World Anvil will give it.

    -> the post's fields, with `placed` False when only granularity 1 could be
    read and `board`, `parent` and `actor` are therefore unknown.
    """
    r = _read("boardpost", post_id, 2)
    if _unreadable_whole(r):
        r = _read("boardpost", post_id, 1)
        r.raise_for_status()
        body = r.json()
        if body.get("success") is False:
            raise BoardError(f"reading the post returned success=false: {body}")
        return {**body, "placed": False}
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise BoardError(f"reading the post returned success=false: {body}")
    return {**body, "placed": True}


def _ref(value) -> str:  # noqa: ANN001 - whatever the post held
    return (value.get("id") or "") if isinstance(value, dict) else ""


def _when(value) -> str:  # noqa: ANN001 - a World Anvil date object, or nothing
    """'2026-11-16 18:28:16', the site's own London time, which sorts as text."""
    return ((value or {}).get("date") or "")[:19] if isinstance(value, dict) else ""


def _post(body: dict) -> dict:
    """A post as the page shows it. `contents` is turned into markdown."""
    from wa.bootstrap import bb_to_md

    return {
        "id": body.get("id") or "",
        "title": "" if (body.get("title") or "") == "untitled" else (body.get("title") or ""),
        "contents": bb_to_md(body.get("contents") or ""),
        "ooc": bb_to_md(body.get("ooc") or ""),
        "dice": ({"result": body.get("diceResult") or "",
                  "description": body.get("diceDescription") or ""}
                 if body.get("diceResult") else None),
        "instructions": bb_to_md(body.get("instructionContent") or ""),
        "by": body.get("actorDisplayName") or "",
        "byType": body.get("actorType") or "",
        "image": body.get("actorImage") or "",
        "when": _when(body.get("creationDate")),
        "board": _ref(body.get("board")),
        "parent": _ref(body.get("parent")),
        "placed": bool(body.get("placed", True)),
        "pinned": bool(body.get("isPinned")),
        "locked": bool(body.get("isLocked")),
    }


def _board(body: dict) -> dict:
    return {"id": body.get("id") or "", "title": body.get("title") or "",
            "description": body.get("description") or "",
            "type": body.get("boardType") or "",
            "parent": _ref(body.get("parent")),
            "state": body.get("state") or "",
            # What the board's own settings show on a post, each set on the
            # site per board.
            "show": {"ooc": bool(body.get("showOoc")), "dice": bool(body.get("showDice")),
                     "instructions": bool(body.get("showInstructions"))}}


def read_all() -> dict:
    """Every board and every post, arranged as boards of threads of replies.

    -> {"boards": [...], "unplaced": [...], "unread": [...]}. A thread carries its
    replies in order; a reply to a reply is listed under the thread it is in.
    A post that could not be read at all is named in `unread` with the reason.
    """
    boards = [_board(_whole("board", row["id"])) for row in _listed("boards")]
    posts, unread = [], []
    for row in _listed("boardposts"):
        try:
            posts.append(_post(read_post(row["id"])))
        except Exception as exc:  # noqa: BLE001 - one post must not hide the rest
            unread.append({"id": row.get("id") or "", "title": row.get("title") or "",
                           "reason": str(exc)[:300]})
    return {**arranged(boards, posts), "unread": unread}


def arranged(boards: list[dict], posts: list[dict]) -> dict:
    """Put each post under its board and thread. Pure, so a check can run it.

    A post with no text, no poster and no place is left out and only counted,
    by id, in `empty`. Such posts are made by a create that names nothing
    World Anvil can place (docs/DESIGN.md has four), show nowhere on the site,
    and cannot be reached there to delete.
    """
    empty = [p["id"] for p in posts
             if not p["contents"].strip() and not p["byType"]
             and not p["board"] and not p["parent"]]
    posts = [p for p in posts if p["id"] not in set(empty)]
    by_id = {p["id"]: p for p in posts}

    def root(post: dict) -> dict | None:
        seen = set()
        while post["parent"] and post["id"] not in seen:
            seen.add(post["id"])
            above = by_id.get(post["parent"])
            if above is None:
                return None
            post = above
        return post if post["board"] else None

    threads: dict[str, dict] = {}
    unplaced = []
    for post in sorted(posts, key=lambda p: p["when"]):
        if post["board"] and not post["parent"]:
            threads[post["id"]] = {**post, "replies": []}
    for post in sorted(posts, key=lambda p: p["when"]):
        if post["id"] in threads:
            continue
        top = root(post) if post["placed"] else None
        if top and top["id"] in threads:
            threads[top["id"]]["replies"].append(post)
        else:
            unplaced.append(post)

    out = []
    for board in boards:
        mine = [t for t in threads.values() if t["board"] == board["id"]]
        # Pinned first, then the thread with the latest post. Two stable sorts.
        mine.sort(key=lambda t: max([t["when"]] + [r["when"] for r in t["replies"]]),
                  reverse=True)
        mine.sort(key=lambda t: not t["pinned"])
        out.append({**board, "threads": mine})
    known = {b["id"] for b in boards}
    for thread in threads.values():
        if thread["board"] not in known:
            unplaced.append(thread)
    return {"boards": out, "unplaced": unplaced, "empty": empty}


# ---------------------------------------------------------------- posting

def _sent(r: requests.Response) -> dict:
    if r.status_code == 422:
        raise BoardError(f"World Anvil rejected the post (422): {r.text[:400]}")
    r.raise_for_status()
    body = r.json()
    if body.get("success") is False:
        raise BoardError(f"World Anvil refused the post: {body}")
    return body


# Why a post cannot yet be made as a character. `actorType: person` is kept,
# but `actorId` is not read as the article: the post comes back with no name.
# docs/DESIGN.md records the trials.
AS_PERSON_UNKNOWN = ("Posting as a character is not known to work yet: World Anvil keeps the "
                     "post but not who it was made as. Nothing was sent.")


def _payload(contents: str, ooc: str, as_person: dict | None, post_type: str) -> dict:
    """The fields every new post carries. `as_person` is {"id", "title"} or None.

    The create takes plain ids: `worldId`, then `boardId` or `parentId`. The
    `world`, `board` and `parent` objects a post reads back with are refused.
    """
    import wa_bbcode  # tools/, put on the path by wa.categories

    if not contents.strip():
        raise ValueError("a post needs some text")
    if as_person:
        raise BoardError(AS_PERSON_UNKNOWN)
    payload: dict = {"contents": wa_bbcode.md_to_bb(contents.strip()),
                     "worldId": wa_categories.WORLD, "postType": post_type,
                     "actorType": USER}
    if ooc.strip():
        payload["ooc"] = wa_bbcode.md_to_bb(ooc.strip())
    return payload


def _landed(post_id: str, payload: dict, as_person: dict | None) -> dict:
    """Read the post back and name anything that did not land. -> {post, note}.

    Where the post was placed cannot be read for a character's post, so that
    alone goes unconfirmed, and the note says so.
    """
    after = read_post(post_id)
    missed = []
    def same(held, sent: str) -> bool:  # noqa: ANN001
        return (held or "").replace("\r\n", "\n").strip() == sent.replace("\r\n", "\n").strip()

    for key in ("contents", "ooc", "title"):
        if key in payload and not same(after.get(key), payload[key]):
            missed.append(key)
    if as_person:
        if after.get("actorType") != PERSON:
            missed.append("posted as")
        elif (after.get("actorDisplayName") or "") != as_person["title"]:
            missed.append(f"posted as {as_person['title']} "
                          f"(shows {after.get('actorDisplayName') or 'nobody'})")
    elif after.get("actorType") not in (USER, None):
        missed.append("posted as")
    note = ""
    if after.get("placed"):
        for key in ("board", "parent"):
            if f"{key}Id" in payload and _ref(after.get(key)) != payload[f"{key}Id"]:
                missed.append(key)
    else:
        note = ("World Anvil will not say which thread a character's post is in, "
                "so where it landed is not confirmed.")
    if missed:
        raise BoardError("World Anvil kept the post but not as sent: " + ", ".join(missed)
                         + f". Look at it on the site; the post's id is {post_id}.")
    return {"post": _post(after), "note": note}


def _put(payload: dict) -> str:
    _, post, base = wa_categories._wire()
    made = _sent(requests.put(f"{base}/boardpost", json=payload, headers=post, timeout=30))
    if not made.get("id"):
        raise BoardError(f"World Anvil answered without the new post's id: {made}")
    return made["id"]


def start_thread(board_id: str, title: str, contents: str, ooc: str = "",
                 as_person: dict | None = None) -> dict:
    """Start a thread on a board, read it back, and return it."""
    if not title.strip():
        raise ValueError("a thread needs a title")
    payload = _payload(contents, ooc, as_person, "thread")
    payload["title"] = title.strip()
    payload["boardId"] = board_id
    return _landed(_put(payload), payload, as_person)


def reply(parent_id: str, contents: str, ooc: str = "",
          as_person: dict | None = None) -> dict:
    """Reply to a post, read the reply back, and return it."""
    payload = _payload(contents, ooc, as_person, "reply")
    payload["parentId"] = parent_id
    return _landed(_put(payload), payload, as_person)
