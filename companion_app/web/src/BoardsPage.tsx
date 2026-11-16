import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import type { Board, BoardPost, NewBoardPost, WorldBoards } from "./api";
import { listBoards, readable, sendBoardPost } from "./api";
import { useStored } from "./prefs";

/**
 * The world's discussion boards: every thread and reply, and a way to post.
 *
 * Read from World Anvil on opening and on Read again; nothing is kept here.
 * Text is written in markdown and sent as BBCode, as articles are. Every post
 * sent is read back before it is shown as sent. A post made as a character
 * cannot be placed, because World Anvil will not say which thread it is in, so
 * those are listed on their own. Offline, on a desktop, the page says so.
 */

const BOX = "w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm";

type Draft = { title: string; contents: string; ooc: string; asPerson: string };
const BLANK: Draft = { title: "", contents: "", ooc: "", asPerson: "" };

/** Where a form is open: a new thread on a board, or a reply to a thread. */
type Open = { board: string } | { parent: string } | null;

function same(a: Open, b: Open): boolean {
  if (!a || !b) return false;
  return ("board" in a && "board" in b && a.board === b.board)
    || ("parent" in a && "parent" in b && a.parent === b.parent);
}

/** "2026-11-16 18:28:16" as "16 Nov 2026, 18:28". The site's own London time. */
function shown(when: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(when);
  if (!m) return when;
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${Number(m[3])} ${months[Number(m[2]) - 1]} ${m[1]}, ${m[4]}:${m[5]}`;
}

export default function BoardsPage({ onClose }: { onClose: () => void }) {
  const [found, setFound] = useState<WorldBoards | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [open, setOpen] = useState<Open>(null);
  const [draft, setDraft] = useState<Draft>(BLANK);
  const [sending, setSending] = useState(false);
  // The newest post already seen, as the site's date text. Kept in the browser.
  const [seenUpTo, setSeenUpTo] = useStored("boardsSeenUpTo", "");

  function load() {
    setFound(null);
    setError(null);
    listBoards().then(setFound).catch((e) => setError(readable(e)));
  }

  useEffect(load, []);

  const every: BoardPost[] = found
    ? [...found.boards.flatMap((b) => b.threads.flatMap((t) => [t, ...t.replies])),
       ...found.unplaced]
    : [];
  const newest = every.reduce((m, p) => (p.when > m ? p.when : m), "");
  const unseen = every.filter((p) => p.when > seenUpTo).length;

  function begin(where: Open) {
    setOpen(same(open, where) ? null : where);
    setDraft(BLANK);
    setSaid(null);
    setError(null);
  }

  async function send() {
    if (!open) return;
    const post: NewBoardPost = { contents: draft.contents, ooc: draft.ooc,
                                 asPerson: draft.asPerson };
    if ("board" in open) Object.assign(post, { board: open.board, title: draft.title });
    else post.parent = open.parent;
    setSending(true);
    setError(null);
    try {
      const { post: made, note } = await sendBoardPost(post);
      setSaid(`Posted${made.byType === "person" ? ` as ${made.by}` : ""}.${note ? ` ${note}` : ""}`);
      setOpen(null);
      setDraft(BLANK);
      load();
    } catch (e) {
      setError(readable(e));
    } finally {
      setSending(false);
    }
  }

  /** A labeled field of the form, its label above it. */
  const field = (label: string, input: ReactNode, hint?: string) => (
    <label className="grid gap-1">
      <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {label}
        {hint && <span className="ml-2 font-normal normal-case tracking-normal text-slate-400">{hint}</span>}
      </span>
      {input}
    </label>
  );

  // A board that has not said what it shows (an older backend) shows
  // out-of-character text, as General Discussion does.
  const form = (thread: boolean, board: Board | undefined) => (
    <form
      className="mt-3 grid gap-3 rounded-md border border-slate-300 bg-white p-4 shadow-sm"
      onSubmit={(e) => { e.preventDefault(); void send(); }}
    >
      {thread && field("Title",
        <input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })}
          aria-label="Thread title" className={BOX} />)}
      {field("Post",
        <textarea value={draft.contents} rows={6}
          onChange={(e) => setDraft({ ...draft, contents: e.target.value })}
          aria-label="Post text" className={BOX} />, "markdown")}
      {(board?.show?.ooc ?? true) && field("Out of character",
        <textarea value={draft.ooc} rows={2}
          onChange={(e) => setDraft({ ...draft, ooc: e.target.value })}
          aria-label="Out of character" className={BOX} />, "optional")}
      <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 pt-3 text-xs">
        {/* Offered only when the backend names someone a post can be made as. */}
        {(found?.people ?? []).length > 0 && (
          <label className="flex items-center gap-2 text-slate-600">
            Post as
            <select value={draft.asPerson} aria-label="Post as"
              onChange={(e) => setDraft({ ...draft, asPerson: e.target.value })}
              className="rounded border border-slate-300 bg-white px-1 py-0.5 text-xs">
              <option value="">Myself</option>
              {(found?.people ?? []).map((p) => <option key={p.id} value={p.id}>{p.title}</option>)}
            </select>
          </label>
        )}
        <button type="submit"
          disabled={sending || !draft.contents.trim() || (thread && !draft.title.trim())}
          className="ml-auto rounded bg-slate-800 px-3 py-1 text-xs font-medium text-white disabled:opacity-40">
          {sending ? "Sending…" : thread ? "Start the thread" : "Send the reply"}
        </button>
        <button type="button" onClick={() => setOpen(null)}
          className="rounded border border-slate-300 px-3 py-1 text-xs">
          Cancel
        </button>
        {draft.asPerson && (
          <p className="w-full text-amber-700">
            World Anvil will not say which thread a character&apos;s post lands in, so that part
            cannot be checked.
          </p>
        )}
      </div>
    </form>
  );

  function showPost(post: BoardPost, reply = false) {
    const fresh = post.when > seenUpTo;
    return (
      <article key={post.id} aria-label={`Post by ${post.by}`}
        className={`px-4 py-3 ${reply ? "bg-slate-50 pl-8" : ""}`}>
        <header className="mb-2 flex items-center gap-2 text-[11px] text-slate-500">
          {post.image && <img src={post.image} alt="" className="h-6 w-6 rounded-full object-cover" />}
          <span className="text-xs font-semibold text-slate-800">{post.by || "someone"}</span>
          {post.byType === "person" && <span>as a character</span>}
          <span aria-hidden>·</span>
          <span>{shown(post.when)}</span>
          {reply && <span className="text-slate-400">reply</span>}
          {fresh && <span className="rounded bg-sky-100 px-1 text-sky-800">new</span>}
          {post.pinned && <span className="rounded bg-slate-200 px-1">pinned</span>}
          {post.locked && <span className="rounded bg-slate-200 px-1">locked</span>}
        </header>
        <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">{post.contents}</p>
        {post.ooc && (
          <div className="mt-2 rounded border-l-4 border-slate-300 bg-slate-100 px-3 py-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Out of character
            </p>
            <p className="whitespace-pre-wrap text-xs italic text-slate-600">{post.ooc}</p>
          </div>
        )}
        {post.dice && (
          <div className="mt-2 rounded border-l-4 border-amber-300 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
            <span className="font-semibold">Rolled {post.dice.result}</span>{" "}
            ({post.dice.description.replace(/<[^>]+>/g, "")})
          </div>
        )}
        {post.instructions && (
          <div className="mt-2 rounded border-l-4 border-violet-300 bg-violet-50 px-3 py-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-violet-700">
              Storyteller instructions
            </p>
            <p className="whitespace-pre-wrap text-xs text-violet-900">{post.instructions}</p>
          </div>
        )}
      </article>
    );
  }

  /** What a board's own settings allow on a post, as a line under its title. */
  function allows(board: Board): string {
    if (!board.show) return "";
    const on = [board.show.ooc && "out-of-character text", board.show.dice && "dice rolls",
                board.show.instructions && "storyteller instructions"].filter(Boolean);
    return on.length ? `Shows ${on.join(", ")}` : "Shows the post text alone";
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Boards</h1>
        <p className="flex-1 text-xs text-slate-500">
          the world&apos;s discussion boards · written in markdown, sent as BBCode, every post read
          back
        </p>
        {unseen > 0 && (
          <button onClick={() => setSeenUpTo(newest)}
            className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100">
            Mark {unseen} read
          </button>
        )}
        <button onClick={load} disabled={found === null && !error}
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50">
          Read again
        </button>
        <button onClick={onClose} className="text-xs text-slate-500 hover:text-slate-800">
          Close
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-4 text-sm">
        {error && <p className="mb-3 text-red-700">{error}</p>}
        {said && <p className="mb-3 text-emerald-800">{said}</p>}
        {found === null && !error && (
          <p className="text-slate-500">Reading the boards from World Anvil…</p>
        )}
        {found && found.boards.length === 0 && (
          <p className="text-slate-600">The world has no boards.</p>
        )}

        {found?.boards.map((board) => (
          <section key={board.id} aria-label={board.title} className="mb-10">
            <div className="flex items-start gap-3 border-b-2 border-slate-300 pb-2">
              <div className="flex-1">
                <h2 className="text-base font-semibold">{board.title}</h2>
                {board.description && (
                  <p className="text-xs text-slate-600">{board.description}</p>
                )}
                {allows(board) && <p className="text-[11px] text-slate-400">{allows(board)}</p>}
              </div>
              <button onClick={() => begin({ board: board.id })}
                className="rounded border border-slate-300 bg-white px-3 py-1 text-xs font-medium hover:bg-slate-100">
                {same(open, { board: board.id }) ? "Cancel" : "Start a thread"}
              </button>
            </div>
            {same(open, { board: board.id }) && form(true, board)}
            {board.threads.length === 0 && (
              <p className="mt-3 text-xs text-slate-400">No threads yet.</p>
            )}
            {board.threads.map((thread) => (
              <div key={thread.id}
                className="mt-5 overflow-hidden rounded-md border border-slate-300 bg-white shadow-sm">
                <div className="flex items-baseline gap-3 border-b border-slate-200 bg-slate-100 px-4 py-2">
                  <h3 className="flex-1 text-sm font-semibold">{thread.title || "Untitled"}</h3>
                  <span className="text-[11px] text-slate-500">
                    {thread.replies.length} repl{thread.replies.length === 1 ? "y" : "ies"}
                  </span>
                </div>
                <div className="divide-y divide-slate-200">
                  {showPost(thread)}
                  {thread.replies.map((r) => showPost(r, true))}
                </div>
                <div className="border-t border-slate-200 px-4 py-2">
                  {thread.locked ? (
                    <p className="text-[11px] text-slate-400">Locked: no replies.</p>
                  ) : (
                    same(open, { parent: thread.id }) ? form(false, board) : (
                      <button onClick={() => begin({ parent: thread.id })}
                        className="text-xs font-medium text-sky-700 hover:underline">
                        Reply
                      </button>
                    )
                  )}
                </div>
              </div>
            ))}
          </section>
        ))}

        {found && found.unplaced.length > 0 && (
          <section aria-label="Posts with no known thread" className="mb-10">
            <div className="border-b-2 border-slate-300 pb-2">
              <h2 className="text-base font-semibold">Posted as a character, thread unknown</h2>
              <p className="text-xs text-slate-500">
                World Anvil will not say which thread a character&apos;s post belongs to. They are
                listed here, oldest first, until it does.
              </p>
            </div>
            <div className="mt-5 divide-y divide-slate-200 overflow-hidden rounded-md border border-slate-300 bg-white shadow-sm">
              {found.unplaced.map((p) => showPost(p))}
            </div>
          </section>
        )}

        {found && found.unread.length > 0 && (
          <section aria-label="Posts that could not be read" className="mb-6">
            <h2 className="text-sm font-semibold text-amber-800">Could not be read</h2>
            <ul className="ml-4 list-disc text-xs text-amber-800">
              {found.unread.map((u) => <li key={u.id}>{u.title || u.id}: {u.reason}</li>)}
            </ul>
          </section>
        )}

        {(found?.empty?.length ?? 0) > 0 && (
          <p className="text-[11px] text-slate-400">
            {found!.empty!.length} empty post{found!.empty!.length === 1 ? "" : "s"} with no text,
            poster or place left out. World Anvil shows them nowhere either.
          </p>
        )}
      </div>
    </div>
  );
}
