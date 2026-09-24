"""Import the chronology into World Anvil as historical entries.

**Superseded, and it does not run.** This was the one-off import that first
put the chronology on the site. Everything it did is now the editor's
chronology page and `api/chronology.py`, which parse
`meridia/_world/World_Chronology.md` — the file that is authoritative
for dates — rather than the `state/chronology.json` this reads, which nothing
regenerated and which drifted to 104 entries against the markdown's 106.

It raises on the first call. `load_entries` looks the overlay up by position,
and the overlay has been keyed by date since inserting two entries put every
later one out by one. Fixing that would mean pointing it at the markdown, at
which point it is `api/chronology.py` written twice.

Kept as the record of what the original import sent. Read it; do not run it.

Dry run by default. Resumable: every created entry is recorded in
state/chronology-state.json by its source index, so a re-run after a failure
picks up where it stopped instead of duplicating what already landed.

Usage:
    python wa_chronology.py                 show the plan
    python wa_chronology.py --write         create the entries
    python wa_chronology.py --write --limit 1
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

import requests

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
from wa.env import credentials  # noqa: E402

SOURCE = HERE / "state" / "chronology.json"
OVERLAY = HERE / "state" / "chronology-overlay.json"
STATE = HERE / "state" / "chronology-state.json"

BASE = "https://www.worldanvil.com/api/external/boromir"
THROTTLE = 0.6

WORLD = "502ff6e8-1055-4223-bf20-6cff5e2d49db"
TIMELINE = "3a19d4c2-d5ba-48ed-b60d-6e0a07414949"   # History (Timeline View)

# The calendar's months, in the order GET /calendar?id=100517 returns them.
# Counted from one: the author confirmed a month set to 2 reads back as 2 and
# the editor treats that as the second month, and day is necessarily one-based.
MONTHS = ["Primo", "Secundo", "Tertio", "Quarto", "Quinto",
          "Sexto", "Septimo", "Octavo", "Nono", "Decimo"]
MONTH_NUMBER = {name: i + 1 for i, name in enumerate(MONTHS)}

# Zero-indexed from the top of the editor's list:
#   0 Milestone/Era Changing   1 Major/Global      2 Important/National
#   3 Minor/Regional           4 Trivial/Personal  5 Not significant
SIGNIFICANCE_DEFAULT = 2

APP_KEY, AUTH_TOKEN = credentials()
HEADERS = {
    "x-application-key": APP_KEY,
    "x-auth-token": AUTH_TOKEN,
    "Accept": "application/json",
    "User-Agent": "HomeForge (local, 0.1)",
}
WRITE_HEADERS = {**HEADERS, "Content-type": "application/json"}


def load_entries() -> list[dict]:
    """The source entries with the overlay applied.

    The overlay holds titles rewritten from machine-cut ones and a significance
    per entry, kept beside the source so both stay reviewable rather than being
    baked into the data.
    """
    entries = json.loads(SOURCE.read_text(encoding="utf-8"))
    if OVERLAY.is_file():
        overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
        for index, title in overlay.get("titles", {}).items():
            entries[int(index)]["title"] = title
        for index, level in overlay.get("significance", {}).items():
            entries[int(index)]["significance"] = level
    return entries


def load_state() -> dict[str, str]:
    if not STATE.is_file():
        return {}
    return json.loads(STATE.read_text(encoding="utf-8"))


def save_state(state: dict[str, str]) -> None:
    STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def truncated_titles(entries: list[dict]) -> list[int]:
    """Indices whose title stops partway through the first sentence.

    Machine-cut titles would go to the site exactly as they are, so the import
    refuses to run until they are settled.

    A title in the overlay has been looked at by a person, whether it was
    rewritten or deliberately kept, so it is not flagged again. Without this the
    check fires on every rewrite that opens with the same words as the sentence
    it summarises, which is most of them.
    """
    settled: set[int] = set()
    if OVERLAY.is_file():
        overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
        settled = {int(i) for i in overlay.get("titles", {})}
        settled |= {int(i) for i in overlay.get("_reviewed_unchanged", {})}
    bad = []
    for i, entry in enumerate(entries):
        if i in settled:
            continue
        title, short = entry["title"], entry.get("short", "")
        if short.startswith(title) and len(short) > len(title):
            if not short[len(title):].startswith("."):
                bad.append(i)
    return bad


def payload_for(entry: dict, state: str) -> dict:
    month = MONTH_NUMBER.get(entry.get("month") or "")
    body: dict = {
        "title": entry["title"],
        "content": W.md_to_bb(entry["full"]),
        "type": "historical",
        "significance": entry.get("significance", SIGNIFICANCE_DEFAULT),
        "year": entry["year"],
        "world": {"id": WORLD},
        "timelines": [{"id": TIMELINE}],
        "state": state,
    }
    if month:
        body["month"] = month
    if entry.get("day_start"):
        body["day"] = entry["day_start"]
    if entry.get("day_end"):
        body["endingYear"] = entry["year"]
        if month:
            body["endingMonth"] = month
        body["endingDay"] = entry["day_end"]
        body["displayRange"] = True
    return body


def create(body: dict) -> str:
    r = requests.put(f"{BASE}/history", json=body, headers=WRITE_HEADERS, timeout=30)
    if r.status_code == 422:
        raise RuntimeError(f"422 rejected the payload: {r.text[:300]}")
    r.raise_for_status()
    result = r.json()
    if result.get("success") is False:
        raise RuntimeError(f"PUT returned success=false: {result}")
    entry_id = result.get("id")
    if not entry_id:
        raise RuntimeError(f"created but no id came back: {json.dumps(result)[:200]}")
    return entry_id


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--state", default="public", choices=["private", "public"])
    parser.add_argument("--review", action="store_true",
                        help="print titles and significance for checking")
    parser.add_argument("--force-titles", action="store_true",
                        help="import even though some titles stop mid-sentence")
    args = parser.parse_args()

    entries = load_entries()
    done = load_state()
    pending = [(i, e) for i, e in enumerate(entries) if str(i) not in done]

    if args.review:
        import collections
        levels = {0: "Milestone/Era Changing", 1: "Major/Global",
                  2: "Important/National", 3: "Minor/Regional",
                  4: "Trivial/Personal", 5: "Not significant"}
        by = collections.defaultdict(list)
        for i, e in enumerate(entries):
            by[e.get("significance", SIGNIFICANCE_DEFAULT)].append((i, e))
        for level in sorted(by):
            print("\n%d  %s  (%d)" % (level, levels[level], len(by[level])))
            for i, e in by[level]:
                print("   %3d  CE %-5s %s" % (i, e["year"], e["title"][:66]))
        return 0

    bad = truncated_titles(entries)
    if bad and not args.force_titles:
        print("%d of %d titles stop partway through the first sentence." % (len(bad), len(entries)))
        print("They would reach the site exactly as written. Settle them first,")
        print("or pass --force-titles to import them as they are.\n")
        for i in bad[:5]:
            print("  CE %-5s %r" % (entries[i]["year"], entries[i]["title"]))
        print("  ... and %d more" % (len(bad) - 5) if len(bad) > 5 else "")
        return 1

    if args.limit:
        pending = pending[:args.limit]

    print("%d entry(ies) already created, %d pending" % (len(done), len(entries) - len(done)))
    if not pending:
        print("nothing to do.")
        return 0

    print("\nfirst pending entry as it would be sent:")
    sample = payload_for(pending[0][1], args.state)
    for key in sorted(sample):
        value = sample[key]
        shown = json.dumps(value) if not isinstance(value, str) else value.replace("\n", " ")
        print("  %-14s %s" % (key, shown[:96]))

    if not args.write:
        print("\nDry run. Pass --write to create %d entry(ies)." % len(pending))
        return 0

    created = 0
    for index, entry in pending:
        try:
            entry_id = create(payload_for(entry, args.state))
        except (requests.HTTPError, RuntimeError) as exc:
            print("\nSTOPPED at index %d (%r): %s" % (index, entry["title"][:40], exc))
            print("%d created this run. Re-run to resume." % created)
            save_state(done)
            return 1
        done[str(index)] = entry_id
        created += 1
        save_state(done)
        print("  [%3d] CE %-5s %s" % (index, entry["year"], entry["title"][:58]))
        time.sleep(THROTTLE)

    print("\ncreated %d entry(ies); %d of %d now on the site"
          % (created, len(done), len(entries)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
