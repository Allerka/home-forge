"""The images an article carries, and where to find them.

An image is not part of a canon file. It is uploaded in the editor and the
article holds a reference to it, so the only record of one is the cached
article, and the only way to a picture is the image record's own url.

Two lookups sit behind that. The article cache says which image an article
uses, by numeric id, offline. `GET /image?id=` turns the id into a url, needs
credentials, and is cached here so it happens once per image.

The uploads url is served without authentication, checked against a private
world's portrait, so a browser can point an `img` straight at it.
"""

from __future__ import annotations

import json
import pathlib
import re

from wa import templates as wa_templates

HERE = pathlib.Path(__file__).resolve().parent.parent
ARTICLES = HERE / "schemas" / "articles"
IMAGES = HERE / "schemas" / "_images.json"

# World Anvil's stand-in when an article has no cover of its own. It carries a
# negative id and no file, so there is nothing to show.
NO_IMAGE = -1

# The world's default cover, as last read. Once a world has one, World Anvil
# puts it in the `cover` of every article that has none of its own, where it
# used to put the -1 above, and the app showed it as every article's own.
WORLD_COVER = HERE / "schemas" / "_world_cover.json"


def remember_world(world: dict) -> None:
    """Keep the world's default cover id, from any reading of the world."""
    import time
    held = world.get("globalcover")
    cover = held.get("id") if isinstance(held, dict) else None
    cover = int(cover) if cover is not None and int(cover) > 0 else None
    WORLD_COVER.parent.mkdir(parents=True, exist_ok=True)
    WORLD_COVER.write_text(json.dumps({"globalcover": cover, "read": time.time()}) + "\n",
                           encoding="utf-8")


def default_cover() -> tuple[int | None, float]:
    """-> (the world's default cover id, when that was read), or (None, 0.0)
    when the world has not been read."""
    try:
        held = json.loads(WORLD_COVER.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, 0.0
    return held.get("globalcover"), float(held.get("read") or 0.0)


def _cached() -> dict[str, dict]:
    if not IMAGES.is_file():
        return {}
    try:
        return json.loads(IMAGES.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _remember(records: dict[str, dict]) -> None:
    IMAGES.parent.mkdir(parents=True, exist_ok=True)
    IMAGES.write_text(json.dumps(records, indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")


def _article(wa_id: str) -> dict:
    path = ARTICLES / f"{wa_id}.json"
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def referenced(wa_id: str, template: str, article: dict | None = None) -> list[dict]:
    """The image fields this article fills. -> [{key, label, id, title}]

    The template says which fields are images; the article says which of them
    hold one. Cover is not a template field — every article has one — so it is
    named here rather than looked up.

    Pass `article` to read a copy already in hand. The cached one is written by
    a push or a pull, so a picture added in the editor since then is not in it,
    and the app showed nothing where the site showed a portrait.

    A cover that is the world's default is not the article's own: World Anvil
    fills it in for every article without one, and counting it put the same
    picture on every article and marked none of them as having no picture.
    """
    article = _article(wa_id) if article is None else article
    if not article:
        return []
    labels = {f.key: f.label for f in wa_templates.fields(template)
              if f.input.lower() == "image"}
    labels.setdefault("cover", "Cover")
    inherited, _ = default_cover()
    out = []
    for key, label in labels.items():
        value = article.get(key)
        if not isinstance(value, dict) or int(value.get("id", NO_IMAGE)) <= 0:
            continue
        if key == "cover" and inherited is not None and int(value["id"]) == inherited:
            continue
        out.append({"key": key, "label": label, "id": int(value["id"]),
                    "title": value.get("title") or "",
                    # The file's address as the article has it now. An image
                    # can have its file replaced on the site and keep its id.
                    "url": value.get("url") or ""})
    return out


def shown(wa_id: str, template: str, article: dict | None = None) -> list[dict]:
    """Every picture the article puts in front of a reader, however it got there.

    The image fields first, then the ones written into text as `[img:id]`.
    Some templates have no image field at all — Species is one — so the only
    way to give a creature a portrait is to write the tag into Sidebar Top,
    and reading the fields alone found nothing on any of them.

    A picture in both is named once, by its field.
    """
    article = _article(wa_id) if article is None else article
    if not article:
        return []
    out = referenced(wa_id, template, article)
    already = {held["id"] for held in out}
    labels = {f.key: f.label for f in wa_templates.fields(template)}
    for key, value in article.items():
        if not isinstance(value, str) or "[img" not in value.lower():
            continue
        for found in IN_TEXT.findall(value):
            if int(found) in already:
                continue
            already.add(int(found))
            out.append({"key": key, "label": labels.get(key, key),
                        "id": int(found), "title": "", "url": ""})
    return out


def _file(url: str) -> str:
    """The stored file an address points at, whichever host it is served from.

    World Anvil has served the same upload from its own domain and from its
    CDN; the name of the file is what says whether it is the same picture."""
    return (url or "").rsplit("/", 1)[-1]


def _catalogue_urls() -> dict[str, str]:
    """id -> address, from the last reading of the whole library."""
    rows = catalogue_load().get("images") or {}
    return {str(i): row["url"] for i, row in rows.items()
            if isinstance(row, dict) and row.get("url")}


def resolve(image_ids: list[int], fetch=None,
            current: dict[str, str] | None = None) -> dict[str, dict]:
    """id -> {url, width, height, title}, fetching only what is not cached.

    `fetch` is the one credentialed call, passed in so the editor can ask for
    what it already holds without a key configured.

    A picture's file can be replaced on the site under the same id, and this
    cache, keyed on the id alone, went on handing out the old file's address
    for good: the Pictures page showed the new portrait and the article showed
    the old one. So a cached record is checked against whatever knows better —
    `current`, the addresses the live article gives for its own pictures, and
    failing that the last reading of the library — and read again when it
    points at a different file.
    """
    records = _cached()
    fresher = {**_catalogue_urls(), **(current or {})}
    fresher = {i: url for i, url in fresher.items() if url}
    stale = [i for i in image_ids
             if str(i) in records and str(i) in fresher
             and _file(records[str(i)].get("url") or "") != _file(fresher[str(i)])]
    missing = [i for i in image_ids if str(i) not in records] + stale
    changed = False
    for image_id in missing:
        body = None
        if fetch is not None:
            try:
                body = fetch(image_id)
            except Exception:  # noqa: BLE001 - a missing picture is not an error
                body = None
        if body:
            records[str(image_id)] = {
                "url": body.get("url") or "",
                "width": body.get("width"),
                "height": body.get("height"),
                "title": body.get("title") or "",
            }
        elif str(image_id) in fresher:
            # Nothing to ask with, but the address alone is the right picture.
            # Its size went with the old file.
            was = records.get(str(image_id)) or {}
            records[str(image_id)] = {"url": fresher[str(image_id)],
                                      "width": None, "height": None,
                                      "title": was.get("title") or ""}
        else:
            continue
        changed = True
    if changed:
        _remember(records)
    return {str(i): records[str(i)] for i in image_ids if str(i) in records}


# ---------------------------------------------------------------------------
# The world's whole picture library, and what uses each one
# ---------------------------------------------------------------------------

CATALOGUE = HERE / "schemas" / "_image_catalogue.json"
THROTTLE = 0.35


# World Anvil's markup for a picture placed in prose: [img:12345] and the
# longer forms that follow the id with more of its own.
IN_TEXT = re.compile(r"\[img:(\d+)", re.I)


def in_text(article: dict) -> set[str]:
    """Image ids the article's own text puts in front of a reader."""
    found: set[str] = set()
    for value in article.values():
        if isinstance(value, str) and "[img" in value.lower():
            found.update(IN_TEXT.findall(value))
    return found


def holds_image(body: dict) -> set[str]:
    """The pictures a record of any kind points at.

    A map holds its base image in `image`, a manuscript and the world hold a
    `cover`. World Anvil writes id -1 where there is none, and a link object
    carries `entityClass: Image`, so both shapes are recognised rather than
    only the field names this world happens to use today.
    """
    found: set[str] = set()
    for key, value in body.items():
        if not isinstance(value, dict):
            continue
        thing = value.get("id")
        if thing is None or (isinstance(thing, int) and thing <= 0):
            continue
        if value.get("entityClass") == "Image" or key.lower() in ("image", "cover"):
            found.add(str(thing))
    return found


def catalogue_load() -> dict:
    """The cached reading of every image in the world, or an empty one."""
    if not CATALOGUE.is_file():
        return {"read": None, "images": {}, "usage": {}}
    try:
        return json.loads(CATALOGUE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"read": None, "images": {}, "usage": {}}


def catalogue_save(data: dict) -> None:
    CATALOGUE.parent.mkdir(parents=True, exist_ok=True)
    CATALOGUE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")


ROOT_FOLDER = "-1"          # World Anvil's id for "not in a folder"


class Stopped(Exception):
    """The reading was asked to stop, so nothing was written."""


def read_everything(entities, source, progress=None, should_stop=None) -> dict:
    """Read the library and every article's use of it, skipping what has not moved.

    `source` carries the five calls this needs: `images()` and `articles()`
    list what the world holds, each row with the date it last changed;
    `image(id)`, `article(wa_id)` and `folder(id)` read one of a thing.

    Both listings are cheap — a handful of requests for the whole world — and
    both say when each record last changed. Anything whose date matches what
    the last reading recorded is taken from the cache instead of fetched, so a
    second reading costs only what has actually moved. The first one is still
    a few hundred requests.

    Reading every article is not optional. An image record does not say what
    uses it, so the only way to know a picture is unused is to have looked at
    everything that could be using it.

    Asked to stop, it raises rather than saving. A part-read catalogue would
    have most of the articles missing and would call almost every picture
    unused, which is worse than no reading at all.
    """
    import time

    held = catalogue_load()
    known_images = held.get("images") or {}
    known_folders = held.get("folders") or {}
    # An older cache kept the articles as a list of names and the usage in a
    # map of its own. Nothing can be skipped against that, so it is read again
    # from scratch rather than half-trusted.
    known_articles = held.get("articles")
    if not isinstance(known_articles, dict):
        known_articles = {}

    def halt() -> None:
        if should_stop is not None and should_stop():
            raise Stopped()

    failed: list[str] = []
    fetched = {"images": 0, "articles": 0}

    # --- the pictures ------------------------------------------------------
    rows = source["images"]()
    by_wa_id = {e.wa_id: e.slug for e in entities if e.wa_id}
    images: dict[str, dict] = {}
    for i, row in enumerate(rows, 1):
        halt()
        image_id = str(row["id"])
        stamp = row.get("updateDate")
        stamp = stamp.get("date") if isinstance(stamp, dict) else stamp
        was = known_images.get(image_id)
        record = {
            "title": row.get("title") or "",
            "url": row.get("url") or "",
            "state": row.get("state") or "",
            "folder": str(row.get("folderId") or ROOT_FOLDER),
            "updated": stamp,
        }
        # "created" joined the record after the first catalogues were written,
        # so a row without it is read again once however fresh its date looks.
        if was and was.get("updated") == stamp and "size" in was and "created" in was:
            record.update(size=was.get("size"), filename=was.get("filename"),
                          pageUrl=was.get("pageUrl"), created=was.get("created"))
        else:
            try:
                full = source["image"](row["id"])
                made = full.get("creationDate")
                record.update(size=full.get("size"),
                              filename=full.get("filename") or "",
                              pageUrl=full.get("pageUrl") or "",
                              created=made.get("date")
                              if isinstance(made, dict) else made)
                fetched["images"] += 1
            except Exception as exc:                       # noqa: BLE001
                failed.append(f"image {image_id}: {type(exc).__name__}")
            time.sleep(THROTTLE)
        images[image_id] = record
        if progress:
            progress("images", i, len(rows))

    # --- the folders they sit in -------------------------------------------
    folders: dict[str, str] = {}
    wanted = sorted({r["folder"] for r in images.values()} - {ROOT_FOLDER})
    for i, folder_id in enumerate(wanted, 1):
        halt()
        if progress:
            progress("folders", i, len(wanted))
        if folder_id in known_folders:
            folders[folder_id] = known_folders[folder_id]
            continue
        try:
            folders[folder_id] = source["folder"](folder_id).get("title") or folder_id
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"folder {folder_id}: {type(exc).__name__}")
        time.sleep(THROTTLE)

    # --- and what is holding them ------------------------------------------
    listed = {}
    for row in source["articles"]():
        stamp = row.get("updateDate")
        listed[row["id"]] = stamp.get("date") if isinstance(stamp, dict) else stamp

    articles: dict[str, dict] = {}
    tracked = [e for e in entities if e.wa_id]
    for i, entity in enumerate(tracked, 1):
        halt()
        stamp = listed.get(entity.wa_id)
        was = known_articles.get(entity.slug)
        if was and stamp is not None and was.get("updated") == stamp:
            articles[entity.slug] = {**was, "title": entity.title}
            if progress:
                progress("articles", i, len(tracked))
            continue
        try:
            article = source["article"](entity.wa_id)
            fetched["articles"] += 1
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"{entity.slug}: {type(exc).__name__}")
            if was:
                articles[entity.slug] = was
            if progress:
                progress("articles", i, len(tracked))
            continue
        holds = [{"id": str(h["id"]), "label": h["label"]}
                 for h in referenced(entity.wa_id, entity.template, article)]
        seen = {h["id"] for h in holds}
        holds += [{"id": found, "label": "in the text"}
                  for found in sorted(in_text(article)) if found not in seen]
        articles[entity.slug] = {"title": entity.title, "wa_id": entity.wa_id,
                                 "updated": stamp, "holds": holds}
        if progress:
            progress("articles", i, len(tracked))
        time.sleep(THROTTLE)

    # An article is not the only thing that can hold a picture. A map has a
    # base image, a manuscript has a cover, and the world has one — and none of
    # those is an article, so a scan that asked only articles called three of
    # this world's pictures unused while two maps were drawn on them.
    elsewhere: dict[str, list[dict]] = {}
    for kind, plural, label in (("map", "maps", "base image"),
                                ("manuscript", "manuscripts", "cover")):
        if plural not in source:
            continue
        try:
            rows = source[plural]()
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"{plural}: {type(exc).__name__}")
            continue
        for row in rows:
            halt()
            try:
                body = source[kind](row["id"])
            except Exception as exc:                       # noqa: BLE001
                failed.append(f"{kind} {row.get('title')}: {type(exc).__name__}")
                continue
            for image_id in holds_image(body):
                elsewhere.setdefault(image_id, []).append(
                    {"slug": None, "title": row.get("title") or kind, "label": label})
            time.sleep(THROTTLE)

    if "world" in source:
        try:
            world = source["world"]()
            # Read first, so the articles below are not credited with it. The
            # world is read after them, so this is for the next reading; the
            # listing is rebuilt from `holds` without the default either way.
            remember_world(world)
            for image_id in holds_image(world):
                elsewhere.setdefault(image_id, []).append(
                    {"slug": None, "title": "the world", "label": "cover"})
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"world: {type(exc).__name__}")

    data = {"read": time.strftime("%Y-%m-%d %H:%M:%S"), "images": images,
            "folders": folders, "articles": articles, "elsewhere": elsewhere,
            "failed": failed, "fetched": fetched}
    catalogue_save(data)
    return data


def survey(data: dict | None = None) -> dict:
    """What the library holds, and which parts of it nothing is using.

    Three questions worth asking of 112 pictures: which are attached to
    nothing, which hold no file at all, and which articles have no picture.
    An empty record is one World Anvil kept after an upload that did not
    finish — size zero and a filename with nothing after the dot.
    """
    data = data or catalogue_load()
    images = data.get("images") or {}
    held = data.get("articles") or {}
    if not isinstance(held, dict):      # the older shape; nothing to read from it
        held = {}

    # Usage is worked out from what each article holds rather than stored
    # twice. That is what lets a reading skip an article that has not changed:
    # its row still says which pictures it holds.
    usage: dict[str, list[dict]] = {}
    for slug, row in held.items():
        for one in row.get("holds") or []:
            usage.setdefault(str(one["id"]), []).append(
                {"slug": slug, "title": row.get("title") or slug,
                 "label": one.get("label") or ""})
    # And what holds a picture without being an article: maps, manuscripts,
    # the world itself. None of these opens in this editor, so they carry no
    # slug and are named rather than linked.
    for image_id, rows in (data.get("elsewhere") or {}).items():
        usage.setdefault(str(image_id), []).extend(rows)
    articles = [{"slug": slug, "title": row.get("title") or slug}
                for slug, row in held.items()]

    rows = []
    for image_id, record in images.items():
        used = usage.get(image_id) or []
        size = record.get("size")
        rows.append({
            "id": image_id,
            "folder": record.get("folder") or ROOT_FOLDER,
            "created": record.get("created"),
            "updated": record.get("updated"),
            "title": record.get("title") or "",
            "url": record.get("url") or "",
            "pageUrl": record.get("pageUrl") or "",
            "state": record.get("state") or "",
            "size": size,
            "empty": size == 0,
            "usedBy": used,
        })
    rows.sort(key=lambda r: (bool(r["usedBy"]), r["title"].lower()))

    with_image = {u["slug"] for uses in usage.values() for u in uses}
    bare = [a for a in articles if a["slug"] not in with_image]
    bare.sort(key=lambda a: a["title"].lower())

    held = sum(r["size"] or 0 for r in rows)
    # Named, counted, and the loose ones at the top under a name of their own.
    named = data.get("folders") or {}
    filed: dict[str, int] = {}
    for row in rows:
        filed[row["folder"]] = filed.get(row["folder"], 0) + 1
    folders = [{"id": ROOT_FOLDER, "title": "Not in a folder",
                "count": filed.get(ROOT_FOLDER, 0)}] if filed.get(ROOT_FOLDER) else []
    folders += sorted(
        ({"id": fid, "title": named.get(fid, fid), "count": n}
         for fid, n in filed.items() if fid != ROOT_FOLDER),
        key=lambda f: f["title"].lower())

    return {
        "read": data.get("read"),
        "failed": data.get("failed") or [],
        "fetched": data.get("fetched") or {},
        "folders": folders,
        "counts": {
            "images": len(rows),
            "unused": sum(1 for r in rows if not r["usedBy"] and not r["empty"]),
            "empty": sum(1 for r in rows if r["empty"]),
            "articlesWithout": len(bare),
            "bytes": held,
        },
        "images": rows,
        "articlesWithout": bare,
    }
