"""What is tracked, what has changed, and what the site last looked like.

One row per entity, in `state/manifest.json`:

    path        repository-relative path of canon.md
    wa_id       the World Anvil article id
    template    the entity's template
    hash        sha256 of the publishable fields, as they would be sent
    updateDate  the remote updateDate observed at the last successful push

The hash covers what gets pushed rather than the whole file, so editing a
comment or the Vital Statistics block does not mark an entity dirty.

The manifest is committed. Drift detection then works on a fresh clone, and the
history records what the site held each time it was written to.

Usage:
    python wa_manifest.py status            what is dirty
    python wa_manifest.py update [entity]   record the current state
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
MANIFEST = HERE / "state" / "manifest.json"
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

from wa import push as P  # noqa: E402  reuses local_fields and resolve


def load() -> dict[str, dict]:
    if not MANIFEST.is_file():
        return {}
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save(rows: dict[str, dict]) -> None:
    MANIFEST.write_text(
        json.dumps(rows, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def content_hash(fields: dict[str, str]) -> str:
    """Hash of the publishable fields, key order made irrelevant."""
    digest = hashlib.sha256()
    for key in sorted(fields):
        digest.update(key.encode("utf-8"))
        digest.update(b"\0")
        digest.update(P.normalise(fields[key]).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def entities() -> list[tuple[str, pathlib.Path]]:
    found = []
    for canon in sorted(REPO.glob("*/*/*/canon.md")):
        found.append((canon.parent.name, canon))
    return found


def describe(canon: pathlib.Path) -> dict | None:
    """The manifest row for one file: its id, template and content hash.

    Hashing means building everything a push would send, which is the whole
    cost of asking which entities have drifted. Keyed by the file's own
    timestamp and size, so a listing after a save reads the one file that
    changed and takes the rest from memory.
    """
    try:
        stat = canon.stat()
    except OSError:
        return _describe(canon)
    row = _described(str(canon), stat.st_mtime_ns, stat.st_size)
    return dict(row) if row else None


@functools.lru_cache(maxsize=512)
def _described(path: str, _mtime: int, _size: int) -> dict | None:
    return _describe(pathlib.Path(path))


def forget() -> None:
    """Drop the cached rows. Called wherever a canon file has been written."""
    _described.cache_clear()


def _describe(canon: pathlib.Path) -> dict | None:
    text = canon.read_text(encoding="utf-8")
    wa_id = next((l.split(":", 1)[1].strip() for l in text.split("\n")
                  if l.startswith("wa_id:")), None)
    template = next((l.split(":", 1)[1].strip() for l in text.split("\n")
                     if l.startswith("wa_template:")), "organization")
    if not wa_id:
        from wa import bootstrap as B
        wa_id = next((k for k, v in B.ADOPTED.items()
                      if v.endswith("/" + canon.parent.name)), None)
    if not wa_id:
        return None
    return {
        "path": canon.relative_to(REPO).as_posix(),
        "wa_id": wa_id,
        "template": template,
        "hash": content_hash(_publishable(canon, template)),
    }


def _publishable(canon: pathlib.Path, template: str) -> dict[str, str]:
    """Everything a push can send, as text, so the hash moves when any of it does.

    The body and the short sidebar values are the bulk of it. Two more are
    worked out rather than read straight from the file, and leaving them out is
    what let a Vital Statistics row change without the entity reading as changed
    at all: rows that compose into the sidebar panel, and rows naming another
    article, which are sent as ids.
    """
    from wa import properties as wa_properties
    from wa import sidebar as wa_sidebar

    fields = dict(P.local_fields(canon))
    # The article's own properties travel with a push, so a change to one has
    # to move the hash or Publish All will not consider the entity at all. The
    # keys come from the one table that declares them, so a property added
    # there reaches this hash without anyone remembering to come here.
    wanted = tuple(key + ":" for key in wa_properties.front_keys())
    front = {}
    for line in canon.read_text(encoding="utf-8").split("\n"):
        if line.startswith(wanted):
            key, _, value = line.partition(":")
            front[key.strip()] = value.strip()
        elif line.startswith("## "):
            break
    fields.update(front)
    plan = wa_sidebar.sidebar_plan(canon, template)
    if plan["panel"]:
        fields[plan["panel"]["key"]] = plan["panel"]["text"]
    for row in plan["links"]:
        targets = row.get("targets") or ([row["target"]] if row.get("target") else [])
        if targets:
            fields[row["key"]] = ",".join(sorted(t["id"] for t in targets))
        elif row.get("clear"):
            # Emptied here, which a push sends, so the hash has to see it.
            fields[row["key"]] = ""
    return fields


def cached_update_date(wa_id: str) -> str | None:
    path = CACHE / f"{wa_id}.json"
    if not path.is_file():
        return None
    return (json.loads(path.read_text(encoding="utf-8")).get("updateDate") or {}).get("date")


def cmd_status(_args) -> int:
    rows = load()
    untracked, dirty, clean = [], [], 0
    for name, canon in entities():
        current = describe(canon)
        if current is None:
            continue
        known = rows.get(name)
        if known is None:
            untracked.append(name)
        elif known.get("hash") != current["hash"]:
            dirty.append(name)
        else:
            clean += 1

    if dirty:
        print("changed since last recorded (%d):" % len(dirty))
        for name in dirty:
            print("  " + name)
    if untracked:
        print("\nnot yet tracked (%d):" % len(untracked))
        for name in untracked[:20]:
            print("  " + name)
        if len(untracked) > 20:
            print("  ... and %d more" % (len(untracked) - 20))
    print("\n%d unchanged, %d changed, %d untracked" % (clean, len(dirty), len(untracked)))
    return 1 if dirty else 0


def cmd_update(args) -> int:
    rows = load()
    wanted = set(args.entity) if args.entity else None
    written = 0
    for name, canon in entities():
        if wanted and name not in wanted:
            continue
        current = describe(canon)
        if current is None:
            continue
        current["updateDate"] = cached_update_date(current["wa_id"])
        if rows.get(name) != current:
            rows[name] = current
            written += 1
    save(rows)
    print("recorded %d entity(ies); manifest holds %d" % (written, len(rows)))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status").set_defaults(func=cmd_status)
    update = sub.add_parser("update")
    update.add_argument("entity", nargs="*")
    update.set_defaults(func=cmd_update)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
