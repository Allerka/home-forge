"""The working notes on the to-do page, added to and marked done from there."""

from __future__ import annotations

import pathlib
import tempfile

from .report import check


def notes_are_added_and_marked_done() -> None:
    """Entries go into the notes file as `##` sections and leave it when done.

    Run on a scratch copy of the file, so the author's own notes are never
    touched and the commit sweep is never asked to record anything.
    """
    print("\nworking notes")
    from api import records, todo

    original = ("# Open corpus work\n\nTasks against the corpus itself.\n\n---\n\n"
                "## Written by hand\n\nA paragraph about it.\n\n"
                "| a | table |\n")
    with tempfile.TemporaryDirectory() as scratch:
        was = todo.NOTES, records.touch
        touched: list[str] = []
        try:
            todo.NOTES = pathlib.Path(scratch) / "todo.md"
            todo.NOTES.write_text(original, encoding="utf-8", newline="\n")
            records.touch = lambda done, *_paths: touched.append(done)

            listed = todo.add_note("  Check  the Haverly rows ", "Both of them.\nSecond line.")
            text = todo.NOTES.read_text(encoding="utf-8")
            check("an entry is added at the end as its own section",
                  text.endswith("| a | table |\n\n## Check the Haverly rows\n\n"
                                "Both of them.\nSecond line.\n"), repr(text[-90:]))
            check("and is listed with the hand-written ones",
                  [n["heading"] for n in listed] == ["Written by hand", "Check the Haverly rows"])
            check("and is committed under its own description",
                  touched == ["Add Check the Haverly rows to the working notes"], str(touched))

            for bad, why in (("   ", "an entry with no heading"),
                             ("Written by hand", "a heading already there")):
                try:
                    todo.add_note(bad)
                    check(f"refuses {why}", False)
                except ValueError:
                    check(f"refuses {why}", True)

            todo.remove_note("Check the Haverly rows")
            check("marking it done leaves the file as it was",
                  todo.NOTES.read_text(encoding="utf-8") == original,
                  repr(todo.NOTES.read_text(encoding="utf-8")[-60:]))
            todo.remove_note("Written by hand")
            check("and the preamble stays when the last entry goes",
                  todo.NOTES.read_text(encoding="utf-8")
                  == "# Open corpus work\n\nTasks against the corpus itself.\n\n---\n")
            try:
                todo.remove_note("Never written")
                check("an entry that is not there is said", False)
            except KeyError:
                check("an entry that is not there is said", True)
        finally:
            todo.NOTES, records.touch = was


def the_world_todo_list_reads_as_shown() -> None:
    """World Anvil's TODO items, named the way the site's menus name them."""
    print("\nWorld Anvil's TODO list")
    from wa import todos

    items = [
        {"id": "a", "title": "Done one", "isCompleted": 3, "priority": 2},
        {"id": "b", "title": "Dustfall Desert", "isCompleted": 2, "priority": 1,
         "description": " check it ", "article": {"id": "w1", "title": "Dustfall Desert"}},
        {"id": "c", "title": "Odd", "isCompleted": 7, "priority": None,
         "article": {"id": "w9", "title": "Not here"}},
        {"id": "d", "title": "Constitution Class", "isCompleted": 1, "priority": -1},
    ]
    shown = todos.shaped(items, {"w1": "dustfall-desert"})
    by = {t["id"]: t for t in shown}
    check("status and priority are named as the site's menus name them",
          by["b"]["statusName"] == "In Review" and by["b"]["priorityName"] == "High"
          and by["d"]["statusName"] == "In Progress" and by["d"]["priorityName"] == "Low")
    check("a number the tables do not hold is shown as itself",
          by["c"]["statusName"] == "7" and by["c"]["priorityName"] == "")
    check("a linked article in the corpus can be opened, and one not in it cannot",
          by["b"]["article"]["slug"] == "dustfall-desert" and by["c"]["article"]["slug"] is None
          and by["d"]["article"] is None)
    check("unfinished come first, highest priority first, none counting as Normal",
          [t["id"] for t in shown] == ["b", "c", "d", "a"], str([t["id"] for t in shown]))


def a_todo_item_is_written_and_read_back() -> None:
    """Adding and changing an item: what is sent, and what is believed.

    The site is stood in for. World Anvil answers a write it ignored with the
    same success as one it kept, so each is read back before it is reported.
    """
    print("\nwriting World Anvil's TODO list")
    from wa import todos

    held: dict[str, dict] = {}
    sent: list[tuple[str, dict]] = []
    keeps = [True]

    def write(method, params, payload):  # noqa: ANN001, ANN202
        sent.append((method, dict(payload)))
        ident = (params or {}).get("id") or f"made-{len(held)}"
        item = held.setdefault(ident, {"id": ident})
        if keeps[0]:
            for key, value in payload.items():
                item[key] = value
        return {"success": True, "id": ident}

    was = todos._write, todos.read
    try:
        todos._write = write
        todos.read = lambda ident: dict(held[ident])
        made = todos.create(" Write the Bastion ", "who built it", 2, 0, "art-1")
        check("an item is made with every value, its title trimmed",
              sent[-1] == ("PUT", {"title": "Write the Bastion", "description": "who built it",
                                   "priority": 2, "isCompleted": 0,
                                   "world": {"id": todos.wa_categories.WORLD},
                                   "article": {"id": "art-1"}}), str(sent[-1]))
        check("and comes back as read", made["title"] == "Write the Bastion")

        todos.update(made["id"], {"isCompleted": todos.ARCHIVED, "article": ""})
        check("a change sends only what changed, an empty article as none",
              sent[-1] == ("PATCH", {"isCompleted": 4, "article": None}), str(sent[-1]))

        for bad, why in (({"isCompleted": 9}, "a status the menu does not offer"),
                         ({"priority": 5}, "a priority the menu does not offer"),
                         ({"title": "  "}, "an empty title"),
                         ({"colour": "red"}, "a field an item does not have")):
            count = len(sent)
            try:
                todos.update(made["id"], bad)
                check(f"refuses {why}", False)
            except ValueError:
                check(f"refuses {why}, sending nothing", len(sent) == count)

        keeps[0] = False
        try:
            todos.update(made["id"], {"priority": -2})
            check("a change the site did not keep is said", False)
        except RuntimeError as exc:
            check("a change the site did not keep is said", "priority" in str(exc), str(exc))
    finally:
        todos._write, todos.read = was
