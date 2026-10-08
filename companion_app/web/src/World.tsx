import { useEffect, useRef, useState } from "react";
import type { WorldStatus } from "./api";
import { pullWorld, pushWorld, readable, saveWorld, worldStatus } from "./api";
import { useStored } from "./prefs";
import WorldSettings from "./WorldSettings";
import HomepageList from "./HomepageList";

/** Roughly how many lines this text wraps to in the box it sits in.
 *
 * Counting newlines was wrong: these are single paragraphs of prose, so nearly
 * every field came out at the two-line minimum however long it was. */
function deep(text: string): number {
  const wrapped = text
    .split("\n")
    .reduce((n, line) => n + Math.max(1, Math.ceil(line.length / 95)), 0);
  return Math.min(24, Math.max(4, wrapped + 1));
}

/**
 * A field's box, remembering any size it was dragged to.
 *
 * The height is kept per field in local storage, which is what that is for:
 * how a view is set up, not what is in it. A browser that refuses storage
 * loses the size and nothing else.
 */
function Box({
  id,
  value,
  height,
  onChange,
  onResized,
}: {
  id: string;
  value: string;
  height?: number;
  onChange: (next: string) => void;
  onResized: (height: number) => void;
}) {
  const box = useRef<HTMLTextAreaElement>(null);

  // Taken when the drag ends rather than while it happens. A ResizeObserver
  // would be the obvious way and may well work, but it could not be verified
  // here — the pane this was tested in delivers no resize observations at all,
  // not even the one every observer gets on `observe` — and a mechanism that
  // cannot be watched working is not one to rely on. Mouse-up and blur are
  // both moments a resize is finished by.
  function measure() {
    const el = box.current;
    if (!el) return;
    const now = Math.round(el.offsetHeight);
    if (now > 0 && Math.abs(now - (height ?? 0)) > 2) onResized(now);
  }

  return (
    <textarea
      id={id}
      ref={box}
      value={value}
      rows={height ? undefined : deep(value)}
      style={height ? { height } : undefined}
      onChange={(e) => onChange(e.target.value)}
      onMouseUp={measure}
      onBlur={measure}
      className="mt-0.5 w-full rounded border border-slate-300 px-2 py-1 font-sans text-xs leading-snug outline-none focus:border-slate-500"
    />
  );
}

/**
 * The world's own prose: what it is for, what it is like, what it came from.
 *
 * World Anvil's World Meta page holds around fifteen hundred words that are not
 * an article, so they were not in this corpus at all — one copy, on the site,
 * with no history. They live in `meridia/_world/` now, three files because one
 * would be a wall.
 *
 * They are edited here rather than in the article editor, because they are not
 * entities: they have no `canon.md`, so they never appear in the article list
 * and the text search marks them as files it cannot open. This page is the way
 * in.
 *
 * Saving writes the file. Pushing sends it. They are separate presses for the
 * same reason they are on an article: what is on disk and what is on the site
 * are different questions.
 */
export default function World({ onClose }: { onClose: () => void }) {
  const [state, setState] = useState<WorldStatus | null>(null);
  const [busy, setBusy] = useState<"pull" | "push" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  // Unsaved text, by field.
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  // A box dragged to a size keeps it, here and after a reload.
  const [heights, setHeights] = useStored<Record<string, number>>(
    "worldFieldHeights", {});

  const remember = (key: string, height: number) =>
    setHeights({ ...heights, [key]: height });

  useEffect(() => {
    worldStatus().then(setState).catch((e) => setError(readable(e)));
  }, []);

  const changedIn = (group: WorldStatus["groups"][number]) =>
    group.fields.filter(
      (f) => draft[f.key] !== undefined && draft[f.key] !== f.text,
    );

  const unsaved = (state?.groups ?? []).flatMap(changedIn).length;

  async function save(group: string) {
    const rows = state?.groups.find((g) => g.group === group);
    if (!rows) return;
    const mine = Object.fromEntries(
      changedIn(rows).map((f) => [f.key, draft[f.key]]),
    );
    if (!Object.keys(mine).length) return;
    setSaving(group);
    setError(null);
    setSaid(null);
    try {
      setState(await saveWorld(group, mine));
      setDraft((was) => {
        const left = { ...was };
        for (const key of Object.keys(mine)) delete left[key];
        return left;
      });
      const n = Object.keys(mine).length;
      setSaid(`Saved ${n} field${n === 1 ? "" : "s"} to the file.`);
    } catch (e) {
      setError(readable(e));
    } finally {
      setSaving(null);
    }
  }

  async function move(way: "pull" | "push") {
    if (unsaved > 0) {
      if (!window.confirm(
        `${unsaved} field${unsaved === 1 ? " has" : "s have"} unsaved text. ` +
        "Leave it behind?")) {
        return;
      }
    }
    if (way === "pull" && state?.changed.length &&
        !window.confirm(
          "Overwrite the files with what World Anvil holds?\n\n" +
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
        setDraft({});
        setSaid(next.written?.length
          ? `Wrote ${next.written.join(", ")}.`
          : "The files already said what the site says.");
      } else {
        const sent = (next.pushed ?? []).length;
        setSaid(next.verified
          ? `Sent ${sent} field${sent === 1 ? "" : "s"}.`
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

      <div className="flex-1 space-y-5 overflow-y-auto px-6 py-4">
        {/* The settings come first because they are what the site's own
            configuration page leads with, and because they are short. The
            prose below is the long read. */}
        <WorldSettings groups={state.settings} onSaved={setState} />
        <HomepageList />

        {state.groups.map((group) => (
          <section key={group.group}>
            <h2 className="text-sm font-semibold">{group.title}</h2>
            <p className="mb-2 flex items-baseline gap-2 text-[11px] text-slate-400">
              <span className="font-mono">
                {group.file}
                {!group.present && " · not written yet"}
              </span>
              {changedIn(group).length > 0 && (
                <button
                  onClick={() => void save(group.group)}
                  disabled={saving === group.group}
                  className="rounded bg-slate-800 px-2 py-0.5 font-medium text-white disabled:opacity-50"
                >
                  {saving === group.group
                    ? "Saving…"
                    : `Save ${changedIn(group).length} to the file`}
                </button>
              )}
            </p>

            <ul className="space-y-2 text-xs">
              {group.fields.map((field) => {
                const moved = changed.find((c) => c.key === field.key);
                const held = state.refused.find((c) => c.key === field.key);
                const value = draft[field.key] ?? field.text;
                const dirty = draft[field.key] !== undefined
                  && draft[field.key] !== field.text;
                return (
                  <li key={field.key}>
                    <div className="flex items-baseline gap-2">
                      <label
                        htmlFor={field.key}
                        className="w-52 shrink-0 truncate font-medium text-slate-600"
                      >
                        {field.label}
                      </label>
                      <span className="w-24 shrink-0 tabular-nums text-slate-400">
                        {field.words} words
                      </span>
                      {dirty && <span className="text-amber-700">unsaved</span>}
                      {!dirty && moved && (
                        <span className="text-amber-700">
                          {moved.emptying
                            ? "the file empties it"
                            : `saved, not sent yet`}
                        </span>
                      )}
                      {held && <span className="text-amber-700">held back</span>}
                      {!dirty && !moved && !held && field.words > 0 && (
                        <span className="text-slate-400">matches the site</span>
                      )}
                      {!dirty && !moved && !held && field.words === 0 && (
                        <span className="text-slate-300">empty both sides</span>
                      )}
                    </div>
                    <Box
                      id={field.key}
                      value={value}
                      height={heights[field.key]}
                      onChange={(next) =>
                        setDraft({ ...draft, [field.key]: next })}
                      onResized={(h) => remember(field.key, h)}
                    />
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
        <p className="pt-2 text-[11px] text-slate-400">
          Saving writes the file. Pushing sends it to World Anvil, which is a
          separate press — the same as an article.
        </p>
      </div>
    </div>
  );
}
