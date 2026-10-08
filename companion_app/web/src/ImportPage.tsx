import { useEffect, useState } from "react";
import type { ImportableArticle } from "./api";
import { importArticle, importable, readable } from "./api";

/**
 * Articles made on World Anvil that the corpus has no file for, and a way to
 * bring each one in.
 *
 * The list is read from the site, since an article made there is exactly the
 * one nothing here has fetched. Bringing one in writes its folder and file,
 * fills it the way a pull would, and commits it. Nothing is sent to the site.
 */

const BOX = "w-full rounded border border-slate-300 px-1.5 py-0.5 text-xs";

type Choice = { folder: string; era: string };

/** The drop-down's own value for naming a folder that does not exist yet. */
const NEW = "(new folder)";

export default function ImportPage({
  onClose,
  onImported,
}: {
  onClose: () => void;
  onImported: (slug: string) => void;
}) {
  const [articles, setArticles] = useState<ImportableArticle[] | null>(null);
  const [folders, setFolders] = useState<string[]>([]);
  const [eras, setEras] = useState<string[]>([]);
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const [doing, setDoing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [showOnboarding, setShowOnboarding] = useState(false);
  // What reading the world's list found about the saved copies.
  const [sweep, setSweep] = useState<{ retired: string[]; gone: string[]; held: string }>(
    { retired: [], gone: [], held: "" });
  // Rows where a new folder is being named rather than one picked.
  const [naming, setNaming] = useState<Record<string, boolean>>({});

  function load() {
    setError(null);
    setArticles(null);
    importable()
      .then((found) => {
        setArticles(found.articles);
        setFolders(found.folders);
        setSweep({ retired: found.retired ?? [], gone: found.goneButFiled ?? [],
                   held: found.sweepHeld ?? "" });
        setEras(found.eras);
        setChoices(Object.fromEntries(
          found.articles.map((a) => [a.id, { folder: a.folder, era: a.era }])));
      })
      .catch((e) => setError(readable(e)));
  }

  useEffect(load, []);

  function choose(id: string, change: Partial<Choice>) {
    setChoices((was) => ({ ...was, [id]: { ...was[id], ...change } }));
  }

  async function bring(a: ImportableArticle) {
    const choice = choices[a.id];
    setDoing(a.id);
    setError(null);
    setSaid(null);
    try {
      const done = await importArticle(a.id, choice.folder, choice.era);
      const words = [`Brought ${a.title} into ${choice.folder}/${done.slug}.`];
      if (done.unpulled.length) {
        words.push(`Left out, since the titles would not find the same articles: ` +
          done.unpulled.map((u) => u.label).join(", ") + ".");
      }
      if (done.failed.length) {
        words.push(`Did not read back as the site holds it: ${done.failed.join(", ")}. ` +
          "Not committed.");
      }
      setSaid(words.join(" "));
      setArticles((was) => (was ?? []).filter((x) => x.id !== a.id));
      onImported(done.slug);
    } catch (e) {
      setError(readable(e));
    } finally {
      setDoing(null);
    }
  }

  const shown = (articles ?? []).filter((a) => showOnboarding || !a.onboarding);
  const onboarding = (articles ?? []).filter((a) => a.onboarding).length;

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Import</h1>
        <p className="flex-1 text-xs text-slate-500">
          articles on World Anvil that have no file here · bringing one in writes
          its folder and commits it, and sends nothing to the site
        </p>
        <button
          onClick={load}
          disabled={doing !== null || articles === null}
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
        >
          Read again
        </button>
        <button onClick={onClose} className="text-xs text-slate-500 hover:text-slate-800">
          Close
        </button>
      </header>

      <div className="flex-1 overflow-y-auto px-6 py-4 text-sm">
        {error && <p className="mb-3 text-red-700">{error}</p>}
        {said && <p className="mb-3 text-emerald-800">{said}</p>}
        {sweep.retired.length > 0 && (
          <p className="mb-3 text-xs text-slate-600">
            World Anvil no longer has {sweep.retired.join(", ")}, so the saved
            copies were moved to <span className="font-mono">schemas/deleted/</span>.
          </p>
        )}
        {sweep.gone.length > 0 && (
          <p className="mb-3 text-xs text-amber-800">
            World Anvil no longer has {sweep.gone.join(", ")}, but a file in the
            corpus still names {sweep.gone.length === 1 ? "it" : "them"}. Delete
            the file or create the article again; nothing was moved.
          </p>
        )}
        {sweep.held && <p className="mb-3 text-xs text-amber-800">{sweep.held}.</p>}

        {articles === null && !error && (
          <p className="text-slate-500">Reading the world's articles from World Anvil…</p>
        )}

        {articles !== null && shown.length === 0 && (
          <p className="text-slate-600">
            Every article on World Anvil has a file here.
          </p>
        )}

        {shown.length > 0 && (
          <table className="w-full table-fixed border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-left text-slate-500">
                <th className="w-[30%] py-1 font-medium">article</th>
                <th className="w-[30%] py-1 font-medium">folder</th>
                <th className="w-[14%] py-1 font-medium">era</th>
                <th className="py-1" />
              </tr>
            </thead>
            <tbody>
              {shown.map((a) => {
                const choice = choices[a.id] ?? { folder: "", era: "post-fall" };
                return (
                  <tr key={a.id} className="border-b border-slate-100 align-top">
                    <td className="py-2 pr-3">
                      <div className="font-medium text-slate-800">
                        {a.url ? (
                          <a href={a.url} target="_blank" rel="noreferrer" className="hover:underline">
                            {a.title}
                          </a>
                        ) : a.title}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        {a.template}
                        {a.category && ` · ${a.category}`}
                        {` · ${a.state ?? "?"}`}
                        {` · ${a.prose ? `${a.prose} characters` : "no prose"}`}
                      </div>
                      {a.sameTitle && (
                        <div className="mt-0.5 text-[11px] text-amber-800">
                          The corpus already has {a.sameTitle}. This may be a second
                          copy left on the site.
                        </div>
                      )}
                      {!a.known && (
                        <div className="mt-0.5 text-[11px] text-red-700">
                          The template reference has no {a.template} template, so
                          this cannot come in.
                        </div>
                      )}
                    </td>
                    <td className="py-2 pr-3">
                      {/* Every folder there is, as a plain list. A new one is
                          its own choice, and only then is a name typed. */}
                      <select
                        value={naming[a.id] ? NEW : choice.folder}
                        onChange={(e) => {
                          const picked = e.target.value;
                          setNaming((was) => ({ ...was, [a.id]: picked === NEW }));
                          choose(a.id, { folder: picked === NEW ? "" : picked });
                        }}
                        aria-label={`folder for ${a.title}`}
                        className={BOX}
                      >
                        <option value="">(choose a folder)</option>
                        {folders.map((f) => <option key={f} value={f}>{f}</option>)}
                        <option value={NEW}>a new folder…</option>
                      </select>
                      {naming[a.id] && (
                        <input
                          value={choice.folder}
                          onChange={(e) => choose(a.id, { folder: e.target.value })}
                          placeholder="starverse/species"
                          aria-label={`new folder for ${a.title}`}
                          className={`${BOX} mt-1`}
                        />
                      )}
                    </td>
                    <td className="py-2 pr-3">
                      <select
                        value={choice.era}
                        onChange={(e) => choose(a.id, { era: e.target.value })}
                        aria-label={`era for ${a.title}`}
                        className={BOX}
                      >
                        {eras.map((era) => <option key={era} value={era}>{era}</option>)}
                      </select>
                    </td>
                    <td className="py-2 text-right">
                      <button
                        onClick={() => void bring(a)}
                        disabled={doing !== null || !a.known || !choice.folder.trim()}
                        className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
                      >
                        {doing === a.id ? "Bringing in…" : "Bring in"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}

        {onboarding > 0 && (
          <label className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-500">
            <input
              type="checkbox"
              checked={showOnboarding}
              onChange={(e) => setShowOnboarding(e.target.checked)}
            />
            show World Anvil's own onboarding articles ({onboarding})
          </label>
        )}
      </div>
    </div>
  );
}
