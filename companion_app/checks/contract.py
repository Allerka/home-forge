"""The editor's types against what the backend actually answers.

Both suites can pass while the two drift apart: every route here is annotated
`-> dict`, so FastAPI's own schema describes every response as an empty object
and promises nothing. `api_contract` reads the types out of `api.ts` instead
and checks live answers against them.
"""

from __future__ import annotations

import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
REPO = HERE.parent
for path in (str(HERE), str(REPO / "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

from wa import templates as wa_templates  # noqa: E402
from api import entities  # noqa: E402

from .report import check  # noqa: E402


def the_contract_reader_holds() -> None:
    """The shape checker, proved against shapes it should and should not accept.

    A checker that cannot fail is worse than no checker, because the section
    below it goes green either way. So it is given a type with one of every
    construct api.ts uses, a response that matches it, and then that same
    response broken one way at a time.
    """
    print("\nthe contract reader")
    from . import api_contract

    source = """
export type Row = {
  slug: string;
  words: number;
  live: boolean;
  wa_id: string | null;
  state: "public" | "private";
  tags: string[];
  note?: string;
  meta: Record<string, string>;
  panel: { key: string; rows: string[] } | null;
};

export type Wrapped = {
  row: Omit<Row, "meta">;
  rows: Row[];
};

export function listRows() {
  return json<Wrapped>(`/api/rows/${id}`);
}

export function saveRow() {
  return json<Row & { saved: boolean }>("/api/rows", { method: "PUT" });
}
"""
    types = api_contract.types_in(source)
    bindings = api_contract.bindings_in(source)
    check("a type of every construct in use parses", set(types) == {"Row", "Wrapped"},
          str(sorted(types)))
    check("a call site gives up its url and method",
          [(b.url, b.method) for b in bindings]
          == [("/api/rows/{}", "GET"), ("/api/rows", "PUT")],
          str([(b.url, b.method) for b in bindings]))

    good = {
        "slug": "norland", "words": 12, "live": True, "wa_id": None,
        "state": "public", "tags": ["a"], "meta": {"k": "v"},
        "panel": {"key": "sidebar", "rows": []},
    }
    node = types["Row"]
    check("a response that matches is passed",
          not api_contract.mismatches(good, node, types),
          str(api_contract.mismatches(good, node, types)[:2]))
    check("an absent optional is not a problem", "note" not in good)
    check("a field the editor does not read is not a problem",
          not api_contract.mismatches({**good, "extra": [1, 2]}, node, types))
    check("null where the type allows it is passed",
          not api_contract.mismatches({**good, "panel": None}, node, types))

    # One break at a time, each the kind of drift that has happened or could.
    breaks = {
        "a renamed key": {k: v for k, v in good.items() if k != "slug"},
        "a string gone null": {**good, "slug": None},
        "a number sent as a string": {**good, "words": "12"},
        "a boolean sent as a number": {**good, "live": 1},
        "a value outside the union": {**good, "state": "draft"},
        "a list that is not one": {**good, "tags": "a"},
        "a wrong type inside a list": {**good, "tags": [1]},
        "a nested key missing": {**good, "panel": {"rows": []}},
        "a record holding the wrong thing": {**good, "meta": {"k": 9}},
        "an optional present and wrong": {**good, "note": 5},
    }
    missed = [name for name, value in breaks.items()
              if not api_contract.mismatches(value, node, types)]
    check(f"and {len(breaks)} kinds of drift are each caught", not missed,
          "missed: " + ", ".join(missed))

    # Omit really drops it, and an intersection really adds it.
    wrapped = types["Wrapped"]
    check("Omit drops the member it names",
          not api_contract.mismatches(
              {"row": {k: v for k, v in good.items() if k != "meta"}, "rows": []},
              wrapped, types))
    saved = [b for b in bindings if b.method == "PUT"][0]
    check("an intersection wants both halves",
          bool(api_contract.mismatches(good, saved.node, types))
          and not api_contract.mismatches({**good, "saved": True}, saved.node, types))

    # A construct it cannot read has to say so rather than pass by default.
    for bad in ("Map<string, string>", "(a: string) => void", "typeof window"):
        try:
            api_contract.types_in(f"export type X = {bad};")
            check(f"an unreadable type is refused: {bad}", False, "it was accepted")
        except api_contract.ContractError:
            check(f"an unreadable type is refused: {bad}", True)

    # The comment blanking, which an apostrophe in prose used to break.
    tricky = 'export type A = {\n  // the editor\'s own copy; not "the site"\n  a: string;\n};'
    check("a comment with an apostrophe in it does not swallow the file",
          set(api_contract.types_in(tricky)) == {"A"})


def the_local_writes_answer_as_declared() -> None:
    """The writes that never leave this machine, checked against their types.

    Half of what the editor sends is a write, and a write answers with a shape
    the editor reads as surely as a read does — saving a field hands back the
    whole article, and the panel redraws from it. None of that was checked,
    because checking a write means performing one.

    These seven perform one on an entity made for the purpose and removed
    afterwards, so no article of the author's is touched and World Anvil is
    told nothing. The writes that do reach the site are in `selftest_live.py`,
    behind a flag, because their cleanup is somebody's afternoon.
    """
    print("\nthe shapes the editor's local writes answer in")
    from . import api_contract
    from api import main

    types, bindings = api_contract.read(HERE / "web" / "src" / "api.ts")

    def declared(url: str, method: str):
        return next((b.node for b in bindings
                     if b.url == url and b.method == method), None)

    slug = "selftest-shape-entity"
    folder = "meridia/events"
    made = None
    problems: list[tuple[str, str]] = []

    performed: list[str] = []

    def agrees(url: str, method: str, answer: dict) -> None:
        performed.append(f"{method} {url}")
        node = declared(url, method)
        if node is None:
            problems.append((f"{method} {url}", "no call site in api.ts"))
            return
        for problem in api_contract.mismatches(answer, node, types):
            problems.append((f"{method} {url}", problem))

    try:
        made = main.create_entity(main.NewEntityRequest(
            title="Selftest Shape Entity", template="militaryConflict",
            folder=folder, era="post-fall", category=""))
        agrees("/api/entities", "POST", made)
        slug = made["entity"]["slug"]

        label = made["fields"][0]["label"]
        agrees("/api/entities/{}", "PUT",
               main.save_entity(slug, main.SaveRequest(
                   fields={label: "A sentence the check wrote."})))

        agrees("/api/entities/{}/preview", "POST",
               main.preview_field(slug, main.PreviewRequest(
                   label=label, value="- one\n- two")))

        agrees("/api/entities/{}/frontmatter", "PUT",
               main.save_frontmatter(slug, main.FrontmatterRequest(
                   values={"status": "draft", "wa_icon": "fa-solid fa-crown"})))

        agrees("/api/entities/{}/sidebar", "PUT",
               main.save_sidebar(slug, main.SidebarRequest(
                   rows=[{"label": "Type", "value": "War"}])))

        # Renaming answers with the article under its new name, which is what
        # the editor reopens. The slug changes underneath it.
        renamed = main.rename_entity(slug, main.RenameRequest(
            title="Selftest Shape Entity Renamed", slug="selftest-shape-renamed"))
        agrees("/api/entities/{}", "PATCH", renamed)
        slug = renamed["entity"]["slug"]

        agrees("/api/entities/{}/removal", "GET", main.removal_risk(slug))
        agrees("/api/entities/{}", "DELETE", main.delete_entity(slug))
        made = None
    finally:
        # Whatever went wrong, the scratch entity does not outlive the check.
        for leftover in (slug, "selftest-shape-entity", "selftest-shape-renamed"):
            try:
                main.delete_entity(leftover)
            except Exception:                              # noqa: BLE001
                pass

    # The count matters as much as the verdict: a check that threw before it
    # compared anything has no problems to report either.
    check(f"{len(performed)} local calls answer as the editor declares",
          len(performed) == 8 and not problems,
          "; ".join(f"{where}: {what}" for where, what in problems[:3])
          or f"only got as far as {performed[-1] if performed else 'nothing'}")

    # And the entity they were performed on is gone, including from the list.
    left = [e.slug for e in entities.listing() if e.slug.startswith("selftest-shape")]
    check("and the entity they were performed on is gone", not left, ", ".join(left))


def the_editor_and_the_backend_agree_on_shape() -> None:
    """Every response checked against the type the editor declared for it.

    The two halves of this tool agree on shape by hand, and nothing checked
    that they still did. The frontend tests answer their own fetches, so they
    pass whatever the backend sends; the backend tests assert a handler does
    not raise, which a renamed key survives. A key that moved would empty a
    panel with both suites green.

    So the types are read out of `web/src/api.ts`, along with the URL each
    request binds to a type at its call site, and the local handlers are made
    to prove they still answer in that shape. Extra keys are not a failure —
    the editor ignores what it does not read.
    """
    print("\nthe shapes the editor expects")
    from . import api_contract
    from api import main

    source = HERE / "web" / "src" / "api.ts"
    try:
        types, bindings = api_contract.read(source)
    except api_contract.ContractError as exc:
        check("api.ts parses", False, str(exc)[:90])
        return
    check(f"api.ts parses, {len(types)} types across {len(bindings)} call sites",
          bool(types) and bool(bindings))

    unreadable = []
    for name, node in types.items():
        try:
            list(api_contract.walk(node, types))
        except api_contract.ContractError as exc:
            unreadable.append(f"{name}: {exc}")
    check("every type it declares resolves", not unreadable, "; ".join(unreadable[:2]))

    slugs = [e.slug for e in entities.listing()]
    names = sorted(wa_templates.registry())
    # Every local read, with arguments spread across the corpus rather than
    # asked about one comfortable article.
    local: dict[str, tuple] = {
        "/api/entities": (main.list_entities, [()]),
        "/api/entities/{}": (main.get_entity, [(s,) for s in slugs]),
        "/api/entities/{}/removal": (main.removal_risk, [(s,) for s in slugs[::12]]),
        "/api/folders": (main.list_folders, [()]),
        "/api/homepage": (main.homepage_settings, [()]),
        "/api/categories": (main.list_categories, [()]),
        "/api/todo": (main.writing_tasks, [()]),
        # The site's titles come from a file the link search keeps, so a plain
        # read touches no network; `?refresh=true` is the one that would.
        "/api/titles{}": (main.title_drift, [()]),
        "/api/changes": (main.pending_changes, [()]),
        # Both chronologies, through the one route.
        "/api/chronology/{}": (main.chronology_survey, [("ce",), ("ad",)]),
        "/api/chronology/links": (main.chronology_links, [()]),
        # Every article a link typed in the editor can go to.
        "/api/links/targets": (main.link_targets, [()]),
        "/api/search?q={}": (main.search_corpus,
                             [("eastmarch",), ("basilisk",), ("qqqqzz",)]),
        "/api/templates/{}/sidebar": (main.sidebar_choices, [(n,) for n in names]),
        # Whatever the last job left, which in a fresh process is nothing.
        "/api/publish/job": (main.publish_job, [()]),
        # Asked about people, since nobody else has a parent, and about one
        # who has none so the empty answer is checked too.
        "/api/images": (main.image_library, [()]),
        "/api/images/progress": (main.image_progress, [()]),
        # The parent links waiting for their articles to reach the site.
        "/api/lineage/pending": (main.pending_parents, [()]),
        # The cover chosen for each template, and how every article stands.
        "/api/covers": (main.covers_status, [()]),
        "/api/lineage?slug={}": (main.lineage,
                                 [(e.slug,) for e in entities.listing()
                                  if e.template.lower() == "person"][:12]),
    }
    # These read the live article, so they belong to a run with credentials and
    # a network rather than to this one: `selftest_live.py` checks them, and
    # also reports how much of each type a run actually reached. Naming them
    # here is what keeps a new endpoint from joining them silently.
    remote = {
        "/api/world",
        "/api/images/current",
        "/api/entities/{}/live",
        "/api/entities/{}/publish",
        "/api/entities/{}/pull",
        "/api/import",
        "/api/maps/pins",
        "/api/maps/types{}",
        "/api/todos",
        "/api/boards",
    }

    checked_urls = set()
    for url, (call, arguments) in local.items():
        wanted = [b for b in bindings if b.url == url and b.method == "GET"]
        if not wanted:
            check(f"{url} is still asked for", False, "no call site in api.ts")
            continue
        checked_urls.add(url)
        node = wanted[0].node
        problems: list[str] = []
        for args in arguments:
            try:
                answer = call(*args)
            except Exception as exc:                      # noqa: BLE001
                problems.append(f"{args}: {type(exc).__name__}: {exc}"[:80])
                continue
            for problem in api_contract.mismatches(answer, node, types):
                label = f"{args[0]}: " if args else ""
                problems.append(f"{label}{problem}")
        count = len(arguments)
        check(f"{url} answers as declared, {count} asked",
              not problems, "; ".join(dict.fromkeys(problems))[:150])

    # A GET the editor makes that nothing above covers, and that is not one of
    # the three that reach World Anvil, is unchecked without anybody deciding
    # it should be.
    gets = {b.url for b in bindings if b.method == "GET"}
    loose = sorted(gets - checked_urls - remote)
    check("every read the editor makes is accounted for", not loose,
          "unchecked: " + ", ".join(loose))
