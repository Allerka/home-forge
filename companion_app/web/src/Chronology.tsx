import { useEffect, useMemo, useState } from "react";
import type {
  ChronologyEntry, ChronologyLinks, ChronologySurvey, Entity, EntryRelated,
} from "./api";
import {
  addChronology,
  chronologyLinks,
  editChronology,
  listChronology,
  listEntities,
  publishAllChronology,
  publishChronology,
  pushedAllSummary,
  updateChronology,
  readable,
} from "./api";
import EntryLinks from "./EntryLinks";
import { linkSummary } from "./linkSummary";
import LegacyChronology from "./LegacyChronology";
import { useBoxSize } from "./boxSize";

/**
 * The chronology, read out of the markdown that owns it. Dates and prose are
 * edited in that file; what belongs to the editor alone — the title an entry
 * carries on the timeline, and how significant it is — is set here.
 */
/** The Meridia year: ten months of 28 days. */
const MONTHS = [
  "Primo", "Secundo", "Tertio", "Quarto", "Quinto",
  "Sexto", "Septimo", "Octavo", "Nono", "Decimo",
];

// What an entry is worth on the timeline when nobody has said otherwise.
const SIGNIFICANCE_DEFAULT = 2;

const LEVELS = [
  "Milestone / Era changing",
  "Major / Global",
  "Important / National",
  "Minor / Regional",
  "Trivial / Personal",
  "Not significant",
];

export default function Chronology({ onClose }: { onClose: () => void }) {
  // Which chronology is shown: Common Era, or the AD one for Legacy of
  // Meridia, which goes to its own timeline in its own calendar.
  const [book, setBook] = useState<"ce" | "ad">("ce");
  const [data, setData] = useState<ChronologySurvey | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "unpushed" | "untitled">("all");
  const [open, setOpen] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [summary, setSummary] = useState("");
  // The prose belongs to the markdown, and now so does editing it.
  const [writing, setWriting] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [adding, setAdding] = useState(false);
  // One size each for the two boxes, shared by every entry: both open fresh
  // for each entry written.
  const newBox = useBoxSize("chronologyNewEntry", 4);
  const entryBox = useBoxSize("chronologyEntryText", 6);
  // The entry whose Type and links are open, and what they can be set to.
  const [linking, setLinking] = useState<string | null>(null);
  const [links, setLinks] = useState<ChronologyLinks | null>(null);
  const [articles, setArticles] = useState<Entity[]>([]);
  const [fresh, setFresh] = useState({
    year: "", month: MONTHS[0], day: "1", to: "", title: "",
    significance: String(SIGNIFICANCE_DEFAULT), body: "",
  });

  function load() {
    listChronology().then(setData).catch((e) => setError(readable(e)));
  }
  useEffect(load, []);
  useEffect(() => {
    chronologyLinks().then(setLinks).catch(() => {});
    listEntities().then((r) => setArticles(r.entities)).catch(() => {});
  }, []);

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
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function saveText(entry: ChronologyEntry) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editChronology(entry.key, { body: text }));
      setWriting(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function saveLinks(entry: ChronologyEntry, related: EntryRelated) {
    setBusy(entry.key);
    setError(null);
    try {
      replace(await editChronology(entry.key, { related }));
      setLinking(null);
      // A Type set here is offered for the others from now on.
      chronologyLinks().then(setLinks).catch(() => {});
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function saveDate(entry: ChronologyEntry, month: string, day: number) {
    setBusy(entry.key);
    setError(null);
    try {
      // The key is made of the date, so moving an entry renames it. Reloading
      // is simpler than tracking that through a list held in memory.
      await editChronology(entry.key, { month, day_start: day, year: entry.year });
      load();
      setWriting(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  // What the form cannot send, said before it is pressed rather than after.
  const wrong =
    fresh.to && !fresh.day
      ? "A last day needs a first one."
      : fresh.to && Number(fresh.to) < Number(fresh.day)
        ? "The last day falls before the first."
        : fresh.to && Number(fresh.to) > 28
          ? "A month is 28 days."
          : fresh.day && Number(fresh.day) > 28
            ? "A month is 28 days."
            : "";

  async function addEntry() {
    setBusy("new");
    setError(null);
    try {
      const made = await addChronology({
        year: Number(fresh.year),
        month: fresh.month,
        day_start: Number(fresh.day),
        day_end: fresh.to ? Number(fresh.to) : null,
        body: fresh.body,
        title: fresh.title.trim() || undefined,
        significance: Number(fresh.significance),
      });
      setAdding(false);
      setFresh({
        year: "", month: MONTHS[0], day: "1", to: "", title: "",
        significance: String(SIGNIFICANCE_DEFAULT), body: "",
      });
      load();
      // Straight into the title, unless the form already gave it one.
      if (!made.titled) {
        setOpen(made.key);
        setDraft(made.title);
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function saveSpan(entry: ChronologyEntry, to: number | null) {
    setBusy(entry.key);
    setError(null);
    try {
      // Sent on its own, and null on purpose: that is what clears a range.
      await editChronology(entry.key, { day_end: to });
      load();
      setWriting(null);
    } catch (e) {
      setError(readable(e));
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
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function sendAll(count: number) {
    if (
      !window.confirm(
        `Create ${count} entr${count === 1 ? "y" : "ies"} on the World Anvil ` +
          "timeline? Each is public.",
      )
    ) {
      return;
    }
    setBusy("all");
    setError(null);
    setSummary("");
    try {
      setSummary(pushedAllSummary(await publishAllChronology()));
      load();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  async function send(entry: ChronologyEntry) {
    if (
      !window.confirm(
        `Create "${entry.title}" on the World Anvil timeline? It is public.`,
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
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  const switcher = (
    <div className="flex items-center gap-1">
      {([["ce", "Common Era"], ["ad", "Legacy of Meridia (AD)"]] as const).map(
        ([value, label]) => (
          <button
            key={value}
            onClick={() => setBook(value)}
            className={`rounded border px-2 py-0.5 text-xs font-medium ${
              book === value
                ? "border-slate-800 bg-slate-800 text-white"
                : "border-slate-300 bg-white hover:bg-slate-100"
            }`}
          >
            {label}
          </button>
        ),
      )}
    </div>
  );

  if (book === "ad") {
    return (
      <div className="flex h-full flex-col overflow-hidden">
        <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
          <h1 className="text-lg font-semibold">Chronology</h1>
          {switcher}
          <button onClick={onClose} className="ml-auto text-xs text-slate-500 underline">
            back to the editor
          </button>
        </header>
        <LegacyChronology
          links={links}
          articles={articles}
          onLinked={() => chronologyLinks().then(setLinks).catch(() => {})}
        />
      </div>
    );
  }

  if (error && !data) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!data) return <div className="p-6 text-sm text-slate-400">Reading the chronology…</div>;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Chronology</h1>
        {switcher}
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
          {(data.entries.filter((e) => !e.wa_id && e.titled).length > 0) && (
            <button
              onClick={() =>
                void sendAll(data.entries.filter((e) => !e.wa_id && e.titled).length)}
              disabled={busy !== null}
              title="Create every titled entry not yet on World Anvil, public"
              className="rounded bg-amber-700 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
            >
              {busy === "all"
                ? "Pushing…"
                : `Push all (${data.entries.filter((e) => !e.wa_id && e.titled).length})`}
            </button>
          )}
          <button
            onClick={() => setAdding(!adding)}
            className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100"
          >
            {adding ? "cancel" : "New entry"}
          </button>
          <button onClick={onClose} className="text-xs text-slate-500 underline">
            back to the editor
          </button>
        </div>
      </header>

      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        Dates and prose live in <span className="font-mono">{data.source}</span>, which is
        authoritative for them. Titles, significance, Type and links are the timeline's own
        and are set here.
      </p>

      {adding && (
        <div className="space-y-2 border-b border-slate-200 bg-slate-50 px-6 py-3">
          <div className="flex items-center gap-2 text-xs">
            <input
              autoFocus
              aria-label="day"
              type="number"
              min={1}
              max={28}
              value={fresh.day}
              onChange={(ev) => setFresh({ ...fresh, day: ev.target.value })}
              className="w-14 rounded border border-slate-300 px-1 py-1"
            />
            <span className="text-slate-500">to</span>
            <input
              aria-label="last day"
              type="number"
              min={1}
              max={28}
              value={fresh.to}
              onChange={(ev) => setFresh({ ...fresh, to: ev.target.value })}
              placeholder="—"
              title="For an entry that spans days. Leave it empty for one day."
              className="w-14 rounded border border-slate-300 px-1 py-1"
            />
            <select
              aria-label="month"
              value={fresh.month}
              onChange={(ev) => setFresh({ ...fresh, month: ev.target.value })}
              className="rounded border border-slate-300 bg-white px-1 py-1"
            >
              {MONTHS.map((m) => <option key={m}>{m}</option>)}
            </select>
            <span className="text-slate-500">CE</span>
            <input
              aria-label="year"
              type="number"
              min={1}
              value={fresh.year}
              onChange={(ev) => setFresh({ ...fresh, year: ev.target.value })}
              placeholder="1016"
              className="w-20 rounded border border-slate-300 px-1 py-1"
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
              disabled={
                busy === "new" || !fresh.year || !fresh.body.trim() || Boolean(wrong)
              }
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
                  title="Send this entry's title, significance, text, Type and links to World Anvil again"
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
                    <select
                      aria-label="month"
                      value={e.month}
                      onChange={(ev) => void saveDate(e, ev.target.value, e.day_start)}
                      className="rounded border border-slate-300 bg-white px-1 py-0.5"
                    >
                      {LEVELS.length > 0 &&
                        MONTHS.map((m) => <option key={m}>{m}</option>)}
                    </select>
                    <input
                      aria-label="day"
                      type="number"
                      min={1}
                      max={28}
                      defaultValue={e.day_start}
                      onBlur={(ev) => {
                        const day = Number(ev.target.value);
                        if (day && day !== e.day_start) void saveDate(e, e.month, day);
                      }}
                      className="w-12 rounded border border-slate-300 px-1 py-0.5"
                    />
                    <span className="text-slate-500">to</span>
                    <input
                      aria-label="last day"
                      type="number"
                      min={1}
                      max={28}
                      defaultValue={e.day_end ?? ""}
                      placeholder="—"
                      title="For an entry that spans days. Empty it for one day."
                      onBlur={(ev) => {
                        const to = ev.target.value ? Number(ev.target.value) : null;
                        if (to !== (e.day_end ?? null)) void saveSpan(e, to);
                      }}
                      className="w-12 rounded border border-slate-300 px-1 py-0.5"
                    />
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
