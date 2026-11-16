import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import Todo from "./Todo";
import Chronology from "./Chronology";
import PublishAll from "./PublishAll";
import type { Detail, Entity } from "./api";
import {
  ApiError,
  getEntity,
  health,
  listEntities,
  liveView,
  previewField,
  reachable,
  saveEntity,
} from "./api";
import type { ArticleImage, Health, LiveView, Working as Work } from "./api";
import { group, rowIconClass } from "./grouping";
import { useRoute } from "./route";
import type { Route } from "./route";
import { useStored } from "./prefs";
import { useBoxSize } from "./boxSize";
import Publish from "./Publish";
import Sidebar from "./Sidebar";
import NewEntity from "./NewEntity";
import CommitChanges from "./CommitChanges";
import SearchResults from "./SearchResults";
import EntityActions from "./EntityActions";
import Frontmatter from "./Frontmatter";
import Images from "./Images";
import World from "./World";
import CategoriesPage from "./CategoriesPage";
import SyncPage from "./SyncPage";
import MapsPage from "./MapsPage";
import BoardsPage from "./BoardsPage";
import Mirrored from "./Mirrored";
import type { CategoryChange } from "./CategoriesPage";
import Relatives from "./Relatives";
import ArticleImages from "./ArticleImages";
import Working, { SYNCING } from "./Working";
import AutoLink from "./AutoLink";
import LinkTyping from "./LinkTyping";

const STATUS_TONE: Record<string, string> = {
  canon: "bg-emerald-100 text-emerald-800",
  stub: "bg-slate-200 text-slate-600",
  draft: "bg-amber-100 text-amber-800",
  frozen: "bg-sky-100 text-sky-800",
  derived: "bg-violet-100 text-violet-800",
};

function EntityList({
  entities,
  selected,
  unsaved,
  unread,
  onSelect,
  onNew,
  onTodo,
  onChronology,
  onPublishAll,
  onImages,
  onWorld,
  onCategories,
  onMaps,
  onBoards,
  onSync,
  page,
}: {
  entities: Entity[];
  selected: string | null;
  unsaved: string | null;
  /** True when the list could not be read at all, which reads differently
      from a filter that matched nothing. */
  unread: boolean;
  onSelect: (slug: string) => void;
  onNew: () => void;
  onTodo: () => void;
  onChronology: () => void;
  onPublishAll: () => void;
  onImages: () => void;
  onWorld: () => void;
  onCategories: () => void;
  onMaps: () => void;
  onBoards: () => void;
  onSync: () => void;
  /** The page open beside the list, which its button shows as current. */
  page?: string;
}) {
  const [query, setQuery] = useState("");
  // Kept across reloads: how the list is filtered is a way of working, not
  // something to re-choose every time the page comes back.
  const [showStubs, setShowStubs] = useStored("showStubs", false);
  const [fullText, setFullText] = useStored("searchText", false);
  const [by, setBy] = useStored<"category" | "folder">("groupBy", "category");
  const [collapsed, setCollapsed] = useStored<string[]>("collapsedGroups", []);

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return entities.filter((e) => {
      if (!showStubs && e.status === "stub") return false;
      if (!needle) return true;
      return (
        e.title.toLowerCase().includes(needle) ||
        e.slug.includes(needle) ||
        e.template.toLowerCase().includes(needle)
      );
    });
  }, [entities, query, showStubs]);

  const hidden = useMemo(() => new Set(collapsed), [collapsed]);

  function fold(key: string) {
    setCollapsed(
      hidden.has(key) ? collapsed.filter((c) => c !== key) : [...collapsed, key],
    );
  }

  const rows = useMemo(() => group(shown, by, hidden), [shown, by, hidden]);

  const pages = [
    { kind: "publish", label: "Publish", go: onPublishAll,
      title: "Check and push several articles at once" },
    { kind: "sync", label: "Sync", go: onSync,
      title: "Every difference between the files and World Anvil, and the articles there with no file here" },
    { kind: "chronology", label: "Dates", go: onChronology,
      title: "The chronology, and which entries are on World Anvil" },
    { kind: "world", label: "World", go: onWorld,
      title: "The world's own prose, and the files it lives in" },
    { kind: "categories", label: "Categories", go: onCategories,
      title: "The category tree: make, rename, move, and what each one opens" },
    { kind: "maps", label: "Maps", go: onMaps,
      title: "The pins on the world's maps, and the article each one opens" },
    { kind: "boards", label: "Boards", go: onBoards,
      title: "The world's discussion boards: read the threads, start one, reply" },
    { kind: "images", label: "Pictures", go: onImages,
      title: "Every picture in the world, and what is using it" },
    { kind: "todo", label: "To do", go: onTodo,
      title: "What is left to write, counted from the corpus" },
  ];

  return (
    <aside className="flex h-full w-80 shrink-0 flex-col border-r border-slate-200 bg-slate-50">
      {/* The other pages, apart from the filters below them: these leave the
          list, where By category and Search text only change what it shows. */}
      <nav
        aria-label="Pages"
        className="flex flex-wrap items-center gap-1 border-b border-slate-200 bg-white px-3 py-2"
      >
        {pages.map((p) => (
          <button
            key={p.kind}
            onClick={p.go}
            title={p.title}
            aria-current={page === p.kind ? "page" : undefined}
            className={`rounded px-2 py-1 text-xs font-medium ${
              page === p.kind
                ? "bg-slate-800 text-white"
                : "text-slate-700 hover:bg-slate-100"
            }`}
          >
            {p.label}
          </button>
        ))}
        <button
          onClick={onNew}
          title="Make a new article"
          className="ml-auto rounded border border-slate-300 px-2 py-0.5 text-xs font-medium hover:bg-slate-100"
        >
          New
        </button>
      </nav>
      <div className="space-y-2 border-b border-slate-200 p-3">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={fullText ? "Search every article" : "Filter by name or template"}
          className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm outline-none focus:border-slate-500"
        />
        <div className="space-y-2">
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={showStubs}
              onChange={(e) => setShowStubs(e.target.checked)}
            />
            Show stubs ({entities.filter((e) => e.status === "stub").length})
          </label>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              onClick={() => setBy(by === "category" ? "folder" : "category")}
              title="Group the way World Anvil files them, or by corpus folder"
              className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs font-medium hover:bg-slate-100"
            >
              {by === "category" ? "By category" : "By folder"}
            </button>
            <button
              onClick={() => setFullText(!fullText)}
              title="Search the text of every file, not just names"
              className={`rounded border px-2 py-0.5 text-xs font-medium ${
                fullText
                  ? "border-slate-800 bg-slate-800 text-white"
                  : "border-slate-300 bg-white hover:bg-slate-100"
              }`}
            >
              Search text
            </button>
          </div>
        </div>
      </div>
      <div className="flex-1 overflow-y-auto">
        {fullText && query.trim().length >= 2 ? (
          <SearchResults query={query} onOpen={onSelect} />
        ) : (
          <>
        {rows.map((row) =>
          row.kind === "head" ? (
            <button
              key={"h:" + row.key}
              onClick={() => fold(row.key)}
              title={row.key}
              style={{ paddingLeft: `${0.5 + row.depth * 0.75}rem` }}
              className="flex w-full items-center gap-1 bg-slate-100 py-1 pr-3 text-left text-[11px] font-semibold uppercase tracking-wide text-slate-500 hover:bg-slate-200"
            >
              <span className="w-3 shrink-0 text-slate-400">
                {hidden.has(row.key) ? "▸" : "▾"}
              </span>
              <span className="flex-1 truncate">{row.label}</span>
              <span className="shrink-0 font-normal tabular-nums text-slate-400">
                {row.count}
              </span>
            </button>
          ) : (
            <button
              key={row.entity.slug}
              onClick={() => onSelect(row.entity.slug)}
              style={{ paddingLeft: `${1.25 + row.depth * 0.75}rem` }}
              className={`flex w-full items-center gap-2 py-1.5 pr-3 text-left text-sm hover:bg-slate-200 ${
                selected === row.entity.slug
                  ? "bg-slate-800 text-white hover:bg-slate-800"
                  : ""
              }`}
            >
              {/* As World Anvil shows it beside the title, so an article still
                  wanting one stands out: a faint ring where there is none. */}
              <span
                className="flex w-4 shrink-0 justify-center"
                title={row.entity.icon || "no icon yet"}
              >
                {row.entity.icon ? (
                  <i className={`${rowIconClass(row.entity.icon)} text-xs`} aria-hidden />
                ) : (
                  <span
                    aria-label="no icon"
                    className="h-2 w-2 rounded-full border border-dashed border-slate-400"
                  />
                )}
              </span>
              <span className="flex-1 truncate">{row.entity.title}</span>
              {unsaved === row.entity.slug && (
                <span
                  title="unsaved changes"
                  className="shrink-0 text-[10px] font-semibold text-amber-600"
                >
                  ●
                </span>
              )}
              {row.entity.dirty && (
                <span
                  title="differs from the last recorded push"
                  className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500"
                />
              )}
              {/* Two different kinds of unfinished. Filled amber means World
                  Anvil has not been told; hollow means git has not. An edit
                  that changes nothing publishable is never committed by a
                  push, so only this one would ever show it. */}
              {row.entity.uncommitted && (
                <span
                  title="changed since the last commit"
                  className={`h-1.5 w-1.5 shrink-0 rounded-full border ${
                    selected === row.entity.slug
                      ? "border-white/70"
                      : "border-slate-400"
                  }`}
                />
              )}
            </button>
          ),
        )}
        {shown.length === 0 && (
          <p className="p-4 text-sm text-slate-500">
            {unread
              ? "The article list could not be read."
              : "Nothing matches that filter."}
          </p>
        )}
          </>
        )}
      </div>
    </aside>
  );
}

function FieldEditor({
  slug,
  label,
  value,
  hint,
  onChange,
}: {
  slug: string;
  label: string;
  value: string;
  hint?: string;
  onChange: (next: string) => void;
}) {
  const [bbcode, setBbcode] = useState<string | null>(null);

  async function togglePreview() {
    if (bbcode !== null) {
      setBbcode(null);
      return;
    }
    const result = await previewField(slug, label, value);
    setBbcode(result.bbcode);
  }

  const lines = Math.min(24, Math.max(3, value.split("\n").length + 1));
  // Kept per article and field.
  const size = useBoxSize(`fieldHeight.${slug}.${label}`, lines);

  return (
    <section className="border-b border-slate-200 px-6 py-4">
      <div className="mb-1.5 flex items-baseline justify-between">
        <h3 className="text-sm font-semibold text-slate-800">{label}</h3>
        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span>{value.trim() ? `${value.trim().split(/\s+/).length} words` : "empty"}</span>
          <button
            onClick={togglePreview}
            className="rounded border border-slate-300 px-2 py-0.5 hover:bg-slate-100"
          >
            {bbcode === null ? "BBCode" : "Edit"}
          </button>
        </div>
      </div>
      {hint && (
        <p className="mb-1.5 text-[11px] leading-snug text-slate-500">{hint}</p>
      )}
      {bbcode === null ? (
        <LinkTyping
          {...size}
          aria-label={label}
          value={value}
          onChange={onChange}
          className="w-full resize-y rounded border border-slate-300 p-2 font-mono text-[13px] leading-relaxed outline-none focus:border-slate-500"
        />
      ) : (
        <pre className="max-h-96 overflow-auto rounded border border-slate-200 bg-slate-50 p-2 font-mono text-[12px] leading-relaxed whitespace-pre-wrap text-slate-700">
          {bbcode || "(empty)"}
        </pre>
      )}
    </section>
  );
}

/**
 * The pictures World Anvil holds for this article, as the frontmatter's last
 * column.
 *
 * They are not in the canon file — an image is uploaded in the editor and the
 * article keeps a reference — so this is the one part of an article the app can
 * show and not edit. The uploads URL needs no authentication, so the browser
 * loads it directly.
 */
function ImageColumn({ images }: { images: ArticleImage[] }) {
  return (
    <div className="flex w-44 shrink-0 flex-col gap-2 border-l border-slate-200 bg-slate-50 p-3">
      {images.map((image) => (
        <figure key={image.id} className="shrink-0">
          <a href={image.url} target="_blank" rel="noreferrer" title="Open the full size">
            <img
              src={image.url}
              alt={image.title || image.label}
              className="max-h-48 w-full rounded border border-slate-300 bg-white object-contain"
            />
          </a>
          <figcaption
            className="mt-1 truncate text-[11px] text-slate-500"
            title={`${image.title}${image.width ? ` · ${image.width}×${image.height}` : ""}`}
          >
            {image.label}
          </figcaption>
        </figure>
      ))}
    </div>
  );
}

/** Confirm before text on screen is replaced. True means go ahead. */
function allowLeaving(dirty: string[], title: string): boolean {
  if (dirty.length === 0) return true;
  return window.confirm(
    `${dirty.length} unsaved field${dirty.length === 1 ? "" : "s"} on ${title}: ` +
      `${dirty.join(", ")}.\n\nLeave without saving?`,
  );
}

export default function App() {
  const [entities, setEntities] = useState<Entity[]>([]);

  // Who can be somebody's parent. Only a Person: World Anvil refuses any other
  // article with "No Person found for id", and an entity with no article of
  // its own cannot be linked to at all.
  const people = useMemo(
    () =>
      entities
        .filter((e) => e.template === "person" && e.wa_id)
        .slice()
        .sort((a, b) => a.title.localeCompare(b.title)),
    [entities],
  );
  const [detail, setDetail] = useState<Detail | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  // The links panel, open over the article it was opened on.
  const [linking, setLinking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // When the backend stopped answering, and what it was doing at the time. The
  // page keeps whatever it had on screen; nothing here throws it away.
  const [offline, setOffline] = useState<string | null>(null);
  // The backend does not reload itself, so it can be running code older than
  // the files on disk. It says so, and this is where that gets said out loud:
  // a stale process was behind three bugs that looked like something else.
  const [stale, setStale] = useState(false);
  // Offline mode, which start.bat sets on a desktop: files are edited here,
  // and anything that would reach World Anvil is refused. Unrelated to
  // `offline` above, which is the backend itself not answering.
  const [offlineMode, setOfflineMode] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [onlyFilled, setOnlyFilled] = useStored("onlyFilled", true);
  // Brings back the fields this kind of article sets aside.
  const [everyField, setEveryField] = useStored("everyField", false);
  const [creating, setCreating] = useState(false);
  // The Vital Statistics rows and the frontmatter keep their own drafts, so
  // each says when it holds unsaved work. Without it, leaving an article took
  // an unsaved row with it and said nothing.
  const [panelDirty, setPanelDirty] = useState({ sidebar: false, frontmatter: false });
  // One reading of what World Anvil holds about the open article: its icon,
  // where it is filed, the pictures it carries. Three panels show parts of it
  // and used to ask for it separately.
  const [live, setLive] = useState<LiveView | null>(null);

  // The address bar holds which screen is open. Back, forward, reload and a
  // pasted link all land where they say they will.
  //
  // Read through a ref by the leave guard, which is given to useRoute once and
  // must not be rebuilt on every keystroke in a field.
  const unsaved = useRef<{ fields: string[]; title: string; slug: string | null }>(
    { fields: [], title: "", slug: null });
  // Asked only when the move would replace the article on screen. Another
  // screen opens over it and keeps its unsaved work, so asking there would be
  // a question with nothing behind it.
  const guard = useCallback(
    (_from: Route, to: Route) =>
      to.kind !== "entity" || to.slug === unsaved.current.slug ||
      allowLeaving(unsaved.current.fields, unsaved.current.title),
    [],
  );
  const [route, go] = useRoute(guard);

  // A panel opens over the entity rather than closing it, so closing the panel
  // comes back to where it was opened from.
  const lastEntity = useRef<string | null>(null);
  if (route.kind === "entity") lastEntity.current = route.slug;
  const slug = route.kind === "entity" ? route.slug : lastEntity.current;
  const showTodo = route.kind === "todo";
  const showChron = route.kind === "chronology";
  const showBulk = route.kind === "publish";
  const showImages = route.kind === "images";
  const showWorld = route.kind === "world";
  const showCategories = route.kind === "categories";
  const showMaps = route.kind === "maps";
  const showBoards = route.kind === "boards";
  // Import is the Sync page's second tab, kept as its own address so a link
  // to it still opens there.
  const showSync = route.kind === "sync" || route.kind === "import";
  const panelOpen =
    showTodo || showChron || showBulk || showImages || showWorld || showCategories
    || showMaps || showBoards || showSync;
  // The last change made on the categories page, numbered so the same change
  // twice is still news. The editor behind it carries an unsaved category
  // choice through a rename with it.
  const [categoryChange, setCategoryChange] =
    useState<(CategoryChange & { seq: number }) | null>(null);
  const back = () =>
    go(lastEntity.current ? { kind: "entity", slug: lastEntity.current } : { kind: "home" });

  const readLive = useCallback(() => {
    if (!slug) return;
    liveView(slug)
      .then(setLive)
      .catch(() => {});
  }, [slug]);

  useEffect(() => {
    if (!slug) return;
    let wanted = true;
    setLive(null);
    liveView(slug)
      .then((v) => wanted && setLive(v))
      .catch(() => {});
    return () => {
      wanted = false;
    };
  }, [slug]);

  useEffect(() => {
    if (!slug) return;
    // A reply for the article just left has to be dropped. Two quick presses
    // and the slower read landed last, putting one article's text on screen
    // under another's name.
    let live = true;
    setEdits({});
    setLinking(false);
    setPanelDirty({ sidebar: false, frontmatter: false });
    setDetail(null);
    getEntity(slug)
      .then((d) => live && setDetail(d))
      .catch((e) => live && failed(e));
    return () => {
      live = false;
    };
  }, [slug]);

  const dirtyFields = [
    ...Object.keys(edits),
    ...(panelDirty.sidebar ? ["Vital Statistics"] : []),
    ...(panelDirty.frontmatter ? ["frontmatter"] : []),
  ];
  unsaved.current = {
    fields: dirtyFields, title: detail?.entity.title ?? slug ?? "", slug,
  };

  // Switching entity replaces what is on screen, so unsaved text would go with
  // it. Same for closing the tab, and for a back press.
  function selectEntity(next: string) {
    if (next === slug && route.kind === "entity") return;
    if (!allowLeaving(dirtyFields, detail?.entity.title ?? slug ?? "")) return;
    go({ kind: "entity", slug: next });
  }

  useEffect(() => {
    if (dirtyFields.length === 0) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirtyFields.length]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  /** Turn a failed call into something a person can read, and remember which
      kind it was, so an unreachable backend can be waited out. */
  const failed = useCallback((e: unknown) => {
    if (e instanceof ApiError && e.kind === "offline") {
      setOffline(e.message);
      setError(null);
      return;
    }
    setOffline(null);
    setError(e instanceof ApiError ? e.plain : String(e));
  }, []);

  const load = useCallback(() => {
    listEntities()
      .then((r) => {
        setEntities(r.entities);
        setOffline(null);
      })
      .catch(failed);
  }, [failed]);

  // Waiting out a restart. The backend runs without --reload, so a Python
  // change means stopping and starting it, and the page in front of you goes
  // quiet in the meantime. It asks every couple of seconds and picks up on its
  // own rather than leaving a stale screen and no explanation.
  useEffect(() => {
    if (offline === null) return;
    const timer = window.setInterval(() => {
      void reachable().then((up) => {
        if (!up) return;
        setOffline(null);
        load();
        if (slug) getEntity(slug).then(setDetail).catch(failed);
      });
    }, 2000);
    return () => window.clearInterval(timer);
  }, [offline, load, slug, failed]);

  useEffect(load, [load]);

  // Long work on the backend — a check, a push, a picture reading — goes on
  // after its page is left. What is running, and a publish job that ended
  // while its page was closed, so the screen that is open can say so.
  const [working, setWorking] = useState<Work[]>([]);
  const [ended, setEnded] = useState<string | null>(null);
  const wasWorking = useRef<Work[]>([]);
  const onPublishPage = useRef(false);
  onPublishPage.current = route.kind === "publish" || route.kind === "sync";

  const hear = useCallback((said: Health | null) => {
    if (!said) return;
    setStale(Boolean(said.stale));
    setOfflineMode(Boolean(said.offline));
    const now = said.working ?? [];
    const gone = wasWorking.current.find(
      (w) => w.what === "publish" && !now.some((n) => n.what === "publish"));
    if (gone && !onPublishPage.current) setEnded(gone.kind);
    wasWorking.current = now;
    // The same answer is not a change. A new array every half minute re-drew
    // the whole page, and a drop-down being scrolled closed under the cursor.
    setWorking((was) => (JSON.stringify(was) === JSON.stringify(now) ? was : now));
  }, []);

  // Asked when a screen opens and every half minute after, or every couple of
  // seconds while something is running. Local and memoised on the backend, so
  // it costs nothing worth counting.
  const anyWorking = working.length > 0;
  useEffect(() => {
    let watching = true;
    const ask = () => void health().then((said) => watching && hear(said));
    ask();
    const timer = window.setInterval(ask, anyWorking ? 2000 : 30000);
    return () => {
      watching = false;
      window.clearInterval(timer);
    };
  }, [anyWorking, hear, route.kind]);

  // Opening the publish page is seeing what the job found.
  if ((route.kind === "publish" || route.kind === "sync") && ended !== null) setEnded(null);

  // A panel saving its own part of the file changes what the list shows: the
  // category it is grouped under, the status badge, whether it has drifted.
  // Taking the new detail without re-reading the list left the row stale until
  // something else happened to refresh it.
  const absorb = useCallback((next: Detail) => {
    setDetail(next);
    void listEntities().then((r) => setEntities(r.entities));
  }, []);

  // The sidebar and the frontmatter keep their own unsaved values, and hand
  // their saves up here while they have any. The Save button counted their
  // changes and saved only the text fields, so "Save 1" on a frontmatter
  // change saved nothing.
  const panelSaves = useRef<{ sidebar?: () => Promise<void>; frontmatter?: () => Promise<void> }>({});
  const registerSidebarSave = useCallback((fn: (() => Promise<void>) | null) => {
    panelSaves.current.sidebar = fn ?? undefined;
  }, []);
  const registerFrontmatterSave = useCallback((fn: (() => Promise<void>) | null) => {
    panelSaves.current.frontmatter = fn ?? undefined;
  }, []);

  async function save() {
    if (!slug || dirtyFields.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      if (Object.keys(edits).length > 0) {
        const updated = await saveEntity(slug, edits);
        setDetail(updated);
        setEdits({});
      }
      // The frontmatter last: changing the template there can move the file.
      await panelSaves.current.sidebar?.();
      await panelSaves.current.frontmatter?.();
      const refreshed = await listEntities();
      setEntities(refreshed.entities);
    } catch (e) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  const aside = new Set(everyField ? [] : detail?.aside ?? []);
  const fields = detail
    ? detail.fields.filter(
        (f) =>
          f.value.trim() ||
          edits[f.label] ||
          // A field this kind of article leaves empty on purpose stays out of
          // the way, whichever other switch is set.
          (!aside.has(f.label) &&
            (!onlyFilled ||
              // The sidebar's open-ended blocks stay visible even when empty.
              // They are few, they lead the article, and a field nobody can see
              // is a field nobody can fill.
              f.section === "sidebar")),
      )
    : [];

  return (
    <div className="flex h-screen bg-white text-slate-900">
      <EntityList entities={entities} selected={slug}
        unread={entities.length === 0 && offline !== null}
        unsaved={dirtyFields.length > 0 ? slug : null}
        onSelect={selectEntity}
        onNew={() => setCreating(true)}
        onTodo={() => go({ kind: "todo" })}
        onChronology={() => go({ kind: "chronology" })}
        onPublishAll={() => go({ kind: "publish" })}
        onImages={() => go({ kind: "images" })}
        onWorld={() => go({ kind: "world" })}
        onCategories={() => go({ kind: "categories" })}
        onMaps={() => go({ kind: "maps" })}
        onBoards={() => go({ kind: "boards" })}
        onSync={() => go({ kind: "sync" })}
        page={route.kind === "import" ? "sync" : route.kind}
      />

      {creating && (
        <NewEntity
          onClose={() => setCreating(false)}
          onCreated={(created) => {
            setCreating(false);
            setEdits({});
            setDetail(created);
            go({ kind: "entity", slug: created.entity.slug });
            void listEntities().then((r) => setEntities(r.entities));
          }}
        />
      )}

      {committing && (
        <CommitChanges
          onClose={() => setCommitting(false)}
          // The list marks entities holding uncommitted work; it is read again
          // so those marks clear.
          onCommitted={load}
        />
      )}

      <main className="flex flex-1 flex-col overflow-hidden">
        <Working
          working={working.filter((w) =>
            !(w.what === "publish" && showBulk && !SYNCING.has(w.kind)) &&
            !(w.what === "publish" && showSync && SYNCING.has(w.kind)) &&
            !(w.what === "pictures" && showImages))}
          ended={showBulk || showSync ? null : ended}
          onOpen={(what, kind) => go({ kind: what === "pictures" ? "images"
            : SYNCING.has(kind ?? "") ? "sync" : "publish" })}
          onDismiss={() => setEnded(null)}
        />

        {/* The editor is kept behind the other screens, unsaved work and all,
            so it is said here: a push sends only what is saved. */}
        {panelOpen && detail && dirtyFields.length > 0 && (
          <div className="flex items-center gap-3 border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-900">
            <span>
              <strong>{detail.entity.title} has unsaved changes</strong> ({dirtyFields.join(", ")}).
              They are kept, and nothing unsaved is sent by a push.
            </span>
            <button onClick={back} className="ml-auto shrink-0 underline">
              back to it
            </button>
          </div>
        )}

        {showBulk && (
          <PublishAll
            onClose={back}
            onPushed={() => void listEntities().then((r) => setEntities(r.entities))}
          />
        )}

        {showChron && <Chronology onClose={back} />}

        {showTodo && (
          <Todo
            onClose={back}
            onOpen={(next) => selectEntity(next)}
          />
        )}

        {showImages && (
          <Images onClose={back} onOpen={(next) => selectEntity(next)} />
        )}

        {showWorld && <World onClose={back} />}

        {showMaps && <MapsPage onClose={back} />}

        {showBoards && <BoardsPage onClose={back} />}

        {showSync && (
          <SyncPage
            tab={route.kind === "import" ? "import" : "differences"}
            onTab={(tab) => go({ kind: tab === "import" ? "import" : "sync" })}
            onClose={back}
            onOpen={(next) => selectEntity(next)}
            onSettled={() => void listEntities().then((r) => setEntities(r.entities))}
          />
        )}

        {showCategories && (
          <CategoriesPage
            onClose={back}
            onOpen={(next) => selectEntity(next)}
            onChanged={(change) => {
              setCategoryChange((was) => ({ ...change, seq: (was?.seq ?? 0) + 1 }));
              void listEntities().then((r) => setEntities(r.entities));
              if (slug) getEntity(slug).then(setDetail).catch(failed);
            }}
          />
        )}

        {offline !== null && (
          <div className="flex items-center gap-3 border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-900">
            <span>
              <strong>The editor cannot reach its backend.</strong> Nothing on
              screen has been lost, and nothing can be saved until it answers.
              On a desktop, run{" "}
              <span className="font-mono text-[12px]">companion_app\start.bat</span>{" "}
              to start it. On the server, check the backend container.
            </span>
            <button
              onClick={() =>
                void reachable().then((up) => {
                  if (!up) return;
                  setOffline(null);
                  load();
                })
              }
              className="ml-auto shrink-0 rounded border border-amber-400 bg-white px-2 py-0.5 text-xs font-medium hover:bg-amber-100"
            >
              Try now
            </button>
          </div>
        )}

        {stale && offline === null && (
          <div className="border-b border-violet-300 bg-violet-50 px-6 py-2 text-sm text-violet-900">
            <strong>The backend is running older code than the files on disk.</strong>{" "}
            It does not reload itself. On a desktop, stop its window and run{" "}
            <span className="font-mono text-[12px]">companion_app\start.bat</span>{" "}
            again. On the server, deploy again. Nothing on screen is lost.
          </div>
        )}

        {offlineMode && offline === null && (
          <div className="flex items-center gap-3 border-b border-sky-300 bg-sky-50 px-6 py-2 text-sm text-sky-900">
            <span>
              <strong>Offline mode.</strong> This copy edits the files on this
              computer and does not contact World Anvil, so publishing, pulling
              and checking against the site are refused. Commit what changes
              here and deploy it; publish from the server.
            </span>
            {/* Offline only: online, the app commits as it publishes. */}
            <button
              onClick={() => setCommitting(true)}
              className="ml-auto shrink-0 rounded border border-sky-400 bg-white px-2 py-0.5 text-xs font-medium hover:bg-sky-100"
            >
              Commit changes…
            </button>
          </div>
        )}

        {error && (
          <div className="border-b border-red-200 bg-red-50 px-6 py-2 text-sm text-red-800">
            {error}
          </div>
        )}

        {!panelOpen && !detail && (
          <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
            {slug ? "Loading…" : "Pick an entity to edit."}
          </div>
        )}

        {/* Kept on the page while another screen is open, only hidden. The
            sidebar and the frontmatter hold their unsaved rows themselves,
            and taking the editor off the page to show the publish screen
            threw them away without a word. */}
        {detail && (
          <div className={panelOpen ? "hidden" : "contents"}>
            <header className="flex items-center gap-4 border-b border-slate-200 px-6 py-3">
              <div className="min-w-0 flex-1">
                <h1 className="truncate text-lg font-semibold">{detail.entity.title}</h1>
                <p className="truncate text-xs text-slate-500">
                  {detail.entity.path} · {detail.entity.template}
                  {detail.entity.wa_id ? "" : " · not on World Anvil"}
                </p>
              </div>
              <span
                className={`rounded px-2 py-0.5 text-xs font-medium ${
                  STATUS_TONE[detail.entity.status] ?? "bg-slate-200 text-slate-700"
                }`}
              >
                {detail.entity.status}
              </span>
              <EntityActions
                detail={detail}
                mayLeave={() =>
                  allowLeaving(dirtyFields, detail.entity.title)
                }
                onRenamed={(next) => {
                  setDetail(next);
                  go({ kind: "entity", slug: next.entity.slug }, true);
                  void listEntities().then((r) => setEntities(r.entities));
                }}
                onRemoved={() => {
                  setDetail(null);
                  go({ kind: "home" }, true);
                  setEdits({});
                  void listEntities().then((r) => setEntities(r.entities));
                }}
              />
              <label className="flex items-center gap-1.5 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={onlyFilled}
                  onChange={(e) => setOnlyFilled(e.target.checked)}
                />
                Only fields with text
              </label>
              {(detail.aside ?? []).length > 0 && (
                <label
                  className="flex items-center gap-1.5 text-xs text-slate-600"
                  title={`This kind of article leaves ${detail.aside?.length} fields empty on purpose, such as ${detail.aside?.slice(0, 3).join(", ")}. They are kept out of the lists until they hold text; this brings them back.`}
                >
                  <input
                    type="checkbox"
                    checked={everyField}
                    onChange={(e) => setEveryField(e.target.checked)}
                  />
                  Every field
                </label>
              )}
              <button
                onClick={() => setLinking(!linking)}
                title="Find names of other articles across the whole article, and link them"
                className={`rounded border px-3 py-1.5 text-sm font-medium ${
                  linking
                    ? "border-sky-700 bg-sky-700 text-white"
                    : "border-slate-300 bg-white hover:bg-slate-100"
                }`}
              >
                Find links
              </button>
              <button
                onClick={save}
                disabled={busy || dirtyFields.length === 0}
                className="rounded bg-slate-800 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
              >
                {busy ? "Saving…" : dirtyFields.length ? `Save ${dirtyFields.length}` : "Saved"}
              </button>
            </header>

            <div className="flex-1 overflow-y-auto">
              {linking && (
                <AutoLink
                  key={"links:" + detail.entity.slug}
                  slug={detail.entity.slug}
                  fields={detail.fields.map((f) => [f.label, edits[f.label] ?? f.value])}
                  onApply={(changed) => setEdits((prev) => ({ ...prev, ...changed }))}
                  onClose={() => setLinking(false)}
                />
              )}
              <Publish
                slug={detail.entity.slug}
                title={detail.entity.title}
                goesAs={{
                  state: detail.frontmatter.wa_state === "public" ? "public" : "private",
                  draft: detail.frontmatter.wa_draft !== "false",
                }}
                onPushed={() => {
                  void listEntities().then((r) => setEntities(r.entities));
                  void getEntity(detail.entity.slug).then(setDetail);
                }}
              />

              {/* Keyed by article: each panel holds its own draft, and without
                  this the draft would follow you to the next one. */}
              {/* The picture sits beside the frontmatter rather than above
                  it: a thumbnail on its own line is too small to read and
                  costs a whole row of height. */}
              <div className="flex items-stretch">
                <div className="min-w-0 flex-1">
                  <Frontmatter
                    key={detail.entity.slug}
                    detail={detail}
                    live={live}
                    onLive={readLive}
                    onRefiled={() => {
                      void listEntities().then((r) => setEntities(r.entities));
                      if (slug) getEntity(slug).then(setDetail).catch(failed);
                    }}
                    onSaved={absorb}
                    onDirty={(d) =>
                      setPanelDirty((was) =>
                        was.frontmatter === d ? was : { ...was, frontmatter: d })
                    }
                    registerSave={registerFrontmatterSave}
                    categoryChange={categoryChange}
                    onManageCategories={() => go({ kind: "categories" })}
                  />
                </div>
                {(live?.images.length ?? 0) > 0 && (
                  <ImageColumn images={live!.images} />
                )}
              </div>

              <ArticleImages
                key={"pics:" + detail.entity.slug}
                slug={detail.entity.slug}
                images={live?.images ?? []}
                slots={live?.slots ?? []}
                onChanged={(next) =>
                  setLive((was) => (was ? { ...was, images: next } : was))
                }
              />

              {/* Each of these remounts when the article changes, so each
                  needs a key of its own: siblings sharing one is how React
                  loses track of which is which. Parents and spouses belong
                  to the Character template alone. */}
              {detail.entity.template === "person" && (
                <Relatives
                  key={"kin:" + detail.entity.slug}
                  slug={detail.entity.slug}
                  relatives={live?.relatives ?? []}
                  people={people}
                  onOpen={selectEntity}
                  onChanged={(next) =>
                    setLive((was) => (was ? { ...was, relatives: next } : was))
                  }
                />
              )}

              <Sidebar
                key={"sidebar:" + detail.entity.slug}
                slug={detail.entity.slug}
                template={detail.entity.template}
                aside={everyField ? [] : detail.aside ?? []}
                rows={detail.sidebar}
                onSaved={absorb}
                onDirty={(d) =>
                  setPanelDirty((was) => (was.sidebar === d ? was : { ...was, sidebar: d }))
                }
                registerSave={registerSidebarSave}
              />
              <Mirrored rows={detail.mirrored ?? []} />

              {fields.map((f, i) => (
                <Fragment key={`${detail.entity.slug}:${f.label}`}>
                  {/* The editor's heading over a run of fields, The Conflict
                      or Historical Significance, wherever the run begins
                      among the fields shown. */}
                  {f.group && f.group !== fields[i - 1]?.group && (
                    <h2 className="border-b border-slate-200 bg-slate-50 px-6 pt-5 pb-2 text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      {f.group}
                    </h2>
                  )}
                  <FieldEditor
                    slug={detail.entity.slug}
                    label={f.label}
                    value={edits[f.label] ?? f.value}
                    hint={f.hint}
                    onChange={(next) =>
                      setEdits((prev) => ({ ...prev, [f.label]: next }))
                    }
                  />
                </Fragment>
              ))}

              {fields.length === 0 && (
                <p className="px-6 py-8 text-sm text-slate-400">
                  No fields carry text yet. Untick “Only fields with text” to start one.
                </p>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
