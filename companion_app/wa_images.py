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
