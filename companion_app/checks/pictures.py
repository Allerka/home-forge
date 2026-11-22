"""Images and icons: what holds one, and what nothing holds.

Neither side answers for the other — an image record does not say what uses
it, and an article names only the images it holds — so what is unused is a
crossing of the two, and the crossing is what these check.
"""

from __future__ import annotations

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

from api import entities  # noqa: E402

from .report import check, pick, stand_in, warn  # noqa: E402

# The articles these checks name, or others of the same kind once the
# author has renamed or removed one. See `stand_in`.
RIVERMOUTH = stand_in("rivermouth", "settlement")
NORLAND = stand_in("norland", "organization")
BASILISK = stand_in("basilisk", "species")
# A template with no image field of its own. Species was one until World
# Anvil gave it a portrait.
MEDICINE = stand_in("ascended-medicine", "technology")



def the_icon_sets_are_vendored() -> None:
    """The icon an article carries, and the sets the picker draws from."""
    print("\narticle icons")
    import json

    icons = REPO / "companion_app" / "web" / "public" / "icons"
    listed = json.loads((icons / "icons.json").read_text(encoding="utf-8"))
    check("both sets are listed", len(listed) > 2000,
          "%d icons" % len(listed))
    sets = {i["set"] for i in listed}
    check("Font Awesome and RPG Awesome are both there",
          sets == {"Font Awesome", "Font Awesome Brands", "RPG Awesome"},
          ", ".join(sorted(sets)))
    # A brand icon lives in its own font and renders as an empty square under
    # fa-solid, which is how they all looked at first.
    brands = [i for i in listed if i["set"].endswith("Brands")]
    check("a brand icon asks for the brands font",
          brands and all(i["cls"].startswith("fa-brands ") for i in brands),
          "%d brands" % len(brands))

    # Vendored rather than fetched: the editor has to work with nothing running
    # but the two local processes.
    for name in ("font-awesome.css", "rpg-awesome.css"):
        css = (icons / name).read_text(encoding="utf-8")
        check(f"{name} is here and points at local fonts",
              (icons / name).exists() and "../" not in css)
    fonts = list((icons / "webfonts").glob("*.woff2")) + list((icons / "fonts").glob("*.woff"))
    check("the fonts came with them", len(fonts) >= 5, "%d files" % len(fonts))

    # The list is built from the stylesheets that draw it, so the two cannot
    # disagree. An earlier pass took one name per rule and dropped the rest:
    # Font Awesome writes aliases as one rule with several selectors, and 604
    # names went missing — including building-columns, which is the name World
    # Anvil itself assigns, so an article's own icon looked like no icon.
    from wa import icons as wa_icons
    built = {i["name"] for i in wa_icons.build()}
    listed = {i["name"] for i in json.loads(
        (icons / "icons.json").read_text(encoding="utf-8"))}
    check("the picker offers what the stylesheets can draw",
          built == listed, ", ".join(sorted(built ^ listed)[:5]))
    check("including every name of an icon that has several",
          {"bank", "building-columns", "institution", "museum",
           "university"} <= listed)
    check("and the brand marks are told apart from the rest",
          {i["set"] for i in wa_icons.build() if i["name"] == "github"}
          == {"Font Awesome Brands"})

    # Sending an icon or a category is a PATCH, which moves the article's
    # timestamp on World Anvil. The cached copy is what a check compares that
    # against, so a write that does not refresh it makes our own edit look like
    # somebody else's: the next check reported the site as newer and refused.
    # Both paths read back through the cache. Checked with the network stood in
    # for, so nothing is sent.
    from api import publish as publishing

    class _Site:
        THROTTLE = 0

        def __init__(self, cache):
            self.CACHE = cache
            self.sent = []

        def patch(self, wa_id, payload):
            self.sent.append(payload)
            return {}

        def fetch(self, wa_id):
            return {"id": wa_id, "icon": "ra ra-probe",
                    "updateDate": {"date": "later than it was"}}

    for label, call, plan in (
        ("an icon", publishing.push_icon, {
            "tracked": True, "wa_id": "probe-id", "local": "ra ra-probe",
            "live": "", "differs": True}),
    ):
        with tempfile.TemporaryDirectory() as scratch:
            site = _Site(pathlib.Path(scratch))
            was = (publishing.icon_status, publishing._push_module,
                   publishing.record)
            try:
                publishing.icon_status = lambda _slug: dict(plan)
                publishing._push_module = lambda: site
                publishing.record = lambda _slug: None
                result = call(RIVERMOUTH, commit=False)
            finally:
                (publishing.icon_status, publishing._push_module,
                 publishing.record) = was
            written = pathlib.Path(scratch) / "probe-id.json"
            check(f"sending {label} refreshes the copy a check compares against",
                  written.is_file(), "the cache was not written")
            check(f"and {label} is verified against what came back",
                  result["verified"] and not result["differs"])

    # Sent from the article's own page, it is committed the way a push is.
    # It was not: the manifest recorded it, so the publish page saw nothing to
    # send, and the file sat changed for good. The commit is stood in for.
    committed: list[tuple[str, list[str]]] = []
    with tempfile.TemporaryDirectory() as scratch:
        site = _Site(pathlib.Path(scratch))
        was = (publishing.icon_status, publishing._push_module,
               publishing.record, publishing.commit_for)
        try:
            publishing.icon_status = lambda _slug: {
                "tracked": True, "wa_id": "probe-id", "local": "ra ra-probe",
                "live": "", "differs": True}
            publishing._push_module = lambda: site
            publishing.record = lambda _slug: None
            publishing.commit_for = lambda slug, sent: (
                committed.append((slug, sent)), {"committed": True})[1]
            publishing.push_icon(RIVERMOUTH)
        finally:
            (publishing.icon_status, publishing._push_module,
             publishing.record, publishing.commit_for) = was
    check("an icon sent from its own page is committed, as a push is",
          committed == [(RIVERMOUTH, ["icon"])], str(committed))

    # The icon is an ordinary string over the API, so the file holds it and a
    # push sends it, the same as the category.
    check("the icon is a frontmatter key a person can set",
          "wa_icon" in entities.EDITABLE_FRONTMATTER
          and "wa_icon" in entities.FRONTMATTER_KEYS)
    # Which icon an article carries is the author's choice and changes freely,
    # so what is checked is that every icon the corpus holds is one the picker
    # can draw — a name outside the sets shows as a blank square here.
    known = {i["cls"] for i in json.loads(
        (icons / "icons.json").read_text(encoding="utf-8"))}
    bare = {cls.split()[-1] for cls in known}
    worn = {}
    for entity in entities.listing():
        value = (entities._frontmatter(
            entities.find(entity.slug).read_text(encoding="utf-8")
        ).get("wa_icon") or "").strip()
        if value:
            worn[entity.slug] = value
    unknown = [f"{slug}: {value}" for slug, value in worn.items()
               if value not in known and value.split()[-1] not in bare]
    warn(f"every icon the corpus wears is one the picker has, {len(worn)} of them",
          not unknown, ", ".join(sorted(unknown)[:4]))


def article_images_resolve() -> None:
    """The pictures an article carries, without asking World Anvil for them."""
    print("\narticle images")
    import json
    from wa import images as wa_images
    from api import entities

    # Articles written for the purpose: which pictures Elias I, Norland and
    # Rivermouther carry was named here, and is the author's to change.
    def picture(n: int) -> dict:
        return {"id": n, "title": f"picture {n}.png", "entityClass": "Image"}

    found = wa_images.referenced("", "person", {"portrait": picture(5), "cover": {"id": -1}})
    check("a portrait is found on the article",
          [f["key"] for f in found] == ["portrait"], str([f["key"] for f in found]))
    check("and a flag on a nation",
          "flag" in {f["key"] for f in wa_images.referenced(
              "", "organization", {"flag": picture(6)})})

    # World Anvil gives every article a default cover with a negative id and no
    # file behind it. Showing a frame for one is worse than showing nothing.
    check("the default cover is not counted as a picture",
          not wa_images.referenced("", "person", {"cover": {"id": -3, "title": ""}}))

    # The cached article is only written by a push or a pull, so a picture
    # added in the editor since then is not in it. A copy in hand is read
    # instead where there is one — which is the difference between the app
    # showing a portrait and showing nothing where the site has one.
    pictured = pick("read a cached picture from", lambda e: bool(
        wa_images.referenced(e.wa_id, e.template)))
    found = []
    if pictured is not None:
        cached = json.loads((HERE / "schemas" / "articles" / f"{pictured.wa_id}.json")
                            .read_text(encoding="utf-8"))
        key = wa_images.referenced(pictured.wa_id, pictured.template)[0]["key"]
        fresh = {**cached, key: picture(999999)}
        from_live = wa_images.referenced(pictured.wa_id, pictured.template, fresh)
        check("a picture the cache has not heard of is still found",
              999999 in [f["id"] for f in from_live], str(from_live))
        found = wa_images.referenced(pictured.wa_id, pictured.template)
        check("and the cached copy is what answers without one",
              999999 not in [f["id"] for f in found], pictured.slug)

    # Resolving reads the cache. Without a fetch it returns what it holds and
    # asks for nothing, which is what keeps the editor working with no key set.
    # Read only: resolving corrects a stale address in the cache as it goes,
    # and the author's cache is not the suite's to correct.
    ids = [f["id"] for f in found]
    keeping = wa_images._remember
    wa_images._remember = lambda records: None
    try:
        known = wa_images.resolve(ids, None)
        nothing = wa_images.resolve([-99], None)
    finally:
        wa_images._remember = keeping
    check("a cached image resolves to a url with no credentials",
          all(known[str(i)]["url"].startswith("https://") for i in ids if str(i) in known),
          str(list(known)))
    check("an image nobody has fetched is simply absent", nothing == {})

    # A picture's file can be replaced on the site under the same id. The
    # cache is keyed on the id, and went on handing out the old file for good:
    # the Pictures page showed the new portrait, the article the old one. Run
    # against scratch copies of both caches, since resolving now writes.
    old_file = "https://www.worldanvil.com/uploads/images/old0001.png"
    new_file = "https://wa-cdn.example/uploads/images/new0002.png"
    was = wa_images.IMAGES, wa_images.CATALOGUE
    with tempfile.TemporaryDirectory() as scratch:
        try:
            wa_images.IMAGES = pathlib.Path(scratch) / "_images.json"
            wa_images.CATALOGUE = pathlib.Path(scratch) / "_image_catalogue.json"

            def seeded() -> None:
                wa_images._remember({"7": {"url": old_file, "width": 400,
                                           "height": 600, "title": "Elias"}})

            seeded()
            asked: list[int] = []
            fetched = lambda i: (asked.append(i),  # noqa: E731
                                 {"url": new_file, "width": 512, "height": 512,
                                  "title": "Elias"})[1]
            got = wa_images.resolve([7], fetched, {"7": new_file})
            check("a picture whose file the article says has changed is read again",
                  asked == [7] and got["7"]["url"] == new_file, str(got))
            check("and the cache keeps the new one",
                  wa_images.resolve([7], None)["7"]["url"] == new_file)

            seeded()
            got = wa_images.resolve([7], None, {"7": new_file})
            check("with no key to ask with, the article's address still wins",
                  got["7"]["url"] == new_file and got["7"]["width"] is None,
                  str(got))

            # A picture placed in text has no address in the article, only an
            # id, so the last reading of the library is what knows better.
            seeded()
            wa_images.CATALOGUE.write_text(json.dumps(
                {"images": {"7": {"url": new_file}}}), encoding="utf-8")
            check("one placed in text is checked against the library instead",
                  wa_images.resolve([7], None)["7"]["url"] == new_file)

            # The same file served from another host is the same picture, and
            # asking again every time the article opened would be a request
            # per picture per article for nothing.
            wa_images._remember({"7": {"url": new_file.replace(
                "wa-cdn.example", "www.worldanvil.com"), "width": 1,
                "height": 1, "title": ""}})
            asked.clear()
            wa_images.resolve([7], fetched, {"7": new_file})
            check("the same file on another host is not read again", asked == [])
        finally:
            wa_images.IMAGES, wa_images.CATALOGUE = was


def the_picture_library_is_crossed_with_the_articles() -> None:
    """What nothing is using, worked out from both sides.

    Neither side answers for the other: an image record does not say what uses
    it, and an article names only the images it holds. So both are read and
    crossed, and the crossing is what this checks.

    A picture placed in an article's prose counts as used. Counting only the
    image fields called three of this world's pictures unused, and they were
    the monsters' illustrations sitting in the text.
    """
    print("\nthe picture library")
    from wa import images as wa_images

    made = {
        "read": "2026-09-22 09:01:17",
        "images": {
            "1": {"title": "portrait.png", "url": "u1", "size": 2048, "folder": "f1"},
            "2": {"title": "unused.png", "url": "u2", "size": 4096, "folder": "f1"},
            "3": {"title": "untitled", "url": "u3.", "size": 0, "folder": "-1"},
            "4": {"title": "in-prose.png", "url": "u4", "size": 1024, "folder": "-1"},
        },
        "folders": {"f1": "Norland Lineage"},
        # A map holds a picture too, and is not an article.
        "elsewhere": {"2": [{"slug": None, "title": "World Map",
                             "label": "base image"}]},
        "articles": {
            "norland": {"title": "Norland",
                        "holds": [{"id": "1", "label": "Cover"}]},
            "basilisk": {"title": "Basilisk",
                         "holds": [{"id": "4", "label": "in the text"}]},
            "eastmarch": {"title": "Eastmarch", "holds": []},
        },
    }
    out = wa_images.survey(made)

    check("a picture nothing holds is unused", out["counts"]["unused"] == 0,
          str(out["counts"]))
    # An article is not the only thing that can hold one. Two maps and a
    # manuscript in this world were holding pictures a scan of articles alone
    # called unused.
    held = next(r for r in out["images"] if r["id"] == "2")
    check("a picture a map holds is not unused",
          [u["title"] for u in held["usedBy"]] == ["World Map"], str(held["usedBy"]))
    check("and what holds it carries no slug, since a map does not open here",
          held["usedBy"][0]["slug"] is None)
    check("a picture in an article's prose is not unused",
          not any(r["id"] == "4" for r in out["images"] if not r["usedBy"]))
    check("a record with no file is counted apart from an unused one",
          out["counts"]["empty"] == 1 and out["counts"]["unused"] == 0)
    check("an empty record is marked as empty rather than as a picture",
          next(r for r in out["images"] if r["id"] == "3")["empty"] is True)
    check("an article holding no picture at all is named",
          [a["slug"] for a in out["articlesWithout"]] == ["eastmarch"],
          str(out["articlesWithout"]))
    check("what the library weighs is added up",
          out["counts"]["bytes"] == 2048 + 4096 + 1024, str(out["counts"]["bytes"]))
    check("the unused sort to the front, where they are the point",
          out["images"][0]["usedBy"] == [])

    # The markup a picture in prose is written with.
    found = wa_images.in_text({"content": "before [img:4324786] after",
                               "history": "and [IMG:99|left] too",
                               "cover": {"id": 7}})
    for body, wanted in (({"image": {"id": 7, "entityClass": "Image"}}, {"7"}),
                         ({"cover": {"id": -1}}, set()),
                         ({"cover": {"id": 9}}, {"9"}),
                         ({"world": {"id": "abc", "entityClass": "World"}}, set())):
        if wa_images.holds_image(body) != wanted:
            check("a map or a manuscript gives up the picture it holds", False,
                  f"{body} -> {wa_images.holds_image(body)}")
            break
    else:
        check("a map or a manuscript gives up the picture it holds, and an id "
              "of -1 is not one", True)

    check("an image in the text is found however the tag is written",
          found == {"4324786", "99"}, str(found))
    check("an article with no pictures in its text has none",
          wa_images.in_text({"content": "words only"}) == set())

    # What an article can hold a picture in, and what it refuses.
    from api import publish as pub
    fields = set(pub.IMAGE_FIELDS)
    check("the filename is not offered as something to change, because it is "
          "the storage hash and World Anvil marks it read-only",
          "filename" not in fields and "size" not in fields, str(sorted(fields)))
    check("the title is, because it is the name that shows", "title" in fields)

    # `live={}` rather than letting it fetch. What is checked here is which
    # slots a template declares, which the live article has no say in — and
    # this suite is local: it ran a request to World Anvil for years of runs
    # and only said so on the day the connection dropped mid-check.
    slots = pub.image_slots(NORLAND, live={})
    keys = [s["key"] for s in slots["slots"]]
    check("an organization can hold a flag and a cover",
          keys == ["flag", "cover"], str(keys))
    creature = [s["key"] for s in pub.image_slots(BASILISK, live={})["slots"]]
    check("a species can hold a portrait and a cover",
          creature == ["portrait", "cover"], str(creature))
    bare = [s["key"] for s in pub.image_slots(MEDICINE, live={})["slots"]]
    check("a technology has only a cover, since its template declares no image field",
          bare == ["cover"], str(bare))

    # Refused before anything is sent. The push is stood in for all the same:
    # when Species gained its portrait, this loop's species case stopped being
    # refused and patched the live basilisk.
    refused, sent = [], []

    class Nowhere:
        def patch(self, *args, **kwargs):  # noqa: ANN002, ANN003, ANN201
            sent.append(args)
            raise pub.PublishError("stood in: nothing is sent from a check")

    was = pub._push_module
    try:
        pub._push_module = lambda: Nowhere()
        for slug, key in ((MEDICINE, "portrait"), (NORLAND, "portrait"),
                          (NORLAND, "filename")):
            try:
                pub.set_article_image(slug, key, None)
                refused.append(f"{slug}.{key} went through")
            except pub.PublishError:
                pass
    finally:
        pub._push_module = was
    check("a field the template does not have is refused before anything is sent",
          not refused and not sent, "; ".join(refused) + f" sent={sent}")

    try:
        pub.set_image_details(1, {"filename": "mine.png"})
        check("renaming the file itself is refused, and says why", False,
              "it went through")
    except pub.PublishError as exc:
        check("renaming the file itself is refused, and says why",
              "read-only" in str(exc), str(exc)[:70])

    # Folders have no listing of their own — the world endpoint answers with
    # nothing — so they are gathered from the ids the images carry, and the
    # loose ones get a name rather than an id nobody can read.
    folders = {f["title"]: f["count"] for f in out["folders"]}
    check("folders are gathered from what the pictures say they are in",
          folders == {"Not in a folder": 2, "Norland Lineage": 2}, str(folders))
    check("and the loose ones come first, where they are easiest to lose",
          out["folders"][0]["title"] == "Not in a folder")
    check("a folder nothing names is not invented",
          all(f["count"] > 0 for f in out["folders"]))

    check("a library nobody has read is empty rather than broken",
          wa_images.survey({"read": None, "images": {}, "articles": {}})
          ["counts"]["images"] == 0)


def the_library_reading_skips_what_has_not_moved() -> None:
    """A second reading costs only what has changed, and a stopped one costs nothing.

    The first reading of this world is a few hundred requests and four and a
    half minutes. Both listings say when each record last changed, so anything
    whose date matches the last reading is taken from the cache: the second
    reading is the two listings and nothing else.

    Stopping has to write nothing at all. A part-read catalogue would be
    missing most of the articles and would call almost every picture unused,
    which is worse than the reading nobody took.
    """
    print("\nreading the library again")
    from wa import images as wa_images

    class Row:
        def __init__(self, slug, wa_id, template="person"):
            self.slug, self.wa_id, self.template = slug, wa_id, template
            self.title = slug.title()

    people = [Row("norland", "wa-1"), Row("eastmarch", "wa-2")]
    counted = {"image": 0, "article": 0, "folder": 0}

    def source(image_stamp="mon", article_stamp="mon"):
        def image(image_id):
            counted["image"] += 1
            return {"size": 100, "filename": "a.png", "pageUrl": "p"}

        def article(wa_id):
            counted["article"] += 1
            return {"cover": {"id": 7}, "content": "words"}

        def folder(folder_id):
            counted["folder"] += 1
            return {"title": "Portraits"}

        return {
            "images": lambda: [{"id": 7, "title": "a.png", "url": "u",
                                "state": "public", "folderId": "f1",
                                "updateDate": {"date": image_stamp}}],
            "articles": lambda: [{"id": "wa-1", "updateDate": {"date": article_stamp}},
                                 {"id": "wa-2", "updateDate": {"date": article_stamp}}],
            "image": image, "article": article, "folder": folder,
        }

    was = wa_images.CATALOGUE
    scratch = pathlib.Path(tempfile.mkdtemp())
    try:
        wa_images.CATALOGUE = scratch / "catalogue.json"

        first = wa_images.read_everything(people, source())
        check("the first reading fetches everything",
              counted == {"image": 1, "article": 2, "folder": 1}, str(counted))
        check("and records what it fetched",
              first["fetched"] == {"images": 1, "articles": 2}, str(first["fetched"]))

        counted.update(image=0, article=0, folder=0)
        again = wa_images.read_everything(people, source())
        check("a second reading with nothing changed fetches nothing",
              counted == {"image": 0, "article": 0, "folder": 0}, str(counted))
        check("and says so", again["fetched"] == {"images": 0, "articles": 0},
              str(again["fetched"]))
        check("while still answering the same",
              wa_images.survey(again)["counts"] == wa_images.survey(first)["counts"])

        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source(image_stamp="tue"))
        check("a picture that changed is read again, and nothing else",
              counted == {"image": 1, "article": 0, "folder": 0}, str(counted))

        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source(image_stamp="tue",
                                                 article_stamp="tue"))
        check("an article that changed is read again, and nothing else",
              counted == {"image": 0, "article": 2, "folder": 0}, str(counted))

        # Stopping.
        held = wa_images.CATALOGUE.read_bytes()
        counted.update(image=0, article=0, folder=0)
        try:
            wa_images.read_everything(people, source(image_stamp="wed"),
                                      should_stop=lambda: True)
            check("a reading asked to stop raises", False, "it ran to the end")
        except wa_images.Stopped:
            check("a reading asked to stop raises", True)
        check("and writes nothing, so the last good reading stands",
              wa_images.CATALOGUE.read_bytes() == held)

        # The shape an older cache had, which nothing can be skipped against.
        wa_images.CATALOGUE.write_text(
            '{"read": "old", "images": {}, "usage": {}, "articles": []}',
            encoding="utf-8")
        counted.update(image=0, article=0, folder=0)
        wa_images.read_everything(people, source())
        check("a cache in the older shape is read again rather than half-trusted",
              counted["article"] == 2, str(counted))
        check("and surveying one does not fall over",
              wa_images.survey({"read": "old", "images": {}, "articles": []})
              ["counts"]["images"] == 0)
    finally:
        wa_images.CATALOGUE = was
        shutil.rmtree(scratch, ignore_errors=True)


def the_world_default_cover_is_not_an_articles_own() -> None:
    """A world's default cover, filled in by World Anvil, is not the article's.

    Once the world was given a default cover, World Anvil put it in the
    `cover` of every article without one, where it had put id -1, and the app
    showed the same picture on every article as that article's own. Checked
    against a scratch copy of the remembered world.
    """
    print("\nthe world's default cover")
    import tempfile
    from wa import images as wa_images

    was = wa_images.WORLD_COVER
    with tempfile.TemporaryDirectory() as scratch:
        try:
            wa_images.WORLD_COVER = pathlib.Path(scratch) / "_world_cover.json"
            check("before the world is read, no default is assumed",
                  wa_images.default_cover()[0] is None)
            wa_images.remember_world({"globalcover": {"id": 8037497, "title": "default"}})
            check("the world's default cover is remembered from a reading of it",
                  wa_images.default_cover()[0] == 8037497)

            inherited = {"cover": {"id": 8037497, "title": "world anvil cover.png"}}
            own = {"cover": {"id": 4249157, "title": "elias i.png"}}
            portrait = {"cover": {"id": 8037497, "title": "default"},
                        "portrait": {"id": 8037497, "title": "default"}}
            check("a cover that is the world's default is not the article's own",
                  wa_images.referenced("x", "person", inherited) == [])
            check("a cover of its own still is",
                  [h["id"] for h in wa_images.referenced("x", "person", own)] == [4249157])
            check("and the same picture chosen for another field is kept",
                  [h["key"] for h in wa_images.referenced("x", "person", portrait)]
                  == ["portrait"])

            wa_images.remember_world({"globalcover": {"id": -1}})
            check("a world with no default holds none",
                  wa_images.default_cover()[0] is None
                  and [h["id"] for h in wa_images.referenced("x", "person", inherited)]
                  == [8037497])
        finally:
            wa_images.WORLD_COVER = was


def covers_follow_the_mapping() -> None:
    """A cover is chosen per template, an article's own is never replaced.

    Checked against a scratch mapping file and made-up articles, so it holds
    whatever the corpus and the author's covers.json contain.
    """
    print("\ncovers by template")
    import tempfile
    from wa import covers as wa_covers

    was = wa_covers.CONFIG
    with tempfile.TemporaryDirectory() as scratch:
        try:
            wa_covers.CONFIG = pathlib.Path(scratch) / "covers.json"
            check("with no file nothing is chosen",
                  wa_covers.load() == {"byTemplate": {}, "bySlug": {}})
            saved = wa_covers.save({"byTemplate": {"person": 11, "bad": "x", "zero": 0},
                                    "bySlug": {"norland": "22"}})
            check("only positive ids are kept",
                  saved == {"byTemplate": {"person": 11}, "bySlug": {"norland": 22}})
            check("and they read back", wa_covers.load() == saved)

            config = wa_covers.load()
            check("a template supplies its cover",
                  wa_covers.wanted("elias-i", "person", config) == (11, "template"))
            check("a slug wins over its template",
                  wa_covers.wanted("norland", "organization", config) == (22, "article"))
            check("an article with neither has none",
                  wa_covers.wanted("rivermouth", "settlement", config) == (None, ""))

            check("no cover of its own and one chosen is ready",
                  wa_covers.state(11, None) == "ready")
            check("the chosen cover already in place is set",
                  wa_covers.state(11, 11) == "set")
            check("a different cover of its own is left alone",
                  wa_covers.state(11, 99) == "own")
            check("nothing chosen is unmapped",
                  wa_covers.state(None, None) == "unmapped"
                  and wa_covers.state(None, 99) == "unmapped")
        finally:
            wa_covers.CONFIG = was
