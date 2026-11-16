"""The world's discussion boards: how posts are placed, and what posting sends."""

from __future__ import annotations

from .report import check


def _post(**over) -> dict:  # noqa: ANN003
    base = {"id": "", "title": "", "contents": "", "ooc": "", "dice": None,
            "instructions": "", "by": "Allerka", "byType": "user", "image": "",
            "when": "", "board": "", "parent": "", "placed": True,
            "pinned": False, "locked": False}
    return {**base, **over}


def posts_are_placed_in_their_threads() -> None:
    """A thread names its board, a reply its parent; a character's post neither."""
    print("\nthe world's boards")
    from wa import boards

    board = {"id": "b1", "title": "General", "description": "", "type": "thread",
             "parent": "", "state": "public"}
    posts = [
        _post(id="t1", title="Old", board="b1", when="2026-11-01 10:00:00"),
        _post(id="t2", title="Pinned", board="b1", when="2026-10-01 10:00:00", pinned=True),
        _post(id="t3", title="Busy", board="b1", when="2026-10-15 10:00:00"),
        _post(id="r1", parent="t1", when="2026-11-02 10:00:00"),
        _post(id="r2", parent="r1", when="2026-11-03 10:00:00"),
        _post(id="r3", parent="t3", when="2026-11-20 10:00:00"),
        _post(id="c1", byType="person", placed=False, when="2026-11-04 10:00:00"),
        _post(id="lost", parent="nowhere", when="2026-11-05 10:00:00"),
    ]
    out = boards.arranged([board], posts)
    threads = out["boards"][0]["threads"]
    check("a pinned thread comes first, then the one with the latest post",
          [t["id"] for t in threads] == ["t2", "t3", "t1"], str([t["id"] for t in threads]))
    old = next(t for t in threads if t["id"] == "t1")
    check("a reply, and a reply to it, sit under the thread in order",
          [r["id"] for r in old["replies"]] == ["r1", "r2"], str(old["replies"]))
    check("a character's post, and a reply to a post nobody has, are listed apart",
          sorted(p["id"] for p in out["unplaced"]) == ["c1", "lost"], str(out["unplaced"]))


def a_characters_post_is_read_as_far_as_it_can_be() -> None:
    """World Anvil answers 422 for a character's post read whole; it is read in part."""
    import requests

    from wa import boards

    asked: list[int] = []

    def answer(code: int, body: dict) -> requests.Response:
        made = requests.Response()
        made.status_code = code
        made._content = __import__("json").dumps(body).encode()
        return made

    def read(_kind, _ident, granularity):  # noqa: ANN001, ANN202
        asked.append(granularity)
        if granularity == 2:
            return answer(422, {"success": False,
                                "error": {"summary": "0 - Entity does not exist"}})
        return answer(200, {"id": "c1", "contents": "[b]Bold[/b]", "actorType": "person",
                            "actorDisplayName": "Bethany Fennick"})

    was = boards._read
    try:
        boards._read = read
        got = boards.read_post("c1")
        check("a character's post falls back to a partial reading",
              asked == [2, 1] and got["placed"] is False, f"{asked} {got.get('placed')}")
        check("and its text is markdown on the page",
              boards._post(got)["contents"] == "**Bold**", boards._post(got)["contents"])

        boards._read = lambda *_a: answer(422, {"success": False,
                                                "error": {"summary": "bad id"}})
        try:
            boards.read_post("x")
            check("any other 422 is not taken for the character bug", False)
        except requests.HTTPError:
            check("any other 422 is not taken for the character bug", True)
    finally:
        boards._read = was


def a_post_is_sent_and_read_back() -> None:
    """What a thread and a reply send, and what is believed of the answer.

    The site is stood in for: a post is put, then read back before it is called
    sent, since a write the site ignored answers like one it kept.
    """
    from wa import boards

    sent: list[dict] = []
    held: dict[str, dict] = {}
    keeps = [True]
    placed = [True]

    def put(payload):  # noqa: ANN001, ANN202
        sent.append(dict(payload))
        ident = f"p{len(sent)}"
        post = {"id": ident, "placed": placed[0]}
        if keeps[0]:
            post.update(payload)
            if "actor" in payload:
                post["actorDisplayName"] = "Bethany Fennick"
            else:
                post["actorType"] = "user"
        held[ident] = post
        return ident

    was = boards._put, boards.read_post
    world = {"id": boards.wa_categories.WORLD}
    try:
        boards._put = put
        boards.read_post = lambda ident: dict(held[ident])

        made = boards.start_thread("b1", " Greetings ", "Some **bold** words.", "aside")
        check("a thread names its board and title, its text sent as BBCode",
              sent[-1] == {"contents": "Some [b]bold[/b] words.", "ooc": "aside",
                           "world": world, "title": "Greetings", "board": {"id": "b1"}},
              str(sent[-1]))
        check("and nothing is left unconfirmed", made["note"] == "", made["note"])

        boards.reply("t1", "Agreed.")
        check("a reply names its parent, and sends no title, board or empty aside",
              sent[-1] == {"contents": "Agreed.", "world": world, "parent": {"id": "t1"}},
              str(sent[-1]))

        placed[0] = False
        made = boards.reply("t1", "In character.", as_person={"id": "c1",
                                                               "title": "Bethany Fennick"})
        check("a reply as a character names the article and its kind",
              sent[-1]["actor"] == {"id": "c1"} and sent[-1]["actorType"] == "person",
              str(sent[-1]))
        check("and says its place could not be confirmed",
              "not confirmed" in made["note"], made["note"])
        placed[0] = True

        count = len(sent)
        for why, call in (("empty text", lambda: boards.reply("t1", "  ")),
                          ("a thread with no title", lambda: boards.start_thread("b1", " ", "x"))):
            try:
                call()
                check(f"refuses {why}", False)
            except ValueError:
                check(f"refuses {why}, sending nothing", len(sent) == count)

        keeps[0] = False
        try:
            boards.reply("t1", "Lost.")
            check("a post the site did not keep is said", False)
        except boards.BoardError as exc:
            check("a post the site did not keep is said", "contents" in str(exc), str(exc))
    finally:
        boards._put, boards.read_post = was
