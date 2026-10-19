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
