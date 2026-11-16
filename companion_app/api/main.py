"""HTTP layer for the Home Forge.

Holds no authentication of its own, because it is a single-user tool reading
and writing files this user already owns. On a desktop it binds to 127.0.0.1;
on the home server it sits behind a proxy reachable only over the owner's
Tailscale network (docs/DEPLOYMENT.md).

Run:
    companion_app/.venv/Scripts/python.exe -m uvicorn api.main:app --reload
"""

from __future__ import annotations

import hashlib
import pathlib
import sys
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
for path in (str(APP), str(APP.parent / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import (changes, chronology, entities, jobs,  # noqa: E402
                 publish, records, sync, todo)
from wa import env as wa_env  # noqa: E402
from wa import templates as wa_templates  # noqa: E402

app = FastAPI(title="Home Forge", version="0.1")

# uvicorn's log lines carry no time, so the only one in `docker logs -t` is
# Docker's own, which is always UTC: a delete at 13:20 on the server's clock
# read as 17:20. Each line now starts with the time on this machine's clock,
# which on the server is America/New_York.
LOG_TIME = "%Y-%m-%d %H:%M:%S %z"
LOG_FORMATS = {
    "uvicorn": "%(asctime)s %(levelprefix)s %(message)s",
    "uvicorn.access":
        '%(asctime)s %(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
}


def stamp_logs() -> None:
    """Put the local time at the front of uvicorn's log lines.

    uvicorn has set up its handlers before it imports this module, so they
    are given new formatters here, of the same kinds it chose. A process with
    no uvicorn handlers, such as the selftest, is left as it is.
    """
    import logging
    from uvicorn.logging import AccessFormatter, DefaultFormatter

    for name, fmt in LOG_FORMATS.items():
        kind = AccessFormatter if name == "uvicorn.access" else DefaultFormatter
        for handler in logging.getLogger(name).handlers:
            handler.setFormatter(kind(fmt, datefmt=LOG_TIME, use_colors=None))


stamp_logs()

# A deploy can change a field's label while a file still carries the old one,
# which the app would then read as a field the file does not have.
_healed = entities.heal_label_case()
if _healed:
    records.touch("Match headings to their fields' labels", *_healed)

# Held from the first moment rather than from the first credentials() call,
# so the guarantee does not rest on which module happens to load them.
if wa_env.offline():
    wa_env.refuse_requests()
else:
    wa_env.wait_when_busy()


@app.exception_handler(wa_env.Offline)
def offline_mode(_request: Request, exc: wa_env.Offline) -> JSONResponse:
    """A call to World Anvil, refused in offline mode, as a 409 with the reason.

    Most routes turn a failed call into a PublishError themselves; this
    answers for the ones that do not, such as creating a category.
    """
    return JSONResponse(status_code=409, content={"detail": str(exc)})

# The Vite dev server runs on another port; in a packaged build the frontend is
# served from this app and the allowance is unused.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def commit_records(request: Request, call_next):  # noqa: ANN001, ANN201
    """After a request that saves something, have it committed.

    Only writes count, so a commit follows a press of Save or its like and
    never the reading of a page. A read can write too: opening an article
    caches its pictures' addresses. That waits for the next save and goes in
    its commit. `api/records.py` says what is committed and what is left for
    publishing to commit.
    """
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        records.nudge(f"{request.method} {path}")
    return response


class SaveRequest(BaseModel):
    fields: dict[str, str]


class PreviewRequest(BaseModel):
    label: str
    value: str


# The last (timestamps, content hash) pair worked out, so the usual answer is
# a walk of stats rather than a read of every file — and not even that more
# than once every couple of seconds, since stat on a OneDrive folder costs
# more than the reading does.
_stamped: tuple[str, str] | None = None
_stamped_at = 0.0


def _code_stamp() -> str:
    """A fingerprint of the Python this tool is made of, as it sits on disk.

    Of the contents, not the timestamps: editing a file and putting it back is
    not a stale backend, and saying it was would teach a person to ignore this.
    Twenty-two files and a few hundred kilobytes, read on each health check.
    """
    global _stamped, _stamped_at
    now = time.monotonic()
    if _stamped is not None and now - _stamped_at < 2.0:
        return _stamped[1]

    files = [path for folder in (APP, APP.parent / "tools")
             for path in sorted(folder.rglob("*.py"))
             if ".venv" not in path.parts and "__pycache__" not in path.parts]

    marks = []
    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        marks.append(f"{path}:{stat.st_mtime_ns}:{stat.st_size}")
    quick = "|".join(marks)

    _stamped_at = now
    if _stamped is not None and _stamped[0] == quick:
        return _stamped[1]

    digest = hashlib.sha256()
    for path in files:
        try:
            digest.update(path.read_bytes())
        except OSError:
            continue
    _stamped = (quick, digest.hexdigest()[:16])
    return _stamped[1]


# Taken once, as this process started. The backend does not reload itself, so
# this is the code it is actually running, whatever the files say later.
LOADED = _code_stamp()


@app.get("/api/health")
def health() -> dict:
    """Whether the backend is up, and whether it is running the current code.

    A stale process is how three separate bugs reached the author: a module
    edited, the server not restarted, everything looking right because the
    selftest imports the files fresh and the editor is talking to memory. The
    page asks this and says so rather than leaving it to be discovered through
    a 500 or a feature that does nothing.
    """
    job = jobs.current()
    pictures = publish.image_progress()
    # Long work runs here rather than in a page, so it goes on after its page
    # is left. Said here, which every screen already asks, so any of them can
    # show that it is still going and how far it has got.
    working = []
    if job["running"]:
        working.append({"what": "publish", "kind": job["kind"],
                        "done": job["done"], "total": job["total"],
                        "now": job["now"], "stopping": job["stopping"]})
    if pictures.get("running"):
        working.append({"what": "pictures", "kind": pictures.get("phase") or "",
                        "done": pictures.get("done", 0),
                        "total": pictures.get("total", 0), "now": "",
                        "stopping": bool(pictures.get("cancel"))})
    return {
        "ok": True,
        "templates": len(wa_templates.registry()),
        "stale": _code_stamp() != LOADED,
        # A desktop copy started by start.bat, which edits files and never
        # reaches World Anvil. The page says so for as long as it lasts.
        "offline": wa_env.offline(),
        "working": working,
        # So a page can tell that a job it did not watch has ended.
        "lastJob": {"id": job["id"], "kind": job["kind"],
                    "finishedAt": job["finishedAt"]},
    }


@app.get("/api/entities")
def list_entities() -> dict:
    rows = entities.listing()
    changed = entities.dirty()
    # Two different kinds of unfinished: differing from the last push, and not
    # in the history at all. On the server the second lasts only until
    # api/records.py sweeps it; on a desktop it lasts until Commit changes.
    unrecorded = entities.uncommitted()
    return {
        "entities": [
            {**vars(e), "dirty": changed.get(e.slug, False),
             "uncommitted": e.slug in unrecorded}
            for e in rows
        ],
        "folders": sorted({e.folder for e in rows}),
        "templates": sorted({e.template for e in rows}),
    }


@app.get("/api/entities/{slug}")
def get_entity(slug: str) -> dict:
    try:
        return entities.detail(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")


@app.put("/api/entities/{slug}")
def save_entity(slug: str, body: SaveRequest) -> dict:
    try:
        return entities.rewrite(slug, body.fields)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class FindLinksRequest(BaseModel):
    # The editor's text, saved or not, by field label in the order it reads.
    fields: dict[str, str]
    # Every capitalised mention, where the house rule links only the first.
    every: bool = False


@app.post("/api/entities/{slug}/links")
def find_links(slug: str, body: FindLinksRequest) -> dict:
    """Every link the article's text could take, proposed and not applied."""
    from wa import autolink
    from wa import titles
    try:
        own = entities.detail(slug)["entity"]["wa_id"] or ""
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    # Titles changed on the site reach the search from the world's own list,
    # not from the article cache, which only moves on a push or a pull.
    titles.refresh()
    return {"proposals": autolink.propose(body.fields, body.every, own)}


@app.get("/api/links/targets")
def link_targets() -> dict:
    """Every article a link typed by hand can go to, with its other names.

    Read from the titles held, without asking the site: the box asks once a
    page, and the link search beside it is what keeps the titles current.
    """
    from wa import autolink
    return {"targets": autolink.targets()}


class ApplyLinksRequest(BaseModel):
    fields: dict[str, str]
    accepted: list[dict]


@app.post("/api/entities/{slug}/links/apply")
def apply_links(slug: str, body: ApplyLinksRequest) -> dict:
    """The text with the accepted links in it. Writes nothing: the editor
    takes it as unsaved work, and its own Save writes it."""
    from wa import autolink
    try:
        return {"fields": autolink.apply(body.fields, body.accepted)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/entities/{slug}/preview")
def preview_field(slug: str, body: PreviewRequest) -> dict:
    return {"bbcode": entities.preview(slug, body.label, body.value)}


class NewEntityRequest(BaseModel):
    title: str
    template: str
    folder: str
    era: str = "post-fall"
    category: str = ""
    # How it goes onto World Anvil when it is created there.
    state: str = "private"
    draft: bool = True


@app.post("/api/entities")
def create_entity(body: NewEntityRequest) -> dict:
    """Write a new canon.md. Local only; publishing it is a separate step."""
    try:
        return entities.create_entity(body.title, body.template, body.folder,
                                      body.era, body.category, body.state, body.draft)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


class FrontmatterRequest(BaseModel):
    values: dict[str, str]


@app.put("/api/entities/{slug}/frontmatter")
def save_frontmatter(slug: str, body: FrontmatterRequest) -> dict:
    """Change the frontmatter keys a person owns. Local only."""
    try:
        return entities.set_frontmatter(slug, body.values)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/todo")
def writing_tasks() -> dict:
    """What is left to write, derived from the corpus. Local only."""
    return todo.survey()


class NoteRequest(BaseModel):
    heading: str
    text: str = ""


@app.post("/api/todo/notes")
def add_todo_note(body: NoteRequest) -> dict:
    """Add an entry to the working notes. Local only."""
    try:
        return {"notes": todo.add_note(body.heading, body.text)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.delete("/api/todo/notes")
def remove_todo_note(heading: str) -> dict:
    """Take a finished entry out of the working notes. Local only."""
    try:
        return {"notes": todo.remove_note(heading)}
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entry called {heading!r}")


@app.get("/api/changes")
def pending_changes() -> dict:
    """What differs from the last commit in the corpus. Local only; writes nothing."""
    try:
        return changes.pending()
    except changes.ChangesError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class CommitRequest(BaseModel):
    paths: list[str]
    message: str


@app.post("/api/changes/commit")
def commit_changes(body: CommitRequest) -> dict:
    """Commit the named files, in offline mode only."""
    try:
        return changes.commit(body.paths, body.message)
    except changes.ChangesError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class ChronologyEdit(BaseModel):
    title: str | None = None
    significance: int | None = None
    # The entry's Type and the articles it links to, the timeline's own like
    # the title. Only the fields named change; null or [] takes one off.
    related: dict | None = None
    # The prose and the date belong to the markdown, and editing either
    # rewrites it. A date change moves the entry, and its key with it. An AD
    # entry carries a year alone, so its month and days stay null.
    body: str | None = None
    year: int | None = None
    month: str | None = None
    day_start: int | None = None
    day_end: int | None = None


class NewChronologyEntry(BaseModel):
    year: int
    # The Common Era calendar's month and days; null for an AD entry, which
    # carries a year and nothing finer.
    month: str | None = None
    day_start: int | None = None
    # Three Common Era entries span two or three days, so a range is a thing
    # an author writes rather than an accident of the parser.
    day_end: int | None = None
    body: str
    # Both of these are the timeline's own rather than the markdown's, and both
    # are set through the overlay once the entry exists.
    title: str | None = None
    significance: int | None = None


# The two chronologies, Common Era and the AD one for Legacy of Meridia. Every
# route below serves both the same way; only the entries differ.
BOOKS = ("ce", "ad")


def _book(book: str):  # noqa: ANN202 - the chronology's module
    if book not in BOOKS:
        raise HTTPException(status_code=404, detail=f"no chronology called {book!r}")
    return publish._chronicle(book)


@app.get("/api/chronology/links")
def chronology_links() -> dict:
    """What an entry can be linked to: the Types known, and which templates
    each link field offers. The same for both chronologies. Local only."""
    return {"types": chronology.types(),
            "offered": {k: list(v) if v else None for k, v in chronology.OFFERED.items()}}


@app.get("/api/chronology/{book}")
def chronology_survey(book: str) -> dict:
    """Every entry the markdown holds, and which are live. Local only."""
    return _book(book).survey()


@app.patch("/api/chronology/{book}/{key}")
def chronology_edit(book: str, key: str, body: ChronologyEdit) -> dict:
    """Change an entry. Local only; World Anvil is told separately.

    The prose and the date live in the markdown and rewrite it. The title, the
    significance and the links are the timeline's own and live in the overlay.
    A date change gives the entry a new key, so the overlay is written against
    the key the entry ends up with.
    """
    chronicle = _book(book)
    try:
        if body.body is not None:
            chronicle.set_text(key, body.body)
        # The last day counts as a date change on its own. Without it in this
        # test, sending only a day_end was accepted and did nothing.
        dated = {"month", "year", "day_start", "day_end"} & body.model_fields_set
        if dated:
            held = next((e for e in chronicle.entries() if e["key"] == key), None)
            if held is None:
                raise KeyError(key)
            # Absent and null are different here. A caller that says nothing
            # about the last day keeps the one the entry has; one that sends
            # null is clearing the range on purpose. Without the distinction,
            # moving 8-10 Tertio by a day flattened it to 9 Tertio.
            day_end = (body.day_end if "day_end" in body.model_fields_set
                       else held["day_end"])
            moved = chronicle.set_date(
                key,
                body.year if body.year is not None else held["year"],
                body.month or held["month"],
                body.day_start if body.day_start is not None else held["day_start"],
                day_end,
            )
            key = moved["key"]
        if body.related is not None:
            chronicle.set_related(key, body.related)
        if body.title is not None or body.significance is not None:
            return chronicle.set_overlay(key, body.title, body.significance)
        held = next((e for e in chronicle.entries() if e["key"] == key), None)
        if held is None:
            raise KeyError(key)
        return held
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entry keyed {key!r}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/chronology/{book}")
def chronology_add(book: str, body: NewChronologyEntry) -> dict:
    """Write a new entry into the markdown, where its date puts it."""
    chronicle = _book(book)
    try:
        made = chronicle.add(body.year, body.month, body.day_start,
                             body.body, body.day_end)
        if body.title or body.significance is not None:
            return chronicle.set_overlay(made["key"], body.title or None,
                                         body.significance)
        return made
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/chronology/{book}/publish-all")
def chronology_publish_all(book: str) -> dict:
    """Create every titled entry not yet on its timeline."""
    _book(book)
    try:
        return publish.create_histories(book)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/chronology/{book}/{key}/publish")
def chronology_publish(book: str, key: str) -> dict:
    """Create the entry on its timeline, public."""
    _book(book)
    try:
        return publish.create_history(key, book)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entry keyed {key!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.patch("/api/chronology/{book}/{key}/publish")
def chronology_update(book: str, key: str) -> dict:
    """Send a live entry's title, significance, text, date and links again."""
    _book(book)
    try:
        return publish.update_history(key, book)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entry keyed {key!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class JobRequest(BaseModel):
    kind: str
    slugs: list[str] | None = None
    onlyChanged: bool = True
    # Read every article from the site, ignoring copies still current.
    fresh: bool = False
    # A sync's picks: [{slug, updateDate, choices: {item id: "file" | "site"}}].
    decisions: list[dict] | None = None
    # Timeline entries to send: [{book: "ce" | "ad", key}].
    entries: list[dict] | None = None


# What each kind of job runs. The check is the only one that works out its own
# list; the rest are given the articles somebody ticked.
_JOB_WORK = {
    "check": lambda body: lambda watch: publish.plan_all(
        body.slugs, body.onlyChanged, watch, body.fresh),
    "look": lambda body: lambda watch: publish.pull_plan_all(body.slugs, watch),
    "pull": lambda body: lambda watch: publish.pull_all(body.slugs, watch),
    "push": lambda body: lambda watch: publish.push_all(body.slugs, watch),
    "create": lambda body: lambda watch: publish.create_all(body.slugs, watch),
    "parents": lambda body: lambda watch: publish.apply_pending_parents(watch),
    "covers": lambda body: lambda watch: publish.apply_covers(watch),
    "sync": lambda body: lambda watch: sync.scan(watch),
    "settle": lambda body: lambda watch: sync.settle(body.decisions or [], watch),
    "histories": lambda body: lambda watch: publish.push_histories(body.entries or [], watch),
}


@app.post("/api/publish/job")
def publish_job_start(body: JobRequest) -> dict:
    """Start a check, a push or a pull across many articles, and return at once.

    It runs on the backend so that leaving the page does not stop it; the page
    watches it through the GET beside this one and picks it up on return."""
    if body.kind not in _JOB_WORK:
        raise HTTPException(status_code=400,
                            detail=f"no job called {body.kind!r}")
    if body.kind == "settle":
        if not body.decisions:
            raise HTTPException(status_code=400, detail="choose a side for at least one article")
    elif body.kind == "histories":
        if not body.entries:
            raise HTTPException(status_code=400, detail="name at least one timeline entry")
    elif body.kind not in ("check", "parents", "covers", "sync") and not body.slugs:
        raise HTTPException(status_code=400, detail="name at least one entity")
    # Credentials are checked here, where the answer can reach the page as an
    # error, rather than on the thread, where it would arrive as a finished
    # job that failed. Offline mode likewise: every article would fail in turn.
    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    try:
        publish._push_module()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    try:
        return jobs.start(body.kind, _JOB_WORK[body.kind](body))
    except jobs.Busy as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/publish/job")
def publish_job() -> dict:
    """Where the running job has got to, or how the last one ended. Local only."""
    return jobs.current()


@app.post("/api/publish/job/stop")
def publish_job_stop() -> dict:
    """Stop the job before its next article. The one in hand finishes."""
    return jobs.stop()


@app.get("/api/categories")
def list_categories() -> dict:
    """World Anvil's article categories, and the values the other fields take."""
    return {
        "categories": entities.categories(),
        "eras": list(entities.ERAS),
        "statuses": list(entities.STATUSES),
        "editable": list(entities.EDITABLE_FRONTMATTER),
    }


class NewCategoryRequest(BaseModel):
    title: str
    parent: str = ""


class CategoryRenameRequest(BaseModel):
    path: str
    title: str = ""
    # Absent leaves it where it is; "" moves it to the top level.
    parent: str | None = None


@app.post("/api/categories")
def create_category(body: NewCategoryRequest) -> dict:
    """Make a category on World Anvil. It arrives private."""
    try:
        return publish.create_category(body.title, body.parent)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class EnsureCategoryRequest(BaseModel):
    path: str


@app.post("/api/categories/ensure")
def ensure_category(body: EnsureCategoryRequest) -> dict:
    """Make whatever part of a category path World Anvil lacks, the top first."""
    try:
        return {"made": publish.ensure_category(body.path)}
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/categories/plan")
def category_plan(body: CategoryRenameRequest) -> dict:
    """What renaming or moving a category would rewrite. Changes nothing."""
    try:
        return publish.category_plan(body.path, body.title, body.parent)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.patch("/api/categories")
def rename_category(body: CategoryRenameRequest) -> dict:
    """Rename or move a category, and rewrite every file that names it."""
    try:
        return publish.rename_category(body.path, body.title, body.parent)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class CategoryRedirectRequest(BaseModel):
    path: str
    # An article's wa_id; "" sends the category back to its own page.
    article: str = ""


@app.put("/api/categories/redirect")
def category_redirect(body: CategoryRedirectRequest) -> dict:
    """Make a category open an article in place of its own page, or stop it."""
    try:
        return publish.set_category_redirect(body.path, body.article)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class CategoryStateRequest(BaseModel):
    path: str
    state: str
    # Every category filed below it as well.
    inside: bool = False


@app.put("/api/categories/state")
def category_state(body: CategoryStateRequest) -> dict:
    """Make a category public or private, and optionally those inside it."""
    try:
        return publish.set_category_state(body.path, body.state, body.inside)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/import")
def importable() -> dict:
    """Articles World Anvil holds that no file in the corpus does."""
    try:
        return publish.importable()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class ImportRequest(BaseModel):
    id: str
    folder: str
    era: str


@app.post("/api/import")
def import_article(body: ImportRequest) -> dict:
    """Bring an article made on World Anvil into the corpus, and commit it."""
    try:
        return publish.import_article(body.id, body.folder, body.era)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/maps/pins")
def map_pins() -> dict:
    """Every pin on the world's maps, what it links to, and what it could."""
    try:
        return publish.map_pins()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class PinLink(BaseModel):
    id: str
    article: str


class PinLinksRequest(BaseModel):
    links: list[PinLink]


@app.post("/api/maps/pins")
def link_pins(body: PinLinksRequest) -> dict:
    """Link pins to the articles chosen for them, and read each back."""
    try:
        return publish.link_pins([link.model_dump() for link in body.links])
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/maps/types")
def pin_types(refresh: bool = False) -> dict:
    """World Anvil's pin types, each with its picture."""
    try:
        return publish.pin_types(refresh)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class NewPinRequest(BaseModel):
    map: str
    x: int
    y: int
    title: str
    type: str
    article: str = ""
    private: bool = False


@app.post("/api/maps/pins/new")
def create_pin(body: NewPinRequest) -> dict:
    """Put a new pin on a world map, and link it to an article if one is named."""
    try:
        return publish.create_pin(body.map, body.x, body.y, body.title, body.type,
                                  body.article, body.private)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class PinChange(BaseModel):
    title: str | None = None
    description: str | None = None
    x: int | None = None
    y: int | None = None
    type: str | None = None
    # "" takes the link off; absent leaves it as it is.
    article: str | None = None
    private: bool | None = None


@app.patch("/api/maps/pins/{pin_id}")
def update_pin(pin_id: str, body: PinChange) -> dict:
    """Change an existing pin, and read each change back."""
    try:
        return publish.update_pin(pin_id, body.title, body.description, body.x, body.y,
                                  body.type, body.article, body.private)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/homepage")
def homepage_settings() -> dict:
    """How the front page's list of recent articles is kept."""
    return publish.homepage_settings()


class HomepageRequest(BaseModel):
    enabled: bool | None = None
    count: int | None = None
    block: str | None = None


@app.put("/api/homepage")
def homepage_save(body: HomepageRequest) -> dict:
    """Change how the list is kept, and rewrite it on World Anvil."""
    try:
        return publish.set_homepage(body.enabled, body.count, body.block)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/homepage/refresh")
def homepage_refresh() -> dict:
    """Rewrite the front page's list of recent articles now."""
    try:
        return publish.refresh_homepage(force=True)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class CategoryDeleteRequest(BaseModel):
    path: str


@app.post("/api/categories/delete")
def category_delete(body: CategoryDeleteRequest) -> dict:
    """Delete an unpublished, empty category from World Anvil."""
    try:
        return publish.delete_category(body.path)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/categories/refresh")
def refresh_categories() -> dict:
    """Read the categories again, and move files after a rename made on the site."""
    try:
        return publish.sync_categories()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class RenameRequest(BaseModel):
    title: str | None = None
    slug: str | None = None


@app.get("/api/entities/{slug}/removal")
def removal_risk(slug: str) -> dict:
    """What deleting this entity would cost. Deletes nothing."""
    try:
        return entities.removal_risk(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")


@app.delete("/api/entities/{slug}")
def delete_entity(slug: str) -> dict:
    """Delete the local folder. The World Anvil article is left untouched."""
    try:
        return entities.remove(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")


@app.patch("/api/entities/{slug}")
def rename_entity(slug: str, body: RenameRequest) -> dict:
    """Change the title, the folder name, or both. Local only."""
    try:
        return entities.rename(slug, body.title, body.slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/api/search")
def search_corpus(q: str) -> dict:
    """Full text across every canon file. Reads on each call; no index."""
    return entities.search(q)


@app.get("/api/folders")
def list_folders() -> dict:
    """Where a new entity can go, and which template each folder usually holds."""
    return entities.folder_options()


class SidebarRequest(BaseModel):
    rows: list[dict[str, str]]


class CreateRequest(BaseModel):
    title: str | None = None


@app.put("/api/entities/{slug}/sidebar")
def save_sidebar(slug: str, body: SidebarRequest) -> dict:
    try:
        return entities.rewrite_sidebar(slug, body.rows)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")


@app.get("/api/entities/{slug}/live")
def entity_live(slug: str) -> dict:
    """What World Anvil holds about this article: its icon, its category, its
    pictures. One reading answers all three, which is what opening an article
    needs and all it needs."""
    try:
        return publish.live_view(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/api/entities/{slug}/publish")
def publish_status(slug: str) -> dict:
    """What a push would send. Reads the live article; writes nothing."""
    try:
        return publish.status(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/entities/{slug}/publish")
def publish_push(slug: str, force: bool = False) -> dict:
    """Send the differing fields to World Anvil.

    `force` overwrites an article that has moved on the site since this copy
    was read. The live article is saved under schemas/overwritten/ first.
    """
    try:
        return publish.push(slug, force=force)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/entities/{slug}/pull")
def pull_status(slug: str) -> dict:
    """What the live article holds that the file does not. Writes nothing."""
    try:
        return publish.pull_status(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.post("/api/entities/{slug}/pull")
def pull_apply(slug: str) -> dict:
    """Write what World Anvil holds into the local files.

    The file is copied to schemas/pulled-over/ first and committed after.
    Nothing is sent to World Anvil, and no local field is emptied.
    """
    try:
        return publish.pull(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class ParentsRequest(BaseModel):
    """Which parent slots to change, and to whom. None clears one."""
    parents: dict[str, str | None]


class ArticleImageRequest(BaseModel):
    key: str
    # null takes the picture out of that field.
    id: int | None = None


@app.put("/api/entities/{slug}/image")
def set_article_image(slug: str, body: ArticleImageRequest) -> dict:
    """Put an already-uploaded picture in one of the article's image fields."""
    try:
        return publish.set_article_image(slug, body.key, body.id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class CoversRequest(BaseModel):
    byTemplate: dict[str, int | None] = {}
    bySlug: dict[str, int | None] = {}


@app.get("/api/covers")
def covers_status() -> dict:
    """The cover chosen for each template, and how every article stands. Local only."""
    return publish.covers_status()


@app.put("/api/covers")
def save_covers(body: CoversRequest) -> dict:
    """Write which picture is the cover of each template. Sends nothing."""
    try:
        return publish.save_covers(body.model_dump())
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class ImageDetailsRequest(BaseModel):
    values: dict[str, str]


@app.put("/api/images/{image_id}")
def set_image_details(image_id: int, body: ImageDetailsRequest) -> dict:
    """Change an image's own record. Its file cannot be changed at all."""
    try:
        return publish.set_image_details(image_id, body.values)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/todos")
def world_todos() -> dict:
    """The world's TODO list on World Anvil. Reads the site."""
    from wa import todos as wa_todos

    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    try:
        items = wa_todos.listed()
    except Exception as exc:  # noqa: BLE001 - said to the page in words
        raise HTTPException(status_code=502, detail=str(publish._failure(exc, "reading the TODO list")))
    rows = [e for e in entities.listing() if e.wa_id]
    slugs = {e.wa_id: e.slug for e in rows}
    return {"todos": wa_todos.shaped(items, slugs),
            "statuses": [{"value": k, "label": v} for k, v in wa_todos.STATUSES.items()],
            "priorities": [{"value": k, "label": v} for k, v in wa_todos.PRIORITIES.items()],
            # Every article an item can be linked to, for the drop-down.
            "articles": sorted(({"id": e.wa_id, "title": e.title} for e in rows),
                               key=lambda a: a["title"].casefold())}


class TodoRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    priority: int | None = None
    status: int | None = None
    # An article id, or "" to unlink one.
    article: str | None = None


def _todo_answer(item: dict) -> dict:
    from wa import todos as wa_todos

    slugs = {e.wa_id: e.slug for e in entities.listing() if e.wa_id}
    return {"todo": wa_todos.shaped([item], slugs)[0]}


@app.post("/api/todos")
def create_todo(body: TodoRequest) -> dict:
    """Add an item to the world's TODO list on World Anvil, and read it back."""
    from wa import todos as wa_todos

    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    try:
        made = wa_todos.create(body.title or "", body.description or "",
                               0 if body.priority is None else body.priority,
                               0 if body.status is None else body.status,
                               body.article or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - said to the page in words
        raise HTTPException(status_code=502, detail=str(publish._failure(exc, "adding the item")))
    return _todo_answer(made)


@app.patch("/api/todos/{todo_id}")
def update_todo(todo_id: str, body: TodoRequest) -> dict:
    """Change an item on the world's TODO list: only the values sent."""
    from wa import todos as wa_todos

    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    changes = {key: value for key, value in (
        ("title", body.title), ("description", body.description),
        ("priority", body.priority), ("isCompleted", body.status),
        ("article", body.article)) if value is not None}
    if not changes:
        raise HTTPException(status_code=400, detail="nothing to change")
    try:
        after = wa_todos.update(todo_id, changes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - said to the page in words
        raise HTTPException(status_code=502, detail=str(publish._failure(exc, "changing the item")))
    return _todo_answer(after)


@app.get("/api/boards")
def world_boards() -> dict:
    """The world's discussion boards, their threads and replies. Reads the site."""
    from wa import boards as wa_boards

    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    try:
        found = wa_boards.read_all()
    except Exception as exc:  # noqa: BLE001 - said to the page in words
        raise HTTPException(status_code=502, detail=str(publish._failure(exc, "reading the boards")))
    # Who a post can be made as: every Character article on World Anvil.
    people = sorted(({"id": e.wa_id, "title": e.title} for e in entities.listing()
                     if e.wa_id and e.template == "person"),
                    key=lambda p: p["title"].casefold())
    return {**found, "people": people}


class BoardPostRequest(BaseModel):
    contents: str
    ooc: str = ""
    # A Character article's World Anvil id, to post as that character.
    asPerson: str = ""
    # A new thread names its board and a title; a reply names the post it answers.
    board: str = ""
    title: str = ""
    parent: str = ""


@app.post("/api/boards/posts")
def create_board_post(body: BoardPostRequest) -> dict:
    """Start a thread or reply on a world board, and read the post back."""
    from wa import boards as wa_boards

    if wa_env.offline():
        raise HTTPException(status_code=409, detail=wa_env.OFFLINE_REASON)
    if bool(body.board) == bool(body.parent):
        raise HTTPException(status_code=400,
                            detail="a post starts a thread on a board or replies to a post, not both")
    person = None
    if body.asPerson:
        person = next(({"id": e.wa_id, "title": e.title} for e in entities.listing()
                       if e.wa_id == body.asPerson and e.template == "person"), None)
        if person is None:
            raise HTTPException(status_code=400, detail="no Character article has that id")
    try:
        if body.board:
            return wa_boards.start_thread(body.board, body.title, body.contents, body.ooc, person)
        return wa_boards.reply(body.parent, body.contents, body.ooc, person)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except wa_boards.BoardError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - said to the page in words
        raise HTTPException(status_code=502, detail=str(publish._failure(exc, "sending the post")))


@app.get("/api/titles")
def title_drift(refresh: bool = False) -> dict:
    """Articles whose file heading and World Anvil title differ."""
    try:
        return publish.title_drift(refresh)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class TitleSideRequest(BaseModel):
    side: str


@app.post("/api/entities/{slug}/title")
def use_title(slug: str, body: TitleSideRequest) -> dict:
    """Settle one title that differs. Writes nothing to World Anvil."""
    try:
        return publish.use_title(slug, body.side)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/world")
def world_status() -> dict:
    """What the world's files say against what World Anvil holds."""
    try:
        return publish.world_status()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class WorldSaveRequest(BaseModel):
    values: dict[str, str]


@app.put("/api/world/{group}")
def save_world(group: str, body: WorldSaveRequest) -> dict:
    """Write the world's prose into its file. Local only."""
    try:
        return publish.save_world(group, body.values)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/world/pull")
def pull_world() -> dict:
    """Write the world's prose into the corpus from the site."""
    try:
        return publish.pull_world()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/world/push")
def push_world() -> dict:
    """Send what the world's files say to World Anvil."""
    try:
        return publish.push_world()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class WorldSettingsRequest(BaseModel):
    # key -> {"was": the value the page was shown, "now": what was typed}
    changes: dict[str, dict[str, str | None]]


@app.post("/api/world/settings")
def save_settings(body: WorldSettingsRequest) -> dict:
    """Change the world's own settings on World Anvil. No file behind these."""
    try:
        return publish.save_settings(body.changes)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/images")
def image_library() -> dict:
    """The cached picture library. Local only; asks World Anvil nothing."""
    return publish.image_library()


@app.get("/api/images/current")
def images_are_current() -> dict:
    """Whether the cached library still matches the site. Two or three reads."""
    try:
        return publish.images_are_current()
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/images/progress")
def image_progress() -> dict:
    """How far a reading of the library has got. Local only."""
    return publish.image_progress()


@app.post("/api/images/stop")
def stop_pulling_images() -> dict:
    """Ask a running reading of the library to stop. Writes nothing."""
    return publish.stop_pulling_images()


@app.post("/api/images/pull")
def pull_images() -> dict:
    """Read every image and every article's use of one. Writes nothing."""
    try:
        return publish.pull_images()
    except publish.PublishError as exc:
        # 409 rather than 502: the editor reads a gateway code as "the backend
        # is not there", and a reading somebody stopped on purpose is not that.
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/lineage")
def lineage(slug: str | None = None) -> dict:
    """The cached family links. Local only; asks World Anvil nothing."""
    return publish.lineage(slug)


class SpousesRequest(BaseModel):
    slugs: list[str]


@app.put("/api/entities/{slug}/spouses")
def set_spouses(slug: str, body: SpousesRequest) -> dict:
    """Write who this person is married to, into their own frontmatter.

    Local only. World Anvil returns no spouse at any granularity, so there is
    nothing to send and nothing a pull could bring back.
    """
    try:
        return publish.set_spouses(slug, body.slugs)
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/lineage/pending")
def pending_parents() -> dict:
    """The queued parent links, and which can be written now. Local only."""
    return publish.pending_parents()


@app.post("/api/lineage/pull")
def pull_lineage() -> dict:
    """Read every person's parents from World Anvil and cache them."""
    try:
        return publish.pull_lineage()
    except publish.PublishError as exc:
        raise HTTPException(status_code=502, detail=str(exc))


@app.put("/api/entities/{slug}/parents")
def set_parents(slug: str, body: ParentsRequest) -> dict:
    """Set or clear the article's parents on World Anvil.

    Live only: these are not in the canon file, so there is nothing local to
    save and nothing else ever sends them.
    """
    try:
        return publish.set_parents(slug, body.parents)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/entities/{slug}/icon")
def icon_push(slug: str) -> dict:
    """Send the icon the file names to World Anvil."""
    try:
        return publish.push_icon(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/entities/{slug}/category")
def category_push(slug: str) -> dict:
    """Move the article on World Anvil to the category frontmatter names."""
    try:
        return publish.push_category(slug)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


class StateRequest(BaseModel):
    state: str


@app.put("/api/entities/{slug}/state")
def state_push(slug: str, body: StateRequest) -> dict:
    """Make the article public or private on World Anvil, and read it back."""
    try:
        return publish.set_state(slug, body.state)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.post("/api/entities/{slug}/create")
def publish_create(slug: str, body: CreateRequest) -> dict:
    """Create the entity on World Anvil as a private draft."""
    try:
        return publish.create(slug, body.title)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no entity named {slug!r}")
    except publish.PublishError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@app.get("/api/templates/{template}/sidebar")
def sidebar_choices(template: str) -> dict:
    """Which labels a Vital Statistics row can take, and what each accepts."""
    from wa import sidebar as wa_sidebar
    if template.lower() not in wa_templates.registry():
        raise HTTPException(status_code=404, detail=f"no template named {template!r}")
    return {"template": template, "labels": wa_sidebar.field_choices(template)}


@app.get("/api/templates/{template}")
def get_template(template: str) -> dict:
    found = wa_templates.registry().get(template.lower())
    if not found:
        raise HTTPException(status_code=404, detail=f"no template named {template!r}")
    return {
        "template": template,
        "createType": wa_templates.create_type(template),
        "fields": [vars(f) for f in found],
    }
