import { useEffect, useState } from "react";
import type { TodoChange, WorldTodo, WorldTodos } from "./api";
import { createTodo, listWorldTodos, readable, updateTodo } from "./api";

/** Archive is the fifth status; the site's two tabs are the list filtered on it. */
const ARCHIVED = 4;

const BLANK = { title: "", description: "", priority: 0, status: 0, article: "" };

/**
 * The world's TODO list on World Anvil: read, added to and changed from here.
 *
 * Every change is sent at once and the item read back, so what the row shows is
 * what the site holds. Left out when the site cannot be read, which on a
 * desktop in offline mode is always.
 */
export default function WorldTodoList({ onOpen }: { onOpen: (slug: string) => void }) {
  const [list, setList] = useState<WorldTodos | null>(null);
  const [tab, setTab] = useState<"open" | "archived">("open");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState(BLANK);
  const [adding, setAdding] = useState(false);

  const [readAt, setReadAt] = useState<Date | null>(null);

  /** Read the list from the site. Nothing is kept here between readings, so
   *  an item added, changed or deleted on World Anvil shows on the next one. */
  async function load(quiet: boolean) {
    setBusy("read");
    if (!quiet) setError(null);
    try {
      const r = await listWorldTodos();
      // An answer without the list and both menus is treated as none.
      if (Array.isArray(r?.todos) && Array.isArray(r.statuses) && Array.isArray(r.priorities)) {
        setList({ ...r, articles: Array.isArray(r.articles) ? r.articles : [] });
        setReadAt(new Date());
      }
    } catch (e) {
      if (!quiet) setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  useEffect(() => {
    void load(true);
    // Once on opening; the button below reads it again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (!list) return null;

  function put(item: WorldTodo) {
    setList((l) => l && {
      ...l,
      todos: l.todos.some((t) => t.id === item.id)
        ? l.todos.map((t) => (t.id === item.id ? item : t))
        : [...l.todos, item],
    });
  }

  async function change(id: string, changes: TodoChange) {
    setBusy(id);
    setError(null);
    try {
      put((await updateTodo(id, changes)).todo);
      return true;
    } catch (e) {
      setError(readable(e));
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function add() {
    setBusy("new");
    setError(null);
    try {
      put((await createTodo(draft)).todo);
      setDraft(BLANK);
      setAdding(false);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  function startEdit(t: WorldTodo) {
    setEditing(t.id);
    setAdding(false);
    setDraft({ title: t.title, description: t.description, priority: t.priority ?? 0,
               status: t.status ?? 0, article: t.article?.id ?? "" });
  }

  const shown = list.todos.filter((t) => (t.status === ARCHIVED) === (tab === "archived"));
  const archivedCount = list.todos.filter((t) => t.status === ARCHIVED).length;
  const select = "rounded border border-slate-300 bg-white px-1 py-0.5 text-xs disabled:opacity-50";

  const fields = (
    <div className="mt-2 grid gap-2 rounded border border-slate-200 bg-slate-50 p-2 text-xs">
      <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })}
        placeholder="Title" aria-label="Title"
        className="rounded border border-slate-300 px-2 py-0.5" />
      <textarea value={draft.description}
        onChange={(e) => setDraft({ ...draft, description: e.target.value })}
        placeholder="Description" aria-label="Description" rows={2}
        className="rounded border border-slate-300 px-2 py-0.5" />
      <div className="flex flex-wrap gap-2">
        <select aria-label="Priority of the item" value={draft.priority} className={select}
          onChange={(e) => setDraft({ ...draft, priority: Number(e.target.value) })}>
          {list.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
        </select>
        <select aria-label="Status of the item" value={draft.status} className={select}
          onChange={(e) => setDraft({ ...draft, status: Number(e.target.value) })}>
          {list.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        <select aria-label="Article" value={draft.article} className={`${select} max-w-xs`}
          onChange={(e) => setDraft({ ...draft, article: e.target.value })}>
          <option value="">No article</option>
          {list.articles.map((a) => <option key={a.id} value={a.id}>{a.title}</option>)}
        </select>
      </div>
    </div>
  );

  return (
    <div aria-label="World Anvil TODO list" className="mb-4 rounded border border-slate-200 p-3">
      <div className="flex items-baseline gap-3">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          World Anvil&apos;s TODO list
        </p>
        <span className="flex gap-1 text-[11px]">
          {(["open", "archived"] as const).map((k) => (
            <button key={k} onClick={() => setTab(k)} aria-pressed={tab === k}
              className={`rounded px-1.5 py-0.5 ${tab === k ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"}`}>
              {k === "open" ? `Open (${list.todos.length - archivedCount})`
                : `Archived (${archivedCount})`}
            </button>
          ))}
        </span>
        {readAt && (
          <span className="ml-auto text-[11px] text-slate-400">
            read at {readAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
        )}
        <button onClick={() => void load(false)} disabled={busy === "read"}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px] disabled:opacity-50">
          {busy === "read" ? "Reading…" : "Read from World Anvil"}
        </button>
        <button onClick={() => { setAdding(!adding); setEditing(null); setDraft(BLANK); }}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-[11px]">
          {adding ? "Cancel" : "Add an item"}
        </button>
      </div>

      {adding && (
        <form onSubmit={(e) => { e.preventDefault(); void add(); }}>
          {fields}
          <button type="submit" disabled={busy === "new" || !draft.title.trim()}
            className="mt-1 rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-40">
            {busy === "new" ? "Adding…" : "Add to World Anvil"}
          </button>
        </form>
      )}
      {error && <p className="mt-1 text-[11px] text-red-700">{error}</p>}

      {shown.length === 0 ? (
        <p className="mt-2 text-xs text-slate-400">Nothing here.</p>
      ) : (
        <table className="mt-1 w-full text-left text-xs">
          <thead className="text-[11px] text-slate-500">
            <tr>
              <th className="w-24 py-0.5 pr-2 font-medium">Priority</th>
              <th className="w-28 py-0.5 pr-2 font-medium">Status</th>
              <th className="py-0.5 pr-2 font-medium">Item</th>
              <th className="py-0.5 pr-2 font-medium">Description</th>
              <th className="py-0.5 pr-2 font-medium">Article</th>
              <th className="w-10 py-0.5"><span className="sr-only">Edit</span></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((t) => editing === t.id ? (
              <tr key={t.id} className="border-t border-slate-100">
                <td colSpan={6} className="py-1">
                  <form onSubmit={(e) => {
                    e.preventDefault();
                    void change(t.id, draft).then((ok) => ok && setEditing(null));
                  }}>
                    {fields}
                    <span className="mt-1 flex gap-2">
                      <button type="submit" disabled={busy === t.id || !draft.title.trim()}
                        className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-white disabled:opacity-40">
                        {busy === t.id ? "Saving…" : "Save"}
                      </button>
                      <button type="button" onClick={() => setEditing(null)}
                        className="rounded border border-slate-300 px-2 py-0.5 text-[11px]">
                        Cancel
                      </button>
                    </span>
                  </form>
                </td>
              </tr>
            ) : (
              <tr key={t.id} className="border-t border-slate-100 align-top">
                <td className="py-1 pr-2">
                  <select aria-label={`Priority of ${t.title}`} value={t.priority ?? ""}
                    disabled={busy === t.id} className={select}
                    onChange={(e) => void change(t.id, { priority: Number(e.target.value) })}>
                    {t.priority === null && <option value="">–</option>}
                    {list.priorities.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
                  </select>
                </td>
                <td className="py-1 pr-2">
                  <select aria-label={`Status of ${t.title}`} value={t.status ?? ""}
                    disabled={busy === t.id} className={select}
                    onChange={(e) => void change(t.id, { status: Number(e.target.value) })}>
                    {t.status === null && <option value="">–</option>}
                    {list.statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
                  </select>
                </td>
                <td className="py-1 pr-2 font-medium">{t.title}</td>
                <td className="whitespace-pre-wrap py-1 pr-2 text-slate-600">
                  {t.description || <span className="text-slate-400">none</span>}
                </td>
                <td className="py-1 pr-2">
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
                <td className="py-1">
                  <button onClick={() => startEdit(t)} aria-label={`Edit ${t.title}`}
                    className="text-[11px] text-sky-700 hover:underline">
                    Edit
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
