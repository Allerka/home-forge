import { useEffect, useMemo, useState } from "react";
import type {
  ChronologyLinks, Entity, EntryRelated, LegacyChronologyEntry, LegacyChronologySurvey,
} from "./api";
import {
  editLegacyChronology,
  listLegacyChronology,
  publishAllLegacyChronology,
  publishLegacyChronology,
  pushedAllSummary,
  readable,
  updateLegacyChronology,
} from "./api";
import { useBoxSize } from "./boxSize";
import EntryLinks from "./EntryLinks";
import { linkSummary } from "./linkSummary";

/**
 * The Legacy of Meridia chronology, dated in AD. Its entries go to a
 * timeline of their own on World Anvil, linked to the AD calendar there,
 * since an entry is read in whatever calendar its timeline carries.
 *
 * Years and prose live in the markdown, and the prose is edited here into it.
 * The title, the significance, the Type and the linked articles are the
 * timeline's own and are set here, as they are for the Common Era chronology,
 * which hands down what the link editor offers.
 */

const LEVELS = [
  "Milestone / Era changing",
  "Major / Global",
  "Important / National",
  "Minor / Regional",
  "Trivial / Personal",
  "Not significant",
];

export default function LegacyChronology({
  links = null,
  articles = [],
  onLinked,
}: {
  links?: ChronologyLinks | null;
  articles?: Entity[];
  /** A Type set here is offered on both timelines from then on. */
  onLinked?: () => void;
}) {
  const [data, setData] = useState<LegacyChronologySurvey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [summary, setSummary] = useState("");
  const [filter, setFilter] = useState<"all" | "unpushed" | "untitled">("all");
  // The entry whose prose is open, and what it is being changed to. The box
  // shares its size with the Common Era one.
  const [writing, setWriting] = useState<string | null>(null);
  const [linking, setLinking] = useState<string | null>(null);
  const [text, setText] = useState("");
  const entryBox = useBoxSize("chronologyEntryText", 6);

  function load() {
    listLegacyChronology().then(setData).catch((e) => setError(readable(e)));
  }
  useEffect(load, []);

  const shown = useMemo(() => {
    const rows = data?.entries ?? [];
    if (filter === "unpushed") return rows.filter((e) => !e.wa_id);
    if (filter === "untitled") return rows.filter((e) => !e.titled);
    return rows;
  }, [data, filter]);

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

  async function saveText(entry: LegacyChronologyEntry) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editLegacyChronology(entry.key, { body: text }));
      setWriting(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function saveLinks(entry: LegacyChronologyEntry, related: EntryRelated) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editLegacyChronology(entry.key, { related }));
      setLinking(null);
      onLinked?.();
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
        {" · "}years and prose live in <span className="font-mono">{data.source}</span>, and
        the prose is edited here.
        Entries go to the <strong>{data.timeline}</strong> timeline, which has to exist on
        World Anvil and be linked to the AD calendar there
        {data.timelineId ? " — found." : "; the first push looks for it."}
        {data.counts.undated > 0 &&
          ` The ${data.counts.undated} undated entries stay in the file, since a ` +
            "timeline entry needs a year."}
      </p>

      <div className="flex items-center gap-2 border-b border-slate-200 px-6 py-2">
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
        {ready > 0 && (
          <>
            <button
              onClick={() => void sendAll(ready)}
              disabled={busy !== null}
              className="ml-3 rounded bg-amber-700 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
            >
              {busy === "all" ? "Pushing…" : `Push all (${ready})`}
            </button>
            <span className="text-[11px] text-slate-500">
              every titled entry not yet on World Anvil, public
            </span>
          </>
        )}
      </div>
      {summary && <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-800">{summary}</p>}
      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto">
        {shown.map((e) => (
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
                  title="Send this entry's title, significance, text and links to World Anvil again"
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
            <div className="ml-24 flex items-baseline gap-3 pl-3">
              <button
                onClick={() => {
                  setWriting(writing === e.key ? null : e.key);
                  setText(e.body);
                }}
                className="shrink-0 text-[11px] text-slate-500 underline"
              >
                {writing === e.key ? "close" : "text"}
              </button>
              <button
                onClick={() => setLinking(linking === e.key ? null : e.key)}
                disabled={!links}
                className="shrink-0 text-[11px] text-slate-500 underline disabled:opacity-50"
              >
                {linking === e.key ? "close links" : "links"}
              </button>
              {writing !== e.key && (
                <p className="truncate text-[11px] text-slate-500" title={e.body}>
                  {linkSummary(e.related ?? {}) && (
                    <span className="mr-2 text-sky-800">{linkSummary(e.related ?? {})} ·</span>
                  )}
                  {e.body}
                </p>
              )}
              <span className="ml-auto shrink-0 text-[11px] text-slate-400">
                {e.words} words
              </span>
            </div>

            {writing === e.key && (
              <div className="ml-24 space-y-2 pl-3 pt-1">
                <textarea
                  autoFocus
                  {...entryBox}
                  value={text}
                  onChange={(ev) => setText(ev.target.value)}
                  className="w-full rounded border border-slate-400 px-2 py-1 text-sm outline-none"
                />
                <div className="flex items-center gap-2 text-[11px]">
                  <button
                    onClick={() => void saveText(e)}
                    disabled={busy === e.key || !text.trim() || text === e.body}
                    className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
                  >
                    {busy === e.key ? "Saving…" : "Save the text"}
                  </button>
                  <span className="text-slate-400">
                    · written into {data.source}
                    {e.wa_id ? "; Update site sends it to World Anvil" : ""}
                  </span>
                </div>
              </div>
            )}
            {linking === e.key && links && (
              <div className="ml-24 pl-3 pt-1">
                <EntryLinks
                  related={e.related ?? {}}
                  links={links}
                  articles={articles}
                  saving={busy === e.key}
                  onSave={(changed) => void saveLinks(e, changed)}
                />
              </div>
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
