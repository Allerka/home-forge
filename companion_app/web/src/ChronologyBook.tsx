import { useEffect, useMemo, useState } from "react";
import type {
  Book, ChronologyCalendar, ChronologyEntry, ChronologyLinks, ChronologySurvey, Entity,
  EntryRelated,
} from "./api";
import {
  addChronology,
  editChronology,
  listChronology,
  publishAllChronology,
  publishChronology,
  pushedAllSummary,
  readable,
  updateChronology,
} from "./api";
import EntryLinks from "./EntryLinks";
import { linkSummary } from "./linkSummary";
import { useBoxSize } from "./boxSize";

/**
 * One chronology, read out of the markdown that owns it: the Common Era one or
 * the AD one for Legacy of Meridia. Both work the same way here; only their
 * entries differ, and how a date is written, which the calendar the survey
 * carries says. Dates and prose are edited into the file; what belongs to the
 * timeline alone — the title an entry carries there, its significance, its
 * Type and links — is set here.
 */

// What an entry is worth on the timeline when nobody has said otherwise.
const SIGNIFICANCE_DEFAULT = 2;

export const LEVELS = [
  "Milestone / Era changing",
  "Major / Global",
  "Important / National",
  "Minor / Regional",
  "Trivial / Personal",
  "Not significant",
];

type Fresh = {
  year: string; month: string; day: string; to: string; title: string;
  significance: string; body: string;
};

function blank(calendar: ChronologyCalendar | undefined): Fresh {
  return {
    year: "", month: calendar?.months?.[0] ?? "", day: calendar?.months ? "1" : "",
    to: "", title: "", significance: String(SIGNIFICANCE_DEFAULT), body: "",
  };
}

/** What a new entry's date cannot be, said before Add is pressed. */
function dateProblem(calendar: ChronologyCalendar, f: Fresh): string {
  if (!calendar.months) return "";
  const days = calendar.days ?? 28;
  if (f.to && !f.day) return "A last day needs a first one.";
  if (f.to && Number(f.to) < Number(f.day)) return "The last day falls before the first.";
  if ((f.to && Number(f.to) > days) || (f.day && Number(f.day) > days)) {
    return `A month is ${days} days.`;
  }
  return "";
}

export default function ChronologyBook({
  book, links, articles, onLinked,
}: {
  book: Book;
  /** What an entry can be linked to; the same for both chronologies. */
  links: ChronologyLinks | null;
  articles: Entity[];
  /** A Type set on an entry is offered for every other from then on. */
  onLinked: () => void;
}) {
  const [data, setData] = useState<ChronologySurvey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "unpushed" | "untitled">("all");
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [summary, setSummary] = useState("");
  // The prose belongs to the markdown, and so does editing it.
  const [writing, setWriting] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [linking, setLinking] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  // One size each for the two boxes, shared by every entry on both
  // chronologies: both open fresh for each entry written.
  const newBox = useBoxSize("chronologyNewEntry", 4);
  const entryBox = useBoxSize("chronologyEntryText", 6);
  const [fresh, setFresh] = useState<Fresh>(blank(undefined));

  function load() {
    listChronology(book)
      .then((d) => {
        setData(d);
        setFresh((f) => (f.year || f.body ? f : blank(d.calendar)));
      })
      .catch((e) => setError(readable(e)));
  }
  useEffect(load, [book]);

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

  /** Run one change against an entry, showing it busy and any error. */
  async function act(key: string, work: () => Promise<void>) {
    setBusy(key);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  const save = (entry: ChronologyEntry, patch: { title?: string; significance?: number }) =>
    act(entry.key, async () => {
      replace(await editChronology(book, entry.key, patch));
      if (patch.title !== undefined) setOpen(null);
    });

  const saveText = (entry: ChronologyEntry) =>
    act(entry.key, async () => {
      replace(await editChronology(book, entry.key, { body: text }));
      setWriting(null);
    });

  const saveLinks = (entry: ChronologyEntry, related: EntryRelated) =>
    act(entry.key, async () => {
      replace(await editChronology(book, entry.key, { related }));
      setLinking(null);
      onLinked();
    });

  /** Move an entry. The key is made of the date, so moving renames it, and
   *  reloading is simpler than tracking that through the list in memory. A
   *  last day sent as null is what clears a span. */
  const move = (entry: ChronologyEntry, patch: {
    year?: number; month?: string; day_start?: number; day_end?: number | null;
  }) =>
    act(entry.key, async () => {
      await editChronology(book, entry.key, patch);
      load();
      setWriting(null);
    });

  async function addEntry() {
    if (!data) return;
    await act("new", async () => {
      const dated = Boolean(data.calendar.months);
      const made = await addChronology(book, {
        year: Number(fresh.year),
        month: dated ? fresh.month : null,
        day_start: dated ? Number(fresh.day) : null,
        day_end: dated && fresh.to ? Number(fresh.to) : null,
        body: fresh.body,
        title: fresh.title.trim() || undefined,
        significance: Number(fresh.significance),
      });
      setAdding(false);
      setFresh(blank(data.calendar));
      load();
      // Straight into the title, unless the form already gave it one.
      if (!made.titled) {
        setOpen(made.key);
        setDraft(made.title);
      }
    });
  }

  const resend = (entry: ChronologyEntry) =>
    act(entry.key, async () => {
      const result = await updateChronology(book, entry.key);
      if (!result.verified) {
        setError(`${entry.heading}: ${result.failed.join(", ")} did not land.`);
      } else {
        setSent(entry.key);
        window.setTimeout(() => setSent(null), 2000);
      }
    });

  async function send(entry: ChronologyEntry) {
    if (!window.confirm(`Create "${entry.title}" on ${where}? It is public.`)) return;
    await act(entry.key, async () => {
      await publishChronology(book, entry.key);
      load();
    });
  }

  async function sendAll(count: number) {
    if (!window.confirm(
      `Create ${count} entr${count === 1 ? "y" : "ies"} on ${where}? Each is public.`,
    )) {
      return;
    }
    setSummary("");
    await act("all", async () => {
      setSummary(pushedAllSummary(await publishAllChronology(book)));
      load();
    });
  }

  if (error && !data) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!data) return <div className="p-6 text-sm text-slate-400">Reading the chronology…</div>;

  const calendar = data.calendar;
  const where = `the ${data.timeline} timeline`;
  const ready = data.entries.filter((e) => !e.wa_id && e.titled).length;
  const wrong = dateProblem(calendar, fresh);

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="flex items-center gap-2 border-b border-slate-200 px-6 py-2">
        <p className="text-xs text-slate-500">
          {data.counts.entries} entries, {data.counts.years} · {data.counts.live} on World
          Anvil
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
          {ready > 0 && (
            <button
              onClick={() => void sendAll(ready)}
              disabled={busy !== null}
              title="Create every titled entry not yet on World Anvil, public"
              className="rounded bg-amber-700 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
            >
              {busy === "all" ? "Pushing…" : `Push all (${ready})`}
            </button>
          )}
          <button
            onClick={() => setAdding(!adding)}
            className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100"
          >
            {adding ? "cancel" : "New entry"}
          </button>
        </div>
      </div>

      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        Dates and prose live in <span className="font-mono">{data.source}</span>, which is
        authoritative for them. Titles, significance, Type and links are the timeline's own
        and are set here.
        {" "}Entries go to the <strong>{data.timeline}</strong> timeline, which has to
        exist on World Anvil and be linked to the {calendar.era} calendar there
        {data.timelineId ? " — found." : "; the first push looks for it."}
        {data.counts.undated > 0 &&
          ` The ${data.counts.undated} undated entries stay in the file, since a ` +
            "timeline entry needs a date."}
      </p>

      {adding && (
        <div className="space-y-2 border-b border-slate-200 bg-slate-50 px-6 py-3">
          <div className="flex items-center gap-2 text-xs">
            <DateFields
              calendar={calendar}
              latest={data.entries.length ? Math.max(...data.entries.map((e) => e.year)) : null}
              value={fresh}
              onChange={(next) => setFresh({ ...fresh, ...next })}
              autoFocus
            />
            <span className="text-slate-400">
              · written into {data.source}, where its date puts it
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <input
              aria-label="title"
              value={fresh.title}
              onChange={(ev) => setFresh({ ...fresh, title: ev.target.value })}
              placeholder="Title on the timeline · cut from the first sentence if left empty"
              className="flex-1 rounded border border-slate-300 px-2 py-1"
            />
            <select
              aria-label="significance"
              value={fresh.significance}
              onChange={(ev) => setFresh({ ...fresh, significance: ev.target.value })}
              className="rounded border border-slate-300 bg-white px-1 py-1"
            >
              {LEVELS.map((label, i) => (
                <option key={i} value={i}>{i} · {label}</option>
              ))}
            </select>
          </div>
          <textarea
            aria-label="what happened"
            {...newBox}
            value={fresh.body}
            onChange={(ev) => setFresh({ ...fresh, body: ev.target.value })}
            placeholder="What happened."
            className="w-full rounded border border-slate-300 px-2 py-1 text-sm outline-none focus:border-slate-500"
          />
          <div className="flex items-center gap-2">
            <button
              onClick={() => void addEntry()}
              disabled={busy === "new" || !fresh.year || !fresh.body.trim() || Boolean(wrong)}
              className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy === "new" ? "Writing…" : "Add it"}
            </button>
            {wrong && <span className="text-xs text-red-700">{wrong}</span>}
          </div>
        </div>
      )}

      {summary && <p className="bg-emerald-50 px-6 py-2 text-xs text-emerald-800">{summary}</p>}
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
                  title="Send this entry's title, significance, text, date, Type and links to World Anvil again"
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
            <div className="ml-36 flex items-baseline gap-3 pl-3">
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
              <div className="ml-36 space-y-2 pl-3 pt-1">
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
                  </span>
                  <span className="ml-auto flex items-center gap-1">
                    <span className="text-slate-500">move to</span>
                    <MoveFields calendar={calendar} entry={e} onMove={(patch) => void move(e, patch)} />
                  </span>
                </div>
              </div>
            )}

            {linking === e.key && links && (
              <div className="ml-36 pl-3 pt-1">
                <EntryLinks
                  related={e.related ?? {}}
                  links={links}
                  articles={articles}
                  saving={busy === e.key}
                  onSave={(changed) => void saveLinks(e, changed)}
                />
              </div>
            )}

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

/** A new entry's date, as its calendar writes one: the days and month where
 *  it has them, and the year. */
function DateFields({
  calendar, latest, value, onChange, autoFocus,
}: {
  calendar: ChronologyCalendar;
  /** The latest year the chronology holds, shown as the example. */
  latest: number | null;
  value: Fresh;
  onChange: (next: Partial<Fresh>) => void;
  autoFocus?: boolean;
}) {
  const days = calendar.days ?? 28;
  return (
    <>
      {calendar.months && (
        <>
          <input
            autoFocus={autoFocus}
            aria-label="day"
            type="number"
            min={1}
            max={days}
            value={value.day}
            onChange={(ev) => onChange({ day: ev.target.value })}
            className="w-14 rounded border border-slate-300 px-1 py-1"
          />
          <span className="text-slate-500">to</span>
          <input
            aria-label="last day"
            type="number"
            min={1}
            max={days}
            value={value.to}
            onChange={(ev) => onChange({ to: ev.target.value })}
            placeholder="—"
            title="For an entry that spans days. Leave it empty for one day."
            className="w-14 rounded border border-slate-300 px-1 py-1"
          />
          <select
            aria-label="month"
            value={value.month}
            onChange={(ev) => onChange({ month: ev.target.value })}
            className="rounded border border-slate-300 bg-white px-1 py-1"
          >
            {calendar.months.map((m) => <option key={m}>{m}</option>)}
          </select>
        </>
      )}
      {calendar.eraFirst && <span className="text-slate-500">{calendar.era}</span>}
      <input
        autoFocus={autoFocus && !calendar.months}
        aria-label="year"
        type="number"
        min={1}
        value={value.year}
        onChange={(ev) => onChange({ year: ev.target.value })}
        placeholder={latest ? String(latest) : ""}
        className="w-20 rounded border border-slate-300 px-1 py-1"
      />
      {!calendar.eraFirst && <span className="text-slate-500">{calendar.era}</span>}
    </>
  );
}

/** Where a live entry can be moved to. Each part saves as it is changed: the
 *  month on choosing it, a day or the year on leaving the box. */
function MoveFields({
  calendar, entry, onMove,
}: {
  calendar: ChronologyCalendar;
  entry: ChronologyEntry;
  onMove: (patch: { year?: number; month?: string; day_start?: number;
                    day_end?: number | null }) => void;
}) {
  const days = calendar.days ?? 28;
  // A new month, day or year goes with the rest of the date, the last day
  // apart: saying nothing about it keeps the span the entry has.
  const whole = (patch: { year?: number; month?: string; day_start?: number }) =>
    onMove({
      year: entry.year,
      ...(entry.month ? { month: entry.month } : {}),
      ...(entry.day_start ? { day_start: entry.day_start } : {}),
      ...patch,
    });
  return (
    <>
      {calendar.months && (
        <>
          <select
            aria-label="month"
            value={entry.month ?? ""}
            onChange={(ev) => whole({ month: ev.target.value })}
            className="rounded border border-slate-300 bg-white px-1 py-0.5"
          >
            {calendar.months.map((m) => <option key={m}>{m}</option>)}
          </select>
          <input
            aria-label="day"
            type="number"
            min={1}
            max={days}
            defaultValue={entry.day_start ?? ""}
            onBlur={(ev) => {
              const day = Number(ev.target.value);
              if (day && day !== entry.day_start) whole({ day_start: day });
            }}
            className="w-12 rounded border border-slate-300 px-1 py-0.5"
          />
          <span className="text-slate-500">to</span>
          <input
            aria-label="last day"
            type="number"
            min={1}
            max={days}
            defaultValue={entry.day_end ?? ""}
            placeholder="—"
            title="For an entry that spans days. Empty it for one day."
            onBlur={(ev) => {
              const to = ev.target.value ? Number(ev.target.value) : null;
              if (to !== (entry.day_end ?? null)) onMove({ day_end: to });
            }}
            className="w-12 rounded border border-slate-300 px-1 py-0.5"
          />
        </>
      )}
      {calendar.eraFirst && <span className="text-slate-500">{calendar.era}</span>}
      <input
        aria-label="year"
        type="number"
        min={1}
        defaultValue={entry.year}
        onBlur={(ev) => {
          const year = Number(ev.target.value);
          if (year && year !== entry.year) whole({ year });
        }}
        className="w-16 rounded border border-slate-300 px-1 py-0.5"
      />
      {!calendar.eraFirst && <span className="text-slate-500">{calendar.era}</span>}
    </>
  );
}
