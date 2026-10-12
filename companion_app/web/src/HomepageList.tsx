import { useEffect, useState } from "react";
import type { HomepageResult, HomepageSettings } from "./api";
import { homepageSettings, readable, refreshHomepage, saveHomepage } from "./api";
import { blockName, homepageNews, homepageWords } from "./homepageWords";

/**
 * The front page's list of the articles most recently made or changed.
 *
 * World Anvil's own Recent Articles section only shows articles picked by hand
 * in its editor, which the API cannot do, so the list is written into one of
 * the world's four homepage blocks instead. It is rewritten after every
 * publish; this is where it is switched on and off, sized, placed, and
 * rewritten on demand.
 */

const BOX = "rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs";

/** The list's outcome, said beside a publish that rewrote it. Nothing unless
 *  an article came onto or went off the list, or the rewrite failed. */
export function HomepageNote({ result }: { result?: HomepageResult | null }) {
  const words = homepageNews(result);
  if (!words) return null;
  return (
    <span className={result?.error ? "text-amber-700" : "text-slate-500"}>
      {" "}{words}
    </span>
  );
}

export default function HomepageList() {
  const [held, setHeld] = useState<HomepageSettings | null>(null);
  const [draft, setDraft] = useState<{ enabled: boolean; count: number; block: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [shown, setShown] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    homepageSettings()
      .then((s) => {
        // Said in the panel rather than thrown during render, where it would
        // take the whole World page down with it.
        if (!Array.isArray(s.blocks) || typeof s.count !== "number") {
          throw new Error("the backend's answer about the front page's list was not readable");
        }
        setHeld(s);
        setDraft({ enabled: s.enabled, count: s.count, block: s.block });
      })
      .catch((e) => setError(readable(e)));
  }, []);

  if (!held || !draft) {
    return error ? <p className="text-xs text-red-700">{error}</p> : null;
  }

  const changed = draft.enabled !== held.enabled || draft.count !== held.count
    || draft.block !== held.block;

  async function run(work: () => Promise<HomepageResult>) {
    setBusy(true);
    setError(null);
    setSaid(null);
    try {
      const result = await work();
      setSaid(homepageWords(result));
      setShown(result.articles ?? []);
      const now = await homepageSettings();
      setHeld(now);
      setDraft({ enabled: now.enabled, count: now.count, block: now.block });
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Recent articles on the front page">
      <h2 className="text-sm font-semibold">Recent articles on the front page</h2>
      <p className="mb-2 text-[11px] text-slate-500">
        World Anvil's own Recent Articles section only shows articles picked by
        hand in its editor. This writes the most recently made or changed
        articles, public and not Drafts, into one of the front page's blocks,
        and rewrites it after every publish.
      </p>
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-700">
        <label className="flex items-center gap-1.5">
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(e) => setDraft({ ...draft, enabled: e.target.checked })}
          />
          keep the list
        </label>
        <label className="flex items-center gap-1.5">
          show
          <select
            aria-label="how many articles"
            value={draft.count}
            onChange={(e) => setDraft({ ...draft, count: Number(e.target.value) })}
            className={BOX}
          >
            {Array.from({ length: held.most }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
          articles
        </label>
        <label className="flex items-center gap-1.5">
          in
          <select
            aria-label="which block"
            value={draft.block}
            onChange={(e) => setDraft({ ...draft, block: e.target.value })}
            className={BOX}
          >
            {held.blocks.map((b) => <option key={b} value={b}>{blockName(b)}</option>)}
          </select>
        </label>
        <button
          onClick={() => void run(() => saveHomepage(draft))}
          disabled={busy || !changed}
          className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          {busy ? "Working…" : "Save"}
        </button>
        <button
          onClick={() => void run(refreshHomepage)}
          disabled={busy || changed}
          title={changed ? "Save first" : "Rewrite the list on World Anvil now"}
          className="rounded border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
        >
          Rewrite it now
        </button>
      </div>
      {error && <p className="mt-2 text-xs text-red-700">{error}</p>}
      {said && <p className="mt-2 text-xs text-emerald-800">{said}</p>}
      {shown.length > 0 && (
        <ol className="mt-1 ml-5 list-decimal text-xs text-slate-600">
          {shown.map((t, i) => <li key={`${i}:${t}`}>{t}</li>)}
        </ol>
      )}
    </section>
  );
}
