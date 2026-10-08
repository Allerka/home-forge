import { useCallback, useEffect, useMemo, useState } from "react";
import type { DragEvent } from "react";
import type { Category, CategoryPlan, Entity } from "./api";
import {
  categoryPlan, createCategory, deleteCategory, listCategories, listEntities, pushCategory,
  readable, refreshCategories, renameCategory, saveFrontmatter, setCategoryRedirect,
  setCategoryState,
} from "./api";
import { useStored } from "./prefs";

/**
 * The world's categories as a tree, and everything done to one.
 *
 * A category belongs to the world rather than to any article, so this is its
 * own page. Each action is a write to World Anvil, and a rename or a move also
 * rewrites every file filed below the category, since a path is how
 * frontmatter names one: the page reads what would change first and says how
 * many files before it touches them. Dragging is another way to ask for the
 * same move, and asks the same question before it goes.
 */

/** Said when World Anvil stores a title other than the one sent. */
const ALTERED =
  ". World Anvil no longer allows parentheses in a category title, here or " +
  "in its own editor.";

type Action = "rename" | "move" | "opens" | "inside" | "visibility";
type Sort = "name" | "size";

/** What a category change did, for the editor kept behind this page. `from`
 *  is empty for a category made, and both are empty after reading them all. */
export type CategoryChange = { from: string; to: string };

/** One category in the tree, with what is filed in it and below it. */
type Branch = { cat: Category; children: Branch[]; own: Entity[]; total: number };

/** What is being dragged: a category by its path, or an article. */
type Dragged =
  | { kind: "category"; path: string }
  | { kind: "article"; slug: string; title: string; from: string; tracked: boolean };

function under(path: string, other: string) {
  return other === path || other.startsWith(path + " / ");
}

function parentOf(path: string) {
  const at = path.lastIndexOf(" / ");
  return at === -1 ? "" : path.slice(0, at);
}

const byName = (a: string, b: string) =>
  a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });

/** The categories as a tree, siblings in the chosen order. */
function build(categories: Category[], entities: Entity[], sort: Sort): Branch[] {
  const filed = new Map<string, Entity[]>();
  for (const e of entities) {
    if (!e.category) continue;
    filed.set(e.category, [...(filed.get(e.category) ?? []), e]);
  }
  const nodes = new Map<string, Branch>();
  for (const cat of categories) {
    const own = (filed.get(cat.path) ?? []).sort((a, b) => byName(a.title, b.title));
    nodes.set(cat.path, { cat, children: [], own, total: 0 });
  }
  const roots: Branch[] = [];
  for (const node of nodes.values()) {
    const above = nodes.get(parentOf(node.cat.path));
    (above ? above.children : roots).push(node);
  }
  const tally = (n: Branch): number =>
    (n.total = n.own.length + n.children.reduce((sum, c) => sum + tally(c), 0));
  roots.forEach(tally);
  const order = (list: Branch[]) => {
    list.sort(sort === "size"
      ? (a, b) => b.total - a.total || byName(a.cat.title, b.cat.title)
      : (a, b) => byName(a.cat.title, b.cat.title));
    list.forEach((n) => order(n.children));
  };
  order(roots);
  return roots;
}

const BOX =
  "w-full rounded border border-slate-300 bg-white px-1.5 py-1 text-xs outline-none focus:border-slate-500";
const GO =
  "rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50";
const TOOL =
  "rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50";
const ACTION =
  "rounded border border-transparent px-1.5 py-0.5 text-slate-500 hover:border-slate-300 hover:bg-white hover:text-slate-900";

export default function CategoriesPage({
  onClose,
  onOpen,
  onChanged,
}: {
  onClose: () => void;
  /** Open an article in the editor. */
  onOpen: (slug: string) => void;
  onChanged: (change: CategoryChange) => void;
}) {
  const [categories, setCategories] = useState<Category[] | null>(null);
  const [entities, setEntities] = useState<Entity[]>([]);
  const [open, setOpen] = useState<{ path: string; action: Action } | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [opens, setOpens] = useState("");
  const [visibility, setVisibility] = useState<"public" | "private">("public");
  const [alsoInside, setAlsoInside] = useState(true);
  const [plan, setPlan] = useState<CategoryPlan | null>(null);
  // What is being done on World Anvil, said while it happens: a move took
  // half a minute once and the page showed nothing, so it read as failed.
  const [doing, setDoing] = useState<string | null>(null);
  const busy = doing !== null;
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [dragged, setDragged] = useState<Dragged | null>(null);
  const [over, setOver] = useState<string | null>(null);
  // How the tree is looked at, kept across reloads.
  const [collapsed, setCollapsed] = useStored<string[]>("categories.collapsed", []);
  const [showArticles, setShowArticles] = useStored<boolean>("categories.articles", false);
  const [sort, setSort] = useStored<Sort>("categories.sort", "name");

  const load = useCallback(async () => {
    const [cats, listed] = await Promise.all([listCategories(), listEntities()]);
    setCategories(cats.categories);
    setEntities(listed.entities);
  }, []);

  useEffect(() => {
    Promise.all([listCategories(), listEntities()])
      .then(([cats, listed]) => {
        setCategories(cats.categories);
        setEntities(listed.entities);
      })
      .catch((e) => setError(readable(e)));
  }, []);

  const tree = useMemo(
    () => build(categories ?? [], entities, sort === "size" ? "size" : "name"),
    [categories, entities, sort],
  );
  const paths = (categories ?? []).map((c) => c.path);
  const folded = new Set(collapsed);
  const tracked = entities
    .filter((e) => e.wa_id)
    .sort((a, b) => byName(a.title, b.title));
  // Files naming a path the site does not have: a slip, or a category that
  // still has to be made before they can go.
  const stray = entities.filter((e) => e.category && !paths.includes(e.category));

  function fold(path: string) {
    setCollapsed(folded.has(path)
      ? collapsed.filter((p) => p !== path)
      : [...collapsed, path]);
  }

  function start(path: string, action: Action) {
    setOpen({ path, action });
    setSelected(path || null);
    setError(null);
    setSaid(null);
    setPlan(null);
    setTitle("");
    setParent(parentOf(path));
    if (action === "opens") {
      const held = categories?.find((c) => c.path === path)?.redirect;
      const leaf = path.split(" / ").pop();
      setOpens(held?.id ?? tracked.find((e) => e.title === leaf)?.wa_id ?? "");
    }
    if (action === "visibility") {
      const held = categories?.find((c) => c.path === path)?.state;
      setVisibility(held === "public" ? "private" : "public");
      setAlsoInside(true);
    }
    // A new category inside a folded one would be made out of sight.
    if (action === "inside" && folded.has(path)) fold(path);
  }

  function close() {
    setOpen(null);
    setPlan(null);
    setError(null);
  }

  async function act(
    what: string,
    work: () => Promise<{ said: string; change: CategoryChange }>,
  ) {
    setDoing(what);
    setError(null);
    try {
      const done = await work();
      setSaid(done.said);
      setOpen(null);
      setPlan(null);
      await load();
      onChanged(done.change);
    } catch (e) {
      setError(readable(e));
    } finally {
      setDoing(null);
    }
  }

  const make = (inside: string) =>
    act(`Making ${inside ? `${inside} / ` : ""}${title.trim()} on World Anvil…`, async () => {
      const made = await createCategory(title, inside);
      return {
        said:
          (made.asked && made.title !== made.asked
            ? `World Anvil stored it as “${made.title}”, not “${made.asked}”` +
              `${ALTERED} Made ${made.path}.`
            : `Made ${made.path}.`) + " It is private until you publish it on World Anvil.",
        change: { from: "", to: made.path },
      };
    });

  async function look(path: string, action: Action) {
    setDoing(`Working out what this would change…`);
    setError(null);
    try {
      setPlan(await categoryPlan(path, action === "rename" ? title : "",
                                 action === "move" ? parent : null));
    } catch (e) {
      setError(readable(e));
    } finally {
      setDoing(null);
    }
  }

  function changed(result: CategoryPlan): { said: string; change: CategoryChange } {
    const files = result.rewritten?.length ?? 0;
    return {
      said:
        (result.asked && result.asked !== result.becomes
          ? `World Anvil stored it as “${result.becomes.split(" / ").pop()}”, ` +
            `not “${result.asked.split(" / ").pop()}”${ALTERED} `
          : "") +
        `${result.path} is now ${result.becomes}` +
        (files
          ? `, and ${files} ${files === 1 ? "file says" : "files say"} so` +
            (result.commit?.committed ? ` (${result.commit.sha})` : "")
          : "") + ".",
      change: { from: result.path, to: result.becomes },
    };
  }

  /** The question every rename and move asks, carrying the count of files. */
  function agreed(verb: string, planned: CategoryPlan) {
    return window.confirm(
      `${verb} ${planned.path} to ${planned.becomes} on World Anvil?\n\n` +
        `${planned.rewrites.length} file${planned.rewrites.length === 1 ? "" : "s"} ` +
        "will be rewritten to match, and committed.",
    );
  }

  function apply(path: string, action: Action) {
    if (!plan || !agreed(action === "move" ? "Move" : "Rename", plan)) return;
    const becomes = plan.becomes;
    void act(`${action === "move" ? "Moving" : "Renaming"} ${path} to ${becomes} on World Anvil…`, async () =>
      changed(await renameCategory(path, action === "rename" ? title : "",
                                   action === "move" ? parent : null)));
  }

  /** Only offered for a category that is unpublished and holds nothing; the
   *  backend checks both against World Anvil before it sends anything. */
  function remove(path: string) {
    if (!window.confirm(
      `Delete ${path} from World Anvil?\n\n` +
        "It is unpublished and holds nothing. This cannot be undone.",
    )) {
      return;
    }
    void act(`Deleting ${path} from World Anvil…`, async () => {
      const done = await deleteCategory(path);
      return {
        said: done.already ? `${path} was already gone from World Anvil.` : `Deleted ${path}.`,
        change: { from: "", to: "" },
      };
    });
  }

  const redirect = (path: string) =>
    act(`Setting what ${path} opens on World Anvil…`, async () => {
      const result = await setCategoryRedirect(path, opens);
      return {
        said: result.redirect
          ? `${result.path} now opens ${result.redirect.title}.`
          : `${result.path} opens its own page again.`,
        change: { from: "", to: "" },
      };
    });

  const publish = (path: string) =>
    act(`Making ${path} ${visibility} on World Anvil…`, async () => {
      const done = await setCategoryState(path, visibility, alsoInside);
      const n = done.changed.length;
      return {
        said: n === 0
          ? `${path} was already ${visibility}.`
          : n === 1
            ? `${done.changed[0]} is now ${visibility}.`
            : `${n} categories are now ${visibility}: ${done.changed.join(", ")}.`,
        change: { from: "", to: "" },
      };
    });

  /** Pick up what was changed on the site: a rename made in World Anvil's
   *  own editor leaves every file filed there naming a path that is gone. */
  const reread = () =>
    act("Reading every category from World Anvil, which takes a little while…", async () => {
      const found = await refreshCategories();
      const words = [`Read ${found.categories} categories.`];
      for (const r of found.renamed) words.push(`${r.from} is now ${r.to}.`);
      if (found.added.length) words.push(`New: ${found.added.join(", ")}.`);
      if (found.gone.length) words.push(`No longer there: ${found.gone.join(", ")}.`);
      if (found.rewritten.length) {
        words.push(
          `${found.rewritten.length} file${found.rewritten.length === 1 ? "" : "s"} ` +
          `moved with ${found.renamed.length === 1 ? "it" : "them"}` +
          (found.commit?.committed ? ` (${found.commit.sha}).` : "."));
      }
      return { said: words.join(" "), change: { from: "", to: "" } };
    });

  // ---- dragging -------------------------------------------------------------

  /** Whether what is being dragged may land on `target`; "" is the top level. */
  function takes(target: string, what = dragged): boolean {
    if (!what || busy) return false;
    if (what.kind === "category") {
      return !under(what.path, target) && parentOf(what.path) !== target;
    }
    return target !== "" && target !== what.from;
  }

  function lift(e: DragEvent, what: Dragged) {
    e.stopPropagation();
    e.dataTransfer.effectAllowed = "move";
    // Some browsers start no drag without data on it.
    e.dataTransfer.setData("text/plain", what.kind === "category" ? what.path : what.slug);
    setDragged(what);
    setOpen(null);
  }

  function drop() {
    setDragged(null);
    setOver(null);
  }

  /** Handlers for anything a drag can land on. */
  function target(path: string) {
    return {
      onDragOver: (e: DragEvent) => {
        if (!takes(path)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        if (over !== path) setOver(path);
      },
      onDragLeave: (e: DragEvent) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null) && over === path) {
          setOver(null);
        }
      },
      onDrop: (e: DragEvent) => {
        e.preventDefault();
        const what = dragged;
        drop();
        if (what && takes(path, what)) void land(what, path);
      },
    };
  }

  async function land(what: Dragged, into: string) {
    if (what.kind === "category") {
      setDoing(`Working out what moving ${what.path} would change…`);
      setError(null);
      let planned: CategoryPlan;
      try {
        planned = await categoryPlan(what.path, "", into);
      } catch (e) {
        setError(readable(e));
        setDoing(null);
        return;
      }
      setDoing(null);
      if (!planned.moves || !agreed("Move", planned)) return;
      await act(`Moving ${what.path} to ${planned.becomes} on World Anvil…`,
                async () => changed(await renameCategory(what.path, "", into)));
      return;
    }
    if (!window.confirm(
      `File ${what.title} under ${into}?\n\nThis saves its file` +
        (what.tracked ? " and moves it on World Anvil." : ". It is not on World Anvil yet."),
    )) {
      return;
    }
    await act(`Filing ${what.title} under ${into}…`, async () => {
      await saveFrontmatter(what.slug, { wa_category: into });
      if (!what.tracked) {
        return { said: `Filed ${what.title} under ${into}.`, change: { from: "", to: "" } };
      }
      let note: string;
      try {
        const moved = await pushCategory(what.slug);
        note = moved.verified === false
          ? " World Anvil answered and did not keep the move; the Publish page will send it again."
          : " World Anvil has it there too.";
      } catch (e) {
        note = ` The file says so; moving it on World Anvil did not go (${readable(e)}), ` +
          "and the Publish page will send it.";
      }
      return { said: `Filed ${what.title} under ${into}.${note}`, change: { from: "", to: "" } };
    });
  }

  // ---- drawing --------------------------------------------------------------

  /** The form for one action, under the row it belongs to. */
  function editor(path: string, action: Action) {
    const held = categories?.find((c) => c.path === path)?.redirect;
    return (
      <div className="my-1 ml-6 max-w-xl rounded-md border border-slate-300 bg-white p-3 text-xs shadow-sm">
        {(action === "rename" || action === "inside") && (
          <label className="mb-2 block">
            <span className="mb-0.5 block text-slate-500">
              {action === "rename" ? "new title" : `title of the new category${path ? ` inside ${path}` : ""}`}
            </span>
            <input
              autoFocus
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                setPlan(null);
              }}
              placeholder={action === "rename" ? path.split(" / ").pop() : ""}
              className={BOX}
            />
          </label>
        )}

        {action === "move" && (
          <label className="mb-2 block">
            <span className="mb-0.5 block text-slate-500">file it inside</span>
            <select
              value={parent}
              onChange={(e) => {
                setParent(e.target.value);
                setPlan(null);
              }}
              className={BOX}
            >
              <option value="">(top level)</option>
              {[...paths].sort(byName).filter((p) => !under(path, p)).map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </label>
        )}

        {action === "opens" && (
          <label className="mb-2 block">
            <span className="mb-0.5 block text-slate-500">
              opens{" "}
              <span className="text-slate-400">· what is filed in it stays filed there</span>
            </span>
            <select value={opens} onChange={(e) => setOpens(e.target.value)} className={BOX}>
              <option value="">(its own page)</option>
              {tracked.map((e) => (
                <option key={e.wa_id!} value={e.wa_id!}>{e.title}</option>
              ))}
            </select>
          </label>
        )}

        {action === "visibility" && (() => {
          const below = (categories ?? []).filter((c) => under(path, c.path) && c.path !== path);
          const differ = below.filter((c) => c.state !== visibility).length;
          return (
            <div className="mb-2">
              <label className="mb-2 block">
                <span className="mb-0.5 block text-slate-500">
                  on World Anvil{" "}
                  <span className="text-slate-400">
                    · a public article in a private category is missing from the
                    table of contents for a reader who is not signed in
                  </span>
                </span>
                <select
                  value={visibility}
                  onChange={(e) => setVisibility(e.target.value as "public" | "private")}
                  className={BOX}
                >
                  <option value="public">public</option>
                  <option value="private">private</option>
                </select>
              </label>
              {below.length > 0 && (
                <label className="flex items-center gap-1.5 text-slate-600">
                  <input
                    type="checkbox"
                    checked={alsoInside}
                    onChange={(e) => setAlsoInside(e.target.checked)}
                  />
                  and the {below.length} categor{below.length === 1 ? "y" : "ies"} inside it
                  {differ > 0 && ` (${differ} not ${visibility} yet)`}
                </label>
              )}
            </div>
          );
        })()}

        {plan && (
          <div className="mb-2 rounded border border-slate-200 bg-slate-50 p-2">
            {plan.moves ? (
              <>
                <p className="text-slate-700">
                  <span className="font-mono">{plan.path}</span> becomes{" "}
                  <span className="font-mono">{plan.becomes}</span>.
                </p>
                <p className="mt-1 text-slate-600">
                  {plan.rewrites.length === 0
                    ? "No article is filed there, so nothing local changes."
                    : `${plan.rewrites.length} file${plan.rewrites.length === 1 ? "" : "s"} ` +
                      "name it and will be rewritten to match, then committed."}
                  {plan.descendants.length > 0 &&
                    (plan.descendants.length === 1
                      ? " 1 category filed inside it moves with it."
                      : ` ${plan.descendants.length} categories filed inside it move with it.`)}
                </p>
              </>
            ) : (
              <p className="text-slate-600">That is where it is already.</p>
            )}
          </div>
        )}

        {error && <p className="mb-2 text-red-700">{error}</p>}

        <div className="flex items-center gap-2">
          {action === "inside" && (
            <button onClick={() => void make(path)} disabled={busy || !title.trim()} className={GO}>
              {busy ? "Making…" : "Make it"}
            </button>
          )}
          {action === "visibility" && (
            <button onClick={() => void publish(path)} disabled={busy} className={GO}>
              {busy ? "Setting…" : `Make it ${visibility}`}
            </button>
          )}
          {action === "opens" && (
            <button
              onClick={() => void redirect(path)}
              disabled={busy || opens === (held?.id ?? "")}
              className={GO}
            >
              {busy ? "Setting…" : "Set it"}
            </button>
          )}
          {(action === "rename" || action === "move") && (plan?.moves ? (
            <button
              onClick={() => apply(path, action)}
              disabled={busy}
              className="rounded bg-amber-700 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy
                ? "Working…"
                : `${action === "move" ? "Move" : "Rename"}, and rewrite ${plan.rewrites.length}`}
            </button>
          ) : (
            <button
              onClick={() => void look(path, action)}
              disabled={busy || (action === "rename" && !title.trim())}
              className={GO}
            >
              {busy ? "Checking…" : "What would change?"}
            </button>
          ))}
          <button onClick={close} className="text-slate-500 underline">cancel</button>
        </div>
      </div>
    );
  }

  function articleRow(e: Entity, from: string) {
    const what: Dragged = { kind: "article", slug: e.slug, title: e.title, from,
                            tracked: Boolean(e.wa_id) };
    const lifted = dragged?.kind === "article" && dragged.slug === e.slug;
    return (
      <li
        key={e.slug}
        draggable={!busy}
        onDragStart={(ev) => lift(ev, what)}
        onDragEnd={drop}
        className={`flex items-center gap-2 rounded px-2 py-0.5 hover:bg-slate-50 ${
          lifted ? "opacity-40" : ""}`}
      >
        <span aria-hidden className="text-slate-300">▪</span>
        <button
          onClick={() => onOpen(e.slug)}
          className="cursor-grab truncate text-left text-xs text-slate-600 hover:text-slate-900 hover:underline"
        >
          {e.title}
        </button>
        {!e.wa_id && <span className="text-[11px] text-slate-400">local only</span>}
      </li>
    );
  }

  function row(node: Branch) {
    const { cat, children, own, total } = node;
    const hasInside = children.length > 0 || (showArticles && own.length > 0);
    const isFolded = folded.has(cat.path);
    const lifted = dragged?.kind === "category" && dragged.path === cat.path;
    const lit = over === cat.path;
    const active = selected === cat.path || open?.path === cat.path;
    return (
      <li key={cat.id}>
        <div
          draggable={!busy}
          onDragStart={(e) => lift(e, { kind: "category", path: cat.path })}
          onDragEnd={drop}
          {...target(cat.path)}
          onClick={() => setSelected(cat.path)}
          className={`group flex cursor-grab items-center gap-2 rounded-md px-2 py-1.5 ${
            lit ? "bg-sky-50 ring-2 ring-sky-400"
              : active ? "bg-slate-100"
              : "hover:bg-slate-50"} ${lifted ? "opacity-40" : ""}`}
        >
          {hasInside ? (
            <button
              onClick={(e) => {
                e.stopPropagation();
                fold(cat.path);
              }}
              aria-expanded={!isFolded}
              aria-label={`${isFolded ? "unfold" : "fold"} ${cat.title}`}
              className="flex h-4 w-4 shrink-0 items-center justify-center rounded text-[10px] text-slate-400 hover:bg-slate-200 hover:text-slate-700"
            >
              {isFolded ? "▶" : "▼"}
            </button>
          ) : (
            <span className="h-4 w-4 shrink-0" />
          )}
          <span className="truncate font-medium text-slate-800">{cat.title}</span>
          {total === 0 ? (
            <span className="text-[11px] italic text-slate-400">empty</span>
          ) : (
            <>
              {own.length > 0 && (
                <span
                  title={`${own.length} article${own.length === 1 ? "" : "s"} filed here`}
                  className="shrink-0 rounded-full bg-slate-100 px-1.5 text-[11px] tabular-nums text-slate-600"
                >
                  {own.length}
                </span>
              )}
              {total > own.length && (
                <span className="shrink-0 text-[11px] tabular-nums text-slate-400">
                  {own.length > 0 && "· "}{total} in all
                </span>
              )}
            </>
          )}
          {cat.redirect && (
            <span className="shrink-0 rounded-full bg-emerald-50 px-1.5 text-[11px] text-emerald-800">
              opens {cat.redirect.title}
            </span>
          )}
          {cat.state === "private" && (() => {
            // Public articles a signed-out reader cannot reach from the
            // contents, which is what a private category costs.
            const hidden = own.filter((e) => e.wa_state === "public").length;
            return (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  start(cat.path, "visibility");
                }}
                title={"Private on World Anvil: not published" + (hidden
                  ? `. ${hidden} public article${hidden === 1 ? " is" : "s are"} filed here, and ` +
                    "missing from the contents for a reader who is not signed in"
                  : "")}
                className={`shrink-0 rounded-full border px-1.5 text-[11px] ${hidden
                  ? "border-amber-400 text-amber-800" : "border-slate-300 text-slate-500"}`}
              >
                unpublished{hidden > 0 && ` · hides ${hidden}`}
              </button>
            );
          })()}
          <span
            className={`ml-auto flex shrink-0 gap-0.5 text-[11px] ${
              active ? "" : "opacity-0 focus-within:opacity-100 group-hover:opacity-100"}`}
          >
            <button onClick={() => start(cat.path, "rename")} className={ACTION}>rename</button>
            <button onClick={() => start(cat.path, "move")} className={ACTION}>move</button>
            <button onClick={() => start(cat.path, "opens")} className={ACTION}>
              open an article
            </button>
            <button onClick={() => start(cat.path, "visibility")} className={ACTION}>
              {cat.state === "public" ? "make private" : "make public"}
            </button>
            <button onClick={() => start(cat.path, "inside")} className={ACTION}>
              new inside
            </button>
            {/* A category read before its state was recorded has none here;
                World Anvil is asked before anything is deleted. */}
            {total === 0 && children.length === 0 && cat.state !== "public" && (
              <button
                onClick={() => remove(cat.path)}
                disabled={busy}
                title="Unpublished and empty, so it can be deleted here"
                className="rounded border border-transparent px-1.5 py-0.5 text-red-700 hover:border-red-300 hover:bg-white disabled:opacity-50"
              >
                delete
              </button>
            )}
          </span>
        </div>

        {open?.path === cat.path && editor(cat.path, open.action)}

        {hasInside && !isFolded && (
          <ul className="ml-[15px] border-l border-slate-200 pl-2">
            {/* Its own articles first, so they sit under the row they belong
                to rather than below every category inside it. */}
            {showArticles && own.map((e) => articleRow(e, cat.path))}
            {children.map(row)}
          </ul>
        )}
      </li>
    );
  }

  const everyFoldable = (categories ?? [])
    .filter((c) => paths.some((p) => p !== c.path && under(c.path, p)) ||
                   (showArticles && entities.some((e) => e.category === c.path)))
    .map((c) => c.path);
  const topLevelOpen = dragged?.kind === "category" && parentOf(dragged.path) !== "";

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Categories</h1>
        <p className="flex-1 text-xs text-slate-500">
          how World Anvil files the world's articles · every change here is made there
        </p>
        <button onClick={() => start("", "inside")} className={TOOL}>
          New top-level category
        </button>
        <button
          onClick={() => void reread()}
          disabled={busy}
          title="Pick up categories made, renamed or moved on World Anvil itself"
          className={TOOL}
        >
          Read again
        </button>
        <button onClick={onClose} className="text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-slate-100 bg-slate-50 px-6 py-2 text-xs text-slate-600">
        <label className="flex items-center gap-1.5">
          sort
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as Sort)}
            className="rounded border border-slate-300 bg-white px-1 py-0.5"
          >
            <option value="name">A to Z</option>
            <option value="size">most articles first</option>
          </select>
        </label>
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={showArticles}
            onChange={(e) => setShowArticles(e.target.checked)}
          />
          show articles
        </label>
        <button onClick={() => setCollapsed([])} className="underline hover:text-slate-900">
          unfold all
        </button>
        <button
          onClick={() => setCollapsed(everyFoldable)}
          className="underline hover:text-slate-900"
        >
          fold all
        </button>
        <span className="ml-auto text-slate-400">
          drag a category or an article onto another category to move it there
        </span>
      </div>

      {doing && (
        <p role="status" className="flex items-center gap-2 bg-sky-50 px-6 py-2 text-xs text-sky-900">
          <span aria-hidden className="h-2 w-2 animate-pulse rounded-full bg-sky-500" />
          {doing}
        </p>
      )}
      {said && !doing && (
        <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-900">{said}</p>
      )}
      {error && !open && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto px-4 py-3 text-sm">
        {!categories && !error && <p className="px-2 text-slate-400">Reading…</p>}

        {stray.length > 0 && (
          <p className="mx-2 mb-3 rounded bg-amber-50 px-2 py-1 text-xs text-amber-900">
            Filed under a path World Anvil does not have:{" "}
            {stray.map((e) => `${e.title} (${e.category})`).join(", ")}
          </p>
        )}

        {open?.path === "" && editor("", "inside")}

        {topLevelOpen && (
          <div
            {...target("")}
            className={`mx-2 mb-2 rounded-md border-2 border-dashed px-3 py-2 text-xs ${
              over === "" ? "border-sky-400 bg-sky-50 text-sky-800"
                : "border-slate-300 text-slate-500"}`}
          >
            Drop here to make it a top-level category
          </div>
        )}

        <ul className="max-w-4xl space-y-0.5">{tree.map(row)}</ul>

        <p className="px-2 pt-6 text-[11px] text-slate-400">
          A category made here arrives unpublished. Only an unpublished, empty
          category can be deleted here; anything else is deleted on World Anvil
          itself.
        </p>
      </div>
    </div>
  );
}
