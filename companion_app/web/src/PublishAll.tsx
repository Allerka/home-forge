import { useEffect, useRef, useState } from "react";
import type {
  BulkEntry, BulkPlan, BulkPullPlan, BulkPullResult, BulkResult, Uncreated,
} from "./api";
import {
  createAll, planAll, planCandidates, pullAll, pullPlanAll, pushAll, readable,
} from "./api";
import { forget, remember, stored } from "./prefs";

/**
 * What a check found, kept so that opening an article does not throw it away.
 *
 * `prefs` is for view settings — which rows are shown, which headings are
 * folded — and a check result is not one of those. It is here anyway because
 * of what it costs: a hundred and fifty requests and several minutes, lost to
 * a click on an article in the list beside it.
 *
 * What makes that safe is that it carries the moment it was taken. A folded
 * heading is true until somebody unfolds it; a check is true until somebody
 * edits an article, here or on the site. So it comes back saying how old it
 * is, and thrown away with one press.
 */
const KEPT = "publishCheck";

type Kept = {
  /** When the check finished, ISO. Empty means nothing was ever kept. */
  at: string;
  plan: BulkPlan | null;
  chosen: string[];
  uncreated: Uncreated[];
  making: string[];
  back: BulkPullPlan | null;
  bringing: string[];
};

const NOTHING: Kept = {
  at: "", plan: null, chosen: [], uncreated: [], making: [], back: null,
  bringing: [],
};

/** How long ago, in the words somebody would use out loud. */
function since(at: string): string {
  const ms = Date.now() - new Date(at).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "a moment ago";
  const minutes = Math.round(ms / 60000);
  if (minutes < 1) return "just now";
  if (minutes === 1) return "a minute ago";
  if (minutes < 60) return `${minutes} minutes ago`;
  const hours = Math.round(minutes / 60);
  if (hours === 1) return "an hour ago";
  if (hours < 24) return `${hours} hours ago`;
  const days = Math.round(hours / 24);
  return days === 1 ? "yesterday" : `${days} days ago`;
}

/**
 * Publishing several entities at once. Checking and sending stay two separate
 * presses, as they are for a single article: nothing leaves the machine until
 * a plan has been read and the entities to send have been chosen.
 */
export default function PublishAll({
  onClose,
  onPushed,
}: {
  onClose: () => void;
  onPushed: () => void;
}) {
  // Read once, at mount, from whatever the last check left behind.
  const was = useRef(stored<Kept>(KEPT, NOTHING)).current;
  const [plan, setPlan] = useState<BulkPlan | null>(was.plan);
  const [chosen, setChosen] = useState<Set<string>>(new Set(was.chosen));
  // When the kept check was taken, so the page can say rather than imply.
  const [taken, setTaken] = useState(was.at);
  const [result, setResult] = useState<BulkResult | null>(null);
  const [busy, setBusy] = useState<
    "" | "checking" | "pushing" | "creating" | "reading" | "pulling"
  >("");
  // The other direction. A check works out what each file would send, so an
  // article somebody edited on the site reads as a conflict and nothing more.
  // Asking what it holds is a second pass, in the opposite direction.
  const [back, setBack] = useState<BulkPullPlan | null>(was.back);
  const [bringing, setBringing] = useState<Set<string>>(new Set(was.bringing));
  const [brought, setBrought] = useState<BulkPullResult | null>(null);
  // How far a check has got: articles read, of how many, and the one in hand.
  const [read, setRead] = useState({ done: 0, total: 0, now: "" });
  // The same, for the sending half.
  const [sent, setSent] = useState({ done: 0, total: 0, now: "" });
  // Entities with no article on World Anvil at all. A push has nothing to send
  // for one, so they were left out of this page entirely and a new article
  // could sit unpublished while the page that publishes everything said
  // nothing about it. Creating stays its own act, and its own button.
  const [uncreated, setUncreated] = useState<Uncreated[]>(was.uncreated);
  const [making, setMaking] = useState<Set<string>>(new Set(was.making));
  // Reading is a request per article and runs across many batches. Leaving the
  // page stops it rather than letting it go on asking World Anvil for articles
  // nobody is waiting to see.
  const wanted = useRef(true);
  useEffect(() => {
    wanted.current = true;
    return () => {
      wanted.current = false;
    };
  }, []);
  const [everything, setEverything] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!taken && !plan && !back) return;      // nothing worth keeping yet
    remember<Kept>(KEPT, {
      at: taken, plan, chosen: [...chosen], uncreated, making: [...making],
      back, bringing: [...bringing],
    });
  }, [taken, plan, chosen, uncreated, making, back, bringing]);

  function discard() {
    forget(KEPT);
    setPlan(null);
    setChosen(new Set());
    setBack(null);
    setBringing(new Set());
    setUncreated([]);
    setMaking(new Set());
    setTaken("");
    setResult(null);
    setBrought(null);
  }

  // Read in batches rather than as one silent wait. Each article is a request
  // of its own on the backend, so a full check is a hundred-odd of them; asking
  // for a few at a time is what lets the page say where it has got to, and show
  // what it has found so far.
  const BATCH = 4;

  async function check() {
    setBusy("checking");
    setError(null);
    setResult(null);
    setPlan(null);
    setBack(null);
    setBringing(new Set());
    setBrought(null);
    setTaken("");
    setRead({ done: 0, total: 0, now: "" });
    try {
      const candidates = await planCandidates(!everything);
      setUncreated(candidates.uncreated);
      setMaking(new Set(candidates.uncreated.map((u) => u.slug)));
      setRead({ done: 0, total: candidates.slugs.length, now: "" });
      const gathered: BulkPlan = {
        scope: candidates.scope,
        considered: 0,
        tracked: candidates.tracked,
        changedLocally: candidates.changedLocally,
        entries: [],
        unreadable: [],
        uncreated: candidates.uncreated,
      };
      if (candidates.slugs.length === 0) {
        // Nothing to read is still an answer, and worth keeping with its age:
        // "nothing to send, as of an hour ago" is a different statement from
        // "nothing to send".
        setPlan(gathered);
        setTaken(new Date().toISOString());
        return;
      }
      for (let at = 0; at < candidates.slugs.length; at += BATCH) {
        if (!wanted.current) return;
        const batch = candidates.slugs.slice(at, at + BATCH);
        setRead({
          done: at,
          total: candidates.slugs.length,
          now: candidates.titles[batch[0]] ?? batch[0],
        });
        const part = await planAll(!everything, batch);
        gathered.entries = [...gathered.entries, ...part.entries];
        gathered.unreadable = [...gathered.unreadable, ...part.unreadable];
        gathered.considered += part.considered;
        // A batch that read nothing and could not say why for even one article
        // means World Anvil is not answering. The rest would not answer either.
        const dead = part.entries.length === 0 && part.unreadable.length > 0;
        // Sorted the way one whole plan was: most to send first.
        setPlan({
          ...gathered,
          entries: [...gathered.entries].sort(
            (a, b) => b.pending - a.pending || a.title.localeCompare(b.title),
          ),
        });
        setRead({
          done: Math.min(at + BATCH, candidates.slugs.length),
          total: candidates.slugs.length,
          now: "",
        });
        if (dead) {
          setError(part.unreadable[0].reason);
          break;
        }
      }
      setChosen(
        new Set(gathered.entries.filter((e) => e.pending > 0).map((e) => e.slug)),
      );
      setTaken(new Date().toISOString());
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy("");
    }
  }

  /** Ask what World Anvil holds for the articles that have moved there.
   *
   * Reads only. The same batching as the check above, and for the same
   * reason: each article is a request, and leaving the page stops it. */
  async function lookBack(slugs: string[]) {
    setBusy("reading");
    setError(null);
    setBrought(null);
    setBack(null);
    setRead({ done: 0, total: slugs.length, now: "" });
    const titles = new Map((plan?.entries ?? []).map((e) => [e.slug, e.title]));
    const gathered: BulkPullPlan = {
      considered: 0, asked: slugs.length, entries: [], unreadable: [],
      coming: 0,
    };
    try {
      for (let at = 0; at < slugs.length; at += BATCH) {
        if (!wanted.current) return;
        const batch = slugs.slice(at, at + BATCH);
        setRead({
          done: at, total: slugs.length,
          now: titles.get(batch[0]) ?? batch[0],
        });
        const part = await pullPlanAll(batch);
        gathered.entries = [...gathered.entries, ...part.entries];
        gathered.unreadable = [...gathered.unreadable, ...part.unreadable];
        gathered.considered += part.considered;
        gathered.coming += part.coming;
        setBack({ ...gathered, entries: [...gathered.entries] });
        setRead({
          done: Math.min(at + BATCH, slugs.length), total: slugs.length, now: "",
        });
        if (part.entries.length === 0 && part.unreadable.length > 0) {
          setError(part.unreadable[0].reason);
          break;
        }
      }
      // Only the ones with something to bring back start ticked.
      setBringing(new Set(gathered.entries
        .filter((e) => e.sections.length || e.rows.length || e.metadata.length)
        .map((e) => e.slug)));
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy("");
    }
  }

  /** Write what the site holds into each chosen file. Sends nothing. */
  async function bringBack() {
    const slugs = [...bringing];
    if (!window.confirm(
      `Pull ${slugs.length} article${slugs.length === 1 ? "" : "s"} over the ` +
      "local copy? The file is kept first and nothing local is emptied.",
    )) {
      return;
    }
    setBusy("pulling");
    setError(null);
    setSent({ done: 0, total: slugs.length, now: "" });
    const titles = new Map((back?.entries ?? []).map((e) => [e.slug, e.title]));
    const gathered: BulkPullResult = {
      pulled: [], failed: [], quiet: [], verified: false,
    };
    try {
      for (let at = 0; at < slugs.length; at += SENDING) {
        if (!wanted.current) return;
        const batch = slugs.slice(at, at + SENDING);
        setSent({
          done: at, total: slugs.length,
          now: titles.get(batch[0]) ?? batch[0],
        });
        const part = await pullAll(batch);
        gathered.pulled = [...gathered.pulled, ...part.pulled];
        gathered.failed = [...gathered.failed, ...part.failed];
        gathered.quiet = [...gathered.quiet, ...part.quiet];
        gathered.verified =
          gathered.pulled.length > 0 && !gathered.pulled.some((r) => r.failed.length);
        setBrought({ ...gathered });
        setSent({
          done: Math.min(at + SENDING, slugs.length), total: slugs.length, now: "",
        });
        if (part.failed.length && part.pulled.length === 0) break;
      }
      onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy("");
    }
  }

  // Sent a couple at a time, for the same reason they are read that way: each
  // article is a read, a write, a read back and a commit on the backend, so a
  // run of forty is minutes of silence otherwise. Small batches also mean
  // leaving the page stops it within one article rather than forty.
  const SENDING = 2;

  async function send() {
    const slugs = [...chosen];
    if (
      !window.confirm(
        `Push ${slugs.length} article${slugs.length === 1 ? "" : "s"} to World Anvil?`,
      )
    ) {
      return;
    }
    setBusy("pushing");
    setError(null);
    setSent({ done: 0, total: slugs.length, now: "" });
    const titles = new Map((plan?.entries ?? []).map((e) => [e.slug, e.title]));
    const gathered: BulkResult = {
      pushed: [], failed: [], skipped: [], verified: false,
    };
    try {
      for (let at = 0; at < slugs.length; at += SENDING) {
        if (!wanted.current) return;
        const batch = slugs.slice(at, at + SENDING);
        setSent({
          done: at,
          total: slugs.length,
          now: titles.get(batch[0]) ?? batch[0],
        });
        const part = await pushAll(batch);
        gathered.pushed = [...gathered.pushed, ...part.pushed];
        gathered.failed = [...gathered.failed, ...part.failed];
        gathered.skipped = [...gathered.skipped, ...part.skipped];
        gathered.verified =
          gathered.pushed.length > 0 &&
          gathered.pushed.every((row) => row.verified);
        setResult({ ...gathered });
        setSent({
          done: Math.min(at + SENDING, slugs.length),
          total: slugs.length,
          now: "",
        });
        // Nothing sent and nothing skipped means World Anvil is not answering;
        // the rest of the run would fail the same way, one timeout each.
        if (part.pushed.length === 0 && part.failed.length > 0) {
          setError(part.failed[0].reason);
          break;
        }
      }
      setPlan(null);
      onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy("");
    }
  }

  async function make() {
    const slugs = [...making];
    if (
      !window.confirm(
        `Create ${slugs.length} article${slugs.length === 1 ? "" : "s"} on World Anvil?

` +
          "Each arrives as a private draft and stays off the live world until " +
          "you publish it there. Their text is sent by a push afterwards.",
      )
    ) {
      return;
    }
    setBusy("creating");
    setError(null);
    try {
      const done = await createAll(slugs);
      if (done.failed.length > 0) setError(done.failed[0].reason);
      setUncreated((was) =>
        was.filter((u) => !done.created.some((c) => c.slug === u.slug)),
      );
      setMaking(new Set());
      onPushed();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy("");
    }
  }

  function toggle(slug: string) {
    setChosen((was) => {
      const next = new Set(was);
      next.has(slug) ? next.delete(slug) : next.add(slug);
      return next;
    });
  }

  const sendable = plan?.entries.filter((e) => e.pending > 0) ?? [];
  const quiet = plan?.entries.filter((e) => e.pending === 0) ?? [];

  function summary(e: BulkEntry) {
    const parts: string[] = [];
    if (e.fields.length) parts.push(`${e.fields.length} field${e.fields.length === 1 ? "" : "s"}`);
    if (e.links.length) parts.push(`${e.links.length} link${e.links.length === 1 ? "" : "s"}`);
    if (e.panel) parts.push("the sidebar panel");
    if (e.properties?.length) parts.push(e.properties.join(" and "));
    if (e.refused?.length) parts.push(`${e.refused.length} refused`);
    return parts.join(", ");
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Publish</h1>
        <label className="flex items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={everything}
            onChange={(e) => setEverything(e.target.checked)}
          />
          check every tracked article, not only the ones whose text changed
        </label>
        <div className="ml-auto flex items-center gap-3">
          <button
            onClick={check}
            disabled={busy !== ""}
            className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
          >
            {busy === "checking" ? "Checking…" : "Check"}
          </button>
          <button onClick={onClose} className="text-xs text-slate-500 underline">
            back to the editor
          </button>
        </div>
      </header>

      <p className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px] text-slate-500">
        Checking reads each article from World Anvil, one request apiece. By
        default only the articles whose publishable text differs from the
        manifest are read; a link or a composed panel can differ without that
        moving, which is what checking everything is for.
      </p>

      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}

      <div className="flex-1 overflow-y-auto px-6 py-3">
        {busy === "checking" && (
          <div className="mb-3">
            <p className="text-sm text-slate-600">
              {read.total === 0
                ? "Working out which articles to read…"
                : `Read ${read.done} of ${read.total} article${
                    read.total === 1 ? "" : "s"
                  } from World Anvil${read.now ? ` · reading ${read.now}` : ""}`}
            </p>
            {read.total > 0 && (
              <div className="mt-1.5 h-1 w-full overflow-hidden rounded bg-slate-200">
                <div
                  className="h-full bg-amber-600 transition-all duration-200"
                  style={{ width: `${(read.done / read.total) * 100}%` }}
                />
              </div>
            )}
            <p className="mt-1 text-[11px] text-slate-400">
              One request per article, a moment apiece. What has been read so far
              is listed below as it arrives.
            </p>
          </div>
        )}

        {busy === "pushing" && (
          <div className="mb-3">
            <p className="text-sm text-slate-600">
              {`Pushed ${sent.done} of ${sent.total} article${
                sent.total === 1 ? "" : "s"
              }${sent.now ? ` · sending ${sent.now}` : ""}`}
            </p>
            {sent.total > 0 && (
              <div className="mt-1.5 h-1 w-full overflow-hidden rounded bg-slate-200">
                <div
                  className="h-full bg-amber-700 transition-all duration-200"
                  style={{ width: `${(sent.done / sent.total) * 100}%` }}
                />
              </div>
            )}
            <p className="mt-1 text-[11px] text-slate-400">
              Each one is read, written, read back and committed. What has gone
              so far is listed below as it lands; leaving this page stops the
              rest.
            </p>
          </div>
        )}

        {plan && (
          <>
            <p className="mb-3 text-xs text-slate-600">
              {plan.considered} of {plan.tracked} tracked articles read
              {plan.scope === "changed" &&
                ` · ${plan.changedLocally} differ from the manifest`}
              {sendable.length === 0 && busy !== "checking" && " · nothing to send"}
            </p>

            {/* A check kept from an earlier visit. It is worth keeping — a
                full one is a hundred and fifty requests — and it is worth
                saying how old it is, because an article edited since is not
                in it and nothing about the list above would show that. */}
            {taken && busy === "" && (
              <p className="mb-3 flex items-baseline gap-2 text-[11px] text-slate-500">
                <span>
                  Read {since(taken)}. Anything edited since, here or on World
                  Anvil, is not in this.
                </span>
                <button onClick={discard} className="underline">
                  throw it away
                </button>
              </p>
            )}

            {sendable.length > 0 && (
              <>
                <div className="mb-2 flex items-center gap-3">
                  <button
                    onClick={send}
                    disabled={busy !== "" || chosen.size === 0}
                    className="rounded bg-amber-700 px-3 py-1 text-sm font-medium text-white disabled:bg-slate-300"
                  >
                    {busy === "pushing"
                      ? "Pushing…"
                      : `Push ${chosen.size} article${chosen.size === 1 ? "" : "s"}`}
                  </button>
                  <button
                    onClick={() => setChosen(new Set(sendable.map((e) => e.slug)))}
                    className="text-xs text-slate-500 underline"
                  >
                    all
                  </button>
                  <button
                    onClick={() => setChosen(new Set())}
                    className="text-xs text-slate-500 underline"
                  >
                    none
                  </button>
                </div>

                {sendable.map((e) => (
                  <label
                    key={e.slug}
                    className="flex items-baseline gap-3 border-b border-slate-100 py-1.5 text-xs"
                  >
                    <input
                      type="checkbox"
                      checked={chosen.has(e.slug)}
                      onChange={() => toggle(e.slug)}
                    />
                    <span className="w-52 shrink-0 truncate font-medium">{e.title}</span>
                    <span className="text-slate-600">{summary(e)}</span>
                    {e.blocked.length > 0 && (
                      <span className="ml-auto text-[11px] text-slate-400">
                        {e.blocked.length} row
                        {e.blocked.length === 1 ? "" : "s"} still unresolved
                      </span>
                    )}
                  </label>
                ))}
              </>
            )}

            {uncreated.length > 0 && (
              <div className="mt-4 rounded border border-sky-200 bg-sky-50 p-3 text-xs">
                <p className="mb-2 text-slate-700">
                  <strong>
                    {uncreated.length} article
                    {uncreated.length === 1 ? " exists" : "s exist"} here and not
                    on World Anvil.
                  </strong>{" "}
                  A push has nothing to send for one until it has been created.
                  Each arrives as a private draft, off the live world until you
                  publish it there.
                </p>
                {uncreated.map((u) => (
                  <label
                    key={u.slug}
                    className="flex items-baseline gap-3 border-b border-sky-100 py-1 last:border-0"
                  >
                    <input
                      type="checkbox"
                      checked={making.has(u.slug)}
                      onChange={() =>
                        setMaking((was) => {
                          const next = new Set(was);
                          if (next.has(u.slug)) next.delete(u.slug);
                          else next.add(u.slug);
                          return next;
                        })
                      }
                    />
                    <span className="w-52 shrink-0 truncate font-medium">
                      {u.title}
                    </span>
                    <span className="text-slate-500">{u.template}</span>
                  </label>
                ))}
                <button
                  onClick={make}
                  disabled={busy !== "" || making.size === 0}
                  className="mt-2 rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
                >
                  {busy === "creating"
                    ? "Creating…"
                    : `Create ${making.size} as private draft${
                        making.size === 1 ? "" : "s"
                      }`}
                </button>
              </div>
            )}

            {plan.entries.some((e) => e.conflict) && (
              <div className="mt-3 rounded border border-amber-300 bg-amber-50 p-2 text-[11px] text-amber-900">
                <strong>Changed on World Anvil since last read, so not sent:</strong>{" "}
                {plan.entries.filter((e) => e.conflict).map((e) => e.title).join(", ")}.
                <div className="mt-1.5">
                  {/* A check works out what each file would send, so all it can
                      say here is that the site has moved. What it moved to is
                      only knowable by asking the other way round. */}
                  <button
                    onClick={() =>
                      void lookBack(
                        plan.entries.filter((e) => e.conflict).map((e) => e.slug),
                      )
                    }
                    disabled={busy !== ""}
                    className="rounded bg-amber-800 px-2 py-0.5 font-medium text-white disabled:bg-slate-300"
                  >
                    {busy === "reading"
                      ? `Reading ${read.done} of ${read.total}${read.now ? ` · ${read.now}` : ""}…`
                      : "See what's different"}
                  </button>
                </div>
              </div>
            )}

            {back && (() => {
              // Most of these usually have nothing coming. Opening an article
              // in the World Anvil editor saves it, which moves its date
              // without changing a word — so the check calls it a conflict and
              // there is nothing to bring back. Listing seven articles where
              // six say "no change" buries the one that matters.
              const moved = back.entries.filter(
                (e) => e.sections.length || e.rows.length || e.metadata.length);
              const same = back.entries.filter((e) => !moved.includes(e));
              return (
                <div className="mt-3 rounded border border-sky-300 bg-sky-50 p-2 text-[11px] text-sky-900">
                  <strong>
                    {moved.length === 0
                      ? "Nothing to bring back"
                      : `World Anvil holds something newer on ${moved.length} article${moved.length === 1 ? "" : "s"}`}
                  </strong>

                  {moved.length > 0 && (
                    <ul className="mt-1.5 space-y-1">
                      {moved.map((e) => (
                        <li key={e.slug}>
                          <label className="flex items-baseline gap-1.5">
                            <input
                              type="checkbox"
                              checked={bringing.has(e.slug)}
                              disabled={busy !== ""}
                              onChange={(ev) => {
                                const next = new Set(bringing);
                                if (ev.target.checked) next.add(e.slug);
                                else next.delete(e.slug);
                                setBringing(next);
                              }}
                            />
                            <span className="font-medium">{e.title}</span>
                          </label>
                          <ul className="ml-5 font-mono text-[11px] text-sky-800">
                            {e.sections.map((label) => (
                              <li key={label}>{label} · the text of the section</li>
                            ))}
                            {e.rows.map((label) => (
                              <li key={label}>{label} · a sidebar value</li>
                            ))}
                            {e.metadata.map((m) => (
                              <li key={m.label}>
                                {m.label} · {m.from} → {m.to}
                              </li>
                            ))}
                          </ul>
                          {e.blank.length > 0 && (
                            <p className="ml-5 text-sky-700">
                              Empty on the site and kept here: {e.blank.join(", ")}
                            </p>
                          )}
                          {e.uncommitted.length > 0 && (
                            <p className="ml-5 text-amber-800">
                              Has work git has not seen; a copy of the file is
                              saved before anything is written.
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}

                  {same.length > 0 && (
                    <p className="mt-2 text-sky-700">
                      {same.length} other{same.length === 1 ? "" : "s"} changed
                      date on the site with nothing to bring back:{" "}
                      {same.map((e) => e.title).join(", ")}. Opening an article
                      in the World Anvil editor saves it, which moves the date
                      without changing the text.
                    </p>
                  )}

                  {back.unreadable.length > 0 && (
                    <p className="mt-1 text-red-800">
                      Could not read:{" "}
                      {back.unreadable.map((u) => `${u.title} (${u.reason})`).join("; ")}
                    </p>
                  )}

                  {moved.length > 0 && (
                    <button
                      onClick={() => void bringBack()}
                      disabled={busy !== "" || bringing.size === 0}
                      className="mt-2 rounded bg-sky-800 px-3 py-1 font-medium text-white disabled:bg-slate-300"
                    >
                      {busy === "pulling"
                        ? `Writing ${sent.done} of ${sent.total}${sent.now ? ` · ${sent.now}` : ""}…`
                        : `Write ${bringing.size} article${bringing.size === 1 ? "" : "s"} into the corpus`}
                    </button>
                  )}
                </div>
              );
            })()}

            {brought && (
              <div className="mt-3 rounded border border-emerald-300 bg-emerald-50 p-2 text-[11px] text-emerald-900">
                <strong>
                  Pulled {brought.pulled.length} article
                  {brought.pulled.length === 1 ? "" : "s"}
                </strong>
                <ul className="mt-1 space-y-0.5">
                  {brought.pulled.map((r) => (
                    <li key={r.slug}>
                      {r.slug}: {r.pulled.join(", ")}
                      {r.failed.length > 0 && (
                        <span className="text-red-800">
                          {" "}· did not land: {r.failed.join(", ")}
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
                {brought.quiet.length > 0 && (
                  <p className="mt-1 text-emerald-700">
                    Already matching: {brought.quiet.map((q) => q.slug).join(", ")}
                  </p>
                )}
                {brought.failed.length > 0 && (
                  <p className="mt-1 text-red-800">
                    Failed: {brought.failed.map((f) => `${f.slug} (${f.reason})`).join("; ")}
                  </p>
                )}
              </div>
            )}

            {quiet.length > 0 && (
              <p className="mt-3 text-[11px] text-slate-400">
                Already matching: {quiet.map((e) => e.title).join(", ")}
              </p>
            )}

            {plan.unreadable.length > 0 && (
              <div className="mt-3 rounded border border-red-200 bg-red-50 p-2 text-[11px] text-red-800">
                Could not read: {plan.unreadable.map((u) => `${u.title} (${u.reason})`).join("; ")}
              </div>
            )}
          </>
        )}

        {result && (
          <div className="space-y-2 text-xs">
            {/* A run where everything failed used to head itself "Pushed 0
                articles, all verified on the site." in green, with the
                failures underneath in red. The headline says the outcome. */}
            <p
              className={`font-medium ${
                result.failed.length === 0
                  ? "text-emerald-800"
                  : result.pushed.length === 0
                    ? "text-red-800"
                    : "text-amber-800"
              }`}
            >
              {result.pushed.length > 0
                ? `Pushed ${result.pushed.length} article${
                    result.pushed.length === 1 ? "" : "s"
                  }${result.verified ? ", all verified on the site." : "."}`
                : result.failed.length > 0
                  ? "Nothing was pushed."
                  : "Nothing needed pushing."}
              {result.failed.length > 0 &&
                ` ${result.failed.length} failed.`}
            </p>
            {result.pushed.map((r) => (
              <p key={r.slug} className="text-slate-600">
                <span className="font-medium">{r.slug}</span> · {r.pushed.join(", ")}
                {r.failed.length > 0 && (
                  <span className="text-red-700"> · {r.failed.join(", ")} did not land</span>
                )}
                {r.commit?.committed ? (
                  <span className="text-slate-400"> · {r.commit.sha}</span>
                ) : r.commit && r.commit.reason !== "nothing to commit" ? (
                  <span className="text-amber-700"> · not committed: {r.commit.reason}</span>
                ) : null}
              </p>
            ))}
            {result.skipped.length > 0 && (
              <p className="text-slate-400">
                Nothing to send for: {result.skipped.map((s) => s.slug).join(", ")}
              </p>
            )}
            {result.failed.length > 0 && (
              <div className="rounded border border-red-200 bg-red-50 p-2 text-red-800">
                {result.failed.map((f) => (
                  <p key={f.slug}>
                    <span className="font-medium">{f.slug}</span>: {f.reason}
                  </p>
                ))}
              </div>
            )}
          </div>
        )}

        {!plan && !result && busy === "" && (
          <p className="text-sm text-slate-400">
            Press Check to see what a push would send.
          </p>
        )}
      </div>
    </div>
  );
}
