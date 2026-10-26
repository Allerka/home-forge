"""The one long piece of work the publish page can have going at a time.

A check, a push or a pull across the corpus is a request per article, and ran
as a loop inside the page: leaving the page stopped it, and coming back found
nothing to rejoin. The picture reading never had that problem because it runs
here, and the page only watches it. This does the same for the publish page.

One job at a time. Two would be two loops writing the same manifest and
committing to the same repository, and nobody has asked to do that.

Held in memory. A restart loses the job and whatever it had not finished;
what it did finish is already on disk and committed, because each article goes
through the same path a single push or pull takes.
"""

from __future__ import annotations

import datetime
import threading
import uuid
from typing import Callable

# Told how far a loop has got — how many done, of how many, which one is in
# hand, and what it has found so far — and answers whether to stop.
Watch = Callable[[int, int, str, dict | None], bool]

_lock = threading.Lock()
_job: dict = {
    "id": "", "kind": "", "running": False, "stopping": False,
    "stopped": False, "done": 0, "total": 0, "now": "", "result": None,
    "error": "", "startedAt": "", "finishedAt": "",
}


# The kinds, as a sentence would name them.
_SAID = {"check": "A check", "look": "A reading of what moved on World Anvil",
         "pull": "A pull", "push": "A push", "create": "Creating articles",
         "parents": "Setting parent links", "covers": "Setting covers",
         "sync": "A full comparison with World Anvil",
         "settle": "Settling the differences found",
         "histories": "Sending timeline entries"}


class Busy(RuntimeError):
    """Another job is still going."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def current() -> dict:
    """Where the job has got to, or how the last one ended."""
    with _lock:
        return dict(_job)


def start(kind: str, work: Callable[[Watch], dict]) -> dict:
    """Run `work` on a thread of its own and return at once.

    `work` is handed a watch to call before each article; it returns the
    finished result, and whatever it returned last is what the page shows."""
    with _lock:
        if _job["running"]:
            doing = _SAID.get(_job["kind"], _job["kind"])
            raise Busy(f"{doing} is still going on the publish page; "
                       "stop it there or wait for it to finish")
        # Raised here rather than on the thread, so a poll that lands before
        # the thread has started still sees the job running.
        # Unique across restarts: the page remembers which job it last took
        # in, and a counter starting again at one would match an old one.
        _job.update(id=f"{kind}-{uuid.uuid4().hex[:10]}", kind=kind, running=True,
                    stopping=False, stopped=False, done=0, total=0, now="",
                    result=None, error="", startedAt=_now(), finishedAt="")
        mine = _job["id"]
    threading.Thread(target=_run, args=(mine, work), daemon=True,
                     name=f"publish-{kind}").start()
    return current()


def _run(mine: str, work: Callable[[Watch], dict]) -> None:
    def watch(done: int, total: int, now: str, found: dict) -> bool:
        with _lock:
            _job.update(done=done, total=total, now=now, result=found)
            return _job["stopping"]

    result, error = None, ""
    try:
        result = work(watch)
    except Exception as exc:  # noqa: BLE001 - said to the page, not raised into a dead thread
        error = str(exc) or type(exc).__name__
    with _lock:
        if _job["id"] != mine:
            return
        stopped = _job["stopping"]
        _job.update(running=False, stopping=False, stopped=stopped, now="",
                    error=error, finishedAt=_now())
        if result is not None:
            _job["result"] = result


def stop() -> dict:
    """Ask the job to stop before its next article. The one in hand finishes:
    stopping halfway through a push would leave an article half sent."""
    with _lock:
        if _job["running"]:
            _job["stopping"] = True
        return dict(_job)
