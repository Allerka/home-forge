import { useCallback, useEffect, useState } from "react";
import type { Category, CategoryPlan, Entity } from "./api";
import {
  categoryPlan, createCategory, listCategories, listEntities, readable,
  refreshCategories, renameCategory, setCategoryRedirect,
} from "./api";

/**
 * The world's categories as a tree, and everything done to one.
 *
 * A category belongs to the world rather than to any article, so this is its
 * own page. Each action is a write to World Anvil, and a rename or a move also
 * rewrites every file filed below the category, since a path is how
 * frontmatter names one: the page reads what would change first and says how
 * many files before it touches them.
 */

/** Said when World Anvil stores a title other than the one sent. */
const ALTERED =
  ". World Anvil no longer allows parentheses in a category title, here or " +
  "in its own editor.";

type Action = "rename" | "move" | "opens" | "inside";

/** What a category change did, for the editor kept behind this page. `from`
 *  is empty for a category made, and both are empty after reading them all. */
export type CategoryChange = { from: string; to: string };

function under(path: string, other: string) {
  return other === path || other.startsWith(path + " / ");
}

const BOX =
  "w-full rounded border border-slate-300 bg-white px-1.5 py-1 text-xs outline-none focus:border-slate-500";
const GO =
  "rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50";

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
  const [shown, setShown] = useState<Set<string>>(new Set());
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [opens, setOpens] = useState("");
  const [plan, setPlan] = useState<CategoryPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);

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

  const paths = (categories ?? []).map((c) => c.path);
  const tracked = entities
    .filter((e) => e.wa_id)
    .sort((a, b) => a.title.localeCompare(b.title));
  const filed = (path: string) =>
    entities.filter((e) => e.category === path).sort((a, b) => a.title.localeCompare(b.title));
  // Files naming a path the site does not have: a slip, or a category that
  // still has to be made before they can go.
  const stray = entities.filter((e) => e.category && !paths.includes(e.category));

  function start(path: string, action: Action) {
    setOpen({ path, action });
    setError(null);
    setSaid(null);
    setPlan(null);
    setTitle("");
    const above = path.includes(" / ") ? path.slice(0, path.lastIndexOf(" / ")) : "";
    setParent(above);
    if (action === "opens") {
      const held = categories?.find((c) => c.path === path)?.redirect;
      const leaf = path.split(" / ").pop();
      setOpens(held?.id ?? tracked.find((e) => e.title === leaf)?.wa_id ?? "");
    }
  }

  function close() {
    setOpen(null);
    setPlan(null);
    setError(null);
  }

  async function act(work: () => Promise<{ said: string; change: CategoryChange }>) {
    setBusy(true);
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
      setBusy(false);
    }
  }

  const make = (inside: string) =>
    act(async () => {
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
    setBusy(true);
    setError(null);
    try {
      setPlan(await categoryPlan(path, action === "rename" ? title : "",
                                 action === "move" ? parent : null));
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  function apply(path: string, action: Action) {
    if (!plan) return;
    const verb = action === "move" ? "Move" : "Rename";
    if (!window.confirm(
      `${verb} ${plan.path} to ${plan.becomes} on World Anvil?\n\n` +
        `${plan.rewrites.length} file${plan.rewrites.length === 1 ? "" : "s"} ` +
        "will be rewritten to match, and committed.",
    )) {
      return;
    }
    void act(async () => {
      const result = await renameCategory(path, action === "rename" ? title : "",
                                          action === "move" ? parent : null);
      return {
        said:
          (result.asked && result.asked !== result.becomes
            ? `World Anvil stored it as “${result.becomes.split(" / ").pop()}”, ` +
              `not “${result.asked.split(" / ").pop()}”${ALTERED} `
            : "") +
          `${result.path} is now ${result.becomes}` +
          (result.rewritten?.length
            ? `, and ${result.rewritten.length} ${
                result.rewritten.length === 1 ? "file says" : "files say"} so` +
              (result.commit?.committed ? ` (${result.commit.sha})` : "")
            : "") + ".",
        change: { from: result.path, to: result.becomes },
      };
    });
  }

  const redirect = (path: string) =>
    act(async () => {
      const result = await setCategoryRedirect(path, opens);
      return {
        said: result.redirect
          ? `${result.path} now opens ${result.redirect.title}.`
          : `${result.path} opens its own page again.`,
        change: { from: "", to: "" },
      };
    });

  /** Pick up what was changed on the site: a rename made in World Anvil's
   *  own editor leaves every file filed there naming a path that is gone. */
  const reread = () =>
    act(async () => {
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

  /** The form for one action, under the row it belongs to. */
  function editor(path: string, action: Action) {
    const held = categories?.find((c) => c.path === path)?.redirect;
    return (
      <div className="my-1 max-w-xl rounded border border-slate-300 bg-white p-2 text-xs">
        {(action === "rename" || action === "inside") && (
          <label className="mb-2 block">
            <span className="mb-0.5 block text-slate-500">
              {action === "rename" ? "new title" : "title"}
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
              {paths.filter((p) => !under(path, p)).map((p) => (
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

  const LINK = "text-slate-500 underline hover:text-slate-800";

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Categories</h1>
        <p className="flex-1 text-xs text-slate-500">
          how World Anvil files the world's articles · every change here is made there
        </p>
        <button
          onClick={() => start("", "inside")}
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100"
        >
          New top-level category
        </button>
        <button
          onClick={() => void reread()}
          disabled={busy}
          title="Pick up categories made, renamed or moved on World Anvil itself"
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
        >
          Read again
        </button>
        <button onClick={onClose} className="text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>

      {said && <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-900">{said}</p>}
      {error && !open && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto px-6 py-4 text-sm">
        {!categories && !error && <p className="text-slate-400">Reading…</p>}

        {stray.length > 0 && (
          <p className="mb-3 rounded bg-amber-50 px-2 py-1 text-xs text-amber-900">
            Filed under a path World Anvil does not have:{" "}
            {stray.map((e) => `${e.title} (${e.category})`).join(", ")}
          </p>
        )}

        {open?.path === "" && editor("", "inside")}

        <ul>
          {(categories ?? []).map((c) => {
            const depth = c.path.split(" / ").length - 1;
            const here = filed(c.path);
            const inside = paths.some((p) => p !== c.path && under(c.path, p));
            return (
              <li key={c.id} style={{ paddingLeft: depth * 20 }} className="py-0.5">
                <div className="flex flex-wrap items-baseline gap-x-3">
                  <span className="font-medium">{c.title}</span>
                  <button
                    onClick={() => {
                      const next = new Set(shown);
                      if (next.has(c.path)) next.delete(c.path);
                      else next.add(c.path);
                      setShown(next);
                    }}
                    disabled={here.length === 0}
                    className="text-xs text-slate-500 disabled:text-slate-300"
                  >
                    {here.length === 0
                      ? inside ? "no articles of its own" : "empty"
                      : `${here.length} article${here.length === 1 ? "" : "s"}`}
                  </button>
                  {c.redirect && (
                    <span className="text-xs text-emerald-800">opens {c.redirect.title}</span>
                  )}
                  <span className="flex gap-2 text-xs">
                    <button onClick={() => start(c.path, "rename")} className={LINK}>rename</button>
                    <button onClick={() => start(c.path, "move")} className={LINK}>move</button>
                    <button onClick={() => start(c.path, "opens")} className={LINK}>
                      open an article
                    </button>
                    <button onClick={() => start(c.path, "inside")} className={LINK}>
                      new inside
                    </button>
                  </span>
                </div>
                {shown.has(c.path) && here.length > 0 && (
                  <ul className="mb-1 ml-4 text-xs">
                    {here.map((e) => (
                      <li key={e.slug}>
                        <button onClick={() => onOpen(e.slug)} className="text-slate-700 hover:underline">
                          {e.title}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                {open?.path === c.path && editor(c.path, open.action)}
              </li>
            );
          })}
        </ul>

        <p className="pt-4 text-[11px] text-slate-400">
          Deleting a category is done on World Anvil itself; nothing here deletes.
          A category made here arrives private.
        </p>
      </div>
    </div>
  );
}
