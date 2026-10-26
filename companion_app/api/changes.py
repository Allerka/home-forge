"""Work done in offline mode, and committing it from the page.

Offline mode edits files on a desktop and never publishes, and the app only
commits when it publishes or pulls. So what is written offline sits
uncommitted, and a deploy carries commits alone. This is how that work gets
committed without anyone typing git.

What is offered: the corpus, and what the app records beside it
(`companion_app/state/` and the tracked files under `companion_app/schemas/`).
The app's own code is not; that is committed the ordinary way. Measured
against HEAD and never against git's index, for the reason
`entities.changed_paths` gives, and committed by path through
`publish.commit_paths`, which stages exactly the named files and commits
nothing else.

Committing is refused outside offline mode. On the server the app commits an
article as it publishes it, and `api/records.py` commits everything else it
writes, so nothing there should be committed from a page.
"""

from __future__ import annotations

import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import env as wa_env  # noqa: E402
from api import entities, publish  # noqa: E402

ROOTS = (*entities.CORPUS_ROOTS, "companion_app/state", "companion_app/schemas")

# Files that belong to no single article, named the way the page names them.
NAMED = {
    "meridia/_world/World_Chronology.md": "Chronology",
    "companion_app/state/chronology-overlay.json": "Chronology",
    "starverse/_world/Legacy_of_Meridia_chronology.md": "Legacy of Meridia chronology",
    "companion_app/state/chronology-moves.json": "Chronology",
    "companion_app/state/legacy-chronology-overlay.json": "Legacy of Meridia chronology",
    "companion_app/state/legacy-chronology-moves.json": "Legacy of Meridia chronology",
    "meridia/_working/todo.md": "To-do list",
}
STATES = {"M": "modified", "A": "new", "D": "deleted", "T": "modified"}
BODY = "Committed from the editor in offline mode."


class ChangesError(RuntimeError):
    """A reason the changes could not be read or committed, said plainly."""


def _git(*args: str) -> str:
    try:
        done = subprocess.run(("git", "-c", "core.quotepath=false", *args), cwd=REPO,
                              capture_output=True, text=True, encoding="utf-8",
                              timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ChangesError(f"git could not be asked: {exc}") from exc
    if done.returncode != 0:
        raise ChangesError(f"git could not be asked: {done.stderr.strip()[:200]}")
    return done.stdout


def _owners() -> dict[str, str]:
    """-> each entity folder, relative to the repository, and its title."""
    found = {}
    for path in entities.canon_paths():
        folder = path.parent.relative_to(REPO).as_posix()
        try:
            found[folder] = entities.summarise(path).title
        except (OSError, ValueError, KeyError):
            found[folder] = path.parent.name
    return found


def _title(path: str, owners: dict[str, str]) -> str | None:
    if path in NAMED:
        return NAMED[path]
    folder = path.rsplit("/", 1)[0] if "/" in path else ""
    while folder:
        if folder in owners:
            return owners[folder]
        folder = folder.rsplit("/", 1)[0] if "/" in folder else ""
    return None


def _suggest(titles: list[str]) -> str:
    """A commit message naming what changed, which the page offers to edit."""
    if not titles:
        return ""
    if len(titles) <= 3:
        named = titles[0] if len(titles) == 1 else ", ".join(titles[:-1]) + " and " + titles[-1]
    else:
        named = ", ".join(titles[:3]) + f" and {len(titles) - 3} more"
    return f"Offline edits: {named}"


def pending() -> dict:
    """What differs from the last commit in the corpus and the app's records."""
    rows: list[dict] = []
    listed = _git("diff", "HEAD", "--no-renames", "--name-status", "-z", "--", *ROOTS)
    parts = [p for p in listed.split("\0") if p]
    for code, path in zip(parts[0::2], parts[1::2]):
        rows.append({"path": path, "state": STATES.get(code[:1], "modified")})
    new = _git("ls-files", "--others", "--exclude-standard", "-z", "--", *ROOTS)
    rows += [{"path": p, "state": "new"} for p in new.split("\0") if p]

    owners = _owners()
    for row in rows:
        row["title"] = _title(row["path"], owners)
    rows.sort(key=lambda r: ((r["title"] or "~").lower(), r["path"]))
    titles = list(dict.fromkeys(r["title"] or r["path"].rsplit("/", 1)[-1] for r in rows))
    return {"offline": wa_env.offline(), "files": rows, "message": _suggest(titles)}


def commit(paths: list[str], message: str) -> dict:
    """Commit these files, which must be among those `pending` lists."""
    if not wa_env.offline():
        raise ChangesError("Committing from the page is for offline mode. "
                           "On the server the app commits as it publishes.")
    message = message.strip()
    if not message:
        raise ChangesError("A commit needs a message.")
    if not paths:
        raise ChangesError("Choose at least one file to commit.")
    offered = {row["path"] for row in pending()["files"]}
    stray = [p for p in paths if p not in offered]
    if stray:
        raise ChangesError("Not among the changed files: " + ", ".join(stray[:3]))
    done = publish.commit_paths(REPO, list(dict.fromkeys(paths)), message, BODY)
    if not done.get("committed"):
        raise ChangesError(f"Nothing was committed: {done.get('reason', 'git refused')}")
    return {**done, "left": pending()}
