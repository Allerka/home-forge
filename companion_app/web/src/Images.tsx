import { useEffect, useRef, useState } from "react";
import type { ImageLibrary, ImageProgress, LibraryImage } from "./api";
import type { ImageFreshness } from "./api";
import {
  imageLibrary,
  imagesAreCurrent,
  imageProgress,
  pullImages,
  readable,
  setImageDetails,
  stopPullingImages,
} from "./api";

/**
 * The world's pictures, and which of them nothing is using.
 *
 * An image is not part of a canon file: it is uploaded in the editor and an
 * article holds a reference to it. So neither side answers for the other — an
 * image record does not say what uses it, and an article names only the images
 * it holds — and both have to be read and crossed. That is around 260 requests
 * for this world, which is why it is a button rather than something an open
 * page does on its own.
 *
 * A picture placed in an article's prose counts as used. Counting only the
 * image fields called three of these unused, and they were the monsters'
 * illustrations sitting in the text.
 */
// World Anvil serves no smaller copy of a picture — no thumbnail field on the
// record, and the url ignores every resize parameter — so a thumbnail here is
// the original, nearly two megabytes on average. Every one is drawn, and
// `loading="lazy"` keeps the browser from fetching what is off screen.
// How the grid can be ordered. "Unused first" is the default because the page
// exists to find what nothing is holding; the rest are for looking.
const ORDERS = [
  { id: "useful", label: "Unused first" },
  { id: "name", label: "Name A–Z" },
  { id: "newest", label: "Newest first" },
  { id: "oldest", label: "Oldest first" },
  { id: "largest", label: "Largest first" },
] as const;

type Order = (typeof ORDERS)[number]["id"];

function sorted(rows: LibraryImage[], order: Order): LibraryImage[] {
  const by = [...rows];
  const name = (i: LibraryImage) => (i.title || "untitled").toLowerCase();
  // A picture with no date sorts last either way rather than jumping to the
  // top of one order and the bottom of the other.
  const when = (i: LibraryImage) => i.created || "";
  switch (order) {
    case "name":
      return by.sort((a, b) => name(a).localeCompare(name(b)));
    case "newest":
      return by.sort((a, b) => (when(b) || "").localeCompare(when(a) || ""));
    case "oldest":
      return by.sort((a, b) =>
        when(a) && when(b) ? when(a).localeCompare(when(b)) : when(a) ? -1 : 1);
    case "largest":
      return by.sort((a, b) => (b.size ?? 0) - (a.size ?? 0));
    default:
      return by.sort((a, b) =>
        Number(Boolean(a.usedBy.length)) - Number(Boolean(b.usedBy.length))
        || name(a).localeCompare(name(b)));
  }
}

function size(bytes: number | null): string {
  if (!bytes) return "empty";
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

// What World Anvil lets an image's record say. Not the filename: its own
// schema marks that read-only, and it is the storage hash rather than a name
// anybody reads. The title is the one that shows.
const DETAILS: { key: string; label: string }[] = [
  { key: "title", label: "Title" },
  { key: "description", label: "Description" },
  { key: "alt", label: "Alt text" },
  { key: "creditArtistName", label: "Artist" },
  { key: "creditArtUrl", label: "Where it came from" },
];

function Details({
  image,
  onDone,
}: {
  image: LibraryImage;
  onDone: (title: string) => void;
}) {
  const [values, setValues] = useState<Record<string, string>>({
    title: image.title,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const result = await setImageDetails(Number(image.id), values);
      if (!result.verified) {
        setError("World Anvil took it but did not keep it.");
        return;
      }
      onDone(result.values.title ?? image.title);
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-1 space-y-1">
      {DETAILS.map((field) => (
        <input
          key={field.key}
          aria-label={field.label}
          value={values[field.key] ?? ""}
          placeholder={field.label}
          onChange={(e) => setValues({ ...values, [field.key]: e.target.value })}
          className="w-full rounded border border-slate-300 px-1 py-0.5 text-[10px]"
        />
      ))}
      <div className="flex items-center gap-1">
        <button
          onClick={() => void save()}
          disabled={busy}
          className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-medium text-white disabled:opacity-50"
        >
          {busy ? "Saving…" : "Save"}
        </button>
        <button onClick={() => onDone(image.title)} className="text-[10px] text-slate-500 underline">
          cancel
        </button>
      </div>
      {error && <p className="text-[10px] text-red-700">{error}</p>}
      <p className="text-[10px] text-slate-400">
        The file itself cannot be changed, and neither can its filename.
      </p>
    </div>
  );
}

function Thumb({
  image,
  onOpen,
  onRenamed,
}: {
  image: LibraryImage;
  onOpen: (s: string) => void;
  onRenamed: (id: string, title: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  return (
    <figure className="w-32">
      {image.empty ? (
        <div className="flex h-24 w-full items-center justify-center rounded border border-dashed border-slate-300 bg-slate-50 text-[11px] text-slate-400">
          no file
        </div>
      ) : (
        <a href={image.pageUrl || image.url} target="_blank" rel="noreferrer">
          <img
            src={image.url}
            alt={image.title}
            loading="lazy"
            className="h-24 w-full rounded border border-slate-300 bg-white object-contain"
          />
        </a>
      )}
      <figcaption className="mt-1 truncate text-[11px] text-slate-600" title={image.title}>
        {image.title || "untitled"}
      </figcaption>
      <div className="text-[10px] text-slate-400" title={image.created ?? ""}>
        {size(image.size)} · {image.state}
        {image.created ? ` · ${image.created.slice(0, 10)}` : ""}
      </div>
      {/* A map, a manuscript or the world holds pictures too, and none of
          those opens in this editor, so they are named rather than linked. */}
      {image.usedBy.map((use) =>
        use.slug ? (
          <button
            key={use.slug + use.label}
            onClick={() => onOpen(use.slug!)}
            className="block max-w-full truncate text-left text-[10px] text-sky-700 hover:underline"
            title={`${use.title} · ${use.label}`}
          >
            {use.title}
          </button>
        ) : (
          <span
            key={use.title + use.label}
            className="block max-w-full truncate text-[10px] text-slate-500"
            title={`${use.title} · ${use.label}`}
          >
            {use.title} · {use.label}
          </span>
        ),
      )}
      {editing ? (
        <Details
          image={image}
          onDone={(title) => {
            setEditing(false);
            if (title !== image.title) onRenamed(image.id, title);
          }}
        />
      ) : (
        <button
          onClick={() => setEditing(true)}
          className="mt-0.5 text-[10px] text-slate-500 underline"
        >
          details
        </button>
      )}
    </figure>
  );
}

function Grid({
  rows,
  onOpen,
  onRenamed,
}: {
  rows: LibraryImage[];
  onOpen: (slug: string) => void;
  onRenamed: (id: string, title: string) => void;
}) {
  if (rows.length === 0) {
    return <p className="text-xs text-slate-400">Nothing here.</p>;
  }
  return (
    <div className="flex flex-wrap gap-3">
      {rows.map((i) => (
        <Thumb key={i.id} image={i} onOpen={onOpen} onRenamed={onRenamed} />
      ))}
    </div>
  );
}

export default function Images({
  onOpen,
  onClose,
}: {
  onOpen: (slug: string) => void;
  onClose: () => void;
}) {
  const [library, setLibrary] = useState<ImageLibrary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const [far, setFar] = useState<ImageProgress | null>(null);
  const [fresh, setFresh] = useState<ImageFreshness | null>(null);
  const [showing, setShowing] = useState<"unused" | "empty" | "bare" | "all">("unused");
  const [folder, setFolder] = useState<string>("");
  const [order, setOrder] = useState<Order>("useful");
  // Whether a reading this page is watching has actually started.
  const saw = useRef(false);

  useEffect(() => {
    imageLibrary().then(setLibrary).catch((e) => setError(readable(e)));
    // A reading runs on the backend, not in this page, so one can be going on
    // while this is closed. Coming back to it should show that rather than a
    // still library and no sign of the work.
    imageProgress()
      .then((far) => {
        if (far.running) {
          // Already seen running, so the watcher may act on it ending. Without
          // this a reading picked up on arrival never finished on screen.
          saw.current = true;
          setReading(true);
          setFar(far);
        }
      })
      .catch(() => {});
    // Refreshing the page re-reads the cache, not World Anvil. The listing is
    // two or three requests, so the page can say whether the cache is still
    // true instead of leaving it to be guessed.
    imagesAreCurrent().then(setFresh).catch(() => {});
  }, []);

  // Watch a reading, whoever started it, and pick the library up when it ends.
  useEffect(() => {
    if (!reading) return;
    const watching = window.setInterval(() => {
      imageProgress()
        .then((far) => {
          setFar(far);
          if (far.running) {
            saw.current = true;
            return;
          }
          // A poll can land before the backend has raised the flag, and
          // acting on that would clear the progress and re-read the cache
          // while the reading it is watching has not started.
          if (!saw.current) return;
          saw.current = false;
          setReading(false);
          setFar(null);
          imageLibrary().then(setLibrary).catch(() => {});
          imagesAreCurrent().then(setFresh).catch(() => {});
        })
        .catch(() => {});
    }, 1500);
    return () => window.clearInterval(watching);
  }, [reading]);

  async function refill() {
    setReading(true);
    setError(null);
    setFar(null);
    saw.current = false;
    try {
      setLibrary(await pullImages());
      setFresh(await imagesAreCurrent());
    } catch (e) {
      setError(readable(e));
    } finally {
      // The watcher clears `reading` when the backend says it has stopped,
      // which is also what happens if this page was closed while it ran.
      setReading(false);
      setFar(null);
    }
  }

  async function stop() {
    try {
      await stopPullingImages();
    } catch (e) {
      setError(readable(e));
    }
  }

  if (error && !library) return <div className="p-6 text-sm text-red-700">{error}</div>;
  if (!library) return <div className="p-6 text-sm text-slate-400">Reading…</div>;

  function renamed(id: string, title: string) {
    setLibrary((was) =>
      was
        ? {
            ...was,
            images: was.images.map((i) => (i.id === id ? { ...i, title } : i)),
          }
        : was);
  }

  const c = library.counts;
  const inFolder = (i: LibraryImage) => !folder || i.folder === folder;
  const shown = sorted(library.images.filter(inFolder), order);
  const unused = shown.filter((i) => !i.usedBy.length && !i.empty);
  const empty = shown.filter((i) => i.empty);
  const everything = shown;

  const tabs = [
    { id: "unused" as const, label: "Attached to nothing", count: c.unused },
    { id: "empty" as const, label: "Holding no file", count: c.empty },
    { id: "bare" as const, label: "Articles with no picture", count: c.articlesWithout },
    { id: "all" as const, label: "Everything", count: c.images },
  ];

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <header className="flex items-baseline gap-4 border-b border-slate-200 px-6 py-3">
        <h1 className="text-lg font-semibold">Pictures</h1>
        <p className="flex-1 text-xs text-slate-500">
          {library.read
            ? `${c.images} images, ${(c.bytes / 1024 / 1024).toFixed(0)} MB · read ${library.read}`
            : "Nothing read yet."}
        </p>
        {reading && far && far.total > 0 && (
          <span className="text-xs tabular-nums text-slate-500">
            {far.phase} {far.done} of {far.total}
          </span>
        )}
        <button
          onClick={() => void refill()}
          disabled={reading}
          className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100 disabled:opacity-50"
        >
          {reading ? "reading…" : library.read ? "read again" : "read the library"}
        </button>
        {reading && (
          <button
            onClick={() => void stop()}
            className="rounded border border-slate-300 px-2 py-0.5 text-xs font-medium text-red-700 hover:bg-red-50"
          >
            stop
          </button>
        )}
        <button onClick={onClose} className="text-xs text-slate-500 underline">
          back to the editor
        </button>
      </header>

      {fresh && !fresh.current && !reading && (
        <p className="flex flex-wrap items-baseline gap-2 bg-amber-50 px-6 py-2 text-xs text-amber-900">
          <strong>The site has changed since this was read.</strong>
          {fresh.gone.length > 0 && (
            <span>
              {fresh.gone.length} deleted there
              {fresh.gone.length <= 4 &&
                `: ${fresh.gone.map((g) => g.title || g.id).join(", ")}`}
            </span>
          )}
          {fresh.added.length > 0 && <span>{fresh.added.length} added there</span>}
          <button onClick={() => void refill()} className="underline">
            read it again
          </button>
        </p>
      )}

      {error && <p className="bg-red-50 px-6 py-2 text-xs text-red-700">{error}</p>}
      {library.failed.length > 0 && (
        <p className="bg-amber-50 px-6 py-2 text-xs text-amber-800">
          {library.failed.length} could not be read: {library.failed.slice(0, 3).join("; ")}
        </p>
      )}

      <div className="flex gap-2 border-b border-slate-200 px-6 py-2">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setShowing(tab.id)}
            className={`rounded border px-2 py-0.5 text-xs font-medium ${
              showing === tab.id
                ? "border-slate-800 bg-slate-800 text-white"
                : "border-slate-300 bg-white hover:bg-slate-100"
            }`}
          >
            {tab.label} ({tab.count})
          </button>
        ))}
      </div>

      {showing !== "bare" && library.folders.length > 0 && (
        <div className="flex flex-wrap items-baseline gap-2 border-b border-slate-200 bg-slate-50 px-6 py-1.5 text-[11px]">
          <span className="text-slate-500">Sort</span>
          <select
            aria-label="sort"
            value={order}
            onChange={(e) => setOrder(e.target.value as Order)}
            className="rounded border border-slate-300 bg-white px-1 py-0.5 text-[11px]"
          >
            {ORDERS.map((o) => (
              <option key={o.id} value={o.id}>{o.label}</option>
            ))}
          </select>
          <span className="ml-3 text-slate-500">Folder</span>
          <button
            onClick={() => setFolder("")}
            className={`rounded px-1.5 py-0.5 ${
              folder === "" ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-200"
            }`}
          >
            all ({c.images})
          </button>
          {library.folders.map((f) => (
            <button
              key={f.id}
              onClick={() => setFolder(f.id)}
              className={`rounded px-1.5 py-0.5 ${
                folder === f.id
                  ? "bg-slate-800 text-white"
                  : "text-slate-600 hover:bg-slate-200"
              }`}
            >
              {f.title} ({f.count})
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-6 py-4">
        {!library.read && (
          <p className="text-sm text-slate-500">
            Reading the library asks World Anvil for every picture and every
            article that might hold one — around 260 requests, and a minute or
            two. Nothing is written.
          </p>
        )}

        {showing === "empty" && (
          <>
            <p className="mb-3 max-w-2xl text-xs text-slate-500">
              World Anvil kept these after an upload that did not finish: no
              file, no size, a name ending in nothing. This tool never deletes
              anything on the site, so they have to go from the web interface.
            </p>
            <Grid rows={empty} onOpen={onOpen} onRenamed={renamed} />
          </>
        )}

        {showing === "unused" && (
          <>
            <p className="mb-3 max-w-2xl text-xs text-slate-500">
              No article holds these in an image field, and none puts them in
              its prose either. Uploaded and then not used, most likely.
              World Anvil serves no smaller copy, so each thumbnail below is the
              full picture — these average close to two megabytes.
            </p>
            <Grid rows={unused} onOpen={onOpen} onRenamed={renamed} />
          </>
        )}

        {showing === "bare" && (
          <ul className="grid grid-cols-3 gap-x-6 gap-y-1 text-xs">
            {library.articlesWithout.map((a) => (
              <li key={a.slug}>
                <button
                  onClick={() => onOpen(a.slug)}
                  className="text-sky-700 hover:underline"
                >
                  {a.title}
                </button>
              </li>
            ))}
          </ul>
        )}

        {showing === "all" && (
          <Grid rows={everything} onOpen={onOpen} onRenamed={renamed} />
        )}
      </div>
    </div>
  );
}
