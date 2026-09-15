import { useState } from "react";
import type { Detail } from "./api";
import { saveSidebar } from "./api";

type Row = { label: string; value: string };

/**
 * The Vital Statistics block, which feeds World Anvil's sidebar. These are short
 * values rather than prose, so they are edited as a table instead of a textarea.
 */
export default function Sidebar({
  slug,
  rows,
  onSaved,
}: {
  slug: string;
  rows: Row[];
  onSaved: (detail: Detail) => void;
}) {
  const [draft, setDraft] = useState<Row[] | null>(null);
  const [busy, setBusy] = useState(false);
  const current = draft ?? rows;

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

      <div className="space-y-1">
        {current.map((row, i) => (
          <div key={i} className="flex gap-2">
            <input
              value={row.label}
              placeholder="Label"
              onChange={(e) => edit(i, { label: e.target.value })}
              className="w-56 shrink-0 rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500"
            />
            <input
              value={row.value}
              placeholder="Value"
              onChange={(e) => edit(i, { value: e.target.value })}
              className="flex-1 rounded border border-slate-300 bg-white px-2 py-1 text-xs outline-none focus:border-slate-500"
            />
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
