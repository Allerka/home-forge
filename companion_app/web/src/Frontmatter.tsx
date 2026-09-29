import { useEffect, useState } from "react";
import type { Detail, LiveView } from "./api";
import {
  changeTemplate, listCategories, listFolders, pushCategory, readable,
  saveFrontmatter,
} from "./api";
import IconPicker from "./IconPicker";
import Categories from "./Categories";

type Options = {
  categories: { id: string; title: string; path: string; articles: number }[];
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
      onSaved(await saveFrontmatter(detail.entity.slug, draft));
      setDraft(null);
      // What the icon and the category panels compare against is the file, so
      // saving the file is one of the things that makes the reading stale.
      onLive();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  // Changing the template, which is only offered before the article is on
  // World Anvil: after that its template lives there.
  const [templates, setTemplates] = useState<string[] | null>(null);
  const [retemplated, setRetemplated] = useState<string | null>(null);

  async function retemplate(next: string) {
    const was = detail.entity.template;
    if (!next || next === was) {
      setTemplates(null);
      return;
    }
    if (!window.confirm(
      `Make ${detail.entity.title} a ${next} instead of a ${was}?

` +
      "Its fields become the new template's, and it moves to the folder " +
      "where that template's articles are kept.",
    )) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const made = await changeTemplate(detail.entity.slug, next);
      setTemplates(null);
      setDraft(null);
      setRetemplated(
        `Now a ${made.entity.template}` +
        (made.moved ? `, moved from ${made.moved.from} to ${made.moved.to}.` : "."));
      onSaved(made);
      onRefiled();
    } catch (e) {
      setError(readable(e));
    } finally {
      setBusy(false);
    }
  }

  const readOnly = [
    ["entity", detail.frontmatter.entity ?? detail.entity.slug],
    ["wa_id", detail.frontmatter.wa_id ?? "not on World Anvil"],
    ["wa_state", detail.frontmatter.wa_state ?? "—"],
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
          <Categories
            paths={(options?.categories ?? []).map((c) => c.path)}
            onChanged={(change) => {
              listCategories().then(setOptions).catch((e) => setError(readable(e)));
              // No change named means everything was read again from the site:
              // the files have moved already, and an unsaved choice naming a
              // path now gone is refused at Save.
              const { from, to } = change ?? { from: "", to: "" };
              const picked = draft?.wa_category;
              if (change && !from) {
                // Made from this article's own category field, which is
                // nearly always to file this article in it. Offered, not
                // saved: it sits in the draft until Save.
                edit("wa_category", to);
              } else if (change && picked !== undefined &&
                         (picked === from || picked.startsWith(from + " / "))) {
                // A rename rewrites the files that name the old path, and an
                // unsaved choice is in no file. Left alone, saving it wrote a
                // path that no longer existed.
                edit("wa_category", to + picked.slice(from.length));
              }
              onLive();
              onRefiled();
            }}
          />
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
            <span className="text-slate-400">· a label; the template decides the fields</span>
          </span>
          <input
            value={current.type ?? ""}
            onChange={(e) => edit("type", e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-1.5 py-1"
          />
        </label>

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
          {templates ? (
            <select
              autoFocus
              aria-label="wa_template"
              value={detail.entity.template}
              disabled={busy}
              onChange={(e) => void retemplate(e.target.value)}
              onBlur={() => setTemplates(null)}
              className="rounded border border-slate-300 bg-white px-1 py-0 font-mono text-[11px]"
            >
              {templates.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          ) : (
            <dd className="inline font-mono">
              {detail.frontmatter.wa_template ?? detail.entity.template}
              {detail.entity.wa_id ? (
                <span className="ml-1.5 font-sans text-slate-400">
                  · on World Anvil, changed in its article settings there
                </span>
              ) : (
                <button
                  onClick={() =>
                    listFolders()
                      .then((f) => setTemplates(f.templates))
                      .catch((e) => setError(readable(e)))}
                  className="ml-1.5 font-sans text-slate-500 underline"
                >
                  change
                </button>
              )}
            </dd>
          )}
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
