import { useMemo, useState } from "react";
import type { ChronologyLinks, Entity, EntryRelated, Linked } from "./api";

/**
 * A timeline entry's Type and the articles it links to: one related article,
 * location and species, and any number of characters and organizations. The
 * chronicle places an entry by these as well as by its date.
 *
 * Only what is changed here is saved, and only what is saved is ever sent. A
 * link made in World Anvil's own editor stays there until it is set here.
 */

type One = "article" | "location" | "species";
type Many = "characters" | "organizations";

const ONE: [One, string][] = [
  ["location", "Location"],
  ["species", "Species"],
  ["article", "Related article"],
];
const MANY: [Many, string][] = [
  ["characters", "Characters"],
  ["organizations", "Organizations"],
];

/** One article a field offers, with the template it is grouped under. */
type Offer = Linked & { template: string; label: string };

/** The articles a field offers, each under a label that tells it apart. */
function choices(articles: Entity[], templates: string[] | null): Offer[] {
  const pool = articles.filter(
    (a) => a.wa_id && (templates === null || templates.includes(a.template)));
  const counts = new Map<string, number>();
  pool.forEach((a) => counts.set(`${a.template}/${a.title}`,
    (counts.get(`${a.template}/${a.title}`) ?? 0) + 1));
  return pool
    .map((a) => ({
      id: a.wa_id!, title: a.title, template: a.template,
      // Two of one title within a template need telling apart.
      label: (counts.get(`${a.template}/${a.title}`) ?? 0) > 1 ? `${a.title} (${a.slug})` : a.title,
    }))
    .sort((x, y) => x.label.localeCompare(y.label));
}

/**
 * The whole list as a drop-down. Picking from it hands the article up; with a
 * `current`, it shows that one and offers "(none)", and without one it is an
 * "add…" list that goes back to its placeholder after each pick. Any template
 * at all is grouped by template, since a single list of every article in the
 * world reads as noise.
 */
function Chooser({
  label, options, current, grouped, onPick, disabled,
}: {
  label: string;
  options: Offer[];
  current?: Linked | null;
  grouped: boolean;
  onPick: (picked: Linked | null) => void;
  disabled: boolean;
}) {
  const single = current !== undefined;
  const items = (offers: Offer[]) =>
    offers.map((o) => <option key={o.id} value={o.id}>{o.label}</option>);
  const groups = [...new Set(options.map((o) => o.template))].sort();
  return (
    <select
      aria-label={label}
      value={single ? current?.id ?? "" : ""}
      disabled={disabled}
      onChange={(ev) => {
        const hit = options.find((o) => o.id === ev.target.value);
        onPick(hit ? { id: hit.id, title: hit.title } : null);
      }}
      className="max-w-72 rounded border border-slate-300 bg-white px-1 py-0.5"
    >
      <option value="">{single ? "(none)" : "add…"}</option>
      {/* An article linked on the site that this list no longer offers is
          still shown, so the drop-down never claims it is something else. */}
      {single && current && !options.some((o) => o.id === current.id) && (
        <option value={current.id}>{current.title}</option>
      )}
      {grouped
        ? groups.map((g) => (
          <optgroup key={g} label={g}>
            {items(options.filter((o) => o.template === g))}
          </optgroup>
        ))
        : items(options)}
    </select>
  );
}

function Chip({ item, onRemove }: { item: Linked; onRemove: () => void }) {
  return (
    <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5">
      {item.title}
      <button
        aria-label={`take ${item.title} off`}
        onClick={onRemove}
        className="text-slate-400 hover:text-red-700"
      >
        ×
      </button>
    </span>
  );
}

export default function EntryLinks({
  related, links, articles, saving, onSave,
}: {
  related: EntryRelated;
  links: ChronologyLinks;
  articles: Entity[];
  saving: boolean;
  onSave: (changed: EntryRelated) => void;
}) {
  const [draft, setDraft] = useState<EntryRelated>(related);
  // What has been changed here, which is all that is saved.
  const [touched, setTouched] = useState<Set<keyof EntryRelated>>(new Set());

  const offered = useMemo(() => {
    const out = {} as Record<One | Many, Offer[]>;
    for (const [field] of [...ONE, ...MANY]) {
      out[field] = choices(articles, links.offered[field]);
    }
    return out;
  }, [articles, links]);

  function change<K extends keyof EntryRelated>(field: K, value: EntryRelated[K]) {
    setDraft((d) => ({ ...d, [field]: value }));
    setTouched((t) => new Set(t).add(field));
  }

  function save() {
    const changed: EntryRelated = {};
    for (const field of touched) {
      (changed as Record<string, unknown>)[field] =
        draft[field] ?? (field === "characters" || field === "organizations" ? [] : null);
    }
    onSave(changed);
  }

  // The Type the entry has may not be among the ones known yet.
  const types = draft.type && !links.types.some((t) => t.id === draft.type!.id)
    ? [...links.types, draft.type]
    : links.types;

  return (
    <div className="space-y-1.5 text-[11px]">
      <div className="flex items-center gap-2">
        <span className="w-28 text-slate-500">Type</span>
        <select
          aria-label="Type"
          value={draft.type?.id ?? ""}
          disabled={saving}
          onChange={(ev) =>
            change("type", types.find((t) => t.id === ev.target.value) ?? null)}
          className="rounded border border-slate-300 bg-white px-1 py-0.5"
        >
          <option value="">(none)</option>
          {types.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}
        </select>
        {links.types.length < 5 && (
          <span className="text-slate-400">
            · only the Types seen so far; the rest come from World Anvil's editor
          </span>
        )}
      </div>

      {ONE.map(([field, label]) => (
        <div key={field} className="flex items-center gap-2">
          <span className="w-28 text-slate-500">{label}</span>
          <Chooser
            label={label}
            options={offered[field]}
            current={draft[field] ?? null}
            grouped={links.offered[field] === null}
            disabled={saving}
            onPick={(picked) => change(field, picked)}
          />
        </div>
      ))}

      {MANY.map(([field, label]) => (
        <div key={field} className="flex flex-wrap items-center gap-2">
          <span className="w-28 text-slate-500">{label}</span>
          {(draft[field] ?? []).map((item) => (
            <Chip
              key={item.id}
              item={item}
              onRemove={() =>
                change(field, (draft[field] ?? []).filter((i) => i.id !== item.id))}
            />
          ))}
          <Chooser
            label={label}
            // Already linked ones are not offered again.
            options={offered[field].filter(
              (o) => !(draft[field] ?? []).some((i) => i.id === o.id))}
            grouped={false}
            disabled={saving}
            onPick={(picked) => {
              if (picked) change(field, [...(draft[field] ?? []), picked]);
            }}
          />
        </div>
      ))}

      <div className="flex items-center gap-2 pt-1">
        <button
          onClick={save}
          disabled={saving || touched.size === 0}
          className="rounded bg-slate-800 px-2 py-1 font-medium text-white disabled:opacity-50"
        >
          {saving ? "Saving…" : "Save the links"}
        </button>
        <span className="text-slate-400">
          · kept here; Update site sends them, and reads each one back
        </span>
      </div>
    </div>
  );
}
