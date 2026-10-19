"""The full comparison with World Anvil, and settling what it finds."""

from __future__ import annotations

import json
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
from api import entities  # noqa: E402

from .report import check  # noqa: E402


def a_sync_settles_what_was_picked() -> None:
    """Each difference listed with both versions, and each side applied.

    Run on a scratch entity with the site stood in for. One field is written
    differently on each side, and one the site holds while the file has no
    heading for it: the case that left Connor's dropped sections on the site,
    since a file without the heading says nothing about the field.
    """
    print("\nfull sync")
    from api import publish, sync
    from wa import push as wa_push
    from wa import templates as wa_templates
    from wa import titles as wa_titles

    class _Site:
        """The real push module, with the network and the cache taken out."""

        THROTTLE = 0

        def __init__(self, cache: pathlib.Path, held: dict) -> None:
            self.CACHE = cache
            self.held = held
            self.sent: list[dict] = []

        def __getattr__(self, name):  # noqa: ANN001, ANN204
            return getattr(wa_push, name)

        def fetch(self, _wa_id: str) -> dict:
            return json.loads(json.dumps(self.held))

        def patch(self, _wa_id: str, payload: dict) -> dict:
            self.sent.append(payload)
            self.held.update(payload)
            self.held["updateDate"] = {"date": f"2099-01-02 00:00:{len(self.sent):02d}"}
            return {"success": True}

    slug = "selftest-sync-probe"
    labels = wa_templates.publishable("person")
    both, dropped, untouched = "Personal History", "Employment", "Education"
    check("the Character template has the fields this probe writes",
          all(label in labels for label in (both, dropped, untouched)),
          ", ".join(list(labels)[:6]))
    if not all(label in labels for label in (both, dropped, untouched)):
        return

    was = (publish._push_module, publish.record, publish.commit_paths, publish.CHECKED,
           publish.OVERWRITTEN, publish.PULLED, wa_titles.PATH)
    try:
        entities.create_entity("Selftest Sync Probe", "person", "meridia/persons")
        path = entities.find(slug)
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("wa_template: person",
                                     "wa_id: probe-sync\nwa_template: person"),
                        encoding="utf-8", newline="\n")
        entities.rewrite(slug, {both: "Written in the file."})

        # Under the ignored half of schemas/, since the copies kept are named
        # by their place in the repository.
        with tempfile.TemporaryDirectory(dir=publish.APP / "schemas") as scratch:
            root = pathlib.Path(scratch)
            (root / "articles").mkdir()
            front = entities._frontmatter(path.read_text(encoding="utf-8"))
            held = {**wa_push.local_fields(path),
                    "id": "probe-sync", "title": "Selftest Sync Probe",
                    "state": front.get("wa_state") or "private",
                    "isDraft": (front.get("wa_draft") or "").lower() == "true",
                    "icon": front.get("wa_icon") or "",
                    "updateDate": {"date": "2099-01-01 00:00:00"}}
            held[labels[both]] = W.md_to_bb("Written on the site.")
            held[labels[dropped]] = "Text the file has dropped."
            site = _Site(root / "articles", held)
            (site.CACHE / "probe-sync.json").write_text(json.dumps(held), encoding="utf-8")
            publish._push_module = lambda: site
            publish.record = lambda _slug: None
            publish.commit_paths = lambda *_a, **_k: {"sha": "selftest"}
            publish.CHECKED = root / "checked"
            publish.OVERWRITTEN = root / "overwritten"
            publish.PULLED = root / "pulled"
            wa_titles.PATH = root / "_titles.json"

            found = sync.compare(slug, site.fetch("probe-sync"))
            items = {i["id"]: i for i in found["items"]}
            mine, gone = f"field:{labels[both]}", f"field:{labels[dropped]}"
            check("only the two fields that differ are listed",
                  set(items) == {mine, gone}, ", ".join(items))
            if set(items) != {mine, gone}:
                return
            check("a field written differently carries both versions",
                  items[mine]["file"] == "Written in the file."
                  and items[mine]["site"] == "Written on the site.", str(items[mine]))
            check("a field the file has no heading for is listed as missing there",
                  items[gone]["file"] is None
                  and items[gone]["site"] == "Text the file has dropped.")
            check("and either side can be taken for both, neither picked for the author",
                  not any(i["sides"]["file"] or i["sides"]["site"] for i in items.values())
                  and all(i["only"] is None for i in items.values()))
            check("only the one the file has no heading for can be left as it is",
                  items[gone]["leavable"] and not items[mine]["leavable"])

            seen = held["updateDate"]["date"]
            try:
                sync._settle_one(slug, "an older date", {mine: "site", gone: "file"})
                check("an article changed on the site after the scan is refused", False)
            except publish.PublishError as exc:
                check("an article changed on the site after the scan is refused",
                      "after the scan" in str(exc), str(exc))
            try:
                sync._settle_one(slug, seen, {mine: "site"})
                check("picks that leave a difference undecided are refused", False)
            except publish.PublishError as exc:
                check("picks that leave a difference undecided are refused",
                      "scan again" in str(exc), str(exc))
            check("and neither refusal sent anything", site.sent == [], str(site.sent))

            done = sync._settle_one(slug, seen, {mine: "site", gone: "file"})
            sections = W.split_sections(path.read_text(encoding="utf-8"))
            check("the site's version is written into the file",
                  sections.get(both, "").strip() == "Written on the site.",
                  sections.get(both, "")[:80])
            check("the file's side of a missing field becomes an empty heading",
                  dropped in sections and not sections[dropped].strip())
            check("which the push sends as a clear, and nothing else goes",
                  site.sent == [{labels[dropped]: ""}], str(site.sent))
            check("and the article is committed with nothing left differing",
                  done["remaining"] == [] and done["failed"] == [] and done["commit"],
                  str({k: done[k] for k in ("remaining", "failed", "commit")}))
            check("the commit says which side each came from",
                  done["fromSite"] == [both] and done["fromFile"] == [dropped],
                  str({k: done[k] for k in ("fromSite", "fromFile")}))
            check("and the site's copy was kept before the file wrote over it",
                  any((root / "overwritten").iterdir()))

            # Left as it is: Norland's Notable Members, which the file has no
            # row for and the site's side of which cannot be written back.
            site.sent.clear()
            site.held[labels[untouched]] = "Added on the site."
            site.held[labels[both]] = W.md_to_bb("Edited on the site again.")
            site.held["updateDate"] = {"date": "2099-01-03 00:00:00"}
            seen = site.held["updateDate"]["date"]
            extra, mine = f"field:{labels[untouched]}", f"field:{labels[both]}"
            try:
                sync._settle_one(slug, seen, {extra: "leave", mine: "leave"})
                check("a difference a push would send cannot be left", False)
            except publish.PublishError as exc:
                check("a difference a push would send cannot be left",
                      "cannot be left" in str(exc), str(exc))
            done = sync._settle_one(slug, seen, {extra: "leave", mine: "site"})
            sections = W.split_sections(path.read_text(encoding="utf-8"))
            check("one left as it is is neither written nor sent",
                  untouched not in sections and site.sent == [], str(site.sent))
            check("and does not count as still differing",
                  done["left"] == [untouched] and done["remaining"] == []
                  and done["commit"], str({k: done[k] for k in ("left", "remaining")}))
    finally:
        (publish._push_module, publish.record, publish.commit_paths, publish.CHECKED,
         publish.OVERWRITTEN, publish.PULLED, wa_titles.PATH) = was
        try:
            entities.remove(slug)
        except Exception:  # noqa: BLE001 - cleanup of a scratch entity
            pass
    check("and the scratch entity is gone",
          not any(e.slug == slug for e in entities.listing()))


def links_in_pairs_are_listed_once() -> None:
    """A relationship World Anvil shows on both articles is asked about once.

    Stood in for: which articles exist and what their files hold, so the rule
    is what is checked and not the corpus of the day.
    """
    print("\nlinks kept in pairs")
    from types import SimpleNamespace

    from api import sync
    from wa import pairs as wa_pairs
    from wa import sidebar as wa_sidebar
    from wa import templates as wa_templates

    unknown = [f"{t}.{k}" for pair in wa_pairs.PAIRS for t, k in pair
               if t in wa_templates.registry()
               and k not in {f.key for f in wa_templates.sidebar_links(t).values()}]
    check("every field in a pair is a link field of its template", not unknown,
          ", ".join(unknown))
    check("an organization's Notable Members is the end people are shown on",
          wa_pairs.shows_on("organization", "people")
          and not wa_pairs.shows_on("person", "organization")
          and ("person", "organization") in wa_pairs.set_on("organization", "people"))
    check("a field paired with itself is set on both ends",
          not wa_pairs.shows_on("organization", "neighbors")
          and wa_pairs.paired("organization", "neighbors") == [("organization", "neighbors")])

    known = {"org": SimpleNamespace(slug="org", template="organization"),
             "ann": SimpleNamespace(slug="ann", template="person"),
             "bob": SimpleNamespace(slug="bob", template="person")}
    holds = {"ann": {"organization": {"org"}}, "bob": {}}
    was = wa_sidebar.sidebar_plan, entities.find
    try:
        entities.find = lambda slug: slug
        wa_sidebar.sidebar_plan = lambda slug, _t: {"links": [
            {"key": key, "targets": [{"id": i} for i in ids]}
            for key, ids in holds.get(slug, {}).items()]}
        check("the end it shows on is left when every article named is in the corpus",
              sync.recorded_elsewhere("organization", "people", {"ann", "bob"}, "org", known))
        check("but not when one of them is not",
              not sync.recorded_elsewhere("organization", "people", {"ann", "stranger"},
                                          "org", known))
        check("the end it is set on is listed while the other file does not hold it",
              sync.recorded_elsewhere("person", "organization", {"org"}, "ann",
                                      {**known, "org": known["org"]})
              is False)
        holds["org"] = {"people": {"ann"}}
        check("which it does once that file names this one",
              sync.recorded_elsewhere("person", "organization", {"org"}, "ann", known))
        check("and not for an article that file does not name",
              not sync.recorded_elsewhere("person", "organization", {"org"}, "bob", known))
        check("a field in no pair is always listed",
              not sync.recorded_elsewhere("person", "species", {"org"}, "ann", known))
    finally:
        wa_sidebar.sidebar_plan, entities.find = was
