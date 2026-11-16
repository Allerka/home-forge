"""The HTTP layer, answering for every entity rather than for a sample.

`api/` is meant to hold no logic of its own, so what is checked here is that
every handler answers and that a failure arrives as words somebody can act on
rather than as a stack trace.
"""

from __future__ import annotations

import io
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check, put_back, stand_in  # noqa: E402

# The articles these checks name, or others of the same kind once the
# author has renamed or removed one. See `stand_in`.
RIVERMOUTH = stand_in("rivermouth", "settlement")



def the_log_says_when() -> None:
    """Each line uvicorn logs starts with the time on the server's own clock.

    Without one, the only time in `docker logs -t` is Docker's, which is UTC,
    and a delete made at 13:20 local time was reported as 17:20.
    """
    print("\nthe server's log")
    import logging
    import re
    from api import main

    stamped = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4} INFO: ")
    lines = {}
    for name, args in (("uvicorn", None),
                       ("uvicorn.access", ("127.0.0.1:1", "GET", "/api/health", "1.1", 200))):
        handler = logging.StreamHandler()
        logger = logging.getLogger(name)
        logger.addHandler(handler)
        try:
            main.stamp_logs()
            record = logging.LogRecord(name, logging.INFO, __file__, 0,
                                       "Started" if args is None else '%s - "%s %s HTTP/%s" %d',
                                       args, None)
            lines[name] = handler.formatter.format(record) if handler.formatter else ""
        finally:
            logger.removeHandler(handler)
    check("a server line and a request line both start with the date, time and offset",
          all(stamped.match(line) for line in lines.values()), str(lines))
    check("and the request line still says what was asked for",
          '"GET /api/health HTTP/1.1" 200' in lines["uvicorn.access"], lines["uvicorn.access"])


def the_http_surface_answers() -> None:
    """Every read-only endpoint, called directly rather than over HTTP.

    The handlers are plain functions, so this exercises their logic and their
    error mapping without a server or a network.
    """
    print("\nHTTP handlers")
    from fastapi import HTTPException
    from api import main

    check("health reports the registry",
          main.health()["templates"] == len(wa_templates.registry()))

    # The backend does not reload itself, and a process running code older than
    # the files on disk was behind three separate bugs. It says so now.
    import time as clock
    check("a backend running the current code says so",
          main.health()["stale"] is False)
    probe = HERE / "wa" / "properties.py"
    before = probe.read_bytes()
    try:
        probe.write_bytes(before + b"\n# selftest\n")
        clock.sleep(2.1)  # the stamp is worked out at most every two seconds
        check("and says so when a module has changed under it",
              main.health()["stale"] is True)
    finally:
        put_back(probe, before)
    clock.sleep(2.1)
    check("and stops saying it once the file is back",
          main.health()["stale"] is False)

    listing = main.list_entities()
    check("listing returns entities, folders and templates",
          listing["entities"] and listing["folders"] and listing["templates"])

    slug = listing["entities"][0]["slug"]
    detail = main.get_entity(slug)
    check("an entity comes back with fields and frontmatter",
          "fields" in detail and "frontmatter" in detail)

    for name, call in (
        ("an unknown entity is a 404", lambda: main.get_entity("no-such-entity")),
        ("an unknown entity cannot be renamed",
         lambda: main.rename_entity("no-such-entity", main.RenameRequest(title="x"))),
    ):
        try:
            call()
            check(name, False, "no error raised")
        except HTTPException as exc:
            check(name, exc.status_code == 404, str(exc.status_code))

    # Work git has no copy of. A push commits the entity it sent, so an edit
    # changing nothing publishable — a row reordered, a status changed — is
    # never committed by the app and would otherwise pile up unseen.
    # On an article with no work of the author's waiting, whichever that is.
    # Elias I was named, and anybody editing him when the suite ran would have
    # failed it: on the server, a deploy.
    busy = entities.uncommitted()
    clean = next((e.slug for e in entities.listing() if e.slug not in busy), None)
    if clean is None:
        check("an article with nothing uncommitted is found", False,
              "every article holds uncommitted work")
    else:
        probe = entities.find(clean)
        before = probe.read_bytes()
        check("a clean article reports nothing uncommitted",
              clean not in entities.uncommitted(), clean)
        try:
            probe.write_bytes(before + b"\n")
            check("a file git has not seen is reported against its entity",
                  clean in entities.uncommitted(), clean)
        finally:
            put_back(probe, before)
        check("and it stops being reported once the file is back",
              clean not in entities.uncommitted(), clean)

    # What a bulk check is about to read, worked out locally so the page can
    # count the articles off as they arrive rather than waiting in silence.
    from api import publish as publish_module
    every = publish_module.candidates(only_changed=False)
    tracked = [e for e in entities.listing() if e.wa_id]
    check("a check says up front how many articles it will read",
          every["slugs"] and len(every["slugs"]) == len(tracked) == every["tracked"],
          f"{len(every['slugs'])} of {len(tracked)}")
    check("and names each one, so progress can say which is in hand",
          set(every["titles"]) == set(every["slugs"]))

    # An entity with no article yet has nothing for a push to send, and used to
    # be left out of this page entirely — a new article could sit unpublished
    # while the page that publishes everything said nothing about it.
    here_only = {e.slug for e in entities.listing() if not e.wa_id}
    check("entities with no article are reported rather than skipped",
          {u["slug"] for u in every["uncreated"]} == here_only,
          ", ".join(sorted(here_only)))
    check("and they are kept apart from what a push would send",
          not (here_only & set(every["slugs"])))
    from api import main as http_layer
    check("creating them is a job of its own",
          "create" in http_layer._JOB_WORK
          and ("/api/publish/job", "POST") in
          {(r.path, verb) for r in http_layer.app.routes
           for verb in getattr(r, "methods", ())})
    drifted = publish_module.candidates(only_changed=True)
    # Tracked and drifted. An entity nobody has created on World Anvil yet
    # reads as drifted, having no manifest row, and there is nothing to check
    # it against.
    on_the_site = {e.slug for e in entities.listing() if e.wa_id}
    # And what git has not recorded: a change already on World Anvil leaves
    # the hash matching and the file uncommitted, and was never offered again.
    check("the default scope is what differs from the manifest or from git",
          set(drifted["slugs"])
          == ({s for s, moved in entities.dirty().items() if moved}
              | entities.uncommitted()) & on_the_site,
          ", ".join(sorted(drifted["slugs"])[:4]))

    # Opening an article is one reading of it. The icon panel and the category
    # panel each used to fetch the same article for themselves, and the images
    # column a third — two requests per open, four in development, where
    # effects run twice.
    #
    # The stand-in answers instead of World Anvil. Counting the reads was the
    # whole point and a fabricated article counts the same, where calling
    # through made this local suite depend on a network and a credential —
    # which it did, silently, until a connection reset failed the run.
    from wa import push as wa_push
    asked = {"n": 0}
    was_fetch = wa_push.fetch
    fake = {"id": "x", "title": "Rivermouth", "icon": "", "category": None,
            "updateDate": {"date": "2026-01-01 00:00:00"}}
    try:
        wa_push.fetch = lambda wa_id: (asked.__setitem__("n", asked["n"] + 1),
                                       fake)[1]
        view = publish_module.live_view(RIVERMOUTH)
    finally:
        wa_push.fetch = was_fetch
    check("opening an article reads it once", asked["n"] == 1, f"{asked['n']} reads")
    check("and that one reading answers all three panels",
          {"icon", "category", "images"} <= set(view)
          and view["icon"]["tracked"] and "local" in view["category"],
          ", ".join(sorted(view)))
    from api import main as http
    routes = {(r.path, verb) for r in http.app.routes
              for verb in getattr(r, "methods", ())}
    check("the routes it replaced are gone",
          not {("/api/entities/{slug}/icon", "GET"),
               ("/api/entities/{slug}/category", "GET"),
               ("/api/entities/{slug}/images", "GET")} & routes
          and ("/api/entities/{slug}/live", "GET") in routes)
    check("and sending an icon or a category still has its own route",
          {("/api/entities/{slug}/icon", "POST"),
           ("/api/entities/{slug}/category", "POST")} <= routes)

    check("categories come with the values the other fields take",
          {"categories", "eras", "statuses"} <= set(main.list_categories()))
    check("folders come back", "folders" in main.list_folders())
    check("search answers", "results" in main.search_corpus("Norland"))

    tasks = main.writing_tasks()
    check("the to-do page counts every entity",
          tasks["counts"]["entities"] == len(entities.listing()))
    total = sum(len(tasks[k]) for k in ("empty", "thin", "uncompiled"))
    check("every entity falls into exactly one size bucket",
          total == len(entities.listing()) - _entities_with_no_bucket(tasks),
          f"{total} bucketed of {len(entities.listing())}")

    for book in ("ce", "ad"):
        chron = main.chronology_survey(book)
        check(f"the {book} chronology answers with its entries",
              chron["counts"]["entries"] == len(chron["entries"]))
        try:
            main.chronology_edit(book, "not-a-date", main.ChronologyEdit(title="x"))
            check(f"an unknown {book} chronology date is a 404", False, "no error raised")
        except HTTPException as exc:
            check(f"an unknown {book} chronology date is a 404", exc.status_code == 404)
    try:
        main.chronology_survey("bc")
        check("a chronology that does not exist is a 404", False, "no error raised")
    except HTTPException as exc:
        check("a chronology that does not exist is a 404", exc.status_code == 404)


def the_http_surface_answers_for_everything() -> None:
    """Every local read, asked about every entity rather than about one.

    The handlers that reach World Anvil are left out: this is about the ones
    that answer from files, which is most of them, and about none of them
    raising on an article somebody wrote differently.
    """
    print("\nthe local HTTP surface, across the corpus")
    import json
    from api import main

    slugs = [e.slug for e in entities.listing()]
    broke = []
    for slug in slugs:
        try:
            json.dumps(main.get_entity(slug))   # it has to survive the wire too
        except Exception as exc:                # noqa: BLE001 - that is the check
            broke.append(f"detail({slug}): {type(exc).__name__}: {exc}"[:90])
    check(f"every entity answers the editor, {len(slugs)} of them",
          not broke, "; ".join(broke[:3]))

    # Asking what deleting one would cost runs git against its folder, so this
    # one is sampled across the corpus rather than asked of all 148.
    sampled, broke = slugs[::12], []
    for slug in sampled:
        try:
            json.dumps(main.removal_risk(slug))
        except Exception as exc:  # noqa: BLE001
            broke.append(f"removal({slug}): {type(exc).__name__}: {exc}"[:90])
    check(f"and what deleting one would cost, {len(sampled)} sampled",
          not broke, "; ".join(broke[:3]))

    # The pages that read the whole corpus at once.
    for name, call in (("the article list", main.list_entities),
                       ("the to-do page", main.writing_tasks),
                       ("the Common Era chronology", lambda: main.chronology_survey("ce")),
                       ("the AD chronology", lambda: main.chronology_survey("ad")),
                       ("the categories", main.list_categories),
                       ("the folders", main.list_folders)):
        try:
            json.dumps(call())
            check(f"{name} answers and survives the wire", True)
        except Exception as exc:  # noqa: BLE001
            check(f"{name} answers and survives the wire", False,
                  f"{type(exc).__name__}: {exc}"[:80])


def a_failed_call_is_said_in_words() -> None:
    """What World Anvil not answering looks like to whoever is reading."""
    print("\nwhen World Anvil does not answer")
    import requests
    from api import publish

    offline = publish._failure(requests.exceptions.ConnectionError("pool stuff"),
                               "reading the article")
    check("an unreachable site says so plainly",
          "could not be reached" in str(offline) and "pool" not in str(offline),
          str(offline))
    check("and is marked as the kind a loop should stop on",
          offline.kind == "offline")

    slow = publish._failure(requests.exceptions.Timeout("timed out"), "sending")
    check("a timeout is told apart from a refusal",
          "did not answer in time" in str(slow) and slow.kind == "offline")

    # A read is asked again when the site is slow or busy, and only a read.
    from wa import reading
    calls: list[str] = []

    def answering(*codes):  # noqa: ANN001, ANN202
        queue = list(codes)

        def get(url, **kwargs):  # noqa: ANN001, ANN202, ARG001
            calls.append(url)
            code = queue.pop(0)
            if code == 0:
                raise requests.exceptions.Timeout("slow")
            made = requests.Response()
            made.status_code = code
            return made
        return get

    was_get, was_pauses = requests.get, reading.PAUSES
    try:
        reading.PAUSES = (0, 0)
        requests.get = answering(0, 200)
        check("a read that timed out is asked again",
              reading.get("x").status_code == 200 and len(calls) == 2, str(calls))
        calls.clear()
        requests.get = answering(503, 502, 200)
        check("so is one the site answered as busy",
              reading.get("x").status_code == 200 and len(calls) == 3, str(calls))
        calls.clear()
        requests.get = answering(404, 200)
        check("an answer that means something is not asked again",
              reading.get("x").status_code == 404 and len(calls) == 1, str(calls))
        calls.clear()
        requests.get = answering(0, 0, 0, 200)
        try:
            reading.get("x")
            gave_up = False
        except requests.exceptions.Timeout:
            gave_up = True
        check("and a read that never answers gives up after three tries",
              gave_up and len(calls) == 3, str(calls))
    finally:
        requests.get, reading.PAUSES = was_get, was_pauses

    # A 429 is waited out for every request, a write as much as a read, since
    # World Anvil turned it away before acting on it.
    from wa import env as wa_env
    sent: list[str] = []

    def site(*codes, after=None):  # noqa: ANN001, ANN202
        queue = list(codes)

        def send(adapter, request, *args, **kwargs):  # noqa: ANN001, ANN202, ARG001
            sent.append(request.method)
            made = requests.Response()
            made.status_code = queue.pop(0)
            made.raw = io.BytesIO(b"")  # a real answer always carries a body to close
            if after is not None and made.status_code == 429:
                made.headers["Retry-After"] = after
            return made
        return wa_env._waiting(send)

    write = requests.Request("PATCH", "https://example.invalid/article?id=x").prepare()
    was_busy = wa_env.BUSY_PAUSES
    slept: list[float] = []
    was_sleep = wa_env._sleep
    wa_env.log.disabled = True  # the warnings it writes are the app's, not the check's
    try:
        wa_env.BUSY_PAUSES = (0, 0, 0)
        wa_env._sleep = slept.append
        check("a write turned away as busy is sent again",
              site(429, 200)(None, write).status_code == 200 and sent == ["PATCH", "PATCH"],
              str(sent))
        sent.clear()
        check("and gives up with the 429 after four tries",
              site(429, 429, 429, 429, 200)(None, write).status_code == 429
              and len(sent) == 4, str(sent))
        sent.clear()
        check("a write that failed any other way is not sent again",
              site(500, 200)(None, write).status_code == 500 and len(sent) == 1, str(sent))
        sent.clear()
        slept.clear()
        site(429, 200, after="5")(None, write)
        check("the site's own Retry-After sets the wait", slept == [5.0], str(slept))
        slept.clear()
        site(429, 200, after="900")(None, write)
        check("but never longer than a minute", slept == [wa_env.BUSY_LONGEST], str(slept))
    finally:
        wa_env.BUSY_PAUSES, wa_env._sleep = was_busy, was_sleep
        wa_env.log.disabled = False

    answer = requests.Response()
    answer.status_code = 401
    refused = publish._failure(
        requests.exceptions.HTTPError(response=answer), "reading the article")
    check("a refused credential names the likely cause",
          "credentials" in str(refused) and refused.kind == "refused", str(refused))

    # The loop over the corpus stops once several in a row go unanswered,
    # rather than waiting out a timeout for every article in the world.
    # The categories are stood in for. A full check reads them from their own
    # address, which the broken one above does not reach, and this check once
    # read the live categories and refiled 119 files through it.
    from wa import push as wa_push
    # Who can see each article is stood in for on the same grounds.
    # The world listing has a connection of its own. Reached, it let most
    # articles answer from their saved copies, and the run of failures this
    # is about never came.
    was = (wa_push.BASE, reading.PAUSES, publish.sync_categories,
           publish.sync_states, publish._world_article_stubs, publish.pending_histories)

    def no_listing() -> list[dict]:
        raise publish.PublishError("the world listing could not be reached")

    try:
        publish._world_article_stubs = no_listing
        publish.pending_histories = lambda watch=None: {  # noqa: ARG005
            "entries": [], "untitled": 0, "unreadable": []}
        wa_push.BASE = "https://not-a-real-host.invalid/api"
        reading.PAUSES = (0, 0)
        publish.sync_categories = lambda commit=True: {  # noqa: ARG005
            "renamed": [], "rewritten": [], "commit": None}
        publish.sync_states = lambda commit=True, stubs=None: {  # noqa: ARG005
            "updated": [], "commit": None}
        plan = publish.plan_all(only_changed=False)
    finally:
        (wa_push.BASE, reading.PAUSES, publish.sync_categories,
         publish.sync_states, publish._world_article_stubs,
         publish.pending_histories) = was
    stops_at = publish.UNANSWERED_IN_A_ROW
    check("a bulk check stops when nothing is answering",
          plan["considered"] == stops_at and len(plan["unreadable"]) == stops_at,
          f"{plan['considered']} considered")
    check("and says why, in the same words",
          "could not be reached" in plan["unreadable"][0]["reason"])


def _entities_with_no_bucket(tasks: dict) -> int:
    """Written entities, which the page does not list."""
    placed = {e["slug"] for k in ("empty", "thin", "uncompiled")
              for e in tasks[k]}
    return len([e for e in entities.listing() if e.slug not in placed])
