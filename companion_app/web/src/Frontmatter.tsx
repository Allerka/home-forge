import { useEffect, useState } from "react";
import type { CategoryStatus, Detail } from "./api";
import { categoryStatus, listCategories, pushCategory, saveFrontmatter } from "./api";
import IconPicker from "./IconPicker";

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
  onSaved,
  onDirty,
}: {
  detail: Detail;
  onSaved: (next: Detail) => void;
  onDirty?: (dirty: boolean) => void;
}) {
  const [options, setOptions] = useState<Options | null>(null);
  const [draft, setDraft] = useState<Record<string, string> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [askedForNations, setAskedForNations] = useState(false);
  const [filing, setFiling] = useState<CategoryStatus | null>(null);
  const [moving, setMoving] = useState(false);

  useEffect(() => {
    listCategories().then(setOptions).catch((e) => setError(String(e)));
  }, []);

  // Where World Anvil actually has the article. Re-read after a save, since
  // saving is what changes the value this compares against.
  const savedCategory = detail.frontmatter.wa_category ?? "";
  useEffect(() => {
    setFiling(null);
    if (!detail.entity.wa_id) return;
    let live = true;
    categoryStatus(detail.entity.slug)
      .then((s) => live && setFiling(s))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [detail.entity.slug, detail.entity.wa_id, savedCategory]);

  async function move() {
    setMoving(true);
    setError(null);
    try {
      setFiling(await pushCategory(detail.entity.slug));
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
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
    setBusy(true);
    setError(null);
    try {
      onSaved(await saveFrontmatter(detail.entity.slug, draft));
      setDraft(null);
    } catch (e) {
      setError(String(e).replace(/^Error:\s*\d+\s+\S+:\s*/, ""));
    } finally {
      setBusy(false);
    }
  }

  const readOnly = [
    ["entity", detail.frontmatter.entity ?? detail.entity.slug],
    ["wa_template", detail.frontmatter.wa_template ?? "—"],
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

        <label className="col-span-2">
          <span className="mb-0.5 flex items-baseline gap-1 text-slate-500">
            wa_category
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
        </label>

        <div className="col-span-2 text-xs xl:col-span-1">
          <IconPicker
            slug={detail.entity.slug}
            value={current.wa_icon ?? ""}
            onChange={(next) => edit("wa_icon", next)}
          />
        </div>

        <label className="col-span-2 xl:col-span-1">
          <span className="mb-0.5 block text-slate-500">type</span>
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
