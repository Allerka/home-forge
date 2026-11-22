"""Publishing an entity to World Anvil, in the shape the editor wants it.

Wraps wa_push and wa_create. Every call is a dry run unless `write` is set, and
the dry run reports exactly which fields would be sent, so the interface can put
that in front of a person before anything leaves the machine.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE.parent
REPO = APP.parent
for path in (str(APP), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import env as wa_env  # noqa: E402
from wa import properties as wa_properties  # noqa: E402
from wa import reading  # noqa: E402
from api import entities  # noqa: E402
from api.jobs import Watch  # noqa: E402

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"


class PublishError(RuntimeError):
    """Something went wrong talking to World Anvil. Carries a readable reason.

    `kind` says what sort of wrong: "offline" when nothing answered, which a
    loop over the whole corpus should stop on rather than discover 145 times.
    """

    def __init__(self, reason: str, kind: str = "refused") -> None:
        super().__init__(reason)
        self.kind = kind


def _push_module():
    """Imported late: it reads credentials at import time and exits without them.

    The editor has to keep working for someone with no key configured, so a
    missing credential becomes an error on the publish path alone.
    """
    try:
        from wa import push as wa_push
    except SystemExit as exc:
        raise PublishError(str(exc) or "World Anvil credentials are not set") from exc
    return wa_push


def _failure(exc: Exception, doing: str) -> PublishError:
    """A failed call to World Anvil, said the way a person would say it.

    The library's own words are a paragraph of connection pool and resolver
    internals, and what they amount to is that the network is not there. What
    went wrong is worth saying; how requests phrases it is not.
    """
    import requests

    if isinstance(exc, wa_env.Offline):
        # "offline", so a loop over the corpus stops rather than asking 145 times.
        return PublishError(str(exc), "offline")
    if isinstance(exc, requests.exceptions.ConnectionError):
        return PublishError(
            f"World Anvil could not be reached while {doing}. "
            "Check the connection and try again; nothing was sent.", "offline")
    if isinstance(exc, requests.exceptions.Timeout):
        return PublishError(
            f"World Anvil did not answer in time while {doing}. "
            "It may be slow rather than down; try again.", "offline")
    if isinstance(exc, requests.exceptions.HTTPError):
        answer = exc.response
        code = answer.status_code if answer is not None else 0
        said = (answer.text[:200].strip() if answer is not None else "")
        if code in (401, 403):
            return PublishError(
                f"World Anvil refused the credentials while {doing} ({code}). "
                "The auth token may have expired.")
        if code == 404:
            return PublishError(f"World Anvil has no such record ({doing}).")
        return PublishError(
            f"World Anvil answered {code} while {doing}" + (f": {said}" if said else "."))
    return PublishError(f"{type(exc).__name__} while {doing}: {exc}"[:300])


def _fetch(wa_id: str) -> dict:
    """Read the live article, with the failure said in words."""
    try:
        return _push_module().fetch(wa_id)
    except Exception as exc:  # noqa: BLE001 - turned into words below
        raise _failure(exc, "reading the article") from exc


def live_view(slug: str) -> dict:
    """What World Anvil holds about this article, for the panels that show it.

    One reading answers all three: the icon, where it is filed, and the
    pictures it carries. They used to ask separately — two identical requests
    per article opened, four in development, where effects run twice — and
    collapsing that behind a timer only traded the requests for a window in
    which the answer was out of date. One call has neither.

    A check, a push and a pull still read for themselves. What they compare
    against is the timestamp saying whether somebody has edited on the site,
    and nothing about this reading is evidence of that.
    """
    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        return {"slug": slug, "tracked": False,
                "reason": "no wa_id; this entity is not on World Anvil yet",
                "icon": icon_status(slug), "category": category_status(slug),
                "images": [], "slots": image_slots(slug, {})["slots"],
                "relatives": []}

    live = _fetch(entity.wa_id)
    # Which picture is the world's default decides which cover is the
    # article's own, so it is known before the pictures are listed.
    _know_the_default_cover()
    return {
        "slug": slug,
        "tracked": True,
        "wa_id": entity.wa_id,
        "url": live.get("url"),
        "state": live.get("state"),
        # A Draft is kept from readers whatever its state says, and every
        # article created here starts as one.
        "draft": bool(live.get("isDraft")),
        "icon": icon_status(slug, live),
        "category": category_status(slug, live),
        "images": images(slug, live)["images"],
        "slots": image_slots(slug, live)["slots"],
        "relatives": relatives(live),
    }


# The parent links a Person article carries, and what to call each one.
PARENT_FIELDS: dict[str, str] = {
    "parentBiological1": "Parent",
    "parentBiological2": "Parent",
    "parentAdopting1": "Adoptive parent",
    "parentAdopting2": "Adoptive parent",
    "parentSurrogate": "Surrogate parent",
}


def relatives(live: dict) -> list[dict]:
    """The parents World Anvil holds for this article.

    These are not fields of the article template and are not on the editor's
    field list, which is why nothing here knew about them: they are set in the
    character relationships panel, and they come back on the article all the
    same. The same panel sets spouses, siblings and children, and none of those
    is in the API response at any granularity — so parents are the part of that
    panel this tool can see.

    Each is a link to another article. Where that article is an entity here it
    is given its local slug, so the app can open it rather than only name it.
    """
    by_wa_id = {e.wa_id: e.slug for e in entities.listing() if e.wa_id}
    found = []
    for key, label in PARENT_FIELDS.items():
        link = live.get(key)
        if not isinstance(link, dict) or not link.get("id"):
            continue
        found.append({
            "key": key,
            "label": label,
            "title": link.get("title") or "",
            "wa_id": link["id"],
            "slug": by_wa_id.get(link["id"]),
        })
    return found


def pull_lineage() -> dict:
    """Read every person's parents from World Anvil, once, and cache them.

    88 requests in a row, throttled. What it buys is the two relations the API
    never returns: children, which are the parent links read from the other
    end, and the co-parents who share a child, which is the spouse line for
    every couple in the lineage that had one.
    """
    from wa import lineage as wa_lineage

    module = _push_module()
    people = [e for e in entities.listing()
              if e.wa_id and e.template.lower() == "person"]
    data = wa_lineage.read_all(people, module.fetch)
    return wa_lineage.survey(data)


def lineage(slug: str | None = None) -> dict:
    """What the cached reading says, for the whole corpus or for one person.

    Spouses come from the corpus rather than the cache, because World Anvil
    does not return them at any granularity. They are the one part of a family
    that a pull cannot bring back, so the files hold them.
    """
    from wa import lineage as wa_lineage
    from wa import spouses as wa_spouses

    if slug is None:
        return {**wa_lineage.survey(), "spouses": wa_spouses.survey()}
    return {**wa_lineage.about(slug), "spouses": wa_spouses.about(slug)}


def set_spouses(slug: str, slugs: list[str]) -> dict:
    """Write who this person is married to. Local only; there is nowhere to
    send it, which is the reason the corpus keeps it."""
    from wa import spouses as wa_spouses
    try:
        return {"spouses": wa_spouses.set_for(slug, slugs)}
    except KeyError as exc:
        raise PublishError(f"no entity named {slug!r}") from exc
    except ValueError as exc:
        raise PublishError(str(exc)) from exc


# Where the picture reading has got to. A dict rather than anything cleverer:
# one reading runs at a time, the handler is sync so uvicorn gives it a thread
# of its own, and a poll of this is served while it works.
_IMAGE_PROGRESS: dict = {"running": False, "phase": "", "done": 0,
                         "total": 0, "cancel": False}


def image_progress() -> dict:
    """How far the reading has got, for the page that asked for it."""
    return dict(_IMAGE_PROGRESS)


# What World Anvil lets an image's record be changed to. `filename`, `size`,
# `width`, `height`, `extension` and `path` are marked readOnly in its own
# schema — the filename is the storage hash, not the name anybody reads — and
# the binary cannot be replaced at all.
IMAGE_FIELDS: dict[str, str] = {
    "title": "Title",
    "description": "Description",
    "alt": "Alt text",
    "creditArtistName": "Artist",
    "creditArtistWebsite": "Artist's site",
    "creditArtTitle": "Original title",
    "creditArtUrl": "Where it came from",
}


def set_image_details(image_id: int, values: dict[str, str]) -> dict:
    """Change an image's own record. Not its file, which cannot be changed."""
    from wa import images as wa_images

    unknown = sorted(set(values) - set(IMAGE_FIELDS))
    if unknown:
        raise PublishError(
            f"an image has no field called {', '.join(unknown)}"
            + ("; the filename is the storage hash and World Anvil marks it "
               "read-only" if "filename" in unknown else ""))
    if not values:
        raise PublishError("nothing was named to change")

    module = _push_module()
    import requests
    try:
        answer = requests.patch(f"{module.BASE}/image", params={"id": image_id},
                                json=values, headers=module.WRITE_HEADERS, timeout=30)
        if answer.status_code == 422:
            raise PublishError(f"World Anvil refused it: {answer.text[:200]}")
        answer.raise_for_status()
        back = reading.get(f"{module.BASE}/image",
                            params={"id": image_id, "granularity": 1},
                            headers=module.HEADERS, timeout=30)
        back.raise_for_status()
        live = back.json()
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "changing the picture's details") from exc

    # The library holds a copy of the title, so it changed too.
    catalogue = wa_images.catalogue_load()
    row = (catalogue.get("images") or {}).get(str(image_id))
    if row is not None:
        row["title"] = live.get("title") or ""
        wa_images.catalogue_save(catalogue)

    landed = {key: live.get(key) or "" for key in values}
    return {"id": image_id, "values": landed,
            "verified": all(landed[k] == (v or "") for k, v in values.items())}


def image_slots(slug: str, live: dict | None = None) -> dict:
    """Which pictures this article can hold, and what is in each.

    Organization and formation declare a flag, and person, species,
    settlement, location, landmark, ethnicity, material and rank a portrait;
    every article has a cover whatever its template says. The rest declare
    none, Technology among them, and on those the only way to show a picture
    is an `[img:id]` tag in the text.

    Takes the article already read where there is one. It has no route of its
    own: `/api/entities/{slug}/images` was collapsed into the live reading so
    that opening an article costs one request, and putting this back would
    undo that.
    """
    from wa import images as wa_images
    from wa import templates as wa_templates

    path = entities.find(slug)
    entity = entities.summarise(path)
    fields = [{"key": f.key, "label": f.label}
              for f in wa_templates.fields(entity.template)
              if f.input.lower() == "image"]
    fields.append({"key": "cover", "label": "Cover"})

    if live is None:
        live = _fetch(entity.wa_id) if entity.wa_id else {}
    held = {}
    for one in wa_images.referenced(entity.wa_id or "", entity.template, live):
        held[one["key"]] = one["id"]
    return {
        "slug": slug,
        "tracked": bool(entity.wa_id),
        "slots": [{**f, "id": held.get(f["key"])} for f in fields],
    }


def set_article_image(slug: str, key: str, image_id: int | None) -> dict:
    """Put an already-uploaded picture in one of the article's image fields.

    Uploading is not possible here and not possible at all: World Anvil's own
    documentation says the image endpoint cannot take a binary. This attaches
    one that is already on the site.
    """
    from wa import images as wa_images
    from wa import templates as wa_templates

    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        raise PublishError("this entity is not on World Anvil yet")

    allowed = {f.key for f in wa_templates.fields(entity.template)
               if f.input.lower() == "image"} | {"cover"}
    if key not in allowed:
        raise PublishError(
            f"{entity.template} has no image field called {key!r}"
            + (f"; it has {', '.join(sorted(allowed))}" if allowed else ""))

    if image_id is not None:
        library = wa_images.catalogue_load().get("images") or {}
        if library and str(image_id) not in library:
            raise PublishError(
                f"no picture numbered {image_id} in the library. "
                "Read the library again if it was uploaded since the last one.")

    module = _push_module()
    try:
        module.patch(entity.wa_id,
                     {key: {"id": image_id} if image_id is not None else None})
        live = _cache(module, entity.wa_id)
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "setting the picture") from exc

    landed = live.get(key)
    landed_id = int(landed["id"]) if isinstance(landed, dict) and landed.get("id") else None
    if landed_id is not None and landed_id <= 0:
        landed_id = None

    # The library's row for this article said which pictures it held, and this
    # changed that. One row, from the article just read back.
    catalogue = wa_images.catalogue_load()
    rows = catalogue.get("articles")
    if isinstance(rows, dict) and slug in rows:
        holds = [{"id": str(h["id"]), "label": h["label"]}
                 for h in wa_images.referenced(entity.wa_id, entity.template, live)]
        seen = {h["id"] for h in holds}
        holds += [{"id": found, "label": "in the text"}
                  for found in sorted(wa_images.in_text(live)) if found not in seen]
        rows[slug] = {**rows[slug], "holds": holds}
        wa_images.catalogue_save(catalogue)

    return {"slug": slug, "key": key, "id": landed_id,
            "verified": landed_id == image_id,
            "images": images(slug, live)["images"]}


def _own_cover(wa_id: str, template: str, article: dict | None = None) -> int | None:
    """The cover the article chose for itself, or None. The world's default
    and World Anvil's -1 are not the article's own."""
    from wa import images as wa_images
    for one in wa_images.referenced(wa_id, template, article):
        if one["key"] == "cover":
            return one["id"]
    return None


def covers_status() -> dict:
    """The cover mapping, and how every article stands against it. Local only.

    Read from the cached copies, so a cover chosen in the editor since an
    article was last read shows as not set. The apply step reads each article
    afresh before it writes, which is where that is caught.
    """
    from wa import covers as wa_covers
    from wa import images as wa_images

    config = wa_covers.load()
    library = wa_images.catalogue_load().get("images") or {}
    rows = []
    for entity in entities.listing():
        if not entity.wa_id:
            continue
        want, source = wa_covers.wanted(entity.slug, entity.template, config)
        own = _own_cover(entity.wa_id, entity.template)
        rows.append({"slug": entity.slug, "title": entity.title,
                     "template": entity.template, "want": want, "source": source,
                     "own": own, "state": wa_covers.state(want, own)})
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    by_template: dict[str, int] = {}
    for row in rows:
        by_template[row["template"]] = by_template.get(row["template"], 0) + 1
    return {
        "config": config,
        "counts": counts,
        "templates": [{"template": t, "articles": n, "id": config["byTemplate"].get(t.lower())}
                      for t, n in sorted(by_template.items(), key=lambda kv: -kv[1])],
        "library": {i: (row.get("title") or "") for i, row in library.items()
                    if isinstance(row, dict)},
        "rows": rows,
    }


def save_covers(config: dict) -> dict:
    """Write the mapping, refusing an id the library does not hold."""
    from wa import covers as wa_covers
    from wa import images as wa_images

    library = wa_images.catalogue_load().get("images") or {}
    if library:
        for group in ("byTemplate", "bySlug"):
            for key, value in (config.get(group) or {}).items():
                if value and str(value) not in library:
                    raise PublishError(
                        f"no picture numbered {value} in the library ({key}). "
                        "Read the library again if it was uploaded since the last one.")
    wa_covers.save(config)
    return covers_status()


def apply_covers(watch=None) -> dict:
    """Give every article without a cover of its own the one chosen for it.

    Each article is read from the site first. One that already carries a
    different cover of its own is left alone and listed, since overwriting a
    cover the author chose by hand is not this tool's call. Everything else
    goes through set_article_image, one PATCH read back.
    """
    from wa import covers as wa_covers

    module = _push_module()
    config = wa_covers.load()
    todo = [r for r in covers_status()["rows"] if r["state"] in ("ready", "set", "own")]
    by_slug = {e.slug: e for e in entities.listing()}
    found: dict[str, list] = {"set": [], "already": [], "kept": [], "failed": []}
    for n, row in enumerate(todo):
        if watch and watch(n, len(todo), row["title"], found):
            break
        entity = by_slug[row["slug"]]
        want, _ = wa_covers.wanted(entity.slug, entity.template, config)
        try:
            live = _cache(module, entity.wa_id)
            own = _own_cover(entity.wa_id, entity.template, live)
            now = wa_covers.state(want, own)
            if now == "set":
                found["already"].append(row)
            elif now == "own":
                found["kept"].append({**row, "own": own})
            elif now == "ready":
                time.sleep(module.THROTTLE)
                result = set_article_image(entity.slug, "cover", want)
                if result["verified"]:
                    found["set"].append(row)
                else:
                    found["failed"].append({**row, "reason": "the site did not keep it"})
        except PublishError as exc:
            if exc.kind == "offline":
                found["failed"].append({**row, "reason": str(exc)})
                break
            found["failed"].append({**row, "reason": str(exc)})
        time.sleep(module.THROTTLE)
    if watch:
        watch(len(todo), len(todo), "", found)
    return found


def pull_images() -> dict:
    """Read the library and what holds it, skipping whatever has not moved.

    The first reading is a few hundred requests. Every one after it costs the
    two listings plus only the records whose date has changed, because both
    listings say when each last did.
    """
    from wa import images as wa_images

    module = _push_module()

    def listing(collection: str) -> list[dict]:
        rows, offset = [], 0
        while True:
            answer = reading.listing(
                f"{module.BASE}/world/{collection}", params={"id": WORLD},
                json={"limit": 50, "offset": offset},
                headers=module.HEADERS, timeout=30)
            answer.raise_for_status()
            batch = answer.json().get("entities") or []
            if not batch:
                return rows
            rows += batch
            offset += 50

    def one(kind: str, thing_id, granularity: int = 1) -> dict:
        answer = reading.get(f"{module.BASE}/{kind}",
                              params={"id": thing_id, "granularity": granularity},
                              headers=module.HEADERS, timeout=30)
        answer.raise_for_status()
        return answer.json()

    source = {
        "images": lambda: listing("images"),
        "articles": lambda: listing("articles"),
        "maps": lambda: listing("maps"),
        "manuscripts": lambda: listing("manuscripts"),
        "image": lambda i: one("image", i),
        "folder": lambda i: one("folder", i),
        "map": lambda i: one("map", i, 2),
        "manuscript": lambda i: one("manuscript", i, 2),
        "world": lambda: one("world", WORLD, 2),
        "article": module.fetch,
    }

    def progress(phase: str, done: int, total: int) -> None:
        _IMAGE_PROGRESS.update(running=True, phase=phase, done=done, total=total)

    _IMAGE_PROGRESS.update(running=True, phase="images", done=0, total=0,
                           cancel=False, error="")
    # Before the articles are read, so none of them is credited with the
    # world's default cover as a picture of its own.
    _know_the_default_cover()
    try:
        data = wa_images.read_everything(
            entities.listing(), source, progress,
            should_stop=lambda: _IMAGE_PROGRESS.get("cancel", False))
    except wa_images.Stopped:
        raise PublishError("The reading was stopped. Nothing was written, so "
                           "the library still says what it said before.")
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "reading the images") from exc
    finally:
        _IMAGE_PROGRESS.update(running=False, cancel=False)
    return wa_images.survey(data)


def stop_pulling_images() -> dict:
    """Ask a running reading to stop at the next record."""
    if not _IMAGE_PROGRESS.get("running"):
        return {"running": False, "stopping": False}
    _IMAGE_PROGRESS["cancel"] = True
    return {"running": True, "stopping": True}


def _world_live() -> dict:
    module = _push_module()
    answer = reading.get(f"{module.BASE}/world",
                          params={"id": WORLD, "granularity": 2},
                          headers=module.HEADERS, timeout=30)
    answer.raise_for_status()
    world = answer.json()
    from wa import images as wa_images
    wa_images.remember_world(world)
    return world


def _know_the_default_cover() -> None:
    """Read the world's default cover when the one held is missing or old.

    An article's own cover cannot be told from the world's default without
    it, and the default can be changed on the site at any time. One reading of
    the world every ten minutes at most, and a failure leaves the last answer
    standing: showing the default as a cover is a smaller wrong than an
    article that will not open."""
    from wa import images as wa_images
    _, read = wa_images.default_cover()
    if time.time() - read < 600:
        return
    try:
        _world_live()
    except Exception:  # noqa: BLE001 - the last answer stands
        pass


def _calendars() -> list[dict]:
    """The world's calendars, each read far enough to give its months.

    Read alongside the world rather than from a route of its own, the same way
    an article's image slots come back with its live reading: the settings page
    needs both together and there is no second question to ask.
    """
    module = _push_module()
    listing = reading.listing(f"{module.BASE}/world/calendars",
                            params={"id": WORLD},
                            json={"limit": 50, "offset": 0},
                            headers=module.HEADERS, timeout=30)
    listing.raise_for_status()
    out = []
    for row in listing.json().get("entities") or []:
        answer = reading.get(f"{module.BASE}/calendar",
                              params={"id": row["id"], "granularity": 2},
                              headers=module.HEADERS, timeout=30)
        out.append(answer.json() if answer.status_code == 200 else row)
    return out


def world_status() -> dict:
    """What the world's files say against what the site holds."""
    from wa import settings as wa_settings
    from wa import world as wa_world
    try:
        live = _world_live()
        calendars = _calendars()
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "reading the world") from exc
    rows = wa_world.plan(live)
    return {
        "settings": wa_settings.read(live, calendars),
        "title": live.get("title"),
        "url": live.get("url"),
        "groups": [
            {"group": group, "file": str(wa_world.path_for(group)
                                         .relative_to(REPO)).replace("\\", "/"),
             "title": title,
             "fields": [{"label": label, "key": key,
                         "words": len((live.get(key) or "").split()),
                         "text": wa_world.local(group).get(key, "")}
                        for label, key in pairs],
             "present": wa_world.path_for(group).is_file()}
            for group, (_, title, pairs) in wa_world.GROUPS.items()
        ],
        "changed": [r for r in rows if not r.get("refused")],
        "refused": [r for r in rows if r.get("refused")],
        "unknown": {g: wa_world.unknown(g) for g in wa_world.GROUPS
                    if wa_world.unknown(g)},
    }


def save_world(group: str, values: dict[str, str]) -> dict:
    """Write the world's prose into its file. Local only."""
    from wa import world as wa_world
    if group not in wa_world.GROUPS:
        raise PublishError(f"no world group called {group!r}")
    try:
        wa_world.save(group, values)
    except ValueError as exc:
        raise PublishError(str(exc)) from exc
    return world_status()


def pull_world() -> dict:
    """Write the world's prose into the corpus, overwriting what is there."""
    from wa import world as wa_world
    try:
        live = _world_live()
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "reading the world") from exc
    written = wa_world.pull(live)
    return {**written, **world_status()}


def _world_patch(payload: dict) -> None:
    """The one write the world takes, whatever is being changed on it."""
    import requests
    module = _push_module()
    answer = requests.patch(f"{module.BASE}/world", params={"id": WORLD},
                            json=payload, headers=module.WRITE_HEADERS,
                            timeout=30)
    if answer.status_code == 422:
        raise PublishError(f"World Anvil refused it: {answer.text[:200]}")
    answer.raise_for_status()


def push_world() -> dict:
    """Send what the world's files say, and read the world back to confirm."""
    from wa import world as wa_world
    try:
        live = _world_live()
        result = wa_world.push(live, _world_patch, _world_live)
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "sending the world") from exc
    return {**result, **world_status()}


def save_settings(changes: dict[str, dict]) -> dict:
    """Change the world's own settings, one read and one write.

    The world is read again here rather than trusted from the page, so a value
    somebody moved on the site in the meantime is refused instead of being
    written over. What survives that is sent and read back.
    """
    from wa import settings as wa_settings
    if not changes:
        raise PublishError("nothing to change")
    unknown = sorted(set(changes) - set(wa_settings.FIELDS))
    if unknown:
        raise PublishError("no setting called " + ", ".join(unknown))
    try:
        live = _world_live()
        calendars = _calendars()
        result = wa_settings.push(live, changes, calendars, _world_patch,
                                  _world_live)
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "changing the world's settings") from exc
    return {**result, **world_status()}


def images_are_current() -> dict:
    """Whether the cached library still matches the site, cheaply.

    Two or three requests rather than the two hundred a reading costs, because
    the listing alone says which pictures exist and when each last changed.
    Refreshing the page re-reads the cache, not World Anvil, so without this
    a picture deleted on the site goes on showing here until somebody happens
    to press the button.
    """
    from wa import images as wa_images

    module = _push_module()
    rows, offset = [], 0
    try:
        while True:
            answer = reading.listing(
                f"{module.BASE}/world/images", params={"id": WORLD},
                json={"limit": 50, "offset": offset},
                headers=module.HEADERS, timeout=30)
            answer.raise_for_status()
            batch = answer.json().get("entities") or []
            if not batch:
                break
            rows += batch
            offset += 50
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "checking the picture library") from exc

    held = wa_images.catalogue_load()
    known = held.get("images") or {}
    now = {str(row["id"]) for row in rows}
    gone = sorted(set(known) - now)
    return {
        "read": held.get("read"),
        "live": len(now),
        "held": len(known),
        "gone": [{"id": i, "title": (known.get(i) or {}).get("title") or ""}
                 for i in gone],
        "added": sorted(now - set(known)),
        "current": not gone and not (now - set(known)),
    }


def image_library() -> dict:
    """What the cached reading says the library holds."""
    from wa import images as wa_images
    return wa_images.survey()


def set_parents(slug: str, wanted: dict[str, str | None]) -> dict:
    """Set or clear this article's parent links. One PATCH, read back.

    Live only, and deliberately. Parents are not in the canon file and never
    have been — they are set on the site, in the relationships panel — so
    making them a property the push sends would mean every person's genealogy
    suddenly depended on frontmatter that does not exist. One bulk push with
    nothing local to send would clear the lot. This writes what it is asked to
    write, when it is asked, and nothing else ever sends these fields.

    `wanted` maps a parent field to the slug of an entity here, or to None to
    clear it. Clearing has to be null: `{"id": null}` is accepted with a 200
    and changes nothing, which would report success and leave the parent in
    place.
    """
    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        raise PublishError("this entity is not on World Anvil yet")

    unknown = sorted(set(wanted) - set(PARENT_FIELDS))
    if unknown:
        raise PublishError(f"not a parent field: {', '.join(unknown)}")

    by_slug = {e.slug: e for e in entities.listing()}
    payload: dict[str, dict | None] = {}
    for key, target in wanted.items():
        if target is None:
            payload[key] = None
            continue
        if target == slug:
            raise PublishError("an article cannot be its own parent")
        other = by_slug.get(target)
        if other is None:
            raise PublishError(f"no entity named {target!r}")
        if not other.wa_id:
            raise PublishError(f"{other.title} is not on World Anvil yet")
        payload[key] = {"id": other.wa_id}

    if not payload:
        # Nothing named is a caller's mistake, not a no-op worth a request:
        # answering it would mean reading the article to say what is already
        # there, which is what the caller had before it asked.
        raise PublishError("no parent was named")

    module = _push_module()
    try:
        module.patch(entity.wa_id, payload)
        # Through the cache rather than past it: a PATCH moves the article's
        # timestamp, and the cached copy is what a check compares against.
        live = _cache(module, entity.wa_id)
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "setting the parents") from exc

    # The cache answers for children and co-parents across the corpus, and
    # this write changed what it should say. One row, from the article that
    # was just read back.
    from wa import lineage as wa_lineage
    wa_lineage.remember(
        slug, entity.title, entity.wa_id, live,
        {e.wa_id: e.slug for e in entities.listing() if e.wa_id})

    landed = {k: (live.get(k) or {}).get("id") for k in payload}
    verified = all(
        landed[k] == (v or {}).get("id") if v else landed[k] is None
        for k, v in payload.items()
    )
    return {"slug": slug, "moved": True, "verified": verified,
            "relatives": relatives(live),
            "failed": [k for k, v in payload.items()
                       if (landed[k] == (v or {}).get("id") if v
                           else landed[k] is None) is False]}


PENDING_PARENTS = APP / "state" / "pending-parents.json"


def _queued_parents() -> dict[str, dict[str, str]]:
    """The parent links waiting to be written: child slug -> {field: parent slug}."""
    if not PENDING_PARENTS.is_file():
        return {}
    return json.loads(PENDING_PARENTS.read_text(encoding="utf-8"))


def _save_queued_parents(rows: dict[str, dict[str, str]]) -> None:
    PENDING_PARENTS.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n",
                               encoding="utf-8")


def pending_parents() -> dict:
    """The queued parent links, and which can be written now.

    A lineage arrives in the corpus before its articles reach World Anvil, and a
    parent link can only name an article the site has. So the links wait here,
    written down once, and go out when both ends exist. A link is ready when
    child and parent both carry a wa_id; until then it is waiting."""
    by_slug = {e.slug: e for e in entities.listing()}
    rows = []
    for child, slots in _queued_parents().items():
        for key, parent in slots.items():
            c, p = by_slug.get(child), by_slug.get(parent)
            if c is None or p is None:
                state = "missing"
            elif c.wa_id and p.wa_id:
                state = "ready"
            else:
                state = "waiting"
            rows.append({"slug": child, "title": c.title if c else child,
                         "key": key, "parent": parent,
                         "parentTitle": p.title if p else parent, "state": state})
    return {"rows": rows,
            "ready": sum(r["state"] == "ready" for r in rows),
            "waiting": sum(r["state"] == "waiting" for r in rows),
            "missing": sum(r["state"] == "missing" for r in rows)}


def apply_pending_parents(watch=None) -> dict:
    """Write every ready link in the queue, and take each off once it holds.

    Each child is read first. A slot that already names this parent is taken off
    the queue unsent; a slot naming somebody else is left alone and reported,
    since overwriting a parent the author set by hand is not this tool's call.
    Everything else goes through set_parents, one PATCH read back, and leaves
    the queue only when the read-back agrees."""
    module = _push_module()
    ready = [r for r in pending_parents()["rows"] if r["state"] == "ready"]
    by_slug = {e.slug: e for e in entities.listing()}
    found: dict[str, list] = {"set": [], "already": [], "conflicts": [], "failed": []}
    for n, row in enumerate(ready):
        if watch and watch(n, len(ready), row["title"], found):
            break
        child, key, parent = row["slug"], row["key"], row["parent"]
        try:
            live = _cache(module, by_slug[child].wa_id)
            held = (live.get(key) or {}).get("id")
            if held == by_slug[parent].wa_id:
                found["already"].append(row)
            elif held:
                found["conflicts"].append({**row, "reason": f"{key} already names another article"})
                continue
            else:
                time.sleep(module.THROTTLE)
                result = set_parents(child, {key: parent})
                if not result["verified"]:
                    found["failed"].append({**row, "reason": "the site did not keep it"})
                    continue
                found["set"].append(row)
        except PublishError as exc:
            found["failed"].append({**row, "reason": str(exc)})
            continue
        queue = _queued_parents()
        queue.get(child, {}).pop(key, None)
        if child in queue and not queue[child]:
            del queue[child]
        _save_queued_parents(queue)
        time.sleep(module.THROTTLE)
    if watch:
        watch(len(ready), len(ready), "", found)
    if found["set"] or found["already"]:
        found["commit"] = commit_paths(
            REPO, ["companion_app/state/pending-parents.json"], "Set parent links",
            f"{len(found['set'])} set on World Anvil, {len(found['already'])} already in place.")
    return found


# What a check last read of each article. Kept apart from push.CACHE, which
# records what the site held when this tool last wrote and is what a push
# compares against to refuse writing over an edit made on the site; a check
# reading into that would clear the very conflict it exists to catch.
CHECKED = APP / "schemas" / "checked"


def _read_for_check(push, wa_id: str, listed: str | None) -> tuple[dict, bool]:
    """The article as the site holds it. -> (article, whether it was fetched)

    `listed` is the article's updateDate as the world listing gave it. A copy
    carrying that same date is what the site holds, so it answers without a
    request; anything else is fetched, and kept for the next check."""
    if listed:
        for folder in (push.CACHE, CHECKED):
            copy_path = folder / f"{wa_id}.json"
            if copy_path.is_file():
                copy = json.loads(copy_path.read_text(encoding="utf-8"))
                if (copy.get("updateDate") or {}).get("date") == listed:
                    return copy, False
    live = push.fetch(wa_id)
    CHECKED.mkdir(parents=True, exist_ok=True)
    (CHECKED / f"{wa_id}.json").write_text(
        json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")
    return live, True


def status(slug: str, listed: dict[str, str] | None = None) -> dict:
    """What a push would do, without doing it.

    `listed` maps article ids to the updateDate the world listing gave, and
    lets an article unchanged since it was last read answer from that copy."""
    push = _push_module()
    path = entities.find(slug)
    try:
        _, wa_id = push.resolve(slug)
    except SystemExit:
        return {"slug": slug, "tracked": False,
                "reason": "no wa_id; this entity is not on World Anvil yet",
                # Named here so the confirmation can say what creating makes.
                "newCategories": missing_categories(
                    entities.summarise(path).category or "")}

    try:
        if listed is None:
            live, fetched = push.fetch(wa_id), True
        else:
            live, fetched = _read_for_check(push, wa_id, listed.get(wa_id))
    except Exception as exc:  # noqa: BLE001 - surfaced to the operator verbatim
        raise _failure(exc, "reading the article") from exc

    cached_path = push.CACHE / f"{wa_id}.json"
    conflict = None
    if cached_path.is_file():
        cached = json.loads(cached_path.read_text(encoding="utf-8"))
        was = (cached.get("updateDate") or {}).get("date")
        now = (live.get("updateDate") or {}).get("date")
        if was != now:
            conflict = {"cached": was, "live": now}

    mine = push.local_fields(path)
    changed = [
        {
            "key": key,
            "local": len(value),
            "remote": len(_as_text(live.get(key))),
        }
        for key, value in sorted(mine.items())
        if push.normalise(value) != push.normalise(live.get(key))
    ]
    template = entities.summarise(path).template
    sidebar = push.sidebar_plan(path, template)
    links, unknown = sidebar["links"], sidebar["unknown"]

    panel = sidebar["panel"]
    if panel:
        was = live.get(panel["key"]) or ""
        panel["live"] = was
        panel["differs"] = push.normalise(was) != push.normalise(panel["text"])
        # A block holding anything this tool does not compose was written by
        # hand. It is never overwritten, because what is there cannot be
        # rebuilt from the rows.
        panel["safe"] = push.panel_is_composed(was)
        # Where the rows used to go. A character's moved from the panel at the
        # top to the block at the bottom, and the copy left behind would read
        # as a second set of the same rows.
        from wa import templates as wa_templates
        panel["clear"] = [
            key for key in wa_templates.OPEN_BLOCK_KEYS
            if key != panel["key"] and (live.get(key) or "").strip()
            and push.panel_is_composed(live.get(key) or "")
        ]
    for row in links:
        live_value = live.get(row["key"])
        if row.get("clear"):
            # Left empty here: it differs while the site still names anything.
            held = live_value if isinstance(live_value, list) else [live_value]
            row["live"] = ", ".join(v.get("title") or "" for v in held
                                    if isinstance(v, dict)) or None
            row["differs"] = bool(_link_ids(live_value))
        elif row.get("multi"):
            held = [v for v in (live_value or []) if isinstance(v, dict)]
            row["live"] = ", ".join(v.get("title") or "" for v in held) or None
            # Order carries no meaning here, so only the set of articles counts.
            row["differs"] = bool(row.get("targets")) and (
                {v.get("id") for v in held}
                != {t["id"] for t in row["targets"]})
        else:
            row["live"] = live_value.get("title") if isinstance(live_value, dict) else None
            row["differs"] = bool(row.get("target")) and (
                not isinstance(live_value, dict)
                or live_value.get("id") != row["target"]["id"])

    plan = {
        "slug": slug,
        "tracked": True,
        "wa_id": wa_id,
        # Read from the site on this check, or answered from a copy the
        # world listing showed was still current.
        "fetched": fetched,
        "url": live.get("url"),
        "state": live.get("state"),
        "changed": changed,
        "unchanged": len(mine) - len(changed),
        "conflict": conflict,
        # Vital Statistics rows naming another article, each carrying either
        # the link it resolved to or the reason it did not. The unknown ones
        # name nothing World Anvil has.
        "sidebarLinks": links,
        "sidebarLinkFields": [row["label"] for row in links
                              if not row.get("target") and not row.get("targets")
                              and not row.get("clear")],
        "sidebarUnknown": unknown,
        # Rows with no field anywhere, gathered into the open-ended block.
        "sidebarPanel": panel,
        # Drop-down values nothing else in the world uses. World Anvil stores
        # these unchecked, so a read-back cannot tell a typo from a new option.
        "sidebarWarnings": sidebar["warnings"],
        # The article's own properties: its icon and where it is filed. Not
        # template fields, and just as much a pending change.
        "metadata": _metadata_plan(path, live),
    }

    # A check that finds everything matching has just proved the manifest wrong
    # if the manifest says otherwise, and reading the article is the only way
    # to know. Without recording it here, an entity whose hash drifted while
    # its text stayed the same as the site's was stuck: the check reported
    # nothing to send, so no button appeared, so nothing ever cleared the mark.
    # Konrad Kettering sat that way with a manifest row hashed from an empty
    # file.
    plan["recorded"] = False
    plan["settled"] = None
    template = entities.summarise(path).template
    if conflict and not _moved_where_it_matters(slug, path, wa_id, template,
                                                cached, live, plan, push):
        # The site moved, but nowhere a push would overwrite or a pull would
        # bring back: the article was opened and saved in World Anvil's
        # editor, which stamps it without changing a word, or given a picture,
        # or changed to what the file already says. Nothing records a reading
        # except a push or a pull, so the same article was called changed on
        # the site on every check, and asking what changed said "nothing"
        # every time. The reading is taken as read, and whatever the file has
        # to send goes as it would have without the stamp.
        cached_path.write_text(json.dumps(live, indent=2, ensure_ascii=False),
                               encoding="utf-8")
        plan.update(conflict=None, settled=conflict)
        conflict = None
        if not _owed(plan):
            _record_as_read(slug)
            plan["recorded"] = True
    elif not conflict and not _owed(plan):
        from wa import manifest as wa_manifest
        known = wa_manifest.load().get(slug) or {}
        if known.get("hash") != wa_manifest.describe(path)["hash"]:
            _record_as_read(slug)
            plan["recorded"] = True
    return plan


def _owed(plan: dict) -> bool:
    """Whether the file still holds something the site does not, sendable or not.

    A category World Anvil did not have yet could not be sent, so the plan had
    nothing to push, and the article was recorded as matching. Its hash then
    covered the new category, the next check passed over it as unchanged, and
    the move was never sent once the category was made: All-Terrain Suits,
    Constitution Class, Skyhawks and Ghosts of the Galaxy, 28 October 2026.
    """
    return bool(_payload(plan)) or any(
        item.get("problem") for item in plan.get("metadata") or [])


def _same(was, now, normalise) -> bool:  # noqa: ANN001
    """Whether one field reads the same in two readings of an article."""
    def flat(value):  # noqa: ANN001, ANN202
        if value in (None, "", [], {}):
            return ""
        if isinstance(value, dict):
            return str(value.get("id") or "")
        if isinstance(value, list):
            return tuple(sorted(str(v.get("id") if isinstance(v, dict) else v)
                                for v in value))
        if isinstance(value, str):
            return normalise(value)
        return value
    return flat(was) == flat(now)


def _moved_where_it_matters(slug: str, path: pathlib.Path, wa_id: str,
                            template: str, was: dict, now: dict, plan: dict,
                            module) -> list[str]:  # noqa: ANN001
    """What the site changed since the last reading that is still at stake.

    The conflict guard is there so a push does not overwrite work done on the
    site, and so that work is noticed and brought back. A field the site
    changed matters when a push would send over it — the file says something
    else — or when a pull would bring it back. A moved date, a new portrait, a
    word count, or a field changed on the site to what the file already says
    is neither. The last of those looped: Daikol's category and type were set
    after its reading was taken, to exactly what the file names, and every
    check called it a conflict while asking what changed said "nothing".

    -> the keys that moved and matter; empty means the reading can be taken.
    """
    from wa import templates as wa_templates

    keys = {f.key for f in wa_templates.fields(template)
            if f.input.lower() != "image"}
    keys |= {prop.key for prop in wa_properties.PROPERTIES} | {"title"}
    moved = {key for key in keys
             if not _same(was.get(key), now.get(key), module.normalise)}
    if not moved:
        return []
    sending = set(_payload(plan))
    back = _pull_compare(slug, path, wa_id, now)
    by_front = {prop.front: prop.key for prop in wa_properties.PROPERTIES}
    coming = ({item["key"] for item in back["sections"] + back["rows"]}
              | {by_front.get(item["key"], item["key"]) for item in back["metadata"]})
    return sorted(moved & (sending | coming))


def _as_text(value: object) -> str:
    from wa import templates as wa_templates
    return wa_templates.as_text(value)


def _switch_keys(template: str) -> set[str]:
    from wa import templates as wa_templates
    return wa_templates.switch_keys(template)


def _cleared_as_null(template: str) -> set[str]:
    """The short fields a push empties with null. Every empty one reads back as null.

    The editor's number and date inputs, and Age, which the editor shows as a
    text box but the site keeps beside the years: the 422 that refused Petros's
    push named `dod` and `age` together.
    """
    from wa import templates as wa_templates
    keys = {f.key for section in ("header", "sidebar")
            for f in wa_templates.fields(template, section)
            if f.input in ("number", "date")}
    return keys | ({"age"} if template == "person" else set())


def _payload(plan: dict, mine: dict[str, str] | None = None) -> dict:
    """Everything a push would send for this plan, keyed as the API wants it.

    One place decides what goes over, because two places drift. Counting used to
    be its own list, and twice it fell behind what a push actually sends — first
    the icon, then the category — so the bulk page reported nothing to do for an
    entity a single push would have written. `_pending` counts this, and the
    push sends it. Pass `mine` to fill in the field text; without it the keys
    are right and the values are empty, which is all counting needs.
    """
    mine = mine or {}
    payload = {row["key"]: mine.get(row["key"], "") for row in plan["changed"]}
    # A number goes empty as null. World Anvil stores the years and the age in
    # numeric columns, and an empty string sent to one was refused whole with a
    # 422 naming the database update: Petros's push, clearing Age.
    if mine and plan.get("slug"):
        numeric = _cleared_as_null(entities.summarise(entities.find(plan["slug"])).template)
        payload = {k: (None if v == "" and k in numeric else v) for k, v in payload.items()}
        # A switch is held as "Yes" or empty and sent as the boolean the API
        # keeps it as.
        switches = _switch_keys(entities.summarise(entities.find(plan["slug"])).template)
        payload = {k: (v == "Yes" if k in switches else v) for k, v in payload.items()}
    # A link field takes the article's id, the same shape as a category. A field
    # holding several takes a list of the same, and the write replaces the whole
    # list rather than adding to it. A row left empty clears the field: null
    # for one article, which is the only clear World Anvil takes for a parent
    # link, and an empty list for several.
    payload.update({
        row["key"]: (([] if row.get("multi") else None) if row.get("clear") else
                     [{"id": t["id"]} for t in row["targets"]]
                     if row.get("multi") else {"id": row["target"]["id"]})
        for row in plan["sidebarLinks"] if row.get("differs")
    })
    panel = plan["sidebarPanel"]
    if panel and panel["differs"] and panel["safe"]:
        payload[panel["key"]] = panel["text"]
    # Emptied, not left: the rows they hold are about to appear elsewhere.
    for key in (panel or {}).get("clear") or []:
        payload[key] = ""
    # The article's own properties. Not template fields, which is exactly why
    # they kept being left out of everything that counts. One carrying a
    # problem cannot be sent — a category naming nothing the world has — so it
    # is reported by the plan and left out here.
    for item in plan.get("metadata") or []:
        if "payload" in item:
            payload[item["key"]] = item["payload"]
    return payload


def push(slug: str, commit: bool = True, force: bool = False,
         homepage: bool = True) -> dict:
    """Send the differing fields. Refuses while the remote has moved.

    A successful push commits the entity's own files and the manifest entry
    recording it, so the history holds what was published without anyone
    having to remember. Pass commit=False to leave the tree alone.

    `force` is for the case the refusal was written for and cannot resolve:
    the article moved on the site and the local copy is the one to keep.
    Opening an article in the editor is enough to move it — that alone cleared
    a field the API had set — so the conflict is not always somebody's work.
    The live article is written to `schemas/overwritten/` first, whole, because
    what force throws away is the only copy of it.

    `homepage` rewrites the front page's list of recent articles afterwards. A
    bulk push turns it off and rewrites the list once at the end.
    """
    plan = status(slug)
    if not plan["tracked"]:
        raise PublishError(plan["reason"])
    if plan["conflict"] and not force:
        raise PublishError(
            "the article changed on World Anvil since it was last read here "
            f"(cached {plan['conflict']['cached']}, live {plan['conflict']['live']}). "
            "Re-read it before pushing."
        )
    kept = _keep_a_copy(plan["wa_id"]) if plan["conflict"] and force else None
    if not _payload(plan):
        # Nothing to send, and the read that established it just confirmed the
        # site holds what the file holds. Record it, or an edit that lands on
        # something the site already had leaves the entity marked as changed
        # for good: the push has nothing to do, so it never clears the mark.
        tidied = _tidy_clears(slug)
        record(slug)
        return {**plan, "pushed": [], "verified": True, "tidied": tidied,
                "forced": bool(kept), "keptCopy": kept,
                "commit": commit_for(slug, [], kept) if commit else None}

    module = _push_module()
    path = entities.find(slug)
    payload = _payload(plan, module.local_fields(path))

    try:
        module.patch(plan["wa_id"], payload)
        # Read back through the cache: the copy it holds is what the next
        # check compares timestamps against, and this write moved them.
        after = _cache(module, plan["wa_id"])
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "sending the article") from exc

    failed = []
    for key, value in payload.items():
        landed = after.get(key)
        if key == "icon":
            if (landed or "").strip() != value.strip():
                failed.append(key)
        elif value is None:
            if _link_ids(landed) or (isinstance(landed, (str, int, float))
                                     and str(landed).strip()):
                failed.append(key)
        elif isinstance(value, list):
            held = {v.get("id") for v in (landed or []) if isinstance(v, dict)}
            if held != {v["id"] for v in value}:
                failed.append(key)
        elif isinstance(value, dict):
            if not isinstance(landed, dict) or landed.get("id") != value["id"]:
                failed.append(key)
        elif module.normalise(landed or "") != module.normalise(value):
            failed.append(key)
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget()

    tidied = [] if failed else _tidy_clears(slug)
    record(slug)
    # Only a push that landed in full is committed. A field that did not land
    # leaves the file and the site disagreeing, and a commit saying otherwise
    # would be the record a person trusts later.
    done = commit_for(slug, sorted(payload), kept) if commit and not failed else None
    return {**plan, "pushed": sorted(payload), "failed": failed, "tidied": tidied,
            "verified": not failed, "forced": bool(kept), "keptCopy": kept,
            "commit": done,
            # The article just changed, so the front page's list may have too.
            "homepage": _homepage_after() if homepage else None}


def _tidy_clears(slug: str) -> list[str]:
    """Take out the emptied rows a push has just seen through. -> their labels.

    Deleting a row in the editor leaves it empty, which is what tells a push to
    clear the field. Called only once the site is confirmed to hold nothing
    there, so the file ends as though the row had simply been deleted, and the
    hash is recorded after it.
    """
    from wa import sidebar as wa_sidebar
    path = entities.find(slug)
    done = wa_sidebar.sent_clears(path, entities.summarise(path).template)
    if done:
        rows = entities.detail(slug)["sidebar"]
        entities.rewrite_sidebar(slug, keep_cleared=False, rows=[r for r in rows
                                        if r["label"] not in done or r["value"].strip()])
    return done


MANIFEST = "companion_app/state/manifest.json"

# Held while the manifest is rewritten or a commit is made. A push across the
# corpus runs on a thread of its own now, so an article pushed from its own
# page while that goes on is a second writer to the same manifest and the same
# index. Without this one of them loses its manifest row, or its commit to
# git's index lock.
_WRITING = threading.RLock()


def _git(repo: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(("git", *args), cwd=str(repo), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def commit_paths(repo: pathlib.Path, paths: list[str],
                 subject: str, body: str) -> dict:
    """Commit these paths and nothing else. -> what happened, never raises.

    Named paths rather than everything, because a push must not sweep up
    whatever else is in flight in the tree. `--only` holds to that even when
    something unrelated is already staged: that stays staged and uncommitted.

    A failure here is reported, never raised. The article is already published
    at this point, and losing that result to a git problem would be worse than
    leaving the commit for a person.
    """
    with _WRITING:
        return _commit_paths(repo, paths, subject, body)


def _commit_paths(repo: pathlib.Path, paths: list[str],
                  subject: str, body: str) -> dict:
    if _git(repo, "rev-parse", "--is-inside-work-tree").returncode != 0:
        return {"committed": False, "reason": "not a git repository"}
    # Staged first, whatever the index held. Untracked files need it before
    # --only will take them, and the index itself may be an older copy put
    # back by the sync client from another computer: staging these paths from the
    # working tree is what makes the index say what the files say.
    added = _git(repo, "add", "--", *paths)
    if added.returncode != 0:
        return {"committed": False, "reason": added.stderr.strip()[:200]}
    # What differs from the last commit, now that the index is the working
    # tree. Asking `status` before staging read a stale index as work waiting.
    pending = _git(repo, "diff", "--cached", "--name-only", "HEAD", "--", *paths)
    if pending.returncode != 0:
        return {"committed": False, "reason": pending.stderr.strip()[:200]}
    if not pending.stdout.strip():
        return {"committed": False, "reason": "nothing to commit"}
    done = _git(repo, "commit", "--only", "-m", subject, "-m", body, "--", *paths)
    if done.returncode != 0:
        return {"committed": False,
                "reason": (done.stderr or done.stdout).strip()[:200]}
    sha = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    return {"committed": True, "sha": sha, "subject": subject}


def commit_for(slug: str, pushed: list[str], kept: str | None = None) -> dict:
    """Commit what a push just sent, the manifest entry recording it, and the
    copy of the live article a forced push kept before overwriting it."""
    path = entities.find(slug)
    folder = str(path.parent.relative_to(REPO)).replace("\\", "/")
    title = entities.summarise(path).title
    body = ("Fields sent: " + ", ".join(sorted(pushed)) if pushed else
            "Nothing to send; World Anvil already held what the file holds.")
    if kept:
        body += f"\nForced. What the site held before is kept in {kept}."
    return commit_paths(REPO, [folder, MANIFEST, *([kept] if kept else [])],
                        f"Publish {title}", body)


OVERWRITTEN = APP / "schemas" / "overwritten"


def _keep_a_copy(wa_id: str) -> str:
    """Save the live article before a force overwrites it. -> where it went."""
    module = _push_module()
    live = module.fetch(wa_id)
    OVERWRITTEN.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = OVERWRITTEN / f"{wa_id}-{stamp}.json"
    path.write_text(json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")
    return path.relative_to(REPO).as_posix()


PULLED = APP / "schemas" / "pulled-over"


def _keep_the_file(slug: str) -> str:
    """Save canon.md before a pull rewrites it. -> where it went.

    Only needed for a file git does not already hold: what is committed is
    recoverable from the history, and a copy of every pull would be noise.
    This folder is under the ignored half of schemas/, so the copy stays on
    disk without turning up in a status.
    """
    path = entities.find(slug)
    PULLED.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    kept = PULLED / f"{slug}-{stamp}.md"
    kept.write_text(path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    return kept.relative_to(REPO).as_posix()


def _loose(label: str) -> str:
    """A Vital Statistics label reduced to what identifies it.

    The hand-written blocks predate World Anvil and spell things their own way.
    Matching strictly would leave "Location under" in place and add a second
    row called "Location Under" holding the same field.
    """
    return re.sub(r"[^a-z0-9]", "", label.lower())


def pull_status(slug: str) -> dict:
    """What the live article holds that the file does not. Reads only.

    The mirror of `status`, field for field, read the other way round. A field
    World Anvil holds empty while the file has text is gathered separately and
    never written: emptying a section is how an afternoon's writing disappears,
    and a blank on the site is as likely to mean the field was never pushed as
    it is to mean somebody cleared it.
    """
    push_module = _push_module()
    path = entities.find(slug)
    try:
        _, wa_id = push_module.resolve(slug)
    except SystemExit:
        return {"slug": slug, "tracked": False,
                "reason": "no wa_id; this entity is not on World Anvil yet"}

    try:
        live = push_module.fetch(wa_id)
    except Exception as exc:  # noqa: BLE001 - surfaced to the operator verbatim
        raise _failure(exc, "reading the article") from exc
    return _pull_compare(slug, path, wa_id, live)


def _pull_compare(slug: str, path: pathlib.Path, wa_id: str, live: dict) -> dict:
    """`pull_status` for an article already read, so a check can ask both ways
    of one reading."""
    import wa_bbcode as W
    from wa import templates as wa_templates

    push_module = _push_module()
    template = entities.summarise(path).template
    mine = push_module.local_fields(path)
    # Body and footer sections, and the sidebar's open-ended blocks, are prose
    # and come back as their own `## Label` section. The short values are one
    # line each and come back as Vital Statistics rows.
    body = {key: label for label, key in wa_templates.publishable(template).items()}
    short = {key: label for label, key in {
        **wa_templates.publishable_header(template),
        **wa_templates.publishable_sidebar(template),
    }.items()}

    from wa import sidebar as wa_sidebar

    sections, rows, blank, composed = [], [], [], []
    for key, label in list(body.items()) + list(short.items()):
        there = live.get(key)
        there = there if isinstance(there, str) else (
            _as_text(there) if isinstance(there, bool) else "")
        here = mine.get(key, "")
        if push_module.normalise(there) == push_module.normalise(here):
            continue
        section = key in body
        # An open block holding rows this tool composed is not text the site
        # has and the file does not. The rows are in Vital Statistics, and
        # writing the block back as a section would put a second copy of them
        # in the file. A block holding anything else was written by hand there
        # and does come back.
        if (key in wa_templates.OPEN_BLOCK_KEYS
                and there.strip() and wa_sidebar.panel_is_composed(there)):
            composed.append({"key": key, "label": label, "live": len(there)})
            continue
        if not there.strip():
            if here.strip():
                blank.append({"key": key, "label": label,
                              "kind": "section" if section else "row",
                              "local": len(here)})
            continue
        value = W.bb_to_md(there).strip() if section else " ".join(there.split())
        item = {"key": key, "label": label, "local": len(here),
                "live": len(there), "value": value}
        (sections if section else rows).append(item)

    linked = _pull_links(path, template, live)
    rows += [item for item in linked if "problem" not in item]
    # Links the site holds that cannot be written as titles. Reported, so a
    # pull that leaves them out does not read as the two agreeing.
    unpulled = [item for item in linked if "problem" in item]

    front = entities._frontmatter(path.read_text(encoding="utf-8"))
    metadata = []
    for prop in wa_properties.PROPERTIES:
        # Empty is never written back, the same rule the fields follow: a
        # category the local cache has never heard of also reads as empty here,
        # and writing that in would file the article nowhere.
        there = _live_property(prop, live)
        here = (front.get(prop.front) or "").strip()
        if there and there != here:
            metadata.append({"key": prop.front, "label": prop.label,
                             "value": there, "local": here, "live": there})

    return {
        "slug": slug,
        "tracked": True,
        "wa_id": wa_id,
        "url": live.get("url"),
        "state": live.get("state"),
        "title": live.get("title") or "",
        "updateDate": (live.get("updateDate") or {}).get("date"),
        # What would be written, by where it lands in the file.
        "sections": sections,
        "rows": rows,
        "metadata": metadata,
        # Differences a pull will not act on, reported so they are not silent.
        "blank": blank,
        "composed": composed,
        "unpulled": unpulled,
        "uncommitted": entities._uncommitted(path.parent),
    }


# How a pulled row names several articles. `resolve_many` tries a value whole
# first and then splits on "/" before ";", so a title holding a slash of its own
# ("Druids/Druidism") still comes back as the article it names.
LINK_JOIN = "; "


def _link_ids(value) -> set[str]:  # noqa: ANN001
    """The article ids a live link field holds, one or several."""
    held = value if isinstance(value, list) else [value]
    return {v["id"] for v in held if isinstance(v, dict) and v.get("id")}


def _pull_links(path: pathlib.Path, template: str, live: dict) -> list[dict]:
    """Link fields the site holds and the file does not, as Vital Statistics rows.

    A link comes back as the titles of the articles it points at, which is what
    an author writes in the row and what a push resolves again. It is compared
    by article id, so a row spelling a title differently but naming the same
    article is left alone. An empty link on the site is never written back, the
    same rule the text fields follow.
    """
    from wa import sidebar as wa_sidebar
    from wa import templates as wa_templates

    from wa import titles as wa_titles

    def current(article_id: str, embedded: str) -> str:
        """The linked article's title now: from its own saved copy or the list."""
        own = wa_sidebar.CACHE / f"{article_id}.json"
        try:
            return wa_titles.newest(article_id, json.loads(
                own.read_text(encoding="utf-8")).get("title") or embedded,
                own.stat().st_mtime)
        except (OSError, ValueError):
            return wa_titles.newest(article_id, embedded, 0.0)

    plan = wa_sidebar.sidebar_plan(path, template)
    here = {}
    for row in plan["links"]:
        targets = row.get("targets") or ([row["target"]] if row.get("target") else [])
        here[row["key"]] = (row["value"], {t["id"] for t in targets})

    out = []
    for label, field in wa_templates.sidebar_links(template).items():
        if wa_sidebar.filled_from(field, template):
            continue
        there = live.get(field.key)
        ids = _link_ids(there)
        if not ids:
            continue
        written, resolved = here.get(field.key, ("", set()))
        if resolved == ids:
            continue
        held = there if isinstance(there, list) else [there]
        # Each linked article by the title the world lists it under now. The
        # titles inside a saved copy are the ones they had when it was read,
        # and renaming a linked article does not move this one's date, so a
        # check answering from that copy went on offering Norland's Notable
        # Members as "Haverly; Haverly" after one Haverly had been renamed.
        value = LINK_JOIN.join(current(v.get("id") or "", v.get("title") or "")
                               for v in held if isinstance(v, dict))
        item = {"key": field.key, "label": label, "local": len(written),
                "live": len(value), "value": value, "link": True}
        # Written back only when a push would find the same articles again. A
        # title two articles share, or one naming an article the world index
        # does not hold, would become a row that no longer says which.
        try:
            back = (wa_sidebar.resolve_many(field, value, template) if field.is_multi
                    else [wa_sidebar.resolve(field, value, template)])
            if {b["id"] for b in back} != ids:
                # Most often a link to an article since archived, whose title
                # a newer article now carries: Order of Dawn's Capital still
                # named the old Location "Fortress of Light" after the Landmark
                # replaced it.
                gone = [(v.get("title") or "").strip() for v in held
                        if isinstance(v, dict) and v.get("state") == "archived"]
                item["problem"] = (
                    f"World Anvil links the archived {', '.join(gone)}; the title "
                    "now names a different article, which a row here would link"
                    if gone else
                    "the titles name different articles here than on the site")
        except wa_sidebar.Unresolved as exc:
            item["problem"] = str(exc)
        out.append(item)
    return out


def pull(slug: str, commit: bool = True, keep: bool = True) -> dict:
    """Write what the live article holds into the local files.

    The file is copied to `schemas/pulled-over/` first, whole, and the entity is
    committed afterwards, so what the pull replaced is recoverable two ways.
    Nothing is sent to World Anvil by this, and nothing local is emptied.
    """
    plan = pull_status(slug)
    if not plan["tracked"]:
        raise PublishError(plan["reason"])

    coming = plan["sections"] + plan["rows"] + plan["metadata"]
    module = _push_module()
    if not coming:
        # The read that established this is also proof the two agree. Record it,
        # or an entity the site already matches keeps its changed mark for good.
        _cache(module, plan["wa_id"])
        _record_as_read(slug)
        return {**plan, "pulled": [], "failed": [], "kept": None, "commit": None}

    # `keep` is off for a file an import has only just written, which holds
    # nothing the site does not.
    kept = _keep_the_file(slug) if plan["uncommitted"] and keep else None
    if plan["sections"]:
        entities.rewrite(slug, {item["label"]: item["value"]
                                for item in plan["sections"]})
    if plan["rows"]:
        held = [dict(row) for row in entities.detail(slug)["sidebar"]]
        at = {_loose(row["label"]): i for i, row in enumerate(held)}
        for item in plan["rows"]:
            index = at.get(_loose(item["label"]))
            if index is None:
                held.append({"label": item["label"], "value": item["value"]})
            else:
                held[index]["value"] = item["value"]
        entities.rewrite_sidebar(slug, held)
    if plan["metadata"]:
        entities.set_frontmatter(slug, {item["key"]: item["value"]
                                        for item in plan["metadata"]})
    path = entities.find(slug)
    entities.rebuild(path.parent)

    # Read it back and compare the way the push does, so a field that did not
    # land in the file is reported rather than assumed.
    after = _cache(module, plan["wa_id"])
    now = module.local_fields(path)
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget_corpus()
    failed = [item["key"] for item in plan["sections"] + plan["rows"]
              if not item.get("link")
              and module.normalise(now.get(item["key"], ""))
              != module.normalise(after.get(item["key"]) or "")]
    # A link row is right when it resolves to the articles the site holds, and
    # a title naming two articles, or none, fails here rather than passing as
    # text that only resembles the link.
    still = {item["key"] for item in _pull_links(
        path, entities.summarise(path).template, after)}
    failed += [item["key"] for item in plan["rows"]
               if item.get("link") and item["key"] in still]
    front = entities._frontmatter(path.read_text(encoding="utf-8"))
    failed += [item["key"] for item in plan["metadata"]
               if (front.get(item["key"]) or "").strip() != item["value"]]

    wa_sidebar.forget()
    record(slug)
    pulled = sorted(item["key"] for item in coming)
    return {**plan, "pulled": pulled, "failed": failed, "kept": kept,
            "commit": commit_for_pull(slug, pulled) if commit and not failed else None}


def _cache(module, wa_id: str) -> dict:
    """Read the article and record it as what the site holds. -> the article."""
    live = module.fetch(wa_id)
    (module.CACHE / f"{wa_id}.json").write_text(
        json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")
    return live


def commit_for_pull(slug: str, pulled: list[str]) -> dict:
    """Commit what a pull just wrote, and the manifest entry recording it."""
    path = entities.find(slug)
    folder = str(path.parent.relative_to(REPO)).replace("\\", "/")
    title = entities.summarise(path).title
    body = "Fields taken from World Anvil: " + ", ".join(sorted(pulled))
    return commit_paths(REPO, [folder, MANIFEST], f"Pull {title}", body)


def images(slug: str, live_article: dict | None = None) -> dict:
    """The pictures this article carries, with a url a browser can load.

    Which image each field holds is read from the live article where there are
    credentials to read it with, and from the cached copy where there are not.
    The cache is only written by a push or a pull, so a picture added in the
    editor since then is not in it — which is what showing nothing where the
    site showed a portrait came down to.

    Turning an id into a url is a second credentialed call, cached after the
    first time, so an article opened twice asks World Anvil once for it.
    """
    from wa import images as wa_images

    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        return {"slug": slug, "images": []}

    article = live_article
    if article is None:
        try:
            article = _fetch(entity.wa_id)
        except PublishError:
            article = None
    found = wa_images.shown(entity.wa_id, entity.template, article)
    fetch = None
    try:
        module = _push_module()

        def fetch(image_id: int) -> dict:  # noqa: F811
            answer = reading.get(module.BASE + "/image",
                                  params={"id": image_id, "granularity": 0},
                                  headers=module.HEADERS, timeout=30)
            answer.raise_for_status()
            return answer.json()
    except PublishError:
        pass

    # The article's own reference to a picture carries the file's address as
    # it is now, which is what the cache is checked against.
    records = wa_images.resolve([f["id"] for f in found], fetch,
                                {str(f["id"]): f["url"] for f in found if f.get("url")})
    out = []
    for field in found:
        record = records.get(str(field["id"]))
        if record and record.get("url"):
            out.append({**field, **record})
    return {"slug": slug, "images": out}


def _cached_title(wa_id: str) -> str | None:
    """The title in the last copy of this article read from the site."""
    cached = _push_module().CACHE / f"{wa_id}.json"
    if not cached.is_file():
        return None
    return (json.loads(cached.read_text(encoding="utf-8")).get("title") or "").strip()


def _record_as_read(slug: str) -> None:
    """Record an entity a reading has just found matching the site, and have
    the manifest row committed.

    No publish follows to commit it, and the sweep leaves the manifest alone
    unless something asks for it, so the row sat uncommitted on the server and
    every deploy touching the manifest was refused: Aldwin I, after a check
    on 25 October 2026. The sweep is woken here because a check runs as a job,
    after the request that started it has been swept.
    """
    from wa import manifest as wa_manifest
    from api import records

    record(slug)
    records.touch(f"Record {entities.summarise(entities.find(slug)).title} "
                  "as matching World Anvil", wa_manifest.MANIFEST)
    records.nudge(f"a reading of {slug}")


def record(slug: str) -> None:
    """Fold this entity's current state into the manifest."""
    from wa import manifest as wa_manifest
    with _WRITING:
        rows = wa_manifest.load()
        path = entities.find(slug)
        described = wa_manifest.describe(path)
        if described is None:
            return
        described["updateDate"] = wa_manifest.cached_update_date(described["wa_id"])
        # A title renamed here stays owed until the site's copy carries it.
        was = (rows.get(slug) or {}).get("titleWas")
        if was and _cached_title(described["wa_id"]) != entities.summarise(path).title:
            described["titleWas"] = was
        # So does a category the site's copy is not filed under: one World
        # Anvil had not made yet could not be sent, and with the hash covering
        # it every later check took the move as done.
        if _category_owed(described["wa_id"], path):
            described["categoryOwed"] = True
        rows[slug] = described
        wa_manifest.save(rows)


def _category_owed(wa_id: str, path: pathlib.Path) -> bool:
    """Whether the file names a category the site's last copy is not filed in."""
    local = entities._frontmatter(path.read_text(encoding="utf-8")).get("wa_category") or ""
    cached = _push_module().CACHE / f"{wa_id}.json"
    if not local or not cached.is_file():
        return False
    live = json.loads(cached.read_text(encoding="utf-8")).get("category")
    live_id = live.get("id") if isinstance(live, dict) else None
    try:
        return resolve_category(local)["id"] != live_id
    except PublishError:
        return True


def create(slug: str, title: str | None = None, commit: bool = True,
           homepage: bool = True) -> dict:
    """Create the entity on World Anvil as a private draft, and send the rest.

    Private, because a new article appearing on a live world should be a
    deliberate act by its author rather than a side effect of pressing a button
    in a tool.

    The creating request carries the text. The category, the icon, the rows
    naming other articles and the composed panel are what a push sends, so a
    push follows at once. Creating used to stop at the text and then record
    the whole file in the manifest, category and all, so every later check
    believed the site already held it and never read the article again: two
    new people sat uncategorised with nothing anywhere saying so.
    """
    from wa import create as wa_create
    path = entities.find(slug)
    text = path.read_text(encoding="utf-8")
    if wa_create.frontmatter_value(text, "wa_id"):
        raise PublishError(f"{slug} already has a wa_id; push it instead")

    # The category comes first. An article created while its category is
    # missing is filed nowhere, and the push that follows can only report it.
    made_categories = ensure_category(
        entities._frontmatter(text).get("wa_category") or "")

    try:
        payload = wa_create.build_payload(path, WORLD)
    except SystemExit as exc:
        raise PublishError(str(exc)) from exc
    # The title the app shows, from the file's heading. The payload's own is
    # the folder name title-cased, which Publish All's create sent as it was:
    # Lac d'Argent would have gone over as "Lac Dargent" and Valcourt as
    # "Valcourt".
    payload["title"] = title or entities._title(text, slug)

    import requests
    try:
        response = requests.put(f"{wa_create.BASE}/article", json=payload,
                                headers=wa_create.WRITE_HEADERS, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "creating the article") from exc
    if response.status_code == 422:
        raise PublishError(f"World Anvil rejected the payload: {response.text[:300]}")
    if not response.ok:
        raise PublishError(f"{response.status_code} from World Anvil")
    body = response.json()
    article_id = body.get("id")
    if not article_id:
        raise PublishError("created, but no article id came back")

    # The article exists on World Anvil from here on. Losing its id means the
    # file cannot find it again and the next press creates a second copy, so
    # the id is written into the frontmatter block itself rather than at
    # whichever key happens to be named first, and the file is read back to
    # confirm it landed. A failure here names the id so it can be put in by
    # hand; it is not something to discover later.
    updated = _with_wa_id(text, article_id)
    entities.save_text(path, updated)
    if entities._frontmatter(path.read_text(encoding="utf-8")).get("wa_id") != article_id:
        raise PublishError(
            f"{slug} was created on World Anvil as {article_id}, but its id "
            f"could not be written into {path.name}. Add `wa_id: {article_id}` "
            "to the frontmatter by hand before creating it again, or a second "
            "article will be made.")

    # Anything written to World Anvil is read back into what this tool holds.
    # A new article was the one write that was not: nothing knew its title, so
    # no sidebar row could link to it until the next full fetch, and the
    # manifest had no row for it.
    module = _push_module()
    live = _cache(module, article_id)
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget()

    # What the site holds for public or private, and Draft, whatever was
    # asked: the file said what to create it as, and says from here on what
    # it is. Before the push below, which commits the folder.
    held_state = (live.get("state") or payload.get("state") or "").strip()
    held_draft = bool(live.get("isDraft", payload.get("isDraft")))
    text = path.read_text(encoding="utf-8")
    written = _with_state(text, held_state, held_draft) if held_state else text
    if written != text:
        entities.save_text(path, written)
        entities._wrote(path)

    # The rest, through the path every push takes: read back, recorded,
    # committed. If it fails the article still exists, so this reports rather
    # than raises, and leaves the manifest alone so the next check reads it.
    sent, failed, reason, committed = [], [], "", None
    try:
        rest = push(slug, commit=commit, homepage=False)
        sent, failed = rest.get("pushed") or [], rest.get("failed") or []
        committed = rest.get("commit")
    except PublishError as exc:
        reason = str(exc)
    return {"slug": slug, "wa_id": article_id, "state": held_state,
            "draft": held_draft,
            "asked": {"state": payload.get("state"), "draft": payload.get("isDraft")},
            "pushed": sent, "failed": failed, "reason": reason,
            "commit": committed, "categoriesMade": made_categories,
            # A new article, so the front page's list may have a new entry. A
            # bulk create turns this off and rewrites the list once at the end.
            "homepage": _homepage_after() if homepage else None}


def _with_wa_id(text: str, article_id: str) -> str:
    """The file with `wa_id` set in its frontmatter, wherever that block is."""
    if not text.startswith("---"):
        return text
    close = text.find("\n---", 3)
    if close == -1:
        return text
    lines = text[4:close].split("\n")
    at = next((i for i, line in enumerate(lines)
               if line.split(":", 1)[0].strip() == "wa_id"), None)
    if at is None:
        # Above wa_template where there is one, since that is the order every
        # other file in the corpus uses.
        at = next((i for i, line in enumerate(lines)
                   if line.split(":", 1)[0].strip() == "wa_template"), len(lines))
        lines.insert(at, f"wa_id: {article_id}")
    else:
        lines[at] = f"wa_id: {article_id}"
    return "---\n" + "\n".join(lines) + text[close:]


def _category_settles(cat_id: str, title: str, was: str = "",
                      tries: int = 6) -> str:
    """Read a category back until it has taken the write. -> the title it holds.

    World Anvil answers a write before the change is on every read: refreshing
    the local copy the instant a PATCH returned brought back the old title, and
    the picker went on offering a category by a name it no longer had. So the
    write is confirmed by reading it, the way a pushed field is.

    And what it holds is not always what was sent. World Anvil drops
    parentheses from a category title, through the API and its own editor
    alike: "Westerra (People)" was stored as "Westerra People". So a read that has moved off `was` but
    does not match is the answer, and it is returned for the caller to use
    rather than the title it asked for.
    """
    from wa import categories as wa_categories

    headers, _, base = wa_categories._wire()
    held = ""
    for attempt in range(tries):
        time.sleep(0.5 if attempt else 0.2)
        try:
            answer = reading.get(f"{base}/category",
                                  params={"id": cat_id, "granularity": 2},
                                  headers=headers, timeout=25)
        except Exception:  # noqa: BLE001 - one attempt of several
            continue
        if not answer.ok:
            continue
        held = answer.json().get("title") or ""
        if held == title:
            return held
        # Moved off the old title, just not to the one sent: that is what it
        # made of it, and waiting longer will not change it.
        if held and held != was:
            return held
    return held


def _parent_settles(cat_id: str, parent_id: str | None, tries: int = 6) -> bool:
    """Read a moved category back until it is filed where it was sent."""
    from wa import categories as wa_categories

    for attempt in range(tries):
        time.sleep(0.5 if attempt else 0.2)
        try:
            if wa_categories.parent_of(cat_id) == parent_id:
                return True
        except Exception:  # noqa: BLE001, S112 - one attempt of several
            continue
    return False


def _under(path: str, other: str) -> bool:
    """Whether `other` is `path` itself or something filed inside it."""
    return other == path or other.startswith(path + " / ")


def _files_naming(path: str) -> list[tuple[str, str]]:
    """-> [(slug, the category its frontmatter names)] for a path and its children.

    A category's path is how frontmatter names it, so moving or renaming one
    leaves every file below it naming somewhere that no longer exists.
    """
    out = []
    for entity in entities.listing():
        if entity.category and _under(path, entity.category):
            out.append((entity.slug, entity.category))
    return out


def category_plan(path: str, title: str = "", parent: str | None = None) -> dict:
    """What renaming or moving a category would do. Changes nothing.

    -> the path it would have, and every file that would be rewritten to match.
    """
    known = _category_by_path()
    if path not in known:
        raise PublishError(f"World Anvil has no category at {path!r}")
    title = (title or known[path]["title"]).strip()
    if not title:
        raise PublishError("a category needs a title")
    if " / " in title:
        raise PublishError(
            "a title cannot hold ' / ': that is what separates a path. Give the "
            "parent separately.")

    if parent is None:
        above = path.rsplit(" / ", 1)[0] if " / " in path else ""
    else:
        above = parent.strip()
    if above and above not in known:
        raise PublishError(f"World Anvil has no category at {above!r}")
    if above and _under(path, above):
        raise PublishError(f"{above!r} sits inside {path!r}, so it cannot also hold it")

    becomes = f"{above} / {title}" if above else title
    rewrites = [
        {"slug": slug, "was": was, "becomes": becomes + was[len(path):]}
        for slug, was in _files_naming(path)
    ]
    return {
        "path": path,
        "id": known[path]["id"],
        "becomes": becomes,
        "moves": becomes != path,
        "rewrites": rewrites,
        # Every category filed under this one moves with it, and each of those
        # is a path some file may name.
        "descendants": sorted(p for p in known if p != path and _under(path, p)),
    }


def create_category(title: str, parent: str = "") -> dict:
    """Make a category on World Anvil. -> the category, as the picker sees it.

    It arrives private, the way a created article does: something appearing on
    a live world should be the author's doing rather than a side effect.
    """
    import requests
    from wa import categories as wa_categories

    title = title.strip()
    if not title:
        raise PublishError("a category needs a title")
    if " / " in title:
        raise PublishError(
            "a title cannot hold ' / ': that is what separates a path. Give the "
            "parent separately.")

    known = _category_by_path()
    parent = parent.strip()
    if parent and parent not in known:
        raise PublishError(f"World Anvil has no category at {parent!r}")
    wanted = f"{parent} / {title}" if parent else title
    if wanted in known:
        raise PublishError(f"{wanted!r} already exists")

    payload: dict = {"title": title, "world": {"id": WORLD}}
    if parent:
        payload["parent"] = {"id": known[parent]["id"]}

    _, write_headers, base = wa_categories._wire()
    try:
        answer = requests.put(f"{base}/category", json=payload,
                              headers=write_headers, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "making the category") from exc
    if answer.status_code == 422:
        raise PublishError(f"World Anvil rejected it: {answer.text[:300]}")
    if not answer.ok:
        raise PublishError(f"{answer.status_code} from World Anvil")
    made = answer.json()
    if not made.get("id"):
        raise PublishError("created, but no category id came back")

    held = _category_settles(made["id"], title) or title
    # Recorded as made. Re-reading every category to learn of this one was a
    # request each, and a dropped connection partway through left the file
    # unaware of a category World Anvil already had.
    wa_categories.remember_category(made["id"], held,
                                    known[parent]["id"] if parent else None)
    path = f"{parent} / {held}" if parent else held
    return {"id": made["id"], "title": held, "path": path,
            "state": made.get("state"), "url": made.get("url"),
            "verified": held == title,
            # What was asked for, when World Anvil stored something else.
            "asked": title}


def missing_categories(path: str) -> list[str]:
    """The categories a frontmatter path names that World Anvil does not have.

    -> each missing level as a full path, the top first, which is the order
    they have to be made in. A path that resolves, including a bare title
    naming exactly one category, is missing nothing.
    """
    path = path.strip()
    if not path:
        return []
    try:
        resolve_category(path)
        return []
    except PublishError:
        pass
    known = _category_by_path()
    # A bare title several categories share is ambiguous, which the push
    # reports. It is not a request for yet another category by that name.
    if " / " not in path and any(c["title"] == path for c in known.values()):
        return []
    parts = [p.strip() for p in path.split(" / ")]
    levels = [" / ".join(parts[:i + 1]) for i in range(len(parts))]
    return [level for level in levels if level not in known]


def ensure_category(path: str) -> list[str]:
    """Make whatever part of this category path World Anvil lacks.

    Called when creating an article, and when the author answers yes to the
    offer a check makes for a category it could not send. A push never calls
    it by itself, since a path typed by hand with a slip in it would otherwise
    become a category nobody asked for. Both callers confirm first, naming the
    categories that will be made.

    -> the paths made, the top first. Raises before anything further is made
    if World Anvil stores a title other than the one asked for, since every
    level below it and the article itself would then name a path that does
    not exist.
    """
    missing = missing_categories(path)
    if not missing:
        return []
    # The local list can be behind the site: a run that stopped partway may
    # have made a level it never recorded. So the site is asked first, and a
    # category it already has under the same parent is taken, never made twice.
    from wa import categories as wa_categories
    try:
        on_site = wa_categories.list_categories()
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "checking the categories World Anvil already has") from exc

    made: list[str] = []
    for level in missing:
        parent, _, title = level.rpartition(" / ")
        if _adopt_category(title, parent, on_site):
            continue
        if made:
            time.sleep(_push_module().THROTTLE)
        result = create_category(title, parent)
        if result["path"] != level:
            raise PublishError(
                f"World Anvil stored the category {level!r} as "
                f"{result['path']!r}. Change the file's category to match, "
                "then create the article again.")
        made.append(level)
    return made


def _adopt_category(title: str, parent: str, on_site: list[dict]) -> bool:
    """Take a category World Anvil has and the local list does not. -> found.

    Matched on title, then on parent, since two categories can share a title.
    The listing carries no parent, so only a same-titled stranger is read.
    """
    from wa import categories as wa_categories
    known = _category_by_path()
    ids = {c["id"] for c in known.values()}
    parent_id = known[parent]["id"] if parent else None
    for row in on_site:
        if (row.get("title") or "").strip() != title or row.get("id") in ids:
            continue
        try:
            above = wa_categories.parent_of(row["id"])
        except Exception as exc:  # noqa: BLE001 - turned into words
            raise _failure(exc, "reading a category World Anvil already has") from exc
        if above == parent_id:
            wa_categories.remember_category(row["id"], title, parent_id)
            return True
    return False


def rename_category(path: str, title: str = "", parent: str | None = None,
                    commit: bool = True) -> dict:
    """Rename or move a category, and rewrite every file that names it.

    The path is how frontmatter names a category, so the two have to move
    together: renaming on the site alone leaves every article below it filed
    somewhere that no longer exists, and the next push has nowhere to send them.
    """
    import requests
    from wa import categories as wa_categories

    plan = category_plan(path, title, parent)
    if not plan["moves"]:
        return {**plan, "renamed": False, "rewritten": [], "commit": None}

    wanted = plan["becomes"].rsplit(" / ", 1)[-1]
    was_title = plan["path"].rsplit(" / ", 1)[-1]
    # The title goes only when it changes. World Anvil strips parentheses from
    # any title it is sent, and "Norland (People)" still has the ones it had
    # before that rule, so moving it with its title attached would rename it.
    payload: dict = {"title": wanted} if wanted != was_title else {}
    if parent is not None:
        above = parent.strip()
        payload["parent"] = ({"id": _category_by_path()[above]["id"]} if above
                             else None)

    _, write_headers, base = wa_categories._wire()
    try:
        answer = requests.patch(f"{base}/category", params={"id": plan["id"]},
                                json=payload, headers=write_headers, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "renaming the category") from exc
    if answer.status_code == 422:
        raise PublishError(f"World Anvil rejected it: {answer.text[:300]}")
    if not answer.ok:
        raise PublishError(f"{answer.status_code} from World Anvil")

    # Read it back before recording it, or the record carries the old title.
    held = _category_settles(plan["id"], wanted, was_title) or wanted
    known = _category_by_path()
    if parent is None:
        above = plan["path"].rsplit(" / ", 1)[0] if " / " in plan["path"] else ""
    parent_id = known[above]["id"] if above else None
    if parent is not None and not _parent_settles(plan["id"], parent_id):
        raise PublishError(
            "World Anvil answered yes, and the category is still filed where it "
            "was. Nothing local was changed.")
    # Only this category changed, so only it is recorded. Re-reading every
    # category in the world after a move took 36 seconds on 1 October 2026,
    # with the page showing nothing, and the author took the move for one
    # that had failed.
    wa_categories.remember_moved(plan["id"], held, parent_id)

    # Files are rewritten to the path World Anvil actually holds. Rewriting
    # them to the one asked for, when it stored something else, would file
    # every article below it somewhere that does not exist.
    asked = plan["becomes"]
    if held != wanted:
        above = asked.rsplit(" / ", 1)[0] if " / " in asked else ""
        plan = {**plan, "becomes": f"{above} / {held}" if above else held}
        plan["rewrites"] = [{**row, "becomes": plan["becomes"] + row["was"][len(plan["path"]):]}
                            for row in plan["rewrites"]]

    rewritten = []
    for row in plan["rewrites"]:
        entities.set_frontmatter(row["slug"], {"wa_category": row["becomes"]})
        rewritten.append(row["slug"])

    done = None
    if commit and rewritten:
        folders = sorted({entities.find(slug).parent.relative_to(REPO)
                          .as_posix() for slug in rewritten})
        done = commit_paths(
            REPO, folders,
            f"File {len(rewritten)} article(s) under {plan['becomes']}",
            f"{plan['path']} was renamed to {plan['becomes']} on World Anvil. "
            "The path is how frontmatter names a category, so every file below "
            "it says the new one.")
    return {**plan, "renamed": True, "verified": held == wanted,
            "asked": asked, "rewritten": rewritten, "commit": done}


def redirect_payload(article_id: str) -> dict:
    """What sets the article a category opens, or clears it with ""."""
    return {"articleRedirect": {"id": article_id} if article_id else None}


def set_category_redirect(path: str, article_id: str = "") -> dict:
    """Make a category open an article in place of its own page, or stop it.

    The category keeps everything filed in it; only following it from the
    world's navigation lands on the article. No file names a redirect, so
    nothing local is rewritten. The write is read back, since World Anvil
    answers a write it ignored with the same 200 as one it kept.
    """
    import requests
    from wa import categories as wa_categories

    known = _category_by_path()
    if path not in known:
        raise PublishError(f"World Anvil has no category at {path!r}")
    article_id = article_id.strip()
    if article_id and not any(e.wa_id == article_id for e in entities.listing()):
        raise PublishError("that article is not one the corpus tracks")
    cat_id = known[path]["id"]

    headers, write_headers, base = wa_categories._wire()
    try:
        answer = requests.patch(f"{base}/category", params={"id": cat_id},
                                json=redirect_payload(article_id),
                                headers=write_headers, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "setting the category's article") from exc
    if answer.status_code == 422:
        raise PublishError(f"World Anvil rejected it: {answer.text[:300]}")
    if not answer.ok:
        raise PublishError(f"{answer.status_code} from World Anvil")

    held: dict | None = None
    for attempt in range(6):
        time.sleep(0.5 if attempt else 0.2)
        try:
            back = reading.get(f"{base}/category",
                               params={"id": cat_id, "granularity": 2},
                               headers=headers, timeout=25)
        except Exception:  # noqa: BLE001 - one attempt of several
            continue
        if not back.ok:
            continue
        held = wa_categories.redirect_of(back.json())
        if (held or {}).get("id", "") == article_id:
            break
    wa_categories.remember_redirect(cat_id, held)
    if (held or {}).get("id", "") != article_id:
        raise PublishError(
            "World Anvil answered yes, and the category still "
            + (f"opens {held['title']}" if held else "opens its own page")
            + ". The write did not take.")
    return {"path": path, "id": cat_id, "redirect": held}


def set_category_state(path: str, state: str, inside: bool = False) -> dict:
    """Make a category public or private on World Anvil, and with `inside`
    every category filed below it.

    A public article in a private category is left out of the world's table of
    contents for a reader who is not signed in, so publishing an article was
    not enough for it to be found: on 8 October 2026 36 of the world's 46
    categories were private, Royal Family among them with 72 public articles.

    `state` is a plain string on the category, as it is on an article. A
    category carries no Draft flag of its own (`isDraft` reads null), so
    nothing else has to move with it. Each write is read back, since World
    Anvil answers a write it ignored with the same 200 as one it kept, and
    the categories already holding the state are not written at all.
    """
    import requests
    from wa import categories as wa_categories

    if state not in STATES:
        raise PublishError(f"a category is public or private, not {state!r}")
    known = _category_by_path()
    if path not in known:
        raise PublishError(f"World Anvil has no category at {path!r}")
    paths = [path] + (sorted(p for p in known if _under(path, p) and p != path)
                      if inside else [])
    held_now = {c["path"]: c.get("state") for c in entities.categories()}

    headers, write_headers, base = wa_categories._wire()
    changed, already, failed = [], [], []
    for at in paths:
        cat_id = known[at]["id"]
        if held_now.get(at) == state:
            already.append(at)
            continue
        try:
            answer = requests.patch(f"{base}/category", params={"id": cat_id},
                                    json={"state": state},
                                    headers=write_headers, timeout=30)
        except Exception as exc:  # noqa: BLE001 - turned into words
            if changed:
                # Said with what already went, so a half-done branch is known.
                raise PublishError(
                    f"{_failure(exc, f'making {at} {state}')} "
                    f"Already {state}: {', '.join(changed)}.") from exc
            raise _failure(exc, f"making {at} {state}") from exc
        if answer.status_code == 422:
            raise PublishError(f"World Anvil rejected it for {at}: {answer.text[:300]}")
        if not answer.ok:
            raise PublishError(f"{answer.status_code} from World Anvil for {at}")

        landed = None
        for attempt in range(6):
            time.sleep(0.5 if attempt else 0.2)
            try:
                back = reading.get(f"{base}/category",
                                   params={"id": cat_id, "granularity": 2},
                                   headers=headers, timeout=25)
            except Exception:  # noqa: BLE001 - one attempt of several
                continue
            if not back.ok:
                continue
            landed = back.json().get("state")
            if landed == state:
                break
        if landed:
            wa_categories.remember_state(cat_id, landed)
        (changed if landed == state else failed).append(at)
        time.sleep(0.5)

    if failed:
        raise PublishError(
            f"World Anvil answered yes, and {', '.join(failed)} "
            f"{'is' if len(failed) == 1 else 'are'} still not {state}. "
            "The write did not take."
            + (f" Made {state}: {', '.join(changed)}." if changed else ""))
    return {"path": path, "state": state, "changed": changed, "already": already}


def _deletable(detail: dict, path: str) -> str | None:
    """Why a category, as World Anvil holds it, may not be deleted here. None if it may.

    Only an unpublished category with nothing in it: one made by mistake, which
    the author would otherwise have to publish to be able to delete on the
    site. Anything a reader could have seen, or anything filed in it, is
    deleted on World Anvil itself, where its own warnings apply.
    """
    if detail.get("state") != "private":
        return (f"{path} is {detail.get('state') or 'not private'} on World Anvil. "
                "Only an unpublished category is deleted here.")
    if detail.get("articles"):
        return f"{path} holds articles on World Anvil."
    if detail.get("children"):
        return f"{path} holds other categories on World Anvil."
    naming = _files_naming(path)
    if naming:
        return (f"{len(naming)} file{'s' if len(naming) != 1 else ''} here "
                f"name {path} or a category inside it: "
                + ", ".join(slug for slug, _ in naming[:4]))
    return None


def delete_category(path: str) -> dict:
    """Delete an unpublished, empty category from World Anvil.

    Everything is checked against the category as World Anvil holds it now,
    read just before the delete, and the delete is confirmed by reading it
    again and finding it gone.
    """
    import requests
    from wa import categories as wa_categories

    known = _category_by_path()
    if path not in known:
        raise PublishError(f"World Anvil has no category at {path!r}")
    cat_id = known[path]["id"]

    headers, write_headers, base = wa_categories._wire()
    try:
        live = reading.get(f"{base}/category", params={"id": cat_id, "granularity": 2},
                           headers=headers, timeout=25)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "reading the category before deleting it") from exc
    if live.status_code == 404:
        wa_categories.forget_category(cat_id)
        return {"path": path, "id": cat_id, "deleted": True, "already": True}
    if not live.ok:
        raise PublishError(f"{live.status_code} from World Anvil reading {path}")
    refused = _deletable(live.json(), path)
    if refused:
        raise PublishError(refused)

    try:
        answer = requests.delete(f"{base}/category", params={"id": cat_id},
                                 headers=write_headers, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "deleting the category") from exc
    if not answer.ok:
        raise PublishError(f"{answer.status_code} from World Anvil: {answer.text[:300]}")

    for attempt in range(6):
        time.sleep(0.5 if attempt else 0.2)
        try:
            back = reading.get(f"{base}/category", params={"id": cat_id, "granularity": 2},
                               headers=headers, timeout=25)
        except Exception:  # noqa: BLE001, S112 - one attempt of several
            continue
        if back.status_code == 404 or (back.ok and back.json().get("success") is False):
            wa_categories.forget_category(cat_id)
            return {"path": path, "id": cat_id, "deleted": True, "already": False}
    raise PublishError(
        f"World Anvil answered the delete, and {path} is still there. "
        "Nothing local was changed.")


def sync_categories(commit: bool = True) -> dict:
    """Read the categories again, and move the files that name one renamed there.

    A category renamed in World Anvil's own editor leaves every file filed in
    it naming a path that no longer exists, and nothing here would notice until
    a check said so, one article at a time.

    Categories are known by id underneath the paths, so reading them again
    says which paths became which, and the files follow.
    """
    from wa import categories as wa_categories

    before = {c["id"]: c["path"] for c in entities.categories()}
    try:
        wa_categories.refetch_categories()
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "reading the categories") from exc
    after = {c["id"]: c["path"] for c in entities.categories()}

    moved = {before[i]: after[i] for i in before
             if i in after and before[i] != after[i]}
    # A path gone from the site that no comparison accounts for, placed by any
    # article filed in it. Worked out for all of them before anything is
    # rewritten, so every file naming that path follows whichever came first.
    rows = entities.listing()
    for entity in rows:
        if (entity.category and entity.category not in moved
                and not any(_under(old, entity.category) for old in moved)):
            found = _stranded(entity, after)
            if found:
                moved[entity.category] = found
    rewrites = []
    for entity in rows:
        if not entity.category:
            continue
        # The deepest match first: a renamed parent moves every path below it,
        # and each of those is in `moved` under its own old path.
        for old in sorted(moved, key=len, reverse=True):
            if _under(old, entity.category):
                rewrites.append({"slug": entity.slug, "was": entity.category,
                                 "becomes": moved[old] + entity.category[len(old):]})
                break
    for row in rewrites:
        entities.set_frontmatter(row["slug"], {"wa_category": row["becomes"]})

    done = None
    if commit and rewrites:
        folders = sorted({entities.find(row["slug"]).parent.relative_to(REPO)
                          .as_posix() for row in rewrites})
        done = commit_paths(
            REPO, folders,
            f"Follow {len(moved)} category rename(s) made on World Anvil",
            "\n".join(f"{old} is now {new}" for old, new in sorted(moved.items())))
    return {
        "categories": len(after),
        "renamed": [{"from": old, "to": new} for old, new in sorted(moved.items())],
        "added": sorted(after[i] for i in after if i not in before),
        "gone": sorted(before[i] for i in before if i not in after),
        "rewritten": rewrites,
        "commit": done,
    }


def _stranded(entity, paths: dict[str, str]) -> str | None:  # noqa: ANN001 - a listing row
    """Where a file naming a category the site no longer has is filed now.

    Comparing the categories before and after a read is how a move is found,
    and it finds nothing when the list was read again somewhere else first:
    the files go on naming a path that is gone, and nothing would ever move
    them. The article as last read says which category it sits in by id, and
    when that category has the title the file names, it is the same one moved.
    """
    from wa import categories as wa_categories

    if not entity.wa_id or entity.category in paths.values():
        return None
    try:
        held = json.loads((wa_categories.CACHE / f"{entity.wa_id}.json")
                          .read_text(encoding="utf-8")).get("category")
    except (OSError, ValueError):
        return None
    now = paths.get(held.get("id")) if isinstance(held, dict) else None
    if now and now.rsplit(" / ", 1)[-1] == entity.category.rsplit(" / ", 1)[-1]:
        return now
    return None


def _category_by_path() -> dict:
    return {c["path"]: c for c in entities.categories()}


def resolve_category(name: str) -> dict:
    """Find the category a frontmatter value names.

    The value is a full path — `Locations / Westland / Cities` — because two
    categories can share a title. A bare title is still accepted for the older
    files that carry one, but only while it names exactly one category.
    """
    by_path = _category_by_path()
    if name in by_path:
        return by_path[name]

    matches = [c for c in by_path.values() if c["title"] == name]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise PublishError(
            f"{len(matches)} categories are titled {name!r} "
            f"({', '.join(sorted(c['path'] for c in matches))}). "
            "Give the full path instead."
        )
    raise PublishError(f"World Anvil has no category at {name!r}")


# The article's own properties are declared in wa_properties, and every path
# that deals in pending changes reads that table rather than a list of its own.
METADATA_KEYS = wa_properties.front_keys
ICON_MAX = wa_properties.ICON_MAX


def _live_property(prop, live: dict) -> str:
    """What the site holds for this property, as text a person can read."""
    if prop.kind == "category":
        filed = live.get(prop.key)
        known = {c["id"]: c for c in entities.categories()}
        return known.get(filed.get("id"), {}).get("path", "") if isinstance(filed, dict) else ""
    return (live.get(prop.key) or "").strip()


def _metadata_plan(path, live: dict) -> list[dict]:
    """Which article properties the file and the site disagree about.

    -> [{key, label, local, live, payload}] where payload is what a PATCH wants.
    """
    front = entities._frontmatter(path.read_text(encoding="utf-8"))
    out = []
    for prop in wa_properties.PROPERTIES:
        # The editor's own field carries a maxlength, so anything longer would
        # be refused there and is cut here rather than sent.
        here = (front.get(prop.front) or "").strip()
        here = here[:prop.limit] if prop.limit else here
        there = _live_property(prop, live)
        if here == there:
            continue
        if prop.kind == "category":
            # World Anvil has no way to say "no category", so clearing one
            # locally is not something a push can carry.
            if not here:
                continue
            try:
                target = resolve_category(here)
            except PublishError as exc:
                # A path naming no category cannot be sent, and saying nothing
                # about it meant the check reported no pending change at all.
                # It is carried as a problem instead: named in the plan, and
                # left out of what a push sends.
                # What would have to be made for the path to be sendable, so
                # the page can offer to make it when the path is intended.
                out.append({"key": prop.key, "label": prop.label, "local": here,
                            "live": there, "problem": str(exc),
                            "newCategories": missing_categories(here)})
                continue
            payload = {"id": target["id"]}
        else:
            payload = here
        out.append({"key": prop.key, "label": prop.label, "local": here,
                    "live": there, "payload": payload})

    # The title, when it was renamed here (see `entities.rename`). One the site
    # renamed as well, to something else, is the author's to settle.
    from wa import manifest as wa_manifest
    was = (wa_manifest.load().get(path.parent.name) or {}).get("titleWas")
    here = entities.summarise(path).title if was else ""
    there = (live.get("title") or "").strip()
    if was and here != there:
        item = {"key": "title", "label": "Title", "local": here, "live": there}
        if there != was:
            item["problem"] = (f"renamed here from {was!r}, but World Anvil now calls "
                               f"it {there!r}; change one to match the other")
        else:
            item["payload"] = here
        out.append(item)
    return out


def icon_status(slug: str, live_article: dict | None = None) -> dict:
    """The icon the file asks for, and the one the article carries.

    World Anvil keeps it as a class name — `fa-solid fa-city`, `ra ra-castle-
    flag` — written by the editor's picker. It is an ordinary string over the
    API, so the file can hold it like the category and push it the same way.
    """
    push_module = _push_module()
    path = entities.find(slug)
    local = entities._frontmatter(path.read_text(encoding="utf-8")).get("wa_icon") or ""

    try:
        _, wa_id = push_module.resolve(slug)
    except SystemExit:
        return {"slug": slug, "tracked": False, "local": local,
                "reason": "no wa_id; this entity is not on World Anvil yet"}
    if live_article is None:
        live_article = _fetch(wa_id)
    live = (live_article.get("icon") or "").strip()

    return {"slug": slug, "tracked": True, "wa_id": wa_id, "local": local,
            "live": live, "differs": local != live}


def push_icon(slug: str, commit: bool = True) -> dict:
    """Send the icon the file names. An empty value clears the article's.

    Committed when it lands, the way a push is. Sending it without committing
    left the file changed for good: the manifest recorded it, so the publish
    page saw nothing to send and never offered the file again."""
    plan = icon_status(slug)
    if not plan["tracked"]:
        raise PublishError(plan["reason"])
    if not plan["differs"]:
        return {**plan, "moved": False, "verified": True}

    module = _push_module()
    try:
        module.patch(plan["wa_id"], {"icon": plan["local"]})
        # Read back through the cache, not past it. A PATCH moves the article's
        # timestamp, and the cached copy is what a check compares that against:
        # leaving it behind made our own write look like somebody else editing
        # on the site, and the next check refused to push over it.
        landed = (_cache(module, plan["wa_id"]).get("icon") or "").strip()
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "sending the icon") from exc

    record(slug)
    verified = landed == plan["local"]
    return {**plan, "live": landed, "differs": landed != plan["local"],
            "moved": True, "verified": verified,
            "commit": commit_for(slug, ["icon"]) if commit and verified else None}


def category_status(slug: str, live_article: dict | None = None) -> dict:
    """Where the file says the article is filed, and where it actually is."""
    push_module = _push_module()
    path = entities.find(slug)
    local = entities._frontmatter(path.read_text(encoding="utf-8")).get("wa_category") or ""

    try:
        _, wa_id = push_module.resolve(slug)
    except SystemExit:
        return {"slug": slug, "tracked": False, "local": local,
                "reason": "no wa_id; this entity is not on World Anvil yet"}

    if live_article is None:
        live_article = _fetch(wa_id)
    live_raw = live_article.get("category")

    live_id = live_raw.get("id") if isinstance(live_raw, dict) else None
    known = {c["id"]: c for c in entities.categories()}
    live = known[live_id]["path"] if live_id in known else (
        live_raw.get("title") if isinstance(live_raw, dict) else "")

    target, problem = None, None
    if local:
        try:
            target = resolve_category(local)
        except PublishError as exc:
            problem = str(exc)

    return {
        "slug": slug, "tracked": True, "wa_id": wa_id,
        "local": local, "live": live or "", "liveId": live_id,
        "differs": bool(target) and target["id"] != live_id,
        "problem": problem,
    }


def push_category(slug: str, commit: bool = True) -> dict:
    """File the article on World Anvil where the frontmatter says it belongs.

    This sends the category alone, so no remote prose is at stake and a body
    edited in the editor since the last read is not a reason to refuse.

    Committed when it lands, for the reason the icon is.
    """
    plan = category_status(slug)
    if not plan["tracked"]:
        raise PublishError(plan["reason"])
    if plan["problem"]:
        raise PublishError(plan["problem"])
    if not plan["local"]:
        raise PublishError(
            "wa_category is empty, and World Anvil has no way to say 'no category' "
            "here. Pick Staging Area to send it back to the holding pen."
        )
    if not plan["differs"]:
        return {**plan, "moved": False, "verified": True}

    module = _push_module()
    target = resolve_category(plan["local"])
    try:
        module.patch(plan["wa_id"], {"category": {"id": target["id"]}})
        after = _cache(module, plan["wa_id"])
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "filing the article") from exc

    landed = (after.get("category") or {}).get("id") if isinstance(after.get("category"), dict) else None
    record(slug)

    verified = landed == target["id"]
    return {**plan, "live": target["path"], "liveId": landed, "differs": False,
            "moved": True, "verified": verified,
            "commit": commit_for(slug, ["category"]) if commit and verified else None}


STATES = ("public", "private")


def _with_front(text: str, key: str, value: str, after: str = "wa_template") -> str:
    """The file with `key` set in its frontmatter; where it has none, it goes
    below `after`, which is where every seeded file carries these."""
    if not text.startswith("---"):
        return text
    close = text.find("\n---", 3)
    if close == -1:
        return text
    lines = text[4:close].split("\n")
    at = next((i for i, line in enumerate(lines)
               if line.split(":", 1)[0].strip() == key), None)
    if at is None:
        below = next((i for i, line in enumerate(lines)
                      if line.split(":", 1)[0].strip() == after), len(lines) - 1)
        lines.insert(below + 1, f"{key}: {value}")
    else:
        lines[at] = f"{key}: {value}"
    return "---\n" + "\n".join(lines) + text[close:]


def _with_state(text: str, state: str, draft: bool | None = None) -> str:
    """The file saying what World Anvil holds: `wa_state`, and `wa_draft`."""
    text = _with_front(text, "wa_state", state)
    if draft is not None:
        text = _with_front(text, "wa_draft", "true" if draft else "false", "wa_state")
    return text


def set_state(slug: str, state: str, commit: bool = True) -> dict:
    """Make the article public or private on World Anvil.

    `state` is a plain string on the article, `public` or `private`, apart
    from the draft and WIP flags. Creating sends it; nothing had ever changed
    it afterwards, so the switch lived only in World Anvil's own editor.

    The change is read back before anything here says it happened: World
    Anvil answers a write it has quietly ignored with the same success as one
    it kept, which is how the calendar setting failed. Whatever the site
    holds afterwards is what the file records in `wa_state`, and the file is
    committed when the change landed.

    The world's own state gates every article in it, so while the world is
    private a public article is still out of a reader's sight.

    Making one public turns Draft off too. Every article created here starts
    as a private Draft, and World Anvil keeps a Draft from readers whatever
    its state says: on 29 September nineteen articles switched to public here
    were all still Drafts and none showed on the site. Making one private
    leaves Draft as it is.
    """
    if state not in STATES:
        raise PublishError(f"an article is public or private, not {state!r}")
    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        raise PublishError("this entity is not on World Anvil yet; it is created "
                           "private, and can be made public once it is there")

    module = _push_module()
    try:
        before = module.fetch(entity.wa_id)
        was = (before.get("state") or "").strip()
        was_draft = bool(before.get("isDraft"))
        payload: dict = {}
        if was != state:
            payload["state"] = state
        if state == "public" and was_draft:
            payload["isDraft"] = False
        if payload:
            module.patch(entity.wa_id, payload)
        # Read back through the cache: the write moves the article's date,
        # and the cached copy is what a check compares that against.
        after = _cache(module, entity.wa_id)
        landed = (after.get("state") or "").strip()
        draft = bool(after.get("isDraft"))
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, f"making the article {state}") from exc

    # The file says what the site holds, whichever way that came out.
    text = path.read_text(encoding="utf-8")
    written = _with_state(text, landed, draft) if landed else text
    if written != text:
        entities.save_text(path, written)
        entities._wrote(path)
        entities.rebuild(path.parent)

    verified = landed == state and not (state == "public" and draft)
    done = None
    if commit and verified and was != state:
        folder = path.parent.relative_to(REPO).as_posix()
        done = commit_paths(REPO, [folder], f"Make {entity.title} {state}",
                            f"World Anvil now holds the article as {state}; it was {was or 'unknown'}.")
    changed = was != landed or was_draft != draft
    return {**entities.detail(slug), "state": landed, "was": was,
            "draft": draft, "wasDraft": was_draft,
            "changed": changed,
            "verified": verified, "commit": done,
            # Made public it can go on the front page's list; made private it
            # has to come off.
            "homepage": _homepage_after() if changed else None}


def _chronicle(book: str):  # noqa: ANN202 - one of two modules
    """The chronology a key belongs to, by name: Common Era or the AD one."""
    from api import chronology, legacy_chronology
    books = {"ce": chronology, "ad": legacy_chronology}
    if book not in books:
        raise KeyError(book)
    return books[book]


def _timeline_for(book: str) -> str:
    """The timeline a chronology's entries go to.

    Its id once known, and otherwise found on World Anvil by its title, held to
    its calendar (an entry takes its calendar from its timeline) and remembered.
    The same for both chronologies; each knows its own timeline's id already,
    so the search is for one made again on the site.
    """
    chronicle = _chronicle(book)
    held = chronicle.timeline()
    if held:
        return held
    from wa import categories as wa_categories
    headers, post, base = wa_categories._wire()
    try:
        found, offset = [], 0
        while True:
            r = reading.listing(f"{base}/world/timelines", params={"id": chronicle.WORLD},
                                json={"limit": 50, "offset": offset}, headers=post,
                                timeout=25)
            r.raise_for_status()
            if r.json().get("success") is False:
                raise PublishError("listing the world's timelines returned success=false")
            batch = r.json().get("entities", [])
            found.extend(batch)
            if len(batch) < 50:
                break
            offset += 50
        chosen = chronicle.pick_timeline(found)
        r = reading.get(f"{base}/timeline", params={"id": chosen["id"], "granularity": 2},
                        headers=headers, timeout=25)
        r.raise_for_status()
        if r.json().get("success") is False:
            raise PublishError(f"reading the {chronicle.TIMELINE_TITLE!r} timeline "
                               "returned success=false")
        chronicle.check_calendar(r.json())
    except PublishError:
        raise
    except ValueError as exc:
        raise PublishError(str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, f"finding the {chronicle.TIMELINE_TITLE!r} timeline") from exc
    chronicle.remember_timeline(chosen["id"])
    return chosen["id"]


def create_history(key: str, book: str = "ce") -> dict:
    """Create one chronology entry on World Anvil, public.

    Public by the author's decision of 29 September 2026. Unlike an article,
    which arrives private, an entry is a dated line on a timeline the author
    has already chosen to fill, and the world itself is private, so nothing
    reaches a reader until the world is opened.

    An entry whose title is still the sentence it was cut from is refused. That
    title would go to the site exactly as it reads, and a machine-cut one is
    not a title anybody chose.
    """
    chronology = _chronicle(book)

    entry = next((e for e in chronology.entries() if e["key"] == key), None)
    if entry is None:
        raise KeyError(key)
    if entry["wa_id"]:
        raise PublishError(
            f"{entry['heading']} is already on World Anvil as {entry['wa_id']}")
    if not entry["titled"]:
        raise PublishError(
            f"{entry['heading']} has no title yet. What is shown is cut from "
            "its first sentence, and would be published exactly as it reads.")

    module = _push_module()
    # Each chronology goes to its own timeline, whose calendar it is read in.
    payload = chronology.payload_for(entry, _timeline_for(book))
    import requests
    try:
        response = requests.put(
            f"{module.BASE}/history", json=payload,
            headers=module.WRITE_HEADERS, timeout=30)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "creating the chronology entry") from exc
    if response.status_code == 422:
        raise PublishError(f"World Anvil rejected the entry: {response.text[:300]}")
    if not response.ok:
        raise PublishError(f"{response.status_code} from World Anvil")
    wa_id = response.json().get("id")
    if not wa_id:
        raise PublishError("created, but no entry id came back")

    chronology.remember(key, wa_id)
    # World Anvil answers success while ignoring a value it did not take, so a
    # type or link sent with a new entry is read back like any other write.
    failed: list[str] = []
    linked = {k: v for k, v in payload.items()
              if k in {"category", *chronology_links()}}
    if linked:
        try:
            after = module.fetch_history(wa_id)
        except Exception as exc:  # noqa: BLE001
            raise _failure(exc, "reading the new entry back") from exc
        failed = [k for k, v in linked.items()
                  if not _chronicle("ce").related_landed(v, after.get(k))]
    if not failed:
        # What an update would send now, so a check sees nothing to resend.
        _remember_sent(wa_id, chronology.update_payload({**entry, "wa_id": wa_id}))
    return {**entry, "wa_id": wa_id, "created": True, "failed": failed}


def create_histories(book: str = "ce") -> dict:
    """Create every titled entry not yet on World Anvil, one at a time.

    Throttled between writes, and stopped when several in a row go unanswered,
    since every later one would wait out the same timeout. One that went
    unanswered is not asked again: it may have been made all the same. An
    entry with no title is left out and named, the way pushing one alone
    refuses it.
    """
    chronology = _chronicle(book)
    module = _push_module()
    waiting = [e for e in chronology.entries() if not e["wa_id"]]
    created, failed = [], []
    untitled = [e["heading"] for e in waiting if not e["titled"]]
    tries = _Tries([e for e in waiting if e["titled"]], again=False)
    for _, entry, _ in tries:
        if created or failed:
            time.sleep(module.THROTTLE)
        try:
            created.append(create_history(entry["key"], book)["key"])
            tries.answered()
        except PublishError as exc:
            failed.append({"key": entry["key"], "heading": entry["heading"],
                           "reason": str(exc)})
            tries.failed(entry, exc)
            if tries.hopeless:
                break
    return {"created": created, "failed": failed, "untitled": untitled}


def chronology_links() -> tuple[str, ...]:
    """The link fields a historical entry carries, as World Anvil names them."""
    from api import chronology
    return (*chronology.RELATED_ONE, *chronology.RELATED_MANY)


def update_history(key: str, book: str = "ce") -> dict:
    """Send a live chronology entry's title, significance and text again.

    Create is not enough on its own: significance is the editor's own scale and
    is easy to reconsider once an entry is on the timeline beside its
    neighbours, and the prose in the markdown can change under it.
    """
    chronology = _chronicle(book)

    entry = next((e for e in chronology.entries() if e["key"] == key), None)
    if entry is None:
        raise KeyError(key)
    if not entry["wa_id"]:
        raise PublishError(f"{entry['heading']} is not on World Anvil yet")
    if not entry["titled"]:
        raise PublishError(
            f"{entry['heading']} has no title yet, only the sentence it was cut from")

    module = _push_module()
    payload = chronology.update_payload(entry)
    try:
        module.patch_history(entry["wa_id"], payload)
        after = module.fetch_history(entry["wa_id"])
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "updating the chronology entry") from exc

    # Every field that was sent is read back, the way an article push does it.
    # Checking the title and the significance alone meant the prose could fail
    # to land and the entry still report itself verified.
    # The Types are the world's, so one read off either timeline is offered on both.
    _chronicle("ce").remember_type(after.get("category"))
    failed = _history_differs(payload, after, module)
    landed = {key: after.get(key) for key in payload}
    if not failed:
        _remember_sent(entry["wa_id"], payload)
    return {**entry, "updated": True, "verified": not failed, "failed": failed,
            "live": landed}


def _history_differs(payload: dict, live: dict, module) -> list[str]:  # noqa: ANN001
    """The fields of an entry's update that the live copy does not hold."""
    linked = {"category", *chronology_links()}
    out = []
    for key, sent in payload.items():
        got = live.get(key)
        if key in linked:
            # Sent as an id; read back as the whole linked article.
            if not _chronicle("ce").related_landed(sent, got):
                out.append(key)
        elif isinstance(sent, str):
            if module.normalise(got or "") != module.normalise(sent):
                out.append(key)
        elif str(got) != str(sent):
            out.append(key)
    return out


# What each live timeline entry was last sent, by its World Anvil id, which a
# date change does not move. Per machine, like the ids beside it: the server
# is the one that pushes. A check compares an entry's update with this and
# reads the site only for one with nothing recorded.
HISTORY_SENT = APP / "state" / "history-sent.json"


def _sent_histories() -> dict:
    if not HISTORY_SENT.is_file():
        return {}
    return json.loads(HISTORY_SENT.read_text(encoding="utf-8"))


def _remember_sent(wa_id: str, payload: dict) -> None:
    held = _sent_histories()
    held[wa_id] = payload
    HISTORY_SENT.write_text(json.dumps(dict(sorted(held.items())), indent=2,
                                       ensure_ascii=False) + "\n", encoding="utf-8")


def pending_histories(watch: Watch | None = None) -> dict:
    """The timeline entries a push would send, on both timelines.

    New titled entries are created; a live one whose update differs from what
    it was last sent is sent again, naming the fields. A live entry with
    nothing recorded is read from World Anvil once: matching, it is recorded
    and drops out, so after the first check only edited entries are read.
    """
    module = _push_module()
    sent = _sent_histories()
    out, unreadable, untitled = [], [], 0
    unanswered = 0
    if watch:
        watch(0, 0, "the timelines", None)
    for book in ("ce", "ad"):
        for entry in _chronicle(book).entries():
            row = {"book": book, "key": entry["key"], "heading": entry["heading"],
                   "title": entry["title"]}
            if not entry["wa_id"]:
                if entry["titled"]:
                    out.append({**row, "kind": "new", "fields": []})
                else:
                    untitled += 1
                continue
            payload = _chronicle(book).update_payload(entry)
            if entry["wa_id"] in sent:
                was = sent[entry["wa_id"]]
                fields = sorted(k for k in payload if payload[k] != was.get(k))
                if fields:
                    out.append({**row, "kind": "update", "fields": fields})
                continue
            if unanswered >= UNANSWERED_IN_A_ROW:
                continue
            try:
                live = module.fetch_history(entry["wa_id"])
                time.sleep(module.THROTTLE)
            except Exception as exc:  # noqa: BLE001 - said, and the rest read
                unanswered += 1
                unreadable.append({**row, "reason": str(_failure(exc, "reading the entry"))})
                continue
            unanswered = 0
            fields = _history_differs(payload, live, module)
            if fields:
                out.append({**row, "kind": "update", "fields": sorted(fields)})
            else:
                _remember_sent(entry["wa_id"], payload)
                sent[entry["wa_id"]] = payload
    return {"entries": out, "untitled": untitled, "unreadable": unreadable}


def push_histories(items: list[dict], watch: Watch | None = None) -> dict:
    """Create or update the named timeline entries, one at a time.

    `items` are {book, key}. A live entry is updated and read back; a new one
    is created. Throttled, and stopped when several in a row go unanswered.
    """
    module = _push_module()
    done, failed = [], []
    for at, item in enumerate(items):
        book, key = item.get("book") or "ce", item.get("key") or ""
        if watch and watch(at, len(items), f"{book.upper()} {key}",
                           {"sent": done, "failed": failed}):
            break
        if at:
            time.sleep(module.THROTTLE)
        try:
            entry = next((e for e in _chronicle(book).entries() if e["key"] == key), None)
            if entry is None:
                raise KeyError(key)
            result = (update_history(key, book) if entry["wa_id"]
                      else create_history(key, book))
            if result.get("failed"):
                failed.append({**item, "heading": entry["heading"],
                               "reason": "did not land: " + ", ".join(result["failed"])})
            else:
                done.append({**item, "heading": entry["heading"]})
        except KeyError:
            failed.append({**item, "heading": key, "reason": "no such entry"})
        except PublishError as exc:
            failed.append({**item, "heading": key, "reason": str(exc)})
    found = {"sent": done, "failed": failed}
    if watch:
        watch(len(done) + len(failed), len(items), "", found)
    return found


def _pending(plan: dict) -> int:
    """How many things a push would send for one entity."""
    if not plan.get("tracked") or plan.get("conflict"):
        return 0
    return len(_payload(plan))


def candidates(only_changed: bool = True) -> dict:
    """Which entities a check would read, without reading any of them.

    Local only, so the page can say how many articles it is about to ask for
    before the first request goes out, and count them off as they arrive. A
    check is one request per article and ran as a single silent wait.
    """
    rows = entities.listing()
    tracked = [e for e in rows if e.wa_id]
    changed_locally = entities.dirty()
    held_back = entities.uncommitted()
    wanted = ([e for e in tracked
               if changed_locally.get(e.slug) or e.slug in held_back]
              if only_changed else tracked)
    return {
        "slugs": [e.slug for e in wanted],
        "titles": {e.slug: e.title for e in wanted},
        "tracked": len(tracked),
        "changedLocally": sum(1 for e in tracked if changed_locally.get(e.slug)),
        "scope": "changed" if only_changed else "everything",
        # Entities that exist only here. A push has nothing to send for one —
        # there is no article yet — and leaving them out of the count entirely
        # meant a new article could sit unpublished without the page that
        # publishes everything ever mentioning it.
        "uncreated": [_uncreated(e) for e in rows if not e.wa_id],
    }


# How many in a row may go unanswered before a sweep gives up on the rest.
UNANSWERED_IN_A_ROW = 3


class _Tries:
    """The articles a sweep goes through, with a second go for any that timed out.

    A sweep used to stop at the first article World Anvil did not answer, on
    the reasoning that the rest would not be answered either. The site does
    not fail that way: it lets one read hang past its timeout and answers the
    next at once, and a sweep of the whole corpus ended forty articles in
    because of it. So one unanswered article goes to the back of the queue and
    is asked again when everything else has been, and only several in a row
    going unanswered is taken to mean the connection is gone.

    `again` is false for a loop that writes something new. A creation that
    timed out may still have made its article, and making it again would leave
    two.
    """

    def __init__(self, items: list, again: bool = True) -> None:
        self.queue = list(items)
        self.first = len(self.queue)
        self.retry = again
        self.retried: set[int] = set()
        self.streak = 0

    def __iter__(self):  # noqa: ANN204 - yields (at, item, whether it is the second go)
        at = 0
        while at < len(self.queue):
            # Everything past the first run through is an item asked again.
            yield at, self.queue[at], at >= self.first
            at += 1

    @property
    def total(self) -> int:
        return len(self.queue)

    @property
    def hopeless(self) -> bool:
        return self.streak >= UNANSWERED_IN_A_ROW

    def answered(self) -> None:
        self.streak = 0

    def failed(self, item, exc: PublishError) -> None:  # noqa: ANN001 - whatever the queue holds
        """Count a failure, and queue the item again if nothing answered."""
        if exc.kind != "offline":
            self.streak = 0
            return
        self.streak += 1
        if self.retry and not self.hopeless and id(item) not in self.retried:
            self.retried.add(id(item))
            self.queue.append(item)


def _forget(rows: list[dict], slug: str) -> None:
    """Take a first try's failure out of the list before the second try."""
    rows[:] = [row for row in rows if row.get("slug") != slug]


def sync_states(commit: bool = True, stubs: list[dict] | None = None) -> dict:
    """Make every file's `wa_state` and `wa_draft` say what World Anvil holds.

    An article made public or private in World Anvil's own editor changed
    nothing here: the switch on the article page reads the live article, but
    nothing wrote that back. On 12 October 2026, 29 files said private for
    articles the site had public since 30 September, and 11 said nothing.

    One listing of the world carries every article's state and Draft flag, so
    this is a few requests whatever the size of the corpus.
    """
    try:
        held = {s["id"]: s for s in (stubs if stubs is not None else _world_article_stubs())}
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "listing the world's articles") from exc

    updated = []
    for entity in entities.listing():
        stub = held.get(entity.wa_id or "")
        state = (stub or {}).get("state") or ""
        if not state:
            continue
        draft = bool(stub.get("isDraft"))
        path = entities.find(entity.slug)
        text = path.read_text(encoding="utf-8")
        front = entities._frontmatter(text)
        was_draft = front.get("wa_draft", "").strip().lower() == "true"
        was = front.get("wa_state", "").strip()
        if was == state and was_draft == draft and "wa_draft" in front:
            continue
        entities.save_text(path, _with_state(text, state, draft))
        entities._wrote(path)
        # The published copy carries the frontmatter too, and a copy left
        # behind fails the suite that every deploy runs.
        entities.rebuild(path.parent)
        updated.append({"slug": entity.slug, "title": entity.title,
                        "was": was, "state": state, "draft": draft})

    done = None
    if commit and updated:
        folders = sorted({entities.find(u["slug"]).parent.relative_to(REPO).as_posix()
                          for u in updated})
        done = commit_paths(
            REPO, folders,
            f"Record {len(updated)} article(s)' public/private setting from World Anvil",
            "\n".join(f"{u['title']}: {u['state']}{', Draft' if u['draft'] else ''}"
                      for u in updated))
    return {"updated": updated, "commit": done}


# Below this many articles to read, the listing costs more requests than the
# copies it lets the check skip.
LISTING_PAYS = 15


def plan_all(slugs: list[str] | None = None, only_changed: bool = True,
             watch: Watch | None = None, fresh: bool = False) -> dict:
    """What a push would send across the corpus, without sending anything.

    Reading every article is a request each, so the default is the entities
    whose publishable text differs from the manifest. That hash covers body,
    footer and the short sidebar values; a link or a composed panel can differ
    without it moving, which is what checking everything is for.

    `watch` is told before each article how far the check has got, and what
    it has found so far; answering true stops it there.

    Checking everything reads the categories again first. A category moved or
    renamed on World Anvil changes no article's date and no article's category
    id, so reading the articles alone never saw it: a whole branch moved from
    under Notable Persons to People, and a full sweep reported nothing. The
    files follow before any article is read, so the paths they are checked
    against are the ones the site now has. Each file's public/private and
    Draft setting is taken from the site the same way (`sync_states`).
    """
    module = _push_module()
    categories = states = None
    everything = slugs is None and not only_changed
    stubs: list[dict] | None = None
    if everything or (slugs is not None and len(slugs) >= LISTING_PAYS):
        if watch:
            watch(0, 0, "the list of the world's articles", None)
        try:
            stubs = _world_article_stubs()
        except Exception:  # noqa: BLE001 - every article is then read from the site
            stubs = None
    if everything:
        if watch:
            watch(0, 0, "the categories", None)
        try:
            followed = sync_categories()
            categories = {"renamed": followed["renamed"],
                          "refiled": len(followed["rewritten"]),
                          "commit": followed["commit"], "error": ""}
        except PublishError as exc:
            # Said, and the articles still read: the check is worth having
            # without this part of it.
            categories = {"renamed": [], "refiled": 0, "commit": None,
                          "error": str(exc)}
        if watch:
            watch(0, 0, "who can see each article", None)
        try:
            states = {**sync_states(stubs=stubs), "error": ""}
        except PublishError as exc:
            states = {"updated": [], "commit": None, "error": str(exc)}
    rows_all = entities.listing()
    tracked = [e for e in rows_all if e.wa_id]
    changed_locally = entities.dirty()
    # Work git has not seen. A change already on World Anvil — a category
    # moved from the article's own page — leaves the hash matching and the
    # file uncommitted, and reading only the drifted ones never offered it
    # again. A push with nothing to send still records and commits.
    held_back = entities.uncommitted()

    if slugs is not None:
        wanted = [e for e in tracked if e.slug in set(slugs)]
    elif only_changed:
        wanted = [e for e in tracked
                  if changed_locally.get(e.slug) or e.slug in held_back]
    else:
        wanted = tracked
    # Worked out once. Asking `candidates` for it walked the corpus again, and
    # the watch asks for the answer before every article.
    uncreated = ([_uncreated(e) for e in rows_all if not e.wa_id]
                 if slugs is None else [])

    rows, unreadable = [], []

    def answer() -> dict:
        return {
            "uncreated": uncreated,
            "scope": "named" if slugs is not None else
                     ("changed" if only_changed else "everything"),
            # What was actually read, which is fewer than were wanted when the
            # loop stopped early.
            "considered": len(rows) + len(unreadable),
            "tracked": len(tracked),
            "changedLocally": sum(1 for e in tracked if changed_locally.get(e.slug)),
            "entries": sorted(rows, key=lambda r: (-r["pending"], r["title"])),
            "unreadable": list(unreadable),
            # What reading the categories again changed; None when this check
            # did not read them.
            "categories": categories,
            # Public/private and Draft taken from the site; None likewise.
            "states": states,
            # How many of those were read from the site, the rest answering
            # from a copy the listing showed was still current.
            "fetched": fetched[0],
        }

    # Each article's date as the listing gave it. One unchanged since it was
    # last read answers from that copy; `fresh` reads every one from the site.
    listed = None if fresh or stubs is None else {
        st["id"]: (st.get("updateDate") or {}).get("date") for st in stubs}
    fetched = [0]

    tries = _Tries(wanted)
    for at, entity, again in tries:
        if watch and watch(at, tries.total, entity.title, answer()):
            break
        if again:
            _forget(unreadable, entity.slug)
        try:
            plan = status(entity.slug, listed)
            fetched[0] += bool(plan.get("fetched", True))
        except PublishError as exc:
            unreadable.append({"slug": entity.slug, "title": entity.title,
                               "reason": str(exc)})
            tries.failed(entity, exc)
            # Several in a row unanswered, and the rest would each wait out
            # their own timeouts before saying the same.
            if tries.hopeless:
                break
            continue
        tries.answered()
        rows.append({
            "slug": entity.slug,
            "title": entity.title,
            "template": entity.template,
            "url": plan.get("url"),
            "pending": _pending(plan),
            "fields": [c["key"] for c in plan["changed"]],
            "links": [row["label"] for row in plan["sidebarLinks"] if row.get("differs")],
            "panel": bool(plan["sidebarPanel"] and plan["sidebarPanel"]["differs"]
                          and plan["sidebarPanel"]["safe"]),
            "properties": [item["label"] for item in plan.get("metadata") or []
                           if "payload" in item],
            "refused": [f'{item["label"]}: {item["problem"]}'
                        for item in plan.get("metadata") or [] if item.get("problem")],
            "newCategories": [level for item in plan.get("metadata") or []
                              for level in item.get("newCategories") or []],
            "conflict": plan["conflict"],
            "blocked": [row["label"] for row in plan["sidebarLinks"]
                        if not row.get("target") and not row.get("targets")
                        and not row.get("clear")],
            "uncommitted": entity.slug in held_back,
            # Its date had moved on the site with nothing else, and this check
            # took it as read. Said, so a conflict does not vanish unexplained.
            "settled": bool(plan.get("settled")),
        })
        time.sleep(module.THROTTLE)

    found = answer()
    # The timelines go with any check not narrowed to named articles, so a run
    # of edits to entries goes out from here instead of one by one.
    stopped = found["considered"] < tries.total
    found["histories"] = None
    if slugs is None and not stopped:
        try:
            found["histories"] = pending_histories(watch)
        except PublishError as exc:
            found["histories"] = {"entries": [], "untitled": 0, "unreadable": [],
                                  "error": str(exc)}
    if watch:
        watch(found["considered"], tries.total, "", found)
    return found


def _titles() -> dict[str, str]:
    return {e.slug: e.title for e in entities.listing()}


def _uncreated(entity) -> dict:  # noqa: ANN001 - an entities.listing() row
    """An entity with no article yet, and the categories creating it makes."""
    return {"slug": entity.slug, "title": entity.title,
            "template": entity.template,
            "newCategories": missing_categories(entity.category or "")}


def create_all(slugs: list[str], watch: Watch | None = None) -> dict:
    """Create these entities on World Anvil, one at a time, as private drafts.

    Creating is its own act and stays one: nothing here is implied by a push,
    and each article arrives private, off the live world until its author
    publishes it there.
    """
    module = _push_module()
    titles = _titles()
    made, failed = [], []

    def answer() -> dict:
        return {"created": list(made), "failed": list(failed)}

    tries = _Tries(slugs, again=False)
    for at, slug, _ in tries:
        if watch and watch(at, len(slugs), titles.get(slug, slug), answer()):
            break
        try:
            # The front page's list is rewritten once, below, not per article.
            made.append(create(slug, homepage=False))
            tries.answered()
        except PublishError as exc:
            failed.append({"slug": slug, "reason": str(exc)})
            tries.failed(slug, exc)
            if tries.hopeless:
                break
        except KeyError:
            failed.append({"slug": slug, "reason": "no entity by that name"})
        time.sleep(module.THROTTLE)

    found = answer()
    if made:
        found["homepage"] = _homepage_after()
    if watch:
        watch(len(made) + len(failed), len(slugs), "", found)
    return found


def pull_plan_all(slugs: list[str], watch: Watch | None = None) -> dict:
    """What a pull would bring back for each of these, without writing.

    The check on the publish page runs the other way round: it works out what
    the file would send, so a remote that has moved shows up as a conflict and
    nothing more. Knowing something differs is not knowing what differs, and
    the answer only exists in this direction.
    """
    module = _push_module()
    known = {e.slug: e for e in entities.listing()}

    rows, unreadable = [], []

    def answer() -> dict:
        return {
            "considered": len(rows) + len(unreadable),
            "asked": len(slugs),
            "entries": list(rows),
            "unreadable": list(unreadable),
            # The ones worth a press: everything else read the same both sides.
            "coming": sum(1 for r in rows
                          if r["sections"] or r["rows"] or r["metadata"]),
        }

    tries = _Tries(slugs)
    for at, slug, again in tries:
        title = known[slug].title if slug in known else slug
        if watch and watch(at, tries.total, title, answer()):
            break
        if slug not in known:
            unreadable.append({"slug": slug, "title": slug,
                               "reason": "no entity by that name"})
            continue
        if again:
            _forget(unreadable, slug)
        try:
            plan = pull_status(slug)
        except PublishError as exc:
            unreadable.append({"slug": slug, "title": known[slug].title,
                               "reason": str(exc)})
            tries.failed(slug, exc)
            if tries.hopeless:
                break
            continue
        tries.answered()
        if not plan["tracked"]:
            unreadable.append({"slug": slug, "title": known[slug].title,
                               "reason": plan["reason"]})
            continue
        rows.append({
            "slug": slug,
            "title": known[slug].title,
            "url": plan.get("url"),
            "updateDate": plan.get("updateDate"),
            "sections": [s["label"] for s in plan["sections"]],
            "rows": [r["label"] for r in plan["rows"]],
            # These are short enough to show both sides, and a bare "icon"
            # tells nobody what the icon is here or what it would become.
            "metadata": [{"label": m["label"], "from": m["local"] or "none",
                          "to": m["live"] or "none"}
                         for m in plan["metadata"]],
            # Reported rather than written: a field the site holds empty while
            # the file has text is as likely to have never been pushed.
            "blank": [b["label"] for b in plan["blank"]],
            "composed": [c["label"] for c in plan["composed"]],
            "uncommitted": plan["uncommitted"],
        })
        time.sleep(module.THROTTLE)

    found = answer()
    if watch:
        watch(found["considered"], tries.total, "", found)
    return found


def pull_all(slugs: list[str], watch: Watch | None = None) -> dict:
    """Pull the named entities one at a time, carrying on past a failure.

    Each goes through the same path a single pull takes, so every guard
    applies: the file is copied to `schemas/pulled-over/` first, no local field
    is emptied, and the entity is committed when something lands.
    """
    module = _push_module()
    titles = _titles()
    done, failed, quiet = [], [], []

    def answer() -> dict:
        return {"pulled": list(done), "failed": list(failed), "quiet": list(quiet),
                "verified": bool(done) and not any(d["failed"] for d in done)}

    tries = _Tries(slugs)
    for at, slug, again in tries:
        if watch and watch(at, tries.total, titles.get(slug, slug), answer()):
            break
        if again:
            _forget(failed, slug)
        try:
            result = pull(slug)
        except PublishError as exc:
            failed.append({"slug": slug, "reason": str(exc)})
            tries.failed(slug, exc)
            if tries.hopeless:
                break
            continue
        except KeyError:
            failed.append({"slug": slug, "reason": "no entity by that name"})
            continue
        tries.answered()
        if not result["pulled"]:
            quiet.append({"slug": slug, "reason": "the file already said it"})
        else:
            done.append({"slug": slug, "pulled": result["pulled"],
                         "failed": result["failed"],
                         "kept": result.get("kept"),
                         "commit": result.get("commit")})
        time.sleep(module.THROTTLE)

    found = answer()
    if watch:
        watch(len(done) + len(failed) + len(quiet), tries.total, "", found)
    return found


def _world_maps() -> list[dict]:
    """Every world map with its pins, each pin read whole. Reads only."""
    from wa import categories as wa_categories

    headers, post, base = wa_categories._wire()
    found, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/maps", params={"id": WORLD},
                            json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        batch = r.json().get("entities") or []
        found.extend(batch)
        if len(batch) < 50:
            break
        offset += 50
    maps = []
    for stub in found:
        m = reading.get(f"{base}/map", params={"id": stub["id"], "granularity": 2},
                        headers=headers, timeout=25)
        m.raise_for_status()
        markers = []
        for pin in m.json().get("markers") or []:
            got = reading.get(f"{base}/marker", params={"id": pin["id"], "granularity": 2},
                              headers=headers, timeout=25)
            got.raise_for_status()
            markers.append(got.json())
            time.sleep(0.2)
        image = m.json().get("image")
        maps.append({"id": stub["id"], "title": stub.get("title") or "", "markers": markers,
                     "image": image.get("url") if isinstance(image, dict) else ""})
    return maps


def map_pins() -> dict:
    """Every pin on the world's maps, what it links to, and what it could.

    Reads only. The articles come from the saved copies, so one made on the
    site since the last read appears once it has been read.
    """
    from wa import maps as wa_maps

    try:
        maps = _world_maps()
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "reading the world's maps") from exc
    every = wa_maps.articles()
    # A pin's type, as read, names no picture, so it is found by the type's id.
    shown = {t["id"]: t["picture"] for t in wa_maps.saved_types()}

    def picture_of(pin: dict) -> str:
        kind = pin.get("markertype")
        return shown.get(kind.get("id", ""), "") if isinstance(kind, dict) else ""

    return {"pins": wa_maps.plan(maps, every),
            "maps": [{"id": m["id"], "title": m["title"], "pins": len(m["markers"]),
                      "image": m.get("image") or "",
                      # Where each pin sits, so the page can draw them on the
                      # image and a new one can be placed among them.
                      "places": [{"id": k["id"], "title": k.get("title") or "",
                                  "x": k.get("geoX"), "y": k.get("geoY"),
                                  "picture": picture_of(k),
                                  # What a pin's panel shows and can change.
                                  "type": (k.get("markertype") or {}).get("id", "")
                                  if isinstance(k.get("markertype"), dict) else "",
                                  "description": k.get("description") or "",
                                  "state": k.get("state") or "public",
                                  "link": wa_maps.link_of(k)}
                                 for k in m["markers"]]}
                     for m in maps],
            "articles": every}


def pin_types(refresh: bool = False) -> dict:
    """World Anvil's pin types, with a picture for each.

    The list World Anvil gives names each type but not the `identifier` its
    picture is named by, so each type is read once on its own and the lot is
    saved. About six hundred reads, done once; `refresh` reads them again.
    """
    from wa import categories as wa_categories
    from wa import maps as wa_maps

    held = [] if refresh else wa_maps.saved_types()
    # A list saved before sizes were kept is read again, once.
    if held and all("size" in t for t in held):
        return {"types": held}
    headers, post, base = wa_categories._wire()
    try:
        stubs, offset = [], 0
        while True:
            r = reading.listing(f"{base}/markertypes", params={"id": WORLD},
                                json={"limit": 50, "offset": offset}, headers=post,
                                timeout=25)
            r.raise_for_status()
            batch = r.json().get("entities") or []
            stubs.extend(batch)
            if len(batch) < 50:
                break
            offset += 50
        types = []
        for stub in stubs:
            d = reading.get(f"{base}/markertype", params={"id": stub["id"], "granularity": 2},
                            headers=headers, timeout=25)
            # Some listed types answer 404 read on their own. Such a type is
            # still offered, without a picture, rather than stopping the rest.
            if d.status_code == 404:
                full: dict = {}
            else:
                d.raise_for_status()
                full = d.json()
            ident = full.get("identifier") or ""
            types.append({"id": stub["id"], "title": stub.get("title") or "",
                          "identifier": ident, "tags": stub.get("tags") or "",
                          "picture": wa_maps.picture(ident),
                          # How the picture sits on the map: its size, and
                          # which point of it is the pin's place.
                          "size": [full.get("iconSizeWidth"), full.get("iconSizeHeight")],
                          "anchor": [full.get("iconAnchorX"), full.get("iconAnchorY")]})
            time.sleep(0.15)
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "reading World Anvil's pin types") from exc
    types.sort(key=lambda t: t["title"].casefold())
    wa_maps.save_types(types)
    return {"types": types}


def update_pin(pin_id: str, title: str | None = None, description: str | None = None,
               x: int | None = None, y: int | None = None, type_id: str | None = None,
               article_id: str | None = None, private: bool | None = None) -> dict:
    """Change an existing pin: what it says, where it sits, its type, its link.

    Only what is given is sent. `article_id` "" takes the link off; an article
    goes in the field its class takes, and the field the old link was in is
    emptied when that differs, so the pin does not hold two. Every change is
    read back, and one World Anvil did not keep is said by name.
    """
    import requests
    from wa import categories as wa_categories
    from wa import maps as wa_maps

    headers, write_headers, base = wa_categories._wire()
    try:
        before = reading.get(f"{base}/marker", params={"id": pin_id, "granularity": 2},
                             headers=headers, timeout=25)
        before.raise_for_status()
        was = before.json()
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "reading the pin") from exc

    payload: dict = {}
    wanted: dict = {}
    if title is not None:
        if not title.strip():
            raise PublishError("a pin needs a title")
        payload["title"] = wanted["title"] = title.strip()
    if description is not None:
        payload["description"] = wanted["description"] = description
    if x is not None and y is not None:
        if x < 0 or y < 0:
            raise PublishError("a pin goes on the map, so neither coordinate is below 0")
        payload["geoX"], payload["geoY"] = wanted["geoX"], wanted["geoY"] = int(x), int(y)
    if type_id is not None:
        payload["markertype"] = {"id": type_id}
    if private is not None:
        payload["state"] = wanted["state"] = "private" if private else "public"
    old = wa_maps.link_of(was)
    if article_id is not None:
        if article_id:
            article = {a["id"]: a for a in wa_maps.articles()}.get(article_id)
            if not article:
                raise PublishError("that article is not one the world holds")
            field = wa_maps.field_for(article["class"])
            payload[field] = {"id": article_id}
            if old and old["field"] != field and old["field"] != "targetMap":
                payload[old["field"]] = None
        elif old and old["field"] != "targetMap":
            payload[old["field"]] = None
    if not payload:
        return {"id": pin_id, "changed": [], "failed": []}

    try:
        answer = requests.patch(f"{base}/marker", params={"id": pin_id}, json=payload,
                                headers=write_headers, timeout=30)
        if answer.status_code == 422:
            raise PublishError(f"World Anvil refused the change: {answer.text[:200]}")
        answer.raise_for_status()
        time.sleep(0.4)
        back = reading.get(f"{base}/marker", params={"id": pin_id, "granularity": 2},
                           headers=headers, timeout=25)
        back.raise_for_status()
        now = back.json()
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "changing the pin") from exc

    failed = [k for k, v in wanted.items() if (now.get(k) or "") != (v or "")]
    if type_id is not None and (now.get("markertype") or {}).get("id") != type_id:
        failed.append("markertype")
    link = wa_maps.link_of(now)
    if article_id is not None:
        if (link["id"] if link and link["field"] != "targetMap" else "") != article_id:
            failed.append("link")
    return {"id": pin_id, "changed": sorted(set(payload) - set(failed)),
            "failed": failed, "link": link}


def create_pin(map_id: str, x: int, y: int, title: str, type_id: str,
               article_id: str = "", private: bool = False) -> dict:
    """Put a new pin on a world map, read it back, and link it if asked.

    `x` counts image pixels from the left and `y` from the bottom, the way the
    pins already there are placed. A pin must name the world as well as its
    map, or World Anvil refuses it with "No World Id Provided". The link goes
    through `link_pins`, so it is read back the same way.
    """
    import requests
    from wa import categories as wa_categories
    from wa import maps as wa_maps

    title = title.strip()
    if not title:
        raise PublishError("a pin needs a title")
    if x < 0 or y < 0:
        raise PublishError("a pin goes on the map, so neither coordinate is below 0")
    headers, write_headers, base = wa_categories._wire()
    payload = {"title": title, "world": {"id": WORLD}, "map": {"id": map_id},
               "geoX": int(x), "geoY": int(y), "markertype": {"id": type_id},
               "state": "private" if private else "public"}
    try:
        answer = requests.put(f"{base}/marker", json=payload, headers=write_headers,
                              timeout=30)
        if answer.status_code == 422:
            raise PublishError(f"World Anvil refused the pin: {answer.text[:200]}")
        answer.raise_for_status()
        made = answer.json().get("id")
        if not made:
            raise PublishError("World Anvil answered without the new pin's id")
        time.sleep(0.4)
        back = reading.get(f"{base}/marker", params={"id": made, "granularity": 2},
                           headers=headers, timeout=25)
        back.raise_for_status()
        held = back.json()
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "making the pin") from exc
    placed = (held.get("geoX"), held.get("geoY")) == (int(x), int(y))
    linked = None
    if article_id:
        linked = link_pins([{"id": made, "article": article_id}])
    return {"id": made, "title": held.get("title") or title, "placed": placed,
            "state": held.get("state"), "link": linked,
            "picture": wa_maps.picture(next(
                (t["identifier"] for t in wa_maps.saved_types() if t["id"] == type_id), ""))}


def link_pins(links: list[dict]) -> dict:
    """Link each pin to the article chosen for it, and read it back.

    `links` is [{"id": pin id, "article": article id}]. The field follows the
    article's class (see `wa/maps.py`). Each write is read back, since World
    Anvil answers a write it ignored with the same 200 as one it kept, and a
    pin it did not keep is reported. One pin failing does not stop the rest.
    """
    import requests
    from wa import maps as wa_maps
    from wa import categories as wa_categories

    by_id = {a["id"]: a for a in wa_maps.articles()}
    headers, write_headers, base = wa_categories._wire()
    linked, failed = [], []
    for item in links:
        pin, art_id = str(item.get("id") or ""), str(item.get("article") or "")
        article = by_id.get(art_id)
        if not pin or not article:
            failed.append({"id": pin, "reason": "no such article in the world"})
            continue
        field = wa_maps.field_for(article["class"])
        try:
            answer = requests.patch(f"{base}/marker", params={"id": pin},
                                    json={field: {"id": article["id"]}},
                                    headers=write_headers, timeout=30)
            if answer.status_code == 422:
                failed.append({"id": pin, "title": article["title"],
                               "reason": f"World Anvil refused it: {answer.text[:200]}"})
                continue
            answer.raise_for_status()
            time.sleep(0.3)
            back = reading.get(f"{base}/marker", params={"id": pin, "granularity": 2},
                               headers=headers, timeout=25)
            back.raise_for_status()
            now = wa_maps.link_of(back.json())
        except Exception as exc:  # noqa: BLE001 - one pin, said, and the rest go on
            failed.append({"id": pin, "title": article["title"],
                           "reason": str(_failure(exc, "linking the pin"))})
            continue
        if now and now["id"] == article["id"]:
            linked.append({"id": pin, "title": article["title"], "field": field})
        else:
            failed.append({"id": pin, "title": article["title"],
                           "reason": f"World Anvil answered yes, and the pin still "
                                     f"links to {now['title'] if now else 'nothing'}. "
                                     f"It may not take a {article['class']} in {field}."})
        time.sleep(0.5)
    return {"linked": linked, "failed": failed}


def _sweep(stubs: list[dict]) -> dict:
    """Move aside saved copies of articles the world's full list no longer names.

    Called wherever the complete list has just been read. See `wa/retire.py`.
    """
    from wa import retire
    from wa import sidebar as wa_sidebar

    found = retire.retire_unlisted({s["id"] for s in stubs if s.get("id")},
                                   set(_claimed()))
    if found["moved"]:
        wa_sidebar.forget()
    return found


def title_drift(refresh: bool = False) -> dict:
    """Articles whose file heading differs from the title World Anvil lists.

    The site's titles come from the world's own list, which the link search
    keeps, so this page needs no read of its own unless asked. Reports how old
    that list is, since a rename made on the site since then is not in it.
    """
    from wa import titles

    refreshed = titles.refresh(0) if refresh else None
    rows = [{"slug": e.slug, "title": e.title, "wa_id": e.wa_id}
            for e in entities.listing() if e.wa_id]
    return {"differ": titles.differing(rows), "age": titles.age(),
            "refreshed": refreshed}


def use_title(slug: str, side: str) -> dict:
    """Settle a title that differs: the file's goes to the site, or the site's
    comes into the file.

    `file` records the site's present title as the one to be replaced, which is
    what makes the next push offer the new title. `site` rewrites the heading
    and leaves nothing owed. Neither writes to World Anvil.
    """
    from wa import manifest as wa_manifest
    from wa import titles
    from api import records

    if side not in ("file", "site"):
        raise PublishError("choose the file's title or the site's")
    path = entities.find(slug)
    entity = entities.summarise(path)
    if not entity.wa_id:
        raise PublishError("this article is not on World Anvil yet, so it has no site title")
    site = " ".join((titles.load().get(entity.wa_id) or "").split())
    if not site:
        raise PublishError("the site's title has not been read; refresh the list first")
    if site == entity.title:
        return {"slug": slug, "side": side, "file": entity.title, "site": site,
                "changed": False}
    with _WRITING:
        rows = wa_manifest.load()
        if side == "file":
            if slug not in rows:
                raise PublishError("this article has no manifest row; publish it once first")
            rows[slug]["titleWas"] = site
            wa_manifest.save(rows)
            records.touch(f"Rename {entity.title} on World Anvil from {site}",
                          wa_manifest.MANIFEST)
        else:
            entities.rename(slug, title=site)
            rows = wa_manifest.load()
            if slug in rows and rows[slug].pop("titleWas", None) is not None:
                wa_manifest.save(rows)
            records.touch(f"Take {site} as the title of {slug}", path.parent,
                          wa_manifest.MANIFEST)
    return {"slug": slug, "side": side, "file": entity.title, "site": site,
            "changed": True}


def _worth_listing(stubs: list[dict]) -> dict[str, str]:
    """When each article last changed in a way worth listing on the front page.

    The site's `updateDate` moves for a link added or a title fixed, so listing
    by it filled the front page with edits. This measures each article's files
    against what they held when it was last listed (`wa/homepage.py` says what
    counts) and keeps that record. An article that cannot be read here is
    dated by the site, as it was before.
    """
    from wa import homepage
    from wa import templates as wa_templates

    module = _push_module()
    held = homepage.load_recent()
    by_id = {e.wa_id: e for e in entities.listing() if e.wa_id}
    snapshots: dict[str, dict] = {}
    for stub in stubs:
        ident = stub.get("id")
        entity = by_id.get(ident)
        if entity is None or (held.get(ident) or {}).get("seen") == homepage._when(stub):
            continue
        try:
            path = entities.find(entity.slug)
            prose = set(wa_templates.publishable(entity.template).values())
            snapshots[ident] = homepage.snapshot(module.local_fields(path), prose)
        except Exception:  # noqa: BLE001 - one unreadable file must not stop the list
            continue
    when, kept = homepage.stamp(stubs, snapshots, held)
    if kept != held:
        homepage.save_recent(kept)
    return when


def refresh_homepage(force: bool = False) -> dict:
    """Rewrite the world's front-page list of recent articles.

    World Anvil's own Recent Articles list is picked by hand in its editor and
    the API cannot pick for it, so the list is written into one of the world's
    homepage blocks instead. See `wa/homepage.py` for what goes in.

    `force` runs it while it is switched off, which is what the World page's
    button does. A block holding text this tool did not write is never
    overwritten. The write is read back, since World Anvil answers a write it
    ignored with the same 200 as one it kept.
    """
    from wa import homepage

    held = homepage.settings()
    if not held["enabled"] and not force:
        return {"off": True, **held}
    module = _push_module()
    try:
        stubs = _world_article_stubs()
        when = _worth_listing(stubs)
        chosen = homepage.recent(stubs, held["count"], when)
        live = _world_live()
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "reading the world's articles") from exc
    # The whole list is in hand, so saved copies of articles it no longer
    # names are moved aside here, after every publish.
    retired = _sweep(stubs)["moved"]
    text = homepage.render(chosen)
    was = live.get(held["block"]) or ""
    titles = [a["title"] for a in chosen]
    if not homepage.ours(was):
        raise PublishError(
            f"the homepage block it writes to ({held['block']}) holds text written "
            "by hand, so it was left alone. Choose another block on the World page.")
    # Which articles came onto the list and which went off it. Nearly every
    # publish reorders the list, since the article just written is now the
    # newest, and a notification saying so after every push said nothing.
    named = {s["id"]: s.get("title") or s["id"] for s in stubs}
    before = list(dict.fromkeys(re.findall(r"[0-9a-f]{8}-[0-9a-f-]{27}", was)))
    after = [a["id"] for a in chosen]
    news = {"added": [named.get(i, i) for i in after if i not in before],
            "dropped": [named.get(i, i) for i in before if i not in after]}
    if module.normalise(was) == module.normalise(text):
        return {"changed": False, "articles": titles, "retired": retired, **news, **held}
    try:
        _world_patch({held["block"]: text})
        landed = _world_live().get(held["block"]) or ""
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "writing the homepage list") from exc
    if module.normalise(landed) != module.normalise(text):
        raise PublishError("World Anvil answered yes, and the homepage block still "
                           "holds what it held before. The write did not take.")
    return {"changed": True, "articles": titles, "retired": retired, **news, **held}


def set_homepage(enabled: bool | None = None, count: int | None = None,
                 block: str | None = None) -> dict:
    """Change how the front page's list is kept, and bring the site in line.

    Moving it to another block, or switching it off, empties the block it was
    in, so the old list does not stay on the front page beside the new one or
    after it was turned off. Only a block holding what this tool wrote is
    emptied. Switched on, the list is rewritten straight away.
    """
    from wa import homepage

    before = homepage.settings()
    wanted = {**before, **{k: v for k, v in
                           (("enabled", enabled), ("count", count), ("block", block))
                           if v is not None}}
    leaving = before["enabled"] and (not wanted["enabled"]
                                     or wanted["block"] != before["block"])
    # Asked before anything is changed or saved, so a refusal leaves the site
    # and the setting as they were: a hand-written target block, found only
    # after the old block was emptied, once took the list off the front page.
    if wanted["enabled"] and wanted["block"] != before["block"]:
        try:
            target = _world_live().get(wanted["block"]) or ""
        except Exception as exc:  # noqa: BLE001
            raise _failure(exc, "reading the world") from exc
        if not homepage.ours(target):
            raise PublishError(
                f"{wanted['block']} holds text written by hand, so the list was not "
                "moved there. Choose an empty block.")
    try:
        now = homepage.save_settings(enabled, count, block)
    except ValueError as exc:
        raise PublishError(str(exc)) from exc

    cleared = None
    if leaving:
        try:
            was = _world_live().get(before["block"]) or ""
            if was.strip() and homepage.ours(was):
                _world_patch({before["block"]: ""})
                if (_world_live().get(before["block"]) or "").strip():
                    raise PublishError(
                        f"World Anvil answered yes, and {before['block']} still holds "
                        "the old list. The write did not take.")
                cleared = before["block"]
        except PublishError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise _failure(exc, "emptying the block the list was in") from exc

    result = refresh_homepage() if now["enabled"] else {"off": True, **now}
    return {**result, "cleared": cleared}


def homepage_settings() -> dict:
    """How the front page's list is kept. Reads nothing from the site."""
    from wa import homepage
    return {**homepage.settings(), "blocks": list(homepage.BLOCKS),
            "most": homepage.MOST}


def _homepage_after() -> dict:
    """Rewrite the homepage list after a publish. Never raises.

    The publish has already landed by the time this runs, so a failure here is
    said beside it rather than turning the publish into one.
    """
    try:
        return refresh_homepage()
    except PublishError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - reported, never raised
        return {"error": str(_failure(exc, "rewriting the homepage list"))}


def push_all(slugs: list[str], watch: Watch | None = None) -> dict:
    """Push the named entities one at a time, carrying on past a failure.

    Each is pushed through the same path a single one takes, so every guard
    applies: a remote that has moved is refused, a refused drop-down value is
    left out, and a hand-written panel is not overwritten.
    """
    module = _push_module()
    titles = _titles()
    done, failed, skipped = [], [], []

    def answer() -> dict:
        # `all` of nothing is true, and a run where every entity failed
        # reported itself verified because of it. Verified means something was
        # sent and all of it landed.
        return {"pushed": list(done), "failed": list(failed),
                "skipped": list(skipped),
                "verified": bool(done) and all(d["verified"] for d in done)}

    # Asked again when a push goes unanswered, which is safe for a push where
    # it is not for a creation: a second go reads the article first, so a
    # write that did land shows as a moved date whose fields already match,
    # and is taken as read; one that half landed is refused as a conflict.
    tries = _Tries(slugs)
    for at, slug, again in tries:
        if watch and watch(at, tries.total, titles.get(slug, slug), answer()):
            break
        if again:
            _forget(failed, slug)
        try:
            # The front page's list is rewritten once, below, not per article.
            result = push(slug, homepage=False)
        except PublishError as exc:
            failed.append({"slug": slug, "reason": str(exc)})
            tries.failed(slug, exc)
            if tries.hopeless:
                break
            continue
        except KeyError:
            failed.append({"slug": slug, "reason": "no entity by that name"})
            continue
        tries.answered()
        if not result["pushed"]:
            skipped.append({"slug": slug, "reason": "nothing differed",
                            "commit": result.get("commit")})
        else:
            done.append({"slug": slug, "pushed": result["pushed"],
                         "failed": result["failed"],
                         "verified": result["verified"],
                         "commit": result.get("commit")})
        time.sleep(module.THROTTLE)

    found = answer()
    if done:
        found["homepage"] = _homepage_after()
    if watch:
        watch(len(done) + len(failed) + len(skipped), tries.total, "", found)
    return found


# ---------------------------------------------------------------- importing

# The roots an entity folder can sit in. An imported article goes into an
# entity-type folder directly under one of these, made if it is not there yet:
# the corpus adds a folder rather than nesting deeper.
ROOTS = ("meridia", "starverse")

# The category tree the Legacy of Meridia material is filed under on the site.
# An article filed there belongs at the Starverse level and is pre-Fall.
LEGACY = "Legacy of Meridia"

ERAS = ("pre-fall", "post-fall", "both")


def _claimed() -> dict[str, str]:
    """wa_id -> the folder a canon.md already holding that article sits in."""
    from wa import bootstrap as wa_bootstrap
    held = dict(wa_bootstrap.ADOPTED)
    for path in entities.canon_paths():
        wa_id = entities.summarise(path).wa_id
        if wa_id:
            held[wa_id] = path.parent.relative_to(REPO).as_posix()
    return held


def _import_defaults(article: dict, category: str) -> dict:
    """Where an article made on the site goes, and its era, as a suggestion.

    The folder comes from the seeder's own table, so an import and a seed agree.
    Filed under Legacy of Meridia, the same kind of folder sits under
    starverse/ instead, and the era is pre-Fall.
    """
    from wa import bootstrap as wa_bootstrap
    folder = wa_bootstrap.destination(article)
    legacy = category == LEGACY or category.startswith(LEGACY + " / ")
    if legacy and folder:
        folder = "starverse/" + folder.split("/", 1)[1]
    if legacy:
        era = "pre-fall"
    elif folder.startswith("starverse/") and article.get("templateType") != "species":
        era = "both"
    else:
        era = "post-fall"
    return {"folder": folder, "era": era}


def _world_article_stubs() -> list[dict]:
    """Every article in the world as World Anvil lists it: id, title, date."""
    from wa import categories as wa_categories

    _, post, base = wa_categories._wire()
    stubs, offset = [], 0
    while True:
        r = reading.listing(f"{base}/world/articles", params={"id": wa_categories.WORLD},
                            json={"limit": 50, "offset": offset}, headers=post, timeout=25)
        r.raise_for_status()
        if r.json().get("success") is False:
            raise PublishError("listing the world's articles returned success=false")
        batch = r.json().get("entities", [])
        stubs.extend(batch)
        if len(batch) < 50:
            return stubs
        offset += 50


def importable() -> dict:
    """Articles World Anvil holds that no file in the corpus does.

    Read from the site rather than the cache, since the cache only learns of an
    article when something fetches it, and an article made on the site is
    exactly the one nothing has fetched. Each one found is fetched whole and
    cached, which is what the import then reads.

    An article whose title the corpus already has is marked: a create that
    timed out can leave a second, empty copy on the site, and importing that
    would put a second folder beside the first.
    """
    from wa import bootstrap as wa_bootstrap
    from wa import templates as wa_templates

    module = _push_module()
    try:
        stubs = _world_article_stubs()
    except PublishError:
        raise
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise _failure(exc, "listing the world's articles") from exc

    claimed = _claimed()
    titles: dict[str, str] = {}
    for entity in entities.listing():
        titles.setdefault(entity.title.strip().casefold(), entity.slug)
    paths = {c["id"]: c["path"] for c in entities.categories()}

    rows = []
    for stub in stubs:
        if stub["id"] in claimed:
            continue
        cached = module.CACHE / f"{stub['id']}.json"
        article = (json.loads(cached.read_text(encoding="utf-8"))
                   if cached.is_file() else None)
        if article is None or article.get("updateDate") != stub.get("updateDate"):
            try:
                article = module.fetch(stub["id"])
            except Exception as exc:  # noqa: BLE001
                raise _failure(exc, f"reading {stub.get('title') or stub['id']}") from exc
            cached.write_text(json.dumps(article, indent=2, ensure_ascii=False),
                              encoding="utf-8")
            time.sleep(0.4)
        rows.append(_importable_row(article, paths, titles))

    rows.sort(key=lambda r: (r["onboarding"], r["title"].casefold()))
    folders = {f["folder"] for f in entities.folder_options()["folders"]}
    folders |= {r["folder"] for r in rows if r["folder"]}
    # The whole list is in hand, so the saved copies it no longer names are
    # moved aside, and any article deleted on the site while a file still
    # holds it is said.
    swept = _sweep(stubs)
    return {"articles": rows, "folders": sorted(folders), "eras": list(ERAS),
            "templates": sorted(wa_templates.registry()),
            "retired": swept["moved"], "goneButFiled": swept["claimed"],
            "sweepHeld": swept["held"]}


def _importable_row(article: dict, paths: dict[str, str],
                    titles: dict[str, str]) -> dict:
    """One article not in the corpus, as the import list shows it."""
    from wa import bootstrap as wa_bootstrap
    from wa import templates as wa_templates

    template = (article.get("templateType") or "").lower()
    category = article.get("category")
    path = paths.get(category.get("id"), "") if isinstance(category, dict) else ""
    title = (article.get("title") or "").strip()
    known = template in wa_templates.registry()
    return {
        "id": article["id"],
        "title": title,
        "template": template,
        "known": known,
        "category": path,
        "state": article.get("state"),
        "prose": wa_bootstrap.plan_item(article, "", set())["prose"] if known else 0,
        "url": article.get("url"),
        # A corpus entity of the same title, which this may be a second copy of.
        "sameTitle": titles.get(title.casefold()),
        # World Anvil's own onboarding articles, which the seeder skips.
        "onboarding": template in wa_bootstrap.SKIP_TEMPLATES,
        **_import_defaults(article, path),
    }


def _import_folder(folder: str) -> pathlib.Path:
    """The entity-type folder an import writes into, made if it is new."""
    parts = folder.strip().strip("/").split("/")
    if (len(parts) != 2 or parts[0] not in ROOTS
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", parts[1])):
        raise PublishError(
            f"{folder!r} is not an entity-type folder. One sits directly under "
            f"{' or '.join(ROOTS)}, named in lower case, like starverse/species")
    target = REPO / parts[0] / parts[1]
    target.mkdir(exist_ok=True)
    return target


def import_article(wa_id: str, folder: str, era: str, commit: bool = True) -> dict:
    """Bring an article made on World Anvil into the corpus.

    The file is seeded the way the seeder writes one, then the app's own pull
    is run over it, so the category, the icon, the link fields and the footer
    come in the same way they would for any article, and are read back the way
    a pull checks itself. Nothing is sent to World Anvil.
    """
    from wa import bootstrap as wa_bootstrap
    from wa import sidebar as wa_sidebar
    from wa import templates as wa_templates

    if era not in ERAS:
        raise PublishError(f"an era is {', '.join(ERAS)}, not {era!r}")
    held = _claimed().get(wa_id)
    if held:
        raise PublishError(f"that article is already in the corpus, at {held}")

    module = _push_module()
    try:
        article = _cache(module, wa_id)
    except Exception as exc:  # noqa: BLE001
        raise _failure(exc, "reading the article") from exc
    template = (article.get("templateType") or "").lower()
    if template not in wa_templates.registry():
        raise PublishError(f"World Anvil calls its template {template!r}, "
                           "which the template reference does not have")
    if not (article.get("title") or "").strip():
        raise PublishError("the article has no title on World Anvil")
    target = _import_folder(folder)

    taken = {p.parent.name for p in entities.canon_paths()}
    item = wa_bootstrap.plan_item(article, target.relative_to(REPO).as_posix(), taken)
    item["era"] = era
    canon = target / item["slug"] / "canon.md"
    canon.parent.mkdir()
    canon.write_text(wa_bootstrap.render(item), encoding="utf-8", newline="\n")
    entities._wrote(canon)
    wa_sidebar.forget()

    pulled = pull(item["slug"], commit=False, keep=False)
    record(item["slug"])

    done = None
    if commit and not pulled.get("failed"):
        where = canon.parent.relative_to(REPO).as_posix()
        done = commit_paths(
            REPO, [where, MANIFEST], f"Import {item['title']}",
            f"Brought in from World Anvil, where it was made, into {where}.")
    return {**entities.detail(item["slug"]), "slug": item["slug"],
            "pulled": pulled.get("pulled", []), "failed": pulled.get("failed", []),
            "unpulled": pulled.get("unpulled", []), "commit": done}
