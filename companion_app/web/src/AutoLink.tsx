import { useEffect, useMemo, useState } from "react";
import type { LinkProposal, LinkTarget } from "./api";
import { applyLinks, findLinks, readable } from "./api";

/**
 * Links across the whole article at once, where World Anvil's own auto-link
 * takes one block of text at a time.
 *
 * It works on the text the editor holds, saved or not, and what it adds lands
 * there as unsaved work: the editor's own Save writes it, and the warning about
 * leaving with unsaved changes covers it like any other edit.
 *
 * Three ways to go through it. The first mention of each article is the house
 * rule and the default. Every mention is there in case, said to be against the
 * rule. One by one walks every mention and asks; linking one article passes
 * over its later mentions, so skipping the first offers the next instead.
 */

type Mode = "first" | "every" | "review";

const MODES: [Mode, string][] = [
  ["first", "First mention of each (house rule)"],
  ["every", "Every mention (against the house rule)"],
  ["review", "One by one"],
];

// An id in an existing tag, so a review passes over articles already linked.
const LINKED = /@\[[^\]]*\]\([A-Za-z]+:([0-9a-f-]{36})\)/g;

const idOf = (t: LinkTarget) => t.target.split(":")[1];

function Context({ p }: { p: LinkProposal }) {
  return (
    <span className="text-slate-600">
      …{p.before.replace(/\s+/g, " ").slice(-60)}
      <mark className="rounded bg-amber-100 px-0.5 font-medium text-slate-900">{p.matched}</mark>
      {p.after.replace(/\s+/g, " ").slice(0, 60)}…
    </span>
  );
}

/** Which article a proposal goes to: fixed when only one fits, chosen when not. */
function Target({
  p, chosen, onChoose,
}: {
  p: LinkProposal;
  chosen: LinkTarget | null;
  onChoose: (t: LinkTarget | null) => void;
}) {
  if (p.choices.length === 0) {
    return (
      <span className="text-slate-800">
        {p.target!.title} <span className="text-slate-400">({p.target!.kind})</span>
        {p.target!.alias && (
          // Found under another name, so the link shows a name that is not the
          // article's title: worth a second look before it goes in.
          <span className="ml-2 rounded bg-sky-100 px-1 text-[11px] text-sky-800">
            written as {p.target!.alias}
          </span>
        )}
      </span>
    );
  }
  return (
    <select
      aria-label={`which ${p.matched}`}
      value={chosen?.target ?? ""}
      onChange={(ev) => onChoose(p.choices.find((c) => c.target === ev.target.value) ?? null)}
      className="rounded border border-amber-400 bg-white px-1 py-0.5"
    >
      <option value="">which one?</option>
      {p.choices.map((c) => (
        <option key={c.target} value={c.target}>
          {c.detail ? `${c.title} (${c.kind}, ${c.detail})` : `${c.title} (${c.kind})`}
        </option>
      ))}
    </select>
  );
}

export default function AutoLink({
  slug, fields, onApply, onClose,
}: {
  slug: string;
  /** Every field's text as the editor holds it, in the order the article reads. */
  fields: [string, string][];
  onApply: (changed: Record<string, string>) => void;
  onClose: () => void;
}) {
  const [mode, setMode] = useState<Mode>("first");
  const [proposals, setProposals] = useState<LinkProposal[] | null>(null);
  const [chosen, setChosen] = useState<Record<string, LinkTarget | null>>({});
  const [ticked, setTicked] = useState<Set<string>>(new Set());
  const [at, setAt] = useState(0);                 // review: where it has got to
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<number | null>(null);

  const text = useMemo(() => Object.fromEntries(fields), [fields]);

  useEffect(() => {
    let live = true;
    setProposals(null);
    setError(null);
    setAt(0);
    findLinks(slug, text, mode !== "first")
      .then((r) => {
        if (!live) return;
        setProposals(r.proposals);
        setChosen(Object.fromEntries(r.proposals.map((p) => [p.id, p.target])));
        // Ticked from the start where the article is settled; one that could
        // mean several waits for a choice. A review starts with nothing.
        setTicked(new Set(mode === "review" ? []
          : r.proposals.filter((p) => p.target).map((p) => p.id)));
      })
      .catch((e) => live && setError(readable(e)));
    return () => { live = false; };
    // The text is read once per mode: links accepted here change it, and
    // finding them again under the reader would move what is on screen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug, mode]);

  // Articles the text already links, which a review passes over.
  const already = useMemo(() => {
    const out = new Set<string>();
    for (const value of Object.values(text)) {
      for (const m of value.matchAll(LINKED)) out.add(m[1]);
    }
    return out;
  }, [text]);

  // The review's queue: every mention, less those of an article already
  // linked in the text or accepted earlier in this review.
  const queue = useMemo(() => {
    if (!proposals || mode !== "review") return [];
    const taken = new Set(already);
    const out: LinkProposal[] = [];
    for (const p of proposals) {
      const t = chosen[p.id];
      if (t && taken.has(idOf(t)) && !ticked.has(p.id)) continue;
      out.push(p);
      if (t && ticked.has(p.id)) taken.add(idOf(t));
    }
    return out;
  }, [proposals, mode, chosen, ticked, already]);

  const accepted = (proposals ?? []).filter((p) => ticked.has(p.id) && chosen[p.id]);

  async function apply() {
    setBusy(true);
    setError(null);
    try {
      const sent = accepted.map((p) => ({ ...p, target: chosen[p.id] }));
      const result = await applyLinks(slug, text, sent);
      onApply(result.fields);
      setAdded(sent.length);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  function tick(id: string, on: boolean) {
    setTicked((was) => {
      const next = new Set(was);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  const current = mode === "review" ? queue[at] : undefined;

  return (
    <div className="border-b border-sky-200 bg-sky-50 px-6 py-3 text-xs">
      <div className="mb-2 flex items-center gap-3">
        <strong className="text-sm text-sky-900">Links to other articles</strong>
        <select
          aria-label="which mentions"
          value={mode}
          disabled={busy || added !== null}
          onChange={(ev) => setMode(ev.target.value as Mode)}
          className="rounded border border-slate-300 bg-white px-1 py-0.5"
        >
          {MODES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <span className="text-slate-500">
          across the whole article, in the text as it stands here, saved or not
        </span>
        <button onClick={onClose} className="ml-auto text-slate-500 underline">close</button>
      </div>

      {error && <p className="mb-2 text-red-700">{error}</p>}

      {added !== null ? (
        <p className="text-emerald-800">
          Added {added} link{added === 1 ? "" : "s"} to the text. Save to keep them; they
          go to World Anvil with the next push.
        </p>
      ) : proposals === null ? (
        <p className="text-slate-500">Reading the article for names…</p>
      ) : proposals.length === 0 ? (
        <p className="text-slate-600">
          Nothing to link: every name the text mentions is linked already, or names no
          article.
        </p>
      ) : mode === "review" ? (
        <div className="space-y-2">
          {current ? (
            <>
              <p className="text-slate-500">
                {at + 1} of {queue.length} · {current.field}
                {current.repeat && " · a later mention"}
              </p>
              <p><Context p={current} /></p>
              <div className="flex items-center gap-2">
                <span className="text-slate-500">links to</span>
                <Target
                  p={current}
                  chosen={chosen[current.id] ?? null}
                  onChoose={(t) => setChosen((was) => ({ ...was, [current.id]: t }))}
                />
                <button
                  onClick={() => { tick(current.id, true); setAt(at + 1); }}
                  disabled={!chosen[current.id]}
                  className="rounded bg-sky-800 px-2 py-0.5 font-medium text-white disabled:bg-slate-300"
                >
                  Link
                </button>
                <button
                  onClick={() => { tick(current.id, false); setAt(at + 1); }}
                  className="rounded border border-slate-300 bg-white px-2 py-0.5"
                >
                  Skip
                </button>
                {at > 0 && (
                  <button onClick={() => setAt(at - 1)} className="text-slate-500 underline">
                    back
                  </button>
                )}
              </div>
            </>
          ) : (
            <p className="text-slate-600">Gone through every mention.</p>
          )}
          <button
            onClick={() => void apply()}
            disabled={busy || accepted.length === 0}
            className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
          >
            {busy ? "Adding…" : `Add ${accepted.length} link${accepted.length === 1 ? "" : "s"}`}
          </button>
        </div>
      ) : (
        <div className="space-y-2">
          {mode === "every" && (
            <p className="text-amber-800">
              Every mention links, against the house rule of one link per article. The
              later ones are marked.
            </p>
          )}
          <div className="flex gap-3">
            <button
              onClick={() => setTicked(new Set(proposals.filter((p) => chosen[p.id]).map((p) => p.id)))}
              className="text-slate-500 underline"
            >
              all
            </button>
            <button onClick={() => setTicked(new Set())} className="text-slate-500 underline">
              none
            </button>
          </div>
          <ul className="max-h-80 space-y-1 overflow-y-auto">
            {proposals.map((p) => (
              <li key={p.id} className="flex items-baseline gap-2">
                <input
                  type="checkbox"
                  aria-label={`link ${p.matched} in ${p.field}`}
                  checked={ticked.has(p.id)}
                  disabled={!chosen[p.id]}
                  onChange={(ev) => tick(p.id, ev.target.checked)}
                />
                <span className="w-36 shrink-0 truncate text-slate-500" title={p.field}>
                  {p.field}
                </span>
                <span className="min-w-0 flex-1 truncate"><Context p={p} /></span>
                <span className="shrink-0">
                  <Target
                    p={p}
                    chosen={chosen[p.id] ?? null}
                    onChoose={(t) => {
                      setChosen((was) => ({ ...was, [p.id]: t }));
                      tick(p.id, Boolean(t));
                    }}
                  />
                </span>
                {p.repeat && <span className="shrink-0 text-amber-700">repeat</span>}
              </li>
            ))}
          </ul>
          <button
            onClick={() => void apply()}
            disabled={busy || accepted.length === 0}
            className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
          >
            {busy ? "Adding…" : `Add ${accepted.length} link${accepted.length === 1 ? "" : "s"}`}
          </button>
        </div>
      )}
    </div>
  );
}
