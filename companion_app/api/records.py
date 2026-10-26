"""Committing what the app records, whichever request wrote it.

The app commits an article when it publishes or pulls it. Everything else it
writes used to wait for a commit that nothing made: the chronology and its
overlay, the world's prose, the image addresses, the copy kept before a forced
overwrite, a folder renamed or removed. On the server that work never reached
a desktop, and a deploy touching the same file was refused. Each of those
was a writer that forgot to commit, and the next one would have forgotten too.

So the commit does not belong to the writer. After a request that saves
something (anything but a read), the files below that differ from the last
commit are committed together. The sweep waits until such requests have
stopped for a few seconds, so one press of Save, which can send three, makes
one commit, and no request waits on git. Reading never commits: what a read
writes, such as the image addresses an opened article caches, goes in with
the next save:

- the corpus, `meridia/` and `starverse/`: an article's edits as they are
  saved, the chronologies, the world's prose;
- the app's records: the tracked files under `companion_app/state/` and
  `companion_app/schemas/` (the ignored half stays ignored), apart from the
  manifest;
- whatever a request named through `touch`: an entity folder renamed, moved
  or removed, whose old path only a commit can let go of.

An article's edits used to wait for its publish. On the server that kept
unpublished writing off every desktop and refused any deploy touching the same
file, so the author chose on 30 September 2026 to have them swept too. A
publish still commits as it always has, and its "Publish" commit, naming the
fields sent, is the record of what reached World Anvil; a sweep commit says
nothing about the site. The manifest is what says what was published, so it
is swept only when a request touched it. A push with a field that did not
land writes its row and leaves it uncommitted on purpose, since a commit would
record a publish that did not happen in full. Removing and renaming an entity
touch it.

While a publish job runs, articles are left to the job, which commits each one
it writes under its own name.

Nothing is swept in offline mode, where the Commit changes button does this
on purpose. A git failure is printed and never raised.
"""

from __future__ import annotations

import pathlib
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import env as wa_env  # noqa: E402

# How long after the last request the sweep waits.
QUIET = 3.0

MANIFEST = "companion_app/state/manifest.json"
CHRONOLOGY = ("meridia/_world/World_Chronology.md",
              "companion_app/state/chronology-overlay.json",
              "companion_app/state/chronology-moves.json")
LEGACY = ("starverse/_world/Legacy_of_Meridia_chronology.md",
          "companion_app/state/legacy-chronology-overlay.json",
          "companion_app/state/legacy-chronology-moves.json")

_lock = threading.Lock()
_touched: dict[str, list[str]] = {}   # what was done -> the paths it moved
_asked: list[str] = []                # the requests since the last sweep
_wake = threading.Event()
_worker: threading.Thread | None = None


def _world_files() -> list[str]:
    from wa import world as wa_world
    return [wa_world.path_for(g).relative_to(REPO).as_posix() for g in wa_world.GROUPS]


def roots() -> list[str]:
    """Every path the sweep looks under, apart from what was touched."""
    from api import entities
    return [*entities.CORPUS_ROOTS, "companion_app/state", "companion_app/schemas"]


def _article(path: str, world: set[str]) -> bool:
    """Whether a path is an article's, which a publish job may be writing."""
    from api import entities
    return (path.split("/", 1)[0] in entities.CORPUS_ROOTS
            and path not in (CHRONOLOGY[0], LEGACY[0]) and path not in world)


def touch(done: str, *paths: pathlib.Path | str) -> None:
    """Have the next sweep commit these paths, under this description.

    For a change that is one act across several paths, such as a folder
    renamed: the old path, the new one and the manifest row go in one commit
    that says what happened, and the manifest, which is otherwise left to
    publishing, goes with them. While a job runs, touched paths are still
    committed.
    """
    rel = []
    for path in paths:
        p = pathlib.Path(path)
        rel.append((p.relative_to(REPO) if p.is_absolute() else p).as_posix())
    with _lock:
        _touched.setdefault(done, []).extend(rel)


def _name(path: str, world: set[str], owners: dict[str, str]) -> str:
    if path in CHRONOLOGY:
        return "the chronology"
    if path in LEGACY:
        return "the Legacy of Meridia chronology"
    if path in world:
        return "the world's prose"
    if path == MANIFEST:
        return "the manifest"
    if path == "companion_app/schemas/_images.json":
        return "the image addresses"
    if path.startswith("companion_app/schemas/overwritten/"):
        return "the copy kept before an overwrite"
    if not path.startswith("companion_app/"):
        folder = path.rsplit("/", 1)[0] if "/" in path else ""
        while folder:
            if folder in owners:
                return owners[folder]
            folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
        return path.rsplit("/", 1)[-1]
    return "other app records"


def _owners(repo: pathlib.Path) -> dict[str, str]:
    """-> each entity folder, relative to the repository, and its title."""
    from api import entities
    found = {}
    for canon in sorted(c for root in entities.CORPUS_ROOTS
                        for c in (repo / root).rglob("canon.md")):
        folder = canon.parent.relative_to(repo).as_posix()
        try:
            found[folder] = entities.summarise(canon).title
        except (OSError, ValueError, KeyError):
            found[folder] = canon.parent.name
    return found


# The order a subject names them in: articles first, by title, then the rest
# of the writing, then the app's own.
_ORDER = ["the chronology", "the Legacy of Meridia chronology", "the world's prose",
          "the copy kept before an overwrite", "the manifest", "the image addresses",
          "other app records"]


def _subject(done: list[str], swept: list[str], repo: pathlib.Path) -> str:
    world = set(_world_files())
    owners = _owners(repo) if any(not p.startswith("companion_app/") for p in swept) else {}
    names = sorted(set(_name(p, world, owners) for p in swept),
                   key=lambda n: (_ORDER.index(n) if n in _ORDER else -1, n))
    if names:
        if len(names) > 4:
            names = [*names[:3], f"{len(names) - 3} more"]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        done = [*done, f"Record {listed}"]
    return "; ".join(done)


def settle(why: list[str] | None = None, repo: pathlib.Path = REPO) -> dict | None:
    """Commit what has changed in the swept and touched paths. -> the commit,
    or None when there was nothing to commit. `repo` is for the suite, which
    checks this in a scratch repository laid out like this one."""
    from api import entities, jobs, publish

    with _lock:
        touched = {k: list(v) for k, v in _touched.items()}
        _touched.clear()
    # The same lock a push holds while it writes the manifest and commits, so
    # nothing is staged halfway through a write.
    with publish._WRITING:
        moved = [p for paths in touched.values() for p in paths]
        changed = entities.changed_paths(repo, *roots(), *moved)
        if changed is None:
            print("records: git could not be asked; nothing was committed", flush=True)
            _restore(touched)
            return None
        if MANIFEST not in moved:
            changed = [p for p in changed if p != MANIFEST]
        if jobs.current().get("running"):
            world = set(_world_files())
            changed = [p for p in changed if p in moved or not _article(p, world)]
        if not changed:
            return None
        under_moved = {p for p in changed
                       if any(p == m or p.startswith(m.rstrip("/") + "/") for m in moved)}
        swept = [p for p in changed if p not in under_moved]
        subject = _subject(list(touched), swept, repo)
        asked = list(dict.fromkeys(why or []))
        # The requests that set out to change something say more than the
        # reads around them, when there were any.
        asked = [a for a in asked if not a.startswith("GET ")] or asked
        body = ("Committed by the app after "
                + (", ".join(asked[:6]) + (" and more" if len(asked) > 6 else "")
                   if asked else "a request") + ".")
        done = publish.commit_paths(repo, changed, subject, body)
    if not done.get("committed") and done.get("reason") != "nothing to commit":
        print(f"records: not committed: {done.get('reason')}", flush=True)
        _restore(touched)
    return done


def _restore(touched: dict[str, list[str]]) -> None:
    with _lock:
        for done, paths in touched.items():
            _touched.setdefault(done, []).extend(paths)


def nudge(why: str) -> None:
    """Note a request, and sweep once the requests have stopped for a moment."""
    global _worker
    if wa_env.offline():
        return
    with _lock:
        _asked.append(why)
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_run, name="records", daemon=True)
            _worker.start()
    _wake.set()


def _run() -> None:
    while True:
        _wake.wait()
        # Wait out the burst: every request inside the window starts it again.
        while _wake.is_set():
            _wake.clear()
            time.sleep(QUIET)
        with _lock:
            why = list(_asked)
            _asked.clear()
        try:
            settle(why)
        except Exception as exc:  # noqa: BLE001 - a sweep must never stop the worker
            print(f"records: the sweep failed: {exc!r}", flush=True)
