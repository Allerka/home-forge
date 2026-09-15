"""Checks that the tooling cannot quietly damage the corpus.

Every check is local and read-only against World Anvil. Nothing here touches the
network, so it is safe to run at any time and without credentials.

    companion_app/.venv/Scripts/python.exe companion_app/selftest.py
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

import wa_bbcode as W  # noqa: E402
import wa_templates  # noqa: E402
from api import entities  # noqa: E402

FAILURES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print("  %-4s %s%s" % ("ok" if ok else "FAIL", name, f" — {detail}" if detail and not ok else ""))
    if not ok:
        FAILURES.append(name)


def registry_is_complete() -> None:
    print("\ntemplate registry")
    reg = wa_templates.registry()
    check("every template parsed", len(reg) == 26, f"{len(reg)} templates")
    missing_content = [n for n in reg if "content" not in {f.key for f in reg[n]}]
    check("every template has Article Content", not missing_content, str(missing_content))
    missing_footnotes = [n for n in reg if "footnotes" not in {f.key for f in reg[n]}]
    check("every template has Footnotes", not missing_footnotes, str(missing_footnotes))
    check("MilitaryConflict create value is camelCase",
          wa_templates.create_type("militaryconflict") == "militaryConflict")


def converter_round_trips() -> None:
    print("\nmarkdown and BBCode conversion")
    cases = [
        "[h1]Sources[/h1]",
        "[h4]Deep[/h4]",
        "Intro.\n\n[ol]\n[li]first[/li]\n[li]second[/li]\n[/ol]\nAfter.",
        "Intro.\n\n[ul]\n[li]a[/li]\n[li]b[/li]\n[/ul]\nAfter.",
        "[familytree:430af8eb-5523-4f3e-b0b7-d210778d8428]",
        "Plain [b]bold[/b] and [i]italic[/i].",
        "A mention @[Norland](organization:69b90ae9-8c19-4ba3-b664-87ddde110090) inline.",
        "A possessive @[Aldwin VIII](person:430af8eb-5523-4f3e-b0b7-d210778d8428)'s reign.",
    ]
    bad = [c for c in cases if W.md_to_bb(W.bb_to_md(c)) != c]
    check("every markup case round-trips", not bad, f"{len(bad)} failed")

    glued = "Text.[ul] [li]a[/li] [li]b[/li] [/ul]Tail."
    once = W.md_to_bb(W.bb_to_md(glued))
    check("site-shaped inline lists normalise and settle",
          once == W.md_to_bb(W.bb_to_md(once)))
    check("carriage returns do not survive conversion",
          "\r" not in W.bb_to_md("a\r\nb"))


def line_endings_are_uniform() -> None:
    print("\nfile hygiene")
    crlf = [p for p in REPO.glob("*/*/*/canon.md") if b"\r\n" in p.read_bytes()]
    check("no canon file holds CRLF", not crlf, f"{len(crlf)} files")
    crlf_bb = [p for p in REPO.glob("*/*/*/wa-article.bbcode") if b"\r\n" in p.read_bytes()]
    check("no derived copy holds CRLF", not crlf_bb, f"{len(crlf_bb)} files")


def every_entity_resolves() -> None:
    print("\nentities")
    reg = wa_templates.registry()
    rows = entities.listing()
    check("the corpus is discoverable", len(rows) > 100, f"{len(rows)} entities")
    unresolved = [e.slug for e in rows if e.template.lower() not in reg]
    check("every entity resolves to a template", not unresolved, str(unresolved))
    seen: dict[str, str] = {}
    clashes = []
    for e in rows:
        if e.wa_id:
            if e.wa_id in seen:
                clashes.append(f"{e.slug} and {seen[e.wa_id]}")
            seen[e.wa_id] = e.slug
    check("no two entities claim one World Anvil article", not clashes, str(clashes))

    # A file with prose but no `## Field` headings was written before the file
    # convention and has never been compiled into template fields. The tooling
    # cannot publish it, and the editor shows it as empty.
    uncompiled = []
    for path in entities.canon_paths():
        text = path.read_text(encoding="utf-8")
        body = text.split("---", 2)[-1]
        if len(body.strip()) > 400 and "\n## " not in body:
            uncompiled.append(path.parent.name)
    # Recorded in meridia/_working/todo.md, so this reports rather than fails.
    # A check nobody can act on today is noise that hides the ones they can.
    if uncompiled:
        print("  note %d entity(ies) hold prose not yet compiled into fields: %s"
              % (len(uncompiled), ", ".join(uncompiled)))
        print("       tracked in meridia/_working/todo.md")


def saving_is_lossless() -> None:
    print("\nsaving a field leaves the file as it found it")
    body_fails, sidebar_fails, checked_body, checked_sidebar = [], [], 0, 0

    for path in entities.canon_paths():
        slug = path.parent.name
        before = path.read_bytes()
        detail = entities.detail(slug)
        values = {f["label"]: f["value"] for f in detail["fields"]}

        if any(v.strip() for v in values.values()):
            checked_body += 1
            entities.rewrite(slug, values)
            if path.read_bytes() != before:
                body_fails.append(slug)
                path.write_bytes(before)
            else:
                label = next(k for k, v in values.items() if v.strip())
                entities.rewrite(slug, {label: values[label] + "\n\nProbe."})
                got = next(f for f in entities.detail(slug)["fields"]
                           if f["label"] == label)["value"]
                entities.rewrite(slug, {label: values[label]})
                if not got.endswith("Probe.") or path.read_bytes() != before:
                    body_fails.append(slug)
                    path.write_bytes(before)

        if detail["sidebar"]:
            checked_sidebar += 1
            entities.rewrite_sidebar(slug, detail["sidebar"])
            if path.read_bytes() != before:
                sidebar_fails.append(slug)
                path.write_bytes(before)

    check(f"body fields, {checked_body} entities", not body_fails,
          ", ".join(body_fails[:5]))
    check(f"sidebar rows, {checked_sidebar} entities", not sidebar_fails,
          ", ".join(sidebar_fails[:5]))


def sidebar_kinds_hold() -> None:
    """The classification a push relies on, checked against the live cache.

    Sending a string to a field that carries a linked object would replace a
    working link with text. The cache says which keys carry which, so the
    registry's view of them is checkable rather than assumed.
    """
    print("\nsidebar field kinds")
    import json

    cache = HERE / "schemas" / "articles"
    as_object, as_string = set(), set()
    for path in cache.glob("*.json"):
        try:
            article = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        template = article.get("templateType") or ""
        for field in (wa_templates.fields(template, "sidebar")
                      + wa_templates.fields(template, "header")):
            value = article.get(field.key)
            if isinstance(value, dict):
                as_object.add((template, field.key))
            elif isinstance(value, str) and value.strip():
                as_string.add((template, field.key))

    sent_as_text = {
        (template, key)
        for template in wa_templates.registry()
        for source in (wa_templates.publishable_sidebar,
                       wa_templates.publishable_header)
        for key in source(template).values()
    }
    would_flatten = sorted(f"{t}.{k}" for t, k in sent_as_text & as_object)
    check("no field sent as text carries a link on the site", not would_flatten,
          ", ".join(would_flatten[:5]))

    linked = {
        (template, f.key)
        for template in wa_templates.registry()
        for f in wa_templates.fields(template, "sidebar") if f.kind in ("link", "multi")
    }
    would_object = sorted(f"{t}.{k}" for t, k in linked & as_string)
    check("no field sent as a link holds plain text on the site", not would_object,
          ", ".join(would_object[:5]))


def resolution_rules_hold() -> None:
    """The rules that decide what a sidebar row links to."""
    print("\nsidebar resolution")
    import wa_sidebar

    def field(template, label):
        return next(f for f in wa_templates.fields(template, "sidebar")
                    if f.label == label)

    # A title carrying a separator resolves whole rather than being split into
    # parts that name nothing. Druids/Druidism is one article.
    whole = field("ethnicity", "Related Organizations")
    try:
        found = wa_sidebar.resolve_many(whole, "Druids/Druidism")
        check("a slash inside a title does not split it",
              len(found) == 1 and found[0]["title"] == "Druids/Druidism")
    except wa_sidebar.Unresolved as exc:
        check("a slash inside a title does not split it", False, str(exc)[:90])

    # A Location field takes a Settlement, which is how Eastmarch's capital holds
    # Ironhold, and refuses something of the wrong class.
    capital = field("organization", "Capital")
    try:
        wa_sidebar.resolve(capital, "Ironhold", "organization")
        check("a Location field accepts a Settlement article", True)
    except wa_sidebar.Unresolved as exc:
        check("a Location field accepts a Settlement article", False, str(exc)[:90])

    refused = 0
    for template, label, value in (
        ("settlement", "Type", "Abbey"),            # a landmark type
        ("organization", "Type", "City"),           # a location type
        ("settlement", "Type", "Nothing By This Name"),
    ):
        try:
            wa_sidebar.resolve(field(template, label), value, template)
        except wa_sidebar.Unresolved:
            refused += 1
    check("a type off this template's own list is refused", refused == 3,
          f"{3 - refused} got through")

    # A drop-down value outside a complete list never reaches a payload.
    severity, _, _ = wa_sidebar.choice_problem("formation", "veterancy", "Green")
    check("a value off a complete drop-down is refused", severity == "refuse", severity)
    _, _, sent = wa_sidebar.choice_problem("formation", "veterancy", "veteran")
    check("a drop-down value is sent in the editor's own spelling",
          sent == "Veteran", repr(sent))

    composed = "[b]Symbol:[/b] An owl[br][b]Population:[/b] 10m"
    check("a composed panel is safe to rewrite", wa_sidebar.panel_is_composed(composed))
    hand_written = [
        "[img:6049015]",
        "Some prose the author wrote.",
        "[articleblock:5cf03242-625f-4b92-9f08-9b40d1f7ef20]",
        composed + "[br][img:6049015]",
    ]
    check("a panel holding anything else is left alone",
          not any(wa_sidebar.panel_is_composed(v) for v in hand_written))


def chronology_holds() -> None:
    """The chronology parses, and nothing recorded about it has come adrift."""
    print("\nchronology")
    from api import chronology

    rows = chronology.entries()
    check("the markdown parses", len(rows) > 100, f"{len(rows)} entries")

    keys = [e["key"] for e in rows]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    check("every entry has its own date", not dupes, ", ".join(dupes[:4]))

    order = [(e["year"], e["day_of_year"]) for e in rows]
    check("entries run in date order", order == sorted(order))

    # Titles, significance and live ids are keyed by date. A key naming no entry
    # means the file moved under them, which is what position keys did before.
    known = set(keys)
    overlay = chronology._overlay()
    orphans = sorted(
        (set(overlay.get("titles", {})) | set(overlay.get("significance", {}))
         | set(chronology._state())) - known)
    check("nothing is keyed to an entry that is gone", not orphans,
          ", ".join(orphans[:4]))

    # Months count from one, checked against the calendar's own order.
    sample = next(e for e in rows if e["month"] == "Octavo")
    check("months count from one", chronology.payload_for(sample)["month"] == 8,
          str(chronology.payload_for(sample)["month"]))
    update = chronology.update_payload(sample)
    check("an update never resends `type`, which World Anvil answers with a 500",
          "type" not in update and "type" in chronology.NOT_RESENT)
    check("an update still carries the title, date and text",
          {"title", "year", "month", "day", "content"} <= set(update),
          ", ".join(sorted({"title", "year", "month", "day", "content"} - set(update))))


def derived_copies_match() -> None:
    print("\nderived copies")
    import subprocess
    result = subprocess.run(
        [sys.executable, str(REPO / "tools" / "wa_bbcode.py"), "selftest"],
        capture_output=True, text=True, encoding="utf-8",
    )
    check("every .bbcode regenerates byte for byte", result.returncode == 0,
          (result.stdout or result.stderr).strip()[-120:])


def main() -> int:
    print("Home Forge selftest")
    registry_is_complete()
    converter_round_trips()
    line_endings_are_uniform()
    every_entity_resolves()
    saving_is_lossless()
    sidebar_kinds_hold()
    resolution_rules_hold()
    chronology_holds()
    derived_copies_match()
    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
