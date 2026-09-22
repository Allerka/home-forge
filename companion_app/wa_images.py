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

import wa_templates

HERE = pathlib.Path(__file__).resolve().parent
ARTICLES = HERE / "schemas" / "articles"
IMAGES = HERE / "schemas" / "_images.json"

# World Anvil's stand-in when an article has no cover of its own. It carries a
# negative id and no file, so there is nothing to show.
NO_IMAGE = -1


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
    """
    article = _article(wa_id) if article is None else article
    if not article:
        return []
    labels = {f.key: f.label for f in wa_templates.fields(template)
              if f.input.lower() == "image"}
    labels.setdefault("cover", "Cover")
    out = []
    for key, label in labels.items():
        value = article.get(key)
        if not isinstance(value, dict) or int(value.get("id", NO_IMAGE)) <= 0:
            continue
        out.append({"key": key, "label": label, "id": int(value["id"]),
                    "title": value.get("title") or ""})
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
                        "id": int(found), "title": ""})
    return out


def resolve(image_ids: list[int], fetch=None) -> dict[str, dict]:
    """id -> {url, width, height, title}, fetching only what is not cached.

    `fetch` is the one credentialed call, passed in so the editor can ask for
    what it already holds without a key configured.
    """
    records = _cached()
    missing = [i for i in image_ids if str(i) not in records]
    if missing and fetch is not None:
        for image_id in missing:
            try:
                body = fetch(image_id)
            except Exception:  # noqa: BLE001 - a missing picture is not an error
                continue
            records[str(image_id)] = {
                "url": body.get("url") or "",
                "width": body.get("width"),
                "height": body.get("height"),
                "title": body.get("title") or "",
            }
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


def read_everything(entities, list_images, fetch_image, fetch_article,
                    fetch_folder=None, progress=None) -> dict:
    """Read every image and every article's use of one, and cache the pair.

    Two passes, because neither side answers for the other: an image record
    does not say what uses it, and an article names only the images it holds.
    Roughly 260 requests for this world, which is why it is an explicit act
    with a cache behind it rather than something an open article triggers.

    A record that cannot be read is skipped rather than failing the pass. What
    came back is still worth having, and the reading says what it missed.
    """
    import time

    failed: list[str] = []
    images: dict[str, dict] = {}

    rows = list_images()
    for i, row in enumerate(rows, 1):
        image_id = str(row["id"])
        record = {
            "title": row.get("title") or "",
            "url": row.get("url") or "",
            "state": row.get("state") or "",
            "folder": str(row.get("folderId") or ROOT_FOLDER),
            "updated": (row.get("updateDate") or {}).get("date")
            if isinstance(row.get("updateDate"), dict) else row.get("updateDate"),
        }
        try:
            full = fetch_image(row["id"])
            record["size"] = full.get("size")
            record["filename"] = full.get("filename") or ""
            record["pageUrl"] = full.get("pageUrl") or ""
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"image {image_id}: {type(exc).__name__}")
        images[image_id] = record
        if progress:
            progress("images", i, len(rows))
        time.sleep(THROTTLE)

    # The folders images are filed in. There is no listing of them — the world
    # endpoint answers with nothing — but each one resolves by the id an image
    # carries, and there are only a handful.
    folders: dict[str, str] = {}
    if fetch_folder is not None:
        wanted = sorted({r["folder"] for r in images.values()}) 
        for seen, folder_id in enumerate(wanted, 1):
            if progress:
                progress("folders", seen, len(wanted))
            if folder_id == ROOT_FOLDER:
                continue
            try:
                folders[folder_id] = fetch_folder(folder_id).get("title") or folder_id
            except Exception as exc:                       # noqa: BLE001
                failed.append(f"folder {folder_id}: {type(exc).__name__}")
            time.sleep(THROTTLE)

    usage: dict[str, list[dict]] = {}
    tracked = [e for e in entities if e.wa_id]
    for i, entity in enumerate(tracked, 1):
        try:
            article = fetch_article(entity.wa_id)
        except Exception as exc:                           # noqa: BLE001
            failed.append(f"{entity.slug}: {type(exc).__name__}")
            if progress:
                progress("articles", i, len(tracked))
            continue
        for held in referenced(entity.wa_id, entity.template, article):
            usage.setdefault(str(held["id"]), []).append(
                {"slug": entity.slug, "title": entity.title, "label": held["label"]})
        # A picture put in the prose is used as surely as one in an image
        # field, and counting only the fields called three of these unused.
        for image_id in in_text(article):
            row = {"slug": entity.slug, "title": entity.title, "label": "in the text"}
            if row not in usage.setdefault(image_id, []):
                usage[image_id].append(row)
        if progress:
            progress("articles", i, len(tracked))
        time.sleep(THROTTLE)

    data = {"read": time.strftime("%Y-%m-%d %H:%M:%S"), "images": images,
            "usage": usage, "folders": folders, "failed": failed,
            "articles": [{"slug": e.slug, "title": e.title} for e in tracked]}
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
    usage = data.get("usage") or {}
    articles = data.get("articles") or []

    rows = []
    for image_id, record in images.items():
        used = usage.get(image_id) or []
        size = record.get("size")
        rows.append({
            "id": image_id,
            "folder": record.get("folder") or ROOT_FOLDER,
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
