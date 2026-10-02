"""How a check says whether it passed, and how it puts a file back.

The three things every module here shares. `check` is the whole reporting
mechanism: a line each, and a list of the ones that failed for the runner to
count at the end.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from api import entities  # noqa: E402

FAILURES: list[str] = []
# Things worth saying about the corpus that are the author's call, not faults.
# Reported with the rest and at the end, and never what fails a run: a deploy
# runs this suite, and a house style rule the prose breaks on purpose is no
# reason to refuse the code.
WARNINGS: list[str] = []


def put_back(path: pathlib.Path, before: bytes, rebuild: bool | None = None) -> None:
    """Return a file to what it held, and make sure it got there.

    A canon file's publishing copy is regenerated with it unless told
    otherwise. Every save of a canon file regenerates the copy, frontmatter
    included, so restoring the canon alone left the copy holding the probe:
    Rivermouth's with a category that does not exist, Adrian II's without his
    marriage.

    The write is not the only thing that can fail. A file something else on the
    machine has open refuses both the read and the write, and on this repository
    that something is usually the sync client. A restore that quietly did not
    happen is how a probe row reached an article, so this reads back what it
    wrote and tries again for as long as it is worth trying.

    Whether it succeeded is not reported here. The tree is compared against its
    own starting state at the end of the run, which catches a file left changed
    however it came to be changed.
    """
    import time
    if rebuild is None:
        rebuild = path.name == "canon.md"
    for attempt in range(4):
        try:
            if path.read_bytes() != before:
                path.write_bytes(before)
            if path.read_bytes() == before:
                # Regenerated even when the file was already right. The write
                # that put it right may have been a save whose regeneration
                # failed after it, and returning early left the publishing
                # copy holding the probe: Tourism went missing from Rivermouth's
                # that way, and a stray line appeared in Norland's.
                if rebuild:
                    entities.rebuild(path.parent)
                return
        except OSError:
            pass                      # locked, most likely; worth another go
        time.sleep(0.2 * (attempt + 1))


def _raises(call, saying: str = "") -> bool:
    """Whether a call refuses, and refuses for the reason it should.

    A refusal that says the wrong thing is barely better than none: the person
    reading it has to work out what the tool actually objected to.
    """
    try:
        call()
    except ValueError as exc:
        return saying in str(exc)
    return False


def check(name: str, ok: bool, detail: str = "") -> None:
    print("  %-4s %s%s" % ("ok" if ok else "FAIL", name, f" — {detail}" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def warn(name: str, ok: bool, detail: str = "") -> None:
    """A check whose failing is noted and does not fail the run."""
    print("  %-4s %s%s" % ("ok" if ok else "warn", name, f" — {detail}" if detail and not ok else ""))
    if not ok:
        WARNINGS.append(f"{name} — {detail}" if detail else name)
