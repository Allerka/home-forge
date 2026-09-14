"""What is tracked, what has changed, and what the site last looked like.

One row per entity, in manifest.json beside this module:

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
import hashlib
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
MANIFEST = HERE / "manifest.json"
CACHE = HERE / "schemas" / "articles"
sys.path.insert(0, str(REPO / "tools"))

import wa_push as P  # noqa: E402  reuses local_fields and resolve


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
    text = canon.read_text(encoding="utf-8")
    wa_id = next((l.split(":", 1)[1].strip() for l in text.split("\n")
                  if l.startswith("wa_id:")), None)
    template = next((l.split(":", 1)[1].strip() for l in text.split("\n")
                     if l.startswith("wa_template:")), "organization")
    if not wa_id:
        import wa_bootstrap as B
        wa_id = next((k for k, v in B.ADOPTED.items()
                      if v.endswith("/" + canon.parent.name)), None)
    if not wa_id:
        return None
    return {
        "path": canon.relative_to(REPO).as_posix(),
        "wa_id": wa_id,
        "template": template,
        "hash": content_hash(P.local_fields(canon)),
    }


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
