import type { PendingHistories, PendingHistory } from "./api";

/**
 * The timeline entries a check found to send, on both timelines: new titled
 * entries to create, and live ones whose update differs from what they were
 * last sent, with the fields that moved. All are ticked; one taken out stays
 * as it is on the site until the next check offers it again.
 *
 * Edits made on the chronology page used to go out one entry at a time from
 * that page. They still can, but a run of them goes from here in one job.
 */

const BOOK = { ce: "CE", ad: "AD" } as const;

const FIELD: Record<string, string> = {
  title: "title", content: "text", significance: "significance", year: "date",
  month: "date", day: "date", endingYear: "date", endingMonth: "date",
  endingDay: "date", displayRange: "date", category: "type", article: "article",
  location: "location", species: "species", characters: "characters",
  organizations: "organizations",
};

function changed(e: PendingHistory): string {
  if (e.kind === "new") return "new, created public";
  return [...new Set(e.fields.map((f) => FIELD[f] ?? f))].join(", ");
}

export default function Timelines({
  found, skipped, busy, onToggle, onSend,
}: {
  found: PendingHistories;
  skipped: Set<string>;
  busy: boolean;
  onToggle: (id: string) => void;
  onSend: (entries: PendingHistory[]) => void;
}) {
  const id = (e: PendingHistory) => `${e.book}:${e.key}`;
  const ticked = found.entries.filter((e) => !skipped.has(id(e)));

  if (found.error) {
    return (
      <p className="mt-4 rounded border border-red-200 bg-red-50 p-2 text-[11px] text-red-800">
        The timelines could not be checked: {found.error}
      </p>
    );
  }
  if (found.entries.length === 0 && found.unreadable.length === 0) {
    return (
      <p className="mt-4 text-[11px] text-slate-400">
        Timelines: nothing to send
        {found.untitled > 0 && ` · ${found.untitled} new entr${
          found.untitled === 1 ? "y has" : "ies have"} no title yet`}
      </p>
    );
  }

  return (
    <div className="mt-4 rounded border border-amber-200 bg-amber-50 p-3 text-xs">
      <div className="mb-2 flex items-center gap-3">
        <strong className="text-slate-700">
          {found.entries.length} timeline entr{found.entries.length === 1 ? "y" : "ies"} to send
        </strong>
        <button
          onClick={() => onSend(ticked)}
          disabled={busy || ticked.length === 0}
          className="rounded bg-amber-700 px-2 py-0.5 text-xs font-medium text-white disabled:bg-slate-300"
        >
          {`Send ${ticked.length} timeline entr${ticked.length === 1 ? "y" : "ies"}`}
        </button>
        {found.untitled > 0 && (
          <span className="text-[11px] text-slate-500">
            {found.untitled} new entr{found.untitled === 1 ? "y has" : "ies have"} no title
            yet, and wait on the chronology page
          </span>
        )}
      </div>
      <ul className="space-y-0.5">
        {found.entries.map((e) => (
          <li key={id(e)}>
            <label className="flex items-baseline gap-2">
              <input
                type="checkbox"
                checked={!skipped.has(id(e))}
                onChange={() => onToggle(id(e))}
                aria-label={`Send ${e.title}`}
              />
              <span className="w-7 shrink-0 font-mono text-[10px] text-slate-500">{BOOK[e.book]}</span>
              <span className="w-28 shrink-0 font-mono text-[11px] text-slate-500">{e.heading}</span>
              <span className="truncate font-medium text-slate-800">{e.title}</span>
              <span className="shrink-0 text-slate-500">· {changed(e)}</span>
            </label>
          </li>
        ))}
      </ul>
      {found.unreadable.length > 0 && (
        <p className="mt-2 text-[11px] text-red-800">
          Could not read: {found.unreadable.map((u) => `${u.heading} (${u.reason})`).join("; ")}
        </p>
      )}
    </div>
  );
}
