import { useEffect, useState } from "react";
import type { PinArticle, PinType, WorldMap } from "./api";
import { createPin, pinTypes, readable } from "./api";

/**
 * One world map's image with its pins drawn on it, and a pin added by clicking.
 *
 * World Anvil places a pin by image pixels, `x` from the left and `y` up from
 * the bottom. The pins already there are drawn the same way, so if they land
 * where they belong on the image, a click lands where it is meant to as well.
 */

const BOX = "w-full rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs";

type Spot = { x: number; y: number };

export default function MapCanvas({
  map,
  articles,
  onAdded,
}: {
  map: WorldMap;
  articles: PinArticle[];
  onAdded: (said: string) => void;
}) {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [title, setTitle] = useState("");
  const [article, setArticle] = useState("");
  const [type, setType] = useState("");
  const [hidden, setHidden] = useState(false);
  const [types, setTypes] = useState<PinType[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The types are read when a pin is first being placed: the first read of
  // them takes minutes, and a page that only links pins never needs them.
  useEffect(() => {
    if (!spot || types !== null) return;
    pinTypes()
      .then((found) => {
        setTypes(found.types);
        setType((was) => was || found.types.find((t) => t.title === "City, Red")?.id
          || found.types[0]?.id || "");
      })
      .catch((e) => setError(readable(e)));
  }, [spot, types]);

  function place(e: React.MouseEvent<HTMLImageElement>) {
    if (!size) return;
    const box = e.currentTarget.getBoundingClientRect();
    const x = Math.round(((e.clientX - box.left) / box.width) * size.w);
    const y = Math.round((1 - (e.clientY - box.top) / box.height) * size.h);
    setSpot({ x: Math.max(0, Math.min(size.w, x)), y: Math.max(0, Math.min(size.h, y)) });
    setError(null);
  }

  async function add() {
    if (!spot) return;
    setBusy(true);
    setError(null);
    try {
      const made = await createPin({ map: map.id, x: spot.x, y: spot.y, title,
                                     type, article, private: hidden });
      const failed = made.link?.failed[0]?.reason;
      onAdded(`Added ${made.title} to ${map.title}` +
        (made.placed ? "" : ", but it read back somewhere other than where it was put") +
        (failed ? `. It was not linked: ${failed}` : made.link ? ", linked." : "."));
      setSpot(null);
      setTitle("");
      setArticle("");
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  if (!map.image) {
    return <p className="text-xs text-slate-500">This map has no image to place pins on.</p>;
  }

  const at = (x: number | null, y: number | null) => size && x !== null && y !== null
    ? { left: `${(x / size.w) * 100}%`, top: `${(1 - y / size.h) * 100}%` } : null;

  return (
    <div className="mb-3">
      <div className="relative inline-block w-full">
        <img
          src={map.image}
          alt={map.title}
          onLoad={(e) => setSize({ w: e.currentTarget.naturalWidth,
                                   h: e.currentTarget.naturalHeight })}
          onClick={place}
          className="block w-full cursor-crosshair rounded border border-slate-300"
        />
        {map.places.map((p) => {
          const where = at(p.x, p.y);
          return where && (
            <span key={p.id} title={p.title || "untitled"}
                  className="pointer-events-none absolute -translate-x-1/2 -translate-y-full"
                  style={where}>
              {p.picture
                ? <img src={p.picture} alt="" className="h-6 w-auto" />
                : <span className="block h-2.5 w-2.5 translate-y-1/2 rounded-full border border-white bg-slate-800" />}
            </span>
          );
        })}
        {spot && at(spot.x, spot.y) && (
          <span className="pointer-events-none absolute h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white bg-red-600 shadow"
                style={at(spot.x, spot.y)!} aria-label="the new pin" />
        )}
      </div>
      <p className="mt-1 text-[11px] text-slate-500">
        Click the map to place a new pin.
        {spot && ` Placed at ${spot.x} across, ${spot.y} up.`}
      </p>

      {spot && (
        <div className="mt-2 max-w-3xl rounded-md border border-slate-300 bg-white p-3 text-xs shadow-sm">
          <div className="grid grid-cols-2 gap-3">
            <label>
              <span className="mb-0.5 block text-slate-500">title</span>
              <input value={title} onChange={(e) => setTitle(e.target.value)}
                     aria-label="new pin title" className={BOX} />
            </label>
            <label>
              <span className="mb-0.5 block text-slate-500">opens</span>
              <select value={article} aria-label="new pin article"
                      onChange={(e) => {
                        const next = e.target.value;
                        setArticle(next);
                        // The title follows the article until it is typed over.
                        const named = articles.find((a) => a.id === next)?.title;
                        if (named && (!title || articles.some((a) => a.title === title))) {
                          setTitle(named);
                        }
                      }}
                      className={BOX}>
                <option value="">(nothing yet)</option>
                {articles.map((a) => (
                  <option key={a.id} value={a.id}>{a.title} · {a.class}</option>
                ))}
              </select>
            </label>
          </div>

          <div className="mt-3">
            <span className="mb-1 block text-slate-500">
              pin type{types && ` · ${types.length} of them`}
            </span>
            {types === null ? (
              <p className="text-slate-500">
                Reading World Anvil's pin types. The first time takes a few minutes;
                after that they are kept.
              </p>
            ) : (
              <ul role="listbox" aria-label="pin type"
                  className="grid max-h-64 grid-cols-3 gap-1 overflow-y-auto rounded border border-slate-200 p-1">
                {types.map((t) => (
                  <li key={t.id} role="option" aria-selected={t.id === type}>
                    <button
                      onClick={() => setType(t.id)}
                      title={t.tags || t.title}
                      className={`flex w-full items-center gap-2 rounded px-1.5 py-1 text-left ${
                        t.id === type ? "bg-sky-100 ring-1 ring-sky-400" : "hover:bg-slate-50"}`}
                    >
                      {t.picture
                        ? <img src={t.picture} alt="" loading="lazy" className="h-7 w-7 shrink-0 object-contain" />
                        : <span className="h-7 w-7 shrink-0" />}
                      <span className="truncate">{t.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <label className="mt-3 flex items-center gap-1.5 text-slate-600">
            <input type="checkbox" checked={hidden} onChange={(e) => setHidden(e.target.checked)} />
            private, so readers do not see it
          </label>

          {error && <p className="mt-2 text-red-700">{error}</p>}
          <div className="mt-3 flex items-center gap-2">
            <button
              onClick={() => void add()}
              disabled={busy || !title.trim() || !type}
              className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy ? "Adding…" : "Add the pin"}
            </button>
            <button onClick={() => setSpot(null)} className="text-slate-500 underline">
              cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
