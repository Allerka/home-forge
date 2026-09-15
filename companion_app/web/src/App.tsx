import { useEffect, useMemo, useState } from "react";
import type { Detail, Entity } from "./api";
import { getEntity, listEntities, previewField, saveEntity } from "./api";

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
  onSelect,
}: {
  entities: Entity[];
  selected: string | null;
  onSelect: (slug: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [showStubs, setShowStubs] = useState(false);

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

  const grouped = useMemo(() => {
    const out = new Map<string, Entity[]>();
    for (const e of shown) {
      const list = out.get(e.folder) ?? [];
      list.push(e);
      out.set(e.folder, list);
    }
    return [...out.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [shown]);

  return (
    <aside className="flex h-full w-80 shrink-0 flex-col border-r border-slate-200 bg-slate-50">
      <div className="space-y-2 border-b border-slate-200 p-3">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by name or template"
          className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm outline-none focus:border-slate-500"
        />
        <label className="flex items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={showStubs}
            onChange={(e) => setShowStubs(e.target.checked)}
          />
          Show stubs ({entities.filter((e) => e.status === "stub").length})
        </label>
      </div>
      <div className="flex-1 overflow-y-auto">
        {grouped.map(([folder, list]) => (
          <div key={folder}>
            <div className="sticky top-0 bg-slate-100 px-3 py-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {folder.split("/").slice(-1)[0]} ({list.length})
            </div>
            {list.map((e) => (
              <button
                key={e.slug}
                onClick={() => onSelect(e.slug)}
                className={`flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm hover:bg-slate-200 ${
                  selected === e.slug ? "bg-slate-800 text-white hover:bg-slate-800" : ""
                }`}
              >
                <span className="flex-1 truncate">{e.title}</span>
                {e.dirty && (
                  <span
                    title="differs from the last recorded push"
                    className="h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500"
                  />
                )}
              </button>
            ))}
          </div>
        ))}
        {shown.length === 0 && (
          <p className="p-4 text-sm text-slate-500">Nothing matches that filter.</p>
        )}
      </div>
    </aside>
  );
}

function FieldEditor({
  slug,
  label,
  value,
  onChange,
}: {
  slug: string;
  label: string;
  value: string;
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
      {bbcode === null ? (
        <textarea
          value={value}
          rows={lines}
          onChange={(e) => onChange(e.target.value)}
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

export default function App() {
  const [entities, setEntities] = useState<Entity[]>([]);
  const [slug, setSlug] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [onlyFilled, setOnlyFilled] = useState(true);

  useEffect(() => {
    listEntities()
      .then((r) => setEntities(r.entities))
      .catch((e) => setError(String(e)));
  }, []);

  useEffect(() => {
    if (!slug) return;
    setEdits({});
    setDetail(null);
    getEntity(slug).then(setDetail).catch((e) => setError(String(e)));
  }, [slug]);

  const dirtyFields = Object.keys(edits);

  async function save() {
    if (!slug || dirtyFields.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await saveEntity(slug, edits);
      setDetail(updated);
      setEdits({});
      const refreshed = await listEntities();
      setEntities(refreshed.entities);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  const fields = detail
    ? detail.fields.filter((f) => !onlyFilled || f.value.trim() || edits[f.label])
    : [];

  return (
    <div className="flex h-screen bg-white text-slate-900">
      <EntityList entities={entities} selected={slug} onSelect={setSlug} />

      <main className="flex flex-1 flex-col overflow-hidden">
        {error && (
          <div className="border-b border-red-200 bg-red-50 px-6 py-2 text-sm text-red-800">
            {error}
          </div>
        )}

        {!detail && (
          <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
            {slug ? "Loading…" : "Pick an entity to edit."}
          </div>
        )}

        {detail && (
          <>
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
              <label className="flex items-center gap-1.5 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={onlyFilled}
                  onChange={(e) => setOnlyFilled(e.target.checked)}
                />
                Only fields with text
              </label>
              <button
                onClick={save}
                disabled={busy || dirtyFields.length === 0}
                className="rounded bg-slate-800 px-3 py-1.5 text-sm font-medium text-white disabled:bg-slate-300"
              >
                {busy ? "Saving…" : dirtyFields.length ? `Save ${dirtyFields.length}` : "Saved"}
              </button>
            </header>

            <div className="flex-1 overflow-y-auto">
              {detail.sidebar.length > 0 && (
                <section className="border-b border-slate-200 bg-slate-50 px-6 py-3">
                  <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Vital Statistics · sidebar
                  </h3>
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm">
                    {detail.sidebar.map((row) => (
                      <div key={row.label} className="flex gap-2">
                        <dt className="shrink-0 text-slate-500">{row.label}</dt>
                        <dd className="truncate">{row.value}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              )}

              {fields.map((f) => (
                <FieldEditor
                  key={f.label}
                  slug={detail.entity.slug}
                  label={f.label}
                  value={edits[f.label] ?? f.value}
                  onChange={(next) =>
                    setEdits((prev) => ({ ...prev, [f.label]: next }))
                  }
                />
              ))}

              {fields.length === 0 && (
                <p className="px-6 py-8 text-sm text-slate-400">
                  No fields carry text yet. Untick “Only fields with text” to start one.
                </p>
              )}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
