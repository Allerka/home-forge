export type Entity = {
  slug: string;
  path: string;
  title: string;
  template: string;
  status: string;
  wa_id: string | null;
  wa_state: string | null;
  folder: string;
  /** The World Anvil category, as a full path. The list groups by it. */
  category: string;
  /** Its icon on World Anvil, as the class World Anvil holds; empty for none. */
  icon: string;
  words: number;
  /** Differs from what the manifest recorded at the last push. */
  dirty: boolean;
  /** Holds work git has no copy of. A push commits what it sends, so this is
      an edit that changed nothing publishable. */
  uncommitted: boolean;
};

export type Field = {
  label: string;
  key: string;
  section: string;
  value: string;
  hint?: string;
  // The editor's heading over the run of fields this one belongs to.
  group?: string;
};

export type Detail = {
  // Neither mark belongs to one article: both are worked out for the whole
  // corpus in a single pass, and this endpoint answers about one file. The
  // list is what carries them, and the open article has a row in it.
  entity: Omit<Entity, "dirty" | "uncommitted">;
  fields: Field[];
  sidebar: { label: string; value: string }[];
  /** Sidebar values World Anvil fills in from other articles. Read only. */
  mirrored?: Mirrored[];
  /** Fields and sidebar labels this kind of article leaves empty on purpose:
   *  out of the way until they hold text or every field is asked for. */
  aside?: string[];
  frontmatter: Record<string, string>;
};

export type Mirrored = { label: string; key: string; titles: string[]; from: string };

/**
 * A request that did not work out, saying which kind of not working out.
 *
 * The two are different problems and want different words. "Offline" means
 * nothing answered — the backend is not running, which is the ordinary case
 * after a restart — and the page can only wait and retry. Anything else is an
 * answer that said no, and the reason came from the backend.
 */
export class ApiError extends Error {
  readonly kind: "offline" | "refused";
  readonly status: number;
  readonly url: string;
  readonly detail: string;

  constructor(kind: "offline" | "refused", url: string, status = 0, detail = "") {
    super(
      kind === "offline"
        ? `the editor's backend is not answering at ${location.origin}`
        : `${status} from ${url}: ${detail.slice(0, 200)}`,
    );
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.url = url;
    this.detail = detail;
  }

  /** What to put in front of a person.
   *
   * The backend says why in the `detail` of a JSON body, and showing the body
   * put `{"detail":"'Locations' already exists"}` on screen, braces and all.
   */
  get plain(): string {
    if (this.kind === "offline") return "The editor cannot reach its backend.";
    try {
      const body = JSON.parse(this.detail) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail) return body.detail;
    } catch {
      // Not JSON: whatever it is, it is what the backend had to say.
    }
    return this.detail.slice(0, 300) || this.message;
  }
}

/** Whether an error body is the backend's own `{"detail": ...}`. */
function fromBackend(body: string): boolean {
  try {
    const parsed: unknown = JSON.parse(body);
    return typeof parsed === "object" && parsed !== null && "detail" in parsed;
  } catch {
    return false;
  }
}

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch {
    // fetch only rejects when the request never got an answer: the server is
    // down, or the browser is offline. A page left open while the backend is
    // restarted lands here, and used to report a bare "TypeError: Failed to
    // fetch" or nothing at all.
    throw new ApiError("offline", url);
  }
  if (!response.ok) {
    const detail = await response.text().catch(() => "");
    // The page is served by a proxy in front of the backend, Vite on a
    // desktop and nginx on the server, and the proxy answers 502 itself when
    // nothing is listening. That is the same situation as a fetch that never
    // got an answer, and reads the same way to whoever is looking at it.
    //
    // The backend also answers 502, when World Anvil could not be reached or
    // offline mode refused the call, and then it says why in a JSON `detail`.
    // That is the backend talking, and its reason is what gets shown.
    const gateway = (response.status === 502 || response.status === 503 ||
      response.status === 504) && !fromBackend(detail);
    throw new ApiError(gateway ? "offline" : "refused", url, response.status, detail);
  }
  return response.json() as Promise<T>;
}

/** A failure as a person should read it, whatever threw it. */
export function readable(e: unknown): string {
  if (e instanceof ApiError) return e.plain;
  return String(e).replace(/^Error:\s*/, "");
}


/** What the backend says about itself: answering at all, and running current code. */
/** Long work going on on the backend, which carries on when its page is left. */
export type Working = {
  what: "publish" | "pictures";
  kind: string;
  done: number;
  total: number;
  now: string;
  stopping: boolean;
};

export type Health = {
  ok: boolean;
  templates: number;
  stale: boolean;
  /** A desktop copy that edits files and never reaches World Anvil. */
  offline?: boolean;
  working: Working[];
  lastJob: { id: string; kind: string; finishedAt: string };
};

export async function health(): Promise<Health | null> {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) return null;
    return (await response.json()) as Health;
  } catch {
    return null;
  }
}

/** Whether the backend is answering at all. Used to wait out a restart. */
export async function reachable(): Promise<boolean> {
  return (await health()) !== null;
}

export function listEntities() {
  return json<{ entities: Entity[]; folders: string[]; templates: string[] }>(
    "/api/entities",
  );
}

export function getEntity(slug: string) {
  return json<Detail>(`/api/entities/${slug}`);
}

export function saveEntity(slug: string, fields: Record<string, string>) {
  return json<Detail>(`/api/entities/${slug}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fields }),
  });
}

/** A file that differs from the last commit, and the article it belongs to. */
export type ChangedFile = {
  path: string;
  state: "modified" | "new" | "deleted";
  title: string | null;
};

/** Work not yet committed, in the corpus and what the app records beside it. */
export type Changes = {
  offline: boolean;
  files: ChangedFile[];
  /** A commit message naming what changed, offered for editing. */
  message: string;
};

export type Committed = {
  committed: boolean;
  sha: string;
  subject: string;
  /** What is still uncommitted afterwards. */
  left: Changes;
};

export function pendingChanges() {
  return json<Changes>("/api/changes");
}

/** Commit the named files. The backend refuses outside offline mode. */
export function commitChanges(paths: string[], message: string) {
  return json<Committed>("/api/changes/commit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paths, message }),
  });
}

export function previewField(slug: string, label: string, value: string) {
  return json<{ bbcode: string }>(`/api/entities/${slug}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ label, value }),
  });
}

/** An article a name in the text could link to. */
export type LinkTarget = {
  title: string;
  kind: string;
  target: string;
  /** For people who share a title: their years, parents, category or opening
   *  words, whichever first tells them apart. */
  detail?: string;
  /** Set when the text names the article by another name: an earlier name, a
   *  nickname or a surname ("Southmere City" for Harborough). The link keeps the
   *  name the text uses. */
  alias?: string;
};

/** One place the text could take a link, found and not yet applied. */
export type LinkProposal = {
  id: string;
  field: string;
  start: number;
  end: number;
  /** The words as the text has them. */
  matched: string;
  /** The article it would link to; null when the name could mean several. */
  target: LinkTarget | null;
  /** Every article it could mean, when more than one could. */
  choices: LinkTarget[];
  before: string;
  after: string;
  /** A later mention of a name proposed earlier, or one already linked. */
  repeat: boolean;
};

/** Every link the editor's text could take. Writes nothing. */
export function findLinks(slug: string, fields: Record<string, string>, every: boolean) {
  return json<{ proposals: LinkProposal[] }>(`/api/entities/${slug}/links`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fields, every }),
  });
}

/** Every article a link typed by hand can go to, other names included. */
export function linkTargets() {
  return json<{ targets: LinkTarget[] }>("/api/links/targets");
}

/** The text with the accepted links in it: only the fields that changed. */
export function applyLinks(
  slug: string,
  fields: Record<string, string>,
  accepted: LinkProposal[],
) {
  return json<{ fields: Record<string, string> }>(`/api/entities/${slug}/links/apply`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ fields, accepted }),
  });
}

export type PublishStatus = {
  slug: string;
  tracked: boolean;
  reason?: string;
  /** For an article not yet created: the categories creating it would make. */
  newCategories?: string[];
  wa_id?: string;
  url?: string;
  state?: string;
  changed?: { key: string; local: number; remote: number }[];
  unchanged?: number;
  conflict?: { cached: string; live: string } | null;
  sidebarLinks?: {
    label: string;
    key: string;
    value: string;
    wants: string;
    multi: boolean;
    target?: { id: string; title: string };
    targets?: { id: string; title: string }[];
    problem?: string;
    live?: string | null;
    differs?: boolean;
    /** The row is left empty, so the field is cleared on World Anvil. */
    clear?: boolean;
  }[];
  sidebarLinkFields?: string[];
  sidebarUnknown?: string[];
  sidebarPanel?: {
    key: string;
    text: string;
    rows: string[];
    live?: string;
    differs?: boolean;
    safe?: boolean;
  } | null;
  /** The article's own properties — its icon, where it is filed. A `problem`
      is a value that cannot be sent, such as a category the world does not
      have; it carries no payload and is reported rather than pushed. */
  metadata?: {
    key: string;
    label: string;
    local: string;
    live: string;
    problem?: string;
    /** For a category it could not send: the levels World Anvil lacks. */
    newCategories?: string[];
  }[];
  sidebarWarnings?: {
    label: string;
    key: string;
    value: string;
    note: string;
    severity: "warn" | "refuse";
  }[];
  pushed?: string[];
  failed?: string[];
  verified?: boolean;
  /** Set when the check found everything matching and settled the manifest,
      which clears the entity's changed mark. */
  recorded?: boolean;
  /** The commit a successful push made of this entity's own files. */
  commit?: Commit | null;
  /** Set when the push overwrote an article that had moved on the site. */
  forced?: boolean;
  /** Where the overwritten article was saved, relative to the repository. */
  keptCopy?: string | null;
  /** The front page's list, rewritten after a push that sent something. */
  homepage?: HomepageResult | null;
};

export type Commit = {
  committed: boolean;
  sha?: string;
  subject?: string;
  reason?: string;
};

export type ArticleImage = {
  key: string;
  label: string;
  id: number;
  title: string;
  url: string;
  width: number | null;
  height: number | null;
};

/**
 * What World Anvil holds about one article, for the panels that show it.
 *
 * One request answers the icon, the category and the pictures. They used to
 * ask separately, which was two identical reads of the same article per
 * article opened — four in development, where effects run twice.
 */
/** A parent World Anvil holds for an article.
 *
 * Set in the character relationships panel rather than in the article's own
 * fields, which is why it is not a template field and cannot be edited here.
 * `slug` is the entity in this corpus when the parent is one, so the app can
 * open it; a parent with no local entity has none.
 */
export type Relative = {
  key: string;
  label: string;
  title: string;
  wa_id: string;
  slug: string | null;
};

export type LiveView = {
  slug: string;
  tracked: boolean;
  reason?: string;
  wa_id?: string;
  url?: string;
  state?: string;
  /** Kept from readers whatever `state` says. Every article created here
   *  starts as one. */
  draft?: boolean;
  icon: IconStatus;
  category: CategoryStatus;
  images: ArticleImage[];
  /** The image fields this article can hold, and what is in each. Part of the
      one reading, because a second request for it would undo the point of
      collapsing three into one. */
  slots: ImageSlot[];
  relatives: Relative[];
};

export function liveView(slug: string) {
  return json<LiveView>(`/api/entities/${slug}/live`);
}

export function publishStatus(slug: string) {
  return json<PublishStatus>(`/api/entities/${slug}/publish`);
}

/** What the live article holds that the file does not, and what a pull wrote. */
export type PullStatus = {
  slug: string;
  tracked: boolean;
  reason?: string;
  url?: string;
  state?: string;
  title?: string;
  updateDate?: string;
  sections?: { key: string; label: string; local: number; live: number }[];
  rows?: { key: string; label: string; local: number; live: number; value: string }[];
  metadata?: { key: string; label: string; local: string; live: string }[];
  blank?: { key: string; label: string; kind: string; local: number }[];
  composed?: { key: string; label: string; live: number }[];
  /** Links the site holds that cannot be written back as titles. */
  unpulled?: { key: string; label: string; value: string; problem: string }[];
  uncommitted?: string[];
  pulled?: string[];
  failed?: string[];
  kept?: string | null;
  commit?: { committed: boolean; sha?: string; reason?: string } | null;
};

export function pullStatus(slug: string) {
  return json<PullStatus>(`/api/entities/${slug}/pull`);
}

export function pullApply(slug: string) {
  return json<PullStatus>(`/api/entities/${slug}/pull`, { method: "POST" });
}

export function publishPush(slug: string, force = false) {
  return json<PublishStatus>(
    `/api/entities/${slug}/publish${force ? "?force=true" : ""}`,
    { method: "POST" },
  );
}

export function saveSidebar(slug: string, rows: { label: string; value: string }[]) {
  return json<Detail>(`/api/entities/${slug}/sidebar`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ rows }),
  });
}

export function listFolders() {
  return json<{
    folders: {
      folder: string;
      count: number;
      template: string | null;
      /** What most of that folder is filed under, as a suggestion. */
      category: string;
      categoryShare: number;
    }[];
    templates: string[];
  }>("/api/folders");
}

export function createEntity(body: {
  title: string;
  template: string;
  folder: string;
  era: string;
  category?: string;
  /** How it goes onto World Anvil when it is created there. */
  state?: "private" | "public";
  draft?: boolean;
}) {
  return json<Detail>("/api/entities", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** What creating an article did. Creating sends the text; what a push sends
 *  (category, icon, linked rows) follows at once, and is reported here. */
export type Created = {
  slug: string;
  wa_id: string;
  state: string;
  /** Whether World Anvil holds it as a Draft, read back after creating. */
  draft?: boolean;
  pushed?: string[];
  failed?: string[];
  /** Why the follow-up push did not happen, when it did not. */
  reason?: string;
  /** Categories the file named that World Anvil lacked, made first. */
  categoriesMade?: string[];
  /** The front page's list, rewritten once the article exists. */
  homepage?: HomepageResult | null;
};

export function createOnWorldAnvil(slug: string, title?: string) {
  return json<Created>(
    `/api/entities/${slug}/create`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title ?? null }),
    },
  );
}

export type SearchHit = {
  slug: string | null;
  title: string;
  folder: string;
  template: string;
  kind: "entity" | "origin" | "reference";
  compiled?: boolean;
  total: number;
  matches: { field: string; snippet: string; count: number }[];
};

export function searchCorpus(q: string) {
  return json<{
    query: string;
    results: SearchHit[];
    entities: number;
    truncated: boolean;
  }>(`/api/search?q=${encodeURIComponent(q)}`);
}

export type RemovalRisk = {
  slug: string;
  title: string;
  folder: string;
  files: string[];
  words: number;
  wa_id: string | null;
  uncommitted: string[];
};

export function removalRisk(slug: string) {
  return json<RemovalRisk>(`/api/entities/${slug}/removal`);
}

export function removeEntity(slug: string) {
  return json<RemovalRisk & { removed: boolean }>(`/api/entities/${slug}`, {
    method: "DELETE",
  });
}

export function renameEntity(
  slug: string,
  body: { title?: string; slug?: string },
) {
  return json<Detail>(`/api/entities/${slug}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** The article a category opens in place of its own page. */
export type CategoryRedirect = { id: string; title: string };

export type Category = {
  id: string;
  title: string;
  path: string;
  articles: number;
  redirect?: CategoryRedirect | null;
  /** public or private; absent until the categories are read again. */
  state?: string | null;
};

/** Delete an unpublished, empty category. The backend checks both against
 *  World Anvil before it sends anything. */
export function deleteCategory(path: string) {
  return json<{ path: string; id: string; deleted: boolean; already: boolean }>(
    "/api/categories/delete",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    },
  );
}

export function listCategories() {
  return json<{
    categories: Category[];
    eras: string[];
    statuses: string[];
    editable: string[];
  }>("/api/categories");
}

/** Make a category open an article, or with "" its own page again. */
export function setCategoryRedirect(path: string, article: string) {
  return json<{ path: string; id: string; redirect: CategoryRedirect | null }>(
    "/api/categories/redirect",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, article }),
    },
  );
}

/** An article a pin can link to. */
export type PinArticle = { id: string; title: string; class: string };

/** One pin on a world map, what it links to, and what its title proposes. */
export type MapPin = {
  map: string;
  mapId: string;
  id: string;
  title: string;
  linked: { field: string; id: string; title: string } | null;
  article: PinArticle | null;
  problem: string;
};

/** A world map, its image, and where each of its pins sits on it. */
export type WorldMap = {
  id: string;
  title: string;
  pins: number;
  image: string;
  /** x counts image pixels from the left, y from the bottom. */
  places: MapPlace[];
};

/** A pin as the map draws it and its panel edits it. */
export type MapPlace = {
  id: string;
  title: string;
  x: number | null;
  y: number | null;
  picture: string;
  /** The pin type's id. */
  type?: string;
  description?: string;
  state?: string;
  link?: { field: string; id: string; title: string } | null;
};

export function updatePin(id: string, change: {
  title?: string; description?: string; x?: number; y?: number; type?: string;
  article?: string; private?: boolean;
}) {
  return json<{ id: string; changed: string[]; failed: string[];
                link: { field: string; id: string; title: string } | null }>(
    `/api/maps/pins/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(change),
    });
}

export function mapPins() {
  return json<{
    pins: MapPin[];
    maps: WorldMap[];
    articles: PinArticle[];
  }>("/api/maps/pins");
}

/** One of World Anvil's pin types, with the picture it shows on a map. */
export type PinType = { id: string; title: string; identifier: string; tags: string;
                        picture: string;
                        /** The picture's size on the map, and the point of it that is the place. */
                        size?: Array<number | null>;
                        anchor?: Array<number | null> };

export function pinTypes(refresh = false) {
  return json<{ types: PinType[] }>(`/api/maps/types${refresh ? "?refresh=true" : ""}`);
}

export function createPin(pin: { map: string; x: number; y: number; title: string;
                                 type: string; article: string; private: boolean }) {
  return json<{
    id: string;
    title: string;
    /** Whether the pin read back at the place it was put. */
    placed: boolean;
    state: string;
    link: { linked: { id: string }[]; failed: { reason: string }[] } | null;
  }>("/api/maps/pins/new", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(pin),
  });
}

export function linkPins(links: { id: string; article: string }[]) {
  return json<{
    linked: { id: string; title: string; field: string }[];
    failed: { id: string; title?: string; reason: string }[];
  }>("/api/maps/pins", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ links }),
  });
}

/** How the front page's list of recent articles is kept. */
export type HomepageSettings = {
  enabled: boolean;
  count: number;
  /** Which of the world's four homepage blocks it is written into. */
  block: string;
  blocks: string[];
  most: number;
};

/** What rewriting the list did. Carried by a push, a create, and a state
 *  change too, where `error` says it failed without failing the publish. */
export type HomepageResult = {
  changed?: boolean;
  off?: boolean;
  articles?: string[];
  block?: string;
  cleared?: string | null;
  error?: string;
  /** Saved copies of articles the site no longer has, moved aside on the way. */
  retired?: string[];
  /** Titles that came onto the list, and that went off it. */
  added?: string[];
  dropped?: string[];
};

export function homepageSettings() {
  return json<HomepageSettings>("/api/homepage");
}

export function saveHomepage(change: { enabled?: boolean; count?: number; block?: string }) {
  return json<HomepageResult>("/api/homepage", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(change),
  });
}

export function refreshHomepage() {
  return json<HomepageResult>("/api/homepage/refresh", { method: "POST" });
}

/** An article World Anvil holds that no file in the corpus does. */
export type ImportableArticle = {
  id: string;
  title: string;
  template: string;
  /** Whether the template reference knows its template; one it does not cannot come in. */
  known: boolean;
  category: string;
  state: string | null;
  /** Characters of prose it holds on the site. */
  prose: number;
  url: string | null;
  /** A corpus entity of the same title, which this may be a second copy of. */
  sameTitle: string | null;
  /** One of World Anvil's own onboarding articles. */
  onboarding: boolean;
  /** Where it would go, and its era, as suggested. */
  folder: string;
  era: string;
};

export function importable() {
  return json<{
    articles: ImportableArticle[];
    folders: string[];
    eras: string[];
    templates: string[];
    /** Saved copies of articles the site no longer has, moved aside. */
    retired?: string[];
    /** Articles the site no longer has that a corpus file still holds. */
    goneButFiled?: string[];
    /** Why nothing was moved aside, when the site's list looked short. */
    sweepHeld?: string;
  }>("/api/import");
}

/** Bring one in. The folder is made if it is new. */
export function importArticle(id: string, folder: string, era: string) {
  return json<{
    slug: string;
    failed: string[];
    unpulled: { key: string; label: string; problem: string }[];
    commit: { committed: boolean; sha?: string; reason?: string } | null;
  }>("/api/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, folder, era }),
  });
}

/** Make a category public or private, and with `inside` those below it. */
export function setCategoryState(path: string, state: "public" | "private", inside: boolean) {
  return json<{ path: string; state: string; changed: string[]; already: string[] }>(
    "/api/categories/state",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path, state, inside }),
    },
  );
}

/** What renaming or moving a category would do, and what it did. */
export type CategoryPlan = {
  path: string;
  id: string;
  becomes: string;
  moves: boolean;
  rewrites: { slug: string; was: string; becomes: string }[];
  descendants: string[];
  renamed?: boolean;
  rewritten?: string[];
  commit?: Commit | null;
  /** Whether World Anvil stored the title that was sent. */
  verified?: boolean;
  /** The path asked for. `becomes` is what World Anvil made of it. */
  asked?: string;
};

export function createCategory(title: string, parent: string) {
  return json<{
    id: string;
    /** The title World Anvil stored, which can differ from the one sent. */
    title: string;
    path: string;
    state?: string;
    url?: string;
    verified?: boolean;
    asked?: string;
  }>(
    "/api/categories",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, parent }),
    },
  );
}

/** Make whatever part of a category path World Anvil lacks, the top first. */
export function ensureCategory(path: string) {
  return json<{ made: string[] }>("/api/categories/ensure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
}

/** Ask before making the categories a path is missing. -> whether to go on. */
export function confirmCategories(paths: string[]): boolean {
  const unique = [...new Set(paths)].sort();
  const which = unique.length === 1 ? "This category does" : "These categories do";
  return window.confirm(
    `${which} not exist on World Anvil:\n` +
      unique.map((p) => `  ${p}`).join("\n") +
      "\n\nMake " + (unique.length === 1 ? "it" : "them") +
      " now, as private? If a path is mistyped, cancel and correct the " +
      "file's category instead.",
  );
}

export function categoryPlan(path: string, title: string, parent: string | null) {
  return json<CategoryPlan>("/api/categories/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, title, parent }),
  });
}

/** What reading the categories again found, and which files it moved. */
export type CategorySync = {
  categories: number;
  renamed: { from: string; to: string }[];
  added: string[];
  gone: string[];
  rewritten: { slug: string; was: string; becomes: string }[];
  commit: Commit | null;
};

/** Read the categories again, and move the files after a rename made on the site. */
export function refreshCategories() {
  return json<CategorySync>("/api/categories/refresh", { method: "POST" });
}

export function renameCategory(path: string, title: string, parent: string | null) {
  return json<CategoryPlan>("/api/categories", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, title, parent }),
  });
}

/** What saving frontmatter did to the template: a `type` naming one makes
 *  an entity that template, until it is on World Anvil. */
export type Retemplated = {
  from: string;
  to: string;
  moved: { from: string; to: string } | null;
};

export function saveFrontmatter(slug: string, values: Record<string, string>) {
  return json<Detail & { retemplated?: Retemplated | null }>(
    `/api/entities/${slug}/frontmatter`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values }),
  });
}

export type IconStatus = {
  slug: string;
  tracked: boolean;
  reason?: string;
  local: string;
  live?: string;
  differs?: boolean;
  moved?: boolean;
  verified?: boolean;
};

/** One picture in the world, and what is using it. */
export type LibraryImage = {
  id: string;
  /** The folder World Anvil files it in; "-1" is the root. */
  folder: string;
  /** When it was uploaded, and when its record last changed. */
  created: string | null;
  updated: string | null;
  title: string;
  url: string;
  pageUrl: string;
  state: string;
  size: number | null;
  /** A record World Anvil kept after an upload that did not finish. */
  empty: boolean;
  /** What holds it. A map, a manuscript or the world has no slug, since none
      of those opens in this editor. */
  usedBy: { slug: string | null; title: string; label: string }[];
};

/**
 * The picture library, and the three questions worth asking of it: what is
 * attached to nothing, what holds no file, and which articles have no picture.
 *
 * An image record does not say what uses it and an article names only the
 * images it holds, so both sides are read and crossed here. A picture put in
 * an article's prose counts as used, which only counting the image fields got
 * wrong.
 */
export type ImageLibrary = {
  read: string | null;
  failed: string[];
  /** The folders the pictures sit in. There is no listing of these — the world
      endpoint answers with nothing — so each is resolved by the id an image
      carries, and the loose ones are gathered under a name of their own. */
  folders: { id: string; title: string; count: number }[];
  counts: {
    images: number;
    unused: number;
    empty: number;
    articlesWithout: number;
    bytes: number;
  };
  images: LibraryImage[];
  articlesWithout: { slug: string; title: string }[];
};

/** A picture the article can hold, and what is in it. */
export type ImageSlot = { key: string; label: string; id: number | null };

/**
 * Put an already-uploaded picture in one of the article's image fields, or
 * take one out with null.
 *
 * Uploading is not possible from here and not possible at all: World Anvil's
 * own documentation says the image endpoint cannot take a binary.
 */
export function setArticleImage(slug: string, key: string, id: number | null) {
  return json<{
    slug: string;
    key: string;
    id: number | null;
    verified: boolean;
    images: ArticleImage[];
  }>(`/api/entities/${slug}/image`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key, id }),
  });
}

/**
 * Change an image's own record.
 *
 * Not the filename: World Anvil marks it read-only, and it is the storage hash
 * rather than the name anybody reads. The title is the one that shows.
 */
export function setImageDetails(id: number, values: Record<string, string>) {
  return json<{ id: number; values: Record<string, string>; verified: boolean }>(
    `/api/images/${id}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ values }),
    },
  );
}

/**
 * The world's own prose, and whether the files and the site agree.
 *
 * `refused` is a field the converter cannot send back unchanged, so it is
 * pulled down to be read and kept but never pushed. `unknown` is a heading in
 * a file that names no field — nothing is sent for it, and saying so beats
 * losing it quietly.
 */
/** One of the world's own settings, as World Anvil holds it.
 *
 * `value` is what the site says, as text; `shown` is that same value for a
 * person, which for a month is its name and for a calendar its title. The
 * key is World Anvil's; the label and the note are this tool's. */
export type WorldSetting = {
  key: string;
  label: string;
  /** line | text | number | switch | choice | month | calendar | read —
   *  how the page offers it. `read` is shown and not editable. */
  kind: string;
  note: string;
  /** For a choice, the values it accepts. Empty otherwise. */
  choices: string[];
  /** True when World Anvil answers with this field but declares it nowhere,
   *  so sending it is a guess — made visible, and verified by read-back. */
  loose: boolean;
  value: string;
  shown: string;
  empty: boolean;
};

export type WorldSettingGroup = {
  group: string;
  title: string;
  blurb: string;
  fields: WorldSetting[];
  months: { place: number; name: string; days: number | null }[];
  calendars: { id: string; title: string | null }[];
};

export type WorldStatus = {
  title: string | null;
  url: string | null;
  /** The settings pages behind World Anvil's own, with no file behind them. */
  settings: WorldSettingGroup[];
  groups: {
    group: string;
    file: string;
    title: string;
    present: boolean;
    fields: {
      label: string;
      key: string;
      /** How many words the site holds for it. */
      words: number;
      /** What the file holds, as markdown. This is what is edited. */
      text: string;
    }[];
  }[];
  changed: {
    group: string; key: string; label: string;
    local: number; remote: number; emptying: boolean;
  }[];
  refused: { key: string; label: string; refused: string }[];
  unknown: Record<string, string[]>;
  written?: string[];
  pushed?: string[];
  failed?: string[];
  verified?: boolean;
  /** What a settings change did. Absent on a plain read.
   *
   * Named apart from the file status's `refused` and `failed` above, which
   * are the world's prose and mean something else. */
  sent?: { key: string; label: string }[];
  unchanged?: { key: string; label: string }[];
  /** Not sent: a value that moved on the site, or one this tool would not
   * accept. */
  held?: { key: string; label: string; why: string }[];
  /** Sent, and the site did not keep it. */
  notKept?: { key: string; label: string }[];
};

/** Change the world's own settings. No file behind these; the site is the
 * only copy, so each change carries what the page was shown and is refused
 * if the site has moved on. */
export function saveSettings(
  changes: Record<string, { was: string; now: string }>,
) {
  return json<WorldStatus>("/api/world/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ changes }),
  });
}

export function worldStatus() {
  return json<WorldStatus>("/api/world");
}

/** Overwrite the world's files with what the site holds. */
export function pullWorld() {
  return json<WorldStatus>("/api/world/pull", { method: "POST" });
}

/** Write the world's prose into its file. Local only; sending is separate. */
export function saveWorld(group: string, values: Record<string, string>) {
  return json<WorldStatus>(`/api/world/${group}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values }),
  });
}

/** Send what the world's files say. */
export function pushWorld() {
  return json<WorldStatus>("/api/world/push", { method: "POST" });
}

export function imageLibrary() {
  // No-store: this answers from a cache on disk that a reading replaces, and a
  // browser holding its own copy on top of that would show pictures twice
  // deleted.
  return json<ImageLibrary>("/api/images", { cache: "no-store" });
}

/** Whether the cached library still matches the site. Two or three requests. */
export type ImageFreshness = {
  read: string | null;
  live: number;
  held: number;
  gone: { id: string; title: string }[];
  added: string[];
  current: boolean;
};

export function imagesAreCurrent() {
  return json<ImageFreshness>("/api/images/current", { cache: "no-store" });
}

/** How far a reading of the library has got. Safe to ask while one runs. */
export type ImageProgress = {
  running: boolean;
  phase: string;
  done: number;
  total: number;
};

export function imageProgress() {
  return json<ImageProgress>("/api/images/progress");
}

/** Ask a running reading to stop. It writes nothing when it does. */
export function stopPullingImages() {
  return json<{ running: boolean; stopping: boolean }>("/api/images/stop", {
    method: "POST",
  });
}

/** Read every image and every article's use of one. Around 260 requests. */
export function pullImages() {
  return json<ImageLibrary>("/api/images/pull", { method: "POST" });
}

/**
 * What the cached lineage says about one person.
 *
 * Children and co-parents are worked out here rather than fetched: World Anvil
 * returns neither, and both fall out of the parent links once every person's
 * have been read. A couple appears only if a child records them both, which is
 * why it is not the same thing as a spouse.
 */
export type LineageAbout = {
  read: string | null;
  children: { slug: string; title: string }[];
  coParents: { slug: string; title: string; children: string[] }[];
  /** Who this person is married to, from the corpus rather than the site.
   *
   * World Anvil returns no spouse at any granularity, so this is the one
   * part of a family a pull cannot bring back. It lives in frontmatter. */
  spouses: { slug: string; title: string }[];
};

export type LineageSurvey = {
  read: string | null;
  failed: string[];
  counts: {
    people: number;
    withParents: number;
    withChildren: number;
    couples: number;
  };
};

/** Write who somebody is married to. Local only: there is nowhere to send it.
 *
 * Naming it on either article is enough, so this writes the one asked for and
 * the other shows the marriage without holding it. */
export function setSpouses(slug: string, slugs: string[]) {
  return json<{ spouses: { slug: string; title: string }[] }>(
    `/api/entities/${encodeURIComponent(slug)}/spouses`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slugs }),
    },
  );
}

export function lineageAbout(slug: string) {
  return json<LineageAbout>(`/api/lineage?slug=${encodeURIComponent(slug)}`);
}

/** Read every person's parents from World Anvil. 88 requests, throttled. */
export function pullLineage() {
  return json<LineageSurvey>("/api/lineage/pull", { method: "POST" });
}

/** What setting the parents did. `relatives` is the article's parents after. */
export type ParentsResult = {
  slug: string;
  moved: boolean;
  verified: boolean;
  relatives: Relative[];
  failed?: string[];
};

/**
 * Set or clear an article's parents on World Anvil.
 *
 * Live only: parents are not in the canon file, so this writes to the site and
 * there is nothing to save locally. A slug of null clears that slot.
 */
export function setParents(slug: string, parents: Record<string, string | null>) {
  return json<ParentsResult>(`/api/entities/${slug}/parents`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ parents }),
  });
}

export function pushIcon(slug: string) {
  return json<IconStatus>(`/api/entities/${slug}/icon`, { method: "POST" });
}

export type IconChoice = {
  cls: string;
  name: string;
  set: string;
  /** Font Awesome gives many icons several names; this is the glyph behind
      them, so the picker can say when two entries are one picture. */
  glyph?: string;
};

let iconList: Promise<IconChoice[]> | null = null;

/** The vendored icon sets, fetched once and kept for the session. */
export function listIcons() {
  if (!iconList) {
    iconList = fetch("/icons/icons.json").then((r) => r.json() as Promise<IconChoice[]>);
  }
  return iconList;
}

export type CategoryStatus = {
  slug: string;
  tracked: boolean;
  reason?: string;
  local: string;
  live?: string;
  differs?: boolean;
  problem?: string | null;
  moved?: boolean;
  verified?: boolean;
};

/** What making an article public or private did, read back from the site.
 *  `state` is what World Anvil holds afterwards, whatever was asked. */
export type StateChange = Detail & {
  state: string;
  was: string;
  /** Draft after the change, and before it. Making an article public turns
   *  Draft off, which is what lets a reader see it. */
  draft: boolean;
  wasDraft: boolean;
  changed: boolean;
  verified: boolean;
  commit: Commit | null;
  /** The front page's list, rewritten when the article's state changed. */
  homepage?: HomepageResult | null;
};

export function setArticleState(slug: string, state: "public" | "private") {
  return json<StateChange>(`/api/entities/${slug}/state`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ state }),
  });
}

export function pushCategory(slug: string) {
  return json<CategoryStatus>(`/api/entities/${slug}/category`, { method: "POST" });
}

type TaskEntity = {
  slug: string;
  title: string;
  template: string;
  folder: string;
  words: number;
};

export type WritingTasks = {
  counts: {
    entities: number;
    empty: number;
    thin: number;
    uncompiled: number;
    decisions: number;
    missing: number;
  };
  uncompiled: TaskEntity[];
  empty: TaskEntity[];
  thin: (TaskEntity & { empty: number })[];
  decisions: (TaskEntity & {
    rows: { label: string; value: string; why: string }[];
  })[];
  missing: { title: string; wanted_by: string[] }[];
  untracked: TaskEntity[];
  notes: TodoNote[];
  notesPath: string;
};

/** One `##` entry of the working notes file. */
export type TodoNote = { heading: string; gist: string };

export function listWritingTasks() {
  return json<WritingTasks>("/api/todo");
}

/** One item on the world's TODO list on World Anvil. */
export type WorldTodo = {
  id: string;
  title: string;
  description: string;
  status: number | null;
  statusName: string;
  priority: number | null;
  priorityName: string;
  /** The article it is about; slug is null when the corpus has no file for it. */
  article: { id: string; title: string; slug: string | null } | null;
};

/** A value of the site's status or priority menu. */
export type TodoChoice = { value: number; label: string };

/** The world's TODO list, with the menus and the articles an item can name. */
export type WorldTodos = {
  todos: WorldTodo[];
  statuses: TodoChoice[];
  priorities: TodoChoice[];
  articles: { id: string; title: string }[];
};

/** The world's TODO list, read from World Anvil. */
export function listWorldTodos() {
  return json<WorldTodos>("/api/todos", { cache: "no-store" });
}

/** What can be sent for an item. `article` is an id, or "" for none. */
export type TodoChange = {
  title?: string;
  description?: string;
  priority?: number;
  status?: number;
  article?: string;
};

/** Add an item to the world's TODO list. -> the item as read back. */
export function createTodo(item: TodoChange) {
  return json<{ todo: WorldTodo }>("/api/todos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(item),
  });
}

/** Change an item on the world's TODO list. -> the item as read back. */
export function updateTodo(id: string, changes: TodoChange) {
  return json<{ todo: WorldTodo }>(`/api/todos/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
}

/** A post on one of the world's boards. Text fields are markdown. */
export type BoardPost = {
  id: string;
  /** Empty for a reply, which World Anvil titles "untitled". */
  title: string;
  contents: string;
  ooc: string;
  dice: { result: string; description: string } | null;
  instructions: string;
  /** Who posted it: the user's name, or the character's. */
  by: string;
  /** "user", or "person" for a character. */
  byType: string;
  image: string;
  /** The site's London time, "2026-11-16 18:28:16", which sorts as text. */
  when: string;
  board: string;
  parent: string;
  /** False for a character's post, whose thread World Anvil will not say. */
  placed: boolean;
  pinned: boolean;
  locked: boolean;
};

export type BoardThread = BoardPost & { replies: BoardPost[] };

export type Board = {
  id: string;
  title: string;
  description: string;
  type: string;
  parent: string;
  state: string;
  /** The board's own settings on the site: which parts of a post it shows. */
  show?: { ooc: boolean; dice: boolean; instructions: boolean };
  threads: BoardThread[];
};

/** The world's boards, read from World Anvil, and who a post can be made as. */
export type WorldBoards = {
  boards: Board[];
  unplaced: BoardPost[];
  /** Posts with no text, poster or place, left out of the lists. */
  empty?: string[];
  unread: { id: string; title: string; reason: string }[];
  people: { id: string; title: string }[];
};

export function listBoards() {
  return json<WorldBoards>("/api/boards", { cache: "no-store" });
}

/** A new thread names `board` and `title`; a reply names `parent`. */
export type NewBoardPost = {
  contents: string;
  ooc?: string;
  asPerson?: string;
  board?: string;
  title?: string;
  parent?: string;
};

/** Send a post. -> the post as read back, and a note on anything unconfirmed. */
export function sendBoardPost(post: NewBoardPost) {
  return json<{ post: BoardPost; note: string }>("/api/boards/posts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(post),
  });
}

/** Add an entry to the working notes. -> the notes as now listed. */
export function addTodoNote(heading: string, text: string) {
  return json<{ notes: TodoNote[] }>("/api/todo/notes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ heading, text }),
  });
}

/** Take a finished entry out of the working notes. The history keeps it. */
export function removeTodoNote(heading: string) {
  return json<{ notes: TodoNote[] }>(
    `/api/todo/notes?heading=${encodeURIComponent(heading)}`, { method: "DELETE" });
}

/** Articles whose file heading and World Anvil title differ. */
export type TitleDrift = {
  differ: { slug: string; wa_id: string; file: string; site: string }[];
  /** Seconds since the site's titles were last read, or null if never. */
  age: number | null;
  refreshed: boolean | null;
};

export function listTitleDrift(refresh = false) {
  return json<TitleDrift>(`/api/titles${refresh ? "?refresh=true" : ""}`);
}

/** Settle a title that differs: the file's goes to the site on the next push,
 *  or the site's comes into the file. Nothing is written to World Anvil here. */
export function settleTitle(slug: string, side: "file" | "site") {
  return json<{ slug: string; side: string; file: string; site: string; changed: boolean }>(
    `/api/entities/${slug}/title`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ side }),
    },
  );
}

/** Which chronology: Common Era, or the AD one for Legacy of Meridia. Both
 *  behave the same; only their entries and how a date is written differ. */
export type Book = "ce" | "ad";

export type ChronologyEntry = {
  key: string;
  year: number;
  /** The Common Era month and days; null on an AD entry, which carries a year
   *  and nothing finer. */
  month: string | null;
  day_start: number | null;
  day_end: number | null;
  day_of_year: number | null;
  heading: string;
  body: string;
  words: number;
  title: string;
  titled: boolean;
  significance: number;
  wa_id: string | null;
  /** The Type and the articles it links to, as far as they are set here. A
   *  field absent is one never set here, and an update leaves it alone. */
  related: EntryRelated;
};

/** One article an entry links to. The title is kept only to show it. */
export type Linked = { id: string; title: string };

export type EntryRelated = {
  type?: Linked | null;
  article?: Linked | null;
  location?: Linked | null;
  species?: Linked | null;
  characters?: Linked[];
  organizations?: Linked[];
};

export type ChronologyLinks = {
  /** The Types known so far, by title. */
  types: Linked[];
  /** Which templates each link field offers; null is any article. */
  offered: Record<"article" | "location" | "species" | "characters" | "organizations",
    string[] | null>;
};

export function chronologyLinks() {
  return json<ChronologyLinks>("/api/chronology/links");
}

/** How a chronology writes a date: its era, and its months and their length
 *  where it has them. The AD entries carry a year alone. */
export type ChronologyCalendar = {
  era: string;
  /** Whether the era is written before the year ("CE 180") or after ("4279 AD"). */
  eraFirst: boolean;
  months: string[] | null;
  days: number | null;
};

export type ChronologySurvey = {
  counts: {
    entries: number;
    live: number;
    unpushed: number;
    /** Entries the file holds with no date, which a timeline cannot take. */
    undated: number;
    years: string;
  };
  source: string;
  calendar: ChronologyCalendar;
  /** The World Anvil timeline the entries go to, by title. */
  timeline: string;
  /** Its id, once known. */
  timelineId: string | null;
  entries: ChronologyEntry[];
};

export function listChronology(book: Book) {
  return json<ChronologySurvey>(`/api/chronology/${book}`);
}

/** What can be changed about an entry.
 *
 * `body` and the date parts live in the markdown and rewrite it; the title,
 * significance and links are the timeline's own. Changing the date moves the
 * entry, so the answer carries the key it ends up with, which may not be the
 * one asked about.
 */
export type ChronologyPatch = {
  title?: string;
  significance?: number;
  body?: string;
  year?: number;
  month?: string;
  day_start?: number;
  day_end?: number | null;
  related?: EntryRelated;
};

export function addChronology(book: Book, entry: {
  year: number;
  month?: string | null;
  day_start?: number | null;
  /** An entry can span days: "8-10 Tertio, CE 277". */
  day_end?: number | null;
  body: string;
  title?: string;
  significance?: number;
}) {
  return json<ChronologyEntry>(`/api/chronology/${book}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(entry),
  });
}

export function editChronology(book: Book, key: string, patch: ChronologyPatch) {
  return json<ChronologyEntry>(`/api/chronology/${book}/${encodeURIComponent(key)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export function updateChronology(book: Book, key: string) {
  return json<ChronologyEntry & { verified: boolean; failed: string[] }>(
    `/api/chronology/${book}/${encodeURIComponent(key)}/publish`,
    { method: "PATCH" },
  );
}

export function publishChronology(book: Book, key: string) {
  return json<ChronologyEntry>(`/api/chronology/${book}/${encodeURIComponent(key)}/publish`,
    { method: "POST" });
}

/** What pushing every entry did. */
export type PushedAll = {
  created: string[];
  failed: { key: string; heading: string; reason: string }[];
  /** Entries left out because nobody has titled them yet. */
  untitled: string[];
};

export function publishAllChronology(book: Book) {
  return json<PushedAll>(`/api/chronology/${book}/publish-all`, { method: "POST" });
}

/** What a push-all run says once it is done. */
export function pushedAllSummary(done: PushedAll): string {
  const parts = [`${done.created.length} created`];
  if (done.failed.length) {
    parts.push(`${done.failed.length} failed (${done.failed[0].heading}: ` +
      `${done.failed[0].reason})`);
  }
  if (done.untitled.length) parts.push(`${done.untitled.length} left out with no title`);
  return parts.join(" · ");
}

export type BulkEntry = {
  slug: string;
  title: string;
  template: string;
  url?: string;
  pending: number;
  fields: string[];
  links: string[];
  panel: boolean;
  /** The article's own properties — its icon, where it is filed. */
  properties: string[];
  /** Properties the file names that World Anvil cannot take, with the reason. */
  refused: string[];
  /** Categories its file names that World Anvil lacks, which could be made. */
  newCategories?: string[];
  conflict: { cached: string; live: string } | null;
  blocked: string[];
  /** The file holds work git has not recorded. A push commits it, and sends
   *  nothing when World Anvil already holds it. */
  uncommitted: boolean;
  /** It had changed on World Anvil only where a push never writes — a save in
   *  its editor, a picture — and this check took it as read rather than
   *  calling it a conflict again. */
  settled: boolean;
};

/** A timeline entry a push would send: a new one to create, or a live one
 *  whose update differs from what it was last sent. */
export type PendingHistory = {
  book: "ce" | "ad";
  key: string;
  heading: string;
  title: string;
  kind: "new" | "update";
  fields: string[];
};

export type PendingHistories = {
  entries: PendingHistory[];
  /** New entries left out because they have no title yet. */
  untitled: number;
  unreadable: { book: string; key: string; heading: string; reason: string }[];
  error?: string;
};

/** What sending timeline entries did. */
export type HistoriesSent = {
  sent: { book: string; key: string; heading: string }[];
  failed: { book: string; key: string; heading: string; reason: string }[];
};

export type BulkPlan = {
  scope: "named" | "changed" | "everything";
  /** The timeline entries to send, on both timelines; null when the check was
   *  narrowed to named articles or stopped part way. */
  histories?: PendingHistories | null;
  considered: number;
  /** How many of those were read from the site; the rest answered from a copy
   *  the world listing showed was still current. */
  fetched?: number;
  tracked: number;
  changedLocally: number;
  entries: BulkEntry[];
  unreadable: { slug: string; title: string; reason: string }[];
  /** Entities with no article yet. A push has nothing to send for one. */
  uncreated: Uncreated[];
  /** What reading the categories again changed, when checking everything;
   *  null for a check that did not read them. */
  categories?: {
    renamed: { from: string; to: string }[];
    refiled: number;
    commit: Commit | null;
    error: string;
  } | null;
  /** Files whose public/private or Draft setting was taken from the site,
   *  when checking everything; null for a check that did not read them. */
  states?: {
    updated: { slug: string; title: string; was: string; state: string;
               draft: boolean }[];
    commit: Commit | null;
    error: string;
  } | null;
};

export type BulkResult = {
  pushed: {
    slug: string;
    pushed: string[];
    failed: string[];
    verified: boolean;
    commit?: Commit | null;
  }[];
  failed: { slug: string; reason: string }[];
  skipped: { slug: string; reason: string; commit?: Commit | null }[];
  verified: boolean;
  /** The front page's list, rewritten once at the end when anything went. */
  homepage?: HomepageResult | null;
};

/** Entities that exist here and not yet on World Anvil. */
export type Uncreated = {
  slug: string;
  title: string;
  template: string;
  /** Categories its file names that World Anvil lacks. Creating makes them. */
  newCategories?: string[];
};

/** What a confirmation says about the categories creating would make. */
export function categoriesToMake(paths: string[]): string {
  const unique = [...new Set(paths)].sort();
  if (unique.length === 0) return "";
  const which = unique.length === 1 ? "This category does" : "These categories do";
  return (
    `\n\n${which} not exist on World Anvil yet and will be made first, ` +
    "as private:\n" +
    unique.map((p) => `  ${p}`).join("\n")
  );
}

/** What a pull would bring back across several entities, by field.
 *
 * The check runs the other way round — it works out what each file would
 * send — so a remote that has moved reads as a conflict and nothing more.
 * This is the only direction that says what moved. */
export type BulkPullEntry = {
  slug: string;
  title: string;
  url?: string;
  updateDate?: string;
  /** Prose fields, landing as `## Label` sections. */
  sections: string[];
  /** Short values, landing as Vital Statistics rows. */
  rows: string[];
  /** The article's own properties — its icon, where it is filed. Short
   *  enough to carry both sides, and a bare "icon" says nothing. */
  metadata: { label: string; from: string; to: string }[];
  /** Held empty on the site while the file has text. Never written: a blank
   *  there is as likely to mean the field was never pushed. */
  blank: string[];
  composed: string[];
  uncommitted: string[];
};

export type BulkPullPlan = {
  considered: number;
  asked: number;
  entries: BulkPullEntry[];
  unreadable: { slug: string; title: string; reason: string }[];
  /** How many have anything to bring back. */
  coming: number;
};

export type BulkPullResult = {
  pulled: {
    slug: string;
    pulled: string[];
    failed: string[];
    kept?: string | null;
    commit?: Commit | null;
  }[];
  failed: { slug: string; reason: string }[];
  quiet: { slug: string; reason: string }[];
  verified: boolean;
};

export type CreatedAll = {
  created: Created[];
  failed: { slug: string; reason: string }[];
  /** The front page's list, rewritten once at the end when anything was made. */
  homepage?: HomepageResult | null;
};

/** Which loop a job runs: a check, reading back what moved on the site,
 *  pulling it in, pushing, creating. */
export type JobKind = "check" | "look" | "pull" | "push" | "create" | "parents" | "covers"
  | "sync" | "settle" | "histories";

/** Which version of a difference to keep. */
export type SyncSide = "file" | "site";

/** A side, or neither: the difference left as it is. */
export type SyncChoice = SyncSide | "leave";

/** One difference between a file and its article on World Anvil. */
export type SyncItem = {
  /** Unique within the article: "title", "state", "panel", "field:<key>",
   *  "link:<key>", "meta:<frontmatter key>". */
  id: string;
  kind: "title" | "state" | "section" | "row" | "link" | "meta" | "panel";
  label: string;
  key?: string;
  /** null: the file has no heading or row for it at all. */
  file: string | null;
  site: string;
  /** Empty when that side can be taken, otherwise why it cannot. */
  sides: Record<SyncSide, string>;
  /** The side taken by design, shown picked: the composed panel's file side. */
  only: SyncSide | null;
  /** Whether it can be left as it is: the file has no heading or row, so a
   *  push leaves the field alone. */
  leavable: boolean;
};

export type SyncArticle = {
  slug: string;
  title: string;
  template: string;
  wa_id: string;
  url: string | null;
  /** The site's date the scan saw, which settling checks it still holds. */
  updateDate: string | null;
  uncommitted: boolean;
  items: SyncItem[];
  notes: string[];
  conflict: { cached: string | null; live: string | null } | null;
  /** Links not listed because the other end of their pair holds them, or
   *  will be offered there. */
  elsewhere?: string[];
};

/** What a full comparison with World Anvil found. */
export type SyncReport = {
  takenAt: string;
  tracked: number;
  considered: number;
  agreeing: number;
  /** Links left to the other end of their pair, across the corpus. */
  paired?: number;
  articles: SyncArticle[];
  unreadable: { slug: string; title: string; reason: string }[];
  /** Files whose article the world no longer lists. */
  gone: { slug: string; title: string }[];
  /** Articles on the site with no file. */
  untracked: { id: string; title: string }[];
  /** Files with no article on the site yet. */
  uncreated: { slug: string; title: string }[];
  categories: { renamed: unknown[]; refiled: number; error: string };
};

export type SyncDecision = {
  slug: string;
  updateDate: string | null;
  choices: Record<string, SyncChoice>;
};

export type SettleResult = {
  settled: {
    slug: string;
    title: string;
    fromFile: string[];
    fromSite: string[];
    left: string[];
    failed: string[];
    remaining: string[];
    kept: string[];
    commit: { sha?: string } | null;
  }[];
  failed: { slug: string; reason: string }[];
  homepage?: HomepageResult | null;
};

/** One queued parent link: a child, which parent slot, and who goes in it. */
export type PendingParent = {
  slug: string;
  title: string;
  key: string;
  parent: string;
  parentTitle: string;
  /** ready: both articles are on World Anvil. waiting: one is not yet.
   *  missing: a slug the corpus no longer has. */
  state: "ready" | "waiting" | "missing";
};

export type PendingParents = {
  rows: PendingParent[];
  ready: number;
  waiting: number;
  missing: number;
};

/** What setting the queued parent links did. */
export type QueuedParentsResult = {
  set: PendingParent[];
  already: PendingParent[];
  conflicts: (PendingParent & { reason: string })[];
  failed: (PendingParent & { reason: string })[];
};

/** The parent links a lineage queued before its articles reached the site. */
export function pendingParents() {
  return json<PendingParents>("/api/lineage/pending", { cache: "no-store" });
}

/**
 * A check, push or pull across many articles, running on the backend.
 *
 * It used to run in the page, which meant leaving the page ended it. Now the
 * page starts it and watches it, and can come back to it. `result` is what it
 * has found so far while it runs, and the whole answer once it has finished.
 */
export type PublishJob = {
  id: string;
  kind: JobKind | "";
  running: boolean;
  stopping: boolean;
  stopped: boolean;
  done: number;
  total: number;
  /** The article in hand. */
  now: string;
  result: BulkPlan | BulkPullPlan | BulkResult | BulkPullResult | CreatedAll | QueuedParentsResult | CoversResult
    | HistoriesSent
    | SyncReport | SettleResult | null;
  error: string;
  startedAt: string;
  finishedAt: string;
};

export type CoverRow = {
  slug: string;
  title: string;
  template: string;
  want: number | null;
  source: "" | "template" | "article";
  own: number | null;
  state: "set" | "ready" | "own" | "unmapped";
};

export type CoversStatus = {
  config: { byTemplate: Record<string, number>; bySlug: Record<string, number> };
  counts: Record<string, number>;
  templates: { template: string; articles: number; id: number | null }[];
  library: Record<string, string>;
  rows: CoverRow[];
};

export type CoversResult = {
  set: CoverRow[];
  already: CoverRow[];
  kept: CoverRow[];
  failed: (CoverRow & { reason: string })[];
};

/** The cover chosen for each template, and how every article stands. Local only. */
export function coversStatus() {
  return json<CoversStatus>("/api/covers", { cache: "no-store" });
}

/** Write which picture is each template's cover. Sends nothing to the site. */
export function saveCovers(byTemplate: Record<string, number | null>) {
  return json<CoversStatus>("/api/covers", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ byTemplate }),
  });
}

export function startJob(kind: JobKind,
                         options: { slugs?: string[]; onlyChanged?: boolean;
                                    fresh?: boolean; decisions?: SyncDecision[];
                                    entries?: { book: string; key: string }[] } = {}) {
  return json<PublishJob>("/api/publish/job", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, ...options }),
  });
}

export function publishJob() {
  return json<PublishJob>("/api/publish/job", { cache: "no-store" });
}

/** Stop before the next article. The one in hand is finished first. */
export function stopJob() {
  return json<PublishJob>("/api/publish/job/stop", { method: "POST" });
}

export type SidebarLabel = {
  label: string;
  key: string;
  kind: "text" | "choice" | "link" | "multi" | "other";
  multi: boolean;
  options: string[];
  closed: boolean;
  /** No field of its own, but still published: composed into the sidebar panel. */
  composed: boolean;
  /** Whether to suggest it. A label is listed for recognition either way. */
  offered: boolean;
  /** Set when World Anvil fills this field from the other article's side and
   *  refuses it here: says where it is set instead. */
  inverse?: string;
  /** Where the value sits on the published article, reading down. */
  order: number;
  /** The prompt World Anvil's editor prints for the field; empty where it has none. */
  hint?: string;
};

export function sidebarChoices(template: string) {
  return json<{ template: string; labels: SidebarLabel[] }>(
    `/api/templates/${encodeURIComponent(template)}/sidebar`,
  );
}
