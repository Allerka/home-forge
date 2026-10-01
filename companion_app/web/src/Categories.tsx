import { useState } from "react";
import type { CategoryPlan, CategoryRedirect } from "./api";
import {
  categoryPlan, createCategory, listEntities, readable, refreshCategories,
  renameCategory, setCategoryRedirect,
} from "./api";

/**
 * Making a category, and renaming or moving one.
 *
 * A category belongs to the world rather than to the article open in front of
 * it, which is why this asks before doing anything and says what it will touch.
 * A path is how frontmatter names a category, so renaming one on the site alone
 * would leave every article below it filed somewhere that no longer exists: the
 * rename rewrites those files in the same act, and says how many first.
 */
/** Said when World Anvil stores a title other than the one sent. */
const ALTERED =
  ". World Anvil no longer allows parentheses in a category title, here or " +
  "in its own editor.";

export default function Categories({
  paths,
  redirects = {},
  onChanged,
}: {
  paths: string[];
  /** The article each category opens in place of its own page, by path. */
  redirects?: Record<string, CategoryRedirect | null | undefined>;
  /** Called after a change, so the picker and the article list catch up.
   *  Says what moved: `from` is empty for a category just made, and there is
   *  no change named after reading them all again. */
  onChanged: (change?: { from: string; to: string }) => void;
}) {
  const [mode, setMode] = useState<"none" | "new" | "rename" | "opens">("none");
  const [articles, setArticles] = useState<{ id: string; title: string }[] | null>(null);
  const [opens, setOpens] = useState("");
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [source, setSource] = useState("");
  const [moving, setMoving] = useState(false);
  const [plan, setPlan] = useState<CategoryPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  function open(next: "new" | "rename" | "opens") {
    setMode(next);
    setError(null);
    setDone(null);
    setPlan(null);
    setTitle("");
    setParent("");
    setMoving(false);
    setSource(next === "new" ? "" : paths[0] ?? "");
    if (next === "opens") {
      listEntities()
        .then((r) => {
          const tracked = r.entities
            .filter((e) => e.wa_id)
            .map((e) => ({ id: e.wa_id as string, title: e.title }))
            .sort((a, b) => a.title.localeCompare(b.title));
          setArticles(tracked);
          setOpens(likely(paths[0] ?? "", tracked));
        })
        .catch((e) => setError(readable(e)));
    }
  }

  /** What a category opens now, or else the article sharing its title, which
   *  is nearly always the one wanted: Eastland for the Eastland category. */
  function likely(path: string, list = articles ?? []) {
    const held = redirects[path];
    if (held) return held.id;
    const title = path.split(" / ").pop();
    return list.find((a) => a.title === title)?.id ?? "";
  }

  async function redirect() {
    setBusy(true);
    setError(null);
    try {
      const result = await setCategoryRedirect(source, opens);
      setDone(
        result.redirect
          ? `${result.path} now opens ${result.redirect.title}.`
          : `${result.path} opens its own page again.`,
      );
      setMode("none");
      onChanged();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  function close() {
    setMode("none");
    setPlan(null);
    setError(null);
  }

  async function make() {
    setBusy(true);
    setError(null);
    try {
      const made = await createCategory(title, parent);
      setDone(
        (made.asked && made.title !== made.asked
          ? `World Anvil stored it as “${made.title}”, not “${made.asked}”` +
            `${ALTERED} Made ${made.path}.`
          : `Made ${made.path}.`) +
        " It is private until you publish it on World Anvil.");
      setMode("none");
      onChanged({ from: "", to: made.path });
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  /** Pick up what was changed on the site: a rename made in World Anvil's
   *  own editor leaves every file filed there naming a path that is gone. */
  async function reread() {
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const found = await refreshCategories();
      const said = [`Read ${found.categories} categories.`];
      for (const r of found.renamed) said.push(`${r.from} is now ${r.to}.`);
      if (found.added.length) said.push(`New: ${found.added.join(", ")}.`);
      if (found.gone.length) said.push(`No longer there: ${found.gone.join(", ")}.`);
      if (found.rewritten.length) {
        said.push(
          `${found.rewritten.length} file${found.rewritten.length === 1 ? "" : "s"} ` +
          `moved with ${found.renamed.length === 1 ? "it" : "them"}` +
          (found.commit?.committed ? ` (${found.commit.sha}).` : "."));
      }
      setDone(said.join(" "));
      onChanged();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  async function look() {
    setBusy(true);
    setError(null);
    try {
      setPlan(await categoryPlan(source, title, moving ? parent : null));
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  async function apply() {
    if (
      !plan ||
      !window.confirm(
        `Rename ${plan.path} to ${plan.becomes} on World Anvil?\n\n` +
          `${plan.rewrites.length} file${plan.rewrites.length === 1 ? "" : "s"} ` +
          "will be rewritten to match, and committed.",
      )
    ) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const result = await renameCategory(source, title, moving ? parent : null);
      setDone(
        (result.asked && result.asked !== result.becomes
          ? `World Anvil stored it as “${result.becomes.split(" / ").pop()}”, ` +
            `not “${result.asked.split(" / ").pop()}”${ALTERED} `
          : "") +
        `${result.path} is now ${result.becomes}` +
          (result.rewritten?.length
            ? `, and ${result.rewritten.length} file${
                result.rewritten.length === 1 ? "" : "s"
              } say so` +
              (result.commit?.committed ? ` (${result.commit.sha})` : "")
            : "") +
          ".",
      );
      setMode("none");
      setPlan(null);
      onChanged({ from: result.path, to: result.becomes });
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  const BOX =
    "w-full rounded border border-slate-300 bg-white px-1.5 py-1 text-xs outline-none focus:border-slate-500";

  return (
    <div className="mt-1 text-[11px]">
      {mode === "none" && (
        <div className="flex items-center gap-2">
          <button onClick={() => open("new")} className="text-slate-500 underline">
            new category
          </button>
          <button onClick={() => open("rename")} className="text-slate-500 underline">
            rename one
          </button>
          <button
            onClick={() => open("opens")}
            title="Make a category open an article in place of its own page"
            className="text-slate-500 underline"
          >
            open an article
          </button>
          <button
            onClick={() => void reread()}
            disabled={busy}
            title="Pick up categories made or renamed on World Anvil itself"
            className="text-slate-500 underline disabled:opacity-50"
          >
            {busy ? "reading…" : "read again"}
          </button>
          {error && <span className="text-red-700">{error}</span>}
          {done && <span className="text-emerald-800">{done}</span>}
        </div>
      )}

      {mode !== "none" && (
        <div className="rounded border border-slate-300 bg-white p-2">
          <div className="mb-2 flex items-baseline gap-2">
            <strong className="text-slate-700">
              {mode === "new"
                ? "New category"
                : mode === "rename"
                  ? "Rename or move a category"
                  : "What a category opens"}
            </strong>
            <span className="text-slate-400">on World Anvil, for the whole world</span>
            <button onClick={close} className="ml-auto text-slate-500 underline">
              close
            </button>
          </div>

          {mode !== "new" && (
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">which one</span>
              <select
                value={source}
                onChange={(e) => {
                  setSource(e.target.value);
                  setPlan(null);
                  if (mode === "opens") setOpens(likely(e.target.value));
                }}
                className={BOX}
              >
                {paths.map((p) => (
                  <option key={p} value={p}>
                    {mode === "opens" && redirects[p] ? `${p} → ${redirects[p]?.title}` : p}
                  </option>
                ))}
              </select>
            </label>
          )}

          {mode === "opens" && (
            <>
              <label className="mb-2 block">
                <span className="mb-0.5 block text-slate-500">
                  opens{" "}
                  <span className="text-slate-400">
                    · what is filed in it stays filed there
                  </span>
                </span>
                <select
                  value={opens}
                  onChange={(e) => setOpens(e.target.value)}
                  disabled={!articles}
                  className={BOX}
                >
                  <option value="">(its own page)</option>
                  {(articles ?? []).map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.title}
                    </option>
                  ))}
                </select>
              </label>
              {error && <p className="mb-2 text-red-700">{error}</p>}
              <button
                onClick={redirect}
                disabled={busy || !articles || opens === (redirects[source]?.id ?? "")}
                className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Setting…" : "Set it"}
              </button>
            </>
          )}

          {mode !== "opens" && (<>
          <label className="mb-2 block">
            <span className="mb-0.5 block text-slate-500">
              {mode === "new" ? "title" : "new title"}
              {mode === "rename" && (
                <span className="text-slate-400"> · leave empty to keep it</span>
              )}
            </span>
            <input
              autoFocus
              value={title}
              onChange={(e) => {
                setTitle(e.target.value);
                setPlan(null);
              }}
              placeholder={mode === "rename" ? source.split(" / ").pop() : ""}
              className={BOX}
            />
          </label>

          {mode === "rename" && (
            <label className="mb-2 flex items-center gap-2 text-slate-600">
              <input
                type="checkbox"
                checked={moving}
                onChange={(e) => {
                  setMoving(e.target.checked);
                  setPlan(null);
                }}
              />
              file it somewhere else as well
            </label>
          )}

          {(mode === "new" || moving) && (
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">
                inside <span className="text-slate-400">· empty for the top level</span>
              </span>
              <select
                value={parent}
                onChange={(e) => {
                  setParent(e.target.value);
                  setPlan(null);
                }}
                className={BOX}
              >
                <option value="">(top level)</option>
                {paths
                  .filter((p) => mode === "new" || !p.startsWith(source))
                  .map((p) => (
                    <option key={p}>{p}</option>
                  ))}
              </select>
            </label>
          )}

          {error && <p className="mb-2 text-red-700">{error}</p>}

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
                      : `${plan.rewrites.length} file${
                          plan.rewrites.length === 1 ? "" : "s"
                        } name it and will be rewritten to match, then committed.`}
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

          <div className="flex gap-2">
            {mode === "new" ? (
              <button
                onClick={make}
                disabled={busy || !title.trim()}
                className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Making…" : "Make it"}
              </button>
            ) : plan?.moves ? (
              <button
                onClick={apply}
                disabled={busy}
                className="rounded bg-amber-700 px-2 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Renaming…" : `Rename, and rewrite ${plan.rewrites.length}`}
              </button>
            ) : (
              <button
                onClick={look}
                disabled={busy || (!title.trim() && !moving)}
                className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
              >
                {busy ? "Checking…" : "What would change?"}
              </button>
            )}
          </div>
          </>)}
        </div>
      )}
    </div>
  );
}
