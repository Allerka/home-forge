"""The three reads that need World Anvil, checked against the editor's types.

`selftest.py` is local and needs no credentials, which is what makes it safe to
run at any time. Three of the editor's reads cannot be checked there, because
each one fetches the live article: the article's own view, what a push would
send, and what a pull would bring back. They are named in that suite as
unchecked rather than skipped quietly, and this is where they are checked.

    companion_app/.venv/Scripts/python.exe companion_app/selftest_live.py
    companion_app/.venv/Scripts/python.exe companion_app/selftest_live.py --all

A handful of entities by default, chosen to differ from each other so the
shapes differ with them. `--all` asks about every tracked entity, which is
three requests each and takes a while.

**Read-only.** Only GET handlers are called, so nothing is created, changed or
deleted on World Anvil. Two local files are written as a side effect of reading
— the manifest records an article it has just proved unchanged, and the image
cache fills in — and both are put back before this exits, so a shape check
leaves no state behind it.
"""

from __future__ import annotations

import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from checks import api_contract  # noqa: E402
from wa import env as wa_env  # noqa: E402
from api import entities  # noqa: E402
from checks.aftermath import corpus_state  # noqa: E402
from checks.report import FAILURES, check, put_back  # noqa: E402

# Reads are cheaper than writes and this is not a loop that changes anything,
# but it is still somebody else's server.
THROTTLE = 0.4

# What each read costs locally, and has to be handed back.
CACHES = (HERE / "state" / "manifest.json",
          HERE / "schemas" / "_images.json")

# Members a read of a live article cannot carry, and where each one comes from
# instead. Without this the coverage report names the same seven every run and
# stops being read, which is how a member that really did go missing hides.
ELSEWHERE = {
    "pushed": "a push", "failed": "a push or a pull", "verified": "a push",
    "commit": "a push or a pull", "forced": "a forced push",
    "keptCopy": "a forced push", "pulled": "a pull", "kept": "a pull",
    "reason": "an entity not on World Anvil, and all 148 of these are on it",
}


def sample(everything: bool) -> list[str]:
    """Which entities to ask about.

    Entities that differ, so the shapes differ with them. The longest article
    carries sidebar links and a filled panel; the shortest is a stub whose
    fields are mostly absent; one that has changed since its last push is the
    only kind that fills in what a push would send, which is half of what
    PublishStatus declares. A type is only proved by a response that reaches it.
    """
    tracked = [e for e in entities.listing() if e.wa_id]
    if everything:
        return [e.slug for e in tracked]
    by_size = sorted(tracked, key=lambda e: e.words)
    picked = [by_size[-1], by_size[0], by_size[len(by_size) // 2]]

    from api import publish
    changed = publish.candidates(True)["slugs"]
    if changed:
        picked.append(next(e for e in tracked if e.slug == changed[0]))

    # And a person, because the parent links only exist on those and half the
    # corpus's people have them. Without one, `relatives` arrives empty every
    # run and the coverage report cannot tell that from a field that has gone.
    person = next((e for e in tracked if e.folder.endswith("/persons")), None)
    if person:
        picked.append(person)
    return list(dict.fromkeys(e.slug for e in picked))


def main() -> int:
    everything = "--all" in sys.argv[1:]
    print("Home Forge selftest — the reads that need World Anvil")

    wa_env.credentials()          # exits with what is missing, never prints it
    from api import main as routes

    types, bindings = api_contract.read(HERE / "web" / "src" / "api.ts")
    reads = {
        "/api/entities/{}/live": routes.entity_live,
        "/api/entities/{}/publish": routes.publish_status,
        "/api/entities/{}/pull": routes.pull_status,
    }
    missing = [url for url in reads
               if not any(b.url == url and b.method == "GET" for b in bindings)]
    check("every read checked here is one the editor makes", not missing,
          ", ".join(missing))

    slugs = sample(everything)
    before = {path: path.read_bytes() for path in CACHES if path.is_file()}
    corpus = corpus_state()
    print(f"\n{len(slugs)} entit{'y' if len(slugs) == 1 else 'ies'}: "
          + ", ".join(slugs[:6]) + (", …" if len(slugs) > 6 else ""))

    try:
        for url, call in reads.items():
            node = next(b.node for b in bindings
                        if b.url == url and b.method == "GET")
            problems: list[str] = []
            asked = 0
            present: set[str] = set()
            filled: set[str] = set()
            unreachable: list[str] = []
            for slug in slugs:
                try:
                    answer = call(slug)
                except Exception as exc:                    # noqa: BLE001
                    # A site that did not answer has told us nothing about the
                    # shape it answers in, so it is not counted against the
                    # contract. Reported, though: a run that reached nothing
                    # proves nothing either, and passing quietly would say the
                    # opposite.
                    if "could not be reached" in str(exc):
                        unreachable.append(slug)
                    else:
                        problems.append(f"{slug}: {type(exc).__name__}: {exc}"[:90])
                    continue
                finally:
                    time.sleep(THROTTLE)
                asked += 1
                present.update(answer)
                filled.update(k for k, v in answer.items() if v not in (None, [], {}))
                for problem in api_contract.mismatches(answer, node, types):
                    problems.append(f"{slug}: {problem}")
                # One entity before the rest of them, as the rules for this
                # repository ask of anything that talks to the site.
                if asked == 1 and problems:
                    break
            check(f"{url} answers as declared, {asked} asked",
                  not problems, "; ".join(dict.fromkeys(problems))[:160])
            if unreachable:
                check(f"{url} was answered at all", bool(asked),
                      "World Anvil answered none of them")
                print("       not asked, the site did not answer: "
                      + ", ".join(unreachable))

            # What the run did not see it has not proved. Every member of these
            # types but a handful is optional, so a member the backend renamed
            # reads exactly like one these articles happen not to carry, and
            # the check above passes either way.
            #
            # Absent is the worrying one. A member that arrives empty is a
            # member the backend still knows the name of; a member that never
            # arrives at all is either rare or gone, and this cannot tell which.
            declared = api_contract.members(node, types)
            never = [m.name for m in declared if m.name not in present]
            empty = [m.name for m in declared
                     if m.name in present and m.name not in filled]
            print("       %d of %d members present, %d carried a value"
                  % (len(present & {m.name for m in declared}), len(declared),
                     len(filled & {m.name for m in declared})))
            expected = [n for n in never if n in ELSEWHERE]
            unexplained = [n for n in never if n not in ELSEWHERE]
            if unexplained:
                print("       never arrived: " + ", ".join(unexplained))
            if expected:
                print("       only sent by: "
                      + "; ".join(f"{n} — {ELSEWHERE[n]}" for n in expected))
            if empty:
                print("       arrived empty: " + ", ".join(empty))
    finally:
        for path, held in before.items():
            put_back(path, held)

    left = sorted(corpus_state() - corpus)
    check("nothing was left changed in the corpus", not left, ", ".join(left[:4]))
    still = [p.name for p, held in before.items() if p.read_bytes() != held]
    check("and the caches these reads fill are back as they were", not still,
          ", ".join(still))

    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
