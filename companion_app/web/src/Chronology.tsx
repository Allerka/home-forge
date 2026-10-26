import { useEffect, useState } from "react";
import type { Book, ChronologyLinks, Entity } from "./api";
import { chronologyLinks, listEntities } from "./api";
import ChronologyBook from "./ChronologyBook";

/**
 * The chronology page: the Common Era chronology and the AD one for Legacy of
 * Meridia, which goes to its own timeline in its own calendar. Each is the
 * same `ChronologyBook`; switching between them changes only which entries are
 * listed. What an entry can be linked to is the world's, and is read once here
 * for both.
 */

const BOOKS: [Book, string][] = [["ce", "Common Era"], ["ad", "Legacy of Meridia (AD)"]];

export default function Chronology({ onClose }: { onClose: () => void }) {
  const [book, setBook] = useState<Book>("ce");
  const [links, setLinks] = useState<ChronologyLinks | null>(null);
  const [articles, setArticles] = useState<Entity[]>([]);

  function readLinks() {
    chronologyLinks().then(setLinks).catch(() => {});
  }
  useEffect(() => {
    readLinks();
    listEntities().then((r) => setArticles(r.entities)).catch(() => {});
  }, []);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Chronology</h1>
        <div className="flex items-center gap-1">
          {BOOKS.map(([value, label]) => (
            <button
              key={value}
              onClick={() => setBook(value)}
              className={`rounded border px-2 py-0.5 text-xs font-medium ${
                book === value
                  ? "border-slate-800 bg-slate-800 text-white"
                  : "border-slate-300 bg-white hover:bg-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <button onClick={onClose} className="ml-auto text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>
      {/* Keyed by the book, so switching starts the other one fresh. */}
      <ChronologyBook key={book} book={book} links={links} articles={articles}
        onLinked={readLinks} />
    </div>
  );
}
