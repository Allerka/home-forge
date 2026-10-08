import { useEffect, useState } from "react";
import type { MapPin, PinArticle, WorldMap } from "./api";
import { linkPins, mapPins, readable } from "./api";
import MapCanvas from "./MapCanvas";

/**
 * The pins on the world's maps, and the article each one links to.
 *
 * Pins were placed before most places had articles, so most link to nothing.
 * Each unlinked pin is offered the article its title names, in a list of every
 * article so the choice can be changed, and an untitled pin can be given one
 * by hand. Nothing is written until Link is pressed, and every link is read
 * back. Chronicle maps are out of the API's reach, so their pins are not here.
 */

const BOX = "w-full rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs";

export default function MapsPage({ onClose }: { onClose: () => void }) {
  const [pins, setPins] = useState<MapPin[] | null>(null);
  const [articles, setArticles] = useState<PinArticle[]>([]);
  const [maps, setMaps] = useState<WorldMap[]>([]);
  // The article chosen for each unlinked pin, by pin id. "" is none.
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [failures, setFailures] = useState<{ title?: string; reason: string }[]>([]);

  function load() {
    setPins(null);
    setError(null);
    mapPins()
      .then((found) => {
        setPins(found.pins);
        setArticles(found.articles);
        setMaps(found.maps);
        setChosen(Object.fromEntries(found.pins.filter((p) => !p.linked)
          .map((p) => [p.id, p.article?.id ?? ""])));
      })
      .catch((e) => setError(readable(e)));
  }

  useEffect(load, []);

  const waiting = (pins ?? []).filter((p) => !p.linked && chosen[p.id]);

  async function link() {
    setBusy(true);
    setError(null);
    setSaid(null);
    setFailures([]);
    try {
      const done = await linkPins(waiting.map((p) => ({ id: p.id, article: chosen[p.id] })));
      setSaid(`Linked ${done.linked.length} pin${done.linked.length === 1 ? "" : "s"}` +
        (done.failed.length ? `; ${done.failed.length} did not take.` : ", each read back."));
      setFailures(done.failed);
      load();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  const byMap = new Map<string, MapPin[]>();
  for (const p of pins ?? []) byMap.set(p.map, [...(byMap.get(p.map) ?? []), p]);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Maps</h1>
        <p className="flex-1 text-xs text-slate-500">
          the pins on the world's maps, and the article each one opens · chronicle
          maps are out of the API's reach
        </p>
        <button
          onClick={() => void link()}
          disabled={busy || waiting.length === 0}
          className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          {busy ? "Linking…" : `Link ${waiting.length} pin${waiting.length === 1 ? "" : "s"}`}
        </button>
        <button
          onClick={load}
          disabled={busy || pins === null}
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
        {failures.length > 0 && (
          <ul className="mb-3 ml-4 list-disc text-xs text-amber-800">
            {failures.map((f, i) => (
              <li key={i}>{f.title ? `${f.title}: ` : ""}{f.reason}</li>
            ))}
          </ul>
        )}
        {pins === null && !error && (
          <p className="text-slate-500">Reading every pin from World Anvil…</p>
        )}
        {pins !== null && maps.length === 0 && (
          <p className="text-slate-600">The world has no maps.</p>
        )}

        {maps.map((world) => [world.title, byMap.get(world.title) ?? [], world] as const)
          .map(([map, rows, world]) => (
          <section key={world.id} className="mb-6">
            <h2 className="mb-1 text-sm font-semibold">{map}</h2>
            <MapCanvas map={world} articles={articles}
                       onChanged={(words) => { setSaid(words); setFailures([]); load(); }} />
            {rows.length === 0 && <p className="text-xs text-slate-500">No pins yet.</p>}
            {rows.length > 0 && (
            <table className="w-full table-fixed border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="w-[30%] py-1 font-medium">pin</th>
                  <th className="py-1 font-medium">opens</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((p) => (
                  <tr key={p.id} className="border-b border-slate-100 align-top">
                    <td className="py-1.5 pr-3 text-slate-800">
                      {p.title || <span className="italic text-slate-400">untitled</span>}
                    </td>
                    <td className="py-1.5">
                      {p.linked ? (
                        <span className="text-slate-600">
                          {p.linked.title || "a link"}
                          {p.linked.field === "targetMap" && " (another map)"}
                        </span>
                      ) : (
                        <>
                          <select
                            aria-label={`article for ${p.title || "an untitled pin"}`}
                            value={chosen[p.id] ?? ""}
                            onChange={(e) => setChosen({ ...chosen, [p.id]: e.target.value })}
                            className={BOX}
                          >
                            <option value="">(leave unlinked)</option>
                            {articles.map((a) => (
                              <option key={a.id} value={a.id}>{a.title} · {a.class}</option>
                            ))}
                          </select>
                          {p.problem && !chosen[p.id] && (
                            <div className="mt-0.5 text-[11px] text-amber-800">{p.problem}</div>
                          )}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            )}
          </section>
        ))}
      </div>
    </div>
  );
}
