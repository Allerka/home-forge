import { useState } from "react";
import type { Detail, RemovalRisk } from "./api";
import { removalRisk, removeEntity, renameEntity } from "./api";

/**
 * Renaming and deleting, both local only. The World Anvil article is never
 * touched: this tool does not issue DELETE against the API, so a published
 * entity deleted here stays published and simply stops being tracked.
 */
export default function EntityActions({
  detail,
  onRenamed,
  onRemoved,
  mayLeave,
}: {
  detail: Detail;
  onRenamed: (next: Detail) => void;
  onRemoved: () => void;
  /** Asks about unsaved work first. Renaming reloads the article under its new
      name, and deleting takes it away entirely; both used to drop what was in
      the boxes without a word. */
  mayLeave: () => boolean;
}) {
  const [mode, setMode] = useState<"none" | "rename" | "delete">("none");
  const [title, setTitle] = useState(detail.entity.title);
  const [slug, setSlug] = useState(detail.entity.slug);
  const [risk, setRisk] = useState<RemovalRisk | null>(null);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function open(next: "rename" | "delete") {
    if (!mayLeave()) return;
    setError(null);
    setMode(next);
    if (next === "rename") {
      setTitle(detail.entity.title);
      setSlug(detail.entity.slug);
    } else {
      setRisk(null);
      setTyped("");
      removalRisk(detail.entity.slug).then(setRisk).catch((e) => setError(String(e)));
    }
  }

  async function doRename() {
    setBusy(true);
    setError(null);
    try {
      onRenamed(await renameEntity(detail.entity.slug, { title, slug }));
      setMode("none");
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(false);
    }
  }

  async function doRemove() {
    setBusy(true);
    setError(null);
    try {
      await removeEntity(detail.entity.slug);
      setMode("none");
      onRemoved();
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(false);
    }
  }

  if (mode === "none") {
    return (
      <div className="flex items-center gap-2">
        <button
          onClick={() => open("rename")}
          className="rounded border border-slate-300 px-2 py-1 text-xs hover:bg-slate-100"
        >
          Rename
        </button>
        <button
          onClick={() => open("delete")}
          className="rounded border border-slate-300 px-2 py-1 text-xs text-red-700 hover:bg-red-50"
        >
          Delete
        </button>
      </div>
    );
  }

  return (
    <div className="fixed inset-0 z-10 flex items-start justify-center bg-slate-900/40 p-12">
      <div className="w-[34rem] rounded-lg bg-white p-5 shadow-xl">
        {mode === "rename" ? (
          <>
            <h2 className="mb-4 text-base font-semibold">Rename {detail.entity.title}</h2>
            <label className="mb-3 block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Title</span>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm outline-none focus:border-slate-500"
              />
            </label>
            <label className="mb-4 block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Folder name
              </span>
              <input
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1.5 font-mono text-sm outline-none focus:border-slate-500"
              />
            </label>
            {detail.entity.wa_id && (
              <p className="mb-3 text-[11px] text-slate-500">
                The World Anvil article keeps the title it has there. Title is a
                header field this tool does not push.
              </p>
            )}
          </>
        ) : (
          <>
            <h2 className="mb-3 text-base font-semibold text-red-800">
              Delete {detail.entity.title}?
            </h2>
            {!risk && <p className="text-xs text-slate-500">Checking…</p>}
            {risk && (
              <div className="mb-4 space-y-2 text-xs text-slate-700">
                <p>
                  Removes <span className="font-mono">{risk.folder}</span> and{" "}
                  {risk.files.length} file{risk.files.length === 1 ? "" : "s"}:{" "}
                  <span className="font-mono">{risk.files.join(", ")}</span>, holding
                  about {risk.words} words.
                </p>
                {risk.uncommitted.length > 0 ? (
                  <p className="rounded border border-red-300 bg-red-50 p-2 text-red-900">
                    <strong>Not saved in git.</strong> {risk.uncommitted.length} file
                    {risk.uncommitted.length === 1 ? " has" : "s have"} changes git has
                    no copy of, so this cannot be undone.
                  </p>
                ) : (
                  <p className="rounded border border-slate-200 bg-slate-50 p-2">
                    Committed to git, so this is recoverable with{" "}
                    <span className="font-mono">git checkout</span>.
                  </p>
                )}
                {risk.wa_id && (
                  <p className="rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
                    This entity is on World Anvil. The article there is left alone and
                    stays published; it simply stops being tracked here.
                  </p>
                )}
                <label className="block pt-1">
                  <span className="mb-1 block text-slate-600">
                    Type <span className="font-mono">{detail.entity.slug}</span> to
                    confirm
                  </span>
                  <input
                    autoFocus
                    value={typed}
                    onChange={(e) => setTyped(e.target.value)}
                    className="w-full rounded border border-slate-300 px-2 py-1.5 font-mono text-sm outline-none focus:border-red-500"
                  />
                </label>
              </div>
            )}
          </>
        )}

        {error && (
          <p className="mb-3 rounded border border-red-200 bg-red-50 p-2 text-xs text-red-800">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2">
          <button
            onClick={() => setMode("none")}
            className="rounded px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
          >
            Cancel
          </button>
          {mode === "rename" ? (
            <button
              onClick={doRename}
              disabled={busy || !title.trim() || !slug.trim()}
              className="rounded bg-slate-800 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
            >
              {busy ? "Renaming…" : "Rename"}
            </button>
          ) : (
            <button
              onClick={doRemove}
              disabled={busy || typed !== detail.entity.slug}
              className="rounded bg-red-700 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
            >
              {busy ? "Deleting…" : "Delete"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
