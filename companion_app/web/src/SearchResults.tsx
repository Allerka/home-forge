import { useEffect, useState } from "react";
import type { SearchHit } from "./api";
import { readable, searchCorpus } from "./api";

/**
 * Full text across the corpus, including the files that are not entities: the
 * chronology, the Star League and technology references, frozen origin
 * drafts. Those cannot be opened in the editor, so they are marked and give
 * their path instead.
 */
export default function SearchResults({
  query,
  onOpen,
}: {
  query: string;
  onOpen: (slug: string) => void;
}) {
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (query.trim().length < 2) {
      setHits(null);
      return;
    }
    // Wait for a pause in typing; a query reads every file in the corpus.
    let live = true;
    setBusy(true);
    const timer = setTimeout(() => {
      searchCorpus(query)
        .then((r) => live && setHits(r.results))
        .catch((e) => live && setError(readable(e)))
        .finally(() => live && setBusy(false));
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query]);

  if (error) return <p className="p-4 text-xs text-red-700">{error}</p>;
  if (!hits) return null;

  if (hits.length === 0) {
    return (
      <p className="p-4 text-sm text-slate-500">
        {busy ? "Searching…" : `Nothing in the corpus holds “${query}”.`}
      </p>
    );
  }

  const groups = [
    { label: "Articles", note: "", rows: hits.filter((h) => h.kind === "entity") },
    {
      label: "Superseded drafts",
      note: "Seed drafts kept for reference. Where one disagrees with canon, canon wins.",
      rows: hits.filter((h) => h.kind === "origin"),
    },
    {
      label: "Reference files",
      note: "Not entities, so they cannot be opened here.",
      rows: hits.filter((h) => h.kind === "reference"),
    },
  ];

  return (
    <div className="pb-4">
      {groups.map(({ label, note, rows }) =>
        rows.length === 0 ? null : (
          <div key={label}>
            <div className="sticky top-0 bg-slate-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {label} ({rows.length})
            </div>
            {note && (
              <p className="bg-slate-50 px-3 py-1 text-[11px] leading-snug text-slate-500">
                {note}
              </p>
            )}
            {rows.map((hit) => (
              <div
                key={hit.folder + hit.title}
                className={`border-b border-slate-200 px-3 py-2 ${
                  hit.slug ? "cursor-pointer hover:bg-slate-100" : ""
                }`}
                onClick={() => hit.slug && onOpen(hit.slug)}
              >
                <div className="flex items-baseline gap-2">
                  <span className="truncate text-sm font-medium">{hit.title}</span>
                  <span className="ml-auto shrink-0 text-[11px] text-slate-400">
                    {hit.total}
                  </span>
                </div>
                <div className="truncate text-[11px] text-slate-400">
                  {hit.kind === "entity" ? hit.template : hit.folder}
                  {hit.kind === "origin" && !hit.compiled && (
                    <span className="ml-1 text-amber-700">
                      · never compiled into an article
                    </span>
                  )}
                </div>
                {hit.matches.slice(0, 2).map((m, i) => (
                  <p key={i} className="mt-1 text-[11px] leading-snug text-slate-600">
                    {m.field && (
                      <span className="font-medium text-slate-500">{m.field}: </span>
                    )}
                    {m.snippet}
                  </p>
                ))}
                {hit.matches.length > 2 && (
                  <p className="mt-1 text-[11px] text-slate-400">
                    and {hit.matches.length - 2} more field
                    {hit.matches.length - 2 === 1 ? "" : "s"}
                  </p>
                )}
              </div>
            ))}
          </div>
        ),
      )}
    </div>
  );
}
