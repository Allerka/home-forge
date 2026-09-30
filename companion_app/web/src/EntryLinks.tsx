import { useId, useMemo, useState } from "react";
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

/** The articles a field offers, each under a label that tells it apart. */
function choices(articles: Entity[], templates: string[] | null) {
  const pool = articles.filter(
    (a) => a.wa_id && (templates === null || templates.includes(a.template)));
  const counts = new Map<string, number>();
  pool.forEach((a) => counts.set(a.title, (counts.get(a.title) ?? 0) + 1));
  const byLabel = new Map<string, Linked>();
  for (const a of pool) {
    // Any template at all needs the template said; two of one title within a
    // template need more than that.
    let label = templates === null ? `${a.title} (${a.template})` : a.title;
    if ((counts.get(a.title) ?? 0) > 1 && templates !== null) label = `${a.title} (${a.slug})`;
    byLabel.set(label, { id: a.wa_id!, title: a.title });
  }
  return byLabel;
}

function Finder({
  label, options, onPick, disabled,
}: {
  label: string;
  options: Map<string, Linked>;
  onPick: (picked: Linked) => void;
  disabled: boolean;
}) {
  const list = useId();
  const [typed, setTyped] = useState("");
  return (
    <>
      <input
        aria-label={label}
        list={list}
        value={typed}
        disabled={disabled}
        placeholder="type to find…"
        onChange={(ev) => {
          const hit = options.get(ev.target.value);
          if (hit) {
            onPick(hit);
            setTyped("");
          } else {
            setTyped(ev.target.value);
          }
        }}
        className="w-44 rounded border border-slate-300 px-1.5 py-0.5"
      />
      <datalist id={list}>
        {[...options.keys()].sort().map((l) => <option key={l} value={l} />)}
      </datalist>
    </>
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
    const out = {} as Record<One | Many, Map<string, Linked>>;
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
          {draft[field] ? (
            <Chip item={draft[field]!} onRemove={() => change(field, null)} />
          ) : (
            <Finder
              label={label}
              options={offered[field]}
              disabled={saving}
              onPick={(picked) => change(field, picked)}
            />
          )}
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
          <Finder
            label={label}
            options={offered[field]}
            disabled={saving}
            onPick={(picked) => {
              const now = draft[field] ?? [];
              if (!now.some((i) => i.id === picked.id)) change(field, [...now, picked]);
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
