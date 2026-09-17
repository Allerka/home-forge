import { useEffect, useMemo, useState } from "react";
import type { Detail } from "./api";
import type { SidebarLabel } from "./api";
import { saveSidebar, sidebarChoices } from "./api";

type Row = { label: string; value: string };

/**
 * The Vital Statistics block, which feeds World Anvil's sidebar. These are short
 * values rather than prose, so they are edited as a table instead of a textarea.
 */
export default function Sidebar({
  slug,
  template,
  rows,
  onSaved,
}: {
  slug: string;
  template: string;
  rows: Row[];
  onSaved: (detail: Detail) => void;
}) {
  const [draft, setDraft] = useState<Row[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [labels, setLabels] = useState<SidebarLabel[]>([]);
  const current = draft ?? rows;

  // What this template's sidebar offers: which labels exist, and for each one
  // whether it takes free text or a value off a list.
  useEffect(() => {
    let live = true;
    sidebarChoices(template)
      .then((r) => live && setLabels(r.labels))
      .catch(() => live && setLabels([]));
    return () => {
      live = false;
    };
  }, [template]);

  const known = useMemo(
    () => new Map(labels.map((l) => [l.label.toLowerCase(), l])),
    [labels],
  );

  function spec(label: string) {
    return known.get(label.trim().toLowerCase());
  }

  function edit(index: number, patch: Partial<Row>) {
    setDraft(current.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }

  async function save() {
    if (!draft) return;
    setBusy(true);
    try {
      onSaved(await saveSidebar(slug, draft));
      setDraft(null);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="border-b border-slate-200 bg-slate-50 px-6 py-3">
      <div className="mb-2 flex items-center gap-3">
        <h3 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          Vital Statistics · sidebar
        </h3>
        <button
          onClick={() => setDraft([...current, { label: "", value: "" }])}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-xs hover:bg-slate-100"
        >
          Add row
        </button>
        {draft && (
          <>
            <button
              onClick={save}
              disabled={busy}
              className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-white disabled:opacity-50"
            >
              {busy ? "Saving…" : "Save sidebar"}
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

      {current.length === 0 && (
        <p className="text-xs text-slate-500">No sidebar values yet.</p>
      )}

      <datalist id={`sidebar-labels-${template}`}>
        {labels.map((l) => (
          <option key={l.key} value={l.label} />
        ))}
      </datalist>

      <div className="space-y-1">
        {current.map((row, i) => (
          <div key={i} className="flex gap-2">
            {/* A label naming no field is still allowed: Symbol and the rest
                have no World Anvil home and are composed into the panel, so
                this suggests rather than restricts. */}
            <input
              value={row.label}
              placeholder="Label"
              list={`sidebar-labels-${template}`}
              onChange={(e) => edit(i, { label: e.target.value })}
              className={`w-56 shrink-0 rounded border bg-white px-2 py-1 text-xs outline-none focus:border-slate-500 ${
                row.label.trim() && !spec(row.label)
                  ? "border-amber-300"
                  : "border-slate-300"
              }`}
            />
            {(() => {
              const found = spec(row.label);
              const options = found?.options ?? [];
              // A closed list is every value the field can hold, so it is a
              // select. An open one is a suggestion, so it stays typable.
              if (options.length && found?.closed && !found.multi) {
                return (
                  <select
                    value={row.value}
                    onChange={(e) => edit(i, { value: e.target.value })}
                    className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500"
                  >
                    <option value="">(none)</option>
                    {options.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                    {row.value && !options.includes(row.value) && (
                      <option value={row.value}>
                        {row.value} — not one World Anvil offers
                      </option>
                    )}
                  </select>
                );
              }
              return (
                <>
                  <input
                    value={row.value}
                    placeholder={
                      found?.multi ? "Value, or several separated by /" : "Value"
                    }
                    list={options.length ? `sidebar-values-${i}` : undefined}
                    onChange={(e) => edit(i, { value: e.target.value })}
                    className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500"
                  />
                  {options.length > 0 && (
                    <datalist id={`sidebar-values-${i}`}>
                      {options.map((o) => (
                        <option key={o} value={o} />
                      ))}
                    </datalist>
                  )}
                </>
              );
            })()}
            <button
              onClick={() => setDraft(current.filter((_, j) => j !== i))}
              title="Remove this row"
              className="rounded border border-slate-300 bg-white px-2 text-xs text-slate-500 hover:bg-slate-100"
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </section>
  );
}
