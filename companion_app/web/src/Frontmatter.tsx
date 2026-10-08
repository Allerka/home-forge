import { useEffect, useState } from "react";
import type { Category, Detail, LiveView } from "./api";
import {
  listCategories, listFolders, pushCategory, readable, saveFrontmatter,
  setArticleState,
} from "./api";
import IconPicker from "./IconPicker";
import { homepageWords } from "./homepageWords";

type Options = {
  categories: Category[];
  eras: string[];
  statuses: string[];
};

/**
 * The frontmatter keys a person owns. entity follows the folder name and rename
 * moves it; wa_id, wa_template and wa_state are set by adoption, creation and
 * World Anvil, so they are shown but not editable.
 */
export default function Frontmatter({
  detail,
  live,
  onLive,
  onRefiled,
  onSaved,
  onDirty,
  registerSave,
  categoryChange = null,
  onManageCategories,
}: {
  detail: Detail;
  /** What World Anvil holds about this article, read once when it opened. */
  live: LiveView | null;
  /** Called when a push here has made that reading out of date. */
  onLive: () => void;
  /** Called when a category change may have refiled articles beyond this one. */
  onRefiled: () => void;
  onSaved: (next: Detail) => void;
  onDirty?: (dirty: boolean) => void;
  /** Hands the page this panel's save while it holds unsaved values, so the
   *  page's own Save saves them too; null when there is nothing to save. */
  registerSave?: (save: (() => Promise<void>) | null) => void;
  /** The last change made on the categories page, numbered so a repeat is
   *  still news. `from` is empty for a category made or a read of them all. */
  categoryChange?: { seq: number; from: string; to: string } | null;
  /** Open the categories page, where they are made, renamed and moved. */
  onManageCategories?: () => void;
}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [draft, setDraft] = useState<Record<string, string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [askedForNations, setAskedForNations] = useState(false);
  const [moving, setMoving] = useState(false);
  const filing = live?.category ?? null;

  useEffect(() => {
    listCategories().then(setOptions).catch((e) => setError(readable(e)));
  }, []);

  // A change on the categories page: the list is read again, and a rename or
  // a move carries an unsaved choice with it. The rename rewrites the files
  // that name the old path, and an unsaved choice is in no file; left alone,
  // saving it wrote a path that no longer existed. A choice naming a path
  // gone for any other reason is refused at Save.
  const seq = categoryChange?.seq;
  useEffect(() => {
    if (seq === undefined || !categoryChange) return;
    listCategories().then(setOptions).catch((e) => setError(readable(e)));
    const { from, to } = categoryChange;
    if (from) {
      setDraft((was) => {
        const picked = was?.wa_category;
        return picked !== undefined && (picked === from || picked.startsWith(from + " / "))
          ? { ...was, wa_category: to + picked.slice(from.length) }
          : was;
      });
    }
    onLive();
    // Only a new change is acted on; the rest are read through it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seq]);

  async function move() {
    setMoving(true);
    setError(null);
    try {
      await pushCategory(detail.entity.slug);
      onLive();
    } catch (e) {
      setError(readable(e));
    } finally {
      setMoving(false);
    }
  }

  const current = { ...detail.frontmatter, ...(draft ?? {}) };
  const showNations = askedForNations || Boolean(current.nations);
  const dirty = draft !== null && Object.keys(draft).length > 0;

  // Unsaved values live here rather than in the page above, which is what has
  // to know before it lets the article be left.
  useEffect(() => {
    onDirty?.(dirty);
  }, [dirty, onDirty]);

  function edit(key: string, value: string) {
    setDraft({ ...(draft ?? {}), [key]: value });
  }

  async function save() {
    if (!draft) return;
    // A path the site does not have is refused here rather than saved. The
    // list can be out of date by the time Save is pressed: a category picked
    // and then renamed before saving put its old name in the file, and every
    // check after that said World Anvil had no such category.
    const filed = draft.wa_category;
    if (filed && options &&
        filed !== detail.frontmatter.wa_category &&
        !options.categories.some((c) => c.path === filed)) {
      setError(
        `World Anvil has no category at ${filed}. Pick one from the list, ` +
        "or make it first with new category.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const saved = await saveFrontmatter(detail.entity.slug, draft);
      onSaved(saved);
      setDraft(null);
      if (saved.retemplated) {
        const r = saved.retemplated;
        setRetemplated(
          `Now a ${r.to}, with its fields` +
          (r.moved ? `, and moved from ${r.moved.from} to ${r.moved.to}.` : "."));
        // The folder may have moved, which the article list shows.
        onRefiled();
      }
      // What the icon and the category panels compare against is the file, so
      // saving the file is one of the things that makes the reading stale.
      onLive();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  // The template names, which `type` is chosen from while the article is not
  // on World Anvil: choosing one makes it that template on Save. A separate
  // picker for this sat in small grey text below, and was missed.
  const [templates, setTemplates] = useState<string[]>([]);
  const [retemplated, setRetemplated] = useState<string | null>(null);
  useEffect(() => {
    if (detail.entity.wa_id) return;
    listFolders().then((f) => setTemplates(f.templates)).catch(() => {});
  }, [detail.entity.wa_id]);

  // The page's Save counted this panel's unsaved values and saved only the
  // text fields, so a frontmatter change sat unsaved behind "Save 1". The
  // page is handed this panel's save instead, the current one each render.
  useEffect(() => {
    registerSave?.(dirty ? save : null);
  });
  useEffect(() => () => registerSave?.(null), [registerSave]);

  // Public or private on World Anvil. The live reading says what the site
  // holds; the file's wa_state stands in until it arrives.
  const shownState = (live?.state || detail.frontmatter.wa_state || "").toLowerCase();
  const [switching, setSwitching] = useState(false);
  const [stateSaid, setStateSaid] = useState<{ text: string; bad: boolean } | null>(null);

  // Public is not visible while it is still a Draft, and every article made
  // here starts as one. Nineteen switched to public were all still Drafts.
  const shownDraft = Boolean(live?.draft);

  async function toggleState(target?: "public" | "private") {
    const next = target ?? (shownState === "public" ? "private" : "public");
    if (!window.confirm(
      (next === "public" && shownState === "public"
        ? `Take ${detail.entity.title} out of Draft on World Anvil?`
        : `Make ${detail.entity.title} ${next} on World Anvil?`) +
      (next === "public"
        ? " Draft is turned off with it, since a Draft is kept from readers." +
          " While the world itself is private, readers still cannot see it."
        : " It leaves the live world for anyone but you."),
    )) {
      return;
    }
    setSwitching(true);
    setStateSaid(null);
    setError(null);
    try {
      const done = await setArticleState(detail.entity.slug, next);
      onSaved(done);
      onLive();
      // World Anvil answers a write it ignored with the same success as one it
      // kept, so this says what it holds now, read back.
      // Made public it can join the front page's list; made private it leaves.
      const front = done.homepage && !done.homepage.off
        ? ` ${homepageWords(done.homepage)}` : "";
      setStateSaid(done.verified
        ? { text: `Now ${done.state}${done.state === "public" ? " and out of Draft" : ""}` +
            " on World Anvil" +
            (done.commit?.committed ? ` (${done.commit.sha}).` : ".") + front, bad: false }
        : { text: `World Anvil kept it ${done.state || "unchanged"}` +
            (done.draft ? " and a Draft" : "") +
            `; the change to ${next} did not take.`, bad: true });
    } catch (e) {
      setError(readable(e));
    } finally {
      setSwitching(false);
    }
  }

  const readOnly = [
    ["entity", detail.frontmatter.entity ?? detail.entity.slug],
    ["wa_id", detail.frontmatter.wa_id ?? "not on World Anvil"],
  ] as const;

  return (
    <section className="border-b border-slate-200 bg-slate-50 px-6 py-3">
      <div className="mb-2 flex items-center gap-3">
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          Frontmatter
        </h3>
        {dirty && (
          <>
            <button
              onClick={save}
              disabled={busy}
              className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy ? "Saving…" : "Save frontmatter"}
            </button>
            <button
              onClick={() => setDraft(null)}
              className="text-xs text-slate-500 underline"
            >
              discard
            </button>
          </>
        )}
      </div>

      {error && <p className="mb-2 text-xs text-red-700">{error}</p>}

      {/* Two columns when the picture beside it leaves no room for four. */}
      <div className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs xl:grid-cols-4">
        <label>
          <span className="mb-0.5 block text-slate-500">era</span>
          <select
            value={current.era ?? "post-fall"}
            onChange={(e) => edit("era", e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-1.5 py-1"
          >
            {(options?.eras ?? ["post-fall"]).map((e) => (
              <option key={e}>{e}</option>
            ))}
          </select>
        </label>

        <label>
          <span className="mb-0.5 block text-slate-500">status</span>
          <select
            value={current.status ?? "canon"}
            onChange={(e) => edit("status", e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-1.5 py-1"
          >
            {(options?.statuses ?? ["canon"]).map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>

        {/* A div rather than a label: a label takes its first labelable
            descendant, and when the move button appears it comes before the
            select and takes the name with it. */}
        <div className="col-span-2">
          <span className="mb-0.5 flex items-baseline gap-1 text-slate-500">
            <label htmlFor="wa_category">wa_category</label>
            {!detail.entity.wa_id ? (
              <span className="text-slate-400">· local only, not on World Anvil</span>
            ) : draft?.wa_category !== undefined ? (
              <span className="text-slate-400">· save before moving it</span>
            ) : filing?.problem ? (
              <span className="text-red-700">· {filing.problem}</span>
            ) : filing?.differs ? (
              <>
                <span className="text-amber-700">
                  · World Anvil has it in {filing.live || "no category"}
                </span>
                <button
                  onClick={move}
                  disabled={moving}
                  className="rounded bg-slate-800 px-1.5 py-px text-[11px] font-medium text-white disabled:opacity-50"
                >
                  {moving ? "Moving…" : "Move it"}
                </button>
              </>
            ) : filing ? (
              <span className="text-slate-400">· filed here on World Anvil</span>
            ) : null}
          </span>
          <select
            id="wa_category"
            value={current.wa_category ?? ""}
            onChange={(e) => edit("wa_category", e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-1.5 py-1"
          >
            <option value="">(none)</option>
            {(options?.categories ?? []).map((c) => (
              <option key={c.id} value={c.path}>
                {c.path}
              </option>
            ))}
            {current.wa_category &&
              !(options?.categories ?? []).some((c) => c.path === current.wa_category) && (
                <option value={current.wa_category}>
                  {current.wa_category} (not a category path on World Anvil)
                </option>
              )}
          </select>
          {onManageCategories && (
            <button
              onClick={onManageCategories}
              className="mt-1 text-[11px] text-slate-500 underline"
            >
              make, rename or move categories
            </button>
          )}
        </div>

        <div className="col-span-2 text-xs xl:col-span-1">
          <IconPicker
            slug={detail.entity.slug}
            value={current.wa_icon ?? ""}
            live={live?.icon ?? null}
            onPushed={onLive}
            onChange={(next) => edit("wa_icon", next)}
          />
        </div>

        <label className="col-span-2 xl:col-span-1">
          <span className="mb-0.5 block text-slate-500">
            type{" "}
            <span className="text-slate-400">
              {detail.entity.wa_id
                ? "· fixed; the template is set on World Anvil"
                : "· the template; changing it changes the fields, on Save"}
            </span>
          </span>
          {detail.entity.wa_id ? (
            // Fixed once on World Anvil: the template is the site's, and an
            // edit here changed nothing.
            <p className="px-1.5 py-1 font-mono text-slate-700">
              {current.type ?? detail.entity.template}
            </p>
          ) : (
            // Every template, with the one it has chosen. A list that
            // filtered as it was typed in hid the rest until something was.
            <select
              value={(draft?.type ?? detail.entity.template).toLowerCase()}
              onChange={(e) => edit("type", e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-1.5 py-1"
            >
              {(templates.length ? templates : [detail.entity.template.toLowerCase()])
                .map((t) => (
                  <option key={t} value={t.toLowerCase()}>{t}</option>
                ))}
            </select>
          )}
        </label>

        <div className="col-span-2 xl:col-span-1">
          <span className="mb-0.5 block text-slate-500">on World Anvil</span>
          {detail.entity.wa_id ? (
            <div className="flex items-center gap-2 py-1">
              <button
                role="switch"
                aria-checked={shownState === "public"}
                aria-label="public on World Anvil"
                onClick={() => void toggleState()}
                disabled={switching || !shownState}
                className={`relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50 ${
                  shownState === "public" ? "bg-emerald-600" : "bg-slate-300"
                }`}
              >
                <span
                  className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${
                    shownState === "public" ? "left-[1.125rem]" : "left-0.5"
                  }`}
                />
              </button>
              <span className="text-slate-700">
                {switching ? "…" : shownState === "public" ? "Public" : shownState === "private" ? "Private" : "reading…"}
              </span>
            </div>
          ) : (
            // Not there yet: how it goes when it is created, which is saved in
            // the file and can change until then.
            <div className="flex items-center gap-3 py-0.5">
              <select
                aria-label="goes onto World Anvil as"
                value={current.wa_state === "public" ? "public" : "private"}
                onChange={(e) => edit("wa_state", e.target.value)}
                className="rounded border border-slate-300 bg-white px-1.5 py-0.5"
              >
                <option value="private">goes private</option>
                <option value="public">goes public</option>
              </select>
              <label className="flex items-center gap-1 text-slate-700">
                <input
                  type="checkbox"
                  checked={current.wa_draft !== "false"}
                  onChange={(e) => edit("wa_draft", e.target.checked ? "true" : "false")}
                />
                as a Draft
              </label>
            </div>
          )}
          {detail.entity.wa_id && shownState === "public" && shownDraft && !switching && (
            <p className="text-amber-800">
              Still a Draft, so readers cannot see it.{" "}
              <button onClick={() => void toggleState("public")} className="underline">
                take it out of Draft
              </button>
            </p>
          )}
          {stateSaid && (
            <p className={stateSaid.bad ? "text-red-700" : "text-emerald-800"}>{stateSaid.text}</p>
          )}
        </div>

        {/* One entity in the corpus is cross-border. Shown for every article
            it was noise on the rest, so it appears once it has a value or
            once asked for, and stays a click away otherwise. */}
        {showNations ? (
          <label className="col-span-2">
            <span className="mb-0.5 block text-slate-500">
              nations <span className="text-slate-400">· cross-border entities</span>
            </span>
            <input
              autoFocus={!current.nations}
              value={current.nations ?? ""}
              placeholder="[norland, eastmarch]"
              onChange={(e) => edit("nations", e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-1.5 py-1 font-mono"
            />
          </label>
        ) : (
          <div className="col-span-2 flex items-end">
            <button
              onClick={() => setAskedForNations(true)}
              className="text-[11px] text-slate-500 underline"
            >
              add nations
            </button>
            <span className="ml-2 text-[11px] text-slate-400">
              · for an entity that spans more than one
            </span>
          </div>
        )}
      </div>

      <dl className="mt-2 grid grid-cols-2 gap-x-4 text-[11px] text-slate-500 xl:grid-cols-4">
        <div className="truncate">
          <dt className="inline text-slate-400">wa_template: </dt>
          <dd className="inline font-mono">
            {detail.frontmatter.wa_template ?? detail.entity.template}
          </dd>
          {retemplated && <span className="ml-1.5 text-emerald-800">{retemplated}</span>}
        </div>
        {readOnly.map(([key, value]) => (
          <div key={key} className="truncate">
            <dt className="inline text-slate-400">{key}: </dt>
            <dd className="inline font-mono">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
