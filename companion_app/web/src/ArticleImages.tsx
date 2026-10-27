import { useEffect, useState } from "react";
import type { ArticleImage, ImageSlot, LibraryImage } from "./api";
import { imageLibrary, readable, setArticleImage } from "./api";

/**
 * The pictures an article holds, and putting one in.
 *
 * Only three templates declare an image field — person, organization and
 * formation — and every article has a cover whatever its template says. Ten of
 * the entity templates here declare none at all, Species among them, and on
 * those a picture can only be an `[img:id]` tag written into the text. The
 * panel says so rather than showing an empty control.
 *
 * Uploading is not offered because it cannot be done: World Anvil's own
 * documentation says the image endpoint will not take a binary. What can be
 * done is attaching one that is already on the site, which is what this is.
 */
export default function ArticleImages({
  slug,
  images,
  slots: given,
  onChanged,
}: {
  slug: string;
  /** What the article carries now, from the reading the page already took. */
  images: ArticleImage[];
  /** Which fields it could carry, from that same reading. */
  slots: ImageSlot[];
  onChanged: (next: ArticleImage[]) => void;
}) {
  const [slots, setSlots] = useState<ImageSlot[] | null>(given);
  const [library, setLibrary] = useState<LibraryImage[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    setSlots(given);
    setOpen(false);
  }, [slug, given]);

  useEffect(() => {
    if (!open || library.length) return;
    imageLibrary().then((r) => setLibrary(r.images)).catch((e) => setError(readable(e)));
  }, [open, library.length]);

  async function put(key: string, id: number | null) {
    setBusy(key);
    setError(null);
    try {
      const result = await setArticleImage(slug, key, id);
      onChanged(result.images);
      setSlots((was) =>
        (was ?? []).map((s) => (s.key === key ? { ...s, id: result.id } : s)));
      if (!result.verified) {
        setError("World Anvil took the change but did not keep it.");
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(null);
    }
  }

  if (slots === null) return null;
  if (slots.length === 0) {
    return (
      <p className="px-6 pb-2 text-[11px] text-slate-400">
        This template has no image field. A picture here has to be an{" "}
        <span className="font-mono">[img:id|nolink]</span> tag in the text; the
        world&apos;s pictures are written with <span className="font-mono">nolink</span>, so
        they do not link to their image page.
      </p>
    );
  }

  const held = new Map(images.map((i) => [i.key, i]));

  return (
    <div className="border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px]">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-medium text-slate-500">Pictures</span>
        {slots.map((slot) => (
          <span key={slot.key} className="flex items-baseline gap-1">
            <span className="text-slate-500">{slot.label}</span>
            {open ? (
              <select
                aria-label={slot.label}
                value={slot.id ?? ""}
                disabled={busy === slot.key}
                onChange={(e) => void put(slot.key, e.target.value ? Number(e.target.value) : null)}
                className="max-w-[12rem] rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
              >
                <option value="">
                  {busy === slot.key ? "sending…" : "(none)"}
                </option>
                {/* Titles repeat — three pairs in this library share one, and
                    twenty-odd are called "untitled" — so the id goes on every
                    row. It is the only thing that tells two of them apart. */}
                {library.map((one) => (
                  <option key={one.id} value={one.id}>
                    {(one.title || "untitled") + ` · ${one.id}`}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-slate-600">
                {held.get(slot.key)?.title || (slot.id ? `#${slot.id}` : "none")}
              </span>
            )}
          </span>
        ))}
        <button
          onClick={() => setOpen(!open)}
          className="text-slate-500 underline"
        >
          {open ? "done" : "change"}
        </button>
        <span className="ml-auto text-slate-400">
          uploading is not possible through the API · attach one already there
        </span>
      </div>
      {error && <p className="mt-1 text-red-700">{error}</p>}
    </div>
  );
}
