import { useEffect, useState } from "react";
import type { Changes } from "./api";
import { commitChanges, pendingChanges, readable } from "./api";

/**
 * Committing work done in offline mode.
 *
 * The app commits only as it publishes or pulls, and offline mode refuses
 * both, so whatever is saved offline stays uncommitted until this. A deploy
 * carries commits alone; once this has run, the next deploy takes the work to
 * the server, where it is published.
 *
 * Every changed file is listed and ticked. Untick what should wait.
 */
export default function CommitChanges({
  onClose,
  onCommitted,
}: {
  onClose: () => void;
  onCommitted: () => void;
}) {
  const [changes, setChanges] = useState<Changes | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  function take(found: Changes) {
    setChanges(found);
    setChosen(new Set(found.files.map((f) => f.path)));
    setMessage(found.message);
  }

  useEffect(() => {
    pendingChanges().then(take).catch((e: unknown) => setError(readable(e)));
  }, []);

  function toggle(path: string) {
    setChosen((was) => {
      const next = new Set(was);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  async function commit() {
    if (!changes) return;
    setBusy(true);
    setError(null);
    try {
      const paths = changes.files.filter((f) => chosen.has(f.path)).map((f) => f.path);
      const result = await commitChanges(paths, message);
      setDone(`Committed ${result.sha}: ${result.subject}`);
      take(result.left);
      onCommitted();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  const files = changes?.files ?? [];

  return (
    <div className="fixed inset-0 z-10 flex items-start justify-center bg-slate-900/40 p-12">
      <div className="flex max-h-full w-[40rem] flex-col rounded-lg bg-white p-5 shadow-xl">
        <h2 className="mb-1 text-base font-semibold">Commit offline changes</h2>
        <p className="mb-4 text-[11px] text-slate-500">
          Records what has been saved here in git. Run{" "}
          <span className="font-mono">companion_app\deploy.bat --go</span> once the
          server can be reached, and publish from there.
        </p>

        {done && (
          <div className="mb-3 rounded bg-emerald-50 px-3 py-2 text-sm text-emerald-800">
            {done}
          </div>
        )}
        {error && (
          <div className="mb-3 rounded bg-red-50 px-3 py-2 text-sm text-red-800">{error}</div>
        )}
        {changes === null && !error && <p className="mb-4 text-sm text-slate-400">Reading…</p>}
        {changes !== null && files.length === 0 && (
          <p className="mb-4 text-sm text-slate-500">
            Nothing to commit. Everything here matches the last commit.
          </p>
        )}

        {files.length > 0 && (
          <>
            <ul className="mb-3 min-h-0 flex-1 overflow-y-auto rounded border border-slate-200">
              {files.map((f) => (
                <li key={f.path} className="border-b border-slate-100 last:border-0">
                  <label className="flex items-start gap-2 px-3 py-1.5 text-sm">
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={chosen.has(f.path)}
                      onChange={() => toggle(f.path)}
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block">{f.title ?? f.path.split("/").pop()}</span>
                      <span className="block truncate font-mono text-[11px] text-slate-400">
                        {f.path}
                      </span>
                    </span>
                    <span className="shrink-0 text-[11px] text-slate-500">{f.state}</span>
                  </label>
                </li>
              ))}
            </ul>

            <label className="mb-4 block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Message</span>
              <input
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1.5 text-sm outline-none focus:border-slate-500"
              />
            </label>
          </>
        )}

        <div className="flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
          >
            {done ? "Close" : "Cancel"}
          </button>
          {files.length > 0 && (
            <button
              onClick={() => void commit()}
              disabled={busy || chosen.size === 0 || !message.trim()}
              className="rounded bg-slate-800 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
            >
              {busy
                ? "Committing…"
                : `Commit ${chosen.size} file${chosen.size === 1 ? "" : "s"}`}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
