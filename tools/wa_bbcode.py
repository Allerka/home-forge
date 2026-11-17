#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Derive World Anvil BBCode from canon markdown for the Meridia corpus.

canon.md is the working source for an entity. wa-article.bbcode is derived from
it and is never hand-edited. This script performs that derivation and reports
which template fields changed, so updating a published article means re-pasting
only the fields that moved.

Commands
    selftest              every entity must regenerate its .bbcode byte for byte
    check   [entity ...]  report drift between canon.md and wa-article.bbcode
    build   [entity ...]  write wa-article.bbcode from canon.md
    fields  [entity ...]  list template fields with word counts
    seed    <entity>      create canon.md from an existing wa-article.bbcode

Markup handled: [b] [i] [ul] [li], and [row] [col3] for a list laid out in three
columns, written in canon as the list directly behind a `<!-- columns -->` line.
Nothing else is emitted.

Sections excluded from the published copy: Vital Statistics feeds the article
sidebar, and Supplementary Detail holds working material awaiting a field merge.
"""

import argparse
import pathlib
import re
import sys
from collections import OrderedDict

REPO = pathlib.Path(__file__).resolve().parent.parent
# Footnotes and Author Notes are both WA fields and both sit below the rule.
# Footnotes publishes; Author Notes does not display publicly.
REF_MARKER = "# Footer Fields"
REF_SEPARATOR = "---\n\n" + REF_MARKER
NON_FIELD = ("Vital Statistics", "Supplementary Detail")


def is_published(folder):
    """Whether this entity has a live article, read from its own frontmatter.

    This was a hand-maintained set of five back when five articles were live
    and the rest were pasted by hand. Every entity in the corpus has a `wa_id`
    now, and a list that has to be updated alongside a table in CLAUDE.md is a
    list that goes stale.
    """
    canon = folder / "canon.md"
    if not canon.exists():
        return False
    for line in read(canon).split("\n"):
        if line.startswith("wa_id:"):
            return bool(line.split(":", 1)[1].strip())
        if line.startswith("## "):
            break
    return False


# --------------------------------------------------------------------------
# markup conversion
# --------------------------------------------------------------------------

def inline_to_md(s):
    return (s.replace("[b]", "**").replace("[/b]", "**")
             .replace("[i]", "*").replace("[/i]", "*"))


def inline_to_bb(s):
    """Asterisk runs back to tags, tracking nesting with a stack.

    Naive pair matching mis-closes nested emphasis such as
    [b]The [i]Codex Physica[/i][/b], which collapses to a run of three.
    """
    out, stack, i = [], [], 0
    while i < len(s):
        if s[i] != "*":
            out.append(s[i])
            i += 1
            continue
        j = i
        while j < len(s) and s[j] == "*":
            j += 1
        run = j - i
        if run >= 3:
            if stack and stack[-1] == "i":
                out.append("[/i]")
                stack.pop()
                if stack and stack[-1] == "b":
                    out.append("[/b]")
                    stack.pop()
                else:
                    out.append("[b]")
                    stack.append("b")
            else:
                out.append("[b][i]")
                stack += ["b", "i"]
        elif run == 2:
            if stack and stack[-1] == "b":
                out.append("[/b]")
                stack.pop()
            else:
                out.append("[b]")
                stack.append("b")
        else:
            if stack and stack[-1] == "i":
                out.append("[/i]")
                stack.pop()
            else:
                out.append("[i]")
                stack.append("i")
        i = j
    return "".join(out)


# World Anvil headings map to markdown three levels down. A canon field is a
# "## " heading, so anything shallower than "### " would be read as a new field.
HEADING_TO_MD = {"h1": "###", "h2": "####", "h3": "#####", "h4": "######"}
HEADING_TO_BB = {v: k for k, v in HEADING_TO_MD.items()}

HEADING_BB_RE = re.compile(r"^\[(h[1-4])\](.*)\[/\1\]$")
HEADING_MD_RE = re.compile(r"^(#{3,6}) (.*)$")

# Spoilers are written as Discord writes them, ||hidden||. The pair is matched
# across the whole field, so a spoiler may run over several lines or paragraphs.
SPOILER_MD_RE = re.compile(r"\|\|(.+?)\|\|", re.S)
SPOILER_BB_RE = re.compile(r"\[spoiler\](.*?)\[/spoiler\]", re.S | re.I)


def spoilers_to_bb(text):
    return SPOILER_MD_RE.sub(r"[spoiler]\1[/spoiler]", text)


def spoilers_to_md(text):
    return SPOILER_BB_RE.sub(r"||\1||", text)


# Tags carrying an id or a payload have no markdown equivalent and pass through
# untouched in both directions: [familytree:uuid], [img:uuid], [block:uuid].
PASSTHROUGH_RE = re.compile(r"^\[[a-zA-Z][a-zA-Z0-9]*:[^\]]*\]$")


def split_inline_lists(text):
    """Put [ul]/[ol]/[li] on their own lines.

    Locally generated BBCode already writes them that way. World Anvil stores
    them run together on one line, so content read back from the site has to be
    normalised before the line-based conversion below can see it.
    """
    text = re.sub(r"\s*\[(/?(?:ul|ol))\]\s*", r"\n[\1]\n", text)
    text = re.sub(r"\s*\[li\]", "\n[li]", text)
    text = re.sub(r"\[/li\]\s*", "[/li]\n", text)
    return re.sub(r"\n{3,}", "\n\n", text)


# A long list laid out in three columns. In canon it is one list behind a
# marker line; on World Anvil it is a [row] of three [col3], each holding its
# share of the items in order, so the list reads down one column and then the
# next. The split is fixed by the item count, which is what lets a file and its
# published copy convert into each other unchanged.
COLUMNS_MARK = "<!-- columns -->"
COLUMNS = 3


def column_shares(items):
    """Items split into COLUMNS runs, the earlier columns taking any extra."""
    per = -(-len(items) // COLUMNS)
    return [items[k:k + per] for k in range(0, len(items), per)] if items else []


def columns_to_md(text):
    """Each [row] of [col3] lists, already one tag per line, back to the
    marker and a single [ul] holding every item in column order."""
    def fold(m):
        items = re.findall(r"^\[li\].*\[/li\]$", m.group(0), flags=re.M)
        return "\n".join([COLUMNS_MARK, "[ul]"] + items + ["[/ul]"])
    return re.sub(r"^\[row\]$.*?^\[/row\]$", fold, text, flags=re.M | re.S)


def bb_to_md(text):
    """BBCode to markdown, with one blank line guaranteed on each side of a
    list so CommonMark does not absorb an adjacent paragraph into it."""
    # World Anvil stores CRLF. Carried through unchanged it leaves a carriage
    # return at the end of every line of a canon file, which is invisible in a
    # diff and leaves the corpus mixed.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = spoilers_to_md(text)
    if "[row]" in text:
        text = re.sub(r"\s*\[(/?(?:row|col3))\]\s*", r"\n[\1]\n", text)
        text = split_inline_lists(text).strip("\n")
        text = columns_to_md(text)
    # World Anvil glues list tags together: "[ul][li]first[/li]" opens a list and
    # its first item on one line. Normalise whenever any list tag is run into
    # another, which covers both that and items written end to end.
    if re.search(r"\[(?:ul|ol)\]\s*\[li\]|\[/li\]\s*\[li\]|\[/li\]\s*\[/(?:ul|ol)\]", text):
        text = split_inline_lists(text)
    # The other way an item arrives: opened, written, and closed on three
    # separate lines, which is how the World Meta page stores them. The item
    # pattern below wants one line, so without this the [li] tags pass through
    # as text and the list around them is dropped.
    text = re.sub(r"\[li\][ \t]*\n(.*?)\n[ \t]*\[/li\]",
                  lambda m: "[li]%s[/li]" % " ".join(m.group(1).split()),
                  text, flags=re.S)
    lines = text.split("\n")
    out = []
    # One entry per list open around this line: whether it is numbered, and
    # how many items it has had. A sub-list sits inside an item.
    lists = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == COLUMNS_MARK:
            if out and out[-1].strip():
                out.append("")
            out.append(COLUMNS_MARK)
            continue
        if stripped in ("[ul]", "[ol]"):
            # A columns marker sits directly on its list, with no gap, and so
            # does a sub-list on its item.
            if not lists and out and out[-1].strip() and out[-1] != COLUMNS_MARK:
                out.append("")
            lists.append([stripped == "[ol]", 0])
            continue
        if stripped in ("[/ul]", "[/ol]"):
            if lists:
                lists.pop()
            if not lists and i + 1 < len(lines) and lines[i + 1].strip():
                out.append("")
            continue
        if stripped == "[/li]" and lists:
            continue
        heading = HEADING_BB_RE.match(stripped)
        if heading:
            out.append("%s %s" % (HEADING_TO_MD[heading.group(1)],
                                  inline_to_md(heading.group(2))))
            continue
        if PASSTHROUGH_RE.match(stripped):
            out.append(stripped)
            continue
        # An item on one line, or an item whose sub-list follows it, closed
        # by a "[/li]" of its own after that.
        item = re.match(r"^\[li\](.*?)(\[/li\])?$", stripped)
        if item and (item.group(2) or lists):
            ordered, counter = lists[-1] if lists else (False, 0)
            counter += 1
            if lists:
                lists[-1][1] = counter
            marker = "%d." % counter if ordered else "-"
            indent = INDENT * max(len(lists) - 1, 0)
            out.append("%s%s %s" % (indent, marker, inline_to_md(item.group(1))))
            continue
        out.append(inline_to_md(line))
    return "\n".join(out)


# A list item, at any depth: its indent, its marker, its text. A sub-list is
# indented under its item, four spaces a level as bb_to_md writes it.
LIST_ITEM_RE = re.compile(r"^([ \t]*)(-|\d+\.) (.*)$")
INDENT = "    "


def _list_to_bb(lines, i, out):
    """The list starting at lines[i], nested lists inside their items.

    A sub-list goes inside the item above it, as HTML nests one:
    "[li]Parent", the sub-list, then "[/li]" on its own line. An item with
    nothing under it keeps "[li]...[/li]" on one line. -> the index after
    the list.
    """
    first = LIST_ITEM_RE.match(lines[i])
    depth = len(first.group(1).expandtabs(4))
    tag = "ul" if first.group(2) == "-" else "ol"
    out.append("[%s]" % tag)
    while i < len(lines):
        item = LIST_ITEM_RE.match(lines[i])
        if not item:
            break
        indent = len(item.group(1).expandtabs(4))
        if indent < depth or (indent == depth and (item.group(2) == "-") != (tag == "ul")):
            break
        if indent > depth:
            # Deeper than this list with no item of its own above it: start
            # the sub-list anyway, inside an item of its own.
            out.append("[li]")
            i = _list_to_bb(lines, i, out)
            out.append("[/li]")
            continue
        body = "[li]" + inline_to_bb(item.group(3))
        i += 1
        below = LIST_ITEM_RE.match(lines[i]) if i < len(lines) else None
        if below and len(below.group(1).expandtabs(4)) > depth:
            out.append(body)
            i = _list_to_bb(lines, i, out)
            out.append("[/li]")
        else:
            out.append(body + "[/li]")
    out.append("[/%s]" % tag)
    return i


def md_to_bb(text):
    """Markdown back to BBCode. Inverse of bb_to_md.

    No blank line is written after [/ul]: World Anvil adds its own break after a
    list, and a second one leaves an awkward gap. bb_to_md puts the blank line
    back when reading, since CommonMark needs it."""
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if line == COLUMNS_MARK and i + 1 < len(lines) and lines[i + 1].startswith("- "):
            i += 1
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append("[li]" + inline_to_bb(lines[i][2:]) + "[/li]")
                i += 1
            out.append("[row]")
            for share in column_shares(items):
                out += ["[col3]", "[ul]"] + share + ["[/ul]", "[/col3]"]
            out.append("[/row]")
            if i < len(lines) and not lines[i].strip():
                i += 1
            continue
        numbered = re.match(r"^\d+\. ", line)
        if line.startswith("- ") or numbered:
            i = _list_to_bb(lines, i, out)
            if i < len(lines) and not lines[i].strip():
                i += 1
            continue
        heading = HEADING_MD_RE.match(line)
        if heading:
            tag = HEADING_TO_BB[heading.group(1)]
            out.append("[%s]%s[/%s]" % (tag, inline_to_bb(heading.group(2)), tag))
            i += 1
            continue
        if PASSTHROUGH_RE.match(line.strip()):
            out.append(line.strip())
            i += 1
            continue
        out.append(inline_to_bb(line))
        i += 1
    return spoilers_to_bb("\n".join(out))


# --------------------------------------------------------------------------
# file structure
# --------------------------------------------------------------------------

def split_frontmatter(text):
    """-> (frontmatter including both fences, remainder)"""
    if not text.startswith("---\n"):
        return "", text
    end = text.index("\n---\n", 4) + len("\n---\n")
    return text[:end], text[end:]


def split_bbcode(text):
    """-> (frontmatter, head, article, reference)

    head runs from the title through the rule preceding the first field, and is
    preserved verbatim on rebuild: it describes the WA editor state rather than
    the article, so it has no canon equivalent.
    """
    fm, rest = split_frontmatter(text)
    first = rest.index("\n## ")
    head, tail = rest[:first + 1], rest[first + 1:]
    if REF_SEPARATOR in tail:
        cut = tail.index(REF_SEPARATOR)
        return fm, head, tail[:cut], tail[cut + len("---\n\n"):]
    return fm, head, tail, ""


def is_field(name):
    return not any(name.startswith(p) for p in NON_FIELD)


FOOTER_HEADING = "# Footer Fields"


def split_sections(text):
    """-> OrderedDict of '## ' heading -> body, in document order.

    A body ends at the next `## ` heading, and the last body field also ends at
    the rule and the `# Footer Fields` heading that close the article. Those two
    lines belong to no field: without this the last field carried them, and six
    published articles show `---` and a Footer Fields heading at the end of
    their text because a push sent them.

    Nothing else ends a body. A rule or a heading written inside a field is that
    field's own text and stays in it.
    """
    sections = OrderedDict()
    name, buf = None, []
    for line in text.split("\n"):
        if line.startswith("## "):
            if name is not None:
                sections[name] = "\n".join(buf)
            name, buf = line[3:].strip(), []
        elif line.rstrip() == FOOTER_HEADING:
            while buf and (not buf[-1].strip() or buf[-1].rstrip() == "---"):
                buf.pop()
        elif name is not None:
            buf.append(line)
    if name is not None:
        sections[name] = "\n".join(buf)
    return sections


def canon_parts(text):
    """-> (article markdown, reference markdown) from a canon file."""
    _, body = split_frontmatter(text)
    reference = ""
    if REF_MARKER in body:
        reference = body[body.index(REF_MARKER):]
        body = body[:body.index(REF_SEPARATOR)] if REF_SEPARATOR in body \
            else body[:body.index(REF_MARKER)]
    headings = [m for m in re.finditer(r"^## (.+)$", body, re.M)]
    fields = [m for m in headings if is_field(m.group(1).strip())]
    if not fields:
        raise ValueError("no template fields found in canon")
    start = fields[0].start()
    trailing = [m for m in headings if not is_field(m.group(1).strip())
                and m.start() > start]
    end = trailing[0].start() if trailing else len(body)
    return body[start:end], reference


def render_bbcode(canon_text, head, frontmatter):
    article_md, reference_md = canon_parts(canon_text)
    article = md_to_bb(article_md.rstrip("\n")) + "\n\n"
    out = frontmatter + head + article
    if reference_md.strip():
        out += "---\n\n" + md_to_bb(reference_md.rstrip("\n")) + "\n"
    return out


def derived_frontmatter(canon_text):
    fm, _ = split_frontmatter(canon_text)
    return re.sub(r"^status: .*$", "status: derived", fm, flags=re.M)


# --------------------------------------------------------------------------
# entities
# --------------------------------------------------------------------------

def find_entities():
    found = OrderedDict()
    for canon in sorted(REPO.glob("*/*/*/canon.md")):
        found[canon.parent.name] = canon.parent
    return found


def select(names):
    known = find_entities()
    if not names:
        return [(n, p) for n, p in known.items() if (p / "wa-article.bbcode").exists()]
    chosen = []
    for n in names:
        if n not in known:
            sys.exit("unknown entity: %s (known: %s)" % (n, ", ".join(known)))
        chosen.append((n, known[n]))
    return chosen


def read(path):
    return path.read_text(encoding="utf-8")


def write(path, text):
    """Write a publishing copy, trying again while the sync client has it.

    The repository sits in a synced folder, which now and then refuses a write it is
    in the middle of syncing, with errno 22 or a permission error. Every save
    in the editor regenerates a copy through here, so one refusal left the
    canon saved and its copy stale.
    """
    import time
    for attempt in range(6):
        try:
            with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            return
        except OSError:
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

def default_head(folder, canon_text):
    """Preamble for an entity that has no .bbcode yet.

    On every later build the existing file's preamble is preserved instead, since
    it records WA editor state and has no canon equivalent.
    """
    title = folder.name.capitalize()
    for line in canon_text.split("\n"):
        if line.startswith("# ") and "Working Source" in line:
            title = line[2:].split("—")[0].strip()
            break
    return ("\n# %s: World Anvil Article Content\n\n"
            "Section names are the WA template fields for this entity type, in editor "
            "order.\n\nFootnotes and Author Notes at the bottom are reference only and "
            "are not published on the public-facing page.\n\n---\n" % title)


def regenerate(folder):
    """-> (new bbcode text, current bbcode text or None on a first build)"""
    canon = read(folder / "canon.md")
    path = folder / "wa-article.bbcode"
    if path.exists():
        current = read(path)
        _, head, _, _ = split_bbcode(current)
    else:
        current, head = None, default_head(folder, canon)
    return render_bbcode(canon, head, derived_frontmatter(canon)), current


def changed_fields(old_text, new_text):
    _, _, old_article, old_ref = split_bbcode(old_text)
    _, _, new_article, new_ref = split_bbcode(new_text)
    old, new = split_sections(old_article), split_sections(new_article)
    names = list(OrderedDict.fromkeys(list(old) + list(new)))
    changed = [n for n in names if old.get(n) != new.get(n)]
    if old_ref != new_ref:
        changed.append("(footer fields)")
    return changed


def cmd_check(args):
    drift = False
    for name, folder in select(args.entity):
        new, current = regenerate(folder)
        if current is None:
            drift = True
            print("%-10s no wa-article.bbcode yet; build would create it" % name)
            continue
        if new == current:
            print("%-10s up to date" % name)
            continue
        drift = True
        fields = changed_fields(current, new)
        flag = "  LIVE ARTICLE" if is_published(folder) else ""
        print("%-10s %d field(s) differ%s" % (name, len(fields), flag))
        for f in fields:
            print("               - %s" % f)
    if drift:
        print("\nRun 'build' to write the regenerated copies.")
    return 1 if drift else 0


def cmd_build(args):
    skipped = 0
    for name, folder in select(args.entity):
        try:
            new, current = regenerate(folder)
        except ValueError:
            # A stub carries a name and some sidebar values and no body prose.
            # There is nothing to publish yet, which is not an error.
            skipped += 1
            if args.entity:
                print("%-10s no body to publish yet" % name)
            continue
        if current is None:
            write(folder / "wa-article.bbcode", new)
            fields = list(split_sections(split_bbcode(new)[2]))
            print("%-10s created, %d field(s)" % (name, len(fields)))
            for f in fields:
                print("               - %s" % f)
            continue
        if new == current:
            print("%-10s unchanged" % name)
            continue
        fields = changed_fields(current, new)
        write(folder / "wa-article.bbcode", new)
        print("%-10s written, %d field(s) changed" % (name, len(fields)))
        for f in fields:
            print("               - %s" % f)
        if is_published(folder) and fields:
            print("               re-paste the fields above into the live article")
    if skipped:
        print("\n%d entity(ies) have no body to publish yet" % skipped)
    return 0


def cmd_fields(args):
    for name, folder in select(args.entity):
        canon = read(folder / "canon.md")
        article, _ = canon_parts(canon)
        print("%s%s" % (name, "  (published)" if is_published(folder) else ""))
        for field, body in split_sections(article).items():
            print("    %-28s %5d words" % (field, len(body.split())))
        print()
    return 0


def cmd_selftest(args):
    failures = []
    for name, folder in select([]):
        new, current = regenerate(folder)
        ok = new == current
        print("%-10s %s" % (name, "exact" if ok else "MISMATCH"))
        if not ok:
            failures.append(name)
            for line in changed_fields(current, new):
                print("           - %s" % line)
    print()
    if failures:
        print("FAILED: %s" % ", ".join(failures))
        return 1
    print("all entities regenerate byte for byte")
    return 0


def cmd_seed(args):
    known = find_entities()
    name = args.entity[0]
    folder = known.get(name) or next(
        (p.parent for p in REPO.glob("*/*/%s/wa-article.bbcode" % name)), None)
    if folder is None:
        sys.exit("no wa-article.bbcode found for %s" % name)
    target = folder / "canon.md"
    if target.exists():
        sys.exit("%s already exists; seed refuses to overwrite" % target)

    bb = read(folder / "wa-article.bbcode")
    fm, _, article, reference = split_bbcode(bb)
    fm = re.sub(r"^status: .*$", "status: canon", fm, flags=re.M)
    title = name.capitalize()

    vitals = []
    origin = folder / "origin.md"
    if origin.exists():
        started = False
        for line in read(origin).replace(u"​", "").split("\n"):
            s = line.strip()
            if s == "Basic Info":
                started = True
                continue
            if not started:
                continue
            if s in ("Origins", "Overview"):
                break
            if ":" in s:
                k, v = s.split(":", 1)
                vitals.append("- **%s:** %s" % (k.strip(), v.strip()))

    parts = [fm, "\n# %s — Working Source\n\n" % title,
             "Authoritative source for %s. Edits land here; `wa-article.bbcode` is "
             "regenerated\nfrom this file and should not be hand-edited.\n\n"
             "Section headings below are World Anvil template fields, in editor order,\n"
             "so each maps to one field on regeneration.\n\n" % title]
    if vitals:
        parts.append("## Vital Statistics\n\n" + "\n".join(vitals) + "\n\n")
    parts.append(bb_to_md(article).rstrip("\n") + "\n\n")
    if reference.strip():
        parts.append("---\n\n" + bb_to_md(reference).strip("\n") + "\n")
    write(target, "".join(parts))
    print("wrote %s" % target.relative_to(REPO))
    return 0


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command")
    for cmd, fn in (("selftest", cmd_selftest), ("check", cmd_check),
                    ("build", cmd_build), ("fields", cmd_fields), ("seed", cmd_seed)):
        p = sub.add_parser(cmd)
        p.add_argument("entity", nargs="*" if cmd != "seed" else 1)
        p.set_defaults(func=fn)
    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
