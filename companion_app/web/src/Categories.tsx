import { useState } from "react";
import type { CategoryPlan } from "./api";
import { categoryPlan, createCategory, readable, renameCategory } from "./api";

/**
 * Making a category, and renaming or moving one.
 *
 * A category belongs to the world rather than to the article open in front of
 * it, which is why this asks before doing anything and says what it will touch.
 * A path is how frontmatter names a category, so renaming one on the site alone
 * would leave every article below it filed somewhere that no longer exists: the
 * rename rewrites those files in the same act, and says how many first.
 */
export default function Categories({
  paths,
  onChanged,
}: {
  paths: string[];
  /** Called after a change, so the picker and the article list catch up. */
  onChanged: () => void;
}) {
  const [mode, setMode] = useState<"none" | "new" | "rename">("none");
  const [title, setTitle] = useState("");
  const [parent, setParent] = useState("");
  const [source, setSource] = useState("");
  const [moving, setMoving] = useState(false);
  const [plan, setPlan] = useState<CategoryPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  function open(next: "new" | "rename") {
    setMode(next);
    setError(null);
    setDone(null);
    setPlan(null);
    setTitle("");
    setParent("");
    setMoving(false);
    setSource(next === "rename" ? paths[0] ?? "" : "");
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
      setDone(`Made ${made.path}. It is private until you publish it on World Anvil.`);
      setMode("none");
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
      onChanged();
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
          {done && <span className="text-emerald-800">{done}</span>}
        </div>
      )}

      {mode !== "none" && (
        <div className="rounded border border-slate-300 bg-white p-2">
          <div className="mb-2 flex items-baseline gap-2">
            <strong className="text-slate-700">
              {mode === "new" ? "New category" : "Rename or move a category"}
            </strong>
            <span className="text-slate-400">on World Anvil, for the whole world</span>
            <button onClick={close} className="ml-auto text-slate-500 underline">
              close
            </button>
          </div>

          {mode === "rename" && (
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">which one</span>
              <select
                value={source}
                onChange={(e) => {
                  setSource(e.target.value);
                  setPlan(null);
                }}
                className={BOX}
              >
                {paths.map((p) => (
                  <option key={p}>{p}</option>
                ))}
              </select>
            </label>
          )}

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
        </div>
      )}
    </div>
  );
}
