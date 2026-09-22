import { useEffect, useState } from "react";
import type { WorldStatus } from "./api";
import { pullWorld, pushWorld, readable, worldStatus } from "./api";

/**
 * The world's own prose: what it is for, what it is like, what it came from.
 *
 * World Anvil's World Meta page holds around fifteen hundred words that are not
 * an article, so they were not in this corpus at all — one copy, on the site,
 * with no history. They live in `meridia/_world/` now, three files because one
 * would be a wall, and they are edited in the editor like anything else.
 *
 * This page does not edit them. It says what the files hold, what the site
 * holds, and moves the prose one way or the other.
 */
export default function World({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<WorldStatus | null>(null);
  const [busy, setBusy] = useState<"pull" | "push" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);

  useEffect(() => {
    worldStatus().then(setState).catch((e) => setError(readable(e)));
  }, []);

  async function move(way: "pull" | "push") {
    if (way === "pull" && state?.changed.length &&
        !window.confirm(
          `Overwrite the files with what World Anvil holds?\n\n` +
          `${state.changed.length} field${state.changed.length === 1 ? "" : "s"} ` +
          "differ, and those local changes would go.")) {
      return;
    }
    setBusy(way);
    setError(null);
    setSaid(null);
    try {
      const next = way === "pull" ? await pullWorld() : await pushWorld();
      setState(next);
      if (way === "pull") {
        setSaid(next.written?.length
          ? `Wrote ${next.written.join(", ")}.`
          : "The files already said what the site says.");
      } else {
        setSaid(next.verified
          ? `Sent ${(next.pushed ?? []).length} field${
              (next.pushed ?? []).length === 1 ? "" : "s"}.`
          : `World Anvil did not keep ${(next.failed ?? []).join(", ")}.`);
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  if (error && !state) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!state) return <div className="p-6 text-sm text-slate-400">Reading…</div>;

  const changed = state.changed;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">The world itself</h1>
        <p className="flex-1 text-xs text-slate-500">
          {state.title} · the prose behind World Anvil's World Meta page
        </p>
        <button
          onClick={() => void move("pull")}
          disabled={busy !== null}
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
        >
          {busy === "pull" ? "reading…" : "Pull from World Anvil"}
        </button>
        <button
          onClick={() => void move("push")}
          disabled={busy !== null || changed.length === 0}
          className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
        >
          {busy === "push"
            ? "sending…"
            : `Push ${changed.length} change${changed.length === 1 ? "" : "s"}`}
        </button>
        <button onClick={onClose} className="text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>

      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}
      {said && <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-900">{said}</p>}

      {state.refused.length > 0 && (
        <p className="bg-amber-50 px-6 py-2 text-xs text-amber-900">
          Held back: {state.refused.map((r) => r.label).join(", ")} —{" "}
          {state.refused[0].refused}
        </p>
      )}

      {Object.keys(state.unknown).length > 0 && (
        <p className="bg-amber-50 px-6 py-2 text-xs text-amber-900">
          Headings naming no field, so nothing is sent for them:{" "}
          {Object.entries(state.unknown)
            .map(([group, rows]) => `${group}: ${rows.join(", ")}`)
            .join(" · ")}
        </p>
      )}

      <div className="flex-1 space-y-4 overflow-y-auto px-6 py-4">
        {state.groups.map((group) => (
          <section key={group.group}>
            <h2 className="text-sm font-semibold">{group.title}</h2>
            <p className="mb-1 font-mono text-[11px] text-slate-400">
              {group.file}
              {!group.present && " · not written yet"}
            </p>
            <ul className="space-y-0.5 text-xs">
              {group.fields.map((field) => {
                const moved = changed.find((c) => c.key === field.key);
                const held = state.refused.find((c) => c.key === field.key);
                return (
                  <li key={field.key} className="flex items-baseline gap-2">
                    <span className="w-52 shrink-0 truncate text-slate-600">
                      {field.label}
                    </span>
                    <span className="w-24 shrink-0 tabular-nums text-slate-400">
                      {field.words} words
                    </span>
                    {moved && (
                      <span className="text-amber-700">
                        {moved.emptying
                          ? "the file empties it"
                          : `the file has ${moved.local} words`}
                      </span>
                    )}
                    {held && <span className="text-amber-700">held back</span>}
                    {!moved && !held && field.words > 0 && (
                      <span className="text-slate-400">matches</span>
                    )}
                    {!moved && !held && field.words === 0 && (
                      <span className="text-slate-300">empty both sides</span>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        <p className="pt-2 text-[11px] text-slate-400">
          Edit these in the files, or open them from the article list's text
          search. This page only moves them.
        </p>
      </div>
    </div>
  );
}
