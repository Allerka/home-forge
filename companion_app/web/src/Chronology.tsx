import { useEffect, useMemo, useState } from "react";
import type { ChronologyEntry, ChronologySurvey } from "./api";
import {
  editChronology,
  listChronology,
  publishChronology,
  updateChronology,
} from "./api";

/**
 * The chronology, read out of the markdown that owns it. Dates and prose are
 * edited in that file; what belongs to the editor alone — the title an entry
 * carries on the timeline, and how significant it is — is set here.
 */
const LEVELS = [
  "Milestone / Era changing",
  "Major / Global",
  "Important / National",
  "Minor / Regional",
  "Trivial / Personal",
  "Not significant",
];

export default function Chronology({ onClose }: { onClose: () => void }) {
  const [data, setData] = useState<ChronologySurvey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "unpushed" | "untitled">("all");
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState<string | null>(null);

  function load() {
    listChronology().then(setData).catch((e) => setError(String(e)));
  }
  useEffect(load, []);

  const shown = useMemo(() => {
    const rows = data?.entries ?? [];
    if (filter === "unpushed") return rows.filter((e) => !e.wa_id);
    if (filter === "untitled") return rows.filter((e) => !e.titled);
    return rows;
  }, [data, filter]);

  function replace(next: ChronologyEntry) {
    setData((d) =>
      d ? { ...d, entries: d.entries.map((e) => (e.key === next.key ? next : e)) } : d,
    );
  }

  async function save(entry: ChronologyEntry, patch: { title?: string; significance?: number }) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editChronology(entry.key, patch));
      if (patch.title !== undefined) setOpen(null);
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(null);
    }
  }

  async function resend(entry: ChronologyEntry) {
    setBusy(entry.key);
    setError(null);
    try {
      const result = await updateChronology(entry.key);
      if (!result.verified) {
        setError(`${entry.heading}: ${result.failed.join(", ")} did not land.`);
      } else {
        setSent(entry.key);
        window.setTimeout(() => setSent(null), 2000);
      }
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(null);
    }
  }

  async function send(entry: ChronologyEntry) {
    if (
      !window.confirm(
        `Create "${entry.title}" on the World Anvil timeline as a private draft?`,
      )
    ) {
      return;
    }
    setBusy(entry.key);
    setError(null);
    try {
      await publishChronology(entry.key);
      load();
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(null);
    }
  }

  if (error && !data) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!data) return <div className="p-6 text-sm text-slate-400">Reading the chronology…</div>;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Chronology</h1>
        <p className="text-xs text-slate-500">
          {data.counts.entries} entries, {data.counts.years} · {data.counts.live} on
          World Anvil
          {data.counts.unpushed > 0 && (
            <span className="text-amber-700"> · {data.counts.unpushed} not pushed</span>
          )}
        </p>
        <div className="ml-auto flex items-center gap-2">
          {(["all", "unpushed", "untitled"] as const).map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`rounded border px-2 py-0.5 text-xs font-medium ${
                filter === f
                  ? "border-slate-800 bg-slate-800 text-white"
                  : "border-slate-300 bg-white hover:bg-slate-100"
              }`}
            >
              {f}
            </button>
          ))}
          <button onClick={onClose} className="text-xs text-slate-500 underline">
            back to the editor
          </button>
        </div>
      </header>

      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        Dates and prose live in <span className="font-mono">{data.source}</span>, which is
        authoritative for them. Titles and significance are the timeline's own and are set
        here.
      </p>

      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto">
        {shown.map((e) => (
          <div key={e.key} className="border-b border-slate-100 px-6 py-2">
            <div className="flex items-baseline gap-3">
              <span className="w-36 shrink-0 font-mono text-[11px] text-slate-500">
                {e.heading}
              </span>

              {open === e.key ? (
                <input
                  autoFocus
                  value={draft}
                  onChange={(ev) => setDraft(ev.target.value)}
                  onKeyDown={(ev) => {
                    if (ev.key === "Enter") void save(e, { title: draft });
                    if (ev.key === "Escape") setOpen(null);
                  }}
                  className="flex-1 rounded border border-slate-400 px-2 py-0.5 text-sm outline-none"
                />
              ) : (
                <button
                  onClick={() => {
                    setOpen(e.key);
                    setDraft(e.title);
                  }}
                  className={`flex-1 truncate text-left text-sm ${
                    e.titled ? "font-medium" : "italic text-slate-500"
                  }`}
                  title={e.titled ? "Click to rename" : "Cut from the first sentence"}
                >
                  {e.title}
                </button>
              )}

              <select
                value={e.significance}
                onChange={(ev) => void save(e, { significance: Number(ev.target.value) })}
                className="shrink-0 rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
              >
                {LEVELS.map((label, i) => (
                  <option key={i} value={i}>
                    {i} · {label}
                  </option>
                ))}
              </select>

              {e.wa_id ? (
                <button
                  onClick={() => void resend(e)}
                  disabled={busy === e.key}
                  title="Send this entry's title, significance and text to World Anvil again"
                  className="w-24 shrink-0 rounded border border-slate-300 px-2 py-0.5 text-[11px] hover:bg-slate-100 disabled:opacity-50"
                >
                  {busy === e.key ? "Sending…" : sent === e.key ? "Sent" : "Update site"}
                </button>
              ) : (
                <button
                  onClick={() => void send(e)}
                  disabled={busy === e.key || !e.titled}
                  title={e.titled ? "" : "Give it a title first"}
                  className="w-24 shrink-0 rounded bg-amber-700 px-2 py-0.5 text-[11px] font-medium text-white disabled:bg-slate-300"
                >
                  {busy === e.key ? "Sending…" : "Push entry"}
                </button>
              )}
            </div>
            {!e.titled && (
              <p className="ml-36 pl-3 text-[11px] text-amber-700">
                No title yet — this is cut from the first sentence and will not be pushed
                until you set one.
              </p>
            )}
          </div>
        ))}
        {shown.length === 0 && (
          <p className="p-6 text-sm text-slate-400">Nothing matches that filter.</p>
        )}
      </div>
    </div>
  );
}
