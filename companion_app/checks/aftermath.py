"""What the suite itself left behind.

These checks write to the corpus: a field saved and put back, a scratch entity
created and removed, a chronology entry appended. A restore that quietly
failed is how a probe row once reached a real article, so the tree and the
sidecars are compared against the state they were found in.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from .report import check  # noqa: E402


def corpus_state() -> set[str]:
    """Which corpus files git sees as changed, right now."""
    import subprocess
    done = subprocess.run(
        ["git", "status", "--porcelain", "--", "meridia", "starverse"],
        cwd=REPO, capture_output=True, text=True, check=False,
    )
    return {line[3:] for line in done.stdout.splitlines() if line.strip()}


def the_corpus_is_as_it_was(before: set[str]) -> None:
    """Nothing the suite wrote to a real article was left there.

    Several checks can only be made against the corpus itself: writing the
    first sidebar row has to happen on a file that has no block to put it in,
    and 48 seeded stubs are the only such files there are. Each writes a probe
    and puts the file back in a `finally`.

    A `finally` is not enough. A run that dies between the two — a read that
    fails because something else on the machine has the file open, a window
    closed, a power cut — leaves the probe in an article, and the author finds
    it later as a row they did not write. One did survive that way. So the
    tree is compared against what it looked like before the suite started, and
    anything the suite added is named here rather than found by hand.
    """
    print("\nthe corpus the suite ran against")
    left = sorted(corpus_state() - before)
    check("nothing the suite wrote was left behind", not left,
          "left changed: " + ", ".join(left[:4]))


def sidecar_state() -> dict[str, bytes]:
    """The chronology's two sidecars as they stand.

    They are not in `meridia/`, and one of them is gitignored, so the corpus
    guard cannot see either. Both hold what has been pushed and what an entry
    is called, and a test that redirects the markdown but forgets these writes
    into the author's real ones. That happened: a date moved in a scratch copy
    renamed a real article's key, and nothing noticed until an unrelated check
    failed two sections later.
    """
    from api import chronology
    return {str(path): path.read_bytes()
            for path in (chronology.OVERLAY, chronology.STATE)
            if path.is_file()}


def the_sidecars_are_as_they_were(before: dict[str, bytes]) -> None:
    print("\nthe chronology's sidecars")
    moved = sorted(pathlib.Path(name).name
                   for name, held in before.items()
                   if pathlib.Path(name).read_bytes() != held)
    check("nothing the suite ran wrote to them", not moved, ", ".join(moved))


# What the suite tried to commit to the real repository, which is nothing.
ATTEMPTED: list[str] = []


def forbid_commits() -> None:
    """Stop anything the suite runs from committing to the corpus.

    One check pushed Eastmarch through the real push with nothing to send, and a
    push with nothing to send commits. So every run since the middle of
    September committed whatever the author had uncommitted in the manifest,
    and four times Eastmarch's own files, as "Publish Eastmarch". Fixing that one
    call fixes that one call; this makes the whole class refuse. A commit to a
    scratch repository, which is how committing itself is checked, goes
    through.
    """
    from api import publish

    real = publish.commit_paths

    def guarded(repo: pathlib.Path, paths: list[str], subject: str,
                body: str) -> dict:
        if pathlib.Path(repo).resolve() == REPO.resolve():
            ATTEMPTED.append(f"{subject} ({', '.join(paths)})")
            return {"committed": False, "reason": "the suite does not commit"}
        return real(repo, paths, subject, body)

    publish.commit_paths = guarded


# The real rewrite of the front page's list, kept for the one check that tests
# it against stand-ins of its own.
REAL_HOMEPAGE_AFTER = None


def forbid_homepage() -> None:
    """Stop anything the suite runs from rewriting the world's front page.

    A push, a create and a state change each rewrite the front page's list of
    recent articles once they land. The checks that drive those stand in for
    the article's own writes, not for that one, and on the server the suite
    runs with real credentials, so a deploy would have written the live front
    page. This makes the whole class answer as switched off.
    """
    global REAL_HOMEPAGE_AFTER
    from api import publish

    REAL_HOMEPAGE_AFTER = publish._homepage_after
    publish._homepage_after = lambda: {"off": True, "suite": True}


def nothing_was_committed() -> None:
    check("nothing the suite ran tried to commit to the corpus", not ATTEMPTED,
          "; ".join(ATTEMPTED[:3]))
