import { useEffect, useMemo, useState } from "react";
import type {
  PublishJob, SettleResult, SyncArticle, SyncChoice, SyncDecision, SyncItem, SyncReport,
  SyncSide,
} from "./api";
import { publishJob, readable, startJob, stopJob } from "./api";
import { forget, remember, stored } from "./prefs";
import ImportPage from "./ImportPage";

/**
 * Every difference between the corpus and World Anvil, with a side to pick
 * for each.
 *
 * The scan is a request an article, so what it found is kept here across a
 * reload, with the time it was taken, and the picks with it. Settling checks
 * each article against the site again first, so an old scan can only be
 * refused, never applied over something newer.
 */
const KEPT = "syncReport";

type Kept = {
  report: SyncReport | null;
  /** "" is a pick taken back, kept so a side picked by design stays cleared. */
  choices: Record<string, Record<string, SyncChoice | "">>;
  settled: SettleResult | null;
  /** The last job taken in, so a finished one is taken in once. */
  adopted: string;
};

const NOTHING: Kept = { report: null, choices: {}, settled: null, adopted: "" };

/** Which group a difference falls in, for picking a side for many at once. */
function group(item: SyncItem): string {
  if (item.kind === "title") return "Titles";
  if (item.kind === "state") return "Public or private";
  if (item.kind === "meta") return "Icon and category";
  if (item.kind === "panel") return "Sidebar rows composed into a block";
  if (item.file === null) {
    return item.kind === "section"
      ? "Sections the site has and the file has no heading for"
      : "Sidebar values the site has and the file has no row for";
  }
  if (!item.site) return "Fields the file has and the site has empty";
  return "Fields written differently on each side";
}

/** What taking a side does, in a line. */
function effect(item: SyncItem, side: SyncChoice): string {
  if (side === "leave") return "nothing is written to either side";
  if (side === "file") {
    if (item.kind === "title") return "the push renames the article on World Anvil";
    if (item.kind === "state") return "World Anvil is set to what the file says";
    if (item.file === null) return "the file says it is empty, so the push clears it on World Anvil";
    return "the push sends the file's version";
  }
  if (item.kind === "title") return "the file's heading is renamed";
  if (!item.site) return "the file's version is emptied";
  return "the site's version is written into the file";
}

function since(at: string): string {
  const minutes = Math.round((Date.now() - new Date(at).getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}

function Version({ text, empty }: { text: string | null; empty: string }) {
  if (text === null || text === "") {
    return <p className="text-[11px] italic text-slate-400">{text === null ? empty : "empty"}</p>;
  }
  return (
    <pre className="max-h-40 overflow-y-auto whitespace-pre-wrap break-words font-sans text-[11px] leading-snug text-slate-800">
      {text}
    </pre>
  );
}

/** The two halves of syncing: files that differ from their article, and
 *  articles that have no file at all. */
export type SyncTab = "differences" | "import";

export default function SyncPage({
  tab = "differences",
  onTab = () => {},
  onOpen,
  onClose,
  onSettled,
}: {
  tab?: SyncTab;
  onTab?: (tab: SyncTab) => void;
  onOpen: (slug: string) => void;
  onClose: () => void;
  /** The list of articles has changed: settled, or one brought in. */
  onSettled: () => void;
}) {
  const [was] = useState<Kept>(() => ({ ...NOTHING, ...stored<Kept>(KEPT, NOTHING) }));
  const [report, setReport] = useState<SyncReport | null>(was.report);
  const [choices, setChoices] = useState(was.choices);
  const [settled, setSettled] = useState<SettleResult | null>(was.settled);
  const [adopted, setAdopted] = useState(was.adopted);
  const [job, setJob] = useState<PublishJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [only, setOnly] = useState("");

  const running = Boolean(job?.running) && (job?.kind === "sync" || job?.kind === "settle");

  useEffect(() => {
    if (running) return;
    if (!report && !settled) return;
    remember<Kept>(KEPT, { report, choices, settled, adopted });
  }, [running, report, choices, settled, adopted]);

  /** Every item's pick: the one made, or the side taken by design. */
  function sideOf(a: SyncArticle, item: SyncItem): SyncChoice | undefined {
    const made = choices[a.slug]?.[item.id];
    if (made === "") return undefined;
    return made ?? item.only ?? undefined;
  }

  function take(j: PublishJob) {
    setJob(j);
    if (j.kind === "sync" && j.result) {
      setReport(j.result as SyncReport);
    }
    if (!j.running && j.id !== adopted && (j.kind === "sync" || j.kind === "settle")) {
      setAdopted(j.id);
      if (j.error) setError(j.error);
      if (j.kind === "sync") {
        setChoices({});
        setSettled(null);
      }
      if (j.kind === "settle" && j.result) {
        const done = j.result as SettleResult;
        setSettled(done);
        // Settled in full: off the list. The rest stay, picks and all.
        const gone = new Set(done.settled
          .filter((s) => !s.failed.length && !s.remaining.length).map((s) => s.slug));
        setReport((r) => r && { ...r, articles: r.articles.filter((a) => !gone.has(a.slug)) });
        setChoices((c) => Object.fromEntries(Object.entries(c).filter(([s]) => !gone.has(s))));
        onSettled();
      }
    }
  }

  useEffect(() => {
    publishJob().then(take).catch(() => {});
    // Once, on opening: whatever the backend last ran.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!running) return;
    let wanted = true;
    const timer = window.setInterval(() => {
      publishJob().then((j) => wanted && take(j)).catch(() => {});
    }, 1000);
    return () => {
      wanted = false;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  async function scan() {
    setError(null);
    try {
      take(await startJob("sync"));
    } catch (e) {
      setError(readable(e));
    }
  }

  /** Pick, or with null take the pick back. */
  function pick(slug: string, id: string, side: SyncChoice | null) {
    setChoices((c) => ({ ...c, [slug]: { ...(c[slug] ?? {}), [id]: side ?? "" } }));
  }

  /** Pick a side for every item that can take it, in these articles and,
   *  given a group, only in that group. */
  function pickAll(side: SyncSide, articles: SyncArticle[], within?: string) {
    setChoices((c) => {
      const next = { ...c };
      for (const a of articles) {
        const mine = { ...(next[a.slug] ?? {}) };
        for (const item of a.items) {
          if (within && group(item) !== within) continue;
          if (!item.sides[side]) mine[item.id] = side;
        }
        next[a.slug] = mine;
      }
      return next;
    });
  }

  const articles = report?.articles ?? [];
  const groups = useMemo(() => {
    const counts = new Map<string, number>();
    for (const a of articles) for (const item of a.items) {
      counts.set(group(item), (counts.get(group(item)) ?? 0) + 1);
    }
    return [...counts.entries()];
  }, [articles]);

  const shown = only
    ? articles.filter((a) => a.items.some((i) => group(i) === only))
    : articles;
  const ready = articles.filter((a) => a.items.length > 0
    && a.items.every((i) => sideOf(a, i)));
  const undecided = articles.reduce(
    (n, a) => n + a.items.filter((i) => !sideOf(a, i)).length, 0);
  const total = articles.reduce((n, a) => n + a.items.length, 0);

  async function settle() {
    const decisions: SyncDecision[] = ready.map((a) => ({
      slug: a.slug,
      updateDate: a.updateDate,
      choices: Object.fromEntries(a.items.map((i) => [i.id, sideOf(a, i) as SyncChoice])),
    }));
    const pushes = decisions.reduce(
      (n, d) => n + Object.values(d.choices).filter((s) => s === "file").length, 0);
    const pulls = decisions.reduce(
      (n, d) => n + Object.values(d.choices).filter((s) => s === "site").length, 0);
    if (!window.confirm(
      `Settle ${decisions.length} article${decisions.length === 1 ? "" : "s"}: `
      + `${pushes} difference${pushes === 1 ? "" : "s"} sent to World Anvil from the files, `
      + `${pulls} written into the files from World Anvil. Each article is committed.`)) return;
    setError(null);
    setSettled(null);
    try {
      take(await startJob("settle", { decisions }));
    } catch (e) {
      setError(readable(e));
    }
  }

  function discard() {
    forget(KEPT);
    setReport(null);
    setChoices({});
    setSettled(null);
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-3 border-b border-slate-200 px-6 py-3">
        <h2 className="text-base font-semibold">Sync with World Anvil</h2>
        <span role="tablist" className="flex gap-1">
          {([
            ["differences", "Differences"],
            ["import", "Only on World Anvil"],
          ] as [SyncTab, string][]).map(([t, label]) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => onTab(t)}
              className={`rounded px-2 py-0.5 text-xs font-medium ${
                tab === t ? "bg-slate-800 text-white" : "text-slate-700 hover:bg-slate-100"}`}>
              {label}
            </button>
          ))}
        </span>
        {tab === "differences" && report && !running && (
          <span className="text-xs text-slate-500">scanned {since(report.takenAt)}</span>
        )}
        <span className="ml-auto flex gap-2">
          {tab !== "differences" ? null : running ? (
            <button onClick={() => void stopJob().then(take)}
              className="rounded border border-slate-300 px-3 py-1 text-xs">
              Stop
            </button>
          ) : (
            <button onClick={() => void scan()}
              className="rounded bg-slate-800 px-3 py-1 text-xs font-medium text-white">
              {report ? "Scan again" : "Scan everything"}
            </button>
          )}
          {tab === "differences" && report && !running && (
            <button onClick={discard} className="rounded border border-slate-300 px-3 py-1 text-xs">
              Discard
            </button>
          )}
          <button onClick={onClose} className="rounded border border-slate-300 px-3 py-1 text-xs">
            Close
          </button>
        </span>
      </div>

      {/* This page stays open across the switch, so a scan taken and the
          sides picked are still here on coming back. */}
      {tab === "import" && (
        <div className="min-h-0 flex-1">
          <ImportPage onImported={onSettled} />
        </div>
      )}

      <div className={`flex-1 overflow-y-auto px-6 py-4 ${tab === "import" ? "hidden" : ""}`}>
        {!report && !running && (
          <p className="max-w-2xl text-sm text-slate-600">
            Reads every article on World Anvil against its file and lists each difference with
            both versions: text, sidebar values and links, the title, the icon and category, and
            whether it is public. Nothing is written until you pick a side for every difference
            in an article and settle it. The scan takes a few minutes.
          </p>
        )}

        {running && job && (
          <p className="mb-3 text-xs text-sky-800">
            {job.kind === "sync" ? "Scanning" : "Settling"}{" "}
            {job.total > 0 ? `${job.done} of ${job.total}` : "…"}
            {job.now ? ` · ${job.now}` : ""}
            {job.stopping ? " · stopping" : ""}
          </p>
        )}
        {error && <p className="mb-3 text-xs text-red-700">{error}</p>}

        {settled && (
          <div className="mb-4 rounded border border-slate-200 bg-slate-50 p-3 text-xs">
            <p className="font-medium">
              Settled {settled.settled.filter((s) => !s.failed.length && !s.remaining.length).length},{" "}
              {settled.failed.length} refused
            </p>
            <ul className="mt-1 space-y-0.5">
              {settled.settled.map((s) => (
                <li key={s.slug}>
                  <span className="font-medium">{s.title}</span>
                  {s.fromFile.length > 0 && <span> · sent: {s.fromFile.join(", ")}</span>}
                  {s.fromSite.length > 0 && <span> · taken: {s.fromSite.join(", ")}</span>}
                  {s.left?.length > 0 && <span> · left: {s.left.join(", ")}</span>}
                  {s.failed.length > 0 && (
                    <span className="text-red-700"> · did not land: {s.failed.join(", ")}</span>
                  )}
                  {s.remaining.length > 0 && (
                    <span className="text-amber-800"> · still differ: {s.remaining.join(", ")}</span>
                  )}
                </li>
              ))}
              {settled.failed.map((f) => (
                <li key={f.slug} className="text-red-700">
                  <span className="font-medium">{f.slug}</span>: {f.reason}
                </li>
              ))}
            </ul>
          </div>
        )}

        {report && (
          <>
            <p className="mb-3 text-xs text-slate-600">
              {report.considered} of {report.tracked} articles read · {report.agreeing} agree ·{" "}
              {articles.length} differ, {total} difference{total === 1 ? "" : "s"} in all
              {(report.paired ?? 0) > 0 &&
                ` · ${report.paired} link${report.paired === 1 ? "" : "s"} left to the other end of their pair`}
              {report.categories.refiled > 0 &&
                ` · ${report.categories.refiled} file(s) refiled after categories moved on the site`}
              {report.categories.error && ` · categories not read: ${report.categories.error}`}
            </p>

            {(report.gone.length > 0 || report.untracked.length > 0
              || report.uncreated.length > 0 || report.unreadable.length > 0) && (
              <div className="mb-4 space-y-1 rounded border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
                {report.gone.length > 0 && (
                  <p>
                    <span className="font-medium">No longer on World Anvil:</span>{" "}
                    {report.gone.map((g) => g.title).join(", ")}. The file is all that is left.
                  </p>
                )}
                {report.untracked.length > 0 && (
                  <p>
                    <span className="font-medium">On World Anvil with no file:</span>{" "}
                    {report.untracked.map((u) => u.title).join(", ")}.{" "}
                    <button onClick={() => onTab("import")} className="underline">
                      Only on World Anvil
                    </button>{" "}
                    brings them in.
                  </p>
                )}
                {report.uncreated.length > 0 && (
                  <p>
                    <span className="font-medium">Not created on World Anvil yet:</span>{" "}
                    {report.uncreated.length} file{report.uncreated.length === 1 ? "" : "s"}; the
                    Publish page creates them.
                  </p>
                )}
                {report.unreadable.map((u) => (
                  <p key={u.slug} className="text-red-700">
                    <span className="font-medium">{u.title}</span> could not be read: {u.reason}
                  </p>
                ))}
              </div>
            )}

            {articles.length > 0 && (
              <div className="sticky top-0 z-10 -mx-6 mb-3 border-b border-slate-200 bg-white px-6 py-2">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <select value={only} onChange={(e) => setOnly(e.target.value)}
                    className="rounded border border-slate-300 px-1 py-0.5">
                    <option value="">Every kind of difference ({total})</option>
                    {groups.map(([g, n]) => (
                      <option key={g} value={g}>{g} ({n})</option>
                    ))}
                  </select>
                  <button onClick={() => pickAll("file", shown, only || undefined)}
                    className="rounded border border-slate-300 px-2 py-0.5">
                    Keep the file&apos;s for all shown
                  </button>
                  <button onClick={() => pickAll("site", shown, only || undefined)}
                    className="rounded border border-slate-300 px-2 py-0.5">
                    Take World Anvil&apos;s for all shown
                  </button>
                  <span className="ml-auto text-slate-500">
                    {undecided} undecided · {ready.length} article{ready.length === 1 ? "" : "s"} ready
                  </span>
                  <button onClick={() => void settle()}
                    disabled={running || ready.length === 0}
                    className="rounded bg-slate-800 px-3 py-1 font-medium text-white disabled:opacity-40">
                    Settle {ready.length}
                  </button>
                </div>
              </div>
            )}

            {articles.length === 0 && !running && (
              <p className="text-sm text-slate-600">Every article reads the same on both sides.</p>
            )}

            <div className="space-y-4">
              {shown.map((a) => {
                const items = only ? a.items.filter((i) => group(i) === only) : a.items;
                return (
                  <div key={a.slug} className="rounded border border-slate-200">
                    <div className="flex flex-wrap items-baseline gap-3 border-b border-slate-200 bg-slate-50 px-3 py-1.5">
                      <button onClick={() => onOpen(a.slug)}
                        className="text-sm font-medium text-sky-700 hover:underline">
                        {a.title}
                      </button>
                      <span className="text-[11px] text-slate-500">{a.template}</span>
                      {a.url && (
                        <a href={a.url} target="_blank" rel="noreferrer"
                          className="text-[11px] text-sky-700 hover:underline">
                          on World Anvil
                        </a>
                      )}
                      {a.conflict && (
                        <span className="text-[11px] text-amber-800">changed on the site since the app last read it</span>
                      )}
                      {a.uncommitted && (
                        <span className="text-[11px] text-amber-800">holds uncommitted work</span>
                      )}
                      <span className="ml-auto flex gap-2 text-[11px]">
                        <button onClick={() => pickAll("file", [a])} className="hover:underline">all the file&apos;s</button>
                        <button onClick={() => pickAll("site", [a])} className="hover:underline">all the site&apos;s</button>
                      </span>
                    </div>
                    {(a.elsewhere?.length ?? 0) > 0 && (
                      <p className="border-b border-slate-100 px-3 py-1 text-[11px] text-slate-500">
                        Not listed, since the article at the other end holds the link or is
                        where it is set: {a.elsewhere!.join(", ")}
                      </p>
                    )}
                    {a.notes.length > 0 && (
                      <ul className="border-b border-slate-100 px-3 py-1 text-[11px] text-slate-500">
                        {a.notes.map((n) => <li key={n}>{n}</li>)}
                      </ul>
                    )}
                    <div className="divide-y divide-slate-100">
                      {items.map((item) => {
                        const side = sideOf(a, item);
                        return (
                          <div key={item.id} className="px-3 py-2">
                            <p className="mb-1 text-xs">
                              <span className="font-medium">{item.label}</span>
                              <span className="text-slate-400"> · {group(item)}</span>
                            </p>
                            <div className="grid grid-cols-2 gap-3">
                              {(["file", "site"] as SyncSide[]).map((s) => {
                                const why = item.sides[s];
                                const chosen = side === s;
                                return (
                                  <button key={s}
                                    onClick={() => !why && pick(a.slug, item.id, chosen ? null : s)}
                                    disabled={Boolean(why)}
                                    aria-pressed={chosen}
                                    title={why || effect(item, s)}
                                    className={`rounded border p-2 text-left ${
                                      chosen ? "border-sky-600 bg-sky-50 ring-1 ring-sky-600"
                                        : why ? "cursor-not-allowed border-slate-200 opacity-50"
                                        : "border-slate-200 hover:border-slate-400"}`}>
                                    <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                                      {s === "file" ? "This file" : "World Anvil"}
                                      {chosen && " · keeping this"}
                                    </p>
                                    <Version text={s === "file" ? item.file : item.site}
                                      empty={item.kind === "section" ? "no heading in the file"
                                        : "no row in the file"} />
                                    {chosen && (
                                      <p className="mt-1 text-[10px] text-sky-800">{effect(item, s)}</p>
                                    )}
                                    {why && <p className="mt-1 text-[10px] text-slate-500">{why}</p>}
                                  </button>
                                );
                              })}
                            </div>
                            {item.leavable && (
                              <button
                                onClick={() => pick(a.slug, item.id, side === "leave" ? null : "leave")}
                                aria-pressed={side === "leave"}
                                title={effect(item, "leave")}
                                className={`mt-1 rounded border px-2 py-0.5 text-[11px] ${
                                  side === "leave" ? "border-sky-600 bg-sky-50 text-sky-900 ring-1 ring-sky-600"
                                    : "border-slate-200 text-slate-600 hover:border-slate-400"}`}>
                                {side === "leave" ? "Leaving both as they are" : "Leave both as they are"}
                              </button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
