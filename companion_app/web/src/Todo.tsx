import { useEffect, useState } from "react";
import type { TitleDrift, TodoNote, WorldTodo, WritingTasks } from "./api";
import {
  addTodoNote, listTitleDrift, listWorldTodos, listWritingTasks, readable, removeTodoNote,
  useTitle,
} from "./api";

/**
 * What is left to write, worked out from the corpus rather than kept by hand.
 * Every figure here is counted from the files on each load, so it cannot drift
 * out of step with them the way a checklist does.
 */
export default function Todo({
  onOpen,
  onClose,
}: {
  onOpen: (slug: string) => void;
  onClose: () => void;
}) {
  const [tasks, setTasks] = useState<WritingTasks | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string>("decisions");

  useEffect(() => {
    listWritingTasks().then(setTasks).catch((e) => setError(readable(e)));
  }, []);

  // Titles that differ between a file's heading and World Anvil. Read apart
  // from the rest, since this page otherwise needs no network, and left out
  // when it cannot be read.
  const [drift, setDrift] = useState<TitleDrift | null>(null);
  const [driftBusy, setDriftBusy] = useState(false);
  const [driftNote, setDriftNote] = useState<string | null>(null);
  useEffect(() => {
    listTitleDrift().then(setDrift).catch(() => {});
  }, []);

  // The world's own TODO list, read from the site. Left out when it cannot be
  // read, which on a desktop in offline mode is always.
  const [online, setOnline] = useState<WorldTodo[] | null>(null);
  useEffect(() => {
    listWorldTodos().then((r) => setOnline(r.todos)).catch(() => {});
  }, []);

  async function refreshDrift() {
    setDriftBusy(true);
    setDriftNote(null);
    try {
      setDrift(await listTitleDrift(true));
    } catch (e) {
      setDriftNote(readable(e));
    } finally {
      setDriftBusy(false);
    }
  }

  async function choose(slug: string, side: "file" | "site") {
    setDriftBusy(true);
    setDriftNote(null);
    try {
      await useTitle(slug, side);
      setDrift(await listTitleDrift());
    } catch (e) {
      setDriftNote(readable(e));
    } finally {
      setDriftBusy(false);
    }
  }

  // Entries written here go into the same notes file as the ones written by
  // hand, as `##` sections, and leave it when marked done.
  const [heading, setHeading] = useState("");
  const [detail, setDetail] = useState("");
  const [noteBusy, setNoteBusy] = useState(false);
  const [noteError, setNoteError] = useState<string | null>(null);

  async function changeNotes(act: () => Promise<{ notes: TodoNote[] }>) {
    setNoteBusy(true);
    setNoteError(null);
    try {
      const { notes } = await act();
      setTasks((t) => t && { ...t, notes });
      return true;
    } catch (e) {
      setNoteError(readable(e));
      return false;
    } finally {
      setNoteBusy(false);
    }
  }

  async function addNote() {
    if (await changeNotes(() => addTodoNote(heading, detail))) {
      setHeading("");
      setDetail("");
    }
  }

  if (error) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!tasks) return <div className="p-6 text-sm text-slate-400">Reading the corpus…</div>;

  const c = tasks.counts;
  const sections: {
    id: string;
    label: string;
    count: number;
    hint: string;
    body: React.ReactNode;
  }[] = [
    {
      id: "decisions",
      label: "Rows waiting on a decision",
      count: c.decisions,
      hint: "A value that names no World Anvil field, or names an article that does not exist. Each needs a call rather than prose.",
      body: (
        <div className="space-y-3">
          {tasks.decisions.map((d) => (
            <div key={d.slug}>
              <button
                onClick={() => onOpen(d.slug)}
                className="text-sm font-medium text-sky-700 hover:underline"
              >
                {d.title}
              </button>
              <ul className="mt-1 space-y-0.5">
                {d.rows.map((r, i) => (
                  <li key={i} className="flex gap-2 text-[11px]">
                    <span className="w-40 shrink-0 truncate text-slate-500">{r.label}</span>
                    {r.value && <span className="shrink-0 font-medium">{r.value}</span>}
                    <span className="text-slate-500">{r.why}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ),
    },
    {
      id: "missing",
      label: "Articles something points at",
      count: c.missing,
      hint: "Named by a sidebar row on another article, but nothing by that title exists. Writing one makes the link resolve.",
      body: (
        <ul className="space-y-1 text-xs">
          {tasks.missing.map((m) => (
            <li key={m.title}>
              <span className="font-medium">{m.title}</span>
              <span className="text-slate-500"> · wanted by {m.wanted_by.join(", ")}</span>
            </li>
          ))}
        </ul>
      ),
    },
    {
      id: "uncompiled",
      label: "Prose not yet in template fields",
      count: c.uncompiled,
      hint: "Written before the file convention, so the tooling cannot publish it and the editor shows it as empty.",
      body: (
        <ul className="space-y-1 text-xs">
          {tasks.uncompiled.map((e) => (
            <li key={e.slug}>
              <button onClick={() => onOpen(e.slug)} className="text-sky-700 hover:underline">
                {e.title}
              </button>
              <span className="text-slate-500"> · {e.words} words · {e.template}</span>
            </li>
          ))}
        </ul>
      ),
    },
    {
      id: "gaps",
      label: "Written articles with empty fields",
      count: c.gaps,
      hint: "Has real prose, but some template fields carry nothing. Most templates have fields that stay empty on purpose.",
      body: (
        <ul className="space-y-1 text-xs">
          {tasks.gaps.map((e) => (
            <li key={e.slug}>
              <button onClick={() => onOpen(e.slug)} className="text-sky-700 hover:underline">
                {e.title}
              </button>
              <span className="text-slate-500">
                {" "}· {e.fields.length} empty · {e.words} words
              </span>
            </li>
          ))}
        </ul>
      ),
    },
    {
      id: "thin",
      label: "Started, under 100 words",
      count: c.thin,
      hint: "Something is there, but not much of it.",
      body: (
        <ul className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs">
          {tasks.thin.map((e) => (
            <li key={e.slug}>
              <button onClick={() => onOpen(e.slug)} className="text-sky-700 hover:underline">
                {e.title}
              </button>
              <span className="text-slate-500"> · {e.words}w</span>
            </li>
          ))}
        </ul>
      ),
    },
    {
      id: "empty",
      label: "Empty articles",
      count: c.empty,
      hint: "A name and a few sidebar values, no body. Grouped by folder, since writing a run of one kind is easier than jumping about.",
      body: (
        <div className="space-y-3">
          {Object.entries(
            tasks.empty.reduce<Record<string, typeof tasks.empty>>((acc, e) => {
              (acc[e.folder] ??= []).push(e);
              return acc;
            }, {}),
          ).map(([folder, rows]) => (
            <div key={folder}>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                {folder} ({rows.length})
              </p>
              <ul className="grid grid-cols-3 gap-x-6 gap-y-0.5 text-xs">
                {rows.map((e) => (
                  <li key={e.slug}>
                    <button
                      onClick={() => onOpen(e.slug)}
                      className="text-sky-700 hover:underline"
                    >
                      {e.title}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      ),
    },
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Left to write</h1>
        <p className="flex-1 text-xs text-slate-500">
          Counted from {c.entities} entities on load · nothing here is kept by hand
        </p>
        <button onClick={onClose} className="text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-4">
        {online && online.length > 0 && (
          <div aria-label="World Anvil TODO list" className="mb-4 rounded border border-slate-200 p-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              World Anvil&apos;s TODO list · {online.length}
            </p>
            <table className="mt-1 w-full text-left text-xs">
              <thead className="text-[11px] text-slate-500">
                <tr>
                  <th className="w-16 py-0.5 pr-2 font-medium">Priority</th>
                  <th className="w-24 py-0.5 pr-2 font-medium">Status</th>
                  <th className="py-0.5 pr-2 font-medium">Item</th>
                  <th className="py-0.5 pr-2 font-medium">Description</th>
                  <th className="py-0.5 font-medium">Article</th>
                </tr>
              </thead>
              <tbody>
                {online.map((t) => (
                  <tr key={t.id} className="border-t border-slate-100 align-top">
                    <td className="py-1 pr-2 text-slate-600">{t.priorityName || "–"}</td>
                    <td className="py-1 pr-2 text-slate-600">{t.statusName || "–"}</td>
                    <td className="py-1 pr-2 font-medium">{t.title}</td>
                    <td className="py-1 pr-2 whitespace-pre-wrap text-slate-600">
                      {t.description || <span className="text-slate-400">none</span>}
                    </td>
                    <td className="py-1">
                      {t.article?.slug ? (
                        <button onClick={() => onOpen(t.article!.slug!)}
                          className="text-sky-700 hover:underline">
                          {t.article.title}
                        </button>
                      ) : t.article ? (
                        <span>{t.article.title}</span>
                      ) : (
                        <span className="text-slate-400">none</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div aria-label="Notes" className="mb-4 rounded border border-slate-200 bg-slate-50 p-3">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Notes · {tasks.notesPath}
          </p>
          <ul className="mt-1 space-y-1 text-xs">
            {tasks.notes.map((n) => (
              <li key={n.heading} className="flex items-baseline gap-2">
                <span className="min-w-0 flex-1">
                  <span className="font-medium">{n.heading}</span>
                  {n.gist && <span className="text-slate-500"> — {n.gist}</span>}
                </span>
                <button
                  onClick={() => void changeNotes(() => removeTodoNote(n.heading))}
                  disabled={noteBusy}
                  title="Take this entry out of the notes file; the history keeps it"
                  className="shrink-0 rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50"
                >
                  Done
                </button>
              </li>
            ))}
          </ul>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void addNote();
            }}
            className="mt-2 flex flex-wrap gap-2"
          >
            <input
              value={heading}
              onChange={(e) => setHeading(e.target.value)}
              placeholder="New entry"
              aria-label="New entry"
              className="w-56 rounded border border-slate-300 px-2 py-0.5 text-xs"
            />
            <input
              value={detail}
              onChange={(e) => setDetail(e.target.value)}
              placeholder="Details, if any"
              aria-label="Details"
              className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-0.5 text-xs"
            />
            <button
              type="submit"
              disabled={noteBusy || !heading.trim()}
              className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-40"
            >
              Add
            </button>
          </form>
          {noteError && <p className="mt-1 text-[11px] text-red-700">{noteError}</p>}
        </div>

        {drift && drift.differ.length > 0 && (
          <div
            aria-label="Titles that differ from World Anvil"
            className="mb-4 rounded border border-amber-300 bg-amber-50 p-3"
          >
            <div className="flex items-baseline gap-3">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-amber-900">
                {drift.differ.length} title{drift.differ.length === 1 ? "" : "s"} differ from World Anvil
              </p>
              <span className="text-[11px] text-amber-900/70">
                {drift.age === null
                  ? "the site's titles have not been read"
                  : `the site's titles were read ${Math.max(1, Math.round(drift.age / 60))} min ago`}
              </span>
              <button
                onClick={() => void refreshDrift()}
                disabled={driftBusy}
                className="ml-auto rounded border border-amber-400 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50"
              >
                {driftBusy ? "Reading…" : "Read the site again"}
              </button>
            </div>
            <p className="mt-1 text-[11px] leading-snug text-amber-900/80">
              Using the file&apos;s title sends it to World Anvil on the next push. Using the
              site&apos;s changes the file. Neither writes to the site now.
            </p>
            {driftNote && <p className="mt-1 text-[11px] text-red-700">{driftNote}</p>}
            <ul className="mt-2 space-y-1 text-xs">
              {drift.differ.map((d) => (
                <li key={d.slug} className="flex items-baseline gap-3">
                  <button
                    onClick={() => onOpen(d.slug)}
                    className="w-44 shrink-0 truncate text-left text-sky-700 hover:underline"
                  >
                    {d.file}
                  </button>
                  <span className="text-slate-500">site: {d.site}</span>
                  <span className="ml-auto flex gap-2">
                    <button
                      onClick={() => void choose(d.slug, "file")}
                      disabled={driftBusy}
                      className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50"
                    >
                      Use the file&apos;s
                    </button>
                    <button
                      onClick={() => void choose(d.slug, "site")}
                      disabled={driftBusy}
                      className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50"
                    >
                      Use the site&apos;s
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {sections.map((s) => (
          <div key={s.id} className="border-b border-slate-200 py-2 last:border-0">
            <button
              onClick={() => setOpen(open === s.id ? "" : s.id)}
              className="flex w-full items-baseline gap-3 text-left"
            >
              <span className="w-10 shrink-0 text-right text-lg font-semibold tabular-nums">
                {s.count}
              </span>
              <span className="text-sm font-medium">{s.label}</span>
              <span className="ml-auto text-xs text-slate-400">
                {open === s.id ? "hide" : "show"}
              </span>
            </button>
            {open === s.id && (
              <div className="mt-2 pl-[3.25rem]">
                <p className="mb-2 text-[11px] leading-snug text-slate-500">{s.hint}</p>
                {s.count === 0 ? (
                  <p className="text-xs text-slate-400">Nothing here.</p>
                ) : (
                  s.body
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
