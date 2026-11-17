"""Every difference between the corpus and World Anvil, settled one at a time.

The publish page's check reads every article the push's way round, and its
reading of what moved on the site reads it the pull's way round. Each answers
half the question, and neither covers the title, who can see the article, or
a field the file has no heading for while the site still holds text. That last
one is how Connor kept two sections the file had dropped: a file without the
heading says nothing about the field, so a push left the site's text alone.

`scan` reads each article once and lists every difference with both versions.
The author picks a side for each, and `settle` applies the picks: the site's
versions are written into the file, the file's are pushed, and the article is
committed. Nothing is decided on the author's behalf, so an article is settled
only once every difference in it has a side, and one that changed on either
side after the scan is refused rather than guessed at.
"""

from __future__ import annotations

import datetime
import json
import time

from api import entities, publish
from api.jobs import Watch
from api.publish import PublishError
from wa import properties as wa_properties
from wa import templates as wa_templates

import wa_bbcode as W  # noqa: E402 - on the path once publish is imported

SIDES = ("file", "site")
# Neither: the difference stays as it is. Only offered where the file has no
# heading or row for the field, since a push then leaves the field alone; any
# other difference left in place would be sent by the push anyway.
LEAVE = "leave"


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _flat(text: str | None) -> str:
    return " ".join((text or "").split())


def _state_words(state: str, draft: bool) -> str:
    return (state or "not recorded") + (", Draft" if draft else "")


def recorded_elsewhere(template: str, key: str, site_ids: set[str], own_id: str,
                       known: dict) -> bool:
    """Whether a link the site holds here is the other end's business.

    Either this is the end the relationship shows on, every article it names
    is in the corpus, and so each will offer it on the end that sets it; or
    every article it names already holds this one in the paired field of its
    own file. `known` is wa_id -> listing row.
    """
    from wa import pairs as wa_pairs
    from wa import sidebar as wa_sidebar

    others = wa_pairs.paired(template, key)
    if not others or not site_ids:
        return False
    if any(i not in known for i in site_ids):
        return False
    if wa_pairs.shows_on(template, key):
        return True
    for other_id in site_ids:
        other = known[other_id]
        keys = {k for t, k in others if t == other.template.lower()}
        if not keys:
            return False
        plan = wa_sidebar.sidebar_plan(entities.find(other.slug), other.template)
        held = set()
        for row in plan["links"]:
            if row["key"] in keys:
                held |= {t["id"] for t in (row.get("targets")
                                           or ([row["target"]] if row.get("target") else []))}
        if own_id not in held:
            return False
    return True


def compare(slug: str, live: dict, title_listed: str | None = None,
            listed: dict[str, str] | None = None, known: dict | None = None) -> dict:
    """Every way the file and this reading of the article differ.

    -> {items, notes, conflict, elsewhere}. Each item carries both versions and
    the sides that can be taken, each with the reason when it cannot. `listed`
    is handed to the push's check so it answers from this same reading;
    `known` is the corpus by wa_id, passed by a scan so it is read once.
    """
    push = publish._push_module()
    path = entities.find(slug)
    entity = entities.summarise(path)
    wa_id = entity.wa_id
    template = entity.template
    plan = publish.status(slug, listed or {wa_id: (live.get("updateDate") or {}).get("date")})
    mine = push.local_fields(path)
    front = entities._frontmatter(path.read_text(encoding="utf-8"))

    items: list[dict] = []
    notes: list[str] = []

    def add(item: dict, file_ok: str | None = None, site_ok: str | None = None) -> None:
        """`file_ok` and `site_ok` are the reason a side cannot be taken."""
        item["sides"] = {"file": file_ok or "", "site": site_ok or ""}
        items.append(item)

    # The title, against the world's list when that was just read.
    site_title = _flat(title_listed if title_listed is not None else live.get("title"))
    if site_title and site_title != entity.title:
        add({"id": "title", "kind": "title", "label": "Title",
             "file": entity.title, "site": site_title})

    # Who can see it. A file that never recorded it has no side to send.
    site_state = (live.get("state") or "").strip()
    site_draft = bool(live.get("isDraft"))
    file_state = (front.get("wa_state") or "").strip()
    file_draft = (front.get("wa_draft") or "").strip().lower() == "true"
    if site_state and (file_state, file_draft) != (site_state, site_draft):
        add({"id": "state", "kind": "state", "label": "Public or private",
             "file": _state_words(file_state, file_draft),
             "site": _state_words(site_state, site_draft)},
            file_ok="" if file_state in publish.STATES else
            "the file does not say whether it is public or private")

    # Text: body, footer, header and the sidebar's short values.
    panel = plan["sidebarPanel"]
    composed_copies = set((panel or {}).get("clear") or [])
    body = {key: label for label, key in wa_templates.publishable(template).items()}
    short = {key: label for label, key in {
        **wa_templates.publishable_header(template),
        **wa_templates.publishable_sidebar(template),
    }.items()}
    for key, label in list(body.items()) + list(short.items()):
        if panel and key == panel["key"] or key in composed_copies:
            continue
        here = mine.get(key)
        held = live.get(key)
        # A switch comes back a boolean and reads as its row would.
        there = (held if isinstance(held, str)
                 else wa_templates.as_text(held) if isinstance(held, bool) else "")
        if push.normalise(here or "") == push.normalise(there):
            continue
        section = key in body
        shown = (lambda v: W.bb_to_md(v).strip()) if section else _flat
        add({"id": f"field:{key}", "kind": "section" if section else "row",
             "key": key, "label": label,
             # None: the file has no heading or row for it at all.
             "file": None if here is None else shown(here),
             "site": shown(there)})

    # The composed panel is built from Vital Statistics, so only the file's
    # side exists. One written by hand on the site is never composed over.
    if panel and (panel.get("differs") or composed_copies):
        if panel.get("safe"):
            add({"id": "panel", "kind": "panel", "label": "Sidebar rows with no field of their own",
                 "file": panel["text"], "site": W.bb_to_md(panel.get("live") or "").strip()},
                site_ok="the site's copy is composed from the file's rows, so it has no version of its own")
        else:
            notes.append("The sidebar block the app composes was written by hand on "
                         "World Anvil; a push leaves it alone.")

    # Link fields, compared by the articles they name.
    elsewhere: list[str] = []
    if known is None:
        known = {e.wa_id: e for e in entities.listing() if e.wa_id}
    rows = {row["key"]: row for row in plan["sidebarLinks"]}
    pulled = {item["key"]: item for item in publish._pull_links(path, template, live)}
    labels = {field.key: label for label, field in wa_templates.sidebar_links(template).items()}
    for key in sorted(set(k for k, r in rows.items() if r.get("differs")) | set(pulled),
                      key=lambda k: labels.get(k, k)):
        row, back = rows.get(key), pulled.get(key)
        # One end of a pair the file has no row for, whose relationship is
        # held at the other end or will be offered there (`wa/pairs.py`).
        if row is None and recorded_elsewhere(template, key, publish._link_ids(live.get(key)),
                                              wa_id, known):
            elsewhere.append(labels.get(key) or key)
            continue
        live_titles = (back or {}).get("value") or (row or {}).get("live") or ""
        file_ok = ""
        if row and not (row.get("target") or row.get("targets") or row.get("clear")):
            file_ok = row.get("problem") or "the row names no article World Anvil has"
        add({"id": f"link:{key}", "kind": "link", "key": key,
             "label": labels.get(key) or (row or back or {}).get("label") or key,
             "file": row["value"] if row else None, "site": live_titles},
            file_ok=file_ok, site_ok=(back or {}).get("problem") or "")

    # The article's own properties.
    for prop in wa_properties.PROPERTIES:
        here = (front.get(prop.front) or "").strip()
        here = here[:prop.limit] if prop.limit else here
        there = publish._live_property(prop, live)
        if here == there:
            continue
        file_ok = site_ok = ""
        if prop.kind == "category":
            if not here:
                file_ok = "World Anvil cannot file an article under no category"
            else:
                try:
                    publish.resolve_category(here)
                except PublishError as exc:
                    file_ok = str(exc)
            if not there and live.get(prop.key):
                site_ok = ("the site files it in a category the app has not read; "
                           "read the categories again on the Categories page")
        add({"id": f"meta:{prop.front}", "kind": "meta", "key": prop.front,
             "label": prop.label.capitalize(), "file": here or None, "site": there},
            file_ok=file_ok, site_ok=site_ok)

    if plan["sidebarUnknown"]:
        notes.append("Vital Statistics rows naming no field: " + ", ".join(plan["sidebarUnknown"]))
    for warning in plan.get("sidebarWarnings") or []:
        notes.append(f"{warning['label']}: {warning['value']!r} is a value nothing else uses")

    # The composed panel has one side by design, and the page shows it chosen.
    # Nothing else is chosen for the author: a side left as the only one
    # because the other has a problem can be the one that empties the site.
    # Norland's Notable Members offered only the file's side, which is no row
    # at all, because two articles are titled Haverly, and taking it would have
    # cleared forty names.
    for item in items:
        item["only"] = "file" if item["kind"] == "panel" else None
        item["leavable"] = item["file"] is None and item["kind"] in ("section", "row", "link")
    return {"items": items, "notes": notes, "conflict": plan["conflict"],
            # Links left to the other end of their pair, named so the page can
            # say why they are not listed.
            "elsewhere": elsewhere}


def scan(watch: Watch | None = None) -> dict:
    """Read every article on World Anvil against its file. Writes nothing but
    the copies the check keeps, the world's title list, and the categories
    followed from the site (the same first step a full check takes)."""
    from wa import titles as wa_titles

    module = publish._push_module()
    if watch:
        watch(0, 0, "the list of the world's articles", None)
    try:
        stubs = publish._world_article_stubs()
    except Exception as exc:  # noqa: BLE001 - turned into words
        raise publish._failure(exc, "listing the world's articles") from exc
    by_id = {s["id"]: s for s in stubs if s.get("id")}
    wa_titles.save({i: s.get("title") or "" for i, s in by_id.items()})
    # Links are resolved against these titles, and the lookup is held in memory.
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget()

    if watch:
        watch(0, 0, "the categories", None)
    try:
        followed = publish.sync_categories()
        categories = {"renamed": followed["renamed"], "refiled": len(followed["rewritten"]),
                      "error": ""}
    except PublishError as exc:
        categories = {"renamed": [], "refiled": 0, "error": str(exc)}

    every = entities.listing()
    tracked = [e for e in every if e.wa_id and e.wa_id in by_id]
    known = {e.wa_id: e for e in every if e.wa_id}
    gone = [{"slug": e.slug, "title": e.title} for e in every
            if e.wa_id and e.wa_id not in by_id]
    claimed = set(publish._claimed())
    untracked = [{"id": i, "title": s.get("title") or ""} for i, s in by_id.items()
                 if i not in claimed]
    uncreated = [{"slug": e.slug, "title": e.title} for e in every if not e.wa_id]
    listed = {i: (s.get("updateDate") or {}).get("date") for i, s in by_id.items()}

    rows, unreadable, agreeing, paired = [], [], [0], [0]
    taken = _now()
    held_back = entities.uncommitted()

    def answer() -> dict:
        return {"takenAt": taken, "tracked": len(tracked),
                "considered": len(rows) + len(unreadable) + agreeing[0],
                "agreeing": agreeing[0],
                # Links left to the other end of their pair, across the corpus.
                "paired": paired[0],
                "articles": sorted(rows, key=lambda r: r["title"].casefold()),
                "unreadable": list(unreadable), "gone": gone,
                "untracked": untracked, "uncreated": uncreated,
                "categories": categories}

    tries = publish._Tries(tracked)
    for at, entity, again in tries:
        if watch and watch(at, tries.total, entity.title, answer()):
            break
        if again:
            publish._forget(unreadable, entity.slug)
        try:
            live, fetched = publish._read_for_check(module, entity.wa_id,
                                                    listed.get(entity.wa_id))
            found = compare(entity.slug, live, by_id[entity.wa_id].get("title"), listed,
                            known)
        except PublishError as exc:
            unreadable.append({"slug": entity.slug, "title": entity.title, "reason": str(exc)})
            tries.failed(entity, exc)
            if tries.hopeless:
                break
            continue
        except Exception as exc:  # noqa: BLE001 - one article's failure is said, not fatal
            unreadable.append({"slug": entity.slug, "title": entity.title,
                               "reason": f"{type(exc).__name__}: {exc}"})
            continue
        tries.answered()
        paired[0] += len(found["elsewhere"])
        if not found["items"] and not found["notes"]:
            agreeing[0] += 1
        else:
            rows.append({"slug": entity.slug, "title": entity.title,
                         "template": entity.template, "wa_id": entity.wa_id,
                         "url": live.get("url"),
                         "updateDate": (live.get("updateDate") or {}).get("date"),
                         "uncommitted": entity.slug in held_back,
                         **found})
        if fetched:
            time.sleep(module.THROTTLE)

    found = answer()
    if watch:
        watch(found["considered"], tries.total, "", found)
    return found


def _settle_one(slug: str, seen: str, choices: dict[str, str]) -> dict:
    """Apply one article's picks. -> {fromFile, fromSite, failed, remaining, commit}"""
    from wa import titles as wa_titles

    module = publish._push_module()
    path = entities.find(slug)
    entity = entities.summarise(path)
    wa_id = entity.wa_id
    if not wa_id:
        raise PublishError("this article is not on World Anvil")
    if any(side not in (*SIDES, LEAVE) for side in choices.values()):
        raise PublishError("each difference takes the file's version or the site's, "
                           "or is left as it is")

    try:
        live = module.fetch(wa_id)
    except Exception as exc:  # noqa: BLE001
        raise publish._failure(exc, "reading the article") from exc
    date = (live.get("updateDate") or {}).get("date")
    if date != seen:
        raise PublishError("it changed on World Anvil after the scan; scan again to see how")

    # Compared against this reading, so the check answers from it.
    publish.CHECKED.mkdir(parents=True, exist_ok=True)
    (publish.CHECKED / f"{wa_id}.json").write_text(
        json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")
    titles_now = wa_titles.load()
    titles_now[wa_id] = live.get("title") or titles_now.get(wa_id) or ""
    wa_titles.save(titles_now, wa_titles.read_at() or None)
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget()
    found = compare(slug, live, live.get("title"))
    items = {item["id"]: item for item in found["items"]}
    # A difference gone since the scan needs nothing. One settled a moment
    # ago at the other end of a pair goes this way: the row that article
    # now has is the relationship this one was asked about.
    if not set(items) <= set(choices):
        raise PublishError("it has differences the scan did not find, so the "
                           "file or the site changed since; scan again")
    choices = {i: s for i, s in choices.items() if i in items}
    for ident, side in choices.items():
        if side == LEAVE:
            if not items[ident]["leavable"]:
                raise PublishError(f"{items[ident]['label']}: a push would send the "
                                   "file's version, so it cannot be left as it is")
        elif items[ident]["sides"][side]:
            raise PublishError(f"{items[ident]['label']}: {items[ident]['sides'][side]}")
    left = {i for i, s in choices.items() if s == LEAVE}

    from_file = [items[i]["label"] for i, s in choices.items() if s == "file"]
    from_site = [items[i]["label"] for i, s in choices.items() if s == "site"]
    kept = []
    if from_site:
        kept.append(publish._keep_the_file(slug))
    if from_file:
        publish.OVERWRITTEN.mkdir(parents=True, exist_ok=True)
        copy = publish.OVERWRITTEN / f"{wa_id}-{time.strftime('%Y%m%d-%H%M%S')}.json"
        copy.write_text(json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")
        kept.append(copy.relative_to(publish.REPO).as_posix())
    # Every difference in this reading has been decided, so it is the reading
    # a push compares against: the site's side of each is either coming into
    # the file or being written over by choice.
    (module.CACHE / f"{wa_id}.json").write_text(
        json.dumps(live, indent=2, ensure_ascii=False), encoding="utf-8")

    sections: dict[str, str] = {}
    empty_headings: list[str] = []
    sidebar = [dict(r) for r in entities.detail(slug)["sidebar"]]
    front: dict[str, str] = {}
    state_wanted = None

    def put_row(label: str, value: str | None) -> None:
        """Set a Vital Statistics row; None takes it out."""
        at = next((i for i, r in enumerate(sidebar)
                   if publish._loose(r["label"]) == publish._loose(label)), None)
        if value is None:
            if at is not None:
                sidebar.pop(at)
        elif at is None:
            sidebar.append({"label": label, "value": value})
        else:
            sidebar[at]["value"] = value

    for ident, side in choices.items():
        item = items[ident]
        kind = item["kind"]
        if side == LEAVE:
            continue
        if kind == "title":
            publish.use_title(slug, side)
        elif kind == "state":
            if side == "site":
                state_text = path.read_text(encoding="utf-8")
                site_state, _, draft = item["site"].partition(", ")
                entities.save_text(path, publish._with_state(state_text, site_state, bool(draft)))
                entities._wrote(path)
            else:
                state_wanted = entities._frontmatter(path.read_text(encoding="utf-8"))
        elif kind == "section":
            if side == "site":
                sections[item["label"]] = item["site"]
            elif item["file"] is None:
                empty_headings.append(item["label"])
        elif kind in ("row", "link"):
            if side == "site":
                put_row(item["label"], item["site"] or None)
            elif item["file"] is None:
                put_row(item["label"], "")
        elif kind == "meta":
            if side == "site":
                front[item["key"]] = item["site"]
        # The panel has only the file's side, which the push sends.

    if empty_headings:
        entities.add_empty_sections(slug, empty_headings)
    if sections:
        entities.rewrite(slug, sections)
    if sidebar != entities.detail(slug)["sidebar"]:
        # A row taken out here matches a site that is empty there; nothing to clear.
        entities.rewrite_sidebar(slug, sidebar, keep_cleared=False)
    if front:
        entities.set_frontmatter(slug, front)
    entities.rebuild(path.parent)
    from wa import sidebar as wa_sidebar
    wa_sidebar.forget_corpus()

    result = publish.push(slug, commit=False, homepage=False)
    failed = list(result.get("failed") or [])

    if state_wanted is not None:
        state = (state_wanted.get("wa_state") or "").strip()
        draft = (state_wanted.get("wa_draft") or "").strip().lower() == "true"
        try:
            module.patch(wa_id, {"state": state, "isDraft": draft})
            after = publish._cache(module, wa_id)
        except Exception as exc:  # noqa: BLE001
            raise publish._failure(exc, "setting who can see it") from exc
        if (after.get("state") or "").strip() != state or bool(after.get("isDraft")) != draft:
            failed.append("state")
        publish.record(slug)

    # Read back from the copy the push or the state change just left.
    after = json.loads((module.CACHE / f"{wa_id}.json").read_text(encoding="utf-8"))
    remaining = [item["label"] for item in compare(slug, after, after.get("title"))["items"]
                 if item["id"] not in left]

    done = None
    if not failed and not remaining:
        folder = path.parent.relative_to(publish.REPO).as_posix()
        lines = []
        if from_file:
            lines.append("Kept the file's: " + ", ".join(from_file))
        if from_site:
            lines.append("Took World Anvil's: " + ", ".join(from_site))
        if left:
            lines.append("Left as they are: " + ", ".join(items[i]["label"] for i in sorted(left)))
        done = publish.commit_paths(publish.REPO, [folder, publish.MANIFEST],
                                    f"Sync {entities.summarise(path).title}", "\n".join(lines))
    return {"slug": slug, "title": entity.title, "fromFile": from_file,
            "fromSite": from_site,
            "left": [items[i]["label"] for i in sorted(left)], "failed": failed, "remaining": remaining,
            "kept": kept, "commit": done}


def settle(decisions: list[dict], watch: Watch | None = None) -> dict:
    """Apply the picks, one article at a time, carrying on past a failure.

    Each decision is {slug, updateDate, choices: {item id: "file" | "site"}},
    where updateDate is the site's date the scan saw.
    """
    module = publish._push_module()
    done, failed = [], []

    def answer() -> dict:
        return {"settled": list(done), "failed": list(failed)}

    tries = publish._Tries(decisions, again=False)
    for at, decision, _ in tries:
        slug = decision.get("slug") or ""
        if watch and watch(at, tries.total, slug, answer()):
            break
        try:
            done.append(_settle_one(slug, decision.get("updateDate") or "",
                                    dict(decision.get("choices") or {})))
            tries.answered()
        except PublishError as exc:
            failed.append({"slug": slug, "reason": str(exc)})
            tries.failed(decision, exc)
            if tries.hopeless:
                break
        except (KeyError, ValueError) as exc:
            failed.append({"slug": slug, "reason": str(exc)})
        time.sleep(module.THROTTLE)

    found = answer()
    if done:
        found["homepage"] = publish._homepage_after()
    if watch:
        watch(len(done) + len(failed), tries.total, "", found)
    return found
