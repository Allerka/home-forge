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
    derived_copies_match()
    print("\n%s" % ("all checks pass" if not FAILURES
                    else "%d check(s) failed: %s" % (len(FAILURES), ", ".join(FAILURES))))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    raise SystemExit(main())
