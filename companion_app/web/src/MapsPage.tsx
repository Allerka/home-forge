import { useEffect, useState } from "react";
import type { MapPin, PinArticle, WorldMap } from "./api";
import { mapPins, readable, updatePin } from "./api";
import MapCanvas from "./MapCanvas";
import { offered } from "./pinArticles";
import { useStored } from "./prefs";

/**
 * The pins on the world's maps, and the article each one links to.
 *
 * Each map is shown to work on directly, and below it every pin is listed with
 * its title and the article it opens, both of which can be changed there.
 * Pins were placed before most places had articles, so an unlinked pin starts
 * out offered the article its title names. Nothing is written until Save, and
 * every change is read back. Chronicle maps are out of the API's reach, so
 * their pins are not here.
 */

const BOX = "w-full rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs";

/** What a row of the list holds: a pin's title and the article it opens. */
type Row = { title: string; article: string };

/** The row as World Anvil holds it. A pin opening another map links to no article. */
function heldRow(p: MapPin): Row {
  return { title: p.title,
           article: p.linked && p.linked.field !== "targetMap" ? p.linked.id : "" };
}

/** The row the list starts from: as held, with an unlinked pin's proposal filled in. */
function startRow(p: MapPin): Row {
  const held = heldRow(p);
  return p.linked ? held : { ...held, article: p.article?.id ?? "" };
}

export default function MapsPage({ onClose }: { onClose: () => void }) {
  const [pins, setPins] = useState<MapPin[] | null>(null);
  const [articles, setArticles] = useState<PinArticle[]>([]);
  const [maps, setMaps] = useState<WorldMap[]>([]);
  // Each pin's title and article as the list shows them, by pin id.
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const [failures, setFailures] = useState<{ title?: string; reason: string }[]>([]);
  // Places only unless widened; remembered, since it is how the page is set up.
  const [every, setEvery] = useStored("mapPinsEveryArticle", false);

  function load() {
    setPins(null);
    setError(null);
    mapPins()
      .then((found) => {
        setPins(found.pins);
        setArticles(found.articles);
        setMaps(found.maps);
        setRows(Object.fromEntries(found.pins.map((p) => [p.id, startRow(p)])));
      })
      .catch((e) => setError(readable(e)));
  }

  useEffect(load, []);

  const edited = (pins ?? []).filter((p) => {
    const now = rows[p.id];
    const held = heldRow(p);
    return now && (now.title !== held.title || now.article !== held.article);
  });

  async function save() {
    setBusy(true);
    setError(null);
    setSaid(null);
    setFailures([]);
    const kept: string[] = [];
    const lost: { title?: string; reason: string }[] = [];
    for (const p of edited) {
      const now = rows[p.id];
      const held = heldRow(p);
      try {
        const done = await updatePin(p.id, {
          ...(now.title !== held.title ? { title: now.title } : {}),
          ...(now.article !== held.article ? { article: now.article } : {}),
        });
        if (done.failed.length) {
          lost.push({ title: now.title, reason: `World Anvil did not keep: ${done.failed.join(", ")}` });
        } else {
          kept.push(now.title);
        }
      } catch (e) {
        lost.push({ title: now.title, reason: readable(e) });
      }
    }
    setSaid(`Saved ${kept.length} pin${kept.length === 1 ? "" : "s"}` +
      (lost.length ? `; ${lost.length} did not take.` : ", each read back."));
    setFailures(lost);
    setBusy(false);
    load();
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
        <label className="flex items-center gap-1.5 text-xs text-slate-600"
               title="A pin is offered places to open: locations, settlements and landmarks. This offers every article, for a pin on a nation or anything else.">
          <input type="checkbox" checked={every} onChange={(e) => setEvery(e.target.checked)} />
          Every article
        </label>
        <button
          onClick={() => void save()}
          disabled={busy || edited.length === 0}
          title="Save the titles and links changed in the lists"
          className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          {busy ? "Saving…" : `Save ${edited.length} pin${edited.length === 1 ? "" : "s"}`}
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
          .map(([map, list, world]) => (
          <section key={world.id} className="mb-6">
            <h2 className="mb-1 text-sm font-semibold">{map}</h2>
            <MapCanvas map={world} articles={articles} every={every}
                       onChanged={(words) => { setSaid(words); setFailures([]); load(); }} />
            {list.length === 0 && <p className="text-xs text-slate-500">No pins yet.</p>}
            {list.length > 0 && (
            <table className="w-full table-fixed border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-left text-slate-500">
                  <th className="w-[35%] py-1 font-medium">pin</th>
                  <th className="py-1 font-medium">opens</th>
                </tr>
              </thead>
              <tbody>
                {list.map((p) => {
                  const row = rows[p.id] ?? startRow(p);
                  const held = heldRow(p);
                  const changed = row.title !== held.title || row.article !== held.article;
                  const name = p.title || "an untitled pin";
                  return (
                    <tr key={p.id} className={`border-b border-slate-100 align-top ${
                      changed ? "bg-amber-50" : ""}`}>
                      <td className="py-1.5 pr-3">
                        <input
                          value={row.title}
                          aria-label={`title of ${name}`}
                          onChange={(e) => setRows({ ...rows, [p.id]: { ...row, title: e.target.value } })}
                          className={BOX}
                        />
                      </td>
                      <td className="py-1.5">
                        {p.linked?.field === "targetMap" ? (
                          <span className="text-slate-600">
                            opens the {p.linked.title || "other"} map
                          </span>
                        ) : (
                          <>
                            <select
                              aria-label={`article for ${name}`}
                              value={row.article}
                              onChange={(e) => setRows({ ...rows,
                                [p.id]: { ...row, article: e.target.value } })}
                              className={BOX}
                            >
                              <option value="">(nothing)</option>
                              {offered(articles, every, row.article).map((a) => (
                                <option key={a.id} value={a.id}>{a.title} · {a.class}</option>
                              ))}
                            </select>
                            {!p.linked && p.problem && !row.article && (
                              <div className="mt-0.5 text-[11px] text-amber-800">{p.problem}</div>
                            )}
                            {!p.linked && row.article && row.article === p.article?.id && (
                              <div className="mt-0.5 text-[11px] text-slate-500">
                                proposed from the pin's title
                              </div>
                            )}
                          </>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            )}
          </section>
        ))}
      </div>
    </div>
  );
}
