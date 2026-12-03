"""What a push sends, what it commits, and what it refuses to do.

The manifest hash has to cover everything a push can send, which is more than
the text in the file: the composed sidebar and the rows naming other articles
go too. Both were once left out, and the effect was an entity that read as
unchanged and was never sent.
"""

from __future__ import annotations

import collections
import json
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check, pick, put_back, stand_in, warn  # noqa: E402

# The articles these checks name, or others of the same kind once the
# author has renamed or removed one. See `stand_in`.
EASTMARCH = stand_in("eastmarch", "organization")
SOUTHMERE = stand_in("southmere", "organization")
NORLAND = stand_in("norland", "organization")
SUNHOLD = stand_in("sunhold", "organization")
WESTERRA = stand_in("westerra", "organization")
RIVERMOUTH = stand_in("rivermouth", "settlement")
ALI_BELCOURT = stand_in("ali-belcourt", "person")



def manifest_round_trips() -> None:
    print("\nmanifest")
    from wa import manifest as wa_manifest

    rows = wa_manifest.load()
    check("the manifest loads", isinstance(rows, dict) and rows, f"{len(rows)} entries")

    tracked = [e for e in entities.listing() if e.wa_id]
    missing = [e.slug for e in tracked if e.slug not in rows]
    warn("every tracked entity is recorded", not missing,
          f"{len(missing)} missing: {', '.join(missing[:4])}")

    path = entities.find(tracked[0].slug)
    first = wa_manifest.describe(path)
    again = wa_manifest.describe(path)
    check("describing an entity twice gives the same hash",
          first["hash"] == again["hash"])
    check("the hash changes when a field does",
          wa_manifest.content_hash({"history": "alpha"})
          != wa_manifest.content_hash({"history": "beta"}))
    check("the hash ignores the order keys come in",
          wa_manifest.content_hash({"a": "one", "b": "two"})
          == wa_manifest.content_hash({"b": "two", "a": "one"}))
    # Whitespace around a list tag renders identically, so it must not read as
    # a change and send a field nothing actually edited.
    check("the hash ignores whitespace a list tag cannot hold",
          wa_manifest.content_hash({"a": "[ul] [li]x[/li] [/ul]"})
          == wa_manifest.content_hash({"a": "[ul][li]x[/li][/ul]"}))


def the_hash_covers_what_a_push_sends() -> None:
    """A change a push would send has to move the manifest hash.

    It did not, for two kinds of change: a row that composes into the sidebar
    panel, and a row naming another article. Both are worked out rather than
    read from the file, and both were left out. The entity then read as
    unchanged, so Publish All skipped it and the push that would have committed
    it never ran.
    """
    print("\nthe manifest hash")
    from wa import manifest as wa_manifest
    from wa import sidebar as wa_sidebar

    path = entities.find(ALI_BELCOURT)
    before = path.read_bytes()
    rows = wa_sidebar.sidebar_rows(path)
    was = wa_manifest.describe(path)["hash"]

    # An article property is not a template field and is just as publishable,
    # so the hash has to move for it too. The icon did not, so changing one
    # left the entity reading as unchanged and Publish All skipped it.
    icon_path = entities.find(RIVERMOUTH)
    icon_was = wa_manifest.describe(icon_path)["hash"]
    icon_front = icon_path.read_bytes()
    # Whatever the icon is, the probe differs from it, so a run that was killed
    # before its restore cannot leave a value that makes this pass by accident.
    held = entities.detail(RIVERMOUTH)["frontmatter"].get("wa_icon", "")
    try:
        entities.set_frontmatter(RIVERMOUTH, {"wa_icon": held + " ra-probe"})
        check("changing the icon moves the hash",
              wa_manifest.describe(icon_path)["hash"] != icon_was)
    finally:
        put_back(icon_path, icon_front)
        entities.rebuild(icon_path.parent)
    check("and putting it back settles it",
          wa_manifest.describe(icon_path)["hash"] == icon_was
          and icon_path.read_bytes() == icon_front)

    try:
        entities.rewrite_sidebar(ALI_BELCOURT, [
            {"label": label, "value": value} for label, value in rows
        ] + [{"label": "Symbol", "value": "A selftest probe"}])
        check("a row composed into the panel moves the hash",
              wa_manifest.describe(path)["hash"] != was)

        entities.rewrite_sidebar(ALI_BELCOURT, [
            {"label": ("Species" if label == "Ethnicity" else label), "value": value}
            for label, value in rows
        ])
        check("and so does a row naming another article",
              wa_manifest.describe(path)["hash"] != was)
    finally:
        put_back(path, before)
    check("and the file is left as it was", path.read_bytes() == before)
    check("the hash is back where it started",
          wa_manifest.describe(path)["hash"] == was)


def bootstrap_guards_hold() -> None:
    """The rules that stop the seeder writing a second copy of an article."""
    print("\nbootstrap")
    from wa import bootstrap as B

    check("a title becomes a folder name",
          B.slugify("Shen'Da-o’s Temple!") == "shenda-os-temple",
          B.slugify("Shen'Da-o’s Temple!"))

    unmapped = [t for t in B.FOLDERS.values() if not (REPO / t).is_dir()]
    warn("every mapped folder exists", not unmapped, ", ".join(unmapped))

    check("a species the author placed goes where they put it",
          B.destination({"templateType": "species", "title": "Basilisk"})
          == "starverse/dark-host")
    check("a faith goes to religions, not organizations",
          B.destination({"templateType": "organization", "title": "Upliftism"})
          == "meridia/religions")
    check("a story goes to the Starverse unless it is set on Meridia",
          (B.destination({"templateType": "prose", "title": "Ghosts of the Galaxy"}),
           B.destination({"templateType": "prose",
                          "title": "The Horror Beneath the Waves, Part 2"}))
          == ("starverse/stories", "meridia/stories"))

    plan, skipped = B.build_plan()
    reasons = dict(skipped)
    claimed = [why for why in reasons.values() if why.startswith("already held by")]
    check("articles a canon.md already claims are skipped", claimed,
          f"{len(claimed)} skipped as already held")

    # The guard that matters: nothing planned may land on an entity that exists.
    existing = {p.parent.name for p in entities.canon_paths()}
    collisions = [i["slug"] for i in plan if i["slug"] in existing]
    check("nothing planned would overwrite an entity", not collisions,
          ", ".join(collisions[:4]))

    tracked = {e.wa_id for e in entities.listing() if e.wa_id}
    duplicates = [i["title"] for i in plan if i["id"] in tracked]
    check("nothing planned re-seeds a tracked article", not duplicates,
          ", ".join(duplicates[:4]))

    check("World Anvil's own onboarding articles are left alone",
          any(why == "World Anvil onboarding article" for why in reasons.values()))

    known = set(B.KNOWN_TAGS)
    check("the converter's tags are all known to the seeder",
          {"h1", "/h1", "ol", "/ol"} <= known,
          str(sorted({"h1", "/h1", "ol", "/ol"} - known)))


def what_a_push_would_send() -> None:
    """The payload assembled locally, without asking World Anvil anything."""
    print("\npush payloads")
    from wa import sidebar as wa_sidebar
    from wa import push as wa_push

    # Any nation with a history, a culture and a currency: Eastmarch was named,
    # and the check was the author's to break by emptying one.
    def wanted(e) -> bool:  # noqa: ANN001
        return {"history", "culture", "currency"} <= set(
            wa_push.local_fields(entities.find(e.slug)))

    nation = pick("send a body field and a sidebar value from", wanted,
                  template="organization")
    if nation:
        fields = wa_push.local_fields(entities.find(nation.slug))
        check("a push carries the body fields", "history" in fields and "culture" in fields,
              ", ".join(sorted(fields)[:6]))
        check("and the short sidebar values", "currency" in fields, nation.slug)
        linked = {f.key for f in wa_templates.sidebar_links("organization").values()}
        check("and never a link field as text", not (set(fields) & linked),
              ", ".join(sorted(set(fields) & linked)))

    # A value the drop-down does not offer must not reach the payload at all.
    # Written for the purpose, since what the Nightshades hold is the author's.
    severity, _, _ = wa_sidebar.choice_problem("formation", "veterancy", "Not On The List")
    with tempfile.TemporaryDirectory() as scratch:
        made = pathlib.Path(scratch) / "selftest-unit" / "canon.md"
        made.parent.mkdir()

        def plan_with(value: str) -> dict:
            made.write_text("---\nentity: selftest-unit\nwa_template: formation\n---\n\n"
                            "# Selftest Unit\n\n## Vital Statistics\n\n"
                            f"- **Assumed Veterancy:** {value}\n", encoding="utf-8")
            return wa_sidebar.sidebar_plan(made, "formation")["text"]

        offered, refused = plan_with("Veteran"), plan_with("Not On The List")
    check("a refused drop-down value never reaches a payload",
          severity == "refuse" and "veterancy" not in refused
          and offered.get("veterancy") == "Veteran",
          f"{refused.get('veterancy')!r}, {offered.get('veterancy')!r}")

    check("normalise collapses only what renders the same",
          wa_push.normalise("a  b") == "a b"
          and wa_push.normalise("[ul] [li]x[/li] [/ul]") == "[ul][li]x[/li][/ul]")

    # Counting and sending are one function. They were two lists, and the count
    # fell behind twice: an icon change, then a category change, each reported
    # as nothing to publish by the page that publishes several at once.
    from api import publish as publish_module
    everything = {
        "tracked": True, "conflict": None,
        "changed": [{"key": "history", "local": 9, "remote": 4}],
        "sidebarLinks": [{"key": "leader", "differs": True,
                          "target": {"id": "abc", "title": "A Ruler"}}],
        "sidebarPanel": {"key": "sidepanelcontenttop", "text": "[b]Symbol:[/b] x",
                         "differs": True, "safe": True, "clear": ["sidebarcontent"]},
        "metadata": [{"key": "icon", "label": "icon", "payload": "fa-solid fa-city"},
                     {"key": "category", "label": "category",
                      "payload": {"id": "def"}}],
    }
    sending = publish_module._payload(everything)
    check("every kind of change reaches the payload",
          set(sending) == {"history", "leader", "sidepanelcontenttop",
                           "sidebarcontent", "icon", "category"},
          ", ".join(sorted(sending)))
    check("and the count is that payload, not a list beside it",
          publish_module._pending(everything) == len(sending),
          f"{publish_module._pending(everything)} counted, {len(sending)} sent")

    # `all` of nothing is true, and a bulk run where every entity failed
    # headed itself "all verified on the site" because of it.
    was_push = publish_module.push
    try:
        publish_module.push = lambda slug, **kw: (_ for _ in ()).throw(
            publish_module.PublishError("no"))
        ruined = publish_module.push_all([EASTMARCH, SOUTHMERE])
    finally:
        publish_module.push = was_push
    check("a bulk run that pushed nothing is not reported as verified",
          ruined["verified"] is False and len(ruined["failed"]) == 2,
          str(ruined["verified"]))
    check("a conflict is counted as nothing to send, since a push refuses it",
          publish_module._pending({**everything, "conflict": {"cached": "a", "live": "b"}}) == 0)

    # A conflict refuses by default and goes through only when asked. Both
    # calls are replaced, so this asks World Anvil nothing.
    from api import publish as publish_module
    conflicted = {"tracked": True, "wa_id": "none", "changed": [], "sidebarLinks": [],
                  "sidebarPanel": None,
                  "conflict": {"cached": "then", "live": "now"}}
    was = publish_module.status, publish_module.record, publish_module._keep_a_copy
    try:
        publish_module.status = lambda slug: conflicted
        publish_module.record = lambda slug: None
        publish_module._keep_a_copy = lambda wa_id: "schemas/overwritten/probe.json"
        try:
            publish_module.push(EASTMARCH)
            check("a conflict refuses a push", False, "it went through")
        except publish_module.PublishError:
            check("a conflict refuses a push", True)
        sent = publish_module.push(EASTMARCH, commit=False, force=True)
        check("forcing goes through and keeps a copy",
              sent["forced"] and sent["keptCopy"].startswith("schemas/overwritten/"),
              str(sent.get("keptCopy")))
    finally:
        publish_module.status, publish_module.record, publish_module._keep_a_copy = was

    # A check that finds everything matching settles the manifest itself. An
    # entity whose hash drifted while its text stayed the same as the site's
    # had no way out of the changed mark: the check reported nothing to send,
    # so no button appeared, so nothing ever recorded it. Konrad Kettering sat
    # that way, his manifest row hashed from a file that was empty when it was
    # written.
    settled = {"tracked": True, "conflict": None, "changed": [],
               "sidebarLinks": [], "sidebarPanel": None, "metadata": []}
    check("a plan with nothing pending sends nothing",
          publish_module._payload(settled) == {})
    check("and is owed nothing, so a reading records it",
          not publish_module._owed(settled))
    # A category the world does not have yet cannot be sent, and recording the
    # article as matching hid the move from every quick check after the
    # category was made.
    unmade = {**settled, "metadata": [{"key": "category", "label": "Category",
                                       "local": "Nowhere / Yet", "live": "Somewhere",
                                       "problem": "World Anvil has no category"}]}
    check("a category not yet made sends nothing, and is still owed",
          publish_module._payload(unmade) == {} and publish_module._owed(unmade))

    # A push records the file whatever it sent, so the manifest row has to say
    # when the category stayed behind. Built from scratch files: a canon file
    # naming a category and a saved copy filed elsewhere, or nowhere real.
    known_paths = publish_module._category_by_path()
    if len(known_paths) >= 2:
        (here, here_row), (_, there_row) = sorted(known_paths.items())[:2]
        module = publish_module._push_module()
        was_cache = module.CACHE
        with tempfile.TemporaryDirectory() as tmp:
            scratch = pathlib.Path(tmp)
            canon = scratch / "canon.md"
            module.CACHE = scratch
            try:
                def owed(local: str, live_id: str) -> bool:
                    canon.write_text(f"---\nwa_category: {local}\n---\n", encoding="utf-8")
                    (scratch / "probe.json").write_text(
                        json.dumps({"category": {"id": live_id}}), encoding="utf-8")
                    return publish_module._category_owed("probe", canon)
                check("a push leaves a category owed when the site files it elsewhere",
                      owed(here, there_row["id"])
                      and owed("Nowhere / Made / Yet", here_row["id"])
                      and not owed(here, here_row["id"]))
            finally:
                module.CACHE = was_cache

    # A push with nothing to send still folds the file into the manifest. An
    # edit landing on something the site already holds sends nothing, and
    # without this the entity reads as locally changed for good: the push has
    # no work to do, so it never clears the mark. Both calls are replaced, so
    # this asks World Anvil nothing.
    from api import publish
    recorded: list[str] = []
    was = publish.status, publish.record
    try:
        publish.status = lambda slug: {"tracked": True, "wa_id": "none",
                                       "changed": [], "conflict": None,
                                       "sidebarLinks": [], "sidebarPanel": None}
        publish.record = recorded.append
        # Without commit=False this committed Eastmarch and the manifest for
        # real on every run, since a push with nothing to send commits.
        sent = publish.push(EASTMARCH, commit=False)
    finally:
        publish.status, publish.record = was
    check("a push with nothing to send still records the entity",
          recorded == [EASTMARCH] and sent["pushed"] == [], str(recorded))

    # What a reading records has no publish behind it to commit it, so it asks
    # the sweep. Left out, Aldwin I's row sat uncommitted on the server and
    # every deploy was refused. record, touch and nudge are all replaced, so
    # nothing is written or committed.
    from api import records
    from wa import manifest as wa_manifest
    asked: list[tuple] = []
    nudged: list[str] = []
    was = publish.record, records.touch, records.nudge
    try:
        publish.record = lambda slug: None
        records.touch = lambda done, *paths: asked.append((done, *paths))
        records.nudge = nudged.append
        publish._record_as_read(EASTMARCH)
    finally:
        publish.record, records.touch, records.nudge = was
    check("what a reading records is committed with the manifest",
          len(asked) == 1 and asked[0][1:] == (wa_manifest.MANIFEST,)
          and "matching World Anvil" in asked[0][0] and len(nudged) == 1, str(asked))

    from api import chronology
    ranged = {"key": "1-Primo-1", "year": 277, "month": "Tertio", "day_start": 8,
              "day_end": 10, "title": "T", "body": "text", "significance": 2}
    payload = chronology.payload_for(ranged)
    check("a dated range carries its own ending date",
          payload.get("endingDay") == 10 and payload.get("displayRange") is True,
          str({k: payload.get(k) for k in ("endingDay", "displayRange")}))
    single = chronology.payload_for({**ranged, "day_end": None})
    check("a single day carries no range", "endingDay" not in single)


def publishing_commits_its_own_files() -> None:
    """The commit a push makes, exercised on a scratch repository.

    Real git, in a temporary directory: the corpus is never touched, and the
    thing being checked is that the commit takes the paths it was given and
    leaves everything else exactly where it was.
    """
    print("\ncommitting a push")
    import os
    import shutil
    import subprocess
    import tempfile
    from api import publish

    root = pathlib.Path(tempfile.mkdtemp(prefix="selftest-git-"))
    try:
        def git(*args):
            return subprocess.run(("git", *args), cwd=str(root),
                                  capture_output=True, text=True)

        git("init", "-q")
        git("config", "user.email", "selftest@example.invalid")
        git("config", "user.name", "Selftest")
        (root / "entity").mkdir()
        (root / "entity" / "canon.md").write_text("first\n", encoding="utf-8")
        (root / "elsewhere.md").write_text("untouched\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "seed")

        out = publish.commit_paths(root, ["entity"], "Publish Thing", "Fields sent: none")
        check("a push with no file change commits nothing",
              not out["committed"] and out["reason"] == "nothing to commit", str(out))

        # The push writes the entity's files; something unrelated is in flight
        # beside it, staged, which the commit must not carry off.
        (root / "entity" / "canon.md").write_text("second\n", encoding="utf-8")
        (root / "entity" / "wa-article.bbcode").write_text("[b]x[/b]\n", encoding="utf-8")
        (root / "elsewhere.md").write_text("half-written\n", encoding="utf-8")
        git("add", "elsewhere.md")

        out = publish.commit_paths(root, ["entity"], "Publish Thing", "Fields sent: content")
        check("a push commits the entity's files", out["committed"] and out["sha"], str(out))

        held = git("show", "--name-only", "--format=%s%n%b", "HEAD").stdout
        check("the commit names what was sent",
              "Publish Thing" in held and "Fields sent: content" in held, held[:60])
        check("it carries the file written beside canon",
              "entity/canon.md" in held and "entity/wa-article.bbcode" in held, held)
        check("and nothing that was in flight elsewhere",
              "elsewhere.md" not in held, held)
        still = git("status", "--porcelain").stdout
        check("work staged elsewhere is left staged",
              still.strip().startswith("M "), repr(still))

        # An untracked file is what a newly created entity looks like.
        (root / "fresh").mkdir()
        (root / "fresh" / "canon.md").write_text("new\n", encoding="utf-8")
        out = publish.commit_paths(root, ["fresh"], "Publish Fresh", "Fields sent: content")
        check("a new entity's folder is committed too",
              out["committed"] and "fresh/canon.md" in
              git("show", "--name-only", "--format=", "HEAD").stdout, str(out))
    finally:
        # Windows holds the pack files read-only; git's own objects need it.
        shutil.rmtree(root, onerror=lambda f, p, _: (os.chmod(p, 0o700), f(p)))


def every_write_reads_itself_back() -> None:
    """Anything sent to World Anvil is read back into what this tool holds.

    The cached article is what a check compares timestamps against, so a write
    that does not refresh it makes the tool's own edit look like somebody
    editing on the site: sending an icon did that, and the next check reported
    the site as newer and refused to push over it. The manifest is the other
    half — an entity whose row is not updated goes on reading as changed.

    Read off the source rather than run, because running means writing to the
    live world. Crude, and it catches the thing it is for: a write path added
    later that forgets.
    """
    print("\nevery write reads itself back")
    import re

    source = (HERE / "api" / "publish.py").read_text(encoding="utf-8")
    bodies = {}
    for match in re.finditer(r"\ndef ([a-z_]+)\(.*?(?=\ndef |\Z)",
                             source, re.S):
        bodies[match.group(1)] = match.group(0)

    # `_world_patch` counts as a send wherever it is called, so pulling the
    # request out into a helper does not take its callers out of this check.
    sends = re.compile(r"module\.patch\(|requests\.(put|patch|delete)\(|\.patch_history\("
                       r"|_world_patch[,)(]")
    # `remember_category` records the one category a write made or moved,
    # `remember_redirect` the article one opens, `remember_state` whether it
    # is public, and `forget_category` one deleted, where
    # `refetch_categories` re-reads them all.
    refreshes = re.compile(r"_cache\(|refetch_categories\(|remember_category\("
                           r"|remember_redirect\(|remember_state\(|remember_moved\("
                           r"|forget_category\("
                           r"|chronology\.remember\(|wa_images\.catalogue_save\(")

    # Writes with nothing local to refresh, each for a stated reason.
    excused = {
        "update_history": "a chronology entry has no local copy but the "
                          "markdown that owns it, which the author wrote",
        "_category_settles": "reads only; the write it confirms belongs to "
                             "its caller",
        "push_world": "the world's local copy is the three files it just sent, "
                      "and it reads the world back to verify before returning",
        "_world_patch": "the request itself; what to refresh afterwards is its "
                        "caller's to know",
        "save_settings": "a setting has no local copy at all, which is why it "
                         "reads the world before writing and again after",
        "refresh_homepage": "the front page's list is built from the site's own "
                            "article list and has no local copy; it reads the "
                            "world back after writing",
        "set_homepage": "empties the block the list leaves, which has no local "
                        "copy, and reads the world back to confirm it",
        "link_pins": "a map pin has no local copy; each link is read back from "
                     "the pin itself before it is called linked",
        "create_pin": "a map pin has no local copy; the new pin is read back, "
                      "and its link goes through link_pins",
        "update_pin": "a map pin has no local copy; every change is read back "
                      "from the pin itself",
    }

    missing = [name for name, body in bodies.items()
               if sends.search(body) and not refreshes.search(body)
               and name not in excused]
    check("every write to World Anvil refreshes what this tool holds",
          not missing, ", ".join(sorted(missing)))

    wrote = sorted(name for name, body in bodies.items() if sends.search(body))
    check(f"and there are {len(wrote)} of them, each accounted for",
          len(wrote) >= 6, ", ".join(wrote))


def reading_back_holds() -> None:
    """Taking World Anvil's copy into the files, without asking it for one."""
    print("\npulling from World Anvil")
    from api import main, publish
    from wa import sidebar as wa_sidebar

    paths = {(route.path, verb) for route in main.app.routes
             for verb in getattr(route, "methods", ())}
    check("the pull is reachable both ways",
          {("/api/entities/{slug}/pull", "GET"),
           ("/api/entities/{slug}/pull", "POST")} <= paths)

    # A pull writes a field by the label its template gives it. Two labels
    # sharing a key would write the same World Anvil field into two places in
    # the file, and the next push would send whichever the reader met first.
    doubled = []
    for template in wa_templates.registry():
        for group in (wa_templates.publishable(template),
                      {**wa_templates.publishable_header(template),
                       **wa_templates.publishable_sidebar(template)}):
            seen = collections.Counter(group.values())
            doubled += [f"{template}.{k}" for k, n in seen.items() if n > 1]
    check("no template gives one field two labels", not doubled,
          ", ".join(doubled[:4]))

    # The round trip that matters: a row written under the template's own label
    # has to resolve back to the field it came from, or the pull writes rows the
    # next push cannot send.
    lost = []
    for template in wa_templates.registry():
        available = wa_templates.publishable_sidebar(template)
        for label, key in available.items():
            if wa_sidebar._match_key(label, available) != key:
                lost.append(f"{template}.{key}")
    check("every row a pull writes resolves back to its own field", not lost,
          ", ".join(lost[:4]))

    check("a label spelt another way still finds its row",
          publish._loose("Location under") == publish._loose("Location Under"))

    # The open blocks hold rows this tool composed. Reading one back would put a
    # second copy of the Vital Statistics into the file as prose.
    composed, _ = wa_sidebar.compose_panel(
        [("Population", "8 million"), ("Symbol", "A tree")], "organization")
    check("a composed sidebar block is recognised as ours",
          wa_sidebar.panel_is_composed(composed), composed[:40])

    # A field World Anvil holds empty is never written over local text. Checked
    # against the code that would do the writing, with the network stood in for.
    slug = RIVERMOUTH
    path = entities.find(slug)
    before = path.read_bytes()
    plan = {"slug": slug, "tracked": True, "wa_id": "x", "sections": [], "rows": [],
            "metadata": [], "blank": [{"key": "content", "label": "Article Content",
                                       "kind": "section", "local": 900}],
            "composed": [], "uncommitted": []}
    was_status, was_record, was_module = (
        publish.pull_status, publish.record, publish._push_module)
    with tempfile.TemporaryDirectory() as scratch:
        try:
            publish.pull_status = lambda _slug: plan
            publish.record = lambda _slug: None
            publish._push_module = lambda: _StandIn(pathlib.Path(scratch))
            result = publish.pull(slug, commit=False)
        finally:
            publish.pull_status, publish.record, publish._push_module = (
                was_status, was_record, was_module)
    check("a field the site holds empty is left alone",
          result["pulled"] == [] and path.read_bytes() == before)


def the_two_directions_agree() -> None:
    """A pull is a push read backwards, so they have to mean the same fields.

    Nothing here asks World Anvil anything: both directions are built from the
    template and the file, and it is that pairing which has to hold.
    """
    print("\nthe two directions agree")
    from wa import push as wa_push

    crooked, unwritable = [], []
    for template in sorted(wa_templates.registry()):
        body = wa_templates.publishable(template)
        short = {**wa_templates.publishable_header(template),
                 **wa_templates.publishable_sidebar(template)}

        # The same key must not be reachable as both prose and a short value,
        # or the two directions would write it to two different places.
        both = set(body.values()) & set(short.values())
        crooked += [f"{template}.{key}" for key in both]

        # Everything a pull can write back as prose is a section the writer can
        # find or make; the label is the only handle it has.
        order = list(wa_templates.publishable(template))
        unwritable += [f"{template}.{label}" for label in body
                       if label not in order]

    check("no field is both prose and a short value", not crooked,
          ", ".join(crooked[:4]))
    check("every section a pull would write is one the writer can place",
          not unwritable, ", ".join(unwritable[:4]))

    # Per entity: what the file offers a push is what a pull would compare
    # against, key for key. They read the same two maps, and this is what says
    # so for every article rather than for the one that prompted the question.
    adrift = []
    for entity in entities.listing():
        path = entities.find(entity.slug)
        mine = set(wa_push.local_fields(path))
        known = set(wa_templates.publishable(entity.template).values())
        known |= set(wa_templates.publishable_header(entity.template).values())
        known |= set(wa_templates.publishable_sidebar(entity.template).values())
        if not mine <= known:
            adrift.append(f"{entity.slug}: {sorted(mine - known)[:2]}")
    warn(f"every entity's fields are ones both directions know, {len(entities.listing())} of them",
          not adrift, "; ".join(adrift[:3]))


def a_pull_brings_links_back() -> None:
    """A link set on the site comes back as a Vital Statistics row.

    A pull once read only text, so a link set in the editor never reached the
    file and never showed in the app: Norlish's Related Locations and Related
    Organizations sat on the site and nowhere here. Built from a scratch file
    and a made-up article, so nothing in the corpus is needed or touched.
    """
    print("\na pull brings links back")
    from api import publish
    from wa import sidebar as wa_sidebar

    unique = [rows[0] for (cls, _), rows in wa_sidebar._index().items()
              if cls == "Location" and len(rows) == 1]
    if not unique:
        warn("a pull brings links back", False, "no location in the index to link")
        return
    org = unique[0]

    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "canon.md"
        path.write_text("---\nentity: scratch\nwa_template: ethnicity\n---\n\n"
                        "# Scratch\n\n## Feminine Names\n\nNone.\n", encoding="utf-8")
        live = {"locations": [{"id": org["id"], "title": org["title"]}]}
        rows = publish._pull_links(path, "ethnicity", live)
        check("a link the file lacks is offered as a row",
              [(r["label"], r["value"]) for r in rows]
              == [("Related Locations", org["title"])], str(rows))
        check("and it resolves to the same article on the way out",
              "problem" not in rows[0] if rows else False, str(rows))

        path.write_text(path.read_text(encoding="utf-8").replace(
            "## Feminine Names",
            f"## Vital Statistics\n\n- **Related Locations:** {org['title']}\n\n"
            "## Feminine Names"), encoding="utf-8")
        wa_sidebar.forget_corpus()
        check("a row already naming the article is left alone",
              publish._pull_links(path, "ethnicity", live) == [])

        stray = {"locations": [{"id": "00000000-0000-0000-0000-000000000000",
                                "title": org["title"]}]}
        rows = publish._pull_links(path, "ethnicity", stray)
        check("a title that would find a different article is reported, not written",
              bool(rows) and "problem" in rows[0], str(rows))
        check("an empty link on the site is never written back",
              publish._pull_links(path, "ethnicity", {"locations": []}) == [])
        mirrored = {"organizations": [{"id": "x", "title": "Anything"}]}
        check("a field World Anvil fills in from other articles is never pulled",
              publish._pull_links(path, "ethnicity", mirrored) == [])
    wa_sidebar.forget_corpus()


def an_article_made_on_the_site_comes_in() -> None:
    """An article made on World Anvil is brought into the corpus.

    Built on a made-up article, read from a stand-in for the site, written into
    a folder made for the purpose and removed afterwards along with the
    manifest row and the cached copy. Nothing reaches World Anvil.
    """
    print("\nan article made on the site comes in")
    import json as _json
    from types import SimpleNamespace
    from api import publish
    from wa import push as wa_push
    from wa import sidebar as wa_sidebar

    unique = [rows[0] for (cls, _), rows in wa_sidebar._index().items()
              if cls == "Organization" and len(rows) == 1]
    if not unique:
        warn("an article made on the site comes in", False,
             "no organization in the index to link")
        return
    org = unique[0]
    wa_id = "00000000-5e1f-7e57-0000-1a4f0b7e57ed"
    article = {
        "id": wa_id, "title": "Selftest Import Probe", "templateType": "species",
        "state": "private", "icon": "", "category": None,
        "content": "Made on the site and nowhere else.",
        "anatomy": "Four legs.",
        "relatedOrganizations": [{"id": org["id"], "title": org["title"]}],
        "updateDate": {"date": "2026-10-08 00:00:00.000000"},
    }
    folder = REPO / "starverse" / "zz-selftest-import"
    manifest = REPO / publish.MANIFEST
    manifest_was = manifest.read_bytes() if manifest.is_file() else None
    cache = wa_push.CACHE / f"{wa_id}.json"
    real = publish._push_module
    stand = SimpleNamespace(**{name: getattr(wa_push, name) for name in dir(wa_push)
                               if not name.startswith("__")})
    stand.fetch = lambda _id: _json.loads(_json.dumps(article))

    def outcome(*args) -> object:  # noqa: ANN002
        try:
            return publish.import_article(*args, commit=False)
        except publish.PublishError as exc:
            return exc

    try:
        publish._push_module = lambda: stand
        bad_folder = outcome(wa_id, "elsewhere/species", "pre-fall")
        bad_era = outcome(wa_id, "starverse/zz-selftest-import", "someday")
        made = outcome(wa_id, "starverse/zz-selftest-import", "pre-fall")
        canon = folder / "selftest-import-probe" / "canon.md"
        text = canon.read_text(encoding="utf-8") if canon.is_file() else ""
        wa_sidebar.forget()
        again = outcome(wa_id, "starverse/zz-selftest-import", "pre-fall")
    finally:
        publish._push_module = real
        shutil.rmtree(folder, ignore_errors=True)
        cache.unlink(missing_ok=True)
        if manifest_was is not None:
            manifest.write_bytes(manifest_was)
        wa_sidebar.forget()

    check("a folder outside the two roots is refused",
          isinstance(bad_folder, publish.PublishError), str(bad_folder))
    check("an era that is not one is refused",
          isinstance(bad_era, publish.PublishError), str(bad_era))
    check("the article comes in, in a folder made for it",
          isinstance(made, dict) and made.get("slug") == "selftest-import-probe"
          and not made.get("failed"), str(made)[:200])
    check("with its id, template and the era chosen",
          f"wa_id: {wa_id}" in text and "wa_template: species" in text
          and "era: pre-fall" in text, text[:200])
    check("its prose comes in under the fields it sits in",
          "## Anatomy & Morphology\n\nFour legs." in text, text[:300])
    check("and its links as Vital Statistics rows",
          f"- **Related Organizations:** {org['title']}" in text, text[:400])
    check("one already in the corpus is refused",
          isinstance(again, publish.PublishError) and "already" in str(again),
          str(again))
    check("and nothing is left behind", not folder.exists() and not cache.exists())


def the_front_page_skips_small_edits() -> None:
    """A small edit does not move an article up the front page's list.

    The site's date moves for a link added or a title fixed. The list counts an
    article only when its prose grew by 50 words or five of its fields changed,
    measured against what it held when it was last listed.
    """
    print("\nthe front page skips small edits")
    from wa import homepage

    def stub(n: int, day: int) -> dict:
        return {"id": f"0000000{n}-0000-0000-0000-000000000000",
                "title": f"Article {n}", "entityClass": "Person",
                "state": "public", "isDraft": False,
                "updateDate": {"date": f"2026-10-{day:02d} 12:00:00.000000"}}

    prose = {"content", "history", "a", "b", "c", "d", "e", "f"}

    def held(words: int, **fields: str) -> dict:
        return homepage.snapshot({"content": "w " * words, **fields}, prose)

    base = held(100, a="1", b="2", c="3", d="4", e="5", f="6")
    check("a few words added are not substantive",
          not homepage.substantive(base, held(120, a="1", b="2", c="3", d="4", e="5", f="6")))
    check("fifty words added are",
          homepage.substantive(base, held(150, a="1", b="2", c="3", d="4", e="5", f="6")))
    check("one field changed is not",
          not homepage.substantive(base, held(100, a="x", b="2", c="3", d="4", e="5", f="6")))
    check("five fields changed is",
          homepage.substantive(base, held(100, a="x", b="x", c="x", d="x", e="x", f="6")))
    check("a field taken away counts as changed",
          not homepage.substantive(base, held(100, b="2", c="3", d="4", e="5", f="6")))
    # Connor: a link added to his text, two sidebar rows filled and two left
    # empty to clear the site's. Data entry, and nothing written.
    connor = homepage.snapshot({"content": "w " * 100, "dob": "1"}, {"content"})
    later = homepage.snapshot({"content": "w " * 100 + "@[X](person:1)", "dob": "1",
                               "firstname": "C", "lastname": "D", "employment": "",
                               "family": ""}, {"content"})
    check("sidebar rows and empty fields are not counted",
          not homepage.substantive(connor, later)
          and set(later["fields"]) == {"content"}, str(later["fields"]))
    kept_before = {"words": 100, "fields": {**connor["fields"], "dob": "x", "family":
                                            homepage.EMPTY, "lastname": "y"}}
    check("nor are they in a record kept before they were left out",
          not homepage.substantive(kept_before, later))
    check("markup and the ids inside a mention are not words",
          homepage.snapshot({"content": "[b]a[/b] @[Norland](organization:abc-12) b"},
                            {"content"})["words"] == 3)

    stubs = [stub(1, 20), stub(2, 18), stub(3, 19)]
    ids = [s["id"] for s in stubs]
    first, state = homepage.stamp(
        stubs, {i: held(100) for i in ids}, {})
    check("an article met for the first time is dated by the site",
          first == {stubs[0]["id"]: "2026-10-20 12:00:00.000000",
                    stubs[1]["id"]: "2026-10-18 12:00:00.000000",
                    stubs[2]["id"]: "2026-10-19 12:00:00.000000"})
    # Article 2 is edited on the 25th: a link, 10 words. Article 3 is written
    # up on the 24th: 200 words.
    later = [stub(1, 20), stub(2, 25), stub(3, 24)]
    when, state = homepage.stamp(
        later, {ids[1]: held(110), ids[2]: held(300)}, state)
    check("a small edit keeps the date it had, a real one takes the new date",
          when[ids[1]] == "2026-10-18 12:00:00.000000"
          and when[ids[2]] == "2026-10-24 12:00:00.000000", str(when))
    check("so the edited one stays below the written one on the list",
          [a["title"] for a in homepage.recent(later, 3, when)]
          == ["Article 3", "Article 1", "Article 2"],
          str([a["title"] for a in homepage.recent(later, 3, when)]))
    # Small edits are measured against the same baseline and so add up.
    third = [stub(1, 20), stub(2, 27), stub(3, 24)]
    when, state = homepage.stamp(third, {ids[1]: held(165)}, state)
    check("small edits add up against the same baseline",
          when[ids[1]] == "2026-10-27 12:00:00.000000", str(when))
    again, _ = homepage.stamp(third, {}, state)
    check("an article whose site date has not moved is not read again",
          again == when)

    # Fields count one publish at a time. Three changed on the 21st and three
    # more on the 22nd are two edits; five in one publish on the 23rd is work.
    one = {"id": "fields", "title": "Fields", "entityClass": "Person",
           "state": "public", "isDraft": False}
    day = lambda d: {**one, "updateDate": {"date": f"2026-10-{d} 12:00:00.000000"}}  # noqa: E731
    _, state = homepage.stamp([day(20)], {"fields": held(100, a="1", b="1", c="1",
                                                       d="1", e="1", f="1")}, {})
    _, state = homepage.stamp([day(21)], {"fields": held(100, a="2", b="2", c="2",
                                                       d="1", e="1", f="1")}, state)
    when, state = homepage.stamp([day(22)], {"fields": held(100, a="2", b="2", c="2",
                                                          d="2", e="2", f="2")}, state)
    check("fields changed over several publishes do not add up",
          when["fields"] == "2026-10-20 12:00:00.000000", str(when))
    when, state = homepage.stamp([day(23)], {"fields": held(100, a="3", b="3", c="3",
                                                          d="3", e="3", f="2")}, state)
    check("five changed in one publish do",
          when["fields"] == "2026-10-23 12:00:00.000000", str(when))

    # A stub is created with a name and nothing written. Fifty of them made at
    # once filled the list with empty pages.
    made = third + [stub(4, 28)]
    new = made[-1]["id"]
    when, state = homepage.stamp(made, {new: held(10)}, state)
    check("a new article with next to nothing written stays off the list",
          when[new] == "" and "Article 4" not in
          [a["title"] for a in homepage.recent(made, 4, when)], str(when.get(new)))
    again, _ = homepage.stamp(made, {}, state)
    check("and stays off when its site date has not moved",
          again[new] == "", str(again.get(new)))
    written = third + [stub(4, 29)]
    when, state = homepage.stamp(written, {new: held(300)}, state)
    check("once it is written up it joins the list, dated by that",
          when[new] == "2026-10-29 12:00:00.000000"
          and homepage.recent(written, 1, when)[0]["title"] == "Article 4",
          str(when.get(new)))
    # Grown past the threshold in edits too small to list on their own.
    thin = {"words": 30, "fields": {}, "seen": "s", "at": "2026-10-01"}
    kept = homepage.stamp([{**stub(5, 2), "id": "five"}], {"five": held(70)},
                          {"five": thin})
    check("one that grows past the threshold in small edits counts as written",
          kept[0]["five"] == "2026-10-01", str(kept[0]))


def the_front_page_lists_recent_articles() -> None:
    """The front page's list of the articles most recently made or changed.

    Built on made-up articles and a made-up world. The settings file is a
    scratch one, and every call that would reach the site is stood in for.
    """
    print("\nthe front page lists recent articles")
    from api import publish
    from wa import homepage
    from . import aftermath

    # The suite stands the rewrite in with "switched off". This is the check
    # of the rewrite itself, against stand-ins of its own.
    after = aftermath.REAL_HOMEPAGE_AFTER or publish._homepage_after

    def stub(n: int, day: int, **over) -> dict:
        return {"id": f"0000000{n}-0000-0000-0000-000000000000",
                "title": f"Article {n}", "entityClass": "Person",
                "state": "public", "isDraft": False,
                "updateDate": {"date": f"2026-10-{day:02d} 12:00:00.000000"},
                **over}

    stubs = [stub(1, 3), stub(2, 7), stub(3, 5),
             stub(4, 9, state="private"), stub(5, 8, isDraft=True),
             stub(6, 6, entityClass="MilitaryConflict", title="A War")]
    chosen = homepage.recent(stubs, 3)
    check("the newest readable ones come first, private and Draft left out",
          [a["title"] for a in chosen] == ["Article 2", "A War", "Article 3"],
          str([a["title"] for a in chosen]))
    text = homepage.render(chosen)
    check("each is an article block under a header, newest first",
          text == homepage.HEADING + "\n"
          "[articleblock:00000002-0000-0000-0000-000000000000]\n"
          "[articleblock:00000006-0000-0000-0000-000000000000]\n"
          "[articleblock:00000003-0000-0000-0000-000000000000]", text[:200])
    first_version = ("[b]Recently written[/b]\n[ul]\n"
                     "[li]@[A War](militaryConflict:00000006-0000-0000-0000-000000000000)"
                     "[/li]\n[/ul]")
    check("the first version's list of links is still recognised, so it is replaced",
          homepage.ours(first_version) and homepage.ours(first_version.replace("\n", "")))
    check("and so are blocks under an earlier version's header",
          all(homepage.ours(text.replace(homepage.HEADING, h))
              for h in homepage.EARLIER_HEADINGS))
    check("a block this tool wrote is recognised, however it was spaced",
          homepage.ours(text) and homepage.ours(text.replace("\n", "[br]"))
          and homepage.ours(""))
    check("and one written by hand is not",
          not homepage.ours("Welcome to the world.")
          and not homepage.ours(text + "\nA line of my own."))

    world: dict = {"homepageContent1": "", "homepageContent2": "Hand written."}
    sent: list[dict] = []
    ignore = {"on": False}

    def patch(payload: dict) -> None:
        sent.append(dict(payload))
        if not ignore["on"]:
            world.update(payload)

    with tempfile.TemporaryDirectory() as tmp:
        was = (homepage.CONFIG, publish._world_article_stubs, publish._world_live,
               publish._world_patch, publish._sweep)
        swept: list[int] = []

        def outcome(call, *args, **kwargs) -> object:  # noqa: ANN001
            try:
                return call(*args, **kwargs)
            except publish.PublishError as exc:
                return exc

        try:
            homepage.CONFIG = pathlib.Path(tmp) / "homepage.json"
            publish._world_article_stubs = lambda: list(stubs)
            publish._world_live = lambda: dict(world)
            publish._world_patch = patch
            # The made-up list names none of the real saved copies, so the sweep
            # is stood in for; `saved_copies_of_deleted_articles_are_moved_aside`
            # checks it in a scratch folder.
            publish._sweep = lambda listed: (swept.append(len(listed)),
                                             {"moved": [], "claimed": [], "held": ""})[1]

            check("it starts on, at ten, in the first block",
                  homepage.settings() == {"enabled": True, "count": 10,
                                          "block": "homepageContent1"})
            first = outcome(publish.refresh_homepage)
            check("the list is written and read back",
                  isinstance(first, dict) and first["changed"]
                  and homepage.ours(world["homepageContent1"])
                  and "[articleblock:00000002-0000-0000-0000-000000000000]"
                  in world["homepageContent1"], str(first))
            again = outcome(publish.refresh_homepage)
            check("nothing is sent when the list has not moved",
                  isinstance(again, dict) and not again["changed"] and len(sent) == 1,
                  str(sent))
            # What a publish says about the list: the articles that came on and
            # went off, never a reorder.
            check("the first list says every article came onto it",
                  isinstance(first, dict) and first["added"] == first["articles"]
                  and first["dropped"] == [], str(first))
            check("and an unmoved list says nothing came or went",
                  isinstance(again, dict) and again["added"] == []
                  and again["dropped"] == [], str(again))
            refused = outcome(publish.set_homepage, block="homepageContent2")
            check("a block written by hand is never written over",
                  isinstance(refused, publish.PublishError)
                  and world["homepageContent2"] == "Hand written.", str(refused))
            check("and refusing it leaves the list where it was, and the setting",
                  homepage.ours(world["homepageContent1"]) and world["homepageContent1"]
                  and homepage.settings()["block"] == "homepageContent1",
                  str(homepage.settings()))
            moved = outcome(publish.set_homepage, block="homepageContent3")
            check("moving the list empties the block it was in",
                  isinstance(moved, dict) and moved["cleared"] == "homepageContent1"
                  and world["homepageContent1"] == ""
                  and homepage.ours(world["homepageContent3"]), str(moved))
            off = outcome(publish.set_homepage, enabled=False)
            check("switching it off takes it off the front page",
                  isinstance(off, dict) and off.get("off")
                  and world["homepageContent3"] == "", str(off))
            check("and after a publish nothing is written while it is off",
                  after().get("off") is True)
            homepage.save_settings(enabled=True, count=2)
            stubs.append(stub(7, 10))
            ignore["on"] = True
            check("a write World Anvil ignored is said, not raised, after a publish",
                  "did not take" in (after().get("error") or ""))
            ignore["on"] = False
            check("a count outside what the list holds is refused",
                  isinstance(outcome(publish.set_homepage, count=0), publish.PublishError)
                  and isinstance(outcome(publish.set_homepage, count=homepage.MOST + 1),
                                 publish.PublishError))
            check("each rewrite sweeps against the whole list it read",
                  bool(swept) and all(n == len(stubs) or n == len(stubs) - 1
                                      for n in swept), str(swept))
        finally:
            (homepage.CONFIG, publish._world_article_stubs, publish._world_live,
             publish._world_patch, publish._sweep) = was


def map_pins_are_linked_to_their_articles() -> None:
    """A pin is offered the article its title names, and linked when asked.

    Built on made-up pins and articles. Every call that would reach the site is
    stood in for.
    """
    print("\nmap pins are linked to their articles")
    import json as _json
    import requests
    from types import SimpleNamespace
    from api import publish
    from wa import categories as wa_categories
    from wa import maps as wa_maps

    every = [{"id": "s1", "title": "Westfall", "class": "Settlement"},
             {"id": "o1", "title": "Norland", "class": "Organization"},
             {"id": "p1", "title": "Aldwin I", "class": "Person"},
             {"id": "d1", "title": "Haverly", "class": "Person"},
             {"id": "d2", "title": "Haverly", "class": "Person"}]
    check("a place goes in the location field, as Norland City's pin holds it",
          wa_maps.field_for("Settlement") == "targetLocation"
          and wa_maps.field_for("Landmark") == "targetLocation"
          and wa_maps.field_for("Organization") == "targetOrganization"
          and wa_maps.field_for("Person") == "targetArticle")

    maps = [{"id": "m1", "title": "World Map", "markers": [
        {"id": "k1", "title": "westfall"},
        {"id": "k2", "title": "Haverly"},
        {"id": "k3", "title": "Nowhere"},
        {"id": "k4", "title": "untitled"},
        {"id": "k5", "title": "Norland City",
         "targetLocation": {"id": "c1", "title": "Norland City"}},
    ]}]
    rows = {r["id"]: r for r in wa_maps.plan(maps, every)}
    check("a pin's title proposes the article of that title, whatever its case",
          (rows["k1"]["article"] or {}).get("id") == "s1", str(rows["k1"]))
    check("two articles of the title propose neither, and say so",
          rows["k2"]["article"] is None and "2 articles" in rows["k2"]["problem"])
    check("a title naming nothing proposes nothing, and says so",
          rows["k3"]["article"] is None and "no article" in rows["k3"]["problem"])
    check("an untitled pin is listed, to be given an article by hand",
          rows["k4"]["article"] is None and "no title" in rows["k4"]["problem"])
    check("a linked pin says what it opens and proposes nothing",
          rows["k5"]["linked"] == {"field": "targetLocation", "id": "c1",
                                   "title": "Norland City"}
          and rows["k5"]["article"] is None)

    site = {"k1": {"id": "k1"}, "k2": {"id": "k2"}}
    sent: list[tuple[str, dict]] = []
    keep = {"on": True}

    def patch(*a, **k):  # noqa: ANN002, ANN003, ANN202
        pin = k["params"]["id"]
        sent.append((pin, k["json"]))
        if keep["on"]:
            for field, value in k["json"].items():
                site[pin][field] = {"id": value["id"], "title": "x"}
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None)

    was = (requests.patch, publish.reading.get, wa_categories._wire,
           publish.time.sleep, wa_maps.articles)
    try:
        requests.patch = patch
        publish.reading.get = lambda *a, **k: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: _json.loads(_json.dumps(site[k["params"]["id"]])))
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        publish.time.sleep = lambda s: None
        wa_maps.articles = lambda cache=None: list(every)
        done = publish.link_pins([{"id": "k1", "article": "s1"},
                                  {"id": "k2", "article": "d2"},
                                  {"id": "k2", "article": "gone"}])
        keep["on"] = False
        ignored = publish.link_pins([{"id": "k1", "article": "o1"}])
    finally:
        (requests.patch, publish.reading.get, wa_categories._wire,
         publish.time.sleep, wa_maps.articles) = was

    check("each pin is linked through the field its article's class takes",
          sent[:2] == [("k1", {"targetLocation": {"id": "s1"}}),
                       ("k2", {"targetArticle": {"id": "d2"}})], str(sent[:2]))
    check("and read back before it is called linked",
          [l["id"] for l in done["linked"]] == ["k1", "k2"], str(done))
    check("an article the world does not hold is refused before anything is sent",
          len(done["failed"]) == 1 and len(sent) == 3, str(done["failed"]))
    check("a link World Anvil answered yes to and did not keep is said",
          not ignored["linked"] and "still links to" in ignored["failed"][0]["reason"],
          str(ignored))

    # Making a pin. World Anvil refused one with "No World Id Provided" until
    # the world was named on it as well as the map.
    made: list[dict] = []
    held: dict = {}

    def put(*a, **k):  # noqa: ANN002, ANN003, ANN202
        made.append(k["json"])
        held.clear()
        held.update({"id": "new", "title": k["json"]["title"],
                     "geoX": k["json"]["geoX"], "geoY": k["json"]["geoY"],
                     "state": k["json"]["state"]})
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda: {"id": "new"})

    linked_after: list = []
    was = (requests.put, publish.reading.get, wa_categories._wire,
           publish.time.sleep, publish.link_pins)
    try:
        requests.put = put
        publish.reading.get = lambda *a, **k: SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: dict(held))
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        publish.time.sleep = lambda s: None
        publish.link_pins = lambda links: (linked_after.append(links),
                                           {"linked": links, "failed": []})[1]
        pin = publish.create_pin("m1", 1923, 1200, "Brask Bay", "t1", "s1", private=True)
        try:
            publish.create_pin("m1", 10, 10, "  ", "t1")
            untitled = None
        except publish.PublishError as exc:
            untitled = exc
    finally:
        (requests.put, publish.reading.get, wa_categories._wire,
         publish.time.sleep, publish.link_pins) = was

    check("a new pin names the world as well as its map, where it goes and its type",
          made[:1] == [{"title": "Brask Bay", "world": {"id": publish.WORLD},
                        "map": {"id": "m1"}, "geoX": 1923, "geoY": 1200,
                        "markertype": {"id": "t1"}, "state": "private"}], str(made[:1]))
    check("it is read back where it was put, then linked the way any pin is",
          pin["placed"] and linked_after == [[{"id": "new", "article": "s1"}]], str(pin))
    check("a pin with no title is refused before anything is sent",
          isinstance(untitled, publish.PublishError) and len(made) == 1, str(untitled))

    # Changing a pin: only what is given is sent, a new link empties the field
    # the old one was in, and what World Anvil did not keep is named.
    pin_now = {"id": "k9", "title": "Brask Bay", "geoX": 3434, "geoY": 3247,
               "description": "", "state": "public",
               "markertype": {"id": "t1"},
               "targetLocation": {"id": "s1", "title": "Brask Bay"}}
    patched: list[dict] = []
    drop = {"keys": set()}

    def patch_pin(*a, **k):  # noqa: ANN002, ANN003, ANN202
        patched.append(k["json"])
        for key, value in k["json"].items():
            if key in drop["keys"]:
                continue
            pin_now[key] = (None if value is None else
                            {**value, "title": "x"} if isinstance(value, dict) else value)
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None)

    was = (requests.patch, publish.reading.get, wa_categories._wire,
           publish.time.sleep, wa_maps.articles)
    try:
        requests.patch = patch_pin
        publish.reading.get = lambda *a, **k: SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: _json.loads(_json.dumps(pin_now)))
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        publish.time.sleep = lambda s: None
        wa_maps.articles = lambda cache=None: list(every)
        moved = publish.update_pin("k9", x=3696, y=2902)
        relinked = publish.update_pin("k9", title="Norland", article_id="o1")
        drop["keys"] = {"description"}
        dropped = publish.update_pin("k9", description="A port.")
        nothing = publish.update_pin("k9")
    finally:
        (requests.patch, publish.reading.get, wa_categories._wire,
         publish.time.sleep, wa_maps.articles) = was

    check("moving a pin sends its two coordinates and nothing else",
          patched[0] == {"geoX": 3696, "geoY": 2902} and not moved["failed"], str(patched[:1]))
    check("a link to another kind of article empties the field the old one was in",
          patched[1] == {"title": "Norland", "targetOrganization": {"id": "o1"},
                         "targetLocation": None}
          and not relinked["failed"], str(patched[1:2]))
    check("a change World Anvil did not keep is named",
          dropped["failed"] == ["description"], str(dropped))
    check("and asking for no change sends nothing",
          nothing["changed"] == [] and len(patched) == 3, str(nothing))


def saved_copies_of_deleted_articles_are_moved_aside() -> None:
    """A saved copy of an article World Anvil no longer lists is moved aside.

    Built in a scratch folder: nothing in the real cache is read or moved.
    """
    print("\nsaved copies of deleted articles are moved aside")
    import json as _json
    from wa import retire

    with tempfile.TemporaryDirectory() as tmp:
        cache, deleted = pathlib.Path(tmp) / "articles", pathlib.Path(tmp) / "deleted"
        cache.mkdir()

        def save(art_id: str, title: str) -> None:
            (cache / f"{art_id}.json").write_text(
                _json.dumps({"id": art_id, "title": title}), encoding="utf-8")

        for n in range(1, 6):
            save(f"a{n}", f"Article {n}")
        save("old", "Sophie Brennock")
        save("filed", "Filed But Gone")

        found = retire.retire_unlisted({"a1", "a2", "a3", "a4", "a5"}, {"filed"},
                                       cache, deleted)
        check("a copy the site no longer lists is moved, not deleted",
              found["moved"] == ["Sophie Brennock"] and not (cache / "old.json").exists()
              and len(list(deleted.glob("old-*.json"))) == 1, str(found))
        check("one a corpus file claims stays, and is said",
              found["claimed"] == ["Filed But Gone"] and (cache / "filed.json").exists(),
              str(found))
        check("the ones the site lists are left alone",
              all((cache / f"a{n}.json").exists() for n in range(1, 6)))

        for n in range(retire.MOST_AT_ONCE + 1):
            save(f"x{n}", f"Extra {n}")
        short = retire.retire_unlisted({"a1"}, set(), cache, deleted)
        check("a list that leaves out more than a handful moves nothing",
              not short["moved"] and short["held"]
              and (cache / "x0.json").exists() and (cache / "a2.json").exists(),
              str(short)[:120])
        empty = retire.retire_unlisted(set(), set(), cache, deleted)
        check("and an empty list moves nothing",
              not empty["moved"] and (cache / "a1.json").exists())


def renaming_a_category_carries_its_articles() -> None:
    """A path is how frontmatter names a category, so the two move together."""
    print("\nrenaming a category")
    from api import publish

    # Chosen from the tree as it stands, which is the author's and moves: a
    # top-level category with a branch below it that has something below that,
    # another top-level category to move the branch into, and a category whose
    # title kept its parentheses while one does. People sat at the top until
    # it was filed under Meridia, and a check naming it refused a deploy.
    # The renames below are stood in for, so once none keeps parentheses the
    # branch serves.
    known = publish._category_by_path()
    filed = {e.category for e in entities.listing() if e.category}
    branches = [(top, p) for p in sorted(known) if p.count(" / ") == 1
                for top in [p.split(" / ")[0]]
                if any(q.startswith(p + " / ") for q in known)
                and any(c.startswith(p + " / ") for c in filed)]
    if not branches:
        warn("renaming a category: the tree has no branch two deep to plan with", False)
        return
    top, branch = branches[0]
    dest = next(p for p in sorted(known) if " / " not in p and p != top)
    leaf = branch.rsplit(" / ", 1)[-1]
    paren = next((p for p in sorted(known) if "(" in p.rsplit(" / ", 1)[-1]), branch)
    above, paren_title = paren.rsplit(" / ", 1)
    folk = f"{above} / {paren_title.split(' (')[0]} Folk"

    check("a path holds itself and what is filed inside it",
          publish._under(top, top)
          and publish._under(top, branch)
          and not publish._under(top, top + "s")
          and not publish._under(branch, top))

    # Renaming the top of a tree has to rewrite every file below it, at every
    # depth, and leave the rest of each path alone.
    # Which paths hold files is the author's filing and moves; what is checked
    # is the rule, over whatever is filed under that tree today.
    plan = publish.category_plan(top, "Folk")
    becomes = {row["was"]: row["becomes"] for row in plan["rewrites"]}
    under = {e.category for e in entities.listing()
             if e.category and publish._under(top, e.category)}
    check("renaming carries every file under it, at every depth",
          set(becomes) == under
          and all(new == "Folk" + old[len(top):] for old, new in becomes.items())
          and any(old.count(" / ") >= 2 for old in becomes),
          str(list(becomes.items())[:2]))
    check("and says which categories move with it",
          branch in plan["descendants"])

    # Moving one is the same arithmetic with a different prefix.
    moved = publish.category_plan(branch, "", dest)
    check("moving one rewrites the same way",
          moved["becomes"] == f"{dest} / {leaf}"
          and all(row["becomes"].startswith(f"{dest} / {leaf}")
                  for row in moved["rewrites"]),
          moved["becomes"])

    for why, args in (
        ("a category nobody has", ("Nowhere At All", "x", None)),
        ("a title holding a path separator", (top, "A / B", None)),
        ("a parent inside itself", (top, "", branch)),
    ):
        try:
            publish.category_plan(*args)
            check(f"refuses {why}", False, "it was allowed")
        except publish.PublishError:
            check(f"refuses {why}", True)

    # Planning is a read. Asserting a clean tree would be asserting something
    # about whoever is using the editor at the time, so this asks whether
    # planning added anything of its own.
    was = entities.uncommitted()
    publish.category_plan(top, "Folk")
    publish.category_plan(branch, "", dest)
    check("planning writes nothing", entities.uncommitted() == was,
          ", ".join(sorted(entities.uncommitted() - was)))

    # World Anvil drops parentheses from a title set through its API: "Westerra
    # (People)" was stored as "Westerra People". The rename then reported success
    # and would have rewritten files to the path it asked for, which did not
    # exist. Every call that would reach the site is stood in for.
    import requests
    from types import SimpleNamespace
    from wa import categories as wa_categories

    rewritten: dict[str, str] = {}
    recorded: list[tuple] = []
    reread: list[int] = []
    was_calls = (requests.patch, publish._category_settles,
                 wa_categories.refetch_categories, wa_categories._wire,
                 entities.set_frontmatter, wa_categories.remember_moved,
                 publish._parent_settles)

    def site_answers(settles: bool = True) -> None:
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        wa_categories.refetch_categories = lambda: reread.append(1) or 0
        wa_categories.remember_moved = lambda cid, title, parent: recorded.append(
            (cid, title, parent))
        publish._parent_settles = lambda cid, parent: settles

    def put_back_calls() -> None:
        (requests.patch, publish._category_settles,
         wa_categories.refetch_categories, wa_categories._wire,
         entities.set_frontmatter, wa_categories.remember_moved,
         publish._parent_settles) = was_calls

    try:
        site_answers()
        requests.patch = lambda *a, **k: SimpleNamespace(status_code=200, ok=True)
        publish._category_settles = lambda cid, title, was="": title.replace(
            "(", "").replace(")", "")
        entities.set_frontmatter = lambda slug, values: rewritten.__setitem__(
            slug, values["wa_category"])
        done = publish.rename_category(paren, paren_title.split(" (")[0] + " (Folk)",
                                       commit=False)
    finally:
        put_back_calls()
    check("a rename World Anvil altered reports what it stored",
          done["becomes"] == folk
          and done["asked"] == folk.replace(" Folk", " (Folk)")
          and done["verified"] is False, str({k: done[k] for k in ("becomes", "asked")}))
    # Every file below it follows, sub-categories included — Royal Family sits
    # under it now — and none is left naming the path that was only asked for.
    check("and the files follow the path that exists, not the one asked for",
          rewritten and all(v == folk or v.startswith(folk + " / ")
                            for v in rewritten.values()),
          str(sorted(set(rewritten.values()))))

    # Moving one sends its new parent and not its title. "Norland (People)"
    # kept parentheses from before World Anvil stopped allowing them, and
    # sending the title with a move would have had them stripped.
    sent: list[dict] = []
    recorded.clear()
    try:
        site_answers()
        requests.patch = lambda *a, **k: (sent.append(k.get("json") or {}),
                                          SimpleNamespace(status_code=200, ok=True))[1]
        publish._category_settles = lambda cid, title, was="": title
        entities.set_frontmatter = lambda slug, values: None
        publish.rename_category(paren, "", dest, commit=False)
    finally:
        put_back_calls()
    check("moving a category does not send its title back",
          len(sent) == 1 and "title" not in sent[0] and "parent" in sent[0],
          str(sent))
    # Re-reading all of them after a move took 36 seconds and the page said
    # nothing meanwhile, so the author took a move that had worked for one
    # that had not.
    check("a move records the one category it moved, and reads no others",
          recorded == [(known[paren]["id"], paren_title, known[dest]["id"])]
          and not reread, str(recorded))

    # A move World Anvil answered yes to and did not keep leaves every file alone.
    moved_files: list[str] = []
    refused = None
    try:
        site_answers(settles=False)
        requests.patch = lambda *a, **k: SimpleNamespace(status_code=200, ok=True)
        publish._category_settles = lambda cid, title, was="": title
        entities.set_frontmatter = lambda slug, values: moved_files.append(slug)
        publish.rename_category(branch, "", dest, commit=False)
    except publish.PublishError as exc:
        refused = exc
    finally:
        put_back_calls()
    check("a move World Anvil did not keep is refused, and no file is rewritten",
          refused is not None and "still filed where it was" in str(refused)
          and not moved_files, str(refused))


def a_category_opens_an_article() -> None:
    """A category can open an article in place of its own page.

    `articleRedirect` on the category, read back after the write, since World
    Anvil answers a write it ignored with the same 200 as one it kept. Every
    call that would reach the site is stood in for.
    """
    print("\na category opens an article")
    import requests
    from types import SimpleNamespace
    from api import publish
    from wa import categories as wa_categories

    check("the redirect is sent as a linked article, and cleared with null",
          publish.redirect_payload("a1") == {"articleRedirect": {"id": "a1"}}
          and publish.redirect_payload("") == {"articleRedirect": None})
    check("a category read back says which article it opens",
          wa_categories.redirect_of({"articleRedirect": {"id": "a1", "title": "Eastland",
                                                         "slug": "x"}})
          == {"id": "a1", "title": "Eastland"}
          and wa_categories.redirect_of({"articleRedirect": None}) is None
          and wa_categories.redirect_of({}) is None)

    path = sorted(publish._category_by_path())[0]
    article = next(e for e in entities.listing() if e.wa_id)
    sent: list[dict] = []
    recorded: list = []
    held: dict = {"articleRedirect": None}
    was = (requests.patch, publish.reading.get,
           wa_categories._wire, wa_categories.remember_redirect, publish.time.sleep)

    def outcome(article_id: str) -> object:
        try:
            return publish.set_category_redirect(path, article_id)
        except publish.PublishError as exc:
            return exc

    try:
        requests.patch = lambda *a, **k: (sent.append(k.get("json") or {}),
                                          SimpleNamespace(status_code=200, ok=True))[1]
        publish.reading.get = lambda *a, **k: SimpleNamespace(
            ok=True, json=lambda: dict(held))
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        wa_categories.remember_redirect = lambda cid, r: recorded.append(r)
        publish.time.sleep = lambda s: None

        held["articleRedirect"] = {"id": article.wa_id, "title": article.title}
        kept = outcome(article.wa_id)
        held["articleRedirect"] = None
        ignored = outcome(article.wa_id)
        cleared = outcome("")
        stranger = outcome("not-an-article-anyone-tracks")
    finally:
        (requests.patch, publish.reading.get, wa_categories._wire,
         wa_categories.remember_redirect, publish.time.sleep) = was

    check("a redirect that took is reported with the article's title",
          isinstance(kept, dict) and kept["redirect"] == {"id": article.wa_id,
                                                          "title": article.title}
          and sent[0] == {"articleRedirect": {"id": article.wa_id}}, str(kept))
    check("one World Anvil answered yes to and did not keep is refused in words",
          isinstance(ignored, publish.PublishError) and "did not take" in str(ignored),
          str(ignored))
    check("and what the site holds is recorded either way",
          recorded[:2] == [{"id": article.wa_id, "title": article.title}, None],
          str(recorded))
    check("clearing it sends null and reports its own page",
          isinstance(cleared, dict) and cleared["redirect"] is None
          and sent[2] == {"articleRedirect": None}, str(cleared))
    check("an article the corpus does not track is refused before anything is sent",
          isinstance(stranger, publish.PublishError) and len(sent) == 3, str(stranger))


def a_category_can_be_made_public_or_private() -> None:
    """A category is made public or private, alone or with everything inside.

    Built on made-up categories, and every call that would reach the site is
    stood in for. The write is read back, and a category already holding the
    state is not written at all.
    """
    print("\na category can be made public or private")
    import requests
    from types import SimpleNamespace
    from api import publish
    from wa import categories as wa_categories

    made_up = {
        "Top": {"id": "c-top", "path": "Top", "state": "private"},
        "Top / Shut": {"id": "c-shut", "path": "Top / Shut", "state": "private"},
        "Top / Open": {"id": "c-open", "path": "Top / Open", "state": "public"},
        "Topping": {"id": "c-beside", "path": "Topping", "state": "private"},
    }
    site = {row["id"]: row["state"] for row in made_up.values()}
    sent: list[tuple[str, dict]] = []
    ignore = {"on": False}
    was = (requests.patch, publish.reading.get, wa_categories._wire,
           wa_categories.remember_state, publish.time.sleep,
           publish._category_by_path, entities.categories)

    def patch(*a, **k):  # noqa: ANN002, ANN003, ANN202
        cid = k["params"]["id"]
        sent.append((cid, k.get("json") or {}))
        if not ignore["on"]:
            site[cid] = k["json"]["state"]
        return SimpleNamespace(status_code=200, ok=True)

    def outcome(path: str, state: str, inside: bool) -> object:
        try:
            return publish.set_category_state(path, state, inside)
        except publish.PublishError as exc:
            return exc

    try:
        requests.patch = patch
        publish.reading.get = lambda *a, **k: SimpleNamespace(
            ok=True, json=lambda: {"state": site[k["params"]["id"]]})
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        wa_categories.remember_state = lambda cid, s: None
        publish.time.sleep = lambda s: None
        publish._category_by_path = lambda: made_up
        entities.categories = lambda: [{**row, "state": site[row["id"]]}
                                       for row in made_up.values()]

        alone = outcome("Top", "public", False)
        alone_sent = list(sent)
        site["c-top"] = "private"
        sent.clear()
        branch = outcome("Top", "public", True)
        branch_sent = list(sent)
        site["c-shut"] = "private"
        ignore["on"] = True
        ignored = outcome("Top / Shut", "public", False)
        ignore["on"] = False
        nonsense = outcome("Top", "hidden", False)
        nowhere = outcome("No Such Category", "public", False)
    finally:
        (requests.patch, publish.reading.get, wa_categories._wire,
         wa_categories.remember_state, publish.time.sleep,
         publish._category_by_path, entities.categories) = was

    check("a category alone sends its state and nothing else",
          isinstance(alone, dict) and alone_sent == [("c-top", {"state": "public"})],
          str(alone_sent))
    check("with what is inside, every category below goes too",
          isinstance(branch, dict) and branch["changed"] == ["Top", "Top / Shut"],
          str(branch))
    check("one already public is not written, and one beside it is not touched",
          [cid for cid, _ in branch_sent] == ["c-top", "c-shut"]
          and isinstance(branch, dict) and branch["already"] == ["Top / Open"],
          str(branch_sent))
    check("a write World Anvil answered yes to and did not keep is refused in words",
          isinstance(ignored, publish.PublishError) and "did not take" in str(ignored),
          str(ignored))
    check("a state other than public or private is refused",
          isinstance(nonsense, publish.PublishError), str(nonsense))
    check("a category the world does not have is refused",
          isinstance(nowhere, publish.PublishError), str(nowhere))


def an_unpublished_empty_category_can_be_deleted() -> None:
    """A category made by mistake can be deleted without publishing it first.

    Only one World Anvil holds as private and empty, with no file here naming
    it, and only once World Anvil has been read just before. Every call that
    would reach the site is stood in for.
    """
    print("\nan unpublished empty category can be deleted")
    import requests
    from types import SimpleNamespace
    from api import publish
    from wa import categories as wa_categories

    known = publish._category_by_path()
    filed = {e.category for e in entities.listing() if e.category}
    empty = next((p for p in sorted(known)
                  if not any(publish._under(p, f) for f in filed)), None)
    used = next(p for p in sorted(known) if p in filed)
    if empty is None:
        check("a category no file names exists to try deleting", False, "none found")
        return

    private = {"state": "private", "articles": None, "children": None}
    for why, detail, path in (
        ("a public one", {**private, "state": "public"}, empty),
        ("one holding articles", {**private, "articles": [{"id": "a"}]}, empty),
        ("one holding categories", {**private, "children": [{"id": "c"}]}, empty),
        ("one a file here still names", private, used),
    ):
        check(f"refuses {why}", publish._deletable(detail, path) is not None,
              str(publish._deletable(detail, path)))
    check("takes an unpublished one with nothing in it",
          publish._deletable(private, empty) is None,
          str(publish._deletable(private, empty)))

    deleted: list[str] = []
    forgotten: list[str] = []
    reads: list[dict] = []

    def answer(detail: dict | None) -> SimpleNamespace:
        if detail is None:
            return SimpleNamespace(status_code=404, ok=False, json=lambda: {})
        return SimpleNamespace(status_code=200, ok=True, json=lambda: detail)

    was = (requests.delete, publish.reading.get, wa_categories._wire,
           wa_categories.forget_category, publish.time.sleep)

    def run(path: str, before: dict | None, after: dict | None) -> object:
        replies = [before, after, after, after, after, after, after]
        requests.delete = lambda *a, **k: (deleted.append(k["params"]["id"]),
                                           SimpleNamespace(ok=True, status_code=200,
                                                           text=""))[1]
        publish.reading.get = lambda *a, **k: (reads.append(k["params"]),
                                               answer(replies.pop(0)))[1]
        wa_categories._wire = lambda: ({}, {}, "https://example.invalid")
        wa_categories.forget_category = forgotten.append
        publish.time.sleep = lambda s: None
        try:
            return publish.delete_category(path)
        except publish.PublishError as exc:
            return exc

    try:
        gone = run(empty, private, None)
        refused = run(empty, {**private, "state": "public"}, None)
        stayed = run(empty, private, private)
    finally:
        (requests.delete, publish.reading.get, wa_categories._wire,
         wa_categories.forget_category, publish.time.sleep) = was

    cid = known[empty]["id"]
    check("deletes it, finds it gone, and drops it from the local list",
          isinstance(gone, dict) and gone["deleted"] and deleted[:1] == [cid]
          and forgotten[:1] == [cid], str(gone))
    check("World Anvil is read before anything is sent, and a public one is refused",
          isinstance(refused, publish.PublishError) and len(deleted) == 2,
          str(refused))
    check("a delete World Anvil answered and did not do is said, and kept locally",
          isinstance(stayed, publish.PublishError) and "still there" in str(stayed)
          and forgotten == [cid], str(stayed))


def a_full_check_follows_the_categories() -> None:
    """Checking everything reads the categories again before the articles.

    A category moved on World Anvil changes no article's date and no article's
    category id, so a full sweep that read only the articles reported nothing
    after a whole branch moved from under Notable Persons to People.
    """
    print("\na full check follows the categories")
    from api import publish

    order: list[str] = []
    answer: dict = {"renamed": [{"from": "A / B", "to": "B"}],
                    "rewritten": [{"slug": "x"}, {"slug": "y"}],
                    "commit": {"committed": True, "sha": "abc1234"}}

    def sync(commit=True):  # noqa: ANN001, ANN202, ARG001
        order.append("categories")
        if isinstance(answer, Exception):
            raise answer
        return answer

    def status(slug, listed=None):  # noqa: ANN001, ANN202, ARG001
        order.append(slug)
        raise publish.PublishError("stood in for")

    seen = {"updated": [{"slug": "x", "title": "X", "was": "private",
                         "state": "public", "draft": False}],
            "commit": {"committed": True, "sha": "def5678"}}

    def states(commit=True, stubs=None):  # noqa: ANN001, ANN202, ARG001
        order.append("states")
        return seen

    # The world listing too: this is about the order things are read in, and
    # reaching the site for it only made the check slow.
    # The timelines too, read at the end of a check: these are about articles.
    histories = {"entries": [], "untitled": 0, "unreadable": []}
    was = (publish.sync_categories, publish.status, publish.sync_states,
           publish._world_article_stubs, publish.pending_histories)
    try:
        publish.sync_categories, publish.status, publish.sync_states = sync, status, states
        publish._world_article_stubs = list
        publish.pending_histories = lambda watch=None: histories  # noqa: ARG005
        found = publish.plan_all(only_changed=False)
        check("the categories, then who can see each article, are read before any article",
              order[:2] == ["categories", "states"] and len(order) > 2, str(order[:3]))
        check("and the settings taken from the site are reported with the check",
              found["states"] == {**seen, "error": ""}, str(found["states"]))
        check("and what they moved is reported with the check",
              found["categories"] == {"renamed": answer["renamed"], "refiled": 2,
                                      "commit": answer["commit"], "error": ""},
              str(found["categories"]))

        order.clear()
        changed = publish.plan_all(only_changed=True)
        check("a check of the changed ones alone does not read them",
              "categories" not in order and changed["categories"] is None
              and "states" not in order and changed["states"] is None,
              str(order[:3]))

        order.clear()
        answer = publish.PublishError("World Anvil did not answer")
        failed = publish.plan_all(only_changed=False)
        check("a failure reading them is said, and the articles are still read",
              failed["categories"]["error"] == "World Anvil did not answer"
              and len(order) > 1, str(failed["categories"]))
    finally:
        (publish.sync_categories, publish.status, publish.sync_states,
         publish._world_article_stubs, publish.pending_histories) = was

    # The file takes what the site lists, and a file that already agrees is
    # left alone. One article stands in, its state turned over and put back.
    entity = pick("an article on World Anvil with a published copy",
                  lambda e: bool(e.wa_id) and (entities.find(e.slug).parent
                                               / "wa-article.bbcode").is_file())
    if entity is None:
        return
    path = entities.find(entity.slug)
    text = path.read_text(encoding="utf-8")
    copy = path.parent / "wa-article.bbcode"
    copied = copy.read_bytes()
    front = entities._frontmatter(text)
    flipped = "private" if front.get("wa_state") == "public" else "public"
    listed = publish._world_article_stubs
    try:
        publish._world_article_stubs = lambda: [
            {"id": entity.wa_id, "state": flipped, "isDraft": True}]
        moved = publish.sync_states(commit=False)
        now = entities._frontmatter(path.read_text(encoding="utf-8"))
        check("a file takes the public/private setting the site lists",
              [u["slug"] for u in moved["updated"]] == [entity.slug]
              and now.get("wa_state") == flipped and now.get("wa_draft") == "true",
              str(moved["updated"]))
        # The copy carries the frontmatter too. Left stale, it failed the
        # suite on the next deploy after 181 files were synced on 12 October.
        check("and its published copy follows",
              f"wa_state: {flipped}" in copy.read_text(encoding="utf-8"))
        again = publish.sync_states(commit=False)
        check("and a file that already agrees is left alone", again["updated"] == [],
              str(again["updated"]))
    finally:
        publish._world_article_stubs = listed
        path.write_text(text, encoding="utf-8", newline="\n")
        copy.write_bytes(copied)


def a_rename_on_the_site_is_followed() -> None:
    """A category renamed in World Anvil's own editor, picked up by reading again.

    A rename made there left every file filed in the category naming a path
    that no longer existed. Categories are known by id under their paths, so
    reading them again says which path became which.
    """
    print("\na category renamed on the site")
    from api import publish
    from wa import categories as wa_categories

    before = [
        {"id": "p", "title": "People", "path": "People", "articles": 1},
        {"id": "n", "title": "Notable Persons", "path": "People / Notable Persons",
         "articles": 1},
        {"id": "s", "title": "Westerra People",
         "path": "People / Notable Persons / Westerra People", "articles": 0},
    ]
    after = [dict(before[0]), dict(before[1]),
             {**before[2], "title": "Westerra (People)",
              "path": "People / Notable Persons / Westerra (People)"}]
    lists = {"now": before}
    rows = [
        SimpleEntity("charles-vii", "People / Notable Persons / Westerra People"),
        SimpleEntity("elias-i", "People / Notable Persons"),
        SimpleEntity("nobody", ""),
    ]
    rewritten: dict[str, str] = {}
    was_calls = (entities.categories, entities.listing, entities.set_frontmatter,
                 wa_categories.refetch_categories)
    try:
        entities.categories = lambda: lists["now"]
        entities.listing = lambda: rows
        entities.set_frontmatter = lambda slug, values: rewritten.__setitem__(
            slug, values["wa_category"])
        wa_categories.refetch_categories = lambda: lists.__setitem__("now", after) or 3
        found = publish.sync_categories(commit=False)
    finally:
        (entities.categories, entities.listing, entities.set_frontmatter,
         wa_categories.refetch_categories) = was_calls
    check("reading again names the category renamed on the site",
          found["renamed"] == [{"from": "People / Notable Persons / Westerra People",
                                "to": "People / Notable Persons / Westerra (People)"}],
          str(found["renamed"]))
    check("and moves the file filed in it, and only that one",
          rewritten == {"charles-vii": "People / Notable Persons / Westerra (People)"},
          str(rewritten))

    # A renamed parent moves every path below it, and each file keeps the rest
    # of its own path.
    after = [{**before[0], "title": "Folk", "path": "Folk"},
             {**before[1], "path": "Folk / Notable Persons"},
             {**before[2], "path": "Folk / Notable Persons / Westerra People"}]
    lists["now"] = before
    rewritten.clear()
    try:
        entities.categories = lambda: lists["now"]
        entities.listing = lambda: rows
        entities.set_frontmatter = lambda slug, values: rewritten.__setitem__(
            slug, values["wa_category"])
        wa_categories.refetch_categories = lambda: lists.__setitem__("now", after) or 3
        publish.sync_categories(commit=False)
    finally:
        (entities.categories, entities.listing, entities.set_frontmatter,
         wa_categories.refetch_categories) = was_calls
    check("a parent renamed there carries every file below it",
          rewritten == {"charles-vii": "Folk / Notable Persons / Westerra People",
                        "elias-i": "Folk / Notable Persons"}, str(rewritten))

    # The list read again somewhere else first, so before and after agree and
    # no move shows. Files naming the gone path were stranded there for good.
    # The article as last read holds its category by id, and a category of
    # the same title under that id is the same one moved.
    moved_tree = [dict(before[0]),
                  {**before[2], "path": "People / Westerra People"}]
    gone = "People / Notable Persons / Westerra People"
    held = pathlib.Path(tempfile.mkdtemp())
    (held / "w1.json").write_text('{"category": {"id": "s"}}', encoding="utf-8")
    (held / "w2.json").write_text('{"category": {"id": "p"}}', encoding="utf-8")

    def follow(rows_now: list) -> dict:
        rewritten.clear()
        was_cache = wa_categories.CACHE
        try:
            entities.categories = lambda: moved_tree
            entities.listing = lambda: rows_now
            entities.set_frontmatter = lambda slug, values: rewritten.__setitem__(
                slug, values["wa_category"])
            wa_categories.refetch_categories = lambda: 2
            wa_categories.CACHE = held
            publish.sync_categories(commit=False)
        finally:
            (entities.categories, entities.listing, entities.set_frontmatter,
             wa_categories.refetch_categories) = was_calls
            wa_categories.CACHE = was_cache
        return dict(rewritten)

    try:
        # Listed first on purpose: w2's article sits under a category of
        # another title, and w3 has no copy, so neither places the path
        # itself. Charles VII's does, and every file naming it follows.
        placed = follow([SimpleEntity("renamed", gone, "w2"),
                         SimpleEntity("charles-vii", gone, "w1"),
                         SimpleEntity("unread", gone, "w3")])
        unplaced = follow([SimpleEntity("renamed", gone, "w2"),
                           SimpleEntity("unread", gone, "w3")])
    finally:
        shutil.rmtree(held, ignore_errors=True)
    check("a file left naming a gone path follows an article's category id",
          placed == {slug: "People / Westerra People"
                     for slug in ("renamed", "charles-vii", "unread")}, str(placed))
    check("but not to a category of another title, nor with nothing to go on",
          unplaced == {}, str(unplaced))


class SimpleEntity:
    """Enough of an entity for the category checks: its slug and its filing."""

    def __init__(self, slug: str, category: str, wa_id: str | None = None) -> None:
        self.slug = slug
        self.category = category
        self.wa_id = wa_id


class _StandIn:
    """The push module with the network taken out, for the check above."""

    def __init__(self, cache: pathlib.Path) -> None:
        self.CACHE = cache

    def fetch(self, _wa_id: str) -> dict:
        return {}

    def local_fields(self, _path) -> dict:
        return {}

    def normalise(self, text: str) -> str:
        return (text or "").strip()


def a_bulk_pull_carries_on_past_a_failure() -> None:
    """Pulling many articles, which is the other direction from pushing many.

    The check on the publish page works out what each file would send, so an
    article somebody edited on the site reads as a conflict and nothing more.
    Knowing that something differs is not knowing what differs, and the answer
    only exists reading the other way round.

    Both halves stand in for World Anvil here. The loop, the shape and the
    stopping are the parts worth checking, and none of them needs a network.
    """
    print("\npulling many at once")
    from api import publish

    real_status, real_pull = publish.pull_status, publish.pull
    try:
        publish.pull_status = lambda slug: {
            "slug": slug, "tracked": True, "wa_id": "x",
            "url": f"https://example.invalid/{slug}", "updateDate": "2026-09-20",
            "sections": [{"key": "history", "label": "History"}],
            "rows": [{"key": "sex", "label": "Sex"}],
            "metadata": [{"key": "icon", "label": "icon",
                          "local": "ra-campfire", "live": "ra-tree"}],
            "blank": [{"key": "culture", "label": "Culture"}],
            "composed": [], "uncommitted": [],
        }
        plan = publish.pull_plan_all([EASTMARCH, NORLAND])
        check("a plan names the fields coming back, not just the articles",
              [e["sections"] for e in plan["entries"]] == [["History"], ["History"]],
              str(plan["entries"])[:90])
        check("and the short values apart from the prose",
              plan["entries"][0]["rows"] == ["Sex"], str(plan["entries"][0]))
        check("a field the site holds empty is named and not counted as coming",
              plan["entries"][0]["blank"] == ["Culture"])
        # A bare "icon" beside a title told nobody what the icon is, or what
        # it would become. Both sides are short enough to show.
        check("a property carries what it is now and what it would become",
              plan["entries"][0]["metadata"]
              == [{"label": "icon", "from": "ra-campfire", "to": "ra-tree"}],
              str(plan["entries"][0]["metadata"]))
        check("how many have anything to bring back is counted",
              plan["coming"] == 2, str(plan["coming"]))

        gone = publish.pull_plan_all([EASTMARCH, "no-such-entity"])
        check("an entity that is not here is reported rather than raising",
              [u["slug"] for u in gone["unreadable"]] == ["no-such-entity"],
              str(gone["unreadable"]))
        check("and the rest of the batch is still read",
              len(gone["entries"]) == 1)

        # An article the file already matches has nothing coming, and must not
        # be offered as though it had.
        publish.pull_status = lambda slug: {
            "slug": slug, "tracked": True, "wa_id": "x", "url": None,
            "updateDate": None, "sections": [], "rows": [], "metadata": [],
            "blank": [], "composed": [], "uncommitted": [],
        }
        quiet = publish.pull_plan_all([EASTMARCH])
        check("one the file already matches is listed with nothing coming",
              quiet["coming"] == 0 and len(quiet["entries"]) == 1,
              str(quiet)[:90])

        # The performing half. A failure on one must not take the rest with it.
        seen = []

        def flaky(slug, commit=True):  # noqa: ANN001, ARG001
            seen.append(slug)
            if slug == NORLAND:
                raise publish.PublishError("World Anvil said no")
            return {"pulled": ["History"], "failed": [], "kept": None,
                    "commit": None}

        publish.pull = flaky
        out = publish.pull_all([EASTMARCH, NORLAND, SOUTHMERE])
        check("a failure on one does not stop the others",
              seen == [EASTMARCH, NORLAND, SOUTHMERE], str(seen))
        check("and it is reported by name",
              [f["slug"] for f in out["failed"]] == [NORLAND], str(out["failed"]))
        check("what landed is listed with the fields that landed",
              [(r["slug"], r["pulled"]) for r in out["pulled"]]
              == [(EASTMARCH, ["History"]), (SOUTHMERE, ["History"])],
              str(out["pulled"]))

        # One article going unanswered is World Anvil being slow, and a sweep
        # of the whole corpus once ended forty articles in because of it. It
        # goes to the back and is asked again.
        import requests
        asked = []

        def slow_once(slug, commit=True):  # noqa: ANN001, ARG001
            asked.append(slug)
            if slug == EASTMARCH and asked.count(EASTMARCH) == 1:
                raise publish._failure(requests.exceptions.Timeout("slow"),
                                       "reading the article")
            return {"pulled": ["History"], "failed": [], "kept": None,
                    "commit": None}

        publish.pull = slow_once
        out = publish.pull_all([EASTMARCH, NORLAND, SOUTHMERE])
        check("one unanswered article does not stop the rest",
              asked[:3] == [EASTMARCH, NORLAND, SOUTHMERE], str(asked))
        check("and is asked again once they are done",
              asked == [EASTMARCH, NORLAND, SOUTHMERE, EASTMARCH], str(asked))
        check("its first failure is gone once the second try lands",
              out["failed"] == [] and len(out["pulled"]) == 3, str(out)[:120])

        # Nothing answering at all is different: the rest would each wait out
        # a timeout first, so the loop stops instead.
        stopped = []

        def dead(slug, commit=True):  # noqa: ANN001, ARG001
            stopped.append(slug)
            raise publish._failure(requests.exceptions.ConnectionError("gone"),
                                   "reading the article")

        publish.pull = dead
        everyone = [EASTMARCH, NORLAND, SOUTHMERE, SUNHOLD, WESTERRA]
        out = publish.pull_all(everyone)
        check("but several in a row unanswered stops it there",
              stopped == everyone[:publish.UNANSWERED_IN_A_ROW], str(stopped))
        check("and every one it gave up on is reported",
              [f["slug"] for f in out["failed"]] == stopped, str(out["failed"]))
        check("and a run where nothing landed is not called verified",
              out["verified"] is False, str(out["verified"]))

        # `all` of nothing is true, which once made an empty run report itself
        # verified. The push half had the same bug.
        publish.pull = lambda slug, commit=True: {  # noqa: ARG005
            "pulled": [], "failed": [], "kept": None, "commit": None}
        empty = publish.pull_all([EASTMARCH])
        check("nor is one where every article already matched",
              empty["verified"] is False and len(empty["quiet"]) == 1,
              str(empty))
    finally:
        publish.pull_status, publish.pull = real_status, real_pull


def a_job_outlives_its_page() -> None:
    """A check, push or pull runs on the backend, and the page only watches.

    It ran as a loop in the page, so leaving the page ended it: a full check is
    a hundred and fifty requests, and one click on an article in the list
    threw them away. The job has to count itself off as it goes, hand over
    what it has found so far, stop between articles when asked and not in the
    middle of one, refuse a second job beside it, and keep its answer for a
    page that comes back after it has finished.

    World Anvil is stood in for throughout; the loop is what is checked.
    """
    print("\na job that outlives its page")
    import threading
    import time as clock
    from api import jobs
    from api import main as routes
    from api import publish

    # The throttle below is switched off by replacing time.sleep, which is the
    # one time module everything shares, so these waits keep the real one.
    # Without it they spun flat out against the job's thread, and the check
    # took twenty to thirty seconds where it needs one.
    pause = clock.sleep

    # Generous, because reading the corpus listing off the synced folder has taken
    # longer than five seconds on a bad run.
    def settled(limit: float = 60.0) -> dict:
        ends = clock.monotonic() + limit
        while clock.monotonic() < ends:
            now = jobs.current()
            if not now["running"]:
                return now
            pause(0.02)
        return jobs.current()

    # Held at the second article until released, so the job can be looked at
    # while it is still going.
    gate = threading.Event()
    heard: list[tuple[int, int, str, int]] = []
    was_push, was_sleep = publish.push, publish.time.sleep

    def held_push(slug, commit=True, force=False, homepage=True):  # noqa: ANN001, ARG001
        if slug == NORLAND:
            gate.wait(60)
        return {"pushed": ["history"], "failed": [], "verified": True,
                "commit": None}

    def work(watch):  # noqa: ANN001
        def listening(done, total, now, found):  # noqa: ANN001
            heard.append((done, total, now, len(found["pushed"])))
            return watch(done, total, now, found)
        return publish.push_all([EASTMARCH, NORLAND, SOUTHMERE], listening)

    try:
        publish.push = held_push
        publish.time.sleep = lambda seconds: None
        started = jobs.start("push", work)
        check("starting a job answers at once, already running",
              started["running"] and started["kind"] == "push", str(started)[:90])
        try:
            jobs.start("check", lambda watch: {})
            check("a second job beside it is refused", False, "it started")
        except jobs.Busy as exc:
            check("a second job beside it is refused, and says which is going",
                  "push" in str(exc).lower(), str(exc))

        ends = clock.monotonic() + 60
        while clock.monotonic() < ends and jobs.current()["now"] != "Norland":
            pause(0.02)
        midway = jobs.current()
        check("while it runs it says how far it has got and which is in hand",
              midway["done"] == 1 and midway["total"] == 3
              and midway["now"] == "Norland", str(midway)[:120])
        check("and hands over what it has found so far",
              [r["slug"] for r in (midway["result"] or {}).get("pushed", [])]
              == [EASTMARCH], str(midway["result"])[:90])
        check("the page can ask while it runs",
              routes.publish_job()["id"] == started["id"])

        # Asked to stop while the second is in hand: that one finishes, since
        # stopping halfway through a push would leave an article half sent,
        # and the third is never started.
        jobs.stop()
        gate.set()
        ended = settled()
        check("stopping lets the article in hand finish and starts no other",
              [r["slug"] for r in ended["result"]["pushed"]] == [EASTMARCH, NORLAND],
              str(ended["result"])[:120])
        check("and a stopped job says so, and how far it got",
              ended["stopped"] and ended["done"] == 2 and not ended["running"],
              str({k: ended[k] for k in ("stopped", "done", "running")}))
        check("its answer is kept for a page that comes back afterwards",
              routes.publish_job()["result"]["pushed"] == ended["result"]["pushed"])
        check("the loop was told before every article it started, not after",
              [h[:3] for h in heard[:2]] == [(0, 3, "Eastmarch"), (1, 3, "Norland")],
              str(heard))

        # Run to the end, a finished job counts everything.
        gate.set()
        jobs.start("push", work)
        whole = settled()
        check("a job left alone reads to the end and counts all of it",
              whole["done"] == 3 and not whole["stopped"]
              and len(whole["result"]["pushed"]) == 3, str(whole)[:120])

        # A job that raises is a finished job with the reason, not a thread
        # that dies and leaves the page watching forever.
        def broken(watch):  # noqa: ANN001, ARG001
            raise publish.PublishError("World Anvil said no")
        jobs.start("check", broken)
        failed = settled()
        check("a job that raises ends, and says why",
              not failed["running"] and failed["error"] == "World Anvil said no",
              str(failed)[:120])
        first = failed["id"]
        # Shaped like a real answer: the contract check further on reads
        # whatever job this leaves behind against the editor's types.
        jobs.start("create", lambda watch: {"created": [], "failed": []})
        check("every job has an id of its own",
              settled()["id"] != first)
    finally:
        gate.set()
        settled()
        publish.push, publish.time.sleep = was_push, was_sleep

    # The route refuses what it cannot run before anything starts.
    from fastapi import HTTPException
    for body, why in ((routes.JobRequest(kind="delete"), "an unknown kind"),
                      (routes.JobRequest(kind="push"), "a push naming nothing")):
        try:
            routes.publish_job_start(body)
            check(f"{why} is refused", False, "it started")
        except HTTPException as exc:
            check(f"{why} is refused", exc.status_code == 400, str(exc.detail))
    check("and neither left a job running", not jobs.current()["running"])


def a_date_alone_is_taken_as_read() -> None:
    """A conflict that is only a date settles instead of recurring.

    Opening an article in World Anvil's editor saves it, which moves its date
    without changing a word. Only a push or a pull recorded a new reading, and
    neither had anything to do, so the same articles were called changed on
    the site on every check, and asking what changed said "nothing" each time.

    Run on the real comparison, with the live article stood in for by the
    cached one: the same article with its date moved, and then with its text
    moved too, which must stay a conflict.
    """
    print("\na moved date with nothing behind it")
    import json
    import shutil
    import tempfile
    from api import publish
    from wa import push as wa_push

    class _Site:
        """The real push module, with the network and the cache taken out."""

        def __init__(self, cache: pathlib.Path, live: dict) -> None:
            self.CACHE = cache
            self.live = live

        def __getattr__(self, name):  # noqa: ANN001, ANN204
            return getattr(wa_push, name)

        def fetch(self, _wa_id: str) -> dict:
            return json.loads(json.dumps(self.live))

    clean = entities.uncommitted()
    dirty = entities.dirty()
    chosen = None
    with tempfile.TemporaryDirectory() as scratch:
        cache = pathlib.Path(scratch)
        was = publish._push_module, publish.record
        recorded: list[str] = []
        try:
            publish.record = recorded.append
            # One whose file and cached copy agree, found the way a check
            # would: the same reading on both sides, and nothing to send.
            # It needs some text in a field, for the part below that edits it
            # on the "site". Taking the first that agreed found Ormath on the
            # server, a new species with no prose yet, and the deploy that runs
            # this suite was refused over it.
            def text_field(cached: dict, template: str) -> str | None:
                keys = {f.key for f in wa_templates.fields(template)}
                return next((k for k, v in cached.items()
                             if isinstance(v, str) and len(v) > 40 and k in keys), None)

            for entity in entities.listing():
                if not entity.wa_id or dirty.get(entity.slug) or entity.slug in clean:
                    continue
                source = wa_push.CACHE / f"{entity.wa_id}.json"
                if not source.is_file():
                    continue
                cached = json.loads(source.read_text(encoding="utf-8"))
                if text_field(cached, entity.template) is None:
                    continue
                shutil.copy(source, cache / source.name)
                publish._push_module = lambda: _Site(cache, cached)
                plan = publish.status(entity.slug)
                if not plan["conflict"] and not publish._payload(plan):
                    chosen = (entity, cached)
                    break
            check("an article whose file and cached copy agree is found",
                  chosen is not None)
            if chosen is None:
                return
            entity, cached = chosen

            moved = {**cached, "updateDate": {**(cached.get("updateDate") or {}),
                                              "date": "2099-01-01 00:00:00.000000"}}
            shutil.copy(wa_push.CACHE / f"{entity.wa_id}.json",
                        cache / f"{entity.wa_id}.json")
            publish._push_module = lambda: _Site(cache, moved)
            recorded.clear()
            plan = publish.status(entity.slug)
            check(f"a date moved on its own is not a conflict ({entity.slug})",
                  plan["conflict"] is None and plan["settled"] is not None,
                  str(plan["settled"]))
            kept = json.loads((cache / f"{entity.wa_id}.json").read_text(encoding="utf-8"))
            check("and the new date is kept as read, so the next check agrees",
                  kept["updateDate"]["date"] == "2099-01-01 00:00:00.000000"
                  and recorded == [entity.slug])
            again = publish.status(entity.slug)
            check("so the next check has no conflict and nothing to settle",
                  again["conflict"] is None and again["settled"] is None)

            # The same, with text changed on the site under a heading. That is
            # somebody's work, and stays a conflict.
            key = text_field(cached, entity.template)
            if key is None:
                check("a field with text to change is found", False, entity.slug)
                return
            edited = {**moved, key: cached[key] + " Added on the site.",
                      "updateDate": {**moved["updateDate"],
                                     "date": "2099-02-02 00:00:00.000000"}}
            publish._push_module = lambda: _Site(cache, edited)
            recorded.clear()
            plan = publish.status(entity.slug)
            check("a date moved with text behind it is still a conflict",
                  plan["conflict"] is not None and plan["settled"] is None
                  and recorded == [], str(plan["conflict"]))

            # A picture added on the site while the file has work of its own
            # to send: Corabel Hollins and Maribel Ashworth were given
            # portraits minutes after they were created, before their
            # categories had gone. A push never sends a picture, so nothing
            # of the site's is at risk, and the file's work still goes. The
            # file's work is made by giving both readings a different value in
            # one field, so the file differs from a site that has not moved.
            elsewhere = {**cached, key: cached[key] + " An older reading."}
            (cache / f"{entity.wa_id}.json").write_text(
                json.dumps(elsewhere), encoding="utf-8")
            pictured = {**elsewhere, "portrait": {"id": 8035502, "title": "New.png"},
                        "wordcount": 999, "editor": "code",
                        "updateDate": {**moved["updateDate"],
                                       "date": "2099-03-03 00:00:00.000000"}}
            publish._push_module = lambda: _Site(cache, pictured)
            recorded.clear()
            plan = publish.status(entity.slug)
            check("a picture added on the site is not a conflict",
                  plan["conflict"] is None and plan["settled"] is not None,
                  str(plan["conflict"]))
            check("and what the file has to send is still sent",
                  key in publish._payload(plan) and recorded == [],
                  str(sorted(publish._payload(plan))))

            # Changed on the site to what the file already says: Daikol's
            # category and type were set after its reading was taken, to what
            # its file names. Neither a push nor a pull has anything to do, and
            # calling it a conflict looped forever.
            behind = {**cached, key: cached[key] + " What the site used to say."}
            (cache / f"{entity.wa_id}.json").write_text(
                json.dumps(behind), encoding="utf-8")
            caught_up = {**cached, "updateDate": {**moved["updateDate"],
                                                  "date": "2099-04-04 00:00:00.000000"}}
            publish._push_module = lambda: _Site(cache, caught_up)
            recorded.clear()
            plan = publish.status(entity.slug)
            check("a field changed on the site to what the file says is not a conflict",
                  plan["conflict"] is None and plan["settled"] is not None
                  and recorded == [entity.slug], str(plan["conflict"]))
        finally:
            publish._push_module, publish.record = was


def creating_sends_the_rest() -> None:
    """Creating an article sends its category, icon and linked rows too.

    The creating request carries the text alone, and creating then recorded
    the whole file in the manifest, so every later check believed the site
    held the category and never read the article again. Corabel Hollins and
    Maribel Ashworth were created that way and sat uncategorised.

    World Anvil, the file and the push are stood in for; what is checked is
    that a push follows, and that the manifest is left alone when it fails.
    """
    print("\ncreating an article")
    import tempfile
    import requests
    from types import SimpleNamespace
    from api import publish

    with tempfile.TemporaryDirectory() as scratch:
        root = pathlib.Path(scratch)
        canon = root / "probe" / "canon.md"
        canon.parent.mkdir()
        canon.write_text("---\nentity: probe\ntype: person\nwa_template: person\n"
                         "wa_category: People\n---\n\n# Probe d'Été — Working Source"
                         "\n\n## Personal History\n\nText.\n",
                         encoding="utf-8", newline="\n")
        (root / "cache").mkdir()
        site = SimpleNamespace(CACHE=root / "cache",
                               fetch=lambda wa_id: {"id": wa_id})
        pushes: list[tuple[str, bool]] = []
        recorded: list[str] = []
        was = (publish._push_module, publish.push, publish.record, entities.find,
               requests.put, publish.ensure_category)

        def outcome(answer):  # noqa: ANN001, ANN202
            def push(slug, commit=True, force=False, homepage=True):  # noqa: ANN001, ARG001
                pushes.append((slug, commit))
                if isinstance(answer, Exception):
                    raise answer
                return answer
            return push

        try:
            publish._push_module = lambda: site
            publish.record = recorded.append
            entities.find = lambda slug: canon
            # Making the category asks the site which ones it has, whenever the
            # local list lacks it, as it does in a copy with no world beside it.
            # creating_makes_its_category checks that part.
            publish.ensure_category = lambda path: []
            sent: list[dict] = []
            requests.put = lambda *a, **k: (sent.append(k.get("json") or {}),
                                            SimpleNamespace(
                status_code=200, ok=True, json=lambda: {"id": "new-article"}))[1]
            publish.push = outcome({"pushed": ["category", "icon"], "failed": [],
                                    "commit": {"committed": True, "sha": "abc"}})
            made = publish.create("probe", commit=False)
            # Publish All creates with no title, and the folder name is not one.
            check("creating with no title given names the article from its heading",
                  [s.get("title") for s in sent] == ["Probe d'Été"],
                  str([s.get("title") for s in sent]))
            check("creating pushes the rest straight after",
                  pushes == [("probe", False)]
                  and made["pushed"] == ["category", "icon"], str(made))
            check("and the id is in the file before that push reads it",
                  "wa_id: new-article" in canon.read_text(encoding="utf-8"))
            check("the manifest is left to the push, not claimed by the create",
                  recorded == [], str(recorded))

            # The article exists whatever happens next, so a failed push is
            # reported, not raised — and nothing claims the file was sent, so
            # the next check reads it and offers the rest.
            canon.write_text(canon.read_text(encoding="utf-8").replace(
                "wa_id: new-article\n", ""), encoding="utf-8", newline="\n")
            pushes.clear()
            publish.push = outcome(publish.PublishError("the category is not on World Anvil"))
            made = publish.create("probe", commit=False)
            check("a push that fails after creating is reported, not raised",
                  made["wa_id"] == "new-article"
                  and "category" in made["reason"] and pushes, str(made))
            check("and nothing records the file as sent", recorded == [])
        finally:
            (publish._push_module, publish.push, publish.record, entities.find,
             requests.put, publish.ensure_category) = was


def creating_makes_its_category() -> None:
    """Creating an article makes the categories its file names first.

    A whole new branch of the world's categories arrived with the Legacy of
    Meridia import, named in thirty-odd files, and creating each article
    into a category that did not exist left it filed nowhere. A push still
    refuses an unknown path, since a slip typed by hand would otherwise
    become a category of its own.

    World Anvil is stood in for by a table of known paths that each creation
    adds to.
    """
    print("\ncreating makes its category")
    from api import publish

    known = {"People": {"id": "p", "title": "People", "path": "People"}}
    asked: list[tuple[str, str]] = []
    from wa import categories as wa_categories
    was = (publish._category_by_path, publish.create_category,
           publish._push_module)
    was_site = (wa_categories.list_categories, wa_categories.parent_of,
                wa_categories.remember_category)
    # What the site holds beyond the local list, and each one's parent.
    site: list[dict] = []
    parents: dict[str, str | None] = {}

    def remember(cat_id, title, parent):  # noqa: ANN001, ANN202
        above = next((k for k, v in known.items() if v["id"] == parent), "")
        path = f"{above} / {title}" if above else title
        known[path] = {"id": cat_id, "title": title, "path": path}

    def make(title, parent=""):  # noqa: ANN001, ANN202
        asked.append((title, parent))
        path = f"{parent} / {title}" if parent else title
        held = path.replace("(", "").replace(")", "")
        known[held] = {"id": held, "title": title, "path": held}
        return {"path": held}

    try:
        publish._category_by_path = lambda: dict(known)
        publish.create_category = make
        publish._push_module = lambda: type("Site", (), {"THROTTLE": 0})
        wa_categories.list_categories = lambda: list(site)
        wa_categories.parent_of = lambda cat_id: parents.get(cat_id)
        wa_categories.remember_category = remember

        check("a path the world has is missing nothing",
              publish.missing_categories("People") == []
              and publish.missing_categories("") == [])
        check("a new branch is missing every level, the top first",
              publish.missing_categories("Legacy / Characters / Civilians")
              == ["Legacy", "Legacy / Characters",
                  "Legacy / Characters / Civilians"])
        made = publish.ensure_category("People / Civilians")
        check("only the missing level is made, under the one that exists",
              made == ["People / Civilians"]
              and asked == [("Civilians", "People")], str(asked))
        asked.clear()
        publish.ensure_category("Legacy / Characters")
        publish.ensure_category("Legacy / Characters / Pilots")
        check("a sibling made later reuses the branch already made",
              asked == [("Legacy", ""), ("Characters", "Legacy"),
                        ("Pilots", "Legacy / Characters")], str(asked))
        try:
            publish.ensure_category("Legacy / Staff (old)")
            refused = False
        except publish.PublishError:
            refused = True
        check("a title World Anvil stores differently stops the create", refused)
        known["Westland / Cities"] = {"id": "oc", "title": "Cities", "path": "Westland / Cities"}
        known["Eastland / Cities"] = {"id": "or", "title": "Cities", "path": "Eastland / Cities"}
        check("an ambiguous bare title is left for the push to report",
              publish.missing_categories("Cities") == [])

        # A run that stopped partway made a level the local list never learned
        # of. The site is asked first, so it is taken and not made twice; a
        # same-titled category under another parent is not.
        site[:] = [{"id": "elsewhere", "title": "Vehicles"},
                   {"id": "stray", "title": "Vehicles"}]
        parents.update({"elsewhere": "p", "stray": "Legacy"})
        asked.clear()
        made = publish.ensure_category("Legacy / Vehicles / Ships")
        check("a level the site already has under that parent is taken, not made",
              asked == [("Ships", "Legacy / Vehicles")]
              and known["Legacy / Vehicles"]["id"] == "stray"
              and made == ["Legacy / Vehicles / Ships"], str(asked))

        # A push still refuses the path, and the check names what making it
        # would take, so the page can offer to.
        with tempfile.TemporaryDirectory() as scratch:
            canon = pathlib.Path(scratch) / "canon.md"
            canon.write_text("---\nentity: probe\nwa_template: person\n"
                             "wa_category: Legacy / Civilians\n---\n\n# Probe\n",
                             encoding="utf-8", newline="\n")
            refusal = [m for m in publish._metadata_plan(canon, {})
                       if m["key"] == "category"]
            check("a push refuses an unknown category and names what it lacks",
                  len(refusal) == 1 and "payload" not in refusal[0]
                  and refusal[0].get("newCategories") == ["Legacy / Civilians"],
                  str(refusal))
    finally:
        (publish._category_by_path, publish.create_category,
         publish._push_module) = was
        (wa_categories.list_categories, wa_categories.parent_of,
         wa_categories.remember_category) = was_site


def a_stale_index_is_not_work() -> None:
    """An older git index put back by the sync client is not work waiting to commit.

    `.git` sits in a synced folder with the rest of the repository, and the sync client put
    back a copy of the index from another computer: yesterday's staged
    version of Bethany Fennick, over a commit made that morning. `git
    status` read that as work, the publish page offered her to commit, the
    push had nothing new to commit, and the next check offered her again.

    Real git, on a scratch repository.
    """
    print("\na stale git index")
    import shutil
    import subprocess
    import tempfile
    from api import publish

    root = pathlib.Path(tempfile.mkdtemp(prefix="selftest-index-"))
    try:
        def git(*args):  # noqa: ANN002, ANN202
            return subprocess.run(("git", *args), cwd=str(root),
                                  capture_output=True, text=True)

        git("init", "-q")
        git("config", "user.email", "selftest@example.invalid")
        git("config", "user.name", "Selftest")
        (root / "entity").mkdir()
        canon = root / "entity" / "canon.md"
        canon.write_text("yesterday\n", encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-q", "-m", "yesterday")
        old = git("rev-parse", "HEAD:entity/canon.md").stdout.strip()
        canon.write_text("this morning\n", encoding="utf-8", newline="\n")
        git("add", "-A")
        git("commit", "-q", "-m", "this morning")
        # The index goes back to yesterday's version; the file and the last
        # commit agree on this morning's.
        git("update-index", "--cacheinfo", f"100644,{old},entity/canon.md")
        status = git("status", "--porcelain").stdout
        check("the scratch repository reproduces it: status calls the file changed",
              "entity/canon.md" in status, repr(status))

        check("but measured against the last commit it is not",
              entities.changed_paths(root, "entity") == [],
              str(entities.changed_paths(root, "entity")))
        out = publish._commit_paths(root, ["entity"], "Publish Thing", "Nothing")
        check("and committing it finds nothing to commit",
              not out["committed"] and out["reason"] == "nothing to commit", str(out))
        check("and leaves the index saying what the file says",
              git("status", "--porcelain").stdout.strip() == "",
              git("status", "--porcelain").stdout)

        # Work that is real is still found, staged or not, tracked or new.
        canon.write_text("this afternoon\n", encoding="utf-8", newline="\n")
        (root / "entity" / "new.md").write_text("new\n", encoding="utf-8", newline="\n")
        check("a changed file and a new one are both found",
              entities.changed_paths(root, "entity")
              == ["entity/canon.md", "entity/new.md"],
              str(entities.changed_paths(root, "entity")))
        out = publish._commit_paths(root, ["entity"], "Publish Thing", "Fields sent: x")
        check("and committed", out["committed"]
              and entities.changed_paths(root, "entity") == [], str(out))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def an_article_can_be_made_public_or_private() -> None:
    """The public/private switch: what it sends, and what it believes.

    World Anvil answers a write it quietly ignored with the same success as one
    it kept, so the switch reads the article back and records what the site
    holds. Run on a scratch entity with the site stood in for, once keeping the
    change and once ignoring it.
    """
    print("\npublic or private")
    import tempfile
    from types import SimpleNamespace
    from api import publish

    class _Site:
        def __init__(self, cache: pathlib.Path, keeps: bool) -> None:
            self.CACHE = cache
            self.keeps = keeps
            self.held = {"id": "probe", "state": "private"}
            self.sent: list[dict] = []

        def fetch(self, _wa_id: str) -> dict:
            return dict(self.held)

        def patch(self, _wa_id: str, payload: dict) -> dict:
            self.sent.append(payload)
            if self.keeps:
                self.held.update(payload)
            return {"success": True}

    slug = "selftest-state-probe"
    was = publish._push_module
    try:
        entities.create_entity("Selftest State Probe", "person", "meridia/persons")
        path = entities.find(slug)
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("wa_template: person",
                                     "wa_id: probe-id\nwa_template: person"),
                        encoding="utf-8", newline="\n")
        with tempfile.TemporaryDirectory() as scratch:
            site = _Site(pathlib.Path(scratch), keeps=True)
            publish._push_module = lambda: site
            done = publish.set_state(slug, "public", commit=False)
            check("making an article public sends the state and nothing else",
                  site.sent == [{"state": "public"}], str(site.sent))
            check("and it is believed because it was read back",
                  done["verified"] and done["state"] == "public" and done["changed"],
                  str({k: done[k] for k in ("state", "verified", "changed")}))
            check("the file records what the site holds",
                  done["frontmatter"].get("wa_state") == "public",
                  str(done["frontmatter"]))
            check("and the read-back is the copy a check compares against",
                  (pathlib.Path(scratch) / "probe-id.json").is_file())

            site.sent.clear()
            again = publish.set_state(slug, "public", commit=False)
            check("asking for what it already is sends nothing",
                  site.sent == [] and again["verified"] and not again["changed"])

            stubborn = _Site(pathlib.Path(scratch), keeps=False)
            publish._push_module = lambda: stubborn
            refused = publish.set_state(slug, "public", commit=False)
            check("a change World Anvil did not keep is reported as not taken",
                  not refused["verified"] and refused["state"] == "private",
                  str({k: refused[k] for k in ("state", "verified")}))
            check("and the file says what the site holds, not what was asked",
                  refused["frontmatter"].get("wa_state") == "private")

            # Every article created here starts as a private Draft, and a
            # Draft is kept from readers whatever its state: nineteen switched
            # to public on 29 September were still Drafts and never showed.
            drafted = _Site(pathlib.Path(scratch), keeps=True)
            drafted.held["isDraft"] = True
            publish._push_module = lambda: drafted
            out = publish.set_state(slug, "public", commit=False)
            check("making a Draft public turns Draft off with it",
                  drafted.sent == [{"state": "public", "isDraft": False}]
                  and out["verified"] and out["draft"] is False,
                  str(drafted.sent))
            drafted.sent.clear()
            publish.set_state(slug, "private", commit=False)
            check("making one private leaves Draft alone",
                  drafted.sent == [{"state": "private"}], str(drafted.sent))

            clinging = _Site(pathlib.Path(scratch), keeps=True)
            clinging.held.update(state="public", isDraft=True)
            clinging.patch = lambda _id, payload: (clinging.sent.append(payload),
                                                   clinging.held.update(
                                                       {k: v for k, v in payload.items()
                                                        if k != "isDraft"}))[0]
            publish._push_module = lambda: clinging
            kept = publish.set_state(slug, "public", commit=False)
            check("a Draft World Anvil did not clear is not called public",
                  not kept["verified"] and kept["draft"] is True,
                  str({k: kept[k] for k in ("state", "draft", "verified")}))

        for bad, why in (("hidden", "a state that is not public or private"),):
            try:
                publish.set_state(slug, bad, commit=False)
                check(f"refuses {why}", False, "it was sent")
            except publish.PublishError as exc:
                check(f"refuses {why}", "public or private" in str(exc), str(exc))
    finally:
        publish._push_module = was
        try:
            entities.remove(slug)
        except Exception:  # noqa: BLE001 - cleanup of a scratch entity
            pass
    check("and the scratch entity is gone",
          not any(e.slug == slug for e in entities.listing()))


def how_a_new_article_goes_out_is_chosen() -> None:
    """Public or private, Draft or not, chosen when the article is made.

    Every article went onto World Anvil as a private Draft, and a Draft is
    kept from readers whatever its state, so each had to be switched twice
    once it was up. The choice is made in the New dialog, kept in the file,
    and sent by the creating request. Run on scratch entities.
    """
    print("\nhow a new article goes out")
    from api import publish  # noqa: F401 - the module the route lives beside
    from wa import create as wa_create

    made: list[str] = []
    try:
        entities.create_entity("Selftest Goes Public", "person", "meridia/persons",
                               state="public", draft=False)
        made.append("selftest-goes-public")
        path = entities.find("selftest-goes-public")
        front = entities._frontmatter(path.read_text(encoding="utf-8"))
        check("the choice is written into the file",
              front.get("wa_state") == "public" and front.get("wa_draft") == "false",
              str(front))
        payload = wa_create.build_payload(path, "world")
        check("and the creating request carries it",
              payload["state"] == "public" and payload["isDraft"] is False,
              str({k: payload[k] for k in ("state", "isDraft")}))

        entities.create_entity("Selftest Goes Default", "person", "meridia/persons")
        made.append("selftest-goes-default")
        payload = wa_create.build_payload(entities.find("selftest-goes-default"), "world")
        check("chosen nothing, it goes as a private Draft, as every article did",
              payload["state"] == "private" and payload["isDraft"] is True)

        # A file written before there was a choice carries neither key.
        older = entities.find("selftest-goes-default")
        text = older.read_text(encoding="utf-8")
        older.write_text(text.replace("wa_state: private\n", "").replace("wa_draft: true\n", ""),
                         encoding="utf-8", newline="\n")
        payload = wa_create.build_payload(older, "world")
        check("and so does a file from before there was a choice",
              payload["state"] == "private" and payload["isDraft"] is True)

        changed = entities.set_frontmatter("selftest-goes-default",
                                           {"wa_state": "public", "wa_draft": "false"})
        check("until it is created, the choice can be changed",
              changed["frontmatter"].get("wa_state") == "public"
              and changed["frontmatter"].get("wa_draft") == "false")
        try:
            entities.set_frontmatter("selftest-goes-default", {"wa_state": "hidden"})
            check("a state that is neither is refused", False, "it was saved")
        except ValueError:
            check("a state that is neither is refused", True)

        # Once on World Anvil the keys say what the site holds, and the switch
        # changes them; saving them here is refused.
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("wa_template: person", "wa_id: probe\nwa_template: person"),
                        encoding="utf-8", newline="\n")
        try:
            entities.set_frontmatter("selftest-goes-public", {"wa_state": "private"})
            check("once it is on World Anvil, the file's choice is not the way to change it",
                  False, "it was saved")
        except ValueError as exc:
            check("once it is on World Anvil, the file's choice is not the way to change it",
                  "switch" in str(exc), str(exc))
    finally:
        for slug in made:
            try:
                entities.remove(slug)
            except Exception:  # noqa: BLE001 - cleanup of a scratch entity
                pass
    check("and the scratch entities are gone",
          not any(e.slug.startswith("selftest-goes") for e in entities.listing()))


def a_check_reads_only_what_moved() -> None:
    """A check of everything answers an unchanged article from its last copy.

    The world listing gives every article's date in a few requests. An article
    whose saved copy carries that same date is what the site holds, and reading
    it again would only repeat the copy; anything else is fetched and kept for
    the next check. The copies a push keeps are never written by a check: they
    are what a push compares against to refuse writing over an edit made on
    the site.
    """
    print("\na check reads only what moved on the site")
    import json
    from api import publish

    scratch = pathlib.Path(tempfile.mkdtemp())
    fetched = []

    class _Site:
        CACHE = scratch / "articles"

        @staticmethod
        def fetch(wa_id):
            fetched.append(wa_id)
            return {"id": wa_id, "updateDate": {"date": "new"}}

    _Site.CACHE.mkdir()
    (_Site.CACHE / "pushed.json").write_text(json.dumps({"updateDate": {"date": "same"}}),
                                             encoding="utf-8")
    was = publish.CHECKED
    publish.CHECKED = scratch / "checked"
    try:
        copy, read = publish._read_for_check(_Site, "pushed", "same")
        check("an article unchanged since it was pushed answers from that copy",
              not read and not fetched and copy["updateDate"]["date"] == "same")
        _, read = publish._read_for_check(_Site, "pushed", "moved")
        check("one whose date moved is read from the site",
              read and fetched == ["pushed"], str(fetched))
        check("and what the check read is kept apart from the push's copy",
              (publish.CHECKED / "pushed.json").is_file()
              and json.loads((_Site.CACHE / "pushed.json").read_text(encoding="utf-8"))
              ["updateDate"]["date"] == "same")
        _, read = publish._read_for_check(_Site, "pushed", "new")
        check("so the next check answers from what this one read",
              not read and fetched == ["pushed"], str(fetched))
        _, read = publish._read_for_check(_Site, "never-read", None)
        check("an article the listing did not give is read from the site",
              read and fetched[-1] == "never-read", str(fetched))
    finally:
        publish.CHECKED = was
        shutil.rmtree(scratch, ignore_errors=True)


def a_renamed_title_goes_out() -> None:
    """A title changed in the app is sent; a heading that always differed is not.

    The rename changed only the file, so 71 Westerra articles kept their old
    titles on World Anvil. Sending every heading would be worse: "Meridia"
    against "Meridia Moon" and a dozen like it differ for no reason anyone
    chose. So the rename leaves a mark, and only a marked title goes out.
    """
    print("\na renamed title")
    from api import publish
    from wa import manifest as wa_manifest

    entity = pick("an article on World Anvil whose title matches the site's",
                  lambda e: bool(e.wa_id) and e.slug in wa_manifest.load()
                  and "titleWas" not in wa_manifest.load()[e.slug])
    if not entity:
        return
    path = entities.find(entity.slug)
    before, rows_before = path.read_bytes(), wa_manifest.MANIFEST.read_bytes()
    old = entity.title
    try:
        live = {"title": old}
        check("an unrenamed article sends no title",
              not [m for m in publish._metadata_plan(path, live) if m["key"] == "title"])
        entities.rename(entity.slug, title=old + " Selftest")
        check("renaming it here marks the title the site had",
              wa_manifest.load()[entity.slug].get("titleWas") == old)
        check("and marks it as work for a check of the changed ones",
              entities.dirty()[entity.slug])
        item = next((m for m in publish._metadata_plan(path, live) if m["key"] == "title"), {})
        check("so the new title is sent", item.get("payload") == old + " Selftest", str(item))
        moved = {"title": "Something Else"}
        item = next((m for m in publish._metadata_plan(path, moved) if m["key"] == "title"), {})
        check("unless the site renamed it to something else meanwhile",
              "payload" not in item and bool(item.get("problem")), str(item))
        check("and once the site carries it, nothing is owed",
              not [m for m in publish._metadata_plan(path, {"title": old + " Selftest"})
                   if m["key"] == "title"])
    finally:
        put_back(path, before)
        wa_manifest.MANIFEST.write_bytes(rows_before)
