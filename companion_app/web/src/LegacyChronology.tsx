import { useEffect, useState } from "react";
import type { LegacyChronologyEntry, LegacyChronologySurvey } from "./api";
import {
  editLegacyChronology,
  listLegacyChronology,
  publishAllLegacyChronology,
  publishLegacyChronology,
  pushedAllSummary,
  readable,
  updateLegacyChronology,
} from "./api";

/**
 * The Legacy of Meridia chronology, dated in AD. Its entries go to a
 * timeline of their own on World Anvil, linked to the AD calendar there,
 * since an entry is read in whatever calendar its timeline carries.
 *
 * Years and prose live in the markdown and are edited there. The title and
 * significance are the timeline's own and are set here, as they are for the
 * Common Era chronology.
 */

const LEVELS = [
  "Milestone / Era changing",
  "Major / Global",
  "Important / National",
  "Minor / Regional",
  "Trivial / Personal",
  "Not significant",
];

export default function LegacyChronology() {
  const [data, setData] = useState<LegacyChronologySurvey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [summary, setSummary] = useState("");

  function load() {
    listLegacyChronology().then(setData).catch((e) => setError(readable(e)));
  }
  useEffect(load, []);

  function replace(next: LegacyChronologyEntry) {
    setData((d) =>
      d ? { ...d, entries: d.entries.map((e) => (e.key === next.key ? next : e)) } : d,
    );
  }

  async function save(
    entry: LegacyChronologyEntry,
    patch: { title?: string; significance?: number },
  ) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editLegacyChronology(entry.key, patch));
      if (patch.title !== undefined) setOpen(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function send(entry: LegacyChronologyEntry) {
    if (
      !window.confirm(
        `Create "${entry.title}" on the ${data?.timeline} timeline? It is public.`,
      )
    ) {
      return;
    }
    setBusy(entry.key);
    setError(null);
    try {
      await publishLegacyChronology(entry.key);
      load();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function sendAll(count: number) {
    if (
      !window.confirm(
        `Create ${count} entr${count === 1 ? "y" : "ies"} on the ${data?.timeline} ` +
          "timeline? Each is public.",
      )
    ) {
      return;
    }
    setBusy("all");
    setError(null);
    setSummary("");
    try {
      setSummary(pushedAllSummary(await publishAllLegacyChronology()));
      load();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function resend(entry: LegacyChronologyEntry) {
    setBusy(entry.key);
    setError(null);
    try {
      const result = await updateLegacyChronology(entry.key);
      if (!result.verified) {
        setError(`${entry.heading}: ${result.failed.join(", ")} did not land.`);
      } else {
        setSent(entry.key);
        window.setTimeout(() => setSent(null), 2000);
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  if (error && !data) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!data) return <div className="p-6 text-sm text-slate-400">Reading the chronology…</div>;

  const ready = data.entries.filter((e) => !e.wa_id && e.titled).length;

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        {data.counts.entries} entries, {data.counts.years} · {data.counts.live} on World
        Anvil
        {data.counts.unpushed > 0 && (
          <span className="text-amber-700"> · {data.counts.unpushed} not pushed</span>
        )}
        {" · "}years and prose live in <span className="font-mono">{data.source}</span>.
        Entries go to the <strong>{data.timeline}</strong> timeline, which has to exist on
        World Anvil and be linked to the AD calendar there
        {data.timelineId ? " — found." : "; the first push looks for it."}
        {data.counts.undated > 0 &&
          ` The ${data.counts.undated} undated entries stay in the file, since a ` +
            "timeline entry needs a year."}
      </p>

      {ready > 0 && (
        <div className="flex items-center gap-3 border-b border-slate-200 px-6 py-2">
          <button
            onClick={() => void sendAll(ready)}
            disabled={busy !== null}
            className="rounded bg-amber-700 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
          >
            {busy === "all" ? "Pushing…" : `Push all (${ready})`}
          </button>
          <span className="text-[11px] text-slate-500">
            every titled entry not yet on World Anvil, public
          </span>
        </div>
      )}
      {summary && <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-800">{summary}</p>}
      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto">
        {data.entries.map((e) => (
          <div key={e.key} className="border-b border-slate-100 px-6 py-2">
            <div className="flex items-baseline gap-3">
              <span className="w-24 shrink-0 font-mono text-[11px] text-slate-500">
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
            <p className="ml-24 truncate pl-3 text-[11px] text-slate-500" title={e.body}>
              {e.body}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
