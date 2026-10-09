import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type { PinArticle, PinType, WorldMap } from "./api";
import { createPin, pinTypes, readable, updatePin } from "./api";
import { OTHER, pinKind } from "./pinKinds";
import { offered } from "./pinArticles";
import type { Draft } from "./pinDraft";
import { changes, draftOf } from "./pinDraft";

/**
 * One world map, zoomable and pannable, with its pins on it, and the panel that
 * opens a pin or makes one.
 *
 * Built on Leaflet, the library World Anvil's own maps use. World Anvil places
 * a pin by image pixels, `x` from the left and `y` up from the bottom, which is
 * exactly Leaflet's plain-image coordinate system with the image laid from
 * (0, 0) to (height, width). So a pin's place goes in as it is stored.
 *
 * Clicking a pin opens it. Dragging the open pin moves it. A new pin is made
 * only after "Add a pin" is pressed, by clicking empty map. Nothing reaches
 * World Anvil until Save, and every change is read back.
 */

const BOX = "w-full rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs";

/** How much of the map's right edge the open panel covers, in pixels. */
const PANEL = 336;

function iconFor(type: PinType | undefined, chosen: boolean): L.Icon | L.DivIcon {
  const [w, h] = type?.size ?? [];
  const [ax, ay] = type?.anchor ?? [];
  if (type?.picture && w && h) {
    return L.icon({
      iconUrl: type.picture, iconSize: [w, h], iconAnchor: [ax ?? w / 2, ay ?? h],
      className: chosen ? "outline outline-2 outline-sky-500 rounded" : "",
    });
  }
  return L.divIcon({
    className: "",
    html: `<span style="display:block;width:12px;height:12px;border-radius:9999px;` +
      `border:2px solid white;background:${chosen ? "#0284c7" : "#1e293b"}"></span>`,
    iconSize: [12, 12], iconAnchor: [6, 6],
  });
}

export default function MapCanvas({
  map,
  articles,
  every = false,
  onChanged,
}: {
  map: WorldMap;
  articles: PinArticle[];
  /** Offer every article to open, where places alone are offered otherwise. */
  every?: boolean;
  onChanged: (said: string) => void;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const view = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [types, setTypes] = useState<PinType[] | null>(null);
  const [adding, setAdding] = useState(false);
  // The pin open in the panel: as it was, and as it is being changed.
  const [was, setWas] = useState<Draft | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const byType = useMemo(
    () => new Map((types ?? []).map((t) => [t.id, t] as const)), [types]);

  // The type list's two filters: what a pin shows, and its colour. Both are
  // drop-downs of every value, kept across pins while the page is open.
  const [kind, setKind] = useState("");
  const [colour, setColour] = useState("");
  const split = useMemo(
    () => new Map((types ?? []).map((t) => [t.id, pinKind(t.title)] as const)), [types]);
  const kinds = useMemo(
    () => [...new Set([...split.values()].map((s) => s.kind))].sort((a, b) =>
      a.localeCompare(b)), [split]);
  const colours = useMemo(
    () => [...new Set([...split.values()].map((s) => s.colour))].sort((a, b) =>
      a === OTHER ? 1 : b === OTHER ? -1 : a.localeCompare(b)), [split]);
  const shownTypes = (types ?? []).filter((t) => {
    const s = split.get(t.id);
    return (!kind || s?.kind === kind) && (!colour || s?.colour === colour);
  });
  const chosenType = draft ? byType.get(draft.type) : undefined;

  useEffect(() => {
    pinTypes().then((found) => setTypes(found.types))
      .catch((e) => setError(readable(e)));
  }, []);

  // The image's own size, which is the map's coordinate space.
  useEffect(() => {
    if (!map.image) return;
    const probe = new Image();
    probe.onload = () => setSize({ w: probe.naturalWidth, h: probe.naturalHeight });
    probe.src = map.image;
  }, [map.image]);

  // The map itself, made once the image's size is known.
  useEffect(() => {
    if (!holder.current || !size || view.current) return;
    const bounds = L.latLngBounds([0, 0], [size.h, size.w]);
    const m = L.map(holder.current, {
      crs: L.CRS.Simple, minZoom: -5, maxZoom: 2, zoomSnap: 0.25,
      attributionControl: false,
    });
    L.imageOverlay(map.image, bounds).addTo(m);
    m.fitBounds(bounds);
    imageBounds.current = bounds;
    layer.current = L.layerGroup().addTo(m);
    view.current = m;
    // Fitted again the first time its box has a size: made while the box
    // still measured nothing, as it does in a page not yet laid out or a tab
    // not yet shown, the map fitted the image at its smallest zoom, a stamp
    // in the corner of the box. After that a resize only re-measures, so a
    // zoom the reader chose is kept.
    let fitted = false;
    const resized = () => {
      m.invalidateSize();
      const now = m.getSize();
      if (!fitted && now.x > 50 && now.y > 50) {
        m.fitBounds(bounds);
        fitted = true;
      }
    };
    const frame = requestAnimationFrame(resized);
    window.addEventListener("resize", resized);
    const watcher = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resized);
    watcher?.observe(holder.current);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", resized);
      watcher?.disconnect();
      m.remove();
      view.current = null;
      layer.current = null;
    };
  }, [size, map.image]);

  // Full screen: the map fills the window. Esc leaves it, and the map is told
  // its box changed size, since a window resize is not what changed it.
  const [full, setFull] = useState(false);
  const imageBounds = useRef<L.LatLngBounds | null>(null);
  useEffect(() => {
    // Fitted to the new box as well, or the image stays the size it was with
    // more grey around it, which is not what filling the window is for.
    const frame = requestAnimationFrame(() => {
      const m = view.current;
      if (!m) return;
      m.invalidateSize();
      if (imageBounds.current) m.fitBounds(imageBounds.current);
    });
    if (!full) return () => cancelAnimationFrame(frame);
    const leave = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    window.addEventListener("keydown", leave);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("keydown", leave);
    };
  }, [full]);

  // The crosshair while a pin is being placed, beside Leaflet's own classes.
  useEffect(() => {
    view.current?.getContainer().classList.toggle("placing-pin", adding);
  }, [adding, size]);

  // A click on empty map makes a pin, but only while adding one. A click on a
  // pin never reaches here: Leaflet keeps it to the pin.
  useEffect(() => {
    const m = view.current;
    if (!m) return;
    const place = (e: L.LeafletMouseEvent) => {
      if (!adding || !size) return;
      const x = Math.max(0, Math.min(size.w, Math.round(e.latlng.lng)));
      const y = Math.max(0, Math.min(size.h, Math.round(e.latlng.lat)));
      const fresh: Draft = { id: null, title: "", description: "", x, y,
                             type: draft?.type || types?.find((t) => t.title === "City, Red")?.id || "",
                             article: "", private: false };
      setWas(fresh);
      setDraft(fresh);
      setAdding(false);
      setError(null);
    };
    m.on("click", place);
    return () => { m.off("click", place); };
  }, [adding, size, types, draft?.type]);

  // The pins, drawn again whenever they, their types or the open pin change.
  useEffect(() => {
    const group = layer.current;
    if (!group) return;
    group.clearLayers();
    for (const p of map.places) {
      if (p.x === null || p.y === null) continue;
      const open = draft?.id === p.id;
      const at: [number, number] = open && draft ? [draft.y, draft.x] : [p.y, p.x];
      const pin = L.marker(at, {
        icon: iconFor(byType.get(open && draft ? draft.type : p.type ?? ""), open),
        title: p.title || "untitled", draggable: open, keyboard: true,
      });
      pin.on("click", () => {
        const d = draftOf(p);
        setWas(d);
        setDraft(d);
        setAdding(false);
        setError(null);
        // Brought to the middle of the part of the map the panel leaves
        // uncovered, since the panel lies over the map's right edge.
        const m = view.current;
        if (m) {
          const width = m.getSize().x;
          const clear = Math.max(80, width - PANEL);
          const now = m.latLngToContainerPoint(pin.getLatLng());
          m.panBy(now.subtract(L.point(clear / 2, now.y)));
        }
      });
      pin.on("dragend", () => {
        const ll = pin.getLatLng();
        setDraft((now) => now && { ...now, x: Math.round(ll.lng), y: Math.round(ll.lat) });
      });
      group.addLayer(pin);
    }
    if (draft && draft.id === null) {
      const pin = L.marker([draft.y, draft.x], {
        icon: iconFor(byType.get(draft.type), true), draggable: true, title: "the new pin",
      });
      pin.on("dragend", () => {
        const ll = pin.getLatLng();
        setDraft((now) => now && { ...now, x: Math.round(ll.lng), y: Math.round(ll.lat) });
      });
      group.addLayer(pin);
    }
  }, [map.places, byType, draft, size]);

  async function save() {
    if (!draft || !was) return;
    setBusy(true);
    setError(null);
    try {
      if (draft.id === null) {
        const made = await createPin({ map: map.id, x: draft.x, y: draft.y, title: draft.title,
                                       type: draft.type, article: draft.article,
                                       private: draft.private });
        const failed = made.link?.failed[0]?.reason;
        onChanged(`Added ${made.title} to ${map.title}` +
          (made.placed ? "" : ", but it read back somewhere other than where it was put") +
          (failed ? `. It was not linked: ${failed}` : made.link ? ", linked." : "."));
      } else {
        const done = await updatePin(draft.id, changes(was, draft));
        onChanged(done.failed.length
          ? `Saved ${draft.title}, but World Anvil did not keep: ${done.failed.join(", ")}.`
          : `Saved ${draft.title}.`);
      }
      setWas(null);
      setDraft(null);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  if (!map.image) {
    return <p className="text-xs text-slate-500">This map has no image to place pins on.</p>;
  }

  const unchanged = draft && was && draft.id !== null
    && Object.keys(changes(was, draft)).length === 0;

  return (
    // Full screen, the whole window; otherwise in its place on the page. Only
    // this and the wrapper below change size: the map's own box never does.
    <div className={full
      ? "fixed inset-0 z-[2000] flex flex-col bg-white p-3"
      : "mb-3"}
         role={full ? "dialog" : undefined}
         aria-label={full ? `${map.title}, full screen` : undefined}>
      <div className="mb-1 flex items-center gap-3 text-[11px] text-slate-500">
        {full && <span className="text-sm font-semibold text-slate-800">{map.title}</span>}
        <button
          onClick={() => { setAdding(!adding); setDraft(null); setWas(null); }}
          className={`rounded px-2 py-1 text-xs font-medium ${adding
            ? "bg-sky-700 text-white" : "border border-slate-300 text-slate-700 hover:bg-slate-100"}`}
        >
          {adding ? "Click the map to place it…" : "Add a pin"}
        </button>
        <span className="flex-1">
          Wheel or the buttons to zoom, drag to move about. Click a pin to open it;
          drag an open pin to move it.
        </span>
        <button
          onClick={() => setFull(!full)}
          title={full ? "Back to the page (Esc)" : "Fill the window with this map"}
          className="rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          {full ? "Exit full screen" : "Full screen"}
        </button>
      </div>
      {/* The panel lies over the map's right edge rather than beside it: a
          map squeezed narrower is one Leaflet has to be told to redraw. */}
      <div className={full ? "relative min-h-0 flex-1" : "relative h-[32rem]"}>
        {/* Its class never changes after the first render: Leaflet adds its
            own classes to this element, and a className React rewrote took
            them away, which made the whole map disappear. The crosshair while
            placing a pin is added beside them instead, in an effect, and its
            size comes from the wrapper above. */}
        <div ref={holder} aria-label={`${map.title}, a map`}
             className="h-full w-full rounded border border-slate-300 bg-slate-100" />
        {draft && (
          <aside className="absolute bottom-2 right-2 top-2 z-[1000] w-80 overflow-y-auto rounded-md border border-slate-300 bg-white p-3 text-xs shadow-lg"
                 aria-label="the open pin">
            <h3 className="mb-2 text-sm font-semibold">
              {draft.id === null ? "A new pin" : draft.title || "untitled"}
            </h3>
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">title</span>
              <input value={draft.title} aria-label="pin title" className={BOX}
                     onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
            </label>
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">opens</span>
              <select value={draft.article} aria-label="pin article" className={BOX}
                      onChange={(e) => {
                        const next = e.target.value;
                        const named = articles.find((a) => a.id === next)?.title;
                        // The title follows the article until it is typed over.
                        const follows = !draft.title || articles.some((a) => a.title === draft.title);
                        setDraft({ ...draft, article: next,
                                   title: named && follows ? named : draft.title });
                      }}>
                <option value="">(nothing)</option>
                {offered(articles, every, draft.article).map((a) => (
                  <option key={a.id} value={a.id}>{a.title} · {a.class}</option>
                ))}
              </select>
            </label>
            <label className="mb-2 block">
              <span className="mb-0.5 block text-slate-500">description</span>
              <textarea value={draft.description} rows={3} aria-label="pin description"
                        className={BOX}
                        onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
            </label>
            <p className="mb-2 text-slate-500">
              at {draft.x} across, {draft.y} up{draft.id !== null && " · drag the pin to move it"}
            </p>
            <span className="mb-1 block text-slate-500">
              type{types && ` · ${types.length} of them`}
            </span>
            {types === null ? (
              <p className="mb-2 text-slate-500">
                Reading World Anvil's pin types. The first time takes several minutes;
                after that they are kept.
              </p>
            ) : (
              <>
              <div className="mb-1 grid grid-cols-2 gap-1">
                <select value={kind} aria-label="pin type kind" className={BOX}
                        onChange={(e) => setKind(e.target.value)}>
                  <option value="">(every kind)</option>
                  {kinds.map((k) => <option key={k} value={k}>{k}</option>)}
                </select>
                <select value={colour} aria-label="pin type colour" className={BOX}
                        onChange={(e) => setColour(e.target.value)}>
                  <option value="">(every colour)</option>
                  {colours.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              {chosenType && (
                <p className="mb-1 flex items-center gap-1.5 text-slate-600">
                  {chosenType.picture && (
                    <img src={chosenType.picture} alt="" className="h-5 w-5 object-contain" />
                  )}
                  chosen: {chosenType.title}
                </p>
              )}
              <p className="mb-1 text-[11px] text-slate-400">
                {shownTypes.length} of {types.length} shown
              </p>
              <ul role="listbox" aria-label="pin type"
                  className="mb-2 grid max-h-56 grid-cols-2 gap-1 overflow-y-auto rounded border border-slate-200 p-1">
                {shownTypes.map((t) => (
                  <li key={t.id} role="option" aria-selected={t.id === draft.type}>
                    <button
                      onClick={() => setDraft({ ...draft, type: t.id })}
                      title={t.tags || t.title}
                      className={`flex w-full items-center gap-2 rounded px-1.5 py-1 text-left ${
                        t.id === draft.type ? "bg-sky-100 ring-1 ring-sky-400" : "hover:bg-slate-50"}`}
                    >
                      {t.picture
                        ? <img src={t.picture} alt="" loading="lazy" className="h-7 w-7 shrink-0 object-contain" />
                        : <span className="h-7 w-7 shrink-0" />}
                      <span className="truncate">{t.title}</span>
                    </button>
                  </li>
                ))}
              </ul>
              </>
            )}
            <label className="mb-3 flex items-center gap-1.5 text-slate-600">
              <input type="checkbox" checked={draft.private}
                     onChange={(e) => setDraft({ ...draft, private: e.target.checked })} />
              private, so readers do not see it
            </label>
            {error && <p className="mb-2 text-red-700">{error}</p>}
            <div className="flex items-center gap-2">
              <button
                onClick={() => void save()}
                disabled={busy || !draft.title.trim() || !draft.type || Boolean(unchanged)}
                className="rounded bg-slate-800 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
              >
                {busy ? "Saving…" : draft.id === null ? "Add the pin" : "Save"}
              </button>
              <button onClick={() => { setDraft(null); setWas(null); }}
                      className="text-slate-500 underline">
                {draft.id === null ? "cancel" : "close"}
              </button>
            </div>
          </aside>
        )}
      </div>
      {error && !draft && <p className="mt-1 text-xs text-red-700">{error}</p>}
    </div>
  );
}
