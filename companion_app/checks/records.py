"""The sweep that commits what no publish commits."""

from __future__ import annotations

import pathlib

from checks.report import check


def the_sweep_commits_what_publishing_does_not() -> None:
    """Real git, in a scratch repository laid out like this one.

    The sweep must take the corpus, unpublished edits included, and the app's
    records; leave the manifest to publishing, and articles to a running job;
    and commit a renamed folder whole, old path and new.
    """
    print("\ncommitting the app's records")
    import os
    import shutil
    import subprocess
    import tempfile
    from api import jobs, records

    root = pathlib.Path(tempfile.mkdtemp(prefix="selftest-records-"))
    try:
        def git(*args):
            return subprocess.run(("git", *args), cwd=str(root),
                                  capture_output=True, text=True)

        def put(rel: str, text: str) -> None:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")

        git("init", "-q")
        git("config", "user.email", "selftest@example.invalid")
        git("config", "user.name", "Selftest")
        put(".gitignore", "companion_app/schemas/*\n!companion_app/schemas/_images.json\n"
                          "!companion_app/schemas/overwritten/\n"
                          "!companion_app/schemas/overwritten/**\n")
        put(records.CHRONOLOGY[0], "# Chronology\n")
        put(records.CHRONOLOGY[1], "{}\n")
        put(records.MANIFEST, "{}\n")
        put("companion_app/schemas/_images.json", "{}\n")
        put("meridia/persons/someone/canon.md", "first\n")
        git("add", "-A")
        git("commit", "-q", "-m", "seed")

        check("with nothing changed, the sweep commits nothing",
              records.settle(["GET /api/entities"], root) is None)

        put(records.CHRONOLOGY[0], "# Chronology\n\n**1 Primo, CE 1:** A day.\n")
        put(records.CHRONOLOGY[1], '{"titles": {"1-Primo-1": "A day"}}\n')
        put("companion_app/schemas/_images.json", '{"1": "url"}\n')
        put("companion_app/schemas/overwritten/abc-1.json", "{}\n")
        put("companion_app/schemas/articles/abc.json", "{}\n")
        put(records.MANIFEST, '{"someone": {}}\n')
        put("meridia/persons/someone/canon.md", "an edit not yet published\n")

        out = records.settle(["PATCH /api/chronology/1-Primo-1"], root) or {}
        held = git("show", "--name-only", "--format=%s%n%b", "HEAD").stdout
        check("the sweep commits the chronology and the records", out.get("committed")
              and records.CHRONOLOGY[0] in held and records.CHRONOLOGY[1] in held
              and "companion_app/schemas/_images.json" in held
              and "companion_app/schemas/overwritten/abc-1.json" in held, held)
        check("its message names the article first, then the rest, and the request",
              held.startswith("Record someone, the chronology, ")
              and "PATCH /api/chronology/1-Primo-1" in held, held[:120])
        check("an ignored cache stays out of it",
              "schemas/articles" not in held, held)
        check("an article's unpublished edit is committed with it",
              "meridia/persons/someone/canon.md" in held, held)
        check("the manifest is left for a publish to commit with its article",
              records.MANIFEST not in held, held)

        # A publish job commits each article it writes under its own name.
        real = jobs.current
        jobs.current = lambda: {"running": True}
        try:
            put("meridia/persons/someone/canon.md", "a pull is writing this\n")
            put(records.CHRONOLOGY[1], '{"titles": {}}\n')
            records.settle(["PATCH /api/chronology/1-Primo-1"], root)
        finally:
            jobs.current = real
        held = git("show", "--name-only", "--format=%s", "HEAD").stdout
        check("while a job runs, the records are swept and the articles left to it",
              records.CHRONOLOGY[1] in held
              and "meridia/persons/someone/canon.md" not in held, held)

        git("commit", "-q", "-am", "the rest")
        (root / "meridia/persons/someone").rename(root / "meridia/persons/someone-else")
        put(records.MANIFEST, '{"someone-else": {}}\n')
        records.touch("Rename someone to someone-else", "meridia/persons/someone",
                      "meridia/persons/someone-else", records.MANIFEST)
        out = records.settle(["PATCH /api/entities/someone"], root) or {}
        held = git("show", "--no-renames", "--name-status", "--format=%s", "HEAD").stdout
        check("a rename is committed whole: the old path goes, the new one comes",
              out.get("committed") and "D\tmeridia/persons/someone/canon.md" in held
              and "meridia/persons/someone-else/canon.md" in held
              and records.MANIFEST in held, held)
        check("under the description the request gave it",
              held.startswith("Rename someone to someone-else\n"), held[:60])
        check("and leaves nothing behind",
              not git("status", "--porcelain").stdout.strip(),
              git("status", "--porcelain").stdout)
    finally:
        shutil.rmtree(root, onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))
