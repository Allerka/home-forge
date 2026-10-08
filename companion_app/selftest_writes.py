"""The writes, performed against World Anvil and checked against the editor's types.

This is the only file in the project that changes anything on the site, and it
is separate from the other two suites so that neither of them ever has to carry
that. `selftest.py` is local and needs no credentials. `selftest_live.py` reads.
This writes.

    companion_app/.venv/Scripts/python.exe companion_app/selftest_writes.py
    companion_app/.venv/Scripts/python.exe companion_app/selftest_writes.py --write

Without `--write` it prints what it would do, and what it would leave behind,
and exits. That is the rule for anything in this repository that can write.

**What it leaves behind, and why you have to clear it.** This tool never issues
DELETE against the API, not even to tidy up after itself, because remote content
is the only copy of some of this work and a cleanup path is the wrong thing to
have lying around. So a run leaves four objects on World Anvil:

    two articles     · Selftest Write Check One, Selftest Write Check Two
    one category     · Selftest Write Check (renamed to … Renamed)
    one timeline entry · Selftest Write Check Entry

All four are private drafts with those names in them, and all four are yours to
delete in the web interface.

Everything else is put back here: the scratch entities are removed, the
chronology markdown and its two sidecars are restored, and the manifest and
image cache go back to what they held. Pushing commits what it sent, so a run
does leave commits in the history — for folders that no longer exist by the end
of it.

Nothing is done to an article of yours. Every article-level write happens on a
scratch article this run created for the purpose, so no article's timestamp
moves and no published text is ever briefly wrong on the site.

The world's own settings are the exception, because a world cannot be created
to throw away. One field is written — the date in words, which this world does
not use — and put back in the same breath, with a check on the way out that it
went back.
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
from api import chronology, entities  # noqa: E402
from checks.aftermath import corpus_state  # noqa: E402
from checks.report import FAILURES, check, put_back  # noqa: E402

THROTTLE = 0.6                       # writes, so slower than the read suite

ONE = "Selftest Write Check One"
TWO = "Selftest Write Check Two"
CATEGORY = "Selftest Write Check"
ENTRY_TITLE = "Selftest Write Check Entry"

# The local files a run disturbs, all of them restored at the end.
SIDECARS = (HERE / "state" / "manifest.json",
            HERE / "schemas" / "_images.json",
            HERE / "state" / "chronology-overlay.json",
            HERE / "state" / "chronology-state.json",
            chronology.SOURCE)

PLAN = """This run will, on World Anvil:

  create   two articles, as private drafts        Selftest Write Check One, Two
  push     fields, icon and category to the first
  pull     that article back over the local copy
  create   one category, then rename it           Selftest Write Check
  update   one existing timeline entry, with its own values
  create   one timeline entry                     Selftest Write Check Entry
  set      your world's date-in-words, and put it back the same minute

and check every answer against the type the editor declares for it.

It leaves four objects on the site for you to delete: two articles, one
category, one timeline entry.

The world setting is the one thing of yours it writes to, because there is no
scratch world to write to instead. It is set, read back, restored, and read
back again, and the restore failing is a check of its own."""


def head() -> str:
    """The commit the repository is on, so the run can say what it added."""
    import subprocess
    done = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO,
                          capture_output=True, text=True, check=False)
    return done.stdout.strip()


def commits_since(start: str) -> list[str]:
    import subprocess
    done = subprocess.run(["git", "log", "--oneline", f"{start}..HEAD"], cwd=REPO,
                          capture_output=True, text=True, check=False)
    return [line for line in done.stdout.splitlines() if line.strip()]


class Shapes:
    """Every answer checked against the type its call site declares."""

    def __init__(self) -> None:
        self.types, self.bindings = api_contract.read(HERE / "web" / "src" / "api.ts")
        self.problems: list[str] = []
        self.done: list[str] = []

    def agrees(self, url: str, method: str, answer: dict) -> dict:
        node = next((b.node for b in self.bindings
                     if b.url == url and b.method == method), None)
        self.done.append(f"{method} {url}")
        if node is None:
            self.problems.append(f"{method} {url}: no call site in api.ts")
            return answer
        for problem in api_contract.mismatches(answer, node, self.types):
            self.problems.append(f"{method} {url}: {problem}")
        return answer


def run_job(shapes: Shapes, routes, **request) -> dict:  # noqa: ANN001
    """Start a publish job the way the page does, and wait for it to end.

    The bulk check, push and create run on the backend as jobs now, so this
    goes through the route that starts one and the one the page watches with,
    and checks both answers against the editor's types. -> the job's result."""
    shapes.agrees("/api/publish/job", "POST",
                  routes.publish_job_start(routes.JobRequest(**request)))
    ends = time.monotonic() + 120
    job = routes.publish_job()
    while job["running"] and time.monotonic() < ends:
        time.sleep(0.25)
        job = routes.publish_job()
    shapes.agrees("/api/publish/job", "GET", job)
    if job["running"]:
        check(f"the {request['kind']} job finished within two minutes", False,
              f"{job['done']} of {job['total']}")
    if job["error"]:
        check(f"the {request['kind']} job ran without raising", False, job["error"])
    return job["result"] or {}


def scratch(title: str, slug_hint: str) -> str:
    """A local entity of our own to write to, replacing any left from before."""
    from api import main as routes
    try:
        routes.delete_entity(slug_hint)
    except Exception:                                      # noqa: BLE001
        pass
    made = routes.create_entity(routes.NewEntityRequest(
        title=title, template="militaryConflict", folder="meridia/events",
        era="post-fall", category=""))
    return made["entity"]["slug"]


def main() -> int:
    writing = "--write" in sys.argv[1:]
    print("Home Forge selftest — the writes\n")
    print(PLAN)
    if not writing:
        print("\nDry run. Nothing was sent. Pass --write to perform it.")
        return 0

    wa_env.credentials()
    from api import main as routes
    from api import publish
    from checks.aftermath import forbid_homepage

    # Creating and pushing would otherwise rewrite the front page's list of
    # recent articles, which is the author's and not this run's to touch.
    forbid_homepage()

    shapes = Shapes()
    before = {path: path.read_bytes() for path in SIDECARS if path.is_file()}
    corpus = corpus_state()
    started = head()
    left_on_site: list[str] = []
    slug_one = slug_two = None
    print("\nwriting\n")

    try:
        # ---- an article of our own, created on the site -------------------
        slug_one = scratch(ONE, "selftest-write-check-one")
        made = shapes.agrees("/api/entities/{}/create", "POST",
                             routes.publish_create(slug_one,
                                                   routes.CreateRequest(title=None)))
        time.sleep(THROTTLE)
        left_on_site.append(f"article {made.get('wa_id', '?')} — {ONE}")
        check("an entity is created on the site as a private draft",
              made.get("state") == "private" and bool(made.get("wa_id")),
              str(made)[:100])

        # ---- pushing a field to it ---------------------------------------
        label = routes.get_entity(slug_one)["fields"][0]["label"]
        routes.save_entity(slug_one, routes.SaveRequest(
            fields={label: "Written by the write check, and pushed."}))
        pushed = shapes.agrees("/api/entities/{}/publish{}", "POST",
                               routes.publish_push(slug_one, force=False))
        time.sleep(THROTTLE)
        check("a field push lands and is read back as verified",
              pushed.get("verified") and pushed.get("pushed"),
              str(pushed.get("failed") or pushed.get("reason"))[:90])

        # ---- its icon and its category, which are properties not fields ---
        routes.save_frontmatter(slug_one, routes.FrontmatterRequest(
            values={"wa_icon": "fa-solid fa-crown"}))
        icon = shapes.agrees("/api/entities/{}/icon", "POST",
                             routes.icon_push(slug_one))
        time.sleep(THROTTLE)
        check("an icon push lands", icon.get("moved") and icon.get("verified"),
              str(icon)[:90])

        # ---- the check, which sends nothing -----------------------------
        run_job(shapes, routes, kind="check", slugs=[slug_one], onlyChanged=False)
        time.sleep(THROTTLE)

        # ---- the bulk push, the path the Publish page uses ----------------
        routes.save_entity(slug_one, routes.SaveRequest(
            fields={label: "Written by the write check, and pushed in bulk."}))
        bulk = run_job(shapes, routes, kind="push", slugs=[slug_one])
        time.sleep(THROTTLE)
        check("a bulk push reports what it sent",
              bulk.get("verified") and len(bulk.get("pushed") or []) == 1,
              str(bulk.get("failed"))[:90])

        # ---- the pull, which writes the site's copy over the local one ----
        routes.save_entity(slug_one, routes.SaveRequest(
            fields={label: "Local text the pull should replace."}))
        pulled = shapes.agrees("/api/entities/{}/pull", "POST",
                               routes.pull_apply(slug_one))
        time.sleep(THROTTLE)
        back = next(f for f in routes.get_entity(slug_one)["fields"]
                    if f["label"] == label)["value"]
        check("a pull puts the site's text back over the local copy",
              "pushed in bulk" in back, repr(back[:70]))

        # ---- the bulk create, on a second entity --------------------------
        slug_two = scratch(TWO, "selftest-write-check-two")
        created = run_job(shapes, routes, kind="create", slugs=[slug_two])
        time.sleep(THROTTLE)
        rows = created.get("created") or []
        if rows:
            left_on_site.append(f"article {rows[0].get('wa_id', '?')} — {TWO}")
        check("a bulk create makes the article and hands back its id",
              len(rows) == 1 and bool(rows[0].get("wa_id")),
              str(created.get("failed"))[:90])

        # ---- a category, its rename plan, and the rename ------------------
        category = shapes.agrees("/api/categories", "POST", routes.create_category(
            routes.NewCategoryRequest(title=CATEGORY, parent="")))
        time.sleep(THROTTLE)
        left_on_site.append(f"category {category.get('id', '?')} — {CATEGORY}")
        path = category["path"]
        plan = shapes.agrees("/api/categories/plan", "POST", routes.category_plan(
            routes.CategoryRenameRequest(path=path, title=CATEGORY + " Renamed",
                                         parent=None)))
        time.sleep(THROTTLE)
        check("a rename plan says what it would touch, and touches nothing",
              plan.get("moves") and plan.get("rewrites") == [],
              str(plan)[:100])
        renamed = shapes.agrees("/api/categories", "PATCH", routes.rename_category(
            routes.CategoryRenameRequest(path=path, title=CATEGORY + " Renamed",
                                         parent=None)))
        time.sleep(THROTTLE)
        check("and the rename lands", renamed.get("renamed"), str(renamed)[:90])

        # ---- filing the article into it, the other property push ----------
        routes.save_frontmatter(slug_one, routes.FrontmatterRequest(
            values={"wa_category": renamed["becomes"]}))
        filed = shapes.agrees("/api/entities/{}/category", "POST",
                              routes.category_push(slug_one))
        time.sleep(THROTTLE)
        check("a category push files the article where the file says",
              filed.get("moved") and filed.get("verified"), str(filed)[:90])

        # ---- the chronology: an overlay edit, an update, and a create -----
        live = next(e for e in chronology.survey()["entries"] if e["wa_id"])
        shapes.agrees("/api/chronology/{}", "PATCH", routes.chronology_edit(
            live["key"], routes.ChronologyEdit(title=live["title"],
                                               significance=live["significance"])))
        update = shapes.agrees("/api/chronology/{}/publish", "PATCH",
                               routes.chronology_update(live["key"]))
        time.sleep(THROTTLE)
        check("a live timeline entry takes its own values again",
              update.get("verified"), str(update.get("failed"))[:90])

        # The only entry with no wa_id is one that does not exist yet, so the
        # source file gets one added and taken away again. It is the corpus's
        # authoritative file for dates, and it is restored in the finally
        # below whatever happens here.
        text = chronology.SOURCE.read_text(encoding="utf-8")
        chronology.SOURCE.write_text(
            text.rstrip("\n")
            + "\n\n**28 Decimo, CE 1016:** " + ENTRY_TITLE
            + ". Written by the write check and removed again.\n",
            encoding="utf-8")
        fresh = next(e for e in chronology.survey()["entries"] if not e["wa_id"])
        routes.chronology_edit(fresh["key"], routes.ChronologyEdit(title=ENTRY_TITLE))
        entry = shapes.agrees("/api/chronology/{}/publish", "POST",
                              routes.chronology_publish(fresh["key"]))
        time.sleep(THROTTLE)
        left_on_site.append(f"timeline entry {entry.get('wa_id', '?')} — {ENTRY_TITLE}")
        check("a new timeline entry is created", bool(entry.get("wa_id")),
              str(entry)[:90])

        # ---- the world's own settings, written and put straight back ------
        # There is no scratch world to write to and no local copy to fall back
        # on, so this is the one write here that touches something of yours.
        # It is the date-in-words field, it is set to a sentence saying what it
        # is, and it is returned to whatever it held before — verified both
        # ways, because a restore that quietly failed would leave that sentence
        # on the site.
        from api import publish
        was = publish._world_live().get("timeCurrentDescription")
        marker = "Set by the write check and removed again."
        try:
            out = shapes.agrees("/api/world/settings", "POST",
                                routes.save_settings(routes.WorldSettingsRequest(
                                    changes={"timeCurrentDescription":
                                             {"was": was, "now": marker}})))
            time.sleep(THROTTLE)
            check("a setting is written and read back",
                  out.get("verified") and [s["key"] for s in out.get("sent") or []]
                  == ["timeCurrentDescription"], str(out.get("held"))[:90])

            stale = routes.save_settings(routes.WorldSettingsRequest(
                changes={"timeCurrentDescription":
                         {"was": "something nobody was shown", "now": "x"}}))
            time.sleep(THROTTLE)
            check("and a value that moved under the page is refused",
                  not (stale.get("sent") or []) and bool(stale.get("held")),
                  str(stale)[:90])
        finally:
            back = routes.save_settings(routes.WorldSettingsRequest(
                changes={"timeCurrentDescription": {"was": marker, "now": was}}))
            check("the world's settings are as they were found",
                  publish._world_live().get("timeCurrentDescription") == was,
                  str(back)[:90])

    finally:
        print("\nputting this machine back\n")
        for slug in (slug_one, slug_two, "selftest-write-check-one",
                     "selftest-write-check-two"):
            if slug:
                try:
                    routes.delete_entity(slug)
                except Exception:                          # noqa: BLE001
                    pass
        for path, held in before.items():
            put_back(path, held)
        # A push commits what it sent, so the scratch article is in the history
        # by the time it is deleted, and deleting it leaves the deletion staged.
        # Committing that is the other half of the push's own commit, and it is
        # the difference between a run that tidies up and one that says it did.
        import subprocess
        for folder in ("meridia/events/selftest-write-check-one",
                       "meridia/events/selftest-write-check-two"):
            tracked = subprocess.run(["git", "ls-files", "--", folder], cwd=REPO,
                                     capture_output=True, text=True, check=False)
            if not tracked.stdout.strip():
                continue
            subprocess.run(["git", "add", "-A", "--", folder], cwd=REPO, check=False)
            subprocess.run(
                ["git", "commit", "-q", "-m",
                 "Remove the write check's scratch entity\n\n"
                 "A push commits what it sent, so testing one puts the scratch\n"
                 "article in the history. This is the other half of that."],
                cwd=REPO, check=False)

    check(f"{len(shapes.done)} live writes answer as the editor declares",
          not shapes.problems, "; ".join(dict.fromkeys(shapes.problems))[:160])

    left = sorted(corpus_state() - corpus)
    check("the corpus is as it was", not left, ", ".join(left[:4]))
    moved = [p.name for p, held in before.items() if p.read_bytes() != held]
    check("and so are the files a write touches here", not moved, ", ".join(moved))

    added = commits_since(started)
    if added:
        print(f"\n{len(added)} commit(s) made by pushing, for folders now removed:")
        for line in added:
            print("   " + line)

    print("\nleft on World Anvil, for you to delete:")
    for item in left_on_site:
        print("   " + item)

    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
